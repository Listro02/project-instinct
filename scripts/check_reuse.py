"""Validate immutable record/audit reuse and measure one existing development/RL block."""
from __future__ import annotations

import argparse
import gc
import importlib.util
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
import instinct.learning as learning
import instinct.learning_data as data
import instinct.research_run as research_run
from instinct import evidence_cache
from instinct.learning_run import execute_event
from instinct.learning_resources import memory_snapshot
from instinct.model_input import InputSchema
from instinct.research import build_manifest,sha

OUT=ROOT/'work/learning-runs/reuse-20261125'
P5=ROOT/'work/learning-runs/p5-20261125'


def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def timed(fn):
    start=time.perf_counter();v=fn();return v,time.perf_counter()-start
def module(name,p):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def clone(original,target,manifest,schema):
    saved=torch.load(original,map_location='cpu',weights_only=False)
    assert saved['identity']==learning.semantic_identity(manifest,schema) and saved['input_fingerprint']==schema.fingerprint
    for p in ('model_input.py','observation_input.py','public_state.py','visibility.py'):
        assert saved['manifest']['source_sha256']['instinct/'+p]==sha(ROOT/'instinct'/p)
    saved['lineage']=dict(saved['lineage'],reuse_diagnostic=dict(original=str(original.relative_to(ROOT)),
        sha256=sha(original),old_manifest=saved['manifest']['manifest_sha256'],purpose='cache_validation_only'))
    saved['manifest']=manifest;saved['artifact_root']=str(OUT)
    torch.save(saved,target);return target


def paired(manifest,schema,state):
    prior=read(ROOT/'docs/validation/2026-11-25-fixed-memory-check.json')
    for p in ('learning.py','learning_data.py','candidate_model.py','research_run.py'):
        assert sha(OUT/'source-before'/p)==prior['source_sha256']['instinct/'+p]
    old_module=module('instinct.before_reuse_learning',OUT/'source-before/learning.py')
    result={}
    for phase in ('bc','rl'):
        source=ROOT/f'work/learning-runs/fixed-memory-20261125/{phase}-same-start.pt'
        start=clone(source,OUT/(phase+'-same-start.pt'),manifest,schema)
        a,old_load=timed(lambda:old_module.LearningSession.load(start,manifest,schema=schema))
        b,new_load=timed(lambda:learning.LearningSession.load(start,manifest,schema=schema))
        rounds=[]
        for i in range(3):
            old_step=a.advance_bc if phase=='bc' else a.advance_rl
            new_step=b.advance_bc if phase=='bc' else b.advance_rl
            old_result,t1=timed(old_step);new_result,t2=timed(new_step)
            assert old_result==new_result and learning.weights_hash(a.model)==learning.weights_hash(b.model)
            for p,q in zip(a.model.parameters(),b.model.parameters()):
                if p.grad is None:assert q.grad is None
                else:torch.testing.assert_close(p.grad,q.grad,rtol=0,atol=0)
            for name in (('bc_opt',) if phase=='bc' else ('actor_opt','value_opt')):
                torch.testing.assert_close(getattr(a,name).state_dict(),getattr(b,name).state_dict(),rtol=0,atol=0)
            assert a.bc==b.bc and a.dropout_rng.equal(b.dropout_rng) and a.shuffle.getstate()==b.shuffle.getstate()
            _,save_time=timed(lambda:b.save(OUT/(phase+'-new.pt')))
            row=dict(index=i+1,uncached_update_seconds=t1,cached_update_seconds=t2,cached_save_seconds=save_time,
                     losses_gradients_weights_optimizer_rng_progress_exact=True)
            rounds.append(row);print(json.dumps(dict(stage='paired',phase=phase,**row)),flush=True)
            if i==0:b=learning.LearningSession.load(OUT/(phase+'-new.pt'),manifest,schema=schema)
        result[phase]=dict(rounds=rounds,initial_load_seconds=dict(uncached=old_load,cached=new_load),
                           resume_exact=True,input_cache=dict(hits=b.input_cache.hits,misses=b.input_cache.misses,
                           entries=len(b.input_cache.entries),records=b.input_cache.record_count))
        del a,b,old_step,new_step;gc.collect()
    state['paired']=result


