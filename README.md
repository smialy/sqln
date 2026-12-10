# SQLN - Python SQL Query Builder

SQLN is a Python library for building SQL queries programmatically with a fluent API. It supports multiple SQL dialects and parameterized query construction.

## Features

- Fluent API for building SELECT, INSERT, UPDATE, DELETE queries
- Support for multiple SQL dialects (PostgreSQL, SQLite, basic SQL)
- Fluent query construction
- Automatic parameter binding
- Basic DDL support (CREATE TABLE, DROP TABLE, CREATE INDEX)
- Dataclass-based ORM models

## Installation

```bash
pip install sqln
```

## Quick Start

```python
from sqln.queries import Query, Schema

# Create a schema and table
schema = Schema("public")
users = schema.users

# Build a simple SELECT query
query = Query.select(users).where(users.age > 18).limit(10)
sql, params = query.to_sql()
print(sql)  # SELECT "public"."users".* FROM "public"."users" WHERE "public"."users"."age" > ? LIMIT ?
print(params)  # (18, 10)
```

## Running SQL scripts

Use `execute_script(sql)` on a client or an acquired connection when a script
contains multiple statements (for example, a schema migration). Unlike
`execute()`, scripts do not accept bound parameters:

```python
from sqln import create_client

client = await create_client("sqlite", "app.db")
try:
    await client.execute_script("CREATE TABLE a (id INT); CREATE TABLE b (id INT);")
finally:
    await client.close()
```

SQLite uses `aiosqlite.executescript()` (which commits any pending transaction
before running); PostgreSQL uses asyncpg's parameterless simple-query `execute()`.
Do not use scripts for untrusted or parameterized input.

## Query Building

### SELECT Queries

```python
from sqln.queries import Query, Schema

schema = Schema("auth")
users = schema.users

# Simple select
query = Query.select(users)
sql, params = query.to_sql()

# Select specific columns
query = Query.select(users.name, users.email)

# Add WHERE clause
query = Query.select(users).where(users.age >= 18)

# Add ORDER BY
query = Query.select(users).order_by(users.name)

# Add LIMIT and OFFSET
query = Query.select(users).limit(10).offset(20)

# Using slice notation for pagination
query = Query.select(users)[10:20]  # LIMIT 10 OFFSET 10

# Joins
orders = schema.orders
query = (Query.select(users, orders)
         .from_(users)
         .left_join(orders).on(users.id == orders.user_id))
```

### INSERT Queries

```python
from sqln.queries import Query, Schema

users = Schema().users

# Basic insert
query = Query.insert(users).values(name="John", age=30)
sql, params = query.to_sql()
# INSERT INTO "users" ("name", "age") VALUES (?, ?)

# Insert with RETURNING clause
query = Query.insert(users).values(name="John", age=30).returning(users.id)
```

### UPDATE Queries

```python
from sqln.queries import Query, Schema

users = Schema().users

# Update with WHERE clause
query = Query.update(users).set(users.name, "Jane").where(users.id == 1)
sql, params = query.to_sql()
# UPDATE users SET name = ? WHERE id = ?

# Update multiple columns
query = Query.update(users).values(
    (users.name, "Jane"),
    (users.age, 25)
).where(users.id == 1)
```

### DELETE Queries

```python
from sqln.queries import Query, Schema

users = Schema().users

# Delete with WHERE clause
query = Query.delete(users).where(users.id == 1)
sql, params = query.to_sql()
# DELETE FROM users WHERE id = ?

# Delete all records (requires .all() confirmation)
query = Query.delete(users).all()
```

## DDL Operations

### CREATE TABLE

```python
from sqln.queries import Query, Integer, Text, Boolean

users = Query.schema().users

query = (Query.create_table(users)
         .column("id", Integer(), primary=True)
         .column("name", Text(), nullable=False)
         .column("email", Text(), unique=True)
         .column("is_active", Boolean(), default=True))

sql, params = query.to_sql()
```

