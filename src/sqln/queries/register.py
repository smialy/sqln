from __future__ import annotations

import typing as t
import weakref

from .enums import DialectType

type _Visitor = t.Callable[..., None]
type _DialectMap = dict[DialectType, _Visitor]

_compilers: weakref.WeakKeyDictionary[type, _DialectMap] = weakref.WeakKeyDictionary()
# Memoized results of find_compiler(), including misses (None).
# Registrations only happen at import time, so resolved entries never change.
_resolved: dict[tuple[type, DialectType], _Visitor | None] = {}
# Memoized full MRO resolution per node class, keyed by dialect.
_resolved_mro: dict[type, dict[DialectType, _Visitor | None]] = {}


def register(
    cls: type, dialect_type: DialectType = DialectType.BASIC
) -> t.Callable[[_Visitor], _Visitor]:
    def register_decorator(fn: _Visitor) -> _Visitor:
        if cls not in _compilers:
            _compilers[cls] = {}

        _compilers[cls][dialect_type] = fn
        return fn

    return register_decorator


def find_compiler(cls: type, dialect_type: DialectType) -> _Visitor | None:
    key = (cls, dialect_type)
    if (cached := _resolved.get(key)) is not None:
        return cached
    try:
        found = _compilers[cls][dialect_type]
    except KeyError:
        try:
            found = _compilers[cls][DialectType.BASIC]
        except KeyError:
            found = None
    visitor: _Visitor | None = found
    _resolved[key] = visitor
    return visitor


def resolve_compiler(cls: type, dialect_type: DialectType) -> _Visitor | None:
    """Resolve a visitor for ``cls`` walking the MRO, memoized per class+dialect.

    Unlike :func:`find_compiler`, which resolves a single class, this walks
    the full MRO once and caches the final result, so repeated visits of the
    same node class cost a single dict lookup.
    """
    by_dialect = _resolved_mro.get(cls)
    if by_dialect is None:
        by_dialect = {}
        _resolved_mro[cls] = by_dialect
    elif dialect_type in by_dialect:
        return by_dialect[dialect_type]
    for base in cls.__mro__[:-1]:
        visitor = find_compiler(base, dialect_type)
        if visitor is not None:
            by_dialect[dialect_type] = visitor
            return visitor
    by_dialect[dialect_type] = None
    return None
