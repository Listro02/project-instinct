"""F3 small diagnostic: existing F1 logs/F2 snapshots, 3 states x 3 methods x (1+3)."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import torch
from instinct.evaluation_inference import EvaluationPolicy,load_evaluation_snapshot
from instinct.evaluation_measurement import aggregate_combat,aggregate_latency,measure_decision
from instinct.learning import semantic_identity,weights_hash
from instinct.learning_resources import memory_snapshot,check_artifact_allowance
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.observation_replay import ObservationReplay,canonical_model_input,digest,read_rows
from instinct.research import ROOT,build_manifest,canonical,require,sha
from instinct.research_run import _check_episode


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def worker(path):
    started=time.perf_counter_ns();request=json.loads(path.read_text(encoding='utf-8'))
    torch.set_num_threads(2);method=request['method'];current=request['measurement_manifest'];schema=InputSchema()
    old=request['snapshot_manifest']
    require(hashlib.sha256(canonical({k:v for k,v in old.items() if k!='manifest_sha256'})).hexdigest()
            ==old['manifest_sha256'],'Archived snapshot manifest hash differs')
    require(semantic_identity(current,schema)==semantic_identity(old,schema),'Measurement/snapshot design differs')
    require(all(sha(ROOT/p)==h for p,h in current['source_sha256'].items() if p.startswith('instinct/')),
            'Measurement source changed')
    outside=random.getstate();rng=torch.get_rng_state().clone()
    baseline=memory_snapshot(current['method']['limits']);load_begin=time.perf_counter_ns()
    descriptor=request['descriptor'];model=None;metadata=None
    if method!='original':
        model,metadata=load_evaluation_snapshot(descriptor['path'],old,schema,
            expected_sha256=descriptor['sha256'],method=method,allow_diagnostic=True)
    policy=EvaluationPolicy(method,model=model,schema=schema)
    load_ns=time.perf_counter_ns()-load_begin
    loaded_memory=memory_snapshot(current['method']['limits'])
    before_hash=weights_hash(model) if model is not None else None
    states=[];replay_begin=time.perf_counter_ns();adapter=ObservationInput(schema)
    for item in request['samples']:
        state=ObservationReplay(ROOT/item['episode'],item['player']).replay(item['decision_id'])
        require(digest(state.visible)==item['public_observation_sha256'],'Frozen public state differs')
        sample=adapter(state.visible)
        require(digest(canonical_model_input(schema,sample))==item['canonical_input_sha256'],'Frozen model input differs')
        require(sample.commands==item['model_commands'],'Frozen candidate mapping differs')
        state.model_commands=list(sample.commands)  # Harness metadata, never added to model observation.
        states.append(state)
    replay_ns=time.perf_counter_ns()-replay_begin
    before_measurement_memory=memory_snapshot(current['method']['limits'])
    rows=[];group_memory=[]
    for item,base in zip(request['samples'],states):
        base_hash=digest(base.visible)
        def fresh():return copy.deepcopy(base)
        for kind,count in [('preparation',1),('measurement',3)]:
            for repeat in range(count):
                rows.append(measure_decision(policy,fresh,state_id=item['state_id'],kind=kind,repeat=repeat))
        require(base_hash==digest(base.visible),'Frozen base state changed')
        group_memory.append(dict(state_id=item['state_id'],snapshot=memory_snapshot(current['method']['limits'])))
    require(before_hash==(weights_hash(model) if model is not None else None),'Measurement weights changed')
    require(outside==random.getstate() and torch.equal(rng,torch.get_rng_state()),'Worker global RNG changed')
    if model is not None:
        require(all(not p.requires_grad and p.grad is None for p in model.parameters()),'Measurement gradients present')
        require(sha(Path(descriptor['path']))==descriptor['sha256'],'Snapshot changed')
    write(Path(request['output']),dict(method=method,scope='three_state_diagnostic_not_final_benchmark',rows=rows,
        load_and_policy_setup_ns=load_ns,replay_freeze_validation_ns=replay_ns,
        baseline_memory=baseline,loaded_memory=loaded_memory,before_measurement_memory=before_measurement_memory,
        group_memory=group_memory,final_memory=memory_snapshot(current['method']['limits']),
        model_version=before_hash,selection=metadata['provenance']['selection'] if metadata else None,
        snapshot_scope=metadata['scope'] if metadata else None,input_fingerprint=schema.fingerprint,
        rng_preserved=True,weights_unchanged=True,gradients_absent=True,prepared_input_cache=False,
        worker_body_ns=time.perf_counter_ns()-started))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'work/research/f3-measurement-20261125')
    args=parser.parse_args()
    if args.worker:return worker(args.worker)
    start=time.perf_counter_ns();torch.set_num_threads(2)
    output=args.output.resolve()
    require(output.is_relative_to((ROOT/'work/research').resolve()),'Diagnostic output outside work/research')
    output.mkdir(exist_ok=False)
    manifest=build_manifest();schema=InputSchema();limits=manifest['method']['limits']
    check_artifact_allowance(ROOT/'work/research-runs',limits)
    f2path=ROOT/'docs/validation/2026-11-25-f2-inference-check.json'
    f2=json.loads(f2path.read_text(encoding='utf-8'))
    oldpath=ROOT/'work/learning-runs/f2-inference-20261125/manifest.json'
    old=json.loads(oldpath.read_text(encoding='utf-8'))
    require(hashlib.sha256(canonical({k:v for k,v in old.items() if k!='manifest_sha256'})).hexdigest()==old['manifest_sha256'],
            'Archived F2 manifest logical hash differs')
    require(old['manifest_sha256']==f2['manifest_sha256'] and old['method']==manifest['method'],
            'Archived F2 snapshot design differs')
    # Existing F2 computation files must all be byte-identical. Only the new F3
    # measurement module is added; old artifact guards are neither edited nor bypassed.
    old_source={p:h for p,h in old['source_sha256'].items() if p.startswith('instinct/')}
    current_source={p:h for p,h in manifest['source_sha256'].items() if p.startswith('instinct/')}
    require(all(current_source.get(p)==h and sha(ROOT/p)==h for p,h in old_source.items()),'F2 inference code changed')
    added=sorted(current_source.keys()-old_source.keys())
    require(added==['instinct/evaluation_measurement.py'],'Unexpected source additions since F2')
    parent=ROOT/'work/learning-runs/p5-20261125/teacher/20261125-123613-7741c790'
    episodes=[parent/'episode-0001-attempt-1',parent/'episode-0002-attempt-1']
    evidence={str(p.relative_to(ROOT)):sha(p) for directory in episodes for p in directory.rglob('*') if p.is_file()}
    for p in (parent/'research-manifest.json',parent/'summary.json',oldpath,f2path):
        evidence[str(p.relative_to(ROOT))]=sha(p)
    descriptors={m:f2['models'][m]['descriptor'] for m in ('bc','bc_rl')}
    for d in descriptors.values():
        require(sha(Path(d['path']))==d['sha256'],'Existing F2 snapshot changed')
        evidence[str(Path(d['path']).relative_to(ROOT))]=d['sha256']
    freeze_begin=time.perf_counter_ns();adapter=ObservationInput(schema);samples=[]
    for label,side,decision in [('initial_normal','p1','p1-000001'),('forced_switch','p1','p1-000018'),
                                ('opposite_perspective_middle','p2','p2-000022')]:
        state=ObservationReplay(episodes[0],side).replay(decision);sample=adapter(state.visible)
        samples.append(dict(state_id=side+'/'+decision,case=label,episode=str(episodes[0].relative_to(ROOT)),
            player=side,decision_id=decision,candidates=len(sample.commands),records=len(sample.records),
            public_observation_sha256=digest(state.visible),
            model_commands=list(sample.commands),
            canonical_input_sha256=digest(canonical_model_input(schema,sample))))
    frozen=dict(scope='F1_representatives_only_not_formal_first_middle_24_state_set',samples=samples)
    frozen['sha256']=digest(frozen);write(output/'samples.json',frozen)
    freeze_ns=time.perf_counter_ns()-freeze_begin
    write(output/'manifest.json',manifest)
    workers={};child_costs={};methods=['original','bc','bc_rl']
    for method in methods:
        request=output/(method+'-input.json');response=output/(method+'-output.json')
        write(request,dict(method=method,measurement_manifest=manifest,snapshot_manifest=old,
            descriptor=descriptors.get(method),samples=samples,output=str(response)))
        before=time.perf_counter_ns()
        child=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--worker',str(request)],
                              cwd=ROOT,capture_output=True,text=True,timeout=90)
        require(child.returncode==0,'Measurement worker failed: '+child.stderr)
        child_costs[method]=time.perf_counter_ns()-before
        workers[method]=json.loads(response.read_text(encoding='utf-8'))
    rows=[r for m in methods for r in workers[m]['rows']]
    latency=aggregate_latency(rows,[s['state_id'] for s in samples],methods)
    require(latency['complete'] and len(rows)==36,'Diagnostic timing call coverage differs')
    # Re-audit existing terminal evidence read-only, then summarize p1 results.
    # This is a two-game teacher diagnostic subset, never the final 108-game result.
    summary=json.loads((parent/'summary.json').read_text(encoding='utf-8'))
    conditions=[];combat_rows=[];operational=[];audit_begin=time.perf_counter_ns()
    for directory in episodes:
        entry=next(e for e in summary['episodes'] if e['directory']==directory.name)
        condition=next(c for c in manifest['schedule']['bc_development'] if c['id']==entry['condition_id'])
        audit=_check_episode(directory,condition)
        require(audit['normal_completion'] and not audit['quarantined'],'Existing teacher terminal audit failed')
        terminal=next(r for r in read_rows(directory/'results.jsonl') if r['kind']=='battle_finished' and r['player']=='p1')
        conditions.append(dict(condition,evaluation_method='original'))
        combat_rows.append(dict(condition_id=condition['id'],seeds=condition['seeds'],normal_completion=True,
                                quarantined=False,outcome=terminal['outcome'],reason=None))
        operational.append(dict(condition_id=condition['id'],**{
            k:audit[k] for k in ('selections','forced','accepted','rejected')}))
    combat=aggregate_combat(conditions,combat_rows)
    audit_ns=time.perf_counter_ns()-audit_begin
    require(all(sha(ROOT/p)==h for p,h in evidence.items()),'Original evidence/snapshots changed')
    result=dict(date='2026-11-25',status='passed_three_state_measurement_and_diagnostic_aggregation',
        scope='F3 diagnostic only: no new battles/training/final-team performance claim',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_evaluation_measurement.py --output '+str(output.relative_to(ROOT)),
        manifest_sha256=manifest['manifest_sha256'],input_fingerprint=schema.fingerprint,
        snapshot_manifest_sha256=old['manifest_sha256'],added_measurement_sources=added,
        script_sha256=sha(Path(__file__)),evidence_sha256=evidence,samples=frozen,snapshots=descriptors,
        runtime=manifest['versions'],cpu_threads=2,device='cpu',dtype='float32',
        latency=latency,workers=workers,
        combat_diagnostic=dict(label='existing_two_teacher_games_p1_only_not_final_evaluation',
                               conditions=conditions,rows=combat_rows,summary=combat,
                               operational_counts_both_players=operational),
        costs=dict(parent_freeze_ns=freeze_ns,child_process_total_ns=child_costs,
                   terminal_audit_and_aggregation_ns=audit_ns),
        timing_notes=['Nested forward clocks add instrumentation overhead to primary time',
            'Forward includes tensor creation, embeddings, projections, encoder and heads; not just attention',
            'Reset/replay/load/verification/preparation/network/disk are not pooled into measured decisions',
            'Peak RSS is process high-water including common Torch/harness/imports/replay, not isolated model bytes',
            'Sequential isolated method workers; fixed method order, only three representative states'],
        original_files_unchanged=True,diagnostic_total_ns=time.perf_counter_ns()-start,
        remaining=['Formal selected BC/RL models and frozen full available latency sample catalog',
                   'F4 final controller, common cumulative budget, frozen execution/resume and outcome adapters',
                   'F5 small integration; final 108 battles/full latency benchmark not run'])
    write(output/'result.json',result)
    write(ROOT/'docs/validation/2026-11-25-f3-measurement-check.json',result)
    print(json.dumps(dict(status=result['status'],calls=len(rows),measured=27,preparation=9,
        diagnostic_seconds=result['diagnostic_total_ns']/1e9,
        latency={m:v['decision'] for m,v in latency['methods'].items()}),ensure_ascii=False))


if __name__=='__main__':main()
