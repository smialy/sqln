---
name: sqln-project
description: Practical SQLN API recipes and repository guide for agents editing or using the Python SQL builder.
---

# SQLN: agent reference

SQLN is a Python 3.12+ async database client, fluent SQL builder, dataclass-model layer, and migration manager. Work from the public imports below rather than guessing an API. Builder calls are mutable: chain methods on a new builder when constructing a new query. Every builder's `to_sql()` returns `(sql: str, parameters: tuple)`; pass the builder itself to a client/connection rather than interpolating parameters. SQLN supports SQLite and PostgreSQL. `README.md` has additional user-facing explanations.

## Start here: raw SQL with the client

You do **not** need the query builder or a dataclass model to use SQLN. Create an async client with `create_client(dialect, dsn)`; pass SQL strings directly to `execute`, `fetch_one`, or `fetch_all`. Use a separate tuple/list for values: SQLite uses `?` placeholders; PostgreSQL uses `$1`, `$2`, etc. The client does not rewrite placeholders in raw SQL. This complete SQLite example creates a table with raw SQL, writes to it, and reads rows:

```python
import asyncio
import pathlib as pl
import tempfile

from sqln import create_client

async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        client = await create_client("sqlite", str(pl.Path(directory) / "raw.db"))
        try:
            await client.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            await client.execute(
                "INSERT INTO notes (id, body) VALUES (?, ?)", (1, "hello")
            )
            row = await client.fetch_one("SELECT body FROM notes WHERE id = ?", (1,))
            assert row is not None and row["body"] == "hello"
            rows = await client.fetch_all("SELECT id, body FROM notes ORDER BY id")
            assert len(rows) == 1 and rows[0]["id"] == 1
        finally:
            await client.close()

asyncio.run(main())
```

For PostgreSQL, use `await create_client("postgres", "postgresql://user:password@host/db")` and SQL such as `"SELECT body FROM notes WHERE id = $1"` with `(1,)`. `execute()` is for statements without returned rows (it returns `None`); use `fetch_one`/`fetch_all` for `SELECT` or `INSERT ... RETURNING`. Fetch results support `row["column"]` (SQLite rows need not be `dict` objects). `client.acquire()` yields a connection for transactions and `execute_many`; always close the client. `execute_script(sql)` handles **parameterless** multi-statement scripts, not untrusted input. Never interpolate data into SQL strings.

## Query builder: tables, SELECT, expressions

```python
from sqln.queries import Query, Raw, Schema, Table, func

users = Schema().users             # table; users.id / users.name are fields
qualified = Schema("auth").users   # Postgres "auth"."users"; SQLite "auth_users"
restricted = Table("users", "id,name,age")  # named fields; rejects unknown attributes
aliased = users.alias("u")         # SQL: FROM "users" AS "u"

query = (
    Query.select(users.id, users.name)
    .where((users.age >= 18) & (users.name != "anonymous"))
    .where(users.name.like("A%"))  # repeated where() adds AND
    .order_by(users.name)
    .order_by(users.id, reverse=True)
    .limit(10)
    .offset(20)
)
sql, params = query.to_sql()  # params == (18, "anonymous", "A%", 10, 20)
assert params == (18, "anonymous", "A%", 10, 20)

# Selecting a Table emits table.* (or its explicit fields); Field selections infer FROM.
assert Query.select(users).to_sql() == ('SELECT "users".* FROM "users"', ())
# Pagination sugar: query[5] = LIMIT 1 OFFSET 5; query[5:10] = LIMIT 5 OFFSET 5.
paged = Query.select(users)[5:10]

orders = Schema().orders
joined = (
    Query.select(users.name, orders.total)
    .from_(users)
    .left_join(orders).on(users.id == orders.user_id)
    .where(orders.total > 100)
)
assert 'LEFT JOIN "orders" ON' in joined.to_sql()[0]

# Other join variants: .inner_join(orders).on(...), .right_join(orders).on(...),
# or .left_join(orders).using("user_id") (USING takes strings or Field objects).
count = Query.select(func.Count(users.id.distinct())).from_(users)
assert count.to_sql() == ('SELECT COUNT(DISTINCT "users"."id") FROM "users"', ())

filters = Query.select(users).where(
    (users.id.in_([1, 2]) | users.name.is_null()) & users.name.not_in(["bot"])
)
assert filters.to_sql()[1] == (1, 2, "bot")
using = Query.select(users.name).from_(users).inner_join(orders).using("user_id")
assert 'INNER JOIN "orders" USING("user_id")' in using.to_sql()[0]

# For unsupported predicates, supply trusted SQL *and* its bound values;
# Raw placeholders are literal, so match the dialect yourself.
custom = Query.select(users).where(Raw('"users"."age" > ?', 18))
assert custom.to_sql()[1] == (18,)
```

