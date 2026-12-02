"""Supervised evaluation transport using the existing shared request lifecycle."""
import copy
import subprocess
import sys
import time
from pathlib import Path

import torch

from instinct.research import ROOT,require,sha
from instinct.research_run import settings_for,supervise,atomic_json,_check_episode,can_retry
from instinct.server import SERVER,running_server
from instinct.final_execution import read
from instinct.evaluation_inference import load_evaluation_snapshot,EvaluationPolicy
from instinct.evaluation_measurement import measure_decision
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.observation_replay import ObservationReplay,digest,canonical_model_input,read_rows
from instinct.learning import weights_hash


class FinalTransport:
    def __init__(self):self.run=None;self.policies={};self.models={}
    def bind(self,run):self.run=run

    def launch(self,episode,deadline):
        with (episode/'worker.log').open('w',encoding='utf-8') as log:
            child=subprocess.Popen([sys.executable,'-m','instinct.research_run','--worker',
                str(episode/'config.resolved.json'),str(episode)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:return supervise(child,deadline,self.run.budget,completion_path=episode/'normal-result.json')
            finally:
                if child.poll() is None:child.terminate();child.wait(timeout=5)

    def validate_plan(self,plan):
        if getattr(self,'validated_plan',None)==plan['sha256']:return
        torch.set_num_threads(2)
        schema=InputSchema()
        for method,d in plan['models'].items():
            model,metadata=load_evaluation_snapshot(d['path'],plan['manifest'],schema,
                expected_sha256=d['sha256'],method=method,allow_diagnostic=plan['scope']=='diagnostic')
            require(metadata['scope']==plan['scope'] or metadata['scope']=='selected','Snapshot scope mismatch')
            self.models[method]=model
            self.policies[method]=EvaluationPolicy(method,model=model,schema=schema)
        self.policies['original']=EvaluationPolicy('original')
        self.validated_plan=plan['sha256']

    def __call__(self,job,deadline_wall,plan):
        require(self.run is not None,'Controller binding required')
        if not self.policies:self.validate_plan(plan)
        if job['kind']=='combat':return self.combat(job,deadline_wall,plan)
        if job['kind']=='report':
            result=self.run.report();atomic_json(self.run.directory/'evaluation-report.json',result)
            return dict(report_file='evaluation-report.json',sha256=sha(self.run.directory/'evaluation-report.json'))
        item=job['sample'];state=ObservationReplay(ROOT/item['episode'],item['player']).replay(item['decision_id'])
        schema=InputSchema();sample=ObservationInput(schema)(state.visible)
        require(digest(state.visible)==item['public_observation_sha256'] and
                digest(canonical_model_input(schema,sample))==item['canonical_input_sha256'],'Latency sample drift')
        state.model_commands=list(sample.commands)
        method=job['method'];model=self.models.get(method);before=weights_hash(model) if model else None
        row=measure_decision(self.policies[method],lambda:copy.deepcopy(state),state_id=item['state_id'],
                             kind=job['call_kind'],repeat=job['repeat'])
        require(before==(weights_hash(model) if model else None),'Latency model changed')
        return row

    def combat(self,job,deadline_wall,plan):
        run=self.run;c=job['condition'];manifest=plan['manifest'];method=c['evaluation_method']
        attempts=[];root=run.directory/('battle-'+digest(job['id']));root.mkdir(exist_ok=True)
        atomic_json(root/'manifest.json',manifest)
        for attempt in (1,2):
            if not run.budget.allow_new():break
            episode=root/f'attempt-{attempt}';require(not episode.exists(),'Existing attempt requires evidence recovery, no replay')
            episode.mkdir();(episode/'teams').mkdir();(episode/'engine').mkdir()
            for side in ('p1','p2'):
                team=next(t for t in manifest['teams'] if t['id']==c[side]['team']);path=ROOT/team['team_file']
                require(sha(path)==team['sha256'],'Team changed');(episode/'teams'/f'{side}.txt').write_bytes(path.read_bytes())
            atomic_json(episode/'engine/plan.json',dict(server_dir=str(SERVER.resolve()),
                output_dir=str((episode/'engine').resolve()),lifecycle=True,
                players=[f'Inst{episode.name[-8:]}{s}' for s in ('p1','p2')],seeds=[c['seeds']['engine']]))
            remaining=max(0,deadline_wall-time.time()) if attempt==1 else 600
            deadline=time.monotonic()+remaining
            with running_server(episode/'server.log',seed_plan=episode/'engine/plan.json'):
                settings=settings_for(manifest,c,deadline,plan['models'][method]['path'] if method!='original' else None)
                settings.update(research_run_id=run.state['run_id'],completion_path=str(episode/'normal-result.json'))
                if method!='original':settings.update(evaluation_snapshot=plan['models'][method],
                    evaluation_scope=plan['scope'],evaluation_manifest=str(root/'manifest.json'))
                atomic_json(episode/'config.resolved.json',settings)
                stop=self.launch(episode,deadline)
            worker=read(episode/'worker-result.json') if (episode/'worker-result.json').exists() else {}
            reason=stop if stop in ('battle_timeout','cleanup_timeout') else worker.get('reason')
            audit=_check_episode(episode,c,reason);atomic_json(episode/'audit.json',audit)
            attempts.append(dict(attempt=attempt,directory=str(episode),reason=reason,
                normal_completion=audit['normal_completion'],quarantined=audit['quarantined'],
                counts={k:audit[k] for k in ('selections','forced','accepted','rejected')}))
            atomic_json(root/'attempts.json',attempts)
            if audit['normal_completion'] or audit['quarantined'] or not can_retry(reason,attempt,run.budget):break
        require(attempts,'Budget expired before attempt')
        terminals=read_rows(episode/'results.jsonl') if (episode/'results.jsonl').exists() else []
        outcome=next((r['outcome'] for r in terminals
                      if r['kind']=='battle_finished' and r['player']=='p1'),None)
        return dict(condition_id=c['id'],seeds=c['seeds'],normal_completion=audit['normal_completion'],
            quarantined=audit['quarantined'],outcome=outcome if audit['normal_completion'] else None,
            reason=None if audit['normal_completion'] else reason or 'audit_failure',attempts=attempts,
            review_required=reason=='cleanup_timeout')
