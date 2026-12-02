"""Request state, accepted evidence, independent watchdog and budget boundaries."""

import asyncio
import copy
import json
import logging
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, PropertyMock, patch

from poke_env.battle import Battle
from poke_env.player import SimpleHeuristicsPlayer

from instinct.arena import RecordedHeuristics
from instinct.control import rows
from instinct.lifecycle import error_kind, reconcile
from instinct.records import Recorder, write_json
from instinct.research import ROOT, build_manifest
from instinct.research_run import Budget, can_retry, check_episode, select_conditions, settings_for, supervise, terminal_turns_match


def request():
    stats = dict(atk=100, spa=100, spd=100, spe=100)
    stats["def"] = 100
    return dict(rqid=2, active=[dict(moves=[dict(move="Surf", id="surf", pp=10, maxpp=24,
                                                target="allAdjacent", disabled=False)])],
                side=dict(name="Tester", id="p1", pokemon=[
                    dict(ident="p1: Starmie", details="Starmie", condition="100/100", active=True,
                         stats=stats, moves=["surf"], baseAbility="naturalcure", item=""),
                    dict(ident="p1: Pikachu", details="Pikachu, M", condition="100/100", active=False,
                         stats=stats, moves=["thunderbolt"], baseAbility="static", item="leftovers")]))


class ClientLifecycleChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "work")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.recorder = Recorder(self.root)
        self.fatal = asyncio.get_running_loop().create_future()
        self.player = RecordedHeuristics(recorder=self.recorder, player_id="p1", fatal=self.fatal,
                                         max_turns=1000, research_lifecycle=True, battle_format="gen4ou",
                                         start_listening=False, loop=asyncio.get_running_loop())
        self.battle = Battle("battle-gen4ou-probe", "Tester", logging.getLogger("lifecycle-test"), gen=4)
        self.player._battles[self.battle.battle_tag] = self.battle
        self.player.ps_client.send_message = AsyncMock()
        self.req = request()

    async def frame(self, *messages):
        await self.player._handle_battle_message([[">" + self.battle.battle_tag], *messages])

    async def send_request(self, req=None):
        await self.frame(["", "request", json.dumps(self.req if req is None else req)])

    async def test_policy_selection_duplicate_wait_and_forced_do_not_consume_extra_rng(self):
        with patch.object(SimpleHeuristicsPlayer, "choose_move", side_effect=lambda b: b.valid_orders[-1]) as policy:
            await self.send_request()
            self.assertEqual(policy.call_count, 1)
            await self.send_request()
            self.assertEqual(policy.call_count, 1)
            waiting = dict(self.req, wait=True, rqid=3)
            await self.send_request(waiting)
            self.assertEqual(policy.call_count, 1)
            forced = copy.deepcopy(self.req)
            forced.pop("active")
            forced.update(rqid=4, forceSwitch=[True])
            forced["side"]["pokemon"][0]["condition"] = "0 fnt"
            before = self.player.policy_rng.getstate()
            await self.send_request(forced)
            self.assertEqual(policy.call_count, 1)
            self.assertEqual(before, self.player.policy_rng.getstate())
        self.assertFalse(self.fatal.done())
        decisions = rows(self.root, "decisions.jsonl")
        self.assertEqual([d["kind"] for d in decisions], ["selected", "forced"])
        self.assertEqual(decisions[1]["policy_call_ns"], 0)
        self.assertEqual(self.player.ps_client.send_message.await_count, 2)
        self.assertTrue(self.player.ps_client.send_message.await_args_list[0].args[0].endswith("|2"))

    async def test_public_update_reselection_links_new_observation_and_never_uses_random_default(self):
        with patch.object(SimpleHeuristicsPlayer, "choose_move", side_effect=lambda b: b.valid_orders[-1]), \
                patch.object(self.player, "choose_default_move", side_effect=AssertionError("No fallback")):
            await self.send_request()
            original = self.player.latest[self.battle.battle_tag]
            await self.frame(["", "error", "[Unavailable choice] Can't switch: The active Pokémon is trapped"])
            self.assertFalse(self.fatal.done())
            self.assertEqual(self.player.ps_client.send_message.await_count, 1)
            update = copy.deepcopy(self.req)
            update.update(rqid=3, update=True)
            update["active"][0]["trapped"] = True
            await self.send_request(update)
        self.assertFalse(self.fatal.done())
        observations = rows(self.root, "observations.jsonl")
        self.assertEqual(len(observations), 2)
        self.assertEqual(observations[1]["retry_of"], original)
        self.assertNotEqual(observations[0]["request_id"], observations[1]["request_id"])
        self.assertTrue(observations[1]["observation"]["trapped"])
        self.assertEqual(observations[1]["observation"]["available_switches"], [])
        self.assertEqual(rows(self.root, "decisions.jsonl")[1]["kind"], "forced")

    async def test_later_event_cannot_enter_request_snapshot_and_null_is_not_a_request(self):
        with patch.object(SimpleHeuristicsPlayer, "choose_move", side_effect=lambda b: b.valid_orders[-1]):
            await self.frame(["", "switch", "p2a: Gyarados", "Gyarados, M", "100/100"],
                             ["", "request", json.dumps(self.req)], ["", "-item", "p2a: Gyarados", "Choice Band"])
        observed = rows(self.root, "observations.jsonl")[0]["observation"]
        self.assertEqual(observed["opponent_team"]["p2: Gyarados"]["item"]["status"], "unknown")
        await self.frame(["", "request", "null"])
        self.assertFalse(self.fatal.done())
        self.assertEqual(len(rows(self.root, "observations.jsonl")), 1)

    async def test_warning_is_nonfatal_but_unknown_bigerror_and_invalid_command_stop(self):
        await self.frame(["", "bigerror", "You will auto-tie if the battle doesn't end in 500 turns (on turn 1000)."])
        self.assertFalse(self.fatal.done())
        await self.frame(["", "bigerror", "The simulator process crashed. We've been notified and will fix this ASAP."])
        self.assertTrue(self.fatal.done())
        self.assertIsInstance(self.fatal.result(), RuntimeError)
        self.assertEqual(error_kind(["", "error", "[Invalid choice] Unrecognized choice: nonsense"]), "implementation_error")
        self.assertEqual(error_kind(["", "error", "[Invalid choice] Sorry, too late to make a different move; the next turn has already started"]), "stale_request")

    async def test_zero_candidates_and_non_candidate_output_halt(self):
        self.battle.parse_request(self.req)
        with patch.object(Battle, "valid_orders", new_callable=PropertyMock, return_value=[]):
            with self.assertRaisesRegex(ValueError, "zero candidates"):
                self.player.choose_move(self.battle)
        self.battle.parse_request(self.req)
        with patch.object(SimpleHeuristicsPlayer, "choose_move", return_value=self.player.choose_default_move()):
            with self.assertRaisesRegex(ValueError, "non-candidate"):
                self.player.choose_move(self.battle)

    async def test_explicit_draw_and_terminal_guard_no_unknown_outcome_default(self):
        with self.assertRaisesRegex(ValueError, "explicit"):
            self.player._battle_finished_callback(self.battle)
        self.battle.tied()
        self.player.lifecycle.terminals[self.battle.battle_tag] = dict(kind="tie", received_monotonic=time.monotonic())
        self.player.lifecycle.turn_limit_draw.add(self.battle.battle_tag)
        self.player._battle_finished_callback(self.battle)
        result = rows(self.root, "results.jsonl")[0]
        self.assertEqual(result["outcome"], "tie")
        self.assertEqual(result["termination_reason"], "engine_turn_limit_draw")
        await self.send_request()
        self.assertEqual(self.player.ps_client.send_message.await_count, 0)


