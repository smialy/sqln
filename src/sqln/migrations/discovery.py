from __future__ import annotations

import importlib.util
import re
import sys
import typing as t
from pathlib import Path

from sqln.api import IConnection

from .models import MigrationDef


class DiscoveryError(Exception):
    pass


SQL_DEPENDS_REGEX = re.compile(
    r"^--\s*depends_on:\s*([a-zA-Z0-9_-]+)@([a-zA-Z0-9_\.-]+)\s*$", re.MULTILINE
)

# Versions must be zero-padded numbers (e.g. ``0001``) so that lexicographic
# ordering used by discovery/graph resolution matches numeric order
# (``"10" < "9"`` would otherwise break the sort).
_VERSION_REGEX = re.compile(r"^0\d+$")


def discover_migrations(registry: dict[str, Path]) -> list[MigrationDef]:
    """
    Scans the registered paths for SQL and Python migration files,
    parses them, and returns a list of MigrationDef objects.
    """
    discovered: list[MigrationDef] = []

    for group_name, path in registry.items():
        if not path.exists():
            continue

        for file_path in path.iterdir():
            if not file_path.is_file():
                continue

            # Format expected: version_name.sql or version_name.py
            # e.g., 0001_create_users.py
            parts = file_path.stem.split("_", 1)
            if len(parts) < 2:
                continue

            version, name = parts

            if not _VERSION_REGEX.fullmatch(version):
                raise DiscoveryError(
                    f"Migration file {file_path.name!r} has invalid version {version!r}. "
                    "Versions must be zero-padded numbers (e.g. 0001) so they sort correctly."
                )

            if file_path.suffix == ".py":
                discovered.append(_load_python_migration(group_name, version, name, file_path))
            elif file_path.suffix == ".sql":
                discovered.append(_load_sql_migration(group_name, version, name, file_path))

    return discovered


def _load_python_migration(
    group_name: str, version: str, name: str, file_path: Path
) -> MigrationDef:
    module_name = f"sqln_migration_{group_name}_{version}"
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise DiscoveryError(f"Could not load python migration file: {file_path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    up_func = getattr(module, "up", None)
    down_func = getattr(module, "down", None)
    depends_on = getattr(module, "depends_on", [])

    if not callable(up_func) or not callable(down_func):
        raise DiscoveryError(f"Migration {file_path} must define async 'up(conn)' and 'down(conn)'")

    return MigrationDef(
        group_name=group_name,
        version=version,
        name=name,
        path=str(file_path),
        depends_on=depends_on,
        up_func=t.cast(t.Callable[[IConnection], t.Awaitable[None]], up_func),
        down_func=t.cast(t.Callable[[IConnection], t.Awaitable[None]], down_func),
    )


def _load_sql_migration(group_name: str, version: str, name: str, file_path: Path) -> MigrationDef:
    content = file_path.read_text(encoding="utf-8")

    # Parse dependencies from comments: -- depends_on: core@0001
    depends_on: list[tuple[str, str]] = []
    for match in SQL_DEPENDS_REGEX.finditer(content):
        depends_on.append((match.group(1), match.group(2)))

    # Split up and down blocks
    up_block = ""
    down_block = ""

    parts = re.split(r"^--\s*====\s*DOWN\s*====\s*$", content, flags=re.MULTILINE)

    if len(parts) == 2:
        up_block = parts[0].strip()
        down_block = parts[1].strip()

        # Remove -- ==== UP ==== if it exists
        up_parts = re.split(r"^--\s*====\s*UP\s*====\s*$", up_block, flags=re.MULTILINE)
        if len(up_parts) == 2:
            up_block = up_parts[1].strip()
    else:
        # Defaults to just UP if DOWN block not found
        up_block = content.strip()

    # Create closures for the execute calls
    async def up_func(conn: IConnection) -> None:
        if up_block:
            await conn.execute(up_block)

    async def down_func(conn: IConnection) -> None:
        if down_block:
            await conn.execute(down_block)

    return MigrationDef(
        group_name=group_name,
        version=version,
        name=name,
        path=str(file_path),
        depends_on=depends_on,
        up_func=up_func,
        down_func=down_func,
    )
