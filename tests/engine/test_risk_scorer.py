"""Tests for RiskScorer: Priya's full answer, the cut-offs, the bands and property tests."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from wealth_advisor.domain.enums import AssetClass, RiskCategory, RiskPreference
from wealth_advisor.domain.profile import Goal, UserFinancialProfile
from wealth_advisor.domain.value_objects import AllocationBand, Weight
from wealth_advisor.engine.risk_factors import HorizonFactor
from wealth_advisor.engine.risk_scorer import BANDS, RiskScorer, category_for

# ---------- Priya: the moment her facts become her answer ----------


def test_priya_scores_3_7(priya: UserFinancialProfile) -> None:
    # 0.30x4 + 0.25x2 + 0.20x5 + 0.15x4 + 0.10x4 = 3.7
    assert RiskScorer().assess(priya).score == pytest.approx(3.7)


def test_priya_is_conservative_with_15_to_30_percent_equity(priya: UserFinancialProfile) -> None:
    result = RiskScorer().assess(priya)

    assert result.category is RiskCategory.CONSERVATIVE
    assert result.band == AllocationBand(Weight(0.15), Weight(0.30))


def test_breakdown_shows_how_priyas_score_was_reached(priya: UserFinancialProfile) -> None:
    breakdown = dict(RiskScorer().assess(priya).breakdown)

    assert breakdown == pytest.approx(
        {
            "investment horizon": 4.0,
            "stated risk preference": 2.0,
            "savings and income stability": 5.0,
            "existing investments": 4.0,
            "emergency fund": 4.0,
        }
    )


def test_a_very_different_investor_is_aggressive() -> None:
    # Rahul: says "high", 15 years, saves 40% from a steady job,
    # holds shares + FD + gold, keeps 12 months aside. Scores: 10, 9, 9, 10, 10.
    rahul = UserFinancialProfile(
        goal=Goal(amount_inr=200_000, horizon_years=15, risk_preference=RiskPreference.HIGH),
        monthly_savings_rate=0.40,
        income_is_stable=True,
        existing_investments=(AssetClass.EQUITY, AssetClass.DEBT, AssetClass.COMMODITY),
        emergency_fund_months=12,
    )

    result = RiskScorer().assess(rahul)

    assert result.score == pytest.approx(9.55)
    assert result.category is RiskCategory.AGGRESSIVE


# ---------- Cut-offs and bands ----------


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (1.0, RiskCategory.CONSERVATIVE),
        (3.99, RiskCategory.CONSERVATIVE),
        (4.0, RiskCategory.MODERATE),  # exactly 4 is already moderate
        (7.0, RiskCategory.MODERATE),  # exactly 7 is still moderate
        (7.01, RiskCategory.AGGRESSIVE),
        (10.0, RiskCategory.AGGRESSIVE),
    ],
)
def test_cut_offs(score: float, expected: RiskCategory) -> None:
    assert category_for(score) is expected


def test_bands_for_each_category() -> None:
    assert BANDS[RiskCategory.CONSERVATIVE] == AllocationBand(Weight(0.15), Weight(0.30))
    assert BANDS[RiskCategory.MODERATE] == AllocationBand(Weight(0.40), Weight(0.60))
    assert BANDS[RiskCategory.AGGRESSIVE] == AllocationBand(Weight(0.70), Weight(0.85))


def test_band_with_min_above_max_is_rejected() -> None:
    with pytest.raises(ValueError):
        AllocationBand(Weight(0.60), Weight(0.40))


def test_weights_that_do_not_add_up_to_100_percent_are_rejected() -> None:
    with pytest.raises(ValueError):
        RiskScorer([HorizonFactor()])  # only 30%: the other 70% is missing


# ---------- Property tests (Hypothesis): rules that must hold for ANY investor ----------


@st.composite
def any_profile(draw: st.DrawFn) -> UserFinancialProfile:
    """Build a random but valid investor profile."""
    goal = Goal(
        amount_inr=draw(st.integers(min_value=1, max_value=10_000_000)),
        horizon_years=draw(st.floats(min_value=0.1, max_value=50)),
        risk_preference=draw(st.sampled_from(RiskPreference)),
    )
    return UserFinancialProfile(
        goal=goal,
        monthly_savings_rate=draw(st.floats(min_value=0, max_value=1)),
        income_is_stable=draw(st.booleans()),
        existing_investments=tuple(draw(st.lists(st.sampled_from(AssetClass), max_size=6))),
        emergency_fund_months=draw(st.floats(min_value=0, max_value=60)),
    )


@given(profile=any_profile())
def test_score_is_always_between_1_and_10(profile: UserFinancialProfile) -> None:
    score = RiskScorer().assess(profile).score

    assert 1 <= score <= 10


@given(profile=any_profile(), extra_years=st.floats(min_value=0, max_value=50))
def test_longer_horizon_never_lowers_the_score(
    profile: UserFinancialProfile, extra_years: float
) -> None:
    longer_years = min(profile.goal.horizon_years + extra_years, 50)
    longer = profile.with_updates(
        goal=Goal(
            amount_inr=profile.goal.amount_inr,
            horizon_years=longer_years,
            risk_preference=profile.goal.risk_preference,
        )
    )

    scorer = RiskScorer()
    assert scorer.assess(longer).score >= scorer.assess(profile).score
