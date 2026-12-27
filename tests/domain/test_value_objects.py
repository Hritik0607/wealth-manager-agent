"""Tests for the value objects Weight, AllocationBand and Citation."""

from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.value_objects import AllocationBand, Citation, Weight

# ---------- Weight ----------


def test_priyas_equity_share_is_a_valid_weight() -> None:
    # Example: 20% of Priya's money goes to equity.
    equity = Weight(0.20)

    assert equity.value == 0.20


def test_zero_and_one_are_allowed() -> None:
    # 0 = nothing in this bucket, 1 = all the money in this bucket.
    assert Weight(0).value == 0
    assert Weight(1).value == 1


@pytest.mark.parametrize("bad_value", [1.2, -0.1, 25])
def test_weight_outside_0_to_1_is_rejected(bad_value: float) -> None:
    # 1.2 = 120% of the money, -0.1 = minus 10%, 25 = someone typed a percent by mistake.
    with pytest.raises(ValueError):
        Weight(bad_value)


def test_weight_cannot_be_changed_after_creation() -> None:
    equity = Weight(0.20)

    with pytest.raises(FrozenInstanceError):
        equity.value = 0.90  # type: ignore[misc]  # mypy also forbids this; we do it on purpose


def test_weights_with_the_same_value_are_equal() -> None:
    assert Weight(0.25) == Weight(0.25)


# ---------- Citation ----------


def test_valid_citation_keeps_its_details() -> None:
    citation = Citation(source="mfapi.in", record_id="100001", as_of=date(2026, 12, 24))

    assert citation.source == "mfapi.in"
    assert citation.record_id == "100001"
    assert citation.as_of == date(2026, 12, 24)


@pytest.mark.parametrize(
    ("source", "record_id"),
    [
        ("", "100001"),  # no source
        ("   ", "100001"),  # source is only spaces
        ("mfapi.in", ""),  # no record id
    ],
)
def test_citation_with_empty_details_is_rejected(source: str, record_id: str) -> None:
    with pytest.raises(ValueError):
        Citation(source=source, record_id=record_id, as_of=date(2026, 12, 24))


def test_citation_from_the_future_is_rejected() -> None:
    with pytest.raises(ValueError):
        Citation(source="mfapi.in", record_id="100001", as_of=date(2999, 1, 1))


def test_citation_cannot_be_changed_after_creation() -> None:
    citation = Citation(source="mfapi.in", record_id="100001", as_of=date(2026, 12, 24))

    with pytest.raises(FrozenInstanceError):
        citation.source = "made-up-website.com"  # type: ignore[misc]  # on purpose


# ---------- AllocationBand: target range per asset class ----------

# Priya's band (Conservative): 15% to 30% equity.
PRIYA_BAND = AllocationBand(Weight(0.15), Weight(0.30))


def test_equity_range_is_the_band_itself() -> None:
    assert PRIYA_BAND.target_range(AssetClass.EQUITY) == (Weight(0.15), Weight(0.30))


def test_debt_range_is_the_rest_of_the_money() -> None:
    debt_min, debt_max = PRIYA_BAND.target_range(AssetClass.DEBT)

    assert debt_min.value == pytest.approx(0.70)  # 100% - 30% max equity
    assert debt_max.value == pytest.approx(0.85)  # 100% - 15% min equity


@pytest.mark.parametrize("asset_class", [AssetClass.COMMODITY, AssetClass.ALTERNATIVE])
def test_classes_not_in_the_v01_plan_have_a_zero_range(asset_class: AssetClass) -> None:
    assert PRIYA_BAND.target_range(asset_class) == (Weight(0.0), Weight(0.0))
