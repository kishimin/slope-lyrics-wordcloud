"""Small tests of the LRCLIB lyrics source, with the HTTP transport replaced."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse

import pytest

from slope_lyrics_wordcloud.lyrics import LrclibSource, SourceError
from tests.leak_checks import assert_raised_from_none_without_the_marker

if TYPE_CHECKING:
    from collections.abc import Mapping

pytestmark = pytest.mark.small

BASE_URL = "http://lrclib.test"
TITLE = "ダミーの曲"
CREDIT = "日向坂46"
MARKER = "QZXDUMMYMARKER"
LYRICS = f"{MARKER} 青い傘が坂道を転がっていく"
OTHER_LYRICS = f"{MARKER} 二つ目の歌詞"
MIN_INTERVAL = 1.0
RESPONSE_SECONDS = 0.25


class FakeTransport:
    """Answer each request with the next prepared body and remember the request."""

    def __init__(self, *bodies: bytes) -> None:
        """Prepare the bodies to answer with."""
        self.bodies = list(bodies)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: Mapping[str, str]) -> bytes:
        """Record the request and return the next body."""
        self.calls.append((url, dict(headers)))
        return self.bodies.pop(0)


class FakeClock:
    """A clock that only moves when the test or the source sleeps."""

    def __init__(self) -> None:
        """Start at an arbitrary time."""
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        """Return the current fake time."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Advance the fake time by the slept seconds."""
        self.slept.append(seconds)
        self.now += seconds


class TimedTransport:
    """Record when each request is sent and make each response take a while."""

    def __init__(self, clock: FakeClock, *, failing: bool = False) -> None:
        """Remember the clock to read and advance."""
        self.clock = clock
        self.failing = failing
        self.sent_at: list[float] = []

    def __call__(self, url: str, headers: Mapping[str, str]) -> bytes:
        """Record the send time, spend the response time and answer."""
        del url, headers
        self.sent_at.append(self.clock.now)
        self.clock.now += RESPONSE_SECONDS
        if self.failing:
            message = "the source failed"
            raise SourceError(message)
        return b"[]"


def results(*lyrics: object) -> bytes:
    """Build a response body whose results carry the given plainLyrics values."""
    return json.dumps([{"plainLyrics": value} for value in lyrics]).encode()


def test_the_search_api_is_asked_for_the_title_and_credit() -> None:
    """One GET to /api/search carries the title and the credit as the query."""
    transport = FakeTransport(b"[]")
    source = LrclibSource(BASE_URL, transport=transport)

    source.fetch(TITLE, CREDIT)

    [(url, _)] = transport.calls
    parsed = urlparse(url)
    assert f"{parsed.scheme}://{parsed.netloc}" == BASE_URL
    assert parsed.path == "/api/search"
    assert parse_qs(parsed.query) == {"track_name": [TITLE], "artist_name": [CREDIT]}


def test_a_trailing_slash_of_the_base_url_does_not_double_the_slash() -> None:
    """The base URL may end with a slash."""
    transport = FakeTransport(b"[]")
    source = LrclibSource(f"{BASE_URL}/", transport=transport)

    source.fetch(TITLE, CREDIT)

    assert urlparse(transport.calls[0][0]).path == "/api/search"


def test_the_user_agent_names_the_project_and_the_repository() -> None:
    """The User-Agent tells LRCLIB who is asking."""
    transport = FakeTransport(b"[]")
    source = LrclibSource(BASE_URL, transport=transport)

    source.fetch(TITLE, CREDIT)

    user_agent = transport.calls[0][1]["User-Agent"]
    assert "slope-lyrics-wordcloud" in user_agent
    assert "https://github.com/kishimin/slope-lyrics-wordcloud" in user_agent


