"""Shards change storage/access only, never sample order or optimizer semantics."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import torch

import test_learning as helpers
from instinct.bc_storage import BCWriter,ShardedBC,convert_json,file_sha
from instinct.fixed_data import thaw
from instinct.learning import LearningSession,weights_hash
from instinct.prepared_input import InputCache


def write_data(path,data,schema,target=1024):
    writer=BCWriter(path,schema,shard_bytes=target)
    for row in data['rows']:writer.append(row)
    writer.finish(data,expected_sha256=data['sha256'])
    return ShardedBC(path,schema)


def equal_state(a,b):
    if isinstance(a,torch.Tensor):return torch.equal(a,b)
    if isinstance(a,dict):return a.keys()==b.keys() and all(equal_state(a[k],b[k]) for k in a)
    if isinstance(a,(list,tuple)):return len(a)==len(b) and all(equal_state(x,y) for x,y in zip(a,b))
    return a==b


class ShardChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):helpers.LearningChecks.setUpClass()

    def setUp(self):self.h=helpers.LearningChecks()

    def test_stream_conversion_preserves_logical_hash_and_arbitrary_read_order(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data=self.h.dataset('train',5)
            source=root/'legacy.json';source.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
            before=file_sha(source)
            convert_json(source,root/'data',self.h.schema,shard_bytes=1024)
            reader=ShardedBC(root/'data',self.h.schema)
            self.assertEqual(reader['sha256'],data['sha256']);self.assertEqual(file_sha(source),before)
            self.assertGreater(len(reader.manifest['shards']),1)
            self.assertEqual([thaw(reader['rows'][i]) for i in [4,0,3]], [data['rows'][i] for i in [4,0,3]])
            self.assertEqual(thaw(reader['rows'][-1]),data['rows'][-1])
            self.assertEqual([thaw(r) for r in reader['rows'][1:3]],data['rows'][1:3])
            with self.assertRaises(TypeError):reader.path=root
            with self.assertRaises(IndexError):reader['rows'][5]

    def test_cold_resume_and_eviction_match_legacy_full_epoch_and_next_update(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);train=self.h.dataset('train',33);dev=self.h.dataset('development',2)
            a=LearningSession(self.h.manifest,schema=self.h.schema);a.set_bc_data(train,dev)
            b=LearningSession(self.h.manifest,schema=self.h.schema)
            b.set_bc_shards(write_data(root/'train',train,self.h.schema),write_data(root/'dev',dev,self.h.schema))
            b.input_cache.max_samples=1  # Force eviction within a batch; never change the batch itself.
            self.assertEqual(a.advance_bc(),b.advance_bc())
            for p,q in zip(a.model.parameters(),b.model.parameters()):
                self.assertTrue((p.grad is None and q.grad is None) or torch.equal(p.grad,q.grad))
            path=root/'latest.pt';b.save(path)
            b=LearningSession.load(path,self.h.manifest,schema=self.h.schema)
            self.assertEqual(len(b.input_cache.entries),0)
            self.assertEqual(a.bc,b.bc);self.assertEqual(a.shuffle.getstate(),b.shuffle.getstate())
            self.assertEqual(a.advance_bc(),b.advance_bc())
            self.assertEqual(a.finish_bc_epoch(),b.finish_bc_epoch())
            self.assertEqual(a.advance_bc(),b.advance_bc())
            self.assertEqual(weights_hash(a.model),weights_hash(b.model))
            self.assertTrue(equal_state(a.bc_opt.state_dict(),b.bc_opt.state_dict()))
            self.assertTrue(torch.equal(a.dropout_rng,b.dropout_rng));self.assertEqual(a.bc,b.bc)
            b.save(path)
            saved=torch.load(path,weights_only=False)
            self.assertEqual(saved['version'],'learning-state-3')
            self.assertIsNone(saved['train_data']);self.assertEqual(saved['data_references']['bc']['train_data']['version'],'bc-shards-ref-1')
            b.start_rl(checkpoint_sha256='diagnostic')
            self.assertFalse(b._bc_shards);self.assertEqual(len(b.input_cache.entries),0)

    def test_joint_cache_is_bounded_and_io_does_not_consume_rng(self):
        with tempfile.TemporaryDirectory() as d:
            reader=write_data(Path(d)/'data',self.h.dataset('train',4),self.h.schema)
            cache=InputCache(self.h.schema,max_bytes=400000);reader.bind_cache(cache)
            before=torch.get_rng_state().clone()
            for row in reader['rows']:cache.prepare(row['input'])
            self.assertLessEqual(cache.byte_count,cache.max_bytes)
            self.assertTrue(torch.equal(before,torch.get_rng_state()))
            cache.max_bytes=1;cache.clear()
            self.assertEqual(reader['rows'][0]['action'],0);self.assertEqual(len(cache.entries),0)

    def test_corruption_blocks_save_even_if_cached_and_preserves_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=LearningSession(self.h.manifest,schema=self.h.schema)
            s.set_bc_shards(write_data(root/'train',self.h.dataset('train',3),self.h.schema),
                            write_data(root/'dev',self.h.dataset('development',2),self.h.schema))
            s.advance_bc();path=root/'latest.pt';s.save(path);before=file_sha(path)
            shard=root/'train'/s.train_data.manifest['shards'][0]['path']
            packed=shard.read_bytes();shard.write_bytes(bytes([packed[0]^1])+packed[1:])
            with self.assertRaisesRegex(ValueError,'hash'):s.save(path)
            self.assertEqual(file_sha(path),before)
            with self.assertRaisesRegex(ValueError,'hash'):LearningSession.load(path,self.h.manifest,schema=self.h.schema)
            s.input_cache.clear()
            with self.assertRaises(Exception):s.train_data['rows'][0]

    def test_incomplete_or_changed_legacy_source_is_not_published(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data=self.h.dataset('train',2)
            data['rows'][1]['action']=999
            source=root/'legacy.json';source.write_text(json.dumps(data),encoding='utf-8')
            with self.assertRaises(ValueError):convert_json(source,root/'data',self.h.schema)
            self.assertFalse((root/'data').exists())

    def test_missing_index_body_and_changed_manifest_stop_loading(self):
        for name in ('index.json','part-00000.zrec','manifest.json'):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as d:
                root=Path(d)/'data';reader=write_data(root,self.h.dataset('train',2),self.h.schema)
                before=reader.manifest_sha256
                if name=='manifest.json':
                    value=json.loads((root/name).read_text());value['count']+=1
                    (root/name).write_text(json.dumps(value))
                else:(root/name).unlink()
                with self.assertRaises((ValueError,FileNotFoundError)):
                    ShardedBC(root,self.h.schema,expected_sha256=before)


if __name__=='__main__':unittest.main()
