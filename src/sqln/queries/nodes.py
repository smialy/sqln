from __future__ import annotations

import dataclasses as dc
from collections import namedtuple

from .compiler import IVisitorContext
from .register import register


def Raw(sql: str, *params: object) -> Expr:
    return Expr(sql, *params)


Identifier = namedtuple("Identifier", "value")


@register(Identifier)
def compile_identifier(ctx: IVisitorContext, node: Identifier) -> None:
    # Quoted + escaped in every dialect ("..." with embedded quotes doubled is
    # valid SQL92 for SQLite and Postgres alike). Identifiers cannot be bound
    # as parameters, so quoting is the only injection defense when names
    # derive from untrusted input; it also keeps reserved words and special
    # characters safe.
    ctx.write('"' + node.value.replace('"', '""') + '"')


@dc.dataclass
class Identifiers:
    identifiers: list[Identifier]

    @classmethod
    def create(cls, identifiers: list[str | Identifier]) -> Identifiers:
        return cls(
            [Identifier(ident) if isinstance(ident, str) else ident for ident in identifiers]
        )


@register(Identifiers)
def compile_identifiers(ctx: IVisitorContext, node: Identifiers) -> None:
    ctx.traverse(node.identifiers, sep=", ")


Value = namedtuple("Value", "value")


@register(Value)
def compile_value(ctx: IVisitorContext, node: Value) -> None:
    if isinstance(node.value, bool):
        ctx.write(str(node.value).upper())
    elif isinstance(node.value, int):
        ctx.write(str(node.value))
    elif isinstance(node.value, float):
        if node.value != node.value or node.value in (float("inf"), float("-inf")):
            raise ValueError(f"Unsupported float value {node.value!r}")
        ctx.write(repr(node.value))
    elif isinstance(node.value, str):
        # Parameterize string values: keeps them out of debug logs and
        # consistent with other literal paths. DDL DEFAULT clauses use
        # StringValue when they must be inlined.
        ctx.write(ctx.next_param())  # type: ignore[attr-defined]
        ctx.params.append(node.value)  # type: ignore[attr-defined]
    elif node.value is None:
        ctx.write(ctx.next_param())  # type: ignore[attr-defined]
        ctx.params.append(node.value)  # type: ignore[attr-defined]
    else:
        raise ValueError(f"Unsupported type {type(node.value)}")


StringValue = namedtuple("StringValue", "value")


@register(StringValue)
def compile_string_value(ctx: IVisitorContext, node: StringValue) -> None:
    # Escape single quotes to prevent SQL injection when a value must be inlined.
    ctx.write("'" + node.value.replace("'", "''") + "'")


@register(int)
def compile_int(ctx: IVisitorContext, node: int) -> None:
    ctx.write(ctx.next_param())  # type: ignore[attr-defined]
    ctx.params.append(node)  # type: ignore[attr-defined]


@register(str)
def compile_str(ctx: IVisitorContext, node: str) -> None:
    ctx.write(ctx.next_param())  # type: ignore[attr-defined]
    ctx.params.append(node)  # type: ignore[attr-defined]


@register(type(None))
def compile_none(ctx: IVisitorContext, node: None) -> None:
    """Render NULL as a bound parameter placeholder."""
    ctx.write(ctx.next_param())  # type: ignore[attr-defined]
    ctx.params.append(node)  # type: ignore[attr-defined]


@register(bool)
def compile_bool(ctx: IVisitorContext, node: bool) -> None:
    ctx.write(ctx.next_param())  # type: ignore[attr-defined]
    ctx.params.append(node)  # type: ignore[attr-defined]


@register(tuple)
def compile_tuple(ctx: IVisitorContext, node: tuple) -> None:
    ctx.write("(")
    ctx.traverse(list(node), sep=", ")
    ctx.write(")")


class Node:
    def __eq__(self, other: object) -> Eq:  # type: ignore[override]
        return Eq(self, other)

    def __ne__(self, other: object) -> Ne:  # type: ignore[override]
        return Ne(self, other)

    def __gt__(self, other: object) -> Gt:
        return Gt(self, other)

    def __ge__(self, other: object) -> Ge:
        return Ge(self, other)

    def __lt__(self, other: object) -> Lt:
        return Lt(self, other)

    def __le__(self, other: object) -> Le:
        return Le(self, other)

    def in_(self, other: object) -> In:
        return In(self, tuple(other))  # type: ignore[arg-type]

    def not_in(self, other: object) -> NotIn:
        return NotIn(self, tuple(other))  # type: ignore[arg-type]

    def is_null(self) -> IsNull:
        return IsNull(self)

    def is_not_null(self) -> IsNotNull:
        return IsNotNull(self)

    def like(self, other: object) -> Like:
        return Like(self, other)

    def ilike(self, other: object) -> ILike:
        return ILike(self, other)

    def distinct(self) -> Distinct:
        return Distinct(self)


