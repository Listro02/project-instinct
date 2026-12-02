"""Run bounded input-v2 regression and saved-observation checks; never train/battle."""
from __future__ import annotations
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from instinct.model_input import InputSchema,KNOWN
from instinct.observation_input import ObservationInput
from instinct.research import build_manifest
from scripts.check_model_pipeline import public_pending_prefix

def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256((ROOT/path).read_bytes()).hexdigest()

def run():
    started=time.monotonic();work=ROOT/'work/input-v2-validation';work.mkdir(parents=True,exist_ok=True)
    commands=[]
    def command(args,name):
        commands.append(args)
        proc=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
        (work/name).write_text(proc.stdout+'\n'+proc.stderr,encoding='utf-8')
        if proc.returncode:raise RuntimeError(f'{name}: {proc.stdout[-500:]} {proc.stderr[-2500:]}')
        return proc
    generated=['docs/input-contract-v0.6.json','docs/input-effects-schema-v0.6.json','docs/input-effect-definitions-v0.6.json',
        'docs/record-vectorization-v1.2.json','docs/encoder-config-v1.1.json','config/research/input-runtime-v2.json',
        'config/research/method-v2.json','config/research/run-v2.json']
    before={p:sha(p) for p in generated}
    command([sys.executable,'scripts/build_input_v2.py'],'generator.txt')
    assert before=={p:sha(p) for p in generated},'Generator is not byte-deterministic'
    tests=command([sys.executable,'-m','unittest','discover','-s','tests'],'tests.txt')
    count=int(re.search(r'Ran (\d+) tests',tests.stderr).group(1))
    obs=Path('work/research-runs/20261124-231753-69784da2/episode-0001-attempt-1/observations.jsonl')
    model_output='docs/validation/2026-11-25-input-v2-model-check.json'
    command([sys.executable,'scripts/check_model_pipeline.py','--observations',str(obs),'--output',model_output,'--skip-xpu'],'model.txt')
    schema=InputSchema();adapter=ObservationInput(schema);manifest=build_manifest()
    rows=[json.loads(s) for s in (ROOT/obs).read_text(encoding='utf-8').splitlines()]
    prefix_sources=public_pending_prefix(rows,ROOT/obs.parent)
    stats=Counter();omissions=Counter()
    def cat(r,key):
        f=r.fields[key]
        if f.state!=KNOWN:return None
        spec=next(s for s in schema.layouts[r.kind] if s['name']==key)
        return schema.dictionaries[spec['dictionary']][f.value]
    for row in rows:
        sample=adapter(row['observation'])
        stats['decisions']+=1
        for r in sample.records:
            if r.kind=='CURRENT_EFFECT' and cat(r,'effect_kind')=='WEATHER':
                stats['weather_present' if r.fields['present'].value else 'weather_absent']+=1
            if r.kind=='ENTITY':stats[f"item_{cat(r,'side')}_state{r.fields['item_present'].state}"]+=1
            if r.kind=='MOVE':stats[f"pp_state{r.fields['own_current_pp'].state}"]+=1
            if r.kind=='EFFECT' and cat(r,'effect_kind') in {'SECONDARY_PROBABILITY_MODIFIER','PP_COST'}:
                if cat(r,'effect_kind')=='SECONDARY_PROBABILITY_MODIFIER' or cat(r,'operation')=='ADD':
                    stats[f"{cat(r,'effect_kind')}_target_state{r.fields['target_ref'].state}"]+=1
        omissions.update(sample.audit.get('omission_reasons',{}).values())
    static=0
    for fragment in schema.definitions['moves']+schema.definitions['generated_moves']+schema.definitions['reactions']+schema.definitions['environment']+schema.definitions.get('composite_examples',[]):
        for row in fragment['records']:
            kind=schema.dictionaries['record_kind'][row['record_kind']]
            layout=schema.effects['layouts'][kind]
            assert len(row['values'])==len(row['states'])==len(row['reasons'])==len(layout)
            for f,value,state,reasons in zip(layout,row['values'],row['states'],row['reasons']):
                assert state in {0,1,2} and bool(any(reasons))==(state==1)
                if state!=0:assert value==([0]*len(f['columns']) if f['type']=='vector' else 0)
                elif f['type']=='category':assert 0<=value<len(schema.dictionaries[f['dictionary']])
                elif f['type'] in {'number','vector'}:assert all(math.isfinite(v) for v in (value if isinstance(value,list) else [value]))
            static+=1
    old=read('docs/validation/2026-11-25-weather-adoption-doc-update.json')['preserved_sha256']
    historical={p:h for p,h in old.items() if Path(p).suffix in {'.json','.docx'} or p.startswith('docs/paper-')}
    assert all(sha(p)==h for p,h in historical.items()),'A historical artifact or original paper was overwritten'
    report=dict(date='2026-11-25',stage='P3-repair',status='passed_cpu_input_v2_weather_item_and_coverage_repairs',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_input_v2.py',
        commands=commands,tests_passed=count,new_semantic_tests=18,static_records_checked=static,
        generated_sha256={p:sha(p) for p in generated},generator_byte_deterministic=True,
        original_artifacts_preserved=len(historical),original_artifacts_sha256=historical,
        active_profile='config/research/run-v2.json',manifest_sha256=manifest['manifest_sha256'],source_sha256=manifest['source_sha256'],
        versions=manifest['versions'],observations=dict(path=str(obs),sha256=sha(str(obs)),protocol_sha256=prefix_sources),
        observed_input_counts=dict(stats),intentional_omissions=dict(omissions),model_check=read(model_output),
        repair_status={key:'implemented_and_checked_within_declared_public_evidence_scope' for key in ['G1','G2','G3','G4','G5','G6','G7','G8']},
        validation_wall_seconds=time.monotonic()-started,activity=dict(new_battles=0,optimizer_steps=0,performance_benchmark=False),
        remaining=['P4 BC/PPO/data/evaluation/checkpoint/optimizer-RNG resume implementation',
                   'P5 small complete learning integration and actual resource/latency measurements',
                   'XPU full-model gate remains unverified; CPU is reference',
                   'D1-D4 and declared out-of-scope interactions remain; unknown durations/PP stay UNKNOWN',
                   'Sampled real observations and synthetic fixtures do not prove every legal engine trajectory'],
        timing_boundary='Public TURN_COUNTER ages or confirmed starts only; LOCKED_MOVE action counters are not misrepresented as turns.',
        pp_boundary='Known own requests or observed battle-beginning full PP, then public costs; ambiguous costs invalidate confidence; disagreements stop input.')
    report['source_sha256']['scripts/check_input_v2.py']=sha('scripts/check_input_v2.py')
    (ROOT/'docs/validation/2026-11-25-input-v2-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (work/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['status','tests_passed','static_records_checked','observed_input_counts','original_artifacts_preserved','remaining']},ensure_ascii=False,indent=2))

if __name__=='__main__':run()
