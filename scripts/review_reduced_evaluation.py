"""Existing CPU record arithmetic only; no battles or training."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT/name).read_text(encoding='utf-8'))


def main():
    sources=['docs/validation/2026-11-25-cpu-only-budget.json',
             'docs/validation/2026-11-25-resource-budget.json',
             'docs/validation/2026-11-25-p5-check.json',
             'docs/validation/2026-11-25-bc-shard-generation.json',
             'config/research/method-v4.json']
    cpu,resource,p5,generation,method=[read(p) for p in sources]
    epoch=cpu['bc_conditional']['seconds_per_epoch']
    e=resource['rl_time']['development24_seconds']/2
    block=resource['rl_time']['collection8_and_two_passes_seconds']
    sensitivity=cpu['rl_conditional']['sensitivity_block8_s']
    rl=[(e+5*(7*b+e))/3600 for b in (block,sensitivity)]
    collect=sum(p5['stages'][stage]['summary']['budget']['consumed_seconds']/2*count
                for stage,count in [('collect_bc_train',140),('collect_bc_development',30)])
    # Generation count scaling is a different, older source: not a new end-to-end measurement.
    stream=generation['streaming']
    generation_s=sum(v['seconds'] for v in stream['splits'].values())/265*12115
    final_s=resource['rl_time']['development24_seconds']/24*108
    old_dev_bytes=resource['storage']['measured_episode_bytes']['development']
    final_gib=old_dev_bytes/24*108/1024**3
    dev_saved_gib=old_dev_bytes/24*72/1024**3
    result=dict(status='conditional_arithmetic_not_new_performance_measurement',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/review_reduced_evaluation.py',
        adopted_counts=dict(training_lineages=1,bc_train=140,bc_development=30,rl_max=280,
                            development_per_round=12,development_rounds_max=6,final_per_method=36,final_total=108),
        unchanged_limits=method['limits'],
        time=dict(bc_seconds_per_epoch=epoch,teacher_collection_seconds=collect,
                  bc_generation_seconds_scenario=generation_s,rl_five_cycles_hours_scenarios=rl,
                  final_seconds_scenario=final_s,
                  total_hours_by_bc_epochs={str(n):[epoch*n/3600+r+(collect+generation_s+final_s)/3600 for r in rl]
                                            for n in (6,10,20,30)}),
        storage=dict(final_logs_gib_scenario=final_gib,reduced_dev_logs_saved_gib_scenario=dev_saved_gib,
                     updated_total_with_final_gib_scenario=cpu['storage_conditional']['current_plus_same_addition_gib']-dev_saved_gib+final_gib),
        limitations=['BC rows assumed 10360/1755 from small P5 data; full run not measured',
                     'RL scenarios mix old full block and later partial observations; not a confidence interval',
                     'final estimate applies model-vs-teacher development average to all methods, including teacher-vs-teacher',
                     'generation source predates CPU preparation repairs; linear count scenario only',
                     'total excludes extra recovery, controlled latency experiments and manual pauses; no completion guarantee',
                     'one training lineage does not estimate between-training variance; three games/role has limited resolution'],
        source_sha256={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sources+['scripts/review_reduced_evaluation.py']})
    path=ROOT/'docs/validation/2026-11-25-reduced-evaluation-cost.json'
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result['time'],indent=2))
    print(json.dumps(result['storage'],indent=2))


if __name__=='__main__':main()
