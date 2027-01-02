"""Tests for the fund refresh job, with a fake website and the in-memory repository."""

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

import pytest

from wealth_advisor.data.nav_source import NavRecord, NavSource, NavSourceError
from wealth_advisor.data.repository import InMemoryFundRepository, Scheme
from wealth_advisor.data.universe import RiskFreeRate
from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.engine import fund_metrics
from wealth_advisor.jobs.fund_refresh import compute_metrics, prices_per_year, refresh_funds

RATE = RiskFreeRate(0.06, "RBI Policy Repo Rate", "rbi.org.in", date(2027, 1, 2))
NEWEST = date(2026, 12, 24)


def _scheme(code: str) -> Scheme:
    return Scheme(code, f"Fund {code}", AssetClass.EQUITY, "mfapi.in", date(2027, 1, 2))


def _navs(code: str, first: date, last: date = NEWEST) -> list[NavRecord]:
    """A made-up price for every weekday: grows slowly, with small ups and downs."""
    return _prices(code, first, last, lambda n: 100 * 1.0004**n * (1 + 0.004 * (n % 3 - 1)))


def _liquid_navs(first: date, last: date = NEWEST) -> list[NavRecord]:
    """Like a liquid fund: a price EVERY calendar day, growing 7% a year, tiny wiggles."""
    daily = 1.07 ** (1 / 365.25)
    return _prices(
        "1", first, last, lambda n: 100 * daily**n * (1 + 0.0002 * (n % 3 - 1)), weekends=True
    )


def _prices(
    code: str, first: date, last: date, price: Callable[[int], float], weekends: bool = False
) -> list[NavRecord]:
    records = []
    day, n = first, 0
    while day <= last:
        if weekends or day.weekday() < 5:  # Monday to Friday, unless weekends too
            nav = price(n)
            records.append(NavRecord(code, day, Decimal(f"{nav:.4f}"), "fake-website"))
            n += 1
        day += timedelta(days=1)
    return records


class FakeNavSource(NavSource):
    """Replays prepared prices. A code with no prices behaves like a website failure."""

    name = "fake-website"

    def __init__(self, prices: dict[str, list[NavRecord]]) -> None:
        self.prices = prices

    def fetch_history(self, scheme_code: str) -> list[NavRecord]:
        if scheme_code not in self.prices:
            raise NavSourceError(f"no NAVs for scheme {scheme_code}")
        return self.prices[scheme_code]


# ---------- the whole job ----------


def test_a_fund_gets_its_details_prices_and_report_card() -> None:
    repo = InMemoryFundRepository()
    prices = _navs("1", first=date(2021, 1, 4))

    [result] = refresh_funds([_scheme("1")], FakeNavSource({"1": prices}), repo, RATE)

    assert repo.list_schemes() == [_scheme("1")]  # step 1: details
    assert repo.get_navs("1") == prices  # step 2: every price
    assert result.navs_saved == len(prices)
    assert result.problem is None
    assert repo.latest_metrics("1") == result.metrics  # step 3: report card


def test_running_again_saves_no_prices_and_the_same_report_card() -> None:
    repo = InMemoryFundRepository()
    source = FakeNavSource({"1": _navs("1", first=date(2021, 1, 4))})

    [first] = refresh_funds([_scheme("1")], source, repo, RATE)
    [second] = refresh_funds([_scheme("1")], source, repo, RATE)

    assert second.navs_saved == 0
    assert second.metrics == first.metrics


def test_one_funds_problem_does_not_stop_the_others() -> None:
    repo = InMemoryFundRepository()
    source = FakeNavSource(
        {"1": _navs("1", first=date(2021, 1, 4)), "2": _navs("2", first=date(2025, 6, 2))}
    )

    results = refresh_funds([_scheme("1"), _scheme("2"), _scheme("3")], source, repo, RATE)

    assert [r.metrics is not None for r in results] == [True, False, False]
    assert "needs 3 years" in (results[1].problem or "")  # too young
    assert results[1].navs_saved > 0  # but its prices are still kept
    assert results[2].problem == "no NAVs for scheme 3"  # the website failed
    assert [s.scheme_code for s in repo.list_schemes()] == ["1", "2", "3"]


def test_a_shorter_download_still_uses_every_saved_price() -> None:
    repo = InMemoryFundRepository()
    full = _navs("1", first=date(2021, 1, 4))
    refresh_funds([_scheme("1")], FakeNavSource({"1": full}), repo, RATE)

    # Next day the website sends only the last 10 prices: too few for 3 years on their own.
    [result] = refresh_funds([_scheme("1")], FakeNavSource({"1": full[-10:]}), repo, RATE)

    assert result.problem is None
    assert result.metrics == compute_metrics(full, RATE)


