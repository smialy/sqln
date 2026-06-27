"""Placeholder contract tests.

- Builder-generated SQL always uses the dialect-correct parameter style
  (``?`` QMARK for sqlite, ``$N`` HOLDER for postgres).
- Raw SQL is passed through untouched: whoever sends raw SQL is
  responsible for the placeholder style of the target backend.
"""

from __future__ import annotations

from sqln.backends.psql import _prepare_query as prepare_psql
from sqln.backends.sqlite import _prepare_query as prepare_sqlite
from sqln.queries import Q, Table
from sqln.queries.ctx import create_compiler
from sqln.queries.enums import DialectType, ParamsStyle

_USERS = Table("users")
_QUERY = Q.select(_USERS).where(_USERS.age > 18).limit(10)


class TestDialectPlaceholders:
    """Builder SQL depends on the dialect: different backends, different styles."""

    def test_sqlite_builder_uses_qmark(self) -> None:
        sql, params = create_compiler(DialectType.SQLITE, ParamsStyle.QMARK).compile(
            _QUERY.get_root()
        )
        assert "?" in sql
        assert "$" not in sql
        assert params == (18, 10)

    def test_postgres_builder_uses_holder(self) -> None:
        sql, params = create_compiler(DialectType.POSTGRES, ParamsStyle.HOLDER).compile(
            _QUERY.get_root()
        )
        assert "$1" in sql and "$2" in sql
        assert "?" not in sql
        assert params == (18, 10)


class TestRawSqlPassThrough:
    """Raw SQL goes to the driver as-is, on every backend."""

    def test_sqlite_raw_qmark_untouched(self) -> None:
        sql, args = prepare_sqlite("SELECT * FROM t WHERE a = ?", ["x"])
        assert (sql, args) == ("SELECT * FROM t WHERE a = ?", ["x"])

    def test_sqlite_raw_holder_untouched(self) -> None:
        # no silent rewrite: raw SQL is the caller's responsibility
        sql, args = prepare_sqlite("SELECT * FROM t WHERE a = $1", ["x"])
        assert (sql, args) == ("SELECT * FROM t WHERE a = $1", ["x"])

    def test_sqlite_dollar_in_string_literal_untouched(self) -> None:
        sql, args = prepare_sqlite("SELECT * FROM t WHERE note = 'cost $5' AND id = ?", [7])
        assert (sql, args) == ("SELECT * FROM t WHERE note = 'cost $5' AND id = ?", [7])

    def test_sqlite_no_placeholders_no_args(self) -> None:
        assert prepare_sqlite("SELECT 1", []) == ("SELECT 1", [])

    def test_sqlite_builder_sql_untouched(self) -> None:
        builder_sql, builder_args = _QUERY.to_sql()
        sql, args = prepare_sqlite(builder_sql, builder_args)
        assert (sql, args) == (builder_sql, list(builder_args))

    def test_psql_raw_holder_untouched(self) -> None:
        sql, args = prepare_psql("SELECT * FROM t WHERE a = $1", ["x"])
        assert (sql, args) == ("SELECT * FROM t WHERE a = $1", ["x"])
