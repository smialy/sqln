"""
Data Query Language (DQL) module for building SQL SELECT statements.

This module provides a fluent interface for constructing SQL queries with support
for SELECT, JOIN, WHERE, ORDER BY, LIMIT, and OFFSET operations.
"""

from __future__ import annotations

import typing as t

from .base import BaseBuilder, Field, Table
from .nodes import Asc, Desc, Expr, Node, Value, Wildcard
from .statements import JoinOn, JoinUsing, Select


class SelectBuilder(BaseBuilder):
    """
    A fluent interface builder for constructing SQL SELECT statements.

    The SelectBuilder provides methods to build complex SELECT queries with
    support for joins, where clauses, ordering, pagination, and more.

    :param entities: Tables, fields, or expressions to select from
    :type entities: tuple[Table | Field]
    :param opts: Additional options like 'for_update'
    :type opts: dict
    """

    _entity: Select

    def __init__(self, entities: tuple[Table | Field, ...], opts: dict[str, t.Any]) -> None:
        """
        Initialize a new SelectBuilder instance.

        :param entities: Tables, fields, or expressions to select from
        :type entities: tuple[Table | Field]
        :param opts: Additional options like 'for_update'
        :type opts: dict
        """
        self._entity = Select()
        tables, projection = _split_select_entities(entities)
        self._entity.from_ = list(tables)
        self._entity.projection = projection
        if opts.get("for_update"):
            self._entity.for_update = True

    def from_(self, *tables: Table) -> t.Self:
        """
        Specify the tables to select from.

        :param tables: One or more Table objects to select from
        :type tables: Table
        :returns: The SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        """
        self._entity.from_ = list(tables)
        return self

    def where(self, condition: Expr) -> t.Self:
        """
        Add a WHERE condition to the query.

        If a WHERE condition already exists, the new condition will be
        combined with the existing one using AND logic.

        :param condition: The condition expression to add
        :type condition: Expr
        :returns: The SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        """
        self._merge_where(self._entity, condition)
        return self

    def order_by(self, *fields: Field, reverse: bool = False) -> t.Self:
        """
        Add ORDER BY clauses to the query.

        :param fields: Fields to order by
        :type fields: Field
        :param reverse: If True, order in descending order, otherwise ascending
        :type reverse: bool
        :returns: The SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        """
        for f in fields:
            self._entity.order_by.append(Desc(f) if reverse else Asc(f))
        return self

    def limit(self, limit: int) -> t.Self:
        """
        Set the LIMIT clause for the query.

        :param limit: Maximum number of rows to return
        :type limit: int
        :returns: The SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        :raises ValueError: If limit is less than or equal to 0
        """
        self._validate_limit(limit)
        self._entity.limit = limit
        return self

    def offset(self, offset: int) -> t.Self:
        """
        Set the OFFSET clause for the query.

        :param offset: Number of rows to skip
        :type offset: int
        :returns: The SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        :raises ValueError: If offset is less than 0
        """
        if not isinstance(offset, int) or offset < 0:
            raise ValueError(f"Offset must be a non-negative integer, got: {offset}")
        self._entity.offset = offset
        return self

    def _on_join(self, join: JoinOn | JoinUsing) -> None:
        """
        Internal method to add a join to the query.

        :param join: The join object to add
        :type join: JoinOn | JoinUsing
        """
        self._entity.joins.append(join)

    def left_join(self, table: Table) -> JoinBuilder:
        """
        Start building a LEFT JOIN clause.

        :param table: The table to join with
        :type table: Table
        :returns: A JoinBuilder instance for specifying join conditions
        :rtype: JoinBuilder
        """
        return JoinBuilder(self, table, "LEFT")

    def right_join(self, table: Table) -> JoinBuilder:
        """
        Start building a RIGHT JOIN clause.

        :param table: The table to join with
        :type table: Table
        :returns: A JoinBuilder instance for specifying join conditions
        :rtype: JoinBuilder
        """
        return JoinBuilder(self, table, "RIGHT")

    def inner_join(self, table: Table) -> JoinBuilder:
        """
        Start building an INNER JOIN clause.

        :param table: The table to join with
        :type table: Table
        :returns: A JoinBuilder instance for specifying join conditions
        :rtype: JoinBuilder
        """
        return JoinBuilder(self, table, "INNER")

    def __getitem__(self, index: int | slice) -> t.Self:
        """
        Support slice notation for LIMIT and OFFSET.

        Supports both integer indexing and slice notation:
        - query[5] sets LIMIT 1 OFFSET 5
        - query[5:10] sets LIMIT 5 OFFSET 5

        :param index: Integer index or slice object
        :type index: int | slice
        :returns: The SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        :raises ValueError: For invalid slice parameters
        :raises TypeError: For unsupported index types
        """
        if isinstance(index, int):
            if index < 0:
                raise ValueError("Index must be non-negative")
            self.offset(index).limit(1)
        elif isinstance(index, slice):
            self._handle_slice(index)
        else:
            raise TypeError(f"Unsupported index type: {type(index)}")
        return self

    def _handle_slice(self, slice_obj: slice) -> None:
        """
        Handle slice object for LIMIT and OFFSET.

        :param slice_obj: The slice object to process
        :type slice_obj: slice
        :raises ValueError: For invalid slice parameters
        """
        if slice_obj.step is not None:
            raise ValueError("Step parameter is not supported in slices")

        start = slice_obj.start or 0
        stop = slice_obj.stop

        if start < 0:
            raise ValueError("Slice start must be non-negative")
        self.offset(start)

        if stop is not None:
            if stop < 0:
                raise ValueError("Slice stop must be non-negative")

            if start >= stop:
                raise ValueError(f"Slice start ({start}) must be less than stop ({stop})")

            limit = stop - start
            self.limit(limit)

    def get_root(self) -> Select:
        """
        Get the root Select node of the query.

        :returns: The Select node representing this query
        :rtype: Select
        """
        return self._entity


