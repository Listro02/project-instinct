"""Typed, stateful records shared by the observation adapter and learned model."""
from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Mapping
import copy
import hashlib
import json
import math
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]
KINDS = ["CONTEXT", "ENTITY", "CURRENT_EFFECT", "ACTION", "MOVE", "EFFECT", "CONDITION", "RELATION"]
NAMESPACES = KINDS + ["SIDE", "BATTLE_SLOT", "SET"]
KNOWN, UNKNOWN, NOT_APPLICABLE = 0, 1, 2


@dataclass(frozen=True, slots=True)
class Ref:
    namespace: str
    index: int
    scope: str


@dataclass(frozen=True, slots=True)
class Value:
    value: object = 0
    state: int = KNOWN
    reasons: tuple = (0, 0)


def known(value):
    return Value(value)


def unknown(branch=False, *, missing=None):
    return Value(0, UNKNOWN, (int(not branch if missing is None else missing), int(branch)))


def na():
    return Value(0, NOT_APPLICABLE)


@dataclass
class Record:
    kind: str
    fields: dict


@dataclass
class Sample:
    scope: str = field(default_factory=lambda: uuid.uuid4().hex)
    records: list = field(default_factory=list)
    registry: dict = field(default_factory=lambda: {n: [] for n in NAMESPACES})
    action_refs: list = field(default_factory=list)
    commands: list = field(default_factory=list)
    audit: dict = field(default_factory=dict)  # Never embedded.

    def allocate(self, namespace):
        ref = Ref(namespace, len(self.registry[namespace]), self.scope)
        self.registry[namespace].append(ref)
        return ref


