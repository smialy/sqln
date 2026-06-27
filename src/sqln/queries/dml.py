# DML :: Data Manipulation Language

import typing as t

from .base import BaseBuilder, Field, Table
from .nodes import Expr, Value, Wildcard
from .statements import Assignment, Delete, Insert, Update


class InsertBuilder(BaseBuilder):
    _table: Table
    _node: Insert

    def __init__(self, table: Table) -> None:
        self._table = table
        self._node = Insert(into=table)

    def values(self, values: dict[str, t.Any] | None = None, **kw: t.Any) -> t.Self:
        values = values if values is not None else kw
        if not values:
            raise ValueError("No values provided")
        columns: list[Field] = []
        for key in values:
            field = getattr(self._table, key)
            columns.append(field)

        self._node.columns = columns
        self._node.values = list(values.values())
        return self

    def returning(self, *columns: Field) -> t.Self:
        self._node.returning = list(columns) if columns else [Wildcard()]
        return self

    def on_conflict(self) -> t.NoReturn:
        raise NotImplementedError("InsertBuilder::on_conflict()")

    def get_root(self) -> Insert:
        return self._node


class UpdateBuilder(BaseBuilder):
    _node: Update
    _update_all: bool

    def __init__(self, table: Table) -> None:
        self._node = Update(table)
        self._update_all = False

    def values(self, *assignments: tuple[Field, str | int | bool]) -> t.Self:
        if assignments:
            if len(assignments) == 2 and isinstance(assignments[0], Field):
                self._set(assignments)
            else:
                for assignment in assignments:
                    self._set(assignment)
        return self

    def set(self, key: Field, value: str | int | bool) -> t.Self:
        self._set((key, value))
        return self

    def _set(self, assignment: tuple[Field, str | int | bool]) -> None:
        key, value = assignment
        self._node.assignments.append(Assignment(key, value))

    def where(self, condition: Expr) -> t.Self:
        self._merge_where(self._node, condition)
        return self

    def limit(self, limit: int) -> t.Self:
        self._validate_limit(limit)
        self._node.limit = Value(limit)
        return self

    def all(self) -> t.Self:
        self._update_all = True
        return self

    def get_root(self) -> Update:
        if self._node.where is None and not self._update_all:
            raise ValueError(
                "Missing WHERE clause for update statement. You can confirm that by using .all()"
            )
        return self._node


class DeleteBuilder(BaseBuilder):
    _node: Delete
    _delete_all: bool

    def __init__(self, table: Table) -> None:
        self._node = Delete(table)
        self._delete_all = False

    def where(self, condition: Expr | None = None) -> t.Self:
        if condition is None:
            # Guard: _merge_where with None would reset the WHERE clause and
            # silently turn this into a DELETE-all without .all().
            raise ValueError("Missing WHERE condition for delete statement. Use .all() to confirm.")
        self._merge_where(self._node, condition)
        return self

    def limit(self, limit: int) -> t.Self:
        self._validate_limit(limit)
        self._node.limit = Value(limit)
        return self

    def returning(self, *columns: Field) -> t.Self:
        self._node.returning = [column for column in columns] if columns else [Wildcard()]
        return self

    def all(self) -> t.Self:
        self._delete_all = True
        return self

    def get_root(self) -> Delete:
        if self._node.where is None and not self._delete_all:
            raise ValueError(
                "Missing WHERE clause for delete statement. You can confirm that by using .all()"
            )
        return self._node
