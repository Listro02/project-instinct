// Public static set check only: no battle, no file mutation, no runtime setting changes.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const root = path.resolve(__dirname, '..');
const sha = file => crypto.createHash('sha256').update(fs.readFileSync(path.join(root,file))).digest('hex');
const {Dex, Teams, TeamValidator} = require(path.join(root, 'work/pokemon-showdown/dist/sim'));
const registry = JSON.parse(fs.readFileSync(path.join(root,'config/research/teams-v1.json'),'utf8'));
const rows = [];
const sources = {};
for (const team of registry.teams) {
  sources[team.team_file] = sha(team.team_file);
  if (sources[team.team_file] !== team.sha256) throw Error('Team source hash mismatch: '+team.id);
  const sets = Teams.import(fs.readFileSync(path.join(root,team.team_file),'utf8').replace(/^\uFEFF/,''));
  const problems = new TeamValidator('gen4ou').validateTeam(sets);
  if (problems) throw Error(team.id+': '+problems.join('; '));
  for (const set of sets) {
    if (set.moves.some(m => Dex.moves.get(m).id.startsWith('hiddenpower'))) {
      rows.push({team:team.id,species:set.species,...Dex.mod('gen4').getHiddenPower(set.ivs)});
    }
  }
}
const result = {date:'2026-11-25',scope:'selected set validation and Hidden Power check; no battles',
  command:'node scripts/audit_selected_hidden_power.cjs',node_version:process.version,
  showdown_revision:JSON.parse(fs.readFileSync(path.join(root,'config/showdown.json'),'utf8')).revision,
  source_sha256:{...sources,'config/research/teams-v1.json':sha('config/research/teams-v1.json'),
    'scripts/audit_selected_hidden_power.cjs':sha('scripts/audit_selected_hidden_power.cjs')},
  count:rows.length,rows,all_power_70:rows.every(r=>r.power===70)};
fs.writeFileSync(path.join(root,'docs/validation/2026-11-25-selected-hidden-power-audit.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({sets_checked:result.count,all_power_70:result.all_power_70,team_source_hashes_checked:Object.keys(sources).length}));
