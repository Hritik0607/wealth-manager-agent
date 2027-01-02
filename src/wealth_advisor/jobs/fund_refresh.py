"""The fund refresh: fill the database with every fund's details, prices and report card.

Like a shopkeeper's morning routine, with the shopping list in hand:
1. write each fund from `universe.csv` into the register          -> `schemes` table
2. fetch its daily prices (NAVs) from mfapi.in and keep new ones   -> `nav_history` table
3. work out its report card from the last 3 years of prices        -> `fund_metrics` table

Example for one fund, UTI Nifty 50 Index Fund (120716), run on 2 Jan 2027:
    prices fetched: 3,440 (2 Jan 2013 .. 24 Dec 2026), all new on the first run, 0 on the next
    report card:    24 Dec 2023 .. 24 Dec 2026 -> CAGR, volatility, worst fall, Sharpe at 6%

One fund's problem (the website fails, or it has under 3 years of prices) is reported
and the job goes on with the next fund, so one bad fund never blocks the other 73.

Run it (the database must be up and migrated):
    uv run python -m wealth_advisor.jobs.fund_refresh
"""

import argparse
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path

from sqlalchemy import create_engine

from wealth_advisor.config import get_settings
from wealth_advisor.data.nav_source import MfapiNavSource, NavRecord, NavSource, NavSourceError
from wealth_advisor.data.repository import FundMetrics, FundRepository, Scheme
from wealth_advisor.data.sql_repository import SqlFundRepository
from wealth_advisor.data.universe import RiskFreeRate, load_risk_free_rate, load_universe
from wealth_advisor.domain.value_objects import NavPoint
from wealth_advisor.engine import fund_metrics

METRICS_YEARS = 3  # report cards use the last 3 years of prices
# No real fund moves this much in one day (the Nifty's worst day ever was about -13%).
# A bigger jump means the price itself changed meaning, e.g. a unit split.
MAX_ONE_DAY_MOVE = 0.20  # 20%


@dataclass(frozen=True)
class FundRefreshResult:
    """What happened to one fund. `problem` says why it has no report card, if it hasn't."""

    scheme: Scheme
    navs_saved: int  # prices that were new or corrected
    metrics: FundMetrics | None
    problem: str | None = None


def refresh_funds(
    schemes: Sequence[Scheme],
    nav_source: NavSource,
    repository: FundRepository,
    risk_free_rate: RiskFreeRate,
    pause_seconds: float = 0,
) -> list[FundRefreshResult]:
    """Save every fund, its new prices and a fresh report card. Returns one result per fund.

    pause_seconds: wait this long between funds, to be polite to a free website.
    """
    results = []
    for number, scheme in enumerate(schemes):
        if number > 0:
            time.sleep(pause_seconds)
        results.append(_refresh_one(scheme, nav_source, repository, risk_free_rate))
    return results


def _refresh_one(
    scheme: Scheme, nav_source: NavSource, repository: FundRepository, rate: RiskFreeRate
) -> FundRefreshResult:
    repository.save_scheme(scheme)  # step 1: the fund must exist before its prices
    try:
        fetched = nav_source.fetch_history(scheme.scheme_code)  # step 2
    except NavSourceError as error:
        return FundRefreshResult(scheme, navs_saved=0, metrics=None, problem=str(error))
    navs_saved = repository.save_navs(fetched)

    # Step 3 uses every saved price, not only today's download, so the report card
    # still works on a day the website sends a shorter history.
    try:
        metrics = compute_metrics(repository.get_navs(scheme.scheme_code), rate)
    except ValueError as error:
        return FundRefreshResult(scheme, navs_saved, metrics=None, problem=str(error))
    repository.save_metrics(metrics)
    return FundRefreshResult(scheme, navs_saved, metrics)


