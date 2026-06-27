"""Regression tests for SQLite transaction handling (savepoints, single-statement execute)."""

from __future__ import annotations

import typing as t

import pytest

from sqln.backends.sqlite import create_connection
from sqln.errors import OperationalError


@pytest.fixture()
async def conn() -> t.AsyncGenerator[t.Any, None]:
    connection = await create_connection(":memory:")
    yield connection
    await connection.close()


class TestTransactionInTransaction:
    async def test_multi_statement_rejected(self, conn: t.Any) -> None:
        await conn.execute("CREATE TABLE t (a INT)")
        await conn.execute("BEGIN EXCLUSIVE")
        assert conn._connection.in_transaction

        # executescript()/statement splitting are gone: multi-statement SQL
        # must be rejected, and the open transaction must survive the failure
        with pytest.raises(OperationalError):
            await conn.execute("INSERT INTO t VALUES (3); INSERT INTO t VALUES (4)")
        assert conn._connection.in_transaction

        await conn.execute("INSERT INTO t VALUES (5)")
        await conn.execute("COMMIT")
        rows = await conn.fetch_all("SELECT a FROM t ORDER BY a")
        assert [row["a"] for row in rows] == [5]

    async def test_outer_transaction_survives_inner(self, conn: t.Any) -> None:
        await conn.execute("CREATE TABLE t (a INT)")
        await conn.execute("BEGIN EXCLUSIVE")
        assert conn._connection.in_transaction

        async with conn.transaction():
            await conn.execute("INSERT INTO t VALUES (1)")

        with pytest.raises(RuntimeError):
            async with conn.transaction():
                await conn.execute("INSERT INTO t VALUES (2)")
                raise RuntimeError("boom")

        # multi-statement SQL must not implicitly commit the transaction
        with pytest.raises(OperationalError):
            await conn.execute("INSERT INTO t VALUES (3); INSERT INTO t VALUES (4)")
        assert conn._connection.in_transaction

        await conn.execute("COMMIT")
        rows = await conn.fetch_all("SELECT a FROM t ORDER BY a")
        assert [row["a"] for row in rows] == [1]

    async def test_isolation_validated(self, conn: t.Any) -> None:
        with pytest.raises(ValueError):
            tr = conn.transaction(isolation="MALICIOUS")
            await tr.start()

    async def test_valid_isolation_levels(self, conn: t.Any) -> None:
        for level in ("deferred", "IMMEDIATE", "exclusive"):
            async with conn.transaction(isolation=level):
                pass

    async def test_inner_transaction_rollback(self, conn: t.Any) -> None:
        await conn.execute("CREATE TABLE t (a INT)")
        tr = conn.transaction()
        await tr.start()
        await conn.execute("INSERT INTO t VALUES (1)")
        async with conn.transaction():
            await conn.execute("INSERT INTO t VALUES (2)")
        with pytest.raises(RuntimeError):
            async with conn.transaction():
                await conn.execute("INSERT INTO t VALUES (3)")
                raise RuntimeError("boom")
        await tr.rollback()
        rows = await conn.fetch_all("SELECT a FROM t")
        assert rows == []
