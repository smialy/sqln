from __future__ import annotations

import asyncio
import contextlib as cl
import functools as ft
import os
import sqlite3
import typing as t
import uuid

import aiosqlite

from ..api import (
    IConnection,
    IEngine,
    TArgs,
    TSql,
)
from ..errors import (
    DatabaseError,
    IntegrityError,
    NotSupportedError,
    OperationalError,
)
from ..queries.ctx import DialectContext
from ..queries.enums import DialectType, ParamsStyle
from .sqlite_pool import SqlitePool


# Transient sqlite errors typical for slow/attribute-caching filesystems
# (e.g. 9p/virtiofs virtual mounts): right after file creation or schema
# changes, stat() may return stale metadata, so sqlite rejects a perfectly
# valid file ("file is not a database"); a short retry resolves it.
_TRANSIENT_MESSAGES = (
    "file is not a database",
    "database is locked",
    "database disk image is malformed",
    "disk i/o error",
)


async def _retry_transient[
    T,
](run: t.Callable[[], t.Awaitable[T]], attempts: int = 6, delay: float = 0.25) -> T:
    for attempt in range(1, attempts + 1):
        try:
            return await run()
        except Exception as ex:
            message = str(ex).lower()
            if attempt == attempts or not any(m in message for m in _TRANSIENT_MESSAGES):
                raise
            await asyncio.sleep(delay)
    # the last iteration always raises; keep mypy aware this line is unreachable
    raise AssertionError("unreachable")


async def create_engine(dsn: str, timeout: int = 8, **pragmas: str | int) -> "Engine":
    """
    :param dsn: path to the database file
    :param timeout: busy timeout in seconds
    :param pragmas: pragma overrides, flat (e.g. ``journal_mode="DELETE"``
        for network/9p mounts, where WAL shared memory is unavailable)
    """
    pool = SqlitePool(ft.partial(create_connection, dsn, timeout=timeout, pragmas=pragmas or None))
    return Engine(pool)


