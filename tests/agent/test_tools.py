"""Tests for the agent's tools, called directly (no LLM), on the in-memory repository."""

from datetime import date
from typing import Any

import pytest
from langchain_core.tools import BaseTool
from pydantic import ValidationError

from wealth_advisor.agent.tools import build_tools
from wealth_advisor.data.repository import FundMetrics, InMemoryFundRepository, Scheme
from wealth_advisor.domain.enums import AssetClass

TODAY = date(2027, 1, 2)

UTI_NIFTY = Scheme(
    "120716", "UTI Nifty 50 Index Fund - Direct Plan - Growth", AssetClass.EQUITY,
    "mfapi.in", date(2027, 1, 2),
    ter=0.0022, ter_source="AMFI TER disclosure", ter_as_of=date(2026, 12, 31),
)  # fmt: skip
# No TER saved for this one, to test that case.
HDFC_SENSEX = Scheme(
    "119065", "HDFC BSE Sensex Index Fund - Direct Plan", AssetClass.EQUITY,
    "mfapi.in", date(2027, 1, 2),
)  # fmt: skip
EDELWEISS_LIQUID = Scheme(
    "140196", "Edelweiss Liquid Fund - Direct Plan - Growth", AssetClass.DEBT,
    "mfapi.in", date(2027, 1, 2),
    ter=0.001, ter_source="AMFI TER disclosure", ter_as_of=date(2026, 12, 31),
)  # fmt: skip
UTI_METRICS = FundMetrics(
    scheme_code="120716", as_of=date(2026, 12, 24), period_start=date(2023, 12, 26),
    cagr=0.066412, volatility=0.134721, max_drawdown=0.155093, sharpe=0.1042,
    risk_free_rate=0.06, source="mfapi.in",
)  # fmt: skip

# Priya's facts, as the LLM would pass them to compute_risk_score.
PRIYA = {
    "amount_inr": 50_000,
    "horizon_years": 5,
    "risk_preference": "low",
    "monthly_savings_rate": 0.20,
    "income_is_stable": True,
    "existing_investments": ["debt"],
    "emergency_fund_months": 4,
}


@pytest.fixture
def tools() -> dict[str, BaseTool]:
    repo = InMemoryFundRepository()
    for scheme in (UTI_NIFTY, HDFC_SENSEX, EDELWEISS_LIQUID):
        repo.save_scheme(scheme)
    repo.save_metrics(UTI_METRICS)
    return {t.name: t for t in build_tools(repo, today=lambda: TODAY)}


def _call(tools: dict[str, BaseTool], name: str, **args: Any) -> dict[str, Any]:
    result: dict[str, Any] = tools[name].invoke(args)
    return result


# ---------- what the LLM is shown ----------


def test_there_are_three_tools_with_descriptions(tools: dict[str, BaseTool]) -> None:
    assert set(tools) == {"search_funds", "get_fund_metrics", "compute_risk_score"}
    assert all(t.description for t in tools.values())
    assert "never estimate a risk score yourself" in tools["compute_risk_score"].description


def test_the_llm_sees_each_argument_with_its_meaning(tools: dict[str, BaseTool]) -> None:
    args = tools["search_funds"].args

    assert args["asset_class"]["enum"] == ["equity", "debt"]  # only these two are allowed
    assert "Nifty 50" in args["asset_class"]["description"]
    assert set(tools["compute_risk_score"].args) == set(PRIYA)


# ---------- search_funds ----------


def test_search_lists_one_asset_class_with_fees_and_citations(
    tools: dict[str, BaseTool],
) -> None:
    result = _call(tools, "search_funds", asset_class="equity")

    assert result["total_matches"] == 2
    uti = next(f for f in result["funds"] if f["scheme_code"] == "120716")
    assert uti["ter_pct"] == 0.22  # 0.0022 as a percentage
    assert [c["id"] for c in uti["citations"]] == [
        "scheme:120716:2027-01-02",  # the name, from mfapi.in
        "ter:120716:2026-12-31",  # the fee, from AMFI
    ]


def test_a_fund_without_a_ter_has_no_fee_and_no_fee_citation(
    tools: dict[str, BaseTool],
) -> None:
    result = _call(tools, "search_funds", asset_class="equity", name_contains="sensex")

    [hdfc] = result["funds"]
    assert hdfc["ter_pct"] is None
    assert [c["id"] for c in hdfc["citations"]] == ["scheme:119065:2027-01-02"]


def test_search_by_name_ignores_upper_and_lower_case(tools: dict[str, BaseTool]) -> None:
    result = _call(tools, "search_funds", asset_class="debt", name_contains="LIQUID")

    assert [f["scheme_code"] for f in result["funds"]] == ["140196"]


def test_search_limit_cuts_the_list_but_reports_the_total(tools: dict[str, BaseTool]) -> None:
    result = _call(tools, "search_funds", asset_class="equity", limit=1)

    assert len(result["funds"]) == 1
    assert result["total_matches"] == 2


def test_a_bad_limit_comes_back_as_an_error_message(tools: dict[str, BaseTool]) -> None:
    assert _call(tools, "search_funds", asset_class="debt", limit=500) == {
        "error": "limit must be between 1 and 50, got 500"
    }


def test_an_asset_class_outside_the_list_is_refused(tools: dict[str, BaseTool]) -> None:
    with pytest.raises(ValidationError):
        _call(tools, "search_funds", asset_class="gold")


# ---------- get_fund_metrics ----------


def test_metrics_come_as_rounded_percentages_with_a_citation(
    tools: dict[str, BaseTool],
) -> None:
    result = _call(tools, "get_fund_metrics", scheme_code="120716")

    assert result == {
        "scheme_code": "120716",
        "period_start": "2023-12-26",
        "period_end": "2026-12-24",
        "cagr_pct": 6.64,
        "volatility_pct": 13.47,
        "max_drawdown_pct": 15.51,
        "sharpe": 0.1,
        "risk_free_rate_pct": 6.0,
        "citations": [
            {
                "id": "metrics:120716:2026-12-24",
                "source": "3-year metrics computed from mfapi.in NAVs",
                "record_id": "120716",
                "as_of": "2026-12-24",
            }
        ],
    }


def test_a_fund_without_metrics_comes_back_as_an_error_message(
    tools: dict[str, BaseTool],
) -> None:
    assert _call(tools, "get_fund_metrics", scheme_code="140196") == {
        "error": "No 3-year metrics for scheme '140196'"
    }


# ---------- compute_risk_score ----------


def test_priya_gets_3_7_conservative_with_15_to_30_percent_equity(
    tools: dict[str, BaseTool],
) -> None:
    result = _call(tools, "compute_risk_score", **PRIYA)

    assert result["score"] == 3.7
    assert result["category"] == "conservative"
    assert (result["equity_min_pct"], result["equity_max_pct"]) == (15.0, 30.0)
    assert list(result["factor_scores"].values()) == [4.0, 2.0, 5.0, 4.0, 4.0]
    assert result["citations"][0]["id"] == "risk:risk-score:2027-01-02"


def test_impossible_investor_details_come_back_as_an_error_message(
    tools: dict[str, BaseTool],
) -> None:
    result = _call(tools, "compute_risk_score", **{**PRIYA, "monthly_savings_rate": 1.5})

    assert result["error"].startswith("Invalid investor details: monthly_savings_rate:")
