"""One final-stage allowance, cumulative resume and original battle deadline."""
from pathlib import Path
import unittest

from instinct.research import build_manifest
from instinct.research_run import Budget, phase_budget_limit, supervise, can_retry


class FinalStageBudgetChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest=build_manifest(verify_runtime=False)

    def test_only_final_budget_added_and_schedule_unchanged(self):
        prior=build_manifest(Path('config/research/run-v6.json'),verify_runtime=False)
        self.assertEqual(self.manifest['schedule'],prior['schedule'])
        limits=dict(self.manifest['method']['limits'])
        self.assertEqual(limits.pop('final_cumulative_seconds'),3600)
        self.assertIn('resume_setup',limits.pop('final_budget_includes'))
        self.assertEqual(limits,prior['method']['limits'])

    def test_combat_latency_and_reporting_share_cumulative_consumption(self):
        now=[0.0]
        method=self.manifest['method']
        battle=Budget(phase_budget_limit(method,'final_combat'),clock=lambda:now[0])
        now[0]+=1200
        latency=Budget(phase_budget_limit(method,'final_latency'),
                       consumed=battle.state()['consumed_seconds'],clock=lambda:now[0])
        now[0]+=1000
        state=latency.state()
        now[0]+=99999  # Offline pause must not become a fresh allowance or counted work.
        report=Budget(phase_budget_limit(method,'final_reporting'),
                      consumed=state['consumed_seconds'],clock=lambda:now[0])
        self.assertEqual(report.elapsed,2200)
        now[0]+=1400
        self.assertFalse(report.allow_new())
        self.assertFalse(can_retry('transient_connection',1,report))

    def test_expired_total_does_not_reset_or_shorten_original_battle_deadline(self):
        class Process:
            def __init__(self,now,finishes): self.now,self.finishes,self.terminated=now,finishes,False
            def poll(self): return 0 if self.terminated or self.now[0]>=self.finishes else None
            def terminate(self): self.terminated=True
            def wait(self,timeout): return 0
        for finish,expected in [(102.,'worker_exited'),(999.,'battle_timeout')]:
            now=[100.]
            budget=Budget(3600,consumed=3599,clock=lambda:now[0])
            process=Process(now,finish)
            def tick(_): now[0]+=1
            reason=supervise(process,103.,budget,clock=lambda:now[0],sleep=tick)
            self.assertEqual(reason,expected)
            self.assertFalse(budget.allow_new())
            self.assertEqual(process.terminated,expected=='battle_timeout')
            if process.terminated:self.assertEqual(now[0],103.)
