from __future__ import annotations

import pytest

from sqln.queries import Query, Schema, Table, func

select = Query.select
user = Schema().user


def test_select_int() -> None:
    query = select(1).to_sql()  # type: ignore[arg-type]
    assert query == ("SELECT 1", ())


def test_select_wildcard() -> None:
    query = select(user).to_sql()
    assert query == ('SELECT "user".* FROM "user"', ())


def test_select_wildcard_direct() -> None:
    query = select("*").from_(user).to_sql()  # type: ignore[arg-type]
    assert query == ('SELECT * FROM "user"', ())


def test_select_one_column() -> None:
    query = select(user.name).to_sql()
    assert query == ('SELECT "user"."name" FROM "user"', ())


def test_select_the_same_tables() -> None:
    query = select(user, user).to_sql()
    assert query == ('SELECT "user".* FROM "user"', ())


def test_select_auto_columns_with_schema() -> None:
    query = select(Schema("auth").account).to_sql()
    assert query == ('SELECT "auth"."account".* FROM "auth"."account"', ())


def test_select_by_table_with_alias() -> None:
    query = select(user.alias("u")).to_sql()
    assert query == ('SELECT "u".* FROM "user" AS "u"', ())


def test_select_table_alias() -> None:
    tu = user.alias("u")
    query = select(tu.name, tu.age).to_sql()
    assert query == ('SELECT "u"."name", "u"."age" FROM "user" AS "u"', ())


def test_select_table_schema() -> None:
    a = Schema("auth").account.alias("a")
    query = select(a.name, a.age).to_sql()
    assert query == ('SELECT "a"."name", "a"."age" FROM "auth"."account" AS "a"', ())


def test_select_limit() -> None:
    query = select(user).limit(10).to_sql()
    assert query == ('SELECT "user".* FROM "user" LIMIT ?', (10,))


def test_select_one() -> None:
    query = select(user)[10].to_sql()
    assert query == (
        'SELECT "user".* FROM "user" LIMIT ? OFFSET ?',
        (1, 10),
    )


def test_select_limit_zero() -> None:
    with pytest.raises(ValueError):
        select(user).limit(0)


def test_select_limit_negative() -> None:
    with pytest.raises(ValueError):
        select(user).limit(-5)


def test_select_limit_string() -> None:
    with pytest.raises(ValueError):
        select(user).limit("10")  # type: ignore[arg-type]


def test_select_offset() -> None:
    query = select(user).offset(10).to_sql()
    assert query == ('SELECT "user".* FROM "user" OFFSET ?', (10,))


def test_select_offset_negative() -> None:
    with pytest.raises(ValueError):
        select(user).offset(-5)


def test_select_offset_string() -> None:
    with pytest.raises(ValueError):
        select(user).offset("10")  # type: ignore[arg-type]


def test_select_limit_offset() -> None:
    query = select(user).limit(10).offset(20).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" LIMIT ? OFFSET ?',
        (10, 20),
    )


def test_select_range_full() -> None:
    query = select(user)[8:10].to_sql()
    assert (query) == (
        'SELECT "user".* FROM "user" LIMIT ? OFFSET ?',
        (2, 8),
    )


def test_select_range_offset() -> None:
    query = select(user)[8:].to_sql()
    assert query == ('SELECT "user".* FROM "user" OFFSET ?', (8,))


def test_select_range_limit() -> None:
    query = select(user)[:10].to_sql()
    assert query == (
        'SELECT "user".* FROM "user" LIMIT ? OFFSET ?',
        (10, 0),
    )


def test_select_range_order() -> None:
    with pytest.raises(ValueError):
        select(user)[10:8]


def test_select_range_negative_start() -> None:
    with pytest.raises(ValueError):
        select(user)[-5:10]


def test_select_range_negative_stop() -> None:
    with pytest.raises(ValueError):
        select(user)[5:-10]


def test_select_range_with_step() -> None:
    with pytest.raises(ValueError):
        select(user)[5:10:2]


