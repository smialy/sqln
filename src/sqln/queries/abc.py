import typing as t
from abc import abstractmethod
from collections.abc import Iterator


class ICompiler(t.Protocol):
    def compile(self, node: t.Any) -> tuple[str, tuple]: ...


ParamsProvider = Iterator[str]


class Dialect(t.Protocol):
    pass


class ParamsProviderFactory:
    @abstractmethod
    def create(self) -> ParamsProvider: ...
