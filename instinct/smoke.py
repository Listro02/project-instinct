"""Run bounded gen4ou setup checks; no training or benchmark claims."""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import json
import logging
import platform
import random
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from poke_env.battle import Move
from poke_env.player import MaxBasePowerPlayer
from poke_env.ps_client import AccountConfiguration, ServerConfiguration

from instinct.server import CONFIG, ROOT, SERVER, revision, running_server
from instinct.teacher import DeterministicHeuristicsPlayer


class CheckedTeacher(DeterministicHeuristicsPlayer):
    def __init__(self, trace: Path, **kwargs):
        self.trace = trace
        self.counts = {"decisions": 0, "moves": 0, "switches": 0, "forced_switches": 0}
        super().__init__(**kwargs)

    def choose_move(self, battle):
        rng_before = random.getstate()
        started = time.perf_counter_ns()
        action = super().choose_move(battle)
        elapsed = time.perf_counter_ns() - started
        again = super().choose_move(battle)
        if str(action) != str(again) or rng_before != random.getstate():
            raise AssertionError("Teacher is not repeatable or consumes Python RNG")
        legal = [str(order) for order in battle.valid_orders]
        if str(action) not in legal:
            raise AssertionError(f"Illegal teacher action: {action}; options={legal}")
        if battle.wait:
            return action
        self.counts["decisions"] += 1
        self.counts["moves" if isinstance(action.order, Move) else "switches"] += 1
        self.counts["forced_switches"] += int(battle.force_switch)
        record = {
            "battle": battle.battle_tag, "turn": battle.turn,
            "forced_switch": battle.force_switch, "legal_actions": legal,
            "action": str(action), "teacher_call_ns": elapsed,
            # Only the visible active opponent is recorded; no server-internal team.
            "active": battle.active_pokemon.species if battle.active_pokemon else None,
            "active_hp_fraction": battle.active_pokemon.current_hp_fraction if battle.active_pokemon else None,
            "opponent_active": battle.opponent_active_pokemon.species if battle.opponent_active_pokemon else None,
        }
        with self.trace.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record) + "\n")
        return action


def validate_teams() -> list[str]:
    code = """
const fs = require('fs');
const {Teams} = require('./dist/sim/teams.js');
const {TeamValidator} = require('./dist/sim/team-validator.js');
const team = Teams.import(fs.readFileSync(process.argv[1], 'utf8'));
if (!team || team.length !== 6) throw Error('Fixture must have six members');
const errors = TeamValidator.get('gen4ou').validateTeam(team);
if (errors) { console.error(errors.join('\\n')); process.exit(1); }
"""
    teams = []
    for name in ("smoke-a", "smoke-b"):
        path = ROOT / f"fixtures/teams/{name}.txt"
        subprocess.run([shutil.which("node"), "-e", code, str(path)], cwd=SERVER, check=True)
        teams.append(path.read_text(encoding="utf-8"))
    return teams


async def battles(output: Path, count: int, teams: list[str]) -> dict:
    random.seed(42)  # The opponent may use random replacement; server RNG is separate.
    server = ServerConfiguration(
        f"ws://{CONFIG['host']}:{CONFIG['port']}/showdown/websocket",
        f"http://{CONFIG['host']}:{CONFIG['port']}/action.php?",
    )
    common = dict(battle_format="gen4ou", server_configuration=server,
                  log_level=logging.WARNING, max_concurrent_battles=1,
                  save_replays=str(output / "replays"))
    (output / "replays").mkdir()
    teacher = CheckedTeacher(trace=output / "decisions.jsonl", team=teams[0],
                             account_configuration=AccountConfiguration("InstinctTeacher", None), **common)
    opponent = MaxBasePowerPlayer(team=teams[1],
                                 account_configuration=AccountConfiguration("InstinctCheck", None), **common)
    started = time.perf_counter()
    try:
        await asyncio.wait_for(teacher.battle_against(opponent, n_battles=count), timeout=180)
        if teacher.n_finished_battles != count or opponent.n_finished_battles != count:
            raise AssertionError("Not all requested battles finished")
        if not teacher.counts["moves"] or not teacher.counts["forced_switches"]:
            raise AssertionError("Smoke run did not exercise moves and forced replacement")
        return {
            "status": "passed", "purpose": "environment verification only",
            "finished_battles": teacher.n_finished_battles,
            "counts": teacher.counts, "elapsed_seconds": time.perf_counter() - started,
            "battles": [{"id": b.battle_tag, "turns": b.turn, "teacher_won": b.won}
                        for b in teacher.battles.values()],
            "determinism_check": "Repeated each teacher call; same action and unchanged Python RNG",
            "limitations": "Server RNG not pinned; smoke fixtures are not the experiment team pool",
        }
    finally:
        await asyncio.gather(teacher.ps_client.stop_listening(), opponent.ps_client.stop_listening())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--battles", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.battles <= 10:
        parser.error("Setup check allows 1 to 10 battles")
    output = ROOT / "work/smoke" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output.mkdir(parents=True)
    teams = validate_teams()
    with running_server(output / "server.log"):
        result = asyncio.run(battles(output, args.battles, teams))
    result["environment"] = {
        "python": platform.python_version(), "os": platform.platform(),
        "poke_env": importlib.metadata.version("poke-env"), "showdown_revision": revision(),
        "node": subprocess.check_output([shutil.which("node"), "--version"], text=True).strip(),
        "format": CONFIG["format"], "team_size": 6,
    }
    (output / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"Artifacts: {output}")


if __name__ == "__main__":
    main()
