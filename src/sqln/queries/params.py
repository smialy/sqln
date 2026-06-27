from __future__ import annotations

import typing as t
from itertools import cycle

from .abc import ParamsProvider, ParamsProviderFactory
from .enums import ParamsStyle


class StaticFactory(ParamsProviderFactory):
    """Create a static param provider."""

    def __init__(self, value: str):
        self.value = value

    def create(self) -> ParamsProvider:
        """Return the same value every time."""
        return cycle([self.value])


class IterPrefixFactory(ParamsProviderFactory):
    """Iterate over a prefix and a number."""

    def __init__(self, prefix: str):
        self.prefix = prefix

    def create(self) -> ParamsProvider:
        return IterGenerator(self.prefix)


class IterGenerator:
    """Generate a string with a prefix and a number."""

    def __init__(self, prefix: str) -> None:
        self._prefix = prefix
        self._index = 0

    def __iter__(self) -> t.Iterator[str]:
        return self

    def __next__(self) -> str:
        self._index += 1
        return f"{self._prefix}{self._index}"


_MAP = {
    ParamsStyle.NUMERIC: IterPrefixFactory(":"),
    ParamsStyle.HOLDER: IterPrefixFactory("$"),
    ParamsStyle.FORMAT: StaticFactory("%s"),
    ParamsStyle.QMARK: StaticFactory("?"),
}


def params_style_factory(param_style: ParamsStyle) -> ParamsProviderFactory:
    """Return a params factory for the given param style."""
    try:
        return _MAP[param_style]
    except KeyError:
        raise ValueError(f"Unknown param style {param_style}")
