"""F3 CPU decision boundaries and pure summaries; never train or run battles."""
from __future__ import annotations

import math
import random
from statistics import median,NormalDist
import time

import torch
from poke_env.player import SimpleHeuristicsPlayer

from instinct.observation_replay import digest
from instinct.research import require


def measure_decision(policy,state_factory,*,state_id,kind,repeat,clock=time.perf_counter_ns):
    """One fresh input/RNG -> one action. Replay/reset and checks are outside timing.

    Forward is nested inside the same call, including the model's tensor creation,
    embedding/projection/encoder/head. Its two clock reads add small instrumentation
    overhead to decision_ns; no additional model call or prepared-input cache.
    """
    require(kind in ('preparation','measurement') and type(repeat) is int and repeat>=0,'Invalid timing call')
    outside_py=random.getstate();outside_torch=torch.get_rng_state().clone()
    model=policy.selector.model if policy.selector is not None else None
    had_forward=model is not None and 'forward' in model.__dict__
    owned_forward=model.__dict__.get('forward') if model is not None else None
    forward_times=[]
    try:
        started=clock();state=state_factory()
        candidates=state.visible['legal_actions']
        require(len(candidates)>=2,'Latency requires an actual multi-candidate decision')
        input_hash=digest(state.visible)
        random.setstate(state.rng_before)
        # Dropout is disabled; using the same CPU RNG state also detects accidental consumption.
        torch.set_rng_state(outside_torch)
        if model is not None:
            require(not model.training and all(not p.requires_grad for p in model.parameters()),'Unfrozen timing model')
            forward=model.forward
            def timed_forward(*args,**kwargs):
                begin=clock();result=forward(*args,**kwargs)
                forward_times.append(clock()-begin)
                return result
            model.forward=timed_forward
        ready=clock()
        if policy.method=='original':
            # RNG is already installed outside the timed region. Native strategy unchanged.
            command=str(SimpleHeuristicsPlayer.choose_move(state.teacher,state.battle))
            require(command in candidates,'Teacher returned a non-candidate command')
        else:
            command=policy.choose(state.visible)
        returned=clock()
        require(command in candidates and digest(state.visible)==input_hash,'Action/input mismatch')
        if model is None:
            require(command==state.action and random.getstate()==state.rng_after,'Original teacher/RNG drift')
            output_hash=digest(dict(command=command,next_rng=random.getstate()))
            records=None;forward_ns=None
        else:
            require(len(forward_times)==1,'Expected one forward per decision')
            output=policy.last['output'];sample=policy.last['sample']
            require(len(sample.commands)==len(set(sample.commands))==len(candidates) and
                    set(sample.commands)==set(candidates),'Model candidate set differs')
            require(sample.commands==state.model_commands,'Frozen model candidate order differs')
            require(all(not v.requires_grad for v in output.values()) and
                    all(p.grad is None for p in model.parameters()),'Inference built gradients')
            require(random.getstate()==state.rng_before,'Model consumed Python action RNG')
            output_hash=digest(dict(commands=sample.commands,output={k:v.tolist() for k,v in output.items()}))
            records=len(sample.records);forward_ns=forward_times[0]
        require(torch.equal(outside_torch,torch.get_rng_state()),'Inference consumed Torch RNG')
        end=clock()
        row=dict(state_id=state_id,method=policy.method,kind=kind,repeat=repeat,
                 decision_ns=returned-ready,forward_ns=forward_ns,reset_ns=ready-started,
                 verification_ns=end-returned,command=command,output_sha256=output_hash,
                 candidates=len(candidates),records=records)
        require(row['decision_ns']>=0 and row['reset_ns']>=0 and row['verification_ns']>=0,'Clock moved backwards')
        require(forward_ns is None or 0<=forward_ns<=row['decision_ns'],'Invalid nested forward timing')
        return row
    finally:
        if model is not None:
            if had_forward:model.forward=owned_forward
            else:model.__dict__.pop('forward',None)
        random.setstate(outside_py);torch.set_rng_state(outside_torch)


def linear_quantile(values,q):
    require(values and 0<=q<=1,'Invalid quantile input')
    ordered=sorted(values);index=(len(ordered)-1)*q;lo=math.floor(index);hi=math.ceil(index)
    return ordered[lo]+(ordered[hi]-ordered[lo])*(index-lo)


