"""Real poke-env parsing against public events and authoritative own requests."""

import copy
import json
import logging
import unittest

from poke_env.battle import Battle

from instinct.records import observation
from instinct.visibility import Knowledge, observation_errors


class ObservationContracts(unittest.TestCase):
    def setUp(self):
        self.battle = Battle("battle-gen4ou-test", "Tester", logging.getLogger("visibility-test"), gen=4)
        self.known = Knowledge()
        self.index = 0
        stats = dict(atk=100, def_=100, spa=100, spd=100, spe=100)
        stats["def"] = stats.pop("def_")
        self.request = dict(rqid=2, active=[dict(moves=[dict(move="Surf", id="surf", pp=10, maxpp=24,
                                                          target="allAdjacent", disabled=False)])],
                            side=dict(name="Tester", id="p1", pokemon=[
                                dict(ident="p1: Starmie", details="Starmie", condition="100/100", active=True,
                                     stats=stats, moves=["surf"], baseAbility="naturalcure", item=""),
                                dict(ident="p1: Pikachu", details="Pikachu, M", condition="100/100", active=False,
                                     stats=stats, moves=["thunderbolt"], baseAbility="static", item="leftovers")]))
        self.battle.parse_request(copy.deepcopy(self.request))
        self.event("|switch|p2a: Gyarados|Gyarados, M|100/100")
        self.event("|turn|1")

    def event(self, line):
        self.index += 1
        message = line.split("|")
        self.known.feed(message, 100, self.index)
        self.battle.parse_message(message)

    def snapshot(self):
        return observation(self.battle, self.known)

    def test_unrevealed_item_and_inferred_ability_are_distinguished(self):
        snap = self.snapshot()
        mon = snap["opponent_team"]["p2: Gyarados"]
        self.assertEqual(mon["item"]["status"], "unknown")
        self.assertEqual(mon["ability"], "intimidate")
        self.assertEqual(mon["ability_source"], "client_derived_not_explicitly_revealed")
        self.assertEqual(mon["moves"], [])
        self.assertEqual(observation_errors(snap, self.known), [])

    def test_visible_hp_item_move_and_pp_provenance(self):
        self.event("|move|p2a: Gyarados|Waterfall|p1a: Starmie")
        self.event("|-damage|p2a: Gyarados|62/100")
        self.event("|-heal|p2a: Gyarados|68/100|[from] item: Leftovers")
        snap = self.snapshot()
        mon = snap["opponent_team"]["p2: Gyarados"]
        self.assertEqual(mon["hp_fraction"], 0.68)
        self.assertEqual(mon["hp_observation"]["turn"], 1)
        self.assertEqual(mon["item"]["value"], "leftovers")
        self.assertIsNone(mon["moves"][0]["current_pp"])
        self.assertIsInstance(mon["moves"][0]["pp_tracking_estimate"], int)
        self.assertNotIn("max_hp", mon)
        self.assertEqual(observation_errors(snap, self.known), [])
        self.event("|-enditem|p2a: Gyarados|Leftovers")
        self.assertEqual(self.snapshot()["opponent_team"]["p2: Gyarados"]["item"]["status"], "none")

    def test_own_empty_item_is_known_absence(self):
        mon = self.snapshot()["team"]["p1: Starmie"]
        self.assertEqual(mon["item"], dict(status="none", value=None))

    def test_zero_hp_condition_precedes_faint_during_uturn_switch_request(self):
        self.event('|-damage|p2a: Gyarados|0 fnt')
        snap=self.snapshot()
        self.assertEqual(snap['opponent_team']['p2: Gyarados']['status'],'fnt')
        self.assertEqual(self.known.mons['p2: Gyarados']['status']['value'],'fnt')
        self.assertEqual(observation_errors(snap,self.known),[])
        self.event('|faint|p2a: Gyarados')
        self.assertEqual(observation_errors(self.snapshot(),self.known),[])

    def test_status_boost_hazard_and_weather_parse(self):
        self.event("|-status|p2a: Gyarados|tox")
        self.event("|-boost|p2a: Gyarados|atk|1")
        self.event("|-sidestart|p2: Enemy|move: Spikes")
        self.event("|-weather|Sandstorm")
        snap = self.snapshot()
        self.assertEqual(snap["opponent_team"]["p2: Gyarados"]["status"], "tox")
        self.assertEqual(snap["opponent_team"]["p2: Gyarados"]["boosts"]["atk"], 1)
        self.assertIn("spikes", snap["opponent_side_conditions"])
        self.assertIn("sandstorm", snap["weather"])
        self.assertEqual(observation_errors(snap, self.known), [])

    def test_forced_switch_and_trapped_candidates(self):
        req = copy.deepcopy(self.request)
        req["active"][0]["trapped"] = True
        self.battle.parse_request(req)
        snap = self.snapshot()
        self.assertEqual(snap["available_switches"], [])
        self.assertEqual(observation_errors(snap, self.known), [])
        req.pop("active")
        req["forceSwitch"] = [True]
        req["side"]["pokemon"][0]["condition"] = "0 fnt"
        self.battle.parse_request(req)
        snap = self.snapshot()
        self.assertTrue(snap["force_switch"])
        self.assertEqual(snap["legal_actions"], ["/choose switch Pikachu"])
        self.assertEqual(observation_errors(snap, self.known), [])

    def test_disabled_or_empty_pp_moves_are_not_candidates(self):
        req = copy.deepcopy(self.request)
        req["active"][0]["moves"].append(dict(move="Recover", id="recover", pp=0,
                                              maxpp=16, target="self", disabled=True))
        self.battle.parse_request(req)
        snap = self.snapshot()
        self.assertNotIn("recover", [m["id"] for m in snap["available_moves"]])
        self.assertEqual(snap["available_moves"][0]["current_pp"], 10)
        self.assertEqual(snap["available_moves"][0]["pp_source"], "own_request")
        self.assertEqual(observation_errors(snap, self.known), [])

    def test_public_transform_can_derive_moves_from_own_request(self):
        self.known.feed(["", "request", json.dumps(self.request)], 99, 1)
        self.event("|-transform|p2a: Gyarados|p1a: Starmie")
        snap = self.snapshot()
        moves = snap["opponent_team"]["p2: Gyarados"]["moves"]
        self.assertIn("surf", [m["id"] for m in moves])
        self.assertEqual(observation_errors(snap, self.known), [])

    def test_tampered_hp_hidden_move_and_exact_stats_are_detected(self):
        snap = self.snapshot()
        mon = snap["opponent_team"]["p2: Gyarados"]
        mon["hp_fraction"] = .123
        mon["stats"] = {"atk": 999}
        mon["item"] = dict(status="known", value="choiceband")
        mon["moves"] = [dict(id="earthquake", current_pp=None)]
        errors = observation_errors(snap, self.known)
        for needle in ("visible HP", "leaked", "Unrevealed opponent item", "Unrevealed opponent move"):
            self.assertTrue(any(needle in e for e in errors), errors)

    def test_request_does_not_see_later_public_event(self):
        before = self.snapshot()
        self.event("|-item|p2a: Gyarados|Choice Band")
        after = self.snapshot()
        self.assertEqual(before["opponent_team"]["p2: Gyarados"]["item"]["status"], "unknown")
        self.assertEqual(after["opponent_team"]["p2: Gyarados"]["item"]["value"], "choiceband")
