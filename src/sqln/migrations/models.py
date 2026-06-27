from __future__ import annotations

import typing as t
from dataclasses import dataclass, field

if t.TYPE_CHECKING:
    from sqln.api import IConnection


@dataclass(kw_only=True)
class MigrationDef:
    """
    Represents a discovered and parsed migration before execution.
    """

    group_name: str
    version: str
    name: str
    path: str
    depends_on: list[tuple[str, str]] = field(default_factory=list)
    up_func: t.Callable[[IConnection], t.Awaitable[None]]
    down_func: t.Callable[[IConnection], t.Awaitable[None]]

    @property
    def identity(self) -> tuple[str, str]:
        """Returns the unique (group_name, version) tuple."""
        return (self.group_name, self.version)
