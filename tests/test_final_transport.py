"""Negative transport paths supplement the bounded real-game diagnostic."""
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from instinct.final_transport import FinalTransport
from instinct.research_run import Budget,can_retry
import test_final_execution as helpers


class TransportChecks(unittest.TestCase):
    def test_retry_is_only_once_transient_and_with_budget(self):
        clock=lambda:0
        budget=Budget(3600,clock=clock)
        self.assertTrue(can_retry('transient_connection',1,budget))
        for reason,attempt in [('transient_connection',2),('battle_timeout',1),('implementation_error',1)]:
            self.assertFalse(can_retry(reason,attempt,budget))
        self.assertFalse(can_retry('transient_connection',1,Budget(3600,3600,clock=clock)))

    def test_report_callback_writes_current_report_without_new_battle(self):
        with tempfile.TemporaryDirectory() as d:
            t=FinalTransport();t.policies={'original':object()}
            t.bind(SimpleNamespace(directory=Path(d),report=lambda:dict(scope='diagnostic',complete=False)))
            row=t(dict(kind='report'),0,{})
            self.assertEqual(row['report_file'],'evaluation-report.json')
            self.assertTrue((Path(d)/row['report_file']).exists())

    def test_validated_plan_does_not_reload_models_per_job(self):
        t=FinalTransport();t.validated_plan='same'
        with patch('instinct.final_transport.load_evaluation_snapshot',side_effect=AssertionError('Repeated load')):
            t.validate_plan(dict(sha256='same'))


@unittest.skipUnless((helpers.ROOT/'work/research/f3-measurement-v3-20261125/samples.json').exists(),'Local diagnostic artifacts absent')
class CleanupChecks(helpers.FinalExecutionChecks):
    def test_cleanup_warning_preserves_normal_result_but_stops_new_work(self):
        with self.run_context() as r:
            r.create(self.plan)
            def cleanup(*a):return dict(self.fake(*a),review_required=True)
            r.step(cleanup,allow_diagnostic=True)
            self.assertEqual(len(r.state['completed']),1)
            self.assertTrue(r.state['failures'])
            with self.assertRaisesRegex(ValueError,'review'):r.step(self.fake,allow_diagnostic=True)
