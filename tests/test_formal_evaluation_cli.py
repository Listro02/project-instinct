"""Fake transport only: no engine, model creation, inference, or optimizer steps."""
import copy
from pathlib import Path
import tempfile
import unittest
import time
from unittest.mock import patch

from scripts import final_evaluation as cli
from instinct.final_execution import FinalExecution, freeze, seal
from instinct.final_transport import FinalTransport
from instinct.research import ROOT, build_manifest


class FormalCliChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'work/research-runs')
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        # Fake journals do not need repeated scans of the real 15GiB research tree.
        allowance = patch('instinct.final_execution.check_artifact_allowance')
        allowance.start(); self.addCleanup(allowance.stop)
        self.time = 0.
        self.calls = []
        self.hook = None
        self.validations = 0
        models = {}
        for method in ('bc','bc_rl'):
            path=self.output/(method+'.fake'); path.write_bytes(b'fake, never loaded')
            models[method]=dict(path=str(path),sha256=cli.sha(path),scope='selected',method=method)
        cli.atomic(self.output/'samples.json',dict(samples=[]))
        self.plan=freeze(build_manifest(verify_runtime=False),models,self.output/'samples.json')
        self.plan.pop('sha256');self.plan['entrypoint']=dict(sha256=cli.sha(cli.__file__))
        self.plan=seal(self.plan)
        with self.controller(self.output) as run:run.create(self.plan,setup_seconds=5)
        cli.operator(self.output,'prepared_not_executed')
        owner=self
        class FakeTransport(FinalTransport):
            def validate_plan(self,plan):owner.validations+=1
            def __call__(self,job,deadline,plan):
                owner.time+=2
                owner.calls.append(copy.deepcopy(job))
                if owner.hook:owner.hook(job)
                c=job['condition']
                return dict(condition_id=c['id'],seeds=c['seeds'],normal_completion=True,
                            quarantined=False,outcome='tie',reason=None)
        self.transport=FakeTransport

    def controller(self,path):
        return FinalExecution(path,clock=lambda:self.time,wall=lambda:1000+self.time)

    def execute(self,**kwargs):
        return cli.execute(self.output,controller_factory=self.controller,transport_factory=self.transport,**kwargs)

    def test_validate_never_calls_transport_job(self):
        result=self.execute(validate_only=True)
        self.assertEqual(result['status'],'validated');self.assertEqual(self.calls,[])
        self.assertEqual(cli.read(self.output/'operator-state.json')['status'],'prepared_not_executed')

    def test_status_is_read_only(self):
        paths=list(self.output.glob('*.json'));before={str(p):cli.sha(p) for p in paths}
        self.assertEqual(cli.status(self.output)['completed_jobs'],0)
        self.assertEqual(before,{str(p):cli.sha(p) for p in paths})

    def test_segment_resume_keeps_completed_seeds_and_budget(self):
        a=self.execute(max_jobs=2);self.time+=10000
        b=self.execute(resume=True,max_jobs=1)
        self.assertEqual(b['completed_jobs'],3)
        self.assertEqual([j['condition']['seeds'] for j in self.calls],
                         [j['condition']['seeds'] for j in self.plan['jobs'][:3]])
        self.assertEqual(len({j['id'] for j in self.calls}),3)
        self.assertGreater(b['saved_consumed_seconds'],a['saved_consumed_seconds'])
        self.assertLess(b['saved_consumed_seconds'],1000)

    def test_stop_during_job_saves_then_acknowledges_and_resumes(self):
        requests=[]
        def stop(job):
            requests.append(cli.request_stop(self.output)['request_id'])
            requests.append(cli.request_stop(self.output)['request_id'])
        self.hook=stop
        result=self.execute(max_jobs=5)
        self.assertEqual(result['status'],'paused_by_user');self.assertEqual(len(self.calls),1)
        self.assertEqual(len(set(requests)),1)
        receipt=cli.read(self.output/'pause-receipt.json')
        self.assertEqual(receipt['saved_state_sha256'],cli.sha(self.output/'state.json'))
        self.assertFalse((self.output/'writer.lock').exists())
        with self.assertRaises(ValueError):self.execute(resume=True,max_jobs=1)
        self.hook=None
        self.execute(resume=True,resume_stopped=True,max_jobs=1)
        self.assertEqual(len({j['id'] for j in self.calls}),2)

    def test_earlier_stop_prevents_any_new_job(self):
        cli.operator(self.output,'running');cli.request_stop(self.output)
        cli.operator(self.output,'prepared_not_executed')
        with self.assertRaises(ValueError):self.execute()
        self.assertEqual(self.calls,[])

    def test_failed_job_retains_intent_and_blocks_blind_resume(self):
        def crash(job):raise RuntimeError('fake transport failure')
        self.hook=crash
        with self.assertRaises(RuntimeError):self.execute(max_jobs=1)
        self.assertIsNotNone(cli.read(self.output/'state.json')['pending'])
        self.assertEqual(cli.read(self.output/'operator-state.json')['status'],'failed')
        with self.assertRaises(ValueError):self.execute(resume=True,max_jobs=1)

    def test_receipt_recovery_no_duplicate_job(self):
        with self.controller(self.output) as run:
            run.resume()
            def crash():raise RuntimeError('after durable receipt')
            with self.assertRaises(RuntimeError):run.step(self.transport(),after_receipt=crash)
        with self.controller(self.output) as run:
            run.resume();self.assertEqual(len(run.state['completed']),1)
            run.step(self.transport())
        self.assertEqual(len({j['id'] for j in self.calls}),2)

    def test_budget_exhaustion_keeps_current_result_but_starts_no_more(self):
        self.hook=lambda job:setattr(self,'time',self.time+3601)
        result=self.execute(max_jobs=5)
        self.assertEqual(result['status'],'budget_exhausted')
        self.assertEqual(result['completed_jobs'],1)

    def test_changed_entrypoint_rejected(self):
        plan=cli.read(self.output/'plan.json');plan.pop('sha256');plan['entrypoint']['sha256']='bad'
        cli.atomic(self.output/'plan.json',seal(plan))
        with self.assertRaises(ValueError):self.execute(max_jobs=1)
        self.assertEqual(self.calls,[])

    def test_changed_model_file_rejected(self):
        Path(self.plan['models']['bc']['path']).write_bytes(b'changed')
        with self.assertRaises(ValueError):self.execute(max_jobs=1)
        self.assertEqual(self.calls,[])

    def test_single_writer(self):
        with self.controller(self.output):
            with self.assertRaises(FileExistsError):self.execute(max_jobs=1)

    def test_preparation_pause_receipt_requires_matching_saved_file(self):
        cli.operator(self.output,'preparing');cli.request_stop(self.output)
        f=self.output/'preparation.json';cli.atomic(f,dict(consumed_seconds=12))
        cli.acknowledge(self.output,state_hash=cli.sha(f),stage='preparation_boundary')
        with self.assertRaises(ValueError):cli.resume_request(self.output,False,f)
        cli.atomic(f,dict(consumed_seconds=13))
        with self.assertRaises(ValueError):cli.resume_request(self.output,True,f)

    def test_state_id_separates_roles_and_games(self):
        item=dict(condition_id='development/A-B',player='p1',decision_id='p1-000001',observation_sha256='same')
        self.assertEqual(cli.sample_key(item),cli.sample_key(dict(item)))
        self.assertNotEqual(cli.sample_key(item),cli.sample_key(dict(item,condition_id='development/C-D')))
        self.assertNotEqual(cli.sample_key(item),cli.sample_key(dict(item,player='p2')))

    def test_replay_source_hash_is_pinned_and_change_rejected(self):
        episode=self.output/'episode';episode.mkdir();p=episode/'protocol.jsonl';p.write_bytes(b'closed source')
        item=dict(episode=str(episode.relative_to(ROOT)),source_sha256={'protocol.jsonl':cli.sha(p)})
        plan=dict(samples=[item],source_sha256={})
        cli.pin_sample_evidence(plan)
        self.assertEqual(plan['source_sha256'][p.relative_to(ROOT).as_posix()],cli.sha(p))
        p.write_bytes(b'changed source')
        with self.assertRaises(ValueError):cli.pin_sample_evidence(dict(samples=[item],source_sha256={}))

    def test_preparation_resume_preserves_finished_exports_and_budget(self):
        output=self.output/'preparation-only'
        exports=[];sources={}
        for method in ('bc','bc_rl'):
            f=self.output/(method+'-source.fake');f.write_bytes(b'source')
            sources[method]=(str(f),cli.sha(f))
        def export(source,manifest,schema,method,directory,**kwargs):
            exports.append(method)
            f=self.output/(method+'-snapshot.fake');f.write_bytes(b'snapshot')
            cli.request_stop(output)
            return dict(path=str(f),sha256=cli.sha(f),method=method,scope='selected')
        with patch.dict(cli.SOURCES,sources,clear=True), \
             patch('instinct.research.build_manifest',return_value={'source_sha256':{}}), \
             patch('instinct.model_input.InputSchema',return_value=object()), \
             patch('instinct.evaluation_inference.export_selected_snapshot',side_effect=export), \
             patch('instinct.evaluation_inference.load_evaluation_snapshot'):
            with patch.object(cli,'START',time.monotonic()):
                self.assertEqual(cli.prepare(output)['status'],'paused_by_user')
            before=cli.read(output/'preparation.json')['consumed_seconds']
            with patch.object(cli,'START',time.monotonic()):
                result=cli.prepare(output,resume=True,resume_stopped=True)
            self.assertEqual(result['status'],'paused_by_user')
            self.assertEqual(exports,['bc','bc_rl'])
            self.assertGreater(cli.read(output/'preparation.json')['consumed_seconds'],before)


if __name__=='__main__':unittest.main()
