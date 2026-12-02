"""Formal preparation and explicit final execution. prepare/validate never run jobs."""
from __future__ import annotations

import time
START = time.monotonic()
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DEFAULT = ROOT / 'work/research-runs/final-main-v7-20261127'
SNAPSHOTS = ROOT / 'work/learning-runs/final-inference-v7-20261127'
SOURCES = {
    'bc': ('bc-main-v7-20261126/bc-selected-pressure-repair-20261126.pt',
           'fb3fbe1ba6408222d62db7c5f4175b9324a2a9ce4ded27987390242ffaa314b9'),
    'bc_rl': ('rl-main-v7-20261126/rl-selected-pressure-repair-20261126.pt',
              '2ebf813927ed8567242a2c9aae9bd8646f67a01264067e85114ba59b14424cc1'),
}


def now(): return datetime.now(timezone.utc).isoformat()
def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''): h.update(b)
    return h.hexdigest()


def atomic(p, value):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        tmp.replace(p)
    finally: tmp.unlink(missing_ok=True)


def require(ok, message):
    if not ok: raise ValueError(message)


def operator(output, state, **values):
    atomic(output/'operator-state.json', dict(run_key=output.name, status=state,
           pid=os.getpid(), updated_at=now(), **values))


def pending_stop(output):
    p = output/'stop-request.json'
    if not p.exists(): return None
    value = read(p)
    require(value['run_key'] == output.name, 'Stop request belongs to another run')
    return value if value['status'] == 'pending' else None


def request_stop(output):
    state = read(output/'operator-state.json')
    p = output/'stop-request.json'
    if p.exists() and read(p)['status'] in ('pending', 'acknowledged'): return read(p)
    require(state['status'] in ('running', 'preparing'), 'No active execution; inspect status')
    value = dict(run_key=output.name, request_id=uuid.uuid4().hex, status='pending', requested_at=now())
    atomic(p, value)
    return value


def acknowledge(output, *, state_hash, stage):
    request = pending_stop(output)
    require(request is not None, 'Missing pending stop request')
    receipt = dict(run_key=output.name, request_id=request['request_id'], stage=stage,
                   saved_state_sha256=state_hash, saved_at=now())
    atomic(output/'pause-receipt.json', receipt)
    request.update(status='acknowledged', acknowledged_at=now())
    atomic(output/'stop-request.json', request)
    operator(output, 'paused_by_user', stage=stage, receipt=receipt)


def resume_request(output, acknowledge_stop, saved_file):
    if not (output/'stop-request.json').exists():
        require(not acknowledge_stop, 'No safe stop to acknowledge')
        return
    request = read(output/'stop-request.json')
    if request['status'] == 'resumed':
        require(not acknowledge_stop, 'Stop already acknowledged; omit --resume-stopped')
        return
    require(acknowledge_stop, 'Retained stop request; explicit --resume-stopped required')
    receipt = read(output/'pause-receipt.json')
    require(request['status'] == 'acknowledged' and receipt['request_id'] == request['request_id'] and
            receipt['run_key'] == output.name and receipt['saved_state_sha256'] == sha(saved_file),
            'Pause receipt/state differs; review required')
    request.update(status='resumed', resumed_at=now()); atomic(output/'stop-request.json', request)


def status(output):
    state = read(output/'state.json') if (output/'state.json').exists() else None
    prep = read(output/'preparation.json') if (output/'preparation.json').exists() else None
    plan = read(output/'plan.json') if (output/'plan.json').exists() else None
    return dict(operator=read(output/'operator-state.json') if (output/'operator-state.json').exists() else None,
        writer_lock_exists=(output/'writer.lock').exists(),
        request=read(output/'stop-request.json') if (output/'stop-request.json').exists() else None,
        preparation_stage=prep.get('stage') if prep else None,
        completed_jobs=len(state['completed']) if state else 0,
        total_jobs=len(plan['jobs']) if plan else None, pending=state.get('pending') if state else None,
        failures=state.get('failures') if state else None,
        saved_consumed_seconds=state['consumed_seconds'] if state else (prep['consumed_seconds'] if prep else 0),
        process_liveness='not_checked; inspect actual process exit code separately')


