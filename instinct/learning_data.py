"""Versioned raw model inputs and audited labels/terminal experience for P4."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.research import require, sha


def digest(value):
    from instinct.fixed_data import json_default
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False,
                                     default=json_default).encode()).hexdigest()


def public_prefix(entries, directory):
    """Reconstruct old snapshots from this player's message prefix, never future events."""
    from instinct.visibility import Knowledge
    targets = {(r['player'], r['batch_sequence'], r['message_index']): r for r in entries}
    require(len(targets) == len(entries), 'Duplicate observation source key')
    matched, sources = 0, {}
    for side in ('p1', 'p2'):
        path = directory / f'protocol-{side}.jsonl'
        sources[path.name] = sha(path)
        trackers = {}
        for frame in json_lines(path):
            if frame['kind'] != 'battle_batch':
                continue
            tracker = trackers.setdefault(frame['battle_id'], Knowledge())
            for offset, message in enumerate(frame['messages'][1:], 1):
                tracker.feed(message, frame['sequence'], offset)
                row = targets.get((side, frame['sequence'], offset))
                if row is None:
                    continue
                obs = row['observation']
                pending = copy.deepcopy(list(tracker.pending_effects.values()))
                if 'pending_effects' in obs:
                    require(obs['pending_effects'] == pending, 'Pending public summary mismatch')
                state = tracker.public_state.snapshot()
                if obs.get('observation_version', obs.get('version')) == 3 and 'public_state' in obs:
                    require(obs['public_state'] == state, 'Public state differs from exact prefix')
                obs.update(pending_effects=pending, public_state=state)
                for key, mon in obs['opponent_team'].items():
                    ability = tracker.mons.get(key, {}).get('ability', {}).get('value')
                    if ability and mon.get('ability') in (None, ability):
                        mon.update(ability=ability, ability_source='revealed')
                matched += 1
        require(all(not t.public_state.pp_disagreements for t in trackers.values()), 'Confident PP tracking mismatch')
    require(matched == len(entries), 'Unmatched public observation prefix')
    return sources


def json_lines(path):
    if not path.exists():
        return []
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s.strip()]


def read_episode(directory, condition, *, schema=None):
    from instinct.evidence_cache import reuse
    schema = schema or InputSchema()
    directory = Path(directory)
    fresh = {}
    def compute():
        observations = json_lines(directory/'observations.jsonl')
        original = [copy.deepcopy(row['observation']) for row in observations]
        audit,observations,sources = _read_episode(directory,condition,schema=schema,observations=observations)
        patches = [{k:v for k,v in row['observation'].items() if k not in before or v != before[k]}
                   for row,before in zip(observations,original)]
        fresh['observations'] = observations
        return dict(audit=audit,sources=sources,patches=patches)
    packed = reuse(directory,dict(kind='read_episode',condition=condition,input=schema.fingerprint),
                   compute,lambda result:result['audit']['normal_completion'] and not result['audit']['quarantined'])
    observations = fresh.get('observations')
    if observations is None:observations = json_lines(directory/'observations.jsonl')
    require(sha(directory/'observations.jsonl') == packed['sources']['observations.jsonl'],
            'Observations changed while reading cached verification')
    require(len(observations) == len(packed['patches']), 'Cached observation count differs')
    for row,changes in zip(observations,packed['patches']):row['observation'].update(changes)
    return packed['audit'],observations,packed['sources']


