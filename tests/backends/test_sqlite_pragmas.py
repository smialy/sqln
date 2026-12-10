"""SQLite uses WAL for file databases; callers cannot override the journal mode."""

import pathlib as pl
import sqlite3
import typing as t

import aiosqlite
import pytest

from sqln.backends.sqlite import create_connection


async def test_file_database_uses_wal(tmp_path: pl.Path) -> None:
    conn = await create_connection(str(tmp_path / "test.db"))
    try:
        assert await conn.fetch_col("PRAGMA journal_mode") == "wal"
    finally:
        await conn.close()


async def test_journal_mode_override_is_rejected(tmp_path: pl.Path) -> None:
    path = tmp_path / "test.db"
    with pytest.raises(ValueError, match="journal_mode"):
        await create_connection(str(path), pragmas={"journal_mode": "DELETE"})
    assert not path.exists()


async def test_failed_pragma_closes_connection(
    tmp_path: pl.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "locked.db"
    blocker = sqlite3.connect(path, isolation_level=None)
    blocker.execute("CREATE TABLE t (x INTEGER)")
    blocker.execute("BEGIN EXCLUSIVE")
    blocker.execute("INSERT INTO t VALUES (1)")

    opened: list[aiosqlite.Connection] = []
    connect = aiosqlite.connect

    async def tracked_connect(*args: str | pl.Path, **kwargs: t.Any) -> aiosqlite.Connection:
        connection = await connect(*args, **kwargs)
        opened.append(connection)
        return connection

    monkeypatch.setattr(aiosqlite, "connect", tracked_connect)
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            await create_connection(str(path), timeout=0)
        assert len(opened) == 1
        with pytest.raises(ValueError, match="no active connection"):
            await opened[0].execute("SELECT 1")
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
