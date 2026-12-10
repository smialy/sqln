"""Public API exports remain importable from the installed package root."""

import sqln
from sqln import ISql


def test_package_root_exports() -> None:
    assert sqln.ISql is ISql
    for name in sqln.__all__:
        assert hasattr(sqln, name)
