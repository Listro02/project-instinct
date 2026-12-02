"""Research client control and evidence; does not alter a policy's scoring rules."""

from __future__ import annotations

import inspect
from collections import Counter
import json
import random
import time

from poke_env.battle import Move

from instinct.records import observation
from instinct.visibility import Knowledge, observation_errors


def error_kind(message):
    text = "|".join(message[2:])
    if message[1] == "bigerror":
        return "warning" if text.startswith(("You will auto-tie if the battle doesn't end in ",
                                             "Warning: One player isn't adhering to a 510 EV limit")) else "implementation_error"
    if text.startswith("[Unavailable choice]"):
        return "updated_request_required"
    if text.startswith("[Invalid choice]") and (
        "too late to make a different move" in text or text.endswith("There's nothing to choose")
    ):
        return "stale_request"
    return "implementation_error"


class ResearchLifecycle:
    def __init__(self):
        self.decisions = {}
        self.pending = {}
        self.retry_of = {}
        self.fingerprints = {}
        self.terminals = {}
        self.turn_limit_draw = set()
        self.closing = False


class LifecyclePolicy:
    """Used by every research policy; upstream recovery is never called here."""

    async def research_message(self, split_messages):
        tag = split_messages[0][0].lstrip(">")
        self.batch_sequence = self.recorder.emit(
            f"protocol-{self.player_id}.jsonl", "battle_batch",
            player=self.player_id, battle_id=tag, messages=split_messages)
        try:
            known = self.knowledge.setdefault(tag, Knowledge())
            for offset, message in enumerate(split_messages[1:], 1):
                self.message_index = offset
                kind = message[1] if len(message) > 1 else ""
                if kind in {"error", "bigerror"}:
                    category = error_kind(message)
                    if category == "warning":
                        self.recorder.emit("lifecycle.jsonl", "warning", player=self.player_id,
                                           battle_id=tag, message="|".join(message))
                        continue
                    decision_id = self.lifecycle.pending.pop(tag, None)
                    self.recorder.emit("lifecycle.jsonl", "rejected", player=self.player_id,
                                       battle_id=tag, decision_id=decision_id, category=category,
                                       message="|".join(message), batch_sequence=self.batch_sequence)
                    if decision_id:
                        self.lifecycle.decisions[decision_id]["rejected"] = True
                        self.lifecycle.retry_of[tag] = decision_id
                    if category == "implementation_error":
                        raise RuntimeError(f"Server/command error: {'|'.join(message)}")
                    # Unavailable choice is followed by a public updated request.
                    # Stale choices wait for the next request, rather than retrying stale data.
                    continue
                if kind == "request" and (len(message) < 3 or message[2] in {"", "null"}):
                    self.recorder.emit("lifecycle.jsonl", "no_request", player=self.player_id, battle_id=tag)
                    continue
                if kind == "message" and "It is turn 1000. You have hit the turn limit!" in "|".join(message[2:]):
                    self.lifecycle.turn_limit_draw.add(tag)
                if kind in {"win", "tie"}:
                    if tag in self.lifecycle.terminals:
                        self.recorder.emit("lifecycle.jsonl", "duplicate_terminal", player=self.player_id, battle_id=tag)
                        continue
                    self.lifecycle.terminals[tag] = dict(kind=kind, received_monotonic=time.monotonic())
                known.feed(message, self.batch_sequence, offset)
                # One message at a time prevents later events in this frame entering an earlier input.
                await super()._handle_battle_message([split_messages[0], message])
        except Exception as error:
            self.recorder.emit("control.jsonl", "policy_error", player=self.player_id,
                               battle_id=tag, error=repr(error))
            if not self.fatal.done():
                self.fatal.set_result(error)

    async def research_request(self, battle):
        tag = battle.battle_tag
        if battle.finished or tag in self.lifecycle.terminals:
            self.recorder.emit("lifecycle.jsonl", "after_terminal_request", player=self.player_id, battle_id=tag)
            return
        if battle.wait:
            self.recorder.emit("lifecycle.jsonl", "wait", player=self.player_id, battle_id=tag, turn=battle.turn)
            self._waiting.set()
            return
        if battle.teampreview:
            raise ValueError("Research scope excludes team preview/initial lead selection")
        if battle.turn > self.max_turns:
            raise RuntimeError(f"Unexpected external turn boundary: {battle.turn}")
        self._research_deadline_check()
        fingerprint = json.dumps([battle.turn, battle.last_request], sort_keys=True, separators=(",", ":"))
        if self.lifecycle.fingerprints.get(tag) == fingerprint:
            self.recorder.emit("lifecycle.jsonl", "duplicate_request", player=self.player_id, battle_id=tag,
                               decision_id=self.latest.get(tag))
            return
        if battle.last_request.get("update") and tag in self.lifecycle.pending:
            self.lifecycle.retry_of[tag] = self.lifecycle.pending.pop(tag)
        self.lifecycle.fingerprints[tag] = fingerprint
        # This dispatch path is identical for teacher/BC/RL. Only choose_move changes.
        action = self.choose_move(battle)
        if inspect.isawaitable(action):
            action = await action
        decision_id = self.latest[tag]
        message = str(action)
        rqid = battle.last_request.get("rqid")
        if rqid is not None:
            message += f"|{rqid}"
        self._research_deadline_check()
        await self.ps_client.send_message(message, tag)
        self.lifecycle.decisions[decision_id]["sent"] = True
        self.recorder.emit("lifecycle.jsonl", "sent", player=self.player_id, battle_id=tag,
                           decision_id=decision_id, message=message, request_id=rqid)

    def _research_deadline_check(self):
        deadline = getattr(self, "research_deadline", None)
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("battle_timeout: original battle deadline reached")

    def research_choose(self, battle):
        pipeline_started = time.perf_counter_ns()
        self.decision_number += 1
        decision_id = f"{self.player_id}-{self.decision_number:06d}"
        tag = battle.battle_tag
        rqid = battle.last_request.get("rqid")
        retry_of = self.lifecycle.retry_of.pop(tag, None)
        shared = dict(player=self.player_id, battle_id=tag, turn=battle.turn, decision_id=decision_id,
                      request_id=rqid, retry_of=retry_of, batch_sequence=self.batch_sequence,
                      message_index=self.message_index)
        known = self.knowledge.setdefault(tag, Knowledge())
        snapshot = observation(battle, known)
        errors = observation_errors(snapshot, known)
        if errors:
            self.recorder.emit("control.jsonl", "observation_error", **shared, errors=errors)
            raise ValueError(f"Observation validation failed: {errors}")
        orders = battle.valid_orders
        if not orders:
            raise ValueError("Actual selection request has zero candidates")
        if len({str(o) for o in orders}) != len(orders):
            raise ValueError("Duplicate candidate command mapping")
        self.recorder.emit("observations.jsonl", "observation", **shared, observation=snapshot)
        self.latest[tag] = decision_id
        forced = len(orders) == 1
        elapsed = 0
        if forced:
            action = orders[0]  # No policy call and no action RNG consumption.
        else:
            outside_rng = random.getstate()
            random.setstate(self.policy_rng.getstate())
            started = time.perf_counter_ns()
            try:
                if self.model_selector is None:
                    action = super().choose_move(battle)
                else:
                    command = self.model_selector(snapshot)
                    if hasattr(self.model_selector, 'evidence'):
                        self.recorder.emit('model-inputs.jsonl', 'model_choice', **shared,
                                           **self.model_selector.evidence())
                    action = next((o for o in orders if str(o) == command), None)
                    if action is None:
                        raise ValueError("Model returned a non-candidate command")
                if inspect.isawaitable(action):
                    raise TypeError("Synchronous research policy expected; async RNG isolation is not implemented")
                elapsed = time.perf_counter_ns() - started
            finally:
                self.policy_rng.setstate(random.getstate())
                random.setstate(outside_rng)
        if str(action) not in snapshot["legal_actions"]:
            raise ValueError(f"Policy returned a non-candidate action: {action}")
        self.lifecycle.decisions[decision_id] = dict(**shared, action=str(action), forced=forced, sent=False, rejected=False)
        self.lifecycle.pending[tag] = decision_id
        self.recorder.emit("decisions.jsonl", "forced" if forced else "selected", **shared,
                           forced_switch=battle.force_switch, candidate_count=len(orders),
                           action=str(action), action_kind="move" if isinstance(action.order, Move) else "switch",
                           policy_call_ns=elapsed)
        self.recorder.emit('decision-timing.jsonl', 'decision_pipeline', **shared, forced=forced,
                           decision_pipeline_ns=time.perf_counter_ns()-pipeline_started,
                           boundary='snapshot, validation, candidates, selection and ordinary logging; excludes server wait/send')
        return action

    def research_finished(self, battle):
        tag = battle.battle_tag
        terminal = self.lifecycle.terminals.get(tag)
        if terminal is None:
            raise ValueError("Missing explicit server win/tie; never infer a draw from unknown flags")
        self._research_deadline_check()
        if terminal["kind"] == "tie":
            outcome = "tie"
            reason = "engine_turn_limit_draw" if tag in self.lifecycle.turn_limit_draw else "normal_draw"
        else:
            if battle.won is not True and battle.lost is not True:
                raise ValueError("Win message without a resolved player outcome")
            outcome = "win" if battle.won is True else "loss"
            reason = "normal_win_loss"
        result = dict(player=self.player_id, battle_id=tag, player_role=battle.player_role,
                      turns=battle.turn, outcome=outcome, termination_reason=reason,
                      terminal_received_monotonic=terminal["received_monotonic"])
        self.finished_results[tag] = result
        self.recorder.emit("results.jsonl", "battle_finished", **result)
        super()._battle_finished_callback(battle)


