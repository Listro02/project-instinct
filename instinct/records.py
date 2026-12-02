"""Versioned player-visible snapshots and append-only local run records."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from poke_env.data import GenData
from instinct.visibility import matching_move


def plain(value):
    if isinstance(value, Enum):
        return value.name.lower()
    if isinstance(value, dict):
        return {str(plain(k)): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def write_json(path: Path, value):
    path.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


class Recorder:
    def __init__(self, root: Path):
        self.root = root
        self.run_id = root.name
        self.sequence = 0
        self.lock = threading.Lock()

    def emit(self, filename: str, kind: str, **fields):
        with self.lock:
            self.sequence += 1
            event = dict(schema_version=1, run_id=self.run_id, sequence=self.sequence,
                         timestamp=datetime.now(timezone.utc).isoformat(),
                         monotonic_ns=time.perf_counter_ns(), kind=kind, **fields)
            with (self.root / filename).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(plain(event), ensure_ascii=False, allow_nan=False) + "\n")
            return self.sequence


def move_snapshot(move, own=True):
    return plain(dict(id=move.id, type=move.type, category=move.category,
                      base_power=move.base_power, accuracy=move.accuracy,
                      expected_hits=move.expected_hits, current_pp=move.current_pp if own else None,
                      pp_tracking_estimate=None if own else move.current_pp,
                      pp_source="own_client_tracking" if own else "client_estimate_not_exact",
                      boosts=move.boosts, target=move.target))


def pokemon_snapshot(mon, own: bool, evidence=None):
    # Own requests use an empty string after consumption; normalize it to known absence.
    item = mon.item or None
    result = dict(species=mon.species, name=mon.name, level=mon.level,
                  active=mon.active, fainted=mon.fainted, types=mon.types,
                  hp_fraction=mon.current_hp_fraction, status=mon.status,
                  boosts=mon.boosts, base_stats=mon.base_stats,
                  ability=mon.ability,
                  item=dict(status="unknown" if item == GenData.UNKNOWN_ITEM else
                            "none" if item is None else "known",
                            value=None if item == GenData.UNKNOWN_ITEM else item),
                  effects=mon.effects, moves=[move_snapshot(m, own) for m in mon.moves.values()])
    # Opponent HP is the displayed ratio, not their exact underlying HP/stat values.
    if own:
        result.update(current_hp=mon.current_hp, max_hp=mon.max_hp, stats=mon.stats)
    else:
        evidence = evidence or {}
        public_ability=evidence.get('ability',{}).get('value')
        if public_ability is not None and (mon.ability is None or mon.ability==public_ability):
            result['ability']=public_ability
        result["hp_observation"] = evidence.get("hp")
        result["hp_source"] = "last_public_condition" if "hp" in evidence else "unknown"
        if "hp" not in evidence:
            result["hp_fraction"] = None
        result["ability_source"] = ("unknown" if result['ability'] is None else
                                    "revealed" if evidence.get("ability", {}).get("value") == result['ability'] else
                                    "client_derived_not_explicitly_revealed")
        result["item"]["evidence"] = evidence.get("item")
        result["move_evidence"] = evidence.get("moves", {})
        result["status_evidence"] = evidence.get("status")
    return plain(result)


def observation(battle, knowledge=None):
    """Only the current client's Battle; never consult the opponent or team files."""
    result = plain(dict(
        observation_version=3, gen=battle.gen, turn=battle.turn, player_role=battle.player_role,
        wait=battle.wait, force_switch=battle.force_switch,
        trapped=battle.trapped, maybe_trapped=battle.maybe_trapped,
        active=battle.active_pokemon.identifier(battle.player_role) if battle.active_pokemon else None,
        opponent_active=(battle.opponent_active_pokemon.species if battle.opponent_active_pokemon else None),
        team={key: pokemon_snapshot(mon, True) for key, mon in battle.team.items()},
        opponent_team={key: pokemon_snapshot(mon, False, knowledge.mons.get(key) if knowledge else None)
                       for key, mon in battle.opponent_team.items()},
        side_conditions=battle.side_conditions,
        opponent_side_conditions=battle.opponent_side_conditions,
        weather=battle.weather, fields=battle.fields,
        available_moves=[move_snapshot(m) for m in battle.available_moves],
        available_switches=[m.identifier(battle.player_role) for m in battle.available_switches],
        legal_actions=[str(order) for order in battle.valid_orders],
        # Client's own request contains exact own information and visible choice constraints.
        request=battle.last_request,
        pending_effects=list(knowledge.pending_effects.values()) if knowledge else [],
        public_state=knowledge.public_state.snapshot() if knowledge else None,
    ))
    active_request = battle.last_request.get("active", [{}])[0]
    raw_moves = active_request.get("moves", [])
    own_active = result["team"].get(result["active"], {})
    for move in result["available_moves"] + own_active.get("moves", []):
        raw = next((m for m in raw_moves if matching_move(move["id"], m["id"])), None)
        if raw is not None and "pp" in raw:
            # poke-env can retain a tracked counter; the current own request is authoritative.
            move["current_pp"] = raw["pp"]
            move["pp_source"] = "own_request"
    return result
