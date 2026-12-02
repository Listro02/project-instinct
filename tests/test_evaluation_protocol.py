"""Adopted evaluation specification; no final games or latency benchmark."""
import copy
from pathlib import Path
import unittest

from instinct.research import build_manifest, validate_evaluation_protocol


class EvaluationProtocolChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current=build_manifest(verify_runtime=False)
        cls.prior=build_manifest(Path('config/research/run-v5.json'),verify_runtime=False)

    def test_protocol_version_preserves_training_schedule_seeds_and_limits(self):
        self.assertEqual(self.current['schedule'],self.prior['schedule'])
        actual=copy.deepcopy(self.current['method'])
        actual.pop('evaluation_reporting');actual.pop('latency_evaluation')
        for key in ('version','scope'):
            actual[key]=self.prior['method'][key]
        actual['final_evaluation']['execution_gate']=self.prior['method']['final_evaluation']['execution_gate']
        actual['limits'].pop('final_cumulative_seconds')
        actual['limits'].pop('final_budget_includes')
        self.assertEqual(actual,self.prior['method'])

    def test_maximum_counts_separate_preparation_and_measured_calls(self):
        counts=self.current['counts']
        self.assertEqual(counts['final_battles_total'],108)
        self.assertEqual(counts['latency_states_max'],24)
        self.assertEqual(counts['latency_measured_calls_max'],216)
        self.assertEqual(counts['latency_total_calls_max'],288)
        self.assertEqual(counts['latency_measured_calls_max']//3,72)
        self.assertEqual(self.current['method']['latency_evaluation']['missing_states'],
                         'report_count_and_reason_no_new_battles')

    def test_unadopted_metric_repetitions_or_boundary_drift_fails_closed(self):
        def change(path,value):
            method=copy.deepcopy(self.current['method'])
            obj=method
            for key in path[:-1]:obj=obj[key]
            obj[path[-1]]=value
            with self.assertRaises(ValueError): validate_evaluation_protocol(method)
        for path,value in [
            (['evaluation_reporting','primary'],'win_plus_half_draw'),
            (['evaluation_reporting','uncertainty','confidence'],0.99),
            (['evaluation_reporting','bootstrap'],True),
            (['latency_evaluation','max_states'],48),
            (['latency_evaluation','measured_calls_per_state_method'],5),
            (['latency_evaluation','learning_prepared_cache'],True),
            (['latency_evaluation','excluded'],[]),
        ]: change(path,value)

    def test_final_one_hour_is_adopted_without_changing_training_budgets(self):
        limits=copy.deepcopy(self.current['method']['limits'])
        self.assertEqual(limits.pop('final_cumulative_seconds'),3600)
        self.assertIn('resume_setup',limits.pop('final_budget_includes'))
        self.assertEqual(limits,self.prior['method']['limits'])
        self.assertIn('requires',self.current['method']['final_evaluation']['execution_gate'])
