"""Owned, deeply immutable JSON data; no tensors or learned representations."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from types import MappingProxyType


class FrozenMap(Mapping):
    __slots__ = ('__data',)

    def __init__(self, values):
        object.__setattr__(self, '_FrozenMap__data', MappingProxyType({k: freeze(v) for k, v in values.items()}))

    def __setattr__(self, name, value):
        raise TypeError('Fixed data cannot be modified')

    def __getitem__(self, key):
        return self.__data[key]

    def __iter__(self):
        return iter(self.__data)

    def __len__(self):
        return len(self.__data)

    def items(self):
        return self.__data.items()

    def get(self, key, default=None):
        return self.__data.get(key, default)

    def __deepcopy__(self, memo):
        return self


def freeze(value):
    if isinstance(value, FrozenMap):
        return value
    if isinstance(value, dict):
        if any(type(k) is not str for k in value):
            raise TypeError('Fixed JSON keys must be strings')
        return FrozenMap(value)
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise TypeError('Unsupported fixed JSON value: '+type(value).__name__)


def thaw(value):
    """Fresh ordinary containers for the unchanged input parser / wire formats."""
    if isinstance(value, FrozenMap):
        return {k: thaw(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [thaw(v) for v in value]
    return value


def json_default(value):
    if isinstance(value, FrozenMap):
        return dict(value)
    raise TypeError('Not JSON serializable: '+type(value).__name__)


@dataclass(frozen=True, slots=True, eq=False)
class FixedData:
    kind: str
    fingerprint: str
    value: object
    content_hash: str

    @classmethod
    def capture(cls, kind, fingerprint, payload):
        from instinct.learning_data import digest
        value = freeze(payload)
        content_hash = digest(dict(version='learning-data-1', kind=kind,
                                   input_fingerprint=fingerprint, payload=value))
        return cls(kind, fingerprint, value, content_hash)
