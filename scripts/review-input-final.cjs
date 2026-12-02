// Consolidates adopted semantics and audits static sources. This is not a runtime encoder.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const cp = require('child_process');
const root = path.resolve(__dirname, '..');
const read = p => JSON.parse(fs.readFileSync(path.join(root, p), 'utf8'));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const config = read('config/showdown.json');
const server = path.resolve(root, config.directory);
const git = args => cp.execFileSync('git', ['-c', `safe.directory=${server.replaceAll('\\', '/')}`, ...args], {cwd: server, encoding: 'utf8'}).trim();
const revision = git(['rev-parse', 'HEAD']);
const rawPath = 'docs/validation/2026-11-18-move-review.json';
const previousPath = 'docs/validation/2026-11-20-input-integration-review.json';
const previousContractPath = 'docs/input-contract-review.json';
const raw = read(rawPath), previous = read(previousPath), base = read(previousContractPath);
const engine = read('work/move-review/engine.json');
const {Dex} = require(path.join(server, 'dist/sim/dex.js'));
const {Teams} = require(path.join(server, 'dist/sim/teams.js'));
const dex = Dex.forFormat(config.format);
const modifierRules = [
  {effect_kind:'SECONDARY_PROBABILITY_MODIFIER', operations:['MULTIPLY'], target_kinds:['EFFECT'], affected_quantity:'nominal_probability', unit:'dimensionless', divisor:1, source_example:'serenegrace', example_raw:2},
  {effect_kind:'DAMAGE_MODIFIER', operations:['MULTIPLY'], target_kinds:['SIDE'], affected_quantity:'incoming_damage_on_selected_path', unit:'dimensionless', divisor:1, source_example:'reflect', example_raw:0.5},
  {effect_kind:'DEFENSE_FOR_DAMAGE_MODIFIER', operations:['MULTIPLY'], target_kinds:['ENTITY'], affected_quantity:'defense_in_linked_move_damage_calculation', unit:'dimensionless', divisor:1, source_example:'explosion', example_raw:0.5},
  {effect_kind:'PP_COST', operations:['SET','ADD'], target_kinds:['MOVE'], affected_quantity:'cost_per_eligible_use_not_remaining_pp', unit:'PP', divisor:40, source_example:'pressure', example_raw:1},
];
const vocabulary = Object.fromEntries(Object.entries(previous.candidate_vocabulary_strings_not_final_ids)
  .map(([field, values]) => [field, values.map((value, id) => ({id, value}))]));