def reconcile(root):
    """Resolve acceptance from the observer only after play; never feed this back as input."""
    from instinct.control import rows
    from instinct.visibility import audit_visible_records

    observations = rows(root, "observations.jsonl")
    decisions = [r for r in rows(root, "decisions.jsonl") if r["kind"] in {"selected", "forced"}]
    events = rows(root, "lifecycle.jsonl")
    engine = rows(root / "engine", "events.jsonl")
    settings = json.loads((root / "config.resolved.json").read_text(encoding="utf-8"))
    terminals = [r for r in rows(root, "results.jsonl") if r["kind"] == "battle_finished"]
    protocols = {side: rows(root, f"protocol-{side}.jsonl") for side in ("p1", "p2")}
    raw_sends = {side: Counter((r.get("decision_id"), r["message"]) for r in logs if r["kind"] == "send_attempt")
                 for side, logs in protocols.items()}
    errors, checks = audit_visible_records(root, observations, protocols)
    expected_seed = ",".join(map(str, settings["engine_seeds"][0]))
    for event in engine:
        if event["kind"] == "engine_choice" and str(event["seed"]) != expected_seed:
            errors.append("Choice observer seed mismatch")
    snapshots = {(r["player"], r["decision_id"]): r for r in observations}
    sent_rows = [r for r in events if r["kind"] == "sent"]
    sent = {(r["player"], r["decision_id"]): r for r in sent_rows}
    rejected = {(r["player"], r["decision_id"]) for r in events if r["kind"] == "rejected"}
    outcomes = {(r["player"], r["battle_id"]): r for r in terminals}
    if len(snapshots) != len(observations):
        errors.append("Duplicate observation IDs")
    if len(sent) != len(sent_rows):
        errors.append("Duplicate transmissions")
    if len(observations) != len(decisions):
        errors.append("Observation/decision count mismatch; quarantine pending review")
    if len({(d["player"], d["decision_id"]) for d in decisions}) != len(decisions):
        errors.append("Duplicate decision IDs")
    proof_by_side = {s: iter([r for r in engine if r["kind"] == "engine_choice" and r["player"] == s]) for s in ("p1", "p2")}
    resolved = []
    for d in decisions:
        key = (d["player"], d["decision_id"])
        obs = snapshots.get(key)
        if obs is None or d["action"] not in obs["observation"]["legal_actions"]:
            errors.append(f"Missing/non-candidate observation: {key}")
        elif obs["battle_id"] != d["battle_id"] or obs.get("request_id") != d["request_id"]:
            errors.append(f"Observation/decision request mismatch: {key}")
        candidate_count = len(obs["observation"]["legal_actions"]) if obs else 0
        forced = d["kind"] == "forced"
        if (forced and candidate_count != 1) or (not forced and candidate_count < 2):
            errors.append(f"Forced/selection count mismatch: {key}")
        transmission = sent.get(key)
        if transmission:
            expected_command = d["action"] + (f"|{d['request_id']}" if d["request_id"] is not None else "")
            if transmission["message"] != expected_command:
                errors.append(f"Sent command/request mismatch: {key}")
            if raw_sends[d["player"]][(d["decision_id"], f"{d['battle_id']}|{expected_command}")] != 1:
                errors.append(f"Missing/duplicate raw send evidence: {key}")
        proof = next(proof_by_side[d["player"]], None) if transmission else None
        status = "unconfirmed"
        if proof is not None:
            if proof["input"] != d["action"].removeprefix("/choose "):
                errors.append(f"Engine command order mismatch: {key}")
            else:
                status = "accepted" if proof["accepted"] else "rejected"
        elif transmission:
            status = "unconfirmed"
        if key in rejected and status == "accepted":
            errors.append(f"Contradictory rejection/acceptance: {key}")
        if key in rejected:
            status = "rejected"
        terminal = outcomes.get((d["player"], d["battle_id"]))
        if terminal and status == "rejected" and key not in rejected:
            errors.append(f"Missing public rejection feedback: {key}")
        # BC can preserve accepted samples from an incomplete episode; a caller must
        # quarantine implementation failures. RL always requires normal completion.
        resolved.append(dict(player=d["player"], battle_id=d["battle_id"], decision_id=d["decision_id"],
                             request_id=d["request_id"], retry_of=d.get("retry_of"), status=status,
                             forced=forced, bc_candidate=not forced and status == "accepted",
                             rl_candidate=not forced and status in {"accepted", "rejected"} and terminal is not None,
                             outcome=terminal["outcome"] if terminal else None,
                             termination_reason=terminal.get("termination_reason") if terminal else None))
    for side, proof in proof_by_side.items():
        if next(proof, None) is not None:
            errors.append(f"Unmatched engine choices: {side}")
    following = {}
    for row in reversed(resolved):
        key = (row["player"], row["battle_id"])
        row["next_decision_id"] = following.get(key)
        following[key] = row["decision_id"]
    return dict(status="passed" if not errors else "failed", errors=errors, observation_checks=checks,
                decisions=resolved, selections=sum(d["kind"] == "selected" for d in decisions),
                forced=sum(d["kind"] == "forced" for d in decisions),
                accepted=sum(d["status"] == "accepted" for d in resolved),
                rejected=sum(d["status"] == "rejected" for d in resolved),
                unconfirmed=sum(d["status"] == "unconfirmed" for d in resolved))
