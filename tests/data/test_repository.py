"""The same tests, run on BOTH repositories: in memory, and on a real SQL database.

`repo` is a parametrized fixture: pytest runs every test below twice, once with
InMemoryFundRepository and once with SqlFundRepository. If both pass, the two are
proven to behave the same, so tests and demos can use the fast in-memory one.

The SQL one runs on SQLite here (a database in one file), so CI needs no Docker.
"""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, event

from wealth_advisor.data.models import Base
from wealth_advisor.data.nav_source import NavRecord
from wealth_advisor.data.repository import (
    FundMetrics,
    FundRepository,
    InMemoryFundRepository,
    Scheme,
    UnknownSchemeError,
)
from wealth_advisor.data.sql_repository import SqlFundRepository
from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.portfolio import Instrument

# SQLite stores Numeric values as plain decimals and warns about it. Postgres stores them exactly.
pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite.*Decimal:sqlalchemy.exc.SAWarning")

INDEX_FUND = Scheme(
    "120716", "UTI Nifty 50 Index Fund", AssetClass.EQUITY, "AMFI", date(2026, 12, 27)
)
DEBT_FUND = Scheme(
    "100002", "Example Short Term Debt Fund", AssetClass.DEBT, "AMFI", date(2026, 12, 27)
)


def nav(day: int, value: str, scheme_code: str = "120716") -> NavRecord:
    """A NAV of the index fund on a day in December 2026: nav(24, "178.0805")."""
    return NavRecord(scheme_code, date(2026, 12, day), Decimal(value), "mfapi.in")


def metrics(as_of_day: int, cagr: float = 0.12) -> FundMetrics:
    return FundMetrics(
        scheme_code="120716",
        as_of=date(2026, 12, as_of_day),
        period_start=date(2023, 12, as_of_day),
        cagr=cagr,
        volatility=0.13,
        max_drawdown=0.15,
        sharpe=0.46,
        risk_free_rate=0.06,
        source="mfapi.in",
    )


def sqlite_engine(tmp_path: Path) -> Engine:
    """A fresh SQLite database file with our three tables in it."""
    engine = create_engine(f"sqlite:///{tmp_path / 'repo.db'}")

    @event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.execute("PRAGMA foreign_keys = ON")  # SQLite needs this switched on

    Base.metadata.create_all(engine)
    return engine


