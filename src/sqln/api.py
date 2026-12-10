from __future__ import annotations

import contextlib as cl
import typing as t


class ISql(t.Protocol):
    def to_sql(self) -> tuple[str, tuple[t.Any, ...]]: ...


type TValue = str | int | float | bool | bytes | None
type TArgs = tuple[TValue, ...] | list[TValue] | None
type TSql = str | ISql


class IConnection(t.Protocol):
    async def execute(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        **kw: t.Any,
    ) -> None: ...

    async def execute_script(self, sql: str, *, timeout: float | None = None) -> None: ...

    async def execute_many(
        self,
        sql: TSql,
        values: list[TArgs] | None = None,
        *,
        timeout: float | None = None,
    ) -> None: ...

    async def fetch_one(
        self,
        sql: TSql,
        args: TArgs | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, t.Any] | None: ...

    async def fetch_all(
        self,
        sql: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
    ) -> list[dict]: ...

    async def fetch_col[T](
        self,
        sql: TSql,
        args: TArgs | None = None,
        *,
        timeout: float | None = None,
    ) -> T: ...

    def transaction(
        self,
        isolation: t.Any = None,
        readonly: bool = False,
        deferrable: bool = False,
    ) -> cl.AbstractAsyncContextManager[ITransaction]: ...

    def cursor(
        self, sql: TSql, args: TArgs | None = None, **kw: t.Any
    ) -> cl.AbstractAsyncContextManager[ICursor]: ...

    async def close(self) -> None: ...

    async def reset(self) -> None: ...

    async def is_valid(self) -> bool: ...


type IConnectionFactory = t.Callable[[str], t.Awaitable[IConnection]]


class IEngine(t.Protocol):
    def acquire(self) -> cl.AbstractAsyncContextManager[IConnection]: ...

    async def close(self) -> None: ...


class ITransaction(t.Protocol):
    async def start(self) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


class ICursor(t.Protocol):
    pass


class ISession(t.Protocol):
    async def get[T](self, model: type[T], idents: tuple | list | str | int) -> T: ...

    async def add[T](self, instance: T) -> T: ...

    async def all[T](self, model: type[T], query: ISql) -> list[T]: ...

    async def one[T](self, model: type[T], query: ISql) -> T: ...

    async def one_or_none[T](self, model: type[T], query: ISql) -> T | None: ...

    async def delete[T](self, instance: T) -> None: ...

    async def update[T](self, instance: T) -> None: ...


class IClient(t.Protocol):
    def session(self) -> cl.AbstractAsyncContextManager[ISession]: ...

    async def execute(self, query: TSql, args: TArgs = None) -> t.Any: ...

    async def execute_script(self, sql: str, *, timeout: float | None = None) -> None: ...

    async def fetch_all[T](
        self,
        query: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        record_class: type[T] | None = None,
    ) -> list[T | dict]: ...

    async def fetch_one[T](
        self,
        query: TSql,
        args: TArgs = None,
        *,
        timeout: float | None = None,
        record_class: type[T] | None = None,
    ) -> T | dict | None: ...
