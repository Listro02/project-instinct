"""Adopted CPU limits, combined artifact scope and resume budget boundaries."""
import copy
import tempfile
from pathlib import Path
import unittest

import torch

from instinct.checkpoint_storage import publish
from instinct.learning import LearningSession
from instinct.learning_resources import artifact_bytes, check_artifact_allowance
from instinct.research import build_manifest


class CPUBudgetChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        cls.manifest = build_manifest(verify_runtime=False)

    def test_versioned_profile_keeps_all_learning_and_schedule_settings(self):
        old = build_manifest(Path('config/research/run-v2.json'), verify_runtime=False)
        new = build_manifest(Path('config/research/run-v3.json'), verify_runtime=False)
        self.assertEqual(old['schedule'], new['schedule'])
        for key in ('bc', 'rl', 'input', 'schedule', 'selection'):
            self.assertEqual(old['method'][key], new['method'][key])
        limits = self.manifest['method']['limits']
        self.assertEqual(limits['bc_collection_review_seconds'], 7200)
        self.assertEqual(limits['bc_training_review_seconds'], 21600)
        self.assertEqual(limits['rl_cumulative_seconds'], 21600)
        self.assertEqual(limits['new_bc_rl_artifacts_limit_gib'], 35)
        self.assertEqual(limits['new_lineage_artifacts_planning_gib'], 25)

    def test_cpu_profile_rejects_xpu_before_device_initialization(self):
        with self.assertRaisesRegex(ValueError, 'adopted execution'):
            LearningSession(self.manifest, device='xpu')

    def test_each_phase_budget_survives_save_resume_and_exact_boundary(self):
        for phase, limit in [('bc', 21600), ('rl', 21600)]:
            now = [100.0]
            s = LearningSession(self.manifest, clock=lambda: now[0])
            if phase == 'rl':
                # Use the normal optimizer state layout without collecting any battle.
                from instinct.learning import optimizer, actor_parameters
                s.phase = 'rl'
                s.bc_opt = None
                s.actor_opt = optimizer(actor_parameters(s.model), s.method['rl']['actor_optimizer'])
                s.value_opt = optimizer(s.model.value.parameters(), s.method['rl']['value_optimizer'])
            now[0] += limit - 1
            self.assertTrue(s.allow_work())
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)/'latest.pt'
                s.save(path)
                restored = LearningSession.load(path, self.manifest, clock=lambda: now[0])
                self.assertEqual(restored.elapsed, limit-1)
                now[0] += 1
                self.assertFalse(restored.allow_work())

    def test_shared_roots_include_peer_and_pending_not_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a, b, other = [root/name for name in ('learning', 'research', 'environment')]
            for path in (a,b,other): path.mkdir()
            (a/'previous').write_bytes(b'a'*3)
            (b/'next.tmp').write_bytes(b'b'*5)
            (other/'env').write_bytes(b'x'*100)
            limits = copy.deepcopy(self.manifest['method']['limits'])
            limits['artifact_total_roots'] = [str(a),str(b)]
            limits['new_bc_rl_artifacts_limit_gib'] = 8/1024**3
            self.assertEqual(artifact_bytes(a,limits), 8)
            self.assertEqual(artifact_bytes(b/'child',limits), 8)
            check_artifact_allowance(a, limits)
            with self.assertRaisesRegex(ValueError, 'allowance'):
                check_artifact_allowance(a, limits, extra_bytes=1)
            limits['new_bc_rl_artifacts_limit_gib'] = 100/1024**3
            with self.assertRaisesRegex(ValueError, 'allowance'):
                publish({'value':torch.ones(1)}, a/'new.pt', allowance_root=a,
                        allowance_bytes=100, allowance_limits=limits)
            self.assertFalse((a/'new.pt').exists())
            self.assertFalse(list(a.glob('.publish-*')))
            self.assertEqual((a/'previous').read_bytes(), b'aaa')

    def test_old_checkpoint_does_not_silently_receive_new_budget(self):
        old = build_manifest(Path('config/research/run-v2.json'), verify_runtime=False)
        s = LearningSession(old)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'old.pt'
            s.save(path)
            with self.assertRaisesRegex(ValueError, 'identity differs'):
                LearningSession.load(path,self.manifest)
