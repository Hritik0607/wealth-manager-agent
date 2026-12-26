"""The investor's goal and financial profile.

Both are frozen (read-only). A profile is never edited: a change creates a new
profile with the next version number, and the old one stays exactly as it was.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from wealth_advisor.domain.enums import AssetClass, RiskPreference


class Goal(BaseModel):
    """What the investor wants: how much to invest, for how long, at what risk."""

    # frozen: read-only after creation. extra="forbid": a misspelt field is an error.
    model_config = ConfigDict(frozen=True, extra="forbid")

    amount_inr: int = Field(gt=0, description="Money to invest, in whole rupees")
    horizon_years: float = Field(gt=0, le=50, description="How long the money can stay invested")
    risk_preference: RiskPreference


class UserFinancialProfile(BaseModel):
    """Everything the risk calculator needs to know about one investor, plus a version number."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(default=1, ge=1)
    goal: Goal
    monthly_savings_rate: float = Field(ge=0, le=1, description="Share of income saved each month")
    income_is_stable: bool
    existing_investments: tuple[AssetClass, ...] = Field(
        default=(), description="Kinds of investments already held, e.g. (DEBT,) for one FD"
    )
    emergency_fund_months: float = Field(ge=0, description="Months of expenses kept aside")

    def with_updates(self, **changes: object) -> Self:
        """Return a NEW profile with the changes applied and the version increased by 1.

        The current profile is not touched. Every change goes through the same
        checks as a brand-new profile, so an invalid update is rejected too.
        """
        if "version" in changes:
            raise ValueError("version is set automatically; do not pass it")
        new_data = {**self.model_dump(), **changes, "version": self.version + 1}
        return self.model_validate(new_data)
