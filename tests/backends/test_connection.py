from __future__ import annotations

import typing as t

import pytest

from sqln import errors


async def test_execute(connection: t.Any) -> None:
    await connection.execute("insert into tests (id, name) values (3, 'test2')")
    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert amount == 3


async def test_execute_multiple_query_rejected(connection: t.Any, dbs: str) -> None:
    """
    SQLite enforces one statement per execute() — multi-statement SQL is rejected.
    """
    sql = (
        "insert into tests (id, name) values (3, 'test2');"
        "insert into tests (id, name) values (4, 'test2');"
    )
    if dbs == "sqlite":
        with pytest.raises(errors.DatabaseError):
            await connection.execute(sql)
        # nothing was applied
        amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
        assert amount == 2
    else:
        # asyncpg's simple-query protocol still accepts multi-statement SQL
        await connection.execute(sql)
        amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
        assert amount == 4


async def test_execute_script(connection: t.Any) -> None:
    script = (
        "CREATE TABLE script_test (value TEXT);"
        "INSERT INTO script_test VALUES ('semi;colon');"
        "INSERT INTO script_test VALUES ('second')"
    )
    await connection.execute_script(script)
    rows = await connection.fetch_all("SELECT value FROM script_test ORDER BY value")
    assert [row["value"] for row in rows] == ["second", "semi;colon"]
    await connection.execute("DROP TABLE script_test")


async def test_execute_script_translates_errors(connection: t.Any) -> None:
    with pytest.raises(errors.DatabaseError):
        await connection.execute_script("INVALID SQL;")


async def test_postgres_execute_script_uses_simple_query_protocol() -> None:
    from sqln.backends.psql import PsqlConnection

    class RawConnection:
        async def execute(self, sql: str, *args: t.Any, **kwargs: t.Any) -> None:
            self.call = (sql, args, kwargs)

    raw = RawConnection()
    conn = PsqlConnection(raw)
    script = "CREATE TABLE one (id INT); CREATE TABLE two (id INT);"
    await conn.execute_script(script, timeout=2)
    assert raw.call == (script, (), {"timeout": 2})


async def test_manual_query_timeout(engine: t.Any, dbs: str) -> None:
    """The manual per-query deadline fires well before the 8 s busy_timeout."""
    if dbs != "sqlite":
        pytest.skip("manual timeout targets aiosqlite; asyncpg has native per-query timeouts")
    import time

    from sqln.errors import OperationalError

    async with engine.acquire() as writer, engine.acquire() as reader:
        await writer.execute("CREATE TABLE timeout_t (a INT)")
        tr = writer.transaction()
        await tr.start()
        await writer.execute("INSERT INTO timeout_t (a) VALUES (1)")

        # writer holds the write lock: a reader INSERT waits on busy_timeout (8 s)
        start = time.monotonic()
        with pytest.raises(OperationalError, match="timed out"):
            await reader.execute("INSERT INTO timeout_t (a) VALUES (2)", timeout=0.5)
        elapsed = time.monotonic() - start
        assert elapsed < 3, f"timeout fired too late: {elapsed:.2f}s"

        await tr.rollback()
        await writer.execute("DROP TABLE timeout_t")


async def test_execute_many(connection: t.Any, P: t.Callable[[int], str]) -> None:
    sql = f"insert into tests (id, name) values ({P(1)}, {P(2)});"
    await connection.execute_many(sql, [(3, "test1"), (4, "test2")])
    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert amount == 4
    records = await connection.fetch_all("SELECT * from tests order by id")
    assert len(records) == 4
    assert records[2]["id"] == 3
    assert records[2]["name"] == "test1"
    assert records[3]["id"] == 4
    assert records[3]["name"] == "test2"


async def test_execute_and_return(connection: t.Any) -> None:
    record = await connection.fetch_one(
        "INSERT INTO tests (id, name) VALUES (3, 'test2') RETURNING *"
    )
    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert record["id"] == 3
    assert record["name"] == "test2"
    assert amount == 3


async def test_execute_params(connection: t.Any, P: t.Callable[[int], str]) -> None:
    await connection.execute(f"INSERT INTO tests (id, name) VALUES ({P(1)}, {P(2)})", [3, "test3"])
    row = await connection.fetch_one("SELECT * FROM tests where id = 3")
    assert row["id"] == 3
    assert row["name"] == "test3"


async def test_fetch_all(connection: t.Any) -> None:
    row = await connection.fetch_all("SELECT * from tests")
    assert len(row) == 2


async def test_connection_fetch_all_params(connection: t.Any, P: t.Callable[[int], str]) -> None:
    row = await connection.fetch_all(f"SELECT * from tests WHERE id > {P(1)}", [1])
    assert len(row) == 1


async def test_cursor_iterator(connection: t.Any) -> None:
    async with connection.transaction():
        rows = []
        async for row in connection.cursor("SELECT * FROM tests"):
            rows.append(row)
        assert len(rows) == 2


async def test_cursor_fetch_one(connection: t.Any) -> None:
    async with connection.transaction():
        stream = await connection.cursor("SELECT * FROM tests")
        assert await stream.fetch_one() is not None
        assert await stream.fetch_one() is not None
        assert await stream.fetch_one() is None


async def test_cursor_fetch(connection: t.Any) -> None:
    async with connection.transaction():
        stream = await connection.cursor("SELECT * FROM tests")
        assert len(await stream.fetch(8)) == 2
        assert len(await stream.fetch(8)) == 0


async def test_transaction_context(connection: t.Any, P: t.Callable[[int], str]) -> None:
    async with connection.transaction():
        await connection.execute(
            f"INSERT INTO tests (id, name) VALUES ({P(1)}, {P(2)})", [3, "test3"]
        )
        amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
        assert amount == 3

    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert amount == 3


async def test_transaction_context_error(connection: t.Any, P: t.Callable[[int], str]) -> None:
    with pytest.raises(RuntimeError, match="Buu"):
        async with connection.transaction():
            await connection.execute(
                f"INSERT INTO tests (id, name) VALUES ({P(1)}, {P(2)})", [3, "test3"]
            )
            amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
            assert amount == 3
            raise RuntimeError("Buu")
    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert amount == 2


async def test_manual_transaction(connection: t.Any, P: t.Callable[[int], str]) -> None:
    tr = connection.transaction()
    await tr.start()
    await connection.execute(f"INSERT INTO tests (id, name) VALUES ({P(1)}, {P(2)})", [3, "test3"])
    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert amount == 3

    await tr.rollback()

    amount = await connection.fetch_col("SELECT COUNT(1) FROM tests")
    assert amount == 2


async def test_execute_not_exits_table(connection: t.Any) -> None:
    with pytest.raises(errors.OperationalError):
        await connection.execute("SELECT * FROM non_existing_table")


async def test_execute_incorect_syntax(connection: t.Any) -> None:
    with pytest.raises(errors.OperationalError):
        await connection.execute("SELECT FROM test")
