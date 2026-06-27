from __future__ import annotations

import typing as t

import pytest

from sqln.errors import NotSupportedError
from sqln.migrations.locking import acquire_lock, migration_lock


class StubConnection:
    """Minimal IConnection stub recording executed SQL."""

    def __init__(self) -> None:
        self.statements: list[str] = []
        self.fail_on: set[str] = set()

    async def execute(
        self,
        sql: t.Any,
        args: t.Any = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> None:
        if any(f in str(sql) for f in self.fail_on):
            raise RuntimeError(f"simulated failure for {sql}")
        self.statements.append(str(sql).strip())

    def __getattr__(self, name: str) -> t.Any:  # pragma: no cover
        raise AttributeError(f"StubConnection has no attribute {name!r}")


async def test_sqlite_lock_roundtrip() -> None:
    conn = StubConnection()
    async with migration_lock(conn, "sqlite"):
        assert conn.statements[-1] == "BEGIN EXCLUSIVE"
    assert conn.statements[-1] == "COMMIT"


async def test_sqlite_lock_rollback_on_failure() -> None:
    """A failed run must ROLLBACK so partial migrations are not committed."""

    class FailingBody(StubConnection):
        async def execute(self, sql: t.Any, *a: t.Any, **kw: t.Any) -> None:
            if "MIGRATION" in str(sql):
                raise RuntimeError("migration failed")
            await super().execute(sql, *a, **kw)

    conn = FailingBody()
    with pytest.raises(RuntimeError, match="migration failed"):
        async with migration_lock(conn, "sqlite"):
            await conn.execute("BEGIN EXCLUSIVE")
            await conn.execute("MIGRATION 1")
    # No COMMIT after the failure — the run was rolled back instead.
    assert conn.statements[-1] == "ROLLBACK"
    assert "COMMIT" not in conn.statements


async def test_sqlite_commit_failure_rolls_back() -> None:
    class CommitFails(StubConnection):
        async def execute(self, sql: t.Any, *a: t.Any, **kw: t.Any) -> None:
            if "COMMIT" in str(sql):
                raise RuntimeError("commit failed")
            await super().execute(sql, *a, **kw)

    conn = CommitFails()
    with pytest.raises(RuntimeError, match="commit failed"):
        async with migration_lock(conn, "sqlite"):
            pass
    assert conn.statements[-1] == "ROLLBACK"


async def test_postgres_lock_roundtrip() -> None:
    conn = StubConnection()
    async with migration_lock(conn, "postgres"):
        assert conn.statements[-1] == "SELECT pg_advisory_lock(5019283746)"
    assert conn.statements[-1] == "SELECT pg_advisory_unlock(5019283746)"


async def test_postgres_lock_released_on_failure() -> None:
    class FailingBody(StubConnection):
        async def execute(self, sql: t.Any, *a: t.Any, **kw: t.Any) -> None:
            if "MIGRATION" in str(sql):
                raise RuntimeError("migration failed")
            await super().execute(sql, *a, **kw)

    conn = FailingBody()
    with pytest.raises(RuntimeError, match="migration failed"):
        async with migration_lock(conn, "postgres"):
            await conn.execute("SELECT pg_advisory_lock(5019283746)")
            await conn.execute("MIGRATION 1")
    # Advisory lock released even though the body failed.
    assert conn.statements[-1] == "SELECT pg_advisory_unlock(5019283746)"


async def test_acquire_lock_unknown_engine_fails_closed() -> None:
    conn = StubConnection()
    with pytest.raises(NotSupportedError):
        await acquire_lock(conn, "mysql")
    with pytest.raises(NotSupportedError):
        async with migration_lock(conn, "mysql"):
            pass  # pragma: no cover
    assert not conn.statements  # nothing was executed