Predicates: `==`, `!=`, `<`, `<=`, `>`, `>=`; combine with `&` (AND) and `|` (OR), using parentheses around comparisons. Other methods: `field.in_([1, 2])`, `field.not_in([...])`, `field.is_null()`, `field.is_not_null()`, `field.like("A%")`, `field.ilike("A%")` (PostgreSQL), `field.distinct()`. Use `.from_(table)` when selecting only functions or computed expressions. `Query.select(users, for_update=True)` emits `FOR UPDATE` (use on PostgreSQL, not SQLite). No `group_by()`, `having()`, set operations, or general subquery builder; use parameterized raw SQL for unsupported forms. Do not rely on `.limit()` for UPDATE/DELETE portability across backends.

## INSERT, UPDATE, DELETE

```python
from sqln.queries import Query, Schema

users = Schema().users
insert = Query.insert(users).values(name="Ada", age=30).returning(users.id)
assert insert.to_sql() == (
    'INSERT INTO "users" ("name", "age") VALUES (?, ?) RETURNING "id"',
    ("Ada", 30),
)
# .values({"name": "Ada", "age": 30}) also works; .returning() means RETURNING *.
update = Query.update(users).set(users.name, "Grace").where(users.id == 1)
assert update.to_sql() == ('UPDATE "users" SET "name" = ? WHERE "id" = ?', ("Grace", 1))
# Multiple assignments: Query.update(users).values((users.name, "Grace"), (users.age, 31))
delete = Query.delete(users).where(users.id == 1)
assert delete.to_sql() == ('DELETE FROM "users" WHERE "id" = ?', (1,))
# Both UPDATE and DELETE require WHERE; .all() explicitly permits all rows.
# DELETE supports .returning(users.id) or .returning() for every column.
```

`on_conflict()` is not implemented. `.limit(n)` exists for UPDATE and DELETE but SQL dialect support varies. `limit(n)` requires a positive integer; SELECT `.offset(n)` requires a nonnegative integer. `Query.update(...).to_sql()` and `Query.delete(...).to_sql()` raise `ValueError` without `.where(...)` or `.all()`.

## Create a table without dataclasses (query-builder DDL)

Define columns explicitly with `Query.create_table` and run the resulting builder through the client. No `Model`, `@dataclass`, or `generate_tables()` is needed. This is a separate, runnable example with a new SQLite database:

```python
import asyncio
import pathlib as pl
import tempfile

from sqln import create_client
from sqln.queries import Integer, Query, Schema, String, Text, create_index

async def main() -> None:
    users = Schema().users
    with tempfile.TemporaryDirectory() as directory:
        client = await create_client("sqlite", str(pl.Path(directory) / "schema.db"))
        try:
            await client.execute(
                Query.create_table(users)
                .column("id", Integer(), primary=True)
                .column("name", String(80), nullable=False)
                .column("email", Text(), unique=True)
            )
            # Indexes are separate statements, not options on CREATE TABLE.
            await client.execute(create_index(users, users.name, name="users_name_idx"))
            await client.execute(Query.insert(users).values(id=1, name="Ada", email="a@x.test"))
            row = await client.fetch_one(Query.select(users).where(users.id == 1))
            assert row is not None and row["name"] == "Ada"
        finally:
            await client.close()

asyncio.run(main())
```

