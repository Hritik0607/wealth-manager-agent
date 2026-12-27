"""Tests for the Allocator: band -> bucket split -> best funds -> equal shares under a cap."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.portfolio import Instrument
from wealth_advisor.domain.value_objects import AllocationBand, Weight
from wealth_advisor.engine.allocator import AllocationLine, Allocator, FundCandidate

# Priya's band (Conservative): 15% to 30% equity.
PRIYA_BAND = AllocationBand(Weight(0.15), Weight(0.30))


def fund(instrument_id: str, asset_class: AssetClass, sharpe: float) -> FundCandidate:
    """Short way to write a made-up fund with its Sharpe ratio."""
    instrument = Instrument(
        instrument_id=instrument_id, name=f"Example Fund {instrument_id}", asset_class=asset_class
    )
    return FundCandidate(instrument=instrument, sharpe=sharpe)


# Made-up funds for Priya: 3 equity, 3 debt and 1 gold fund.
PRIYA_CANDIDATES = [
    fund("E1", AssetClass.EQUITY, sharpe=0.9),
    fund("E2", AssetClass.EQUITY, sharpe=0.5),
    fund("E3", AssetClass.EQUITY, sharpe=0.7),
    fund("D1", AssetClass.DEBT, sharpe=1.2),
    fund("D2", AssetClass.DEBT, sharpe=0.3),
    fund("D3", AssetClass.DEBT, sharpe=1.5),
    fund("G1", AssetClass.COMMODITY, sharpe=2.0),  # best Sharpe of all, but not in the v0.1 plan
]


def shares(lines: tuple[AllocationLine, ...]) -> dict[str, float]:
    """{fund id: share} so results are easy to compare."""
    return {line.instrument.instrument_id: line.weight.value for line in lines}


# ---------- Priya's example ----------


def test_priyas_allocation() -> None:
    lines = Allocator().allocate(PRIYA_BAND, PRIYA_CANDIDATES)

    # Equity 22.5% -> best two equity funds (E1 0.9, E3 0.7) at 11.25% each.
    # Debt 77.5% -> best two debt funds (D3 1.5, D1 1.2) at 38.75% each, under the 40% cap.
    assert shares(lines) == pytest.approx({"E1": 0.1125, "E3": 0.1125, "D3": 0.3875, "D1": 0.3875})


def test_priyas_shares_add_up_to_100_percent() -> None:
    lines = Allocator().allocate(PRIYA_BAND, PRIYA_CANDIDATES)

    assert sum(line.weight.value for line in lines) == pytest.approx(1.0)


def test_gold_is_never_chosen_in_v01() -> None:
    # The commodity range is 0-0% in v0.1, so even the best Sharpe can't get it in.
    lines = Allocator().allocate(PRIYA_BAND, PRIYA_CANDIDATES)

    assert "G1" not in shares(lines)


def test_best_sharpe_comes_first() -> None:
    lines = Allocator().allocate(PRIYA_BAND, PRIYA_CANDIDATES)

    assert [line.instrument.instrument_id for line in lines] == ["E1", "E3", "D3", "D1"]


# ---------- The concentration cap ----------


def test_a_lower_cap_uses_more_funds() -> None:
    # Cap 30%: debt 77.5% / 30% = 2.6 -> 3 funds of 25.83% each.
    lines = Allocator(concentration_cap=Weight(0.30)).allocate(PRIYA_BAND, PRIYA_CANDIDATES)

    debt = {k: v for k, v in shares(lines).items() if k.startswith("D")}
    assert debt == pytest.approx({"D3": 0.2583, "D1": 0.2583, "D2": 0.2583}, abs=0.0001)


def test_too_few_funds_for_the_cap_is_refused() -> None:
    # Cap 20%: debt 77.5% needs 4 funds, but there are only 3.
    with pytest.raises(ValueError, match="needs 4 funds"):
        Allocator(concentration_cap=Weight(0.20)).allocate(PRIYA_BAND, PRIYA_CANDIDATES)


def test_one_fund_in_a_bucket_is_refused() -> None:
    # At least 2 funds per bucket, so the bucket never depends on a single fund.
    one_equity_fund = [
        fund("E1", AssetClass.EQUITY, sharpe=0.9),
        fund("D1", AssetClass.DEBT, sharpe=1.2),
        fund("D2", AssetClass.DEBT, sharpe=0.3),
    ]

    with pytest.raises(ValueError, match="needs 2 funds"):
        Allocator().allocate(PRIYA_BAND, one_equity_fund)


# ---------- Fair and repeatable ----------


def test_equal_sharpe_goes_to_the_smaller_scheme_code() -> None:
    candidates = [
        fund("E9", AssetClass.EQUITY, sharpe=0.8),
        fund("E5", AssetClass.EQUITY, sharpe=0.8),
        fund("E7", AssetClass.EQUITY, sharpe=0.8),
        fund("D1", AssetClass.DEBT, sharpe=1.0),
        fund("D2", AssetClass.DEBT, sharpe=1.0),
    ]

    lines = Allocator().allocate(PRIYA_BAND, candidates)

    assert {"E5", "E7"} <= shares(lines).keys()  # E5 and E7 win the tie, E9 does not
    assert "E9" not in shares(lines)


def test_same_fund_twice_is_refused() -> None:
    with pytest.raises(ValueError):
        Allocator().allocate(PRIYA_BAND, [*PRIYA_CANDIDATES, PRIYA_CANDIDATES[0]])


def test_a_zero_cap_is_refused() -> None:
    with pytest.raises(ValueError):
        Allocator(concentration_cap=Weight(0.0))


# ---------- Property test: true for ANY band, cap and fund list ----------


@st.composite
def any_band(draw: st.DrawFn) -> AllocationBand:
    low = draw(st.floats(min_value=0, max_value=1))
    high = draw(st.floats(min_value=low, max_value=1))
    return AllocationBand(Weight(low), Weight(high))


@st.composite
def any_candidates(draw: st.DrawFn) -> list[FundCandidate]:
    """12 equity, 12 debt and 3 gold funds with random Sharpe ratios.

    12 per bucket is always enough: the lowest cap tested is 10%, which needs at most 10.
    """
    sharpe = st.floats(min_value=-3, max_value=3)
    funds = [fund(f"E{i}", AssetClass.EQUITY, draw(sharpe)) for i in range(12)]
    funds += [fund(f"D{i}", AssetClass.DEBT, draw(sharpe)) for i in range(12)]
    funds += [fund(f"G{i}", AssetClass.COMMODITY, draw(sharpe)) for i in range(3)]
    return funds


@given(
    band=any_band(),
    cap=st.floats(min_value=0.10, max_value=1.0),
    candidates=any_candidates(),
)
def test_shares_add_up_to_100_and_no_fund_is_above_the_cap(
    band: AllocationBand, cap: float, candidates: list[FundCandidate]
) -> None:
    lines = Allocator(concentration_cap=Weight(cap)).allocate(band, candidates)

    assert sum(line.weight.value for line in lines) == pytest.approx(1.0)
    assert all(line.weight.value <= cap + 1e-9 for line in lines)
    assert all(
        line.instrument.asset_class in (AssetClass.EQUITY, AssetClass.DEBT) for line in lines
    )

    equity_lines = [line for line in lines if line.instrument.asset_class is AssetClass.EQUITY]
    equity = sum(line.weight.value for line in equity_lines)
    middle_of_band = (band.equity_min.value + band.equity_max.value) / 2
    assert equity == pytest.approx(middle_of_band)
