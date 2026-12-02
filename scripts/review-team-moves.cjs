// Static Gen 4 move inventory. Does not run battles or change team sets.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const cp = require('child_process');
const root = path.resolve(__dirname, '..');
const read = p => fs.readFileSync(path.join(root, p), 'utf8');
const sha = x => crypto.createHash('sha256').update(x).digest('hex');
const config = JSON.parse(read('config/showdown.json'));
const server = path.resolve(root, config.directory);
const gitArgs = ['-c', `safe.directory=${root.replaceAll('\\', '/')}`, '-c', `safe.directory=${server.replaceAll('\\', '/')}`];
const revision = cp.execFileSync('git', [...gitArgs, 'rev-parse', 'HEAD'], {cwd: server, encoding: 'utf8'}).trim();
if (revision !== config.revision || config.format !== 'gen4ou') throw Error('Pinned revision/format mismatch');
const dirty = cp.execFileSync('git', [...gitArgs, 'status', '--porcelain', '--untracked-files=no'], {cwd: server, encoding: 'utf8'}).trim();
if (dirty) throw Error('Tracked engine source is modified');
const {Dex} = require(path.join(server, 'dist/sim/dex.js'));
const {Teams} = require(path.join(server, 'dist/sim/teams.js'));
const {TeamValidator} = require(path.join(server, 'dist/sim/team-validator.js'));
const dex = Dex.forFormat('gen4ou');
const assignments = {
  A: {train: ['T01', 'T26'], dev: ['T09'], test: ['T22']},
  B: {train: ['T10', 'T18'], dev: ['T29'], test: ['T02']},
  C: {train: ['T03', 'T15'], dev: ['T16'], test: ['T19']},
  D: {train: ['T11', 'T27'], dev: ['T04'], test: ['T08']},
};
const catalogs = ['docs/validation/2026-11-18-team-catalog.json', 'docs/validation/2026-11-18-additional-team-candidates.json'];
const candidates = new Map(catalogs.flatMap(p => JSON.parse(read(p)).candidates).map(c => [c.id, c]));
const teams = [], occurrences = [], unique = new Map();
for (const [group, splits] of Object.entries(assignments)) {
  for (const [split, ids] of Object.entries(splits)) for (const id of ids) {
    const c = candidates.get(id);
    const bytes = fs.readFileSync(path.join(root, c.team_file));
    if (sha(bytes) !== c.sha256) throw Error(`${id}: source hash changed`);
    const imported = Teams.import(bytes.toString('utf8'));
    const normalized = structuredClone(imported);
    const problems = TeamValidator.get('gen4ou').validateTeam(normalized);
    if (problems?.length) throw Error(`${id}: ${problems.join('; ')}`);
    if (imported.length !== 6) throw Error(`${id}: not six members`);
    teams.push({id, group, split, name: c.name, source: c.source, team_file: c.team_file, sha256: c.sha256});
    imported.forEach((mon, member) => {
      if (mon.moves.length !== 4) throw Error(`${id}: not four moves`);
      mon.moves.forEach((name, slot) => {
        const move = dex.moves.get(name);
        if (!move.exists || move.gen > 4) throw Error(`Unexpected move: ${name}`);
        // Dex collapses variant IDs to hiddenpower; preserve the imported type.
        const key = move.id === 'hiddenpower' ? `hiddenpower${move.type.toLowerCase()}` : move.id;
        const occurrence = {team: id, group, split, member_slot: member + 1, species: mon.species,
          move_slot: slot + 1, imported_name: name, move_id: key};
        if (key.startsWith('hiddenpower')) {
          occurrence.hidden_power = dex.getHiddenPower(normalized[member].ivs);
          if (occurrence.hidden_power.type.toLowerCase() !== move.type.toLowerCase()) throw Error('Hidden Power type/IV mismatch');
        }
        occurrences.push(occurrence);
        if (!unique.has(key)) unique.set(key, move);
      });
    });
  }
}
const chain = [];
for (let d = dex; ; d = Dex.mod(d.parentMod)) {
  d.includeData();
  chain.push(d.currentMod);
  if (!d.parentMod) break;
}
function plain(value, keepFunctions = false) {
  if (typeof value === 'function') return keepFunctions ? value.toString() : undefined;
  if (Array.isArray(value)) return value.map(v => plain(v, keepFunctions));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value)
    .map(([k, v]) => [k, plain(v, keepFunctions)]).filter(([, v]) => v !== undefined));
  return value;
}
function callbackPaths(value, prefix = '') {
  if (!value || typeof value !== 'object') return [];
  return Object.entries(value).flatMap(([k, v]) => typeof v === 'function' ? [`${prefix}${k}`]
    : v && typeof v === 'object' ? callbackPaths(v, `${prefix}${k}.`) : []);
}
const sourceFiles = chain.map(mod => mod === 'base' ? 'data/moves.ts' : `data/mods/${mod}/moves.ts`)
  .filter(p => fs.existsSync(path.join(server, p)));