const kinds = ['CONTEXT','ENTITY','CURRENT_EFFECT','ACTION','MOVE','EFFECT','CONDITION','RELATION'];
const fieldGroups = structuredClone(base.field_groups_review);
fieldGroups.effect_common.splice(fieldGroups.effect_common.indexOf('nominal_probability') + 1, 0, 'numeric_value');
const contract = {
  schema_version:'input-semantic-0.2', status:'adopted_semantics_consolidated; not_complete_runtime_schema',
  date:'2026-11-20', format:config.format, revision:config.revision,
  scope:'Move/effect semantics from tasks 1-6 and adopted choices 1-4; numeric dictionary IDs below are serialization assignments, not learned meanings.',
  previous_contract:{path:previousContractPath,sha256:sha(path.join(root,previousContractPath))},
  scope_decisions:base.scope_decisions,
  accepted:{...base.accepted, normalization_divisors:{...base.accepted.normalization_divisors,additional_pp_cost:40,multiplicative_factor:1},
    record_kinds:kinds, duplicate_part_embedding:false, section_boundary_tokens:false,
    relation_lookup_mode:'learned_local_reference_representation; no automatic target_vector_gather',
    new_modifier_input:'original_value_and_linked_rule; retain_previously_adopted_derived_fields',
    base_pp_cost:'PP_COST SET at eligible base consumption; additional cost is PP_COST ADD; not remaining PP assignment',
    explosion_defense_rounding:'omit_floor_and_minimum_from_model_rule; preserve_exact_engine_calculation_and_audit',
    numeric_value_not_applicable:{value:0,state:'NOT_APPLICABLE',reasons:[0,0]}},
  group_order:[['CONTEXT'],['ENTITY','CURRENT_EFFECT'],['ACTION','MOVE'],['EFFECT','CONDITION'],['RELATION']],
  sort_keys:{CONTEXT:['registered_context_kind'],ENTITY:['own_original_team_slot_or_opponent_first_public_order'],
    CURRENT_EFFECT:['holder_key','registered_effect_kind','instance'],ACTION:['move_slot_then_switch_team_slot; special_requests_in_III-C'],
    MOVE:['holder_key','own_slot_or_opponent_public_move_order'],EFFECT:['owner_key','specification_order'],
    CONDITION:['owner_key','specification_order'],RELATION:['owner_key','source_key','relation_kind','target_key']},
  field_groups:fieldGroups,
  field_order_status:'ordered_logical_field_groups; complete_per_record_tensor_layout_not_frozen',
  selected_column_order:{flags:base.accepted.move_flags,stat_delta:base.accepted.stat_columns,cure_set:base.accepted.cure_columns},
  categorical_encoding:{mode:'field_specific_trainable_tables',unknown_category:'fail_input_generation; no automatic UNK',
    registered_but_unseen:'normal_id; record_exposure_limitation',placeholder_zero_is_not_unknown_category:true},
  dictionaries:{record_kind:kinds.map((value,id)=>({id,value})),value_state:base.accepted.value_states.map((value,id)=>({id,value})),...vocabulary},
  dictionary_scope:'record_kind/value_state/current move attributes only; full effect/condition/relation argument dictionaries are not yet compiled',
  modifier_bindings:modifierRules,
  value_state_rules:{...base.field_group_notes,
    UNKNOWN:'zero placeholder; one or both registered reason bits required',NOT_APPLICABLE:'zero placeholder; both reason bits zero',
    KNOWN:'finite value; both reason bits zero; known zero remains valid',
    selected_nominal_value:'known rule probability or factor can coexist with unresolved applicability or outcome'},
  reference_rules:{scope:'player plus decision input',typed:true,allow_forward_reference:true,
    entity_identity:'own original team slot / opponent first public reveal; preserve battle identity',
    move_identity:'holder entity plus own slot / public reveal order',effect_identity:'owner plus local specification order',
    self_and_target_use_consistent_reference_table:true,rebuild_after_sort:true,
    namespaces:['ENTITY','SIDE','BATTLE_SLOT','ACTION','MOVE','EFFECT','CONDITION','CURRENT_EFFECT','SET'],
    errors:['missing_target','wrong_kind','wrong_owner','duplicate_key','cross_decision_reference','unsupported_capacity'],
    on_error:'fail_input_generation; preserve legal candidate audit; do not hide as observation UNKNOWN',
    zero_state_rule:'KNOWN id 0 can be valid; NOT_APPLICABLE placeholder 0 must not resolve to it'},
  inclusion_policy:base.inclusion_policy,
  model_flow:['attributes/value_states/typed_refs','per_record_projection_plus_record_kind_embedding','ordered_variable_length_matrix','shared_transformer','candidate_scores','engine_legal_choice'],
  learning_interpretation:'behavior cloning directly supervises teacher actions, not correct relation or arithmetic interpretation; alternatives only if learning is insufficient',
  pending_runtime_schema:['complete_effect_condition_relation_dictionaries_and_argument_layouts','selected_entity_numeric_transforms',
    'complete_CONTEXT_ENTITY_ACTION_field_layouts_after_III-C','reference_capacity_and_tensor_dtypes',
    'III-C_request_action_mapping_and_special_candidates','IV_dimensions_positions_projection_and_batch_padding'],
  freeze:{semantic_version_assigned:true,complete_runtime_contract:false,encoder_implemented:false,
    change_policy:'version_and_hash_changes; train/dev/test_same_encoding; no evaluation_time_vocab_growth'},
};
const contractPath = 'docs/input-contract-v0.2.json';
const checks = {}, fixtures = [];
const check = (name, pass) => { checks[name] = Boolean(pass); };
const fixture = (name, pass) => fixtures.push({name, pass:Boolean(pass)});
function hashes(rows, basePath) {
  return {count:rows.length,mismatches:rows.filter(e=>{const p=path.resolve(basePath,e.path||e.team_file);return !fs.existsSync(p)||sha(p)!==e.sha256;}).map(e=>e.path||e.team_file)};
}
const hashChecks = {engine_sources:hashes(engine.engine_files,server),compiled_engine:hashes(engine.compiled_engine_files,server),
  team_sources:hashes(raw.teams,root),team_catalogs:hashes(engine.catalogs,root)};
