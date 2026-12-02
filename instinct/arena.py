"""Recorded poke-env policies; upstream installations remain unmodified."""

from __future__ import annotations

import asyncio
import logging
import random
import time

from poke_env.battle import Move
from poke_env.player import MaxBasePowerPlayer, SimpleHeuristicsPlayer

from instinct.records import observation
from instinct.teacher import DeterministicHeuristicsPlayer
from instinct.visibility import Knowledge, observation_errors
from instinct.lifecycle import LifecyclePolicy, ResearchLifecycle


class ProtocolLog(logging.Handler):
    """The pinned PSClient logs frames before dispatch/send at INFO level."""

    def __init__(self, recorder, player, fatal, latest=None, closing=None):
        super().__init__()
        self.recorder, self.player, self.fatal = recorder, player, fatal
        self.latest = latest if latest is not None else {}
        self.closing = closing or (lambda: False)

    def emit(self, record):
        template = str(record.msg)
        direction = "received" if "<<<" in template else "send_attempt" if ">>>" in template else None
        if direction:
            message = str(record.args[0])
            room = message.split("\n", 1)[0][1:] if message.startswith(">battle-") else None
            if direction == "send_attempt" and message.startswith("battle-"):
                room = message.split("|", 1)[0]
            self.recorder.emit(f"protocol-{self.player}.jsonl", direction,
                               player=self.player, battle_id=room, message=message,
                               decision_id=self.latest.get(room) if direction == "send_attempt" else None)
        else:
            self.recorder.emit("control.jsonl", "client_log", player=self.player,
                               level=record.levelname, message=record.getMessage())
        if record.levelno >= logging.ERROR and not self.fatal.done() and not self.closing():
            from websockets.exceptions import ConnectionClosed
            cause = record.exc_info[1] if record.exc_info else None
            error_type = ConnectionError if isinstance(cause, (OSError, ConnectionClosed)) else RuntimeError
            self.fatal.set_result(error_type(f"{self.player}: {record.getMessage()}"))


