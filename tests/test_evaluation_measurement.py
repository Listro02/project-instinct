"""F3 boundaries and summaries with fixed clocks/counts; no benchmark or battles."""
import copy
import random
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import torch

from instinct.evaluation_measurement import (measure_decision,aggregate_latency,
    aggregate_combat,linear_quantile,wilson)


class Clock:
    def __init__(self):self.value=0
    def __call__(self):return self.value
    def add(self,n):self.value+=n


class MeasurementChecks(unittest.TestCase):
    def state(self):
        rng=random.Random(7).getstate()
        return SimpleNamespace(visible=dict(legal_actions=['b','a']),model_commands=['a','b'],rng_before=rng,rng_after=rng,
                               teacher=None,battle=None,action='a')

    def test_preprocessing_counted_reset_excluded_and_forward_nested_once(self):
        clock=Clock()
        class Model(torch.nn.Module):
            def forward(self):clock.add(5);return dict(logits=torch.tensor([[1.,0.]]))
        model=Model().eval().requires_grad_(False)
        class Policy:
            method='bc';selector=SimpleNamespace(model=model)
            def choose(self,obs):
                clock.add(20);out=model();clock.add(2)
                self.last=dict(output=out,sample=SimpleNamespace(commands=['a','b'],records=[1,2]))
                return 'a'
        def factory():clock.add(100);return self.state()
        rng=torch.get_rng_state().clone();outside=random.getstate()
        row=measure_decision(Policy(),factory,state_id='x',kind='measurement',repeat=0,clock=clock)
        self.assertEqual((row['decision_ns'],row['forward_ns'],row['reset_ns']),(27,5,100))
        self.assertNotIn('forward',model.__dict__)
        self.assertTrue(torch.equal(rng,torch.get_rng_state()));self.assertEqual(outside,random.getstate())

    def test_original_rng_install_and_failure_restoration_are_outside_timer(self):
        clock=Clock();state=self.state();local=random.Random(7);local.random();state.rng_after=local.getstate()
        policy=SimpleNamespace(method='original',selector=None)
        def native(*args):random.random();clock.add(11);return 'a'
        def factory():clock.add(999);return copy.deepcopy(state)
        outside=random.getstate();rng=torch.get_rng_state().clone()
        with patch('instinct.evaluation_measurement.SimpleHeuristicsPlayer.choose_move',side_effect=native):
            row=measure_decision(policy,factory,state_id='x',kind='preparation',repeat=0,clock=clock)
        self.assertEqual((row['decision_ns'],row['reset_ns'],row['forward_ns']),(11,999,None))
        def broken(*args):random.random();torch.rand(1);raise RuntimeError('injected')
        with patch('instinct.evaluation_measurement.SimpleHeuristicsPlayer.choose_move',side_effect=broken):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                measure_decision(policy,factory,state_id='x',kind='measurement',repeat=0,clock=clock)
        self.assertEqual(outside,random.getstate());self.assertTrue(torch.equal(rng,torch.get_rng_state()))

    def timing_rows(self):
        rows=[]
        for state,values in [('a',[1,2,100]),('b',[3,4,5]),('c',[6,7,8])]:
            for kind,sequence in [('preparation',[10000]),('measurement',values)]:
                for i,value in enumerate(sequence):
                    rows.append(dict(state_id=state,method='bc',kind=kind,repeat=i,
                        decision_ns=value*1000000,forward_ns=value*500000,reset_ns=999999999,
                        verification_ns=999999999,command='a',output_sha256='same'))
        return rows

    def test_latency_medians_linear_p95_preparation_and_partial_counts(self):
        rows=self.timing_rows();report=aggregate_latency(rows,['a','b','c'],['bc'])['methods']['bc']
        self.assertEqual(report['decision']['primary_median_of_state_medians_ms'],4)
        self.assertAlmostEqual(report['decision']['p95_all_measured_ms'],63.2)
        self.assertEqual(report['decision']['max_all_measured_ms'],100)
        self.assertEqual((report['complete_states'],report['measured_calls'],report['preparation_calls']),(3,9,3))
        partial=aggregate_latency(rows[:-2],['a','b','c'],['bc'])['methods']['bc']
        self.assertFalse(partial['complete']);self.assertEqual(partial['complete_states'],2)
        self.assertEqual(partial['decision']['primary_median_of_state_medians_ms'],3)
        self.assertEqual(len(partial['missing_calls']),2)
        self.assertEqual(linear_quantile([1,2,3,4],0.5),2.5)

    def test_latency_duplicate_unknown_invalid_or_changed_outputs_fail(self):
        rows=self.timing_rows()
        for bad in (rows+[rows[0]],rows[1:],rows+[dict(rows[0],method='unknown')],
                    [dict(rows[0],decision_ns=-1)]+rows[1:],
                    rows[:-1]+[dict(rows[-1],command='different')]):
            with self.assertRaises(ValueError):aggregate_latency(bad,['a','b','c'],['bc'])

    def conditions(self,n=5):
        return [dict(id=str(i),evaluation_method='bc',p1=dict(team='A'),p2=dict(team='B'),
                     seeds=dict(engine=[i,0,0,0])) for i in range(n)]

    def outcome(self,c,value='win',reason=None):
        return dict(condition_id=c['id'],seeds=c['seeds'],normal_completion=value is not None,
                    quarantined=False,outcome=value,reason=reason)

    def test_combat_denominator_draw_partial_missing_and_role_counts(self):
        conditions=self.conditions()
        rows=[self.outcome(c,o) for c,o in zip(conditions,['win','loss','tie'])]
        rows.append(self.outcome(conditions[3],None,'battle_timeout'))
        report=aggregate_combat(conditions,rows);m=report['methods']['bc']
        self.assertEqual((m['wins'],m['losses'],m['draws'],m['normal_completed'],m['planned']),(1,1,1,3,5))
        self.assertEqual(m['win_rate'],1/3);self.assertEqual(m['mean_battle_result'],0)
        self.assertFalse(report['headline_eligible']);self.assertEqual(m['not_attempted'],['4'])
        self.assertEqual(m['incomplete'][0]['reason'],'battle_timeout')
        self.assertNotIn('win_rate_wilson95',m['per_role'][0])

    def test_combat_zero_all_wins_draws_empty_and_wilson(self):
        conditions=self.conditions(10)
        for outcome,rate,score in [('win',1,1),('loss',0,-1),('tie',0,0)]:
            r=aggregate_combat(conditions,[self.outcome(c,outcome) for c in conditions])
            m=r['methods']['bc'];self.assertEqual((m['win_rate'],m['mean_battle_result']),(rate,score))
            self.assertTrue(r['complete']);self.assertFalse(r['headline_eligible'])
        self.assertAlmostEqual(wilson(0,10)[1],0.2775327998628892)
        self.assertAlmostEqual(wilson(10,10)[0],0.7224672001371107)
        empty=aggregate_combat(conditions,[])['methods']['bc']
        self.assertIsNone(empty['win_rate']);self.assertIsNone(empty['mean_battle_result'])
        self.assertIsNone(empty['win_rate_wilson95'])

    def test_combat_duplicates_seed_drift_and_incomplete_as_loss_are_rejected(self):
        cs=self.conditions();row=self.outcome(cs[0])
        for bad in ([row,row],[dict(row,condition_id='unknown')],[dict(row,seeds={})],
                    [dict(row,normal_completion=False,reason='timeout')],
                    [dict(row,quarantined=True)]):
            with self.assertRaises(ValueError):aggregate_combat(cs,bad)
        with self.assertRaises(ValueError):aggregate_combat(cs+[cs[0]],[])

    def test_only_full_frozen_108_plan_can_be_headline(self):
        from instinct.research import final_conditions
        cs=final_conditions(20261124,3)
        manifest=dict(counts=dict(final_battles_total=108),schedule=dict(final_combat=cs))
        synthetic=[self.outcome(c) for c in cs]
        self.assertTrue(aggregate_combat(cs,synthetic,final_manifest=manifest)['headline_eligible'])
        self.assertFalse(aggregate_combat(cs,synthetic[:-1],final_manifest=manifest)['headline_eligible'])
        self.assertFalse(aggregate_combat(cs,synthetic)['headline_eligible'])
        with self.assertRaisesRegex(ValueError,'Full frozen'):
            aggregate_combat(cs[:2],synthetic[:2],final_manifest=manifest)


if __name__=='__main__':unittest.main()