def audit(manifest,schema,state):
    prior=read(ROOT/'docs/validation/2026-11-25-p5-check.json')
    old_data=module('instinct.before_reuse_data',OUT/'source-before/learning_data.py')
    result=[]
    for role in ('bc_train','rl_train'):
        # Report role names are recorded rather than guessed by directory ordering.
        candidates=[e for e in prior['episodes'] if e['normal_completion'] and e['role']==role]
        entry=candidates[0];directory=ROOT/entry['directory']
        conditions=manifest['schedule']['bc_train'] if role=='bc_train' else [b for x in manifest['schedule']['rl_batches'] for b in x['battles']]
        condition=next(c for c in conditions if c['id']==entry['condition_id'])
        evidence_cache.clear()
        with patch.object(research_run,'check_episode',research_run._check_episode):
            original,t1=timed(lambda:old_data.read_episode(directory,condition,schema=schema))
        current,t2=timed(lambda:data.read_episode(directory,condition,schema=schema))
        assert original==current
        warm=[]
        with patch.object(data,'public_prefix',side_effect=AssertionError('Repeated public replay')), \
             patch.object(research_run,'_check_episode',side_effect=AssertionError('Repeated episode audit')):
            for _ in range(3):
                cached,t=timed(lambda:data.read_episode(directory,condition,schema=schema))
                assert cached==original;warm.append(t)
        row=dict(role=role,directory=str(directory.relative_to(ROOT)),uncached_seconds=t1,cold_cached_seconds=t2,
                 warm_seconds=warm,outputs_exact=True,cache_stats=dict(evidence_cache.STATS))
        result.append(row);print(json.dumps(dict(stage='audit',**row)),flush=True)
        del original,current,cached;gc.collect()
    evidence_cache.clear();state['audit']=result


def live(manifest,schema,state):
    target=OUT/'live/latest.pt';target.parent.mkdir(parents=True,exist_ok=True)
    assert not target.exists(),'Live diagnostic already started; inspect its durable state instead of rerunning.'
    original=ROOT/'work/learning-runs/fixed-memory-20261125/bc-same-start.pt'
    source=clone(original,OUT/'live-bc-copy.pt',manifest,schema)
    session=learning.LearningSession.load(source,manifest,schema=schema)
    session.start_rl(checkpoint_sha256=sha(source));session.artifact_root=ROOT/'work/learning-runs'
    initial=learning.weights_hash(session.model);session.save(target)
    started=time.perf_counter()
    value,evaluation_seconds=timed(lambda:execute_event(session,target))
    assert value=='event_complete' and learning.weights_hash(session.model)==initial
    state['live']=dict(evaluation_seconds=evaluation_seconds,initial_model=initial,
                       development=session.rl['evaluation'][0],weights_unchanged_by_evaluation=True)
    write(OUT/'progress.json',state)
    print(json.dumps(dict(stage='development24',seconds=evaluation_seconds)),flush=True)
    value,collect_seconds=timed(lambda:execute_event(session,target,max_update_steps=0))
    assert value=='partial_update' and len(session.rl['pending']['episodes'])==8
    decisions=len(session.rl['pending']['rows']);session.save(OUT/'live/ppo-start.pt')
    state['live'].update(collect_and_verify_seconds=collect_seconds,decisions=decisions)
    write(OUT/'progress.json',state)
    print(json.dumps(dict(stage='collection8',seconds=collect_seconds,decisions=decisions)),flush=True)
    value,update_seconds=timed(lambda:execute_event(session,target))
    assert value=='event_complete' and session.rl['pending'] is None
    old=torch.load(P5/'rl/latest.pt',map_location='cpu',weights_only=False)
    assert learning.weights_hash(session.model)==old['model_version']
    state['live'].update(update_and_save_seconds=update_seconds,history=session.rl['history'][-1],
        final_model=learning.weights_hash(session.model),matches_original_p5_final_weights=True,
        end_to_end_seconds=time.perf_counter()-started,resources=memory_snapshot(manifest['method']['limits']),
        evidence_cache=dict(evidence_cache.STATS),normal_games=32,checkpoint=str(target.relative_to(ROOT)))


def report(manifest,state):
    e=state['live']['evaluation_seconds'];b=state['live']['collect_and_verify_seconds']+state['live']['update_and_save_seconds']
    state['budget_planning']=dict(development24_seconds=e,collection8_and_two_passes_seconds=b,
        formula='T(c)=E+c*(7*B+E)',cycle_minutes={str(c):(e+c*(7*b+e))/60 for c in range(1,6)},
        adopted_limit_seconds=7200,unchanged=True,
        caveats=['One measured 8-game block and one development round, not a full-cycle measurement.',
                 'Later models can change game length, decisions and record distribution.',
                 'Startup/resume and interruptions must be added when budgeting separate processes.',
                 'Maximum five cycles remains a ceiling; this diagnostic does not approve a larger budget.'])
    state.update(status='passed_record_and_closed_episode_reuse',date='2026-11-25',
        commands=['uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_reuse.py --stage '+s for s in ('all','live','recover','connection','report')],
        initial_script_sha256=sha(OUT/'source-before/check_reuse-first.py') if (OUT/'source-before/check_reuse-first.py').exists() else None,
        source_sha256={**manifest['source_sha256'],'scripts/check_reuse.py':sha(Path(__file__))},
        software=dict(torch=torch.__version__,device='cpu',cpu_threads=2),
        cache_limits=dict(input_samples=512,input_records=131072,evidence_entries=4,evidence_input_bytes=64*1024**2),
        cache_lifetime='process_only; rebuilt and revalidated on resume',
        unchanged_design=True,full_research_training=False)
    originals=state['preserved_sha256'];assert all(sha(ROOT/p)==h for p,h in originals.items())
    write(ROOT/'docs/validation/2026-11-25-reuse-check.json',state)


