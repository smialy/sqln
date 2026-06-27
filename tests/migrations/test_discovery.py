from pathlib import Path

import pytest

from sqln.migrations.discovery import discover_migrations


@pytest.fixture
def tmp_registry(tmp_path: Path) -> dict[str, Path]:
    core_path = tmp_path / "core"
    core_path.mkdir()

    # 1. Valid python migration
    py_file = core_path / "0001_initial.py"
    py_file.write_text("""
from sqln.api import IConnection

depends_on = [("other", "0001")]

async def up(conn: IConnection):
    await conn.execute("CREATE TABLE foo")

async def down(conn: IConnection):
    pass
""")

    # 2. Valid SQL migration
    sql_file = core_path / "0002_add_bar.sql"
    sql_file.write_text("""
-- depends_on: core@0001
-- ==== UP ====
CREATE TABLE bar (id INT);
-- ==== DOWN ====
DROP TABLE bar;
""")

    # 3. SQL Migration with no down block
    sql_file2 = core_path / "0003_add_baz.sql"
    sql_file2.write_text("""
-- depends_on: core@0002
CREATE TABLE baz (id INT);
""")

    return {"core": core_path}


def test_discover_migrations(tmp_registry: dict[str, Path]) -> None:
    migrations = discover_migrations(tmp_registry)

    assert len(migrations) == 3

    # Sort them to be deterministic
    migrations.sort(key=lambda m: m.version)

    m1 = migrations[0]
    assert m1.version == "0001"
    assert m1.name == "initial"
    assert m1.depends_on == [("other", "0001")]
    assert callable(m1.up_func)

    m2 = migrations[1]
    assert m2.version == "0002"
    assert m2.name == "add_bar"
    assert m2.depends_on == [("core", "0001")]
    assert callable(m2.up_func)

    m3 = migrations[2]
    assert m3.version == "0003"
    assert m3.name == "add_baz"
    assert m3.depends_on == [("core", "0002")]
    assert callable(m3.up_func)
