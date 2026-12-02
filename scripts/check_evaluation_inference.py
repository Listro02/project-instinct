"""F2: existing diagnostic weights/public validation states; no training or battles."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import sys
import time
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import torch
from instinct.candidate_model import CandidateTransformer,ModelSelector
from instinct.evaluation_inference import (EvaluationPolicy,FIELDS,export_diagnostic_snapshot,
    load_evaluation_snapshot)
from instinct.learning import weights_hash,LearningSession
from instinct.learning_resources import memory_snapshot
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.observation_replay import ObservationReplay,digest
from instinct.research import ROOT,build_manifest,sha,require


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def frozen_load(descriptor,manifest,schema):
    return load_evaluation_snapshot(descriptor['path'],manifest,schema,
        expected_sha256=descriptor['sha256'],method=descriptor['method'],allow_diagnostic=True)


def summarize(policy,command):
    last=policy.last;out=last['output']
    return dict(command=command,candidate_index=last['candidate_index'],
        commands=last['sample'].commands,records=len(last['sample'].records),
        logits=out['logits'].tolist(),probabilities=out['probabilities'].tolist(),value=out['value'].tolist(),
        candidate_mask=out['candidate_mask'].tolist(),record_mask=out['record_mask'].tolist())


def worker(request_path):
    request=json.loads(request_path.read_text(encoding='utf-8'))
    torch.set_num_threads(2)
    schema=InputSchema();descriptor=request['descriptor'];reads=[]
    original_load=torch.load
    def only_snapshot(path,*args,**kwargs):
        require(Path(path).resolve()==Path(descriptor['path']).resolve(),'Worker attempted non-snapshot load')
        reads.append(str(path));return original_load(path,*args,**kwargs)
    rng=torch.get_rng_state().clone();outside=random.getstate();started=time.perf_counter()
    with (patch('torch.load',side_effect=only_snapshot),
          patch('torch.optim.AdamW',side_effect=AssertionError('Worker optimizer forbidden')),
          patch.object(LearningSession,'load',side_effect=AssertionError('Worker training loader forbidden'))):
        model,metadata=frozen_load(descriptor,request['manifest'],schema)
        policy=EvaluationPolicy(descriptor['method'],model=model,schema=schema)
        before=weights_hash(model);rows=[]
        for observation in request['observations']:
            original=digest(observation)
            a=policy.choose(observation);row=summarize(policy,a)
            b=policy.choose(observation)
            require(row==summarize(policy,b),'Worker repeat differs')
            require(digest(observation)==original,'Worker input mutated')
            require(all(not p.requires_grad and p.grad is None for p in model.parameters()),'Worker gradient present')
            require(all(not t.requires_grad for t in policy.last['output'].values()),'Worker built autograd output')
            rows.append(row)
        require(before==weights_hash(model),'Worker weights changed')
    require(torch.equal(rng,torch.get_rng_state()) and outside==random.getstate(),'Worker global RNG changed')
    require(len(reads)==1,'Worker loaded more than one archive')
    write(Path(request['output']),dict(rows=rows,weights_unchanged=True,rng_unchanged=True,
        optimizer_constructed=False,training_checkpoint_loaded=False,archive_loads=reads,
        metadata=metadata,diagnostic_elapsed_seconds=time.perf_counter()-started,
        memory=memory_snapshot(request['manifest']['method']['limits'])))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'work/learning-runs/f2-inference-20261125')
    args=parser.parse_args()
    if args.worker:return worker(args.worker)
    started=time.perf_counter();torch.set_num_threads(2)
    output=args.output.resolve()
    require(output.is_relative_to((ROOT/'work/learning-runs').resolve()),'Diagnostic output outside artifact root')
    output.mkdir(exist_ok=False)
    manifest=build_manifest();schema=InputSchema()
    write(output/'manifest.json',manifest)
    sources=dict(bc=ROOT/'work/learning-runs/input-prep-20261125/after-bc/selected.pt',
                 bc_rl=ROOT/'work/learning-runs/input-prep-20261125/after-rl/latest.pt')
    evidence={str(p.relative_to(ROOT)):sha(p) for p in sources.values()}
    episode=ROOT/'work/learning-runs/p5-20261125/teacher/20261125-123613-7741c790/episode-0001-attempt-1'
    episode_evidence={str(p.relative_to(ROOT)):sha(p) for p in episode.rglob('*') if p.is_file()}
    cases=[('initial_normal','p1','p1-000001'),('forced_switch','p1','p1-000018'),
           ('opposite_perspective_middle','p2','p2-000022')]
    states=[ObservationReplay(episode,side).replay(decision) for _,side,decision in cases]
    original=EvaluationPolicy('original');teacher_results=[]
    outside=random.getstate();rng=torch.get_rng_state().clone()
    for (label,side,decision),state in zip(cases,states):
        before=digest(state.visible)
        a=original(state);b=original(state)
        require(a==b==state.action and original.last['next_rng']==state.rng_after,'Original teacher replay differs')
        require(before==digest(state.visible),'Original visible input changed')
        teacher_results.append(dict(case=label,player=side,decision_id=decision,command=a,
                                    candidates=len(state.visible['legal_actions']),repeat_exact=True))
    results={}
    for method,source in sources.items():
        t=time.perf_counter()
        descriptor=export_diagnostic_snapshot(source,manifest,schema,method,output,
            expected_checkpoint_sha256=evidence[str(source.relative_to(ROOT))])
        export_seconds=time.perf_counter()-t
        # Independent pre-export reference: exact existing model state, no selection helper.
        saved=torch.load(source,map_location='cpu',weights_only=False)
        if method=='bc':
            require(all(torch.equal(v,saved['model'][k]) for k,v in saved['best_actor'].items()),
                    'Diagnostic BC current state is not its recorded selected actor')
        with torch.random.fork_rng(devices=[]):reference=CandidateTransformer(schema)
        reference.load_state_dict(saved['model']);reference.eval()
        before=weights_hash(reference)
        reference_selector=ModelSelector(reference,ObservationInput(schema),stochastic=False)
        model,metadata=frozen_load(descriptor,manifest,schema)
        require(before==weights_hash(model),'Snapshot differs from independent source weights')
        policy=EvaluationPolicy(method,model=model,schema=schema);rows=[]
        for (label,side,decision),state in zip(cases,states):
            input_before=digest(state.visible)
            expected_command=reference_selector(state.visible)
            expected=reference_selector.last['output']
            command=policy(state)
            for key,value in expected.items():
                require(torch.equal(value,policy.last['output'][key]),'Before/after output differs: '+key)
            require(command==expected_command,'Before/after selection differs')
            row=summarize(policy,command)
            require(row==summarize(policy,policy(state)),'Repeat inference differs')
            require(input_before==digest(state.visible),'Model input changed')
            require(all(not p.requires_grad and p.grad is None for p in model.parameters()),'Unfrozen parameters')
            require(all(not t.requires_grad for t in policy.last['output'].values()),'Autograd output built')
            rows.append(row)
        require(before==weights_hash(reference)==weights_hash(model),'Reference/snapshot weights changed')
        rejected=False
        try:load_evaluation_snapshot(descriptor['path'],manifest,schema,
            expected_sha256=descriptor['sha256'],method=method)
        except ValueError as error:
            require('Diagnostic snapshots' in str(error),'Unexpected diagnostic rejection');rejected=True
        require(rejected,'Final loader accepted diagnostic artifact')
        raw=torch.load(descriptor['path'],map_location='cpu',weights_only=False)
        require(set(raw)==FIELDS,'Training data/state leaked into inference archive')
        request=output/(method+'-worker-input.json');response=output/(method+'-worker-output.json')
        write(request,dict(descriptor=descriptor,manifest=manifest,
                           observations=[s.visible for s in states],output=str(response)))
        child_started=time.perf_counter()
        child=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--worker',str(request)],
                              cwd=ROOT,capture_output=True,text=True,timeout=90)
        require(child.returncode==0,'Fresh-process inference failed: '+child.stderr)
        worker_result=json.loads(response.read_text(encoding='utf-8'))
        require(worker_result['rows']==rows,'Fresh-process scores/actions differ')
        results[method]=dict(descriptor=descriptor,selection=metadata['provenance']['selection'],
            cases=[dict(case=c[0],player=c[1],decision_id=c[2],**r) for c,r in zip(cases,rows)],
            original_bytes=source.stat().st_size,snapshot_bytes=Path(descriptor['path']).stat().st_size,
            diagnostic_export_seconds=export_seconds,fresh_process_total_seconds=time.perf_counter()-child_started,
            fresh_process=worker_result,production_loader_rejects_diagnostic=True,
            exact_outputs=True,exact_commands=True,weights_unchanged=True,gradients_absent=True)
    require(torch.equal(rng,torch.get_rng_state()) and outside==random.getstate(),'Parent global RNG changed')
    require(evidence=={str(p.relative_to(ROOT)):sha(p) for p in sources.values()},'Source checkpoints changed')
    require(episode_evidence=={str(p.relative_to(ROOT)):sha(p) for p in episode.rglob('*') if p.is_file()},
            'Original validation evidence changed')
    result=dict(date='2026-11-25',status='passed_diagnostic_bc_selected_and_rl_unselected_inference',
        scope='F2 only; no training, battles, final-team evaluation or formal latency measurement',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_evaluation_inference.py --output '+str(output.relative_to(ROOT)),
        input_fingerprint=schema.fingerprint,manifest_sha256=manifest['manifest_sha256'],
        source_checkpoint_sha256=evidence,episode_sha256=episode_evidence,
        diagnostic_script_sha256=sha(Path(__file__)),runtime=manifest['versions'],
        cpu_threads=torch.get_num_threads(),teacher=teacher_results,models=results,
        parent_rng_preserved=True,original_files_unchanged=True,
        diagnostic_wall_seconds=time.perf_counter()-started,memory=memory_snapshot(manifest['method']['limits']),
        remaining=['Actual BC/RL research-selected checkpoints after main training/development selection',
                   'F3 controlled timing/aggregation','F4 frozen final execution and cumulative resume','F5 small integration'])
    write(output/'result.json',result)
    write(ROOT/'docs/validation/2026-11-25-f2-inference-check.json',result)
    print(json.dumps(dict(status=result['status'],output=str(output),seconds=result['diagnostic_wall_seconds'],
                         snapshot_bytes={m:r['snapshot_bytes'] for m,r in results.items()}),ensure_ascii=False))


if __name__=='__main__':main()