def recover(manifest,schema,state):
    """Ingest the already finished first game after the seed-container comparison repair."""
    from instinct.learning_run import episode_result
    target=OUT/'live/latest.pt';archive=OUT/'live/latest-before-seed-shape.pt'
    saved=torch.load(archive,map_location='cpu',weights_only=False)
    assert saved['identity']==learning.semantic_identity(manifest,schema)
    changed={p:dict(before=h,after=manifest['source_sha256'].get(p))
             for p,h in saved['manifest']['source_sha256'].items()
             if p.startswith('instinct/') and h!=manifest['source_sha256'].get(p)}
    assert set(changed)=={'instinct/learning_data.py'}
    assert changed['instinct/learning_data.py']['before']==sha(OUT/'source-before/learning_data-before-seed-shape.py')
    assert saved['operation']['kind']=='battle_intent' and saved['rl']['pending']['external_row_count']==0
    assert saved['rl']['event']==1 and not saved['rl']['pending']['episodes']
    first_segment=max(0,saved['consumed_seconds']-state['live']['evaluation_seconds'])
    saved['lineage']=dict(saved['lineage'],seed_shape_repair=dict(original_sha256=sha(archive),sources=changed,
        reason='Compare immutable engine seed tuple with JSON list by values; do not rerun completed game.'))
    saved['manifest']=manifest;review=OUT/'live/reviewed-source-copy.pt';torch.save(saved,review)
    session,reload_seconds=timed(lambda:learning.LearningSession.load(review,manifest,schema=schema))
    condition=session.rl['pending']['spec']['battles'][0]
    output=Path(session.operation['output']);summary=read(output/'summary.json');entry=summary['episodes'][-1]
    assert summary['status']=='completed' and entry['normal_completion'] and entry['condition_id']==condition['id']
    directory=output/entry['directory'];started=time.perf_counter()
    audit,_=episode_result(directory,condition,session)
    capture=[r for r in data.json_lines(directory/'model-inputs.jsonl') if r['player']=='p1']
    selected={r['decision_id']:r for r in data.json_lines(directory/'decisions.jsonl') if r['player']=='p1' and r['kind']=='selected'}
    assert len(capture)==len(selected)
    for row in capture:assert schema.deserialize(row['input']).commands[row['action']]==selected[row['decision_id']]['action']
    rows=data.rl_rows(audit,capture,condition,session.rl['pending']['model_version'])
    for row in rows:row['source_directory']=str(directory.resolve())
    session.attach_experience(condition['id'],rows,normal_completion=True);session.operation=None;session.save(target)
    ingest_seconds=time.perf_counter()-started
    state['live']['seed_shape_recovery']=dict(archive=str(archive.relative_to(ROOT)),sha256=sha(archive),
        sources=changed,completed_game_reused=True,duplicate_games=0,first_segment_seconds=first_segment,
        diagnostic_reload_seconds=reload_seconds,ingest_seconds=ingest_seconds)
    write(OUT/'progress.json',state)
    value,remaining=timed(lambda:execute_event(session,target,max_update_steps=0))
    assert value=='partial_update' and len(session.rl['pending']['episodes'])==8
    session.save(OUT/'live/ppo-start.pt')
    state['live'].update(collect_and_verify_seconds=first_segment+ingest_seconds+remaining,
                          remaining_seven_games_seconds=remaining,decisions=len(session.rl['pending']['rows']))
    write(OUT/'progress.json',state);print(json.dumps(dict(stage='collection8',seconds=state['live']['collect_and_verify_seconds'])),flush=True)
    value,update=timed(lambda:execute_event(session,target))
    assert value=='event_complete'
    old=torch.load(P5/'rl/latest.pt',map_location='cpu',weights_only=False)
    assert learning.weights_hash(session.model)==old['model_version']
    state['live'].update(update_and_save_seconds=update,history=session.rl['history'][-1],
        final_model=learning.weights_hash(session.model),matches_original_p5_final_weights=True,
        end_to_end_seconds=state['live']['evaluation_seconds']+state['live']['collect_and_verify_seconds']+update,
        resources=memory_snapshot(manifest['method']['limits']),evidence_cache=dict(evidence_cache.STATS),
        normal_games=32,checkpoint=str(target.relative_to(ROOT)))


