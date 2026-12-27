"""Shared test data. pytest loads this file automatically before running any test.

A fixture is a function that builds test data. A test asks for it by name in its
arguments (e.g. `def test_x(priya)`), and pytest builds a fresh copy for that test.
"""

import csv
from datetime import date
from pathlib import Path

import pytest

from wealth_advisor.domain.enums import AssetClass, RiskPreference
from wealth_advisor.domain.portfolio import Holding, Instrument, Portfolio
from wealth_advisor.domain.profile import Goal, UserFinancialProfile
from wealth_advisor.domain.value_objects import NavPoint

FIXTURES_DIR = Path(__file__).parent / "fixtures"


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


@pytest.fixture
def index_fund() -> Instrument:
    """A made-up equity index fund, used as example data."""
    return Instrument(
        instrument_id="100001", name="Example Nifty 50 Index Fund", asset_class=AssetClass.EQUITY
    )


@pytest.fixture
def debt_fund() -> Instrument:
    """A made-up short-term debt fund, used as example data."""
    return Instrument(
        instrument_id="100002", name="Example Short Term Debt Fund", asset_class=AssetClass.DEBT
    )


@pytest.fixture
def priya_example_portfolio(index_fund: Instrument, debt_fund: Instrument) -> Portfolio:
    """An example of Priya's ₹50,000 after investing: ₹10,000 equity + ₹40,000 debt.

    This 20/80 split is only test data. The real split is worked out by the allocator (US-4).
    """
    return Portfolio(
        [
            Holding(instrument=index_fund, value_inr=10_000),
            Holding(instrument=debt_fund, value_inr=40_000),
        ]
    )


@pytest.fixture
def sample_nav() -> list[NavPoint]:
    """13 month-end NAVs of a made-up fund, read from tests/fixtures/sample_fund_nav.csv.

    It rises from ₹100 to a high of ₹110, falls to ₹99 (a 10% drop), then
    recovers to ₹112. Open the CSV in Excel to check the metrics by hand.
    """
    with (FIXTURES_DIR / "sample_fund_nav.csv").open(encoding="utf-8") as file:
        return [
            NavPoint(nav_date=date.fromisoformat(row["date"]), nav=float(row["nav"]))
            for row in csv.DictReader(file)
        ]
