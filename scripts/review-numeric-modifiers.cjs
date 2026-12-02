// Static specification/source audit; no battle, observation encoder, or model execution.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const cp = require('child_process');
const root = path.resolve(__dirname, '..');
const read = p => JSON.parse(fs.readFileSync(path.join(root, p), 'utf8'));
const hash = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const config = read('config/showdown.json');
const engine = path.resolve(root, config.directory);
const git = args => cp.execFileSync('git', ['-c', `safe.directory=${engine.replaceAll('\\', '/')}`, ...args], {cwd: engine, encoding: 'utf8'}).trim();
const revision = git(['rev-parse', 'HEAD']);
const contractPath = 'docs/input-contract-review.json';
const contract = read(contractPath);
const paths = ['data/mods/gen4/abilities.ts', 'data/mods/gen4/moves.ts', 'sim/battle-actions.ts', 'sim/pokemon.ts'];
const sources = Object.fromEntries(paths.map(p => [p, fs.readFileSync(path.join(engine, p), 'utf8')]));
const checks = [];
function check(name, pass) { checks.push({name, pass: Boolean(pass)}); }
function evidence(p, snippet) {
  const text = sources[p];
  const offset = text.indexOf(snippet);
  check(`source:${snippet}`, offset >= 0);
  return {path: `${config.directory}/${p}`, line: offset < 0 ? null : text.slice(0, offset).split('\n').length, snippet};
}
check('engine_revision_matches_config', revision === config.revision);
check('engine_tracked_files_clean', git(['status', '--porcelain', '--untracked-files=no']) === '');
const common = contract.field_groups_review.effect_common;
const reused = ['effect_kind', 'operation', 'source_ref', 'target_ref', 'target_scope', 'trigger', 'timing', 'condition_ref', 'argument_refs'];
check('common_structure_fields_present_in_review_snapshot', reused.every(f => common.includes(f)));
const flatFields = Object.values(contract.field_groups_review).flat();
check('generic_numeric_value_not_yet_declared_in_review_snapshot', !flatFields.includes('numeric_value') && !flatFields.includes('modifier_value'));
const cases = [
  {id: 'secondary_probability', proposed_kind: 'SECONDARY_PROBABILITY_MODIFIER', operation: 'MULTIPLY', raw_value: 2, input_value: 2, unit: 'dimensionless', target: 'each linked secondary EFFECT.nominal_probability', evidence: [evidence(paths[0], 'if (move.secondaries && move.id !== \'chatter\')'), evidence(paths[0], 'if (secondary.chance) secondary.chance *= 2;')]},
  {id: 'reflect_damage', proposed_kind: 'DAMAGE_MODIFIER', operation: 'MULTIPLY', raw_value: 0.5, input_value: 0.5, unit: 'dimensionless', target: 'incoming physical damage to linked protected side; not base power', evidence: [evidence(paths[1], "this.debug('Reflect weaken');"), evidence(paths[1], 'return this.chainModify(0.5);')]},
  {id: 'explosion_defense', proposed_kind: 'DEFENSE_FOR_DAMAGE_MODIFIER', operation: 'MULTIPLY', raw_value: 0.5, input_value: 0.5, unit: 'dimensionless', target: 'defense used for linked candidate damage calculation; not persistent defense stage', evidence: [evidence(paths[2], "if (this.battle.gen <= 4 && ['explosion', 'selfdestruct'].includes(move.id) && defenseStat === 'def')"), evidence(paths[2], 'defense = this.battle.clampIntRange(Math.floor(defense / 2), 1);')]},
  {id: 'pressure_extra_pp', proposed_kind: 'PP_COST', operation: 'ADD', raw_value: 1, input_value: 1 / 40, unit: 'PP', target: 'PP-consuming owned MOVE instance, including caller when selected by engine dispatch', evidence: [evidence(paths[0], 'onDeductPP(target, source)'), evidence(paths[2], 'pokemon.deductPP(callerMoveForPressure || moveOrMoveName, extraPP);'), evidence(paths[3], "if (move.flags['mustpressure'])")]},
];
check('review_examples_follow_adopted_transforms', cases.every(c => c.input_value === (c.unit === 'PP' ? c.raw_value / 40 : c.raw_value)));
const basePpEvidence = [evidence(paths[3], 'if (!amount) amount = 1;'), evidence(paths[2], 'if (!pokemon.deductPP(baseMove, null, target)')];
const report = {
  schema_version: 'numeric-modifier-static-review-0.1', date: '2026-11-20',
  status: 'proposal_not_adopted_schema', runtime_implemented: false,
  provenance: {revision, expected_revision: config.revision, format: config.format,
    script_sha256: hash(__filename), review_contract_sha256: hash(path.join(root, contractPath)),
    source_files: paths.map(p => ({path: `${config.directory}/${p}`, sha256: hash(path.join(engine, p))}))},
  scope: 'Source-anchor and existing logical-field audit only; no complete mechanics equivalence, compiled engine, runtime observation, or neural validation.',
  reused_fields: reused,
  proposed_common_field: {name: 'numeric_value', state_per_field: true, name_and_dictionary_not_adopted: true},
  cases,
  base_pp_cost_evidence: basePpEvidence,
  additional_finding: 'Ordinary base PP cost 1 is not current/max PP. If provided as a rule, PP_COST SET 1/40 can reuse numeric_value; ADD 1/40 is the conditional Pressure increment. SET is cost initialization, not setting remaining PP.',
  checks, result: {passed: checks.filter(c => c.pass).length, total: checks.length},
};
if (checks.some(c => !c.pass)) throw new Error(JSON.stringify(report.result));
const out = path.join(root, 'docs/validation/2026-11-20-numeric-modifier-review.json');
fs.writeFileSync(out, JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify({report: path.relative(root, out), ...report.result}));
