"""Approved teacher-only collection and frozen BC shards. Never initialize/train a model."""
import argparse
import json
from pathlib import Path
import sys
import time
START=time.monotonic()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.research import ROOT,build_manifest,require,sha
from instinct.research_run import execute,Budget,atomic_json
from instinct.learning_data import digest,export_bc_shards,read_episode,iter_bc_rows,json_lines
from instinct.observation_input import ObservationInput
from instinct.model_input import InputSchema
from instinct.bc_storage import ShardedBC
from instinct.learning_resources import memory_snapshot,check_artifact_allowance

BASE=ROOT/'work/research-runs/bc-formal-v2-20261125'
DATA=ROOT/'work/learning-runs/bc-formal-20261125'


def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def hashes(directory):return {str(p.relative_to(ROOT)):sha(p) for p in directory.rglob('*') if p.is_file()}


def prepare():
    require(not BASE.exists(),'Existing collection; use --run to resume')
    readiness_path=ROOT/'docs/validation/2026-11-25-bc-data-readiness.json';r=read(readiness_path)
    require(all(sha(ROOT/p)==h for p,h in r['evidence_sha256'].items()),'Reuse evidence changed')
    m=build_manifest();reused={i['condition_id']:i for i in r['selected_proposal']}
    require(len(reused)==4 and all(i['status']=='reuse_candidate_current_input_validated' for i in reused.values()),'Reuse selection differs')
    stages=[]
    for repeat_one in (True,False):
        for phase in ('bc_train','bc_development'):
            ids=[c['id'] for c in m['schedule'][phase] if (c['repeat']==1)==repeat_one and c['id'] not in reused]
            stages.append(dict(phase=phase,repeat_one=repeat_one,ids=ids))
    require([len(s['ids']) for s in stages]==[26,4,112,24],'Approved order/count differs')
    history={str((ROOT/i['directory']).parent):read((ROOT/i['directory']).parent/'summary.json')['budget']['consumed_seconds'] for i in reused.values()}
    plan=dict(version='bc-formal-plan-1',manifest=m,reused=reused,stages=stages,
        excluded_duplicates=[d for i in reused.values() for d in i['duplicate_directories']],
        readiness_path=str(readiness_path.relative_to(ROOT)),readiness_sha256=sha(readiness_path),
        reused_source_sha256={p:h for p,h in r['evidence_sha256'].items() if any(
            (ROOT/p).is_relative_to((ROOT/i['directory']).resolve()) for i in reused.values())},
        historical_collection_seconds=sum(history.values()),historical_runs=history,
        script_sha256=sha(Path(__file__)))
    plan['sha256']=digest(plan);BASE.mkdir(parents=True)
    atomic_json(BASE/'plan.json',plan)
    budget=Budget(7200,sum(history.values())+time.monotonic()-START)
    completed={k:dict(directory=i['directory'],origin='reused',rows=i['validated_rows']) for k,i in reused.items()}
    state=dict(status='prepared',plan_sha256=plan['sha256'],completed=completed,pending=None,
               consumed_seconds=budget.elapsed,exports={},events=[])
    atomic_json(BASE/'state.json',state)
    print(json.dumps(dict(status='prepared',reused=4,stage_counts=[len(s['ids']) for s in stages],
        historical_seconds=sum(history.values()),resources=memory_snapshot(m['method']['limits'])),ensure_ascii=False),flush=True)