def test_select_index_negative() -> None:
    with pytest.raises(ValueError):
        select(user)[-1]


def test_select_index_unsupported_type() -> None:
    with pytest.raises(TypeError):
        select(user)["invalid"]  # type: ignore[index]


def test_select_order_default_asc() -> None:
    query = select(user).order_by(user.age).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" ORDER BY "user"."age" ASC',
        (),
    )


def test_select_order_desc() -> None:
    query = select(user).order_by(user.age, reverse=True).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" ORDER BY "user"."age" DESC',
        (),
    )


def test_select_order_two() -> None:
    query = select(user).order_by(user.age, user.name).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" ORDER BY "user"."age" ASC, "user"."name" ASC',
        (),
    )


def test_select_order_two_desc() -> None:
    query = select(user).order_by(user.age, user.name, reverse=True).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" ORDER BY "user"."age" DESC, "user"."name" DESC',
        (),
    )


def test_select_order_multiple() -> None:
    query = select(user).order_by(user.age).order_by(user.name, reverse=True).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" ORDER BY "user"."age" ASC, "user"."name" DESC',
        (),
    )


def test_select_where() -> None:

    query = select(user).where(user.name == "John").to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" = ?',
        ("John",),
    )


def test_select_where_is_null() -> None:
    query = select(user).where(user.name.is_null()).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" IS NULL',
        (),
    )


def test_select_where_is_not_null() -> None:
    query = select(user).where(user.name.is_not_null()).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" IS NOT NULL',
        (),
    )


def test_select_where_and() -> None:
    query = select(user).where(user.name == "John").where(user.age == 30).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" = ? AND "user"."age" = ?',
        ("John", 30),
    )


def test_select_complex() -> None:
    query = select(user).where(user.name == "John").order_by(user.age).limit(10).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" = ? ORDER BY "user"."age" ASC LIMIT ?',
        ("John", 10),
    )


def test_select_where_not_eq() -> None:
    query = select(user).where(user.name != "John").to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" <> ?',
        ("John",),
    )


def test_select_where_lt() -> None:
    query = select(user).where(user.age < 30).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."age" < ?',
        (30,),
    )


def test_select_where_le() -> None:
    query = select(user).where(user.age <= 30).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."age" <= ?',
        (30,),
    )


def test_select_where_gt() -> None:
    query = select(user).where(user.age > 30).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."age" > ?',
        (30,),
    )


def test_select_where_in() -> None:
    query = select(user).where(user.name.in_(["john", "jane"])).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" IN (?, ?)',
        ("john", "jane"),
    )


def test_select_where_no_in() -> None:
    query = select(user).where(user.name.not_in(["john", "jane"])).to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" NOT IN (?, ?)',
        ("john", "jane"),
    )


def test_select_simple_join() -> None:
    s = Schema()
    c = s.customers
    o = s.orders
    query = select(c, o).from_(c).left_join(o).on(c.id == o.customer_id).to_sql()
    assert query == (
        'SELECT "customers".*, "orders".* FROM "customers" LEFT JOIN "orders" ON "customers"."id" = "orders"."customer_id"',
        (),
    )


def test_select_left_join() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")
    query = select(c, o).from_(c).left_join(o).on(c.id == o.customer_id).to_sql()
    assert query == (
        'SELECT "c".*, "o".* FROM "customers" AS "c" LEFT JOIN "orders" AS "o" ON "c"."id" = "o"."customer_id"',
        (),
    )


def test_select_right_join() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")
    query = select(c, o).from_(c).right_join(o).on(c.id == o.customer_id).to_sql()
    assert query == (
        'SELECT "c".*, "o".* FROM "customers" AS "c" RIGHT JOIN "orders" AS "o" ON "c"."id" = "o"."customer_id"',
        (),
    )


def test_select_inner_join() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")
    query = select(c, o).from_(c).inner_join(o).on(c.id == o.customer_id).to_sql()
    assert query == (
        'SELECT "c".*, "o".* FROM "customers" AS "c" INNER JOIN "orders" AS "o" ON "c"."id" = "o"."customer_id"',
        (),
    )


