// Focused consistency audit of the semantic contract, not a runtime encoder test.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const root = path.resolve(__dirname, '..');
const read = p => JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(path.join(root,p))).digest('hex');
const basePath='docs/input-contract-v0.2.json';
const previousReportPath='docs/validation/2026-11-20-input-final-review.json';
const integrationPath='docs/validation/2026-11-20-input-integration-review.json';
const preserved=[basePath,previousReportPath,integrationPath];
const before=Object.fromEntries(preserved.map(p=>[p,sha(p)]));
const base=read(basePath), previous=read(previousReportPath), integration=read(integrationPath);
const contract=structuredClone(base);
contract.schema_version='input-semantic-0.3';
contract.status='consistency_clarifications_applied; not_complete_runtime_schema';
contract.previous_contract={path:basePath,sha256:before[basePath]};
contract.field_groups.relation=['relation_kind','source_ref','target_ref','owner_ref'];
contract.field_groups.stat_payload=contract.field_groups.stat_payload.filter(f=>f!=='stat_operation');
contract.field_groups.status_payload=contract.field_groups.status_payload.filter(f=>f!=='status_operation');
contract.legacy_aliases_not_independent_model_fields={
  'relation.source_effect_ref':'relation.source_ref; only valid for an effect-to-effect relation',
  'relation.target_effect_ref':'relation.target_ref; only valid for an effect-to-effect relation',
  'stat_payload.stat_operation':'effect_common.operation',
  'status_payload.status_operation':'effect_common.operation',
  conflict_policy:'reject_conflicting_alias_and_canonical_values; never_silently_override',
};
contract.relation_endpoint_rules={
  encoding:'typed_local_reference; role from source_ref/target_ref retained',
  validation:'relation_kind determines allowed source/target namespaces; not arbitrary all-to-all permission',
  effect_dependency:'effect-to-effect relation requires EFFECT source and EFFECT target',
  other_relations:'use only registered owner/candidate/entity/move relations already selected in scope; complete relation dictionary pending',
};
const moveFields=base.field_groups.move_categorical;
for(const field of moveFields) {
  contract.dictionaries[field]=base.dictionaries[field].filter(x=>x.value!=='NOT_APPLICABLE').map((x,id)=>({id,value:x.value}));
}
contract.categorical_encoding.non_known_representation={value:0,state:'UNKNOWN or NOT_APPLICABLE',
  interpretation:'placeholder only; not the KNOWN category with id zero',
  normal_dictionary_contains_no_unknown_or_not_applicable_categories:true,
  field_projection_and_state_combination:'IV implementation detail; semantic distinction must be preserved'};
contract.reference_rules.record_backed_namespaces=['ENTITY','ACTION','MOVE','EFFECT','CONDITION','CURRENT_EFFECT'];
contract.reference_rules.non_record_namespaces=['SIDE','BATTLE_SLOT','SET'];
contract.reference_rules.address_rule='array positions apply to record-backed targets; non-record targets validate against the typed local target registry';
contract.reference_rules.non_record_input_rule='side/slot roles or known set membership must also be represented by existing content/relations; an external registry alone is not model input';
contract.reference_field_semantics={
  'source_ref/target_ref/owner_ref/argument_refs':'typed local object references in their declared record context',
  'hp_payload.basis_ref':'legacy name for a categorical basis role (USER, EFFECT_RECIPIENT, LINKED_DAMAGE_EVENT, etc.); not itself a local object id',
  'hp_payload.basis_measure':'categorical quantity such as MAX_HP or ACTUAL_DAMAGE_HP',
};
const checks={}, fixtures=[];
const check=(name,pass)=>{checks[name]=Boolean(pass);};
const fixture=(name,pass)=>{fixtures.push({name,pass:Boolean(pass)});};
check('previous_report_contract_hash_valid',previous.provenance.contract.path===basePath&&previous.provenance.contract.sha256===before[basePath]);
check('all_previously_recorded_checks_pass',Object.values(previous.checks).every(Boolean));
check('adopted_units_unchanged',JSON.stringify(base.accepted.normalization_divisors)===JSON.stringify(contract.accepted.normalization_divisors));
check('numeric_modifier_bindings_unchanged',JSON.stringify(base.modifier_bindings)===JSON.stringify(contract.modifier_bindings));
check('group_order_flags_and_state_masks_unchanged',JSON.stringify(base.group_order)===JSON.stringify(contract.group_order)&&JSON.stringify(base.selected_column_order)===JSON.stringify(contract.selected_column_order)&&JSON.stringify(base.accepted.masks_are_distinct)===JSON.stringify(contract.accepted.masks_are_distinct));
check('generic_relation_endpoints_declared',contract.field_groups.relation.includes('source_ref')&&contract.field_groups.relation.includes('target_ref')&&!contract.field_groups.relation.includes('source_effect_ref'));
check('operation_has_single_canonical_field',contract.field_groups.effect_common.includes('operation')&&!contract.field_groups.stat_payload.includes('stat_operation')&&!contract.field_groups.status_payload.includes('status_operation'));
check('state_dictionary_retains_not_applicable',contract.dictionaries.value_state.some(x=>x.value==='NOT_APPLICABLE'));
check('category_dictionaries_have_no_state_sentinels',moveFields.every(f=>contract.dictionaries[f].every(x=>!['NOT_APPLICABLE','UNKNOWN'].includes(x.value))));
check('all_dictionary_ids_unique_and_dense',Object.values(contract.dictionaries).every(xs=>xs.every((x,i)=>x.id===i)&&new Set(xs.map(x=>x.value)).size===xs.length));
function category(field,raw) {
  if(raw==='NOT_APPLICABLE') return {value:0,state:'NOT_APPLICABLE',reasons:[0,0]};
  const item=contract.dictionaries[field].find(x=>x.value===raw);
  if(!item) throw new Error(`Unsupported ${field}:${raw}`);
  return {value:item.id,state:'KNOWN',reasons:[0,0]};
}
const samples=integration.coverage.map(m=>({id_for_audit_only:m.id_for_audit_only,
  categories:Object.fromEntries(moveFields.map(f=>[f,category(f,m.attributes_review[f])]))}));
