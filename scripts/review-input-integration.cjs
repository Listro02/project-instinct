// Static integration review. Reads pinned public definitions and team inventories.
// Does not run battles, encode runtime observations, train, or alter prior audits.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const cp = require('child_process');
const root = path.resolve(__dirname, '..');
const read = p => JSON.parse(fs.readFileSync(path.join(root, p), 'utf8'));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const reviewPath = 'docs/validation/2026-11-18-move-review.json';
const contractPath = 'docs/input-contract-review.json';
const review = read(reviewPath), contract = read(contractPath);
const engine = read('work/move-review/engine.json');
const config = read('config/showdown.json');
const server = path.resolve(root, config.directory);
const git = args => cp.execFileSync('git', ['-c', `safe.directory=${server.replaceAll('\\', '/')}`, ...args], {cwd: server, encoding: 'utf8'}).trim();
const revision = git(['rev-parse', 'HEAD']);
const engineDirty = git(['status', '--porcelain', '--untracked-files=no']);
const {Dex} = require(path.join(server, 'dist/sim/dex.js'));
const {Teams} = require(path.join(server, 'dist/sim/teams.js'));
const dex = Dex.forFormat('gen4ou');
function hashCheck(rows, base) {
  return {count: rows.length, mismatches: rows.filter(e => {
    const p = path.resolve(base, e.path || e.team_file);
    return !fs.existsSync(p) || sha(p) !== e.sha256;
  }).map(e => e.path || e.team_file)};
}
const hashes = {
  engine_sources: hashCheck(engine.engine_files, server),
  compiled_engine: hashCheck(engine.compiled_engine_files, server),
  team_sources: hashCheck(review.teams, root),
  team_catalogs: hashCheck(engine.catalogs, root),
};
const fixtures = [];
function fixture(name, pass) { fixtures.push({name, pass: Boolean(pass)}); }
function fieldValid(f) {
  if (!contract.accepted.value_states.includes(f.state) || !Number.isFinite(f.value)) return false;
  if (!Array.isArray(f.reasons) || f.reasons.length !== 2 || f.reasons.some(v => v !== 0 && v !== 1)) return false;
  if (f.state === 'UNKNOWN') return f.value === 0 && f.reasons.some(Boolean);
  if (f.reasons.some(Boolean)) return false;
  return f.state !== 'NOT_APPLICABLE' || f.value === 0;
}
function accuracy(raw) {
  if (raw === true) return {mode: 'BYPASS_STANDARD_CHECK', value: 0, state: 'NOT_APPLICABLE'};
  if (typeof raw === 'number' && raw >= 0 && raw <= 100) return {mode: 'NUMBER_CHECK', value: raw / 100, state: 'KNOWN'};
  throw Error('Invalid static accuracy');
}
fixture('known_zero_is_valid', fieldValid({value: 0, state: 'KNOWN', reasons: [0, 0]}));
fixture('unknown_observation_is_valid', fieldValid({value: 0, state: 'UNKNOWN', reasons: [1, 0]}));
fixture('unknown_branch_is_valid', fieldValid({value: 0, state: 'UNKNOWN', reasons: [0, 1]}));
fixture('unknown_both_reasons_is_valid', fieldValid({value: 0, state: 'UNKNOWN', reasons: [1, 1]}));
fixture('reject_unknown_without_reason', !fieldValid({value: 0, state: 'UNKNOWN', reasons: [0, 0]}));
fixture('reject_unknown_truth_in_placeholder', !fieldValid({value: 50, state: 'UNKNOWN', reasons: [1, 0]}));
fixture('not_applicable_is_valid', fieldValid({value: 0, state: 'NOT_APPLICABLE', reasons: [0, 0]}));
fixture('reject_not_applicable_nonzero', !fieldValid({value: 1, state: 'NOT_APPLICABLE', reasons: [0, 0]}));
fixture('reject_nonfinite', !fieldValid({value: NaN, state: 'KNOWN', reasons: [0, 0]}));
fixture('accuracy_true_differs_from_numeric_100', accuracy(true).mode !== accuracy(100).mode && accuracy(100).value === 1);
fixture('pp_above_one_is_preserved', 64 / contract.accepted.normalization_divisors.own_pp === 1.6);
fixture('signed_priority_is_preserved', -7 / contract.accepted.normalization_divisors.priority === -1);
fixture('known_probability_not_future_outcome', fieldValid({value: 0.3, state: 'KNOWN', reasons: [0, 0]}));
const objects = new Map([['ACTION:0', {kind: 'ACTION'}], ['EFFECT:0', {kind: 'EFFECT'}]]);
const refValid = (ref, kind) => objects.has(ref) && objects.get(ref).kind === kind;
fixture('valid_typed_local_reference', refValid('EFFECT:0', 'EFFECT'));
fixture('reject_dangling_reference', !refValid('EFFECT:9', 'EFFECT'));
fixture('reject_wrong_reference_kind', !refValid('ACTION:0', 'EFFECT'));
// This fixture expresses the contract; it is not a test of a neural action head.
const retained = [{exists: true, engineLegal: true, state: 'UNKNOWN'}, {exists: false, engineLegal: false, state: 'NOT_APPLICABLE'}].filter(x => x.exists && x.engineLegal);
fixture('unknown_field_does_not_remove_legal_candidate', retained.length === 1 && retained[0].state === 'UNKNOWN');
const conditional = {grassknot: 'TARGET_WEIGHT', gyroball: 'SPEED_RATIO', payback: 'ACTION_ORDER', pursuit: 'TARGET_SWITCH'};
// Review recipes are semantic correspondence, not executable callback replicas.
const manual = {
  brickbreak: ['REMOVE_OPPOSING_SCREENS_BEFORE_DAMAGE'],
  haze: ['RESET_ALL_ACTIVE_STAGES', 'REMOVE_FOCUS_ENERGY_GEN4'],
  healbell: ['CURE_OWN_TEAM_MAJOR_STATUSES'],
  refresh: ['CURE_SELF_BRN_PAR_PSN_TOX'],
  explosion: ['SELF_FAINT_WITHOUT_REQUIRING_DAMAGE_SUCCESS', 'GEN4_DEFENSE_FACTOR_ONE_HALF'],
  knockoff: ['REMOVE_TARGET_ITEM', 'BLOCK_LATER_ITEM_ACQUISITION_GEN4'],
  leechseed: ['APPLY_RESIDUAL_HP_EFFECT', 'LINK_DAMAGE_TO_OWN_SIDE_SLOT_HEAL'],
  magnetrise: ['GRANT_GROUND_IMMUNITY', 'PUBLIC_CURRENT_EFFECT_AND_TIME'],
  outrage: ['LOCK_MOVE_REFERENCE', 'CONDITIONAL_END_CONFUSION'],
  protect: ['BLOCK_PROTECT_FLAGGED_MOVES', 'HISTORY_DEPENDENT_SUCCESS_WITHOUT_EXTRA_CALCULATOR'],
  pursuit: ['INTERCEPT_SWITCH_BEFORE_DEPARTURE', 'CONDITIONAL_POWER_AND_ACCURACY'],
  rapidspin: ['DAMAGE_THEN_REMOVE_OWN_HAZARDS_SEED_AND_PARTIAL_TRAP'],
  reflect: ['PHYSICAL_DAMAGE_SCREEN', 'TIME_RULE_WITH_PUBLIC_ITEM_CONDITION'],
  rest: ['REPLACE_SELF_STATUS_WITH_SLEEP', 'FULL_HEAL_REQUIRES_STATUS_APPLICATION_SUCCESS'],
  roost: ['HALF_MAX_HP_HEAL', 'TEMPORARY_FLYING_TYPE_REMOVAL'],
  sleeptalk: ['REQUIRES_SLEEP', 'CALL_ELIGIBLE_OWN_MOVE_UNIFORMLY'],
  substitute: ['QUARTER_MAX_HP_COST', 'CREATE_AND_OBSERVE_SUBSTITUTE', 'CORE_INTERCEPTION_WITHOUT_HP_TRACKER'],
  taunt: ['RESTRICT_STATUS_MOVE_SELECTION', 'PREVENT_STATUS_MOVE_EXECUTION'],
  trick: ['SWAP_ITEM_SLOTS'],
  wish: ['CREATE_PENDING_SIDE_SLOT_EFFECT', 'HEAL_AT_NEXT_TURN_END_USING_RECIPIENT_BASIS'],
};
const kindMap = {
  stat_stages: 'STAT', priority: 'BASE_ATTRIBUTE', critical_stage: 'BASE_ATTRIBUTE',
  major_status: 'STATUS', volatile: 'CURRENT_OR_APPLIED_EFFECT',
  damage_based_recoil_fraction: 'HP', self_faint: 'HP', heal_fraction: 'HP',
  side_condition: 'SIDE_EFFECT', target_forced_switch: 'SWITCH', user_switch: 'SWITCH',
  fixed_damage: 'FIXED_DAMAGE', slot_condition: 'PENDING_EFFECT',
};
const tagMap = {
  self_faint: 'HP', gen4_defense_halving: 'DAMAGE_RULE', weight_dependent_power: 'CONDITIONAL_POWER',
  speed_ratio_power: 'CONDITIONAL_POWER', iv_dependent_type_power: 'OWN_KNOWN_HIDDEN_POWER',
  action_order_dependent_power: 'CONDITIONAL_POWER', switch_dependent_power: 'CONDITIONAL_POWER',
  level_fixed_damage: 'FIXED_DAMAGE', item_removal: 'ITEM_CHANGE', item_acquisition_block: 'ITEM_CHANGE', item_swap: 'ITEM_CHANGE',
  residual_damage_heal: 'LINKED_HP', persistent_volatile: 'CURRENT_EFFECT', temporary_immunity: 'IMMUNITY', duration: 'TIME',
  multi_turn_lock: 'ACTION_LOCK', confusion_after_lock: 'RELATED_STATUS', protection: 'BLOCK', history_dependent_success: 'D4',
  switch_interception: 'SWITCH_INTERCEPTION', hazard_removal: 'REMOVE_SIDE_EFFECT', volatile_removal: 'REMOVE_EFFECT',
  damage_plus_removal: 'RELATED_EFFECTS', damage_screen: 'DAMAGE_SCREEN', item_dependent_duration: 'TIME',
  full_heal: 'HP', self_sleep: 'STATUS', status_replacement: 'STATUS', fractional_heal: 'HP', temporary_type_change: 'TYPE_CHANGE',
  random_move_call: 'MOVE_CALL', sleep_requirement: 'CONDITION', hp_cost: 'HP', substitute: 'D3',
  status_move_restriction: 'ACTION_RESTRICTION', random_duration: 'TIME', delayed_heal: 'PENDING_EFFECT', slot_target: 'SLOT_REF',
};
const unknownKinds = new Set(), unknownTags = new Set();
const coverage = review.moves.map(m => {
  const raw = m.gen4_static;
  const resolved = dex.moves.get(m.id);
  let damageMode = raw.category === 'Status' ? 'NO_DIRECT_DAMAGE' : 'NORMAL_FORMULA';
  if (m.id === 'seismictoss') damageMode = 'FIXED_DAMAGE';
  const powerRule = damageMode === 'NORMAL_FORMULA' ? (conditional[m.id] || 'FIXED') : 'NOT_APPLICABLE';
  const a = accuracy(raw.accuracy);
  const rawEffects = m.effect_records.map(e => {
    if (!kindMap[e.kind]) unknownKinds.add(e.kind);
    return {source_kind: e.kind, group: kindMap[e.kind] || null, recipient: e.recipient, trigger: e.trigger, raw_value: e.value,
      nominal_probability: e.nominal_chance_percent / 100,
      probability_role: 'raw source nominal; conditional on applicable trigger/path; not final success probability'};
  });
  const tagCorrespondence = m.extra_effect_tags.map(t => {
    if (!tagMap[t]) unknownTags.add(t);
    return {tag: t, group: tagMap[t] || null};
  });
  const attrs = {move_type: raw.type.toUpperCase(), category: raw.category.toUpperCase(), damage_mode: damageMode,
    power_rule: powerRule, fixed_damage_rule: m.id === 'seismictoss' ? 'USER_LEVEL' : 'NOT_APPLICABLE',
    move_target: raw.target, accuracy_mode: a.mode, nominal_accuracy: a.value, accuracy_value_state: a.state,
    fixed_power: powerRule === 'FIXED' ? raw.basePower / 250 : 0,
    fixed_power_state: powerRule === 'FIXED' ? 'KNOWN' : 'NOT_APPLICABLE',
    priority: raw.priority / 7,
    critical_mode: damageMode !== 'NORMAL_FORMULA' ? 'NOT_APPLICABLE' : raw.critRatio > 1 ? 'HIGH' : 'NORMAL',
    flags: contract.accepted.raw_flag_mapping.map(k => raw.flags?.[k] ? 1 : 0)};
  const checks = {
    exists_in_fixed_dex: resolved.exists,
    raw_fields_match_current_resolved_dex: ['type', 'category', 'basePower', 'accuracy', 'pp', 'priority', 'target', 'critRatio'].every(k => raw[k] === resolved[k]),
    selected_flags_match_current_resolved_dex: contract.accepted.raw_flag_mapping.every((k, i) => attrs.flags[i] === Number(Boolean(resolved.flags?.[k]))),
    accuracy_kind_preserved: (raw.accuracy === true) === (attrs.accuracy_value_state === 'NOT_APPLICABLE'),
    fixed_damage_not_power: m.id !== 'seismictoss' || (attrs.damage_mode === 'FIXED_DAMAGE' && attrs.fixed_power_state === 'NOT_APPLICABLE'),
    conditional_power_not_static_final: !conditional[m.id] || attrs.fixed_power_state === 'NOT_APPLICABLE',
    callbacks_or_tags_have_explicit_recipe: m.review_class !== 'special' || Boolean(manual[m.id] || conditional[m.id] || m.id.startsWith('hiddenpower') || m.id === 'seismictoss'),
  };
  return {id_for_audit_only: m.id, independent_identity_embedding: false, attributes_review: attrs,
    raw_effect_correspondence: rawEffects, tag_correspondence: tagCorrespondence,
    additional_semantic_recipe: manual[m.id] || [], source_declarations: m.source_declarations,
    split_occurrences_for_audit_only: m.split_occurrences, checks,
    omissions: ['D1', 'D2', 'D3', 'D4'].filter(d => d === 'D3' ? m.id === 'substitute' : d === 'D4' ? m.id === 'protect' : d === 'D1' ? rawEffects.some(e => ['STATUS', 'CURRENT_OR_APPLIED_EFFECT'].includes(e.group)) || ['rest', 'healbell', 'refresh'].includes(m.id) : true),
    runtime_encoding_verified: false};
});
const sets = review.teams.flatMap(t => Teams.import(fs.readFileSync(path.join(root, t.team_file), 'utf8')));
const abilityNames = [...new Set(sets.map(m => m.ability))].sort();
const itemNames = [...new Set(sets.map(m => m.item))].sort();
const d2Components = {
  clearbody: ['BLOCK_EXTERNAL_NEGATIVE_STAT_CHANGES'], hypercutter: ['BLOCK_EXTERNAL_ATK_DROP'], keeneye: ['BLOCK_EXTERNAL_ACCURACY_DROP'],
  innerfocus: ['BLOCK_FLINCH'], poisonpoint: ['CONTACT_DAMAGE_EVENT_TO_NOMINAL_POISON_0_3'],
  naturalcure: ['SWITCH_OUT_TO_MAJOR_STATUS_CURE'], liquidooze: ['LINKED_DRAIN_HEAL_TO_HP_LOSS'],
  levitate: ['GROUND_IMMUNITY_SUBJECT_TO_GROUNDED_CONDITIONS'], flashfire: ['FIRE_MOVE_IMMUNITY'],
  magicguard: ['NON_MOVE_DAMAGE_BLOCK', 'GEN4_TOXIC_SPIKES_STATUS_BLOCK'],
  serenegrace: ['SECONDARY_NOMINAL_CHANCE_MULTIPLIER_2'], intimidate: ['ENTRY_TO_OPPONENT_ATK_MINUS_1'],
  magnetpull: ['STEEL_TARGET_SWITCH_RESTRICTION'], pressure: ['TARGETED_MOVE_ADDITIONAL_PP_COST'],
  lumberry: ['STATUS_OR_CONFUSION_TO_CONSUME_AND_CURE'], leftovers: ['TURN_END_HEAL_ONE_SIXTEENTH_MAX_HP'],
  blacksludge: ['POISON_TYPE_HEAL_ONE_SIXTEENTH_ELSE_DAMAGE_ONE_EIGHTH'],
  lifeorb: ['GEN4_CONDITIONAL_POST_MOVE_HP_LOSS_ONE_TENTH'],
  choiceband: ['MOVE_CHOICE_LOCK'], choicescarf: ['MOVE_CHOICE_LOCK'], choicespecs: ['MOVE_CHOICE_LOCK'],
};
const d2 = [];
for (const [kind, names] of [['ability', abilityNames], ['item', itemNames]]) for (const name of names) {
  const obj = kind === 'ability' ? dex.abilities.get(name) : dex.items.get(name);
  d2.push({kind, name_for_audit_only: name, id_for_audit_only: obj.id,
    core_correspondence_draft: d2Components[obj.id] || [],
    scope: d2Components[obj.id] ? 'selected related component correspondence; not complete object mechanics' : 'no additional core rule proposed in this review; full mechanics omitted',
    resolved_callback_names_for_audit: Object.keys(obj).filter(k => typeof obj[k] === 'function').sort(),
    model_requires_current_public_or_own_evidence: true,
    binding_status: 'not a runtime rule encoder; final parameter/reference dictionary pending'});
}
const vocab = {};
for (const key of ['move_type', 'category', 'damage_mode', 'power_rule', 'fixed_damage_rule', 'move_target', 'accuracy_mode', 'critical_mode']) {
  vocab[key] = [...new Set(coverage.map(m => m.attributes_review[key]))].sort();
}
const ids = new Set(coverage.map(m => m.id_for_audit_only));
const checks = {
  pinned_revision_matches: revision === config.revision && revision === contract.revision && revision === review.provenance.revision,
  pinned_engine_tracked_files_clean: !engineDirty,
  format_matches: config.format === contract.format && config.format === 'gen4ou',
  all_preserved_source_hashes_match: Object.values(hashes).every(v => v.mismatches.length === 0),
  scope_has_all_four_adopted_boundaries: ['D1', 'D2', 'D3', 'D4'].every(k => Boolean(contract.scope_decisions[k])),
  exact_three_flag_names_and_order: JSON.stringify(contract.accepted.move_flags) === JSON.stringify(['protect_blockable', 'bypasses_substitute', 'makes_contact']),
  exact_normalization_scales: JSON.stringify(contract.accepted.normalization_divisors) === JSON.stringify({move_power:250,hp_amount:100,priority:7,stat_stage_delta:6,layers:3,time_turns:5,own_pp:40,percentage:100}),
  exactly_83_unique_entries: coverage.length === 83 && ids.size === 83,
  all_384_occurrences_resolve: review.occurrences.length === 384 && review.occurrences.every(o => ids.has(o.move_id)),
  exactly_16_six_member_four_move_teams: review.teams.length === 16 && sets.length === 96 && sets.every(s => s.moves.length === 4),
  all_83_current_dex_attribute_checks_pass: coverage.every(m => Object.values(m.checks).every(Boolean)),
  all_raw_effect_kinds_have_correspondence: unknownKinds.size === 0,
  all_review_tags_have_correspondence: unknownTags.size === 0,
  callback_gaps_explicitly_mapped: ['brickbreak', 'haze', 'healbell', 'refresh', 'rest', 'sleeptalk', 'trick'].every(k => manual[k]?.length),
  all_83_single_hit_scope_unchanged: review.moves.every(m => m.api_properties.expected_hits === 1),
  four_hidden_power_types_preserved: coverage.filter(m => m.id_for_audit_only.startsWith('hiddenpower')).length === 4,
  each_d2_object_has_component_scope_and_visibility_boundary: d2.length === abilityNames.length + itemNames.length && d2.every(x => x.scope && x.model_requires_current_public_or_own_evidence),
  spec_edge_case_fixtures_pass: fixtures.every(f => f.pass),
  independent_move_species_identity_embeddings_excluded: ['move_name', 'species_name'].every(k => contract.accepted.identity_embedding_excluded.includes(k)),
  no_runtime_completion_claim: contract.runtime_implemented === false && coverage.every(m => !m.runtime_encoding_verified),
};
const additionalSourcePaths = ['data/abilities.ts', 'data/items.ts', 'data/conditions.ts', 'data/mods/gen4/abilities.ts', 'data/mods/gen4/items.ts', 'data/mods/gen4/conditions.ts', 'sim/pokemon.ts', 'sim/battle-actions.ts'];
const sourceDigests = additionalSourcePaths.filter(p => fs.existsSync(path.join(server, p))).map(p => ({path: p, sha256: sha(path.join(server, p)), url: `${config.repository.replace(/\.git$/, '')}/blob/${revision}/${p}`}));
const findings = [
  {id:'CHOICES_OPEN', status:'needs_user_design_agreement', detail:'global record order/type marker and out-of-vocabulary policy remain proposals; not frozen'},
  {id:'PARAMETERS_OPEN', status:'needs_schema_binding', detail:'damage/probability multipliers, PP cost and D2 conditions require explicit shared parameter/reference binding; review recipes are not executable inputs'},
  {id:'ENTITY_SCALE_OPEN', status:'later_model_input_detail', detail:'normalization of selected entity stats/levels/other non-move scalars is not fixed by move power or HP scales'},
  {id:'VISIBLE_ABILITY_SOURCE', status:'runtime_evidence_required', detail:'records.py labels some opponent abilities client_derived_not_explicitly_revealed; do not automatically treat as revealed evidence'},
  {id:'NO_COMPLETE_RUNTIME_ENCODER', status:'not_implemented', detail:'move max PP extraction, effect/condition/relationship encoding, pending-effect tracker and runtime masks still need implementation and validation'},
  {id:'TEST_SCOPE_KNOWN', status:'interpretation_limit', detail:'all 16 team inventories informed static support scope; no claim of wholly unseen final-evaluation mechanics; no new outcomes or battle labels used'},
];
const report = {
  schema_version: 1, review_date: '2026-11-20', run_at_utc: new Date().toISOString(),
  status:'static integration review performed; freeze pending; runtime not verified',
  runtime:{node:process.version,platform:process.platform,arch:process.arch},
  provenance:{command:'node scripts/review-input-integration.cjs', revision, format:config.format,
    script_sha256:sha(__filename), review_sha256:sha(path.join(root,reviewPath)), contract_sha256:sha(path.join(root,contractPath)),
    teacher_sha256:sha(path.join(root,'instinct/teacher.py')), records_sha256:sha(path.join(root,'instinct/records.py')),
    visibility_sha256:sha(path.join(root,'instinct/visibility.py')), additional_source_digests:sourceDigests},
  counts:{teams:review.teams.length,sets:sets.length,occurrences:review.occurrences.length,moves:coverage.length,abilities:abilityNames.length,items:itemNames.length},
  checks,fixtures,hash_checks:hashes,unknown_effect_kinds:[...unknownKinds],unknown_tags:[...unknownTags],
  candidate_vocabulary_strings_not_final_ids:vocab,
  flags_static_presence:Object.fromEntries(contract.accepted.move_flags.map((k,i)=>[k,coverage.filter(m=>m.attributes_review.flags[i]).length])),
  coverage,d2_component_correspondence:d2,findings,
  prohibited_interpretations:['complete engine semantics preserved in model input','runtime information leakage ruled out','neural model understands rules','measured combat performance latency or training costs','final schema frozen'],
};
const dest='docs/validation/2026-11-20-input-integration-review.json';
fs.writeFileSync(path.join(root,dest),JSON.stringify(report,null,2)+'\n','utf8');
console.log(JSON.stringify({report:dest,passed:Object.values(checks).filter(Boolean).length,total:Object.keys(checks).length,
  failed:Object.entries(checks).filter(([,ok])=>!ok).map(([k])=>k),fixtures_passed:fixtures.filter(x=>x.pass).length,fixtures_total:fixtures.length,
  counts:report.counts,hash_checks:hashes,findings:findings.map(f=>({id:f.id,status:f.status}))},null,2));
if(Object.values(checks).some(v=>!v)) process.exitCode=1;
