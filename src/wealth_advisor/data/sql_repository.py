"""The fund repository on a real database (Postgres), using SQLAlchemy.

It keeps exactly the same promise as InMemoryFundRepository: same methods, same
results, same errors. The only difference is that the data survives the program
ending, because it lives in the database's tables (schemes, nav_history, fund_metrics).

Each method opens its own short "session" (a conversation with the database) and
commits at the end. If anything fails halfway, nothing from that call is saved.
"""

from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from wealth_advisor.data.models import FundMetricsRow, NavHistoryRow, SchemeRow
from wealth_advisor.data.nav_source import NavRecord
from wealth_advisor.data.repository import (
    FundMetrics,
    FundRepository,
    Scheme,
    UnknownSchemeError,
)
from wealth_advisor.domain.enums import AssetClass


class SqlFundRepository(FundRepository):
    """Saves and reads funds in the database the engine points to."""

    def __init__(self, engine: Engine) -> None:
        # The engine knows the database address (from Settings) and opens connections.
        self._engine = engine

    def save_scheme(self, scheme: Scheme) -> None:
        with Session(self._engine) as session, session.begin():  # begin(): commit at the end
            # merge = insert it, or update the row that has the same scheme_code.
            session.merge(
                SchemeRow(
                    scheme_code=scheme.scheme_code,
                    name=scheme.name,
                    asset_class=scheme.asset_class,
                    source=scheme.source,
                    as_of=scheme.as_of,
                    ter=scheme.ter,
                    ter_source=scheme.ter_source,
                    ter_as_of=scheme.ter_as_of,
                )
            )

    def list_schemes(self, asset_class: AssetClass | None = None) -> list[Scheme]:
        query = select(SchemeRow).order_by(SchemeRow.scheme_code)
        if asset_class is not None:
            query = query.where(SchemeRow.asset_class == asset_class)
        with Session(self._engine) as session:
            return [_to_scheme(row) for row in session.scalars(query)]

    def save_navs(self, records: Sequence[NavRecord]) -> int:
        by_scheme: dict[str, list[NavRecord]] = defaultdict(list)
        for record in records:
            by_scheme[record.scheme_code].append(record)

        saved = 0
        with Session(self._engine) as session, session.begin():
            _require_schemes(session, set(by_scheme))
            for scheme_code, scheme_records in by_scheme.items():
                # One query for the NAVs already saved, instead of one query per NAV:
                # a fund can have 3,000+ NAVs, so this keeps the nightly refresh fast.
                saved_rows = session.scalars(
                    select(NavHistoryRow).where(NavHistoryRow.scheme_code == scheme_code)
                )
                existing = {row.nav_date: row for row in saved_rows}
                for record in scheme_records:
                    row = existing.get(record.nav_date)
                    if row is None:  # a new date
                        new_row = _to_nav_row(record)
                        session.add(new_row)
                        existing[record.nav_date] = new_row  # same date again later = update
                        saved += 1
                    elif row.nav != record.nav or row.source != record.source:  # corrected
                        row.nav, row.source = record.nav, record.source
                        saved += 1
        return saved

    def get_navs(self, scheme_code: str) -> list[NavRecord]:
        query = (
            select(NavHistoryRow)
            .where(NavHistoryRow.scheme_code == scheme_code)
            .order_by(NavHistoryRow.nav_date)  # oldest first
        )
        with Session(self._engine) as session:
            return [_to_nav_record(row) for row in session.scalars(query)]

    def save_metrics(self, metrics: FundMetrics) -> None:
        with Session(self._engine) as session, session.begin():
            _require_schemes(session, {metrics.scheme_code})
            session.merge(
                FundMetricsRow(
                    scheme_code=metrics.scheme_code,
                    as_of=metrics.as_of,
                    period_start=metrics.period_start,
                    cagr=metrics.cagr,
                    volatility=metrics.volatility,
                    max_drawdown=metrics.max_drawdown,
                    sharpe=metrics.sharpe,
                    risk_free_rate=metrics.risk_free_rate,
                    source=metrics.source,
                )
            )

    def latest_metrics(self, scheme_code: str) -> FundMetrics | None:
        query = (
            select(FundMetricsRow)
            .where(FundMetricsRow.scheme_code == scheme_code)
            .order_by(FundMetricsRow.as_of.desc())  # newest first...
            .limit(1)  # ...and only that one
        )
        with Session(self._engine) as session:
            row = session.scalars(query).first()
            return _to_metrics(row) if row is not None else None


# ---------- Converting between database rows and our own objects ----------


def _require_schemes(session: Session, scheme_codes: set[str]) -> None:
    """Raise the same error as the in-memory repository for funds that aren't saved."""
    found = set(
        session.scalars(
            select(SchemeRow.scheme_code).where(SchemeRow.scheme_code.in_(scheme_codes))
        )
    )
    unknown = sorted(scheme_codes - found)
    if unknown:
        raise UnknownSchemeError(f"Save these schemes first: {', '.join(unknown)}")


def _to_scheme(row: SchemeRow) -> Scheme:
    return Scheme(
        scheme_code=row.scheme_code,
        name=row.name,
        asset_class=row.asset_class,
        source=row.source,
        as_of=row.as_of,
        ter=row.ter,
        ter_source=row.ter_source,
        ter_as_of=row.ter_as_of,
    )


def _to_nav_row(record: NavRecord) -> NavHistoryRow:
    return NavHistoryRow(
        scheme_code=record.scheme_code,
        nav_date=record.nav_date,
        nav=record.nav,
        source=record.source,
    )


def _to_nav_record(row: NavHistoryRow) -> NavRecord:
    return NavRecord(
        scheme_code=row.scheme_code, nav_date=row.nav_date, nav=row.nav, source=row.source
    )


def _to_metrics(row: FundMetricsRow) -> FundMetrics:
    return FundMetrics(
        scheme_code=row.scheme_code,
        as_of=row.as_of,
        period_start=row.period_start,
        cagr=row.cagr,
        volatility=row.volatility,
        max_drawdown=row.max_drawdown,
        sharpe=row.sharpe,
        risk_free_rate=row.risk_free_rate,
        source=row.source,
    )
