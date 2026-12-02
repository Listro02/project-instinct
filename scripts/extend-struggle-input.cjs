// Versioned extension of the selected static input contract, not a complete live encoder.
// Keep v0.4 files intact. Names/IDs used for source lookup below are audit metadata only.
const fs=require('fs'),path=require('path'),crypto=require('crypto'),assert=require('node:assert/strict'),cp=require('child_process');
const root=path.resolve(__dirname,'..');
const read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
const hash=p=>crypto.createHash('sha256').update(fs.readFileSync(path.resolve(root,p))).digest('hex');
const write=(p,x)=>fs.writeFileSync(path.join(root,p),JSON.stringify(x,null,2)+'\n');
const oldPaths=['docs/input-contract-v0.4.json','docs/input-effects-schema-v0.4.json','docs/input-effect-definitions-v0.4.json'];
const [oldContract,oldSchema,oldDefinitions]=oldPaths.map(read);
const schema=structuredClone(oldSchema),contract=structuredClone(oldContract);
const stateId=n=>schema.field_state_ids.find(x=>x.value===n).id;
const category=(dictionary,name)=>{
 const item=schema.dictionaries[dictionary]?.find(x=>x.value===name);
 assert(item,`Undefined category ${dictionary}.${name}`);return item.id;
};
const field=(kind,name)=>schema.layouts[kind].findIndex(x=>x.name===name);
const known=value=>({value,state:stateId('KNOWN'),reasons:[0,0]});
const na=()=>({value:0,state:stateId('NOT_APPLICABLE'),reasons:[0,0]});
const unknown=reason=>({value:0,state:stateId('UNKNOWN'),reasons:schema.unknown_reason_order.map(x=>Number(x===reason))});
const ref=(kind,id)=>({namespace:category('reference_namespace',kind),id});
schema.schema_version='input-effects-0.5';
schema.status='selected_static_contract_with_generated_struggle; not_complete_live_encoder';
schema.previous_schema={path:oldPaths[1],sha256:hash(oldPaths[1])};
schema.scope=structuredClone(oldSchema.scope);
schema.extension_scope={owned_move_entries:83,generated_move_entries:1,generated_move_audit_ids:['struggle']};
schema.dictionaries.move_type.push({id:17,value:'TYPELESS',description:'알려진 무타입 공격. 미관측/비해당 또는 노말 타입과 다름'});
schema.dictionaries.hp_damage_route=[
 {id:0,value:'STANDARD_DAMAGE',description:'battle.damage 경로: 통상 피해 이벤트/방어 반응 적용'},
 {id:1,value:'DIRECT_DAMAGE',description:'battle.directDamage 경로: 통상 Damage 이벤트를 거치지 않는 직접 HP 피해'},
];
schema.dictionaries.operation.find(x=>x.value==='RECOIL').description='반동 HP 손실. 비율의 기준은 basis_ref/basis_measure로 구별';
schema.layouts.EFFECT.push({name:'hp_damage_route',type:'category',dictionary:'hp_damage_route',
 description:'HP의 DAMAGE/RECOIL/REPLACE 손실 경로. HEAL/HP_COST/FAINT 및 비HP 효과는 비해당'});
schema.mechanisms.HP.fields.push('hp_damage_route');
schema.mechanisms.HP.allowed_fields.push('hp_damage_route');
schema.required_fields_by_operation.HP={...schema.required_fields_by_operation.HP,
 DAMAGE:['hp_damage_route'],RECOIL:['hp_damage_route'],REPLACE:['hp_damage_route']};
schema.hp_damage_route_applicability={effect_kind:'HP',operations:['DAMAGE','RECOIL','REPLACE'],
 other_operations:'NOT_APPLICABLE',not_a_new_effect_kind:true};
