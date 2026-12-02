"""Offline, prefix-bounded replay of one client's recorded public protocol.

No engine, network, opponent request stream or team files are used. The installed
poke-env message parser and original teacher are invoked without rewriting rules.
"""
from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass
import hashlib
import importlib.metadata
import inspect
import json
import logging
from pathlib import Path
import random

from poke_env.battle import Battle
from poke_env.player import Player, SimpleHeuristicsPlayer

from instinct.lifecycle import error_kind
from instinct.records import observation
from instinct.research import require, sha
from instinct.visibility import Knowledge, observation_errors


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def differences(left,right,path=''):
    if isinstance(left,dict) and isinstance(right,dict):
        result=[]
        for key in sorted(left.keys()|right.keys()):
            location=path+'/'+str(key)
            if key not in left or key not in right:
                result.append(dict(path=location,actual=left.get(key,'<missing>'),expected=right.get(key,'<missing>')))
            else:result.extend(differences(left[key],right[key],location))
        return result
    if isinstance(left,list) and isinstance(right,list) and len(left)==len(right):
        return [d for i,(a,b) in enumerate(zip(left,right)) for d in differences(a,b,path+'/'+str(i))]
    return [] if left==right else [dict(path=path,actual=left,expected=right)]


class OfflineTeacher(SimpleHeuristicsPlayer):
    """Disable transport/dispatch only; inherit the exact upstream choose_move."""
    def __init__(self,battle):
        # Deliberately do not call Player.__init__, which constructs a PSClient.
        self.battle=battle
        self._format='gen4ou'
        self._strict_battle_tracking=False

    async def _create_battle(self,*args): return self.battle
    async def _get_battle(self,*args): return self.battle
    async def _handle_battle_request(self,*args,**kwargs): pass


def call_original(teacher,battle,rng_state):
    """Return action/next private RNG without changing the caller's Python RNG."""
    outside=random.getstate()
    try:
        random.setstate(rng_state)
        result=SimpleHeuristicsPlayer.choose_move(teacher,battle)
        return str(result),random.getstate()
    finally:
        random.setstate(outside)


@dataclass
class ReplayedDecision:
    battle: Battle
    knowledge: Knowledge
    visible: dict
    row: dict
    teacher: OfflineTeacher
    action: str
    rng_before: tuple
    rng_after: tuple
    trace: list
    consumed_messages: int
    provenance_differences: list


