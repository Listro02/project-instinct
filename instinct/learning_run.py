"""Explicit P4 data/BC/RL commands. No experiments start on import."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import sys
import time

import torch

from instinct.candidate_model import ModelSelector
from instinct.learning import LearningSession, weights_hash
from instinct.learning_data import export_bc, export_bc_shards, json_lines, read_episode, rl_rows
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.research import DEFAULT, ROOT, build_manifest, require, sha
from instinct.learning_resources import memory_snapshot
from instinct.learning_resources import artifact_bytes
from instinct.checkpoint_storage import load_inference
from instinct.learning_control import TrainingControl


class ExperienceSelector(ModelSelector):
    """Capture pre-outcome raw input and actual behavior log-probability/value."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.version = weights_hash(self.model)
        self.calls = 0

    def __call__(self, observation):
        require(self.model.device.type == 'cpu', 'P5 timing reference is CPU only')
        started = time.perf_counter_ns()
        sample = self.adapter(observation)
        processed = time.perf_counter_ns()
        self.model.eval()
        with torch.no_grad():
            output = self.model([sample])
            forwarded = time.perf_counter_ns()
            if self.stochastic:
                require(self.generator is not None, 'Explicit action RNG required')
                index = torch.multinomial(output['probabilities'][0], 1, generator=self.generator).item()
            else:
                index = output['logits'][0].argmax().item()
        ended = time.perf_counter_ns()
        self.last = dict(sample=sample, output=output, candidate_index=index)
        self.timing = dict(preprocess_ns=processed-started, model_forward_ns=forwarded-processed,
                           selection_ns=ended-forwarded, selected_path_ns=ended-started,
                           record_count=len(sample.records), candidate_count=len(sample.commands),
                           first_call=self.calls == 0, device='cpu')
        self.calls += 1
        return sample.commands[index]

    def evidence(self):
        row = self.last
        return dict(input=self.model.schema.serialize(row['sample']), action=row['candidate_index'],
                    old_logp=float(row['output']['logits'].log_softmax(-1)[0, row['candidate_index']]),
                    old_value=float(row['output']['value'][0]), model_version=self.version, timing=self.timing)


def checkpoint_selector(settings, side):
    if settings.get('evaluation_snapshot'):
        torch.set_num_threads(2)
        from instinct.evaluation_inference import load_evaluation_snapshot
        pin=settings['evaluation_snapshot'];manifest=json.loads(Path(settings['evaluation_manifest']).read_text(encoding='utf-8'))
        schema=InputSchema()
        model,_=load_evaluation_snapshot(pin['path'],manifest,schema,expected_sha256=pin['sha256'],
            method=pin['method'],allow_diagnostic=settings.get('evaluation_scope')=='diagnostic')
        return ExperienceSelector(model,ObservationInput(schema),stochastic=False)
    # Workers use the same CPU/thread setting as checkpointed training.
    checkpoint = Path(settings['model_checkpoint'])
    manifest = build_manifest()
    schema = InputSchema()
    model = load_inference(checkpoint, manifest, schema, expected_sha256=settings['model_checkpoint_sha256'])
    generator = None
    if settings['model_stochastic']:
        seed = settings['policy_seeds'][0][side]
        require(type(seed) is int, 'Explicit per-battle model action seed required')
        generator = torch.Generator(device='cpu').manual_seed(seed)
    return ExperienceSelector(model, ObservationInput(schema), generator=generator,
                              stochastic=settings['model_stochastic'])


