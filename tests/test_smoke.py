"""Smoke test: proves the package is installed and importable by pytest."""

import wealth_advisor


def test_package_imports_and_exposes_version() -> None:
    assert isinstance(wealth_advisor.__version__, str)
    assert wealth_advisor.__version__ != ""