class JoinBuilder:
    """
    A builder for specifying JOIN conditions.

    This class is returned by join methods on SelectBuilder and provides
    methods to specify the join condition using either ON or USING clauses.

    :param parent: The parent SelectBuilder instance
    :type parent: SelectBuilder
    :param table: The table being joined
    :type table: Table
    :param join_type: The type of join (LEFT, RIGHT, INNER, etc.)
    :type join_type: str
    """

    _parent: SelectBuilder
    _table: Table
    _join_type: str

    def __init__(self, parent: SelectBuilder, table: Table, join_type: str) -> None:
        """
        Initialize a new JoinBuilder instance.

        :param parent: The parent SelectBuilder instance
        :type parent: SelectBuilder
        :param table: The table being joined
        :type table: Table
        :param join_type: The type of join (LEFT, RIGHT, INNER, etc.)
        :type join_type: str
        """
        self._parent = parent
        self._table = table
        self._join_type = join_type

    def on(self, condition: Expr) -> SelectBuilder:
        """
        Specify the join condition using an ON clause.

        :param condition: The join condition expression
        :type condition: Expr
        :returns: The parent SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        """
        self._parent._on_join(JoinOn(self._table, self._join_type, condition))
        return self._parent

    def using(self, *fields: Field | str) -> SelectBuilder:
        """
        Specify the join condition using a USING clause.

        :param fields: Field names or Field objects to join on
        :type fields: Field | str
        :returns: The parent SelectBuilder instance for method chaining
        :rtype: SelectBuilder
        """
        names: list[str] = []
        for field in fields:
            if isinstance(field, str):
                names.append(field)
            elif isinstance(field, Field) and isinstance(field._name, str):
                names.append(field._name)
            else:
                raise TypeError(f"Field must be str or Field object, got: {type(field)}")

        self._parent._on_join(JoinUsing(self._table, self._join_type, names))
        return self._parent


def _split_select_entities(
    entities: tuple[Table | Field | Expr | str, ...],
) -> tuple[list[Table], list[Field | Node]]:
    """
    Split a tuple of entities into tables and projection fields.

    :param entities: Tuple containing Table, Field, Expr objects or wildcard strings
    :type entities: tuple[Table | Field]
    :returns: A tuple containing list of tables and list of projection fields
    :rtype: tuple[list[Table], list[Field | Expr | Wildcard | Value]]
    """
    tables: set[Table] = set()
    projection: list[Field | Node] = []
    for entity in entities:
        if isinstance(entity, Table):
            if entity in tables:
                continue
            tables.add(entity)
            if entity._fields:
                projection.extend(entity._fields)
            else:
                projection.append(Field(entity, "*"))
        elif isinstance(entity, Field):
            tables.add(entity._table)
            projection.append(entity)
        elif isinstance(entity, Expr):
            projection.append(entity)
        elif isinstance(entity, str) and entity == "*":
            # Plain `entity == "*"` is always-true for Node instances because
            # `Node.__eq__` returns a truthy `Eq` criterion -- a non-str entity
            # would silently collapse to a wildcard instead of being kept as-is.
            projection.append(Wildcard())
        else:
            projection.append(Value(entity))  # type: ignore[arg-type]
    return list(tables), projection
