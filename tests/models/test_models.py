import datetime as dt
import typing as t
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from sqln.models import Index, generate_tables


@dataclass(kw_only=True)
class User:
    uid: UUID
    name: str
    active: bool = True
    created_at: dt.datetime

    class SqlMeta:
        table = "users"
        primary_key = "uid"
        indexes: t.ClassVar[list[Index]] = [Index(["name", "active"], unique=True, method="btree")]


def test_without_annotated_basic() -> None:

    qs = [query.to_sql() for query in generate_tables(User)]
    table, _ = qs[0]
    assert table == (
        'CREATE TABLE "users" ('
        '"uid" UUID NOT NULL, '
        '"name" TEXT NOT NULL, '
        '"active" BOOLEAN NOT NULL DEFAULT TRUE, '
        '"created_at" DATETIME NOT NULL, '
        'PRIMARY KEY ("uid")'
        ");"
    )
    # standalone indexes: one statement per query
    index, _ = qs[1]
    assert index == (
        'CREATE UNIQUE INDEX "users_name_active_idx" ON "users" USING "btree" ("name", "active");'
    )


async def test_create_table(client: t.Any) -> None:
    queries = generate_tables(User)
    for query in queries:
        await client.execute(query)
    await client.execute('DROP TABLE IF EXISTS "users"')


def test_simple_model() -> None:
    @dataclass(kw_only=True)
    class User:
        id: Annotated[int | None, {"primary": True}] = None
        name: Annotated[str, {"size": 100}]
        email: Annotated[str, {"size": 255, "unique": True, "index": True}]
        created_at: dt.datetime

        class SqlMeta:
            table = "users"

    qs = [query.to_sql() for query in generate_tables(User)]
    assert qs[0][0] == (
        'CREATE TABLE "users" ('
        '"id" INTEGER, '
        '"name" VARCHAR(100) NOT NULL, '
        '"email" VARCHAR(255) NOT NULL, '
        '"created_at" DATETIME NOT NULL, '
        'PRIMARY KEY ("id")'
        ");"
    )