def aggregate_latency(rows,state_ids,methods,*,preparation=1,repetitions=3):
    """Missing trailing calls stay partial; preparation never enters latency metrics."""
    require(len(state_ids)==len(set(state_ids)) and len(methods)==len(set(methods)),'Duplicate state/method')
    require(preparation==1 and repetitions==3,'Adopted timing repeats differ')
    indexed={}
    for row in rows:
        method,state,kind,repeat=(row[k] for k in ('method','state_id','kind','repeat'))
        require(method in methods and state in state_ids and kind in ('preparation','measurement'),'Unexpected timing row')
        require(type(repeat) is int and 0<=repeat<(preparation if kind=='preparation' else repetitions),'Invalid timing repeat')
        key=(method,state,kind,repeat)
        require(key not in indexed,'Duplicate timing call')
        for name in ('decision_ns','reset_ns','verification_ns'):
            require(type(row[name]) is int and row[name]>=0,'Invalid timing duration')
        forward=row['forward_ns']
        require((method=='original' and forward is None) or
                (method!='original' and type(forward) is int and 0<=forward<=row['decision_ns']),
                'Invalid forward duration')
        indexed[key]=row
    result={}
    def summarize(values,state_medians):
        return dict(primary_median_of_state_medians_ms=median(state_medians)/1e6 if state_medians else None,
                    p95_all_measured_ms=linear_quantile(values,0.95)/1e6 if values else None,
                    max_all_measured_ms=max(values)/1e6 if values else None)
    for method in methods:
        pooled=[];forward_pool=[];centers=[];forward_centers=[];per_state=[];missing=[]
        for state in state_ids:
            prep=[indexed[(method,state,'preparation',i)] for i in range(preparation)
                  if (method,state,'preparation',i) in indexed]
            calls=[indexed[(method,state,'measurement',i)] for i in range(repetitions)
                   if (method,state,'measurement',i) in indexed]
            require(not calls or len(prep)==preparation,'Measured call without preparation')
            all_calls=prep+calls
            require(len({(r['command'],r['output_sha256']) for r in all_calls})<=1,'Repeated input/output drift')
            values=[r['decision_ns'] for r in calls];pooled.extend(values)
            complete=len(calls)==repetitions
            center=median(values) if complete else None
            if complete:centers.append(center)
            if method!='original':
                f=[r['forward_ns'] for r in calls];forward_pool.extend(f)
                if complete:forward_centers.append(median(f))
            for kind,n in (('preparation',preparation),('measurement',repetitions)):
                missing.extend(dict(state_id=state,kind=kind,repeat=i) for i in range(n)
                               if (method,state,kind,i) not in indexed)
            per_state.append(dict(state_id=state,measured_calls=len(calls),complete=complete,
                                  median_ms=center/1e6 if center is not None else None))
        selected=[r for r in rows if r['method']==method]
        result[method]=dict(planned_states=len(state_ids),complete_states=len(centers),
            actual_states=sum(s['measured_calls']>0 for s in per_state),measured_calls=len(pooled),
            preparation_calls=sum(r['kind']=='preparation' for r in selected),complete=not missing,
            missing_calls=missing,decision=summarize(pooled,centers),
            forward=summarize(forward_pool,forward_centers) if method!='original' else None,
            reset_total_ms=sum(r['reset_ns'] for r in selected)/1e6,
            verification_total_ms=sum(r['verification_ns'] for r in selected)/1e6,
            preparation_decision_total_ms=sum(r['decision_ns'] for r in selected if r['kind']=='preparation')/1e6,
            per_state=per_state)
    return dict(unit='milliseconds',quantile='linear',methods=result,
                complete=all(r['complete'] for r in result.values()),
                primary_uses_only_states_with_all_three_measured_calls=True)


def wilson(wins,n):
    require(type(wins) is int and type(n) is int and 0<=wins<=n,'Invalid Wilson counts')
    if not n:return None
    z=NormalDist().inv_cdf(0.975);p=wins/n;denom=1+z*z/n
    center=(p+z*z/(2*n))/denom;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denom
    return [max(0.0,center-half),min(1.0,center+half)]


def aggregate_combat(conditions,rows,*,final_manifest=None):
    """Validated condition-level results, one row per condition, p1 outcome only.

    Attempts must be reconciled by the runner before calling this function. It
    rejects duplicates instead of counting retries twice or silently taking last.
    """
    planned={c['id']:c for c in conditions}
    require(len(planned)==len(conditions),'Duplicate planned condition')
    if final_manifest is not None:
        require(len(conditions)==final_manifest['counts']['final_battles_total']==108 and
                conditions==final_manifest['schedule']['final_combat'],
                'Full frozen final plan required for headline eligibility')
    actual={}
    for row in rows:
        key=row['condition_id'];require(key in planned and key not in actual,'Unexpected/duplicate combat result')
        condition=planned[key]
        require(row['seeds']==condition['seeds'],'Combat seed drift')
        require(type(row['normal_completion']) is bool and type(row['quarantined']) is bool,'Invalid completion flags')
        if row['normal_completion']:
            require(not row['quarantined'] and row['outcome'] in ('win','loss','tie'),'Invalid normal outcome')
        else:require(row['outcome'] is None and bool(row['reason']),'Incomplete outcome/reason mismatch')
        actual[key]=row
    def counts(games,include_interval):
        valid=[actual[c['id']] for c in games if c['id'] in actual and actual[c['id']]['normal_completion']]
        w=sum(r['outcome']=='win' for r in valid);l=sum(r['outcome']=='loss' for r in valid);n=len(valid)
        missing=[c['id'] for c in games if c['id'] not in actual]
        interrupted=[dict(condition_id=c['id'],reason=actual[c['id']]['reason'],
                          quarantined=actual[c['id']]['quarantined'])
                     for c in games if c['id'] in actual and not actual[c['id']]['normal_completion']]
        answer=dict(planned=len(games),wins=w,losses=l,draws=n-w-l,normal_completed=n,
                    win_rate=w/n if n else None,mean_battle_result=(w-l)/n if n else None,
                    complete=n==len(games),not_attempted=missing,incomplete=interrupted)
        if include_interval:answer['win_rate_wilson95']=wilson(w,n)
        return answer
    methods={}
    for method in dict.fromkeys(c['evaluation_method'] for c in conditions):
        games=[c for c in conditions if c['evaluation_method']==method]
        roles=list(dict.fromkeys((c['p1']['team'],c['p2']['team']) for c in games))
        methods[method]=dict(**counts(games,True),per_role=[dict(role=list(role),**counts(
            [c for c in games if (c['p1']['team'],c['p2']['team'])==role],False)) for role in roles])
    complete=bool(conditions) and all(m['complete'] for m in methods.values())
    return dict(planned=len(conditions),reported=len(rows),complete=complete,
                headline_eligible=complete and final_manifest is not None,
                plan_scope='frozen_final' if final_manifest is not None else 'diagnostic_or_subset',
                scope='fixed_model_fixed_schedule_exploratory_binomial_approximation',methods=methods)
