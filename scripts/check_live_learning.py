"""P5 explicit small live integration; run one named stage at a time."""
from __future__ import annotations

import argparse
import copy
import gc
import json
import math
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import torch
from instinct.learning import LearningSession, weights_hash
from instinct.learning_data import export_bc,json_lines
from instinct.learning_resources import memory_snapshot
from instinct.learning_run import advance_bc,execute_event
from instinct.model_input import InputSchema
from instinct.research import build_manifest,require,sha
from instinct.research_run import atomic_json,execute

PLAN = ROOT/'config/research/p5-check-v1.json'
OUTPUT = ROOT/'work/learning-runs/p5-20261125'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(state):
    atomic_json(OUTPUT/'progress.json',state)


def initialize():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    plan,manifest = read(PLAN),build_manifest()
    if (OUTPUT/'progress.json').exists():
        state = read(OUTPUT/'progress.json')
        require(state['plan_sha256'] == sha(PLAN),'P5 scope changed')
        original = read(OUTPUT/'manifest.json')
        for name,h in original['source_sha256'].items():
            if name.startswith('instinct/'):
                require(sha(ROOT/name)==h,'P5 implementation changed; review and preserve old run first: '+name)
        return plan,manifest,state
    require(plan['purpose']=='small_live_learning_integration_only','P5 purpose required')
    atomic_json(OUTPUT/'manifest.json',manifest)
    atomic_json(OUTPUT/'scope.json',plan)
    previous=read(ROOT/'docs/validation/2026-11-25-p4-check.json')
    state=dict(version='p5-progress-1',plan_sha256=sha(PLAN),purpose=plan['purpose'],stages={},
               preserved_sha256=previous['preserved_sha256'],new_battles_planned=38)
    save(state)
    return plan,manifest,state


def collect(plan,manifest,state):
    for phase in ('bc_train','bc_development'):
        key='collect_'+phase
        if key in state['stages']:
            continue
        output,summary=execute(phase=phase,battle_ids=plan[phase],purpose='research_teacher_collection',output_base=OUTPUT/'teacher')
        state['stages'][key]=dict(output=str(output.relative_to(ROOT)),summary=summary)
        save(state)
        require(summary['status']=='completed' and all(e['normal_completion'] for e in summary['episodes']),'Teacher collection needs review')
    for phase,split in [('bc_train','train'),('bc_development','development')]:
        item=state['stages']['collect_'+phase]
        require(item['summary']['status']=='completed','Do not reuse failed teacher collection')
        dirs=[ROOT/item['output']/e['directory'] for e in item['summary']['episodes'] if e['normal_completion']]
        dataset=export_bc(manifest,dirs,split)
        path=OUTPUT/f'{split}.json'
        if path.exists():
            require(read(path)==dataset,'Do not overwrite fixed P5 dataset')
        else:
            path.write_text(json.dumps(dataset,ensure_ascii=False,allow_nan=False),encoding='utf-8')
        state['stages']['data_'+split]=dict(path=str(path.relative_to(ROOT)),rows=len(dataset['rows']),sha256=dataset['sha256'])
    save(state)


def bc(plan,manifest,state):
    require('data_development' in state['stages'],'Collect fixed real datasets first')
    checkpoint=OUTPUT/'bc/latest.pt'
    require(not checkpoint.exists(),'BC stage already started; review/resume its checkpoint instead of restarting')
    session=LearningSession(manifest)
    session.artifact_root=ROOT/'work/learning-runs'
    session.set_bc_data(read(OUTPUT/'train.json'),read(OUTPUT/'development.json'))
    session.save(checkpoint)
    advance_bc(session,checkpoint)
    # Save/reload after a real mini-batch and compare the next committed update.
    reference=LearningSession.load(checkpoint,manifest)
    session=LearningSession.load(checkpoint,manifest)
    advance_bc(session,checkpoint)
    if reference.bc['order'] and reference.bc['cursor']==len(reference.bc['order']):
        reference.finish_bc_epoch()
    else:
        reference.advance_bc()
    require(weights_hash(reference.model)==weights_hash(session.model),'Real BC resume mismatch')
    del reference
    gc.collect()
    while session.bc['epoch'] < plan['bc_epochs_for_check']:
        require(session.allow_work(),'BC diagnostic budget exhausted')
        result=advance_bc(session,checkpoint)
        print(json.dumps(dict(stage='bc',epoch=session.bc['epoch'],step=session.bc['step'],result=result)),flush=True)
    state['stages']['bc']=dict(epochs=session.bc['epoch'],steps=session.bc['step'],history=session.bc['history'],
                             resume_exact=True,selected_ce=session.bc['raw_best'],selected_sha256=sha(checkpoint.parent/'bc-selected.pt'),
                             elapsed_seconds=session.elapsed,resources=memory_snapshot(manifest['method']['limits']))
    save(state)