check('all_83_attribute_samples_encode_without_new_categories',samples.length===83&&samples.every(m=>moveFields.every(f=>m.categories[f])));
const display=(field,v)=>v.state==='KNOWN'?contract.dictionaries[field].find(x=>x.id===v.value)?.value:null;
fixture('known_category_zero_preserves_value',display('move_type',category('move_type','BUG'))==='BUG');
fixture('not_applicable_zero_is_not_bug',display('move_type',category('move_type','NOT_APPLICABLE'))===null);
fixture('fixed_damage_absence_is_state_not_category',category('fixed_damage_rule','NOT_APPLICABLE').state==='NOT_APPLICABLE'&&contract.dictionaries.fixed_damage_rule.every(x=>x.value!=='NOT_APPLICABLE'));
const throws=fn=>{try{fn();return false;}catch{return true;}};
fixture('unsupported_category_still_fails',throws(()=>category('move_type','NEW_UNREGISTERED_TYPE')));
function canonicalOperation(op,alias) {if(op!==undefined&&alias!==undefined&&op!==alias)throw Error('Conflicting operation');return op??alias;}
fixture('same_operation_alias_consistent',canonicalOperation('ADD_STAGES','ADD_STAGES')==='ADD_STAGES');
fixture('contradictory_stat_operations_rejected',throws(()=>canonicalOperation('RESET_STAGES','ADD_STAGES')));
fixture('contradictory_status_operations_rejected',throws(()=>canonicalOperation('CURE','APPLY')));
const endpoints=(relationKind,s,t)=>relationKind==='EFFECT_DEPENDENCY'?s==='EFFECT'&&t==='EFFECT':false;
fixture('effect_dependency_accepts_effect_endpoints',endpoints('EFFECT_DEPENDENCY','EFFECT','EFFECT'));
fixture('effect_dependency_rejects_entity_endpoint',!endpoints('EFFECT_DEPENDENCY','ENTITY','EFFECT'));
fixture('generic_source_field_not_effect_only',contract.field_groups.relation.includes('source_ref')&&!contract.field_groups.relation.includes('source_effect_ref'));
check('new_consistency_fixtures_pass',fixtures.every(x=>x.pass));
check('full_schema_and_runtime_still_explicitly_unfinished',contract.freeze.complete_runtime_contract===false&&contract.freeze.encoder_implemented===false&&contract.pending_runtime_schema.includes('complete_effect_condition_relation_dictionaries_and_argument_layouts'));
check('previous_snapshots_unchanged',preserved.every(p=>sha(p)===before[p]));
if(Object.values(checks).some(x=>!x)){console.error(JSON.stringify({checks,fixtures}));process.exitCode=1;return;}
const out='docs/input-contract-v0.3.json';
fs.writeFileSync(path.join(root,out),JSON.stringify(contract,null,2)+'\n');
const report={schema_version:'input-consistency-review-0.1',date:'2026-11-20',
  scope:'targeted semantic consistency audit; no repeated engine/battle/model tests',
  provenance:{command:'node scripts/review-input-consistency.cjs',script_sha256:sha('scripts/review-input-consistency.cjs'),
    inputs:preserved.map(p=>({path:p,sha256:before[p]})),contract:{path:out,sha256:sha(out)}},
  corrections:[
    {id:'RELATION_ENDPOINT_NAMING',classification:'schema_description_mismatch',action:'effect-only endpoint field names generalized; effect dependency keeps type restrictions'},
    {id:'CATEGORY_STATE_DUPLICATION',classification:'ambiguous_double_representation',action:'NOT_APPLICABLE represented by value_state, not a second normal category; dictionaries renumbered under new version'},
    {id:'OPERATION_DUPLICATION',classification:'conflicting_values_possible_without_constraint',action:'one canonical operation; old field names are compatibility aliases, not independent model inputs'},
    {id:'REFERENCE_NAMESPACE',classification:'clarification_not_new_record_type',action:'record-backed positions distinguished from side/slot/set registry targets'},
    {id:'HP_BASIS_ROLE',classification:'clarification_not_new_observation',action:'basis_ref role category distinguished from typed object references'},
  ],checks,fixtures,category_samples_for_audit:samples,
  unchanged:['adopted_units','original_value_plus_rule_input','reference_representation','scope_boundaries','model_flow','teacher_action_imitation_objective'],
  unresolved:contract.pending_runtime_schema,
};
const dest='docs/validation/2026-11-20-input-consistency-review.json';
fs.writeFileSync(path.join(root,dest),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({contract:out,report:dest,passed:Object.values(checks).filter(Boolean).length,total:Object.keys(checks).length,fixtures_passed:fixtures.filter(x=>x.pass).length,fixtures_total:fixtures.length,category_samples:samples.length},null,2));
