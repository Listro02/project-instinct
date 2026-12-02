"""Paired final seeds, reduced development and preserved first training lineage."""
import copy
from pathlib import Path
import unittest

import torch

from instinct.research import build_manifest, validate_schedule, SPLITS
from instinct.learning import LearningSession


class EvaluationScheduleChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        cls.current=build_manifest(verify_runtime=False)
        cls.prior=build_manifest(Path('config/research/run-v3.json'),verify_runtime=False)

    def test_first_lineage_data_and_training_seeds_remain_unchanged(self):
        for key in ('bc_train','bc_development','rl_batches','learning_seeds','rl_events'):
            self.assertEqual(self.current['schedule'][key],self.prior['schedule'][key])
        prior_development=[g for g in self.prior['schedule']['development_combat'] if g['repeat']==1]
        self.assertEqual(self.current['schedule']['development_combat'],prior_development)
        expected_bc=copy.deepcopy(self.prior['method']['bc'])
        expected_bc['max_epochs']=6
        expected_limits=copy.deepcopy(self.prior['method']['limits'])
        expected_limits['bc_training_review_seconds']=21600
        expected_limits['final_cumulative_seconds']=3600
        expected_limits['final_budget_includes']=self.current['method']['limits']['final_budget_includes']
        self.assertEqual(self.current['method']['bc'],expected_bc)
        self.assertEqual(self.current['method']['limits'],expected_limits)

    def test_six_epoch_cap_stops_even_when_validation_keeps_improving(self):
        old=build_manifest(Path('config/research/run-v4.json'),verify_runtime=False)
        self.assertEqual(old['schedule'],self.current['schedule'])
        session=LearningSession(self.current)
        for epoch in range(1,7):
            session.bc['epoch']=epoch
            session.bc['stats']=dict(loss_sum=1.,n=1)
            session.record_bc_validation(dict(ce=1/epoch,accuracy=0.5,n=1))
            self.assertEqual(session.bc['stopped'],epoch==6)
        self.assertEqual(session.bc['wait'],0)
        self.assertEqual(session.method['bc']['early_stopping'],old['method']['bc']['early_stopping'])

    def test_exact_final_role_counts_pairing_and_split(self):
        final=self.current['schedule']['final_combat']
        self.assertEqual(self.current['counts']['development_battles_max'],72)
        self.assertEqual(len(final),108)
        grouped={}
        for game in final:
            self.assertEqual(game['collect_sides'],[])
            self.assertIn(game['p1']['team'],SPLITS['final'])
            self.assertIn(game['p2']['team'],SPLITS['final'])
            self.assertNotEqual(game['p1']['team'],game['p2']['team'])
            self.assertEqual(game['p2']['policy'],'simple_heuristics')
            key=(game['p1']['team'],game['p2']['team'],game['repeat'])
            grouped.setdefault(key,[]).append(game)
        self.assertEqual(len(grouped),36)
        for games in grouped.values():
            self.assertEqual({g['evaluation_method'] for g in games},{'original','bc','bc_rl'})
            self.assertEqual(len({tuple(g['seeds']['engine']) for g in games}),1)
            self.assertEqual(len({g['seeds']['p2_policy'] for g in games}),1)
            for game in games:
                if game['evaluation_method']=='original':
                    self.assertIsNotNone(game['seeds']['p1_policy'])
                    self.assertEqual(game['selection'],'upstream_original')
                else:
                    self.assertIsNone(game['seeds']['p1_policy'])
                    self.assertEqual(game['selection'],'argmax')

    def test_final_seed_drift_or_split_contamination_is_rejected(self):
        for field in ('engine','team'):
            bad=copy.deepcopy(self.current['schedule'])
            if field=='engine': bad['final_combat'][0]['seeds']['engine'][0] ^= 1
            else: bad['final_combat'][0]['p1']['team']=SPLITS['train'][0]
            with self.assertRaisesRegex(ValueError,'Final'):
                validate_schedule(bad,development_repeats=1,final_repeats=3,root_seed=20261124)

    def test_twelve_results_are_required_and_denominator_is_twelve(self):
        session=LearningSession(self.current)
        session.phase='rl'  # Initial evaluation event; no optimizer update or battle.
        from instinct.learning import weights_hash
        version=weights_hash(session.model)
        rows=[dict(condition_id=g['id'],seeds=g['seeds'],normal_completion=True,
                   model_version=version,outcome='win' if i<5 else 'loss')
              for i,g in enumerate(self.current['schedule']['development_combat'])]
        with self.assertRaisesRegex(ValueError,'Incomplete'):
            session.record_development(rows[:-1])
        result=session.record_development(rows)
        self.assertEqual((result['wins'],result['losses'],result['draws']),(5,7,0))
        self.assertEqual(result['mean_return'],-2/12)
        self.assertIsNone(session.best_rl)
