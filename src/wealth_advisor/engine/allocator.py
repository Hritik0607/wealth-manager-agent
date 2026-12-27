"""Allocator: turns an allocation band into a list of funds and the share for each.

Three steps, like planning a thali:
1. Bucket split: how much of the plate is equity and how much is debt.
   We take the middle of each target range. Band 15-30% equity -> 22.5% equity, 77.5% debt.
2. Pick funds: inside each bucket, rank the funds by Sharpe ratio (best first).
3. Size them: split each bucket equally between its chosen funds, using at least
   2 funds and enough funds that no single fund is above the concentration cap.

The equal split assumes the funds inside one bucket have similar risk. That is why
the v0.1 fund list holds only large-cap index funds (equity) and liquid or
short-duration funds (debt).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.portfolio import Instrument
from wealth_advisor.domain.value_objects import AllocationBand, Weight

DEFAULT_CONCENTRATION_CAP = Weight(0.40)  # no fund may hold more than 40% of the money
DEFAULT_MIN_FUNDS_PER_BUCKET = 2  # never depend on a single fund in a bucket

# Ignores tiny computer rounding, e.g. 0.8 / 0.4 coming out as 2.0000000000000004.
_ROUNDING_TOLERANCE = 1e-9


@dataclass(frozen=True)
class FundCandidate:
    """A fund the allocator may choose, with the Sharpe ratio used to rank it."""

    instrument: Instrument
    sharpe: float


@dataclass(frozen=True)
class AllocationLine:
    """One chosen fund and its share of the total. Example: Example Index Fund, 11.25%."""

    instrument: Instrument
    weight: Weight


class Allocator:
    """Chooses funds for each bucket of a band and gives each one a share."""

    def __init__(
        self,
        concentration_cap: Weight = DEFAULT_CONCENTRATION_CAP,
        min_funds_per_bucket: int = DEFAULT_MIN_FUNDS_PER_BUCKET,
    ) -> None:
        if concentration_cap.value == 0:
            raise ValueError("The concentration cap must be more than 0%")
        if min_funds_per_bucket < 1:
            raise ValueError("Each bucket needs at least 1 fund")
        self.concentration_cap = concentration_cap
        self.min_funds_per_bucket = min_funds_per_bucket

    def allocate(
        self, band: AllocationBand, candidates: Sequence[FundCandidate]
    ) -> tuple[AllocationLine, ...]:
        """Pick funds and shares for the band. All shares add up to 100%.

        Example (Priya, band 15-30% equity, cap 40%):
        equity 22.5% -> best 2 equity funds at 11.25% each,
        debt 77.5% -> best 2 debt funds at 38.75% each.
        Raises ValueError if a bucket has too few funds to stay under the cap.
        """
        ids = [c.instrument.instrument_id for c in candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("Each fund can appear only once in the candidates")

        lines: list[AllocationLine] = []
        for asset_class in AssetClass:
            bucket_share = self._bucket_share(band, asset_class)
            if bucket_share == 0:
                continue  # e.g. commodity in v0.1: not part of the plan, so nothing to buy
            lines.extend(self._fill_bucket(asset_class, bucket_share, candidates))
        return tuple(lines)

    @staticmethod
    def _bucket_share(band: AllocationBand, asset_class: AssetClass) -> float:
        """Step 1: the middle of the asset class's target range. 15-30% -> 22.5%."""
        low, high = band.target_range(asset_class)
        return (low.value + high.value) / 2

    def _fill_bucket(
        self, asset_class: AssetClass, bucket_share: float, candidates: Sequence[FundCandidate]
    ) -> list[AllocationLine]:
        """Steps 2 and 3 for one bucket: rank its funds, choose enough, split equally."""
        in_bucket = [c for c in candidates if c.instrument.asset_class is asset_class]
        # Best Sharpe first. Equal Sharpe: smaller scheme code first, so the result never varies.
        ranked = sorted(in_bucket, key=lambda c: (-c.sharpe, c.instrument.instrument_id))

        # Enough funds that each share stays under the cap: 77.5% / 40% = 1.94 -> 2 funds.
        funds_for_cap = bucket_share / self.concentration_cap.value
        how_many = max(self.min_funds_per_bucket, math.ceil(funds_for_cap - _ROUNDING_TOLERANCE))
        if len(ranked) < how_many:
            raise ValueError(
                f"The {asset_class} bucket needs {how_many} funds, but only {len(ranked)} given"
            )

        share_each = Weight(bucket_share / how_many)
        return [AllocationLine(c.instrument, share_each) for c in ranked[:how_many]]