def validate_entry(plan):
    require(plan['scope'] == 'final', 'Diagnostic plan forbidden')
    require(plan['entrypoint']['sha256'] == sha(__file__), 'Frozen entrypoint changed')
    require(len(plan['conditions']) == 108 and len(plan['samples']) <= 24, 'Final schedule/sample count differs')


def sample_key(item):
    from instinct.learning_data import digest
    return digest(dict(condition=item['condition_id'],player=item['player'],decision=item['decision_id'],
                       observation=item['observation_sha256']))


def pin_sample_evidence(plan):
    """Also verify immutable replay evidence during every controller validation."""
    directories={}
    for item in plan['samples']:
        directory=(ROOT/item['episode']).resolve()
        require(directory.is_relative_to(ROOT),'Replay source outside workspace')
        for name,expected in item['source_sha256'].items():
            require(sha(directory/name)==expected,'Replay source changed before pinning')
        directories[str(directory)]=directory
    for directory in directories.values():
        paths=[p for p in directory.rglob('*') if p.is_file()]
        paths += [p for p in (directory.parent/'research-manifest.json',directory.parent/'summary.json') if p.exists()]
        for path in paths:
            require(path.resolve().is_relative_to(ROOT),'Replay evidence outside workspace')
            plan['source_sha256'][path.relative_to(ROOT).as_posix()]=sha(path)
    plan['source_sha256'][Path(__file__).resolve().relative_to(ROOT).as_posix()]=sha(__file__)


def drive(run, transport, output, *, max_jobs=None):
    """Only this function may execute jobs; tests inject a fake transport/controller."""
    count = 0
    while True:
        if pending_stop(output): return 'paused_by_user'
        if run.state['failures']: return 'halted_for_review'
        if run.state['pending'] is not None: raise ValueError('Unresolved intent; do not rerun')
        if len(run.state['completed']) == len(run.plan['jobs']): return 'complete'
        if not run.budget.allow_new(): return 'budget_exhausted'
        if max_jobs is not None and count >= max_jobs: return 'segment_complete'
        if not run.step(transport): return 'budget_exhausted'
        count += 1


def execute(output, *, resume=False, resume_stopped=False, max_jobs=None, validate_only=False,
            controller_factory=None, transport_factory=None):
    from instinct.final_execution import FinalExecution
    from instinct.final_transport import FinalTransport
    controller_factory = controller_factory or FinalExecution
    if transport_factory is None:
        plan_preview = read(output/'plan.json')
        if 'team_delivery' in plan_preview:
            from scripts.final_team_delivery import CorrectedTeamTransport
            transport_factory = CorrectedTeamTransport
        else:
            transport_factory = FinalTransport
    before = read(output/'operator-state.json')
    require(before['status'] not in ('running', 'failed', 'preparing'), 'Unclean execution; review before recovery')
    if not validate_only:
        require(resume or before['status'] == 'prepared_not_executed', 'Existing execution requires resume')
    validate_entry(read(output/'plan.json'))
    with controller_factory(output) as run:
        # Explicit pause acknowledgement occurs before resume may refresh the journal.
        if not validate_only: resume_request(output, resume_stopped, output/'state.json')
        elif pending_stop(output) or before['status'] == 'paused_by_user':
            raise ValueError('Paused run: inspect status or explicitly resume; validation must not invalidate receipt')
        try:
            operator(output, 'running', mode='validate' if validate_only else 'execute', command=sys.argv)
            run.resume(setup_seconds=time.monotonic()-START)
            validate_entry(run.plan)
            require(run.state['pending'] is None and not run.state['failures'], 'Unresolved work requires review')
            transport = transport_factory()
            transport.validate_plan(run.plan)  # Strict load only; no policy forward/job.
            result = 'validated' if validate_only else drive(run, transport, output, max_jobs=max_jobs)
            run.save()
            if result == 'paused_by_user':
                # FinalExecution.__exit__ saves once more. Seal receipt after that save below.
                pass
            else: operator(output, before['status'] if validate_only else result, jobs_executed=0 if validate_only else None)
        except BaseException as error:
            operator(output, 'failed', error=repr(error)); raise
    if result == 'paused_by_user': acknowledge(output, state_hash=sha(output/'state.json'), stage='evaluation_job_boundary')
    return dict(status=result, **status(output))


