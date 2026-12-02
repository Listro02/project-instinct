// Project-owned adapter for the pinned Showdown server. No upstream files are patched.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const plan = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const contexts = new Map();
let index = 0;
const emit = (kind, data) => fs.appendFileSync(path.join(plan.output_dir, 'events.jsonl'),
  JSON.stringify({kind, ...data}) + '\n');
const entry = require(path.join(plan.server_dir, 'dist/server/index.js'));

entry.readyPromise.then(() => {
  if (plan.lifecycle) {
    // Observer only: preserve the original return value/exceptions and all game rules.
    // subprocesses=0 keeps simulator and this adapter in the same process.
    const {Battle} = require(path.join(plan.server_dir, 'dist/sim/battle.js'));
    const originalChoose = Battle.prototype.choose;
    Battle.prototype.choose = function (player, input) {
      const accepted = originalChoose.call(this, player, input);
      emit('engine_choice', {player, input, accepted: accepted === true, seed: this.prngSeed});
      return accepted;
    };
  }
  const {RoomBattle} = require(path.join(plan.server_dir, 'dist/server/room-battle.js'));
  const originalReceive = RoomBattle.prototype.receive;
  RoomBattle.prototype.receive = function (lines) {
    const context = contexts.get(this.roomid);
    if (context && lines[0] === 'end') {
      const actual = JSON.parse(lines[1]);
      const startLine = actual.inputLog.find(line => line.startsWith('>start '));
      const start = startLine ? JSON.parse(startLine.slice(7)) : null;
      const expected = context.seed.join(',');
      const evidence = {
        ...context, battle_id: this.roomid, engine_seed: actual.seed,
        input_start_seed: start?.seed, verified: actual.seed === expected && start?.seed === expected,
        winner: actual.winner, turns: actual.turns, input_log: actual.inputLog,
      };
      fs.writeFileSync(path.join(plan.output_dir, `${this.roomid}.json`), JSON.stringify(evidence, null, 2));
      emit('engine_end', {battle_id: this.roomid, index: context.index, verified: evidence.verified});
    }
    return originalReceive.call(this, lines);
  };
  const originalCreate = global.Rooms.createBattle;
  global.Rooms.createBattle = function (options) {
    if (options.format !== 'gen4ou' || index >= plan.seeds.length ||
        JSON.stringify(options.players.map(p => p.user.name)) !== JSON.stringify(plan.players)) {
      throw new Error('Battle does not match the bounded Instinct seed plan');
    }
    const seed = plan.seeds[index];
    // RoomBattleOptions.seed reaches Battle's constructor before player setup or first turn.
    const room = originalCreate.call(this, {...options, seed: seed.join(',')});
    if (!room?.battle) throw new Error('Seeded battle creation failed');
    contexts.set(room.roomid, {index: index + 1, seed});
    emit('seed_assigned', {battle_id: room.roomid, index: index + 1, seed});
    index++;
    return room;
  };
  fs.writeFileSync(path.join(plan.output_dir, 'ready.json'), JSON.stringify({ready: true}));
}).catch(error => { console.error(error); process.exit(1); });