Use `Query.create_table(users, if_not_exists=True)` to tolerate an existing table, and `Query.drop_table(users, if_exists=True)` to remove one. A `primary=True` column is a single-column primary key; `.primary_key("col1", "col2")` creates a composite key instead. `.unique("col1", "col2")` adds a table-level constraint; `.column(..., unique=True, nullable=False, default=value)` configures an individual column. For plain SQL DDL, use `await client.execute("CREATE TABLE ...")` as in the opening example; `execute_script()` is for multi-statement, parameterless scripts. More DDL types and dialect details follow.

## DDL options, types, dialects

```python
from sqln.queries import (
    Boolean, DialectContext, DialectType, Integer, ParamsStyle,
    Query, Schema, String, Text, create_index,
)

users = Schema().users
create = (
    Query.create_table(users, if_not_exists=True)
    .column("id", Integer(), primary=True)
    .column("name", String(80), nullable=False)
    .column("email", Text(), unique=True)
    .column("active", Boolean(), default=True)
)
# A composite key instead: .column("id", Integer()).column("tenant", Integer())
#                       .primary_key("id", "tenant")
# Additional constraints: .unique("email", "tenant", name="users_email_tenant_uniq")
composite = (
    Query.create_table("membership")
    .column("user_id", Integer())
    .column("team_id", Integer())
    .primary_key("user_id", "team_id")
)
assert 'PRIMARY KEY ("user_id", "team_id")' in composite.to_sql()[0]
index = create_index(users, users.email, name="users_email_idx", unique=True)
drop = Query.drop_table(users, if_exists=True)
assert create.to_sql()[0].startswith('CREATE TABLE IF NOT EXISTS "users"')
assert index.to_sql() == ('CREATE UNIQUE INDEX "users_email_idx" ON "users" ("email");', ())

select = Query.select(users).where(users.id == 7)
assert select.to_sql()[1] == (7,)  # default: ? placeholders
with DialectContext(DialectType.POSTGRES, ParamsStyle.HOLDER):
    assert select.to_sql() == (
        'SELECT "users".* FROM "users" WHERE "users"."id" = $1', (7,)
    )
```

Type objects for `.column(name, type)` include `Integer()`, `BigInteger()`, `SmallInteger()`, `String(size)`, `Text()`, `Decimal(precision, scale)`, `Boolean()`, `Date()`, `Time()`, `DateTime(zone=True)`, `Uuid()`, and `Bytes()`. String type names such as `"integer"` and `"text"` also work. Indexes are **separate statements**; `create_index(table, *fields, name=..., unique=..., method=...)` accepts a method for PostgreSQL (SQLite ignores it). Its `if_not_exists` option currently produces nonstandard SQL; inspect/fix the compiler before relying on it. Dialect changes also affect types (`Boolean` becomes SQLite `INTEGER`; `Uuid` becomes SQLite `TEXT`; PostgreSQL `Integer` compiles as `BIGINT`) and qualified table names. Client execution selects the correct dialect automatically; use `DialectContext` when rendering SQL outside a client. `DialectType` offers `BASIC`, `SQLITE`, `POSTGRES`; `ParamsStyle` offers `QMARK` (`?`), `HOLDER` (`$1`), `NUMERIC` (`:1`), and `FORMAT` (`%s`). Match the style to the actual driver: raw SQL must use `?` for SQLite or `$1`, `$2`, ... for PostgreSQL. Do not use DDL default values for untrusted input: unlike DML parameters, DDL defaults are emitted in SQL text.

## Execute and transact (complete SQLite example)

```python
import asyncio
import pathlib as pl
import tempfile

from sqln import create_client
from sqln.queries import Integer, Query, Schema, Text

async def main() -> None:
    users = Schema().users
    with tempfile.TemporaryDirectory() as directory:
        client = await create_client("sqlite", str(pl.Path(directory) / "demo.db"))
        try:
            await client.execute(
                Query.create_table(users)
                .column("id", Integer(), primary=True)
                .column("name", Text(), nullable=False)
            )
            await client.execute(Query.insert(users).values(id=1, name="Ada"))
            async with client.acquire() as conn:
                async with conn.transaction():
                    await conn.execute(Query.update(users).set(users.name, "Grace").where(users.id == 1))
                    row = await conn.fetch_one(Query.select(users).where(users.id == 1))
                    assert row is not None and row["name"] == "Grace"
            rows = await client.fetch_all(Query.select(users))
            assert len(rows) == 1
            raw = await client.fetch_one('SELECT name FROM "users" WHERE id = ?', (1,))
            assert raw is not None and raw["name"] == "Grace"
            async with client.acquire() as conn:
                await conn.execute_many(
                    'INSERT INTO "users" (id, name) VALUES (?, ?)',
                    [(2, "Lin"), (3, "Sam")],
                )
                assert await conn.fetch_col('SELECT COUNT(*) FROM "users"') == 3
            # DDL scripts may contain several statements; not parameterized.
            await client.execute_script("CREATE TABLE notes (id INTEGER); INSERT INTO notes VALUES (1);")
        finally:
            await client.close()

asyncio.run(main())
```

