import pytest

from sqln.queries import Schema, Table


def test_schema_table() -> None:
    u = Schema("v").users
    assert u._schema._name == ("v",)
    assert u._name == "users"


def test_table_name() -> None:
    t = Table("users")
    assert t._name == "users"
    assert t.id._name == "id"
    assert t.name._name == "name"
    assert t.age._name == "age"


def test_table_field_tuple_like() -> None:
    t = Table("users", "id,name,age")
    assert t._name == "users"
    assert t.id._name == "id"
    assert t.name._name == "name"
    assert t.age._name == "age"


def test_table_fields_args() -> None:
    t = Table("users", "id", "name", "age")
    assert t._name == "users"
    assert t.id._name == "id"
    assert t.name._name == "name"
    assert t.age._name == "age"


def test_table_not_exits_field() -> None:
    t = Table("users", "id,name,age")
    with pytest.raises(AttributeError):
        assert t.group is None
