"""Where NAV history comes from: one common shape, whatever website supplies it.

This is the Adapter pattern. Like a travel plug adapter, it lets something with
the "wrong" shape fit our socket:

    mfapi.in sends:   {"date": "24-12-2026", "nav": "178.08050"}, newest first
    we want:          NavRecord(nav_date=date(2026, 12, 24), nav=Decimal("178.08050")), oldest first

`NavSource` is the socket: the shape every source must deliver. `MfapiNavSource` is
one adapter. If mfapi.in ever goes away, we write another adapter (e.g. for AMFI's own
NAVAll.txt file), and nothing else in the code has to change.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from types import TracebackType
from typing import Any, Self

import httpx

from wealth_advisor.domain.value_objects import NavPoint


class NavSourceError(Exception):
    """The NAVs could not be fetched or could not be trusted. The message says why."""


@dataclass(frozen=True)
class NavRecord:
    """One fund's NAV on one date, exactly as published, plus where it came from."""

    scheme_code: str
    nav_date: date
    nav: Decimal  # exact digits as published, e.g. Decimal("178.08050")
    source: str  # e.g. "mfapi.in": becomes part of the citation

    def to_nav_point(self) -> NavPoint:
        """The engine's simpler shape (date + float), for CAGR, volatility and so on."""
        return NavPoint(nav_date=self.nav_date, nav=float(self.nav))


class NavSource(ABC):
    """The socket: every NAV source must deliver NavRecords, oldest first."""

    name: str  # saved in the database's `source` column, e.g. "mfapi.in"

    @abstractmethod
    def fetch_history(self, scheme_code: str) -> list[NavRecord]:
        """All NAVs the source has for one fund, oldest first.

        Raises NavSourceError if the fund is unknown or the data can't be trusted.
        """


class MfapiNavSource(NavSource):
    """Adapter for mfapi.in, a free website that republishes AMFI's NAV data."""

    name = "mfapi.in"
    base_url = "https://api.mfapi.in"

    def __init__(self, client: httpx.Client | None = None, timeout_seconds: float = 30) -> None:
        # Tests pass in a client that replays a saved response, so no internet is needed.
        # timeout_seconds: how long to wait for an answer before giving up. mfapi.in can be
        # slow for funds with long histories, so the refresh job waits longer.
        self._client = client or httpx.Client(
            timeout=timeout_seconds, headers={"User-Agent": "wealth-advisor/0.1"}
        )

    def fetch_history(self, scheme_code: str) -> list[NavRecord]:
        """Example: fetch_history("120716") -> 3,440 NavRecords for UTI Nifty 50 Index Fund."""
        if not scheme_code.isdigit():
            raise ValueError(f"A scheme code is digits only, got {scheme_code!r}")

        body = self._get_json(f"{self.base_url}/mf/{scheme_code}")
        rows = body.get("data") or []
        if not rows:
            # mfapi.in answers "SUCCESS" with an empty list for a code it doesn't know.
            raise NavSourceError(f"mfapi.in has no NAVs for scheme {scheme_code}")

        records = [self._to_record(scheme_code, row) for row in rows]
        records.sort(key=lambda r: r.nav_date)  # mfapi.in sends newest first; we want oldest first

        dates = [r.nav_date for r in records]
        if len(dates) != len(set(dates)):
            raise NavSourceError(f"mfapi.in sent two NAVs for the same date for {scheme_code}")
        return records

    def _get_json(self, url: str) -> dict[str, Any]:
        """Call the website and read its JSON answer, turning every failure into one error."""
        try:
            response = self._client.get(url)
            response.raise_for_status()  # e.g. 500 "server error" becomes an exception here
            body = response.json()
        except (httpx.HTTPError, ValueError) as error:  # no connection, bad status, broken JSON
            raise NavSourceError(f"Could not get NAVs from mfapi.in ({url}): {error}") from error
        if not isinstance(body, dict):
            raise NavSourceError(f"mfapi.in sent something unexpected for {url}")
        return body

    def _to_record(self, scheme_code: str, row: dict[str, Any]) -> NavRecord:
        """Translate one mfapi.in row into a NavRecord. Refuse anything that looks wrong."""
        try:
            nav_date = datetime.strptime(row["date"], "%d-%m-%Y").date()  # "24-12-2026"
            nav = Decimal(row["nav"])  # "178.08050", kept exact
        except (KeyError, TypeError, ValueError, InvalidOperation) as error:
            raise NavSourceError(f"Unreadable NAV row for {scheme_code}: {row}") from error
        if not nav.is_finite() or nav <= 0:  # refuses "NaN", "Infinity", 0 and below
            raise NavSourceError(f"NAV must be a number above 0 for {scheme_code}: {row}")
        return NavRecord(scheme_code=scheme_code, nav_date=nav_date, nav=nav, source=self.name)

    # `with MfapiNavSource() as source:` closes the internet connection afterwards.
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._client.close()
