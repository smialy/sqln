from __future__ import annotations

import collections

from .models import MigrationDef


class DependencyError(Exception):
    pass


def resolve_dag(migrations: list[MigrationDef]) -> list[MigrationDef]:
    """
    Takes an unordered list of MigrationDefs and returns them sorted
    topologically according to their dependencies.
    """
    # Create graph and in-degree counter
    graph: dict[tuple[str, str], list[MigrationDef]] = collections.defaultdict(list)
    in_degree: dict[tuple[str, str], int] = {m.identity: 0 for m in migrations}

    for migration in migrations:
        for dep in migration.depends_on:
            if dep not in in_degree:
                raise DependencyError(
                    f"Migration {migration.identity} depends on missing migration {dep}"
                )
            graph[dep].append(migration)
            in_degree[migration.identity] += 1

    # Queue of nodes with no incoming edges
    queue: collections.deque[MigrationDef] = collections.deque(
        m for m in migrations if in_degree[m.identity] == 0
    )

    # To ensure deterministic ordering, sort the initial queue
    queue = collections.deque(sorted(queue, key=lambda x: (x.group_name, x.version)))

    sorted_migrations: list[MigrationDef] = []

    while queue:
        current = queue.popleft()
        sorted_migrations.append(current)

        # Iterate over neighbors
        neighbors = graph[current.identity]

        # Sort neighbors for deterministic execution order
        neighbors.sort(key=lambda x: (x.group_name, x.version))

        for neighbor in neighbors:
            in_degree[neighbor.identity] -= 1
            if in_degree[neighbor.identity] == 0:
                queue.append(neighbor)

    if len(sorted_migrations) != len(migrations):
        raise DependencyError("Circular dependency detected in migrations")

    return sorted_migrations
