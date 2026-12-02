"""F1: existing validation evidence only; no battles, training or timing benchmark."""
import copy
import argparse
import json
from pathlib import Path
import random
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.research import ROOT,build_manifest,sha,require
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.observation_replay import (ObservationReplay,call_original,canonical_model_input,
    digest,differences,latency_sample_catalog)
from instinct.learning_resources import memory_snapshot


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'work/research/f1-replay-20261125')
    args=parser.parse_args()
    started=time.perf_counter()
    manifest=build_manifest()
    schema=InputSchema();adapter=ObservationInput(schema)
    source=ROOT/'work/learning-runs/p5-20261125/teacher/20261125-123613-7741c790'
    episodes=[(source/'episode-0001-attempt-1','bc_development/c0/T09-T29/r1'),
              (source/'episode-0002-attempt-1','bc_development/c0/T16-T04/r1')]
    output=args.output.resolve()
    require(output.is_relative_to((ROOT/'work/research').resolve()),'Diagnostic output must stay in work/research')
    output.mkdir(exist_ok=False)
    evidence={str(p.relative_to(ROOT)):sha(p) for directory,_ in episodes for p in directory.rglob('*') if p.is_file()}
    catalog=latency_sample_catalog(manifest,episodes,schema=schema)
    require(catalog==latency_sample_catalog(manifest,episodes,schema=schema),'Sample catalog is nondeterministic')
    require(all(r['decision_id'].startswith(r['player']+'-') for r in catalog['samples']),
            'Latency role crossed player observations')
    catalog_path=output/'sample-catalog.json'
    catalog_path.write_text(json.dumps(catalog,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    middle=next(r for r in catalog['samples'] if r['player']=='p2' and r['role']==['T29','T09'] and r['selected_index']>0)
    cases=[('initial_normal','p1','p1-000001'),('forced_switch','p1','p1-000018'),
           ('opposite_perspective_middle','p2',middle['decision_id'])]
    results=[]
    for label,side,decision_id in cases:
        replay=ObservationReplay(episodes[0][0],side)
        outside=random.getstate()
        first=replay.replay(decision_id)
        second=replay.replay(decision_id)
        require(random.getstate()==outside,'Replay changed process RNG')
        require(first.visible==second.visible and first.trace==second.trace and first.rng_before==second.rng_before,
                'Replay/RNG repeat differs')
        for _ in range(2):
            action,next_rng=call_original(first.teacher,first.battle,first.rng_before)
            require((action,next_rng)==(first.action,first.rng_after),'Teacher/RNG repeat differs')
        actual=canonical_model_input(schema,adapter(first.visible))
        expected=canonical_model_input(schema,adapter(first.row['observation']))
        require(actual==expected,'Model record/reference values differ')
        # Counterfactual future poisoning is confined to this in-memory copy.
        poisoned=ObservationReplay(episodes[0][0],side)
        target=next(r for r in poisoned.observations if r['decision_id']==decision_id)
        batch=next(b for b in poisoned.batches if b['sequence']==target['batch_sequence'])
        batch['messages'][target['message_index']+1:]=[['','unsupported_future_private_poison']]
        for row in poisoned.observations:
            if row['sequence']>target['sequence']:row['observation']={'future_poison':True}
        after=poisoned.replay(decision_id)
        require(after.visible==first.visible and after.rng_before==first.rng_before,'Future entered input')
        results.append(dict(label=label,player=side,decision_id=decision_id,turn=first.visible['turn'],
            forced_switch=first.visible['force_switch'],candidates=first.visible['legal_actions'],
            original_action=first.action,prefix_messages=first.consumed_messages,
            prefix_decisions=len(first.trace),prefix_action_trace=first.trace,
            raw_json_exact=first.visible==first.row['observation'],
            raw_target_differences=differences(first.visible,first.row['observation']),
            historical_status_provenance_differences=first.provenance_differences,
            canonical_model_input_sha256=digest(actual),model_record_count=len(actual['records']),
            rng_before_sha256=digest(first.rng_before),rng_after_sha256=digest(first.rng_after),
            global_rng_preserved=True,repeat_exact=True,future_poison_has_no_effect=True,
            replay_source_sha256=replay.hashes,visibility_source_sha256=replay.visibility_sources))
    # A separate synthetic missing-opponent condition exercises native random fallback.
    fallback=copy.deepcopy(first.battle)
    fallback._opponent_team={}
    initial=random.Random(47).getstate()
    outside=random.getstate()
    a,arng=call_original(first.teacher,fallback,initial)
    b,brng=call_original(first.teacher,fallback,initial)
    require((a,arng)==(b,brng) and arng!=initial and random.getstate()==outside,'Native fallback RNG check failed')
    require(evidence=={str(p.relative_to(ROOT)):sha(p) for directory,_ in episodes for p in directory.rglob('*') if p.is_file()},
            'Original evidence changed')
    result=dict(date='2026-11-25',status='passed_three_state_public_replay_with_audited_historical_provenance',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_observation_replay.py --output '+str(output.relative_to(ROOT)),
        sources=[dict(directory=str(d.relative_to(ROOT)),condition_id=c) for d,c in episodes],
        current_manifest_sha256=manifest['manifest_sha256'],input_fingerprint=schema.fingerprint,
        script_sha256=sha(Path(__file__)),source_replay_sha256=sha(ROOT/'instinct/observation_replay.py'),
        cases=results,sample_catalog=dict(path=str(catalog_path.relative_to(ROOT)),sha256=sha(catalog_path),
            states=catalog['actual_states'],roles=catalog['covered_roles'],missing_roles=catalog['missing_roles']),
        synthetic_random_fallback=dict(purpose='RNG isolation check only, not a recorded battle state',
            action=a,reset_repeat_exact=True,rng_consumed=True,global_rng_preserved=True),
        evidence_unchanged=True,evidence_sha256=evidence,
        resource=dict(diagnostic_wall_seconds=time.perf_counter()-started,
            memory=memory_snapshot(manifest['method']['limits']),not_policy_latency_benchmark=True),
        scope=dict(new_battles=0,optimizer_updates=0,model_weight_loads=0,network_player_initializations=0,
                   installed_package_edits=False,manuscript_read_or_modified=False),
        limitations=['Two existing P5 validation teacher games cover four of twelve ordered roles, eight of twenty-four states',
                    'Recorded cases consume no teacher RNG; native random fallback separately verified synthetically',
                    'Historical status evidence coordinates differ; both origins must match earlier public status and all input values must match',
                    'Per-decision isolation UUID is alpha-renamed for model-input equality; no record/reference field is dropped',
                    'Full teacher-side Battle internals not serialized in original logs; validated public observations/candidates, raw teacher actions and model records',
                    'No full F2/F3 latency benchmark or final execution performed'])
    (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (ROOT/'docs/validation/2026-11-25-f1-replay-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=result['status'],cases=[dict(label=r['label'],turn=r['turn'],
        candidates=len(r['candidates']),records=r['model_record_count'],raw_json_exact=r['raw_json_exact']) for r in results],
        catalog=result['sample_catalog'],seconds=result['resource']['diagnostic_wall_seconds']),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
