"""Gen 4 singles teacher derived from poke-env 0.16.1 (MIT).

See THIRD_PARTY.md and LICENSES/poke-env.txt. Upstream scoring is retained;
random fallbacks, tie ordering and legal-order handling are explicit here.
"""

from __future__ import annotations

from poke_env.battle import Battle, Move
from poke_env.battle.move_category import MoveCategory
from poke_env.battle.target import Target
from poke_env.player import SimpleHeuristicsPlayer
from poke_env.player.battle_order import DefaultBattleOrder


class DeterministicHeuristicsPlayer(SimpleHeuristicsPlayer):
    """A fixed policy for gen4ou, not a deterministic battle simulator."""

    @staticmethod
    def order_key(order) -> tuple[int, str]:
        # Moves first, then switches; ties use the canonical order string.
        return (0 if isinstance(order.order, Move) else 1, str(order))

    def choose_move(self, battle: Battle):
        if not isinstance(battle, Battle) or battle.gen != 4:
            raise ValueError("This teacher is restricted to Generation 4 singles")
        legal = sorted(battle.valid_orders, key=self.order_key)
        if battle.wait:
            return DefaultBattleOrder()
        if not legal:
            raise ValueError("No legal action in a decision request")
        moves = [o for o in legal if isinstance(o.order, Move)]
        switches = [o for o in legal if not isinstance(o.order, Move)]
        active, opponent = battle.active_pokemon, battle.opponent_active_pokemon
        if active is None or opponent is None:
            return legal[0]
        if battle.force_switch:
            return max(switches, key=lambda o: self._estimate_matchup(o.order, opponent))
        if moves and (not switches or not self._should_switch_out(battle)):
            n_remaining = sum(not m.fainted for m in battle.team.values())
            # Preserve upstream's six-member-team assumption; scope is 6v6 only.
            n_opponent = 6 - sum(m.fainted for m in battle.opponent_team.values())
            for order in moves:
                move = order.order
                if (n_opponent >= 3 and move.id in self.ENTRY_HAZARDS
                        and self.ENTRY_HAZARDS[move.id] not in battle.opponent_side_conditions):
                    return order
                if battle.side_conditions and move.id in self.ANTI_HAZARDS_MOVES and n_remaining >= 2:
                    return order
            if active.current_hp_fraction == 1 and self._estimate_matchup(active, opponent) > 0:
                for order in moves:
                    move = order.order
                    if (move.boosts and sum(move.boosts.values()) >= 2
                            and move.target == Target.SELF
                            and min(active.boosts[s] for s, v in move.boosts.items() if v > 0) < 6):
                        return order
            physical = self._stat_estimation(active, "atk") / self._stat_estimation(opponent, "def")
            special = self._stat_estimation(active, "spa") / self._stat_estimation(opponent, "spd")

            def score(order):
                move = order.order
                return (move.base_power * (1.5 if move.type in active.types else 1)
                        * (physical if move.category == MoveCategory.PHYSICAL else special)
                        * move.accuracy * move.expected_hits * opponent.damage_multiplier(move))

            return max(moves, key=score)
        if switches:
            return max(switches, key=lambda o: self._estimate_matchup(o.order, opponent))
        return legal[0]

    def teampreview(self, battle):
        raise ValueError("Unexpected team-preview request in the pinned gen4ou format")

    async def _handle_battle_request(self, battle, maybe_default_order=False):
        # Upstream's invalid-choice retry may choose a random default action.
        # A protocol inconsistency must be visible instead of altering this policy.
        if maybe_default_order:
            raise RuntimeError("Server rejected a teacher action; inspect the protocol log")
        await super()._handle_battle_request(battle, maybe_default_order=False)
