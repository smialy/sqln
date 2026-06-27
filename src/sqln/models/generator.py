from __future__ import annotations

import datetime as dt
import typing as t
from decimal import Decimal as PyDecimal
from uuid import UUID

from ..api import ISql
from ..queries.base import Table
from ..queries.ddl import create_index
from ..queries.query import Query
from ..queries.types import (
    Boolean,
    Bytes,
    Date,
    DateTime,
    Decimal,
    Double,
    Integer,
    SqlType,
    String,
    Text,
    Time,
    Uuid,
)
from .inspect import MetaField, inspect_model


def generate_tables(*models: t.Any) -> list[ISql]:
    """
    Generate SQL CREATE TABLE queries for the given models.

    Args:
        *models: Variable number of Model classes to generate schemas for

    Returns:
        List of Query objects representing CREATE TABLE statements
    """
    queries: list[ISql] = []
    for model in models:
        meta = inspect_model(model)
        table = Table(meta.table, schema=meta.schema)
        query = Query.create_table(table)

        for field in meta.fields:
            query.column(
                field.name,
                get_type(field),
                nullable=field.optional,
                default=field.default,
            )
        if meta.primary_key:
            query.primary_key(*meta.primary_key)
        queries.append(query)
        # Indexes are standalone statements: one statement per query.
        for index in meta.indexes:
            queries.append(
                create_index(
                    table,
                    *index.columns,
                    name=index.name,
                    unique=index.unique,
                    method=index.method,
                    if_not_exists=index.if_not_exists,
                )
            )

    return queries


def get_type(field: MetaField) -> SqlType:
    """
    Map a model field to its corresponding SQL column type.

    Args:
        field: MetaField object containing field information

    Returns:
        Appropriate SQL column type object

    Raises:
        ValueError: If field type is not supported
    """
    if field.hint is str:
        size = field.metadata.get("size")
        if size is not None:
            return String(size)
        return Text()
    if field.hint is int:
        return Integer()
    if field.hint is bool:
        return Boolean()
    if field.hint is dt.datetime:
        return DateTime(field.metadata.get("zone", True))
    if field.hint is dt.date:
        return Date()
    if field.hint is dt.time:
        return Time()
    if field.hint is UUID:
        return Uuid()
    if field.hint is bytes:
        return Bytes()
    if field.hint is float:
        return Double()
    if field.hint is PyDecimal:
        return Decimal()

    raise ValueError(f"Unsupported type: {field.hint} for field {field.name}")
