"""Re-extract the same four teacher logs, comparing streaming and old accumulation."""
import argparse
import gc
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
from instinct.bc_storage import BCWriter,ShardedBC,canonical,file_sha
from instinct.learning_data import stream_bc
from instinct.fixed_data import thaw
from instinct.learning_resources import memory_snapshot
from instinct.model_input import InputSchema
from instinct.research import build_manifest

BASE=ROOT/'work/learning-runs/bc-shards-20261125'


def worker(mode):
    torch.set_num_threads(2);schema=InputSchema();manifest=build_manifest()
    limits=manifest['method']['limits'];result=dict(mode=mode,baseline=memory_snapshot(limits),splits={})
    held=[]
    if mode=='legacy':
        spec=importlib.util.spec_from_file_location('bc_generation_reference',BASE/'source-before/learning_data.py')
        old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    for split in ('train','development'):
        original=ShardedBC(BASE/split,schema);directories=[s['directory'] for s in original['sources']]
        n=0;largest=0
        def check_row(row):
            nonlocal n,largest
            raw=canonical(row)
            assert hashlib.sha256(raw).hexdigest()==original.index[n]['sha256']
            largest=max(largest,len(raw));n+=1
        started=time.perf_counter()
        if mode=='legacy':
            data=old.export_bc(manifest,directories,split,schema=schema);held.append(data)
            for row in data['rows']:check_row(row)
            metadata={k:v for k,v in data.items() if k not in ('rows','sha256')}
            logical=data['sha256']
        else:
            writer=BCWriter(BASE/('generated-'+split),schema,artifact_root=ROOT/'work/learning-runs')
            def sink(row):
                check_row(row);writer.append(row)
            try:
                metadata=stream_bc(manifest,directories,split,sink,schema=schema)
                writer.finish(metadata)
            finally:writer.close_shard()
            new=ShardedBC(BASE/('generated-'+split),schema);logical=new['sha256']
            assert n==len(new['rows'])
        assert n==len(original['rows'])
        # Only the current execution-manifest hash changes when re-extracting old logs.
        assert metadata['sources']==thaw(original['sources'])
        result['splits'][split]=dict(count=n,seconds=time.perf_counter()-started,logical_sha256=logical,
            original_rows_exact=True,largest_canonical_row_bytes=largest,memory=memory_snapshot(limits))
        print(json.dumps(dict(mode=mode,split=split,count=n)),flush=True)
    gc.collect();result['final_memory']=memory_snapshot(limits)
    (BASE/('generation-'+mode+'.json')).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--worker',choices=['legacy','streaming']);args=p.parse_args()
    if args.worker:worker(args.worker)
    else:
        for mode in ('legacy','streaming'):
            subprocess.run([sys.executable,str(Path(__file__).resolve()),'--worker',mode],cwd=ROOT,check=True)
        a,b=[json.loads((BASE/('generation-'+m+'.json')).read_text()) for m in ('legacy','streaming')]
        assert all(a['splits'][s]['logical_sha256']==b['splits'][s]['logical_sha256'] for s in ('train','development'))
        report=dict(command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_bc_shard_generation.py',
            script_sha256=file_sha(Path(__file__)),legacy=a,streaming=b,logical_hashes_equal=True,
            scope='Same four existing teacher games; no new battles. Streaming limits model-row accumulation, not original single-game audit memory.')
        (ROOT/'docs/validation/2026-11-25-bc-shard-generation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
