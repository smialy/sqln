from __future__ import annotations

import asyncio
import contextlib as cl
import typing as t

import asyncpg  # type: ignore[import-untyped]
import msgspec

from ..api import (
    IConnection,
    IEngine,
    TArgs,
    TSql,
)
from ..errors import (
    DatabaseError,
    IntegrityError,
    OperationalError,
    TransactionError,
)
from ..queries.ctx import DialectContext
from ..queries.enums import DialectType, ParamsStyle

DSN_PREFIXES = ("psql://", "postgres://", "postgresql://")


_exceptions_mapping: dict[type[Exception], type[DatabaseError]] = {
    asyncpg.InvalidCatalogNameError: DatabaseError,
    asyncpg.SyntaxOrAccessError: OperationalError,
    asyncpg.DataError: DatabaseError,
    asyncpg.IntegrityConstraintViolationError: IntegrityError,
    asyncpg.InvalidTransactionStateError: TransactionError,
}


def _handle_exception(error: Exception) -> t.NoReturn:
    mod = error.__class__.__module__
    if mod == "asyncpg" or mod.startswith("asyncpg."):
        for base in error.__class__.__mro__:
            if base in _exceptions_mapping:
                translated_error = _exceptions_mapping[base](f"{type(error)}: {error}")  # type: ignore[index]
                translated_error.sqlstate = getattr(error, "sqlstate", None)  # type: ignore[attr-defined, misc]
                raise translated_error from error
    raise DatabaseError(f"Unexpected database error: {type(error)}: {error}") from error


async def init_connection(conn: t.Any) -> None:
    await conn.set_type_codec(
        "json",
        encoder=msgspec.json.encode,
        decoder=msgspec.json.decode,
        schema="pg_catalog",
    )


async def create_engine(dsn: str, timeout: int = 8, **kw: t.Any) -> Engine:
    try:
        pool = await asyncpg.create_pool(dsn, init=init_connection, timeout=timeout, **kw)
        return Engine(pool)
    except Exception as ex:
        _handle_exception(ex)
    raise DatabaseError("Failed to create engine")


class Engine(IEngine):
    @property
    def name(self) -> str:
        return "postgres"

    def __init__(self, pool: t.Any) -> None:
        self._pool: t.Any = pool
        self._ctx = DialectContext(DialectType.POSTGRES, ParamsStyle.HOLDER)

    @cl.asynccontextmanager
    async def acquire(self) -> t.AsyncGenerator[IConnection, None]:
        if self._pool is None:
            raise RuntimeError("Engine is closed")
        async with self._pool.acquire() as conn:
            with self._ctx:
                yield PsqlConnection(conn)

    async def close(self) -> None:
        try:
            await asyncio.wait_for(self._pool.close(), 10)
        except TimeoutError:
            self._pool.terminate()
        self._pool = None