### DROP TABLE

```python
from sqln.queries import Query, Schema

users = Schema().users

query = Query.drop_table(users, if_exists=True)
sql, params = query.to_sql()
# DROP TABLE IF EXISTS users
```

## Working with Models

SQLN provides a simple ORM-like layer for working with database records using Python dataclasses.

### Defining Models

Models are defined using Python dataclasses with special annotations:

```python
import dataclasses as dt
import typing as t
from datetime import datetime

from sqln.models import BooleanField, Index, TextField

@dt.dataclass(kw_only=True)
class User:
    id: t.Annotated[int | None, {"primary": True}] = None
    name: TextField
    email: TextField
    active: BooleanField = True
    created_at: datetime | None = None

    class SqlMeta:
        table = "users"
        indexes = [Index(("name",), unique=True)]
```

### Model Fields

SQLN provides typed field annotations:

- `AutoIdField`: Integer field alias (mark primary keys explicitly with `{"primary": True}`)
- `IntField`, `SmallIntField`, `BigIntField`: Integer fields
- `FloatField`: Floating point numbers
- `BooleanField`: Boolean values
- `TextField`: Text strings
- `DateTimeField`, `DateField`, `TimeField`: Date/time fields

`SqlMeta.table` sets the database table name. For session CRUD, leave `SqlMeta.schema` unset: session methods currently use unqualified table names.

### Generating Tables

Convert your models to SQL table definitions:

```python
from sqln.models import generate_tables

# Generate CREATE TABLE queries
queries = generate_tables(User)
for query in queries:
    sql, params = query.to_sql()
    print(sql)
```

### Using Sessions

Work with model instances through a client session, using the `User` dataclass above and a fresh SQLite database:

```python
import asyncio
import pathlib as pl
import tempfile

from sqln import create_client
from sqln.models import generate_tables
from sqln.queries import Query, Schema

async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        client = await create_client("sqlite", str(pl.Path(directory) / "users.db"))
        try:
            for ddl in generate_tables(User):
                await client.execute(ddl)
            async with client.session() as session:
                saved = await session.add(User(name="John Doe", email="john@example.com"))
                user = await session.get(User, saved.id)
                user.email = "newemail@example.com"
                await session.update(user)
                table = Schema().users
                users = await session.all(User, Query.select(table).where(table.active == True))
                assert users[0].email == "newemail@example.com"
                await session.delete(user)
        finally:
            await client.close()

asyncio.run(main())
```

## Working with Different SQL Dialects

SQLN supports different SQL dialects through the `DialectContext`:

```python
from sqln.queries import Query, Schema, DialectContext, DialectType, ParamsStyle

users = Schema().users

# PostgreSQL dialect with $1, $2... placeholders
postgres_context = DialectContext(DialectType.POSTGRES, ParamsStyle.HOLDER)

with postgres_context:
    query = Query.select(users).where(users.age > 18)
    sql, params = query.to_sql()
    # SELECT "users".* FROM "users" WHERE "users"."age" > $1
```

## Schema Definition

```python
from sqln import Schema, Table

# Define a schema
auth = Schema("auth")

# Access tables
users = auth.users
orders = auth.orders

# Define tables with specific fields
users = Table("users", "id,name,email,age", schema=auth)
```

## Parameter Binding

SQLN automatically handles parameter binding to prevent SQL injection:

```python
query = Query.select(users).where(users.name == "John'; DROP TABLE users; --")
sql, params = query.to_sql()
# SQL: SELECT "users".* FROM "users" WHERE "users"."name" = ?
# Params: ("John'; DROP TABLE users; --",)
```

## Supported SQL Types

SQLN provides mappings for common SQL types:

- `Integer`, `BigInteger`, `SmallInteger`
- `Text`, `String`
- `Boolean`
- `Date`, `Time`, `DateTime`
- `Decimal`
- `Uuid`
- `Bytes`

