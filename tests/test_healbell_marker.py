"""Saved protocol observation regression; no server or neural computations."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

from instinct.research import ROOT
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput,ident
from instinct.observation_replay import canonical_model_input


class HealBellMarkerChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive=ROOT/'work/diagnostics/healbell-repair-20261127/observation_input.parent.py'
        spec=importlib.util.spec_from_file_location('old_marker_adapter',archive)
        old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
        cls.schema=InputSchema();cls.old=old.ObservationInput(cls.schema);cls.new=ObservationInput(cls.schema)
        episode=ROOT/'work/research-runs/final-main-v7-hpfix-20261127/battle-8e28c68d85d39b59a81cef948463cb14e94116a77ef20ad5a12a6facab2701bc/attempt-1'
        for line in (episode/'observations.jsonl').open(encoding='utf-8'):
            obs=json.loads(line)['observation']
            if any(ident(k)=='healbell' for side in ('team','opponent_team') for mon in obs[side].values() for k in mon['effects']):
                cls.obs=obs;break
        else:raise AssertionError('Missing regression observation')

    def test_actual_failure_reproduced_and_only_activation_marker_omitted(self):
        with self.assertRaisesRegex(ValueError,'Unmapped current effect: healbell'):self.old(self.obs)
        clean=copy.deepcopy(self.obs)
        for side in ('team','opponent_team'):
            for mon in clean[side].values():
                mon['effects']={k:v for k,v in mon['effects'].items() if ident(k)!='healbell'}
        fixed=self.new(self.obs)
        self.assertIn('healbell',fixed.audit['excluded_raw_effects'])
        self.assertEqual(canonical_model_input(self.schema,fixed),canonical_model_input(self.schema,self.old(clean)))

    def test_cure_status_observation_is_not_removed(self):
        original=copy.deepcopy(self.obs);self.new(original)
        self.assertEqual(original,self.obs)

    def test_unknown_effect_still_fails(self):
        obs=copy.deepcopy(self.obs);next(iter(obs['team'].values()))['effects']['unregistered_marker']=0
        with self.assertRaisesRegex(ValueError,'unregisteredmarker'):self.new(obs)


if __name__=='__main__':unittest.main()
