"""Tests for the RiskFactor abstract class and HorizonFactor."""

import pytest

from wealth_advisor.domain.enums import AssetClass, RiskPreference
from wealth_advisor.domain.profile import Goal, UserFinancialProfile
from wealth_advisor.domain.value_objects import Weight
from wealth_advisor.engine.risk_factors import (
    DiversificationFactor,
    HorizonFactor,
    LiquidityFactor,
    PreferenceFactor,
    RiskFactor,
    SavingsFactor,
)


def with_horizon(profile: UserFinancialProfile, years: float) -> UserFinancialProfile:
    """Return a copy of the profile with a different horizon (everything else the same)."""
    new_goal = Goal(
        amount_inr=profile.goal.amount_inr,
        horizon_years=years,
        risk_preference=profile.goal.risk_preference,
    )
    return profile.with_updates(goal=new_goal)


def with_preference(
    profile: UserFinancialProfile, preference: RiskPreference
) -> UserFinancialProfile:
    """Return a copy of the profile with a different stated risk preference."""
    new_goal = Goal(
        amount_inr=profile.goal.amount_inr,
        horizon_years=profile.goal.horizon_years,
        risk_preference=preference,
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


# ---------- Priya: every factor gives the score from the design ----------


@pytest.mark.parametrize(
    ("factor", "expected"),
    [
        (HorizonFactor(), 4.0),  # 5 years
        (PreferenceFactor(), 2.0),  # says "low"
        (SavingsFactor(), 5.0),  # saves 20%, steady job
        (DiversificationFactor(), 4.0),  # one FD = one kind
        (LiquidityFactor(), 4.0),  # 4 months aside
    ],
)
def test_priyas_score_for_each_factor(
    priya: UserFinancialProfile, factor: RiskFactor, expected: float
) -> None:
    assert factor.score(priya) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("factor", "name", "weight"),
    [
        (PreferenceFactor(), "stated risk preference", 0.25),
        (SavingsFactor(), "savings and income stability", 0.20),
        (DiversificationFactor(), "existing investments", 0.15),
        (LiquidityFactor(), "emergency fund", 0.10),
    ],
)
def test_names_and_weights(factor: RiskFactor, name: str, weight: float) -> None:
    assert factor.name == name
    assert factor.weight == Weight(weight)


# ---------- PreferenceFactor ----------


@pytest.mark.parametrize(
    ("preference", "expected"),
    [(RiskPreference.LOW, 2), (RiskPreference.MEDIUM, 5.5), (RiskPreference.HIGH, 9)],
)
def test_preference_scores(
    priya: UserFinancialProfile, preference: RiskPreference, expected: float
) -> None:
    assert PreferenceFactor().score(with_preference(priya, preference)) == expected


# ---------- SavingsFactor ----------


@pytest.mark.parametrize(
    ("savings_rate", "expected"),
    [
        (0.0, 1.0),  # saves nothing
        (0.10, 3.0),  # 1 + 0.2 x 10
        (0.30, 7.0),  # 1 + 0.2 x 30
        (0.45, 10.0),  # top score
        (0.80, 10.0),  # more than 45%: still the top score
    ],
)
def test_savings_scores_with_steady_job(
    priya: UserFinancialProfile, savings_rate: float, expected: float
) -> None:
    profile = priya.with_updates(monthly_savings_rate=savings_rate)

    assert SavingsFactor().score(profile) == pytest.approx(expected)


def test_unsteady_income_takes_2_points_off(priya: UserFinancialProfile) -> None:
    freelancer = priya.with_updates(income_is_stable=False)  # saves 20%, irregular income

    assert SavingsFactor().score(freelancer) == pytest.approx(3.0)  # 5 - 2


def test_savings_score_never_goes_below_1(priya: UserFinancialProfile) -> None:
    struggling = priya.with_updates(monthly_savings_rate=0.0, income_is_stable=False)

    assert SavingsFactor().score(struggling) == 1.0  # 1 - 2 would be -1, so it stays at 1


# ---------- DiversificationFactor ----------


@pytest.mark.parametrize(
    ("investments", "expected"),
    [
        ((), 1),  # nothing yet
        ((AssetClass.DEBT, AssetClass.EQUITY), 7),  # FD + shares: two kinds
        ((AssetClass.DEBT, AssetClass.EQUITY, AssetClass.COMMODITY), 10),  # three kinds
        (tuple(AssetClass), 10),  # all four kinds: still the top score
    ],
)
def test_diversification_scores(
    priya: UserFinancialProfile, investments: tuple[AssetClass, ...], expected: float
) -> None:
    profile = priya.with_updates(existing_investments=investments)

    assert DiversificationFactor().score(profile) == expected


def test_two_fds_count_as_one_kind(priya: UserFinancialProfile) -> None:
    two_fds = priya.with_updates(existing_investments=(AssetClass.DEBT, AssetClass.DEBT))

    assert DiversificationFactor().score(two_fds) == 4  # same as one FD


# ---------- LiquidityFactor ----------


@pytest.mark.parametrize(
    ("months", "expected"),
    [
        (0, 1.0),  # no emergency fund
        (8, 7.0),  # 1 + 9 x 8 / 12
        (12, 10.0),  # top score
        (24, 10.0),  # more than 12 months: still the top score
    ],
)
def test_liquidity_scores(priya: UserFinancialProfile, months: float, expected: float) -> None:
    profile = priya.with_updates(emergency_fund_months=months)

    assert LiquidityFactor().score(profile) == pytest.approx(expected)
