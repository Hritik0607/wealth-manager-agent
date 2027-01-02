"""The agent's tools: the only way the LLM can learn facts about funds and risk.

Think of a librarian with a locked reference desk. The LLM may not guess a number; it
must ask the desk, and every answer comes back with a slip saying where it came from:

    LLM asks:   get_fund_metrics("120716")
    desk says:  CAGR 6.64%, volatility 13.47%, ... + citation "metrics:120716:2026-12-24"

The desk has three counters (tools), each backed by code we already trust:

    search_funds       -> the fund repository (US-5): which funds exist, and their fees
    get_fund_metrics   -> the fund repository (US-5): a fund's 3-year report card
    compute_risk_score -> the risk engine (US-3): score, category and equity band

The tools only read and calculate. They never choose funds: that is the Allocator's job.
Numbers are returned as percentages rounded to 2 decimals (6.64, not 0.066412...), so the
LLM can repeat them exactly and the grounding check (US-7) can match them to a citation.
"""

from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, ValidationError

from wealth_advisor.data.repository import FundRepository, Scheme
from wealth_advisor.domain.enums import AssetClass, RiskPreference
from wealth_advisor.domain.profile import Goal, UserFinancialProfile
from wealth_advisor.domain.value_objects import Citation
from wealth_advisor.engine.risk_scorer import RiskScorer

RISK_ENGINE_SOURCE = "wealth-advisor risk engine (5 weighted factors, ADR 001)"
MAX_SEARCH_RESULTS = 50


class CitationOut(BaseModel):
    """A Citation as the LLM sees it, plus a short id to refer to it in the answer."""

    model_config = ConfigDict(frozen=True)

    id: str  # e.g. "metrics:120716:2026-12-24"
    source: str
    record_id: str
    as_of: date


def cite(kind: str, citation: Citation) -> CitationOut:
    """Example: cite("ter", Citation("AMFI TER disclosure", "120716", 31 Dec 2026))
    -> id "ter:120716:2026-12-31". The same fact always gets the same id.
    """
    return CitationOut(
        id=f"{kind}:{citation.record_id}:{citation.as_of.isoformat()}",
        source=citation.source,
        record_id=citation.record_id,
        as_of=citation.as_of,
    )


def _pct(fraction: float) -> float:
    """0.066412 -> 6.64 (percent, 2 decimals)."""
    return round(fraction * 100, 2)


def _error(message: str) -> dict[str, Any]:
    """A problem is returned as data, so the LLM can read it and try something else."""
    return {"error": message}


def _fund_summary(scheme: Scheme) -> dict[str, Any]:
    citations = [cite("scheme", Citation(scheme.source, scheme.scheme_code, scheme.as_of))]
    if scheme.ter is not None and scheme.ter_source and scheme.ter_as_of:
        citations.append(
            cite("ter", Citation(scheme.ter_source, scheme.scheme_code, scheme.ter_as_of))
        )
    return {
        "scheme_code": scheme.scheme_code,
        "name": scheme.name,
        "asset_class": scheme.asset_class.value,
        "ter_pct": None if scheme.ter is None else _pct(scheme.ter),
        "citations": [c.model_dump(mode="json") for c in citations],
    }