Use `await create_client("postgres", "postgresql://user:password@host/db")` for PostgreSQL; `"psql"` is also accepted. `client.execute()` returns no rows; use `fetch_one()`/`fetch_all()` (optional `record_class=SomeClass`) for results. `client.acquire()` yields a connection with `execute`, `execute_many`, `fetch_one`, `fetch_all`, `fetch_col`, and `transaction`; keep multi-step transactions on that **same connection**, not successive client calls. `client.execute_script(sql)` runs a parameterless multi-statement script; never use it with untrusted input, and note SQLite `executescript()` commits pending transactions. For raw SQL, pass a separate parameter tuple/list; don't interpolate values. Close clients/engines in `finally`.

## Dataclass models and sessions

```python
import dataclasses as dt
import typing as t

from sqln.models import Index, generate_tables
from sqln.queries import Query, Schema

@dt.dataclass(kw_only=True)
class User:
    id: t.Annotated[int | None, {"primary": True}] = None
    name: str

    class SqlMeta:
        table = "users"
        indexes = [Index(("name",), unique=True)]

async def use_models(client) -> None:
    for ddl in generate_tables(User):  # CREATE TABLE, then separate index queries if configured
        await client.execute(ddl)
    async with client.session() as session:
        saved = await session.add(User(name="Ada"))  # returns a saved instance
        found = await session.get(User, saved.id)
        found.name = "Grace"
        await session.update(found)
        results = await session.all(User, Query.select(Schema().users))
        assert results[0].name == "Grace"
        await session.delete(found)
        missing = await session.one_or_none(User, Query.select(Schema().users))
        assert missing is None
```

`SqlMeta` can set `table`, `schema`, `primary_key` (including tuples for composite keys), and `indexes`. Field metadata can use `t.Annotated[str, {"size": 80}]` or `{"primary": True}`; fields can also be explicitly typed with `sqln.models.TextField` etc. `session.one(Model, query)` raises if missing; `session.one_or_none(...)` returns `None`. `session.get(Model, key)` raises if missing. The example uses an `Annotated` primary key so no separate `SqlMeta.primary_key` is needed. Models are standard dataclasses; `generate_tables` returns one statement per table/index. Use a fresh database for the example.

## Migrations

Migration files live in group directories and are named `0001_name.sql` or `0002_name.py` (zero-padded versions). Example `migrations/core/0001_users.sql` (one statement per UP/DOWN block):

```sql
-- ==== UP ====
CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);
-- ==== DOWN ====
DROP TABLE users;
```

For dependencies add `-- depends_on: core@0001` to an SQL file, or `depends_on = [("core", "0001")]` to a Python migration. Python migration files define `async def up(conn)` and `async def down(conn)`; call `await conn.execute(...)` per statement. A new file under `migrations/app/` can depend on the `core` group. Run via an engine (not `client.session()`):

```python
from sqln.backends import create_engine
from sqln.migrations import MigrationManager

async def migrate(dsn: str) -> None:
    engine = await create_engine("sqlite", dsn)
    try:
        manager = MigrationManager(engine, engine_name="sqlite")
        manager.add_migration_path("core", "migrations/core")
        await manager.upgrade()                    # pending migrations, dependency order
        # await manager.upgrade(group="core")      # only core (deps must already be applied)
        # await manager.downgrade("core", to_version="0001")  # keep 0001 applied
        # await manager.downgrade("core")            # revert whole group
    finally:
        await engine.close()
```
