// Bounded in-memory request/choice probe. Private mutation constructs fixtures only.
// It is not a policy, training data generator, or combat performance experiment.
const fs=require('fs'),path=require('path'),crypto=require('crypto'),cp=require('child_process');
const root=path.resolve(__dirname,'..'),read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
const config=read('config/showdown.json'),inventory=read('docs/validation/2026-11-18-move-review.json');
const server=path.resolve(root,config.directory);
const {Battle}=require(path.join(server,'dist/sim/battle.js')),{Teams}=require(path.join(server,'dist/sim/teams.js'));
const hash=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const revision=cp.execFileSync('git',['-c',`safe.directory=${server.replaceAll('\\','/')}`,'rev-parse','HEAD'],{cwd:server,encoding:'utf8'}).trim();
if(revision!==config.revision)throw Error('Engine revision mismatch');
const teamPath=inventory.teams[0].team_file;
function scene(noMoves=false,noBench=false){
 const battle=new Battle({formatid:config.format,seed:[1,2,3,4]});
 try{
  const team=()=>Teams.import(fs.readFileSync(path.join(root,teamPath),'utf8'));
  battle.setPlayer('p1',{name:'probe_p1',team:team()});battle.setPlayer('p2',{name:'probe_p2',team:team()});
  const mon=battle.p1.active[0];
  if(noMoves)mon.moveSlots.forEach(m=>m.pp=0);
  if(noBench){for(const member of battle.p1.pokemon)if(member!==mon){member.hp=0;member.fainted=true;}battle.p1.pokemonLeft=1;}
  battle.makeRequest('move');
  const request=JSON.parse(JSON.stringify(battle.p1.activeRequest));
  const accepted=battle.p1.chooseMove('struggle');
  return {request,original_owned_moves:mon.moveSlots.map(m=>m.id),
   explicit_struggle_accepted:accepted,engine_registered_move:battle.p1.choice.actions[0]?.moveid||null,
   engine_choice_error:battle.p1.choice.error||null};
 }finally{battle.destroy();}
}
const cases={normal:scene(),struggle_with_switches:scene(true),struggle_only:scene(true,true)};
const checks={
 normal_does_not_offer_struggle:cases.normal.request.active[0].moves.every(m=>m.id!=='struggle'),
 normal_rejects_explicit_struggle:cases.normal.explicit_struggle_accepted===false,
 fallback_request_has_only_struggle:cases.struggle_with_switches.request.active[0].moves.length===1&&cases.struggle_with_switches.request.active[0].moves[0].id==='struggle',
 fallback_is_not_learned_move:!cases.struggle_with_switches.original_owned_moves.includes('struggle'),
 fallback_engine_accepts_struggle:cases.struggle_with_switches.explicit_struggle_accepted===true&&cases.struggle_with_switches.engine_registered_move==='struggle',
 five_switch_targets_remain:cases.struggle_with_switches.request.side.pokemon.filter(p=>!p.active&&!p.condition.endsWith('fnt')).length===5,
 no_bench_targets_when_fainted:cases.struggle_only.request.side.pokemon.filter(p=>!p.active&&!p.condition.endsWith('fnt')).length===0,
 request_does_not_claim_usable_pp:!Object.hasOwn(cases.struggle_with_switches.request.active[0].moves[0],'pp'),
};
if(Object.values(checks).some(x=>!x))throw Error(JSON.stringify(checks));
const fixture='work/action-review/2026-11-21-struggle-requests.json';
fs.mkdirSync(path.dirname(path.join(root,fixture)),{recursive:true});
const data={schema_version:1,date:'2026-11-21',scope:'In-memory request fixtures; no battle turn choices by both players, training, or model inference',
 provenance:{revision,format:config.format,seed:[1,2,3,4],script_sha256:hash(__filename),team:{path:teamPath,sha256:hash(path.join(root,teamPath))}},
 checks,cases};
fs.writeFileSync(path.join(root,fixture),JSON.stringify(data,null,2)+'\n');
console.log(JSON.stringify({fixture,passed:Object.values(checks).filter(Boolean).length,total:Object.keys(checks).length,
 request_moves:cases.struggle_with_switches.request.active[0].moves,engine_registered_move:cases.struggle_with_switches.engine_registered_move},null,2));
