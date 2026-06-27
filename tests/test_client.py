from __future__ import annotations

import typing as t


async def test_fetch_all(client: t.Any) -> None:
    result = await client.fetch_all("SELECT * FROM tests")
    assert len(result) == 2
    assert result[0]["id"] == 1
    assert result[0]["name"] == "test1"
    assert result[1]["id"] == 2
    assert result[1]["name"] == "test2"


async def test_fetch_one(client: t.Any, P: t.Callable[[int], str]) -> None:
    result = await client.fetch_one(f"SELECT * FROM tests WHERE id = {P(1)}", [1])
    assert result["id"] == 1
    assert result["name"] == "test1"