class RecordedPolicy(LifecyclePolicy):
    """Mixin preserving choose_move(Battle) -> BattleOrder for every policy."""

    def __init__(self, *, recorder, player_id, fatal, max_turns, research_lifecycle=False, model_selector=None, **kwargs):
        self.recorder, self.player_id, self.fatal = recorder, player_id, fatal
        self.max_turns = max_turns
        self.decision_number = 0
        self.attempts = {}
        self.latest = {}
        self.batch_sequence = None
        self.finished_results = {}
        self.policy_rng = random.Random(0)
        self.knowledge = {}
        self.message_index = None
        self.lifecycle = ResearchLifecycle() if research_lifecycle else None
        self.model_selector = model_selector
        super().__init__(**kwargs)

    async def _handle_battle_message(self, split_messages):
        if self.lifecycle is not None:
            return await self.research_message(split_messages)
        tag = split_messages[0][0].lstrip(">")
        self.batch_sequence = self.recorder.emit(
            f"protocol-{self.player_id}.jsonl", "battle_batch",
            player=self.player_id, battle_id=tag, messages=split_messages)
        try:
            knowledge = self.knowledge.setdefault(tag, Knowledge())
            for offset, message in enumerate(split_messages[1:], 1):
                self.message_index = offset
                if len(message) > 1 and message[1] in {"error", "bigerror"}:
                    self.recorder.emit("decisions.jsonl", "rejected", player=self.player_id,
                                       battle_id=tag, decision_id=self.latest.get(tag),
                                       message="|".join(message), batch_sequence=self.batch_sequence)
                    # Do not silently replace a policy action with upstream random recovery.
                    raise RuntimeError(f"Server rejected {self.player_id}: {'|'.join(message)}")
                knowledge.feed(message, self.batch_sequence, offset)
                # Process in protocol order, so a request cannot see later events in the same frame.
                await super()._handle_battle_message([split_messages[0], message])
        except Exception as error:
            self.recorder.emit("control.jsonl", "policy_error", player=self.player_id,
                               battle_id=tag, error=repr(error))
            if not self.fatal.done():
                self.fatal.set_result(error)

    async def _handle_battle_request(self, battle, maybe_default_order=False):
        if self.lifecycle is not None:
            return await self.research_request(battle)
        if battle.turn > self.max_turns:
            raise RuntimeError(f"turn_limit: {battle.turn} > {self.max_turns}")
        if battle.wait:
            self.recorder.emit("control.jsonl", "wait", player=self.player_id,
                               battle_id=battle.battle_tag, turn=battle.turn)
        return await super()._handle_battle_request(battle, maybe_default_order=maybe_default_order)

    def choose_move(self, battle):
        if self.lifecycle is not None:
            return self.research_choose(battle)
        self.decision_number += 1
        rqid = battle.last_request.get("rqid")
        key = (battle.battle_tag, rqid) if rqid is not None else (battle.battle_tag, self.decision_number)
        attempt = self.attempts.get(key, 0) + 1
        self.attempts[key] = attempt
        decision_id = f"{self.player_id}-{self.decision_number:06d}"
        self.latest[battle.battle_tag] = decision_id
        shared = dict(player=self.player_id, battle_id=battle.battle_tag,
                      turn=battle.turn, decision_id=decision_id, request_id=rqid,
                      attempt=attempt, batch_sequence=self.batch_sequence, message_index=self.message_index)
        knowledge = self.knowledge.setdefault(battle.battle_tag, Knowledge())
        snapshot = observation(battle, knowledge)
        errors = observation_errors(snapshot, knowledge)
        if errors:
            self.recorder.emit("control.jsonl", "observation_error", **shared, errors=errors)
            raise ValueError(f"Observation validation failed: {errors}")
        self.recorder.emit("observations.jsonl", "observation", **shared, observation=snapshot)
        started = time.perf_counter_ns()
        outside_rng = random.getstate()
        random.setstate(self.policy_rng.getstate())
        try:
            action = super().choose_move(battle)
            elapsed = time.perf_counter_ns() - started
            if str(action) not in snapshot["legal_actions"]:
                raise ValueError(f"Policy returned a non-candidate action: {action}")
        except Exception as error:
            self.recorder.emit("decisions.jsonl", "selection_error", **shared, error=repr(error))
            raise
        finally:
            self.policy_rng.setstate(random.getstate())
            random.setstate(outside_rng)
        self.recorder.emit("decisions.jsonl", "selected", **shared,
                           forced_switch=battle.force_switch,
                           action=str(action), action_kind="move" if isinstance(action.order, Move) else "switch",
                           policy_call_ns=elapsed)
        return action

    def _battle_finished_callback(self, battle):
        if self.lifecycle is not None:
            return self.research_finished(battle)
        outcome = "win" if battle.won is True else "loss" if battle.lost is True else "tie"
        result = dict(player=self.player_id, battle_id=battle.battle_tag,
                      player_role=battle.player_role, turns=battle.turn, outcome=outcome)
        self.finished_results[battle.battle_tag] = result
        self.recorder.emit("results.jsonl", "battle_finished", **result)
        super()._battle_finished_callback(battle)


class RecordedTeacher(RecordedPolicy, DeterministicHeuristicsPlayer):
    pass


class RecordedMaxPower(RecordedPolicy, MaxBasePowerPlayer):
    pass


class RecordedHeuristics(RecordedPolicy, SimpleHeuristicsPlayer):
    pass


POLICIES = {
    "deterministic_heuristics": RecordedTeacher,
    "max_base_power": RecordedMaxPower,
    "simple_heuristics": RecordedHeuristics,
    # Same transport/lifecycle; its selector replaces only the decision callback.
    "candidate_transformer": RecordedHeuristics,
}