def append_log(directory, value):
    value['memory'] = memory_snapshot(json.loads((ROOT/'config/research/method-v7.json').read_text(encoding='utf-8'))['limits'])
    with (directory / 'learning.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False)+'\n')


def advance_bc(session, checkpoint):
    state = session.bc
    if state['order'] and state['cursor'] == len(state['order']):
        before = state['raw_best']
        result = session.finish_bc_epoch()
        if result != 'budget_exhausted' and state['raw_best'] < before:
            session.save(checkpoint.parent / 'bc-selected.pt')
    else:
        result = session.advance_bc()
    session.save(checkpoint)
    append_log(checkpoint.parent, dict(phase='bc', epoch=state['epoch'], step=state['step'], result=result,
                                       active_seconds=session.elapsed))
    return result


def episode_result(directory, condition, session):
    audit, _, _ = read_episode(directory, condition, schema=session.schema)
    require(audit['normal_completion'] and not audit['quarantined'], 'Incomplete episode: preserved, excluded, review required')
    results = json_lines(directory / 'results.jsonl')
    terminal = next(r for r in results if r['kind'] == 'battle_finished' and r['player'] == 'p1')
    return audit, terminal


def execute_event(session, checkpoint, *, runner=None, max_battles=None, max_update_steps=None, stop_requested=None):
    """Resume between completed games/mini-batches; never discard an in-flight intent.

    The runner is injectable for control tests. The default uses the P2 external
    watchdog, original teacher, exact condition seeds and accepted-choice audit.
    """
    from instinct.research_run import execute
    runner = runner or execute
    require(max_update_steps is None or (type(max_update_steps) is int and max_update_steps >= 0), 'Invalid update stop boundary')
    checkpoint = Path(checkpoint)
    require(session.operation is None, 'Unresolved in-flight battle intent; inspect preserved run before retry')
    if stop_requested and stop_requested('before_rl_event'):
        return 'paused_by_user'
    event = session.expected_event()
    if event is None:
        return 'complete'
    if not session.allow_work():
        session.save(checkpoint)
        return 'budget_exhausted'
    evaluating = event['kind'] == 'evaluate'
    if evaluating:
        progress = session.rl.setdefault('development_pending', [])
        conditions = session.manifest['schedule']['development_combat']
        count = len(progress)
    else:
        if session.rl['pending'] is None:
            session.begin_collection()
        pending = session.rl['pending']
        conditions = pending['spec']['battles']
        count = len(pending['episodes'])
    completed_here = 0
    inference = None
    while count < len(conditions):
        if stop_requested and stop_requested('before_rl_battle'):
            return 'paused_by_user'
        if not session.allow_work() or (max_battles is not None and completed_here >= max_battles):
            session.save(checkpoint)
            return 'budget_exhausted' if not session.allow_work() else 'partial_event'
        condition = conditions[count]
        if inference is None:
            inference = session.export_inference(checkpoint.parent/'inference')
        session.operation = dict(kind='battle_intent', condition_id=condition['id'],
                                 model_version=weights_hash(session.model), event=session.rl['event'])
        session.save(checkpoint)
        # If the process fails now, the durable intent blocks an automatic duplicate.
        try:
            output, summary = runner(phase='development_combat' if evaluating else 'rl_train',
                battle_ids=[condition['id']], purpose='research_development_evaluation' if evaluating else 'research_model_collection',
                checkpoint=inference, output_base=checkpoint.parent / 'battles', consumed_seconds=session.elapsed,
                **({'stop_requested': stop_requested} if stop_requested else {}))
        except BaseException:
            session.save(checkpoint)  # Keep active time even when an API caller lacks a CLI finally block.
            raise
        session.operation['output'] = str(output)
        session.save(checkpoint)  # An interrupted external result must retain its evidence path and consumed budget.
        require(summary['status'] == 'completed' and len(summary['episodes']) >= 1, 'Battle collection interrupted; review preserved evidence')
        entry = summary['episodes'][-1]
        require(entry['normal_completion'], 'No normal terminal result')
        directory = output / entry['directory']
        audit, terminal = episode_result(directory, condition, session)
        if evaluating:
            progress.append(dict(condition_id=condition['id'], normal_completion=True, outcome=terminal['outcome'],
                                  seeds=condition['seeds'], model_version=weights_hash(session.model), directory=str(directory)))
        else:
            capture = json_lines(directory / 'model-inputs.jsonl')
            selected = {r['decision_id']: r for r in json_lines(directory / 'decisions.jsonl') if r['player'] == 'p1' and r['kind'] == 'selected'}
            capture = [r for r in capture if r['player'] == 'p1']
            require(len(capture) == len({r['decision_id'] for r in capture}) == len(selected), 'Missing/duplicate model capture')
            for row in capture:
                sample = session.schema.deserialize(row['input'])
                require(sample.commands[row['action']] == selected[row['decision_id']]['action'], 'Captured action/command mismatch')
            experience = rl_rows(audit, capture, condition, session.rl['pending']['model_version'])
            for row in experience:
                row['source_directory'] = str(directory.resolve())
            session.attach_experience(condition['id'], experience, normal_completion=True)
        session.operation = None
        count += 1
        completed_here += 1
        session.save(checkpoint)
    if evaluating:
        result = session.record_development(progress)
        session.rl['development_pending'] = []
        session.save(checkpoint)
        if session.rl['best_cycle'] == result['cycle']:
            session.save(checkpoint.parent / 'rl-selected.pt')
        append_log(checkpoint.parent, dict(phase='development', cycle=result['cycle'], score=result['mean_return']))
        return 'event_complete'
    pending = session.rl['pending']
    if pending['stage'] == 'verify':
        if stop_requested and stop_requested('before_old_policy_verification'):
            return 'paused_by_user'
        if not session.allow_work():
            session.save(checkpoint)
            return 'budget_exhausted'
        session.verify_old_policy()
        session.save(checkpoint)
    steps_here = 0
    while session.rl['pending'] is not None:
        if stop_requested and stop_requested('before_ppo_minibatch'):
            return 'paused_by_user'
        if max_update_steps is not None and steps_here >= max_update_steps:
            session.save(checkpoint)
            return 'partial_update'
        result = session.advance_rl()
        session.save(checkpoint)
        append_log(checkpoint.parent, dict(phase='ppo', result=result, active_seconds=session.elapsed))
        if result == 'budget_exhausted':
            return result
        steps_here += 1
    # Retain cycle endpoints for the scheduled development comparison, not every mini-batch.
    if session.expected_event() and session.expected_event()['kind'] == 'evaluate':
        session.save(checkpoint.parent / f"rl-cycle-{event['cycle']:02d}.pt")
    return 'event_complete'


def run_training(session, checkpoint, *, steps=None, events=None, control=None):
    """Drive an existing session; injectable fake sessions need no model updates."""
    result = None
    if session.phase == 'bc':
        initial = session.bc['step']
        while not session.bc['stopped'] and session.allow_work():
            validation_due = bool(session.bc['order']) and session.bc['cursor'] == len(session.bc['order'])
            # Finish an already-due validation/selection before acknowledging pause.
            if not validation_due:
                if control and control.should_stop('before_bc_minibatch'):
                    control.pause(session, checkpoint)
                    return 'paused_by_user'
                if steps is not None and session.bc['step']-initial >= steps:
                    break
            result = advance_bc(session, checkpoint)
            if result == 'budget_exhausted':
                break
    else:
        for _ in range(events):
            result = execute_event(session, checkpoint, stop_requested=control.should_stop if control else None)
            if result in ('paused_by_user', 'complete', 'budget_exhausted'):
                break
    # Also honor requests received during final validation/update/save of a segment.
    if control and control.should_stop('after_completed_work'):
        control.pause(session, checkpoint)
        return 'paused_by_user'
    session.save(checkpoint)
    if control:
        if control.finish(session, checkpoint, status='budget_exhausted' if result == 'budget_exhausted' else 'segment_complete'):
            return 'paused_by_user'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    export = sub.add_parser('export-bc')
    export.add_argument('--episode', type=Path, action='append', required=True)
    export.add_argument('--split', choices=['train', 'development'], required=True)
    export.add_argument('--output', type=Path, required=True)
    export_shards = sub.add_parser('export-bc-shards')
    export_shards.add_argument('--episode', type=Path, action='append', required=True)
    export_shards.add_argument('--split', choices=['train','development'], required=True)
    export_shards.add_argument('--output', type=Path, required=True)
    convert = sub.add_parser('convert-bc')
    convert.add_argument('--source', type=Path, required=True)
    convert.add_argument('--output', type=Path, required=True)
    bc = sub.add_parser('bc')
    bc.add_argument('--device', choices=['cpu','xpu'], help='Explicit BC device; resume keeps its saved device')
    bc.add_argument('--train', type=Path)
    bc.add_argument('--development', type=Path)
    bc.add_argument('--resume', type=Path)
    bc.add_argument('--output', type=Path, required=True)
    limit = bc.add_mutually_exclusive_group(required=True)
    limit.add_argument('--steps', type=int)
    limit.add_argument('--run-to-stop', action='store_true')
    rl = sub.add_parser('rl')
    origin = rl.add_mutually_exclusive_group(required=True)
    origin.add_argument('--bc-checkpoint', type=Path)
    origin.add_argument('--resume', type=Path)
    rl.add_argument('--output', type=Path, required=True)
    rl.add_argument('--events', type=int, required=True, help='Explicit count of scheduled evaluation/collection-update events')
    for training in (bc, rl):
        training.add_argument('--run-id', help='Persistent lineage/control identifier; defaults to output directory name')
        training.add_argument('--resume-stopped', action='store_true', help='Explicitly acknowledge a verified safe pause; requires --resume')
    args = parser.parse_args()
    torch.set_num_threads(2)
    manifest = build_manifest()
    artifact_root = ROOT/'work/learning-runs'
    require(args.output.resolve().is_relative_to(artifact_root.resolve()), 'CLI artifacts must stay under work/learning-runs for the shared storage allowance')
    if args.command in ('export-bc-shards','convert-bc'):
        from instinct.bc_storage import convert_json,ShardedBC
        options=dict(artifact_root=artifact_root,limit_bytes=manifest['method']['limits']['new_bc_rl_artifacts_limit_gib']*1024**3,
                     storage_limits=manifest['method']['limits'])
        schema=InputSchema()
        path=(convert_json(args.source,args.output,schema,**options) if args.command=='convert-bc' else
              export_bc_shards(manifest,args.episode,args.split,args.output,schema=schema,**options))
        dataset=ShardedBC(path,schema)
        print(json.dumps(dict(path=str(path),rows=len(dataset['rows']),sha256=dataset['sha256'])))
        return 0
    if args.command == 'export-bc':
        require(not args.output.exists(), 'Do not overwrite a fixed dataset')
        dataset = export_bc(manifest, args.episode, args.split)
        total = artifact_bytes(artifact_root,manifest['method']['limits'])
        payload = json.dumps(dataset, ensure_ascii=False, allow_nan=False)
        require(total+len(payload.encode('utf-8')) <= manifest['method']['limits']['new_bc_rl_artifacts_limit_gib']*1024**3,
                'Dataset exceeds shared artifact allowance')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding='utf-8')
        print(json.dumps(dict(path=str(args.output), rows=len(dataset['rows']), sha256=dataset['sha256'])))
        return 0
    checkpoint = args.output / 'latest.pt'
    require(args.resume or not checkpoint.exists(), 'Existing run requires --resume')
    with TrainingControl(args.output, args.command, args.run_id) as control:
        control.start(resume=bool(args.resume), resume_stopped=args.resume_stopped)
        try:
            return start_training(args, manifest, artifact_root, checkpoint, control)
        except BaseException as error:
            control.fail(error)
            raise