def _read_episode(directory, condition, *, schema=None, observations=None):
    """Re-audit engine acceptance/terminal proof; saved eligibility is never trusted."""
    from instinct.research_run import check_episode
    directory = Path(directory)
    settings = json.loads((directory / 'config.resolved.json').read_text(encoding='utf-8'))
    require(settings['engine_seeds'] == [list(condition['seeds']['engine'])], 'Episode seed differs from condition')
    require(settings['battle']['format'] == 'gen4ou' and settings['battle']['count'] == 1, 'Episode battle format/count differs')
    require(settings['policy_seeds'] == [{s: condition['seeds'][f'{s}_policy'] for s in ('p1', 'p2')}], 'Episode policy/action seeds differ')
    require(all(settings['players'][s]['ai'] == condition[s]['policy'] for s in ('p1','p2')), 'Episode decision policies differ')
    schema = schema or InputSchema()
    audit_path = directory / 'audit.json'
    require(audit_path.exists(), 'Missing original episode audit')
    original = json.loads(audit_path.read_text(encoding='utf-8'))
    audit = check_episode(directory, condition, original.get('interrupted_reason'))
    if observations is None:observations = json_lines(directory / 'observations.jsonl')
    sources = public_prefix(observations, directory)
    sources.update({n: sha(directory / n) for n in ('config.resolved.json', 'observations.jsonl', 'decisions.jsonl', 'audit.json')})
    return audit, observations, sources


def iter_bc_rows(audit, observations, selections, adapter):
    """Pure inclusion boundary: accepted nonforced original choices, regardless of win."""
    if audit['quarantined'] or audit['errors']:
        return
    observed = {(r['player'], r['decision_id']): r for r in observations}
    selected = {(r['player'], r['decision_id']): r for r in selections if r['kind'] == 'selected'}
    require(len(observed) == len(observations), 'Duplicate observation decision identity')
    require(len(selected) == sum(r['kind'] == 'selected' for r in selections), 'Duplicate selected decision identity')
    for d in audit['decisions']:
        if not d['bc_eligible']:
            continue
        require(d['status'] == 'accepted' and not d['forced'], 'Invalid BC eligibility')
        key = (d['player'], d['decision_id'])
        sample = adapter(observed[key]['observation'])
        action = selected[key]['action']
        require(len(sample.commands) >= 2 and action in sample.commands, 'BC label/candidate mismatch')
        yield dict(input=adapter.schema.serialize(sample), action=sample.commands.index(action),
                   player=d['player'], decision_id=d['decision_id'], retry_of=d.get('retry_of'))


def bc_rows(audit, observations, selections, adapter):
    return list(iter_bc_rows(audit,observations,selections,adapter))


def stream_bc(manifest, directories, split, sink, *, schema=None):
    require(split in ('train', 'development'), 'Only BC train/development splits are permitted')
    schema = schema or InputSchema()
    adapter = ObservationInput(schema)
    phase = 'bc_train' if split == 'train' else 'bc_development'
    allowed = {c['id']: c for c in manifest['schedule'][phase]}
    dataset = dict(version='bc-data-1', split=split, fingerprint=schema.fingerprint,
                   manifest_sha256=manifest['manifest_sha256'], purpose='audited_original_teacher', sources=[])
    seen = set();count = 0
    for directory in map(Path, directories):
        subset = json.loads((directory.parent / 'subset.json').read_text(encoding='utf-8'))
        parent = json.loads((directory.parent / 'research-manifest.json').read_text(encoding='utf-8'))
        require(subset['phase'] == phase, 'Wrong BC split')
        require(parent['config']['teacher'] == manifest['config']['teacher'], 'Original teacher mismatch')
        require(parent['versions']['original_baselines_sha256'] == manifest['versions']['original_baselines_sha256'], 'Original teacher source changed')
        summary = json.loads((directory.parent / 'summary.json').read_text(encoding='utf-8'))
        entry = next(e for e in summary['episodes'] if e['directory'] == directory.name)
        condition = next(c for c in subset['conditions'] if c['id'] == entry['condition_id'])
        require(condition['id'] in allowed and condition == allowed[condition['id']], 'BC condition drift')
        for side in ('p1', 'p2'):
            team = next(t for t in manifest['teams'] if t['id'] == condition[side]['team'])
            require(sha(directory / 'teams' / f'{side}.txt') == team['sha256'], 'BC team drift')
        audit, observations, sources = read_episode(directory, condition, schema=schema)
        rows = iter_bc_rows(audit, observations, json_lines(directory / 'decisions.jsonl'), adapter)
        # Rejected attempts may be preserved on disk but cannot silently replace the accepted retry.
        for row in rows:
            key = (condition['id'], row['player'], row['decision_id'])
            require(key not in seen, 'Duplicate BC sample/condition attempt')
            seen.add(key)
            row['condition_id'] = condition['id']
            # Scope guards reference validity but is not embedded. Give a fixed data
            # artifact the same local scope on re-export from identical source logs.
            row['input']['scope'] = digest(dict(condition_id=condition['id'], player=row['player'],
                                               decision_id=row['decision_id'], sources=sources))
            sink(row);count += 1
        dataset['sources'].append(dict(directory=str(directory.resolve()), condition_id=condition['id'],
                                      normal_completion=audit['normal_completion'], quarantined=audit['quarantined'], sha256=sources))
    require(count, 'No eligible BC samples')
    return dataset