@pytest.fixture(params=["in_memory", "sql"])
def repo(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[FundRepository]:
    """Each test runs twice: once per repository."""
    if request.param == "in_memory":
        yield InMemoryFundRepository()
    else:
        engine = sqlite_engine(tmp_path)
        yield SqlFundRepository(engine)
        engine.dispose()


# ---------- Schemes ----------


def test_a_saved_scheme_can_be_listed(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)

    assert repo.list_schemes() == [INDEX_FUND]


def test_schemes_are_listed_by_code_and_can_be_filtered(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)
    repo.save_scheme(DEBT_FUND)

    assert repo.list_schemes() == [DEBT_FUND, INDEX_FUND]  # "100002" before "120716"
    assert repo.list_schemes(AssetClass.EQUITY) == [INDEX_FUND]
    assert repo.list_schemes(AssetClass.COMMODITY) == []


def test_saving_a_scheme_again_updates_it(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)
    renamed = Scheme("120716", "New Name", AssetClass.EQUITY, "AMFI", date(2026, 12, 28))

    repo.save_scheme(renamed)

    assert repo.list_schemes() == [renamed]  # replaced, not added twice


def test_a_scheme_becomes_the_domains_instrument() -> None:
    assert INDEX_FUND.to_instrument() == Instrument(
        instrument_id="120716", name="UTI Nifty 50 Index Fund", asset_class=AssetClass.EQUITY
    )


def test_a_schemes_ter_is_saved_with_its_source_and_date(repo: FundRepository) -> None:
    with_ter = Scheme(
        "120716",
        "UTI Nifty 50 Index Fund",
        AssetClass.EQUITY,
        "mfapi.in",
        date(2027, 1, 2),
        ter=0.0022,
        ter_source="AMFI TER disclosure",
        ter_as_of=date(2026, 12, 31),
    )

    repo.save_scheme(with_ter)

    assert repo.list_schemes() == [with_ter]  # TER, source and date all come back


@pytest.mark.parametrize("bad_ter", [0.0, -0.001, 0.15])  # 0%, below 0, and 15% (impossible)
def test_an_impossible_ter_is_refused(bad_ter: float) -> None:
    with pytest.raises(ValueError, match="TER must be"):
        Scheme(
            "1",
            "X",
            AssetClass.DEBT,
            "mfapi.in",
            date(2027, 1, 2),
            ter=bad_ter,
            ter_source="AMFI",
            ter_as_of=date(2026, 12, 31),
        )


def test_a_ter_without_its_source_is_refused() -> None:
    with pytest.raises(ValueError, match="source and date"):
        Scheme("1", "X", AssetClass.DEBT, "mfapi.in", date(2027, 1, 2), ter=0.0022)


# ---------- NAVs ----------


def test_saved_navs_come_back_oldest_first(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)

    saved = repo.save_navs([nav(24, "178.0805"), nav(22, "179.384")])
    saved += repo.save_navs([nav(23, "179.8114")])  # saved later, but its date is in between

    assert saved == 3
    assert [r.nav_date.day for r in repo.get_navs("120716")] == [22, 23, 24]
    assert repo.get_navs("120716")[-1].nav == Decimal("178.0805")


def test_saving_the_same_navs_again_saves_nothing(repo: FundRepository) -> None:
    # The nightly refresh fetches the whole history every time; only new days count.
    repo.save_scheme(INDEX_FUND)
    repo.save_navs([nav(22, "179.384"), nav(23, "179.8114")])

    saved = repo.save_navs([nav(22, "179.384"), nav(23, "179.8114"), nav(24, "178.0805")])

    assert saved == 1  # only 24 Dec is new
    assert len(repo.get_navs("120716")) == 3


def test_a_corrected_nav_replaces_the_old_one(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)
    repo.save_navs([nav(24, "178.0805")])

    saved = repo.save_navs([nav(24, "178.1000")])  # AMFI corrected the NAV

    assert saved == 1
    assert [r.nav for r in repo.get_navs("120716")] == [Decimal("178.1000")]


def test_navs_for_an_unknown_scheme_are_refused(repo: FundRepository) -> None:
    with pytest.raises(UnknownSchemeError, match="120716"):
        repo.save_navs([nav(24, "178.0805")])


def test_nothing_is_saved_if_one_scheme_is_unknown(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)

    with pytest.raises(UnknownSchemeError):
        repo.save_navs([nav(24, "178.0805"), nav(24, "10.5", scheme_code="999999")])

    assert repo.get_navs("120716") == []  # all or nothing


def test_a_fund_with_no_navs_gives_an_empty_list(repo: FundRepository) -> None:
    assert repo.get_navs("120716") == []


# ---------- Metrics ----------


def test_latest_metrics_are_the_newest(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)
    repo.save_metrics(metrics(as_of_day=24, cagr=0.12))
    repo.save_metrics(metrics(as_of_day=26, cagr=0.13))
    repo.save_metrics(metrics(as_of_day=25, cagr=0.11))

    latest = repo.latest_metrics("120716")

    assert latest == metrics(as_of_day=26, cagr=0.13)


def test_metrics_for_the_same_date_are_replaced(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)
    repo.save_metrics(metrics(as_of_day=24, cagr=0.12))

    repo.save_metrics(metrics(as_of_day=24, cagr=0.15))  # worked out again for the same day

    assert repo.latest_metrics("120716") == metrics(as_of_day=24, cagr=0.15)


def test_a_fund_with_no_metrics_gives_none(repo: FundRepository) -> None:
    repo.save_scheme(INDEX_FUND)

    assert repo.latest_metrics("120716") is None


def test_metrics_for_an_unknown_scheme_are_refused(repo: FundRepository) -> None:
    with pytest.raises(UnknownSchemeError):
        repo.save_metrics(metrics(as_of_day=24))


# ---------- Only the SQL repository: data survives ----------


def test_sql_data_survives_a_new_repository(tmp_path: Path) -> None:
    # Like closing the app and opening it again: a NEW repository on the same database.
    engine = sqlite_engine(tmp_path)
    SqlFundRepository(engine).save_scheme(INDEX_FUND)

    assert SqlFundRepository(engine).list_schemes() == [INDEX_FUND]
    engine.dispose()
