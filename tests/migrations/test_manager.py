import typing as t
import uuid
from pathlib import Path

import pytest

from sqln import errors
from sqln.migrations.graph import DependencyError
from sqln.migrations.manager import MigrationManager


@pytest.fixture
def tmp_registry(tmp_path: Path, dbs: str) -> dict[str, Path]:
    """Single "core" group with a py + a sql migration, unique per test."""
    suffix = uuid.uuid4().hex[:8]
    core_path = tmp_path / "core"
    core_path.mkdir()

    # Simple migration creating a table
    py_file = core_path / "0001_initial.py"
    py_file.write_text(f"""
from sqln.api import IConnection

async def up(conn: IConnection):
    await conn.execute("CREATE TABLE mock_{suffix} (id INT)")

async def down(conn: IConnection):
    await conn.execute("DROP TABLE mock_{suffix}")
""")

    sql_file = core_path / "0002_add_row.sql"
    sql_file.write_text(f"""
-- depends_on: core_{suffix}@0001
-- ==== UP ====
INSERT INTO mock_{suffix} (id) VALUES (42);
-- ==== DOWN ====
DELETE FROM mock_{suffix} WHERE id = 42;
""")

    return {f"core_{suffix}": core_path}


@pytest.fixture
def tmp_registry_two_groups(tmp_path: Path, dbs: str) -> dict[str, Path]:
    """Two groups ("core", "app"); app@0001 depends on core@0002."""
    suffix = uuid.uuid4().hex[:8]
    core_group = f"core_{suffix}"
    app_group = f"app_{suffix}"
    core_path = tmp_path / "core"
    core_path.mkdir()
    app_path = tmp_path / "app"
    app_path.mkdir()

    (core_path / "0001_initial.py").write_text(f"""
from sqln.api import IConnection

async def up(conn: IConnection):
    await conn.execute("CREATE TABLE mock_{suffix} (id INT)")

async def down(conn: IConnection):
    await conn.execute("DROP TABLE mock_{suffix}")
""")

    (core_path / "0002_add_row.sql").write_text(f"""
-- depends_on: {core_group}@0001
-- ==== UP ====
INSERT INTO mock_{suffix} (id) VALUES (42);
-- ==== DOWN ====
DELETE FROM mock_{suffix} WHERE id = 42;
""")

    # app group: depends on core@0002. Two statements -> a Python migration
    # (one execute per statement).
    (app_path / "0001_app_table.py").write_text(f"""
from sqln.api import IConnection

depends_on = [("{core_group}", "0002")]

async def up(conn: IConnection):
    await conn.execute("CREATE TABLE app_table_{suffix} (name TEXT)")
    await conn.execute("INSERT INTO mock_{suffix} (id) VALUES (7)")

async def down(conn: IConnection):
    await conn.execute("DELETE FROM mock_{suffix} WHERE id = 7")
    await conn.execute("DROP TABLE app_table_{suffix}")
""")

    (app_path / "0002_app_more.py").write_text(f"""
from sqln.api import IConnection

depends_on = [("{app_group}", "0001")]

async def up(conn: IConnection):
    await conn.execute("ALTER TABLE app_table_{suffix} ADD COLUMN flag INT")

async def down(conn: IConnection):
    await conn.execute("ALTER TABLE app_table_{suffix} DROP COLUMN flag")
""")

    return {core_group: core_path, app_group: app_path}


@pytest.mark.asyncio
async def test_migration_manager_upgrade(
    engine: t.Any, tmp_registry: dict[str, Path], dbs: str, P: t.Callable[[int], str]
) -> None:
    ((group, _),) = tmp_registry.items()

    # Setup manager
    manager = MigrationManager(engine, engine_name=dbs)
    manager.add_migration_path(group, tmp_registry[group])

    # 1. Run upgrade
    await manager.upgrade()

    # 2. Check tracking table
    async with engine.acquire() as conn:
        rows = await conn.fetch_all(
            f"SELECT group_name, version FROM sqln_migrations WHERE group_name = {P(1)}"
            " ORDER BY version",
            [group],
        )
        assert len(rows) == 2
        assert rows[0]["group_name"] == group
        assert rows[0]["version"] == "0001"

        assert rows[1]["group_name"] == group
        assert rows[1]["version"] == "0002"

        # 3. Check actual table data
        mock_rows = await conn.fetch_all(f"SELECT id FROM mock_{group.removeprefix('core_')}")
        assert len(mock_rows) == 1
        assert mock_rows[0]["id"] == 42

    # 4. Run upgrade again (idempotent, shouldn't crash or re-run)
    await manager.upgrade()


