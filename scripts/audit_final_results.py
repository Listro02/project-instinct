"""Read-only artifact audit: no model forward, training, replay, server or evaluation."""
import collections
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'work/research-runs/final-main-v7-healbellfix-20261127'
OUT=ROOT/'docs/validation/2026-11-27-final-results-audit.json'
REPORT=ROOT/'docs/final-training-and-evaluation-report-2026-11-27.md'
checks=[];errors=[]
def check(ok,label,detail=None):
    checks.append(dict(check=label,passed=bool(ok),detail=detail))
    if not ok:errors.append(label)
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def pairs(items):
    d={}
    for k,v in items:
        if k in d:raise ValueError('Duplicate JSON key: '+k)
        d[k]=v
    return d
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'),object_pairs_hook=pairs)
def sealed(v):return v.get('sha256')==digest({k:x for k,x in v.items() if k!='sha256'})
def rows(p):
    return [json.loads(l,object_pairs_hook=pairs) for l in Path(p).read_text(encoding='utf-8').splitlines() if l.strip()]
def quantile(v,q):
    v=sorted(v);idx=(len(v)-1)*q;a=int(idx);b=math.ceil(idx)
    return v[a]+(v[b]-v[a])*(idx-a)
def main():
    protected={str(p):sha(p) for p in [REPORT,RUN/'state.json',RUN/'plan.json',RUN/'handoff.json']}
    plan=read(RUN/'plan.json');state=read(RUN/'state.json')
    combo=read(RUN/'post-budget-latency-continuation/combined-evaluation-summary.json')
    check(sealed(plan) and sealed(state),'sealed_plan_and_state')
    check(state['plan_sha256']==plan['sha256'] and combo['parent_run_id']==state['run_id'],'run_plan_identity')
    check(combo['frozen_within_budget_state_sha256']==sha(RUN/'state.json'),'frozen_state_matches_extension')
    check(state['pending'] is None and not state['failures'] and not (RUN/'writer.lock').exists(),'clean_terminal_state')
    manifest=plan['manifest'];check(manifest['manifest_sha256']==hashlib.sha256(canonical({k:v for k,v in manifest.items() if k!='manifest_sha256'})).hexdigest(),'manifest_logical_hash')
    bad=[k for k,h in plan['source_sha256'].items() if not (ROOT/k).is_file() or sha(ROOT/k)!=h]
    check(not bad,'source_pins',dict(count=len(plan['source_sha256']),mismatches=bad))
    jobs={j['id']:j for j in plan['jobs']};check(len(jobs)==len(plan['jobs'])==397,'unique_planned_jobs')
    expected_roles={(m,a,b,r) for m in ('original','bc','bc_rl') for a in ('T22','T02','T19','T08') for b in ('T22','T02','T19','T08') if a!=b for r in (1,2,3)}
    actual_roles={(c['evaluation_method'],c['p1']['team'],c['p2']['team'],c['repeat']) for c in plan['conditions']}
    check(actual_roles==expected_roles and len(plan['conditions'])==108,'independent_final_role_schedule')
    within={};chains=[];within_files=list(RUN.glob('receipt-*.json'))
    for key,r in state['completed'].items():
        check(sealed(r) and r['run_id']==state['run_id'] and r['plan_sha256']==plan['sha256'] and r['job_id']==key,'within_receipt:'+key)
        f=RUN/('receipt-'+digest(key)+'.json');check(f.exists() and read(f)==r,'receipt_file:'+key)
        within[key]=r
        current=r;chain=[];seen=set()
        while 'adopted_from' in current:
            a=current['adopted_from'];directory=Path(a['directory']);parent=read(directory/'state.json');pr=parent['completed'][key]
            check(str(directory) not in seen,'acyclic_adoption:'+key);seen.add(str(directory))
            check(sealed(pr) and pr['sha256']==a['receipt_sha256'] and pr['run_id']==a['run_id'] and pr['plan_sha256']==a['plan_sha256'] and pr['result']==current['result'],'adoption:'+key+':'+directory.name)
            check(read(directory/('receipt-'+digest(key)+'.json'))==pr,'parent_receipt_file:'+key+':'+directory.name)
            chain.append(directory.name);current=pr
        if chain:chains.append(dict(job_id=key,parents=chain))
    check(len(within_files)==len(within)==269,'within_receipt_inventory')
    post={}
    for f in (RUN/'post-budget-latency-continuation/receipts').glob('receipt-*.json'):
        r=read(f);k=r['job_id']
        check(sealed(r) and r['parent_run_id']==state['run_id'] and r['plan_sha256']==plan['sha256'] and k in jobs and jobs[k]['kind']=='latency','extension_receipt:'+k)
        check(k not in post and k not in within,'no_duplicate_extension:'+k);post[k]=r
    combined={**within,**post};expected={k for k,j in jobs.items() if j['kind']!='report'}
    check(set(combined)==expected,'complete_combat_and_latency_inventory',dict(missing=sorted(expected-set(combined)),extra=sorted(set(combined)-expected)))
    check('report' not in state['completed'],'report_job_not_executed')
    sample=read(Path(plan['sample_file']));check(sha(plan['sample_file'])==plan['sample_file_sha256'] and sealed(sample),'sample_file_hash')
    check(sample['samples']==plan['samples'] and len({i['state_id'] for i in plan['samples']})==24,'frozen_24_samples')
    roles=collections.Counter(tuple(i['role']) for i in plan['samples']);check(len(roles)==12 and set(roles.values())=={2},'sample_role_coverage')
    sample_sources={}
    for i in plan['samples']:
        check(i['state_id']==digest(dict(condition=i['condition_id'],player=i['player'],decision=i['decision_id'],observation=i['observation_sha256'])),'sample_id:'+i['state_id'])
        for n,h in i['source_sha256'].items():sample_sources[str(ROOT/i['episode']/n)]=h
    check(all(sha(Path(f))==h for f,h in sample_sources.items()),'sample_original_file_hashes',len(sample_sources))
    combat=collections.defaultdict(collections.Counter);physical=[];counts=collections.Counter();models_by_episode=collections.Counter();acceptance=collections.Counter();method_resources=collections.defaultdict(list)
    for k,j in jobs.items():
        if j['kind']!='combat':continue
        r=combined[k]['result'];c=j['condition'];m=c['evaluation_method']
        check(r['normal_completion'] and not r['quarantined'] and r['seeds']==c['seeds'],'combat_result:'+k)
        role=(c['p1']['team'],c['p2']['team'],c['repeat']);root=manifest['config']['seed']['root']
        def seed(domain,*identity,engine=False):
            b=hashlib.sha256(canonical(['instinct-seed-v1',root,domain,list(identity)])).digest()
            return [int.from_bytes(b[t:t+2],'big') for t in range(0,8,2)] if engine else int.from_bytes(b[:8],'big')&((1<<63)-1)
        check(c['seeds']['engine']==seed('final_engine',*role,engine=True) and c['seeds']['p2_policy']==seed('final_teacher',*role,'p2'),'derived_seed:'+k)
        check(c['seeds']['p1_policy']==(seed('final_teacher',*role,'p1') if m=='original' else None),'p1_seed:'+k)
        ep=Path(r['attempts'][-1]['directory']);physical.append(str(ep))
        proofs=list((ep/'engine').glob('battle-*.json'));check(len(proofs)==1,'one_engine_terminal:'+k)
        proof=read(proofs[0]);seedtext=','.join(map(str,c['seeds']['engine']))
        check(proof['verified'] and proof['seed']==c['seeds']['engine'] and proof['engine_seed']==seedtext and proof['input_start_seed']==seedtext,'engine_seed:'+k)
        terminal=[x for x in rows(ep/'results.jsonl') if x['kind']=='battle_finished'];outcomes={x['player']:x['outcome'] for x in terminal}
        check(len(terminal)==2 and outcomes['p1']==r['outcome'] and outcomes['p2']=={'win':'loss','loss':'win','tie':'tie'}[r['outcome']],'terminal_outcomes:'+k)
        engineplan=read(ep/'engine/plan.json');want=engineplan['players'][0] if r['outcome']=='win' else engineplan['players'][1] if r['outcome']=='loss' else ''
        check(proof['winner']==want and all(x['battle_id']==proof['battle_id'] for x in terminal),'engine_winner:'+k)
        settings=read(ep/'config.resolved.json')
        check(settings['policy_seeds'][0]=={s:c['seeds'][s+'_policy'] for s in ('p1','p2')},'worker_policy_seed:'+k)
        if m!='original':
            d=settings['evaluation_snapshot'];models_by_episode[d['sha256']]+=1
            check(d['model_version']==plan['models'][m]['model_version'] and sha(d['path'])==d['sha256'],'worker_model:'+k)
        for side in ('p1','p2'):
            t=next(t for t in manifest['teams'] if t['id']==c[side]['team']);override=plan['team_delivery']['overrides'].get(t['id'])
            check(sha(ep/'teams'/f'{side}.txt')==(override['sha256'] if override else t['sha256']),'delivered_team:'+k+':'+side)
        ds=rows(ep/'decisions.jsonl');counts.update(x['kind'] for x in ds)
        audit=read(ep/'audit.json');statuses=collections.Counter(x['status'] for x in audit['decisions'])
        selected=sum(x['kind']=='selected' for x in ds);forced=sum(x['kind']=='forced' for x in ds)
        engine_choices=sum(x.startswith('>p1 move ') or x.startswith('>p1 switch ') or x.startswith('>p2 move ') or x.startswith('>p2 switch ') for x in proof['input_log'])
        check(audit['normal_completion'] and not audit['errors'] and not audit['rejected'] and not audit['unconfirmed'] and audit['accepted']==statuses['accepted']==selected+forced==engine_choices,'choice_acceptance:'+k)
        acceptance[m]+=audit['accepted']
        method_resources[m].append(read(ep/'worker-result.json')['resources'])
        combat[m][r['outcome']]+=1
    check(len(set(physical))==108,'no_reused_physical_episode')
    metrics={}
    for m,c in combat.items():
        wanted=combo['combat']['methods'][m]
        check((c['win'],c['loss'],c['tie'])==(wanted['wins'],wanted['losses'],wanted['draws']),'combat_summary:'+m)
        metrics[m]=dict(wins=c['win'],losses=c['loss'],draws=c['tie'],win_rate=c['win']/36,mean_result=(c['win']-c['loss'])/36)
    latency=collections.defaultdict(list);by_state=collections.defaultdict(list)
    for k,r in combined.items():
        j=jobs[k]
        if j['kind']!='latency':continue
        v=r['result'];i=j['sample']
        check((v['method'],v['state_id'],v['kind'],v['repeat'])==(j['method'],i['state_id'],j['call_kind'],j['repeat']),'latency_identity:'+k)
        check(v['command'] in i['model_commands'] and v['candidates']==i['candidates'],'latency_candidates:'+k)
        check(v['decision_ns']>=0 and (v['forward_ns'] is None or 0<=v['forward_ns']<=v['decision_ns']),'latency_timer:'+k)
        by_state[(v['method'],v['state_id'])].append(v);latency[v['method']].append(v)
    timing={}
    for m,rs in latency.items():
        check(len(rs)==96 and sum(v['kind']=='preparation' for v in rs)==24,'method_call_count:'+m)
        measured=[v for v in rs if v['kind']=='measurement'];centers=[]
        for sid in [i['state_id'] for i in plan['samples']]:
            vs=by_state[(m,sid)]
            check(len(vs)==4 and len({(v['command'],v['output_sha256']) for v in vs})==1,'stable_four_calls:'+m+':'+sid)
            centers.append(median([v['decision_ns'] for v in vs if v['kind']=='measurement']))
        vals=[v['decision_ns'] for v in measured];timing[m]=dict(primary_median_ms=median(centers)/1e6,p95_ms=quantile(vals,.95)/1e6,max_ms=max(vals)/1e6)
        summary=combo['latency_combined_complete']['methods'][m]['decision']
        check(all(math.isclose(timing[m][key],summary[field],abs_tol=1e-10) for key,field in [('primary_median_ms','primary_median_of_state_medians_ms'),('p95_ms','p95_all_measured_ms'),('max_ms','max_all_measured_ms')]),'latency_summary:'+m)
    # Read model payloads only: tensor equality and byte hashes, no model construction/forward.
    import torch
    weight_checks={}
    for m,d in plan['models'].items():
        check(sha(d['path'])==d['sha256'],'snapshot_bytes:'+m)
        payload=torch.load(d['path'],map_location='cpu',weights_only=False)
        h=hashlib.sha256()
        for name,tensor in sorted(payload['model'].items()):h.update(name.encode());h.update(tensor.contiguous().numpy().tobytes())
        check(h.hexdigest()==d['model_version']==payload['model_version'],'weight_digest:'+m)
        check(payload['scope']=='selected' and payload['runtime']['device']=='cpu' and payload['runtime']['dtype']=='float32' and payload['runtime']['cpu_threads']==2,'snapshot_runtime_scope:'+m)
        parentpath=payload['provenance']['source_revision']['parent_snapshot_path'];old=torch.load(parentpath,map_location='cpu',weights_only=False)
        equal=all(torch.equal(v,old['model'][key]) for key,v in payload['model'].items())
        check(equal,'parent_tensors:'+m)
        check(payload['source_sha256']=={k:v for k,v in manifest['source_sha256'].items() if k.startswith('instinct/')},'snapshot_source:'+m)
        check(sha(payload['provenance']['checkpoint_path'])==payload['provenance']['checkpoint_sha256'],'selected_checkpoint_bytes:'+m)
        weight_checks[m]=dict(file_sha256=d['sha256'],weights_sha256=h.hexdigest(),parent_tensors_equal=equal,selection=payload['provenance']['selection'],parameter_count=sum(t.numel() for t in payload['model'].values()))
    resources={m:dict(episodes=len(rs),peak_rss_bytes=max(v['process_peak_rss_bytes'] for v in rs),min_available_bytes=min(v['available_system_bytes'] for v in rs)) for m,rs in method_resources.items()}
    report_hashes={}
    report_text=REPORT.read_text(encoding='utf-8')
    for p in [RUN/'state.json',RUN/'post-budget-latency-continuation/combined-evaluation-summary.json',RUN/'operator-logs/final-read-only-summary.json',Path(plan['sample_file'])]:
        report_hashes[str(p)]=sha(p);check(sha(p) in report_text,'report_file_hash:'+p.name)
    training_times={}
    for prefix in ('bc','rl'):
        path=ROOT/f'work/learning-runs/{prefix}-main-v7-20261126/latest.pt'
        saved=torch.load(path,map_location='cpu',weights_only=False)
        training_times[prefix]=dict(raw_checkpoint_consumed_seconds=saved['consumed_seconds'],latest_file_sha256=sha(path))
        del saved
    check(abs(sum((3129.061,16761.907,16233.176,combo['timing_accounting']['total_combined_seconds']))-39741.597)<.001,'pipeline_recorded_time_arithmetic')
    check(all(sha(Path(f))==h for f,h in protected.items()),'audit_did_not_modify_protected_files')
    result=dict(scope='read_only_artifact_audit_no_experiments',checks=checks,errors=errors,
        protected_before_after=protected,counts=dict(within=len(within),post=len(post),combat=108,latency=288,report_job_completed=False),
        adoption_chains=chains,combat=metrics,decision_event_counts=dict(counts),worker_snapshot_hash_counts=dict(models_by_episode),
        latency_recomputed=timing,model_checks=weight_checks,timing_accounting=combo['timing_accounting'],
        accepted_by_method=dict(acceptance),worker_resources=resources,report_hashes_verified=report_hashes,training_checkpoint_time_readback=training_times,
        last_combat_consumed_seconds=max(r['consumed_seconds'] for r in within.values() if 'condition_id' in r['result']),
        report_file_sha256=sha(REPORT),combined_summary_sha256=sha(RUN/'post-budget-latency-continuation/combined-evaluation-summary.json'))
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k in ('errors','counts','combat','latency_recomputed','decision_event_counts')},ensure_ascii=False))
    return bool(errors)

if __name__=='__main__':sys.exit(main())