class InputSchema:
    def __init__(self, root=ROOT, profile='config/research/run-v2.json'):
        self.root = root
        components = self.read(profile)['components']
        for entry in components.values():
            if hashlib.sha256((root/entry['path']).read_bytes()).hexdigest()!=entry['sha256']:
                raise ValueError(f"Profile component hash mismatch: {entry['path']}")
        pin = components.get('runtime')
        if pin is None: raise ValueError('Runtime component required')
        runtime_path = root / pin['path']
        self.runtime = self.read(pin['path'])
        if pin is None or hashlib.sha256(runtime_path.read_bytes()).hexdigest() != pin["sha256"]:
            raise ValueError("Runtime configuration is not pinned by the active research profile")
        for name, digest in self.runtime["source_sha256"].items():
            if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
                raise ValueError(f"Runtime dependency hash mismatch: {name}")
        self.vector = copy.deepcopy(self.read(components['vectorization']['path']))
        for erratum in self.runtime["vectorization_errata"]:
            assert (erratum["record"], erratum["field"], erratum["effective_divisor"]) == ("MOVE", "current_nominal_power_upper", 250)
            target = next(f for f in self.vector["records"]["MOVE"]["fields"] if f["name"] == erratum["field"])
            if target["divisor"] != erratum["serialized_divisor"]:
                raise ValueError("Unexpected historical divisor; review erratum")
            target["divisor"] = 250
        self.contract = self.read(components['input']['path'])
        self.effects = self.read(components['effect_schema']['path'])
        self.definitions = self.read(components['effects']['path'])
        self.encoder = self.read(components['encoder']['path'])
        self.fingerprint = hashlib.sha256(json.dumps(components,sort_keys=True).encode()).hexdigest()
        self.layouts = {k: v["fields"] for k, v in self.vector["records"].items()}
        self.dictionaries = {k: [r["value"] for r in rows] for k, rows in self.contract["dictionaries"].items()}
        self.dictionaries.update({k: [r["value"] for r in rows] for k, rows in self.effects["dictionaries"].items()})
        self.dictionaries.update({"runtime." + k: v for k, v in self.vector["runtime_dictionaries"].items()})
        self.capacities = self.runtime["reference_capacities"]

    def read(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def category(self, dictionary, value):
        try:
            return known(self.dictionaries[dictionary].index(value))
        except ValueError as error:
            raise ValueError(f"Unregistered category {dictionary}: {value}") from error

    def record(self, sample, kind, owner=None, **fields):
        ref = sample.allocate(kind)
        values = {f["name"]: na() for f in self.layouts[kind]}
        values.update(self_ref=known(ref), owner_ref=known(owner) if owner is not None else na())
        for key, value in fields.items():
            if key not in values:
                raise ValueError(f"Undeclared field {kind}.{key}")
            values[key] = value if isinstance(value, Value) else known(value)
        record = Record(kind, values)
        sample.records.append(record)
        return record

    def raw_number(self, kind, field, value):
        if value is None:
            return unknown()
        spec = next(f for f in self.layouts[kind] if f["name"] == field)
        divisor = spec["divisor"]
        if not isinstance(divisor, (int, float)):
            raise ValueError(f"Use rule-specific normalization for {kind}.{field}")
        return known(value / divisor)

    def validate(self, sample):
        if len(sample.records) > self.runtime["max_records"]:
            raise ValueError("Record capacity exceeded; no truncation")
        seen = set()
        registry_members = {}
        for ns, refs in sample.registry.items():
            if len(refs) > self.capacities[ns]:
                raise ValueError(f"Reference capacity exceeded: {ns}")
            if refs != [Ref(ns, i, sample.scope) for i in range(len(refs))]:
                raise ValueError("Reference registry is not a dense local namespace")
            registry_members[ns] = set(refs)
        field_names = {k: {f['name'] for f in specs} for k,specs in self.layouts.items()}
        owner_kinds = {"ENTITY": {"CONTEXT"}, "CURRENT_EFFECT": {"ENTITY", "SIDE", "BATTLE_SLOT", "CONTEXT"},
                       "ACTION": {"CONTEXT"}, "MOVE": {"ENTITY"},
                       "EFFECT": {"MOVE", "ENTITY", "CURRENT_EFFECT", "EFFECT"},
                       "CONDITION": {"MOVE", "ENTITY", "CURRENT_EFFECT", "EFFECT"},
                       "RELATION": {"MOVE", "ENTITY", "CURRENT_EFFECT", "EFFECT", "CONDITION"}}
        for record in sample.records:
            specs = self.layouts[record.kind]
            if set(record.fields) != field_names[record.kind]:
                raise ValueError("Record field layout mismatch")
            self_ref = record.fields["self_ref"].value
            if record.fields["self_ref"].state != KNOWN or not isinstance(self_ref, Ref) or self_ref in seen or self_ref.namespace != record.kind:
                raise ValueError("Duplicate key or incorrect self reference kind")
            owner = record.fields["owner_ref"]
            if record.kind == "CONTEXT":
                if owner.state != NOT_APPLICABLE: raise ValueError("CONTEXT owner must be inapplicable")
            elif owner.state != KNOWN or not isinstance(owner.value, Ref) or owner.value.namespace not in owner_kinds[record.kind]:
                raise ValueError("Wrong owner kind or missing owner")
            seen.add(self_ref)
            for spec in specs:
                val = record.fields[spec["name"]]
                if type(val.state) is not int or val.state not in (0, 1, 2) or val.reasons not in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    raise ValueError("Invalid value state/reason")
                if (val.state == UNKNOWN) != (val.reasons != (0, 0)):
                    raise ValueError("UNKNOWN requires a reason; KNOWN/NA have reason00")
                if val.state != KNOWN:
                    if val.value != 0:
                        raise ValueError("Unknown/inapplicable payload must be zero")
                    continue
                if spec["type"] == "reference":
                    ref = val.value
                    if not isinstance(ref, Ref) or type(ref.index) is not int or ref.scope != sample.scope or ref.namespace not in sample.registry or ref not in registry_members[ref.namespace]:
                        raise ValueError("Cross-decision/dangling reference")
                    name = spec["name"]
                    allowed = self.effects["reference_fields"].get(name)
                    if name in {"move_ref"}: allowed = ["MOVE"]
                    if name in {"switch_target_ref", "own_active_ref", "opponent_active_ref"}: allowed = ["ENTITY"]
                    if name == "parameters_ref": allowed = ["EFFECT"]
                    if name == "holder_ref": allowed = ["ENTITY", "SIDE", "BATTLE_SLOT", "CONTEXT"]
                    if allowed and ref.namespace not in allowed:
                        raise ValueError(f"Wrong target kind: {record.kind}.{name}")
                elif spec["type"] == "category":
                    if type(val.value) is not int or not 0 <= val.value < len(self.dictionaries[spec["dictionary"]]):
                        raise ValueError(f"Unregistered category ID: {record.kind}.{spec['name']}")
                else:
                    numbers = val.value if spec["type"] == "vector" else [val.value]
                    if spec["type"] == "vector" and len(numbers) != len(spec["columns"]):
                        raise ValueError("Fixed vector width mismatch")
                    if any(type(x) not in (int, float, bool) or not math.isfinite(x) for x in numbers):
                        raise ValueError("Nonfinite/non-numeric known value")
                    if spec["type"] == "boolean" and val.value not in (0, 1):
                        raise ValueError("Boolean field must be 0/1")
        expected = {r for ns in KINDS for r in sample.registry[ns]}
        if seen != expected:
            raise ValueError("Registry contains a missing record")
        for record in sample.records:
            if record.kind=='ENTITY' and 'item_present' in record.fields and record.fields['item_present'].state==NOT_APPLICABLE:
                raise ValueError('Item presence applies even when a Pokemon has no item')
            if record.kind=='CURRENT_EFFECT' and record.fields['effect_kind'].state==KNOWN and self.dictionaries['effect_kind'][record.fields['effect_kind'].value]=='WEATHER':
                holder=record.fields['holder_ref']; owner=record.fields['owner_ref'];present=record.fields['present']
                if holder.state!=KNOWN or holder.value.namespace!='CONTEXT' or holder!=owner or present.state!=KNOWN:
                    raise ValueError('Weather state must have an explicit global holder and known presence')
                if (present.value==0 and record.fields['parameters_ref'].state!=NOT_APPLICABLE) or (present.value==1 and record.fields['parameters_ref'].state!=KNOWN):
                    raise ValueError('Weather parameters must match known presence')
            if record.kind == 'CURRENT_EFFECT' and record.fields['holder_ref'].state == KNOWN and record.fields['holder_ref'].value.namespace == 'CONTEXT':
                if record.fields['effect_kind'].state != KNOWN or self.dictionaries['effect_kind'][record.fields['effect_kind'].value] != 'WEATHER':
                    raise ValueError('Only weather has a global current-effect holder')
            for val in record.fields.values():
                if val.state == KNOWN and isinstance(val.value, Ref) and val.value.namespace in KINDS and val.value not in seen:
                    raise ValueError("Missing record-backed target")
        if not sample.commands or len(sample.commands) != len(sample.action_refs) or len(set(sample.commands)) != len(sample.commands):
            raise ValueError("Invalid candidate/command mapping")
        if len(set(sample.action_refs)) != len(sample.action_refs) or set(sample.action_refs) != set(sample.registry["ACTION"]) or any(r.namespace != "ACTION" or r not in seen for r in sample.action_refs):
            raise ValueError("Candidate output points to a non-ACTION record")
        for record in sample.records:
            if record.kind == "EFFECT" and record.fields["target_scope"].state == KNOWN:
                scope = self.dictionaries["target_scope"][record.fields["target_scope"].value]
                target = record.fields["target_ref"]
                allowed = self.effects["target_namespaces_by_scope"].get(scope)
                if target.state == KNOWN and allowed and target.value.namespace not in allowed:
                    raise ValueError("Effect target scope/reference kind mismatch")

    def sort(self, sample):
        def refkey(value):
            return (NAMESPACES.index(value.value.namespace), value.value.index) if value.state == KNOWN else (-1, -1)
        def key(record):
            k = KINDS.index(record.kind)
            if record.kind in {"EFFECT", "CONDITION", "MOVE", "CURRENT_EFFECT"}:
                return (k, refkey(record.fields["owner_ref"]), record.fields["self_ref"].value.index)
            if record.kind == "RELATION":
                return (k, refkey(record.fields["owner_ref"]), refkey(record.fields["source_ref"]),
                        record.fields["relation_kind"].value, refkey(record.fields["target_ref"]))
            return (k, record.fields["self_ref"].value.index)
        sample.records.sort(key=key)
        self.validate(sample)
        return sample

    def serialize(self, sample):
        self.validate(sample)
        def payload(value):
            return dict(ref=[value.namespace,value.index]) if isinstance(value,Ref) else value
        return dict(version=self.runtime['version'], fingerprint=self.fingerprint, units='normalized_once', scope=sample.scope,
                    registry={n:len(rows) for n,rows in sample.registry.items()}, commands=sample.commands,
                    actions=[r.index for r in sample.action_refs],
                    records=[dict(kind=r.kind, fields={n:dict(value=payload(v.value),state=v.state,reasons=list(v.reasons))
                                                       for n,v in r.fields.items()}) for r in sample.records])

    def deserialize(self, value):
        if value.get('version')!=self.runtime['version'] or value.get('units')!='normalized_once' or (self.runtime['version']!='input-runtime-1' and value.get('fingerprint')!=self.fingerprint):
            raise ValueError('Input serialization version/unit mismatch')
        sample=Sample(scope=value['scope'])
        for namespace,count in value['registry'].items():
            if type(count) is not int or not 0 <= count <= self.capacities[namespace]:
                raise ValueError('Serialized reference capacity exceeded')
            for _ in range(count):sample.allocate(namespace)
        for row in value['records']:
            fields={}
            for name,encoded in row['fields'].items():
                raw=encoded['value']
                if isinstance(raw,Mapping):raw=Ref(raw['ref'][0],raw['ref'][1],sample.scope)
                elif isinstance(raw,tuple):raw=list(raw)  # Preserve ordinary vector payloads when reading fixed data.
                fields[name]=Value(raw,encoded['state'],tuple(encoded['reasons']))
            sample.records.append(Record(row['kind'],fields))
        sample.commands=list(value['commands'])
        sample.action_refs=[Ref('ACTION',i,sample.scope) for i in value['actions']]
        self.validate(sample)
        return sample
