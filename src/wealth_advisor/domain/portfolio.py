"""What an investor owns: instruments, holdings and the portfolio that groups them.
It also works out drift: how far the portfolio has moved away from its plan.

Portfolio is a plain class (not Pydantic) on purpose: it shows encapsulation.
It keeps its holdings private and only lets the outside world READ them,
through a property and through methods like weights().
"""

from collections.abc import Iterable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.value_objects import AllocationBand, Weight

# Computers store decimals with tiny rounding errors (1 - 0.85 gives 0.15000000000000002).
# A difference smaller than this is treated as "no drift", so rounding noise is never reported.
DRIFT_TOLERANCE = 1e-9


class Instrument(BaseModel):
    """One thing you can invest in, e.g. one mutual fund scheme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    instrument_id: str = Field(min_length=1, description="e.g. the fund's AMFI scheme code")
    name: str = Field(min_length=1)
    asset_class: AssetClass


class Holding(BaseModel):
    """How much money sits in one instrument right now."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    instrument: Instrument
    value_inr: float = Field(gt=0, description="Current value in rupees")


@dataclass(frozen=True)
class AssetClassDrift:
    """How one asset class compares with its target range.

    Example: equity is 33.3% but the range is 15% to 30%, so drift is +3.3% (too much).
    """

    asset_class: AssetClass
    actual: Weight
    target_min: Weight
    target_max: Weight

    @property
    def drift(self) -> float:
        """Distance outside the range: positive = too much, negative = too little, 0 = inside."""
        if self.actual.value > self.target_max.value + DRIFT_TOLERANCE:
            return self.actual.value - self.target_max.value
        if self.actual.value < self.target_min.value - DRIFT_TOLERANCE:
            return self.actual.value - self.target_min.value
        return 0.0


class Portfolio:
    """All the holdings of one investor. Outside code can read them but never change them."""

    def __init__(self, holdings: Iterable[Holding] = ()) -> None:
        # tuple(...) makes our own read-only copy. If the caller later changes
        # the list they passed in, this portfolio is not affected.
        holdings = tuple(holdings)

        ids = [h.instrument.instrument_id for h in holdings]
        if len(ids) != len(set(ids)):
            raise ValueError("Each instrument can appear only once in a portfolio")

        # The leading underscore means "internal: code outside this class must not touch it".
        self._holdings = holdings

    @property
    def holdings(self) -> tuple[Holding, ...]:
        """Read-only view of the holdings. There is no setter, so it can't be replaced."""
        return self._holdings

    def total_value(self) -> float:
        """Sum of all holdings in rupees. An empty portfolio is worth 0."""
        return sum(h.value_inr for h in self._holdings)

    def weights(self) -> dict[str, Weight]:
        """Share of the total in each instrument, keyed by instrument_id.

        Example: ₹10,000 + ₹40,000 gives {"100001": Weight(0.2), "100002": Weight(0.8)}.
        """
        total = self.total_value()
        if total == 0:
            return {}
        return {h.instrument.instrument_id: Weight(h.value_inr / total) for h in self._holdings}

    def weights_by_asset_class(self) -> dict[AssetClass, Weight]:
        """Share of the total in each asset class. Classes the portfolio doesn't hold are 0.

        Example: ₹10,000 equity + ₹40,000 debt gives
        {EQUITY: 0.2, DEBT: 0.8, COMMODITY: 0.0, ALTERNATIVE: 0.0}.
        """
        total = self.total_value()
        if total == 0:
            return {}
        value_per_class = dict.fromkeys(AssetClass, 0.0)  # start every class at ₹0
        for h in self._holdings:
            value_per_class[h.instrument.asset_class] += h.value_inr
        return {cls: Weight(value / total) for cls, value in value_per_class.items()}

    def drift_from(self, band: AllocationBand) -> dict[AssetClass, AssetClassDrift]:
        """Compare each asset class with its target range from the band.

        Example (band 15-30% equity): ₹20,000 equity + ₹40,000 debt is 33.3% equity,
        so equity drift is +3.3% and debt drift (range 70-85%) is -3.3%.
        An empty portfolio has nothing to compare, so the result is empty.
        """
        result = {}
        for cls, actual in self.weights_by_asset_class().items():
            target_min, target_max = band.target_range(cls)
            result[cls] = AssetClassDrift(cls, actual, target_min, target_max)
        return result