const byId = new Map(previous.coverage.map(m=>[m.id_for_audit_only,m]));
const coverage = raw.moves.map(m=>{
  const found=byId.get(m.id), resolved=dex.moves.get(m.id), a=found?.attributes_review;
  const itemChecks = {
    source_fields_match:resolved.exists&&['type','category','basePower','accuracy','pp','priority','target','critRatio'].every(k=>m.gen4_static[k]===resolved[k]),
    selected_flags_match:Boolean(a)&&base.accepted.raw_flag_mapping.every((k,i)=>a.flags[i]===Number(Boolean(resolved.flags?.[k]))),
    all_move_categories_registered:Boolean(a)&&Object.keys(vocabulary).every(k=>vocabulary[k].some(e=>e.value===a[k])),
    effect_records_accounted:Boolean(found)&&found.raw_effect_correspondence.length===m.effect_records.length&&found.raw_effect_correspondence.every(e=>e.group),
    tags_accounted:Boolean(found)&&found.tag_correspondence.length===m.extra_effect_tags.length&&found.tag_correspondence.every(t=>t.group),
    previous_semantic_checks_pass:Boolean(found)&&Object.values(found.checks).every(Boolean),
    single_hit_scope:m.api_properties.expected_hits===1,
  };
  return {id_for_audit_only:m.id,checks:itemChecks,
    correspondence_families:found?[...new Set([...found.raw_effect_correspondence.map(e=>e.group),...found.tag_correspondence.map(e=>e.group)])]:[],
    manual_recipe:found?.additional_semantic_recipe||[],
    bound_numeric_rules:modifierRules.filter(b=>b.source_example===m.id).map(b=>b.effect_kind),
    encoding_completeness:'semantic_correspondence_only; not serialized_effect_or_condition_records',runtime_verified:false};
});
const sets=raw.teams.flatMap(t=>Teams.import(fs.readFileSync(path.join(root,t.team_file),'utf8')));
check('pinned_revision_and_format',revision===config.revision&&raw.provenance.revision===revision&&previous.provenance.revision===revision&&config.format==='gen4ou');
check('engine_tracked_files_clean',git(['status','--porcelain','--untracked-files=no'])==='');
check('all_preserved_source_hashes_match',Object.values(hashChecks).every(x=>!x.mismatches.length));
check('83_unique_move_entries',coverage.length===83&&new Set(coverage.map(x=>x.id_for_audit_only)).size===83);
check('384_slots_resolve',raw.occurrences.length===384&&raw.occurrences.every(x=>byId.has(x.move_id)));
check('16_teams_96_sets',raw.teams.length===16&&sets.length===96&&sets.every(x=>x.moves.length===4));
check('83_move_correspondence_checks',coverage.every(x=>Object.values(x.checks).every(Boolean)));
check('three_flags_and_order',JSON.stringify(contract.selected_column_order.flags)===JSON.stringify(['protect_blockable','bypasses_substitute','makes_contact']));
check('eight_record_kinds_in_five_groups',contract.group_order.flat().join('|')===kinds.join('|'));
check('dictionaries_unique_and_dense',Object.values(contract.dictionaries).every(xs=>xs.every((x,i)=>x.id===i)&&new Set(xs.map(x=>x.value)).size===xs.length));
check('common_numeric_field_once',contract.field_groups.effect_common.filter(x=>x==='numeric_value').length===1);
check('old_field_orders_preserved',Object.entries(base.field_groups_review).every(([k,values])=>JSON.stringify(contract.field_groups[k].filter(x=>x!=='numeric_value'))===JSON.stringify(values)));
check('existing_scales_preserved',Object.entries(base.accepted.normalization_divisors).every(([k,v])=>contract.accepted.normalization_divisors[k]===v));
check('four_numeric_bindings',modifierRules.length===4&&modifierRules.every(x=>Number.isFinite(x.example_raw/x.divisor)&&x.target_kinds.length&&x.operations.length));
check('state_padding_legality_distinct',new Set(contract.accepted.masks_are_distinct).size===3);
check('no_runtime_freeze_or_learning_success_claim',contract.freeze.complete_runtime_contract===false&&contract.freeze.encoder_implemented===false&&coverage.every(x=>!x.runtime_verified));
function numericValid(kind,op,target,value) {const b=modifierRules.find(x=>x.effect_kind===kind);return Boolean(b&&b.operations.includes(op)&&b.target_kinds.includes(target)&&Number.isFinite(value));}
fixture('secondary_factor_targets_effect',numericValid('SECONDARY_PROBABILITY_MODIFIER','MULTIPLY','EFFECT',2));
fixture('reject_secondary_factor_targeting_move',!numericValid('SECONDARY_PROBABILITY_MODIFIER','MULTIPLY','MOVE',2));
fixture('reject_damage_factor_in_pp_add',!numericValid('DAMAGE_MODIFIER','ADD','SIDE',0.5));
fixture('pp_base_and_increment_same_scale',numericValid('PP_COST','SET','MOVE',1/40)&&numericValid('PP_COST','ADD','MOVE',1/40));
fixture('pp_above_one_retained',64/contract.accepted.normalization_divisors.own_pp===1.6);
fixture('reject_nonfinite_numeric_argument',!numericValid('PP_COST','ADD','MOVE',Infinity));
const objects=new Map([['EFFECT:0',{kind:'EFFECT',decision:'d0',owner:'ACTION:0'}],['MOVE:0',{kind:'MOVE',decision:'d0',owner:'ENTITY:0'}]]);
function resolve(ref,kind,decision,owner) {
  if(ref.state==='NOT_APPLICABLE') return ref.id===0?null:false;
  if(ref.state!=='KNOWN') return false;
  const obj=objects.get(`${kind}:${ref.id}`);
  return obj&&obj.decision===decision&&(!owner||obj.owner===owner)?obj:false;
}
fixture('known_effect_zero_resolves',Boolean(resolve({state:'KNOWN',id:0},'EFFECT','d0','ACTION:0')));
fixture('not_applicable_zero_does_not_resolve',resolve({state:'NOT_APPLICABLE',id:0},'EFFECT','d0')===null);
fixture('reject_other_decision',resolve({state:'KNOWN',id:0},'EFFECT','d1')===false);
fixture('reject_wrong_owner',resolve({state:'KNOWN',id:0},'EFFECT','d0','ACTION:1')===false);
fixture('reject_missing_target',resolve({state:'KNOWN',id:99},'EFFECT','d0')===false);
fixture('reject_wrong_target_kind',resolve({state:'KNOWN',id:0},'ENTITY','d0')===false);
check('new_binding_and_reference_fixtures',fixtures.every(f=>f.pass));
const d2=previous.d2_component_correspondence.map(x=>({...x,binding_status:'scope inventory only; not complete parameter/condition serialization'}));
const findings=[
  {id:'OLD_PENDING_CHOICES',status:'resolved_in_semantic_v0.2',detail:'Adopted order, marker, references, OOV and numeric bindings consolidated; prior files remain historical.'},
  {id:'EFFECT_DICTIONARY_NOT_COMPLETE',status:'runtime_schema_work_remaining',detail:'Correspondence family/recipe for all 83 is not a complete effect/condition/relation enum and argument dictionary; do not claim full vocabulary frozen.'},
  {id:'ENTITY_NUMERIC_TRANSFORMS',status:'III-B_to_IV_detail',detail:'Non-move entity statistics/level scales remain unassigned; no arbitrary /100 or /250 applied.'},
  {id:'ACTION_REQUEST_MAPPING',status:'III-C_next',detail:'Normal 4+5 axis is not a complete mapping for forced switch, wait, Struggle, or called moves.'},
  {id:'VISIBILITY_AND_EXTRACTOR',status:'implementation_validation_required',detail:'Current records are audit observations, not NN encoder; exact own max PP, pending states, public ability evidence and runtime refs/masks need extraction/validation.'},
  {id:'D2_SCOPE_LIMIT',status:'retained_limit',detail:'38 item/ability objects inventoried; only selected core components recorded, not all mechanics. No missing core template silently treated as complete support.'},
];
if(Object.values(checks).some(x=>!x)) {console.error(JSON.stringify({checks,fixtures}));process.exitCode=1;return;}
fs.writeFileSync(path.join(root,contractPath),JSON.stringify(contract,null,2)+'\n');
const report={schema_version:'input-final-static-review-0.2',date:'2026-11-20',run_at_utc:new Date().toISOString(),
  status:'final_static_review_performed; complete_runtime_schema_not_frozen',
  provenance:{command:'node scripts/review-input-final.cjs',script_sha256:sha(__filename),revision,format:config.format,
    inputs:[rawPath,previousPath,previousContractPath,'work/move-review/engine.json'].map(p=>({path:p,sha256:sha(path.join(root,p))})),
    contract:{path:contractPath,sha256:sha(path.join(root,contractPath))},
    runtime:{node:process.version,platform:process.platform,arch:process.arch}},
  counts:{teams:raw.teams.length,sets:sets.length,slots:raw.occurrences.length,moves:coverage.length,abilities:d2.filter(x=>x.kind==='ability').length,items:d2.filter(x=>x.kind==='item').length,
    d2_objects_with_selected_component:d2.filter(x=>x.core_correspondence_draft.length).length,dictionaries:Object.keys(contract.dictionaries).length},
  checks,fixtures,hash_checks:hashChecks,coverage,d2_component_scope_inventory:d2,findings,
  unverified:['runtime_input_extraction','full_condition_argument_encoding','no_information_leakage_at_runtime','model_relation_learning','combat_performance','inference_latency','training_cost'],
};
const reportPath='docs/validation/2026-11-20-input-final-review.json';
fs.writeFileSync(path.join(root,reportPath),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({report:reportPath,contract:contractPath,passed:Object.values(checks).filter(Boolean).length,total:Object.keys(checks).length,fixtures_passed:fixtures.filter(f=>f.pass).length,fixtures_total:fixtures.length,counts:report.counts,hash_checks:hashChecks},null,2));
