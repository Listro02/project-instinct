"""Existing 265-decision BC storage/equality diagnostic; no new engine games."""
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
from instinct.bc_storage import ShardedBC,convert_json,file_sha
from instinct.learning import LearningSession,weights_hash
from instinct.learning_resources import memory_snapshot
from instinct.research import build_manifest

BASE=ROOT/'work/learning-runs/bc-shards-20261125'
P5=ROOT/'work/learning-runs/p5-20261125'


def timed(fn):
    start=time.perf_counter();value=fn();return value,time.perf_counter()-start


def cache_stats(session):
    c=session.input_cache
    return dict(entries=len(c.entries),accounted_bytes=c.byte_count,high_water_bytes=c.high_water_bytes,
                max_bytes=c.max_bytes,evictions=c.evictions,hits=c.hits,misses=c.misses)


def gradient_hash(model):
    h=hashlib.sha256()
    for name,p in model.named_parameters():
        h.update(name.encode());h.update(b'none' if p.grad is None else p.grad.detach().contiguous().numpy().tobytes())
    return h.hexdigest()


def worker(mode):
    torch.set_num_threads(2);manifest=build_manifest(verify_runtime=False)
    limits=manifest['method']['limits'];result=dict(mode=mode)
    cls=LearningSession
    if mode=='legacy':
        spec=importlib.util.spec_from_file_location('bc_shards_reference',BASE/'source-before/learning.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);cls=module.LearningSession
    session=cls(manifest);session.artifact_root=ROOT/'work/learning-runs'
    result['initial_weights']=weights_hash(session.model);result['baseline']=memory_snapshot(limits)
    def attach():
        if mode=='legacy':
            train,dev=[json.loads((P5/name).read_text(encoding='utf-8')) for name in ('train.json','development.json')]
            session.set_bc_data(train,dev)
        else:session.set_bc_shards(BASE/'train',BASE/'development')
    _,result['attach_seconds']=timed(attach);gc.collect()
    result['after_attach']=memory_snapshot(limits)
    result['dataset_sha256']={name:getattr(session,name)['sha256'] for name in ('train_data','dev_data')}
    result['rows']={name:len(getattr(session,name)['rows']) for name in ('train_data','dev_data')}
    result['updates']=[];result['validation']=[];result['save_seconds']=[]
    path=BASE/mode/'latest.pt'
    while session.bc['epoch']<2:
        if session.bc['order'] and session.bc['cursor']==len(session.bc['order']):
            outcome,seconds=timed(session.finish_bc_epoch)
            result['validation'].append(dict(result=outcome,seconds=seconds))
        else:
            # Record the actual globally shuffled indices used for this update.
            # Do not pre-shuffle or consume any RNG here.
            before=session.bc['cursor']
            outcome,seconds=timed(session.advance_bc)
            ids=session.bc['order'][before:session.bc['cursor']]
            result['updates'].append(dict(result=outcome,seconds=seconds,indices=ids,
                                          weights_sha256=weights_hash(session.model),gradients_sha256=gradient_hash(session.model)))
            print(json.dumps(dict(mode=mode,step=session.bc['step'],seconds=seconds)),flush=True)
        if mode=='resumed' and session.bc['step']==2 and not result.get('resumed'):
            _,seconds=timed(lambda:session.save(path));result['save_seconds'].append(seconds)
            result['cache_before_resume']=cache_stats(session)
            consumed=session.elapsed
            del session;gc.collect()
            session,result['resume_seconds']=timed(lambda:LearningSession.load(path,manifest))
            result['resume_consumed_seconds']=session.consumed
            result['consumed_before_resume']=consumed
            result['cache_after_resume']=cache_stats(session);result['resumed']=True
    gc.collect();result['after_training']=memory_snapshot(limits);result['cache']=cache_stats(session)
    for _ in range(3):
        _,seconds=timed(lambda:session.save(path));result['save_seconds'].append(seconds)
    result['checkpoint_bytes']=path.stat().st_size
    result['disk_bytes']=sum(p.stat().st_size for p in path.parent.rglob('*') if p.is_file())
    value=dict(model=session.model.state_dict(),optimizer=session.bc_opt.state_dict(),bc=session.bc,
               dropout_rng=session.dropout_rng,shuffle_rng=session.shuffle.getstate(),best_actor=session.best_actor)
    torch.save(value,BASE/mode/'comparison.pt')
    (BASE/(mode+'.json')).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(mode=mode,status='completed',weights=weights_hash(session.model))))


def equal(a,b):
    if isinstance(a,torch.Tensor):return isinstance(b,torch.Tensor) and torch.equal(a,b)
    if isinstance(a,dict):return a.keys()==b.keys() and all(equal(a[k],b[k]) for k in a)
    if isinstance(a,(list,tuple)):return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    return a==b


