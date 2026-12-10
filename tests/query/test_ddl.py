from __future__ import annotations

from sqln.queries import (
    Boolean,
    Integer,
    Query,
    Text,
)
from sqln.queries.ddl import create_index

create_table = Query.create_table
drop_table = Query.drop_table

users = Query.schema().users


def test_create_table() -> None:
    query = (
        create_table(users)
        .column(users.id, Integer(), primary=True)
        .column(users.name, Text(), nullable=False, default="")
        .column(users.email, Text(), unique=True)
        .column(users.age, Integer(), default=0)
        .column(users.is_active, Boolean(), default=True)
    )
    assert query.to_sql() == (
        (
            'CREATE TABLE "users" ('
            '"id" INTEGER PRIMARY KEY, '
            "\"name\" TEXT NOT NULL DEFAULT '', "
            '"email" TEXT UNIQUE, '
            '"age" INTEGER DEFAULT 0, '
            '"is_active" BOOLEAN DEFAULT TRUE'
            ");"
        ),
        (),
    )


def test_create_table_with_unique() -> None:
    query = (
        create_table(users)
        .column(users.id, Integer())
        .column(users.email, Text())
        .column(users.role, Integer())
        .unique(users.email, name="users_email_unique")
        .unique(users.role, users.id)
    )
    assert query.to_sql() == (
        (
            'CREATE TABLE "users" ('
            '"id" INTEGER, '
            '"email" TEXT, '
            '"role" INTEGER, '
            'CONSTRAINT "users_email_unique" UNIQUE ("email"), '
            'CONSTRAINT "users_role_id_uniq" UNIQUE ("role", "id")'
            ");"
        ),
        (),
    )


def test_create_table_with_index() -> None:
    # Standalone indexes are separate statements (one query per statement).
    create = (
        create_table(users)
        .column(users.id, Integer())
        .column(users.email, Text())
        .column(users.role, Integer())
    )
    idx1 = create_index(users, users.email, name="users_email_ix")
    idx2 = create_index(users, users.role, users.id)
    assert create.to_sql() == (
        'CREATE TABLE "users" ("id" INTEGER, "email" TEXT, "role" INTEGER);',
        (),
    )
    assert idx1.to_sql() == ('CREATE INDEX "users_email_ix" ON "users" ("email");', ())
    assert idx2.to_sql() == ('CREATE INDEX "users_role_id_idx" ON "users" ("role", "id");', ())


def test_create_table_with_multi_primary_key() -> None:
    query = (
        create_table(users)
        .column(users.id, Integer())
        .column(users.email, Text())
        .column(users.role, Integer())
        .primary_key(users.id, users.email)
    )
    assert query.to_sql() == (
        'CREATE TABLE "users" ("id" INTEGER, "email" TEXT, "role" INTEGER, PRIMARY KEY ("id", "email"));',
        (),
    )


def test_create_table_native() -> None:
    query = (
        create_table("users", if_not_exists=True)
        .column("id", Integer(), primary=True)
        .column("name", Text(), nullable=False, default="")
        .column("email", Text(), unique=True)
        .column("age", Integer(), default=0)
        .column("is_active", Boolean(), default=True)
    )
    assert query.to_sql() == (
        (
            'CREATE TABLE IF NOT EXISTS "users" ('
            '"id" INTEGER PRIMARY KEY, '
            "\"name\" TEXT NOT NULL DEFAULT '', "
            '"email" TEXT UNIQUE, '
            '"age" INTEGER DEFAULT 0, '
            '"is_active" BOOLEAN DEFAULT TRUE'
            ");"
        ),
        (),
    )


def test_drop_table_if_exists() -> None:
    query = drop_table(users, if_exists=True)
    assert query.to_sql() == (
        'DROP TABLE IF EXISTS "users"',
        (),
    )


def test_drop_table() -> None:
    query = drop_table(users)
    assert query.to_sql() == (
        'DROP TABLE "users"',
        (),
    )