## Error Handling

SQLN validates queries at build time:

```python
# This will raise a ValueError because UPDATE requires a WHERE clause
# unless .all() is explicitly called
try:
    query = Query.update(users).set(users.name, "John")
    query.to_sql()
except ValueError as e:
    print(e)  # Missing WHERE clause for update statement
```

## Advanced Usage

### Complex WHERE Conditions

```python
query = (Query.select(users)
         .where((users.age >= 18) & (users.age <= 65))
         .where(users.name == "John"))
```

### Subqueries

```python
# Using raw SQL for complex cases
from sqln import Raw

subquery = Raw("(SELECT MAX(age) FROM users)")
query = Query.select(users).where(users.age == subquery)
```

### Functions

```python
from sqln import func

query = Query.select(func.Count(users.id)).from_(users)
# SELECT COUNT("users"."id") FROM "users"

query = Query.select(func.Now())
# SELECT NOW()
```

## Migrations

SQLN ships a migration manager with dependency resolution (DAG), locking
and rollback support. Migrations are organized in *groups* — each group is
a directory of migration files.

### Migration files

Files follow the pattern `VVVV_name.sql` or `.py`, where `VVVV` is a
zero-padded version (`0001`, `0002`, ...). Versions must be zero-padded
so they sort correctly.

SQL migrations use `UP`/`DOWN` blocks; dependencies are declared in a
comment:

```sql
-- 0002_add_row.sql
-- depends_on: core@0001

-- ==== UP ====
INSERT INTO users (name) VALUES ('alice');

-- ==== DOWN ====
DELETE FROM users WHERE name = 'alice';
```

If no `DOWN` block is present, the whole file is treated as the `UP` part.

Python migrations define async `up(conn)` and `down(conn)` and optionally
a `depends_on` list:

```python
# 0001_initial.py
from sqln.api import IConnection

depends_on = [("other_group", "0001")]  # optional

async def up(conn: IConnection):
    await conn.execute("CREATE TABLE users (id INT)")

async def down(conn: IConnection):
    await conn.execute("DROP TABLE users")
```

Applied migrations are tracked in a `sqln_migrations` table
(`(group_name, version)` primary key).

### Running migrations

```python
from sqln.migrations import MigrationManager

manager = MigrationManager(engine, engine_name="sqlite")
manager.add_migration_path("core", "migrations/core")
manager.add_migration_path("app", "migrations/app")

await manager.upgrade()                # all groups, all pending migrations
await manager.upgrade(group="core")   # single group
await manager.downgrade("core")       # revert whole group
await manager.downgrade("core", to_version="0002")  # revert to (exclusive)
```

Details worth knowing:

- Migrations run in topological order of their `depends_on` graph.
- `upgrade(group=...)` validates that all dependencies (including
  cross-group ones) are applied before executing anything; a pending
  dependency raises `DependencyError`.
- `downgrade` reverts in reverse dependency order and refuses to revert a
  migration that an applied migration in another group still depends on.
- The run is guarded by a migration lock (session advisory lock on
  Postgres, `BEGIN EXCLUSIVE` on SQLite). On SQLite a failed run is rolled
  back completely; on Postgres each migration commits independently.

## Testing

Use `uv` from the repository root. Tests use SQLite by default; PostgreSQL needs a running server and a disposable test database because tests create and drop tables.

```bash
uv run pytest                         # SQLite
PSQL_TEST_URL=postgresql://user:password@localhost/test_db uv run pytest --db=all
uv run ruff check src/sqln tests
uv run ruff format --check src/sqln tests
uv run mypy src/sqln tests
```

`SQLITE_TEST_URL` can override the default temporary SQLite database path. See
`SKILL.md` for runnable SQLN examples and a contributor/LLM navigation and verification guide.

## Contributing

Contributions are welcome! Please submit pull requests with appropriate tests.

## License

MIT License
