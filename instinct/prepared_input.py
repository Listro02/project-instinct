"""Bounded, process-local reuse of validated immutable records, never model outputs."""
from collections import OrderedDict
from dataclasses import dataclass, is_dataclass, fields
import gc
import sys
from types import MappingProxyType

from instinct.fixed_data import FrozenMap
from instinct.model_input import Ref, Value, NOT_APPLICABLE


_NA_VALUE = Value(0,NOT_APPLICABLE,(0,0))


def immutable_value(value):
    # Share only identical immutable constants, never references or learned output.
    if (value.state==NOT_APPLICABLE and type(value.value) is int and value.value==0 and
            value.reasons==(0,0) and all(type(r) is int for r in value.reasons)):
        return _NA_VALUE
    if isinstance(value.value,list):return Value(tuple(value.value),value.state,value.reasons)
    return value


@dataclass(frozen=True, slots=True)
class PreparedRecord:
    kind: str
    fields: object


@dataclass(frozen=True, slots=True)
class PreparedSample:
    scope: str
    records: tuple
    registry: object
    action_refs: tuple
    commands: tuple
    schema: object


def prepared_for(sample, schema):
    return isinstance(sample, PreparedSample) and sample.schema is schema


def retained_bytes(*roots):
    """Conservative per-entry Python graph size, excluding the shared schema.

    Shared objects across entries can be counted twice. Allocator fragmentation,
    the active batch and model activations are measured separately as process RSS.
    """
    seen, stack, total = set(), list(roots), 0
    while stack:
        obj = stack.pop()
        if id(obj) in seen:continue
        seen.add(id(obj));total += sys.getsizeof(obj)
        kind=type(obj)
        if kind in (str,int,float,bool,type(None)):continue
        if kind is Value:stack.extend((obj.value,obj.state,obj.reasons))
        elif kind is Ref:stack.extend((obj.namespace,obj.index,obj.scope))
        elif kind is FrozenMap:stack.append(obj._FrozenMap__data)
        elif kind is MappingProxyType:stack.extend(gc.get_referents(obj))
        elif kind is dict:stack.extend(obj.keys());stack.extend(obj.values())
        elif kind in (tuple,list):stack.extend(obj)
        elif kind is PreparedSample:
            stack.extend((obj.scope,obj.records,obj.registry,obj.action_refs,obj.commands))
        elif kind is PreparedRecord:stack.extend((obj.kind,obj.fields))
        elif is_dataclass(obj):
            if hasattr(obj,'__dict__'):stack.append(obj.__dict__)
            else:stack.extend(getattr(obj,f.name) for f in fields(obj) if f.name!='schema')
    return total


class InputCache:
    def __init__(self, schema, max_samples=512, max_records=131072, max_bytes=None):
        self.schema = schema
        self.max_samples, self.max_records = max_samples, max_records
        self.entries, self.record_count = OrderedDict(), 0
        self.hits = self.misses = 0
        self.max_bytes = max_bytes
        self.owners, self.sizes, self.source_keys = {}, {}, {}
        self.byte_count = self.high_water_bytes = self.evictions = 0

    def clear(self):
        self.entries.clear();self.record_count = 0
        self.owners.clear();self.sizes.clear();self.source_keys.clear();self.byte_count = 0

    def source_for(self, token):
        if token in self.owners:
            self.entries.move_to_end(token)
            return self.owners[token]
        return None

    def prepare(self, source, *, token=None, owner=None):
        if not isinstance(source, FrozenMap):
            return self.schema.deserialize(source)  # Mutable/live inputs always revalidate.
        key = token if token is not None else self.source_keys.get(id(source),id(source))
        item = self.entries.get(key)
        if item is not None and item[0] is source:
            self.entries.move_to_end(key);self.hits += 1
            return item[1]
        self.misses += 1
        parsed = self.schema.deserialize(source)
        records = tuple(PreparedRecord(r.kind, MappingProxyType({n: immutable_value(v)
            for n,v in r.fields.items()})) for r in parsed.records)
        result = PreparedSample(parsed.scope, records,
            MappingProxyType({n:tuple(refs) for n,refs in parsed.registry.items()}),
            tuple(parsed.action_refs), tuple(parsed.commands), self.schema)
        size = len(records)
        nbytes = retained_bytes(source,owner,result) if self.max_bytes is not None else 0
        if size <= self.max_records and self.max_samples > 0 and (self.max_bytes is None or nbytes <= self.max_bytes):
            while self.entries and (len(self.entries) >= self.max_samples or self.record_count+size > self.max_records or
                                    (self.max_bytes is not None and self.byte_count+nbytes > self.max_bytes)):
                oldkey,(oldsource,old) = self.entries.popitem(last=False);self.record_count -= len(old.records)
                self.source_keys.pop(id(oldsource),None);self.owners.pop(oldkey,None)
                self.byte_count -= self.sizes.pop(oldkey,0);self.evictions += 1
            self.entries[key] = (source,result);self.record_count += size
            self.source_keys[id(source)] = key;self.sizes[key] = nbytes;self.byte_count += nbytes
            if owner is not None:self.owners[key] = owner
            self.high_water_bytes = max(self.high_water_bytes,self.byte_count)
        return result
