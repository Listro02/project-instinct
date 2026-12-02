"""Cache invalidation/ownership and unchanged trainable calculations."""
import copy
import json
from dataclasses import FrozenInstanceError
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch

import test_learning as helpers
from instinct import evidence_cache
from instinct.fixed_data import freeze
from instinct.prepared_input import InputCache
from instinct.learning import weights_hash


class ReuseChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):helpers.LearningChecks.setUpClass()

    def setUp(self):
        self.h = helpers.LearningChecks();evidence_cache.clear()

    def test_prepared_input_is_owned_immutable_and_bound_to_schema(self):
        schema = self.h.schema;cache = InputCache(schema)
        source = freeze(schema.serialize(self.h.samples[0]))
        with patch.object(schema,'deserialize',wraps=schema.deserialize) as parser:
            first=cache.prepare(source);second=cache.prepare(source)
            self.assertIs(first,second);self.assertEqual(parser.call_count,1)
        with self.assertRaises(FrozenInstanceError):first.commands=()
        with self.assertRaises(TypeError):first.records[0].fields['self_ref']=None
        with self.assertRaises(TypeError):first.registry['ENTITY']=()
        plain = schema.deserialize(schema.serialize(self.h.samples[0]))
        s=self.h.session();s.model.eval()
        with torch.no_grad():a=s.model([plain]);b=s.model([first])
        torch.testing.assert_close(a['logits'],b['logits'],rtol=0,atol=0)
        torch.testing.assert_close(a['value'],b['value'],rtol=0,atol=0)
        # Structurally equal inputs from a new source are never trusted by identity alone.
        cache.prepare(freeze(schema.serialize(self.h.samples[0])))
        self.assertEqual(cache.misses,2)

    def test_mutable_inputs_revalidate_and_lru_eviction_changes_no_scores(self):
        schema=self.h.schema;cache=InputCache(schema,max_samples=1)
        a,b=[freeze(schema.serialize(s)) for s in self.h.samples]
        first=cache.prepare(a);cache.prepare(b);again=cache.prepare(a)
        self.assertIsNot(first,again);self.assertEqual(len(cache.entries),1)
        plain=schema.serialize(self.h.samples[0]);cache.prepare(plain)
        plain['records'][0]['fields']['self_ref']['value']['ref'][0]='MOVE'
        with self.assertRaises(ValueError):cache.prepare(plain)
        cache=InputCache(schema,max_records=1);cache.prepare(a)
        self.assertEqual(len(cache.entries),0)

    def test_cached_bc_update_matches_uncached_including_all_gradients(self):
        a,b=self.h.session(33),self.h.session(33)
        # Reference path rebuilds and validates normally on every model call.
        b.inputs=lambda rows:[b.schema.deserialize(r['input']) for r in rows]
        for _ in range(2):
            self.assertEqual(a.advance_bc(),b.advance_bc())
            self.assertEqual(weights_hash(a.model),weights_hash(b.model))
            for p,q in zip(a.model.parameters(),b.model.parameters()):
                if p.grad is None:self.assertIsNone(q.grad)
                else:torch.testing.assert_close(p.grad,q.grad,rtol=0,atol=0)

    def test_evidence_mutation_addition_removal_context_and_code_invalidate(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d);source=directory/'evidence.txt';source.write_text('one')
            calls=[]
            def compute():calls.append(1);return dict(normal=True,values=[len(calls)])
            def get(context=None):return evidence_cache.reuse(directory,context or {},compute,lambda r:r['normal'])
            self.assertEqual(get(),get());self.assertEqual(len(calls),1)
            result=get();result['values'][0]=999;self.assertNotEqual(get()['values'][0],999)
            source.write_text('two');get();self.assertEqual(len(calls),2)
            extra=directory/'new.txt';extra.write_text('added');get();self.assertEqual(len(calls),3)
            extra.unlink();get()  # Same exact earlier evidence may reuse its earlier valid result.
            get({'different_condition':True});self.assertEqual(len(calls),4)
            real_sha=evidence_cache.sha
            with patch.object(evidence_cache,'sha',side_effect=lambda p:'changed-code' if Path(p).name=='visibility.py' else real_sha(p)):
                get();self.assertEqual(len(calls),5)

    def test_incomplete_or_changing_episode_is_never_cached(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d);source=directory/'evidence.txt';source.write_text('one')
            calls=[]
            def incomplete():calls.append(1);return {'normal':False}
            for _ in range(2):evidence_cache.reuse(directory,{},incomplete,lambda r:r['normal'])
            self.assertEqual(len(calls),2)
            def changing():source.write_text(source.read_text()+'x');return {'normal':True}
            with self.assertRaisesRegex(ValueError,'changed during'):
                evidence_cache.reuse(directory,{},changing,lambda r:r['normal'])
            self.assertEqual(evidence_cache.STATS['unstable'],1);self.assertFalse(evidence_cache.ENTRIES)

    def test_episode_settings_compare_immutable_seed_sequence_by_values(self):
        from instinct.learning_data import _read_episode
        condition=dict(id='fixture',seeds=dict(engine=[1,2,3,4],p1_policy=10,p2_policy=20),
                       p1=dict(policy='original'),p2=dict(policy='original'))
        settings=dict(engine_seeds=[[1,2,3,4]],battle=dict(format='gen4ou',count=1),
                      policy_seeds=[dict(p1=10,p2=20)],players={s:dict(ai='original') for s in ('p1','p2')})
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            for name,value in [('config.resolved.json',settings),('audit.json',{})]:
                (directory/name).write_text(json.dumps(value))
            for name in ['observations.jsonl','decisions.jsonl']:(directory/name).write_text('')
            with patch('instinct.research_run.check_episode',return_value={'normal_completion':True}), \
                 patch('instinct.learning_data.public_prefix',return_value={}):
                self.assertEqual(_read_episode(directory,condition,schema=self.h.schema),
                                 _read_episode(directory,freeze(condition),schema=self.h.schema))


if __name__=='__main__':unittest.main()
