"""Cooperative-stop orchestration wrapper for bc-formal-v2-20261125.

Preserves the original plan.json, scripts/collect_bc_formal.py, scientific
settings, seeds, schedule order, and cumulative budget while adding durable
battle-boundary / retry-boundary / export-boundary cooperative stop & resume.
Never initializes or trains a model.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from itertools import accumulate
import json
import os
from pathlib import Path
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from instinct import research_run
from instinct.bc_storage import BCWriter, ShardedBC, validator_identity
from instinct.learning_data import digest, iter_bc_rows, json_lines, read_episode, stream_bc
from instinct.learning_resources import artifact_bytes, check_artifact_allowance, memory_snapshot
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.research import build_manifest, require, sha
from instinct.research_run import Budget, atomic_json
from instinct.server import port_open

DEFAULT_BASE = ROOT / "work/research-runs/bc-formal-v2-20261125"
DEFAULT_DATA = ROOT / "work/learning-runs/bc-formal-20261125"
ORIGINAL_SCRIPT = ROOT / "scripts/collect_bc_formal.py"
WRAPPER_VERSION = "bc-formal-safe-wrapper-1"


class CooperativeStopDuringExport(Exception):
    """Raised when a persistent stop request is observed during shard writing."""

    def __init__(self, split: str, pending_dir: Path, rows_written: int, request: dict):
        super().__init__(f"Cooperative stop during {split} export after {rows_written} rows")
        self.split = split
        self.pending_dir = pending_dir
        self.rows_written = rows_written
        self.request = request


def now_iso() -> str:
    return datetime.now().astimezone().isoformat()


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def append_jsonl(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n")


def dir_hashes(directory: Path, root: Path = ROOT) -> dict[str, str]:
    return {str(p.relative_to(root)): sha(p) for p in sorted(directory.rglob("*")) if p.is_file()}


def stop_request_path(base: Path) -> Path:
    return base / "stop-request.json"


def stop_history_path(base: Path) -> Path:
    return base / "stop-request-history.jsonl"


def active_run_path(base: Path) -> Path:
    return base / "active-run.json"


def read_pending_stop_request(base: Path, run_id: str | None = None) -> dict | None:
    path = stop_request_path(base)
    if not path.exists():
        return None
    req = read_json(path)
    if req.get("status") != "pending":
        return None
    target_run = req.get("run_id")
    if target_run is not None and run_id is not None and target_run != run_id:
        return None
    return req


def write_stop_request(base: Path, *, reason: str, run_id: str | None = None, requested_by: str = "user") -> dict:
    path = stop_request_path(base)
    ts = now_iso()
    if run_id is None and active_run_path(base).exists():
        active = read_json(active_run_path(base))
        if active.get("status") == "running":
            run_id = active.get("run_id")
    if path.exists():
        existing = read_json(path)
        if existing.get("status") == "pending":
            dups = list(existing.get("duplicate_requests", []))
            dups.append(dict(requested_at=ts, reason=reason, run_id=run_id, requested_by=requested_by))
            existing["duplicate_requests"] = dups
            existing["duplicate_count"] = len(dups)
            atomic_json(path, existing)
            append_jsonl(stop_history_path(base), dict(event="duplicate_stop_request", request_id=existing["request_id"],
                                                       requested_at=ts, reason=reason, run_id=run_id))
            return existing
    req = dict(
        request_id="stop-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8],
        status="pending",
        run_id=run_id,
        reason=reason,
        requested_by=requested_by,
        requested_at=ts,
        duplicate_count=0,
        duplicate_requests=[],
    )
    atomic_json(path, req)
    append_jsonl(stop_history_path(base), dict(event="stop_requested", **req))
    return req


def acknowledge_stop_request(base: Path, req: dict, *, run_id: str, safe_boundary_at: str, stage: str) -> dict:
    path = stop_request_path(base)
    current = read_json(path) if path.exists() else dict(req)
    current.update(
        status="acknowledged",
        acknowledged_by_run_id=run_id,
        safe_boundary_at=safe_boundary_at,
        acknowledged_at=now_iso(),
        stage=stage,
    )
    atomic_json(path, current)
    append_jsonl(stop_history_path(base), dict(event="stop_acknowledged", request_id=current["request_id"],
                                               run_id=run_id, safe_boundary_at=safe_boundary_at, stage=stage,
                                               duplicate_count=current.get("duplicate_count", 0)))
    return current


def clear_or_archive_stop_request(base: Path, *, run_id: str, clear_pending: bool) -> dict | None:
    path = stop_request_path(base)
    if not path.exists():
        return None
    current = read_json(path)
    status = current.get("status")
    if status == "pending":
        if not clear_pending:
            return current
        current.update(status="cleared", cleared_at=now_iso(), cleared_by_run_id=run_id)
        atomic_json(path, current)
        append_jsonl(stop_history_path(base), dict(event="stop_cleared_for_resume", request_id=current["request_id"],
                                                   run_id=run_id, cleared_at=current["cleared_at"]))
        return None
    if status == "acknowledged":
        current.update(status="resumed", resumed_at=now_iso(), resumed_by_run_id=run_id)
        atomic_json(path, current)
        append_jsonl(stop_history_path(base), dict(event="resumed_after_pause", request_id=current["request_id"],
                                                   run_id=run_id, resumed_at=current["resumed_at"]))
    return None


def resume_command_text(base: Path = DEFAULT_BASE, data: Path = DEFAULT_DATA, *, needs_clear: bool = False) -> str:
    parts = [
        "uv run --all-extras --locked --cache-dir work/uv-cache --no-sync",
        "python scripts/collect_bc_formal_safe.py resume",
    ]
    if base.resolve() != DEFAULT_BASE.resolve():
        parts.append(f"--base \"{base}\"")
    if data.resolve() != DEFAULT_DATA.resolve():
        parts.append(f"--data \"{data}\"")
    if needs_clear:
        parts.append("--clear-stop-request")
    return " ".join(parts)


def check_preflight_status(base: Path, data: Path) -> dict:
    plan = read_json(base / "plan.json")
    state = read_json(base / "state.json")
    ordered = [i for s in plan["stages"] for i in s["ids"]]
    remaining = [k for k in ordered if k not in state["completed"]]
    m = plan["manifest"]
    train_done = sum(1 for c in m["schedule"]["bc_train"] if c["id"] in state["completed"])
    dev_done = sum(1 for c in m["schedule"]["bc_development"] if c["id"] in state["completed"])
    req = read_json(stop_request_path(base)) if stop_request_path(base).exists() else None
    active = read_json(active_run_path(base)) if active_run_path(base).exists() else None
    return dict(
        base=str(base),
        data=str(data),
        status=state["status"],
        completed_total=len(state["completed"]),
        train_completed=train_done,
        development_completed=dev_done,
        remaining_total=len(remaining),
        next_condition=remaining[0] if remaining else None,
        pending=state["pending"],
        exports=list(state["exports"].keys()),
        consumed_seconds=state["consumed_seconds"],
        writer_lock_exists=(base / "writer.lock").exists(),
        server_port_8000_open=port_open(),
        stop_request=req,
        active_run=active,
        dataset_root_exists=data.exists(),
    )


def export_bc_shards_cooperative(
    manifest: dict,
    directories: list[Path],
    split: str,
    target: Path,
    *,
    schema: InputSchema,
    check_stop,
    artifact_root: Path,
    limit_bytes: int,
    storage_limits: dict,
) -> Path:
    """Identical shard format/hashing as export_bc_shards, with safe stop checks."""
    writer = BCWriter(target, schema, artifact_root=artifact_root, limit_bytes=limit_bytes, storage_limits=storage_limits)
    rows_written = 0

    def sink(row: dict) -> None:
        nonlocal rows_written
        req = check_stop()
        if req is not None:
            raise CooperativeStopDuringExport(split, writer.pending, rows_written, req)
        writer.append(row)
        rows_written += 1

    try:
        metadata = stream_bc(manifest, directories, split, sink, schema=schema)
        req = check_stop()
        if req is not None:
            raise CooperativeStopDuringExport(split, writer.pending, rows_written, req)
        return writer.finish(metadata)
    finally:
        writer.close_shard()


def run_collection(
    *,
    base: Path = DEFAULT_BASE,
    data: Path = DEFAULT_DATA,
    root: Path = ROOT,
    original_script: Path = ORIGINAL_SCRIPT,
    clear_stop_request: bool = False,
    max_conditions: int | None = None,
    execute_fn=None,
    export_fn=None,
    attach_reader_fn=None,
    manifest_builder=build_manifest,
    clock=time.monotonic,
    port_checker=port_open,
    verify_sources: bool = True,
    verify_completed_evidence: bool = True,
    schema: InputSchema | None = None,
) -> dict:
    """Resume formal BC collection/export with durable cooperative stop handling."""
    start_clock = clock()
    run_id = "bc-safe-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    plan_path = base / "plan.json"
    state_path = base / "state.json"
    lock_path = base / "writer.lock"

    plan = read_json(plan_path)
    state = read_json(state_path)
    plan_logical = digest({k: v for k, v in plan.items() if k != "sha256"})
    require(plan_logical == plan["sha256"] == state["plan_sha256"], "Collection plan changed")
    if "collection_data_path" in plan:
        require(data.resolve() == (root / plan["collection_data_path"]).resolve(), "Collection data path differs from plan")
    if original_script is not None:
        require(sha(original_script) == plan["script_sha256"], "Original collection script changed since freeze")

    m = plan["manifest"]
    if verify_sources:
        current = manifest_builder()
        require(all(current[k] == m[k] for k in ("method", "schedule", "engine", "teams")), "Scientific config/teams changed")
        require(
            all(sha(root / p) == h for p, h in m["source_sha256"].items() if p.startswith(("instinct/", "config/"))),
            "Frozen source changed",
        )
        require(all(sha(root / p) == h for p, h in plan["reused_source_sha256"].items()), "Reused evidence changed")

    budget = Budget(7200, state["consumed_seconds"], clock=clock)
    budget.started = start_clock
    schema = schema or InputSchema()
    limits = m["method"]["limits"]
    ordered = [i for s in plan["stages"] for i in s["ids"]]
    train_ids = {c["id"] for c in m["schedule"]["bc_train"]}
    dev_ids = {c["id"] for c in m["schedule"]["bc_development"]}
    stage_ends = set(accumulate(len(stage["ids"]) for stage in plan["stages"]))

    # Record operational revision manifest (never overwrites plan.json or original script).
    revision_record = dict(
        version=WRAPPER_VERSION,
        run_id=run_id,
        recorded_at=now_iso(),
        parent_plan_path=str(plan_path.relative_to(root)) if plan_path.is_relative_to(root) else str(plan_path),
        parent_plan_logical_sha256=plan["sha256"],
        parent_plan_file_sha256=sha(plan_path),
        parent_script_path=str(original_script.relative_to(root)) if original_script and original_script.is_relative_to(root) else str(original_script),
        parent_script_sha256=plan["script_sha256"],
        wrapper_script_path=str(Path(__file__).resolve().relative_to(root)) if Path(__file__).resolve().is_relative_to(root) else str(Path(__file__).resolve()),
        wrapper_script_sha256=sha(Path(__file__).resolve()),
        stop_request_path=str(stop_request_path(base).relative_to(root)) if stop_request_path(base).is_relative_to(root) else str(stop_request_path(base)),
    )

    # Check/archive existing stop request before acquiring active work.
    pending_before_start = clear_or_archive_stop_request(base, run_id=run_id, clear_pending=clear_stop_request)
    if pending_before_start is not None:
        return dict(
            status="refused_pending_stop_request",
            run_id=run_id,
            stop_request=pending_before_start,
            resume_command=resume_command_text(base, data, needs_clear=True),
        )

    lock_handle = lock_path.open("x")
    stage_label = "preflight"
    last_completed = None
    partial_export_info = None
    pause_record = None
    stop_req_handled = None

    def check_stop() -> dict | None:
        return read_pending_stop_request(base, run_id=run_id)

    def update_active(status: str, *, stage: str, condition_id: str | None = None, attempt: int | None = None) -> None:
        atomic_json(
            active_run_path(base),
            dict(
                run_id=run_id,
                pid=os.getpid(),
                wrapper_version=WRAPPER_VERSION,
                status=status,
                stage=stage,
                condition_id=condition_id,
                attempt=attempt,
                updated_at=now_iso(),
                consumed_seconds=budget.elapsed,
            ),
        )

    def save_state() -> None:
        state["consumed_seconds"] = budget.elapsed
        state["resources"] = memory_snapshot(limits)
        if verify_sources:
            check_artifact_allowance(base, limits)
        atomic_json(state_path, state)

    def default_attach_reader(directory: Path, condition: dict) -> int:
        audit, observations, _ = read_episode(directory, condition, schema=schema)
        validated = sum(1 for _ in iter_bc_rows(audit, observations, json_lines(directory / "decisions.jsonl"), ObservationInput(schema)))
        require(validated > 0, "No usable teacher choices")
        return validated

    reader_fn = attach_reader_fn or default_attach_reader

    def attach(condition_id: str, output: Path, summary: dict) -> None:
        nonlocal last_completed
        require(summary["status"] == "completed" and summary["planned"] == 1, "Collection halted; preserved for review")
        entries = [e for e in summary["episodes"] if e["normal_completion"] and not e["quarantined"]]
        require(len(entries) == 1 and entries[0]["condition_id"] == condition_id, "Ambiguous or incomplete result")
        directory = output / entries[0]["directory"]
        condition = next(c for c in m["schedule"]["bc_train"] + m["schedule"]["bc_development"] if c["id"] == condition_id)
        validated = reader_fn(directory, condition)
        require(validated > 0, "No usable teacher choices")
        state["completed"][condition_id] = dict(
            directory=str(directory.relative_to(root)) if directory.is_relative_to(root) else str(directory),
            origin="new",
            rows=validated,
            evidence_sha256=dir_hashes(directory, root=root) if directory.is_relative_to(root) else {},
            source_summary=str((output / "summary.json").relative_to(root)) if (output / "summary.json").is_relative_to(root) else str(output / "summary.json"),
            summary_sha256=sha(output / "summary.json"),
        )
        state["pending"] = None
        state["events"].append(dict(kind="accepted", condition_id=condition_id, elapsed=budget.elapsed, run_id=run_id))
        last_completed = dict(condition_id=condition_id, directory=state["completed"][condition_id]["directory"], rows=validated)
        save_state()

    def finalize_cooperative_pause(req: dict, *, stage: str, partial_export: dict | None = None) -> dict:
        nonlocal pause_record, stop_req_handled
        safe_boundary_at = now_iso()
        stop_req_handled = acknowledge_stop_request(base, req, run_id=run_id, safe_boundary_at=safe_boundary_at, stage=stage)
        has_pending = state.get("pending") is not None
        state["status"] = "paused_with_unresolved_pending" if has_pending else "paused_by_user"
        if partial_export is not None:
            state["partial_export_pending"] = partial_export
        state["events"].append(
            dict(
                kind="paused_by_user",
                run_id=run_id,
                request_id=stop_req_handled["request_id"],
                stage=stage,
                has_pending=has_pending,
                partial_export=partial_export,
                elapsed=budget.elapsed,
                safe_boundary_at=safe_boundary_at,
            )
        )
        save_state()
        state_saved_at = now_iso()
        train_done = sum(1 for cid in state["completed"] if cid in train_ids)
        dev_done = sum(1 for cid in state["completed"] if cid in dev_ids)
        remaining_ids = [k for k in ordered if k not in state["completed"]]
        pause_record = dict(
            status=state["status"],
            wrapper_version=WRAPPER_VERSION,
            run_id=run_id,
            controller_pid=os.getpid(),
            completed=len(state["completed"]),
            new_completed=sum(1 for e in state["completed"].values() if e["origin"] == "new"),
            reused_completed=sum(1 for e in state["completed"].values() if e["origin"] == "reused"),
            train_completed=train_done,
            development_completed=dev_done,
            remaining=len(remaining_ids),
            next_condition=remaining_ids[0] if remaining_ids else None,
            stage=stage,
            finished_condition=last_completed,
            pending=state["pending"],
            partial_export_pending=partial_export,
            consumed_seconds=budget.elapsed,
            stop_request=stop_req_handled,
            timestamps=dict(
                requested_at=stop_req_handled["requested_at"],
                safe_boundary_at=safe_boundary_at,
                state_saved_at=state_saved_at,
            ),
            plan_logical_sha256=plan["sha256"],
            plan_file_sha256=sha(plan_path),
            state_sha256=sha(state_path),
            resume_command=resume_command_text(base, data, needs_clear=False),
            note="Cooperative stop completed at safe boundary; no new battle, retry, or export started.",
        )
        atomic_json(base / "pause.json", pause_record)
        return pause_record

    def run_execute_with_retry_guard(phase: str, key: str, output_base: Path) -> tuple[Path, dict]:
        if execute_fn is not None:
            return execute_fn(
                phase=phase,
                battle_ids=[key],
                purpose="research_teacher_collection",
                output_base=output_base,
                consumed_seconds=budget.elapsed,
                check_stop=check_stop,
            )
        orig_can_retry = research_run.can_retry

        def guarded_can_retry(reason, attempt, b):
            if check_stop() is not None:
                return False
            return orig_can_retry(reason, attempt, b)

        research_run.can_retry = guarded_can_retry
        try:
            return research_run.execute(
                phase=phase,
                battle_ids=[key],
                purpose="research_teacher_collection",
                output_base=output_base,
                consumed_seconds=budget.elapsed,
            )
        finally:
            research_run.can_retry = orig_can_retry

    executed_this_run = 0
    try:
        atomic_json(base / "safe-controller-revision.json", revision_record)
        update_active("running", stage="preflight")

        # 1. Recover a fully written pending condition; never silently replay an unknown intent.
        if state["pending"]:
            stage_label = "recover_pending"
            pending = state["pending"]
            pending_base = (root / pending["output_base"]) if not Path(pending["output_base"]).is_absolute() else Path(pending["output_base"])
            parents = list(pending_base.glob("*/summary.json"))
            require(len(parents) == 1, "Unresolved collection intent; inspect evidence before retry")
            attach(pending["condition_id"], parents[0].parent, read_json(parents[0]))
            req = check_stop()
            if req is not None:
                finalize_cooperative_pause(req, stage="after_recover_pending")
                return pause_record

        # 2. Verify completed evidence hashes before starting new work.
        if verify_completed_evidence:
            for entry in state["completed"].values():
                require(
                    all(sha(root / p) == h for p, h in entry.get("evidence_sha256", {}).items()),
                    "Completed evidence changed",
                )

        # 3. Check stop request before starting collection loop.
        req = check_stop()
        if req is not None:
            finalize_cooperative_pause(req, stage="before_collection")
            return pause_record

        # 4. Collection loop (strictly original stage & condition order, skipping completed).
        for stage in plan["stages"]:
            for key in stage["ids"]:
                if key in state["completed"]:
                    continue
                req = check_stop()
                if req is not None:
                    finalize_cooperative_pause(req, stage="between_battles")
                    return pause_record
                if max_conditions is not None and executed_this_run >= max_conditions:
                    state["status"] = "paused_max_conditions"
                    save_state()
                    return dict(status="paused_max_conditions", run_id=run_id, completed=len(state["completed"]),
                                consumed_seconds=budget.elapsed)
                if not budget.allow_new():
                    state["status"] = "budget_exhausted"
                    save_state()
                    return dict(status="budget_exhausted", run_id=run_id, completed=len(state["completed"]),
                                consumed_seconds=budget.elapsed)

                stage_label = f"collecting:{key}"
                output_base = base / "collected" / f"{ordered.index(key) + 1:03d}"
                rel_out = str(output_base.relative_to(root)) if output_base.is_relative_to(root) else str(output_base)
                state.update(status="collecting", pending=dict(condition_id=key, output_base=rel_out))
                save_state()
                update_active("running", stage="collecting", condition_id=key, attempt=1)

                output, summary = run_execute_with_retry_guard(stage["phase"], key, output_base)

                # If battle halted/failed (e.g. transient_connection blocked from retry by stop request,
                # or timeout/error), preserve pending & evidence; never clear pending or silently retry.
                if summary.get("status") != "completed":
                    req_after = check_stop()
                    if req_after is not None:
                        finalize_cooperative_pause(req_after, stage=f"after_halted_battle:{key}")
                        return pause_record
                    require(False, f"Collection halted ({summary.get('status')}); preserved for review")

                stage_label = f"audit_and_save:{key}"
                update_active("running", stage="audit_and_save", condition_id=key)
                attach(key, output, summary)
                executed_this_run += 1

                n = sum(e["origin"] == "new" for e in state["completed"].values())
                if n % 5 == 0 or n in stage_ends:
                    print(
                        json.dumps(
                            dict(
                                new_completed=n,
                                reused=len(plan.get("reused", {})),
                                total=len(state["completed"]),
                                stage=stage["phase"],
                                repeat_one=stage["repeat_one"],
                                seconds=budget.elapsed,
                            )
                        ),
                        flush=True,
                    )

                # Check stop request immediately after durable audit & save of the finished battle.
                req_after = check_stop()
                if req_after is not None:
                    finalize_cooperative_pause(req_after, stage=f"after_battle_saved:{key}")
                    return pause_record

        require(len(state["completed"]) == 170, "Missing collection conditions")

        # 5. Check stop request before entering export phase.
        req = check_stop()
        if req is not None:
            finalize_cooperative_pause(req, stage="before_export")
            return pause_record

        state["status"] = "exporting"
        save_state()
        stage_label = "exporting"
        update_active("running", stage="exporting")

        for split, phase, count in [("train", "bc_train", 140), ("development", "bc_development", 30)]:
            req = check_stop()
            if req is not None:
                finalize_cooperative_pause(req, stage=f"before_export:{split}")
                return pause_record

            if split in state["exports"]:
                ShardedBC(data / split, schema, expected_sha256=state["exports"][split]["manifest_sha256"])
                continue

            if not budget.allow_new():
                state["status"] = "budget_exhausted"
                save_state()
                return dict(status="budget_exhausted", run_id=run_id, completed=len(state["completed"]),
                            exports=state["exports"], consumed_seconds=budget.elapsed)

            directories = [
                (root / state["completed"][c["id"]]["directory"])
                if not Path(state["completed"][c["id"]]["directory"]).is_absolute()
                else Path(state["completed"][c["id"]]["directory"])
                for c in m["schedule"][phase]
            ]
            require(len(directories) == count and len(set(directories)) == count, "Split/duplicate source error")
            target = data / split
            update_active("running", stage=f"exporting:{split}")

            if not target.exists():
                try:
                    if export_fn is not None:
                        export_fn(
                            m,
                            directories,
                            split,
                            target,
                            schema=schema,
                            check_stop=check_stop,
                            artifact_root=data.parent,
                            limit_bytes=limits["new_bc_rl_artifacts_limit_gib"] * 1024**3,
                            storage_limits=limits,
                        )
                    else:
                        export_bc_shards_cooperative(
                            m,
                            directories,
                            split,
                            target,
                            schema=schema,
                            check_stop=check_stop,
                            artifact_root=data.parent,
                            limit_bytes=limits["new_bc_rl_artifacts_limit_gib"] * 1024**3,
                            storage_limits=limits,
                        )
                except CooperativeStopDuringExport as stop_exc:
                    partial_export_info = dict(
                        split=stop_exc.split,
                        pending_dir=str(stop_exc.pending_dir.relative_to(root))
                        if stop_exc.pending_dir.is_relative_to(root)
                        else str(stop_exc.pending_dir),
                        rows_written=stop_exc.rows_written,
                        published=False,
                        reexport_policy="Preserve .pending for inspection; next resume writes a fresh .pending and atomically publishes when complete.",
                    )
                    finalize_cooperative_pause(stop_exc.request, stage=f"during_export:{split}", partial_export=partial_export_info)
                    return pause_record

            ds = ShardedBC(target, schema)
            require({s["condition_id"] for s in ds["sources"]} == {c["id"] for c in m["schedule"][phase]}, "Dataset condition coverage differs")
            state["exports"][split] = dict(
                path=str(target.relative_to(root)) if target.is_relative_to(root) else str(target),
                rows=len(ds["rows"]),
                logical_sha256=ds["sha256"],
                manifest_sha256=ds.manifest_sha256,
                source_conditions=len(ds["sources"]),
                bytes=sum(p.stat().st_size for p in target.iterdir() if p.is_file()),
                validator=ds.manifest["validator"],
                input_fingerprint=ds.manifest["metadata"]["fingerprint"],
            )
            state.pop("partial_export_pending", None)
            save_state()
            print(json.dumps(dict(status="split_frozen", split=split, **state["exports"][split])), flush=True)

            req_after_split = check_stop()
            if req_after_split is not None and len(state["exports"]) < 2:
                finalize_cooperative_pause(req_after_split, stage=f"after_export:{split}")
                return pause_record

        state["status"] = "frozen"
        save_state()
        atomic_json(
            data / "dataset-selection.json",
            dict(
                plan_sha256=plan["sha256"],
                research_manifest=m,
                selection=state["completed"],
                exports=state["exports"],
                consumed_seconds=budget.elapsed,
                historical_collection_seconds=plan["historical_collection_seconds"],
                training_started=False,
                controller_revision=revision_record,
            ),
        )
        print(json.dumps(dict(status="frozen", exports=state["exports"], seconds=budget.elapsed)), flush=True)
        return dict(
            status="frozen",
            run_id=run_id,
            completed=len(state["completed"]),
            exports=state["exports"],
            consumed_seconds=budget.elapsed,
        )
    finally:
        save_state()
        update_active(state["status"], stage=stage_label)
        lock_handle.close()
        lock_path.unlink(missing_ok=True)
        # Verify lock release, port closure, and state re-readability on pause.
        if pause_record is not None:
            reread = read_json(state_path)
            pause_record["timestamps"]["process_check_at"] = now_iso()
            pause_record["server_port_8000_open"] = bool(port_checker())
            pause_record["writer_lock_released"] = not lock_path.exists()
            pause_record["state_reread_verified"] = (
                reread["status"] == state["status"]
                and len(reread["completed"]) == len(state["completed"])
                and reread["consumed_seconds"] == state["consumed_seconds"]
            )
            pause_record["state_sha256"] = sha(state_path)
            atomic_json(base / "pause.json", pause_record)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Read-only inspection of collection/pause/stop state")
    p_status.add_argument("--base", type=Path, default=DEFAULT_BASE)
    p_status.add_argument("--data", type=Path, default=DEFAULT_DATA)

    p_stop = sub.add_parser("request-stop", help="Write a durable cooperative stop request")
    p_stop.add_argument("--base", type=Path, default=DEFAULT_BASE)
    p_stop.add_argument("--reason", default="user_requested_safe_stop")
    p_stop.add_argument("--run-id", default=None)

    p_resume = sub.add_parser("resume", help="Resume formal BC collection/export with cooperative stop support")
    p_resume.add_argument("--base", type=Path, default=DEFAULT_BASE)
    p_resume.add_argument("--data", type=Path, default=DEFAULT_DATA)
    p_resume.add_argument("--clear-stop-request", action="store_true")
    p_resume.add_argument("--max-conditions", type=int, default=None)

    args = parser.parse_args()
    if args.command == "status":
        print(json.dumps(check_preflight_status(args.base, args.data), indent=2, ensure_ascii=False))
        return 0
    if args.command == "request-stop":
        req = write_stop_request(args.base, reason=args.reason, run_id=args.run_id)
        print(json.dumps(req, indent=2, ensure_ascii=False))
        return 0
    if args.command == "resume":
        result = run_collection(
            base=args.base,
            data=args.data,
            clear_stop_request=args.clear_stop_request,
            max_conditions=args.max_conditions,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result.get("status") in {"frozen", "paused_by_user", "paused_max_conditions"} else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