def test_select_join_using() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")

    query = select(c, o).from_(c).left_join(o).using(c.customer_id).to_sql()
    assert query == (
        'SELECT "c".*, "o".* FROM "customers" AS "c" LEFT JOIN "orders" AS "o" USING("customer_id")',
        (),
    )


def test_select_join_using_string() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")

    query = select(c, o).from_(c).left_join(o).using("customer_id").to_sql()
    assert query == (
        'SELECT "c".*, "o".* FROM "customers" AS "c" LEFT JOIN "orders" AS "o" USING("customer_id")',
        (),
    )


def test_select_join_using_multiple() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")

    query = select(c, o).from_(c).left_join(o).using("customer_id", "region").to_sql()
    assert query == (
        'SELECT "c".*, "o".* FROM "customers" AS "c" LEFT JOIN "orders" AS "o" USING("customer_id", "region")',
        (),
    )


def test_select_join_using_invalid_type() -> None:
    s = Schema()
    c = s.customers.alias("c")
    o = s.orders.alias("o")

    with pytest.raises(TypeError):
        select(c, o).from_(c).left_join(o).using(123).to_sql()  # type: ignore[arg-type]


def test_select_from_multiple_tables() -> None:
    s = Schema()
    c = s.customers
    o = s.orders
    query = select(c.name, o.total).from_(c, o).to_sql()
    assert query == (
        'SELECT "customers"."name", "orders"."total" FROM "customers", "orders"',
        (),
    )


def test_select_placeholder() -> None:
    query = select(user).where(user.name == "$").to_sql()
    assert query == (
        'SELECT "user".* FROM "user" WHERE "user"."name" = ?',
        ("$",),
    )


def test_simple_count() -> None:
    query = select(func.Count(user.name)).from_(user).to_sql()  # type: ignore[arg-type]
    assert query == ('SELECT COUNT("user"."name") FROM "user"', ())


def test_simple_count_one() -> None:
    query = select(func.Count(1)).from_(user).to_sql()  # type: ignore[arg-type]
    assert query == ('SELECT COUNT(1) FROM "user"', ())


def test_count_with_column() -> None:
    query = select(func.Count(user.name.distinct())).from_(user).to_sql()  # type: ignore[arg-type]
    assert query == ('SELECT COUNT(DISTINCT "user"."name") FROM "user"', ())


def test_for_update() -> None:
    query = select(user, for_update=True).to_sql()
    assert query == ('SELECT "user".* FROM "user" FOR UPDATE', ())


def test_simple_query_with_config() -> None:
    users = Table("users", "sid,name,email,age,is_active")
    query = select(users).where(users.name == "John").order_by(users.age).limit(10).to_sql()
    assert query == (
        'SELECT "users"."sid", "users"."name", "users"."email", "users"."age", "users"."is_active" FROM "users" WHERE "users"."name" = ? ORDER BY "users"."age" ASC LIMIT ?',
        ("John", 10),
    )


def test_select_criterion_compiles_as_projection() -> None:
    # Node.__eq__ returns a truthy Eq object (Criterion semantics). Criterion
    # instances are Exprs, so select() keeps them -- must compile to the
    # comparison expression, not a collapsed `SELECT *`.
    query = select(user.name == 1).to_sql()  # type: ignore[arg-type]
    assert query == ('SELECT "user"."name" = ?', (1,))


def test_field_with_node_name_is_not_wildcard() -> None:
    # Before the str-guard, a Field whose name was another Node hit the
    # always-true `== "*"` comparison and emitted a raw unquoted `*`.
    from sqln.queries.base import Field

    t2 = Table("t2")
    field = Field(Table("t"), Field(t2, "x"))
    query = Query.select(field).to_sql()  # type: ignore[arg-type]
    assert query == ('SELECT "t2"."x" FROM "t"', ())
