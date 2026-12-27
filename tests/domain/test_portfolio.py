"""Tests for Instrument, Holding and Portfolio, including drift."""

import pytest
from pydantic import ValidationError

from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.portfolio import Holding, Instrument, Portfolio
from wealth_advisor.domain.value_objects import AllocationBand, Weight

# Priya's band (Conservative): 15% to 30% equity, so 70% to 85% debt.
PRIYA_BAND = AllocationBand(Weight(0.15), Weight(0.30))

# ---------- Instrument and Holding ----------


def test_instrument_needs_a_name(index_fund: Instrument) -> None:
    with pytest.raises(ValidationError):
        Instrument(instrument_id="100003", name="", asset_class=index_fund.asset_class)


@pytest.mark.parametrize("bad_value", [0, -500])
def test_holding_must_be_worth_more_than_zero(index_fund: Instrument, bad_value: float) -> None:
    with pytest.raises(ValidationError):
        Holding(instrument=index_fund, value_inr=bad_value)


def test_holding_cannot_be_edited(index_fund: Instrument) -> None:
    holding = Holding(instrument=index_fund, value_inr=10_000)

    with pytest.raises(ValidationError):
        holding.value_inr = 99_999  # type: ignore[misc]  # on purpose: must fail


# ---------- Portfolio: reading ----------


def test_total_value_of_priyas_example(priya_example_portfolio: Portfolio) -> None:
    assert priya_example_portfolio.total_value() == 50_000


def test_weights_of_priyas_example(priya_example_portfolio: Portfolio) -> None:
    # ₹10,000 out of ₹50,000 = 20%, ₹40,000 out of ₹50,000 = 80%.
    assert priya_example_portfolio.weights() == {"100001": Weight(0.2), "100002": Weight(0.8)}


def test_weights_add_up_to_one(priya_example_portfolio: Portfolio) -> None:
    total = sum(w.value for w in priya_example_portfolio.weights().values())

    # approx: computers store decimals with tiny rounding errors, so allow a tiny difference.
    assert total == pytest.approx(1.0)


def test_empty_portfolio_is_worth_zero_and_has_no_weights() -> None:
    empty = Portfolio()

    assert empty.total_value() == 0
    assert empty.weights() == {}


def test_same_fund_twice_is_rejected(index_fund: Instrument) -> None:
    with pytest.raises(ValueError):
        Portfolio(
            [
                Holding(instrument=index_fund, value_inr=10_000),
                Holding(instrument=index_fund, value_inr=5_000),
            ]
        )


# ---------- Portfolio: nobody outside can change it ----------


def test_holdings_cannot_be_replaced(priya_example_portfolio: Portfolio) -> None:
    with pytest.raises(AttributeError):
        priya_example_portfolio.holdings = ()  # type: ignore[misc]  # on purpose: must fail


def test_holdings_cannot_be_added_to(
    priya_example_portfolio: Portfolio, index_fund: Instrument
) -> None:
    extra = Holding(instrument=index_fund, value_inr=1_000_000)

    with pytest.raises(AttributeError):
        priya_example_portfolio.holdings.append(extra)  # type: ignore[attr-defined]  # on purpose


def test_changing_the_original_list_does_not_change_the_portfolio(
    index_fund: Instrument, debt_fund: Instrument
) -> None:
    my_list = [Holding(instrument=index_fund, value_inr=10_000)]
    portfolio = Portfolio(my_list)

    my_list.append(Holding(instrument=debt_fund, value_inr=40_000))  # change MY list afterwards

    assert len(portfolio.holdings) == 1  # the portfolio kept its own copy
    assert portfolio.total_value() == 10_000


# ---------- Weights per asset class ----------


def test_weights_by_asset_class_of_priyas_example(priya_example_portfolio: Portfolio) -> None:
    weights = priya_example_portfolio.weights_by_asset_class()

    assert weights == {
        AssetClass.EQUITY: Weight(0.2),
        AssetClass.DEBT: Weight(0.8),
        AssetClass.COMMODITY: Weight(0.0),  # she holds none, so 0%
        AssetClass.ALTERNATIVE: Weight(0.0),
    }


