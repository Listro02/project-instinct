// Offline wire-format regression: no server, games, training or source mutation.
const fs = require('fs');
const path = require('path');
const root = path.resolve(__dirname, '..');
const {Teams, Dex, TeamValidator} = require(path.join(root, 'work/pokemon-showdown/dist/sim'));
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const rows = input.map(row => {
  const canonical = Teams.import(row.text);
  const wire = Teams.unpack(row.client_packed);
  const inspect = sets => sets.map(s => ({species:s.species, moves:[...s.moves], ivs:s.ivs ? {...s.ivs} : null,
    hidden_power:Dex.mod('gen4').getHiddenPower({hp:31,atk:31,def:31,spa:31,spd:31,spe:31,...s.ivs})}));
  const imported_before = inspect(canonical), wire_before = inspect(wire);
  const imported_errors = TeamValidator.get('gen4ou').validateTeam(canonical) || [];
  const wire_errors = TeamValidator.get('gen4ou').validateTeam(wire) || [];
  return {...row, imported_before, wire_before, imported_errors, wire_errors,
    imported_after:inspect(canonical), wire_after:inspect(wire)};
});
fs.writeFileSync(process.argv[3],JSON.stringify({scope:'offline-import-vs-wire',rows},null,2)+'\n');
console.log(JSON.stringify(rows.map(r=>({team:r.id,split:r.split,imported_errors:r.imported_errors,wire_errors:r.wire_errors}))));
