"""Offline prefix replay; recorded integration cases skip without local evidence."""
import copy
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from poke_env.player import SimpleHeuristicsPlayer,Player
from poke_env.ps_client import PSClient

from instinct.observation_replay import ObservationReplay,call_original,differences,canonical_model_input,digest

SOURCE=Path('work/learning-runs/p5-20261125/teacher/20261125-123613-7741c790/episode-0001-attempt-1')


class ReplayUnitChecks(unittest.TestCase):
    def test_missing_none_is_not_silently_equal(self):
        self.assertTrue(differences({'private':None},{}))

    def test_original_random_fallback_resets_private_rng_and_preserves_global(self):
        class Input:
            active_pokemon=None
            opponent_active_pokemon=None
            valid_orders=['first','second','third']
        teacher=object.__new__(SimpleHeuristicsPlayer)
        initial=random.Random(47).getstate()
        outside=random.getstate()
        a,after=call_original(teacher,Input(),initial)
        b,again=call_original(teacher,Input(),initial)
        self.assertEqual((a,after),(b,again))
        self.assertNotEqual(initial,after)
        self.assertEqual(outside,random.getstate())
        with patch.object(SimpleHeuristicsPlayer,'choose_move',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError):call_original(teacher,Input(),initial)
        self.assertEqual(outside,random.getstate())


@unittest.skipUnless(SOURCE.exists(),'Optional local P5 validation evidence absent')
class RecordedReplayChecks(unittest.TestCase):
    def test_sample_selection_keeps_player_roles_and_is_deterministic(self):
        from instinct.observation_replay import latency_sample_catalog
        from instinct.model_input import InputSchema
        from instinct.research import build_manifest
        schema=InputSchema();manifest=build_manifest(verify_runtime=False)
        episodes=[(SOURCE,'bc_development/c0/T09-T29/r1')]
        a=latency_sample_catalog(manifest,episodes,schema=schema)
        self.assertEqual(a,latency_sample_catalog(manifest,episodes,schema=schema))
        self.assertEqual((a['actual_states'],a['covered_roles']),(4,2))
        for row in a['samples']:
            self.assertTrue(row['decision_id'].startswith(row['player']+'-'))
            self.assertEqual(row['role'],['T09','T29'] if row['player']=='p1' else ['T29','T09'])
        empty=latency_sample_catalog(manifest,[],schema=schema)
        self.assertEqual(empty['actual_states'],0)
        self.assertEqual(len(empty['missing_roles']),12)

    def test_changed_files_and_future_provenance_are_rejected(self):
        replay=ObservationReplay(SOURCE,'p1')
        replay.hashes['observations.jsonl']='0'*64
        with self.assertRaisesRegex(ValueError,'evidence changed'):replay.replay('p1-000001')
        replay=ObservationReplay(SOURCE,'p2')
        target=next(r for r in replay.observations if r['decision_id']=='p2-000022')
        evidence=next(m['status_evidence'] for m in target['observation']['opponent_team'].values()
                      if m.get('status_evidence'))
        evidence['batch_sequence']=10**9
        with self.assertRaisesRegex(ValueError,'provenance'):replay.replay('p2-000022')

    def test_real_normal_forced_and_other_perspective_inputs_match(self):
        from instinct.model_input import InputSchema
        from instinct.observation_input import ObservationInput
        schema=InputSchema();adapter=ObservationInput(schema)
        for side,decision in [('p1','p1-000001'),('p1','p1-000018'),('p2','p2-000023')]:
            replay=ObservationReplay(SOURCE,side)
            outside=random.getstate()
            with (patch.object(Player,'__init__',side_effect=AssertionError('No network player initialization')),
                  patch.object(PSClient,'send_message',side_effect=AssertionError('No network sends'))):
                result=replay.replay(decision)
            self.assertEqual(outside,random.getstate())
            self.assertEqual(result.visible['legal_actions'],[str(o) for o in result.battle.valid_orders])
            self.assertEqual(digest(canonical_model_input(schema,adapter(result.visible))),
                             digest(canonical_model_input(schema,adapter(result.row['observation']))))
            self.assertEqual(result.action,replay.decisions[decision]['action'])
            self.assertNotIn(f'protocol-{"p2" if side=="p1" else "p1"}.jsonl',replay.files)
            for mon in result.visible['opponent_team'].values():
                self.assertFalse({'stats','current_hp','max_hp'} & mon.keys())

    def test_future_tail_is_not_parsed_and_visible_corruption_is_rejected(self):
        replay=ObservationReplay(SOURCE,'p1')
        target=replay.observations[0]
        expected=replay.replay(target['decision_id'])
        batch=next(b for b in replay.batches if b['sequence']==target['batch_sequence'])
        batch['messages'][target['message_index']+1:]=[['','unsupported_future_event','PRIVATE_FUTURE']]
        for row in replay.observations[1:]:row['observation']={'future_private_poison':True}
        again=replay.replay(target['decision_id'])
        self.assertEqual(expected.visible,again.visible)
        self.assertEqual(expected.rng_before,again.rng_before)
        target['observation']['weather']={'rain':1}
        with self.assertRaisesRegex(ValueError,'observation differs'):replay.replay(target['decision_id'])

    def test_rng_and_teacher_repeated_call_do_not_mutate_observation(self):
        from instinct.records import observation
        result=ObservationReplay(SOURCE,'p1').replay('p1-000018')
        before=copy.deepcopy(result.visible)
        for _ in range(2):
            action,rng=call_original(result.teacher,result.battle,result.rng_before)
            self.assertEqual((action,rng),(result.action,result.rng_after))
            self.assertEqual(before,observation(result.battle,result.knowledge))
