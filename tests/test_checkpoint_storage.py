"""Raw-data externalization and inference-only snapshots preserve learner behavior."""
import copy
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import torch

import test_learning as helpers
from instinct.checkpoint_storage import absolute_reference,load_inference
from instinct.learning import LearningSession,weights_hash
from instinct.learning_data import digest
from instinct.learning_run import checkpoint_selector
from instinct.research import sha
from instinct.research_run import settings_for


class CheckpointStorageChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helpers.LearningChecks.setUpClass()

    def setUp(self):
        self.h=helpers.LearningChecks()
        self.manifest,self.schema=self.h.manifest,self.h.schema

    def raw(self,path):
        return torch.load(path,map_location='cpu',weights_only=False)

    def test_bc_reference_checkpoint_shares_data_and_writes_only_small_state_again(self):
        session=self.h.session()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'latest.pt';session.save(path)
            saved=self.raw(path)
            self.assertEqual(saved['version'],'learning-state-2')
            self.assertIsNone(saved['train_data']);self.assertIsNone(saved['dev_data'])
            refs=saved['data_references']['bc']
            self.assertEqual(set(refs),{'train_data','dev_data'})
            files={str(p):(sha(p),p.stat().st_mtime_ns) for p in Path(d,'data-artifacts').glob('*.pt')}
            self.assertEqual(len(files),2)
            with patch('torch.save',wraps=torch.save) as writer:
                session.save(Path(d)/'selected.pt')
                self.assertEqual(writer.call_count,1)  # The two datasets were not rewritten.
            self.assertEqual(files,{str(p):(sha(p),p.stat().st_mtime_ns) for p in Path(d,'data-artifacts').glob('*.pt')})
            restored=LearningSession.load(path,self.manifest,schema=self.schema)
            self.assertEqual(session.train_data,restored.train_data)
            self.assertEqual(session.dev_data,restored.dev_data)

    def test_missing_or_changed_artifact_blocks_load_and_save_without_regeneration(self):
        for change in ('missing','bytes'):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as d:
                session=self.h.session();path=Path(d)/'latest.pt';session.save(path)
                before=path.read_bytes();ref=self.raw(path)['data_references']['bc']['train_data']
                data=Path(absolute_reference(ref,path)['absolute_path'])
                if change=='missing':data.unlink()
                else:data.write_bytes(data.read_bytes()+b'corruption')
                with self.assertRaisesRegex(ValueError,'artifact'):
                    LearningSession.load(path,self.manifest,schema=self.schema)
                with self.assertRaisesRegex(ValueError,'artifact'):
                    session.save(path)
                self.assertEqual(before,path.read_bytes())

    def test_in_memory_dataset_mutation_is_not_saved_as_the_original_fixed_data(self):
        session=self.h.session()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'latest.pt';session.save(path);before=path.read_bytes()
            with self.assertRaises(TypeError):session.train_data['rows'][0]['action']=1
            session.save(path)

    def test_relocated_bundle_resolves_relative_data_references(self):
        with tempfile.TemporaryDirectory() as d:
            first=Path(d)/'original';second=Path(d)/'copied'
            session=self.h.session();session.save(first/'latest.pt')
            shutil.copytree(first,second)
            # Loading cannot accidentally rely on the original artifacts.
            for p in (first/'data-artifacts').glob('*.pt'):p.unlink()
            restored=LearningSession.load(second/'latest.pt',self.manifest,schema=self.schema)
            self.assertEqual(restored.train_data,session.train_data)
            restored.save(second/'latest.pt')

    def test_rl_episode_artifacts_stay_fixed_after_optimizer_updates_and_resume(self):
        session=self.h.rl_session();self.h.fill_batch(session)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'latest.pt';session.save(path)
            full=self.raw(path);refs=full['data_references']['rl']
            self.assertEqual(len(refs),8)
            self.assertNotIn('rows',full['rl']['pending'])
            frozen=digest(session.rl['pending']['rows'])
            artifact_state={r['path']:(r['sha256'],Path(absolute_reference(r,path)['absolute_path']).stat().st_mtime_ns) for r in refs}
            session.advance_rl();session.save(path)
            restored=LearningSession.load(path,self.manifest,schema=self.schema)
            self.assertEqual(frozen,digest(restored.rl['pending']['rows']))
            self.assertEqual(restored.rl['pending']['cursor'],32)
            self.assertEqual(artifact_state,{r['path']:(r['sha256'],Path(absolute_reference(r,path)['absolute_path']).stat().st_mtime_ns) for r in self.raw(path)['data_references']['rl']})
            with self.assertRaises(TypeError):restored.rl['pending']['rows'][0]['reward'] *= -1
            restored.rl['pending']['rows'] = list(restored.rl['pending']['rows'])
            with self.assertRaisesRegex(ValueError,'Fixed experience'):restored.advance_rl()
            with self.assertRaisesRegex(ValueError,'Fixed experience'):restored.save(path)

    def test_snapshot_contains_no_training_payload_and_worker_deserializes_once(self):
        session=self.h.rl_session()
        with tempfile.TemporaryDirectory() as d:
            path=session.export_inference(Path(d)/'inference');saved=self.raw(path)
            self.assertEqual(saved['version'],'inference-state-1')
            for field in ['train_data','dev_data','rl','bc','data_references','actor_optimizer','value_optimizer']:
                self.assertNotIn(field,saved)
            settings=settings_for(self.manifest,self.manifest['schedule']['rl_batches'][0]['battles'][0],600,path)
            settings['model_checkpoint_sha256']=sha(path)
            with patch('torch.load',wraps=torch.load) as loader,patch.object(LearningSession,'load',side_effect=AssertionError('Training load in worker')):
                selector=checkpoint_selector(settings,'p1')
                self.assertEqual(loader.call_count,1)
            self.assertEqual(weights_hash(selector.model),weights_hash(session.model))
            session.model.eval()
            with torch.no_grad():
                a=session.model(self.h.samples);b=selector.model(self.h.samples)
            torch.testing.assert_close(a['logits'],b['logits'],atol=0,rtol=0)
            torch.testing.assert_close(a['value'],b['value'],atol=0,rtol=0)
            one=torch.Generator().manual_seed(891);two=torch.Generator().manual_seed(891)
            self.assertEqual(torch.multinomial(a['probabilities'][0],30,replacement=True,generator=one).tolist(),
                             torch.multinomial(b['probabilities'][0],30,replacement=True,generator=two).tolist())

    def test_same_weights_reuse_snapshot_and_tampering_is_never_overwritten(self):
        session=self.h.rl_session()
        with tempfile.TemporaryDirectory() as d:
            path=session.export_inference(Path(d)/'inference');before=path.read_bytes();modified=path.stat().st_mtime_ns
            self.assertEqual(path,session.export_inference(Path(d)/'inference'))
            self.assertEqual(path.stat().st_mtime_ns,modified)
            payload=self.raw(path);payload['model']['score.weight'].add_(.1);torch.save(payload,path)
            corrupted=path.read_bytes()
            with self.assertRaisesRegex(ValueError,'weights differ'):session.export_inference(Path(d)/'inference')
            self.assertEqual(path.read_bytes(),corrupted)
            with self.assertRaisesRegex(ValueError,'changed'):
                load_inference(path,self.manifest,self.schema,expected_sha256=__import__('hashlib').sha256(before).hexdigest())

    def test_full_legacy_layout_and_external_layout_resume_identically(self):
        session=self.h.rl_session();self.h.fill_batch(session)
        session.advance_rl()
        with tempfile.TemporaryDirectory() as d:
            old=Path(d)/'full.pt';new=Path(d)/'compact.pt'
            torch.save(session.state(),old);session.save(new)
            a=LearningSession.load(old,self.manifest,schema=self.schema)
            b=LearningSession.load(new,self.manifest,schema=self.schema)
            a.advance_rl();b.advance_rl()
            self.assertEqual(weights_hash(a.model),weights_hash(b.model))
            self.assertEqual(a.rl,b.rl)


if __name__=='__main__':unittest.main()