const moves = [...unique].sort(([a], [b]) => a.localeCompare(b)).map(([id, move]) => {
  const lookup = id.startsWith('hiddenpower') ? 'hiddenpower' : id;
  const sources = sourceFiles.flatMap(file => {
    const lines = fs.readFileSync(path.join(server, file), 'utf8').split('\n');
    const start = lines.findIndex(l => l.startsWith(`\t${lookup}: {`));
    if (start < 0) return [];
    let end = start + 1;
    while (end < lines.length && !/^\t[a-z0-9]+: \{/.test(lines[end]) && !/^};/.test(lines[end])) end++;
    return [{file, line: start + 1, url: `${config.repository.replace(/\.git$/, '')}/blob/${revision}/${file}#L${start + 1}`,
      local_excerpt: lines.slice(start, end).join('\n')}];
  });
  return {id, resolved: plain(move), callbacks: callbackPaths(move), sources,
    local_resolved_with_callbacks: plain(move, true)};
});
const commonFiles = ['sim/dex.ts', 'sim/dex-moves.ts', 'sim/pokemon.ts', 'sim/battle-actions.ts', 'data/scripts.ts', 'data/conditions.ts', 'data/items.ts', 'data/abilities.ts',
  ...chain.filter(m => m !== 'base').map(m => `data/mods/${m}/scripts.ts`),
  ...chain.filter(m => m !== 'base').map(m => `data/mods/${m}/conditions.ts`),
  ...chain.filter(m => m !== 'base').map(m => `data/mods/${m}/items.ts`),
  ...chain.filter(m => m !== 'base').map(m => `data/mods/${m}/abilities.ts`)].filter(p => fs.existsSync(path.join(server, p)));
const weightModifiers = {
  abilities: dex.abilities.all().filter(a => a.exists && a.gen <= 4 && a.onModifyWeight).map(a => a.id),
  items: dex.items.all().filter(i => i.exists && i.gen <= 4 && i.onModifyWeight).map(i => i.id),
  moves: dex.moves.all().filter(m => m.exists && m.gen <= 4 && m.condition?.onModifyWeight).map(m => m.id),
};
const selectedSpecies = [...new Set(occurrences.map(o => o.species))].sort().map(name => {
  const s = dex.species.get(name);
  return {species: name, public_weight_kg: s.weightkg};
});
const result = {purpose: 'Static move inventory and resolved pinned Gen 4 data; no battles/training',
  format: config.format, revision, engine_tracked_source_clean: !dirty, inheritance_chain: chain,
  script_sha256: sha(fs.readFileSync(__filename)), catalogs: catalogs.map(p => ({path: p, sha256: sha(read(p))})),
  engine_files: [...sourceFiles, ...commonFiles].map(p => ({path: p, sha256: sha(fs.readFileSync(path.join(server, p)))})),
  compiled_engine_files: [...sourceFiles, ...commonFiles].map(p => p.replace(/\.ts$/, '.js'))
    .map(p => ({path: `dist/${p}`, sha256: sha(fs.readFileSync(path.join(server, 'dist', p)))})),
  runtime: {node: process.version, platform: process.platform}, teams, occurrences, moves};
result.gen4_weight_modifier_entries = weightModifiers;
result.selected_species_public_weight = selectedSpecies;
fs.mkdirSync(path.join(root, 'work/move-review'), {recursive: true});
fs.writeFileSync(path.join(root, 'work/move-review/engine.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify({teams: teams.length, occurrences: occurrences.length, unique_moves: moves.length,
  inheritance: chain, ids: moves.map(m => m.id)}));
