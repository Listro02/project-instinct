const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const root = path.resolve(__dirname, '..');
const config = JSON.parse(fs.readFileSync(path.join(root, 'config/showdown.json'), 'utf8'));
const server = path.resolve(root, config.directory);
const {Dex} = require(path.join(server, 'dist/sim/dex.js'));
const {Teams} = require(path.join(server, 'dist/sim/teams.js'));
const {TeamValidator} = require(path.join(server, 'dist/sim/team-validator.js'));
const dex = Dex.forFormat('gen4ou');
const format = dex.formats.get('gen4ou');
const rules = dex.formats.getRuleTable(format);
const gitArgs = ['-c', `safe.directory=${root.replaceAll('\\', '/')}`, '-c', `safe.directory=${server.replaceAll('\\', '/')}`];
const revision = cp.execFileSync('git', [...gitArgs, 'rev-parse', 'HEAD'], {cwd: server, encoding: 'utf8'}).trim();
if (revision !== config.revision || config.format !== 'gen4ou') throw Error('Pinned format or revision mismatch');
const required = ['speciesclause', 'nicknameclause', 'ohkoclause', 'evasionitemsclause', 'evasionmovesclause',
  'evasionabilitiesclause', 'batonpassstattrapclause', 'freezeclausemod', 'sleepmovesclause', 'endlessbattleclause'];
for (const rule of required) if (!rules.has(rule)) throw Error(`Missing rule: ${rule}`);
if (rules.has('sleepclausemod') || rules.has('teampreview')) throw Error('Unexpected sleep or team-preview rule');
const checks = [];
const baseA = Teams.import(fs.readFileSync(path.join(root, 'fixtures/teams/smoke-a.txt'), 'utf8'));
const baseB = Teams.import(fs.readFileSync(path.join(root, 'fixtures/teams/smoke-b.txt'), 'utf8'));
function check(name, team, allowed, expectedText = '') {
  const problems = TeamValidator.get('gen4ou').validateTeam(structuredClone(team)) || [];
  const passed = (problems.length === 0) === allowed && (!expectedText || problems.some(p => p.includes(expectedText)));
  checks.push({name, expected: allowed ? 'accepted' : 'rejected', passed, problems});
}
function change(base, index, patch) {
  const team = structuredClone(base);
  Object.assign(team[index], patch);
  return team;
}
check('existing smoke-a is valid', baseA, true);
check('existing smoke-b including non-boosting Baton Pass is valid', baseB, true);
check('duplicate species rejected', change(baseA, 1, structuredClone(baseA[0])), false, 'Species Clause');
check('sleep-inducing Spore rejected', change(baseB, 3, {moves: ['Spore', 'Focus Punch', 'Seed Bomb', 'Mach Punch']}), false, 'Spore');
check('self-sleep Rest remains allowed', change(baseB, 0, {moves: ['Rest', 'Earthquake', 'Ice Beam', 'Surf']}), true);
check('OHKO Fissure rejected', change(baseB, 0, {moves: ['Fissure', 'Earthquake', 'Ice Beam', 'Surf']}), false, 'Fissure');
check('evasion Double Team rejected', change(baseA, 0, {moves: ['Double Team', 'Close Combat', 'Extreme Speed', 'Crunch']}), false, 'Double Team');
check('evasion item Bright Powder rejected', change(baseA, 0, {item: 'Bright Powder'}), false, 'Bright Powder');
check('evasion ability Sand Veil rejected', change(baseA, 3, {
  species: 'Cacturne', ability: 'Sand Veil', moves: ['Needle Arm', 'Sucker Punch', 'Spikes', 'Substitute'],
}), false, 'Sand Veil');
check('Baton Pass plus stat-boosting Agility rejected', change(baseB, 4, {moves: ['Thunderbolt', 'Shadow Ball', 'Agility', 'Baton Pass']}), false, 'Baton Pass');
check('Quick Claw rejected', change(baseA, 0, {item: 'Quick Claw'}), false, 'Quick Claw');
check('Soul Dew rejected', change(baseA, 0, {item: 'Soul Dew'}), false, 'Soul Dew');
check('Swagger rejected', change(baseA, 0, {moves: ['Swagger', 'Close Combat', 'Extreme Speed', 'Crunch']}), false, 'Swagger');
check('Uber Mewtwo rejected', change(baseA, 5, {species: 'Mewtwo', ability: 'Pressure'}), false, 'Mewtwo');
check('low-usage species Quagsire is not excluded merely by usage tier', change(baseB, 0, {
  species: 'Quagsire', ability: 'Water Absorb', moves: ['Surf', 'Earthquake', 'Ice Beam', 'Toxic'],
}), true);
const namedRules = [...rules].filter(([key]) => !/^[+*\-]/.test(key)).map(([id, inheritedFrom]) => {
  const data = dex.formats.get(id);
  return {id, name: data.name, description: data.desc || '', inherited_from: inheritedFrom};
});
const result = {
  checked_at: new Date().toISOString(), purpose: 'Resolved DPP OU rules and representative team-validation checks; no performance evaluation',
  server_revision: revision, format: format.id, mod: format.mod, game_type: format.gameType,
  direct_ruleset: format.ruleset, direct_banlist: format.banlist,
  effective_rules: namedRules, effective_rule_entries: [...rules],
  value_rules: [...rules.valueRules], old_sleep_clause_active: rules.has('sleepclausemod'),
  team_preview_active: rules.has('teampreview'),
  species_excluded_by_species_ban_rules: dex.species.all().filter(s => s.exists && s.gen <= 4 && !s.isNonstandard && rules.isBannedSpecies(s)).map(s => ({name: s.name, tier: s.tier})),
  representative_usage_tier: {species: 'Quagsire', tier: dex.species.get('Quagsire').tier},
  validation_checks: checks,
  status: checks.every(c => c.passed) ? 'passed' : 'failed',
  limitations: ['No full battle simulation in this check; freeze and endless-battle enforcement inspected in resolved rules/source only',
    'Representative team cases, not an exhaustive check of move availability or all battle mechanics',
    'Current upstream DPP OU definition compared via official web sources; no claim that all engine code matches upstream HEAD'],
};
fs.writeFileSync(path.join(root, 'work/gen4ou-rules-review.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify({status: result.status, revision, checks: checks.length, failed: checks.filter(c => !c.passed),
  rules: namedRules.map(r => r.name), species_bans: result.species_excluded_by_species_ban_rules}, null, 2));
if (result.status !== 'passed') process.exitCode = 1;