schema.generated_move_binding={struggle:{move_type:'TYPELESS',own_current_pp:'NOT_APPLICABLE',own_max_pp:'NOT_APPLICABLE',
 original_owned_slot:'NOT_APPLICABLE; audit_mapping_only',pp_consumption:0,
 pressure:'No owned PP payer exists; PRESSURE_TARGET_PATH must require an actual PP-paying move slot.',
 nominal_hp_amount:'max(1, Math.floor(known_user_base_max_hp / 4)) / 100',
 recoil_guard:'actual move damage is positive, including damage to a substitute; not unconditional on use',
 rounding:'exact pinned formula in preprocessing/audit; no extra rounding DSL'}};

contract.schema_version='input-contract-0.5';contract.date='2026-11-21';
contract.previous_contract={path:oldPaths[0],sha256:hash(oldPaths[0])};
contract.status='selected_static_contract_with_generated_struggle; full_runtime_schema_pending';
Object.assign(contract.dictionaries,structuredClone(schema.dictionaries));
contract.record_layouts=structuredClone(schema.layouts);
contract.field_groups.effect_payload.push('hp_damage_route');
contract.generated_move_binding=structuredClone(schema.generated_move_binding);
contract.extension_scope=structuredClone(schema.extension_scope);
contract.accepted.base_pp_cost+='; generated Struggle has zero actual PP consumption and no owned PP slot';
contract.freeze.encoder_implemented=false;

// Encode only already-selected logical E/C/R fields; no new generic rules interpreter.
function encodeRow(node){
 const kind=node.kind;
 const resolve=value=>{
  if(value==='THIS_MOVE')return ref('MOVE',0);
  const [name,id]=value.split(':');assert(/^\d+$/.test(id),'Invalid local ref');return ref(name,Number(id));
 };
 const values=[],states=[],reasons=[];
 for(const spec of schema.layouts[kind]){
  const raw=node.fields[spec.name];let encoded=na();
  if(raw?.unknown)encoded=unknown(raw.unknown);
  else if(raw!==undefined&&raw!==null){
   if(spec.type==='category')encoded=known(category(spec.dictionary,raw));
   else if(spec.type==='reference')encoded=known(resolve(raw));
   else {
    const divisor=spec.divisor==='by_effect_kind'?schema.mechanisms[node.fields.effect_kind].numeric.divisor:
     spec.divisor==='by_property'?schema.predicates[node.fields.property].divisor:spec.divisor;
    assert(Number.isFinite(divisor)&&divisor>0);
    encoded=known(spec.type==='vector'?raw.map(v=>v/divisor):raw/divisor);
   }
  }else if(spec.type==='vector')encoded.value=spec.columns.map(()=>0);
  values.push(encoded.value);states.push(encoded.state);reasons.push(encoded.reasons);
 }
 return {record_kind:contract.dictionaries.record_kind.find(x=>x.value===kind).id,self_ref:resolve(node.key),owner_ref:resolve(node.owner),values,states,reasons};
}
function extendFragment(original){
 const out=structuredClone(original);
 for(const row of out.records){
  if(row.record_kind!==contract.dictionaries.record_kind.find(x=>x.value==='EFFECT').id)continue;
  const logical=out.logical_for_audit.find(n=>n.key===`EFFECT:${row.self_ref.id}`);
  assert(logical,'Missing logical row');const f=logical.fields;
  const applicable=f.effect_kind==='HP'&&['DAMAGE','RECOIL','REPLACE'].includes(f.operation);
  const added=applicable?known(category('hp_damage_route','STANDARD_DAMAGE')):na();
  row.values.push(added.value);row.states.push(added.state);row.reasons.push(added.reasons);
  if(applicable)f.hp_damage_route='STANDARD_DAMAGE';
 }
 return out;
}
const struggleNodes=[
 {kind:'EFFECT',key:'EFFECT:0',owner:'THIS_MOVE',fields:{effect_kind:'HP',operation:'RECOIL',source_ref:'ENTITY:0',target_ref:'ENTITY:0',
  target_scope:'USER',trigger:'PRIMARY',timing:'AFTER_DAMAGE_PATH',lifecycle_phase:'APPLICATION',nominal_probability:1,
  condition_ref:'CONDITION:0',hp_effect_kind:'RECOIL',basis_ref:'USER',basis_measure:'MAX_HP',ratio_rule:'FIXED_RATIO',ratio:0.25,
  nominal_hp_amount:{unknown:'missing_required_observation'},hp_damage_route:'DIRECT_DAMAGE'}},
 {kind:'EFFECT',key:'EFFECT:1',owner:'THIS_MOVE',fields:{effect_kind:'PP_COST',operation:'SET',source_ref:'ENTITY:0',target_ref:'THIS_MOVE',
  target_scope:'RELATED_MOVE',trigger:'BASE_PP_CONSUMPTION',timing:'AT_EVENT',lifecycle_phase:'APPLICATION',numeric_value:0}},
 {kind:'CONDITION',key:'CONDITION:0',owner:'THIS_MOVE',fields:{condition_kind:'ATOM',subject_role:'EVENT_MOVE',subject_ref:'THIS_MOVE',
  property:'ACTUAL_DAMAGE_POSITIVE',comparator:'EQ',expected_numeric:1}},
];
const struggle={audit_id:'struggle',source_for_audit:{origin:'pinned engine fallback request; not an original owned move slot'},
 fragment_only:true,external_binding_policy:'ENTITY:0=user, MOVE:0=request-generated Struggle, ACTION:0=its candidate; rebind all refs when composing candidates',
 this_move_local_slot:null,required_external_refs:[ref('ENTITY',0),ref('MOVE',0),ref('ACTION',0)],sets:[],
 records:struggleNodes.map(encodeRow),position_map_for_audit:{'EFFECT:0':0,'EFFECT:1':1,'CONDITION:0':2},
 logical_for_audit:struggleNodes,
 omissions_for_audit:['Unselected source flags remain omitted under the existing three-flag policy.',
 'The positive-damage condition is a rule, not advance knowledge of a hit or future damage.'],
 coverage:[{source:'struggleRecoil',locations:['EFFECT:0','CONDITION:0']},{source:'no_owned_pp_slot',locations:['EFFECT:1']}]};