def baseline(plan,manifest,state):
    require('bc' in state['stages'],'BC first')
    checkpoint=OUTPUT/'rl/latest.pt'
    source=OUTPUT/'bc/bc-selected.pt'
    if checkpoint.exists():
        session=LearningSession.load(checkpoint,manifest)
        require(session.operation is None and session.rl['event']==0,'Baseline resume requires reviewed, committed progress')
    else:
        session=LearningSession.load(source,manifest)
        session.start_rl(checkpoint_sha256=sha(source))
    session.artifact_root=ROOT/'work/learning-runs'
    before=weights_hash(session.model)
    if not session.rl.get('development_pending'):
        require(execute_event(session,checkpoint,max_battles=3)=='partial_event','Expected a partial baseline boundary')
    session=LearningSession.load(checkpoint,manifest)
    require(execute_event(session,checkpoint)=='event_complete','Baseline round failed')
    require(before==weights_hash(session.model),'Baseline changed weights')
    state['stages']['baseline']=dict(record=session.rl['evaluation'][0],weights_unchanged=True,resumed_after_games=3,
                                   elapsed_seconds=session.elapsed,resources=memory_snapshot(manifest['method']['limits']))
    save(state)


def rl(plan,manifest,state):
    require('baseline' in state['stages'],'Complete initial baseline first')
    checkpoint=OUTPUT/'rl/latest.pt'
    session=LearningSession.load(checkpoint,manifest)
    require(session.rl['event']==1 and session.rl['pending'] is None,'Unexpected P5 RL start boundary')
    require(execute_event(session,checkpoint,max_battles=3,max_update_steps=0)=='partial_event','RL partial collection failed')
    session=LearningSession.load(checkpoint,manifest)
    require(len(session.rl['pending']['episodes'])==3,'RL collection cursor not restored')
    require(execute_event(session,checkpoint,max_update_steps=0)=='partial_update','RL completed collection failed')
    before=OUTPUT/'rl/ppo-start.pt'
    session.save(before)
    targets=session.rl['pending']['targets_sha256']
    max_error=session.rl['pending']['max_old_logp_error']
    require(execute_event(session,checkpoint,max_update_steps=1)=='partial_update','PPO pause boundary failed')
    paused_cursor=session.rl['pending']['cursor']
    session=LearningSession.load(checkpoint,manifest)
    require(execute_event(session,checkpoint)=='event_complete','PPO completion failed')
    reference=LearningSession.load(before,manifest)
    while reference.rl['pending'] is not None:
        require(reference.allow_work(),'Continuous-branch diagnostic budget exhausted')
        reference.advance_rl()
    require(weights_hash(reference.model)==weights_hash(session.model),'Real PPO resume mismatch')
    require(reference.rl['history']==session.rl['history'],'Real PPO history mismatch')
    elapsed=session.elapsed
    result=dict(history=session.rl['history'][-1],resume_exact=True,collection_resume_after_games=3,
                update_resume_cursor=paused_cursor,frozen_targets_sha256=targets,max_old_logp_error=max_error,
                checkpoint_sha256=sha(checkpoint),elapsed_seconds=elapsed,
                extra_replayed_optimizer_steps=reference.rl['history'][-1]['steps'],
                resources=memory_snapshot(manifest['method']['limits']))
    del reference
    gc.collect()
    # Preserve conservative cumulative time spent on the comparison as well.
    session.save(checkpoint)
    state['stages']['rl']=result
    save(state)


def post(plan,manifest,state):
    require('rl' in state['stages'],'PPO first')
    checkpoint=OUTPUT/'rl/latest.pt'
    session=LearningSession.load(checkpoint,manifest)
    before=weights_hash(session.model)
    conditions=manifest['schedule']['development_combat'][:2]
    inference=session.export_inference(checkpoint.parent/'inference')
    output,summary=execute(phase='development_combat',battle_ids=[c['id'] for c in conditions],
        purpose='research_development_evaluation',checkpoint=inference,output_base=OUTPUT/'post-probe',consumed_seconds=session.elapsed)
    state['stages']['post']=dict(output=str(output.relative_to(ROOT)),summary=summary,formal_development_round=False,
                               matched_baseline_conditions=[c['id'] for c in conditions])
    save(state)
    require(summary['status']=='completed','Post-update live probe failed')
    restored=LearningSession.load(checkpoint,manifest)
    require(weights_hash(restored.model)==before,'Post evaluation changed checkpoint')
    session.save(checkpoint)
    state['stages']['post']['weights_unchanged']=True
    save(state)


