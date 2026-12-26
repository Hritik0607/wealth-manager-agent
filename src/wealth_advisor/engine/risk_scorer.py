"""The risk calculator: combines the five factor scores into one score, a category and a band.

score = sum of (factor weight x factor score)  ->  a number from 1 to 10
below 4 -> CONSERVATIVE, 4 to 7 -> MODERATE, above 7 -> AGGRESSIVE
Each category has an allowed equity range (its allocation band).

The cut-offs and the moderate band are our own documented choices (ADR 001).
The conservative and aggressive bands come from the design article.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from wealth_advisor.domain.enums import RiskCategory
from wealth_advisor.domain.profile import UserFinancialProfile
from wealth_advisor.domain.value_objects import AllocationBand, Weight
from wealth_advisor.engine.risk_factors import (
    DiversificationFactor,
    HorizonFactor,
    LiquidityFactor,
    PreferenceFactor,
    RiskFactor,
    SavingsFactor,
)

MODERATE_FROM = 4.0  # a score below this is CONSERVATIVE
AGGRESSIVE_ABOVE = 7.0  # a score above this is AGGRESSIVE

BANDS: dict[RiskCategory, AllocationBand] = {
    RiskCategory.CONSERVATIVE: AllocationBand(Weight(0.15), Weight(0.30)),  # 15-30% equity
    RiskCategory.MODERATE: AllocationBand(Weight(0.40), Weight(0.60)),  # 40-60% equity
    RiskCategory.AGGRESSIVE: AllocationBand(Weight(0.70), Weight(0.85)),  # 70-85% equity
}


def category_for(score: float) -> RiskCategory:
    """Turn a 1-10 score into a category: below 4, 4 to 7, above 7."""
    if score < MODERATE_FROM:
        return RiskCategory.CONSERVATIVE
    if score <= AGGRESSIVE_ABOVE:
        return RiskCategory.MODERATE
    return RiskCategory.AGGRESSIVE


@dataclass(frozen=True)
class RiskResult:
    """The full answer for one profile, including how it was reached."""

    score: float
    category: RiskCategory
    band: AllocationBand
    breakdown: tuple[tuple[str, float], ...]  # (factor name, factor score), for explanations


class RiskScorer:
    """Asks every factor for its score and combines them using their weights."""

    def __init__(self, factors: Sequence[RiskFactor] | None = None) -> None:
        if factors is None:
            factors = (
                HorizonFactor(),
                PreferenceFactor(),
                SavingsFactor(),
                DiversificationFactor(),
                LiquidityFactor(),
            )
        total_weight = sum(f.weight.value for f in factors)
        if not math.isclose(total_weight, 1.0):
            raise ValueError(f"Factor weights must add up to 100%, got {total_weight:.0%}")
        self._factors = tuple(factors)

    def assess(self, profile: UserFinancialProfile) -> RiskResult:
        """Work out the risk score, category and allocation band for one profile."""
        score = 0.0
        breakdown: list[tuple[str, float]] = []
        for factor in self._factors:
            factor_score = factor.score(profile)  # e.g. horizon -> 4.0
            breakdown.append((factor.name, factor_score))
            score += factor.weight.value * factor_score  # e.g. 0.30 x 4.0 = 1.2

        category = category_for(score)
        return RiskResult(
            score=score, category=category, band=BANDS[category], breakdown=tuple(breakdown)
        )
