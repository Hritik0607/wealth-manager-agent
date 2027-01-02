"""Tests for the database tables and the first migration.

These use SQLite (a small database stored in one file), so they run anywhere,
including GitHub's CI, without Docker. The same tables were also checked by hand
on the real Postgres in Docker (see the T5.1 steps).
"""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from wealth_advisor.data.models import Base, NavHistoryRow, SchemeRow
from wealth_advisor.domain.enums import AssetClass

PROJECT_ROOT = Path(__file__).parents[2]

# SQLite stores Numeric values as plain decimals and warns about it. Postgres stores them
# exactly, so the warning doesn't apply to the real database.
pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite.*Decimal:sqlalchemy.exc.SAWarning")


@pytest.fixture
def migrated_engine(tmp_path: Path) -> Iterator[Engine]:
    """A fresh SQLite database file, built by running our Alembic migrations on it."""
    url = f"sqlite:///{tmp_path / 'test.db'}"
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")

    engine = create_engine(url)

    # SQLite ignores foreign keys unless this is switched on for each connection.
    @event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.execute("PRAGMA foreign_keys = ON")

    yield engine
    engine.dispose()


def example_scheme() -> SchemeRow:
    return SchemeRow(
        scheme_code="100001",
        name="Example Nifty 50 Index Fund",
        asset_class=AssetClass.EQUITY,
        source="AMFI",
        as_of=date(2026, 12, 27),
    )


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    """A database session that already holds the example fund, saved first.

    The fund must exist before any NAV for it can be saved (the foreign key).
    """
    with Session(migrated_engine) as session:
        session.add(example_scheme())
        session.commit()
        yield session


# ---------- The migration builds the tables ----------


def test_migration_creates_the_three_tables(migrated_engine: Engine) -> None:
    tables = set(inspect(migrated_engine).get_table_names())

    assert {"schemes", "nav_history", "fund_metrics"} <= tables


def test_migration_matches_the_table_classes(migrated_engine: Engine) -> None:
    # Compares the database Alembic built with models.py. An empty list means "no
    # difference": nobody changed a table class without writing a migration for it.
    with migrated_engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)

    assert differences == []


def test_one_nav_per_fund_per_date() -> None:
    primary_key = [column.name for column in NavHistoryRow.__table__.primary_key]

    assert primary_key == ["scheme_code", "nav_date"]


# ---------- Saving and reading rows ----------


def test_a_fund_and_its_nav_can_be_saved_and_read(
    session: Session, migrated_engine: Engine
) -> None:
    session.add(
        NavHistoryRow(
            scheme_code="100001", nav_date=date(2026, 12, 26), nav=Decimal("112.5"), source="x"
        )
    )
    session.commit()

    with Session(migrated_engine) as fresh_session:  # a new session reads from the database
        scheme = fresh_session.get(SchemeRow, "100001")
        nav = fresh_session.get(NavHistoryRow, ("100001", date(2026, 12, 26)))
    assert scheme is not None
    assert scheme.asset_class is AssetClass.EQUITY  # comes back as our enum, not plain text
    assert nav is not None
    assert nav.nav == Decimal("112.5")


# ---------- The database refuses bad data ----------


def test_a_nav_of_zero_is_refused(session: Session) -> None:
    session.add(
        NavHistoryRow(scheme_code="100001", nav_date=date(2026, 12, 26), nav=Decimal(0), source="x")
    )

    with pytest.raises(IntegrityError, match="nav_positive"):  # the "nav > 0" rule
        session.commit()


def test_a_nav_for_an_unknown_fund_is_refused(session: Session) -> None:
    session.add(
        NavHistoryRow(
            scheme_code="999999", nav_date=date(2026, 12, 26), nav=Decimal(10), source="x"
        )
    )

    with pytest.raises(IntegrityError, match="FOREIGN KEY"):  # no fund 999999 in schemes
        session.commit()


def test_the_same_fund_and_date_twice_is_refused(session: Session) -> None:
    first = NavHistoryRow(
        scheme_code="100001", nav_date=date(2026, 12, 26), nav=Decimal(10), source="x"
    )
    session.add(first)
    session.commit()
    session.expunge(first)  # forget it in Python, so only the database can spot the repeat

    second = NavHistoryRow(
        scheme_code="100001", nav_date=date(2026, 12, 26), nav=Decimal(11), source="x"
    )
    session.add(second)

    with pytest.raises(IntegrityError, match="UNIQUE"):  # one NAV per fund per date
        session.commit()


def test_an_unknown_asset_class_is_refused(migrated_engine: Engine) -> None:
    scheme = example_scheme()
    scheme.asset_class = "crypto"  # type: ignore[assignment]  # on purpose: must fail

    with Session(migrated_engine) as session:
        session.add(scheme)
        with pytest.raises(StatementError, match="crypto"):  # refused before it is even sent
            session.commit()
