import dataclasses as dc


@dc.dataclass(slots=True, frozen=True)
class Index:
    columns: list[str]
    name: str | None = None
    method: str | None = None
    unique: bool = False
    if_not_exists: bool = False


@dc.dataclass(slots=True, frozen=True)
class UniqueConstraint:
    name: str
    columns: list[str]
