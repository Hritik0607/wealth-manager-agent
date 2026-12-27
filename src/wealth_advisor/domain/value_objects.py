"""Value objects: small, read-only values that check themselves when they are created.

A value object is defined only by its value. Two Weight(0.25) objects are equal,
just like two ₹100 notes are worth exactly the same.
"""

from dataclasses import dataclass
from datetime import date

from wealth_advisor.domain.enums import AssetClass


@dataclass(frozen=True)
class Weight:
    """A share of the total money, written as a fraction from 0 to 1.

    0.25 means 25% of the money. Below 0 or above 1 is impossible,
    so it is rejected the moment someone tries to create it.
    """

    value: float

    def __post_init__(self) -> None:
        # Python runs this automatically, right after Weight(...) is created.
        if not 0 <= self.value <= 1:
            raise ValueError(f"Weight must be between 0 and 1, got {self.value}")


@dataclass(frozen=True)
class NavPoint:
    """A fund's NAV (price of one unit) on one date. Example: ₹112.00 on 31 Jan 2025."""

    nav_date: date
    nav: float

    def __post_init__(self) -> None:
        if not self.nav > 0:
            raise ValueError(f"NAV must be more than 0, got {self.nav}")


@dataclass(frozen=True)
class AllocationBand:
    """The allowed range for the equity share of a portfolio. The rest goes to debt/hybrid.

    Example: equity between 15% and 30% means debt/hybrid between 70% and 85%.
    """

    equity_min: Weight
    equity_max: Weight

    def __post_init__(self) -> None:
        if self.equity_min.value > self.equity_max.value:
            raise ValueError("equity_min must not be bigger than equity_max")

    def target_range(self, asset_class: AssetClass) -> tuple[Weight, Weight]:
        """The allowed (min, max) share for one asset class.

        - Equity: the band itself. Example: 15% to 30%.
        - Debt: the rest of the money. Example: 100 - 30 = 70% to 100 - 15 = 85%.
        - Commodity and alternative: 0% to 0%, because the v0.1 plan does not
          include them yet. They get their own ranges in v0.2.
        """
        if asset_class is AssetClass.EQUITY:
            return self.equity_min, self.equity_max
        if asset_class is AssetClass.DEBT:
            return Weight(1 - self.equity_max.value), Weight(1 - self.equity_min.value)
        return Weight(0.0), Weight(0.0)


@dataclass(frozen=True)
class Citation:
    """Where a number came from, so anyone can check it.

    Example: a fund's NAV came from mfapi.in (source), for scheme code
    100001 (record_id), as published on 24 Dec 2026 (as_of).
    """

    source: str
    record_id: str
    as_of: date

    def __post_init__(self) -> None:
        if not self.source.strip():
            raise ValueError("Citation source must not be empty")
        if not self.record_id.strip():
            raise ValueError("Citation record_id must not be empty")
        if self.as_of > date.today():
            raise ValueError(f"Citation date {self.as_of} is in the future")
