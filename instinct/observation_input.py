"""Current player observation -> selected typed records, without private completion."""
from __future__ import annotations

import copy
import math
import re

from poke_env.data import GenData

from instinct.model_input import InputSchema, Sample, Ref, Value, KINDS, KNOWN, known, unknown, na
from instinct.visibility import matching_move, hp_fraction


def ident(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


class ObservationInput:
    def __init__(self, schema=None):
        self.schema = schema or InputSchema()
        d = self.schema.definitions
        self.fragments = {r["audit_id"]: r for r in d["moves"] + d["generated_moves"] + d["reactions"] + d.get('environment',[])}

    def __call__(self, observation):
        if observation["gen"] != 4 or observation["wait"]:
            raise ValueError("Only actual gen4 selection requests are model inputs")
        return _Build(self, observation).build()


class _Build:
    def __init__(self, adapter, obs):
        self.adapter, self.s, self.obs = adapter, adapter.schema, obs
        self.sample = Sample()
        self.sample.audit = dict(unencoded_weather=bool(obs.get("weather")), excluded_raw_effects=[], selected_moves=[])
        self.entities, self.mons, self.sides, self.moves, self.move_ids, self.move_refs = {}, {}, {}, {}, {}, {}
        self.context = self.s.record(self.sample, "CONTEXT").fields["self_ref"].value
        for ns in ("SIDE", "BATTLE_SLOT"):
            for _ in range(2): self.sample.allocate(ns)
        self.move_jobs = []
        self.public = obs.get('public_state') or {}
        if self.public.get('pp_disagreements'):
            raise ValueError('Public PP tracking disagreed with an authoritative own request')
        self.keys = {}

    def omitted(self, name, reason):
        self.sample.audit['excluded_raw_effects'].append(name)
        self.sample.audit.setdefault('omission_reasons',{})[name]=reason

    def cat(self, dictionary, value):
        return self.s.category(dictionary, value)

    def put(self, record, key, value):
        record.fields[key] = value

    def number(self, kind, key, value):
        spec = next(f for f in self.s.layouts[kind] if f["name"] == key)
        return unknown() if value is None else known(value / spec["divisor"])

    def entity_records(self):
        for side, team in enumerate((self.obs["team"], self.obs["opponent_team"])):
            for key, mon in team.items():
                record = self.s.record(self.sample, "ENTITY", self.context)
                ref = record.fields["self_ref"].value
                self.entities[key], self.mons[ref], self.sides[ref] = ref, mon, side
                self.keys[ref] = key
                record.fields.update(side=self.cat("runtime.side", "SELF" if side == 0 else "OPPONENT"),
                    active=known(int(mon["active"])), fainted=known(int(mon["fainted"])))
                for i in (0, 1):
                    t = mon["types"][i] if len(mon["types"]) > i else None
                    record.fields[f"type_{i+1}"] = self.cat("move_type", t.upper()) if t else na()
                record.fields["level"] = self.number("ENTITY", "level", mon.get("level"))
                for stat in ["hp", "atk", "def", "spa", "spd", "spe"]:
                    record.fields[f"base_{stat}"] = self.number("ENTITY", f"base_{stat}", mon["base_stats"].get(stat))
                for stat in ["atk", "def", "spa", "spd", "spe"]:
                    record.fields[f"own_stat_{stat}"] = self.number("ENTITY", f"own_stat_{stat}", mon.get("stats", {}).get(stat)) if side == 0 else unknown()
                for stat in ["atk", "def", "spa", "spd", "spe", "accuracy", "evasion"]:
                    record.fields[f"stage_{stat}"] = self.number("ENTITY", f"stage_{stat}", mon["boosts"].get(stat))
                for hp in ["current_hp", "max_hp"]:
                    record.fields[hp] = self.number("ENTITY", hp, mon.get(hp)) if side == 0 else unknown()
                current = side == 0 or mon["active"] or mon["fainted"]
                status = "FNT" if mon["fainted"] else (mon.get("status") or "NONE").upper()
                hp_known = mon.get("hp_fraction") is not None
                record.fields["current_hp_fraction"] = known(mon["hp_fraction"]) if current and hp_known else unknown()
                record.fields["current_status"] = self.cat("runtime.observed_status", status) if current else unknown()
                last_hp=hp_fraction(mon['hp_observation']['value']) if side and mon.get('hp_observation') else None
                record.fields["last_public_hp_fraction"] = known(last_hp) if side and last_hp is not None else (unknown() if side else na())
                last_status=(mon.get('status_evidence') or {}).get('value')
                last_status=(last_status or 'NONE').upper()
                record.fields["last_public_status"] = self.cat("runtime.observed_status", last_status) if side and mon.get("status_evidence") else (unknown() if side else na())
                if 'item_present' in record.fields:
                    item=mon['item']; evidence=item.get('evidence')
                    if side==0:
                        if item['status'] not in {'known','none'}: raise ValueError('Own current item state must be supplied')
                        record.fields['item_present']=known(int(item['status']=='known'))
                    elif evidence is not None and evidence.get('value')==item.get('value') and item['status'] in {'known','none'}:
                        record.fields['item_present']=known(int(item['status']=='known'))
                    else: record.fields['item_present']=unknown()

    def canonical_move(self, move):
        name = ident(move["id"])
        if name.startswith("hiddenpower"):
            match = re.match(r"hiddenpower([a-z]+)?[0-9]*$", name)
            if not match or not match[1]:
                kind = move.get("type", "normal")
                return ("hiddenpower" + kind) if "hiddenpower" + kind in self.s.runtime["public_moves"] else "hiddenpower"
            return "hiddenpower" + match[1]
        return name

    def add_move(self, holder, move, original_slot, ephemeral=False):
        name = self.canonical_move(move)
        lookup = "hiddenpowerice" if name == "hiddenpower" else name
        if lookup not in self.s.runtime["public_moves"]:
            raise ValueError(f"Unsupported move in selected field: {name}")
        public = self.s.runtime["public_moves"][lookup]
        raw, categories = public["raw"], public["categories"]
        r = self.s.record(self.sample, "MOVE", holder)
        ref = r.fields["self_ref"].value
        self.move_ids[ref], self.move_refs.setdefault(holder, {})[original_slot] = name, ref
        self.moves[(holder, name)] = ref
        self.sample.audit["selected_moves"].append(name)
        for key, value in categories.items():
            r.fields[key] = na() if value == "NOT_APPLICABLE" else self.cat(key, value)
        if name == "hiddenpower": r.fields["move_type"] = unknown()
        r.fields["priority"] = self.number("MOVE", "priority", raw["priority"])
        for key, flag in zip(["protect_blockable", "bypasses_substitute", "makes_contact"], ["protect", "bypasssub", "contact"]):
            r.fields[key] = known(int(bool(raw.get("flags", {}).get(flag))))
        if categories["accuracy_mode"] == "NUMBER_CHECK":
            r.fields["nominal_accuracy"] = self.number("MOVE", "nominal_accuracy", raw["accuracy"])
        if categories["power_rule"] == "FIXED":
            r.fields["fixed_power"] = (unknown() if name.startswith("hiddenpower") and self.sides[holder] else
                                       self.number("MOVE", "fixed_power", raw["basePower"]))
        elif categories["damage_mode"] == "NORMAL_FORMULA":
            r.fields["conditional_base_power"] = self.number("MOVE", "conditional_base_power", raw["basePower"]) if raw["basePower"] else na()
            current, lower, upper = None, None, None
            if categories["power_rule"] == "TARGET_WEIGHT":
                opponent = self.opponent if self.sides[holder] == 0 else self.own
                if opponent is not None:
                    species = self.mons[opponent]["species"]
                    weight = GenData.from_gen(4).pokedex[species]["weightkg"]
                    current = 20 + 20 * sum(weight >= t for t in [10, 25, 50, 100, 200])
                lower, upper = (20, 120) if current is None else (None, None)
            elif categories["power_rule"] == "SPEED_RATIO": lower, upper = 1, 150
            elif categories["power_rule"] == "ACTION_ORDER": lower, upper = 50, 100
            elif categories["power_rule"] == "TARGET_SWITCH": lower, upper = 40, 80
            r.fields["current_nominal_power"] = self.number("MOVE", "current_nominal_power", current) if current is not None else unknown(branch=categories["power_rule"] in {'ACTION_ORDER','TARGET_SWITCH'})
            if lower is not None:
                r.fields["current_nominal_power_lower"] = self.number("MOVE", "current_nominal_power_lower", lower)
                r.fields["current_nominal_power_upper"] = self.number("MOVE", "current_nominal_power_upper", upper)
        if categories["fixed_damage_rule"] == "USER_LEVEL":
            r.fields["nominal_fixed_damage_hp"] = self.number("MOVE", "nominal_fixed_damage_hp", self.mons[holder].get("level"))
        if self.sides[holder] == 0 and not ephemeral:
            r.fields["own_current_pp"] = (self.number("MOVE", "own_current_pp", move.get("current_pp"))
                                           if move.get('pp_source')=='own_request' else unknown())
            tracked=next((v for k,v in self.public.get('own_pp',{}).get(self.keys[holder],{}).items() if matching_move(name,k)),None)
            if tracked is not None and tracked.get('value') is not None:
                r.fields['own_current_pp']=self.number('MOVE','own_current_pp',tracked['value'])
            # Active raw request is authoritative; max PP of held bench moves follows
            # the same pinned API/public PP rule used to initialize the client.
            max_pp = move.get("max_pp", math.floor(raw["pp"] * 8 / 5))
            if holder == self.own:
                request = next((m for m in self.obs["request"].get("active", [{}])[0].get("moves", []) if matching_move(name, m["id"])), None)
                if request and "pp" in request: r.fields["own_current_pp"] = self.number("MOVE", "own_current_pp", request["pp"])
                if request and "maxpp" in request: max_pp = request["maxpp"]
            r.fields["own_max_pp"] = self.number("MOVE", "own_max_pp", max_pp)
        elif self.sides[holder] and not ephemeral:
            r.fields["own_current_pp"] = r.fields["own_max_pp"] = na()
        self.move_jobs.append((lookup, ref, holder, self.sides[holder]))
        return ref

    def move_records(self):
        for holder, mon in self.mons.items():
            for slot, move in enumerate(mon["moves"]):
                if self.sides[holder] and not any(matching_move(move["id"], name) for name in mon.get("move_evidence", {})):
                    continue
                if self.sides[holder] and move["id"].startswith("hiddenpower") and move["id"] not in mon.get("move_evidence", {}):
                    move = dict(move, id="hiddenpower", type="normal")
                if move["id"] == "recharge":
                    self.sample.audit["excluded_raw_effects"].append("opponent_recharge_bookkeeping")
                    continue
                self.add_move(holder, move, slot, ephemeral=move["id"] == "struggle")
        for move in self.obs["available_moves"]:
            name = self.canonical_move(move)
            if (self.own, name) not in self.moves:
                if name != "struggle": raise ValueError("Candidate move not present in own known moves")
                self.add_move(self.own, move, 4, ephemeral=True)

    def add_fragment(self, name, owner, user, side, *, opponent=None, current=None, layer_count=None):
        fragment = self.adapter.fragments[name]
        nodes = copy.deepcopy(fragment["logical_for_audit"])
        if current is not None:
            nodes = [n for n in nodes if n["fields"].get("effect_kind") != "PP_COST"]
        slots = self.move_refs.get(user, {})
        aliases = {"CONTEXT:0": self.context, "ENTITY:0": user, "ENTITY:1": opponent,
                   "SIDE:0": self.sample.registry["SIDE"][side], "SIDE:1": self.sample.registry["SIDE"][1-side],
                   "BATTLE_SLOT:0": self.sample.registry["BATTLE_SLOT"][side], "BATTLE_SLOT:1": self.sample.registry["BATTLE_SLOT"][1-side],
                   "THIS_MOVE": owner if owner.namespace == "MOVE" else self.moves.get((user, name))}
        if owner.namespace=='CURRENT_EFFECT': aliases['CURRENT_EFFECT:0']=owner
        bound=[]
        if name=='ability:serenegrace':
            for r in self.sample.records:
                if r.kind=='EFFECT' and r.fields['owner_ref'].state==KNOWN and r.fields['owner_ref'].value.namespace=='MOVE':
                    move=r.fields['owner_ref'].value
                    if move in self.move_ids and self.move_refs.get(user) and move in self.move_refs[user].values() and r.fields['trigger'].state==KNOWN:
                        if self.s.dictionaries['trigger'][r.fields['trigger'].value]=='ATTACK_SECONDARY' and r.fields['nominal_probability'].state==KNOWN:
                            bound.append(r.fields['self_ref'].value)
        elif name=='ability:pressure' and self.mons[user]['active']:
            for move in self.sample.records:
                if move.kind!='MOVE': continue
                holder=move.fields['owner_ref'].value
                if self.sides[holder]==side or not self.mons[holder]['active']: continue
                move_ref=move.fields['self_ref'].value; move_name=self.move_ids[move_ref]
                if move_name=='struggle': continue
                raw=self.s.runtime['public_moves'].get(move_name,self.s.runtime['public_moves']['hiddenpowerice'])['raw']
                eligible=raw['target'] in {'all','allAdjacent','allAdjacentFoes','any','normal','randomNormal','scripted'} or raw.get('flags',{}).get('mustpressure')
                if eligible or move_name=='sleeptalk': bound.append(move_ref)
        if bound:
            original=next(n for n in nodes if n['kind']=='EFFECT')
            condition=next((n for n in nodes if n['kind']=='CONDITION'),None)
            nodes=[n for n in nodes if n['kind'] not in {'EFFECT','CONDITION'}]
            for i,target in enumerate(bound):
                alias=f'BOUND:{i}';aliases[alias]=target
                effect=copy.deepcopy(original);effect['key']=f'EFFECT:{i}'
                effect['fields'].update(target_ref=alias,target_scope='RELATED_EFFECT' if target.namespace=='EFFECT' else 'RELATED_MOVE')
                if condition:
                    check=copy.deepcopy(condition);check['key']=f'CONDITION:{i}'
                    check['fields']['subject_ref']=alias if target.namespace=='MOVE' else None
                    effect['fields']['condition_ref']=check['key'];nodes.append(check)
                nodes.append(effect)
        aliases.update({f"MOVE:{i}": ref for i, ref in slots.items()})
        for s in fragment["sets"]:
            aliases[f"SET:{s['id']}"] = self.sample.allocate("SET")
        # Sleep Talk pool membership is bound to this holder, not the source team's recipe slots.
        call_sets = {n["fields"]["target_ref"] for n in nodes if n["kind"] == "RELATION" and n["fields"].get("relation_kind") == "CALL_POOL_MEMBER"}
        nodes = [n for n in nodes if not (n["kind"] == "RELATION" and n["fields"].get("relation_kind") == "CALL_POOL_MEMBER")]
        for pool in sorted(call_sets):
            for slot, ref in slots.items():
                if self.move_ids[ref] not in {"sleeptalk", "struggle", "recharge"}:
                    nodes.append(dict(kind="RELATION", key=f"POOL:{pool}:{slot}", owner="THIS_MOVE", fields=dict(
                        relation_kind="CALL_POOL_MEMBER", source_ref=f"MOVE:{slot}", target_ref=pool)))
        records = []
        for node in nodes:
            record = self.s.record(self.sample, node["kind"])
            aliases[node["key"]] = record.fields["self_ref"].value
            records.append((node, record))
        def ref_value(key):
            if key is None: return na()
            if key not in aliases:
                if re.fullmatch(r"MOVE:[0-3]", key): return unknown()
                raise ValueError(f"Unbound fragment reference {name}: {key}")
            return known(aliases[key]) if aliases[key] is not None else unknown(branch=key == "THIS_MOVE")
        for node, record in records:
            record.fields["owner_ref"] = known(owner) if node["owner"] == "THIS_MOVE" else ref_value(node["owner"])
            fields = node["fields"]
            if current is not None and node["key"] == current:
                fields.update(lifecycle_phase="ACTIVE")
                if fields.get("operation") == "ADD_LAYER":
                    fields.update(operation="SET_PRESENT", layer_count=layer_count)
                    fields.pop("layer_delta", None)
                elif fields.get("effect_kind") == "SIDE_EFFECT" and layer_count is not None:
                    fields["layer_count"] = layer_count
            if fields.get("basis_measure") == "MAX_HP" and fields.get("ratio_rule") == "FIXED_RATIO":
                basis = user if fields.get("basis_ref") == "USER" else None
                if basis is not None and self.sides[basis] == 0 and self.mons[basis].get('max_hp') is not None:
                    mon = self.mons[basis]
                    amount = max(1, math.floor(mon["max_hp"] * fields["ratio"]))
                    if "nominal_hp_amount" in fields: fields["nominal_hp_amount"] = amount
                    if "current_hp_limited_heal" in fields and mon.get('current_hp') is not None:
                        fields["current_hp_limited_heal"] = min(amount, mon["max_hp"] - mon["current_hp"])
            for spec in self.s.layouts[node["kind"]][2:]:
                key = spec["name"]
                if key not in fields: continue
                value = fields[key]
                if isinstance(value, dict) and "unknown" in value:
                    record.fields[key] = unknown(branch=value["unknown"] == "unresolved_execution_branch")
                elif spec["type"] == "reference": record.fields[key] = ref_value(value)
                elif spec["type"] == "category": record.fields[key] = self.cat(spec["dictionary"], value)
                else:
                    divisor = spec["divisor"]
                    if divisor == "by_effect_kind": divisor = 40 if fields["effect_kind"] == "PP_COST" else 1
                    if divisor == "by_property": divisor = 3 if fields["property"] == "LAYERS" else 5 if fields["property"] == "STATE_COUNTER" else 1
                    record.fields[key] = known([x/divisor for x in value] if spec["type"] == "vector" else value/divisor)
        return aliases

    def current_state(self, template, holder, kind, *, layers=None, pending=None):
        fragment = self.adapter.fragments[template]
        root = next(n for n in fragment["logical_for_audit"] if n["kind"] == "EFFECT" and
                    (n['fields'].get('status_kind',n['fields'].get('side_effect_kind'))==kind or
                     (kind=='ROOST' and n['fields']['effect_kind']=='TYPE_CHANGE')))
        scope = root["fields"]["target_scope"]
        side = self.sides[holder] if holder.namespace == "ENTITY" else holder.index
        opposite_target = scope in {"OPPONENT", "OPPONENT_SIDE"}
        user = None if opposite_target or holder.namespace != "ENTITY" else holder
        opponent = holder if holder.namespace == "ENTITY" and opposite_target else None
        owner = self.s.record(self.sample, "CURRENT_EFFECT", holder, effect_kind=self.cat("effect_kind", root["fields"]["effect_kind"]),
                              holder_ref=known(holder), present=known(1))
        ref = owner.fields["self_ref"].value
        aliases = self.add_fragment(template, ref, user, 1-side if opposite_target else side,
                                    opponent=opponent, current=root["key"], layer_count=layers)
        owner.fields["parameters_ref"] = known(aliases[root["key"]])
        owner.fields["expiry_turn_offset"] = unknown(branch=True)
        owner.fields["expiry_lower"] = owner.fields["expiry_upper"] = unknown(branch=True)
        owner.fields["expiry_phase"] = self.cat("expiry_phase", root["fields"].get("expiry_phase", "STATE_END"))
        if root["fields"].get("duration_rule") == "UNTIL_REMOVED":
            for k in ["expiry_turn_offset", "expiry_lower", "expiry_upper"]: owner.fields[k] = na()
        if pending is not None:
            offset = pending["resolve_turn"] - self.obs["turn"]
            owner.fields["expiry_turn_offset"] = self.number("CURRENT_EFFECT", "expiry_turn_offset", offset)
            owner.fields["expiry_lower"] = owner.fields["expiry_upper"] = na()
            owner.fields["expiry_phase"] = self.cat("expiry_phase", "TURN_END")
            if not pending.get("confirmed", True): owner.fields["present"] = unknown(branch=True)
        if kind in {"PROTECT", "ROOST"}:
            owner.fields["expiry_turn_offset"] = known(0)
            owner.fields["expiry_lower"] = owner.fields["expiry_upper"] = na()
            owner.fields["expiry_phase"] = self.cat("expiry_phase", "TURN_END")
        if holder.namespace=='ENTITY' and kind in {'MAGNET_RISE','TAUNT','MOVE_LOCK'}:
            key=self.keys[holder]; effect={'MAGNET_RISE':'magnetrise','TAUNT':'taunt','MOVE_LOCK':'lockedmove'}[kind]
            timing=self.public.get('effect_timing',{}).get(key,{}).get(effect)
            age=self.obs['turn']-timing['start_turn'] if timing and timing.get('confirmed',True) else None
            if age is None and kind in {'MAGNET_RISE','TAUNT'}:
                age=next((v for k,v in self.mons[holder]['effects'].items() if ident(k)==effect),None)
            if age is not None:
                if not isinstance(age,int) or age<0: raise ValueError('Invalid public effect age')
                lower,upper={'MAGNET_RISE':(4,4),'TAUNT':(2,4),'MOVE_LOCK':(0,2)}[kind]
                owner.fields['expiry_lower']=self.number('CURRENT_EFFECT','expiry_lower',max(0,lower-age))
                owner.fields['expiry_upper']=self.number('CURRENT_EFFECT','expiry_upper',max(0,upper-age))
                if lower==upper: owner.fields['expiry_turn_offset']=owner.fields['expiry_lower']
        return owner

    def weather_record(self):
        if 'WEATHER' not in self.s.dictionaries['effect_kind']: return
        if 'weather' not in self.obs: raise ValueError('Missing public weather observation')
        weather=self.obs['weather']
        if not isinstance(weather,dict) or len(weather)>1: raise ValueError('Invalid singles weather state')
        if weather and ident(next(iter(weather)))!='sandstorm': raise ValueError('Unsupported weather in selected environment')
        state=self.s.record(self.sample,'CURRENT_EFFECT',self.context,effect_kind=self.cat('effect_kind','WEATHER'),holder_ref=known(self.context),present=known(int(bool(weather))))
        if not weather: return
        ref=state.fields['self_ref'].value
        nodes=self.add_fragment('weather:sandstorm',ref,None,0)
        state.fields['parameters_ref']=known(nodes['EFFECT:0'])
        summary=self.public.get('weather') or {}
        if summary.get('kind')=='sandstorm' and summary.get('permanent') is True:
            state.fields['expiry_turn_offset']=state.fields['expiry_lower']=state.fields['expiry_upper']=na()
        else:
            state.fields['expiry_turn_offset']=state.fields['expiry_lower']=state.fields['expiry_upper']=unknown()
            root=next(r for r in self.sample.records if r.fields['self_ref'].value==nodes['EFFECT:0'])
            root.fields['duration_rule']=unknown()
        self.sample.audit['unencoded_weather']=False

    def current_records(self):
        self.weather_record()
        mapping = dict(leechseed=("leechseed", "LEECH_SEED"), magnetrise=("magnetrise", "MAGNET_RISE"),
                       lockedmove=("outrage", "MOVE_LOCK"), protect=("protect", "PROTECT"),
                       roost=("roost", "ROOST"), substitute=("substitute", "SUBSTITUTE"), taunt=("taunt", "TAUNT"))
        for holder, mon in self.mons.items():
            for effect in mon["effects"]:
                name = ident(effect)
                if name in mapping: self.current_state(mapping[name][0], holder, mapping[name][1])
                elif name=='partiallytrapped': self.bare_current(holder,'PARTIAL_TRAP',side=False)
                elif name in {ident(k) for k in self.s.dictionaries["status_kind"]}:
                    kind = next(k for k in self.s.dictionaries["status_kind"] if ident(k) == name)
                    self.bare_current(holder, kind, side=False)
                elif name in self.s.runtime.get('effect_exclusions',{}): self.omitted(name,self.s.runtime['effect_exclusions'][name])
                elif name == 'custapberry':
                    # poke-env retains the public -activate marker after consumption.
                    # Gen4 runs the reordered action immediately; this is not a new
                    # persistent volatile. Full Custap mechanics remain outside D2.
                    self.omitted(name, 'D2: consumed Custap activation marker; item absence remains observed')
                elif name == 'struggle':
                    self.omitted(name, 'Request/execution marker; Struggle is represented as its generated move candidate, not a persistent volatile')
                elif name == 'healbell':
                    # Gen4 emits -activate then immediate curestatus events. poke-env
                    # keeps the activation in effects; there is no persistent volatile.
                    self.omitted(name, 'Instant Heal Bell activation marker; current status and candidate cure effects remain represented')
                else: raise ValueError(f'Unmapped current effect: {name}')
        sides = [self.obs["side_conditions"], self.obs["opponent_side_conditions"]]
        side_templates = dict(spikes=("spikes", "SPIKES"), toxicspikes=("toxicspikes", "TOXIC_SPIKES"),
                              stealthrock=("stealthrock", "STEALTH_ROCK"), reflect=("reflect", "REFLECT"))
        for side, states in enumerate(sides):
            for effect, value in states.items():
                name = ident(effect)
                if name in side_templates:
                    template, kind = side_templates[name]
                    state=self.current_state(template, self.sample.registry["SIDE"][side], kind,
                                             layers=value if name in {"spikes", "toxicspikes"} else 1)
                    if name=='reflect':self.screen_expiry(state,value)
                elif name == "lightscreen":
                    state=self.bare_current(self.sample.registry["SIDE"][side], "LIGHT_SCREEN", side=True)
                    self.screen_expiry(state,value)
                else: raise ValueError(f'Unmapped side condition: {name}')
        if self.obs.get('fields'): raise ValueError('Unsupported battlefield effect outside selected team generators')
        for key in self.public.get('item_acquisition_blocked',[]):
            holder=self.entities.get(key)
            if holder is None: continue
            state=self.s.record(self.sample,'CURRENT_EFFECT',holder,effect_kind=self.cat('effect_kind','ITEM_CHANGE'),holder_ref=known(holder),present=known(1))
            nodes=self.add_fragment('current:item_acquisition_blocked',state.fields['self_ref'].value,holder,self.sides[holder])
            state.fields['parameters_ref']=known(nodes['EFFECT:0'])
        for pending in self.obs.get("pending_effects", []):
            if pending["kind"] != "WISH": raise ValueError("Unsupported selected delayed state")
            side = 0 if pending["side"] == self.obs["player_role"] else 1
            self.current_state("wish", self.sample.registry["BATTLE_SLOT"][side], "WISH", pending=pending)

    def bare_current(self, holder, kind, *, side):
        # Identity/parameters for already selected related states. No D1 full status rules.
        family = "SIDE_EFFECT" if side else "STATUS"
        state = self.s.record(self.sample, "CURRENT_EFFECT", holder, effect_kind=self.cat("effect_kind", family),
                              holder_ref=known(holder), present=known(1), expiry_turn_offset=unknown(branch=True),
                              expiry_lower=unknown(branch=True), expiry_upper=unknown(branch=True),
                              expiry_phase=self.cat("expiry_phase", "TURN_END" if side else "STATE_END"))
        fields = dict(effect_kind=self.cat("effect_kind", family), operation=self.cat("operation", "SET_PRESENT" if side else "APPLY"),
                      target_ref=known(holder), target_scope=self.cat("target_scope", "OWN_SIDE" if side else "USER"),
                      lifecycle_phase=self.cat("lifecycle_phase", "ACTIVE"))
        if side:
            fields.update(side_effect_kind=self.cat("side_effect_kind", kind), layer_count=known(1/3))
        else:
            fields.update(status_scope=self.cat("status_scope", "VOLATILE"), status_kind=self.cat("status_kind", kind))
        params = self.s.record(self.sample, "EFFECT", state.fields["self_ref"].value, **fields)
        state.fields["parameters_ref"] = known(params.fields["self_ref"].value)
        return state

    def screen_expiry(self,state,public_start_turn):
        age=self.obs['turn']-public_start_turn
        state.fields['expiry_lower']=self.number('CURRENT_EFFECT','expiry_lower',max(0,4-age))
        state.fields['expiry_upper']=self.number('CURRENT_EFFECT','expiry_upper',max(0,7-age))

    def build(self):
        self.entity_records()
        self.own = self.entities.get(self.obs["active"])
        self.opponent = next((ref for ref, mon in self.mons.items() if self.sides[ref] and mon["active"]), None)
        c = self.sample.records[0]
        c.fields.update(request_kind=self.cat("runtime.request_kind", "REPLACEMENT_SELECTION" if self.obs["force_switch"] else "ACTION_SELECTION"),
                        own_active_ref=known(self.own) if self.own else unknown(),
                        opponent_active_ref=known(self.opponent) if self.opponent else unknown(),
                        public_trapped=known(int(self.obs["trapped"])), public_maybe_trapped=known(int(self.obs["maybe_trapped"])))
        self.move_records()
        legal = self.obs["legal_actions"]
        choices = []
        for move in self.obs["available_moves"]:
            name = self.canonical_move(move)
            command = next((cmd for cmd in legal if cmd.startswith("/choose move ") and matching_move(name, cmd.split()[2])), None)
            if command: choices.append((command, self.moves[(self.own, name)], None))
        for key, holder in self.entities.items():
            if key not in self.obs["available_switches"]: continue
            command = "/choose switch " + self.mons[holder]["name"]
            if command in legal: choices.append((command, None, holder))
        if {c[0] for c in choices} != set(legal):
            raise ValueError("Candidate mapping lost or invented an engine action")
        for command, move, target in choices:
            ref = self.s.record(self.sample, "ACTION", self.context,
                                action_kind=self.cat("runtime.action_kind", "MOVE" if move else "SWITCH"),
                                move_ref=known(move) if move else na(), switch_target_ref=known(target) if target else na())
            self.sample.action_refs.append(ref.fields["self_ref"].value)
            self.sample.commands.append(command)
        for name, ref, holder, side in self.move_jobs:
            self.add_fragment(name, ref, holder, side, opponent=self.opponent if side == 0 else self.own)
        for holder, mon in self.mons.items():
            for prefix, value in [("ability", mon["ability"] if self.sides[holder] == 0 or mon.get("ability_source") == "revealed" else None),
                                  ("item", mon["item"]["value"] if mon["item"]["status"] == "known" and
                                   (self.sides[holder] == 0 or (mon["item"].get("evidence") or {}).get("value") == mon["item"]["value"]) else None)]:
                name = f"{prefix}:{value}"
                if name in self.adapter.fragments:
                    self.add_fragment(name, holder, holder, self.sides[holder], opponent=self.opponent if self.sides[holder] == 0 else self.own)
        self.current_records()
        self.s.sort(self.sample)
        self.s.validate(self.sample)
        return self.sample
