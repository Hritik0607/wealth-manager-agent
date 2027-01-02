"""Tests for reading `data/universe.csv` and `data/risk_free_rate.csv`."""

from datetime import date
from pathlib import Path

import pytest

from wealth_advisor.data.universe import (
    RiskFreeRate,
    UniverseFileError,
    load_risk_free_rate,
    load_universe,
)
from wealth_advisor.domain.enums import AssetClass

DATA = Path(__file__).parents[2] / "data"
HEADER = "scheme_code,name,asset_class,category,source,as_of,ter_percent,ter_source,ter_as_of\n"
GOOD_ROW = "120716,UTI Nifty 50,equity,Index,mfapi.in,2027-01-02,0.22,AMFI TER,2026-12-31\n"


def _write(tmp_path: Path, text: str, name: str = "universe.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# ---------- the real files in data/ ----------


def test_the_real_universe_file_loads() -> None:
    schemes = load_universe(DATA / "universe.csv")

    by_class = {c: [s for s in schemes if s.asset_class is c] for c in AssetClass}
    assert len(schemes) == 74
    assert len(by_class[AssetClass.EQUITY]) == 21
    assert len(by_class[AssetClass.DEBT]) == 53
    assert all(s.ter is not None and s.ter_source for s in schemes)  # every fund has a fee


def test_the_real_risk_free_rate_is_the_repo_rate() -> None:
    assert load_risk_free_rate(DATA / "risk_free_rate.csv") == RiskFreeRate(
        rate=0.06,
        name="RBI Policy Repo Rate",
        source="rbi.org.in, Current Rates > Policy Rates",
        as_of=date(2027, 1, 2),
    )


# ---------- how a row is read ----------


def test_the_ter_is_turned_from_percent_into_a_fraction(tmp_path: Path) -> None:
    [scheme] = load_universe(_write(tmp_path, HEADER + GOOD_ROW))

    assert scheme.ter == pytest.approx(0.0022)  # 0.22% in the file
    assert scheme.ter_as_of == date(2026, 12, 31)
    assert scheme.asset_class is AssetClass.EQUITY


@pytest.mark.parametrize(
    ("bad_row", "reason"),
    [
        (GOOD_ROW.replace("equity", "gold"), "'gold' is not a valid AssetClass"),
        (GOOD_ROW.replace("0.22", "15.08"), "TER must be above 0 and at most 2.5%"),
        (GOOD_ROW.replace("2026-12-31", "31-12-2026"), "Invalid isoformat"),
    ],
)
def test_a_bad_row_is_refused_with_its_line_number(
    tmp_path: Path, bad_row: str, reason: str
) -> None:
    path = _write(tmp_path, HEADER + GOOD_ROW.replace("120716", "1") + bad_row)

    with pytest.raises(UniverseFileError, match=r"universe\.csv line 3: ") as error:
        load_universe(path)
    assert reason in str(error.value)


def test_a_fund_listed_twice_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UniverseFileError, match="line 3: 120716 is listed twice"):
        load_universe(_write(tmp_path, HEADER + GOOD_ROW + GOOD_ROW))


def test_an_empty_universe_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UniverseFileError, match="has no funds"):
        load_universe(_write(tmp_path, HEADER))


# ---------- the safe rate ----------

RATE_HEADER = "rate_percent,name,source,as_of\n"
RATE_ROW = "6.00,RBI Policy Repo Rate,rbi.org.in,2027-01-02\n"


def test_a_rate_of_60_percent_is_refused_as_a_typo(tmp_path: Path) -> None:
    path = _write(tmp_path, RATE_HEADER + RATE_ROW.replace("6.00", "60"), "rate.csv")

    with pytest.raises(UniverseFileError, match=r"between 0% and 20%, got 60\.00%"):
        load_risk_free_rate(path)


@pytest.mark.parametrize("rows", ["", RATE_ROW + RATE_ROW])
def test_the_rate_file_needs_exactly_one_rate(tmp_path: Path, rows: str) -> None:
    with pytest.raises(UniverseFileError, match="exactly one rate"):
        load_risk_free_rate(_write(tmp_path, RATE_HEADER + rows, "rate.csv"))
