"""Audited final-only team delivery correction; original research sources stay intact."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

from poke_env.teambuilder import ConstantTeambuilder

from instinct.final_transport import FinalTransport
from instinct.research import ROOT, require, sha
from instinct.research_run import atomic_json
from instinct.server import SERVER

VERSION = 'final-team-delivery-1'


def packed_sha(text):
    return hashlib.sha256(ConstantTeambuilder(text).yield_team().encode()).hexdigest()


def validate_wire_teams(teams):
    """Validate the actual poke-env packed submission, not a different text importer."""
    rows = [dict(id=key, packed=ConstantTeambuilder(text).yield_team()) for key,text in teams.items()]
    code = """
const fs=require('fs');
const {Teams,TeamValidator,Dex}=require('./dist/sim');
const rows=JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify(rows.map(row=>{
 const sets=Teams.unpack(row.packed);
 const errors=TeamValidator.get('gen4ou').validateTeam(sets)||[];
 return {id:row.id,errors,hidden_power:sets.filter(s=>s.moves.some(m=>Dex.moves.get(m).id==='hiddenpower'))
   .map(s=>({species:s.species,ivs:s.ivs,...Dex.mod('gen4').getHiddenPower(s.ivs)}))};
})));
"""
    result = subprocess.run(['node','-e',code],cwd=SERVER,input=json.dumps(rows),
                            text=True,capture_output=True,encoding='utf-8',timeout=30,check=True)
    return json.loads(result.stdout)


def delivery_teams(plan):
    delivery = plan['team_delivery']
    require(delivery['version'] == VERSION, 'Unsupported delivery revision')
    teams={}
    for team in plan['manifest']['teams']:
        if team['split'] != 'final': continue
        source=ROOT/team['team_file']
        require(sha(source)==team['sha256'],'Original team changed')
        override=delivery['overrides'].get(team['id'])
        target=ROOT/override['path'] if override else source
        if override:
            require(override['source_sha256']==team['sha256'] and sha(target)==override['sha256'],
                    'Derived delivery source changed')
        text=target.read_text(encoding='utf-8-sig')
        require(packed_sha(text)==delivery['packed_sha256'][team['id']], 'Submitted packed team changed')
        teams[team['id']]=text
    require(len(teams)==4,'Expected four final teams')
    return teams


def apply_delivery(episode, plan):
    """Called before worker starts. Preserve both original and delivered bytes."""
    episode=Path(episode)
    require(not (episode/'team-delivery.json').exists(),'Existing delivery evidence requires review')
    settings=json.loads((episode/'config.resolved.json').read_text(encoding='utf-8'))
    manifest_teams={str((ROOT/t['team_file']).resolve()):t for t in plan['manifest']['teams']}
    evidence={}
    for side in ('p1','p2'):
        team=manifest_teams[str(Path(settings['players'][side]['team_file']).resolve())]
        path=episode/'teams'/f'{side}.txt'
        require(sha(path)==team['sha256'],'Copied original team differs')
        override=plan['team_delivery']['overrides'].get(team['id'])
        if override:
            source_copy=path.with_name(f'{side}.source.txt')
            require(not source_copy.exists(),'Existing delivery evidence requires review')
            source_copy.write_bytes(path.read_bytes())
            target=ROOT/override['path']
            require(sha(target)==override['sha256'],'Derived team changed')
            path.write_bytes(target.read_bytes())
        require(packed_sha(path.read_text(encoding='utf-8-sig'))==
                plan['team_delivery']['packed_sha256'][team['id']], 'Episode wire-format mismatch')
        evidence[side]=dict(team=team['id'],original_sha256=team['sha256'],delivered_sha256=sha(path),
                            packed_sha256=plan['team_delivery']['packed_sha256'][team['id']],
                            corrected=bool(override))
        settings['players'][side]['team_file']=str(path.resolve())
    settings['team_delivery_version']=VERSION
    atomic_json(episode/'team-delivery.json',dict(version=VERSION,players=evidence))
    atomic_json(episode/'config.resolved.json',settings)
    return evidence


class CorrectedTeamTransport(FinalTransport):
    def validate_plan(self,plan):
        if getattr(self,'validated_plan',None)==plan['sha256']:return
        teams=delivery_teams(plan)
        audit=validate_wire_teams(teams)
        require(all(not row['errors'] for row in audit),f'Packed final team rejected: {audit}')
        super().validate_plan(plan)

    def launch(self,episode,deadline):
        apply_delivery(episode,self.run.plan)
        return super().launch(episode,deadline)

    def combat(self,job,deadline_wall,plan):
        result=super().combat(job,deadline_wall,plan)
        result['team_delivery_version']=VERSION
        result['delivery_evidence']=[str(Path(a['directory'])/'team-delivery.json') for a in result['attempts']]
        return result
