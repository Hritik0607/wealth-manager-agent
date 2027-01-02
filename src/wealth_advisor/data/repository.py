"""The fund repository: the one place the rest of the code goes to save and read fund data.

This is the Repository pattern. Think of a library counter: you ask the librarian for
a book, and you don't care which shelf, room or building it is kept in. The rest of
our code asks the repository for "the NAVs of fund 120716", and never sees SQL.

`FundRepository` is the promise (an ABC, like NavSource). There are two ways to keep it:
- InMemoryFundRepository (this file): plain Python dictionaries. Fast, nothing to
  install, and forgotten when the program ends. Used by tests and demos.
- SqlFundRepository (sql_repository.py): the real database (Postgres).
The same tests run on both, so they are proven to behave the same.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from wealth_advisor.data.nav_source import NavRecord
from wealth_advisor.domain.enums import AssetClass
from wealth_advisor.domain.portfolio import Instrument


class UnknownSchemeError(LookupError):
    """Data was given for a fund the repository doesn't know. Save the scheme first."""


# No real fund charges more than this per year, so a higher TER means the data is wrong.
MAX_TER = 0.025  # 2.5%


@dataclass(frozen=True)
class Scheme:
    """One fund, plus where its details came from (for citations)."""

    scheme_code: str  # AMFI code, e.g. "120716"
    name: str
    asset_class: AssetClass
    source: str  # e.g. "AMFI"
    as_of: date  # when the details were checked
    # The yearly fee (Total Expense Ratio) as a fraction: 0.0022 means 0.22%. Optional,
    # but a TER is never stored without saying where it came from and its date.
    ter: float | None = None
    ter_source: str | None = None
    ter_as_of: date | None = None

    def __post_init__(self) -> None:
        if self.ter is None:
            return
        if not 0 < self.ter <= MAX_TER:
            raise ValueError(f"TER must be above 0 and at most 2.5%, got {self.ter:.2%}")
        if not self.ter_source or self.ter_as_of is None:
            raise ValueError("A TER needs its source and date, so it can be cited")

    def to_instrument(self) -> Instrument:
        """The domain's shape of a fund, as used by Portfolio and the Allocator."""
        return Instrument(
            instrument_id=self.scheme_code, name=self.name, asset_class=self.asset_class
        )


@dataclass(frozen=True)
class FundMetrics:
    """The engine's numbers for one fund, and exactly which NAVs they came from."""

    scheme_code: str
    as_of: date  # the last NAV date used
    period_start: date  # the first NAV date used
    cagr: float
    volatility: float
    max_drawdown: float
    sharpe: float
    risk_free_rate: float  # the safe rate used for the Sharpe ratio
    source: str  # where the NAVs came from, e.g. "mfapi.in"


class FundRepository(ABC):
    """Everything the app needs to save and read about funds. No SQL in sight."""

    @abstractmethod
    def save_scheme(self, scheme: Scheme) -> None:
        """Add a fund, or replace its details if the scheme code is already saved."""

    @abstractmethod
    def list_schemes(self, asset_class: AssetClass | None = None) -> list[Scheme]:
        """All saved funds, by scheme code. Give an asset class to get only those."""

    @abstractmethod
    def save_navs(self, records: Sequence[NavRecord]) -> int:
        """Save NAVs and return how many were new or changed.

        A NAV already saved for the same fund and date is left alone, unless its value
        differs (AMFI sometimes corrects a NAV): then the new value replaces it.
        Raises UnknownSchemeError if a record's fund hasn't been saved with save_scheme.
        """

    @abstractmethod
    def get_navs(self, scheme_code: str) -> list[NavRecord]:
        """All saved NAVs of one fund, oldest first. Empty if there are none."""

    @abstractmethod
    def save_metrics(self, metrics: FundMetrics) -> None:
        """Save one fund's metrics for one date (replacing any for the same date).

        Raises UnknownSchemeError if the fund hasn't been saved with save_scheme.
        """

    @abstractmethod
    def latest_metrics(self, scheme_code: str) -> FundMetrics | None:
        """The most recent metrics of one fund, or None if it has none yet."""


class InMemoryFundRepository(FundRepository):
    """Keeps everything in Python dictionaries. Everything is lost when the program ends."""

    def __init__(self) -> None:
        self._schemes: dict[str, Scheme] = {}
        self._navs: dict[str, dict[date, NavRecord]] = {}  # fund -> {date: NAV}
        self._metrics: dict[str, dict[date, FundMetrics]] = {}  # fund -> {as_of: metrics}

    def save_scheme(self, scheme: Scheme) -> None:
        self._schemes[scheme.scheme_code] = scheme

    def list_schemes(self, asset_class: AssetClass | None = None) -> list[Scheme]:
        return [
            scheme
            for code, scheme in sorted(self._schemes.items())
            if asset_class is None or scheme.asset_class is asset_class
        ]

    def save_navs(self, records: Sequence[NavRecord]) -> int:
        self._require_schemes({r.scheme_code for r in records})
        saved = 0
        for record in records:
            navs = self._navs.setdefault(record.scheme_code, {})
            if navs.get(record.nav_date) != record:  # new date, or a corrected value
                navs[record.nav_date] = record
                saved += 1
        return saved

    def get_navs(self, scheme_code: str) -> list[NavRecord]:
        navs = self._navs.get(scheme_code, {})
        return [navs[day] for day in sorted(navs)]

    def save_metrics(self, metrics: FundMetrics) -> None:
        self._require_schemes({metrics.scheme_code})
        self._metrics.setdefault(metrics.scheme_code, {})[metrics.as_of] = metrics

    def latest_metrics(self, scheme_code: str) -> FundMetrics | None:
        by_date = self._metrics.get(scheme_code)
        return by_date[max(by_date)] if by_date else None

    def _require_schemes(self, scheme_codes: set[str]) -> None:
        unknown = sorted(scheme_codes - self._schemes.keys())
        if unknown:
            raise UnknownSchemeError(f"Save these schemes first: {', '.join(unknown)}")
