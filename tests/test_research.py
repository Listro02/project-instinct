"""Research-only manifest: splits, role balance, stable seeds and drift rejection."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from instinct.research import (ROOT, DEFAULT, SPLITS, build_manifest, check_teams, derive_seed,
                               pinned, read, schedules, sha, validate_schedule)


class ResearchManifestChecks(unittest.TestCase):
    def test_full_profile_connects_adopted_components_and_never_runs(self):
        with patch("instinct.research.subprocess.check_output", side_effect=AssertionError("runtime skipped")):
            manifest = build_manifest(verify_runtime=False)
        self.assertEqual(manifest["status"], "CONFIGURATION_VALIDATED_NOT_EXECUTABLE")
        self.assertEqual(manifest["counts"]["rl_training_battles_max"], 280)
        self.assertEqual(manifest["method"]["rl"]["gamma"], 1)
        self.assertFalse(manifest["method"]["input"]["position_encoding"])
        self.assertEqual(len(manifest["teams"]), 16)
        self.assertEqual(manifest, build_manifest(verify_runtime=False))

    def test_all_schedules_roles_checkpoint_chain_and_final_exclusion(self):
        schedule = schedules(20261124)
        self.assertEqual(len(schedule["bc_train"]), 140)
        self.assertEqual(len(schedule["bc_development"]), 30)
        self.assertEqual(len(schedule["rl_batches"]), 35)
        self.assertEqual(len([e for e in schedule["rl_events"] if e["kind"] == "evaluate"]), 6)
        self.assertEqual(len(schedule["development_combat"]), 24)
        for index in range(7):
            batch = schedule["rl_batches"][index]
            for side in ("p1", "p2"):
                self.assertEqual({g[side]["team"] for g in batch["battles"]}, set(SPLITS["train"]))
        # Deliberately contaminate a BC condition without changing its count.
        bad = copy.deepcopy(schedule)
        bad["bc_train"][0]["p1"]["team"] = SPLITS["final"][0]
        with self.assertRaises(ValueError):
            validate_schedule(bad)
        bad = copy.deepcopy(schedule)
        bad["bc_train"][1] = copy.deepcopy(bad["bc_train"][0])
        with self.assertRaises(ValueError):
            validate_schedule(bad)
        bad = copy.deepcopy(schedule)
        bad["rl_batches"][1]["checkpoint_in"] = "bc-selected"
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            validate_schedule(bad)

    def test_training_cycles_change_seeds_evaluation_reuses_one_condition_set(self):
        schedule = schedules(20261124)
        a = schedule["rl_batches"][0]["battles"][0]
        b = schedule["rl_batches"][7]["battles"][0]
        self.assertEqual(a["p1"], b["p1"])
        self.assertEqual(a["p2"], b["p2"])
        self.assertNotEqual(a["seeds"], b["seeds"])
        self.assertEqual(schedule, schedules(20261124))
        self.assertNotEqual(schedule["bc_train"][0]["seeds"], schedules(20261125)["bc_train"][0]["seeds"])
        self.assertEqual({e["conditions"] for e in schedule["rl_events"] if e["kind"] == "evaluate"}, {"development_combat"})
        self.assertTrue(all(g["seeds"]["p1_policy"] is None for g in schedule["development_combat"]))
        # Stable golden vector across interpreter hash randomization.
        expected = derive_seed(20261124, "engine", "rl_train", 1, "T01", "T26", 1, engine=True)
        code = "from instinct.research import derive_seed; print(derive_seed(20261124,'engine','rl_train',1,'T01','T26',1,engine=True))"
        observed = subprocess.check_output([sys.executable, "-c", code], cwd=ROOT, text=True)
        self.assertEqual(json.loads(observed), expected)
        self.assertNotEqual(derive_seed(1, "teacher", "a/b", "c"), derive_seed(1, "teacher", "a", "b/c"))

    def test_component_hash_and_version_drift_fail(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as directory:
            root = Path(directory)
            path = root / "component.json"
            path.write_text('{"version":"v1"}', encoding="utf-8")
            pin = dict(path="component.json", sha256=sha(path), version_key="version", version="v2")
            with self.assertRaisesRegex(ValueError, "Version"):
                pinned(root, pin)
            pin["version"] = "v1"
            path.write_text('{"version":"v1", "changed":true}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                pinned(root, pin)

    def test_team_split_lead_and_source_bytes_fail_closed(self):
        registry = read(ROOT / "config/research/teams-v1.json")
        for field, value in (("split", "final"), ("lead_slot", 2), ("sha256", "0" * 64),
                             ("ordered_set_headers", [])):
            bad = copy.deepcopy(registry)
            bad["teams"][0][field] = value
            with self.assertRaises(ValueError):
                check_teams(ROOT, bad)

    def test_legacy_modified_teacher_unknown_options_and_boolean_seed_rejected(self):
        for mutate in (
            lambda c: c["teacher"].update(alias="deterministic_heuristics"),
            lambda c: c.update(execute=True),
            lambda c: c["seed"].update(root=True),
        ):
            config = read(ROOT / DEFAULT)
            mutate(config)
            with tempfile.TemporaryDirectory(dir=ROOT / "work") as directory:
                path = Path(directory) / "config.json"
                path.write_text(json.dumps(config), encoding="utf-8")
                with self.assertRaises(ValueError):
                    build_manifest(path, verify_runtime=False)


if __name__ == "__main__":
    unittest.main()
