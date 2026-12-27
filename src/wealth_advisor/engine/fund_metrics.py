"""Fund metrics: how a fund has performed, worked out from its NAV history.

Four numbers, each answering one simple question:
- CAGR: "On average, how much did it grow per year?"
- Annualised volatility: "How much does it jump up and down?"
- Maximum drawdown: "What was the worst fall from a high point?"
- Sharpe ratio: "How much extra return did it give for each unit of bumpiness?"

All four are plain maths on a list of NavPoints, so the same data always
gives the same answer. An LLM never calculates these.
"""

import math
import statistics
from collections.abc import Sequence
from itertools import pairwise

from wealth_advisor.domain.value_objects import NavPoint

DAYS_PER_YEAR = 365.25  # the .25 accounts for leap years
TRADING_DAYS_PER_YEAR = 252  # markets are open about 252 days a year


def _check_series(series: Sequence[NavPoint], minimum_points: int) -> None:
    """Stop with a clear error if the NAV list is too short or not in date order."""
    if len(series) < minimum_points:
        raise ValueError(f"Need at least {minimum_points} NAV points, got {len(series)}")
    # pairwise gives each NAV together with the next one: (1st, 2nd), (2nd, 3rd), ...
    for earlier, later in pairwise(series):
        if later.nav_date <= earlier.nav_date:
            raise ValueError("NAV points must be in date order, oldest first, with no repeats")


def cagr(series: Sequence[NavPoint]) -> float:
    """Compound annual growth rate: the steady yearly growth that turns the first NAV
    into the last one.

    Example: ₹100 growing to ₹121 over exactly 2 years is 10% a year,
    because 100 x 1.10 x 1.10 = 121.
    """
    _check_series(series, minimum_points=2)
    first, last = series[0], series[-1]
    years = (last.nav_date - first.nav_date).days / DAYS_PER_YEAR
    growth = last.nav / first.nav  # e.g. 121 / 100 = 1.21
    return math.pow(growth, 1 / years) - 1  # e.g. 1.21 ** (1 / 2) - 1 = 0.10


def period_returns(series: Sequence[NavPoint]) -> list[float]:
    """The change from each NAV to the next, as a fraction. ₹100 -> ₹103 is 0.03 (3%)."""
    _check_series(series, minimum_points=2)
    return [later.nav / earlier.nav - 1 for earlier, later in pairwise(series)]


def annualised_volatility(
    series: Sequence[NavPoint], periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """How much the NAV jumps around, scaled to one year.

    Steps: work out each period's return, take their standard deviation
    (how spread out they are), then multiply by the square root of the number
    of periods in a year. Use 252 for daily NAVs (the default) and 12 for monthly.
    """
    _check_series(series, minimum_points=3)  # standard deviation needs at least 2 returns
    returns = period_returns(series)
    return statistics.stdev(returns) * math.sqrt(periods_per_year)


def max_drawdown(series: Sequence[NavPoint]) -> float:
    """The biggest fall from a high point to a later low point, as a fraction.

    Example: the NAV rises to ₹110, later drops to ₹99, then recovers.
    The fall is (110 - 99) / 110 = 0.10, which is 10%. Returns 0.0 if it never fell.
    """
    _check_series(series, minimum_points=2)
    highest_so_far = series[0].nav
    worst_fall = 0.0
    for point in series:
        highest_so_far = max(highest_so_far, point.nav)
        fall = 1 - point.nav / highest_so_far
        worst_fall = max(worst_fall, fall)
    return worst_fall


def sharpe_ratio(
    series: Sequence[NavPoint],
    risk_free_rate: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> float:
    """Return above the risk-free rate, divided by volatility. Higher is better.

    The risk-free rate is what you would earn with almost no risk, e.g. a
    government treasury bill. A fund only gets credit for what it earns ABOVE that.

    Example: a fund returns 12% a year with 15% volatility, and the safe rate
    is 6%. Sharpe = (12% - 6%) / 15% = 0.4.

    Formula (as on Indian fund factsheets): (annual return - risk-free rate) / volatility,
    where annual return = average period return x periods per year.
    """
    returns = period_returns(series)
    volatility = annualised_volatility(series, periods_per_year)  # also checks >= 3 NAVs
    if volatility == 0:
        # Real funds always move a little, so 0 means the NAV data is wrong.
        raise ValueError("Volatility is 0, so the Sharpe ratio can't be worked out")
    annual_return = statistics.mean(returns) * periods_per_year
    return (annual_return - risk_free_rate) / volatility