def test_the_first_result_with_non_empty_lyrics_is_returned() -> None:
    """Results whose plainLyrics is missing, empty or not a string are skipped."""
    body = json.dumps(
        [
            {"id": 1},
            {"plainLyrics": None},
            {"plainLyrics": ""},
            {"plainLyrics": 42},
            "not an object",
            {"plainLyrics": LYRICS},
            {"plainLyrics": OTHER_LYRICS},
        ],
    ).encode()
    source = LrclibSource(BASE_URL, transport=FakeTransport(body))

    assert source.fetch(TITLE, CREDIT) == LYRICS


@pytest.mark.parametrize(
    "body",
    [
        b"[]",
        results(None, ""),
        json.dumps([{"id": 1}]).encode(),
    ],
    ids=["no-results", "only-empty-lyrics", "no-plainlyrics-key"],
)
def test_no_result_with_lyrics_means_not_found(body: bytes) -> None:
    """Without a usable result the title is not found, which is not an error."""
    source = LrclibSource(BASE_URL, transport=FakeTransport(body))

    assert source.fetch(TITLE, CREDIT) is None


def test_a_body_that_is_not_json_is_rejected_without_quoting_it() -> None:
    """The error says the body is unreadable but never repeats it."""
    body = f"<html>{LYRICS}".encode()
    source = LrclibSource(BASE_URL, transport=FakeTransport(body))

    with pytest.raises(SourceError) as raised:
        source.fetch(TITLE, CREDIT)

    # json.JSONDecodeError holds the whole body in .doc, so it must not be chained.
    assert_raised_from_none_without_the_marker(raised.value, MARKER)


def test_json_that_is_not_a_list_of_results_is_rejected_without_quoting_it() -> None:
    """A JSON object where a result list belongs is also unreadable."""
    body = json.dumps({"plainLyrics": LYRICS}).encode()
    source = LrclibSource(BASE_URL, transport=FakeTransport(body))

    with pytest.raises(SourceError) as raised:
        source.fetch(TITLE, CREDIT)

    assert MARKER not in str(raised.value)


def test_the_first_request_is_sent_at_once() -> None:
    """Nothing precedes the first request, so there is nothing to wait for."""
    clock = FakeClock()
    transport = TimedTransport(clock)
    source = LrclibSource(BASE_URL, transport=transport, clock=clock, sleep=clock.sleep)

    source.fetch(TITLE, CREDIT)

    assert clock.slept == []


def test_the_next_request_waits_one_second_after_the_previous_response() -> None:
    """The gap is counted from the arrival of the previous response."""
    clock = FakeClock()
    transport = TimedTransport(clock)
    source = LrclibSource(BASE_URL, transport=transport, clock=clock, sleep=clock.sleep)

    source.fetch(TITLE, CREDIT)
    source.fetch(TITLE, CREDIT)

    first_response_at = transport.sent_at[0] + RESPONSE_SECONDS
    assert transport.sent_at[1] - first_response_at >= MIN_INTERVAL


def test_no_sleep_is_needed_when_enough_time_has_passed() -> None:
    """Time spent elsewhere between two requests counts towards the interval."""
    clock = FakeClock()
    source = LrclibSource(
        BASE_URL,
        transport=TimedTransport(clock),
        clock=clock,
        sleep=clock.sleep,
    )

    source.fetch(TITLE, CREDIT)
    clock.now += 5 * MIN_INTERVAL
    source.fetch(TITLE, CREDIT)

    assert clock.slept == []


def test_a_failed_request_also_holds_back_the_next_one() -> None:
    """LRCLIB is spared after an error response as well."""
    clock = FakeClock()
    transport = TimedTransport(clock, failing=True)
    source = LrclibSource(BASE_URL, transport=transport, clock=clock, sleep=clock.sleep)

    for _ in range(2):
        with pytest.raises(SourceError):
            source.fetch(TITLE, CREDIT)

    first_response_at = transport.sent_at[0] + RESPONSE_SECONDS
    assert transport.sent_at[1] - first_response_at >= MIN_INTERVAL
