"""P4 semantic/gradient/resume tests; no new engine battles or claimed performance."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch
import torch.nn.functional as F

from instinct.learning import LearningSession, actor_parameters, ppo_objectives, weights_hash
from instinct.learning_data import bc_rows, digest, rl_rows, validate_dataset
from instinct.learning_run import ExperienceSelector, advance_bc, execute_event, checkpoint_selector
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.research import build_manifest
from instinct.research_run import select_conditions, settings_for
from test_model_pipeline import fixture_observations


class LearningChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        cls.schema = InputSchema()
        cls.adapter = ObservationInput(cls.schema)
        cls.samples = [cls.adapter(o) for o in fixture_observations()[:2]]
        cls.manifest = build_manifest(verify_runtime=False)

    def dataset(self, split, n):
        condition = self.manifest['schedule']['bc_train' if split == 'train' else 'bc_development'][0]
        data = dict(version='bc-data-1', split=split, fingerprint=self.schema.fingerprint,
                    sources=[dict(condition_id=condition['id'])], rows=[])
        for i in range(n):
            sample = self.samples[i % len(self.samples)]
            data['rows'].append(dict(input=self.schema.serialize(sample), action=i % len(sample.commands),
                                     player='p1' if i % 2 else 'p2', decision_id=str(i), condition_id=condition['id']))
        data['sha256'] = digest(data)
        return data

    def session(self, n=3):
        s = LearningSession(self.manifest, schema=self.schema)
        s.set_bc_data(self.dataset('train', n), self.dataset('development', 2))
        return s

    def rl_session(self):
        s = self.session()
        s.advance_bc()
        s.finish_bc_epoch()
        s.start_rl(checkpoint_sha256='fixture-bc-sha')
        self.development(s)
        return s

    def development(self, s, wins=12):
        v = weights_hash(s.model)
        rows = [dict(condition_id=c['id'], seeds=c['seeds'], normal_completion=True,
                     outcome='win' if i < wins else 'loss', model_version=v) for i, c in enumerate(self.manifest['schedule']['development_combat'])]
        return s.record_development(rows)

    def fill_batch(self, s, n=33):
        s.begin_collection()
        with torch.no_grad():
            output = s.model([self.samples[0]])
        version = weights_hash(s.model)
        template = dict(input=self.schema.serialize(self.samples[0]), action=0,
                        old_logp=float(output['logits'].log_softmax(-1)[0, 0]), old_value=float(output['value'][0]), model_version=version)
        for i, condition in enumerate(s.batch_spec()['battles']):
            count = n//8 + (i < n % 8)
            rows = []
            for j in range(count):
                row = copy.deepcopy(template)
                reward = 1.0 if i % 2 else -1.0
                row.update(condition_id=condition['id'], decision_id=f'{i}-{j}', reward=reward,
                           advantage=reward-template['old_value'])
                rows.append(row)
            s.attach_experience(condition['id'], rows, normal_completion=True)
        s.verify_old_policy()

    def assert_models_equal(self, a, b):
        self.assertEqual(weights_hash(a.model), weights_hash(b.model))
        for name, x in a.model.state_dict().items():
            torch.testing.assert_close(x, b.model.state_dict()[name], atol=0, rtol=0)

    def test_bc_real_updates_warmup_decay_no_value_update_and_exact_resume(self):
        a, b = self.session(33), self.session(33)
        initial = weights_hash(a.model)
        first = a.advance_bc()
        b.advance_bc()
        self.assertEqual(first['lr'], 5e-5)
        self.assertEqual(first['n'], 32)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt'
            b.save(path)
            b = LearningSession.load(path, self.manifest, schema=self.schema)
            self.assertEqual(b.bc['cursor'], 32)
            self.assertEqual(a.advance_bc(), b.advance_bc())
            self.assertEqual(a.bc_opt.param_groups[0]['lr'], 1e-4)
            self.assertEqual(a.finish_bc_epoch(), b.finish_bc_epoch())
            self.assert_models_equal(a, b)
            self.assertEqual(a.bc['step'], 2)
            self.assertIsNotNone(b.best_actor)
        self.assertNotEqual(initial, weights_hash(a.model))
        self.assertTrue(torch.equal(a.model.value.weight, torch.zeros_like(a.model.value.weight)))
        no_decay = {id(p) for g in a.bc_opt.param_groups if g['weight_decay'] == 0 for p in g['params']}
        self.assertIn(id(a.model.final_norm.weight), no_decay)
        self.assertIn(id(a.model.score.bias), no_decay)
        self.assertNotIn(id(a.model.projections['MOVE'].weight), no_decay)

    def test_raw_best_and_patience_reference_are_distinct(self):
        s = self.session()
        for score in [1.0, 0.99996, 0.99992]:
            s.record_bc_validation(dict(ce=score, n=1, accuracy=0))
        self.assertEqual(s.bc['raw_best'], 0.99992)
        self.assertEqual(s.bc['meaningful_best'], 1.0)
        self.assertEqual(s.bc['wait'], 2)
        s.record_bc_validation(dict(ce=0.9998, n=1, accuracy=0))
        self.assertEqual(s.bc['wait'], 0)
        for _ in range(5):
            s.record_bc_validation(dict(ce=0.9998, n=1, accuracy=0))
        self.assertTrue(s.bc['stopped'])

    def test_bc_evaluation_is_weighted_by_decisions_and_does_not_update_or_consume_rng(self):
        s = self.session()
        before, rng = weights_hash(s.model), s.dropout_rng.clone()
        result = s.evaluate_bc()
        with torch.no_grad():
            output = s.model(s.inputs(s.dev_data['rows']))
            target = torch.tensor([r['action'] for r in s.dev_data['rows']])
            expected = float(F.cross_entropy(output['logits'], target))
        self.assertAlmostEqual(result['ce'], expected, places=6)
        self.assertEqual(before, weights_hash(s.model))
        self.assertTrue(torch.equal(rng, s.dropout_rng))
        self.assertFalse(s.model.training)

    def test_dataset_identity_split_label_and_content_errors_are_not_hidden(self):
        s = self.session()
        wrong = self.dataset('train', 2)
        wrong['rows'][0]['action'] = 999
        with self.assertRaisesRegex(ValueError, 'hash'):
            validate_dataset(wrong, self.schema, 'train')
        wrong['sha256'] = digest({k:v for k,v in wrong.items() if k != 'sha256'})
        with self.assertRaisesRegex(ValueError, 'action'):
            validate_dataset(wrong, self.schema, 'train')
        with self.assertRaisesRegex(ValueError, 'split'):
            s.set_bc_data(self.dataset('train', 2), self.dataset('train', 2))

    def test_candidate_padding_is_excluded_from_ce_and_score_gradients(self):
        s = self.session()
        obs = fixture_observations()[0]
        obs['available_moves'] = obs['available_moves'][:2]
        obs['available_switches'] = []
        obs['legal_actions'] = self.samples[0].commands[:2]
        obs['trapped'] = True
        obs['request']['active'][0]['moves'] = obs['request']['active'][0]['moves'][:2]
        short = self.adapter(obs)
        self.assertEqual(len(short.commands), 2)
        s.model.eval()
        s.model.zero_grad(set_to_none=True)
        batch = s.model([short, self.samples[0]])
        self.assertTrue(torch.isneginf(batch['logits'][0,2:]).all())
        loss = F.cross_entropy(batch['logits'],torch.tensor([0,0]))
        loss.backward()
        gradient = s.model.score.weight.grad.clone()
        s.model.zero_grad(set_to_none=True)
        separate = sum(F.cross_entropy(s.model([sample])['logits'],torch.tensor([0])) for sample in [short,self.samples[0]])/2
        separate.backward()
        torch.testing.assert_close(loss,separate,atol=2e-5,rtol=2e-5)
        torch.testing.assert_close(gradient,s.model.score.weight.grad,atol=2e-5,rtol=2e-4)

    def test_ppo_clipped_objective_numeric_signs_and_gradients(self):
        logp = torch.tensor([math.log(.6), math.log(.2)], requires_grad=True)
        value = torch.tensor([0., 0.], requires_grad=True)
        policy, mse, ratio = ppo_objectives(logp, value, torch.tensor([math.log(.4)]*2),
                                          torch.tensor([.6, .6]), torch.tensor([1., -1.]))
        self.assertAlmostEqual(float(policy.detach()), .4, places=6)
        self.assertAlmostEqual(float(mse.detach()), 1.0, places=6)
        torch.testing.assert_close(ratio, torch.tensor([1.5, .5]))
        policy.backward()
        torch.testing.assert_close(logp.grad, torch.zeros(2))
        self.assertIsNone(value.grad)

    def test_bc_to_rl_new_optimizers_zero_value_and_gradient_separation(self):
        s = self.rl_session()
        self.assertIsNone(s.bc_opt)
        self.assertEqual(len(s.actor_opt.state), 0)
        self.assertEqual(len(s.value_opt.state), 0)
        self.assertEqual(s.actor_opt.param_groups[0]['lr'], 3e-5)
        self.assertEqual(s.value_opt.param_groups[0]['lr'], .001)
        self.assertTrue(torch.equal(s.model.value.weight, torch.zeros_like(s.model.value.weight)))
        s.model.zero_grad(set_to_none=True)
        F.mse_loss(s.model([self.samples[0]])['value'], torch.ones(1)).backward()
        self.assertTrue(all(p.grad is None for p in actor_parameters(s.model)))
        self.assertIsNotNone(s.model.value.bias.grad)
        s.model.zero_grad(set_to_none=True)
        F.cross_entropy(s.model([self.samples[0]])['logits'], torch.tensor([0])).backward()
        self.assertIsNone(s.model.value.weight.grad)
        self.assertIsNotNone(s.model.projections['MOVE'].weight.grad)

    def test_ppo_frozen_targets_two_epochs_and_exact_optimizer_resume(self):
        a = self.rl_session()
        self.fill_batch(a)
        frozen = digest(a.rl['pending']['rows'])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt'
            a.save(path)
            b = LearningSession.load(path, self.manifest, schema=self.schema)
            a.advance_rl()
            b.advance_rl()
            self.assertEqual(frozen, digest(a.rl['pending']['rows']))
            self.assertEqual(b.rl['pending']['cursor'], 32)
            b.save(path)
            b = LearningSession.load(path, self.manifest, schema=self.schema)
            while a.rl['pending']:
                a.advance_rl()
            while b.rl['pending']:
                b.advance_rl()
            self.assert_models_equal(a, b)
            self.assertEqual(a.rl['history'], b.rl['history'])
            self.assertEqual(a.rl['history'][0]['steps'], 4)
            self.assertEqual([s['n'] for s in a.rl['history'][0]['epochs']], [33,33])
            self.assertFalse(a.model.training)
            self.assertNotEqual(a.rl['history'][0]['model_version_in'], weights_hash(a.model))
            self.assertTrue(torch.isfinite(a.model.value.weight).all())

    def test_changed_old_policy_and_incomplete_experience_cannot_update(self):
        s = self.rl_session()
        s.begin_collection()
        c = s.batch_spec()['battles'][0]
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            s.attach_experience(c['id'], [], normal_completion=False)
        with torch.no_grad():
            s.model.score.bias.add_(.1)
        with self.assertRaisesRegex(ValueError, 'changed'):
            s.attach_experience(c['id'], [], normal_completion=True)

    def test_development_round_complete_model_frozen_bc_reference_excluded(self):
        s = self.rl_session()
        before = weights_hash(s.model)
        self.assertIsNone(s.best_rl)
        self.assertEqual(s.rl['evaluation'][0]['cycle'], 0)
        s.rl['event'] = 8  # First scheduled trained-cycle evaluation; no battle performance claim.
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            s.record_development([])
        wins = len(s.manifest['schedule']['development_combat'])//2-2
        result = self.development(s, wins=wins)
        self.assertEqual(result['mean_return'], -4/len(s.manifest['schedule']['development_combat']))
        self.assertEqual(s.rl['best_cycle'], 1)
        self.assertEqual(before, weights_hash(s.model))
        s.rl['event'] = 16
        self.development(s, wins=wins)
        self.assertEqual(s.rl['best_cycle'], 1)

    def test_budget_survives_resume_and_blocks_new_update(self):
        now = [100.]
        s = self.session()
        s.clock = lambda: now[0]
        s.started = 100.
        consumed = s.method['limits']['bc_training_review_seconds'] + 1
        now[0] += consumed
        before = weights_hash(s.model)
        self.assertEqual(s.advance_bc(), 'budget_exhausted')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt'
            s.save(path)
            restored = LearningSession.load(path, self.manifest, schema=self.schema, clock=lambda: now[0])
            self.assertFalse(restored.allow_work())
            self.assertEqual(restored.elapsed, consumed)
        self.assertEqual(before, weights_hash(s.model))

    def test_failed_atomic_checkpoint_keeps_previous_and_identity_drift_rejected(self):
        s = self.session()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt'
            s.save(path)
            previous = path.read_bytes()
            with patch('instinct.learning.torch.save', side_effect=OSError('injected storage failure')):
                with self.assertRaises(OSError):
                    s.save(path)
            self.assertEqual(path.read_bytes(),previous)
            altered = copy.deepcopy(self.manifest)
            altered['method']['rl']['epsilon'] = .3
            with self.assertRaisesRegex(ValueError,'identity'):
                LearningSession.load(path,altered,schema=self.schema)

    def test_action_capture_sampling_separate_rng_and_exact_command(self):
        s = self.rl_session()
        gen = torch.Generator().manual_seed(1234)
        selector = ExperienceSelector(s.model, self.adapter, generator=gen, stochastic=True)
        global_rng = torch.get_rng_state().clone()
        command = selector(fixture_observations()[0])
        evidence = selector.evidence()
        sample = self.schema.deserialize(evidence['input'])
        self.assertEqual(command, sample.commands[evidence['action']])
        self.assertTrue(torch.equal(global_rng, torch.get_rng_state()))
        self.assertEqual(evidence['model_version'], weights_hash(s.model))
        self.assertLessEqual(evidence['old_logp'], 0)
        self.assertGreater(evidence['timing']['model_forward_ns'], 0)
        self.assertEqual(evidence['timing']['record_count'], len(sample.records))

    def test_common_executor_selects_exact_roles_checkpoint_required(self):
        spec = self.manifest['schedule']['rl_batches'][0]['battles'][0]
        self.assertEqual(select_conditions(self.manifest, 'rl_train', [spec['id']]), [spec])
        with self.assertRaisesRegex(ValueError, 'checkpoint'):
            settings_for(self.manifest, spec, 600)
        settings = settings_for(self.manifest, spec, 600, Path('fixture.pt'))
        self.assertTrue(settings['model_stochastic'])
        self.assertEqual(settings['players']['p1']['ai'], 'candidate_transformer')
        self.assertEqual(settings['players']['p2']['ai'], 'simple_heuristics')

    def test_worker_loads_same_checkpoint_model_and_explicit_action_rng(self):
        s = self.rl_session()
        spec = self.manifest['schedule']['rl_batches'][0]['battles'][0]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'latest.pt'
            s.save(path)
            from instinct.research import sha
            snapshot=s.export_inference(Path(d)/'inference')
            settings = settings_for(self.manifest,spec,600,snapshot)
            settings['model_checkpoint_sha256'] = sha(snapshot)
            selector = checkpoint_selector(settings,'p1')
            self.assertEqual(weights_hash(selector.model),weights_hash(s.model))
            command = selector(fixture_observations()[0])
            self.assertIn(command,self.samples[0].commands)
            settings['model_checkpoint_sha256'] = 'changed'
            with self.assertRaisesRegex(ValueError,'changed'):
                checkpoint_selector(settings,'p1')

    def test_bc_incomplete_valid_samples_preserved_rejections_forced_quarantine_excluded(self):
        obs = fixture_observations()[0]
        commands = self.adapter(obs).commands
        observations = [dict(player='p1', decision_id=str(i), observation=copy.deepcopy(obs)) for i in range(3)]
        selections = [dict(player='p1', decision_id=str(i), kind='selected', action=commands[0]) for i in range(3)]
        audit = dict(quarantined=False, errors=[], normal_completion=False, decisions=[
            dict(player='p1', decision_id='0', bc_eligible=True, status='accepted', forced=False),
            dict(player='p1', decision_id='1', bc_eligible=False, status='rejected', forced=False),
            dict(player='p1', decision_id='2', bc_eligible=False, status='accepted', forced=True)])
        rows = bc_rows(audit, observations, selections, self.adapter)
        self.assertEqual([r['decision_id'] for r in rows], ['0'])
        self.assertNotIn('outcome', rows[0]['input'])
        audit['quarantined'] = True
        self.assertEqual(bc_rows(audit, observations, selections, self.adapter), [])

    def test_rl_rejection_and_retry_keep_distinct_inputs_completed_return_only(self):
        capture = [dict(decision_id=str(i), model_version='v', old_value=.25,
                        input=self.schema.serialize(self.samples[i]), action=0, old_logp=-1.) for i in range(2)]
        decisions = [dict(player='p1', decision_id=str(i), forced=False, rl_eligible=True,
                          status='rejected' if i==0 else 'accepted', next_decision_id='1' if i==0 else None,
                          retry_of='0' if i==1 else None, outcome='loss') for i in range(2)]
        audit = dict(normal_completion=True, quarantined=False, errors=[], decisions=decisions)
        rows = rl_rows(audit, capture, dict(id='condition'), 'v')
        self.assertEqual([r['reward'] for r in rows], [-1.,-1.])
        self.assertEqual([r['advantage'] for r in rows], [-1.25,-1.25])
        self.assertEqual(rows[0]['next_decision_id'], rows[1]['decision_id'])
        self.assertNotEqual(rows[0]['input'], rows[1]['input'])
        audit['normal_completion'] = False
        self.assertEqual(rl_rows(audit, capture, dict(id='condition'), 'v'), [])

    def test_collection_control_resume_three_plus_five_no_duplicate_roles(self):
        s = self.rl_session()
        calls = []
        last_audit = []
        with tempfile.TemporaryDirectory() as d:
            checkpoint = Path(d)/'latest.pt'
            def runner(**kwargs):
                condition_id = kwargs['battle_ids'][0]
                self.assertNotIn(condition_id, calls)
                calls.append(condition_id)
                directory = Path(d)/f'run-{len(calls)}'
                episode = directory/'episode'
                episode.mkdir(parents=True)
                s.model.eval()
                with torch.no_grad():
                    out = s.model([self.samples[0]])
                capture = dict(player='p1', decision_id='choice', input=self.schema.serialize(self.samples[0]), action=0,
                               old_logp=float(out['logits'].log_softmax(-1)[0,0]), old_value=float(out['value'][0]),
                               model_version=weights_hash(s.model))
                (episode/'model-inputs.jsonl').write_text(json.dumps(capture)+'\n',encoding='utf-8')
                (episode/'decisions.jsonl').write_text(json.dumps(dict(kind='selected',player='p1',decision_id='choice',action=self.samples[0].commands[0]))+'\n',encoding='utf-8')
                last_audit[:] = [dict(normal_completion=True, quarantined=False, errors=[], decisions=[
                    dict(player='p1',decision_id='choice',forced=False,rl_eligible=True,status='accepted',
                         next_decision_id=None,outcome='win')])]
                return directory, dict(status='completed', episodes=[dict(directory='episode',normal_completion=True)])
            def episode_proof(*args):
                return last_audit[0], dict(outcome='win')
            with patch('instinct.learning_run.episode_result',side_effect=episode_proof):
                self.assertEqual(execute_event(s,checkpoint,runner=runner,max_battles=3),'partial_event')
                self.assertEqual(len(s.rl['pending']['episodes']),3)
                s = LearningSession.load(checkpoint,self.manifest,schema=self.schema)
                self.assertEqual(execute_event(s,checkpoint,runner=runner,max_update_steps=0),'partial_update')
                self.assertEqual(s.rl['pending']['steps'],0)
                self.assertEqual(execute_event(s,checkpoint,runner=runner,max_update_steps=1),'partial_update')
                s = LearningSession.load(checkpoint,self.manifest,schema=self.schema)
                self.assertEqual(execute_event(s,checkpoint,runner=runner),'event_complete')
            self.assertEqual(len(calls),8)
            self.assertEqual(s.rl['history'][0]['steps'],2)
            self.assertEqual(s.rl['event'],2)
            s.operation = dict(kind='battle_intent',condition_id='unresolved')
            with self.assertRaisesRegex(ValueError,'in-flight'):
                execute_event(s,checkpoint,runner=runner)


if __name__ == '__main__':
    unittest.main()
