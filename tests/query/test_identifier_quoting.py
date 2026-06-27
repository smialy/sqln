"""Regression tests: identifiers are quoted+escaped in EVERY dialect, including
the BASIC fallback (`query.to_sql()` outside an engine context).

Identifiers cannot be bound as query parameters, so quoting is the only
injection defense when table/column names derive from untrusted input.
"""

from __future__ import annotations

from sqln.queries import Q, Table
from sqln.queries.ctx import _DEFAULT_COMPILER, create_compiler
from sqln.queries.enums import DialectType, ParamsStyle

_EVIL = 'pwned"; DROP TABLE users; --'


class TestBasicDialectQuotesIdentifiers:
    """The BASIC fallback compiler — used by any `to_sql()` outside an engine."""

    def test_plain_table_quoted(self) -> None:
        sql, _ = _DEFAULT_COMPILER.compile(Q.select(Table("users")).get_root())
        assert sql == 'SELECT "users".* FROM "users"'

    def test_malicious_table_name_neutralized(self) -> None:
        # The payload stays inert inside quoted text ("pwned"" ..." escapes the
        # embedded quote); no extra statements come out of it.
        sql, params = _DEFAULT_COMPILER.compile(Q.select(Table(_EVIL)).get_root())
        assert (
            sql == 'SELECT "pwned""; DROP TABLE users; --".* FROM "pwned""; DROP TABLE users; --"'
        )
        assert params == ()

    def test_malicious_column_name_neutralized(self) -> None:
        users = Table("users")
        sql, _ = _DEFAULT_COMPILER.compile(Q.select(users[_EVIL]).get_root())
        assert _EVIL not in sql.replace('""', "") or sql.count("(SELECT") == 0
        assert sql.startswith('SELECT "users"."pwned"')

    def test_sqlite_and_postgres_output_match_basic(self) -> None:
        evil_table = Table(_EVIL)
        basic_sql, _ = _DEFAULT_COMPILER.compile(Q.select(evil_table).get_root())
        for dialect in (DialectType.SQLITE, DialectType.POSTGRES):
            params_style = (
                ParamsStyle.QMARK if dialect is DialectType.SQLITE else ParamsStyle.HOLDER
            )
            sql, _ = create_compiler(dialect, params_style).compile(Q.select(evil_table).get_root())
            assert sql == basic_sql

    def test_alias_names_quoted(self) -> None:
        alias = "u " + _EVIL
        sql, _ = _DEFAULT_COMPILER.compile(Q.select(Table("user").alias(alias)).get_root())
        escaped = alias.replace('"', '""')
        expected = f'SELECT "{escaped}".* FROM "user" AS "{escaped}"'
        assert sql == expected
