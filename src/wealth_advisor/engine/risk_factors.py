"""Risk factors: each one looks at one part of an investor's profile and gives it a score.

All rules here are our own documented assumptions (see ADR 001), not a market standard.

Every factor scores from 1 (needs safety) to 10 (can take a lot of risk).
The RiskScorer (T3.3) combines the five factor scores, using their weights,
into one final risk score.
"""

from abc import ABC, abstractmethod

from wealth_advisor.domain.enums import RiskPreference
from wealth_advisor.domain.profile import UserFinancialProfile
from wealth_advisor.domain.value_objects import Weight

# Score for each answer to "how much risk are you OK with?".
# Not 1 and 10: saying "low" is not the same as "I can't bear ANY loss".
PREFERENCE_SCORES: dict[RiskPreference, float] = {
    RiskPreference.LOW: 2,
    RiskPreference.MEDIUM: 5.5,
    RiskPreference.HIGH: 9,
}


class RiskFactor(ABC):
    """The rule every risk factor must follow.

    It is abstract: you can't create a plain RiskFactor, only a specific one
    such as HorizonFactor. Every specific factor MUST provide a name, a weight,
    and its own score() method.
    """

    name: str
    weight: Weight

    @abstractmethod
    def score(self, profile: UserFinancialProfile) -> float:
        """Return a score from 1 (needs safety) to 10 (can take a lot of risk)."""


class HorizonFactor(RiskFactor):
    """How long the money can stay invested. Longer means more risk can be taken.

    A straight line from 1 point (0 years) up to 10 points (15 years or more):
    every extra year adds 9 / 15 = 0.6 points. Priya's 5 years give 1 + 0.6 x 5 = 4.0.
    """

    name = "investment horizon"
    weight = Weight(0.30)

    MAX_YEARS = 15  # from 15 years on, the score stays at the top: 10

    def score(self, profile: UserFinancialProfile) -> float:
        years = min(profile.goal.horizon_years, self.MAX_YEARS)
        return 1 + 9 * years / self.MAX_YEARS


class PreferenceFactor(RiskFactor):
    """How much risk the investor SAYS they are OK with. Low = 2, medium = 5.5, high = 9."""

    name = "stated risk preference"
    weight = Weight(0.25)

    def score(self, profile: UserFinancialProfile) -> float:
        return PREFERENCE_SCORES[profile.goal.risk_preference]


class SavingsFactor(RiskFactor):
    """How much is saved each month, and whether the income is steady.

    Each 1% of income saved adds 0.2 points (20% saved: 1 + 0.2 x 20 = 5).
    45% or more gets the top score, 10. An unsteady income takes 2 points off.
    """

    name = "savings and income stability"
    weight = Weight(0.20)

    POINTS_PER_PERCENT = 0.2
    UNSTABLE_INCOME_PENALTY = 2

    def score(self, profile: UserFinancialProfile) -> float:
        percent_saved = profile.monthly_savings_rate * 100
        points = min(1 + self.POINTS_PER_PERCENT * percent_saved, 10)
        if not profile.income_is_stable:
            points = max(points - self.UNSTABLE_INCOME_PENALTY, 1)
        return points


class DiversificationFactor(RiskFactor):
    """How many DIFFERENT kinds of investments are already held.

    Each kind adds 3 points: none = 1, one = 4, two = 7, three or more = 10.
    Two FDs are still one kind (DEBT), so they count once.
    """

    name = "existing investments"
    weight = Weight(0.15)

    POINTS_PER_KIND = 3

    def score(self, profile: UserFinancialProfile) -> float:
        different_kinds = len(set(profile.existing_investments))
        return min(1 + self.POINTS_PER_KIND * different_kinds, 10)


class LiquidityFactor(RiskFactor):
    """How many months of expenses are kept aside for emergencies.

    A straight line from 1 point (no emergency fund) to 10 points (12 months or more).
    Priya's 4 months give 1 + 9 x 4 / 12 = 4.0.
    """

    name = "emergency fund"
    weight = Weight(0.10)

    MAX_MONTHS = 12

    def score(self, profile: UserFinancialProfile) -> float:
        months = min(profile.emergency_fund_months, self.MAX_MONTHS)
        return 1 + 9 * months / self.MAX_MONTHS