class ObservationReplay:
    def __init__(self,directory,player):
        require(player in ('p1','p2'),'Invalid replay player')
        self.directory=Path(directory).resolve()
        self.player=player
        self.files={name:self.directory/name for name in (
            'config.resolved.json','observations.jsonl','decisions.jsonl',f'protocol-{player}.jsonl')}
        self.hashes={name:sha(path) for name,path in self.files.items()}
        settings=json.loads(self.files['config.resolved.json'].read_text(encoding='utf-8'))
        require(settings['battle']['format']=='gen4ou' and settings['players'][player]['ai']=='simple_heuristics',
                'Replay requires original gen4 teacher records')
        self.seed=settings['policy_seeds'][0][player]
        require(type(self.seed) is int,'Missing policy seed')
        # Historical manifests are evidence, never silently rewritten to current source.
        manifest_path=self.directory.parent/'research-manifest.json'
        manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        conditions=[g for g in manifest['schedule']['bc_development']
                    if [g['seeds']['engine']]==settings['engine_seeds']]
        require(len(conditions)==1 and self.seed==conditions[0]['seeds'][player+'_policy'],
                'Recorded teacher RNG seed differs from pinned development condition')
        versions=manifest['versions']
        self.visibility_sources=dict(historical=manifest['source_sha256'].get('instinct/visibility.py'),
                                     current=sha(Path(__file__).parent/'visibility.py'))
        self.visibility_version_differs=self.visibility_sources['historical']!=self.visibility_sources['current']
        require(versions['poke_env']==importlib.metadata.version('poke-env')=='0.16.1',
                'Replay parser/teacher package version differs')
        teacher_path=Path(inspect.getsourcefile(SimpleHeuristicsPlayer))
        require(sha(teacher_path)==versions['original_baselines_sha256'],'Original teacher implementation differs')
        self.files['../research-manifest.json']=manifest_path
        self.hashes['../research-manifest.json']=sha(manifest_path)
        self.observations=sorted([r for r in read_rows(self.files['observations.jsonl']) if r['player']==player],
                                 key=lambda r:r['sequence'])
        decisions=[r for r in read_rows(self.files['decisions.jsonl'])
                   if r['player']==player and r['kind'] in ('selected','forced')]
        self.decisions={r['decision_id']:r for r in decisions}
        require(len(self.decisions)==len(decisions),'Duplicate decision IDs')
        self.batches=[r for r in read_rows(self.files[f'protocol-{player}.jsonl']) if r['kind']=='battle_batch']
        require([r['sequence'] for r in self.batches]==sorted({r['sequence'] for r in self.batches}),
                'Duplicate or unordered protocol batches')
        require(len({r['decision_id'] for r in self.observations})==len(self.observations),'Duplicate observation IDs')

    def verify_files(self):
        require(all(sha(self.files[name])==value for name,value in self.hashes.items()),'Replay evidence changed')

    def replay(self,decision_id):
        return asyncio.run(self.replay_async(decision_id))

    async def replay_async(self,decision_id):
        self.verify_files()
        target=next((r for r in self.observations if r['decision_id']==decision_id),None)
        require(target is not None,'Unknown replay decision')
        cutoff=(target['batch_sequence'],target['message_index'])
        rows=[r for r in self.observations if r['sequence']<=target['sequence']]
        positions={(r['batch_sequence'],r['message_index']):r for r in rows}
        require(len(positions)==len(rows),'Multiple observations at one protocol position')
        prefix=[]
        for batch in self.batches:
            if batch['sequence']>cutoff[0]: break
            require(batch['player']==self.player and batch['battle_id']==target['battle_id'],'Replay room/player differs')
            for offset,message in enumerate(batch['messages'][1:],1):
                if (batch['sequence'],offset)>cutoff: break
                prefix.append((batch['sequence'],offset,copy.deepcopy(message)))
        require(prefix and prefix[-1][:2]==cutoff,'Target is not a recorded protocol prefix')
        role=target['observation']['player_role']
        username=next((msg[3] for _,_,msg in prefix if len(msg)>3 and msg[1]=='player' and msg[2]==role),None)
        require(username is not None,'Missing public player announcement')
        battle=Battle(target['battle_id'],username,logging.getLogger('instinct.offline-replay'),gen=4)
        teacher=OfflineTeacher(battle)
        known=Knowledge()
        rng=random.Random(self.seed).getstate()
        trace=[]
        provenance=[]
        status_origins={}
        result=None
        for consumed,(sequence,offset,msg) in enumerate(prefix,1):
            kind=msg[1] if len(msg)>1 else ''
            if kind in ('error','bigerror'):
                require(error_kind(msg)!='implementation_error','Implementation error in replay prefix')
                continue  # Same rule-rejection boundary as LifecyclePolicy; no upstream recovery.
            if kind=='request' and (len(msg)<3 or msg[2] in ('','null')): continue
            require(kind not in ('win','tie','showteam'),'Unsupported terminal/open-team-sheet in decision prefix')
            known.feed(msg,sequence,offset)
            status_origins[(sequence,offset)]={key:copy.deepcopy(mon['status'])
                for key,mon in known.mons.items() if 'status' in mon}
            await Player._handle_battle_message(teacher,[[f'>{battle.battle_tag}'],msg])
            row=positions.get((sequence,offset))
            if row is None: continue
            require(kind=='request' and json.loads(msg[2])==row['observation']['request'],'Decision/request mismatch')
            visible=observation(battle,known)
            changes=differences(visible,row['observation'])
            for change in changes:
                parts=change['path'].split('/')
                allowed=(len(parts)==5 and parts[1]=='opponent_team' and parts[3]=='status_evidence'
                         and parts[4] in ('turn','batch_sequence','message_index'))
                require(allowed and self.visibility_version_differs,
                        f'Replayed observation differs at {row["decision_id"]}: '+json.dumps(changes[:8],ensure_ascii=False))
                for source in (visible,row['observation']):
                    evidence=source['opponent_team'][parts[2]]['status_evidence']
                    position=(evidence['batch_sequence'],evidence['message_index'])
                    origin=status_origins.get(position,{}).get(parts[2])
                    require(position<=(sequence,offset) and origin is not None and
                            (origin['batch_sequence'],origin['message_index'])==position and
                            origin['turn']==evidence['turn'] and origin['value']==evidence['value'],
                            'Status provenance does not refer to matching prior public evidence')
                provenance.append(dict(decision_id=row['decision_id'],**change))
            require(not observation_errors(visible,known),'Public information boundary violation')
            decision=self.decisions.get(row['decision_id'])
            require(decision is not None,'Missing original decision')
            before=rng
            if decision['kind']=='forced':
                require(len(battle.valid_orders)==1,'Recorded forced decision has multiple candidates')
                action=str(battle.valid_orders[0])
            else:
                require(len(battle.valid_orders)>=2,'Original policy called on forced input')
                action,rng=call_original(teacher,battle,rng)
            require(action==decision['action'],'Original teacher history/RNG action differs: '+row['decision_id'])
            require(observation(battle,known)==visible,'Original teacher changed visible input')
            trace.append(dict(decision_id=row['decision_id'],kind=decision['kind'],action=action,
                              rng_before=digest(before),rng_after=digest(rng),rng_consumed=before!=rng))
            if row['decision_id']==decision_id:
                result=ReplayedDecision(battle,known,visible,copy.deepcopy(row),teacher,action,before,rng,trace,consumed,provenance)
        require(result is not None and len(trace)==len(rows),'Unmatched observation in replay prefix')
        self.verify_files()
        return result


