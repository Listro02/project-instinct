"""Review adopted observation coverage without changing the runtime or running battles."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from instinct.model_input import InputSchema, KNOWN, UNKNOWN, NOT_APPLICABLE
from instinct.observation_input import ObservationInput
from instinct.visibility import Knowledge
from instinct.records import move_snapshot
from poke_env.battle import Move

SCHEMA = InputSchema()
ADAPTER = ObservationInput(SCHEMA)
SOURCE = ROOT / 'work/research-runs/20261124-231753-69784da2/episode-0001-attempt-1/observations.jsonl'
ROWS = [json.loads(s) for s in SOURCE.read_text(encoding='utf-8').splitlines()]
BASE = ROWS[0]['observation']
LABELS = ['KNOWN', 'UNKNOWN', 'NOT_APPLICABLE']


def signature(obs):
    result = SCHEMA.serialize(ADAPTER(obs))
    result.pop('scope')
    return result


def compare(name, change):
    left, right = copy.deepcopy(BASE), copy.deepcopy(BASE)
    change(right)
    try:
        a, b = signature(left), signature(right)
        return dict(name=name, status='encoded_change' if a != b else 'no_encoded_change')
    except Exception as exc:
        return dict(name=name, status='input_error', exception=type(exc).__name__, detail=str(exc))


def own(obs):
    return obs['team'][obs['active']]


def opponent(obs):
    return next(m for m in obs['opponent_team'].values() if m['active'])


def cat(record, name):
    field = record.fields[name]
    if field.state != KNOWN:
        return LABELS[field.state]
    spec = next(x for x in SCHEMA.layouts[record.kind] if x['name'] == name)
    return SCHEMA.dictionaries[spec['dictionary']][field.value]


probes = []
for name, change in [
    ('own_current_hp', lambda o: own(o).update(current_hp=own(o)['current_hp']-1)),
    ('own_request_stat', lambda o: own(o)['stats'].update(atk=own(o)['stats']['atk']+1)),
    ('own_stat_stage', lambda o: own(o)['boosts'].update(atk=1)),
    ('own_major_status', lambda o: own(o).update(status='par')),
    ('own_active_request_pp', lambda o: o['request']['active'][0]['moves'][0].update(pp=o['request']['active'][0]['moves'][0]['pp']-1)),
    ('opponent_public_type', lambda o: opponent(o).update(types=['water'])),
    ('opponent_public_hp', lambda o: opponent(o).update(hp_fraction=0.5)),
    ('opponent_exact_hp_must_not_enter', lambda o: opponent(o).update(current_hp=177,max_hp=399)),
    ('opponent_exact_stats_must_not_enter', lambda o: opponent(o).update(stats=dict(atk=177,def_=299,spe=400))),
    ('teacher_metadata_must_not_enter', lambda o: o.update(teacher_score=77,teacher_choice=0,split='final',server_rng='private')),
    ('weather_removed', lambda o: o.update(weather={})),
    ('gravity_field_added', lambda o: o.update(fields={'gravity':1})),
    ('trick_room_field_added', lambda o: o.update(fields={'trickroom':1})),
    ('public_switch_restriction', lambda o: o.update(trapped=not o['trapped'])),
    ('current_spikes', lambda o: o['side_conditions'].update(spikes=2)),
    ('current_reflect', lambda o: o['side_conditions'].update(reflect=o['turn'])),
    ('unrevealed_opponent_move_must_not_enter', lambda o: opponent(o)['moves'].append(move_snapshot(Move('waterfall',gen=4),own=False))),
]:
    probes.append(compare(name, change))

current_states = []
for effect in ['leech_seed','magnet_rise','locked_move','protect','roost','substitute','taunt',
               'confusion','encore','ingrain','partially_trapped','unregistered_audit_effect']:
    obs = copy.deepcopy(BASE)
    own(obs)['effects'] = {effect:1}
    try:
        sample = ADAPTER(obs)
        current_states.append(dict(effect=effect,status='encoded' if any(r.kind=='CURRENT_EFFECT' for r in sample.records) else 'no_current_record',
                                   excluded=sample.audit['excluded_raw_effects']))
    except Exception as exc:
        current_states.append(dict(effect=effect,status='input_error',exception=type(exc).__name__,detail=str(exc)))

counter_probes = []
for effect in ['magnet_rise','taunt','locked_move']:
    a, b = copy.deepcopy(BASE), copy.deepcopy(BASE)
    own(a)['effects'] = {effect:1}
    own(b)['effects'] = {effect:2}
    counter_probes.append(dict(effect=effect, different_public_counter_changes_encoding=signature(a)!=signature(b)))

saved_counts = Counter()
for row in ROWS:
    sample = ADAPTER(row['observation'])
    for record in sample.records:
        if record.kind == 'EFFECT' and cat(record, 'effect_kind') in ['PP_COST','SECONDARY_PROBABILITY_MODIFIER']:
            saved_counts[(cat(record,'effect_kind'),cat(record,'target_scope'),LABELS[record.fields['target_ref'].state])] += 1

sample = ADAPTER(BASE)
entity_by_key = list(BASE['team']) + list(BASE['opponent_team'])
move_pp = []
for record in sample.records:
    if record.kind == 'MOVE':
        owner = record.fields['owner_ref'].value
        mon = (BASE['team'] | BASE['opponent_team'])[entity_by_key[owner.index]]
        if entity_by_key[owner.index] in BASE['team']:
            move_pp.append(dict(active=mon['active'],state=LABELS[record.fields['own_current_pp'].state]))

pending = Knowledge()
pending.feed(['','turn','1'],1,1)
pending.feed(['','move','p1a: Zapdos','Wish','p1a: Zapdos'],1,2)
pending.feed(['','upkeep'],1,3)
pending_obs = copy.deepcopy(BASE)
pending_obs['turn'] = 1
pending_obs['pending_effects'] = list(pending.pending_effects.values())
pending_sample = ADAPTER(pending_obs)
pending_records = [r for r in pending_sample.records if r.kind == 'CURRENT_EFFECT' and r.fields['holder_ref'].value.namespace=='BATTLE_SLOT']

gyro_obs = copy.deepcopy(BASE)
bench = next(m for m in gyro_obs['team'].values() if not m['active'])
bench['moves'][0] = move_snapshot(Move('gyroball',gen=4))
gyro_sample = ADAPTER(gyro_obs)
gyro = next(r for r in gyro_sample.records if r.kind=='MOVE' and cat(r,'power_rule')=='SPEED_RATIO')
gyro_unknown = gyro.fields['current_nominal_power']

item_signatures = []
for item in [dict(status='known',value='focussash',evidence=dict(value='focussash')),
             dict(status='none',value=None,evidence=dict(value=None)),
             dict(status='unknown',value=None,evidence=None)]:
    obs = copy.deepcopy(BASE)
    opponent(obs)['item'] = item
    item_signatures.append(signature(obs))

spikes = []
for layer in [1,2,3]:
    obs = copy.deepcopy(BASE)
    obs['side_conditions'] = dict(spikes=layer)
    sample = ADAPTER(obs)
    roots = [r for r in sample.records if r.kind=='EFFECT' and cat(r,'side_effect_kind')=='SPIKES'
             and cat(r,'lifecycle_phase')=='ACTIVE' and cat(r,'operation')=='SET_PRESENT']
    spikes.append(dict(layers=layer,normalized_layer_count=roots[0].fields['layer_count'].value,
                       layer_delta_state=LABELS[roots[0].fields['layer_delta'].state]))

paths = [
    'docs/observation-coverage-audit.md',
    'docs/decisions.md','docs/observation-design.md','docs/input-spec-integration.md',
    'docs/input-spec-final-review.md','docs/input-effects-spec.md','docs/move-effects-spec.md',
    'docs/input-contract-v0.5.json','docs/input-effects-schema-v0.5.json',
    'docs/input-effect-definitions-v0.5.json','docs/record-vectorization-v1.1.json',
    'config/research/input-runtime-v1.json','instinct/records.py','instinct/visibility.py',
    'instinct/observation_input.py','instinct/model_input.py','scripts/audit_observation_coverage.py',
]
result = dict(
    date='2026-11-25',scope='observation agreements vs schema and implementation; no runtime changes',
    command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/audit_observation_coverage.py',
    source_sha256={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths},
    observations=dict(path=str(SOURCE.relative_to(ROOT)),count=len(ROWS),sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest()),
    record_field_counts={kind:len(fields) for kind,fields in SCHEMA.layouts.items()},
    probes=probes,current_state_paths=current_states,public_counter_probes=counter_probes,
    own_pp_states=dict(Counter(f"{'active' if r['active'] else 'bench'}:{r['state']}" for r in move_pp)),
    live_modifier_binding_counts=[dict(effect_kind=k[0],target_scope=k[1],target_ref_state=k[2],count=v) for k,v in saved_counts.items()],
    pending_wish=dict(encoded=len(pending_records)==1,expiry_turn_offset_normalized=pending_records[0].fields['expiry_turn_offset'].value if pending_records else None,divisor=5),
    gyro_current_power=dict(state=LABELS[gyro_unknown.state],reasons=gyro_unknown.reasons,
                            note='The opponent exact speed is not observed; adapter currently labels SPEED_RATIO with unresolved-execution-branch reason only.'),
    opponent_item_knowledge=dict(known_unselected_item_equals_known_absence_equals_unknown=item_signatures[0]==item_signatures[1]==item_signatures[2],
                                 note='Explicit known Focus Sash, explicit absence and unrevealed item; isolate public knowledge states without changing any other properties.'),
    current_spikes_layers=spikes,
    counterfactual_boundary='Synthetic changes isolate adapter behavior. They are not necessarily legal complete battle states and do not measure battle performance. Unchanged encoding can be deliberate; classifications are in the review document.',
)
out = ROOT/'docs/validation/2026-11-25-observation-coverage-audit.json'
out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:result[k] for k in ['probes','current_state_paths','public_counter_probes','own_pp_states','live_modifier_binding_counts','pending_wish']},ensure_ascii=False,indent=2))
