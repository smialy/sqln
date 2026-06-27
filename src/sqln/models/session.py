from __future__ import annotations

import functools as ft
import typing as t

from ..api import IConnection, ISession, ISql
from ..queries.base import Table
from ..queries.nodes import And, Eq, Identifier
from ..queries.query import Query
from .inspect import extract_values, inspect_model


class Session(ISession):
    def __init__(self, connection: IConnection) -> None:
        self._connection = connection

    async def get[T](self, model: type[T], idents: tuple | list | str | int) -> T:
        if not isinstance(idents, tuple | list):
            idents = (idents,)

        meta = inspect_model(model)
        cond = _pk_condition_from_tuple(meta.primary_key, idents)
        query = Query.select(Table(meta.table)).where(cond)
        record = await self._connection.fetch_one(query)
        if record is None:
            raise ValueError(f"{model.__name__} with {idents} not found")
        return model(**record)

    async def add[T](self, instance: T) -> T:
        meta = inspect_model(instance)
        query = Query.insert(meta.table).values(extract_values(instance)).returning()
        record = await self._connection.fetch_one(query)
        if record is None:
            raise ValueError(f"Failed to insert {instance.__class__.__name__}")
        return instance.__class__(**record)

    async def all[T](self, model: type[T], query: ISql) -> list[T]:
        records = await self._connection.fetch_all(query)
        return [model(**record) for record in records]

    async def one[T](self, model: type[T], query: ISql) -> T:
        record = await self._connection.fetch_one(query)
        if record is None:
            raise ValueError(f"No record found for query: {query}")
        return model(**record)

    async def one_or_none[T](self, model: type[T], query: ISql) -> T | None:
        record = await self._connection.fetch_one(query)
        return model(**record) if record else None

    async def delete[T](self, instance: T) -> None:
        meta = inspect_model(instance)
        data = extract_values(instance)
        cond = _pk_condition_from_dict(meta.primary_key, data)
        query = Query.delete(Table(meta.table)).where(cond)
        await self._connection.execute(query)

    async def update[T](self, instance: T) -> None:
        meta = inspect_model(instance)
        data = extract_values(instance)
        cond = _pk_condition_from_dict(meta.primary_key, data)
        query = (
            Query.update(Table(meta.table))
            .values(*[(Identifier(k), v) for k, v in data.items()])  # type: ignore[arg-type]
            .where(cond)
        )
        await self._connection.execute(query)


def _build_pk_condition(pairs: t.Any) -> t.Any:
    conds = [Eq(Identifier(k), v) for k, v in pairs]
    if not conds:
        raise ValueError("No primary key fields specified")
    return ft.reduce(lambda a, b: And(a, b), conds)  # type: ignore[arg-type, return-value]


def _pk_condition_from_tuple(pk_fields: t.Any, values: t.Any) -> t.Any:
    return _build_pk_condition(zip(pk_fields, values))


def _pk_condition_from_dict(pk_fields: t.Any, values: dict[str, t.Any]) -> t.Any:
    missing = [k for k in pk_fields if k not in values]
    if missing:
        raise ValueError(f"Missing primary key field(s): {', '.join(missing)}")
    return _build_pk_condition((k, values.pop(k)) for k in pk_fields)
