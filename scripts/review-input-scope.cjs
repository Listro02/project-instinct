// Static audit of existing review data and common effect-family coverage.
// Does not encode model inputs, run battles, change teams, or train a model.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const root = path.resolve(__dirname, '..');
const read = p => JSON.parse(fs.readFileSync(path.join(root, p), 'utf8'));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const reviewPath = 'docs/validation/2026-11-18-move-review.json';
const review = read(reviewPath);
const engine = read('work/move-review/engine.json');
const config = read('config/showdown.json');
const server = path.resolve(root, config.directory);
const kindGroups = {
  stat_stages: ['stat'], priority: ['base'], critical_stage: ['base'],
  major_status: ['status'], volatile: ['status'],
  damage_based_recoil_fraction: ['hp'], self_faint: ['hp'], heal_fraction: ['hp'],
  side_condition: ['side_switch'], target_forced_switch: ['side_switch'],
  user_switch: ['side_switch'], fixed_damage: ['base'], slot_condition: ['hp'],
};
const tagGroups = {
  self_faint: ['hp'], gen4_defense_halving: ['special'],
  weight_dependent_power: ['base'], speed_ratio_power: ['base'],
  iv_dependent_type_power: ['base'], action_order_dependent_power: ['base'],
  switch_dependent_power: ['base'], level_fixed_damage: ['base'],
  item_removal: ['special'], item_acquisition_block: ['special'], item_swap: ['special'],
  residual_damage_heal: ['hp', 'special'], persistent_volatile: ['special'],
  temporary_immunity: ['status', 'special'], duration: ['special'],
  multi_turn_lock: ['special'], confusion_after_lock: ['status', 'special'],
  protection: ['special'], history_dependent_success: ['special'],
  switch_interception: ['special'], hazard_removal: ['side_switch'],
  volatile_removal: ['status'], damage_plus_removal: ['side_switch'],
  damage_screen: ['side_switch'], item_dependent_duration: ['side_switch'],
  full_heal: ['hp'], self_sleep: ['status'], status_replacement: ['status'],
  fractional_heal: ['hp'], temporary_type_change: ['special'],
  random_move_call: ['special'], sleep_requirement: ['status', 'special'],
  hp_cost: ['hp'], substitute: ['special'], status_move_restriction: ['special'],
  random_duration: ['special'], delayed_heal: ['hp'], slot_target: ['hp'],
};
// Callback effects already documented in move-effects-spec.md, missing from
// both the automatic effect list and the original additional-tag list.
const callbackMappings = {
  brickbreak: {groups: ['side_switch'], meaning: 'remove opposing screens before damage'},
  haze: {groups: ['stat', 'status'], meaning: 'reset stages and Gen 4 Focus Energy removal'},
  healbell: {groups: ['status'], meaning: 'team major-status cure'},
  refresh: {groups: ['status'], meaning: 'self cure of selected major statuses'},
};
function checkHashes(entries, base) {
  return {checked: entries.length, mismatches: entries.filter(e => {
    const p = path.resolve(base, e.path || e.team_file);
    return !fs.existsSync(p) || sha(p) !== e.sha256;
  }).map(e => e.path || e.team_file)};
}
const sourceHashes = checkHashes(engine.engine_files, server);
const compiledHashes = checkHashes(engine.compiled_engine_files, server);
const teamHashes = checkHashes(review.teams, root);
const catalogHashes = checkHashes(engine.catalogs, root);
const unknownKinds = new Set();
const unknownTags = new Set();
const coverage = review.moves.map(m => {
  const groups = new Set(['base']);
  for (const e of m.effect_records) {
    if (!(e.kind in kindGroups)) unknownKinds.add(e.kind);
    for (const g of kindGroups[e.kind] || []) groups.add(g);
  }
  for (const t of m.extra_effect_tags) {
    if (!(t in tagGroups)) unknownTags.add(t);
    for (const g of tagGroups[t] || []) groups.add(g);
  }
  const manual = callbackMappings[m.id];
  for (const g of manual?.groups || []) groups.add(g);
  return {id: m.id, groups: [...groups].sort(),
    automatic_effect_count: m.effect_records.length,
    review_tags: m.extra_effect_tags,
    callback_mapping: manual || null,
    category: m.gen4_static.category,
    source_count: m.source_declarations.length,
    input_implementation_verified: false};
});
const moveIds = new Set(review.moves.map(m => m.id));
const groupCounts = {};
for (const m of coverage) for (const g of m.groups) groupCounts[g] = (groupCounts[g] || 0) + 1;
const flags = {};
for (const flag of ['protect', 'bypasssub', 'contact']) {
  flags[flag] = review.moves.filter(m => Boolean(m.gen4_static.flags?.[flag])).length;
}
const checks = {
  revision_matches_fixed_review: config.revision === engine.revision && config.revision === review.provenance.revision,
  format_matches_gen4ou: config.format === 'gen4ou',
  engine_sources_unchanged: sourceHashes.mismatches.length === 0,
  compiled_engine_files_unchanged: compiledHashes.mismatches.length === 0,
  team_sources_unchanged: teamHashes.mismatches.length === 0,
  catalog_sources_unchanged: catalogHashes.mismatches.length === 0,
  exactly_83_unique_entries: review.moves.length === 83 && moveIds.size === 83,
  exactly_384_occurrences: review.occurrences.length === 384,
  all_occurrences_reference_reviewed_moves: review.occurrences.every(o => moveIds.has(o.move_id)),
  all_reviewed_moves_have_sources: coverage.every(m => m.source_count > 0),
  all_automatic_effect_kinds_classified: unknownKinds.size === 0,
  all_additional_review_tags_classified: unknownTags.size === 0,
  no_status_move_left_with_only_base_mapping: coverage.every(m => m.category !== 'Status' || m.groups.length > 1),
  all_reviewed_expected_hits_are_one: review.moves.every(m => m.api_properties.expected_hits === 1),
};
const report = {
  schema_version: 1, audit_date: '2026-11-20',
  status: 'static common-family correspondence review; not final input schema or runtime validation',
  runtime: {node: process.version, platform: process.platform, arch: process.arch},
  audit_script_sha256: sha(__filename),
  revision: config.revision, review_sha256: sha(path.join(root, reviewPath)),
  checks, hash_checks: {sourceHashes, compiledHashes, teamHashes, catalogHashes},
  entries: coverage.length, occurrences: review.occurrences.length,
  group_counts_nonexclusive: groupCounts,
  candidate_flag_presence_counts_not_an_adopted_allowlist: flags,
  callback_only_gaps_in_original_automatic_and_tag_lists: Object.keys(callbackMappings),
  unknown_kinds: [...unknownKinds], unknown_tags: [...unknownTags],
  historical_core_api_comparison: {date: review.date, fields: review.api_comparison.fields.length,
    differences: review.api_comparison.differences.length, rerun_in_this_audit: false},
  adopted_scales: {power: 250, priority: 7, nominal_fixed_damage_hp: 100,
    stage_delta: 6, layers: 3, time: 5, own_current_and_max_pp: 40},
  unresolved: ['general HP-amount scale extension', 'final support/simplification matrix and flag allowlist',
    'final field order and category dictionaries', 'runtime extraction, masks and reference validation'],
  coverage,
};
const destination = 'docs/validation/2026-11-20-input-scope-review.json';
fs.writeFileSync(path.join(root, destination), JSON.stringify(report, null, 2) + '\n', 'utf8');
console.log(JSON.stringify({report: destination, passed: Object.values(checks).filter(Boolean).length,
  total: Object.keys(checks).length, failed: Object.keys(checks).filter(k => !checks[k]),
  entries: coverage.length, group_counts_nonexclusive: groupCounts, hash_checks: report.hash_checks,
  candidate_flags: flags, callback_mapping_ids: Object.keys(callbackMappings)}));
if (Object.values(checks).some(v => !v)) process.exitCode = 1;
