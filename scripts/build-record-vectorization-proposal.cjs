// Serialize the reviewed/adopted vectorization design; no model or training execution.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const root = path.resolve(__dirname, '..');
const read = p => fs.readFileSync(path.join(root, p), 'utf8');
const contractPath = 'docs/input-contract-v0.5.json';
const effectsPath = 'docs/input-effects-schema-v0.5.json';
const contract = JSON.parse(read(contractPath));
const effects = JSON.parse(read(effectsPath));
const adopted = process.argv.includes('--adopted');
const noPosition = process.argv.includes('--no-position');
if (noPosition && !adopted) throw Error('--no-position records an adopted setting; use --adopted');
const field = (name, type, options = {}) => ({name, type, ...options});
const cat = (name, dictionary) => field(name, 'category', {dictionary});
const ref = name => field(name, 'reference');
const num = (name, divisor) => field(name, 'number', {divisor});
const bool = name => field(name, 'boolean', {divisor: 1});
const columns = ['hp', 'atk', 'def', 'spa', 'spd', 'spe'];
const layouts = {
  CONTEXT: [cat('request_kind', 'runtime.request_kind'), ref('own_active_ref'), ref('opponent_active_ref'), bool('public_trapped'), bool('public_maybe_trapped')],
  ENTITY: [cat('side', 'runtime.side'), bool('active'), bool('fainted'), cat('type_1', 'move_type'), cat('type_2', 'move_type'), num('level', 100),
    ...columns.map(k => num(`base_${k}`, 255)),
    ...columns.slice(1).map(k => num(`own_stat_${k}`, 614)),
    ...contract.accepted.stat_columns.map(k => num(`stage_${k}`, 6)),
    num('current_hp', 100), num('max_hp', 100), num('current_hp_fraction', 1), cat('current_status', 'runtime.observed_status'),
    num('last_public_hp_fraction', 1), cat('last_public_status', 'runtime.observed_status')],
  CURRENT_EFFECT: [cat('effect_kind', 'effect_kind'), ref('holder_ref'), bool('present'), ref('parameters_ref'),
    num('expiry_turn_offset', 5), num('expiry_lower', 5), num('expiry_upper', 5), cat('expiry_phase', 'expiry_phase')],
  ACTION: [cat('action_kind', 'runtime.action_kind'), ref('move_ref'), ref('switch_target_ref')],
  MOVE: [...contract.field_groups.move_categorical.map(k => cat(k, k)),
    ...contract.field_groups.move_numeric.map(k => num(k, k.includes('pp') ? 40 : k === 'priority' ? 7 : k === 'nominal_fixed_damage_hp' || k === 'nominal_accuracy' ? 100 : 250)),
    ...contract.accepted.move_flags.map(bool)],
  EFFECT: effects.layouts.EFFECT,
  CONDITION: effects.layouts.CONDITION,
  RELATION: effects.layouts.RELATION,
};
const dimensions = {category: 32, value_state: 4, reason_bits: 2, reference: 32, record: 128};
const width = f => {
  const payload = f.type === 'category' ? dimensions.category : f.type === 'reference' ? dimensions.reference : f.type === 'vector' ? f.columns.length : 1;
  return payload + dimensions.value_state + dimensions.reason_bits;
};
const envelope = [ref('self_ref'), ref('owner_ref')];
const compiled = {};
for (const [kind, fields] of Object.entries(layouts)) {
  let offset = 0;
  const names = new Set();
  const output = [...envelope, ...fields].map(f => {
    if (names.has(f.name)) throw Error(`Duplicate field ${kind}.${f.name}`);
    names.add(f.name);
    const size = width(f);
    const entry = {...f, start: offset, end_exclusive: offset + size, width: size};
    offset += size;
    return entry;
  });
  compiled[kind] = {fields: output, logical_body_fields: fields.length, content_width: offset, output_width: dimensions.record,
    projection_weights: offset * dimensions.record, projection_bias: false};
}
if (Object.keys(compiled).join('|') !== contract.accepted.record_kinds.join('|')) throw Error('Record kinds drift');
for (const k of ['EFFECT', 'CONDITION', 'RELATION']) {
  if (JSON.stringify(layouts[k]) !== JSON.stringify(effects.layouts[k])) throw Error(`Semantic layout drift: ${k}`);
}
const result = {
  version: adopted ? (noPosition ? 'record-vectorization-1.1' : 'record-vectorization-1') : 'record-vectorization-proposal-1', date: '2026-11-23',
  status: adopted ? 'ADOPTED_DESIGN_RUNTIME_IMPLEMENTATION_PENDING' : 'REVIEW_PROPOSAL_NOT_ADOPTED; approved entity transforms are distinguished from new widths/layout details',
  ...(adopted ? {adoption: {date: '2026-11-23', authority: noPosition ? '사용자: 위치 인코딩은 추가하지 않는 방식으로 확정하고 문서에 기록해줘.' : '사용자: 해당 방식에 동의해. 이 안으로 확정하고 문서에 명확히 기록해줘.',
    ...(noPosition ? {previous_version: 'docs/record-vectorization-v1.json', previous_sha256: crypto.createHash('sha256').update(read('docs/record-vectorization-v1.json')).digest('hex')} : {reviewed_proposal: 'docs/record-vectorization-proposal-v1.json'}),
    generator_command: `node scripts/build-record-vectorization-proposal.cjs --adopted${noPosition ? ' --no-position' : ''}`}} : {}),
  source_files: Object.fromEntries([contractPath, effectsPath].map(p => [p, crypto.createHash('sha256').update(read(p)).digest('hex')])),
  dimensions,
  ...(noPosition ? {position_encoding: {enabled: false, absolute: false, relative: false, array_position_attention_bias: false,
    keep_declared_layout_and_sort_order: true, kind_and_reference_embeddings_retained: true,
    encoder_input: 'x_i=h_i=W_kind u_i+E_kind[kind_i]; no additional array-position term'}} : {}),
  categorical_tables: 'One learned table per (record_kind, logical field); fixed vocab IDs retain their declared meaning.',
  state_tables: 'One learned 3x4 table per (record_kind, logical field); shared by instances of that field, not across fields.',
  reference_tables: 'One learned N_namespace x32 table per typed namespace; all roles targeting the same local object use the same vector. N_namespace is a runtime-capacity setting, not a change in vector width.',
  reference_namespaces: effects.dictionaries.reference_namespace.map(x => x.value),
  runtime_dictionaries: {request_kind: ['ACTION_SELECTION', 'REPLACEMENT_SELECTION'], side: ['SELF', 'OPPONENT'],
    action_kind: ['MOVE', 'SWITCH'], observed_status: ['NONE', 'BRN', 'PAR', 'PSN', 'TOX', 'SLP', 'FRZ', 'FNT']},
  dictionary_rule: 'Reuse the declared v0.5 dictionary for MOVE/ECR fields; runtime.* IDs follow the explicit array order in this version. Out-of-dictionary values are errors, not observation UNKNOWN.',
  value_states: contract.accepted.value_states,
  unknown_reasons: contract.accepted.unknown_reasons,
  field_encoding: 'concat(valid_value_representation, field_state_embedding, reason_bit_1, reason_bit_2)',
  invalid_value_rule: 'UNKNOWN/NOT_APPLICABLE use an exact zero value channel without looking up a placeholder category/reference. Never multiply NaN by zero. Known numeric values must be finite.',
  state_reason_rule: 'KNOWN and NOT_APPLICABLE have reason bits00; UNKNOWN has at least one declared reason. Padding is separate.',
  numeric_rule: 'Apply the declared divisor once to raw units; preserve signed values and values above1. v0.5 conditional unit/divisor rules remain in force.',
  tensor_dtypes: {category_state_reference_ids: 'int64', normalized_numbers_and_model_input: 'float32', reason_and_padding_masks: 'bool; reason bits cast to float32 when concatenated'},
  record_encoding: 'u_i=concat(self_ref,owner_ref,body_fields_in_declared_order); h_i=W_kind u_i+E_kind[kind_i]',
  record_kind_embedding_shape: [8, dimensions.record], projection_bias: false,
  layout_order: contract.group_order, sort_keys: contract.sort_keys,
  records: compiled,
  all_projection_weights: Object.values(compiled).reduce((s, x) => s + x.projection_weights, 0),
  total_model_parameters: 'NOT_COMPUTED: encoder block settings and reference capacities are not frozen by this vectorization design.',
  scope_notes: [
    adopted ? 'ENTITY level and distinct current/last-public HP/status columns are adopted layout details.' : 'ENTITY level and distinct current/last-public HP/status columns make the existing semantic choices concrete; these new layout details remain part of the review proposal.',
    'Self current HP/stats require own-client evidence. Opponent exact HP/stats stay UNKNOWN; no private-team completion.',
    'Last-public columns describe past revealed evidence, not guaranteed current values. They are not a battle-event sequence.',
    'Public related item/ability rules continue through the selected EFFECT/CONDITION/RELATION path. No new full item/ability/name embedding channel is added.',
    'CURRENT_EFFECT parameters_ref points to a selected EFFECT definition; existing holder/layer/time semantics are retained.',
    'A second type absent by definition is NOT_APPLICABLE. Known healthy status is category NONE, not UNKNOWN. Faint status remains FNT when that is the public value.',
    'MOVE flags have independent scalar state/reason blocks. Existing fixed ECR vectors retain one block-level state/reason as specified, not arbitrary per-column replication.',
    noPosition ? 'No separate absolute/relative array positional encoding or positional attention bias. Encoder block settings, sequence/reference capacities, action-selection rule and training settings remain pending.' : 'Position encoding, encoder depth/heads/FFN/dropout, sequence/reference capacities, action-selection rule and training settings remain separate model/runtime topics.',
    'No live observation extractor, model, training or battle evaluation is implemented here.'
  ],
};
const output = adopted ? (noPosition ? 'docs/record-vectorization-v1.1.json' : 'docs/record-vectorization-v1.json') : 'docs/record-vectorization-proposal-v1.json';
fs.writeFileSync(path.join(root, output), `${JSON.stringify(result, null, 2)}\n`);
console.log(JSON.stringify({output, dimensions, widths: Object.fromEntries(Object.entries(compiled).map(([k, v]) => [k, v.content_width])), all_projection_weights: result.all_projection_weights}, null, 2));
