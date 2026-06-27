from __future__ import annotations

import contextlib
import os
import typing as t

import pytest

from sqln.backends import create_engine
from sqln.client import Client

DEFAULT_PSQL_URL = "postgresql://postgres:postgres@localhost/postgres"


def _default_sqlite_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    """
    Build a default SQLite DSN on a local (tmpfs-backed) filesystem.

    SQLite is not reliable on shared/network filesystems (9p, virtiofs,
    NFS, ...): page writes may not be visible to later reads, which
    manifests as "file is not a database" or "database disk image is
    malformed" errors. The default therefore never lives in the current
    working directory, which is frequently a VM shared folder.
    """
    return str(tmp_path_factory.mktemp("sqln-sqlite") / "test.db")


@pytest.fixture(scope="session")
def P(dbs: str) -> t.Callable[[int], str]:
    """
    Raw-SQL placeholder generator per backend dialect:
    ``?`` for sqlite, ``$N`` for postgres.
    """
    if dbs == "sqlite":
        return lambda n: "?"
    if dbs == "postgres":
        return lambda n: f"${n}"
    raise ValueError(f"Unknown dialect type: {dbs}")


@pytest.fixture(scope="session")
def db_config(
    dbs: str, tmp_path_factory: pytest.TempPathFactory
) -> t.Generator[tuple[str, str], None, None]:
    if dbs == "sqlite":
        dsn = os.environ.get("SQLITE_TEST_URL") or _default_sqlite_url(tmp_path_factory)
        try:
            yield dbs, dsn
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(dsn)
    elif dbs == "postgres":
        yield dbs, os.environ.get("PSQL_TEST_URL", DEFAULT_PSQL_URL)
    else:
        raise ValueError(f"Unknown dialect type: {dbs}")


@pytest.fixture()
async def engine(db_config: tuple[str, str]) -> t.AsyncGenerator[t.Any, None]:
    engine = await create_engine(*db_config)
    yield engine
    await engine.close()


@contextlib.asynccontextmanager
async def on_data(engine: t.Any, P: t.Callable[[int], str]) -> t.AsyncGenerator[None, None]:
    async with engine.acquire() as conn:
        await conn.execute("DROP TABLE IF EXISTS tests")
        await conn.execute("DROP TABLE IF EXISTS users")
        await conn.execute("CREATE TABLE tests (id INTEGER, name text)")
        await conn.execute(
            f"INSERT INTO tests (id, name) VALUES ({P(1)}, {P(2)})",
            (1, "test1"),
        )
        await conn.execute(
            f"INSERT INTO tests (id, name) VALUES ({P(1)}, {P(2)})",
            (2, "test2"),
        )
    yield
    async with engine.acquire() as conn:
        await conn.execute("DROP TABLE IF EXISTS tests;")


@pytest.fixture()
async def connection(engine: t.Any, P: t.Callable[[int], str]) -> t.AsyncGenerator[t.Any, None]:
    async with on_data(engine, P):
        async with engine.acquire() as conn:
            yield conn


@pytest.fixture()
async def client(engine: t.Any, P: t.Callable[[int], str]) -> t.AsyncGenerator[Client, None]:
    async with on_data(engine, P):
        yield Client(engine)


def pytest_addoption(parser: t.Any) -> None:
    parser.addoption(
        "--db",
        action="store",
        help="Database backend: sqlite, postgres, or all",
    )


def pytest_generate_tests(metafunc: t.Any) -> None:
    if "dbs" in metafunc.fixturenames:
        db_option = metafunc.config.getoption("db")
        backends = ["sqlite"]
        if db_option == "all":
            backends = ["sqlite", "postgres"]
        elif db_option:
            backends = db_option.split(",")
        metafunc.parametrize("dbs", backends, scope="session")
