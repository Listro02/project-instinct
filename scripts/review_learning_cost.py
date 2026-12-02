"""Bounded cost attribution on copies of P5 state; no production changes/battles."""
from collections import defaultdict
from contextlib import ExitStack
import gc
import json
from pathlib import Path
import statistics
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import torch
import instinct.learning as learning
from instinct.research import build_manifest,sha


class Meter:
    """Exclusive nested wall time, plus inclusive call boundaries, on synchronous CPU."""
    def __init__(self):
        self.stack=[];self.seconds=defaultdict(float);self.inclusive=defaultdict(float);self.calls=defaultdict(int)

    def wrapper(self,fn,label):
        def measured(*args,**kwargs):
            frame=[time.perf_counter(),0.0];self.stack.append(frame)
            try:
                return fn(*args,**kwargs)
            finally:
                elapsed=time.perf_counter()-frame[0];self.stack.pop()
                if self.stack:self.stack[-1][1]+=elapsed
                self.seconds[label]+=elapsed-frame[1];self.inclusive[label]+=elapsed;self.calls[label]+=1
        return measured

    def result(self):
        return dict(exclusive_seconds=dict(self.seconds),inclusive_seconds=dict(self.inclusive),calls=dict(self.calls))


def describe(values):
    return dict(n=len(values),mean=statistics.mean(values),median=statistics.median(values),min=min(values),max=max(values))


def run():
    torch.set_num_threads(2)
    output=ROOT/'work/learning-runs/cost-review-20261125';output.mkdir(exist_ok=True,parents=True)
    sources={p:sha(ROOT/p) for p in ['work/learning-runs/p5-20261125/rl/ppo-start.pt',
        'work/learning-runs/p5-20261125/rl/latest.pt','work/learning-runs/p5-20261125/bc/latest.pt',
        'docs/validation/2026-11-25-p5-check.json','config/research/method-v2.json','config/research/run-v2.json']}
    manifest=build_manifest()
    started=time.perf_counter();session=learning.LearningSession.load(ROOT/'work/learning-runs/p5-20261125/rl/ppo-start.pt',manifest)
    load_seconds=time.perf_counter()-started
    require_stage=session.rl['pending']['stage'];assert require_stage=='update'
    rows=[]
    for i in range(3):
        meter=Meter()
        with ExitStack() as stack:
            targets=[(learning,'digest','validation.full_batch_digest'),(learning,'weights_hash','validation.model_hash'),
                (session.schema,'validate','validation.record_schema'),(session,'inputs','input_restore'),
                (session.model,'forward','learning.forward'),(learning,'finite_step','learning.backward_clip_optimizers'),
                (session,'state','checkpoint.snapshot_build'),(torch,'save','checkpoint.serialize_write'),
                (session,'advance_rl','update.other'),(session,'save','checkpoint.filesystem_checks_replace')]
            for obj,name,label in targets:stack.enter_context(patch.object(obj,name,meter.wrapper(getattr(obj,name),label)))
            started=time.perf_counter()
            update=session.advance_rl()
            session.save(output/'diagnostic-latest.pt')
            wall=time.perf_counter()-started
        row=dict(index=i+1,n=update['n'],wall_seconds=wall,checkpoint_bytes=(output/'diagnostic-latest.pt').stat().st_size,**meter.result())
        assert abs(sum(row['exclusive_seconds'].values())-wall)<.02
        rows.append(row)
        print(json.dumps(dict(step=i+1,wall_seconds=wall,exclusive_seconds=row['exclusive_seconds'])),flush=True)
    del session;gc.collect()
    # Plain-state BC write timing: preserve all state/data, without source rebinding or BC updates.
    started=time.perf_counter();bc=torch.load(ROOT/'work/learning-runs/p5-20261125/bc/latest.pt',map_location='cpu',weights_only=False)
    bc_load=time.perf_counter()-started
    bc_writes=[]
    for _ in range(3):
        path=output/'bc-copy.pt';tmp=path.with_suffix('.pt.tmp');started=time.perf_counter()
        torch.save(bc,tmp);tmp.replace(path);bc_writes.append(time.perf_counter()-started)
    del bc;gc.collect()
    assert all(sha(ROOT/p)==h for p,h in sources.items())
    p5=json.loads((ROOT/'docs/validation/2026-11-25-p5-check.json').read_text(encoding='utf-8'))
    E=p5['workflow_time_seconds']['initial_development_with_recovery']
    B=p5['workflow_time_seconds']['rl_collection_and_old_policy_verification']+p5['workflow_time_seconds']['ppo_primary_with_checkpoint_and_resume']
    scenarios=[dict(cycles=c,training_battles=c*56,development_battles=(c+1)*24,seconds=E+c*(7*B+E),minutes=(E+c*(7*B+E))/60) for c in [1,2,5]]
    labels=set(k for row in rows for k in row['exclusive_seconds'])
    result=dict(date='2026-11-25',status='cost_review_only_no_design_change',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/review_learning_cost.py',
        source_sha256={**manifest['source_sha256'],'scripts/review_learning_cost.py':sha(Path(__file__))},
        original_artifacts_sha256=sources,originals_unchanged=True,device='cpu',cpu_threads=2,
        rounds=rows,exclusive_category_seconds={label:describe([r['exclusive_seconds'].get(label,0) for r in rows]) for label in sorted(labels)},
        inclusive_category_seconds={label:describe([r['inclusive_seconds'].get(label,0) for r in rows]) for label in sorted(labels)},
        checkpoint_load_seconds=load_seconds,bc_plain_load_seconds=bc_load,bc_plain_save_seconds=describe(bc_writes),
        artifact_sizes_bytes={p:(ROOT/p).stat().st_size for p in sources if p.endswith('.pt')},
        historical_P5=p5['workflow_time_seconds'],linear_planning_scenarios=dict(batch_seconds=B,development_round_seconds=E,cycles=scenarios,
            max_batch_seconds_for_five_cycles_in_7200=(7200-6*E)/35),
        activity=dict(new_battles=0,diagnostic_PPO_minibatch_updates=3,diagnostic_actor_steps=3,diagnostic_value_steps=3,
                      production_checkpoints_or_code_changed=False,budget_or_method_changed=False),
        limits=['Only three consecutive minibatches from one fixed 411-decision P5 batch; cache and system load affect timings.',
            'CPU nested wrapper attribution is wall-time instrumentation, not a proof of hardware compute utilization.',
            'BC write measurements cover torch serialization/write/replace, not full BC session validation or filesystem scan.',
            'Linear budget estimates assume repeated P5 costs, include its checkpoint/recovery overhead and exclude extra reference replay; not measured full-run results.',
            'Optimization candidates have not been implemented or adopted; no runtime saving guarantee is inferred.'])
    path=ROOT/'docs/validation/2026-11-25-learning-cost-review.json'
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=result['status'],exclusive_category_seconds=result['exclusive_category_seconds'],bc_plain_save_seconds=result['bc_plain_save_seconds'],scenarios=scenarios),ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':run()
