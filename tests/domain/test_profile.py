"""Tests for Goal and UserFinancialProfile, using Priya from tests/conftest.py."""

import pytest
from pydantic import ValidationError

from wealth_advisor.domain.enums import AssetClass, RiskPreference
from wealth_advisor.domain.profile import Goal, UserFinancialProfile

# ---------- Goal ----------


def test_priyas_goal_keeps_what_she_said(priya_goal: Goal) -> None:
    assert priya_goal.amount_inr == 50_000
    assert priya_goal.horizon_years == 5
    assert priya_goal.risk_preference is RiskPreference.LOW


def test_goal_reads_risk_preference_from_text() -> None:
    # The AI model (US-6) will send "low" as text; it must become RiskPreference.LOW.
    goal = Goal.model_validate({"amount_inr": 50_000, "horizon_years": 5, "risk_preference": "low"})

    assert goal.risk_preference is RiskPreference.LOW


@pytest.mark.parametrize(
    "bad_goal",
    [
        {"amount_inr": 0, "horizon_years": 5, "risk_preference": "low"},  # nothing to invest
        {"amount_inr": -50_000, "horizon_years": 5, "risk_preference": "low"},  # negative money
        {"amount_inr": 50_000, "horizon_years": 0, "risk_preference": "low"},  # no time at all
        {"amount_inr": 50_000, "horizon_years": 5, "risk_preference": "very low"},  # not a choice
    ],
)
def test_impossible_goal_is_rejected(bad_goal: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Goal.model_validate(bad_goal)


# ---------- UserFinancialProfile ----------


def test_priyas_profile_starts_at_version_1(priya: UserFinancialProfile) -> None:
    assert priya.version == 1
    assert priya.monthly_savings_rate == 0.20
    assert priya.existing_investments == (AssetClass.DEBT,)
    assert priya.emergency_fund_months == 4


def test_impossible_savings_rate_is_rejected(priya_goal: Goal) -> None:
    with pytest.raises(ValidationError):
        UserFinancialProfile(
            goal=priya_goal,
            monthly_savings_rate=1.5,  # saving 150% of income is impossible
            income_is_stable=True,
            emergency_fund_months=4,
        )


def test_misspelt_field_is_rejected(priya_goal: Goal) -> None:
    with pytest.raises(ValidationError):
        UserFinancialProfile.model_validate(
            {
                "goal": priya_goal,
                "monthly_savings_rate": 0.20,
                "income_is_stable": True,
                "emergency_fund_month": 4,  # typo: missing "s"
            }
        )


def test_profile_cannot_be_edited(priya: UserFinancialProfile) -> None:
    with pytest.raises(ValidationError):
        priya.emergency_fund_months = 12  # type: ignore[misc]  # on purpose: must fail


# ---------- Versioning ----------


def test_update_creates_version_2_and_keeps_version_1(priya: UserFinancialProfile) -> None:
    # Priya builds her emergency fund up from 4 to 6 months.
    updated = priya.with_updates(emergency_fund_months=6)

    assert updated.version == 2
    assert updated.emergency_fund_months == 6
    # The old profile is exactly as it was:
    assert priya.version == 1
    assert priya.emergency_fund_months == 4


def test_each_update_adds_one_to_the_version(priya: UserFinancialProfile) -> None:
    v3 = priya.with_updates(emergency_fund_months=6).with_updates(monthly_savings_rate=0.25)

    assert v3.version == 3
    assert v3.emergency_fund_months == 6
    assert v3.monthly_savings_rate == 0.25


def test_invalid_update_is_rejected(priya: UserFinancialProfile) -> None:
    with pytest.raises(ValidationError):
        priya.with_updates(monthly_savings_rate=1.5)


def test_version_cannot_be_set_by_hand(priya: UserFinancialProfile) -> None:
    with pytest.raises(ValueError):
        priya.with_updates(version=99)