async def play(recorder, settings, teams):
    from poke_env.ps_client import AccountConfiguration, ServerConfiguration
    from instinct.server import CONFIG

    loop = asyncio.get_running_loop()
    fatal = loop.create_future()
    players, listeners, handlers = [], [], []
    replays = recorder.root / "replays"
    replays.mkdir()
    server = ServerConfiguration(f"ws://{CONFIG['host']}:{CONFIG['port']}/showdown/websocket",
                                 f"http://{CONFIG['host']}:{CONFIG['port']}/action.php?")
    try:
        for side in ("p1", "p2"):
            policy = POLICIES[settings["players"][side]["ai"]]
            selector = None
            if settings['players'][side]['ai'] == 'candidate_transformer':
                from instinct.learning_run import checkpoint_selector
                selector = checkpoint_selector(settings, side)
            # Names are unique per run, under Showdown's 18-character limit.
            username = f"Inst{recorder.run_id[-8:]}{side}"
            player = policy(recorder=recorder, player_id=side, fatal=fatal,
                            max_turns=settings["battle"]["max_turns"],
                            research_lifecycle=settings.get("research_lifecycle", False),
                            model_selector=selector,
                            account_configuration=AccountConfiguration(username, None),
                            battle_format="gen4ou", server_configuration=server,
                            team=teams[side], max_concurrent_battles=1,
                            save_replays=str(replays), loop=loop,
                            log_level=logging.INFO, start_listening=False)
            players.append(player)
            player.research_deadline = settings.get("deadline_monotonic")
            for handler in list(player.logger.handlers):
                player.logger.removeHandler(handler)
                handler.close()
            handler = ProtocolLog(recorder, side, fatal, player.latest,
                                  closing=lambda p=player: p.lifecycle is not None and p.lifecycle.closing)
            player.logger.addHandler(handler)
            handlers.append(handler)
            listeners.append(asyncio.create_task(player.ps_client.listen()))

        for index in range(settings["battle"]["count"]):
            policy_seeds = (settings["policy_seeds"][index] if settings.get("policy_seeds") else
                            {p.player_id: settings["python_seed"] + 2 * index + side for side, p in enumerate(players)})
            for player in players:
                seed = policy_seeds[player.player_id]
                player.policy_rng.seed(seed if seed is not None else 0)
            recorder.emit("control.jsonl", "battle_start", index=index + 1, policy_seeds=policy_seeds,
                          engine_seed=settings["engine_seeds"][index] if settings.get("engine_seeds") else None)
            task = asyncio.create_task(players[0].battle_against(players[1], n_battles=1))
            try:
                timeout = settings["battle"]["timeout_seconds"]
                if settings.get("deadline_monotonic") is not None:
                    timeout = max(0, min(timeout, settings["deadline_monotonic"] - time.monotonic()))
                done, _ = await asyncio.wait([task, fatal, *listeners],
                                             timeout=timeout,
                                             return_when=asyncio.FIRST_COMPLETED)
                if fatal.done():
                    raise fatal.result()
                if any(listener.done() for listener in listeners):
                    raise ConnectionError("A player connection ended before completion")
                if task not in done:
                    raise TimeoutError("battle_timeout: battle did not finish in time")
                await task
                if any(len(p.finished_results) != index + 1 for p in players):
                    raise RuntimeError("Missing terminal records from a player")
                if settings.get("completion_path"):
                    from instinct.records import write_json
                    from pathlib import Path
                    target = Path(settings["completion_path"])
                    pending = target.with_suffix(".tmp")
                    write_json(pending, dict(completed_monotonic=time.monotonic()))
                    pending.replace(target)
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        if set(players[0].finished_results) != set(players[1].finished_results):
            raise RuntimeError("Player battle identifiers differ")
    finally:
        for player in players:
            if player.lifecycle is not None:
                player.lifecycle.closing = True
        for player in players:
            for battle in player.battles.values():
                if not battle.finished:
                    recorder.emit("results.jsonl", "battle_interrupted", player=player.player_id,
                                   battle_id=battle.battle_tag, turns=battle.turn,
                                   outcome="interrupted", decision_id=player.latest.get(battle.battle_tag))
        # Close sockets and drain dispatch tasks before removing record handlers.
        for player in players:
            if hasattr(player.ps_client, "websocket"):
                await player.ps_client.websocket.close()
        for listener in listeners:
            if not listener.done():
                listener.cancel()
        await asyncio.gather(*listeners, return_exceptions=True)
        dispatch = [task for p in players for task in p.ps_client._active_tasks]
        for task in dispatch:
            if not task.done():
                task.cancel()
        await asyncio.gather(*dispatch, return_exceptions=True)
        for player, handler in zip(players, handlers):
            player.logger.removeHandler(handler)
            handler.close()