def prepare(output, *, snapshots=SNAPSHOTS, resume=False, resume_stopped=False):
    from instinct.final_execution import FinalExecution, freeze, seal, verify
    from instinct.research import build_manifest
    from instinct.model_input import InputSchema
    from instinct.evaluation_inference import export_selected_snapshot, load_evaluation_snapshot
    from instinct.observation_replay import latency_sample_catalog, ObservationReplay, canonical_model_input, digest
    from instinct.observation_input import ObservationInput
    import torch
    torch.set_num_threads(2)
    prep_file = output/'preparation.json'
    with FinalExecution(output) as run:
        require(not (output/'state.json').exists(), 'Prepared run already has a journal; use validate/run/resume')
        if resume:
            prep = read(prep_file); verify(prep)
            require(prep['entry_sha256'] == sha(__file__), 'Preparation code changed')
            require(read(output/'operator-state.json')['status'] == 'paused_by_user', 'Only an audited preparation pause can resume')
            resume_request(output, resume_stopped, prep_file)
            consumed = prep['consumed_seconds']
            prep = {k:v for k,v in prep.items() if k != 'sha256'}
            manifest = read(output/'manifest.json')
        else:
            require(not prep_file.exists(), 'Existing preparation requires inspection/resume')
            require(not resume_stopped, 'No preparation stop exists')
            consumed = 0
            prep = dict(version='final-preparation-1', entry_sha256=sha(__file__), models={}, samples=[],
                        stage='initializing', consumed_seconds=0, created_at=now())
            # Count import/manifest work, not only replay/export, in the final allowance.
            manifest = build_manifest(); atomic(output/'manifest.json', manifest)
        def elapsed(): return consumed+time.monotonic()-START
        def save(stage):
            prep.update(stage=stage, consumed_seconds=elapsed()); atomic(prep_file, seal(prep))
            require(elapsed() < 3600, 'Preparation exhausted final allowance; preserve and review')
        def stop(stage):
            save(stage)
            if pending_stop(output):
                acknowledge(output, state_hash=sha(prep_file), stage='preparation_boundary')
                return True
            return False
        operator(output, 'preparing', command=sys.argv)
        try:
            schema = InputSchema()
            for name,h in manifest['source_sha256'].items():
                if name.startswith('instinct/'): require(sha(ROOT/name)==h, 'Preparation source drift')
            for method,(relative,expected) in SOURCES.items():
                source = ROOT/'work/learning-runs'/relative
                require(sha(source)==expected, 'Selected checkpoint changed')
                if method not in prep['models']:
                    prep['models'][method] = export_selected_snapshot(source,manifest,schema,method,snapshots,
                                                                     expected_checkpoint_sha256=expected)
                d = prep['models'][method]
                load_evaluation_snapshot(d['path'],manifest,schema,expected_sha256=d['sha256'],method=method)
                if stop('model_'+method): return dict(status='paused_by_user')
            if not (output/'catalog.json').exists():
                dev = read(ROOT/'work/learning-runs/bc-formal-20261125/development/manifest.json')
                episodes = [(s['directory'],s['condition_id']) for s in dev['metadata']['sources'] if s['condition_id'].endswith('/r1')]
                require(len(episodes)==6,'Expected six fixed development source games')
                atomic(output/'catalog.json',latency_sample_catalog(manifest,episodes,schema=schema))
            catalog = read(output/'catalog.json')
            if 'catalog_sha256' in prep: require(sha(output/'catalog.json')==prep['catalog_sha256'],'Catalog changed')
            else: prep['catalog_sha256']=sha(output/'catalog.json')
            if stop('catalog'): return dict(status='paused_by_user')
            adapter = ObservationInput(schema)
            for item in catalog['samples']:
                sid = sample_key(item)
                if any(x['state_id']==sid for x in prep['samples']): continue
                state = ObservationReplay(item['directory'],item['player']).replay(item['decision_id'])
                sample = adapter(state.visible)
                require(len(sample.commands)>=2,'Ineligible single-candidate sample')
                require({str(c) for c in state.battle.valid_orders}==set(sample.commands),'Teacher/model candidate set differs')
                model_input = canonical_model_input(schema,sample)
                require(digest(model_input)==digest(canonical_model_input(schema,adapter(state.visible))),
                        'Non-repeatable canonical input')
                prep['samples'].append(dict(state_id=sid,episode=str(Path(item['directory']).resolve().relative_to(ROOT)),
                    condition_id=item['condition_id'],player=item['player'],role=item['role'],decision_id=item['decision_id'],
                    selected_index=item['selected_index'],eligible_decisions=item['eligible_decisions'],
                    observation_sha256=item['observation_sha256'],source_sha256=item['source_sha256'],
                    public_observation_sha256=digest(state.visible),canonical_input_sha256=digest(model_input),
                    model_commands=list(sample.commands),candidates=len(sample.commands),records=len(sample.records),
                    teacher_action=state.action,rng_before=digest(state.rng_before),rng_after=digest(state.rng_after),
                    replay_messages=state.consumed_messages,provenance_differences=state.provenance_differences))
                print(json.dumps(dict(stage='sample',completed=len(prep['samples']),total=len(catalog['samples']))),flush=True)
                if stop('samples'): return dict(status='paused_by_user')
            samples = dict(version='formal-latency-samples-1',scope='final_frozen_not_timing_results',
                           input_fingerprint=schema.fingerprint,samples=prep['samples'],
                           actual_states=len(prep['samples']),covered_roles=catalog['covered_roles'],
                           missing_roles=catalog['missing_roles'])
            atomic(output/'samples.json',seal(samples))
            plan=freeze(manifest,prep['models'],output/'samples.json')
            plan.pop('sha256');pin_sample_evidence(plan)
            plan['entrypoint']=dict(path=str(Path(__file__).resolve()),sha256=sha(__file__))
            plan=seal(plan);validate_entry(plan)
            save('ready_to_create')
            run.create(plan,setup_seconds=elapsed())
            commands = {name:[sys.executable,str(Path(__file__).resolve()),name,'--output',str(output)]
                        for name in ('validate','run','status','request-stop','resume')}
            atomic(output/'handoff.json',dict(version='final-handoff-1',status='prepared_not_executed',
                run_id=run.state['run_id'],run_key=output.name,plan_sha256=plan['sha256'],
                entrypoint=plan['entrypoint'],manifest_sha256=manifest['manifest_sha256'],models=prep['models'],
                sample_file=str(output/'samples.json'),sample_file_sha256=sha(output/'samples.json'),
                actual_states=len(prep['samples']),jobs=len(plan['jobs']),conditions=len(plan['conditions']),
                budget_limit_seconds=3600,setup_seconds_at_receipt=run.budget.elapsed,
                budget_journal=str(output/'state.json'),commands=commands,
                paused_resume_note='append --resume-stopped after a verified safe pause',created_at=now()))
            operator(output,'prepared_not_executed')
        except BaseException as error:
            # Preserve spent preparation time even before the execution journal exists.
            prep.update(consumed_seconds=elapsed(),error=repr(error));atomic(prep_file,seal(prep))
            operator(output,'failed',stage='preparation',error=repr(error));raise
    if pending_stop(output):
        acknowledge(output,state_hash=sha(output/'state.json'),stage='prepared_boundary')
        return dict(status='paused_by_user',**status(output))
    return dict(status='prepared_not_executed',**status(output))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['prepare','validate','run','resume','status','request-stop'])
    p.add_argument('--output',type=Path,default=DEFAULT)
    p.add_argument('--resume-preparation',action='store_true')
    p.add_argument('--resume-stopped',action='store_true')
    p.add_argument('--max-jobs',type=int)
    args=p.parse_args();output=args.output.resolve()
    require(output.is_relative_to((ROOT/'work/research-runs').resolve()),'Output outside research runs')
    require(args.max_jobs is None or args.max_jobs>0,'Invalid max jobs')
    require(not args.resume_preparation or args.command=='prepare','Preparation resume flag on wrong command')
    require(not args.resume_stopped or args.command=='resume' or
            (args.command=='prepare' and args.resume_preparation),'Stop acknowledgement on wrong command')
    require(args.max_jobs is None or args.command in ('run','resume'),'max-jobs applies only to execution')
    if args.command=='status': result=status(output)
    elif args.command=='request-stop': result=request_stop(output)
    elif args.command=='prepare':result=prepare(output,resume=args.resume_preparation,resume_stopped=args.resume_stopped)
    else:result=execute(output,resume=args.command=='resume',resume_stopped=args.resume_stopped,
                        max_jobs=args.max_jobs,validate_only=args.command=='validate')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