@pytest.mark.asyncio
async def test_upgrade_group_filter(
    engine: t.Any, tmp_registry_two_groups: dict[str, Path], dbs: str, P: t.Callable[[int], str]
) -> None:
    core_group, app_group = tmp_registry_two_groups.keys()
    manager = MigrationManager(engine, engine_name=dbs)
    for group, path in tmp_registry_two_groups.items():
        manager.add_migration_path(group, path)

    # Only "core" group runs
    await manager.upgrade(group=core_group)

    async with engine.acquire() as conn:
        rows = await conn.fetch_all(
            f"SELECT group_name, version FROM sqln_migrations WHERE group_name IN ({P(1)}, {P(2)})"
            " ORDER BY version, group_name",
            [core_group, app_group],
        )
        assert [(r["group_name"], r["version"]) for r in rows] == [
            (core_group, "0001"),
            (core_group, "0002"),
        ]
        # app_table must not exist yet
        with pytest.raises(errors.OperationalError):
            await conn.fetch_all(f"SELECT * FROM app_table_{core_group.removeprefix('core_')}")


@pytest.mark.asyncio
async def test_upgrade_group_blocked_by_pending_dep(
    engine: t.Any, tmp_registry_two_groups: dict[str, Path], dbs: str, P: t.Callable[[int], str]
) -> None:
    core_group, app_group = tmp_registry_two_groups.keys()
    manager = MigrationManager(engine, engine_name=dbs)
    for group, path in tmp_registry_two_groups.items():
        manager.add_migration_path(group, path)

    # app@0001 depends on core@0002 which is not applied yet
    with pytest.raises(DependencyError):
        await manager.upgrade(group=app_group)

    # After upgrading core, app upgrades fine
    await manager.upgrade(group=core_group)
    await manager.upgrade(group=app_group)
    async with engine.acquire() as conn:
        rows = await conn.fetch_all(
            f"SELECT count(*) AS n FROM sqln_migrations WHERE group_name IN ({P(1)}, {P(2)})",
            [core_group, app_group],
        )
        assert rows[0]["n"] == 4


@pytest.mark.asyncio
async def test_downgrade_full_and_partial(
    engine: t.Any, tmp_registry_two_groups: dict[str, Path], dbs: str, P: t.Callable[[int], str]
) -> None:
    core_group, app_group = tmp_registry_two_groups.keys()
    suffix = core_group.removeprefix("core_")
    manager = MigrationManager(engine, engine_name=dbs)
    for group, path in tmp_registry_two_groups.items():
        manager.add_migration_path(group, path)
    await manager.upgrade()

    # Partial: revert app back to 0001 (0002 dropped)
    await manager.downgrade(app_group, to_version="0001")
    async with engine.acquire() as conn:
        rows = await conn.fetch_all(
            f"SELECT group_name, version FROM sqln_migrations WHERE group_name IN ({P(1)}, {P(2)})"
            " ORDER BY version, group_name",
            [core_group, app_group],
        )
        assert [(r["group_name"], r["version"]) for r in rows] == [
            (app_group, "0001"),
            (core_group, "0001"),
            (core_group, "0002"),
        ]
        # 'flag' column gone, table itself still there
        with pytest.raises(errors.OperationalError):
            await conn.fetch_all(f"SELECT flag FROM app_table_{suffix}")
        assert len(await conn.fetch_all(f"SELECT name FROM app_table_{suffix}")) == 0

    # Full: revert app, then whole core group
    await manager.downgrade(app_group)
    await manager.downgrade(core_group)
    async with engine.acquire() as conn:
        rows = await conn.fetch_all(
            f"SELECT group_name, version FROM sqln_migrations WHERE group_name IN ({P(1)}, {P(2)})",
            [core_group, app_group],
        )
        assert [(r["group_name"], r["version"]) for r in rows] == []
        # core@0002 DOWN removed the row; core@0001 DOWN dropped mock_table
        with pytest.raises(errors.OperationalError):
            await conn.fetch_all(f"SELECT * FROM mock_{suffix}")


@pytest.mark.asyncio
async def test_downgrade_blocked_by_dependent(
    engine: t.Any, tmp_registry_two_groups: dict[str, Path], dbs: str, P: t.Callable[[int], str]
) -> None:
    core_group, _ = tmp_registry_two_groups.keys()
    manager = MigrationManager(engine, engine_name=dbs)
    for group, path in tmp_registry_two_groups.items():
        manager.add_migration_path(group, path)
    await manager.upgrade()

    # app@0001 (applied) depends on core@0002 → reverting core@0002 must fail
    with pytest.raises(DependencyError, match="depends on it"):
        await manager.downgrade(core_group, to_version="0001")
