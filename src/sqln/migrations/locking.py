from __future__ import annotations

import contextlib as cl
import typing as t

from sqln.errors import NotSupportedError

if t.TYPE_CHECKING:
    from sqln.api import IConnection

# Arbitrary fixed hash namespace ID for sqln advisory lock in Postgres.
PG_MIGRATION_LOCK_ID = 5019283746


def _check_engine(engine_name: str) -> None:
    """
    Refuse to run migrations against backends without a known lock strategy.

    Migrations without distributed locking are unsafe: silently proceeding
    for unknown engines could corrupt the schema in concurrent deploys.
    """
    if engine_name not in ("postgres", "sqlite"):
        raise NotSupportedError(
            f"No migration lock strategy for backend {engine_name!r}. "
            "Supported backends: postgres, sqlite"
        )


async def acquire_lock(conn: IConnection, engine_name: str) -> None:
    """
    Acquire an exclusive lock before running migrations to prevent
    distributed race conditions.

    :raises NotSupportedError: for backends without a lock strategy
    """
    _check_engine(engine_name)
    if engine_name == "postgres":
        # Use a session-level advisory lock
        await conn.execute(f"SELECT pg_advisory_lock({PG_MIGRATION_LOCK_ID})")
    else:
        # Acquire an exclusive transaction
        await conn.execute("BEGIN EXCLUSIVE")


async def _rollback_best_effort(conn: IConnection) -> None:
    """
    Roll back the current transaction, swallowing secondary errors.

    Used on the failure path: the original exception must take priority,
    but the partially applied work must not be committed by whoever
    cleans up the connection afterwards.
    """
    with cl.suppress(Exception):
        await conn.execute("ROLLBACK")


@cl.asynccontextmanager
async def migration_lock(conn: IConnection, engine_name: str) -> t.AsyncGenerator[None]:
    """
    Hold the migration lock for the duration of a migration run.

    Postgres: acquires a session-level advisory lock on entry and releases
    it on exit. The lock is transaction-independent, so inner migration
    transactions commit independently.

    SQLite: opens a ``BEGIN EXCLUSIVE`` transaction on entry. On clean exit
    the transaction is COMMIT-ed; on failure it is ROLLBACK-ed so that
    partially applied migrations of the run are never committed.
    """
    _check_engine(engine_name)
    await acquire_lock(conn, engine_name)
    try:
        try:
            yield
        except BaseException:
            if engine_name == "sqlite":
                await _rollback_best_effort(conn)
            raise
        if engine_name == "sqlite":
            try:
                await conn.execute("COMMIT")
            except BaseException:
                await _rollback_best_effort(conn)
                raise
    finally:
        if engine_name == "postgres":
            # Session-level lock: release regardless of commit outcome.
            await conn.execute(f"SELECT pg_advisory_unlock({PG_MIGRATION_LOCK_ID})")
