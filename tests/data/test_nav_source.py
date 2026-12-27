"""Tests for the NAV source adapter. No internet is used.

Instead of calling mfapi.in, the tests give MfapiNavSource a pretend connection
(httpx.MockTransport) that answers with a saved file: a real mfapi.in response for
UTI Nifty 50 Index Fund, recorded on 27 Dec 2026 and cut to its 10 newest NAVs.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from wealth_advisor.data.nav_source import MfapiNavSource, NavSource, NavSourceError
from wealth_advisor.domain.value_objects import NavPoint

RECORDED = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "mfapi_120716.json").read_text(encoding="utf-8")
)


def source_answering(body: Any, status: int = 200) -> tuple[MfapiNavSource, list[str]]:
    """An MfapiNavSource whose 'internet' always answers with `body`.

    Also returns a list that collects every URL it was asked for.
    """
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(status, json=body)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    return MfapiNavSource(client=client), asked


def with_rows(*rows: dict[str, str]) -> dict[str, Any]:
    """The recorded response, but with our own NAV rows."""
    return {**RECORDED, "data": list(rows)}


# ---------- A real recorded response ----------


def test_recorded_response_becomes_nav_records() -> None:
    source, _ = source_answering(RECORDED)

    records = source.fetch_history("120716")

    assert len(records) == 10
    oldest, newest = records[0], records[-1]
    assert (oldest.nav_date, oldest.nav) == (date(2026, 12, 11), Decimal("182.61050"))
    assert (newest.nav_date, newest.nav) == (date(2026, 12, 24), Decimal("178.08050"))


def test_records_are_oldest_first() -> None:
    # mfapi.in sends newest first. The engine needs oldest first.
    source, _ = source_answering(RECORDED)

    dates = [r.nav_date for r in source.fetch_history("120716")]

    assert dates == sorted(dates)


def test_every_record_says_where_it_came_from() -> None:
    source, _ = source_answering(RECORDED)

    records = source.fetch_history("120716")

    assert {r.source for r in records} == {"mfapi.in"}
    assert {r.scheme_code for r in records} == {"120716"}


def test_it_asks_mfapi_for_the_right_fund() -> None:
    source, asked = source_answering(RECORDED)

    source.fetch_history("120716")

    assert asked == ["https://api.mfapi.in/mf/120716"]


def test_a_record_converts_to_the_engines_nav_point() -> None:
    source, _ = source_answering(RECORDED)

    newest = source.fetch_history("120716")[-1]

    assert newest.to_nav_point() == NavPoint(nav_date=date(2026, 12, 24), nav=178.0805)


# ---------- Problems become one clear error ----------


def test_unknown_scheme_is_an_error() -> None:
    # The real answer for a code mfapi.in doesn't know: "SUCCESS", but no NAVs.
    unknown = {"meta": {"scheme_code": 0, "scheme_name": ""}, "data": [], "status": "SUCCESS"}
    source, _ = source_answering(unknown)

    with pytest.raises(NavSourceError, match="no NAVs for scheme 999999"):
        source.fetch_history("999999")


def test_server_error_is_an_error() -> None:
    source, _ = source_answering({"error": "down"}, status=500)

    with pytest.raises(NavSourceError, match="Could not get NAVs"):
        source.fetch_history("120716")


def test_no_internet_is_an_error() -> None:
    def no_connection(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no internet", request=request)

    source = MfapiNavSource(client=httpx.Client(transport=httpx.MockTransport(no_connection)))

    with pytest.raises(NavSourceError, match="Could not get NAVs"):
        source.fetch_history("120716")


@pytest.mark.parametrize("bad_nav", ["0.00000", "-5", "N.A.", "NaN", ""])
def test_a_bad_nav_is_refused(bad_nav: str) -> None:
    source, _ = source_answering(with_rows({"date": "24-12-2026", "nav": bad_nav}))

    with pytest.raises(NavSourceError):
        source.fetch_history("120716")


def test_a_bad_date_is_refused() -> None:
    source, _ = source_answering(with_rows({"date": "2026-12-24", "nav": "178.0805"}))

    with pytest.raises(NavSourceError, match="Unreadable"):
        source.fetch_history("120716")


def test_two_navs_for_the_same_date_are_refused() -> None:
    source, _ = source_answering(
        with_rows({"date": "24-12-2026", "nav": "178.0"}, {"date": "24-12-2026", "nav": "179.0"})
    )

    with pytest.raises(NavSourceError, match="same date"):
        source.fetch_history("120716")


def test_a_scheme_code_with_letters_is_refused_before_any_call() -> None:
    source, asked = source_answering(RECORDED)

    with pytest.raises(ValueError):
        source.fetch_history("120716/../admin")

    assert asked == []  # the website was never called


# ---------- The socket (NavSource) ----------


def test_nav_source_cannot_be_used_without_fetch_history() -> None:
    class Incomplete(NavSource):  # forgot to write fetch_history
        name = "incomplete"

    with pytest.raises(TypeError):
        Incomplete()  # type: ignore[abstract]  # on purpose: must fail