def start_training(args, manifest, artifact_root, checkpoint, control):
    if args.resume:
        require(args.resume.resolve() == checkpoint.resolve(), 'Resume must retain its original artifact/budget directory')
        session = LearningSession.load(args.resume, manifest, device=getattr(args,'device',None))
    elif args.command == 'bc':
        require(args.train and args.development, 'Both fixed datasets are required')
        session = LearningSession(manifest, device=args.device or 'cpu')
        if args.train.is_dir() or args.development.is_dir():
            require(args.train.is_dir() and args.development.is_dir(),'Use matching BC storage formats')
            session.set_bc_shards(args.train,args.development)
        else:
            session.set_bc_data(json.loads(args.train.read_text(encoding='utf-8')), json.loads(args.development.read_text(encoding='utf-8')))
    else:
        session = LearningSession.load(args.bc_checkpoint, manifest)
        session.start_rl(checkpoint_sha256=sha(args.bc_checkpoint))
    session.artifact_root = artifact_root
    require(session.operation is None, 'Unresolved work intent; inspect evidence before resuming')
    session.save(checkpoint)
    try:
        if args.command == 'bc':
            require(session.phase == 'bc' and (args.steps is None or args.steps > 0), 'Invalid BC phase/step limit')
            result = run_training(session, checkpoint, steps=args.steps, control=control)
        else:
            require(session.phase == 'rl' and args.events > 0, 'Invalid RL phase/event limit')
            result = run_training(session, checkpoint, events=args.events, control=control)
    except BaseException:
        session.save(checkpoint)
        raise
    print(json.dumps(dict(checkpoint=str(checkpoint), phase=session.phase, bc_epoch=session.bc['epoch'],
                         rl_event=session.rl['event'], consumed_seconds=session.elapsed,
                         status='paused_by_user' if result == 'paused_by_user' else 'saved'), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