function moveAttributes(){
 const cat=(dict,name)=>known(contract.dictionaries[dict].find(x=>x.value===name)?.id??assert.fail(`Undefined ${dict}.${name}`));
 const result=Object.fromEntries([...contract.field_groups.move_categorical,...contract.field_groups.move_numeric].map(n=>[n,na()]));
 Object.assign(result,{move_type:cat('move_type','TYPELESS'),category:cat('category','PHYSICAL'),damage_mode:cat('damage_mode','NORMAL_FORMULA'),
  power_rule:cat('power_rule','FIXED'),accuracy_mode:cat('accuracy_mode','BYPASS_STANDARD_CHECK'),move_target:cat('move_target','randomNormal'),
  critical_mode:cat('critical_mode','NORMAL'),fixed_power:known(50/250),priority:known(0)});
 return result;
}
// This bounded adapter consumes only the player's public request, not engine-private state.
function bindStruggle(request){
 assert(request.active?.length===1,'Requires a singles action request');
 assert(!request.wait&&!request.forceSwitch?.some(Boolean),'Not a regular move request');
 const requested=request.active[0].moves;
 assert(requested?.length===1&&requested[0].id==='struggle'&&!requested[0].disabled,'Struggle must be offered by the request');
 const active=request.side?.pokemon?.filter(x=>x.active);assert(active?.length===1,'Exactly one own active Pokemon required');
 assert(!active[0].moves.includes('struggle'),'Generated move must not be an owned slot');
 const hp=active[0].condition.match(/^\d+\/(\d+)(?:\s|$)/);assert(hp,'Own exact maximum HP required');
 const maxHP=Number(hp[1]);assert(Number.isSafeInteger(maxHP)&&maxHP>0,'Invalid own max HP');
 const fragment=structuredClone(struggle),row=fragment.records[0],index=field('EFFECT','nominal_hp_amount');
 const raw=Math.max(1,Math.floor(maxHP/4));
 row.values[index]=raw/100;row.states[index]=stateId('KNOWN');row.reasons[index]=[0,0];
 fragment.logical_for_audit[0].fields.nominal_hp_amount=raw;
 return {move_attributes:moveAttributes(),flags:{columns:contract.accepted.move_flags,values:[1,0,1],states:[0,0,0],reasons:[[0,0],[0,0],[0,0]]},
  fragment,mapping_for_audit:{original_owned_slot:null,request_move_index:0,action_ref:ref('ACTION',0),move_ref:ref('MOVE',0),order:'/choose move struggle'},
  public_derivation_for_audit:{own_max_hp:maxHP,nominal_recoil_hp:raw,normalization_divisor:100}};
}
function validateFragment(g){
 const key=r=>`${r.namespace}:${r.id}`,registry=new Set([...g.required_external_refs,...g.sets].map(key));
 for(const r of g.records){assert(!registry.has(key(r.self_ref)),'Duplicate ref');registry.add(key(r.self_ref));}
 for(const row of g.records){
  const kind=contract.dictionaries.record_kind.find(x=>x.id===row.record_kind)?.value,layout=schema.layouts[kind];assert(layout,'Unsupported kind');
  assert.equal(row.self_ref.namespace,category('reference_namespace',kind));assert(registry.has(key(row.owner_ref)),'Dangling owner');
  assert.equal(row.values.length,layout.length);assert.equal(row.states.length,layout.length);assert.equal(row.reasons.length,layout.length);
  layout.forEach((f,i)=>{
   const v=row.values[i],s=row.states[i],why=row.reasons[i];assert([0,1,2].includes(s));
   assert.equal(why.length,2);assert(why.every(x=>x===0||x===1));
   if(s===1){assert(why.some(Boolean));assert.deepEqual(v,f.type==='vector'?f.columns.map(()=>0):0);return;}
   assert.deepEqual(why,[0,0]);
   if(s===2){assert.deepEqual(v,f.type==='vector'?f.columns.map(()=>0):0);return;}
   if(f.type==='category')assert(schema.dictionaries[f.dictionary].some(x=>x.id===v),'Invalid category ID');
   else if(f.type==='reference')assert(registry.has(key(v)),'Dangling reference');
   else if(f.type==='vector'){assert.equal(v.length,f.columns.length);assert(v.every(Number.isFinite));}
   else assert(Number.isFinite(v));
  });
  if(kind==='EFFECT'){
   const get=n=>row.values[field(kind,n)],kindName=schema.dictionaries.effect_kind.find(x=>x.id===get('effect_kind')).value;
   const op=schema.dictionaries.operation.find(x=>x.id===get('operation')).value;
   assert(schema.mechanisms[kindName].operations.includes(op),'Wrong effect operation');
   for(const n of schema.required_fields_by_operation[kindName]?.[op]||[])assert.notEqual(row.states[field(kind,n)],2,`Missing ${n}`);
   const routeApplicable=kindName==='HP'&&['DAMAGE','RECOIL','REPLACE'].includes(op);
   assert.equal(row.states[field(kind,'hp_damage_route')],routeApplicable?0:2,'Wrong damage route applicability');
  }
 }
}
function main(){
 const snapshots=Object.fromEntries(oldPaths.map(p=>[p,hash(p)]));
 const definitions={schema_version:schema.schema_version,schema_sha256:null,scope:oldDefinitions.scope,
  extension_scope:schema.extension_scope,moves:oldDefinitions.moves.map(extendFragment),
  generated_moves:[struggle],reactions:oldDefinitions.reactions.map(extendFragment),composite_examples:oldDefinitions.composite_examples.map(extendFragment)};
 const checks={},check=(name,fn)=>{fn();checks[name]=true;};
 check('all_83_owned_moves_and_21_reactions_preserved',()=>{assert.equal(definitions.moves.length,83);assert.equal(definitions.reactions.length,21);
  for(const group of ['moves','reactions','composite_examples'])oldDefinitions[group].forEach((old,i)=>{
   const current=definitions[group][i];assert.equal(current.audit_id,old.audit_id);
   assert.deepEqual(current.records.map(r=>({...r,values:r.values.slice(0,oldSchema.layouts[contract.dictionaries.record_kind.find(x=>x.id===r.record_kind).value].length),
    states:r.states.slice(0,oldSchema.layouts[contract.dictionaries.record_kind.find(x=>x.id===r.record_kind).value].length),
    reasons:r.reasons.slice(0,oldSchema.layouts[contract.dictionaries.record_kind.find(x=>x.id===r.record_kind).value].length)})),old.records);
  });});
 check('prior_category_ids_and_field_order_preserved',()=>{
  for(const [name,entries]of Object.entries(oldSchema.dictionaries))assert.deepEqual(schema.dictionaries[name].slice(0,entries.length).map(x=>[x.id,x.value]),entries.map(x=>[x.id,x.value]));
  for(const kind of Object.keys(oldSchema.layouts))assert.deepEqual(schema.layouts[kind].slice(0,oldSchema.layouts[kind].length),oldSchema.layouts[kind]);
 });
 const all=[...definitions.moves,...definitions.reactions,...definitions.generated_moves,...definitions.composite_examples];
 check('all_fragment_layouts_states_categories_and_references_valid',()=>all.forEach(validateFragment));
 const fixture=read('work/action-review/2026-11-21-struggle-requests.json');
 const engine=read('config/showdown.json');assert.equal(fixture.provenance.revision,engine.revision);
 const server=path.resolve(root,engine.directory),{Dex}=require(path.join(server,'dist/sim/dex.js'));
 const revision=cp.execFileSync('git',['-c',`safe.directory=${server.replaceAll('\\','/')}`,'rev-parse','HEAD'],{cwd:server,encoding:'utf8'}).trim();
 const dex=Dex.forFormat(engine.format),move=dex.moves.get('struggle'),active=dex.getActiveMove('struggle');
 check('pinned_gen4_definition_matches_registered_attributes',()=>{
  assert.equal(revision,engine.revision);assert.equal(engine.format,'gen4ou');
  assert.deepEqual([move.basePower,move.category,move.accuracy,move.priority,move.target,move.struggleRecoil],[50,'Physical',true,0,'randomNormal',true]);
  assert.deepEqual([!!move.flags.protect,!!move.flags.bypasssub,!!move.flags.contact],[true,false,true]);
  move.onModifyMove.call({},active);assert.equal(active.type,'???');
 });
 const example=bindStruggle(fixture.cases.struggle_with_switches.request);
 check('real_fallback_request_binds_to_same_MOVE_pipeline',()=>{validateFragment(example.fragment);assert.equal(example.mapping_for_audit.order,'/choose move struggle');});
 check('pp_metadata_not_copied_as_usable_pp',()=>{for(const n of ['own_current_pp','own_max_pp'])assert.deepEqual(example.move_attributes[n],na());
  assert.equal(example.fragment.records[1].values[field('EFFECT','numeric_value')],0);assert.equal(example.fragment.records[1].states[field('EFFECT','numeric_value')],0);});
 check('known_typeless_and_bypassed_accuracy_are_not_unknown',()=>{assert.equal(example.move_attributes.move_type.value,17);assert.equal(example.move_attributes.move_type.state,0);
  assert.equal(example.move_attributes.accuracy_mode.value,0);assert.equal(example.move_attributes.accuracy_mode.state,0);assert.deepEqual(example.move_attributes.nominal_accuracy,na());});
 check('positive_damage_guard_not_future_damage_input',()=>{assert.equal(struggle.logical_for_audit[2].fields.property,'ACTUAL_DAMAGE_POSITIVE');assert.equal(struggle.logical_for_audit[2].fields.expected_numeric,1);});
 check('max_hp_direct_recoil_distinguished_from_brave_bird',()=>{const b=definitions.moves.find(x=>x.audit_id==='bravebird').logical_for_audit[0].fields,s=struggle.logical_for_audit[0].fields;
  assert.equal(b.basis_measure,'ACTUAL_DAMAGE_HP');assert.equal(b.hp_damage_route,'STANDARD_DAMAGE');assert.equal(s.basis_measure,'MAX_HP');assert.equal(s.hp_damage_route,'DIRECT_DAMAGE');assert.equal(s.ratio,0.25);});
 check('nominal_recoil_uses_public_max_hp_and_rounding_without_clipping',()=>{
  for(const maxHP of [1,2,3,100,331,383,462]){const r=structuredClone(fixture.cases.struggle_with_switches.request);r.side.pokemon.find(x=>x.active).condition=`1/${maxHP}`;
   const e=bindStruggle(r);assert.equal(e.public_derivation_for_audit.nominal_recoil_hp,Math.max(1,Math.floor(maxHP/4)));assert.equal(e.fragment.records[0].values[field('EFFECT','nominal_hp_amount')],Math.max(1,Math.floor(maxHP/4))/100);}
 });
 check('normal_and_wait_requests_do_not_create_struggle',()=>{assert.throws(()=>bindStruggle(fixture.cases.normal.request));assert.throws(()=>bindStruggle({...fixture.cases.struggle_only.request,wait:true}));});
 check('single_candidate_uses_identical_attributes',()=>assert.deepEqual(bindStruggle(fixture.cases.struggle_only.request).move_attributes,example.move_attributes));
 check('invalid_category_and_dangling_reference_fail',()=>{const bad=structuredClone(struggle);bad.records[0].values[field('EFFECT','hp_damage_route')]=999;assert.throws(()=>validateFragment(bad));
  const dangling=structuredClone(struggle);dangling.records[0].values[field('EFFECT','target_ref')]={namespace:1,id:999};assert.throws(()=>validateFragment(dangling));});
 const schemaPath='docs/input-effects-schema-v0.5.json',definitionsPath='docs/input-effect-definitions-v0.5.json';
 write(schemaPath,schema);definitions.schema_sha256=hash(schemaPath);
 fs.writeFileSync(path.join(root,definitionsPath),JSON.stringify(definitions)+'\n');
 contract.effect_schema={path:schemaPath,sha256:hash(schemaPath)};write('docs/input-contract-v0.5.json',contract);
 check('historical_v04_artifacts_unchanged',()=>oldPaths.forEach(p=>assert.equal(hash(p),snapshots[p])));
 const report={date:'2026-11-21',scope:'Static v0.5 extension and bounded public-request adapter, not a full policy observation encoder or learning test',
  command:'node scripts/extend-struggle-input.cjs',checks,
  provenance:{script_sha256:hash(__filename),prior_artifacts:snapshots,engine_revision:engine.revision,
   outputs:Object.fromEntries(['docs/input-contract-v0.5.json',schemaPath,definitionsPath].map(p=>[p,hash(p)])),
   request_fixture:{path:'work/action-review/2026-11-21-struggle-requests.json',sha256:hash('work/action-review/2026-11-21-struggle-requests.json')}},
  counts:{owned_moves:83,generated_moves:1,reactions:21,effect_fields:schema.layouts.EFFECT.length,condition_fields:schema.layouts.CONDITION.length,relation_fields:schema.layouts.RELATION.length},
  example,not_tested:['Full observation matrix composition','Transformer inference/training','Teacher scoring special handling','Live client/server controller integration']};
 write('docs/validation/2026-11-21-struggle-input-review.json',report);
 console.log(JSON.stringify({checks:Object.keys(checks).length,passed:Object.values(checks).filter(Boolean).length,counts:report.counts,
  example:{move_type:example.move_attributes.move_type,fixed_power:example.move_attributes.fixed_power,
   own_current_pp:example.move_attributes.own_current_pp,...example.public_derivation_for_audit}},null,2));
}
if(require.main===module)main();
module.exports={bindStruggle,validateFragment,schema};