def test_the_job_pauses_between_funds_not_before_the_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pauses: list[float] = []
    monkeypatch.setattr("wealth_advisor.jobs.fund_refresh.time.sleep", pauses.append)
    source = FakeNavSource({})  # every fund fails fast: only the pauses matter here

    refresh_funds(
        [_scheme("1"), _scheme("2"), _scheme("3")],
        source,
        InMemoryFundRepository(),
        RATE,
        pause_seconds=1.0,
    )

    assert pauses == [1.0, 1.0]  # 3 funds -> 2 gaps


# ---------- the report card ----------


def test_the_report_card_uses_exactly_the_last_3_years() -> None:
    navs = _navs("1", first=date(2021, 1, 4))

    metrics = compute_metrics(navs, RATE)

    window = [n.to_nav_point() for n in navs if n.nav_date >= date(2023, 12, 24)]
    assert metrics.period_start == date(2023, 12, 25)  # 24 Dec 2023 was a Sunday
    assert metrics.as_of == NEWEST
    assert metrics.cagr == fund_metrics.cagr(window)
    assert prices_per_year(window) == 261  # weekdays: 782 price changes in 3 years
    assert metrics.volatility == fund_metrics.annualised_volatility(window, 261)
    assert metrics.max_drawdown == fund_metrics.max_drawdown(window)
    assert metrics.sharpe == fund_metrics.sharpe_ratio(window, 0.06, 261)
    assert metrics.risk_free_rate == 0.06
    assert metrics.source == "fake-website"


def test_a_fund_with_prices_since_exactly_3_years_ago_is_enough() -> None:
    navs = _navs("1", first=date(2023, 12, 25), last=date(2026, 12, 25))  # exactly 3 years

    assert compute_metrics(navs, RATE).period_start == date(2023, 12, 25)


def test_a_fund_one_day_short_of_3_years_is_too_young() -> None:
    navs = _navs("1", first=date(2023, 12, 26), last=date(2026, 12, 25))

    with pytest.raises(ValueError, match=r"since 2023-12-26, needs 3 years \(since 2023-12-25\)"):
        compute_metrics(navs, RATE)


def test_29_february_counts_back_to_28_february() -> None:
    navs = _navs("1", first=date(2025, 2, 3), last=date(2028, 2, 29))

    assert compute_metrics(navs, RATE).period_start == date(2025, 2, 28)


# ---------- prices per year, and impossible jumps ----------


def test_a_fund_with_a_price_every_day_counts_365_a_year() -> None:
    window = [n.to_nav_point() for n in _liquid_navs(first=date(2023, 12, 24))]

    assert prices_per_year(window) == 365


def test_a_liquid_fund_growing_7_percent_beats_the_6_percent_safe_rate() -> None:
    navs = _liquid_navs(first=date(2023, 1, 2))
    window = [n.to_nav_point() for n in navs if n.nav_date >= date(2023, 12, 24)]

    metrics = compute_metrics(navs, RATE)

    assert metrics.cagr == pytest.approx(0.07, abs=0.001)
    assert metrics.sharpe > 0  # it earned more than 6%, so Sharpe must be positive
    # The old rule (252 prices a year) made it look like it earned under 6%:
    assert fund_metrics.sharpe_ratio(window, 0.06, 252) < 0


def test_a_unit_split_inside_the_window_gives_no_report_card() -> None:
    navs = _navs("1", first=date(2021, 1, 4))
    split = date(2026, 6, 22)  # from this day each unit is worth a tenth
    navs = [
        n if n.nav_date < split else NavRecord("1", n.nav_date, n.nav / 10, n.source) for n in navs
    ]

    with pytest.raises(ValueError, match=r"Price fell 90% in one day on 2026-06-22 .*unit split"):
        compute_metrics(navs, RATE)


def test_a_unit_split_before_the_window_does_not_matter() -> None:
    navs = _navs("1", first=date(2021, 1, 4))
    split = date(2022, 6, 20)  # long before the window starts (24 Dec 2023)
    navs = [
        n if n.nav_date >= split else NavRecord("1", n.nav_date, n.nav * 10, n.source) for n in navs
    ]

    assert compute_metrics(navs, RATE).period_start == date(2023, 12, 25)
