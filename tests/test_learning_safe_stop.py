"""Control-only tests: JSON fake sessions/battles; no model or optimizer creation."""
import copy
from contextlib import nullcontext
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from instinct.learning_control import TrainingControl, read, request_stop, status, atomic
from instinct.learning_run import run_training, execute_event


class FakeSession:
    def __init__(self, phase='bc', evaluate=False):
        self.phase = phase
        self.operation = None
        self.elapsed = 0
        self.bc = dict(epoch=0, step=0, stopped=False, order=[], cursor=0, raw_best=99)
        self.rl = dict(event=0, pending=None, best_cycle=None)
        self.actor = self.value = 0
        self.trace = []
        self.rng_state = 101
        self.hook = lambda stage: None
        self.fail_save = False
        self.model = object()  # Never used as a real neural network.
        self.evaluate = evaluate
        self.manifest = dict(schedule=dict(development_combat=self.conditions()))
        self.schema = object()

    def conditions(self):
        return [dict(id=f'condition-{i}', seeds=dict(engine=i)) for i in range(3)]

    def allow_work(self):
        return True

    def snapshot(self):
        return copy.deepcopy({k: getattr(self, k) for k in
                              ('phase', 'operation', 'elapsed', 'bc', 'rl', 'actor', 'value', 'trace', 'rng_state', 'evaluate')})

    def save(self, path):
        self.hook('save')
        if self.fail_save:
            raise OSError('fake storage failure')
        atomic(Path(path), self.snapshot())

    @classmethod
    def load(cls, path):
        result = cls()
        for key, value in read(path).items():
            setattr(result, key, value)
        return result

    def advance_bc(self):
        self.operation = dict(kind='bc_update_intent')
        if not self.bc['order']:
            self.bc.update(order=[2, 0, 1], cursor=0)
        i = self.bc['order'][self.bc['cursor']]
        self.trace.append(['bc', i])
        self.bc['cursor'] += 1
        self.bc['step'] += 1
        self.actor += 1
        self.rng_state += 7
        self.hook('bc_update')
        self.operation = None
        self.elapsed += 1
        return 'updated'

    def finish_bc_epoch(self):
        self.hook('validation')
        self.trace.append(['validation', self.bc['epoch']])
        self.bc['epoch'] += 1
        self.bc.update(cursor=0, order=[], raw_best=99-self.bc['epoch'])
        self.bc['stopped'] = self.bc['epoch'] == 2
        self.elapsed += 1
        return 'validated'

    def expected_event(self):
        return dict(kind='evaluate' if self.evaluate else 'collect_update', cycle=1) if self.rl['event'] == 0 else None

    def begin_collection(self):
        self.rl['pending'] = dict(spec=dict(battles=self.conditions()), episodes=[], stage='collect',
                                  model_version='fixed-version', old_logp=[-0.5], old_value=[0.2],
                                  targets_sha256='fixed-targets', steps=0, order=[1, 0], cursor=0)

    def export_inference(self, directory):
        return Path(directory) / 'fake-snapshot'

    def attach_experience(self, cid, experience, normal_completion):
        self.trace.append(['battle', cid])
        self.rl['pending']['episodes'].append(cid)
        if len(self.rl['pending']['episodes']) == 3:
            self.rl['pending']['stage'] = 'verify'
        self.elapsed += 1

    def verify_old_policy(self):
        self.hook('verify')
        self.trace.append(['verify'])
        self.rl['pending']['stage'] = 'update'

    def advance_rl(self):
        self.operation = dict(kind='ppo_update_intent')
        self.actor += 1
        self.hook('between_optimizers')
        self.value += 1
        self.rl['pending']['steps'] += 1
        self.rl['pending']['cursor'] += 1
        self.trace.append(['ppo', self.rl['pending']['steps']])
        self.rng_state += 7
        self.elapsed += 1
        if self.rl['pending']['steps'] == 2:
            self.rl.update(pending=None, event=1)
        self.operation = None
        return 'updated'

    def record_development(self, progress):
        self.trace.extend(['development', x['condition_id']] for x in progress)
        self.rl['event'] += 1
        return dict(cycle=0, mean_return=0)


class SafeLearningChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name) / 'lineage'
        self.checkpoint = self.output / 'latest.pt'
        for name, replacement in (
            ('append_log', lambda *a, **k: None),
            ('weights_hash', lambda *a: 'fixed-version'),
            ('episode_result', lambda *a: ({}, dict(outcome='win'))),
            ('json_lines', lambda *a: []),
            ('rl_rows', lambda *a: [dict(input='fake-input')]),
        ):
            p = patch('instinct.learning_run.'+name, replacement)
            p.start()
            self.addCleanup(p.stop)

    def control(self, session, **kwargs):
        control = TrainingControl(self.output, session.phase)
        control.__enter__()
        self.addCleanup(lambda: control.__exit__(None, None, None) if control.lock and not control.lock.closed else None)
        control.start(**kwargs)
        return control

    def runner(self, session, hook=None):
        calls = []
        def run(**kwargs):
            calls.append(kwargs['battle_ids'][0])
            if hook:
                hook()
            return self.output, dict(status='completed', episodes=[dict(normal_completion=True, directory='fake-episode')])
        return run, calls

    def test_bc_pause_and_resume_matches_uninterrupted(self):
        baseline = FakeSession()
        run_training(baseline, self.checkpoint)
        session = FakeSession()
        control = self.control(session)
        session.hook = lambda stage: request_stop(self.output) if stage == 'bc_update' else None
        self.assertEqual(run_training(session, self.checkpoint, control=control), 'paused_by_user')
        self.assertEqual(session.bc['step'], 1)
        self.assertTrue(status(self.output)['receipt_matches_latest'])
        control.__exit__(None, None, None)
        resumed = FakeSession.load(self.checkpoint)
        next_control = self.control(resumed, resume=True, resume_stopped=True)
        run_training(resumed, self.checkpoint, control=next_control)
        self.assertEqual(resumed.snapshot(), baseline.snapshot())

    def test_due_validation_finishes_before_pause(self):
        session = FakeSession()
        control = self.control(session)
        session.hook = lambda stage: request_stop(self.output) if stage == 'bc_update' and session.bc['step'] == 3 else None
        run_training(session, self.checkpoint, control=control)
        self.assertEqual((session.bc['step'], session.bc['epoch']), (3, 1))
        self.assertTrue((self.output / 'bc-selected.pt').exists())

    def test_request_during_validation(self):
        session = FakeSession()
        control = self.control(session)
        session.hook = lambda stage: request_stop(self.output) if stage == 'validation' else None
        run_training(session, self.checkpoint, control=control)
        self.assertEqual(session.bc['epoch'], 1)
        self.assertEqual(session.bc['step'], 3)

    def test_request_during_save_and_duplicate_requests(self):
        session = FakeSession()
        control = self.control(session)
        requests = []
        def hook(stage):
            if stage == 'save':
                requests.append(request_stop(self.output)['request_id'])
        session.hook = hook
        run_training(session, self.checkpoint, steps=1, control=control)
        self.assertEqual(len(set(requests)), 1)
        self.assertEqual(read(control.state_path)['status'], 'paused_by_user')

    def test_pause_save_failure_has_no_receipt(self):
        session = FakeSession()
        control = self.control(session)
        session.save(self.checkpoint)
        old = self.checkpoint.read_bytes()
        request_stop(self.output)
        session.fail_save = True
        with self.assertRaises(OSError):
            control.pause(session, self.checkpoint, 'fake-boundary')
        self.assertFalse(control.receipt_path.exists())
        self.assertEqual(self.checkpoint.read_bytes(), old)
        self.assertEqual(read(control.request_path)['status'], 'pending')

    def test_request_during_final_segment_save_is_acknowledged(self):
        session = FakeSession()
        control = self.control(session)
        saves = []
        def hook(stage):
            if stage == 'save':
                saves.append(stage)
                if len(saves) == 2:
                    request_stop(self.output)
        session.hook = hook
        self.assertEqual(run_training(session, self.checkpoint, steps=1, control=control), 'paused_by_user')
        self.assertEqual(read(control.state_path)['status'], 'paused_by_user')

    def test_unresolved_operation_cannot_pause(self):
        session = FakeSession()
        control = self.control(session)
        request_stop(self.output)
        session.operation = dict(kind='unresolved')
        with self.assertRaises(ValueError):
            control.pause(session, self.checkpoint)
        self.assertFalse(control.receipt_path.exists())

    def test_resume_requires_explicit_ack_and_checkpoint_hash(self):
        session = FakeSession()
        control = self.control(session)
        request_stop(self.output)
        control.pause(session, self.checkpoint, 'fake')
        control.__exit__(None, None, None)
        with TrainingControl(self.output, 'bc') as next_control:
            with self.assertRaises(ValueError):
                next_control.start(resume=True)
            self.checkpoint.write_text('corrupted', encoding='utf-8')
            with self.assertRaises(ValueError):
                next_control.start(resume=True, resume_stopped=True)

    def test_lock_and_wrong_run_are_rejected(self):
        session = FakeSession()
        control = self.control(session)
        with self.assertRaises(FileExistsError):
            with TrainingControl(self.output, 'bc'):
                pass
        request_stop(self.output)
        request = read(control.request_path)
        request['run_id'] = 'wrong-run'
        atomic(control.request_path, request)
        with self.assertRaises(ValueError):
            control.should_stop('fake')

    def test_rl_battle_pause_no_duplicate_on_resume(self):
        session = FakeSession('rl')
        control = self.control(session)
        runner, calls = self.runner(session, lambda: request_stop(self.output))
        with patch('instinct.research_run.execute', runner):
            run_training(session, self.checkpoint, events=1, control=control)
        self.assertEqual(calls, ['condition-0'])
        self.assertEqual(session.rl['pending']['episodes'], ['condition-0'])
        self.assertEqual(session.actor, 0)
        control.__exit__(None, None, None)
        resumed = FakeSession.load(self.checkpoint)
        next_control = self.control(resumed, resume=True, resume_stopped=True)
        runner2, calls2 = self.runner(resumed)
        with patch('instinct.research_run.execute', runner2):
            run_training(resumed, self.checkpoint, events=1, control=next_control)
        self.assertEqual(calls2, ['condition-1', 'condition-2'])
        self.assertEqual((resumed.actor, resumed.value, resumed.rl['event']), (2, 2, 1))

    def test_development_battle_pause_and_resume(self):
        session = FakeSession('rl', evaluate=True)
        control = self.control(session)
        runner, calls = self.runner(session, lambda: request_stop(self.output))
        with patch('instinct.research_run.execute', runner):
            run_training(session, self.checkpoint, events=1, control=control)
        self.assertEqual(len(session.rl['development_pending']), 1)
        control.__exit__(None, None, None)
        resumed = FakeSession.load(self.checkpoint)
        next_control = self.control(resumed, resume=True, resume_stopped=True)
        runner2, calls2 = self.runner(resumed)
        with patch('instinct.research_run.execute', runner2):
            run_training(resumed, self.checkpoint, events=1, control=next_control)
        self.assertEqual(calls + calls2, ['condition-0', 'condition-1', 'condition-2'])
        self.assertEqual(resumed.rl['event'], 1)
        self.assertEqual(resumed.actor, 0)

    def test_stop_between_optimizers_waits_for_both(self):
        session = FakeSession('rl')
        control = self.control(session)
        session.hook = lambda stage: request_stop(self.output) if stage == 'between_optimizers' else None
        runner, _ = self.runner(session)
        with patch('instinct.research_run.execute', runner):
            run_training(session, self.checkpoint, events=1, control=control)
        self.assertEqual((session.actor, session.value), (1, 1))
        pending = FakeSession.load(self.checkpoint).rl['pending']
        self.assertEqual((pending['old_logp'], pending['old_value'], pending['targets_sha256']),
                         ([-0.5], [0.2], 'fixed-targets'))
        self.assertEqual(pending['cursor'], 1)

    def test_request_during_old_policy_check_stops_before_update(self):
        session = FakeSession('rl')
        control = self.control(session)
        session.hook = lambda stage: request_stop(self.output) if stage == 'verify' else None
        runner, _ = self.runner(session)
        with patch('instinct.research_run.execute', runner):
            run_training(session, self.checkpoint, events=1, control=control)
        self.assertEqual((session.actor, session.value), (0, 0))
        self.assertEqual(session.rl['pending']['stage'], 'update')

    def test_battle_error_retains_intent_without_pause_receipt(self):
        session = FakeSession('rl')
        control = self.control(session)
        def failing(**kwargs):
            request_stop(self.output)
            raise RuntimeError('fake battle failure')
        with self.assertRaises(RuntimeError):
            execute_event(session, self.checkpoint, runner=failing, stop_requested=control.should_stop)
        self.assertEqual(FakeSession.load(self.checkpoint).operation['kind'], 'battle_intent')
        self.assertFalse(control.receipt_path.exists())

    def test_stop_after_transient_failure_blocks_retry_without_server(self):
        import instinct.research_run as research
        session = FakeSession('rl')
        control = self.control(session)
        team = self.output / 'team.txt'
        team.write_text('fake team', encoding='utf-8')
        checkpoint = self.output / 'fake-inference.pt'
        checkpoint.write_text('not a model', encoding='utf-8')
        condition = dict(id='fake-role', p1=dict(team='A'), p2=dict(team='B'), seeds=dict(engine=[1, 2, 3, 4]))
        manifest = dict(manifest_sha256='fake-manifest', method=dict(limits=dict(rl_cumulative_seconds=21600, battle_seconds=600)),
                        source_sha256={}, teams=[dict(id=i, team_file='team.txt', sha256=research.sha(team)) for i in ('A', 'B')])
        launches = []
        class Child:
            def __init__(self, *args, **kwargs):
                launches.append(args)
                directory = Path(kwargs['stdout'].name).parent
                atomic(directory / 'worker-result.json', dict(reason='transient_connection'))
            def poll(self):
                return 0
        def audit(*args):
            request_stop(self.output)
            return dict(normal_completion=False, quarantined=False, selections=0, forced=0, accepted=0, rejected=0)
        with patch.object(research, 'ROOT', self.output), \
             patch.object(research, 'build_manifest', return_value=manifest), \
             patch.object(research, 'select_conditions', return_value=[condition]), \
             patch.object(research, 'settings_for', return_value={}), \
             patch.object(research, 'check_artifact_allowance'), \
             patch.object(research, 'check_episode', side_effect=audit), \
             patch.object(research, 'supervise', return_value='worker_exited'), \
             patch.object(research.platform, 'platform', return_value='fake-os'), \
             patch.object(research.platform, 'machine', return_value='fake-machine'), \
             patch.object(research.platform, 'processor', return_value='fake-cpu'), \
             patch.object(research.subprocess, 'Popen', Child), \
             patch('instinct.server.command', return_value=[]), \
             patch('instinct.server.running_server', side_effect=lambda *a, **k: nullcontext()):
            directory, summary = research.execute(phase='rl_train', battle_ids=['fake-role'],
                purpose='research_model_collection', checkpoint=checkpoint, output_base=self.output/'battles',
                stop_requested=control.should_stop)
        self.assertEqual(len(launches), 1)
        self.assertEqual(summary['status'], 'halted_for_review')
        self.assertTrue(summary['stop_requested'])
        self.assertFalse((directory / 'episode-0001-attempt-2').exists())

    def test_ppo_resume_matches_uninterrupted(self):
        baseline = FakeSession('rl')
        runner, _ = self.runner(baseline)
        with patch('instinct.research_run.execute', runner):
            run_training(baseline, self.checkpoint, events=1)
        session = FakeSession('rl')
        control = self.control(session)
        session.hook = lambda stage: request_stop(self.output) if stage == 'between_optimizers' else None
        runner, _ = self.runner(session)
        with patch('instinct.research_run.execute', runner):
            run_training(session, self.checkpoint, events=1, control=control)
        control.__exit__(None, None, None)
        resumed = FakeSession.load(self.checkpoint)
        next_control = self.control(resumed, resume=True, resume_stopped=True)
        runner, calls = self.runner(resumed)
        with patch('instinct.research_run.execute', runner):
            run_training(resumed, self.checkpoint, events=1, control=next_control)
        self.assertEqual(calls, [])
        self.assertEqual(resumed.snapshot(), baseline.snapshot())


if __name__ == '__main__':
    unittest.main()
