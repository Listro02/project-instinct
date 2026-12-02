"""Track public evidence from this client's protocol, without engine/private teams."""

from __future__ import annotations

import re
import json
from instinct.public_state import PublicState


def to_id(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def actor_id(value):
    if ": " not in value or not value.startswith(("p1", "p2")):
        return None
    return value[:2] + ": " + value.split(": ", 1)[1]


class Knowledge:
    """Evidence contains last observations, not claims about hidden current state."""

    def __init__(self):
        self.mons = {}
        self.turn = 0
        self.pending_effects = {}
        self.public_state = PublicState()

    def feed(self, message, batch_sequence, message_index):
        self.public_state.feed(message)
        if len(message) < 2:
            return
        kind = message[1]
        if kind=='-weather':
            owner=next((actor_id(v[5:]) for v in message[3:] if v.startswith('[of] ')),None)
            ability=next((to_id(v[len('[from] ability: '):]) for v in message[3:] if v.startswith('[from] ability: ')),None)
            if owner and ability:
                self.mons.setdefault(owner,{'moves':{}})['ability']=dict(value=ability,turn=self.turn,batch_sequence=batch_sequence,message_index=message_index)
        if kind == "turn":
            self.turn = int(message[2])
            self.pending_effects = {k: v for k, v in self.pending_effects.items() if v["resolve_turn"] >= self.turn}
            for value in self.pending_effects.values(): value["confirmed"] = True
        if kind == "upkeep":
            for value in self.pending_effects.values(): value["confirmed"] = True
        if kind == "request" and len(message) > 2 and message[2]:
            request = json.loads(message[2])
            if request is None:
                return
            for raw in request.get("side", {}).get("pokemon", []):
                own = self.mons.setdefault(raw["ident"], {"moves": {}})
                for move in raw.get("moves", []):
                    own["moves"][to_id(move)] = dict(value=move, turn=self.turn, batch_sequence=batch_sequence,
                                                     message_index=message_index, source="own_request")
        ident = actor_id(message[2]) if len(message) > 2 else None
        if ident is None:
            return
        mon = self.mons.setdefault(ident, {"moves": {}})

        def evidence(value):
            return dict(value=value, turn=self.turn, batch_sequence=batch_sequence, message_index=message_index)

        if kind in {"switch", "drag", "replace"}:
            mon["details"] = evidence(message[3])
            mon["hp"] = evidence(message[4])
            mon["status"] = evidence(message[4].split()[1] if len(message[4].split()) > 1 else None)
        elif kind in {"-damage", "-heal", "-sethp"}:
            mon["hp"] = evidence(message[3])
            # A public HP condition already includes its status, including 0 fnt.
            # Gen4 U-turn can request a switch before the separate |faint| event.
            condition = message[3].split()
            mon['status'] = evidence(condition[1] if len(condition)>1 else None)
            if kind == "-sethp" and len(message) > 5 and actor_id(message[4]):
                other = self.mons.setdefault(actor_id(message[4]), {"moves": {}})
                other["hp"] = evidence(message[5])
                condition = message[5].split()
                other['status'] = evidence(condition[1] if len(condition)>1 else None)
        elif kind == "faint":
            mon["hp"] = evidence("0 fnt")
            mon["status"] = evidence("fnt")
        elif kind == "-status":
            mon["status"] = evidence(message[3])
        elif kind == "-curestatus":
            mon["status"] = evidence(None)
        elif kind == "-cureteam":
            for key, known in self.mons.items():
                if key[:2] == ident[:2]:
                    known["status"] = evidence(None)
        elif kind == "move":
            mon["moves"][to_id(message[3])] = evidence(message[3])
            if to_id(message[3]) == "wish" and ident[:2] not in self.pending_effects:
                self.pending_effects[ident[:2]] = dict(kind="WISH", side=ident[:2], source=ident,
                    start_turn=self.turn, resolve_turn=self.turn + 1, confirmed=False)
        elif kind == "-fail":
            pending = self.pending_effects.get(ident[:2])
            if pending and pending["source"] == ident and pending["start_turn"] == self.turn and not pending["confirmed"]:
                del self.pending_effects[ident[:2]]
        elif kind == "-transform" and len(message) > 3:
            target = self.mons.get(actor_id(message[3]), {})
            for move, known in target.get("moves", {}).items():
                mon["moves"][move] = dict(**evidence(known["value"]), source="derived_from_public_transform")
        elif kind == "-item":
            mon["item"] = evidence(to_id(message[3]))
        elif kind == "-enditem":
            mon["item"] = evidence(None)
        elif kind == "-ability":
            mon["ability"] = evidence(to_id(message[3]))
        elif kind == "-endability":
            mon.pop("ability", None)
        # Passive recovery/damage can publicly reveal the holder's item or ability.
        owner = next((actor_id(v[5:]) for v in message[3:] if v.startswith("[of] ")), ident)
        for value in message[3:]:
            if value == "[from] move: Wish": self.pending_effects.pop(ident[:2], None)
            for field in ("item", "ability"):
                prefix = f"[from] {field}: "
                if owner and value.startswith(prefix):
                    self.mons.setdefault(owner, {"moves": {}})[field] = evidence(to_id(value[len(prefix):]))


def hp_fraction(condition):
    number = condition.split(" ", 1)[0]
    if "/" in number:
        hp, maximum = map(int, number.split("/"))
        return hp / maximum
    return 0.0 if number == "0" else None


def matching_move(a, b):
    # The public event can reveal Hidden Power's type while the request uses its base ID.
    return a == b or (a.startswith("hiddenpower") and b.startswith("hiddenpower"))


def observation_errors(snapshot, knowledge):
    """Check exported values against authoritative own requests/public evidence."""
    errors = []
    own_request = snapshot["request"]
    side = own_request.get("side", {})
    if side.get("id") != snapshot["player_role"]:
        errors.append("Own request role differs")
    request_team = {p["ident"]: p for p in side.get("pokemon", [])}
    if set(request_team) != set(snapshot["team"]):
        errors.append("Own roster differs from request")
    for ident, raw in request_team.items():
        mon = snapshot["team"].get(ident)
        if mon is None:
            continue
        ratio = hp_fraction(raw["condition"])
        if mon["hp_fraction"] != ratio:
            errors.append(f"Own HP differs: {ident}")
        first, *condition_status = raw["condition"].split()
        if "/" in first:
            hp, maximum = map(int, first.split("/"))
            if mon["current_hp"] != hp or mon["max_hp"] != maximum:
                errors.append(f"Own exact HP differs: {ident}")
        expected_status = condition_status[0] if condition_status else None
        if mon["status"] != expected_status:
            errors.append(f"Own status differs: {ident}")
        if mon["stats"] != raw.get("stats", {}):
            # Pokemon.stats includes an additional HP entry; compare supplied fields only.
            if any(mon["stats"].get(k) != v for k, v in raw.get("stats", {}).items()):
                errors.append(f"Own stats differ: {ident}")
        if mon["item"]["value"] != (raw.get("item") or None):
            errors.append(f"Own item differs: {ident}")
        expected_item_state = "known" if raw.get("item") else "none"
        if mon["item"]["status"] != expected_item_state:
            errors.append(f"Own item state differs: {ident}")
    active = own_request.get("active", [{}])[0]
    allowed = [m for m in active.get("moves", []) if not m.get("disabled") and m.get("pp", 1) > 0]
    if not snapshot["force_switch"]:
        for move in snapshot["available_moves"]:
            if move["id"] in {"struggle", "recharge"}:
                continue
            raw = next((m for m in allowed if matching_move(move["id"], m["id"])), None)
            # Locked moves can omit PP in a request; then only client tracking is available.
            if raw is None or ("pp" in raw and raw["pp"] != move["current_pp"]):
                errors.append(f"Available move/PP differs: {move['id']}")
    if snapshot["force_switch"] and any(a.startswith("/choose move") for a in snapshot["legal_actions"]):
        errors.append("Move offered during forced switch")
    if snapshot["trapped"] and snapshot["available_switches"]:
        errors.append("Switch offered while trapped")
    expected_switches = {p["ident"] for p in request_team.values()
                         if not p.get("active") and not p["condition"].endswith("fnt")} if not snapshot["trapped"] else set()
    if set(snapshot["available_switches"]) != expected_switches:
        errors.append("Switch candidates differ from own request")
    if snapshot["force_switch"] != own_request.get("forceSwitch", [False])[0]:
        errors.append("Forced switch flag differs")
    for ident, mon in snapshot["opponent_team"].items():
        evidence = knowledge.mons.get(ident)
        if evidence is None or "details" not in evidence:
            errors.append(f"Unrevealed opponent: {ident}")
            continue
        if any(field in mon for field in ("current_hp", "max_hp", "stats")):
            errors.append(f"Exact opponent HP/stats leaked: {ident}")
        if "hp" in evidence and mon["hp_fraction"] != hp_fraction(evidence["hp"]["value"]):
            errors.append(f"Opponent visible HP differs: {ident}")
        if "status" in evidence and mon["status"] != evidence["status"]["value"]:
            errors.append(f"Opponent visible status differs: {ident}")
        if mon["item"]["status"] == "known" and evidence.get("item", {}).get("value") != mon["item"]["value"]:
            errors.append(f"Unrevealed opponent item: {ident}")
        for move in mon["moves"]:
            if move["current_pp"] is not None:
                errors.append(f"Opponent PP presented as exact: {ident}")
            if not any(matching_move(move["id"], seen) for seen in evidence["moves"]):
                errors.append(f"Unrevealed opponent move: {ident}/{move['id']}")
    return errors


def audit_visible_records(root, snapshots, protocols):
    """Re-read saved raw battle batches up to each request; do not replay the engine."""
    errors, checks = [], 0
    for player in ("p1", "p2"):
        targets = {}
        for row in snapshots:
            if row["player"] == player and row["observation"].get("observation_version") in {2,3}:
                targets.setdefault((row["batch_sequence"], row["message_index"]), []).append(row)
        if not targets:
            continue
        matched = 0
        trackers = {}
        for batch in protocols[player]:
            if batch["kind"] != "battle_batch":
                continue
            known = trackers.setdefault(batch["battle_id"], Knowledge())
            for offset, message in enumerate(batch["messages"][1:], 1):
                known.feed(message, batch["sequence"], offset)
                for row in targets.get((batch["sequence"], offset), []):
                    matched += 1
                    checks += 1
                    snapshot = row["observation"]
                    if len(message) < 3 or message[1] != "request" or snapshot["request"] != json.loads(message[2]):
                        errors.append(f"Snapshot/request mismatch: {row['decision_id']}")
                    if row["battle_id"] != batch["battle_id"] or snapshot["turn"] != known.turn:
                        errors.append(f"Snapshot position mismatch: {row['decision_id']}")
                    errors.extend(f"{row['decision_id']}: {e}" for e in observation_errors(snapshot, known))
        if matched != sum(len(v) for v in targets.values()):
            errors.append(f"Unmatched observation evidence: {player}")
    return errors, checks
