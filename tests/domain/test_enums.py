"""Tests for the domain enums: allowed values, string behaviour and rejection of bad input."""

import json

import pytest

from wealth_advisor.domain.enums import Action, AssetClass, RiskCategory, RiskPreference


def test_priyas_category_can_be_read_from_text() -> None:
    # The risk engine, the database and the LLM all pass categories around as text.
    category = RiskCategory("conservative")

    assert category is RiskCategory.CONSERVATIVE


def test_members_behave_like_plain_strings() -> None:
    assert isinstance(RiskCategory.CONSERVATIVE, str)
    assert f"Priya is {RiskCategory.CONSERVATIVE}" == "Priya is conservative"
    # Turns into JSON (for the database and the LLM) with no conversion code.
    assert json.dumps({"category": RiskCategory.CONSERVATIVE}) == '{"category": "conservative"}'


def test_unknown_value_is_rejected() -> None:
    with pytest.raises(ValueError):
        RiskCategory("very safe")


def test_wrong_capitalisation_is_rejected() -> None:
    # A typo like "Conservative" must fail loudly, not create a fourth category.
    with pytest.raises(ValueError):
        RiskCategory("Conservative")


def test_exact_members() -> None:
    assert [c.value for c in RiskCategory] == ["conservative", "moderate", "aggressive"]
    assert [p.value for p in RiskPreference] == ["low", "medium", "high"]
    assert [a.value for a in AssetClass] == ["equity", "debt", "commodity", "alternative"]
    assert [a.value for a in Action] == ["buy", "increase", "hold", "decrease", "exit"]
