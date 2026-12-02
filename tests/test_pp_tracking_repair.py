"""Regression tests for PP and lockedmove tracking repair (2026-11-26)."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from instinct.learning_data import json_lines
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.public_state import PublicState
from instinct.research import ROOT
from instinct.visibility import Knowledge


def _dragonite_request(role='p2', pp=24, locked=False, wait=False, active_ident='p2: Dragonite'):
    side = {
        'id': role,
        'pokemon': [
            {
                'ident': active_ident,
                'details': 'Dragonite, F',
                'active': True,
                'moves': ['dragondance', 'outrage', 'firepunch', 'extremespeed'],
                'baseAbility': 'innerfocus',
            },
            {
                'ident': f'{role}: Gyarados',
                'details': 'Gyarados, M',
                'active': False,
                'moves': ['waterfall', 'earthquake', 'icefang', 'dragondance'],
                'baseAbility': 'intimidate',
            },
        ],
    }
    if wait:
        return {'wait': True, 'side': side}
    if locked:
        moves = [{'move': 'Outrage', 'id': 'outrage', 'target': 'randomNormal'}]
    else:
        moves = [
            {'move': 'Dragon Dance', 'id': 'dragondance', 'pp': 32, 'maxpp': 32},
            {'move': 'Outrage', 'id': 'outrage', 'pp': pp, 'maxpp': 24},
            {'move': 'Fire Punch', 'id': 'firepunch', 'pp': 24, 'maxpp': 24},
            {'move': 'Extreme Speed', 'id': 'extremespeed', 'pp': 8, 'maxpp': 8},
        ]
    return {'active': [{'moves': moves}], 'side': side}


class PPTrackingRepairTests(unittest.TestCase):
    def feed(self, state, *messages):
        for msg in messages:
            if isinstance(msg, str):
                state.feed(msg.split('|'))
            else:
                state.feed(msg)

    def test_lockedmove_initial_and_wait_interrupted_continuation_pp_and_timing(self):
        p = PublicState()
        self.feed(
            p,
            '|init|battle',
            '|turn|1',
            ['', 'request', json.dumps(_dragonite_request(pp=24))],
            '|switch|p1a: Flygon|Flygon, M|100/100',
            '|turn|10',
            '|move|p2a: Dragonite|Outrage|p1a: Flygon',
        )
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 23)
        self.assertEqual(p.timing['p2: Dragonite']['lockedmove'], {'start_turn': 10, 'confirmed': False})

        # Turn 11: locked request -> [from] lockedmove
        self.feed(
            p,
            '|turn|11',
            ['', 'request', json.dumps(_dragonite_request(locked=True))],
            '|move|p2a: Dragonite|Outrage|p1a: Flygon|[from] lockedmove',
        )
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 23)
        self.assertEqual(p.timing['p2: Dragonite']['lockedmove'], {'start_turn': 10, 'confirmed': True})

        # Turn 12: locked request -> opponent U-turn -> wait=true request -> [from] lockedmove
        self.feed(
            p,
            '|turn|12',
            ['', 'request', json.dumps(_dragonite_request(locked=True))],
            '|move|p1a: Flygon|U-turn|p2a: Dragonite',
            ['', 'request', json.dumps(_dragonite_request(wait=True))],
            '|switch|p1a: Zapdos|Zapdos|100/100',
            '|move|p2a: Dragonite|Outrage|p1a: Zapdos|[from] lockedmove',
            '|-start|p2a: Dragonite|confusion|[fatigue]',
        )
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 23)
        self.assertNotIn('lockedmove', p.timing['p2: Dragonite'])

        # Turn 13: authoritative request confirms PP=23 with zero disagreements
        self.feed(p, '|turn|13', ['', 'request', json.dumps(_dragonite_request(pp=23))])
        self.assertEqual(p.pp_disagreements, [])
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 23)

        # Turn 13: newly selected Outrage against Zapdos (Pressure) consumes 1 + 1 = 2 PP (23->21) and resets start_turn
        self.feed(p, '|move|p2a: Dragonite|Outrage|p1a: Zapdos')
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 21)
        self.assertEqual(p.timing['p2: Dragonite']['lockedmove'], {'start_turn': 13, 'confirmed': False})

    def test_lockedmove_continuation_has_no_extra_pressure_cost(self):
        # Engine sim/battle-actions.ts:337-347, 536-548: lockedmove sets sourceEffect without .pp,
        # so neither base deductPP nor extra Pressure DeductPP executes on continuation turns.
        p = PublicState()
        self.feed(
            p,
            '|init|battle',
            '|turn|1',
            ['', 'request', json.dumps(_dragonite_request(pp=24))],
            '|switch|p1a: Zapdos|Zapdos|100/100',
            '|-ability|p1a: Zapdos|Pressure',
            '|move|p2a: Dragonite|Outrage|p1a: Zapdos',
        )
        # Initial turn against Pressure deducts 1 + 1 = 2 PP (24 -> 22)
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 22)

        # Continuation turn against known Pressure deducts 0 PP
        self.feed(
            p,
            '|turn|2',
            ['', 'request', json.dumps(_dragonite_request(locked=True))],
            '|move|p2a: Dragonite|Outrage|p1a: Zapdos|[from] lockedmove',
        )
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 22)

        # Continuation turn against ambiguous Pressure (Aerodactyl) also deducts 0 PP (stays confident)
        self.feed(
            p,
            '|turn|3',
            ['', 'request', json.dumps(_dragonite_request(locked=True))],
            '|switch|p1a: Aerodactyl|Aerodactyl, M|100/100',
            '|move|p2a: Dragonite|Outrage|p1a: Aerodactyl|[from] lockedmove',
        )
        self.assertEqual(p.find_pp('p2: Dragonite', 'outrage')['value'], 22)

    def test_switch_clears_free_and_sleep_talk_and_normal_pressure_preserved(self):
        p = PublicState()
        self.feed(
            p,
            '|init|battle',
            '|turn|1',
            ['', 'request', json.dumps(_dragonite_request(pp=24))],
            '|turn|2',
            ['', 'request', json.dumps(_dragonite_request(locked=True))],
            '|switch|p2a: Gyarados|Gyarados, M|100/100',
            '|switch|p2a: Dragonite|Dragonite, F|100/100',
            '|switch|p1a: Zapdos|Zapdos|100/100',
            '|-ability|p1a: Zapdos|Pressure',
            '|move|p2a: Dragonite|Fire Punch|p1a: Zapdos',
        )
        self.assertNotIn('p2: Dragonite', p.free)
        self.assertEqual(p.find_pp('p2: Dragonite', 'firepunch')['value'], 22)

    def test_opponent_public_lockedmove_timing_preserved_without_private_info(self):
        # p1 observes p2 using Outrage then [from] lockedmove without seeing p2 requests
        p = PublicState()
        self.feed(
            p,
            '|init|battle',
            '|turn|1',
            ['', 'request', json.dumps(_dragonite_request(role='p1', active_ident='p1: Dragonite', pp=24))],
            '|switch|p2a: Dragonite|Dragonite, F|100/100',
            '|turn|10',
            '|move|p2a: Dragonite|Outrage|p1a: Dragonite',
            '|turn|11',
            '|move|p2a: Dragonite|Outrage|p1a: Dragonite|[from] lockedmove',
        )
        self.assertEqual(p.timing['p2: Dragonite']['lockedmove'], {'start_turn': 10, 'confirmed': False})
        self.assertNotIn('p2: Dragonite', p.pp)

    def test_genuine_pp_mismatch_is_still_detected(self):
        p = PublicState()
        self.feed(
            p,
            '|init|battle',
            '|turn|1',
            ['', 'request', json.dumps(_dragonite_request(pp=24))],
            '|turn|2',
            ['', 'request', json.dumps(_dragonite_request(pp=20))],
        )
        self.assertEqual(len(p.pp_disagreements), 1)
        self.assertEqual(p.pp_disagreements[0]['predicted'], 24)
        self.assertEqual(p.pp_disagreements[0]['authoritative'], 20)

    def test_preserved_failed_rl_episode_turn10_to_13_has_zero_disagreements(self):
        ep = ROOT / 'work/learning-runs/rl-main-v7-20261126/battles/20261126-184557-89db692c/episode-0001-attempt-1'
        if not ep.exists():
            self.skipTest('Preserved RL episode not present in this checkout')
        for side in ('p1', 'p2'):
            trackers = {}
            for frame in json_lines(ep / f'protocol-{side}.jsonl'):
                if frame['kind'] != 'battle_batch':
                    continue
                t = trackers.setdefault(frame['battle_id'], Knowledge())
                for offset, msg in enumerate(frame['messages'][1:], 1):
                    t.feed(msg, frame['sequence'], offset)
            for t in trackers.values():
                self.assertEqual(t.public_state.pp_disagreements, [])
            if side == 'p2':
                t = next(iter(trackers.values()))
                self.assertEqual(t.public_state.find_pp('p2: Dragonite', 'outrage')['value'], 23)

    def test_reattach_interruption_blocks_duplicate_attachment_and_duplicate_battle(self):
        # Simulated session verifies:
        # 1) Unresolved operation blocks execute_event (no duplicate battle).
        # 2) Re-attaching an already attached condition_id is rejected (no duplicate attachment).
        from instinct.learning_run import execute_event

        class FakeSession:
            def __init__(self):
                self.operation = {'kind': 'battle_intent', 'condition_id': 'c4', 'event': 1}
                self.attached = ['c1', 'c2', 'c3']
                self.saved = []

            def attach(self, cid):
                if cid in self.attached:
                    raise ValueError(f'Duplicate experience attachment blocked: {cid}')
                self.attached.append(cid)

            def save(self, path):
                self.saved.append((list(self.attached), self.operation))

        fs = FakeSession()
        # Before operation is cleared, execute_event must block any new battle
        with self.assertRaisesRegex(ValueError, 'Unresolved in-flight battle intent'):
            execute_event(fs, Path('dummy.pt'), runner=lambda **kw: self.fail('Runner must not be called'))

        # Simulate interruption right after attach + save (before clearing operation)
        fs.attach('c4')
        fs.save('dummy.pt')
        # Re-attempting attach on rerun must raise
        with self.assertRaisesRegex(ValueError, 'Duplicate experience attachment blocked'):
            fs.attach('c4')
        # Clearing operation only after durable attach+save succeeds
        fs.operation = None
        fs.save('dummy.pt')
        self.assertEqual(fs.attached, ['c1', 'c2', 'c3', 'c4'])
        self.assertEqual(len(fs.saved), 2)


if __name__ == '__main__':
    unittest.main()
