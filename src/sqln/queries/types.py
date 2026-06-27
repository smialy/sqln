from __future__ import annotations

from .compiler import IVisitorContext
from .enums import DialectType
from .register import register


class SqlType:
    pass


class Integer(SqlType):
    def __init__(self, *, auto_increment: bool = False) -> None:
        self.auto_increment = auto_increment


@register(Integer)
def compile_integer(ctx: IVisitorContext, node: Integer) -> None:
    ctx.write("INTEGER")


@register(Integer, DialectType.POSTGRES)
def compile_integer_psql(ctx: IVisitorContext, node: Integer) -> None:
    ctx.write("BIGINT")


class BigInteger(Integer):
    pass


@register(BigInteger)
def compile_bigint(ctx: IVisitorContext, node: BigInteger) -> None:
    if node.auto_increment:
        ctx.write("BIGSERIAL")  # 8 bytes 1 to 9,223,372,036,854,775,807
    else:
        ctx.write("BIGINT")


class SmallInteger(Integer):
    pass


@register(SmallInteger)
def compile_smallint(ctx: IVisitorContext, node: SmallInteger) -> None:
    if node.auto_increment:
        ctx.write("SMALLSERIAL")  # 2 bytes 1 to 32,767
    else:
        ctx.write("SMALLINT")


class Double(SqlType):
    pass


@register(Double)
def compile_double(ctx: IVisitorContext, node: Double) -> None:
    ctx.write("DOUBLE")


class Decimal(SqlType):
    def __init__(self, precision: int | None = None, scale: int | None = None) -> None:
        self.precision = precision
        self.scale = scale


@register(Decimal)
def compile_decimal(ctx: IVisitorContext, node: Decimal) -> None:
    if node.precision is not None and node.scale is not None:
        ctx.write(f"DECIMAL({node.precision}, {node.scale})")
    elif node.precision is not None:
        ctx.write(f"DECIMAL({node.precision})")
    else:
        ctx.write("DECIMAL")


class DateTime(SqlType):
    def __init__(self, zone: bool = True) -> None:
        self.zone = zone


@register(DateTime)
def compile_timestamp(ctx: IVisitorContext, node: DateTime) -> None:
    ctx.write("DATETIME")


@register(DateTime, DialectType.POSTGRES)
def compile_datetime_psql(ctx: IVisitorContext, node: DateTime) -> None:
    ctx.write("TIMESTAMP WITH TIME ZONE" if node.zone else "TIMESTAMP WITHOUT TIME ZONE")


class Date(SqlType):
    pass


@register(Date)
def compile_date(ctx: IVisitorContext, node: Date) -> None:
    ctx.write("DATE")


class Time(SqlType):
    pass


@register(Time)
def compile_time(ctx: IVisitorContext, node: Time) -> None:
    ctx.write("TIME")


class Boolean(SqlType):
    pass


@register(Boolean)
def compile_bool(ctx: IVisitorContext, node: Boolean) -> None:
    ctx.write("BOOLEAN")


@register(Boolean, DialectType.SQLITE)
def compile_bool_sqlite(ctx: IVisitorContext, node: Boolean) -> None:
    ctx.write("INTEGER")


class String(SqlType):
    def __init__(self, size: int = 255) -> None:
        self.size = size


@register(String)
def compile_string(ctx: IVisitorContext, node: String) -> None:
    ctx.write(f"VARCHAR({node.size})")


class Text(SqlType):
    pass


@register(Text)
def compile_text(ctx: IVisitorContext, node: Text) -> None:
    ctx.write("TEXT")


class Uuid(SqlType):
    pass


@register(Uuid)
def compile_uuid(ctx: IVisitorContext, node: Uuid) -> None:
    ctx.write("UUID")


@register(Uuid, DialectType.SQLITE)
def compile_uuid_sqlite(ctx: IVisitorContext, node: Uuid) -> None:
    ctx.write("TEXT")


class Bytes(SqlType):
    pass


@register(Bytes)
def compile_bytes(ctx: IVisitorContext, node: Bytes) -> None:
    ctx.write("BYTEA")


@register(Bytes, DialectType.SQLITE)
def compile_bytes_sqlite(ctx: IVisitorContext, node: Bytes) -> None:
    ctx.write("BLOB")


_TYPES: dict[str, type[SqlType]] = {
    "integer": Integer,
    "int": Integer,
    "bigint": BigInteger,
    "smallint": SmallInteger,
    "double": Double,
    "decimal": Decimal,
    "datetime": DateTime,
    "date": Date,
    "time": Time,
    "boolean": Boolean,
    "string": String,
    "text": Text,
    "uuid": Uuid,
    "bytes": Bytes,
}


def type_from_name(name: str) -> SqlType:
    factory = _TYPES.get(name.lower())
    if factory is None:
        raise ValueError(f"Unknown SQL type name: {name!r}. Valid types: {sorted(_TYPES)}")
    return factory()
