"""Tests for Instrument, Holding and Portfolio."""

import pytest
from pydantic import ValidationError

from wealth_advisor.domain.portfolio import Holding, Instrument, Portfolio
from wealth_advisor.domain.value_objects import Weight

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
