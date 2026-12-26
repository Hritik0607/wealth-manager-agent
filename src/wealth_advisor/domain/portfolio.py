"""What an investor owns: instruments, holdings and the portfolio that groups them.

Portfolio is a plain class (not Pydantic) on purpose: it shows encapsulation.
It keeps its holdings private and only lets the outside world READ them,
through a property and through methods like weights().
"""

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field

from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.value_objects import Weight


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
