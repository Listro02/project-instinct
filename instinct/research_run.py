"""Execute explicit research conditions through a supervised common client (P2)."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
import uuid

from instinct.research import DEFAULT, ROOT, build_manifest, require, sha
from instinct.learning_resources import check_artifact_allowance


def atomic_json(path, value):
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    pending.replace(path)


class Budget:
    """Cumulative work time; resume consumes the saved total, not a new allowance."""

    def __init__(self, limit, consumed=0, *, clock=time.monotonic):
        require(limit > 0 and 0 <= consumed, "Invalid cumulative budget")
        self.limit, self.consumed, self.clock = limit, consumed, clock
        self.started = clock()

    @property
    def elapsed(self):
        return self.consumed + self.clock() - self.started

    def allow_new(self):
        return self.elapsed < self.limit

    def state(self):
        return dict(limit_seconds=self.limit, consumed_seconds=self.elapsed, allow_new_work=self.allow_new())


def phase_budget_limit(method, phase):
    """One cumulative final allowance is shared by combat, latency and reporting."""
    keys={'bc_train':'bc_collection_review_seconds','bc_development':'bc_collection_review_seconds',
          'rl_train':'rl_cumulative_seconds','development_combat':'rl_cumulative_seconds',
          'final_combat':'final_cumulative_seconds','final_latency':'final_cumulative_seconds',
          'final_reporting':'final_cumulative_seconds'}
    require(phase in keys, 'Unknown budget phase')
    return method['limits'][keys[phase]]


def can_retry(reason, attempt, budget):
    return reason == "transient_connection" and attempt == 1 and budget.allow_new()


def supervise(process, deadline, budget, *, state_path=None, completion_path=None, clock=time.monotonic, sleep=time.sleep):
    """Lives outside the policy process, so a blocked event loop cannot disable it."""
    last_saved = -1
    completion_time = None
    while process.poll() is None:
        now = clock()
        if completion_time is None and completion_path and completion_path.exists():
            completion_time = json.loads(completion_path.read_text(encoding="utf-8"))["completed_monotonic"]
            if completion_time > deadline:
                completion_time = None  # Terminate as a timeout below; never grant a fresh deadline.
        if state_path and now - last_saved >= 1:
            atomic_json(state_path, budget.state())
            last_saved = now
        stop = "cleanup_timeout" if completion_time is not None and now >= completion_time + 5 else (
            "battle_timeout" if completion_time is None and now >= deadline else None)
        if stop:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            return stop
        # No new work is started here. An active battle retains its ORIGINAL deadline
        # even after the cumulative budget expires.
        sleep(0.05)
    return "worker_exited"


def select_conditions(manifest, phase, battle_ids):
    require(phase in {"bc_train", "bc_development", "rl_train", "development_combat"}, "Unknown execution phase")
    require(bool(battle_ids) and len(set(battle_ids)) == len(battle_ids), "Select explicit, nonduplicate battle IDs")
    source = ([b for batch in manifest['schedule']['rl_batches'] for b in batch['battles']]
              if phase == 'rl_train' else manifest['schedule'][phase])
    conditions = {b["id"]: b for b in source}
    require(all(i in conditions for i in battle_ids), "Unknown or wrong-split battle ID")
    return [conditions[i] for i in battle_ids]


def settings_for(manifest, condition, deadline, checkpoint=None):
    teams = {t["id"]: t for t in manifest["teams"]}
    limits = manifest["method"]["limits"]
    model = condition['p1']['policy'] == 'candidate_transformer'
    require(condition['p2']['policy'] == 'simple_heuristics' and
            condition['p1']['policy'] in {'simple_heuristics', 'candidate_transformer'}, 'Unsupported comparison policy')
    require(not model or checkpoint is not None, 'Model condition requires an explicit checkpoint')
    return dict(schema_version=1, name="research-common-client", research_lifecycle=True,
                deadline_monotonic=deadline,
                battle=dict(format="gen4ou", count=1, timeout_seconds=limits["battle_seconds"], max_turns=limits["engine_turn_limit"]),
                python_seed=manifest["config"]["seed"]["root"],
                engine_seeds=[condition["seeds"]["engine"]],
                policy_seeds=[{s: condition["seeds"][f"{s}_policy"] for s in ("p1", "p2")}],
                model_checkpoint=str(Path(checkpoint).resolve()) if checkpoint else None,
                model_stochastic=condition['selection'] == 'categorical',
                players={s: dict(ai=condition[s]['policy'], team_file=str(ROOT / teams[condition[s]["team"]]["team_file"]))
                         for s in ("p1", "p2")})


def terminal_turns_match(result, proof):
    # The pinned simulator increments its internal counter to 1001 before emitting
    # the "turn 1000" limit/tie, without publishing a turn-1001 event to clients.
    return result["turns"] == proof["turns"] or (
        result.get("termination_reason") == "engine_turn_limit_draw" and result["outcome"] == "tie" and
        result["turns"] == 1000 and proof["turns"] == 1001)


def worker(settings_path, output):
    from instinct.arena import play
    from instinct.records import Recorder

    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    recorder = Recorder(output)
    recorder.run_id = f"{settings['research_run_id']}/{output.name}"
    teams = {s: (output / "teams" / f"{s}.txt").read_text(encoding="utf-8-sig") for s in ("p1", "p2")}
    result = dict(status="running")
    try:
        asyncio.run(play(recorder, settings, teams))
        result.update(status="completed")
    except Exception as error:
        reason = "transient_connection" if isinstance(error, ConnectionError) else "battle_timeout" if isinstance(error, TimeoutError) else "implementation_error"
        result.update(status="interrupted", reason=reason, error=repr(error))
        recorder.emit("control.jsonl", "worker_error", **result)
    finally:
        from instinct.learning_resources import memory_snapshot
        limits = json.loads((ROOT/'config/research/method-v2.json').read_text(encoding='utf-8'))['limits']
        result['resources'] = memory_snapshot(limits)
        atomic_json(output / "worker-result.json", result)
    return 0 if result["status"] == "completed" else 1


def check_episode(output, condition, interrupted_reason=None):
    from instinct.evidence_cache import reuse
    return reuse(output,dict(kind='check_episode',condition=condition,interrupted_reason=interrupted_reason),
        lambda:_check_episode(output,condition,interrupted_reason),
        lambda result:result['normal_completion'] and not result['quarantined'],exclude_audit=True)


def _check_episode(output, condition, interrupted_reason=None):
    from instinct.control import rows
    from instinct.lifecycle import reconcile

    result = reconcile(output)
    terminals = [r for r in rows(output, "results.jsonl") if r["kind"] == "battle_finished"]
    proof_files = list((output / "engine").glob("battle-*.json"))
    proof = json.loads(proof_files[0].read_text(encoding="utf-8")) if len(proof_files) == 1 else None
    outcome_pair = {r["player"]: r["outcome"] for r in terminals}
    complete = (len(terminals) == 2 and len({r["battle_id"] for r in terminals}) == 1 and
                (outcome_pair.get("p1"), outcome_pair.get("p2")) in {("win", "loss"), ("loss", "win"), ("tie", "tie")})
    if complete:
        seed = ",".join(map(str, condition["seeds"]["engine"]))
        require(proof is not None, "Missing terminal engine evidence")
        require(proof["verified"] and proof["engine_seed"] == seed and proof["input_start_seed"] == seed,
                "Terminal engine seed mismatch")
        require(all(terminal_turns_match(r, proof) and r["battle_id"] == proof["battle_id"] for r in terminals), "Engine/player terminal mismatch")
        plan = json.loads((output / "engine/plan.json").read_text(encoding="utf-8"))
        expected_winner = next((plan["players"][int(r["player"][1:]) - 1] for r in terminals if r["outcome"] == "win"), "")
        require(proof["winner"] == expected_winner, "Engine/player winner mismatch")
    if not complete and proof is not None:
        result["errors"].append("Engine/client completion disagreement")
    if complete and result["unconfirmed"]:
        result["errors"].append("Completed episode contains unconfirmed choices")
    if not complete and interrupted_reason is None:
        result["errors"].append("Worker completed without both terminal results")
    result["normal_completion"] = complete and interrupted_reason not in {"battle_timeout", "implementation_error"} and not result["errors"]
    result["interrupted_reason"] = interrupted_reason
    result["engine_terminal_turn"] = proof["turns"] if proof else None
    result["quarantined"] = bool(result["errors"]) or interrupted_reason == "implementation_error"
    for d in result["decisions"]:
        d["bc_eligible"] = d.pop("bc_candidate") and not result["quarantined"]
        d["rl_eligible"] = d.pop("rl_candidate") and result["normal_completion"] and not result["quarantined"]
        if not result["normal_completion"]:
            d["outcome"] = None
    result["status"] = "passed" if not result["errors"] else "failed"
    return result


def execute(config=DEFAULT, *, phase, battle_ids, purpose, output_base=None, checkpoint=None, consumed_seconds=0,
            stop_requested=None):
    """Explicit subset only. No training or automatic expansion into the full plan."""
    from instinct.server import SERVER, command, running_server

    require(purpose in {"p2_integration_check", "research_teacher_collection", "research_model_collection",
                        "research_development_evaluation", "p4_integration_check"}, "Explicit supported purpose required")
    manifest = build_manifest(config)
    conditions = select_conditions(manifest, phase, battle_ids)
    require((phase.startswith('bc_') and checkpoint is None) or
            (phase in {'rl_train', 'development_combat'} and checkpoint is not None), 'Phase/checkpoint mismatch')
    checkpoint_hash = sha(Path(checkpoint)) if checkpoint else None
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    output = (output_base or ROOT / "work/research-runs") / run_id
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(output / "research-manifest.json", manifest)
    atomic_json(output / "subset.json", dict(purpose=purpose, run_id=run_id, phase=phase, conditions=conditions,
                                             parent_manifest_sha256=manifest["manifest_sha256"]))
    atomic_json(output / "execution.json", dict(caller_argv=sys.argv, python_executable=sys.executable,
                os=platform.platform(), machine=platform.machine(), processor=platform.processor(),
                hardware_reference="docs/validation/2026-10-26-devices.json",
                new_hardware_or_accelerator_benchmark=False,
                note="Sequential two-client lifecycle check. Actual model and resource measurements remain P3-P5."))
    budget = Budget(phase_budget_limit(manifest['method'],phase), consumed=consumed_seconds)
    summary = dict(status="running", purpose=purpose, run_id=run_id, planned=len(conditions), episodes=[])
    atomic_json(output / "summary.json", summary)
    try:
        command()
        for index, condition in enumerate(conditions, 1):
            if not budget.allow_new():
                summary.update(status="budget_exhausted")
                break
            for attempt in (1, 2):
                if stop_requested and stop_requested('before_battle_attempt'):
                    # No automatic retry after a stop. An unfinished attempt remains
                    # evidence for review, never a fabricated normal RL trajectory.
                    summary.update(status='halted_for_review', stop_requested=True)
                    break
                check_artifact_allowance(output, manifest['method']['limits'])
                if not budget.allow_new():
                    summary.update(status="budget_exhausted")
                    break
                episode = output / f"episode-{index:04d}-attempt-{attempt}"
                episode.mkdir()
                (episode / "teams").mkdir()
                for side in ("p1", "p2"):
                    team = next(t for t in manifest["teams"] if t["id"] == condition[side]["team"])
                    original = ROOT / team["team_file"]
                    require(sha(original) == team["sha256"], "Team changed after manifest validation")
                    (episode / "teams" / f"{side}.txt").write_bytes(original.read_bytes())
                (episode / "engine").mkdir()
                atomic_json(episode / "engine/plan.json", dict(server_dir=str(SERVER.resolve()),
                            output_dir=str((episode / "engine").resolve()), lifecycle=True,
                            players=[f"Inst{episode.name[-8:]}{s}" for s in ("p1", "p2")], seeds=[condition["seeds"]["engine"]]))
                reason = None
                with running_server(episode / "server.log", seed_plan=episode / "engine/plan.json"):
                    if not budget.allow_new():
                        summary.update(status="budget_exhausted")
                        break
                    for name, expected in manifest["source_sha256"].items():
                        if name.startswith(("instinct/", "config/")):
                            require(sha(ROOT / name) == expected, f"Runtime source/config changed since manifest: {name}")
                    # One original deadline per attempt, including worker/client startup.
                    started = time.monotonic()
                    deadline = started + manifest["method"]["limits"]["battle_seconds"]
                    if checkpoint:
                        require(sha(Path(checkpoint)) == checkpoint_hash, 'Collection checkpoint changed during execution')
                    settings = settings_for(manifest, condition, deadline, checkpoint)
                    settings['model_checkpoint_sha256'] = checkpoint_hash
                    settings["research_run_id"] = run_id
                    settings["completion_path"] = str(episode / "normal-result.json")
                    atomic_json(episode / "config.resolved.json", settings)
                    with (episode / "worker.log").open("w", encoding="utf-8") as log:
                        child = subprocess.Popen([sys.executable, "-m", "instinct.research_run", "--worker",
                                                  str(episode / "config.resolved.json"), str(episode)], cwd=ROOT,
                                                 stdout=log, stderr=subprocess.STDOUT,
                                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        try:
                            stop = supervise(child, deadline, budget, state_path=output / "budget.json",
                                             completion_path=episode / "normal-result.json")
                        finally:
                            if child.poll() is None:
                                child.terminate()
                                child.wait(timeout=5)
                    worker_path = episode / "worker-result.json"
                    result = json.loads(worker_path.read_text(encoding="utf-8")) if worker_path.exists() else {}
                    reason = stop if stop in {"battle_timeout", "cleanup_timeout"} else result.get("reason")
                    if not result and reason is None:
                        reason = "implementation_error"
                try:
                    audit = check_episode(episode, condition, reason)
                except Exception as error:
                    reason = "implementation_error"
                    audit = dict(status="failed", normal_completion=False, quarantined=True, decisions=[],
                                 errors=[repr(error)], selections=0, forced=0, accepted=0, rejected=0)
                atomic_json(episode / "audit.json", audit)
                entry = dict(condition_id=condition["id"], attempt=attempt, directory=episode.name,
                             normal_completion=audit["normal_completion"], quarantined=audit["quarantined"],
                             reason=reason, selections=audit["selections"], forced=audit["forced"],
                             accepted=audit["accepted"], rejected=audit["rejected"],
                             elapsed_seconds=time.monotonic() - started)
                summary["episodes"].append(entry)
                atomic_json(output / "summary.json", summary)
                # Never interrupt a battle for storage; halt at its safe boundary.
                check_artifact_allowance(output, manifest['method']['limits'])
                if audit["normal_completion"]:
                    if reason == "cleanup_timeout":
                        summary.update(status="halted_for_review")
                    break
                if audit["quarantined"] or not can_retry(reason, attempt, budget):
                    summary.update(status="halted_for_review")
                    break
            if summary["status"] != "running":
                break
        if summary["status"] == "running":
            summary["status"] = "completed"
    except (Exception, KeyboardInterrupt) as error:
        summary.update(status="halted_for_review", error=repr(error))
    finally:
        summary["budget"] = budget.state()
        atomic_json(output / "budget.json", budget.state())
        atomic_json(output / "summary.json", summary)
    return output, summary


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        return worker(Path(sys.argv[2]), Path(sys.argv[3]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT)
    parser.add_argument("--phase", choices=["bc_train", "bc_development"], required=True)
    parser.add_argument("--battle-id", action="append", required=True)
    parser.add_argument("--purpose", choices=["p2_integration_check", "research_teacher_collection"], required=True)
    args = parser.parse_args()
    output, summary = execute(args.config, phase=args.phase, battle_ids=args.battle_id, purpose=args.purpose)
    print(json.dumps(dict(output=str(output), **summary), ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
