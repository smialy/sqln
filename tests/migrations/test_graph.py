import typing as t

import pytest

from sqln.migrations.graph import DependencyError, resolve_dag
from sqln.migrations.models import MigrationDef


async def dummy_up(conn: t.Any) -> None:
    pass


async def dummy_down(conn: t.Any) -> None:
    pass


def create_migration(
    group_name: str, version: str, depends_on: list[tuple[str, str]] | None = None
) -> MigrationDef:
    return MigrationDef(
        group_name=group_name,
        version=version,
        name=f"test_{version}",
        path="dummy",
        depends_on=depends_on or [],
        up_func=dummy_up,
        down_func=dummy_down,
    )


def test_resolve_dag_linear() -> None:
    m1 = create_migration("core", "0001")
    m2 = create_migration("core", "0002", [("core", "0001")])
    m3 = create_migration("core", "0003", [("core", "0002")])

    # Shuffle input
    migrations = [m3, m1, m2]

    resolved = resolve_dag(migrations)

    assert [m.version for m in resolved] == ["0001", "0002", "0003"]


def test_resolve_dag_complex() -> None:
    core_1 = create_migration("core", "0001")
    auth_1 = create_migration("auth", "0001", [("core", "0001")])
    billing_1 = create_migration("billing", "0001", [("core", "0001")])
    billing_2 = create_migration("billing", "0002", [("billing", "0001"), ("auth", "0001")])

    migrations = [billing_2, billing_1, auth_1, core_1]

    resolved = resolve_dag(migrations)

    assert resolved[0] == core_1
    # auth_1 and billing_1 could be in either order depending on alphabetical sort
    assert billing_2 == resolved[-1]


def test_resolve_dag_missing_dep() -> None:
    m1 = create_migration("core", "0001", [("missing", "0001")])

    with pytest.raises(DependencyError, match="missing migration"):
        resolve_dag([m1])


def test_resolve_dag_circular_dep() -> None:
    m1 = create_migration("core", "0001", [("core", "0002")])
    m2 = create_migration("core", "0002", [("core", "0001")])

    with pytest.raises(DependencyError, match="Circular dependency"):
        resolve_dag([m1, m2])
