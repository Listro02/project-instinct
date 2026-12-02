"""Bounded F4 live diagnostic: two DEVELOPMENT-team games, no training/final games."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import time
START=time.monotonic()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.final_execution import FinalExecution,freeze,read
from instinct.final_transport import FinalTransport
from instinct.research import ROOT,build_manifest,sha,require
from instinct.research_run import atomic_json


class FaultOnce(FinalTransport):
    def launch(self,episode,deadline):
        if episode.name=='attempt-1' and not getattr(self,'fault_done',False):
            self.fault_done=True
            atomic_json(episode/'worker-result.json',dict(status='interrupted',reason='transient_connection',
                injected=True,error='Diagnostic injection before client launch; not a real network failure'))
            return 'worker_exited'
        return super().launch(episode,deadline)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--resume',type=Path);parser.add_argument('--start-wall',type=float)
    args=parser.parse_args()
    if args.resume:
        with FinalExecution(args.resume) as run:
            run.resume(setup_seconds=time.time()-args.start_wall)
            transport=FinalTransport()
            while run.step(transport,allow_diagnostic=True):pass
            report=run.report();run.save()
            require(len(run.state['completed'])==len(run.plan['jobs']),'Incomplete diagnostic')
            atomic_json(run.directory/'verified-report.json',report)
        return
    import torch
    from instinct.model_input import InputSchema
    from instinct.evaluation_inference import export_diagnostic_snapshot
    torch.set_num_threads(2);schema=InputSchema();manifest=build_manifest()
    directory=ROOT/'work/research-runs/f4-live-v2-20261125';directory.mkdir(exist_ok=False)
    exports=ROOT/'work/learning-runs/f4-live-inference-v2-20261125'
    models={}
    for method,filename in [('bc','after-bc/selected.pt'),('bc_rl','after-rl/latest.pt')]:
        source=ROOT/'work/learning-runs/input-prep-20261125'/filename
        models[method]=export_diagnostic_snapshot(source,manifest,schema,method,exports,expected_checkpoint_sha256=sha(source))
    sample=read(ROOT/'work/research/f3-measurement-v3-20261125/samples.json')['samples'][0]
    atomic_json(directory/'samples.json',dict(samples=[sample]))
    conditions=[]
    base=manifest['schedule']['development_combat'][0]
    for method in ('bc','bc_rl'):
        c=copy.deepcopy(base);c.update(id='diagnostic/'+method+'/'+base['id'],evaluation_method=method)
        conditions.append(c)
    plan=freeze(manifest,models,directory/'samples.json',diagnostic=True,diagnostic_conditions=conditions)
    with FinalExecution(directory) as run:
        run.create(plan,setup_seconds=time.monotonic()-START)
        run.step(FaultOnce(),allow_diagnostic=True)
        first=next(iter(run.state['completed'].values()))['result']
        require(first['normal_completion'] and len(first['attempts'])==2,'Retry diagnostic failed')
        # Pause after the live game and again at a latency receipt boundary.
        transport=FinalTransport();run.step(transport,allow_diagnostic=True)
        def stop():raise RuntimeError('diagnostic_receipt_boundary')
        try:run.step(transport,allow_diagnostic=True,after_receipt=stop)
        except RuntimeError as e:require(str(e)=='diagnostic_receipt_boundary','Unexpected error')
    subprocess.run([sys.executable,str(Path(__file__).resolve()),'--resume',str(directory),
                    '--start-wall',str(time.time())],cwd=ROOT,check=True,timeout=180)
    with FinalExecution(directory) as run:
        run.resume();report=run.report()
        result=dict(date='2026-11-25',status='passed_two_live_development_games_retry_latency_report_resume',
            command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_final_live.py',
            run_directory=str(directory),plan_sha256=plan['sha256'],completed=len(run.state['completed']),
            manifest_sha256=manifest['manifest_sha256'],report=report,
            combat=[r['result'] for r in run.state['completed'].values() if 'condition_id' in r['result']],
            fault='Synthetic transient connection before client launch; actual normal games=2',
            models=models,source_sha256={p:sha(ROOT/p) for p in ['instinct/final_transport.py','instinct/final_execution.py',
                'instinct/learning_run.py','scripts/check_final_live.py']})
        atomic_json(ROOT/'docs/validation/2026-11-25-f4-live-check.json',result)
        print(json.dumps(dict(status=result['status'],completed=result['completed'],budget=report['budget'])))


if __name__=='__main__':main()
