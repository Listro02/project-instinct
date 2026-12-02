"""Frozen final-plan controller; transports are injected, diagnostics cannot become final results."""
import copy
import json
from pathlib import Path
import time
import uuid

from instinct.research import ROOT,require,sha
from instinct.learning_data import digest
from instinct.research_run import Budget,atomic_json
from instinct.learning_resources import check_artifact_allowance
from instinct.evaluation_measurement import aggregate_combat,aggregate_latency


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def seal(value):return dict(value,sha256=digest(value))


def verify(value):
    require(value['sha256']==digest({k:v for k,v in value.items() if k!='sha256'}),'Journal/plan hash differs')


def freeze(manifest,models,sample_file,*,diagnostic=False,diagnostic_conditions=None):
    """Pin existing inference archives and sample list, never migrate their identity."""
    require(set(models)=={'bc','bc_rl'},'Both model descriptors required')
    samples=read(sample_file)
    items=samples['samples']
    require(len(items)<=24 and len({s['state_id'] for s in items})==len(items),'Invalid frozen sample IDs')
    for method,d in models.items():
        require(d['method']==method and sha(Path(d['path']))==d['sha256'],'Model file/role drift')
        require(d['scope']=='selected' or diagnostic,'Diagnostic model forbidden in final plan')
        # Runtime/input/source validation remains the inference loader's responsibility.
    conditions=copy.deepcopy(manifest['schedule']['final_combat'])
    require(len(conditions)==108 and manifest['method']['limits']['final_cumulative_seconds']==3600,
            'Adopted final plan/budget differs')
    if diagnostic_conditions is not None:
        from instinct.research import SPLITS
        require(diagnostic and 0<len(diagnostic_conditions)<=3,'Bounded diagnostic conditions required')
        for c in diagnostic_conditions:
            base=next((b for b in manifest['schedule']['development_combat'] if
                       all(b[s]['team']==c[s]['team'] for s in ('p1','p2'))),None)
            require(base is not None and base['seeds']==c['seeds'] and
                    all(c[s]['team'] in SPLITS['development'] for s in ('p1','p2')),'Diagnostic split/seed drift')
        conditions=copy.deepcopy(diagnostic_conditions)
    jobs=[dict(id=c['id'],kind='combat',condition=c,timeout_seconds=600) for c in conditions]
    for method in ('original','bc','bc_rl'):
        for item in items:
            for kind,count in (('preparation',1),('measurement',3)):
                for repeat in range(count):
                    jobs.append(dict(id=digest([method,item['state_id'],kind,repeat]),kind='latency',
                        method=method,sample=item,call_kind=kind,repeat=repeat,timeout_seconds=600))
    jobs.append(dict(id='report',kind='report',timeout_seconds=600))
    return seal(dict(version='final-plan-1',scope='diagnostic' if diagnostic else 'final',
        manifest=manifest,conditions=conditions,models=copy.deepcopy(models),sample_file=str(Path(sample_file).resolve()),
        sample_file_sha256=sha(Path(sample_file)),samples=items,jobs=jobs,
        source_sha256={k:v for k,v in manifest['source_sha256'].items() if k.startswith('instinct/')}))