def canonical_model_input(schema,sample):
    """Alpha-rename the isolation UUID; all serialized record/ref fields remain."""
    payload=schema.serialize(sample)
    require(isinstance(payload['scope'],str) and bool(payload['scope']),'Missing sample isolation scope')
    payload['scope']='<per-decision-isolation>'
    return payload


def latency_sample_catalog(manifest,episodes,*,schema):
    """Select existing accepted BC-development decisions without running replay."""
    from instinct.learning_data import read_episode
    conditions={g['id']:g for g in manifest['schedule']['bc_development'] if g['repeat']==1}
    selected=[]
    occupied=set()
    for directory,condition_id in episodes:
        require(condition_id in conditions,'Not a repeat1 development teacher condition')
        condition=conditions[condition_id]
        audit,rows,sources=read_episode(Path(directory),condition,schema=schema)
        raw={(r['player'],r['decision_id']):r for r in read_rows(Path(directory)/'observations.jsonl')}
        accepted={(d['player'],d['decision_id']) for d in audit['decisions'] if d['bc_eligible']}
        for player,other in [('p1','p2'),('p2','p1')]:
            role=(condition[player]['team'],condition[other]['team'])
            require(role not in occupied,'Duplicate source battle for one latency role')
            occupied.add(role)
            available=[r for r in rows if r['player']==player and (player,r['decision_id']) in accepted]
            available.sort(key=lambda r:r['sequence'])
            indices=sorted({0,len(available)//2}) if available else []
            for index in indices:
                row=available[index]
                selected.append(dict(directory=str(Path(directory).resolve()),condition_id=condition_id,
                    player=player,role=list(role),decision_id=row['decision_id'],turn=row['turn'],
                    batch_sequence=row['batch_sequence'],message_index=row['message_index'],
                    candidate_count=len(row['observation']['legal_actions']),
                    observation_sha256=digest(raw[(player,row['decision_id'])]['observation']),
                    source_sha256=sources,
                    selected_index=index,eligible_decisions=len(available)))
    from instinct.research import SPLITS
    expected={(a,b) for a in SPLITS['development'] for b in SPLITS['development'] if a!=b}
    return dict(version='latency-sample-catalog-1',scope='existing_logs_only_not_timing_results',
        input_fingerprint=schema.fingerprint,
        samples=selected,actual_states=len(selected),maximum_states=24,covered_roles=len(occupied),
        missing_roles=[list(role) for role in sorted(expected-occupied)],
        reason_if_incomplete='Remaining adopted validation teacher battles have not been collected in these supplied logs')
