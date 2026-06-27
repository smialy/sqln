from __future__ import annotations

import dataclasses as dc
import typing as t

from .base import Table
from .compiler import IVisitorContext
from .nodes import Identifiers, func
from .register import register


@dc.dataclass(slots=True)
class JoinOn:
    relation: Table
    join_type: str
    operation: t.Any


@register(JoinOn)
def compile_join_on(ctx: IVisitorContext, node: JoinOn) -> None:
    ctx.fill(node.join_type.upper())
    ctx.write("JOIN ")
    with ctx.state("table"):
        ctx.traverse(node.relation)
    ctx.fill("ON")
    ctx.traverse(node.operation)


@dc.dataclass(slots=True)
class JoinUsing:
    relation: t.Any
    join_type: t.Any
    fields: list[t.Any]


@register(JoinUsing)
def compile_join_using(ctx: IVisitorContext, node: JoinUsing) -> None:
    ctx.fill(node.join_type.upper())
    ctx.write("JOIN ")
    with ctx.state("table"):
        ctx.traverse(node.relation)
    ctx.write(" ")
    ctx.traverse(func.Using(Identifiers.create(node.fields)))


@dc.dataclass(slots=True)
class Select:
    projection: list[t.Any] = dc.field(default_factory=list)
    from_: list[t.Any] = dc.field(default_factory=list)
    order_by: list[t.Any] = dc.field(default_factory=list)
    joins: list[t.Any] = dc.field(default_factory=list)
    where: t.Any = None
    limit: int | None = None
    offset: int | None = None
    for_update: bool = False


@register(Select)
def compile_select(ctx: IVisitorContext, node: Select) -> None:
    ctx.fill("SELECT")
    ctx.traverse(node.projection, sep=", ")

    if node.from_:
        ctx.fill("FROM")
        with ctx.state("table"):
            ctx.traverse(node.from_, sep=", ")

    ctx.traverse(node.joins)

    if node.where:
        ctx.fill("WHERE")
        ctx.traverse(node.where)
    if node.order_by:
        ctx.fill("ORDER BY")
        ctx.traverse(node.order_by, sep=", ")

    if node.limit is not None:
        ctx.fill("LIMIT")
        ctx.traverse(node.limit)

    if node.offset is not None:
        ctx.fill("OFFSET")
        ctx.traverse(node.offset)

    if node.for_update:
        ctx.write(" FOR UPDATE")


@dc.dataclass
class Insert:
    into: Table
    columns: list[t.Any] = dc.field(default_factory=list)
    values: list[t.Any] = dc.field(default_factory=list)
    on_conflict: t.Any = None
    returning: list[t.Any] = dc.field(default_factory=list)


@register(Insert)
def compile_insert(ctx: IVisitorContext, node: Insert) -> None:
    ctx.write("INSERT INTO ")
    ctx.traverse(node.into)
    ctx.write(" (")
    with ctx.state("field.name"):
        ctx.traverse(node.columns, sep=", ")
    ctx.write(") VALUES (")
    ctx.traverse(node.values, sep=", ")
    ctx.write(")")
    if node.on_conflict:
        ctx.write(" ON CONFLICT ")
        ctx.traverse(node.on_conflict)
    if node.returning:
        ctx.write(" RETURNING ")
        with ctx.state("field.name"):
            ctx.traverse(node.returning, sep=", ")


class Assignment:
    def __init__(self, key: t.Any, value: t.Any) -> None:
        self.key = key
        self.value = value


@register(Assignment)
def compile_assignment(ctx: IVisitorContext, node: Assignment) -> None:
    ctx.traverse(node.key)
    ctx.write(" = ")
    ctx.traverse(node.value)


@dc.dataclass
class Update:
    table: Table
    assignments: list[t.Any] = dc.field(default_factory=list)
    where: t.Any = None
    limit: t.Any = None


@register(Update)
def compile_update(ctx: IVisitorContext, node: Update) -> None:
    ctx.fill("UPDATE")
    ctx.traverse(node.table)
    ctx.fill("SET")
    with ctx.state("field.name"):
        ctx.traverse(node.assignments, sep=", ")
        if node.where:
            ctx.fill("WHERE")
            ctx.traverse(node.where)
    if node.limit:
        ctx.fill("LIMIT")
        ctx.traverse(node.limit)


@dc.dataclass
class Delete:
    table: Table
    where: t.Any = None
    limit: t.Any = None
    returning: list[t.Any] = dc.field(default_factory=list)


@register(Delete)
def compile_delete(ctx: IVisitorContext, node: Delete) -> None:
    with ctx.state("field.name"):
        ctx.fill("DELETE FROM")
        ctx.traverse(node.table)
        if node.where:
            ctx.fill("WHERE")
            ctx.traverse(node.where)
        if node.limit:
            ctx.fill("LIMIT")
            ctx.traverse(node.limit)
        if node.returning:
            ctx.fill("RETURNING")
            ctx.traverse(node.returning, sep=", ")
