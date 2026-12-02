"""Inventory teacher logs read-only; validate candidate BC inputs without model execution."""
import collections
import json
from pathlib import Path
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.research import ROOT,build_manifest,sha,require
from instinct.research_run import _check_episode
from instinct.learning_data import json_lines,public_prefix,iter_bc_rows,digest
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.observation_replay import canonical_model_input


def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def main():
    start=time.perf_counter();manifest=build_manifest();schema=InputSchema();adapter=ObservationInput(schema)
    files=subprocess.check_output(['rg','--files','--hidden','--no-ignore','work','-g','config.resolved.json',
        '-g','!**/uv-cache/**','-g','!**/node_modules/**','-g','!**/site-packages/**','-g','!**/pokemon-showdown/**'],cwd=ROOT,text=True).splitlines()
    planned={c['id']:c for phase in ('bc_train','bc_development') for c in manifest['schedule'][phase]}
    inventory=[];pins={};policies=collections.Counter()
    def pin(p):pins[str(p.relative_to(ROOT))]=sha(p)
    for name in files:
        path=ROOT/name;settings=read(path);pair=tuple(settings.get('players',{}).get(s,{}).get('ai') for s in ('p1','p2'))
        policies[str(pair)]+=1
        if pair!=('simple_heuristics','simple_heuristics'):continue
        directory=path.parent;pin(path)
        item=dict(directory=str(directory.relative_to(ROOT)),status='review',errors=[])
        try:
            matches=[c for c in planned.values() if [c['seeds']['engine']]==settings.get('engine_seeds')]
            require(len(matches)==1,'No exact planned engine condition')
            c=matches[0];item.update(condition_id=c['id'],split=c['phase'])
            require(settings['policy_seeds']==[{s:c['seeds'][s+'_policy'] for s in ('p1','p2')}],'Policy seed drift')
            require(settings['battle']==dict(format='gen4ou',count=1,timeout_seconds=600,max_turns=1000),'Battle limits differ')
            parent=directory.parent/'research-manifest.json';pin(parent);historic=read(parent)
            require(historic['engine']==manifest['engine'],'Engine/revision differs')
            require(historic['versions']['original_baselines_sha256']==manifest['versions']['original_baselines_sha256']
                    and historic['versions']['poke_env']==manifest['versions']['poke_env'],'Original teacher version differs')
            for s in ('p1','p2'):
                team=next(t for t in manifest['teams'] if t['id']==c[s]['team'])
                source=directory/'teams'/f'{s}.txt';pin(source)
                require(sha(source)==team['sha256'],'Team bytes/order differ')
            for artifact in directory.rglob('*'):
                if artifact.is_file():pin(artifact)
            saved=read(directory/'audit.json');audit=_check_episode(directory,c,saved.get('interrupted_reason'))
            obs=json_lines(directory/'observations.jsonl')
            item.update(normal_completion=audit['normal_completion'],quarantined=audit['quarantined'],
                eligible_decisions=sum(d['bc_eligible'] for d in audit['decisions']),
                observation_versions=sorted({o['observation'].get('observation_version',o['observation'].get('version',0)) for o in obs}),
                source_teacher_hash=historic['versions']['original_baselines_sha256'],
                historical_manifest_sha256=historic['manifest_sha256'],audit=audit['status'])
            require(audit['normal_completion'] and not audit['quarantined'],'Not a complete unquarantined battle')
            item['status']='metadata_audited'
        except Exception as error:item['errors'].append(repr(error))
        inventory.append(item)
    groups=collections.defaultdict(list)
    for item in inventory:
        if item['status']=='metadata_audited':groups[item['condition_id']].append(item)
    selected=[]
    for condition,items in sorted(groups.items()):
        # Deterministic proposal: newest observation format, then lexical path; no outcome filtering.
        chosen=sorted(items,key=lambda x:(-max(x['observation_versions']),x['directory']))[0]
        directory=ROOT/chosen['directory'];observations=json_lines(directory/'observations.jsonl')
        before=[digest(o['observation']) for o in observations]
        try:
            public_prefix(observations,directory)  # In-memory only; no cache writes.
            original=read(directory/'audit.json')
            audit=_check_episode(directory,planned[condition],original.get('interrupted_reason'))
            rows=list(iter_bc_rows(audit,observations,json_lines(directory/'decisions.jsonl'),adapter))
            require(len(rows)==chosen['eligible_decisions'],'Eligible sample count differs')
            hashes=[]
            for row in rows:
                payload=row['input'];payload=dict(payload,scope='<per-decision-isolation>')
                hashes.append(digest(dict(input=payload,action=row['action'],player=row['player'],decision_id=row['decision_id'])))
            chosen.update(status='reuse_candidate_current_input_validated',validated_rows=len(rows),
                normalized_observations=sum(digest(o['observation'])!=h for o,h in zip(observations,before)),
                logical_rows_sha256=digest(hashes),duplicate_directories=[i['directory'] for i in items if i is not chosen])
            selected.append(chosen)
        except Exception as error:
            chosen['status']='input_review_required';chosen['errors'].append(repr(error))
    splits={}
    for phase in ('bc_train','bc_development'):
        eligible=[i for i in selected if i['split']==phase];ids={i['condition_id'] for i in eligible}
        missing=[c['id'] for c in manifest['schedule'][phase] if c['id'] not in ids]
        splits[phase]=dict(planned=len(manifest['schedule'][phase]),reuse_candidates=len(ids),
            candidate_rows=sum(i['validated_rows'] for i in eligible),missing=len(missing),
            candidate_condition_ids=sorted(ids),missing_condition_ids=missing)
    require(all(sha(ROOT/p)==h for p,h in pins.items()),'Original evidence changed')
    result=dict(date='2026-11-25',status='read_only_reuse_proposal_not_dataset_adoption',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_bc_data_readiness.py',
        config_files_scanned=len(files),policy_pairs=dict(policies),teacher_episodes=len(inventory),
        inventory=inventory,selected_proposal=selected,splits=splits,input_fingerprint=schema.fingerprint,
        manifest_sha256=manifest['manifest_sha256'],source_sha256=sha(Path(__file__)),
        evidence_sha256=pins,evidence_unchanged=True,seconds=time.perf_counter()-start,
        scope='No battles/server/model forward/optimizer/checkpoint load. Observation normalization only in memory. No dataset is exported/adopted.')
    out=ROOT/'docs/validation/2026-11-25-bc-data-readiness.json'
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(splits=splits,selected=[{k:i[k] for k in ('directory','status','validated_rows','normalized_observations')} for i in selected]),ensure_ascii=False))


if __name__=='__main__':main()
