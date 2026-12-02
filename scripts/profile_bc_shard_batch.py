"""Attribute one existing-data cold batch, without altering the training design."""
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
import instinct.learning as learning
import instinct.prepared_input as prepared
from instinct.bc_storage import Rows,file_sha
from instinct.learning import LearningSession
from instinct.research import build_manifest


def main():
    torch.set_num_threads(2)
    base=ROOT/'work/learning-runs/bc-shards-20261125'
    session=LearningSession(build_manifest(verify_runtime=False))
    session.set_bc_shards(base/'train',base/'development');totals={};counts={}
    def wrap(name,fn):
        def measured(*args,**kwargs):
            start=time.perf_counter()
            try:return fn(*args,**kwargs)
            finally:
                totals[name]=totals.get(name,0)+time.perf_counter()-start;counts[name]=counts.get(name,0)+1
        return measured
    with ExitStack() as stack:
        for obj,attr,label in ((session.schema,'deserialize','schema_validation'),
                              (prepared,'retained_bytes','cache_byte_accounting'),
                              (Rows,'__getitem__','row_read_decode_freeze_prepare_total'),
                              (session.model,'forward','model_forward_tensorization'),
                              (learning,'finite_step','backward_clip_optimizer')):
            stack.enter_context(patch.object(obj,attr,wrap(label,getattr(obj,attr))))
        start=time.perf_counter();result=session.advance_bc();elapsed=time.perf_counter()-start
    indices=session.bc['order'][:session.bc['cursor']]
    start=time.perf_counter();session.inputs([session.train_data['rows'][i] for i in indices])
    warm=time.perf_counter()-start
    report=dict(command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/profile_bc_shard_batch.py',
        script_sha256=file_sha(Path(__file__)),cold_batch_seconds=elapsed,components_seconds=totals,calls=counts,
        warm_same_batch_read_prepare_seconds=warm,result=result,indices=indices,
        notes=['32 actual P5 training decisions, one isolated diagnostic update; timings are not multi-run estimates.',
               'Schema validation and cache accounting are included within row_read total and must not be added twice.',
               'Model forward includes differentiable tensorization/embeddings/encoder/scoring; optimizer timing includes backward.',
               'Warm replay measures input reuse only, not another optimizer step. No changed batches, learning rates or data.'])
    (ROOT/'docs/validation/2026-11-25-bc-shard-profile.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
