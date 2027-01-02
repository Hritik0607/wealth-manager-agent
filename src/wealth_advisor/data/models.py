"""Database tables, written as Python classes (SQLAlchemy ORM).

Each class is one table and each attribute is one column. The class names end in
"Row" to keep them apart from the domain objects: `SchemeRow` is how a fund is
stored in Postgres, while `Instrument` is how the rest of the code talks about it.
The repository (T5.3) converts between the two.

Three tables:
- schemes:      one row per fund, e.g. "Example Nifty 50 Index Fund"
- nav_history:  one row per fund per day: its NAV on that date
- fund_metrics: CAGR, volatility, drawdown and Sharpe, worked out by the engine

Every table records where its numbers came from (`source`) and their date, because
those become the citations shown to the user.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from wealth_advisor.domain.enums import AssetClass


class Base(DeclarativeBase):
    """Parent of every table class. Alembic reads Base.metadata to know all the tables."""


class SchemeRow(Base):
    """One mutual fund scheme."""

    __tablename__ = "schemes"

    scheme_code: Mapped[str] = mapped_column(String(20), primary_key=True)  # AMFI code
    name: Mapped[str] = mapped_column(String(200))
    asset_class: Mapped[AssetClass] = mapped_column(
        # Stored as plain text ("equity"), and the database refuses any other word.
        Enum(
            AssetClass,
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda members: [m.value for m in members],
        )
    )
    source: Mapped[str] = mapped_column(String(100))  # e.g. "AMFI"
    as_of: Mapped[date] = mapped_column(Date)  # the date the scheme details were checked
    # The yearly fee (Total Expense Ratio) as a fraction: 0.0022 means 0.22%.
    # "| None" means it may be empty: a fund can be saved before its TER is known.
    ter: Mapped[float | None]
    ter_source: Mapped[str | None] = mapped_column(String(100))  # e.g. "AMFI TER disclosure"
    ter_as_of: Mapped[date | None] = mapped_column(Date)  # the date of that TER


class NavHistoryRow(Base):
    """A fund's NAV on one date. The date itself is the citation's as_of."""

    __tablename__ = "nav_history"
    __table_args__ = (CheckConstraint("nav > 0", name="nav_positive"),)

    # Two-column primary key: one NAV per fund per date, never two.
    scheme_code: Mapped[str] = mapped_column(
        ForeignKey("schemes.scheme_code", ondelete="CASCADE"), primary_key=True
    )
    nav_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # Numeric, not float: stores the exact digits AMFI publishes, e.g. 123.456700.
    nav: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    source: Mapped[str] = mapped_column(String(100))  # e.g. "mfapi.in"


class FundMetricsRow(Base):
    """The engine's numbers for one fund, worked out from NAVs between two dates."""

    __tablename__ = "fund_metrics"

    # One row per fund per calculation date, so older results stay for citations.
    scheme_code: Mapped[str] = mapped_column(
        ForeignKey("schemes.scheme_code", ondelete="CASCADE"), primary_key=True
    )
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)  # the last NAV date used
    period_start: Mapped[date] = mapped_column(Date)  # the first NAV date used
    cagr: Mapped[float]
    volatility: Mapped[float]
    max_drawdown: Mapped[float]
    sharpe: Mapped[float]
    risk_free_rate: Mapped[float]  # the safe rate used for the Sharpe ratio, kept to repeat it
    source: Mapped[str] = mapped_column(String(100))  # where the NAVs came from