def connection(manifest,schema,state):
    target=OUT/'live/latest.pt';archive=OUT/'live/latest-before-connection-review.pt'
    session,reload_time=timed(lambda:learning.LearningSession.load(target,manifest,schema=schema))
    assert session.operation['kind']=='battle_intent' and len(session.rl['pending']['episodes'])==7
    output=Path(session.operation['output']);summary=read(output/'summary.json');entry=summary['episodes'][-1]
    directory=output/entry['directory'];worker=read(directory/'worker-result.json')
    assert 'did not receive a valid HTTP response' in worker['error']
    assert not (directory/'observations.jsonl').exists() and not (directory/'results.jsonl').exists()
    assert not entry['normal_completion'] and entry['quarantined']
    condition=session.rl['pending']['spec']['battles'][7]
    assert entry['condition_id']==condition['id']==session.operation['condition_id']
    review=dict(archive_sha256=sha(archive),failed_directory=str(directory.relative_to(ROOT)),
                original_reason=entry['reason'],reviewed_reason='temporary websocket startup/handshake failure before any observations',
                additional_retry=1,same_condition_model_and_seeds=True,failed_attempt_seconds=entry['elapsed_seconds'],
                diagnostic_reload_seconds=reload_time,failed_attempt_excluded_from_learning=True)
    session.lineage['connection_review']=review;session.operation=None;session.save(target)
    state['live']['connection_review']=review;write(OUT/'progress.json',state)
    value,_=timed(lambda:execute_event(session,target,max_update_steps=0))
    assert value=='partial_update' and len(session.rl['pending']['episodes'])==8
    state['live'].update(collect_and_verify_seconds=session.elapsed-state['live']['evaluation_seconds'],
                         decisions=len(session.rl['pending']['rows']),collection_time_basis='cumulative active time, includes failed connection and reviewed ingestion; excludes operator pauses/diagnostic reload')
    session.save(OUT/'live/ppo-start.pt');write(OUT/'progress.json',state)
    print(json.dumps(dict(stage='collection8',seconds=state['live']['collect_and_verify_seconds'],decisions=state['live']['decisions'])),flush=True)
    value,update=timed(lambda:execute_event(session,target));assert value=='event_complete'
    old=torch.load(P5/'rl/latest.pt',map_location='cpu',weights_only=False)
    assert learning.weights_hash(session.model)==old['model_version']
    state['live'].update(update_and_save_seconds=update,history=session.rl['history'][-1],
        final_model=learning.weights_hash(session.model),matches_original_p5_final_weights=True,
        end_to_end_seconds=state['live']['evaluation_seconds']+state['live']['collect_and_verify_seconds']+update,
        resources=memory_snapshot(manifest['method']['limits']),evidence_cache=dict(evidence_cache.STATS),
        normal_games=32,interrupted_connection_attempts=1,checkpoint=str(target.relative_to(ROOT)))


def main(stage):
    torch.set_num_threads(2);OUT.mkdir(parents=True,exist_ok=True)
    manifest,schema=build_manifest(),InputSchema()
    progress=OUT/'progress.json';state=read(progress) if progress.exists() else {}
    if 'preserved_sha256' not in state:
        state['preserved_sha256']=read(P5/'progress.json')['preserved_sha256']
        for path in (P5/'rl/latest.pt',P5/'bc/latest.pt',ROOT/'docs/validation/2026-11-25-p5-check.json',
                     ROOT/'docs/validation/2026-11-25-fixed-memory-check.json'):
            state['preserved_sha256'][str(path.relative_to(ROOT))]=sha(path)
    for name,fn in (('paired',paired),('audit',audit),('live',live),('recover',recover),('connection',connection),('report',report)):
        if name in ('recover','connection') and stage!=name:continue
        if stage in ('all',name):
            if name=='report':fn(manifest,state)
            else:fn(manifest,schema,state)
            write(progress,state)
    print(json.dumps(dict(stage=stage,status=state.get('status','stage_completed')),ensure_ascii=False),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--stage',choices=['paired','audit','live','recover','connection','report','all'],default='all')
    main(parser.parse_args().stage)
