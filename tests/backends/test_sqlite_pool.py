"""Tests for SqlitePool using real in-memory connections — no mocks."""

from __future__ import annotations

import asyncio
import functools as ft
import typing as t

import pytest

from sqln.backends.sqlite import SqliteConnection, create_connection
from sqln.backends.sqlite_pool import SqlitePool


def _factory() -> t.Callable[[], t.Awaitable[SqliteConnection]]:
    """Connection factory backed by a real in-memory SQLite database."""
    return ft.partial(create_connection, ":memory:")


async def test_sequential_acquires_reuse_one_connection() -> None:
    pool = SqlitePool(_factory())
    assert len(pool) == 0

    async with pool.acquire() as conn1:
        assert len(pool) == 1
        assert not conn1.is_closed()

    async with pool.acquire() as conn2:
        # Released connections are reused, not re-created
        assert conn2 is conn1
        assert len(pool) == 1

    await pool.close()


async def test_concurrent_acquires_create_separate_connections() -> None:
    pool = SqlitePool(_factory(), maxsize=3)

    async with pool.acquire() as conn1:
        async with pool.acquire() as conn2:
            assert conn1 is not conn2
            assert len(pool) == 2

    async with pool.acquire() as conn3:
        assert conn3 in (conn1, conn2)
        assert len(pool) == 2

    await pool.close()


async def test_maxsize_blocks_until_release() -> None:
    pool = SqlitePool(_factory(), maxsize=1)

    async with pool.acquire():
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.1):
                async with pool.acquire():
                    pass  # pragma: no cover

    # After the holder released, acquire works again
    async with pool.acquire() as conn:
        assert not conn.is_closed()

    await pool.close()


async def test_concurrent_acquires_respect_ceiling() -> None:
    pool = SqlitePool(_factory(), maxsize=2)

    async def grab() -> SqliteConnection:
        async with pool.acquire() as conn:
            assert not conn.is_closed()
            await asyncio.sleep(0.05)
            return conn

    conns = await asyncio.gather(grab(), grab(), grab(), grab())
    # Four concurrent acquires against a ceiling of two connections
    assert len(pool) == 2
    assert len({id(c) for c in conns}) <= 2

    await pool.close()


async def test_close_destroys_idle_connections() -> None:
    pool = SqlitePool(_factory())
    async with pool.acquire() as conn:
        pass

    await pool.close()
    assert conn.is_closed()
    assert len(pool) == 0


async def test_release_after_close_closes_connection() -> None:
    pool = SqlitePool(_factory())
    async with pool.acquire() as conn:
        await pool.close()

    # Holder releases into a closed pool: connection is destroyed
    assert conn.is_closed()
    assert len(pool) == 0


async def test_acquire_after_close_raises() -> None:
    pool = SqlitePool(_factory())
    await pool.close()

    with pytest.raises(RuntimeError):
        async with pool.acquire():
            pass  # pragma: no cover


async def test_pooled_connections_are_functional() -> None:
    pool = SqlitePool(_factory())

    async with pool.acquire() as conn:
        await conn.execute("CREATE TABLE t (id INTEGER)")
        await conn.execute("INSERT INTO t (id) VALUES (?)", [42])

    async with pool.acquire() as conn:
        # Same connection: data written by the previous holder is visible
        value = await conn.fetch_col("SELECT id FROM t")
        assert value == 42

    await pool.close()


async def test_concurrent_holders_have_isolated_connections() -> None:
    pool = SqlitePool(_factory(), maxsize=2)

    async with pool.acquire() as conn1:
        async with pool.acquire() as conn2:
            assert conn1 is not conn2
            # In-memory DBs are per-connection: each holder sees only its own data
            await conn1.execute("CREATE TABLE a (id INTEGER)")
            with pytest.raises(Exception):
                await conn2.execute("SELECT * FROM a")

    await pool.close()
