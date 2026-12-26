"""Tests for the RiskFactor abstract class and HorizonFactor."""

import pytest

from wealth_advisor.domain.profile import Goal, UserFinancialProfile
from wealth_advisor.domain.value_objects import Weight
from wealth_advisor.engine.risk_factors import HorizonFactor, RiskFactor


def with_horizon(profile: UserFinancialProfile, years: float) -> UserFinancialProfile:
    """Return a copy of the profile with a different horizon (everything else the same)."""
    new_goal = Goal(
        amount_inr=profile.goal.amount_inr,
        horizon_years=years,
        risk_preference=profile.goal.risk_preference,
    )
    return profile.with_updates(goal=new_goal)


# ---------- The abstract class ----------


def test_a_plain_risk_factor_cannot_be_created() -> None:
    with pytest.raises(TypeError):
        RiskFactor()  # type: ignore[abstract]  # on purpose: it is abstract


def test_a_factor_without_score_cannot_be_created() -> None:
    class ForgotScore(RiskFactor):  # a factor that forgot to write score()
        name = "broken"
        weight = Weight(0.10)

    with pytest.raises(TypeError):
        ForgotScore()  # type: ignore[abstract]  # on purpose: score() is missing


# ---------- HorizonFactor ----------


def test_horizon_name_and_weight() -> None:
    factor = HorizonFactor()

    assert factor.name == "investment horizon"
    assert factor.weight == Weight(0.30)


def test_priyas_5_years_score_4(priya: UserFinancialProfile) -> None:
    # 1 + 9 x 5 / 15 = 1 + 3 = 4. This matches the design's example for Priya.
    assert HorizonFactor().score(priya) == 4.0


@pytest.mark.parametrize(
    ("years", "expected"),
    [
        (15, 10.0),  # 15 years: top score
        (30, 10.0),  # more than 15 years: still the top score
        (10, 7.0),  # 1 + 9 x 10 / 15 = 7
        (0.5, 1.3),  # six months: almost the lowest score
    ],
)
def test_horizon_scores(priya: UserFinancialProfile, years: float, expected: float) -> None:
    score = HorizonFactor().score(with_horizon(priya, years))

    assert score == pytest.approx(expected)


@pytest.mark.parametrize("years", [0.1, 1, 3, 5, 8, 15, 25, 50])
def test_horizon_score_is_always_between_1_and_10(
    priya: UserFinancialProfile, years: float
) -> None:
    score = HorizonFactor().score(with_horizon(priya, years))

    assert 1 <= score <= 10


def test_longer_horizon_gives_a_higher_score(priya: UserFinancialProfile) -> None:
    factor = HorizonFactor()

    two_years = factor.score(with_horizon(priya, 2))
    five_years = factor.score(with_horizon(priya, 5))
    ten_years = factor.score(with_horizon(priya, 10))

    assert two_years < five_years < ten_years