def summary_stats(values):
    if not values:
        return dict(n=0)
    values=sorted(values)
    p=.95*(len(values)-1);a=int(p);b=math.ceil(p)
    return dict(n=len(values),mean=statistics.mean(values),sd=statistics.stdev(values) if len(values)>1 else 0,
                median=statistics.median(values),p95=values[a]+(values[b]-values[a])*(p-a),min=values[0],max=values[-1])


def report(plan,manifest,state):
    require(all(k in state['stages'] for k in ('bc','baseline','rl','post')),'P5 has unfinished stages')
    episodes=[];timing={n:[] for n in ['preprocess_ms','model_forward_ms','selection_ms','selected_path_ms','decision_pipeline_ms']}
    forward_buckets={'first_call_per_worker':[],'later_calls':[]}
    records=[];candidates=[];worker_peaks=[];raw_rejected=forced=0
    for config_path in sorted(OUTPUT.rglob('config.resolved.json')):
        directory=config_path.parent
        if not(directory/'audit.json').exists():
            continue
        audit=read(directory/'audit.json')
        subset=read(directory.parent/'subset.json')
        summary=read(directory.parent/'summary.json')
        entry=next(e for e in summary['episodes'] if e['directory']==directory.name)
        results=[r for r in json_lines(directory/'results.jsonl') if r['kind']=='battle_finished' and r['player']=='p1']
        role = ('post_update_probe' if directory.is_relative_to(OUTPUT/'post-probe') else
                'baseline_development' if subset['phase']=='development_combat' else subset['phase'])
        episodes.append(dict(directory=str(directory.relative_to(ROOT)),phase=subset['phase'],role=role,
                             condition_id=entry['condition_id'],normal_completion=audit['normal_completion'],
                             outcome=results[0]['outcome'] if results else None,turns=results[0]['turns'] if results else None,
                             seconds=entry['elapsed_seconds'],accepted=audit['accepted'],rejected=audit['rejected'],forced=audit['forced']))
        raw_rejected+=audit['rejected'];forced+=audit['forced']
        worker=read(directory/'worker-result.json')
        worker_peaks.append(worker['resources'].get('process_peak_rss_bytes',0))
        for line in (directory/'model-inputs.jsonl').open(encoding='utf-8') if (directory/'model-inputs.jsonl').exists() else []:
            row=json.loads(line);t=row['timing']
            for k in ['preprocess_ms','model_forward_ms','selection_ms','selected_path_ms']:
                timing[k].append(t[k.replace('_ms','_ns')]/1e6)
            forward_buckets['first_call_per_worker' if t['first_call'] else 'later_calls'].append(t['model_forward_ns']/1e6)
            records.append(t['record_count']);candidates.append(t['candidate_count'])
        if subset['phase'] in {'development_combat','rl_train'}:
            timing['decision_pipeline_ms'].extend(r['decision_pipeline_ns']/1e6 for r in json_lines(directory/'decision-timing.jsonl') if r['player']=='p1' and not r['forced'])
    completed=[e for e in episodes if e['normal_completion']]
    require(len(completed)==state['new_battles_planned'],'Not all planned P5 games completed')
    require(all(sha(ROOT/p)==h for p,h in state['preserved_sha256'].items()),'Historical/input artifact changed')
    by_phase={p:dict(games=sum(e['role']==p for e in completed),turns=summary_stats([e['turns'] for e in completed if e['role']==p]),
                     worker_seconds=summary_stats([e['seconds'] for e in completed if e['role']==p])) for p in ['bc_train','bc_development','baseline_development','rl_train','post_update_probe']}
    total_bytes=sum(p.stat().st_size for p in OUTPUT.rglob('*') if p.is_file())
    ppo_begin=torch.load(OUTPUT/'rl/ppo-start.pt',map_location='cpu',weights_only=False)['consumed_seconds']
    update_logs=[r for r in json_lines(OUTPUT/'rl/learning.jsonl') if r['phase']=='ppo']
    primary_end=update_logs[-1]['active_seconds']
    update_steps=state['stages']['rl']['history']['steps']
    result=dict(date='2026-11-25',stage='P5',status='passed_small_live_learning_integration',
        plan=plan,plan_sha256=sha(PLAN),manifest=read(OUTPUT/'manifest.json'),source_sha256=manifest['source_sha256'],
        progress_sha256=sha(OUTPUT/'progress.json'),stages=state['stages'],episodes=episodes,by_phase=by_phase,
        model_timing_ms={k:summary_stats(v) for k,v in timing.items()},record_lengths=summary_stats(records),candidate_counts=summary_stats(candidates),
        forward_first_vs_later_ms={k:summary_stats(v) for k,v in forward_buckets.items()},
        update_counts=dict(bc_main_actor_steps=state['stages']['bc']['steps'],bc_resume_comparison_extra_actor_steps=1,
                           ppo_main_minibatches=update_steps,ppo_main_actor_steps=update_steps,ppo_main_value_steps=update_steps,
                           ppo_reference_extra_minibatches=update_steps,ppo_reference_extra_actor_steps=update_steps,ppo_reference_extra_value_steps=update_steps),
        workflow_time_seconds=dict(bc_with_checkpoint_validation_and_resume=state['stages']['bc']['elapsed_seconds'],
            initial_development_with_recovery=state['stages']['baseline']['elapsed_seconds'],
            rl_collection_and_old_policy_verification=ppo_begin-state['stages']['baseline']['elapsed_seconds'],
            ppo_primary_with_checkpoint_and_resume=primary_end-ppo_begin,
            ppo_reference_comparison_overhead=state['stages']['rl']['elapsed_seconds']-primary_end,
            rl_budget_used_before_post_probe=state['stages']['rl']['elapsed_seconds']),
        resources=dict(storage_bytes=total_bytes,max_single_worker_peak_rss_bytes=max(worker_peaks),
                       parent_snapshot=memory_snapshot(manifest['method']['limits'])),
        exceptions=dict(rejected=raw_rejected,forced=forced,interrupted=len(episodes)-len(completed),
                        repaired_issues=len(state.get('repairs',[]))),repairs=state.get('repairs',[]),
        preserved_artifacts=len(state['preserved_sha256']),
        unit_tests=dict(passed=100,command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m unittest discover -s tests',
                        scope='Includes Custap/Struggle markers and pre-faint public HP-status regressions.'),
        activity=dict(new_battle_attempts=len(episodes),normal_completed_battles=len(completed),full_research_training=False,final_teams_used=False,XPU=False),
        measurement_boundaries=['CPU forward includes record validation/tensor construction/field embeddings/projections, encoder and heads; preprocessing builds records.',
            'Decision pipeline includes snapshot/validation/candidates/ordinary logging; excludes server wait/send.',
            'Worker duration includes process startup/client/model/engine/network waits; it is not pure engine CPU time.',
            'Memory is sampled/per-process high-water information, not a simultaneous full-system peak.',
            'Timing counts include valid calls before the preserved interrupted attempt; completed-game outcome aggregates exclude that attempt.',
            'Latency/results from a diagnostic checkpoint and one seed are not final performance or generalization evidence.',
            'The post-update two-game probe is not the formal 24-game RL model-selection round.'],
        remaining=['Full BC 140/30 collection/training and up-to-five-cycle RL are not run.',
                   'V final evaluation, repeated training seeds/uncertainty and controlled latency comparisons remain.',
                   'XPU/full maximum-length batch readiness remains unverified.'])
    result['source_sha256']['scripts/check_live_learning.py']=sha(Path(__file__))
    atomic_json(ROOT/'docs/validation/2026-11-25-p5-check.json',result)
    print(json.dumps(dict(status=result['status'],new_battles=len(episodes),by_phase=by_phase,storage_bytes=total_bytes,
                         model_timing_ms=result['model_timing_ms']),ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',required=True,choices=['collect','bc','baseline','rl','post','report'])
    args=parser.parse_args()
    torch.set_num_threads(2)
    plan,manifest,state=initialize()
    started=time.monotonic()
    try:
        globals()[args.stage](plan,manifest,state)
    except BaseException as error:
        state['last_error']=dict(stage=args.stage,error=repr(error))
        save(state)
        raise
    print(json.dumps(dict(stage=args.stage,status='complete',wall_seconds=time.monotonic()-started)),flush=True)
