import copy
from pathlib import Path
import tempfile
import unittest

from instinct.final_execution import FinalExecution,freeze,read
from instinct.research import ROOT,build_manifest


@unittest.skipUnless((ROOT/'work/research/f3-measurement-v3-20261125/samples.json').exists(), 'Local F2/F3 diagnostic artifacts absent')
class FinalExecutionChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'work/research-runs');self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        f2=read(ROOT/'docs/validation/2026-11-25-f2-inference-check.json')
        self.plan=freeze(build_manifest(verify_runtime=False),{m:f2['models'][m]['descriptor'] for m in ('bc','bc_rl')},
            ROOT/'work/research/f3-measurement-v3-20261125/samples.json',diagnostic=True)
        self.time=0.

    def run_context(self):return FinalExecution(self.directory,clock=lambda:self.time,wall=lambda:1000+self.time)

    def fake(self,job,deadline,plan):
        self.time+=2;c=job['condition']
        return dict(condition_id=c['id'],seeds=c['seeds'],normal_completion=True,quarantined=False,outcome='win',reason=None)

    def test_receipt_recovery_never_calls_completed_condition(self):
        with self.run_context() as r:
            r.create(self.plan);r.step(self.fake,allow_diagnostic=True)
            def crash():raise RuntimeError('crash')
            with self.assertRaises(RuntimeError):r.step(self.fake,allow_diagnostic=True,after_receipt=crash)
        self.time+=10000  # Offline time is not a new allowance or active work.
        with self.run_context() as r:
            r.resume();self.assertEqual(len(r.state['completed']),2)
            self.assertEqual(r.budget.elapsed,4)
            r.step(self.fake,allow_diagnostic=True);self.assertEqual(len(r.state['completed']),3)

    def test_budget_expiry_allows_current_result_but_no_new_work_and_survives_resume(self):
        with self.run_context() as r:
            r.create(self.plan);self.time=3599
            self.assertTrue(r.step(self.fake,allow_diagnostic=True))
            self.assertFalse(r.step(self.fake,allow_diagnostic=True));self.assertEqual(r.budget.elapsed,3601)
        with self.run_context() as r:
            r.resume();self.assertFalse(r.step(self.fake,allow_diagnostic=True))

    def test_unknown_intent_blocks_rerun_and_reservation_is_charged_once(self):
        with self.run_context() as r:
            r.create(self.plan)
            def crash(*args):raise RuntimeError('no receipt')
            with self.assertRaises(RuntimeError):r.step(crash,allow_diagnostic=True)
        for _ in range(2):
            with self.run_context() as r:
                r.resume();self.assertEqual(r.budget.elapsed,600)
                with self.assertRaisesRegex(ValueError,'Unresolved'):r.step(self.fake,allow_diagnostic=True)

    def test_diagnostic_gate_seed_drift_and_exclusive_writer(self):
        with self.run_context() as r:
            r.create(self.plan)
            with self.assertRaises(ValueError):r.step(self.fake)
            with self.assertRaises(FileExistsError):
                with self.run_context():pass
            def wrong(*args):result=self.fake(*args);result['seeds']={};return result
            with self.assertRaisesRegex(ValueError,'seed drift'):r.step(wrong,allow_diagnostic=True)


if __name__=='__main__':unittest.main()