def compute_metrics(
    navs: Sequence[NavRecord], rate: RiskFreeRate, years: int = METRICS_YEARS
) -> FundMetrics:
    """One fund's report card from its last `years` of prices (oldest first).

    The window ends at the newest price and starts `years` earlier:
    newest price 24 Dec 2026 -> window 24 Dec 2023 .. 24 Dec 2026.
    If the fund's first price is after the window's start, it is too young: ValueError.

    Volatility and Sharpe are scaled to a year with the fund's OWN number of prices per
    year: about 246 for a Nifty 50 fund (weekdays only), about 344 for a liquid fund
    (it publishes a price every calendar day). Assuming 252 for every fund would make a
    liquid fund growing 6.96% a year look like it grew only 4.97%.
    """
    if not navs:
        raise ValueError("No prices saved")
    newest = navs[-1].nav_date
    start = _years_before(newest, years)
    if navs[0].nav_date > start:
        raise ValueError(
            f"Only has prices since {navs[0].nav_date}, needs {years} years (since {start})"
        )
    window = [nav.to_nav_point() for nav in navs if nav.nav_date >= start]
    _check_no_impossible_jump(window)
    periods = prices_per_year(window)
    return FundMetrics(
        scheme_code=navs[0].scheme_code,
        as_of=window[-1].nav_date,
        period_start=window[0].nav_date,
        cagr=fund_metrics.cagr(window),
        volatility=fund_metrics.annualised_volatility(window, periods),
        max_drawdown=fund_metrics.max_drawdown(window),
        sharpe=fund_metrics.sharpe_ratio(window, rate.rate, periods),
        risk_free_rate=rate.rate,
        source=navs[-1].source,
    )


def prices_per_year(window: Sequence[NavPoint]) -> int:
    """How many price changes the fund has in an average year of the window.

    Example: 738 changes over 3.0 years -> 246 (a Nifty 50 fund: weekdays, minus holidays).
    """
    years = (window[-1].nav_date - window[0].nav_date).days / fund_metrics.DAYS_PER_YEAR
    return round((len(window) - 1) / years)


def _check_no_impossible_jump(window: Sequence[NavPoint]) -> None:
    """Refuse a window where the price jumps more than 20% in one day.

    Example: UTI Liquid Fund went from 4589.12 to 458.99 on 20 Jun 2026. Investors lost
    nothing (each unit was split into 10), but the maths would see a 90% fall.
    """
    for earlier, later in pairwise(window):
        move = later.nav / earlier.nav - 1
        if abs(move) > MAX_ONE_DAY_MOVE:
            direction = "rose" if move > 0 else "fell"
            raise ValueError(
                f"Price {direction} {abs(move):.0%} in one day on {later.nav_date} "
                f"({earlier.nav:g} -> {later.nav:g}): probably a unit split, "
                "so the report card would be wrong"
            )


def _years_before(day: date, years: int) -> date:
    """The same date `years` earlier. 29 Feb has no match in most years, so it gives 28 Feb."""
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def _print_report(results: Sequence[FundRefreshResult]) -> None:
    for result in results:
        code, name = result.scheme.scheme_code, result.scheme.name[:55]
        if result.metrics is None:
            print(f"SKIP {code} {name}: {result.problem}")
            continue
        m = result.metrics
        print(
            f"ok   {code} {name}: {result.navs_saved} new prices, "
            f"CAGR {m.cagr:.2%}, volatility {m.volatility:.2%}, "
            f"worst fall {m.max_drawdown:.2%}, Sharpe {m.sharpe:.2f}"
        )
    done = sum(1 for result in results if result.metrics is not None)
    print(f"\n{len(results)} funds: {done} with a report card, {len(results) - done} skipped")


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh every fund's prices and report card.")
    parser.add_argument("--universe", type=Path, default=Path("data/universe.csv"))
    parser.add_argument("--risk-free-rate", type=Path, default=Path("data/risk_free_rate.csv"))
    args = parser.parse_args()

    schemes = load_universe(args.universe)  # read both files first: a typo stops us early
    rate = load_risk_free_rate(args.risk_free_rate)
    print(f"{len(schemes)} funds, safe rate {rate.rate:.2%} ({rate.name}, {rate.as_of})\n")

    engine = create_engine(get_settings().database_url.get_secret_value())
    with MfapiNavSource(timeout_seconds=120) as nav_source:
        results = refresh_funds(
            schemes, nav_source, SqlFundRepository(engine), rate, pause_seconds=1.0
        )
    _print_report(results)


if __name__ == "__main__":
    main()
