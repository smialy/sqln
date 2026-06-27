from __future__ import annotations

import collections as cs
import dataclasses as dc
import inspect
import types as ts
import typing as t
import weakref

FieldInfo = cs.namedtuple("FieldInfo", "name hint default metadata")


@dc.dataclass
class MetaField:
    name: str
    hint: t.Any
    default: t.Any
    optional: bool
    metadata: dict[str, t.Any]
    primary: bool = False


class MetaInfo:
    def __init__(self, sql_meta: t.Any, table: str) -> None:
        self.table = getattr(sql_meta, "table", table)
        self.schema = getattr(sql_meta, "schema", None)
        self.constraints = tuple(getattr(sql_meta, "constraints", ()))
        self.indexes = tuple(getattr(sql_meta, "indexes", ()))
        self._fields: dict[str, MetaField] = {}
        pk = getattr(sql_meta, "primary_key", ())
        self._pk: list[t.Any] = list(pk) if isinstance(pk, tuple | list) else [pk]

    def add_field(self, field: MetaField) -> None:
        self._fields[field.name] = field
        if field.metadata.get("primary", False):
            self._pk = [
                field.name,
            ]

    @property
    def fields(self) -> tuple[MetaField, ...]:
        return tuple(self._fields.values())

    @property
    def primary_key(self) -> list[t.Any]:
        return self._pk

    def __repr__(self) -> str:
        return (
            f"MetaInfo(table={self.table!r}, schema={self.schema!r}, pk={self._pk!r}, "
            f"constraints={self.constraints!r}, indexes={self.indexes!r}, "
            f"fields={self.fields!r})"
        )


reg: weakref.WeakKeyDictionary[t.Any, MetaInfo] = weakref.WeakKeyDictionary()


def inspect_model(obj: t.Any) -> MetaInfo:
    """
    Inspect a model and return its metadata.
    """
    cls = obj if inspect.isclass(obj) else obj.__class__
    if cls not in reg:
        table = cls.__name__.lower()
        sql_meta = getattr(cls, "SqlMeta", type("SqlMeta", (), {}))
        meta = MetaInfo(sql_meta, table)
        for field in extract_fields(cls):
            base_hint, raw_metadata = _unpack_annotation(field.hint)
            hint, optional = _unpack_optional(base_hint)
            built_metadata = _build_metadata(*raw_metadata, field.metadata)
            meta.add_field(MetaField(field.name, hint, field.default, optional, built_metadata))
        if not meta._pk:
            raise ValueError(f"No primary key specified for {cls.__name__}")
        reg[cls] = meta
    return reg[cls]


def extract_fields(cls: t.Any) -> t.Iterator[FieldInfo]:
    """
    Extract fields from a dataclass.
    """
    if dc.is_dataclass(cls):
        for field in dc.fields(cls):
            yield FieldInfo(
                field.name,
                field.type,
                None if field.default == dc.MISSING else field.default,
                dict(field.metadata),
            )


def extract_values(instance: t.Any) -> dict[str, t.Any]:
    if dc.is_dataclass(instance):
        result = dc.asdict(instance)  # type: ignore[arg-type]
        return {k: v for k, v in result.items() if v is not None}
    return {}


def _build_metadata(*ms: t.Any) -> dict[str, t.Any]:
    """
    Build metadata from multiple sources.
    """
    result: dict[str, t.Any] = {}
    for m in ms:
        if isinstance(m, dict):
            result.update(m)
    return result


def _unpack_annotation(tp: t.Any) -> tuple[t.Any, tuple[t.Any, ...]]:
    """
    Unpack an annotation and return the base type and metadata.
    """
    origin = t.get_origin(tp)
    if origin is t.Annotated:
        args = t.get_args(tp)
        return args[0], args[1:]
    return tp, ()


def _unpack_optional(hint: t.Any) -> tuple[t.Any, bool]:
    """
    Unpack an optional annotation and return the base type and whether it's optional.
    """
    origin = t.get_origin(hint)
    if origin is ts.UnionType:
        args = []
        nullable = False
        for arg in t.get_args(hint):
            if arg is ts.NoneType:
                nullable = True
            else:
                args.append(arg)
        if nullable:
            if len(args) == 1:
                return args[0], True
            union: t.Any = args[0]
            for arg in args[1:]:
                union = union | arg
            return union, True

    return hint, False
