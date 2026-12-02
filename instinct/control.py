"""Run bounded rule-policy checks from JSON; no model training or benchmark claims."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import math
import platform
import random
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from instinct.arena import POLICIES, play
from instinct.records import Recorder, write_json
from instinct.server import CONFIG, ROOT, SERVER, command, revision, running_server
from instinct.visibility import audit_visible_records


def keys(value, required, where, optional=()):
    if not isinstance(value, dict) or not set(required) <= set(value) or set(value) - set(required) - set(optional):
        raise ValueError(f"{where}: expected exactly these keys: {', '.join(required)}")


def load_settings(path: Path):
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    keys(settings, ("schema_version", "name", "battle", "players", "python_seed"), "config", ("engine_seeds",))
    if type(settings["schema_version"]) is not int or settings["schema_version"] != 1:
        raise ValueError("schema_version must be 1")
    if not isinstance(settings["name"], str) or not settings["name"].strip():
        raise ValueError("name must be a nonempty string")
    if type(settings["python_seed"]) is not int:
        raise ValueError("python_seed must be an integer (not an engine seed)")
    battle = settings["battle"]
    keys(battle, ("format", "count", "timeout_seconds", "max_turns"), "battle")
    if battle["format"] != "gen4ou":
        raise ValueError("This runner currently supports gen4ou only")
    for field, low, high in (("count", 1, 100), ("max_turns", 1, 1000)):
        if type(battle[field]) is not int or not low <= battle[field] <= high:
            raise ValueError(f"{field} must be an integer in {low}..{high}")
    timeout = battle["timeout_seconds"]
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 600:
        raise ValueError("timeout_seconds must be finite and in (0, 600]")
    seeds = settings.get("engine_seeds")
    if seeds is not None and (not isinstance(seeds, list) or len(seeds) != battle["count"] or any(
        not isinstance(seed, list) or len(seed) != 4 or any(type(n) is not int or not 0 <= n <= 65535 for n in seed)
        for seed in seeds
    )):
        raise ValueError("engine_seeds requires one array of four uint16 integers per battle")
    keys(settings["players"], ("p1", "p2"), "players")
    for side, player in settings["players"].items():
        keys(player, ("ai", "team_file"), side)
        if not isinstance(player["ai"], str) or player["ai"] not in POLICIES:
            raise ValueError(f"{side}.ai must be one of {list(POLICIES)}")
        if not isinstance(player["team_file"], str) or not player["team_file"]:
            raise ValueError(f"{side}.team_file must be a nonempty path")
        # Resolve relative paths against the configuration file, independent of cwd.
        team_path = (path.resolve().parent / player["team_file"]).resolve()
        if not team_path.is_file():
            raise ValueError(f"{side} team file does not exist: {team_path}")
        player["team_file"] = str(team_path)
    return settings


def validate_team(text: str):
    script = """
