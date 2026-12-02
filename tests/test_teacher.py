"""Safety contracts for the deterministic adaptation, using real move orders."""

import asyncio
import random
import unittest
from unittest.mock import Mock, patch

from poke_env.battle import Battle, Move
from poke_env.player.battle_order import DefaultBattleOrder, SingleBattleOrder

from instinct.teacher import DeterministicHeuristicsPlayer


class TeacherContracts(unittest.TestCase):
    def setUp(self):
        self.teacher = DeterministicHeuristicsPlayer(start_listening=False, battle_format="gen4ou")
        self.battle = Mock(spec=Battle)
        self.battle.gen = 4
        self.battle.wait = False
        self.battle.active_pokemon = None
        self.battle.opponent_active_pokemon = None
        self.battle.valid_orders = [
            SingleBattleOrder(Move("tackle", gen=4)), SingleBattleOrder(Move("surf", gen=4))
        ]

    def test_missing_opponent_fallback_does_not_consume_rng(self):
        state = random.getstate()
        with patch("random.choice", side_effect=AssertionError("RNG used")):
            action = self.teacher.choose_move(self.battle)
        self.assertIn(action, self.battle.valid_orders)
        self.assertEqual(state, random.getstate())

    def test_fallback_is_invariant_to_candidate_order(self):
        first = str(self.teacher.choose_move(self.battle))
        self.battle.valid_orders.reverse()
        self.assertEqual(first, str(self.teacher.choose_move(self.battle)))

    def test_illegal_actions_are_not_synthesized(self):
        self.battle.valid_orders = [SingleBattleOrder(Move("tackle", gen=4))]
        self.assertEqual(str(self.teacher.choose_move(self.battle)), "/choose move tackle")

    def test_no_legal_action_is_an_explicit_error(self):
        self.battle.valid_orders = []
        with self.assertRaisesRegex(ValueError, "No legal action"):
            self.teacher.choose_move(self.battle)

    def test_wait_request_is_not_a_decision(self):
        self.battle.wait = True
        self.battle.valid_orders = [DefaultBattleOrder()]
        self.assertEqual(str(self.teacher.choose_move(self.battle)), "/choose default")

    def test_other_generations_are_rejected(self):
        self.battle.gen = 9
        with self.assertRaisesRegex(ValueError, "Generation 4"):
            self.teacher.choose_move(self.battle)

    def test_unexpected_team_preview_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "team-preview"):
            self.teacher.teampreview(self.battle)

    def test_invalid_choice_retry_cannot_randomize_the_policy(self):
        state = random.getstate()
        with self.assertRaisesRegex(RuntimeError, "Server rejected"):
            asyncio.run(self.teacher._handle_battle_request(self.battle, maybe_default_order=True))
        self.assertEqual(state, random.getstate())

    def _setup_choice(self, attack_stage):
        active = Mock(current_hp_fraction=1, fainted=False, boosts={"atk": attack_stage}, types=[])
        opponent = Mock(fainted=False)
        opponent.damage_multiplier.return_value = 1
        self.battle.active_pokemon = active
        self.battle.opponent_active_pokemon = opponent
        self.battle.force_switch = False
        self.battle.team = {"active": active}
        self.battle.opponent_team = {"opponent": opponent}
        self.battle.available_switches = []
        self.battle.side_conditions = {}
        self.battle.opponent_side_conditions = {}
        self.battle.valid_orders = [SingleBattleOrder(Move("swordsdance", gen=4)),
                                   SingleBattleOrder(Move("tackle", gen=4))]
        with patch.object(self.teacher, "_estimate_matchup", return_value=1), \
             patch.object(self.teacher, "_stat_estimation", return_value=1):
            return str(self.teacher.choose_move(self.battle))

    def test_real_self_target_setup_move_is_recognized(self):
        self.assertEqual(self._setup_choice(0), "/choose move swordsdance")

    def test_setup_move_is_not_repeated_at_stat_cap(self):
        self.assertEqual(self._setup_choice(6), "/choose move tackle")


if __name__ == "__main__":
    unittest.main()