class Criterion(Node):  # AND, OR
    def __and__(self, other: object) -> And:
        return And(self, other)

    def __or__(self, other: object) -> Or:
        return Or(self, other)


class Expr(Criterion):
    __slots__ = ("params", "sql")

    def __init__(self, sql: str, *params: object) -> None:
        self.sql = sql
        self.params = params

    def __repr__(self) -> str:
        return f"Expr(sql={self.sql!r}, params={self.params!r})"


@register(Expr)
def compile_expr(ctx: IVisitorContext, expr: Expr) -> None:
    ctx.write(expr.sql)
    ctx.params += expr.params  # type: ignore[attr-defined]


class Binary(Expr):
    __slots__ = ("left", "right")

    def __init__(self, op: str, left: object, right: object) -> None:
        super().__init__(op)
        self.left = left
        self.right = right

    def __repr__(self) -> str:
        return f"Binary(left={self.left!r}, right={self.right!r})"


@register(Binary)
def compile_binary(ctx: IVisitorContext, expr: Binary) -> None:
    ctx.traverse(expr.left)
    ctx.write(f" {expr.sql} ")
    ctx.traverse(expr.right)


class SimpleBinary(Binary):
    def __init__(self, left: object, right: object) -> None:
        super().__init__(self.sql, left, right)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(left={self.left!r}, right={self.right!r})"


class And(SimpleBinary):
    sql = "AND"


class Or(SimpleBinary):
    sql = "OR"


class Eq(SimpleBinary):
    sql = "="


class Gt(SimpleBinary):
    sql = ">"


class Ge(SimpleBinary):
    sql = ">="


class Lt(SimpleBinary):
    sql = "<"


class Le(SimpleBinary):
    sql = "<="


class Ne(SimpleBinary):
    sql = "<>"


class Is(SimpleBinary):
    sql = "IS"


class IsNot(SimpleBinary):
    sql = "IS NOT"


class In(SimpleBinary):
    sql = "IN"


class NotIn(SimpleBinary):
    sql = "NOT IN"


class Like(SimpleBinary):
    sql = "LIKE"


class ILike(SimpleBinary):
    sql = "ILIKE"


class UnaryExpr(Expr):
    def __init__(self, node: object) -> None:
        self.node = node


class IsNullExpr(UnaryExpr):
    pass


class IsNotNullExpr(UnaryExpr):
    pass


class Prefix(Expr):
    def __init__(self, node: object, sql: str) -> None:
        super().__init__(sql)
        self.node = node


@register(Prefix)
def compile_prefix(ctx: IVisitorContext, node: Prefix) -> None:
    ctx.write(node.sql)
    ctx.write(" ")
    ctx.traverse(node.node)


class SimplePrefix(Prefix):
    def __init__(self, node: object) -> None:
        super().__init__(node, self.sql)


class Distinct(SimplePrefix):
    sql = "DISTINCT"


class Not(SimplePrefix):
    sql = "NOT"


class Postfix(Expr):
    def __init__(self, node: object, sql: str) -> None:
        super().__init__(sql)
        self.node = node


@register(Postfix)
def compile_postfix(ctx: IVisitorContext, node: Postfix) -> None:
    ctx.traverse(node.node)
    ctx.write(" ")
    ctx.write(node.sql)


class SimplePostfix(Postfix):
    def __init__(self, node: object) -> None:
        super().__init__(node, self.sql)


class IsNull(SimplePostfix):
    sql = "IS NULL"


class IsNotNull(SimplePostfix):
    sql = "IS NOT NULL"


class Asc(SimplePostfix):
    sql = "ASC"


class Desc(SimplePostfix):
    sql = "DESC"


class Call(Expr):
    def __init__(self, name: str, args: list) -> None:
        super().__init__(name.upper())
        self.args = args


def is_literal(value: object) -> bool:
    return isinstance(value, (int, str, float, bool))


@register(Call)
def compile_call(ctx: IVisitorContext, node: Call) -> None:
    ctx.write(node.sql)
    ctx.write("(")
    args = [arg if not is_literal(arg) else Value(arg) for arg in node.args]
    ctx.traverse(args, sep=", ")
    ctx.write(")")


class Const(Expr):
    def __init__(self, name: str) -> None:
        super().__init__(name.upper())

    def __call__(self, *args: object) -> Call:
        return Call(self.sql, list(args))


class Functions:
    def __getattr__(self, name: str) -> Const:
        return Const(name)


func = const = Functions()


class Wildcard(Const):
    def __init__(self) -> None:
        super().__init__("*")
