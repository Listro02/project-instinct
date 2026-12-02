"""Read-only F1-F4 artifact audit. Never call execution, inference, replay or training."""
import copy
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.research import ROOT,build_manifest,sha,require
from instinct.learning_data import digest
from instinct.evaluation_measurement import aggregate_combat,aggregate_latency
from instinct.model_input import InputSchema
from instinct.learning_resources import artifact_bytes,memory_snapshot
from instinct.research_run import _check_episode


def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def audit():
    started=time.perf_counter();checks=[];failures=[];files={};notes=[]
    def pin(p,expected=None):
        p=Path(p);p=p if p.is_absolute() else ROOT/p
        current=sha(p)
        if expected is not None:require(current==expected,'Byte hash differs: '+str(p))
        key=str(p.relative_to(ROOT));require(key not in files or files[key]==current,'File changed during audit: '+key)
        files[key]=current;return p
    def load(p):return read(pin(p))
    def check(name,fn):
        try:detail=fn();checks.append(dict(name=name,status='passed',detail=detail))
        except Exception as e:failures.append(dict(name=name,error=repr(e)))
    def envelope(v):require(v['sha256']==digest({k:x for k,x in v.items() if k!='sha256'}),'Envelope hash differs')
    D=ROOT/'docs/validation'
    f1=load(D/'2026-11-25-f1-replay-check.json');f2=load(D/'2026-11-25-f2-inference-check.json')
    f3=load(D/'2026-11-25-f3-measurement-check.json');fake=load(D/'2026-11-25-f4-execution-check.json')
    live=load(D/'2026-11-25-f4-live-check.json')
    manifest=build_manifest();schema=InputSchema()
    check('shared_input_contract',lambda:require(len({f1['input_fingerprint'],f2['input_fingerprint'],
        f3['input_fingerprint'],schema.fingerprint})==1,'Input fingerprint drift'))
    def source_evidence():
        for data,key in [(f1,'evidence_sha256'),(f2,'source_checkpoint_sha256'),(f2,'episode_sha256'),
                         (f3,'evidence_sha256')]:
            for p,h in data[key].items():pin(p,h)
        pin(f1['sample_catalog']['path'],f1['sample_catalog']['sha256'])
        return dict(original_data_and_checkpoints_unchanged=True)
    check('original_evidence',source_evidence)
    def regression_evidence():
        counts=[]
        for phase in ('f1-replay','f2-inference','f3-measurement','f4-execution','f4-live'):
            r=load(D/('2026-11-25-'+phase+'-tests.json'));pin(r['log'],r['log_sha256'])
            counts.append(r['passed'])
            result_key=next((k for k in ('f1_result_sha256','f2_result_sha256','f3_result_sha256',
                                         'result_sha256','live_result_sha256') if k in r),None)
            if result_key:
                result=D/('2026-11-25-'+phase+'-check.json');pin(result,r[result_key])
        return dict(recorded_test_counts=counts,tests_not_rerun=True)
    check('recorded_regressions',regression_evidence)
    def models():
        result={}
        for method in ('bc','bc_rl'):
            d=f2['models'][method]['descriptor'];pin(d['path'],d['sha256'])
            require(f3['snapshots'][method]==d,'F2-F3 snapshot descriptor drift')
            for stage in (live['models'][method],live['post_live_current_inference'][method]['descriptor']):
                pin(stage['path'],stage['sha256'])
                require(stage['scope']=='diagnostic' and stage['model_version']==d['model_version'],
                        'Model scope/weights changed')
            require(len(f2['models'][method]['cases'])==len(f2['models'][method]['fresh_process']['rows'])==3,
                    'F2 recorded state coverage differs')
            for a,b in zip(f2['models'][method]['cases'],f2['models'][method]['fresh_process']['rows']):
                require(all(a[k]==v for k,v in b.items()),'F2 cold-process output differs')
            result[method]=dict(weight_hash=d['model_version'],scope='diagnostic')
        return result
    check('model_lineage_and_inference_evidence',models)
    def f3_summary():
        originals={(c['player'],c['decision_id']):c for c in f1['cases']}
        for sample in f3['samples']['samples']:
            previous=originals[(sample['player'],sample['decision_id'])]
            require(sample['canonical_input_sha256']==previous['canonical_model_input_sha256'] and
                    sample['records']==previous['model_record_count'],'F1-F3 record/reference drift')
        rows=[r for w in f3['workers'].values() for r in w['rows']]
        require(len(rows)==36,'F3 call count')
        require(aggregate_latency(rows,[s['state_id'] for s in f3['samples']['samples']],
            ['original','bc','bc_rl'])==f3['latency'],'F3 latency aggregation differs')
        c=f3['combat_diagnostic']
        require(aggregate_combat(c['conditions'],c['rows'])==c['summary'],'F3 combat aggregation differs')
        return dict(preparation=9,measurement=27,states=3)
    check('f3_recomputed_summaries',f3_summary)
    def journal(r,label):
        directory=Path(r['run_directory']);plan=load(directory/'plan.json');state=load(directory/'state.json')
        envelope(plan);envelope(state)
        expected=r.get('plan_sha256',r.get('frozen_plan_sha256'))
        require(plan['sha256']==expected==state['plan_sha256'],'Plan/run drift')
        require(plan['manifest']['schedule']==manifest['schedule'],'Frozen schedule/seed drift')
        require(plan['manifest']['method']==manifest['method'],'Frozen method/budget drift')
        require(plan['manifest']['engine']==manifest['engine'],'Frozen engine version differs')
        require(all(s in f3['samples']['samples'] for s in plan['samples']),'F3-F4 sample drift')
        require(state['pending'] is None and not state['failures'],'Unresolved run state')
        jobs={j['id']:j for j in plan['jobs']}
        require(len(jobs)==len(plan['jobs']),'Duplicate planned job')
        elapsed=[];combat=[];latency=[]
        for key,receipt in state['completed'].items():
            envelope(receipt)
            require(key==receipt['job_id'] and key in jobs and receipt['run_id']==state['run_id'] and
                    receipt['plan_sha256']==plan['sha256'],'Receipt identity drift')
            disk=load(directory/('receipt-'+digest(key)+'.json'))
            require(disk==receipt,'Receipt/journal mismatch')
            elapsed.append(receipt['consumed_seconds']);job=jobs[key];v=receipt['result']
            if job['kind']=='combat':
                require(v['seeds']==job['condition']['seeds'] and v['condition_id']==key,'Seed/job drift');combat.append(v)
            elif job['kind']=='latency':
                require((v['state_id'],v['method'],v['kind'],v['repeat'])==
                    (job['sample']['state_id'],job['method'],job['call_kind'],job['repeat']),'Latency job drift')
                latency.append(v)
            else:pin(directory/v['report_file'],v['sha256'])
        require(elapsed==sorted(elapsed) and state['consumed_seconds']>=max(elapsed),'Budget decreased')
        reported=r['report']['budget']['consumed_seconds']
        require(0<=reported<3600 and state['consumed_seconds']<3600,'Budget range differs')
        gap=max(0,reported-state['consumed_seconds'])
        if label=='live':require(gap==0,'Live budget/report drift')
        elif gap:
            notes.append(dict(kind='historical_fake_budget_gap',report_seconds=reported,
                saved_seconds=state['consumed_seconds'],unpersisted_seconds=gap,
                action='Preserve original; not repaired retroactively. Later controller saves on exit; live path checked independently.'))
        conditions=plan.get('conditions',plan['manifest']['schedule']['final_combat'])
        cs=aggregate_combat(conditions,combat)
        ls=aggregate_latency(latency,[s['state_id'] for s in plan['samples']],['original','bc','bc_rl'])
        require(cs==r['report']['combat'] and ls==r['report']['latency'],'Journal/report aggregation differs')
        require(not cs['headline_eligible'],'Diagnostic promoted to final')
        if label=='live':
            for name,h in plan['source_sha256'].items():
                current=ROOT/name;archived=directory/'source-evidence'/Path(name).name
                pin(current if sha(current)==h else archived,h)
            require(len(state['completed'])==len(jobs)==15,'Incomplete live diagnostic')
            for name in ('evaluation-report.json','verified-report.json'):
                summary=load(directory/name)
                require(summary['combat']==cs and summary['latency']==ls,'Persisted report differs')
            times=[load(directory/'evaluation-report.json')['budget']['consumed_seconds'],
                   state['completed']['report']['consumed_seconds'],
                   load(directory/'verified-report.json')['budget']['consumed_seconds'],state['consumed_seconds']]
            require(times==sorted(times),'Reporting/resume budget timeline decreased')
            for name,h in r['source_sha256'].items():
                archived=directory/'source-evidence'/Path(name).name
                pin(archived if archived.exists() else ROOT/name,h)
            for name,h in r['post_live_source_sha256'].items():pin(name,h)
            require(len(combat)==2 and len(latency)==12,'Live call count')
            for row in combat:
                job=jobs[row['condition_id']];base=next(c for c in manifest['schedule']['development_combat']
                    if all(c[s]['team']==job['condition'][s]['team'] for s in ('p1','p2')))
                require(base['seeds']==row['seeds'],'Development seed drift')
                for attempt in row['attempts']:
                    episode=Path(attempt['directory']);settings=load(episode/'config.resolved.json')
                    for artifact in episode.rglob('*'):
                        if artifact.is_file():pin(artifact)
                    require(settings['engine_seeds']==[row['seeds']['engine']] and
                            settings['policy_seeds'][0]=={s:row['seeds'][s+'_policy'] for s in ('p1','p2')},'Attempt seed drift')
                    audit=load(episode/'audit.json');require(audit['normal_completion']==attempt['normal_completion'], 'Audit outcome drift')
                    require(_check_episode(episode,job['condition'],attempt['reason'])==audit,
                            'Read-only recomputed terminal/request audit differs')
                    if attempt['normal_completion']:
                        require(not audit['quarantined'] and not audit['unconfirmed'],'Unconfirmed normal game')
                        terminal=[json.loads(x) for x in pin(episode/'results.jsonl').read_text(encoding='utf-8').splitlines()]
                        terminal=[t for t in terminal if t['kind']=='battle_finished']
                        require(len(terminal)==2 and next(t['outcome'] for t in terminal if t['player']=='p1')==row['outcome'], 'Terminal result drift')
                        proof=load(next((episode/'engine').glob('battle-*.json')))
                        require(proof['verified'] and proof['engine_seed']==','.join(map(str,row['seeds']['engine'])), 'Engine terminal seed drift')
                    else:require(attempt['reason']=='transient_connection','Unexpected failed attempt')
            notes.append('Live execution source differs from current transport/controller only as documented; archived bytes pinned separately.')
            notes.append('Resume evidence is consistent with receipt recovery; no independent invocation counter exists, so this is not a proof of arbitrary external exactly-once execution.')
        return dict(completed=len(state['completed']),combat=len(combat),latency=len(latency),
                    consumed_seconds=state['consumed_seconds'],historical_report_gap_seconds=gap,pending=None)
    check('fake_journal_and_resume',lambda:journal(fake,'fake'))
    check('live_journal_seeds_reports_and_resume',lambda:journal(live,'live'))
    def boundaries():
        m=manifest['method'];require(m['bc']['max_epochs']==6 and manifest['counts']['bc_train_battles']==140 and
            manifest['counts']['bc_development_battles']==30,'Current training design drift')
        return dict(config=manifest['config']['version'],counts=manifest['counts'],limits=m['limits'])
    check('current_research_configuration',boundaries)
    unchanged=all(sha(ROOT/p)==h for p,h in files.items())
    require(unchanged,'Evidence modified during audit')
    return dict(date='2026-11-25',status='passed_with_documented_limits' if not failures else 'discrepancies_found',
        checks=checks,failures=failures,notes=notes,evidence_sha256=files,evidence_unchanged=unchanged,
        current_manifest_sha256=manifest['manifest_sha256'],snapshot_manifest=manifest,
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_f5_artifacts.py',
        script_sha256=sha(Path(__file__)),
        elapsed_seconds=time.perf_counter()-started,
        storage_bytes=artifact_bytes(ROOT/'work/research-runs',manifest['method']['limits']),
        memory=memory_snapshot(manifest['method']['limits']),
        scope='Read-only existing evidence. No replay/forward/optimizer/checkpoint load/server/battle/training or full regression execution.')


if __name__=='__main__':
    result=audit();target=ROOT/'docs/validation/2026-11-25-f5-artifact-audit.json'
    manifest=result.pop('snapshot_manifest');directory=ROOT/'work/research/f5-artifact-audit-20261125'
    directory.mkdir(parents=True,exist_ok=True)
    archive=directory/('manifest-'+manifest['manifest_sha256']+'.json')
    payload=json.dumps(manifest,ensure_ascii=False,indent=2)+'\n'
    if archive.exists():require(archive.read_text(encoding='utf-8')==payload,'Audit manifest archive differs')
    else:archive.write_text(payload,encoding='utf-8')
    result['manifest_archive']=dict(path=str(archive.relative_to(ROOT)),sha256=sha(archive))
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=result['status'],checks=len(result['checks']),failures=result['failures'],
                          files=len(result['evidence_sha256'])),ensure_ascii=False))
    sys.exit(bool(result['failures']))
