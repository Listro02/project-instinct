// Bounded engine mechanics fixtures. These are not research teams or performance trials.
const fs=require('fs'),path=require('path'),crypto=require('crypto'),cp=require('child_process'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),config=JSON.parse(fs.readFileSync(path.join(root,'config/showdown.json'),'utf8'));
const server=path.resolve(root,config.directory),{Battle}=require(path.join(server,'dist/sim/battle.js'));
const sha=p=>crypto.createHash('sha256').update(fs.readFileSync(path.resolve(root,p))).digest('hex');
const revision=cp.execFileSync('git',['-c',`safe.directory=${server.replaceAll('\\','/')}`,'rev-parse','HEAD'],{cwd:server,encoding:'utf8'}).trim();
assert.equal(revision,config.revision);
function scenario(foeSpecies,foeAbility,foeMove){
 const b=new Battle({formatid:config.format,seed:[1,2,3,4]});
 try{
  const evs={hp:0,atk:0,def:0,spa:0,spd:0,spe:0};
  b.setPlayer('p1',{name:'mechanics_p1',team:[{species:'Clefable',ability:'Magic Guard',moves:['pound'],nature:'Hardy',evs}]});
  b.setPlayer('p2',{name:'mechanics_p2',team:[{species:foeSpecies,ability:foeAbility,moves:[foeMove],nature:'Hardy',evs}]});
  const user=b.p1.active[0],foe=b.p2.active[0];
  user.moveSlots.forEach(m=>m.pp=0);b.makeRequest('move');
  const before={own_hp:user.hp,own_max_hp:user.baseMaxhp,foe_hp:foe.hp,foe_max_hp:foe.maxhp,owned_pp:user.moveSlots.map(m=>m.pp)};
  assert(b.choose('p1','move struggle'));assert(b.choose('p2',`move ${foeMove}`));
  const after={own_hp:user.hp,foe_hp:foe.hp,owned_pp:user.moveSlots.map(m=>m.pp),substitute_hp:foe.volatiles.substitute?.hp??null};
  return {fixture_only:true,foeSpecies,foeAbility,foeMove,before,after,
   own_hp_loss:before.own_hp-after.own_hp,foe_hp_loss:before.foe_hp-after.foe_hp,
   expected_nominal_recoil:Math.max(1,Math.floor(before.own_max_hp/4)),log:b.log.filter(x=>!x.startsWith('|t:|'))};
 }finally{b.destroy();}
}
const cases={ghost:scenario('Gengar','Levitate','spite'),protect:scenario('Gengar','Levitate','protect'),
 substitute:scenario('Gengar','Levitate','substitute'),pressure:scenario('Dusknoir','Pressure','spite')};
const checks={
 engine_revision_matches_pin:revision===config.revision,
 typeless_attack_damages_ghost:cases.ghost.foe_hp_loss>0,
 direct_recoil_not_prevented_by_magic_guard:cases.ghost.own_hp_loss===cases.ghost.expected_nominal_recoil,
 recoil_is_max_hp_based_not_damage_based:cases.ghost.own_hp_loss!==Math.round(cases.ghost.foe_hp_loss/4),
 gen4_floor_differs_from_generic_round:cases.ghost.before.own_max_hp%4===3&&cases.ghost.own_hp_loss===Math.floor(cases.ghost.before.own_max_hp/4)&&cases.ghost.own_hp_loss!==Math.round(cases.ghost.before.own_max_hp/4),
 protect_blocks_hit_and_recoil:cases.protect.foe_hp_loss===0&&cases.protect.own_hp_loss===0&&cases.protect.log.some(x=>x.includes('|-activate|p2a: Gengar|Protect')),
 substitute_damage_still_triggers_recoil:cases.substitute.own_hp_loss===cases.substitute.expected_nominal_recoil&&cases.substitute.log.some(x=>x.includes('Substitute')),
 pressure_does_not_create_or_consume_owned_struggle_pp:cases.pressure.own_hp_loss===cases.pressure.expected_nominal_recoil&&cases.pressure.before.owned_pp.every(x=>x===0)&&cases.pressure.after.owned_pp.every(x=>x===0),
};
for(const [name,passed]of Object.entries(checks))assert(passed,`${name}: ${JSON.stringify(cases)}`);
const sources=['data/moves.ts','data/mods/gen4/moves.ts','data/mods/gen4/scripts.ts','sim/battle-actions.ts','sim/pokemon.ts','sim/battle.ts','sim/side.ts',
 'dist/data/moves.js','dist/data/mods/gen4/moves.js','dist/data/mods/gen4/scripts.js','dist/sim/battle-actions.js','dist/sim/pokemon.js','dist/sim/battle.js','dist/sim/side.js'];
const report={date:'2026-11-21',scope:'Four constructed one-turn engine fixtures; not study-team selection, frequency estimation, or policy performance',
 command:'node scripts/review-struggle-mechanics.cjs',provenance:{revision,format:config.format,seed:[1,2,3,4],node:process.version,
 script_sha256:sha(__filename),sources:Object.fromEntries(sources.map(p=>[p,sha(path.join(server,p))]))},checks,cases,
 not_tested:['Live client/server interaction','All possible interactions','Model inference/training','Teacher scoring']};
fs.writeFileSync(path.join(root,'docs/validation/2026-11-21-struggle-mechanics-review.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({checks:Object.keys(checks).length,passed:Object.values(checks).filter(Boolean).length,
 cases:Object.fromEntries(Object.entries(cases).map(([name,c])=>[name,{max_hp:c.before.own_max_hp,nominal_recoil:c.expected_nominal_recoil,own_hp_loss:c.own_hp_loss,foe_hp_loss:c.foe_hp_loss}]))},null,2));