def run():
    plan=read(BASE/'plan.json');state=read(BASE/'state.json')
    require(digest({k:v for k,v in plan.items() if k!='sha256'})==plan['sha256']==state['plan_sha256'],'Collection plan changed')
    require(sha(Path(__file__))==plan['script_sha256'],'Collection script changed since freeze')
    budget=Budget(7200,state['consumed_seconds']);budget.started=START
    m=plan['manifest'];current=build_manifest()
    require(all(current[k]==m[k] for k in ('method','schedule','engine','teams')),'Scientific config/teams changed')
    require(all(sha(ROOT/p)==h for p,h in m['source_sha256'].items() if p.startswith(('instinct/','config/'))),'Frozen source changed')
    require(all(sha(ROOT/p)==h for p,h in plan['reused_source_sha256'].items()),'Reused evidence changed')
    schema=InputSchema();limits=m['method']['limits'];ordered=[i for s in plan['stages'] for i in s['ids']]
    def save():
        state['consumed_seconds']=budget.elapsed;state['resources']=memory_snapshot(limits)
        check_artifact_allowance(BASE,limits);atomic_json(BASE/'state.json',state)
    def attach(condition_id,output,summary):
        require(summary['status']=='completed' and summary['planned']==1,'Collection halted; preserved for review')
        entries=[e for e in summary['episodes'] if e['normal_completion'] and not e['quarantined']]
        require(len(entries)==1 and entries[0]['condition_id']==condition_id,'Ambiguous or incomplete result')
        directory=output/entries[0]['directory']
        condition=next(c for c in m['schedule']['bc_train']+m['schedule']['bc_development'] if c['id']==condition_id)
        audit,observations,_=read_episode(directory,condition,schema=schema)
        validated=sum(1 for row in iter_bc_rows(audit,observations,json_lines(directory/'decisions.jsonl'),ObservationInput(schema)))
        require(validated>0,'No usable teacher choices')
        state['completed'][condition_id]=dict(directory=str(directory.relative_to(ROOT)),origin='new',
            rows=validated,
            evidence_sha256=hashes(directory),source_summary=str((output/'summary.json').relative_to(ROOT)),
            summary_sha256=sha(output/'summary.json'))
        state['pending']=None;state['events'].append(dict(kind='accepted',condition_id=condition_id,elapsed=budget.elapsed));save()
    try:
        # Recover a fully written one-condition run; never automatically replay an unknown intent.
        if state['pending']:
            pending=state['pending'];parents=list((ROOT/pending['output_base']).glob('*/summary.json'))
            require(len(parents)==1,'Unresolved collection intent; inspect evidence before retry')
            attach(pending['condition_id'],parents[0].parent,read(parents[0]))
        for entry in state['completed'].values():
            require(all(sha(ROOT/p)==h for p,h in entry.get('evidence_sha256',{}).items()),'Completed evidence changed')
        for stage in plan['stages']:
            for key in stage['ids']:
                if key in state['completed']:continue
                if not budget.allow_new():state['status']='budget_exhausted';save();return
                output_base=BASE/'collected'/f'{ordered.index(key)+1:03d}'
                state.update(status='collecting',pending=dict(condition_id=key,output_base=str(output_base.relative_to(ROOT))))
                save()
                output,summary=execute(phase=stage['phase'],battle_ids=[key],purpose='research_teacher_collection',
                    output_base=output_base,consumed_seconds=budget.elapsed)
                attach(key,output,summary)
                n=sum(e['origin']=='new' for e in state['completed'].values())
                if n%5==0 or n in (26,30,142,166):print(json.dumps(dict(new_completed=n,reused=4,
                    total=len(state['completed']),stage=stage['phase'],repeat_one=stage['repeat_one'],seconds=budget.elapsed)),flush=True)
        require(len(state['completed'])==170,'Missing collection conditions')
        state['status']='exporting';save()
        for split,phase,count in [('train','bc_train',140),('development','bc_development',30)]:
            if split in state['exports']:
                ds=ShardedBC(DATA/split,schema,expected_sha256=state['exports'][split]['manifest_sha256']);continue
            require(budget.allow_new(),'Collection/export budget exhausted')
            directories=[ROOT/state['completed'][c['id']]['directory'] for c in m['schedule'][phase]]
            require(len(directories)==count and len(set(directories))==count,'Split/duplicate source error')
            target=DATA/split
            if not target.exists():
                export_bc_shards(m,directories,split,target,schema=schema,artifact_root=ROOT/'work/learning-runs',
                    limit_bytes=limits['new_bc_rl_artifacts_limit_gib']*1024**3,storage_limits=limits)
            ds=ShardedBC(target,schema)
            require({s['condition_id'] for s in ds['sources']}=={c['id'] for c in m['schedule'][phase]},'Dataset condition coverage differs')
            state['exports'][split]=dict(path=str(target.relative_to(ROOT)),rows=len(ds['rows']),
                logical_sha256=ds['sha256'],manifest_sha256=ds.manifest_sha256,
                source_conditions=len(ds['sources']),bytes=sum(p.stat().st_size for p in target.iterdir() if p.is_file()))
            save();print(json.dumps(dict(status='split_frozen',split=split,**state['exports'][split])),flush=True)
        state['status']='frozen';save()
        atomic_json(DATA/'dataset-selection.json',dict(plan_sha256=plan['sha256'],
            research_manifest=m,selection=state['completed'],exports=state['exports'],
            consumed_seconds=budget.elapsed,historical_collection_seconds=plan['historical_collection_seconds'],
            training_started=False))
        print(json.dumps(dict(status='frozen',exports=state['exports'],seconds=budget.elapsed)),flush=True)
    finally:save()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare-only',action='store_true');args=parser.parse_args()
    if args.prepare_only:prepare()
    else:
        lock=(BASE/'writer.lock').open('x')
        try:run()
        finally:lock.close();(BASE/'writer.lock').unlink(missing_ok=True)
