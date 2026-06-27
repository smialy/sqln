from __future__ import annotations

import typing as t

from ..api import IEngine
from .psql import create_engine as create_postgres_engine
from .sqlite import create_engine as create_sqlite_engine

# Map DSN prefixes to engine creation functions
type _EngineFactory = t.Callable[..., t.Awaitable[IEngine]]

ENGINE_FACTORIES: dict[str, _EngineFactory] = {
    "sqlite": create_sqlite_engine,
    "postgres": create_postgres_engine,
}


async def create_engine(dialect: str, dsn: str, **kwargs: t.Any) -> IEngine:
    """
    Create an engine based on the dialect in the DSN

    :param dialect: Database dialect (e.g., "sqlite", "postgres")
    :param dsn: Database connection string
    :param kwargs: Additional arguments passed to engine creation functions
    :return: Database engine instance
    """
    # Normalize dialect names
    if dialect in ("psql", "postgres"):
        dialect = "postgres"
    elif dialect in ("sqlite",):
        dialect = "sqlite"

    if dialect not in ENGINE_FACTORIES:
        raise ValueError(f"Unsupported database dialect: {dialect}")

    factory = ENGINE_FACTORIES[dialect]
    return await factory(dsn, **kwargs)
