from __future__ import annotations

import typing as t

import pytest

from sqln.queries import Query

drop_query = Query.drop_table("users", if_exists=True)

create_query = (
    Query.create_table("users")
    .column("id", "INTEGER", primary=True)
    .column("email", "TEXT", unique=True, nullable=False)
)


@pytest.fixture()
async def session(client: t.Any) -> t.AsyncGenerator[t.Any, None]:
    await client.execute(drop_query)
    await client.execute(create_query)
    async with client.session() as session:
        yield session

    await client.execute(drop_query)