class FinalExecution:
    """Single-writer journal, durable intent/receipt, shared cumulative budget.

    executor(job, deadline_wall, plan) must supervise its worker with the original
    deadline, perform inference-loader/terminal audits, and return JSON evidence.
    No live transport is enabled here. Diagnostic execution must be explicit.
    """
    def __init__(self,directory,*,clock=time.monotonic,wall=time.time):
        self.directory=Path(directory);self.clock=clock;self.wall=wall
        self.lock=None

    def __enter__(self):
        require(self.directory.resolve().is_relative_to((ROOT/'work/research-runs').resolve()),'Final root differs')
        self.directory.mkdir(parents=True,exist_ok=True)
        self.lock=(self.directory/'writer.lock').open('x')
        return self

    def __exit__(self,*args):
        if self.lock is not None:
            try:
                if hasattr(self,'state') and hasattr(self,'budget'):self.save()
            finally:self.lock.close();(self.directory/'writer.lock').unlink()

    def validate(self):
        verify(self.plan)
        for name,h in self.plan['source_sha256'].items():require(sha(ROOT/name)==h,'Frozen implementation changed')
        require(sha(Path(self.plan['sample_file']))==self.plan['sample_file_sha256'],'Frozen sample file changed')
        for d in self.plan['models'].values():require(sha(Path(d['path']))==d['sha256'],'Frozen model changed')

    def create(self,plan,*,setup_seconds=0):
        require(not (self.directory/'state.json').exists() and not (self.directory/'plan.json').exists(),'Run already exists')
        require(setup_seconds>=0,'Invalid setup charge')
        self.plan=copy.deepcopy(plan);self.budget=Budget(3600,setup_seconds,clock=self.clock)
        self.validate();atomic_json(self.directory/'plan.json',self.plan)
        self.state=dict(version='final-state-1',run_id=uuid.uuid4().hex,plan_sha256=plan['sha256'],
                        consumed_seconds=0,completed={},pending=None,failures=[])
        self.save()

    def save(self):
        require(self.lock is not None,'Writer lock required')
        self.state['consumed_seconds']=self.budget.elapsed
        check_artifact_allowance(self.directory,self.plan['manifest']['method']['limits'])
        atomic_json(self.directory/'state.json',seal(self.state))

    def resume(self,*,setup_seconds=0):
        require(setup_seconds>=0,'Invalid resume setup charge')
        entered=self.clock();self.plan=read(self.directory/'plan.json');saved=read(self.directory/'state.json')
        verify(saved);self.state={k:v for k,v in saved.items() if k!='sha256'}
        require(self.state['plan_sha256']==self.plan['sha256'],'Resume plan identity differs')
        self.validate()
        consumed=self.state['consumed_seconds'];pending=self.state['pending']
        if pending:
            path=self.directory/pending['receipt']
            if path.exists():
                receipt=read(path);verify(receipt)
                require(receipt['run_id']==self.state['run_id'] and receipt['plan_sha256']==self.plan['sha256'] and
                        receipt['job_id']==pending['job_id'],'Receipt identity differs')
                consumed=max(consumed,receipt['consumed_seconds'])
            else:
                # Unknown work is not free after a crash. Keep intent unresolved.
                if not pending.get('reservation_charged'):
                    consumed+=pending['reserved_seconds'];pending['reservation_charged']=True
        self.budget=Budget(3600,consumed+setup_seconds,clock=self.clock);self.budget.started=entered
        if pending and (self.directory/pending['receipt']).exists():self.commit(read(self.directory/pending['receipt']))
        self.save()

    def commit(self,receipt):
        verify(receipt);pending=self.state['pending']
        require(pending is not None and receipt['job_id']==pending['job_id'],'Unexpected receipt')
        key=receipt['job_id'];require(key not in self.state['completed'],'Duplicate completed job')
        job=next(j for j in self.plan['jobs'] if j['id']==key);result=receipt['result']
        if job['kind']=='combat':
            require(result['condition_id']==key and result['seeds']==job['condition']['seeds'],'Result condition/seed drift')
            # Pure aggregator validates normal/incomplete outcome and quarantine semantics.
            aggregate_combat([job['condition']],[result])
        elif job['kind']=='latency':
            require((result['method'],result['state_id'],result['kind'],result['repeat'])==
                    (job['method'],job['sample']['state_id'],job['call_kind'],job['repeat']), 'Timing identity drift')
        self.state['completed'][key]=receipt
        self.state['pending']=None
        if job['kind']=='combat' and (not result['normal_completion'] or result.get('review_required')):
            self.state['failures'].append(key)
        self.save()

    def step(self,executor,*,allow_diagnostic=False,after_receipt=None):
        if self.plan['scope']=='diagnostic':require(allow_diagnostic,'Diagnostic opt-in required')
        else:
            from instinct.final_transport import FinalTransport
            require(isinstance(executor,FinalTransport),'Validated final transport required')
            executor.validate_plan(self.plan)
        self.validate()
        require(self.state['pending'] is None,'Unresolved execution intent; inspect evidence, do not rerun')
        require(not self.state['failures'],'Incomplete execution requires review')
        if not self.budget.allow_new():self.save();return False
        job=next((j for j in self.plan['jobs'] if j['id'] not in self.state['completed']),None)
        if job is None:return False
        pending=dict(job_id=job['id'],receipt='receipt-'+digest(job['id'])+'.json',
                     deadline_wall=self.wall()+job['timeout_seconds'],reserved_seconds=job['timeout_seconds'])
        self.state['pending']=pending;self.save()  # Durable before any external action.
        executor_run=getattr(executor,'bind',None)
        if executor_run:executor_run(self)
        result=executor(copy.deepcopy(job),pending['deadline_wall'],copy.deepcopy(self.plan))
        self.validate()
        receipt=seal(dict(run_id=self.state['run_id'],plan_sha256=self.plan['sha256'],job_id=job['id'],
                          consumed_seconds=self.budget.elapsed,result=result))
        atomic_json(self.directory/pending['receipt'],receipt)
        if after_receipt:after_receipt()  # Fault injection after durable result, before journal commit.
        self.commit(receipt)
        return True

    def report(self):
        results=[r['result'] for r in self.state['completed'].values()]
        combat=[r for r in results if 'condition_id' in r]
        latency=[r for r in results if 'state_id' in r]
        return dict(scope=self.plan['scope'],budget=self.budget.state(),
            combat=aggregate_combat(self.plan.get('conditions',self.plan['manifest']['schedule']['final_combat']),combat,
                final_manifest=self.plan['manifest'] if self.plan['scope']=='final' else None),
            latency=aggregate_latency(latency,[s['state_id'] for s in self.plan['samples']],['original','bc','bc_rl']),
            pending=self.state['pending'],failures=self.state['failures'])