class Engine(IEngine):
    @property
    def name(self) -> str:
        return "sqlite"

    def __init__(self, pool: SqlitePool[SqliteConnection]) -> None:
        self._pool: SqlitePool[SqliteConnection] | None = pool
        self._ctx = DialectContext(DialectType.SQLITE, ParamsStyle.QMARK)

    @cl.asynccontextmanager
    async def acquire(self) -> t.AsyncGenerator[IConnection, None]:
        if self._pool is None:
            raise RuntimeError("Engine is closed")
        async with self._pool.acquire() as conn:
            with self._ctx:
                yield conn

    async def close(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        try:
            await asyncio.wait_for(pool.close(), 10)
        except TimeoutError:
            pool.terminate()


_ALLOWED_PRAGMA_KEYS = frozenset(
    {
        "journal_size_limit",
        "foreign_keys",
        "journal_mode",
        "synchronous",
        "temp_store",
        "busy_timeout",
    }
)

_ALLOWED_PRAGMA_STRING_VALUES = frozenset(
    {
        "ON",
        "OFF",
        "WAL",
        "DELETE",
        "TRUNCATE",
        "PERSIST",
        "MEMORY",
        "NONE",
        "NORMAL",
        "FULL",
        "EXTRA",
    }
)


def _build_pragma_sql(key: str, value: str | int) -> str:
    """
    Build a PRAGMA statement for an allowed key/value pair.
    """
    if key not in _ALLOWED_PRAGMA_KEYS:
        raise ValueError(f"Disallowed PRAGMA key: {key!r}")
    if isinstance(value, bool | int):
        return f"PRAGMA {key} = {int(value)}"
    if str(value).upper() not in _ALLOWED_PRAGMA_STRING_VALUES:
        raise ValueError(f"Disallowed PRAGMA value: {value!r} for key {key!r}")
    return f"PRAGMA {key} = {str(value).upper()}"


def _create_file(dsn: str, journal_mode: str) -> None:
    """
    Initialize a *new* database file synchronously (header + journal
    mode) before async connections touch it.

    On attribute-caching filesystems (9p/virtiofs/NFS) the first
    aiosqlite statement can race with the file creation: stat() reports
    the cached empty size until attributes expire, and sqlite rejects
    the (valid) file with "file is not a database"/"image is malformed".
    Creating and closing the file via sync sqlite3 up-front avoids the
    race entirely.
    """
    if dsn == ":memory:" or (os.path.exists(dsn) and os.path.getsize(dsn) > 0):
        return
    try:
        with sqlite3.connect(dsn, timeout=8, isolation_level=None) as con:
            con.execute(f"PRAGMA journal_mode = {journal_mode}")
            # materialize the database header (a bare file is 0 bytes and
            # stays "not a database" until a page is written)
            con.execute("PRAGMA user_version = 1")
            size = os.path.getsize(dsn)
            if size == 0:
                con.execute("CREATE TABLE odss_bootstrap (id INT)")
                con.execute("DROP TABLE odss_bootstrap")
    except sqlite3.DatabaseError:
        # let the async path handle/report any real problem
        pass


async def create_connection(
    dsn: str, *, timeout: int = 8, pragmas: dict[str, str | int] | None = None
) -> SqliteConnection:
    _create_file(
        dsn,
        _build_pragma_sql(
            "journal_mode",
            (pragmas or {}).get("journal_mode", "WAL"),
        ).split("= ", 1)[1],
    )
    connection = await aiosqlite.connect(dsn, timeout=timeout, isolation_level=None)
    schema: dict[str, str | int] = {
        "journal_size_limit": 16384,
        "foreign_keys": "ON",
        "journal_mode": "WAL",
        "synchronous": "normal",
        "temp_store": "memory",
        "busy_timeout": 8000,
    }
    if pragmas:
        # caller overrides (e.g. journal_mode=DELETE on network/9p mounts,
        # where WAL shared memory is unavailable)
        unknown = set(pragmas) - set(schema)
        if unknown:
            raise ValueError(f"Unknown sqlite pragma(s): {sorted(unknown)}")
        schema.update(pragmas)
    for key, value in schema.items():
        await connection.execute(_build_pragma_sql(key, value))
    connection.row_factory = sqlite3.Row
    return SqliteConnection(connection, timeout=timeout)


_exceptions_mapping: dict[type[Exception], type[DatabaseError]] = {
    aiosqlite.OperationalError: OperationalError,
    aiosqlite.IntegrityError: IntegrityError,
    aiosqlite.ProgrammingError: OperationalError,
    aiosqlite.DatabaseError: DatabaseError,
}


def _handle_exception(error: Exception) -> t.NoReturn:
    if isinstance(error, aiosqlite.Error):
        for cls in error.__class__.__mro__:
            if cls in _exceptions_mapping:
                raise _exceptions_mapping[cls](f"{type(error)}: {error}") from error  # type: ignore[index]
    raise DatabaseError(f"Unexpected database error: {type(error)}: {error}") from error


def _prepare_query(sql: TSql, args: TArgs) -> tuple[str, list]:
    """
    Resolve the SQL statement and its positional arguments.

    Builders already emit dialect-correct placeholders (``?`` for sqlite).
    Raw SQL is passed through untouched: whoever sends raw SQL is
    responsible for using the placeholder style of the target backend.
    """
    if hasattr(sql, "to_sql"):
        raw_sql, raw_args = sql.to_sql()  # type: ignore[union-attr]
        return raw_sql, list(raw_args)
    return str(sql), list(args) if args else []


def _assert_single_statement(sql_str: str) -> str:
    """
    Reject multi-statement SQL (no executescript() in this driver — it
    would implicitly commit). Returns the statement without a trailing
    semicolon.
    """
    state = None  # None | 'sq' | 'dq' | 'comment'
    statements = 0
    position = 0
    for position, char in enumerate(sql_str):
        if state == "sq":
            if char == "'":
                state = None
        elif state == "dq":
            if char == '"':
                state = None
        elif state == "comment":
            if char == "\n":
                state = None
        elif char == "'":
            state = "sq"
        elif char == '"':
            state = "dq"
        elif char == "-" and sql_str[position + 1 : position + 2] == "-":
            state = "comment"
        elif char == ";":
            statements += 1
            if statements > 1:
                raise OperationalError("Only one SQL statement is allowed per execute() call")
    if state == "sq" or state == "dq":
        raise OperationalError("Unbalanced quote in SQL statement")
    return sql_str.rstrip().rstrip(";").strip()


class SqliteConnection(IConnection):
    def __init__(self, connection: aiosqlite.Connection, timeout: float = 10) -> None:
        self._connection: aiosqlite.Connection | None = connection
        self._timeout = timeout

    # -- helpers ---------------------------------------------------------

    async def _cursor(self, sql_str: str, args_list: list[t.Any]) -> aiosqlite.Cursor:
        statement = _assert_single_statement(sql_str)
        return await self._check_open().execute(statement, args_list)

    async def _execute_one(self, sql_str: str, args_list: list[t.Any]) -> aiosqlite.Cursor:
        cursor = await self._cursor(sql_str, args_list)
        await cursor.fetchone()  # surface any error eagerly
        return cursor

    def _check_open(self) -> aiosqlite.Connection:
        if self._connection is None:
            raise RuntimeError("Connection is closed")
        return self._connection

    # -- connection lifecycle --------------------------------------------

    async def close(self) -> None:
        if not self.is_closed():
            try:
                await self._connection.close()  # type: ignore[union-attr]
            except Exception as ex:
                _handle_exception(ex)
            finally:
                self._connection = None
        else:
            self._connection = None

    async def reset(self) -> None:
        # sqlite connections have no session state to reset
        pass

    def is_closed(self) -> bool:
        return self._connection is None

    async def is_valid(self) -> bool:
        if self.is_closed():
            return False
        try:
            await self._connection.execute("SELECT 1")  # type: ignore[union-attr]
        except aiosqlite.DatabaseError:
            return False
        return True

    # -- statements -------------------------------------------------------

    async def execute(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> None:
        """
        Execute a single SQL statement (multi-statement SQL is rejected;
        use one ``execute()`` per statement, e.g. via the migration runner).
        """
        sql_str, args_list = _prepare_query(sql, args)
        try:
            # aiosqlite has no per-query timeout; asyncio.timeout(None) is a no-op
            async with asyncio.timeout(timeout):
                await _retry_transient(lambda: self._execute_one(sql_str, args_list))
        except TimeoutError as ex:
            raise OperationalError(f"Query timed out after {timeout!r} s") from ex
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
        Execute the statement for each set of values (via executemany).
        """
        sql_str, _ = _prepare_query(sql, [])
        try:
            async with asyncio.timeout(timeout):
                await _retry_transient(
                    lambda: self._connection.executemany(sql_str, values)  # type: ignore[union-attr]
                )
        except TimeoutError as ex:
            raise OperationalError(f"Query timed out after {timeout!r} s") from ex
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
        """Fetch a single record (sqlite3.Row or None)."""
        sql_str, args_list = _prepare_query(sql, args)
        try:
            async with asyncio.timeout(timeout):
                cursor = await _retry_transient(lambda: self._cursor(sql_str, args_list))
                return await cursor.fetchone()
        except TimeoutError as ex:
            raise OperationalError(f"Query timed out after {timeout!r} s") from ex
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
        """Fetch a single column value."""
        sql_str, args_list = _prepare_query(sql, args)
        try:
            async with asyncio.timeout(timeout):
                cursor = await _retry_transient(lambda: self._cursor(sql_str, args_list))
                row = await cursor.fetchone()
            return row[0] if row and len(row) > 0 else None
        except TimeoutError as ex:
            raise OperationalError(f"Query timed out after {timeout!r} s") from ex
        except Exception as ex:
            _handle_exception(ex)

    async def fetch_all(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
    ) -> list[t.Any]:
        """Fetch all records (list of sqlite3.Row)."""
        sql_str, args_list = _prepare_query(sql, args)
        try:
            async with asyncio.timeout(timeout):
                cursor = await _retry_transient(lambda: self._cursor(sql_str, args_list))
                return list(await cursor.fetchall())
        except TimeoutError as ex:
            raise OperationalError(f"Query timed out after {timeout!r} s") from ex
        except Exception as ex:
            _handle_exception(ex)

    # -- cursors ----------------------------------------------------------

    def cursor(  # type: ignore[override]
        self,
        sql: TSql,
        args: TArgs = None,
        **kw: t.Any,
    ) -> CursorFactory:
        """
        Create a lazily-opened cursor stream.
        """
        if self._connection is None:
            raise RuntimeError("Connection is not established")
        sql_str, args_list = _prepare_query(sql, args)
        return CursorFactory(self._cursor(sql_str, args_list))

    # -- transactions ------------------------------------------------------

    def transaction(  # type: ignore[override]
        self,
        isolation: t.Any = None,
        readonly: bool = False,  # noqa: ARG002 (sqlite: not supported)
        deferrable: bool = False,  # noqa: ARG002
    ) -> Transaction:
        """
        Create a new transaction (nested transactions use savepoints).
        """
        return Transaction(self._connection, isolation)


class CursorFactory:
    __slots__ = ("_cursor",)

    def __init__(self, cursor: t.Awaitable) -> None:
        self._cursor = cursor

    def __aiter__(self) -> t.AsyncIterator:
        return CursorIterator(self._cursor)

    def __await__(self) -> t.Generator[t.Any, None, Cursor]:
        cursor = yield from self._cursor.__await__()
        return Cursor(cursor)


class CursorIterator:
    __slots__ = ("_coro", "_cursor")

    def __init__(self, cursor: t.Awaitable) -> None:
        self._coro = cursor
        self._cursor: Cursor | None = None

    def __aiter__(self) -> CursorIterator:
        return self

    async def __anext__(self) -> t.Any:
        if self._cursor is None:
            self._cursor = Cursor(await self._coro)
        return await self._cursor.anext()


class Cursor:
    def __init__(self, cursor: t.Any) -> None:
        self._cursor = cursor

    async def anext(self) -> t.Any:
        try:
            row = await self._cursor.fetchone()
        except Exception as ex:
            # closed cursor = exhausted stream (close-on-exhaustion)
            if "closed cursor" in str(ex).lower():
                raise StopAsyncIteration
            _handle_exception(ex)
        if row is None:
            # exhausted: release the reader so the connection stays
            # writable (a lingering open read cursor blocks DDL/DML)
            await self.close()
            raise StopAsyncIteration
        return row

    async def close(self) -> None:
        with cl.suppress(Exception):
            await self._cursor.close()

    async def fetch(self, size: int = 1000, timeout: float | None = None) -> list:  # noqa: ARG002
        rows = []
        for _ in range(size):
            try:
                rows.append(await self.anext())
            except StopAsyncIteration:
                break
        return rows

    async def fetch_one(self, timeout: float | None = None) -> t.Any:  # noqa: ARG002
        try:
            return await self.anext()
        except StopAsyncIteration:
            return None

    async def forward(self, size: int, timeout: float | None = None) -> t.Any:  # noqa: ARG002, RUF029
        raise NotSupportedError("Cursor.forward() is not supported by aiosqlite")


class Transaction:
    """
    SQLite transaction: BEGIN/COMMIT at top level, SAVEPOINT-based
    nesting (``transaction()`` inside an open transaction is a
    savepoint).
    """

    _VALID_ISOLATION = ("deferred", "immediate", "exclusive")

    def __init__(self, connection: aiosqlite.Connection | None, isolation: t.Any = None):
        self._connection = connection
        self._isolation = isolation
        self._savepoint: str | None = None

    def _validate_isolation(self) -> str | None:
        if self._isolation is None:
            return None
        level = str(self._isolation).upper()
        if level not in ("DEFERRED", "IMMEDIATE", "EXCLUSIVE"):
            raise ValueError(
                f"Invalid isolation level: {self._isolation!r} "
                f"(expected one of: deferred, immediate, exclusive)"
            )
        return level

    def _conn(self) -> aiosqlite.Connection:
        if self._connection is None:
            raise RuntimeError("Connection is closed")
        return self._connection

    @property
    def _in_transaction(self) -> bool:
        return bool(self._conn().in_transaction)

    async def start(self) -> None:
        level = self._validate_isolation()
        if self._in_transaction:
            self._savepoint = f"odss_tx_{uuid.uuid4().hex[:12]}"
            await self._conn().execute(f"SAVEPOINT {self._savepoint}")
        else:
            statement = "BEGIN"
            if level == "IMMEDIATE":
                statement = "BEGIN IMMEDIATE"
            elif level == "EXCLUSIVE":
                statement = "BEGIN EXCLUSIVE"
            await self._conn().execute(statement)

    async def commit(self) -> None:
        if self._savepoint:
            await self._conn().execute(f"RELEASE SAVEPOINT {self._savepoint}")
            self._savepoint = None
        else:
            await self._conn().execute("COMMIT")

    async def rollback(self) -> None:
        if self._savepoint:
            await self._conn().execute(f"ROLLBACK TO SAVEPOINT {self._savepoint}")
            await self._conn().execute(f"RELEASE SAVEPOINT {self._savepoint}")
            self._savepoint = None
        else:
            await self._conn().execute("ROLLBACK")

    async def __aenter__(self) -> Transaction:
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: t.Any,
    ) -> None:
        if exc_type is not None:
            await self.rollback()
        else:
            await self.commit()
