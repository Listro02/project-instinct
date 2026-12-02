"""Deep ownership, replacement guards and boundary validation for fixed raw data."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch

import test_learning as helpers
from instinct.fixed_data import FixedData, freeze, thaw
from instinct.learning import LearningSession
from instinct.learning_data import digest


class FixedDataChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helpers.LearningChecks.setUpClass()

    def setUp(self):
        self.h = helpers.LearningChecks()

    def test_nested_ownership_and_canonical_hash_unchanged(self):
        original = {'a': [{'flags': [1, 0], 'number': .25, 'ref': {'ref': ['ENTITY', 0]}}]}
        fixed = FixedData.capture('test', 'fingerprint', original)
        before = copy.deepcopy(original)
        self.assertEqual(digest(original), digest(fixed.value))
        self.assertEqual(thaw(fixed.value), original)
        original['a'][0]['flags'][0] = 7
        self.assertEqual(thaw(fixed.value), before)
        with self.assertRaises(TypeError):fixed.value['a'][0]['number'] = 4
        with self.assertRaises(TypeError):fixed.value['a'][0]['flags'][0] = 4
        with self.assertRaises(TypeError):fixed.value._FrozenMap__data['a'] = ()
        with self.assertRaises(TypeError):fixed.value.extra = 1
        detached = thaw(fixed.value);detached['a'][0]['number'] = 9
        self.assertEqual(thaw(fixed.value), before)
        with self.assertRaises(TypeError):freeze({'x': torch.ones(1)})
        with self.assertRaises(TypeError):freeze({'x': float('nan')})

    def test_bc_source_alias_and_replacement_are_separate(self):
        session = LearningSession(self.h.manifest, schema=self.h.schema)
        train, dev = self.h.dataset('train', 3), self.h.dataset('development', 2)
        session.set_bc_data(train, dev)
        before = thaw(session.train_data)
        train['rows'][0]['action'] = 999
        self.assertEqual(thaw(session.train_data), before)
        with self.assertRaises(TypeError):session.train_data['rows'][0]['input']['records'][0]['kind'] = 'OTHER'
        session.train_data = freeze(before)  # Equal values do not authorize root replacement.
        with self.assertRaisesRegex(ValueError, 'replaced'):session.advance_bc()
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, 'replaced'):session.save(Path(d)/'latest.pt')

    def test_readonly_parser_preserves_plain_record_contents_and_still_validates(self):
        for sample in self.h.samples:
            plain = self.h.schema.serialize(sample)
            fixed = freeze(plain)
            parsed = self.h.schema.deserialize(fixed)
            self.assertEqual(self.h.schema.serialize(parsed), plain)
            detached = thaw(fixed)
            detached['records'][0]['fields']['self_ref']['value']['ref'][0] = 'MOVE'
            with self.assertRaises(ValueError):self.h.schema.deserialize(freeze(detached))

    def test_no_full_content_digest_in_hot_update_or_repeated_save(self):
        session = self.h.rl_session();self.h.fill_batch(session)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt';session.save(path)
            # Fixed source records have already passed boundary validation and preparation.
            with patch('instinct.learning.digest', side_effect=AssertionError('Repeated full JSON hash')), \
                 patch('instinct.checkpoint_storage.digest', side_effect=AssertionError('Repeated artifact JSON hash')), \
                 patch.object(session.schema, 'deserialize', wraps=session.schema.deserialize) as parser:
                session.advance_rl();session.save(path)
                self.assertEqual(parser.call_count, 0)
            restored = LearningSession.load(path, self.h.manifest, schema=self.h.schema)
            with self.assertRaises(TypeError):restored.rl['pending']['rows'][0]['old_value'] = 12
            restored.rl['pending']['targets_sha256'] = 'replaced'
            with self.assertRaisesRegex(ValueError, 'Fixed experience'):restored.advance_rl()

    def test_partial_collection_resume_seals_and_keeps_owned_episode(self):
        session = self.h.rl_session();session.begin_collection()
        cid = session.batch_spec()['battles'][0]['id']
        sample = self.h.samples[0]
        with torch.no_grad():out = session.model([sample])
        from instinct.learning import weights_hash
        row = dict(input=session.schema.serialize(sample), action=0, old_value=0., reward=1., advantage=1.,
                   old_logp=float(out['logits'].log_softmax(-1)[0, 0]), condition_id=cid,
                   model_version=weights_hash(session.model), decision_id='partial')
        session.attach_experience(cid, [row], normal_completion=True)
        row['reward'] = -1
        self.assertEqual(session.rl['pending']['rows'][0]['reward'], 1)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt';session.save(path)
            restored = LearningSession.load(path, self.h.manifest, schema=self.h.schema)
            self.assertEqual(thaw(restored.rl['pending']['rows']), thaw(session.rl['pending']['rows']))
            with self.assertRaises(TypeError):restored.rl['pending']['spec']['battles'][0]['id'] = 'bad'
            restored.save(path)

    def test_legacy_full_load_rechecks_targets_and_dataset_not_only_model_hash(self):
        session = self.h.rl_session();self.h.fill_batch(session)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'full.pt';saved = session.state()
            saved['rl']['pending']['rows'][0]['decision_id'] = 'changed-after-saving'
            torch.save(saved, path)
            with self.assertRaisesRegex(ValueError, 'Frozen targets'):LearningSession.load(path, self.h.manifest, schema=self.h.schema)
            bc = self.h.session();saved = bc.state();saved['train_data']['rows'][0]['action'] = 999
            torch.save(saved, path)
            with self.assertRaisesRegex(ValueError, 'hash'):LearningSession.load(path, self.h.manifest, schema=self.h.schema)


if __name__ == '__main__':unittest.main()
