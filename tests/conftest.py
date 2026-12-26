"""Shared test data. pytest loads this file automatically before running any test.

A fixture is a function that builds test data. A test asks for it by name in its
arguments (e.g. `def test_x(priya)`), and pytest builds a fresh copy for that test.
"""

import pytest

from wealth_advisor.domain.enums import AssetClass, RiskPreference
from wealth_advisor.domain.profile import Goal, UserFinancialProfile


@pytest.fixture
def priya_goal() -> Goal:
    """Priya says: "I have ₹50,000 to invest and want low-risk returns over 5 years." """
    return Goal(amount_inr=50_000, horizon_years=5, risk_preference=RiskPreference.LOW)


@pytest.fixture
def priya(priya_goal: Goal) -> UserFinancialProfile:
    """Priya's full profile. The last three facts are our chosen example values."""
    return UserFinancialProfile(
        goal=priya_goal,
        monthly_savings_rate=0.20,  # saves 20% of her salary
        income_is_stable=True,  # steady job
        existing_investments=(AssetClass.DEBT,),  # one FD
        emergency_fund_months=4,  # 4 months of expenses kept aside
    )