class PsqlConnection(IConnection):
    def __init__(self, conn: t.Any, timeout: float = 10) -> None:
        """
        Create a new client instance
        """
        self._connection: t.Any = conn
        self._timeout = timeout

    def transaction(
        self,
        isolation: t.Any = None,
        readonly: bool = False,
        deferrable: bool = False,
    ) -> t.Any:
        """
        Create a new transaction instance
        """
        return self._connection.transaction(
            isolation=isolation, readonly=readonly, deferrable=deferrable
        )

    async def close(self) -> None:
        """
        Close the connection
        """
        if not self.is_closed():
            await self._connection.close()
        self._connection = None

    async def reset(self) -> None:
        """
        Reset the connection state

        Calling this method will reset the connection session.
        Transaction will be rolled back, open cursors will be closed.
        """
        if self._connection is not None:
            try:
                await self._connection.reset()
            except Exception as ex:
                _handle_exception(ex)

    def is_closed(self) -> bool:
        if self._connection is not None:
            return self._connection.is_closed()  # type: ignore[no-any-return]
        return True

    async def is_valid(self) -> bool:
        """
        Check if connection is valid
        """
        if self.is_closed():
            return False
        try:
            await self._connection.execute("SELECT 1", timeout=self._timeout)
        except asyncpg.exceptions.PostgresError:
            return False
        return True

    async def execute(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> None:
        """
        Execute a sql

        :param sql: Query string
        :type sql: str
        :param args: Query arguments
        :type args: list | tuple
        :param timeout: Query timeout
        :type timeout: float
        """
        sql_str, args_list = _prepare_query(sql, args)
        timeout = self._timeout if timeout is None else timeout
        try:
            await self._connection.execute(sql_str, *args_list, timeout=timeout)
        except Exception as ex:
            _handle_exception(ex)

    async def execute_script(self, sql: str, *, timeout: float | None = None) -> None:
        """Run a parameterless SQL script via asyncpg's simple-query protocol."""
        timeout = self._timeout if timeout is None else timeout
        try:
            await self._connection.execute(sql, timeout=timeout)
        except Exception as ex:
            _handle_exception(ex)

    async def execute_many(
        self,
        sql: TSql,
        values: list[TArgs] | None = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> None:
        """
        Execute a sql for each set of values

        :param sql: Query string
        :type sql: str
        :param args: Query arguments
        :type args: list | tuple
        :param timeout: Query timeout
        :type timeout: float
        """
        sql_str, _ = _prepare_query(sql, [])
        timeout = self._timeout if timeout is None else timeout
        try:
            await self._connection.executemany(sql_str, values, timeout=timeout)
        except Exception as ex:
            _handle_exception(ex)

    async def fetch_one(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> t.Any:
        """
        Fetch a single record from the sql

        :param sql: Query string
        :type sql: str
        :param args: Query arguments
        :type args: list | tuple
        :param timeout: Query timeout
        :type timeout: float
        :param record_class: Record class for result
        :type record_class: type
        """
        sql_str, args_list = _prepare_query(sql, args)
        timeout = self._timeout if timeout is None else timeout
        record_class = kw.get("record_class", None)
        try:
            return await self._connection.fetchrow(
                sql_str,
                *args_list,
                timeout=timeout,
                record_class=record_class,
            )
        except Exception as ex:
            _handle_exception(ex)

    async def fetch_col(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> t.Any:
        """
        Fetch a single column from the sql

        :param sql: Query string
        :type sql: str
        :param args: Query arguments
        :type args: list | tuple
        :param timeout: Query timeout
        :type timeout: float
        """
        sql_str, args_list = _prepare_query(sql, args)
        timeout = self._timeout if timeout is None else timeout
        try:
            return await self._connection.fetchval(
                sql_str,
                *args_list,
                timeout=timeout,
            )
        except Exception as ex:
            _handle_exception(ex)

    async def fetch_all(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
    ) -> list[dict]:
        """
        Fetch all records from the sql

        :param sql: Query string
        :type sql: str
        :param args: Query arguments
        :type args: list | tuple
        :param timeout: Query timeout
        :type timeout: float
        :param record_class: Record class for results
        :type record_class: type
        """
        sql_str, args_list = _prepare_query(sql, args)
        timeout = self._timeout if timeout is None else timeout
        try:
            return list(
                await self._connection.fetch(
                    sql_str,
                    *args_list,
                    timeout=timeout,
                )
            )
        except Exception as ex:
            _handle_exception(ex)

    def cursor(  # type: ignore[override]
        self,
        sql: TSql,
        args: TArgs = None,
        **kw: t.Any,
    ) -> CursorFactory:
        """
        Create a new stream instance

        It's a wrapper around asyncpg cursor
        """
        if self._connection is None:
            raise RuntimeError("Connection is not established")
        sql_str, args_list = _prepare_query(sql, args)
        timeout = kw.get("timeout", self._timeout)
        return CursorFactory(self._connection.cursor(sql_str, *args_list, timeout=timeout))


def _prepare_query(sql: TSql, args: TArgs) -> tuple[str, list[t.Any]]:
    if hasattr(sql, "to_sql"):
        raw_sql, raw_args = sql.to_sql()  # type: ignore[union-attr]
        return raw_sql, list(raw_args)
    return str(sql), list(args) if args else []


class CursorFactory:
    __slots__ = ("_cursor",)

    def __init__(self, cursor: t.Any) -> None:
        self._cursor = cursor

    def __aiter__(self) -> t.Any:
        return self._cursor.__aiter__()

    def __await__(self) -> t.Generator[t.Any, None, Cursor]:
        cursor = yield from self._cursor.__await__()
        return Cursor(cursor)


class Cursor:
    def __init__(self, cursor: t.Any) -> None:
        self._cursor = cursor

    async def fetch(self, size: int = 1000, timeout: float | None = None) -> t.Any:
        try:
            return await self._cursor.fetch(size, timeout=timeout)
        except Exception as ex:
            _handle_exception(ex)

    async def fetch_one(self, timeout: float | None = None) -> t.Any:
        try:
            return await self._cursor.fetchrow(timeout=timeout)
        except Exception as ex:
            _handle_exception(ex)

    async def forward(self, size: int, timeout: float | None = None) -> t.Any:
        try:
            return await self._cursor.forward(size, timeout=timeout)
        except Exception as ex:
            _handle_exception(ex)