def export_bc(manifest, directories, split, *, schema=None):
    rows=[]
    dataset=stream_bc(manifest,directories,split,rows.append,schema=schema)
    dataset['rows']=rows
    dataset['sha256'] = digest(dataset)
    return dataset


def export_bc_shards(manifest,directories,split,target,*,schema=None,**options):
    from instinct.bc_storage import BCWriter
    schema=schema or InputSchema()
    writer=BCWriter(target,schema,**options)
    try:
        metadata=stream_bc(manifest,directories,split,writer.append,schema=schema)
        return writer.finish(metadata)
    finally:
        writer.close_shard()  # Failed publications stay unpublished for inspection.


def validate_dataset(dataset, schema, split, *, prepare=None):
    require(dataset['version'] == 'bc-data-1' and dataset['split'] == split, 'Dataset split/version mismatch')
    require(dataset['fingerprint'] == schema.fingerprint, 'Dataset input version mismatch')
    payload = {k: v for k, v in dataset.items() if k != 'sha256'}
    require(digest(payload) == dataset['sha256'], 'Dataset content hash mismatch')
    require(dataset['rows'], 'Empty dataset')
    source_ids = {s['condition_id'] for s in dataset['sources']}
    seen = set()
    for row in dataset['rows']:
        key = (row['condition_id'], row['player'], row['decision_id'])
        require(row['condition_id'] in source_ids and row['player'] in ('p1', 'p2') and key not in seen,
                'Invalid/duplicate dataset provenance')
        seen.add(key)
        sample = prepare(row['input']) if prepare else schema.deserialize(row['input'])
        require(type(row['action']) is int and 0 <= row['action'] < len(sample.commands) and len(sample.commands) >= 2,
                'Invalid dataset action or forced sample')
    return dataset


def rl_rows(audit, capture, condition, model_version):
    """Only learner choices from normally completed games; rejection stays a transition."""
    if not audit['normal_completion'] or audit['quarantined'] or audit['errors']:
        return []
    by_id = {r['decision_id']: r for r in capture}
    require(len(by_id) == len(capture), 'Duplicate model experience identity')
    result = []
    for d in audit['decisions']:
        if d['player'] != 'p1' or d['forced']:
            continue
        require(d['rl_eligible'] and d['status'] in ('accepted', 'rejected'), 'Invalid RL eligibility')
        row = copy.deepcopy(by_id.pop(d['decision_id']))
        require(row['model_version'] == model_version, 'Mixed collection versions')
        row.update(condition_id=condition['id'], decision_id=d['decision_id'], status=d['status'],
                   next_decision_id=d['next_decision_id'], retry_of=d.get('retry_of'),
                   reward={'win': 1.0, 'loss': -1.0, 'tie': 0.0}[d['outcome']])
        row['advantage'] = row['reward'] - row['old_value']
        result.append(row)
    require(not by_id, 'Unmatched captured learner decisions')
    return result