class SupervisorChecks(unittest.TestCase):
    def test_engine_internal_1001_draw_and_public_1000_are_only_a_documented_exception(self):
        terminal = dict(turns=1000, outcome="tie", termination_reason="engine_turn_limit_draw")
        self.assertTrue(terminal_turns_match(terminal, dict(turns=1001)))
        self.assertFalse(terminal_turns_match(dict(terminal, termination_reason="normal_draw"), dict(turns=1001)))
        self.assertFalse(terminal_turns_match(dict(terminal, outcome="win"), dict(turns=1001)))
        self.assertFalse(terminal_turns_match(terminal, dict(turns=1002)))

    def test_budget_boundary_active_battle_keeps_deadline_and_retry_is_bounded(self):
        now = [0.0]
        budget = Budget(7200, consumed=7199, clock=lambda: now[0])
        self.assertTrue(can_retry("transient_connection", 1, budget))
        self.assertFalse(can_retry("transient_connection", 2, budget))
        self.assertFalse(can_retry("battle_timeout", 1, budget))
        now[0] = 1
        self.assertFalse(budget.allow_new())
        self.assertFalse(can_retry("transient_connection", 1, budget))
        restored = Budget(7200, consumed=budget.state()["consumed_seconds"], clock=lambda: now[0])
        self.assertFalse(restored.allow_new())
        class Process:
            stopped = False
            def poll(self): return 1 if self.stopped else None
            def terminate(self): self.stopped = True
            def wait(self, timeout): return 1
        process = Process()
        stop = supervise(process, 3, budget, clock=lambda: now[0], sleep=lambda amount: now.__setitem__(0, now[0] + amount))
        self.assertEqual(stop, "battle_timeout")
        self.assertGreaterEqual(now[0], 3)
        self.assertLess(now[0], 3.1)

    def test_external_watchdog_stops_a_synchronously_blocked_worker(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        started = time.monotonic()
        result = supervise(process, started + 0.15, Budget(7200))
        self.assertEqual(result, "battle_timeout")
        self.assertIsNotNone(process.poll())
        self.assertLess(time.monotonic() - started, 3)

    def test_on_time_terminal_marker_allows_bounded_cleanup_without_extending_battle(self):
        now = [0.95]
        class Process:
            def poll(self): return 0 if now[0] >= 1.2 else None
            def terminate(self): raise AssertionError("Completed on time; cleanup should finish")
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as directory:
            marker = Path(directory) / "normal-result.json"
            write_json(marker, dict(completed_monotonic=0.9))
            result = supervise(Process(), 1.0, Budget(1, consumed=0.9, clock=lambda: now[0]),
                               completion_path=marker, clock=lambda: now[0],
                               sleep=lambda amount: now.__setitem__(0, now[0] + amount))
            self.assertEqual(result, "worker_exited")
            self.assertGreater(now[0], 1.0)

    def test_only_explicit_nonfinal_conditions_and_exact_manifest_seeds(self):
        manifest = build_manifest(verify_runtime=False)
        condition = manifest["schedule"]["bc_train"][0]
        self.assertEqual(select_conditions(manifest, "bc_train", [condition["id"]]), [condition])
        for phase, ids in (("final", [condition["id"]]), ("bc_train", []),
                           ("bc_train", [condition["id"], condition["id"]]), ("bc_development", [condition["id"]])):
            with self.assertRaises(ValueError):
                select_conditions(manifest, phase, ids)
        settings = settings_for(manifest, condition, 123.0)
        self.assertEqual(settings["battle"]["max_turns"], 1000)
        self.assertEqual(settings["battle"]["timeout_seconds"], 600)
        self.assertEqual(settings["engine_seeds"], [condition["seeds"]["engine"]])
        self.assertEqual(settings["policy_seeds"][0]["p2"], condition["seeds"]["p2_policy"])
        self.assertTrue(settings["research_lifecycle"])


class AcceptanceChecks(unittest.TestCase):
    def test_sent_is_not_acceptance_rejected_choices_and_partial_episodes_stay_distinct(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as directory:
            root = Path(directory)
            rec = Recorder(root)
            (root / "engine").mkdir()
            write_json(root / "config.resolved.json", dict(engine_seeds=[[1, 2, 3, 4]]))
            for number, command in enumerate(["/choose move surf", "/choose move recover", "/choose move surf"], 1):
                ident = f"p1-{number}"
                rec.emit("observations.jsonl", "observation", player="p1", battle_id="b", decision_id=ident,
                         request_id=number,
                         observation=dict(legal_actions=["/choose move surf", "/choose move recover"]))
                rec.emit("decisions.jsonl", "selected", player="p1", battle_id="b", decision_id=ident,
                         request_id=number, retry_of="p1-2" if number == 3 else None, action=command)
                rec.emit("lifecycle.jsonl", "sent", player="p1", battle_id="b", decision_id=ident, message=f"{command}|{number}")
                rec.emit("protocol-p1.jsonl", "send_attempt", player="p1", battle_id="b", decision_id=ident,
                         message=f"b|{command}|{number}")
                if number < 3:
                    rec.emit("engine/events.jsonl", "engine_choice", player="p1", input=command.removeprefix("/choose "),
                             accepted=number == 1, seed="1,2,3,4")
                if number == 2:
                    rec.emit("lifecycle.jsonl", "rejected", player="p1", battle_id="b", decision_id=ident)
            result = reconcile(root)
            self.assertEqual(result["status"], "passed")
            self.assertEqual([d["status"] for d in result["decisions"]], ["accepted", "rejected", "unconfirmed"])
            self.assertEqual([d["bc_candidate"] for d in result["decisions"]], [True, False, False])
            self.assertFalse(any(d["rl_candidate"] for d in result["decisions"]))
            self.assertEqual(result["decisions"][0]["next_decision_id"], "p1-2")
            self.assertEqual(result["decisions"][1]["next_decision_id"], "p1-3")
            partial = check_episode(root, dict(seeds=dict(engine=[1, 2, 3, 4])), "battle_timeout")
            self.assertFalse(partial["normal_completion"])
            self.assertEqual([d["bc_eligible"] for d in partial["decisions"]], [True, False, False])
            self.assertFalse(any(d["rl_eligible"] for d in partial["decisions"]))
            suspect = check_episode(root, dict(seeds=dict(engine=[1, 2, 3, 4])), "implementation_error")
            self.assertTrue(suspect["quarantined"])
            self.assertFalse(any(d["bc_eligible"] for d in suspect["decisions"]))
            rec.emit("results.jsonl", "battle_finished", player="p1", battle_id="b", outcome="win")
            completed = reconcile(root)
            self.assertFalse(completed["decisions"][1]["bc_candidate"])
            self.assertTrue(completed["decisions"][1]["rl_candidate"])
            # A changed command breaks raw/engine evidence rather than silently relabeling.
            data = (root / "lifecycle.jsonl").read_text(encoding="utf-8").replace("recover|2", "surf|2")
            (root / "lifecycle.jsonl").write_text(data, encoding="utf-8")
            self.assertEqual(reconcile(root)["status"], "failed")


if __name__ == "__main__":
    unittest.main()
