import dataclasses as dc
import typing as t
from collections import namedtuple

from .abc import ICompiler
from .base import BaseBuilder, Field, PrimaryKey, Table
from .compiler import IVisitorContext
from .enums import DialectType
from .nodes import Expr, Identifier, StringValue, Value
from .register import register
from .types import SqlType, type_from_name


def drop_column(column: Field) -> "DropColumn":
    return DropColumn(column)


@dc.dataclass(slots=True)
class CreateTable:
    table: Table
    if_not_exists: bool
    columns: list[t.Any] = dc.field(default_factory=list)
    constraints: list[t.Any] = dc.field(default_factory=list)
    primary_key: PrimaryKey | None = None


CreateColumn = namedtuple("CreateColumn", "name,stype,primary,unique,nullable,default")

_EMPTY_TABLE = Table("")


def to_fields(fields: t.Any) -> list[Field]:
    return [to_field(field) for field in fields]


def to_field(field: Field | str) -> Field:
    return field if isinstance(field, Field) else Field(_EMPTY_TABLE, field)


def to_table(table: Table | str) -> Table:
    return table if isinstance(table, Table) else Table(table)


class CreateTableBuilder(BaseBuilder):
    _node: CreateTable

    def __init__(self, table: Table, if_not_exists: bool) -> None:
        self._node = CreateTable(to_table(table), if_not_exists)

    def column(
        self,
        name: Field | str,
        stype: str | SqlType,
        *,
        primary: bool = False,
        unique: bool = False,
        nullable: bool = True,
        default: t.Any = None,
    ) -> t.Self:
        field: Field
        if isinstance(name, str):
            field = Field(_EMPTY_TABLE, name)
        else:
            field = name
        sql_type: SqlType
        if isinstance(stype, str):
            sql_type = type_from_name(stype)
        else:
            sql_type = stype
        self._node.columns.append(CreateColumn(field, sql_type, primary, unique, nullable, default))
        return self

    def unique(self, *columns: Field | str, name: str | None = None) -> t.Self:
        fields = to_fields(columns)
        if name is None:
            cols = "_".join(str(column._name) for column in fields)
            name = f"{self._node.table._name}_{cols}_uniq"
        self._node.constraints.append(UniqueConstraint(name, list(fields)))
        return self

    def primary_key(self, *columns: Field | str) -> t.Self:
        if self._node.primary_key is not None:
            raise ValueError("Primary key already defined")
        fields = to_fields(columns)
        self._node.primary_key = PrimaryKey(columns=list(fields))
        return self

    def get_root(self) -> CreateTable:
        return self._node


@register(CreateTable)
def compile_create_table(ctx: IVisitorContext, node: CreateTable) -> None:
    ctx.write("CREATE TABLE ")
    if node.if_not_exists:
        ctx.write("IF NOT EXISTS ")
    ctx.traverse(node.table)
    ctx.write(" (")
    ctx.traverse(
        node.columns,
        sep=", ",
    )
    if node.primary_key is not None:
        ctx.write(", ")
        ctx.traverse(node.primary_key)

    if node.constraints:
        ctx.write(", ")
        ctx.traverse(node.constraints, sep=", ")
    ctx.write(");")
    # NOTE: standalone indexes are NOT emitted here — one statement per
    # query. Use ``create_index`` to build separate CREATE INDEX statements.


@register(CreateColumn)
def compile_create_column(ctx: IVisitorContext, node: CreateColumn) -> None:
    with ctx.state("field.name"):
        ctx.traverse(node.name)
    ctx.write(" ")
    ctx.traverse(node.stype)
    if node.primary:
        ctx.write(" ")
        ctx.traverse(PrimaryKey([]))
    if node.unique:
        ctx.write(" UNIQUE")
    if node.nullable is False:
        ctx.write(" NOT NULL")
    if node.default is not None:
        ctx.write(" DEFAULT ")
        if isinstance(node.default, str):
            # DDL DEFAULT clauses cannot take bound parameters — inline the
            # escaped literal instead.
            ctx.traverse(StringValue(node.default))
        elif isinstance(node.default, Expr):
            # Pre-built expression (e.g. func.CURRENT_TIMESTAMP) — emitted as
            # raw SQL, no binding.
            ctx.traverse(node.default)
        else:
            ctx.traverse(Value(node.default))


