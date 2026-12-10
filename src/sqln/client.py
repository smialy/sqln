from __future__ import annotations

import contextlib as cl
import typing as t

from .api import IClient, IConnection, IEngine, TArgs, TSql
from .backends import create_engine
from .models.session import Session


async def create_client(dialect: str, dsn: str, **kw: t.Any) -> IClient:
    engine = await create_engine(dialect, dsn, **kw)
    return Client(engine)


class Client(IClient):
    def __init__(self, engine: IEngine) -> None:
        self._engine = engine

    @property
    def engine(self) -> IEngine:
        return self._engine

    async def close(self) -> None:
        await self._engine.close()

    @cl.asynccontextmanager
    async def acquire(self) -> t.AsyncGenerator[IConnection, None]:
        """Yield a connection from the underlying engine (engine-like use)."""
        async with self._engine.acquire() as conn:
            yield conn

    @cl.asynccontextmanager
    async def session(self) -> t.AsyncGenerator[Session, None]:
        async with self._engine.acquire() as conn:
            session = Session(conn)
            yield session

    async def execute(self, query: TSql, args: TArgs = None) -> None:
        """
        Execute a query without fetching results.

        :param query: SQL query or query builder
        :param args: Query parameters
        :returns: ``None`` — for row access use :meth:`fetch_all`/`fetch_one`
        """
        async with self._engine.acquire() as conn:
            await conn.execute(query, args)

    async def execute_script(self, sql: str, *, timeout: float | None = None) -> None:
        """Run a parameterless SQL script on one acquired connection."""
        async with self._engine.acquire() as conn:
            await conn.execute_script(sql, timeout=timeout)

    async def fetch_all[T](
        self,
        query: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        record_class: type[T] | None = None,
    ) -> list[T | dict]:
        """
        Fetch all rows from the database.

        :param query: SQL query or query builder
        :param args: Query parameters
        :param timeout: Query timeout in seconds; ``None`` uses the connection default
        :param record_class: Optional class to map each row onto (``**row`` kwargs)
        :returns: List of rows as dicts, or ``record_class`` instances
        """
        async with self._engine.acquire() as conn:
            rows = await conn.fetch_all(query, args, timeout=timeout)
            if record_class is None:
                return t.cast("list[T | dict]", rows)
            return [record_class(**row) for row in rows]

    async def fetch_one[T](
        self,
        query: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        record_class: type[T] | None = None,
    ) -> T | dict | None:
        """
        Fetch a single row from the database.

        :param query: SQL query or query builder
        :param args: Query parameters
        :param timeout: Query timeout in seconds; ``None`` uses the connection default
        :param record_class: Optional class to map the row onto (``**row`` kwargs)
        :returns: Row dict or ``record_class`` instance, or ``None`` if not found
        """
        async with self._engine.acquire() as conn:
            row = await conn.fetch_one(query, args, timeout=timeout)
            if row is None:
                return None
            if record_class is None:
                return t.cast("T | dict", row)
            return record_class(**row)
