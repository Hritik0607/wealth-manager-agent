"""Tests for the fund metrics, checked against hand-calculated (spreadsheet) values."""

from datetime import date

import pytest

from wealth_advisor.domain.value_objects import NavPoint
from wealth_advisor.engine.fund_metrics import (
    annualised_volatility,
    cagr,
    max_drawdown,
    period_returns,
    sharpe_ratio,
)


def nav(day: str, value: float) -> NavPoint:
    """Short way to write a NavPoint in tests: nav("2024-01-31", 100)."""
    return NavPoint(nav_date=date.fromisoformat(day), nav=value)


# ---------- The sample fund (tests/fixtures/sample_fund_nav.csv) ----------
# Expected values were worked out by hand, the same way as in a spreadsheet.


def test_sample_fund_cagr(sample_nav: list[NavPoint]) -> None:
    # ₹100 -> ₹112 over 366 days (1.002 years): (112/100) ** (1/1.002) - 1
    assert cagr(sample_nav) == pytest.approx(0.11974, abs=0.00001)  # about 11.97% a year


def test_sample_fund_volatility(sample_nav: list[NavPoint]) -> None:
    # Monthly data, so annualise with 12 periods a year.
    volatility = annualised_volatility(sample_nav, periods_per_year=12)

    assert volatility == pytest.approx(0.13470, abs=0.00001)  # about 13.47%


def test_sample_fund_max_drawdown(sample_nav: list[NavPoint]) -> None:
    # Highest ₹110 (31 May), lowest after that ₹99 (31 Jul): (110 - 99) / 110 = 10%
    assert max_drawdown(sample_nav) == pytest.approx(0.10)


def test_sample_fund_sharpe_ratio(sample_nav: list[NavPoint]) -> None:
    # Average monthly return 1.018% x 12 = 12.22% a year. Safe rate (made up for the test): 6%.
    # (12.22% - 6%) / 13.47% volatility = 0.4618
    sharpe = sharpe_ratio(sample_nav, risk_free_rate=0.06, periods_per_year=12)

    assert sharpe == pytest.approx(0.4618, abs=0.0001)


def test_sample_fund_first_returns(sample_nav: list[NavPoint]) -> None:
    returns = period_returns(sample_nav)

    assert len(returns) == 12  # 13 NAVs give 12 month-to-month changes
    assert returns[0] == pytest.approx(0.03)  # ₹100 -> ₹103 = +3%
    assert returns[1] == pytest.approx(-0.019417, abs=0.000001)  # ₹103 -> ₹101 = -1.94%


# ---------- Simple cases you can check in your head ----------


def test_cagr_of_10_percent_a_year() -> None:
    # ₹100 -> ₹121 over two years is 10% a year, because 100 x 1.10 x 1.10 = 121.
    # (731 days is 2.001 years because of the leap day, so the answer is 9.99%, not exactly 10%.)
    series = [nav("2024-01-01", 100), nav("2026-01-01", 121)]

    assert cagr(series) == pytest.approx(0.10, abs=0.0002)


def test_cagr_of_a_falling_fund_is_negative() -> None:
    series = [nav("2024-01-01", 100), nav("2025-01-01", 90)]

    assert cagr(series) < 0


def test_a_fund_that_never_falls_has_zero_drawdown() -> None:
    series = [nav("2024-01-01", 100), nav("2024-02-01", 101), nav("2024-03-01", 105)]

    assert max_drawdown(series) == 0.0


def test_a_fund_that_never_moves_has_zero_volatility() -> None:
    series = [nav("2024-01-01", 100), nav("2024-01-02", 100), nav("2024-01-03", 100)]

    assert annualised_volatility(series) == 0.0


def test_sharpe_is_negative_when_the_safe_rate_beats_the_fund(sample_nav: list[NavPoint]) -> None:
    # If a treasury bill paid 20%, this fund (12.22% a year) would be worse than doing nothing.
    assert sharpe_ratio(sample_nav, risk_free_rate=0.20, periods_per_year=12) < 0


def test_a_higher_safe_rate_gives_a_lower_sharpe(sample_nav: list[NavPoint]) -> None:
    low = sharpe_ratio(sample_nav, risk_free_rate=0.04, periods_per_year=12)
    high = sharpe_ratio(sample_nav, risk_free_rate=0.07, periods_per_year=12)

    assert high < low


# ---------- Bad input is refused ----------


def test_nav_of_zero_is_rejected() -> None:
    with pytest.raises(ValueError):
        nav("2024-01-01", 0)


def test_one_nav_is_not_enough() -> None:
    with pytest.raises(ValueError):
        cagr([nav("2024-01-01", 100)])


def test_navs_out_of_date_order_are_rejected() -> None:
    series = [nav("2024-02-01", 100), nav("2024-01-01", 105)]  # newer one first

    with pytest.raises(ValueError):
        max_drawdown(series)


def test_volatility_needs_at_least_3_navs() -> None:
    with pytest.raises(ValueError):
        annualised_volatility([nav("2024-01-01", 100), nav("2024-01-02", 101)])


def test_sharpe_of_a_fund_that_never_moves_is_refused() -> None:
    # Volatility 0 would mean dividing by 0. Real funds always move a little.
    series = [nav("2024-01-01", 100), nav("2024-01-02", 100), nav("2024-01-03", 100)]

    with pytest.raises(ValueError):
        sharpe_ratio(series, risk_free_rate=0.06)
