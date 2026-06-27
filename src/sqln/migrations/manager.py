from __future__ import annotations

import typing as t
from pathlib import Path

from sqln.api import IEngine
from sqln.queries import Query, Table, func

from .discovery import discover_migrations
from .graph import DependencyError, resolve_dag
from .locking import migration_lock
from .models import MigrationDef

_TRACKING = Table("sqln_migrations")


class MigrationManager:
    """
    Manages database migrations, allowing modular registration
    of migration directories (groups) and executing them safely.
    """

    def __init__(self, engine: IEngine, engine_name: str) -> None:
        self.engine = engine
        self.engine_name = engine_name
        self._registry: dict[str, Path] = {}

    def add_migration_path(self, group_name: str, path: str | Path) -> None:
        """
        Register a directory containing migrations for a specific group.
        """
        p = Path(path)
        if not p.exists() or not p.is_dir():
            raise ValueError(f"Migration path does not exist or is not a directory: {path}")

        self._registry[group_name] = p

    def remove_migration_path(self, group_name: str) -> None:
        """
        Remove a migration group from the manager.
        """
        self._registry.pop(group_name, None)

    def get_registered_groups(self) -> list[str]:
        """
        List all currently registered migration groups.
        """
        return list(self._registry.keys())

    async def _ensure_migrations_table(self, conn: t.Any) -> None:
        """
        Ensure the sqln_migrations tracking table exists.
        """
        await conn.execute(
            Query.create_table(_TRACKING, if_not_exists=True)
            .column("group_name", "string", nullable=False)
            .column("version", "string", nullable=False)
            .column("applied_at", "datetime", default=func.CURRENT_TIMESTAMP)
            .primary_key("group_name", "version")
        )

    async def upgrade(self, group: str | None = None) -> None:
        """
        Run all pending migrations safely.

        :param group: optional group name; when given, only pending migrations
            of that group are executed. All dependencies of those migrations
            must already be applied (including cross-group ones) — a pending
            dependency raises ``DependencyError``.

        The whole run is guarded by the migration lock. On SQLite the lock
        transaction is committed on success and rolled back on failure, so a
        failed run never leaves partially applied migrations behind.
        On Postgres each migration commits independently and the session
        advisory lock is always released.
        """
        async with self.engine.acquire() as conn:
            async with migration_lock(conn, self.engine_name):
                # 1. Ensure tracking table exists
                await self._ensure_migrations_table(conn)

                # 2. Discover migrations and sort them topologically
                migrations = discover_migrations(self._registry)
                plan = resolve_dag(migrations)

                # 3. Fetch applied migrations
                rows = await conn.fetch_all(Query.select(_TRACKING.group_name, _TRACKING.version))
                applied = {(row["group_name"], row["version"]): True for row in rows}

                # 4. Validate then execute pending migrations. Dependency
                # checks run before anything executes so a group-filtered run
                # never leaves per-migration commits (Postgres) behind.
                pending = [
                    m
                    for m in plan
                    if (group is None or m.group_name == group) and m.identity not in applied
                ]
                for migration in pending:
                    for dep in migration.depends_on:
                        if dep not in applied and dep not in {m.identity for m in pending}:
                            raise DependencyError(
                                f"Migration {migration.identity} depends on {dep}, "
                                "which is not applied. Run 'upgrade' for its group first."
                            )

                for migration in pending:
                    async with conn.transaction():
                        await migration.up_func(conn)
                        await conn.execute(
                            Query.insert(_TRACKING).values(
                                group_name=migration.group_name, version=migration.version
                            )
                        )
                        applied[migration.identity] = True

    async def downgrade(self, group: str, to_version: str | None = None) -> None:
        """
        Revert applied migrations of ``group`` in reverse dependency order.

        :param group: group name to revert (required — reverting several
            groups at once has no well-defined order).
        :param to_version: revert down TO this version, exclusive — the
            migration with this version stays applied. ``None`` reverts the
            whole group back to its initial state.

        A migration is skipped when another group still has an applied
        migration that depends on it (same-group dependents are reverted
        first, so they never block). Each revert runs inside its own
        transaction and removes its row from the tracking table.
        """
        if group not in self._registry:
            raise ValueError(f"Unknown migration group: {group!r}")
        if to_version is not None:
            known = {m.version for m in discover_migrations({group: self._registry[group]})}
            if to_version not in known:
                raise ValueError(
                    f"Unknown version {to_version!r} in group {group!r}. "
                    f"Known versions: {sorted(known)}"
                )

        async with self.engine.acquire() as conn:
            async with migration_lock(conn, self.engine_name):
                rows = await conn.fetch_all(Query.select(_TRACKING.group_name, _TRACKING.version))
                applied = {(row["group_name"], row["version"]): True for row in rows}

                # Full DAG, then walk it backwards: dependents always come
                # before their dependencies in the reverse order.
                migrations = discover_migrations(self._registry)
                plan = list(reversed(resolve_dag(migrations)))

                targets = [
                    m
                    for m in plan
                    if m.group_name == group
                    and m.identity in applied
                    and (to_version is None or m.version > to_version)
                ]
                target_ids = {m.identity for m in targets}
                kept: dict[tuple[str, str], bool] = {
                    k: v for k, v in applied.items() if k not in target_ids
                }

                for migration in targets:
                    for other, _ in kept.items():
                        other_def = self._find(migrations, other)
                        if other_def is not None and migration.identity in other_def.depends_on:
                            raise DependencyError(
                                f"Cannot revert {migration.identity}: applied migration "
                                f"{other_def.identity} depends on it"
                            )
                    async with conn.transaction():
                        await migration.down_func(conn)
                        await conn.execute(
                            Query.delete(_TRACKING).where(
                                (_TRACKING.group_name == migration.group_name)
                                & (_TRACKING.version == migration.version)
                            )
                        )

    @staticmethod
    def _find(migrations: list[MigrationDef], identity: tuple[str, str]) -> MigrationDef | None:
        """Look up a discovered migration by its ``(group_name, version)`` identity."""
        return next((m for m in migrations if m.identity == identity), None)