@dc.dataclass(slots=True, frozen=True)
class UniqueConstraint:
    name: str
    columns: list[Field]


@register(UniqueConstraint)
def compile_unique_constraint(ctx: IVisitorContext, node: UniqueConstraint) -> None:
    # Name travels through Identifier so it is quoted/escaped per dialect
    # (embedded quotes doubled) — never interpolate raw into SQL text.
    ctx.write("CONSTRAINT ")
    ctx.traverse(Identifier(node.name))
    ctx.write(" UNIQUE (")
    with ctx.state("field.name"):
        ctx.traverse(node.columns, sep=", ")
    ctx.write(")")


@dc.dataclass(slots=True, frozen=True)
class Index:
    name: str
    table: Table
    columns: list[Field]
    unique: bool = False
    method: "IndexMethod | None" = None
    if_not_exists: bool = False


@register(Index)
def compile_index(ctx: IVisitorContext, node: Index) -> None:
    ctx.write("CREATE")
    if node.unique:
        ctx.write(" UNIQUE")
    ctx.write(" INDEX ")
    # Name travels through Identifier so it is quoted/escaped per dialect.
    ctx.traverse(Identifier(node.name))
    ctx.write(" ON ")
    if node.if_not_exists:
        ctx.write("IF NOT EXISTS ")
    ctx.traverse(node.table)
    if node.method is not None:
        ctx.traverse(node.method)
    ctx.write(" (")
    with ctx.state("field.name"):
        ctx.traverse(node.columns, sep=", ")
    ctx.write(");")


IndexMethod = namedtuple("IndexMethod", "name")


@register(IndexMethod)
def compile_index_method(ctx: IVisitorContext, node: IndexMethod) -> None:
    ctx.write(" USING ")
    ctx.traverse(Identifier(node.name))


@register(IndexMethod, DialectType.SQLITE)
def compile_index_method_sqlite(ctx: IVisitorContext, node: IndexMethod) -> None:
    pass


class CreateIndexBuilder(BaseBuilder):
    """Builder for a standalone CREATE INDEX statement."""

    _node: Index

    def __init__(self, node: Index) -> None:
        self._node = node

    def get_root(self) -> Index:
        return self._node


def create_index(
    table: Table | str,
    *columns: Field | str,
    name: str | None = None,
    unique: bool = False,
    method: str | None = None,
    if_not_exists: bool = False,
) -> CreateIndexBuilder:
    """
    Build a standalone CREATE INDEX statement.

    Indexes are never attached to the CREATE TABLE statement: every query
    must compile to a single statement.

    :param table: Table to index
    :param columns: Columns to include
    :param name: Index name; auto-generated as ``<table>_<cols>_idx`` when omitted
    :param unique: Create a UNIQUE index
    :param method: Index method (e.g. "hash"); ignored on SQLite
    :param if_not_exists: Add IF NOT EXISTS
    :returns: A builder whose ``to_sql()`` yields one CREATE INDEX statement
    """
    fields = to_fields(columns)
    table = to_table(table)
    if name is None:
        cols = "_".join(str(column._name) for column in fields)
        name = f"{table._name}_{cols}_idx"
    return CreateIndexBuilder(
        Index(
            name=name,
            table=table,
            columns=list(fields),
            unique=unique,
            method=IndexMethod(method) if method is not None else None,
            if_not_exists=if_not_exists,
        )
    )


DropTable = namedtuple("DropTable", "table,if_exists")


class DropTableBuilder(BaseBuilder):
    _node: DropTable

    def __init__(self, table: Table, if_exists: bool = True) -> None:
        self._node = DropTable(table, if_exists)

    def get_root(self) -> DropTable:
        return self._node


@register(DropTable)
def compile_drop_table(ctx: IVisitorContext, node: DropTable) -> None:
    ctx.write("DROP TABLE ")
    if node.if_exists:
        ctx.write("IF EXISTS ")
    ctx.traverse(node.table)


class DropColumn:
    column: Field

    def __init__(self, column: Field) -> None:
        self.column = column

    def compile(self, compiler: ICompiler) -> t.Any:
        return compiler.compile(self.column)


@register(DropColumn)
def compile_drop_column(ctx: IVisitorContext, node: DropColumn) -> None:
    ctx.write("DROP COLUMN ")
    ctx.traverse(node.column)
