"""Boundary checks for config, visibility, durable failures and record integrity."""

import asyncio
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from poke_env.battle import Pokemon

from instinct.arena import ProtocolLog, RecordedTeacher, RecordedPolicy
from instinct.control import ROOT, audit, load_settings, rows, run
from instinct.records import Recorder, pokemon_snapshot, write_json


class ConfigChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "work")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = json.loads((ROOT / "config/battles/rules-check.json").read_text())
        for p in self.config["players"].values():
            p["team_file"] = str(ROOT / "fixtures/teams/smoke-a.txt")

    def save(self):
        path = self.root / "config.json"
        write_json(path, self.config)
        return path

    def test_relative_team_paths_are_relative_to_config(self):
        (self.root / "team.txt").write_text("fixture")
        self.config["players"]["p1"]["team_file"] = "team.txt"
        result = load_settings(self.save())
        self.assertEqual(result["players"]["p1"]["team_file"], str(self.root / "team.txt"))

    def test_unknown_option_does_not_silently_change_experiment(self):
        self.config["engine_seed"] = [1, 2, 3, 4]
        with self.assertRaises(ValueError):
            load_settings(self.save())

    def test_engine_seed_schedule_rejects_bad_length_bool_and_range(self):
        for seeds in ([[1, 2, 3, 4]], [[1, 2, True, 4]] * 3, [[1, 2, 3, 65536]] * 3):
            self.config["engine_seeds"] = seeds
            with self.assertRaises(ValueError):
                load_settings(self.save())

    def test_invalid_timeout_count_and_ai_are_rejected(self):
        for field, value in (("count", True), ("count", 0), ("timeout_seconds", float("inf"))):
            original = self.config["battle"][field]
            self.config["battle"][field] = value
            # Infinity cannot be written by our own strict writer; emulate an external file.
            path = self.root / "config.json"
            path.write_text(json.dumps(self.config))
            with self.assertRaises(ValueError):
                load_settings(path)
            self.config["battle"][field] = original
        self.config["players"]["p1"]["ai"] = "not_registered"
        with self.assertRaises(ValueError):
            load_settings(self.save())

    def test_startup_failure_still_has_final_summary_and_config(self):
        with patch("instinct.control.command", side_effect=RuntimeError("server missing")):
            output, result = run(self.save(), output_base=self.root / "runs")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(json.loads((output / "summary.json").read_text())["error"], "server missing")
        self.assertTrue((output / "config.resolved.json").exists())
        self.assertEqual(rows(output, "control.jsonl")[-1]["kind"], "run_end")


class VisibilityChecks(unittest.TestCase):
    def test_opponent_does_not_export_exact_hp_or_private_stats(self):
        mon = Pokemon(gen=4, species="swampert")
        snapshot = pokemon_snapshot(mon, False)
        self.assertNotIn("current_hp", snapshot)
        self.assertNotIn("max_hp", snapshot)
        self.assertNotIn("stats", snapshot)
        self.assertEqual(snapshot["moves"], [])
        self.assertEqual(snapshot["item"], dict(status="unknown", value=None, evidence=None))
        mon.item = None
        self.assertEqual(pokemon_snapshot(mon, False)["item"]["status"], "none")
        mon.item = "leftovers"
        self.assertEqual(pokemon_snapshot(mon, False)["item"]["value"], "leftovers")


class RecordChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "work")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.recorder = Recorder(self.root)

    async def test_protocol_captures_raw_message_and_selection_link(self):
        fatal = asyncio.get_running_loop().create_future()
        handler = ProtocolLog(self.recorder, "p1", fatal, {"battle-gen4ou-1": "p1-1"})
        message = "battle-gen4ou-1|/choose move surf"
        handler.emit(logging.LogRecord("test", logging.INFO, "", 0, ">>> %s", (message,), None))
        row = rows(self.root, "protocol-p1.jsonl")[0]
        self.assertEqual(row["message"], message)
        self.assertEqual(row["decision_id"], "p1-1")
        self.assertEqual(row["battle_id"], "battle-gen4ou-1")

    async def test_server_rejection_is_preserved_and_stops_policy(self):
        fatal = asyncio.get_running_loop().create_future()
        player = RecordedTeacher(recorder=self.recorder, player_id="p1", fatal=fatal,
                                 max_turns=300, battle_format="gen4ou", start_listening=False,
                                 loop=asyncio.get_running_loop())
        player.latest["battle-gen4ou-1"] = "p1-1"
        await player._handle_battle_message([[">battle-gen4ou-1"],
                                            ["", "error", "[Invalid choice] test"]])
        self.assertTrue(fatal.done())
        rejection = rows(self.root, "decisions.jsonl")[0]
        self.assertEqual(rejection["kind"], "rejected")
        self.assertEqual(rejection["decision_id"], "p1-1")

    async def test_request_cannot_see_a_later_event_in_same_batch(self):
        class Stub:
            def __init__(self, **kwargs):
                self.at_request = None

            async def _handle_battle_message(self, messages):
                if messages[1][1] == "request":
                    self.at_request = self.knowledge["battle-gen4ou-1"].mons["p2: Gyarados"].get("item")

        class Probe(RecordedPolicy, Stub):
            pass

        fatal = asyncio.get_running_loop().create_future()
        probe = Probe(recorder=self.recorder, player_id="p1", fatal=fatal, max_turns=300)
        await probe._handle_battle_message([[">battle-gen4ou-1"],
                                           ["", "switch", "p2a: Gyarados", "Gyarados, M", "100/100"],
                                           ["", "request", "{}"],
                                           ["", "-item", "p2a: Gyarados", "Choice Band"]])
        self.assertFalse(fatal.done())
        self.assertIsNone(probe.at_request)
        self.assertEqual(probe.knowledge["battle-gen4ou-1"].mons["p2: Gyarados"]["item"]["value"], "choiceband")

    async def test_audit_detects_corrupt_action_and_missing_send(self):
        write_json(self.root / "config.resolved.json", {"battle": {"count": 1}})
        (self.root / "replays").mkdir()
        for side, outcome in (("p1", "win"), ("p2", "loss")):
            (self.root / "replays" / f"{side}.html").write_text("fixture")
            batch = self.recorder.emit(f"protocol-{side}.jsonl", "battle_batch", battle_id="b", player=side)
            self.recorder.emit(f"protocol-{side}.jsonl", "received", battle_id="b", player=side, message="|win|Alice")
            self.recorder.emit(f"protocol-{side}.jsonl", "send_attempt", battle_id="b", player=side,
                               message="b|/choose move surf", decision_id=side)
            self.recorder.emit("observations.jsonl", "observation", battle_id="b", player=side,
                               decision_id=side, batch_sequence=batch,
                               observation={"legal_actions": ["/choose move surf"]})
            self.recorder.emit("decisions.jsonl", "selected", battle_id="b", player=side,
                               decision_id=side, action="/choose move surf", forced_switch=False)
            self.recorder.emit("results.jsonl", "battle_finished", battle_id="b", player=side, outcome=outcome, turns=1)
        self.assertEqual(audit(self.root)["status"], "passed")
        write_json(self.root / "config.resolved.json", {"battle": {"count": 1}, "engine_seeds": [[1, 2, 3, 4]]})
        (self.root / "engine").mkdir()
        write_json(self.root / "engine/plan.json", {"players": ["Alice", "Bob"]})
        proof = dict(index=1, battle_id="b", verified=True, engine_seed="1,2,3,4", input_start_seed="1,2,3,4",
                     input_log=['>start {"seed":"1,2,3,4"}'], winner="Alice", turns=1)
        write_json(self.root / "engine/battle-proof.json", proof)
        self.assertEqual(audit(self.root)["engine_seed_checks"], 1)
        proof["input_log"] = ['>start {"seed":"9,9,9,9"}']
        write_json(self.root / "engine/battle-proof.json", proof)
        self.assertTrue(any("seed verification" in e for e in audit(self.root)["errors"]))
        proof["input_log"] = ['>start {"seed":"1,2,3,4"}']
        write_json(self.root / "engine/battle-proof.json", proof)
        path = self.root / "decisions.jsonl"
        path.write_text(path.read_text().replace("/choose move surf", "/choose move tackle"))
        result = audit(self.root)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("non-candidate" in error for error in result["errors"]))
        self.assertTrue(any("send attempt" in error for error in result["errors"]))