const fs = require('fs');
const {Teams} = require('./dist/sim/teams.js');
const {TeamValidator} = require('./dist/sim/team-validator.js');
const team = Teams.import(fs.readFileSync(0, 'utf8'));
if (!team || team.length !== 6) throw Error('Expected exactly six team members');
const errors = TeamValidator.get('gen4ou').validateTeam(team);
if (errors) { console.error(errors.join('\\n')); process.exit(1); }
"""
    result = subprocess.run([shutil.which("node"), "-e", script], cwd=SERVER,
                            input=text, text=True, capture_output=True, timeout=30,
                            encoding="utf-8")
    if result.returncode:
        raise ValueError(f"Team validation failed: {result.stderr.strip()}")


def digest(content: bytes):
    return hashlib.sha256(content).hexdigest()


def manifest(settings, config_path):
    def git(*args):
        result = subprocess.run(["git", "-c", f"safe.directory={ROOT.as_posix()}", *args],
                                cwd=ROOT, text=True, capture_output=True, encoding="utf-8")
        return result.stdout.strip() if result.returncode == 0 else None

    # Source hashes identify dirty/untracked project code even before the first commit.
    source_paths = sorted((ROOT / "instinct").glob("*.py")) + sorted((ROOT / "instinct").glob("*.cjs")) + [ROOT / "pyproject.toml", ROOT / "uv.lock",
                                                                      ROOT / "config/showdown.json",
                                                                      ROOT / "config/showdown-local.cjs"]
    return dict(schema_version=1, purpose="rule-policy environment verification only",
                config_source=str(config_path.resolve()), command=sys.argv,
                started_at=datetime.now(timezone.utc).isoformat(),
                git_commit=git("rev-parse", "HEAD"), git_status=git("status", "--porcelain"),
                source_sha256={str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in source_paths},
                python=platform.python_version(), os=platform.platform(), machine=platform.machine(),
                processor=platform.processor(), poke_env=importlib.metadata.version("poke-env"),
                node=subprocess.check_output([shutil.which("node"), "--version"], text=True).strip(),
                showdown_revision=revision(), python_seed=settings["python_seed"],
                engine_seeds=settings.get("engine_seeds"), policy_seed_rule="python_seed + 2 * battle_index_zero_based + side_index_zero_based",
                data_split="not_applicable_environment_fixtures",
                concurrency=1, endpoint=f"{CONFIG['host']}:{CONFIG['port']}",
                limitations=["Engine seed is uncontrolled when engine_seeds is absent/null",
                             "Fixtures and outcomes are not research performance results",
                             "Policy time excludes snapshot creation, disk writes and communication",
                             "Source hashes do not certify unmodified ignored server files"])


def rows(root, name):
    path = root / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def audit(root: Path):
    observations = rows(root, "observations.jsonl")
    decisions = rows(root, "decisions.jsonl")
    terminals = rows(root, "results.jsonl")
    snapshots = {(o["player"], o["decision_id"]): o for o in observations}
    errors = []
    selected = [d for d in decisions if d["kind"] == "selected"]
    if len(snapshots) != len(observations):
        errors.append("Duplicate observation IDs")
    if len(selected) != len(observations):
        errors.append("Observation/selection counts differ")
    seen = set()
    for d in selected:
        key = (d["player"], d["decision_id"])
        obs = snapshots.get(key)
        if key in seen:
            errors.append(f"Duplicate decision: {key}")
        seen.add(key)
        if obs is None or obs["battle_id"] != d["battle_id"] or d["action"] not in obs["observation"]["legal_actions"]:
            errors.append(f"Unmatched or non-candidate action: {key}")
    completed = [r for r in terminals if r["kind"] == "battle_finished"]
    counts = {side: sum(r["player"] == side for r in completed) for side in ("p1", "p2")}
    groups = {}
    for result in completed:
        pair = groups.setdefault(result["battle_id"], {})
        if result["player"] in pair:
            errors.append("Duplicate terminal result")
        pair[result["player"]] = result["outcome"]
    for tag, pair in groups.items():
        if (pair.get("p1"), pair.get("p2")) not in {("win", "loss"), ("loss", "win"), ("tie", "tie")}:
            errors.append(f"Inconsistent outcomes: {tag}")
    settings = json.loads((root / "config.resolved.json").read_text(encoding="utf-8"))
    protocols = {side: rows(root, f"protocol-{side}.jsonl") for side in ("p1", "p2")}
    for side in ("p1", "p2"):
        protocol = protocols[side]
        batches = {p["sequence"] for p in protocol if p["kind"] == "battle_batch"}
        sends = {(p.get("decision_id"), p["message"]) for p in protocol if p["kind"] == "send_attempt"}
        terminal_tags = {p["battle_id"] for p in protocol if p["kind"] == "received" and
                         any(line.startswith(("|win|", "|tie")) for line in p["message"].splitlines())}
        if not any(p["kind"] == "received" for p in protocol):
            errors.append(f"No raw receives: {side}")
        if counts[side] != settings["battle"]["count"]:
            errors.append(f"Incomplete battles: {side}")
        if not any(d["player"] == side for d in selected):
            errors.append(f"No player decisions: {side}")
        for o in observations:
            if o["player"] == side and o["batch_sequence"] not in batches:
                errors.append(f"Missing source batch: {o['decision_id']}")
        for d in selected:
            if d["player"] == side and (d["decision_id"], f"{d['battle_id']}|{d['action']}") not in sends:
                errors.append(f"No matching send attempt: {d['decision_id']}")
        for tag in groups:
            if not any(d["player"] == side and d["battle_id"] == tag for d in selected):
                errors.append(f"No decisions for battle: {side}/{tag}")
            if tag not in terminal_tags:
                errors.append(f"No raw terminal message: {side}/{tag}")
    if len(list((root / "replays").glob("*.html"))) != 2 * settings["battle"]["count"]:
        errors.append("Expected one replay per player per completed battle")
    visible_errors, observation_checks = audit_visible_records(root, observations, protocols)
    errors.extend(visible_errors)
    seed_checks = 0
    if settings.get("engine_seeds") is not None:
        plan = json.loads((root / "engine/plan.json").read_text(encoding="utf-8"))
        evidence = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "engine").glob("battle-*.json")]
        if len(evidence) != settings["battle"]["count"]:
            errors.append("Missing engine seed evidence")
        indexes = set()
        for entry in evidence:
            i = entry["index"] - 1
            indexes.add(i)
            expected = ",".join(map(str, settings["engine_seeds"][i])) if 0 <= i < len(settings["engine_seeds"]) else None
            start = next((line for line in entry["input_log"] if line.startswith(">start ")), None)
            actual = json.loads(start[7:]).get("seed") if start else None
            results = [r for r in completed if r["battle_id"] == entry["battle_id"]]
            winner = next((plan["players"][int(r["player"][1:]) - 1] for r in results if r["outcome"] == "win"), "")
            if (not entry["verified"] or entry["engine_seed"] != expected or actual != expected
                    or entry["input_start_seed"] != expected or entry["battle_id"] not in groups
                    or entry["winner"] != winner or any(r["turns"] != entry["turns"] for r in results)):
                errors.append(f"Engine seed verification failed: {entry['battle_id']}")
            else:
                seed_checks += 1
        if indexes != set(range(settings["battle"]["count"])):
            errors.append("Engine seed schedule indexes differ")
    return dict(status="passed" if not errors else "failed", errors=errors,
                observations=len(observations), selections=len(selected), engine_seed_checks=seed_checks,
                observation_checks=observation_checks,
                completed_by_player=counts,
                forced_switches=sum(bool(d["forced_switch"]) for d in selected),
                replays=len(list((root / "replays").glob("*.html"))))


def run(config_path: Path, *, count=None, output_base=None):
    settings = load_settings(config_path)
    if count is not None:
        if not 1 <= count <= 100:
            raise ValueError("--battles must be in 1..100")
        settings["battle"]["count"] = count
        if settings.get("engine_seeds") is not None:
            if count > len(settings["engine_seeds"]):
                raise ValueError("--battles exceeds the available engine seed schedule")
            settings["engine_seeds"] = settings["engine_seeds"][:count]
    base = output_base or ROOT / "work/battles"
    output = base / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
    output.mkdir(parents=True, exist_ok=False)
    recorder = Recorder(output)
    write_json(output / "config.resolved.json", settings)
    summary = dict(status="running", purpose="environment verification only", run_id=output.name)
    write_json(output / "summary.json", summary)
    started = time.perf_counter()
    recorder.emit("control.jsonl", "run_start")
    try:
        command()  # Check pinned server and local template before validation/start.
        write_json(output / "manifest.json", manifest(settings, config_path))
        teams = {}
        (output / "teams").mkdir()
        hashes = {}
        for side in ("p1", "p2"):
            content = Path(settings["players"][side]["team_file"]).read_bytes()
            teams[side] = content.decode("utf-8-sig")
            (output / "teams" / f"{side}.txt").write_bytes(content)
            hashes[side] = digest(content)
            validate_team(teams[side])
        write_json(output / "teams/sha256.json", hashes)
        random.seed(settings["python_seed"])
        seed_plan = None
        if settings.get("engine_seeds") is not None:
            (output / "engine").mkdir()
            seed_plan = output / "engine/plan.json"
            write_json(seed_plan, dict(server_dir=str(SERVER.resolve()), output_dir=str((output / "engine").resolve()),
                                      players=[f"Inst{output.name[-8:]}{side}" for side in ("p1", "p2")],
                                      seeds=settings["engine_seeds"]))
        with running_server(output / "server.log", seed_plan=seed_plan):
            asyncio.run(play(recorder, settings, teams))
        verification = audit(output)
        write_json(output / "audit.json", verification)
        if verification["status"] != "passed":
            raise RuntimeError(f"Record audit failed: {verification['errors']}")
        summary.update(status="completed", audit=verification)
    except (Exception, KeyboardInterrupt) as error:
        summary.update(status="interrupted" if isinstance(error, KeyboardInterrupt) else "failed",
                       error_type=type(error).__name__, error=str(error))
        recorder.emit("control.jsonl", "run_error", **{k: summary[k] for k in ("error_type", "error")})
    finally:
        summary["elapsed_seconds"] = time.perf_counter() - started
        summary["results"] = rows(output, "results.jsonl")
        summary["requested_battles"] = settings["battle"]["count"]
        summary["engine_seeds"] = settings.get("engine_seeds")
        write_json(output / "summary.json", summary)
        recorder.emit("control.jsonl", "run_end", status=summary["status"])
    return output, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/battles/rules-check.json")
    parser.add_argument("--battles", type=int, help="Override only the repetition count")
    parser.add_argument("--check", action="store_true", help="Check config and teams without a server")
    parser.add_argument("--audit", type=Path, help="Audit an existing run without starting battles")
    args = parser.parse_args()
    if args.audit:
        result = audit(args.audit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "passed" else 1
    if args.check:
        settings = load_settings(args.config)
        command()
        for p in settings["players"].values():
            validate_team(Path(p["team_file"]).read_text(encoding="utf-8-sig"))
        print("Config, pinned server and both teams: passed")
        return 0
    output, summary = run(args.config, count=args.battles)
    print(json.dumps(dict(status=summary["status"], artifacts=str(output),
                          error=summary.get("error"), audit=summary.get("audit")), ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
