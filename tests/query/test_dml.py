from __future__ import annotations

import pytest

from sqln.queries import (
    Query,
    Schema,
)

tu = Schema().user

insert = Query.insert
update = Query.update
delete = Query.delete


def test_inserr_values_as_dict() -> None:
    query = insert(tu).values({"name": "John", "age": 8})
    assert query.to_sql() == (
        'INSERT INTO "user" ("name", "age") VALUES (?, ?)',
        ("John", 8),
    )


def test_insert_basic() -> None:
    query = insert(tu).values(name="John", age=8)
    assert query.to_sql() == (
        'INSERT INTO "user" ("name", "age") VALUES (?, ?)',
        (
            "John",
            8,
        ),
    )


def test_insert_returning_columns() -> None:
    query = insert(tu).values(name="John", age=8).returning(tu.id, tu.name, tu.age)
    assert query.to_sql() == (
        'INSERT INTO "user" ("name", "age") VALUES (?, ?) RETURNING "id", "name", "age"',
        ("John", 8),
    )


def test_insert_returning_all() -> None:
    query = insert(tu).values(name="John", age=8).returning()
    assert query.to_sql() == (
        'INSERT INTO "user" ("name", "age") VALUES (?, ?) RETURNING *',
        ("John", 8),
    )


def test_update_basic_single() -> None:
    query = update(tu).set(tu.name, "John").where(tu.id == 1)
    assert query.to_sql() == (
        'UPDATE "user" SET "name" = ? WHERE "id" = ?',
        ("John", 1),
    )


def test_update_basic_multi() -> None:
    query = update(tu).values([tu.name, "John"], (tu.age, 8)).where(tu.id == 1)  # type: ignore[arg-type]
    assert query.to_sql() == (
        'UPDATE "user" SET "name" = ?, "age" = ? WHERE "id" = ?',
        ("John", 8, 1),
    )


def test_update_without_where() -> None:
    query = update(tu).values(tu.name, "John")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        query.to_sql()


def test_update_all_records() -> None:
    query = update(tu).values(tu.name, "John").all()  # type: ignore[arg-type]
    assert query.to_sql() == ('UPDATE "user" SET "name" = ?', ("John",))


def test_delete_basic() -> None:
    query = delete(tu).where(tu.id == 1)
    assert query.to_sql() == ('DELETE FROM "user" WHERE "id" = ?', (1,))


def test_delete_all() -> None:
    query = delete(tu).all()
    assert query.to_sql() == ('DELETE FROM "user"', ())


def test_delete_without_where() -> None:
    query = delete(tu)
    with pytest.raises(ValueError):
        query.to_sql()


def test_delete_returing_all() -> None:
    query = delete(tu).all().returning()
    assert query.to_sql() == ('DELETE FROM "user" RETURNING *', ())


def test_delete_returing_columns() -> None:
    query = delete(tu).all().returning(tu.id)
    assert query.to_sql() == ('DELETE FROM "user" RETURNING "id"', ())
