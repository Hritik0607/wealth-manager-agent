"""Read the hand-checked input files in `data/`: the fund list and the safe rate.

Think of these files as a canteen's menu board: written once, checked by a person,
and only then used by the kitchen. This module reads the board and turns each line
into a checked Python object, so a typo in a file stops the refresh with a clear
message (which file, which line, what is wrong) instead of saving bad data.

    universe.csv row:  120716,UTI Nifty 50 ...,equity,...,0.22,AMFI TER disclosure...,2026-12-31
    becomes:           Scheme("120716", "UTI Nifty 50 ...", AssetClass.EQUITY, ..., ter=0.0022, ...)
"""

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from wealth_advisor.data.repository import Scheme
from wealth_advisor.domain.enums import AssetClass

# A safe rate outside this range means the file has a typo (e.g. 60 instead of 6.00).
MAX_RISK_FREE_RATE = 0.20  # 20%


class UniverseFileError(ValueError):
    """An input file in `data/` has a mistake. The message names the file and the line."""


@dataclass(frozen=True)
class RiskFreeRate:
    """The safe rate used for the Sharpe ratio, and where it was read."""

    rate: float  # a fraction: 0.06 means 6%
    name: str  # e.g. "RBI Policy Repo Rate"
    source: str  # e.g. "rbi.org.in, Current Rates > Policy Rates"
    as_of: date  # the day it was read

    def __post_init__(self) -> None:
        if not 0 <= self.rate <= MAX_RISK_FREE_RATE:
            raise ValueError(f"The risk-free rate must be between 0% and 20%, got {self.rate:.2%}")


def load_universe(path: Path) -> list[Scheme]:
    """Every fund in `universe.csv`, as Schemes. The TER is turned from % into a fraction.

    Example: a row with ter_percent 0.22 gives Scheme(..., ter=0.0022).
    """
    schemes: list[Scheme] = []
    seen: set[str] = set()
    for line, row in _read_rows(path):
        try:
            scheme = Scheme(
                scheme_code=row["scheme_code"],
                name=row["name"],
                asset_class=AssetClass(row["asset_class"]),
                source=row["source"],
                as_of=date.fromisoformat(row["as_of"]),
                ter=float(row["ter_percent"]) / 100,  # 0.22 (%) -> 0.0022
                ter_source=row["ter_source"],
                ter_as_of=date.fromisoformat(row["ter_as_of"]),
            )
        except (KeyError, ValueError) as error:
            raise UniverseFileError(f"{path.name} line {line}: {error}") from error
        if scheme.scheme_code in seen:
            raise UniverseFileError(
                f"{path.name} line {line}: {scheme.scheme_code} is listed twice"
            )
        seen.add(scheme.scheme_code)
        schemes.append(scheme)
    if not schemes:
        raise UniverseFileError(f"{path.name} has no funds")
    return schemes


def load_risk_free_rate(path: Path) -> RiskFreeRate:
    """The one row of `risk_free_rate.csv`. Example: 6.00 gives RiskFreeRate(rate=0.06, ...)."""
    rows = list(_read_rows(path))
    if len(rows) != 1:
        raise UniverseFileError(f"{path.name} must have exactly one rate, found {len(rows)}")
    line, row = rows[0]
    try:
        return RiskFreeRate(
            rate=float(row["rate_percent"]) / 100,  # 6.00 (%) -> 0.06
            name=row["name"],
            source=row["source"],
            as_of=date.fromisoformat(row["as_of"]),
        )
    except (KeyError, ValueError) as error:
        raise UniverseFileError(f"{path.name} line {line}: {error}") from error


def _read_rows(path: Path) -> list[tuple[int, dict[str, str]]]:
    """Each data row with its line number in the file (the header is line 1)."""
    with path.open(encoding="utf-8", newline="") as file:
        return list(enumerate(csv.DictReader(file), start=2))
