from __future__ import annotations

import typing as t

import dataclasses as dc

import pytest

from sqln.queries import Query, Table


@dc.dataclass(kw_only=True)
class User:
    id: int | None = None
    email: str

    class SqlMeta:
        table = "users"
        primary_key = "id"


async def test_session_simple(session: t.Any) -> None:

    origin = await session.add(User(email="test@example.com"))
    assert origin is not None
    user = await session.get(User, 1)
    assert user is not None
    assert user.id == origin.id
    assert user.email == origin.email

    user.email = "example@local.com"
    await session.update(user)

    user2 = await session.get(User, 1)
    assert user2.id == origin.id
    assert user2.email == "example@local.com"

    await session.delete(user2)

    with pytest.raises(ValueError):
        await session.get(User, 1)


async def test_delete_raises_when_pk_missing(session: t.Any) -> None:
    """delete() must raise ValueError when the primary key value is None/absent."""
    user = User(id=None, email="ghost@example.com")
    with pytest.raises(ValueError, match="Missing primary key"):
        await session.delete(user)


async def test_update_raises_when_pk_missing(session: t.Any) -> None:
    """update() must raise ValueError when the primary key value is None/absent."""
    user = User(id=None, email="ghost@example.com")
    with pytest.raises(ValueError, match="Missing primary key"):
        await session.update(user)


async def test_one_with_existing_record(session: t.Any) -> None:
    """one() must return a single record when it exists."""
    await session.add(User(email="test@example.com"))
    query = Query.select(Table("users")).where(Table("users").email == "test@example.com")
    user = await session.one(User, query)
    assert user is not None
    assert user.email == "test@example.com"


async def test_one_with_non_existing_record(session: t.Any) -> None:
    """one() must raise ValueError when no record is found."""
    query = Query.select(Table("users")).where(Table("users").email == "nonexistent@example.com")
    with pytest.raises(ValueError, match="No record found for query"):
        await session.one(User, query)


async def test_one_or_none_with_existing_record(session: t.Any) -> None:
    """one_or_none() must return a single record when it exists."""
    await session.add(User(email="test@example.com"))
    query = Query.select(Table("users")).where(Table("users").email == "test@example.com")
    user = await session.one_or_none(User, query)
    assert user is not None
    assert user.email == "test@example.com"


async def test_one_or_none_with_non_existing_record(session: t.Any) -> None:
    """one_or_none() must return None when no record is found."""
    query = Query.select(Table("users")).where(Table("users").email == "nonexistent@example.com")
    user = await session.one_or_none(User, query)
    assert user is None


async def test_all_with_multiple_records(session: t.Any) -> None:
    """all() must return all records matching the query."""
    await session.add(User(email="user1@example.com"))
    await session.add(User(email="user2@example.com"))
    await session.add(User(email="user3@example.com"))

    query = Query.select(Table("users"))
    users = await session.all(User, query)
    assert len(users) == 3
    assert users[0].email == "user1@example.com"
    assert users[1].email == "user2@example.com"
    assert users[2].email == "user3@example.com"


async def test_all_with_no_records(session: t.Any) -> None:
    """all() must return empty list when no records match."""
    query = Query.select(Table("users")).where(Table("users").email == "nonexistent@example.com")
    users = await session.all(User, query)
    assert users == []


@dc.dataclass(kw_only=True)
class ModelWithoutPrimaryKey:
    email: str

    class SqlMeta:
        table = "no_pk"


async def test_model_without_primary_key(session: t.Any) -> None:
    """Model inspection must raise ValueError when no primary key is specified."""
    from sqln.models.inspect import inspect_model

    with pytest.raises(ValueError, match="No primary key specified"):
        inspect_model(ModelWithoutPrimaryKey)


def test_build_pk_condition_empty_pairs() -> None:
    """_build_pk_condition must raise ValueError when no primary key fields are specified."""
    from sqln.models.session import _build_pk_condition

    with pytest.raises(ValueError, match="No primary key fields specified"):
        _build_pk_condition([])
