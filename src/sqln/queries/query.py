import typing as t

from .base import Field, Schema, Table
from .ddl import (
    CreateTableBuilder,
    DropTableBuilder,
)
from .dml import DeleteBuilder, InsertBuilder, UpdateBuilder
from .dql import SelectBuilder


class Query:
    @staticmethod
    def schema(*name: str) -> Schema:
        return Schema(*name)

    @staticmethod
    def select(*entities: Table | Field, **kw: t.Any) -> SelectBuilder:
        return SelectBuilder(entities, kw)

    @staticmethod
    def insert(table: Table | str) -> InsertBuilder:
        return InsertBuilder(_to_table(table))

    @staticmethod
    def update(table: Table | str) -> UpdateBuilder:
        return UpdateBuilder(_to_table(table))

    @staticmethod
    def delete(table: Table | str) -> DeleteBuilder:
        return DeleteBuilder(_to_table(table))

    @staticmethod
    def create_table(table: Table | str, *, if_not_exists: bool = False) -> CreateTableBuilder:
        return CreateTableBuilder(_to_table(table), if_not_exists=if_not_exists)

    @staticmethod
    def drop_table(table: Table | str, *, if_exists: bool = False) -> DropTableBuilder:
        return DropTableBuilder(_to_table(table), if_exists=if_exists)


def _to_table(table: Table | str) -> Table:
    return Table(table) if isinstance(table, str) else table
