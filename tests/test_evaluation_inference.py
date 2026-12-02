"""F2 export/load/action invariants; synthetic selection metadata, no battles or updates."""
import copy
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import torch

import test_learning as helpers
from instinct.evaluation_inference import (FIELDS,EvaluationPolicy,export_selected_snapshot,
    load_evaluation_snapshot,selected_weights)
from instinct.learning import LearningSession,weights_hash
from instinct.research import ROOT,sha


class EvaluationInferenceChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helpers.LearningChecks.setUpClass()

    def setUp(self):
        self.h=helpers.LearningChecks()
        self.manifest,self.schema=self.h.manifest,self.h.schema
        self.session=self.h.session()
        # Deliberately synthetic validation/selection; never a research checkpoint.
        self.session.record_bc_validation(dict(ce=1.0,n=2,accuracy=0.5))
        self.directory=tempfile.TemporaryDirectory(dir=ROOT/'work/learning-runs')
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)

    def export(self,method='bc'):
        checkpoint=self.root/'source.pt';self.session.save(checkpoint)
        before=sha(checkpoint)
        result=export_selected_snapshot(checkpoint,self.manifest,self.schema,method,self.root,
                                        expected_checkpoint_sha256=before)
        self.assertEqual(sha(checkpoint),before)
        return result

    def load(self,result,**kwargs):
        return load_evaluation_snapshot(result['path'],self.manifest,self.schema,
                    expected_sha256=result['sha256'],method=result['method'],**kwargs)

    def test_bc_selected_not_latest_and_export_does_not_start_rl(self):
        expected=copy.deepcopy(self.session.best_actor)
        with torch.no_grad():self.session.model.score.weight.add_(0.25)
        rng=torch.get_rng_state().clone();outside=random.getstate()
        with patch.object(LearningSession,'start_rl',side_effect=AssertionError('No RL initialization')):
            result=self.export()
        self.assertTrue(torch.equal(rng,torch.get_rng_state()))
        self.assertEqual(outside,random.getstate())
        loaded,metadata=self.load(result)
        self.assertEqual(metadata['scope'],'selected')
        self.assertTrue(all(torch.equal(v,loaded.state_dict()[k]) for k,v in expected.items()))
        self.assertFalse(torch.equal(self.session.model.score.weight,loaded.score.weight))
        self.assertTrue(bool((loaded.value.weight==0).all()))
        self.assertEqual(self.session.phase,'bc')

    def test_worker_only_loads_snapshot_freezes_weights_and_preserves_rng(self):
        result=self.export()
        original_load=torch.load
        def only_snapshot(path,*a,**kw):
            self.assertEqual(Path(path),Path(result['path']))
            return original_load(path,*a,**kw)
        rng=torch.get_rng_state().clone();outside=random.getstate()
        with (patch('torch.load',side_effect=only_snapshot) as reader,
              patch('torch.optim.AdamW',side_effect=AssertionError('No worker optimizer')),
              patch.object(LearningSession,'load',side_effect=AssertionError('No worker training-state load'))):
            loaded,_=self.load(result)
            self.assertEqual(reader.call_count,1)
            policy=EvaluationPolicy('bc',model=loaded,schema=self.schema)
            observation=helpers.fixture_observations()[0]
            before=copy.deepcopy(observation);model_hash=weights_hash(loaded)
            a=policy.choose(observation);scores=policy.last['output']['logits'].clone()
            b=policy.choose(observation)
            self.assertEqual(a,b)
            self.assertIn(a,observation['legal_actions'])
            self.assertTrue(torch.equal(scores,policy.last['output']['logits']))
            self.assertTrue(all(not v.requires_grad for v in policy.last['output'].values()))
            self.assertTrue(all(not p.requires_grad and p.grad is None for p in loaded.parameters()))
            self.assertFalse(loaded.training)
            self.assertEqual(weights_hash(loaded),model_hash)
            self.assertEqual(observation,before)
        self.assertTrue(torch.equal(rng,torch.get_rng_state()))
        self.assertEqual(outside,random.getstate())
        payload=original_load(result['path'],map_location='cpu',weights_only=False)
        self.assertEqual(set(payload),FIELDS)

    def test_rl_requires_selection_and_exports_best_not_latest(self):
        self.session.start_rl(checkpoint_sha256='synthetic-fixture-only')
        with self.assertRaisesRegex(ValueError,'No RL-selected'):
            selected_weights(self.session.state(),'bc_rl')
        events=self.manifest['schedule']['rl_events']
        self.session.rl['event']=next(i for i,e in enumerate(events)
            if e['kind']=='evaluate' and e['checkpoint']!=events[0]['checkpoint'])
        self.h.development(self.session)
        expected=copy.deepcopy(self.session.best_rl)
        with torch.no_grad():self.session.model.score.bias.add_(0.5)
        result=self.export('bc_rl');loaded,metadata=self.load(result)
        self.assertGreater(metadata['provenance']['selection']['cycle'],0)
        self.assertTrue(all(torch.equal(v,loaded.state_dict()[k]) for k,v in expected.items()))
        self.assertNotEqual(weights_hash(loaded),weights_hash(self.session.model))

    def test_wrong_hash_role_runtime_source_and_parameter_shape_are_rejected(self):
        result=self.export()
        with self.assertRaisesRegex(ValueError,'file changed'):
            load_evaluation_snapshot(result['path'],self.manifest,self.schema,expected_sha256='0'*64,method='bc')
        with self.assertRaisesRegex(ValueError,'role differs'):
            load_evaluation_snapshot(result['path'],self.manifest,self.schema,
                                     expected_sha256=result['sha256'],method='bc_rl')
        payload=torch.load(result['path'],map_location='cpu',weights_only=False)
        cases=[('scope','diagnostic','Diagnostic snapshots'),('runtime',{},'runtime'),
               ('source_sha256',{},'source'),('identity','wrong','identity')]
        for field,value,message in cases:
            bad=dict(payload);bad[field]=value;path=self.root/'bad.pt';torch.save(bad,path)
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,message):
                load_evaluation_snapshot(path,self.manifest,self.schema,expected_sha256=sha(path),method='bc')
        bad=copy.deepcopy(payload);bad['model']['score.weight']=torch.ones(1,1)
        path=self.root/'bad.pt';torch.save(bad,path)
        with self.assertRaisesRegex(ValueError,'shape/dtype'):
            load_evaluation_snapshot(path,self.manifest,self.schema,expected_sha256=sha(path),method='bc')


if __name__=='__main__':unittest.main()