def build_tools(
    repository: FundRepository,
    scorer: RiskScorer | None = None,
    today: Callable[[], date] = date.today,
) -> list[BaseTool]:
    """The three tools, connected to a repository and a risk scorer.

    Tests pass an InMemoryFundRepository; the app passes the SQL one. `today` dates
    the risk-score citation (tests pass a fixed date).
    """
    risk_scorer = scorer or RiskScorer()

    @tool(parse_docstring=True)
    def search_funds(
        asset_class: Literal["equity", "debt"], name_contains: str = "", limit: int = 20
    ) -> dict[str, Any]:
        """List the funds we research in one asset class, with their yearly fee (TER).

        Use this to find fund names and scheme codes. It does not rank funds.

        Args:
            asset_class: "equity" (Nifty 50 / Sensex index funds) or "debt" (liquid and
                short-duration funds).
            name_contains: Optional words that must appear in the fund name, e.g. "nifty".
            limit: How many funds to return at most (1 to 50).
        """
        if not 1 <= limit <= MAX_SEARCH_RESULTS:
            return _error(f"limit must be between 1 and {MAX_SEARCH_RESULTS}, got {limit}")
        wanted = name_contains.strip().lower()
        matches = [
            scheme
            for scheme in repository.list_schemes(AssetClass(asset_class))
            if wanted in scheme.name.lower()
        ]
        return {
            "funds": [_fund_summary(scheme) for scheme in matches[:limit]],
            "total_matches": len(matches),
        }

    @tool(parse_docstring=True)
    def get_fund_metrics(scheme_code: str) -> dict[str, Any]:
        """Get one fund's 3-year report card: growth, ups and downs, worst fall, Sharpe.

        Args:
            scheme_code: The fund's AMFI scheme code, e.g. "120716" (from search_funds).
        """
        metrics = repository.latest_metrics(scheme_code)
        if metrics is None:
            return _error(f"No 3-year metrics for scheme {scheme_code!r}")
        citation = Citation(
            source=f"3-year metrics computed from {metrics.source} NAVs",
            record_id=scheme_code,
            as_of=metrics.as_of,
        )
        return {
            "scheme_code": scheme_code,
            "period_start": metrics.period_start.isoformat(),
            "period_end": metrics.as_of.isoformat(),
            "cagr_pct": _pct(metrics.cagr),  # average growth per year
            "volatility_pct": _pct(metrics.volatility),  # how much it jumps, per year
            "max_drawdown_pct": _pct(metrics.max_drawdown),  # worst fall from a high
            "sharpe": round(metrics.sharpe, 2),  # extra return per unit of ups and downs
            "risk_free_rate_pct": _pct(metrics.risk_free_rate),  # the safe rate Sharpe used
            "citations": [cite("metrics", citation).model_dump(mode="json")],
        }

    @tool(parse_docstring=True)
    def compute_risk_score(
        amount_inr: int,
        horizon_years: float,
        risk_preference: Literal["low", "medium", "high"],
        monthly_savings_rate: float,
        income_is_stable: bool,
        existing_investments: list[Literal["equity", "debt", "commodity", "alternative"]],
        emergency_fund_months: float,
    ) -> dict[str, Any]:
        """Work out the investor's risk score (1-10), risk category and allowed equity range.

        Always use this tool for risk: never estimate a risk score yourself.

        Args:
            amount_inr: Money to invest, in whole rupees, e.g. 50000.
            horizon_years: How many years the money can stay invested, e.g. 5.
            risk_preference: The risk the investor says they are comfortable with.
            monthly_savings_rate: Share of monthly income saved, from 0 to 1 (0.2 = 20%).
            income_is_stable: True if the investor has a steady income.
            existing_investments: Kinds of investments already held, e.g. ["debt"] for an FD.
            emergency_fund_months: Months of expenses kept aside for emergencies.
        """
        try:
            profile = UserFinancialProfile(
                goal=Goal(
                    amount_inr=amount_inr,
                    horizon_years=horizon_years,
                    risk_preference=RiskPreference(risk_preference),
                ),
                monthly_savings_rate=monthly_savings_rate,
                income_is_stable=income_is_stable,
                existing_investments=tuple(AssetClass(a) for a in existing_investments),
                emergency_fund_months=emergency_fund_months,
            )
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
            )
            return _error(f"Invalid investor details: {problems}")
        result = risk_scorer.assess(profile)
        citation = Citation(RISK_ENGINE_SOURCE, "risk-score", today())
        return {
            "score": round(result.score, 2),
            "category": result.category.value,
            "equity_min_pct": _pct(result.band.equity_min.value),
            "equity_max_pct": _pct(result.band.equity_max.value),
            "factor_scores": {name: round(score, 2) for name, score in result.breakdown},
            "citations": [cite("risk", citation).model_dump(mode="json")],
        }

    return [search_funds, get_fund_metrics, compute_risk_score]
