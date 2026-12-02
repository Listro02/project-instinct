"""Pinned-engine wire tests and fake delivery only; never start a server or game."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from instinct.research import ROOT,sha
from instinct.final_execution import FinalExecution,seal
from scripts import final_evaluation as cli
from scripts.final_team_delivery import (apply_delivery,delivery_teams,packed_sha,
    validate_wire_teams,CorrectedTeamTransport)
from scripts.prepare_final_team_recovery import adopt_receipts

EVIDENCE=ROOT/'work/diagnostics/final-team-repair-20261127'


class TeamDeliveryChecks(unittest.TestCase):
    def setUp(self):
        self.plan=cli.read(ROOT/'work/research-runs/final-main-v7-20261127/plan.json')
        self.plan['team_delivery']=cli.read(EVIDENCE/'delivery-spec.json')

    def test_wire_validator_reproduces_error_and_corrected_four_pass(self):
        original={t['id']:(ROOT/t['team_file']).read_text(encoding='utf-8-sig')
                  for t in self.plan['manifest']['teams'] if t['split']=='final'}
        before=validate_wire_teams(original)
        self.assertEqual([r['id'] for r in before if r['errors']],['T19'])
        self.assertIn('Hidden Power Steel',next(r for r in before if r['id']=='T19')['errors'][0])
        after=validate_wire_teams(delivery_teams(self.plan))
        self.assertTrue(all(not r['errors'] for r in after))
        hp=next(r for r in after if r['id']=='T19')['hidden_power'][0]
        self.assertEqual((hp['type'],hp['power']),('Grass',70))

    def test_only_explicit_iv_line_changes(self):
        team=next(t for t in self.plan['manifest']['teams'] if t['id']=='T19')
        source=(ROOT/team['team_file']).read_text(encoding='utf-8-sig')
        derived=delivery_teams(self.plan)['T19']
        self.assertEqual(derived.replace('IVs: 30 Atk / 30 SpA\n',''),source)
        for t in self.plan['manifest']['teams']:
            if t['split']=='final' and t['id']!='T19':
                self.assertEqual(packed_sha(delivery_teams(self.plan)[t['id']]),
                    packed_sha((ROOT/t['team_file']).read_text(encoding='utf-8-sig')))

    def test_both_player_roles_preserve_original_and_deliver_corrected_team(self):
        for first,second in [('T19','T22'),('T22','T19')]:
            with self.subTest(first=first),tempfile.TemporaryDirectory() as directory:
                episode=Path(directory);(episode/'teams').mkdir()
                settings={'players':{}}
                for side,key in [('p1',first),('p2',second)]:
                    team=next(t for t in self.plan['manifest']['teams'] if t['id']==key)
                    (episode/'teams'/f'{side}.txt').write_bytes((ROOT/team['team_file']).read_bytes())
                    settings['players'][side]={'team_file':str(ROOT/team['team_file'])}
                cli.atomic(episode/'config.resolved.json',settings)
                evidence=apply_delivery(episode,self.plan)
                for side in ('p1','p2'):
                    self.assertEqual(evidence[side]['corrected'],evidence[side]['team']=='T19')
                    if evidence[side]['corrected']:
                        self.assertEqual(sha(episode/'teams'/f'{side}.source.txt'),evidence[side]['original_sha256'])
                        self.assertNotEqual(evidence[side]['original_sha256'],evidence[side]['delivered_sha256'])
                    else:self.assertEqual(evidence[side]['original_sha256'],evidence[side]['delivered_sha256'])
                with self.assertRaises(ValueError):apply_delivery(episode,self.plan)

    def test_tampered_delivery_is_rejected(self):
        self.plan['team_delivery']['overrides']['T19']['sha256']='bad'
        with self.assertRaisesRegex(ValueError,'Derived'):delivery_teams(self.plan)

    def test_team_rejection_is_before_model_load_or_launch(self):
        t=CorrectedTeamTransport()
        with patch('scripts.final_team_delivery.validate_wire_teams',return_value=[{'errors':['rejected']}]),\
             patch('instinct.final_transport.FinalTransport.validate_plan',side_effect=AssertionError('Model load')):
            with self.assertRaisesRegex(ValueError,'Packed final team rejected'):t.validate_plan(self.plan)

    def test_parent_receipt_adoption_does_not_execute_and_keeps_budget(self):
        plan=copy.deepcopy(self.plan);plan.pop('sha256');plan['scope']='diagnostic'
        plan['source_sha256']={};plan=seal(plan)
        conditions=plan['conditions'][:2];clock=[0.]
        receipts=[seal(dict(run_id='parent',plan_sha256='parent-plan',job_id=c['id'],
            consumed_seconds=20,result=dict(condition_id=c['id'],seeds=c['seeds'],
                normal_completion=True,quarantined=False,outcome='tie'))) for c in conditions]
        with tempfile.TemporaryDirectory(dir=ROOT/'work/research-runs') as directory,\
             patch('instinct.final_execution.check_artifact_allowance'):
            with FinalExecution(directory,clock=lambda:clock[0]) as run:
                run.create(plan,setup_seconds=879.687)
                with patch.object(run,'step',side_effect=AssertionError('No jobs')):
                    adopt_receipts(run,receipts,Path('parent'))
                self.assertEqual(list(run.state['completed']),[c['id'] for c in conditions])
                self.assertAlmostEqual(run.state['consumed_seconds'],879.687)
                self.assertEqual(run.state['failures'],[])
                for receipt in run.state['completed'].values():self.assertIn('adopted_from',receipt)


if __name__=='__main__':unittest.main()
