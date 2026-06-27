from __future__ import annotations

from sqln.queries.enums import ParamsStyle
from sqln.queries.params import params_style_factory


def test_numeric() -> None:
    params = params_style_factory(ParamsStyle.NUMERIC).create()
    assert next(params) == ":1"
    assert next(params) == ":2"
    assert next(params) == ":3"


def test_qmark() -> None:
    params = params_style_factory(ParamsStyle.QMARK).create()
    assert next(params) == "?"
    assert next(params) == "?"
    assert next(params) == "?"


def test_holder() -> None:
    params = params_style_factory(ParamsStyle.HOLDER).create()
    assert next(params) == "$1"
    assert next(params) == "$2"
    assert next(params) == "$3"


def test_format() -> None:
    params = params_style_factory(ParamsStyle.FORMAT).create()
    assert next(params) == "%s"
    assert next(params) == "%s"
    assert next(params) == "%s"
