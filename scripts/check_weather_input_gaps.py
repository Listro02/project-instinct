"""Read-only P3 input audit; synthetic counterfactuals are not battle results."""
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from instinct.model_input import InputSchema, KNOWN
from instinct.observation_input import ObservationInput

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

registry_path = ROOT / 'config/research/teams-v1.json'
registry = json.loads(registry_path.read_text(encoding='utf-8'))
abilities, items, moves = Counter(), Counter(), Counter()
sand_teams, sources = [], []
for team in registry['teams']:
    path = ROOT / team['team_file']
    assert sha(path) == team['sha256']
    sources.append(dict(path=team['team_file'], sha256=sha(path)))
    text = path.read_text(encoding='utf-8-sig')
    own_abilities = re.findall(r'^Ability: (.+)$', text, re.M)
    abilities.update(x.strip() for x in own_abilities)
    items.update(x.strip() for x in re.findall(r'^.+ @ (.+)$', text, re.M))
    moves.update(x.strip() for x in re.findall(r'^- (.+)$', text, re.M))
    if 'Sand Stream' in [x.strip() for x in own_abilities]:
        sand_teams.append(dict(team=team['id'], split=team['split']))

schema = InputSchema()
adapter = ObservationInput(schema)
obs_path = ROOT / 'work/research-runs/20261124-231753-69784da2/episode-0001-attempt-1/observations.jsonl'
rows = [json.loads(line) for line in obs_path.read_text(encoding='utf-8').splitlines()]
observations = [r['observation'] for r in rows]
base = observations[0]

def encoded(obs):
    data = schema.serialize(adapter(obs))
    data.pop('scope')  # Fresh sample UUID is metadata, not model input.
    return data

def counterfactual(field, value):
    obs = copy.deepcopy(base)
    if field == 'item':
        obs['team'][obs['active']]['item'] = dict(status='known', value=value)
        # Mirror the known item in the raw own request too.
        for mon in obs['request']['side']['pokemon']:
            if mon['active']:
                mon['item'] = value or ''
    else:
        obs[field] = value
    return encoded(obs)

choice = [counterfactual('item', x) for x in ['choiceband', 'choicescarf', 'choicespecs']]
excluded = Counter()
weather = Counter()
secondary_modifier_targets = Counter()
for obs in observations:
    sample = adapter(obs)
    excluded.update(sample.audit['excluded_raw_effects'])
    weather.update(obs.get('weather', {}).keys())
    for record in sample.records:
        if record.kind != 'EFFECT':
            continue
        kind = record.fields['effect_kind']
        if kind.state == KNOWN and schema.dictionaries['effect_kind'][kind.value] == 'SECONDARY_PROBABILITY_MODIFIER':
            state = ['KNOWN', 'UNKNOWN', 'NOT_APPLICABLE'][record.fields['target_ref'].state]
            secondary_modifier_targets[state] += 1

reaction_ids = {r['audit_id'] for r in schema.definitions['reactions']}
key = lambda x: re.sub('[^a-z0-9]', '', x.lower())
report = dict(
    date='2026-11-25', purpose='Weather proposal and additional P3 input gap review; no schema change',
    command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_weather_input_gaps.py',
    evidence=dict(team_registry_sha256=sha(registry_path), team_sources=sources,
                  observation_path=str(obs_path.relative_to(ROOT)), observation_sha256=sha(obs_path),
                  adapter_sha256=sha(ROOT/'instinct/observation_input.py'),
                  schema_sha256=sha(ROOT/'instinct/model_input.py'),
                  effect_definitions_sha256=sha(ROOT/'docs/input-effect-definitions-v0.5.json'),
                  showdown_revision=json.loads((ROOT/'config/showdown.json').read_text(encoding='utf-8'))['revision']),
    inventory=dict(teams=len(registry['teams']), individuals=sum(abilities.values()),
                   abilities=dict(sorted(abilities.items())), items=dict(sorted(items.items())),
                   unique_moves=len(moves), moves=sorted(moves), sand_stream_teams=sand_teams,
                   unrepresented_ability_kinds=[x for x in sorted(abilities) if 'ability:'+key(x) not in reaction_ids],
                   unrepresented_item_kinds=[x for x in sorted(items) if 'item:'+key(x) not in reaction_ids]),
    saved_observation_review=dict(observations=len(observations), weather_occurrences=dict(weather),
                                  excluded_raw_effects=dict(excluded),
                                  secondary_modifier_target_ref_states=dict(secondary_modifier_targets)),
    synthetic_input_comparisons=dict(
        note='Change only stated public input on one saved observation. Compare normalized serialized records, refs and candidates; exclude sample UUID and audit metadata. These are counterfactual adapter checks, not legal generated battles or performance measurements.',
        weather_none_equals_sandstorm=counterfactual('weather', {}) == counterfactual('weather', {'SANDSTORM': 1}),
        weather_sandstorm_equals_rain=counterfactual('weather', {'SANDSTORM': 1}) == counterfactual('weather', {'RAINDANCE': 1}),
        choice_band_equals_scarf_equals_specs=choice[0] == choice[1] == choice[2],
        focus_sash_equals_known_empty=counterfactual('item', 'focussash') == counterfactual('item', None),
        fields_none_equals_gravity=counterfactual('fields', {}) == counterfactual('fields', {'GRAVITY': 1}),
        fields_none_equals_trick_room=counterfactual('fields', {}) == counterfactual('fields', {'TRICK_ROOM': 1})),
    boundary='D2 item/ability omissions are existing explicit limitations, not newly discovered engine defects. Weather is a concrete broad-scope vs schema gap. Nonweather field checks do not establish reachability in the selected 16 teams.',
)
out = ROOT / 'docs/validation/2026-11-25-weather-input-gap-review.json'
out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
print(json.dumps({k: report[k] for k in ['saved_observation_review', 'synthetic_input_comparisons']}, ensure_ascii=False, indent=2))
print('inventory', len(registry['teams']), sum(abilities.values()), len(moves))
print('unrepresented_abilities', report['inventory']['unrepresented_ability_kinds'])
print('unrepresented_items', report['inventory']['unrepresented_item_kinds'])
