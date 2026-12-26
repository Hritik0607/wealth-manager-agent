"""Risk factors: each one looks at one part of an investor's profile and gives it a score.

Every factor scores from 1 (needs safety) to 10 (can take a lot of risk).
The RiskScorer (T3.3) combines the five factor scores, using their weights,
into one final risk score.
"""

from abc import ABC, abstractmethod

from wealth_advisor.domain.profile import UserFinancialProfile
from wealth_advisor.domain.value_objects import Weight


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
