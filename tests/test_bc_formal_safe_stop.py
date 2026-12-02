"""Mock-only unit tests for cooperative stop & resume in collect_bc_formal_safe.py.

Uses fake executors, fake clocks, and temporary directories only.
Never runs real battles, servers, or model/optimizer updates.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import uuid

import scripts.collect_bc_formal_safe as safe
from instinct.learning_data import digest
from instinct.research import ROOT, sha
from instinct.research_run import atomic_json


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def make_fixture(tmp: Path, *, initial_completed: int = 166, consumed: float = 1173.0933264999185):
    """Create a minimal 170-condition plan/state fixture matching production structure."""
    base = tmp / "run"
    data = tmp / "data"
    base.mkdir(parents=True)
    train_sched = [dict(id=f"bc_train/c0/T{i:03d}/r1", phase="bc_train", repeat=1) for i in range(140)]
    dev_sched = [dict(id=f"bc_development/c0/D{i:03d}/r1", phase="bc_development", repeat=1) for i in range(30)]
    all_ids = [c["id"] for c in train_sched] + [c["id"] for c in dev_sched]
    reused_ids = all_ids[:4]
    new_ids = all_ids[4:]

    manifest = dict(
        method=dict(limits=dict(
            battle_seconds=600,
            bc_collection_review_seconds=7200,
            new_bc_rl_artifacts_limit_gib=35,
            research_memory_target_gib=16,
            system_available_memory_target_gib=8,
            artifact_total_roots=[],
        )),
        schedule=dict(bc_train=train_sched, bc_development=dev_sched),
        engine=dict(revision="mock"),
        teams=[],
        source_sha256={},
    )
    stages = [dict(phase="bc_train", repeat_one=True, ids=[i for i in new_ids if i.startswith("bc_train")]),
              dict(phase="bc_development", repeat_one=True, ids=[i for i in new_ids if i.startswith("bc_development")])]
    plan = dict(
        version="bc-formal-plan-1",
        manifest=manifest,
        reused={cid: dict(condition_id=cid) for cid in reused_ids},
        stages=stages,
        excluded_duplicates=[],
        reused_source_sha256={},
        historical_collection_seconds=16.531,
        script_sha256=sha(ROOT / "scripts/collect_bc_formal.py"),
    )
    plan["sha256"] = digest(plan)
    atomic_json(base / "plan.json", plan)

    completed = {}
    for idx, cid in enumerate(all_ids[:initial_completed]):
        ep_dir = base / "preexisting" / f"ep-{idx:03d}"
        ep_dir.mkdir(parents=True)
        (ep_dir / "marker.txt").write_text(cid, encoding="utf-8")
        completed[cid] = dict(
            directory=str(ep_dir),
            origin="reused" if idx < 4 else "new",
            rows=10,
            evidence_sha256={},
        )
    state = dict(
        status="paused_by_user",
        plan_sha256=plan["sha256"],
        completed=completed,
        pending=None,
        consumed_seconds=consumed,
        exports={},
        events=[],
    )
    atomic_json(base / "state.json", state)
    return base, data, plan, all_ids


def write_fake_episode(output_base: Path, condition_id: str, *, status: str = "completed", normal: bool = True, reason=None):
    run_dir = output_base / "20261126-000000-mock"
    ep_dir = run_dir / "episode-0001-attempt-1"
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "marker.txt").write_text(condition_id, encoding="utf-8")
    summary = dict(
        status=status,
        planned=1,
        episodes=[dict(condition_id=condition_id, attempt=1, directory=ep_dir.name,
                       normal_completion=normal, quarantined=False, reason=reason)],
    )
    atomic_json(run_dir / "summary.json", summary)
    return run_dir, summary


class FakeShardedBC:
    """Minimal read-only stand-in for ShardedBC verification in mock export tests."""

    def __init__(self, target: Path, schema, *, expected_sha256=None):
        self.path = target
        self.manifest_sha256 = sha(target / "manifest.json")
        if expected_sha256 is not None and self.manifest_sha256 != expected_sha256:
            raise ValueError("manifest mismatch")
        self.manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))

    def __getitem__(self, key):
        if key == "rows":
            return list(range(self.manifest["count"]))
        if key == "sha256":
            return self.manifest["logical_sha256"]
        if key == "sources":
            return self.manifest["metadata"]["sources"]
        return self.manifest["metadata"][key]


def make_fake_export(base: Path, clock: FakeClock, *, stop_during_split: str | None = None, stop_at_row: int = 2):
    calls = []

    def fake_export(manifest, directories, split, target, *, schema, check_stop, artifact_root, limit_bytes, storage_limits):
        calls.append(split)
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.parent / f".{target.name}.{uuid.uuid4().hex}.pending"
        pending.mkdir(parents=True, exist_ok=False)
        part = pending / "part-00000.zrec"
        phase = "bc_train" if split == "train" else "bc_development"
        sources = [dict(condition_id=c["id"]) for c in manifest["schedule"][phase]]
        with part.open("wb") as handle:
            for r in range(5):
                clock.advance(0.5)
                if stop_during_split == split and r == stop_at_row:
                    safe.write_stop_request(base, reason="stop_during_export")
                req = check_stop()
                if req is not None:
                    raise safe.CooperativeStopDuringExport(split, pending, r, req)
                handle.write(f"row-{r}\n".encode())
        # Atomic publication
        manifest_obj = dict(
            format="bc-shards-1",
            count=5,
            logical_sha256=digest(dict(split=split, count=5)),
            validator="mock-validator",
            metadata=dict(split=split, fingerprint="mock-fp", sources=sources),
        )
        atomic_json(pending / "manifest.json", manifest_obj)
        pending.rename(target)
        return target

    return fake_export, calls


class CooperativeStopTests(unittest.TestCase):
    def setUp(self):
        self.orig_sharded = safe.ShardedBC
        safe.ShardedBC = FakeShardedBC

    def tearDown(self):
        safe.ShardedBC = self.orig_sharded

    def test_1_stop_during_battle_completes_audit_and_blocks_next(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=167)
            clock = FakeClock()
            called = []

            def fake_exec(*, phase, battle_ids, purpose, output_base, consumed_seconds, check_stop):
                cid = battle_ids[0]
                called.append(cid)
                clock.advance(12.5)
                # Stop request arrives mid-battle
                safe.write_stop_request(base, reason="stop_mid_battle")
                return write_fake_episode(output_base, cid)

            res = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=fake_exec, attach_reader_fn=lambda d, c: 15,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res["status"], "paused_by_user")
            self.assertEqual(len(called), 1)
            self.assertIsNone(res["pending"])
            self.assertTrue(res["writer_lock_released"])
            self.assertTrue(res["state_reread_verified"])
            self.assertFalse(res["server_port_8000_open"])
            self.assertAlmostEqual(res["consumed_seconds"], 1173.0933264999185 + 12.5, places=6)
            state = safe.read_json(base / "state.json")
            self.assertEqual(len(state["completed"]), 168)
            self.assertEqual(state["status"], "paused_by_user")

    def test_2_stop_during_audit_and_save_blocks_next(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=167)
            clock = FakeClock()
            called = []

            def fake_exec(*, phase, battle_ids, purpose, output_base, consumed_seconds, check_stop):
                cid = battle_ids[0]
                called.append(cid)
                clock.advance(5.0)
                return write_fake_episode(output_base, cid)

            def fake_reader(directory, condition):
                # Stop request arrives during post-battle audit
                safe.write_stop_request(base, reason="stop_during_audit")
                clock.advance(1.0)
                return 22

            res = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=fake_exec, attach_reader_fn=fake_reader,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res["status"], "paused_by_user")
            self.assertEqual(len(called), 1)
            self.assertEqual(res["completed"], 168)
            self.assertIsNone(res["pending"])

    def test_3_stop_between_battles_and_duplicate_request(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=167)
            clock = FakeClock()
            called = []

            def fake_exec(*, phase, battle_ids, purpose, output_base, consumed_seconds, check_stop):
                cid = battle_ids[0]
                called.append(cid)
                clock.advance(4.0)
                return write_fake_episode(output_base, cid)

            # Request stop twice before starting (also tests duplicate stop request idempotency)
            req1 = safe.write_stop_request(base, reason="first_stop")
            req2 = safe.write_stop_request(base, reason="second_stop")
            self.assertEqual(req1["request_id"], req2["request_id"])
            self.assertEqual(req2["duplicate_count"], 1)

            # Without --clear-stop-request, resume refuses to start new work
            refused = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=fake_exec, attach_reader_fn=lambda d, c: 10,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(refused["status"], "refused_pending_stop_request")
            self.assertEqual(called, [])

            # Now clear stop request and run 1 condition, then pause via stop between battles
            def exec_then_stop_after_first(*, phase, battle_ids, purpose, output_base, consumed_seconds, check_stop):
                cid = battle_ids[0]
                called.append(cid)
                clock.advance(4.0)
                return write_fake_episode(output_base, cid)

            def reader_triggers_after_first(directory, condition):
                if len(called) == 1:
                    safe.write_stop_request(base, reason="between_1_and_2")
                    safe.write_stop_request(base, reason="between_1_and_2_dup")
                return 10

            res = safe.run_collection(
                base=base, data=data, root=Path(td),
                clear_stop_request=True,
                execute_fn=exec_then_stop_after_first, attach_reader_fn=reader_triggers_after_first,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res["status"], "paused_by_user")
            self.assertEqual(len(called), 1)
            self.assertEqual(res["stop_request"]["duplicate_count"], 1)
            history = [json.loads(l) for l in (base / "stop-request-history.jsonl").read_text(encoding="utf-8").splitlines()]
            events = [h["event"] for h in history]
            self.assertIn("stop_cleared_for_resume", events)
            self.assertIn("duplicate_stop_request", events)
            self.assertIn("stop_acknowledged", events)

    def test_4_stop_before_retry_blocks_attempt_2_and_preserves_pending(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=169)
            clock = FakeClock()
            attempts = []

            def fake_exec_with_retry(*, phase, battle_ids, purpose, output_base, consumed_seconds, check_stop):
                cid = battle_ids[0]
                attempts.append((cid, 1))
                clock.advance(3.0)
                # Attempt 1 fails with transient_connection, and stop request is present before retry
                safe.write_stop_request(base, reason="stop_before_retry")
                if check_stop() is None:
                    attempts.append((cid, 2))
                    return write_fake_episode(output_base, cid)
                return write_fake_episode(output_base, cid, status="halted_for_review", normal=False, reason="transient_connection")

            res = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=fake_exec_with_retry, attach_reader_fn=lambda d, c: 10,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(attempts, [(attempts[0][0], 1)])
            self.assertEqual(res["status"], "paused_with_unresolved_pending")
            self.assertIsNotNone(res["pending"])
            state = safe.read_json(base / "state.json")
            self.assertEqual(len(state["completed"]), 169)
            self.assertIsNotNone(state["pending"])

    def test_5_stop_before_export_and_during_export_then_resume_to_frozen(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=170)
            clock = FakeClock()

            # 5a: Stop BEFORE export (pending stop request before entering export)
            safe.write_stop_request(base, reason="stop_before_export")
            exp0, calls0 = make_fake_export(base, clock)
            res0 = safe.run_collection(
                base=base, data=data, root=Path(td),
                export_fn=exp0, clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res0["status"], "refused_pending_stop_request")
            self.assertEqual(calls0, [])

            # 5b: Clear stop request, then stop DURING train export -> .pending preserved, NOT marked frozen
            exp1, calls1 = make_fake_export(base, clock, stop_during_split="train", stop_at_row=2)
            res1 = safe.run_collection(
                base=base, data=data, root=Path(td),
                clear_stop_request=True,
                export_fn=exp1, clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res1["status"], "paused_by_user")
            self.assertEqual(calls1, ["train"])
            self.assertFalse((data / "train").exists())
            self.assertIsNotNone(res1["partial_export_pending"])
            pending_dir = Path(td) / res1["partial_export_pending"]["pending_dir"]
            self.assertTrue(pending_dir.exists())
            self.assertFalse(res1["partial_export_pending"]["published"])
            state1 = safe.read_json(base / "state.json")
            self.assertEqual(state1["exports"], {})
            consumed_after_pause = state1["consumed_seconds"]
            self.assertGreater(consumed_after_pause, 1173.0933264999185)

            # 5c: Resume cleanly -> train & development published, previous .pending still preserved,
            # no completed condition re-executed, cumulative budget preserved
            exec_called = []
            exp2, calls2 = make_fake_export(base, clock, stop_during_split=None)
            res2 = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=lambda **kw: exec_called.append(kw),
                export_fn=exp2, clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res2["status"], "frozen")
            self.assertEqual(exec_called, [])
            self.assertEqual(calls2, ["train", "development"])
            self.assertTrue((data / "train/manifest.json").exists())
            self.assertTrue((data / "development/manifest.json").exists())
            self.assertTrue((data / "dataset-selection.json").exists())
            self.assertTrue(pending_dir.exists())  # Earlier .pending preserved, not silently deleted
            self.assertGreater(res2["consumed_seconds"], consumed_after_pause)

    def test_6_resume_after_battle_pause_no_duplicate_and_budget_monotonic(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=168)
            clock = FakeClock()
            executed = []

            def fake_exec(*, phase, battle_ids, purpose, output_base, consumed_seconds, check_stop):
                cid = battle_ids[0]
                executed.append(cid)
                clock.advance(10.0)
                if len(executed) == 1:
                    safe.write_stop_request(base, reason="pause_after_1")
                return write_fake_episode(output_base, cid)

            res1 = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=fake_exec, attach_reader_fn=lambda d, c: 12,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res1["status"], "paused_by_user")
            self.assertEqual(len(executed), 1)
            c1 = res1["consumed_seconds"]

            # Resume: finishes remaining 1 battle and exports both splits; never re-runs executed[0]
            exp, _ = make_fake_export(base, clock)
            res2 = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=fake_exec, export_fn=exp, attach_reader_fn=lambda d, c: 12,
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res2["status"], "frozen")
            self.assertEqual(len(executed), 2)
            self.assertEqual(len(set(executed)), 2)
            self.assertGreater(res2["consumed_seconds"], c1)

    def test_7_budget_exhausted_blocks_new_battle(self):
        with tempfile.TemporaryDirectory() as td:
            base, data, _, _ = make_fixture(Path(td), initial_completed=169, consumed=7200.5)
            clock = FakeClock()
            called = []
            res = safe.run_collection(
                base=base, data=data, root=Path(td),
                execute_fn=lambda **kw: called.append(kw),
                clock=clock, port_checker=lambda: False,
                verify_sources=False, verify_completed_evidence=False,
            )
            self.assertEqual(res["status"], "budget_exhausted")
            self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