def test_two_equity_funds_are_added_together(index_fund: Instrument) -> None:
    other_equity = Instrument(
        instrument_id="100004", name="Example Flexi Cap Fund", asset_class=AssetClass.EQUITY
    )
    portfolio = Portfolio(
        [
            Holding(instrument=index_fund, value_inr=10_000),
            Holding(instrument=other_equity, value_inr=10_000),
        ]
    )

    assert portfolio.weights_by_asset_class()[AssetClass.EQUITY] == Weight(1.0)


# ---------- Drift: how far each asset class is outside its range ----------


def test_priyas_example_has_no_drift(priya_example_portfolio: Portfolio) -> None:
    # 20% equity is inside 15-30%, 80% debt is inside 70-85%.
    drift = priya_example_portfolio.drift_from(PRIYA_BAND)

    assert {cls: d.drift for cls, d in drift.items()} == {cls: 0.0 for cls in AssetClass}


def test_every_asset_class_is_reported(priya_example_portfolio: Portfolio) -> None:
    assert set(priya_example_portfolio.drift_from(PRIYA_BAND)) == set(AssetClass)


def test_drift_after_equity_has_grown(index_fund: Instrument, debt_fund: Instrument) -> None:
    # A year later: equity grew to ₹20,000, debt is still ₹40,000. Equity is now 33.3%.
    portfolio = Portfolio(
        [
            Holding(instrument=index_fund, value_inr=20_000),
            Holding(instrument=debt_fund, value_inr=40_000),
        ]
    )

    drift = portfolio.drift_from(PRIYA_BAND)

    assert drift[AssetClass.EQUITY].drift == pytest.approx(0.0333, abs=0.0001)  # 3.3% too much
    assert drift[AssetClass.DEBT].drift == pytest.approx(-0.0333, abs=0.0001)  # 3.3% too little


def test_no_equity_at_all_is_15_percent_too_little(debt_fund: Instrument) -> None:
    portfolio = Portfolio([Holding(instrument=debt_fund, value_inr=50_000)])

    drift = portfolio.drift_from(PRIYA_BAND)

    assert drift[AssetClass.EQUITY].drift == pytest.approx(-0.15)  # 0% is 15% below the minimum
    assert drift[AssetClass.DEBT].drift == pytest.approx(0.15)  # 100% is 15% above 85%


def test_gold_is_drift_because_it_is_not_in_the_v01_plan(
    index_fund: Instrument, debt_fund: Instrument
) -> None:
    gold_fund = Instrument(
        instrument_id="100003", name="Example Gold Fund", asset_class=AssetClass.COMMODITY
    )
    portfolio = Portfolio(
        [
            Holding(instrument=index_fund, value_inr=10_000),
            Holding(instrument=debt_fund, value_inr=35_000),
            Holding(instrument=gold_fund, value_inr=5_000),  # 10% in gold
        ]
    )

    assert portfolio.drift_from(PRIYA_BAND)[AssetClass.COMMODITY].drift == pytest.approx(0.10)


def test_exactly_on_the_edge_is_not_drift(index_fund: Instrument, debt_fund: Instrument) -> None:
    # 30% equity is the maximum, so it is still inside the range.
    portfolio = Portfolio(
        [
            Holding(instrument=index_fund, value_inr=15_000),
            Holding(instrument=debt_fund, value_inr=35_000),
        ]
    )

    assert portfolio.drift_from(PRIYA_BAND)[AssetClass.EQUITY].drift == 0.0


def test_rounding_noise_is_not_reported_as_drift(
    index_fund: Instrument, debt_fund: Instrument
) -> None:
    # Aggressive band 70-85% equity: the debt minimum is 1 - 0.85 = 0.15000000000000002
    # inside the computer. A debt share of exactly 0.15 must still count as inside.
    aggressive = AllocationBand(Weight(0.70), Weight(0.85))
    portfolio = Portfolio(
        [
            Holding(instrument=index_fund, value_inr=85_000),
            Holding(instrument=debt_fund, value_inr=15_000),
        ]
    )

    assert portfolio.drift_from(aggressive)[AssetClass.DEBT].drift == 0.0


def test_empty_portfolio_has_no_drift_report() -> None:
    empty = Portfolio()

    assert empty.weights_by_asset_class() == {}
    assert empty.drift_from(PRIYA_BAND) == {}