def prepare():
    from instinct.model_input import InputSchema
    schema=InputSchema();metrics={}
    for name in ('train','development'):
        source=P5/(name+'.json');target=BASE/name
        if not target.exists():
            _,seconds=timed(lambda:convert_json(source,target,schema,shard_bytes=256*1024,
                artifact_root=ROOT/'work/learning-runs'))
            metrics[name]=dict(conversion_seconds=seconds,original_json_bytes=source.stat().st_size)
        reader=ShardedBC(target,schema)
        metrics.setdefault(name,{}).update(count=len(reader['rows']),shards=len(reader.manifest['shards']),
            logical_sha256=reader['sha256'],manifest_sha256=reader.manifest_sha256,
            stored_bytes=sum(p.stat().st_size for p in target.iterdir() if p.is_file()),
            body_bytes=sum(s['bytes'] for s in reader.manifest['shards']),
            index_bytes=reader.manifest['index']['bytes'])
        _,metrics[name]['verify_all_files_seconds']=timed(reader.verify_files)
    (BASE/'conversion.json').write_text(json.dumps(metrics,indent=2)+'\n',encoding='utf-8')


def aggregate():
    results={name:json.loads((BASE/(name+'.json')).read_text(encoding='utf-8')) for name in ('legacy','sharded','resumed')}
    states={name:torch.load(BASE/name/'comparison.pt',weights_only=False) for name in results}
    checks={name:equal(states['legacy'],states[name]) for name in ('sharded','resumed')}
    assert all(checks.values()),checks
    for name in ('sharded','resumed'):
        for a,b in zip(results['legacy']['updates'],results[name]['updates'],strict=True):
            assert all(a[k]==b[k] for k in ('result','indices','weights_sha256'))
            if 'gradients_sha256' in a and 'gradients_sha256' in b:assert a['gradients_sha256']==b['gradients_sha256']
        assert [r['result'] for r in results['legacy']['validation']]==[r['result'] for r in results[name]['validation']]
    prior=json.loads((ROOT/'docs/validation/2026-11-25-reuse-check.json').read_text(encoding='utf-8'))['preserved_sha256']
    preserved={p:h for p,h in prior.items()}
    for name in ('train','development'):preserved[str((P5/(name+'.json')).relative_to(ROOT))]=file_sha(P5/(name+'.json'))
    assert all(file_sha(ROOT/p)==h for p,h in preserved.items())
    for mode,result in results.items():
        saved=torch.load(BASE/mode/'latest.pt',weights_only=False)
        paths=set()
        for ref in saved['data_references']['bc'].values():
            path=(BASE/mode/ref['path']).resolve()
            paths.update(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else paths.add(path)
        result['referenced_bc_bytes']=sum(p.stat().st_size for p in paths)
        result['referenced_file_sha256']={str(p.relative_to(ROOT)):file_sha(p) for p in sorted(paths)}
        result['manifest_sha256']=saved['manifest']['manifest_sha256']
        result['software']=saved['software']
    report=dict(date='2026-11-25',status='existing_265_decision_storage_diagnostic_completed',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_bc_shards.py',
        script_sha256=file_sha(Path(__file__)),conversion=json.loads((BASE/'conversion.json').read_text(encoding='utf-8')),
        implementation_sha256={str(p.relative_to(ROOT)):file_sha(p) for p in (ROOT/'instinct').glob('*.py')},
        exact_comparison=dict(final_model_optimizer_rng_progress_best_actor=checks,all_10_update_results_and_indices=True,
                              gradient_norms_in_update_results=True,
                              validation_results_both_epochs=True,cold_resume_after_step=2),
        runs=results,preserved_sha256=preserved,
        limits=['Diagnostic uses existing 148 training and 117 development decisions from four teacher games, not full collection.',
                'Two epochs / ten updates per path; not convergence, battle improvement or long-run resource evidence.',
                '256KiB shards deliberately exercise cross-file reads; production default remains 32MiB.',
                'Cache accounts retained raw plus prepared Python graphs; allocator and active batches/model are separately reflected in process RSS.',
                'All file hash checks remain at saves/resumes; no budget, input/model/method/paper changes.',
                'Archived pre-change learner is the reference, using identical current method/input/schedule; no original checkpoint/source gate was bypassed.'])
    path=ROOT/'docs/validation/2026-11-25-bc-shards-check.json'
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(report=str(path),exact=checks)))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--worker',choices=['legacy','sharded','resumed'])
    args=parser.parse_args()
    if args.worker:worker(args.worker)
    else:
        prepare()
        for mode in ('legacy','sharded','resumed'):
            subprocess.run([sys.executable,str(Path(__file__).resolve()),'--worker',mode],cwd=ROOT,check=True)
        aggregate()
