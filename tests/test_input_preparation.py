"""Preparation optimizations preserve validation, immutable values and cache policy."""
import copy
from dataclasses import FrozenInstanceError, fields, is_dataclass
import gc
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from types import MappingProxyType

import torch

import test_learning as helpers
from instinct.fixed_data import FrozenMap,freeze
from instinct.learning import LearningSession
from instinct.model_input import Ref,Value
from instinct.prepared_input import InputCache,retained_bytes


def archived(name,file):
    path=Path(__file__).resolve().parents[1]/'work/learning-runs/input-prep-20261125/source-before'/file
    if not path.exists():return None
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module;spec.loader.exec_module(module);return module


def reference_size(*roots):
    seen=set();pending=list(roots);total=0
    while pending:
        obj=pending.pop()
        if id(obj) in seen:continue
        seen.add(id(obj));total+=sys.getsizeof(obj)
        if isinstance(obj,FrozenMap):pending.append(obj._FrozenMap__data)
        elif isinstance(obj,MappingProxyType):pending.extend(gc.get_referents(obj))
        elif isinstance(obj,dict):pending.extend(obj);pending.extend(obj.values())
        elif isinstance(obj,(list,tuple)):pending.extend(obj)
        elif is_dataclass(obj):
            if hasattr(obj,'__dict__'):pending.append(obj.__dict__)
            else:pending.extend(getattr(obj,f.name) for f in fields(obj) if f.name!='schema')
    return total


class PreparationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):helpers.LearningChecks.setUpClass()

    def setUp(self):self.h=helpers.LearningChecks()

    def test_value_reference_storage_is_frozen_and_serialization_unchanged(self):
        for obj in (Value(.25),Ref('ENTITY',0,'scope')):
            self.assertFalse(hasattr(obj,'__dict__'))
            with self.assertRaises((FrozenInstanceError,TypeError)):obj.value=7
        for sample in self.h.samples:
            wire=self.h.schema.serialize(sample)
            self.assertEqual(wire,self.h.schema.serialize(self.h.schema.deserialize(freeze(wire))))

    def test_exact_graph_accounting_matches_reference_with_shared_values(self):
        old=archived('instinct.before_preparation_accounting','prepared_input.py')
        cache=InputCache(self.h.schema,max_bytes=256*1024**2)
        for sample in self.h.samples:
            owner=freeze(dict(input=self.h.schema.serialize(sample),action=0))
            result=cache.prepare(owner['input'],owner=owner,token=id(owner))
            count=retained_bytes(owner['input'],owner,result)
            self.assertEqual(count,reference_size(owner['input'],owner,result))
            if old:self.assertEqual(count,old.retained_bytes(owner['input'],owner,result))
        self.assertEqual(cache.byte_count,sum(cache.sizes.values()))
        self.assertLessEqual(cache.byte_count,cache.max_bytes)

    def test_validator_retains_all_checked_error_boundaries(self):
        old=archived('instinct.before_preparation_schema','model_input.py')
        old=old.InputSchema(root=Path(__file__).resolve().parents[1]) if old else None
        schema=self.h.schema;wire=schema.serialize(self.h.samples[0]);cases=[wire]
        def add(edit):
            row=copy.deepcopy(wire);edit(row);cases.append(row)
        add(lambda w:w['records'][0]['fields']['self_ref'].update(state=3))
        add(lambda w:w['records'][0]['fields']['self_ref'].update(state=1,reasons=[0,0]))
        add(lambda w:w['records'][0]['fields']['self_ref'].update(state=2,value=8))
        add(lambda w:w['records'][0]['fields']['self_ref']['value']['ref'].__setitem__(1,99999))
        add(lambda w:w['records'][0]['fields']['self_ref']['value']['ref'].__setitem__(1,True))
        add(lambda w:w['records'][0]['fields'].__delitem__('owner_ref'))
        add(lambda w:w['records'][0]['fields']['owner_ref'].update(state=0,value={'ref':['ENTITY',0]}))
        add(lambda w:w['registry'].__setitem__('ENTITY',99999))
        add(lambda w:w['actions'].__setitem__(0,99999))
        for i,data in enumerate(cases):
            results=[]
            parsers=(old,schema) if old else (schema,)
            for parser in parsers:
                try:parser.deserialize(data);results.append(True)
                except (ValueError,KeyError,TypeError):results.append(False)
            self.assertEqual(results,[i==0]*len(parsers))

    def test_bc_byte_limit_does_not_leak_to_rl_or_depend_on_resume(self):
        session=self.h.session();session.advance_bc();session.finish_bc_epoch()
        session.input_cache.max_bytes=256*1024**2
        session.start_rl(checkpoint_sha256='cache-policy-fixture')
        self.assertIsNone(session.input_cache.max_bytes)
        self.assertEqual((session.input_cache.max_samples,session.input_cache.max_records),(512,131072))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'latest.pt';session.save(p)
            restored=LearningSession.load(p,self.h.manifest,schema=self.h.schema)
            self.assertEqual(restored.input_cache.max_bytes,session.input_cache.max_bytes)
            self.assertEqual(len(restored.input_cache.entries),0)
            self.assertTrue(torch.equal(restored.dropout_rng,session.dropout_rng))


if __name__=='__main__':unittest.main()
