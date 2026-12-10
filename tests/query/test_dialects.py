from __future__ import annotations

from sqln.queries import (
    DialectContext,
    DialectType,
    ParamsStyle,
    Query,
    Schema,
)

select = Query.select
insert = Query.insert

psql_ctx = DialectContext(DialectType.POSTGRES, ParamsStyle.HOLDER)


def test_psql_select() -> None:
    s = Schema("auth")
    user = s.user
    with psql_ctx:
        query = select(user).where(user.age < 18).limit(10)
        sql, params = query.to_sql()
    assert (
        sql
        == """SELECT "auth"."user".* FROM "auth"."user" WHERE "auth"."user"."age" < $1 LIMIT $2"""
    )
    assert params == (18, 10)


def test_psql_insert() -> None:
    user = Schema().user
    with psql_ctx:
        query = insert(user).values(age=18).returning()
        sql, params = query.to_sql()
    assert sql == """INSERT INTO "user" ("age") VALUES ($1) RETURNING *"""
    assert params == (18,)
