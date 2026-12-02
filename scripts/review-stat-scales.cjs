// Public Gen 4 stat bounds for input-scale discussion; no battles or team changes.
const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const root = path.resolve(__dirname, '..');
const config = JSON.parse(fs.readFileSync(path.join(root, 'config/showdown.json'), 'utf8'));
const server = path.resolve(root, config.directory);
const gitArgs = ['-c', `safe.directory=${server.replaceAll('\\', '/')}`];
const revision = cp.execFileSync('git', [...gitArgs, 'rev-parse', 'HEAD'], {cwd: server, encoding: 'utf8'}).trim();
if (revision !== config.revision || config.format !== 'gen4ou') throw Error('Pinned revision/format mismatch');
const dirty = cp.execFileSync('git', [...gitArgs, 'status', '--porcelain', '--untracked-files=no'], {cwd: server, encoding: 'utf8'}).trim();
if (dirty) throw Error('Tracked engine source is modified');
const {Dex} = require(path.join(server, 'dist/sim/dex.js'));
const {Battle} = require(path.join(server, 'dist/sim/battle.js'));
const dex = Dex.forFormat(config.format);
const species = dex.species.all().filter(s => s.exists && s.gen >= 1 && s.gen <= 4 && (!s.isNonstandard || s.isNonstandard === 'Past'));
const ids = ['hp', 'atk', 'def', 'spa', 'spd', 'spe'];
const natures = {hp: 'Hardy', atk: 'Adamant', def: 'Bold', spa: 'Modest', spd: 'Calm', spe: 'Timid'};
// statModify uses the battle's integer truncation, nature lookup and rule table only.
const context = {dex, ruleTable: new Map(), trunc: (n, bits = 32) => (n >>> 0) % (2 ** bits)};
const rows = ids.map(stat => {
  const set = {
    level: 100,
    ivs: Object.fromEntries(ids.map(k => [k, 31])),
    evs: Object.fromEntries(ids.map(k => [k, k === stat ? 252 : 0])),
    nature: natures[stat],
  };
  const raw = s => s.id === 'shedinja' && stat === 'hp' ? 1 : Battle.prototype.statModify.call(context, s.baseStats, set, stat);
  const maxBase = Math.max(...species.map(s => s.baseStats[stat]));
  const maxRaw = Math.max(...species.map(raw));
  return {stat, max_base: maxBase, base_examples: species.filter(s => s.baseStats[stat] === maxBase).map(s => s.name),
    max_raw: maxRaw, raw_examples: species.filter(s => raw(s) === maxRaw).map(s => s.name)};
});
const result = {
  purpose: '정규화 후보 근거를 위한 공개 규칙의 수치 검토. 학습·성능 측정 아님.',
  command: 'node scripts/review-stat-scales.cjs',
  showdown_revision: revision, format_for_dex: config.format,
  scope: '1~4세대의 표준 종/폼. OU 금지 종도 포함하며 OU 허용 집합의 최대치라고 주장하지 않음.',
  species_and_forms: species.length,
  conditions: '레벨100, 해당 IV31, 해당 EV252, 비HP는 상승 성격. 각 열의 독립 최대치이며 모든 능력치를 동시에 최대로 육성한다는 뜻이 아님.',
  excludes: '능력치 단계, 도구·특성·날씨 등의 전투 중 보정. 엔진 statModify에 없는 껍질몬 HP1 예외를 명시 적용.',
  source: `https://github.com/smogon/pokemon-showdown/blob/${revision}/sim/battle.ts`,
  rows,
};
const output = path.join(root, 'docs/validation/2026-11-23-stat-scales.json');
fs.writeFileSync(output, `${JSON.stringify(result, null, 2)}\n`);
console.log(JSON.stringify({output: path.relative(root, output), rows}, null, 2));
