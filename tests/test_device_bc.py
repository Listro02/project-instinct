"""CPU compatibility and fail-closed guards for incomplete XPU BC support."""
import tempfile
from pathlib import Path
import unittest

import torch

from instinct.candidate_model import DeviceEmbedding
from instinct.learning import LearningSession
from instinct.research import build_manifest


class DeviceBCChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        cls.manifest=build_manifest(verify_runtime=False)

    def test_cpu_embedding_preserves_native_weights_outputs_and_repeated_id_gradients(self):
        for width in (4,32):
            a=torch.nn.Embedding(11,width);b=DeviceEmbedding(11,width)
            b.load_state_dict(a.state_dict())
            ids=torch.tensor([[0,0,8],[2,8,10]])
            self.assertEqual(set(a.state_dict()),set(b.state_dict()))
            x,y=a(ids),b(ids)
            self.assertTrue(torch.equal(x,y))
            x.square().sum().backward();y.square().sum().backward()
            self.assertTrue(torch.equal(a.weight.grad,b.weight.grad))

    def test_unvalidated_xpu_bc_stops_before_forward_or_optimizer(self):
        s=LearningSession(self.manifest)
        s.device=torch.device('xpu:0')  # Exercise the guard without starting a device.
        with self.assertRaisesRegex(ValueError,'blocked.*parity failed'):
            s.advance_bc()
        self.assertEqual(s.bc['step'],0)
        self.assertFalse(s.bc_opt.state)

    def test_cpu_checkpoint_device_profile_and_no_silent_device_migration(self):
        s=LearningSession(self.manifest)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'state.pt';s.save(path)
            restored=LearningSession.load(path,self.manifest)
            self.assertEqual(restored.execution_profile(),s.execution_profile())
            self.assertIsNone(restored.dropout_xpu_rng)
            with self.assertRaisesRegex(ValueError,'migration'):
                LearningSession.load(path,self.manifest,device='xpu:0')

    def test_unrecognized_device_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Only CPU'):
            LearningSession(self.manifest,device='meta')
