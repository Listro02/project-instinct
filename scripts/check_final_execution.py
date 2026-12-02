"""F4 diagnostic only: frozen existing weights, fake transport, fresh-process resume."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

STARTED=time.monotonic()

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.final_execution import FinalExecution,freeze,read
from instinct.research import ROOT,build_manifest,require


def fake(job,deadline,plan):
    c=job['condition']
    return dict(condition_id=c['id'],seeds=c['seeds'],normal_completion=True,
                quarantined=False,outcome='tie',reason=None)


def main():
    p=argparse.ArgumentParser();p.add_argument('--resume',type=Path)
    p.add_argument('--setup-start-wall',type=float);args=p.parse_args()
    if args.resume:
        with FinalExecution(args.resume) as run:
            run.resume(setup_seconds=time.time()-args.setup_start_wall);require(len(run.state['completed'])==2,'Receipt not recovered')
            run.step(fake,allow_diagnostic=True)
            require(len(run.state['completed'])==3,'Wrong resume cursor')
        return
    import torch
    from instinct.model_input import InputSchema
    from instinct.evaluation_inference import load_evaluation_snapshot,EvaluationPolicy
    from instinct.observation_replay import ObservationReplay
    torch.set_num_threads(2)
    old=read(ROOT/'work/learning-runs/f2-inference-20261125/manifest.json')
    f2=read(ROOT/'docs/validation/2026-11-25-f2-inference-check.json')
    models={m:f2['models'][m]['descriptor'] for m in ('bc','bc_rl')}
    commands={};schema=InputSchema()
    for method,d in models.items():
        model,_=load_evaluation_snapshot(d['path'],old,schema,expected_sha256=d['sha256'],method=method,allow_diagnostic=True)
        state=ObservationReplay(ROOT/'work/learning-runs/p5-20261125/teacher/20261125-123613-7741c790/episode-0001-attempt-1','p1').replay('p1-000001')
        commands[method]=EvaluationPolicy(method,model=model,schema=schema)(state)
    plan=freeze(build_manifest(),models,ROOT/'work/research/f3-measurement-v3-20261125/samples.json',diagnostic=True)
    directory=ROOT/'work/research-runs/f4-diagnostic-v2-20261125'
    with FinalExecution(directory) as run:
        run.create(plan,setup_seconds=time.monotonic()-STARTED);run.step(fake,allow_diagnostic=True)
        def interrupted():raise RuntimeError('injected_after_receipt')
        try:run.step(fake,allow_diagnostic=True,after_receipt=interrupted)
        except RuntimeError as e:require(str(e)=='injected_after_receipt','Unexpected fault')
    subprocess.run([sys.executable,str(Path(__file__).resolve()),'--resume',str(directory),
                    '--setup-start-wall',str(time.time())],check=True,cwd=ROOT,timeout=60)
    with FinalExecution(directory) as run:
        run.resume();report=run.report()
        require(len(run.state['completed'])==3 and run.state['pending'] is None,'Duplicate/lost jobs')
        require(not report['combat']['headline_eligible'],'Diagnostic promoted to final')
        elapsed=run.budget.elapsed
    result=dict(status='passed_three_fake_conditions_and_fresh_process_resume',
        scope='diagnostic_only_no_live_final_battles',model_commands=commands,planned_jobs=len(plan['jobs']),
        completed_conditions=3,receipt_recovered=True,seed_identity_checked=True,
        consumed_seconds=elapsed,run_directory=str(directory),report=report,
        remaining=['Validated live supervised transport/terminal and retry adapter remains closed',
                   'F5 integration including latency/report stage callbacks',
                   'Actual selected models and formal sample catalog'])
    (ROOT/'docs/validation/2026-11-25-f4-execution-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:result[k] for k in ('status','completed_conditions','consumed_seconds')}))


if __name__=='__main__':main()
