"""Fetch lyrics into the local cache and clear it again.

Run as `python -m slope_lyrics_wordcloud.lyrics fetch --song TITLE CREDIT` or
`python -m slope_lyrics_wordcloud.lyrics clear-cache`.

Lyrics are copyrighted. They may only be held in the cache directory, so no
message built in this module may contain them, nor the body of a response that
might.
"""

from __future__ import annotations

import json
import sys
import time
from typing import TYPE_CHECKING, Protocol, cast
from urllib.parse import urlencode

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

EXIT_FAILURE = 1

USER_AGENT = (
    "slope-lyrics-wordcloud (https://github.com/kishimin/slope-lyrics-wordcloud)"
)
MIN_REQUEST_INTERVAL_SECONDS = 1.0

type Transport = Callable[[str, Mapping[str, str]], bytes]


class SourceError(Exception):
    """A source answered in a way that cannot be used."""


class LyricsSource(Protocol):
    """Where the lyrics of a song come from."""

    def fetch(self, title: str, credit: str) -> str | None:
        """Return the lyrics, or None when the source has none for the song."""
        ...


class LrclibSource:
    """Look lyrics up in the search API of LRCLIB."""

    def __init__(
        self,
        base_url: str,
        *,
        transport: Transport,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Remember where to ask, and how to send, tell time and wait."""
        self._base_url = base_url.rstrip("/")
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._last_response_at: float | None = None

    def fetch(self, title: str, credit: str) -> str | None:
        """Return the plain lyrics of the first result that has some."""
        query = urlencode({"track_name": title, "artist_name": credit})
        url = f"{self._base_url}/api/search?{query}"
        self._wait_for_turn()
        try:
            body = self._transport(url, {"User-Agent": USER_AGENT})
        finally:
            self._last_response_at = self._clock()
        return _first_lyrics(body)

    def _wait_for_turn(self) -> None:
        """Sleep until the interval since the previous response has passed."""
        if self._last_response_at is None:
            return
        while (
            remaining := MIN_REQUEST_INTERVAL_SECONDS
            - (self._clock() - self._last_response_at)
        ) > 0:
            self._sleep(remaining)


def _first_lyrics(body: bytes) -> str | None:
    """Pick the first non-empty plainLyrics from a search response body."""
    try:
        results: object = json.loads(body)
    except ValueError:
        # Chaining the decode error would print the body in a traceback.
        message = "the response is not valid JSON"
        raise SourceError(message) from None
    if not isinstance(results, list):
        message = "the response is not a list of results"
        raise SourceError(message)
    for result in cast("list[object]", results):
        if not isinstance(result, dict):
            continue
        lyrics = cast("dict[str, object]", result).get("plainLyrics")
        if isinstance(lyrics, str) and lyrics:
            return lyrics
    return None


def main(argv: list[str] | None = None) -> int:
    """Run the command and return its exit code."""
    del argv
    sys.stderr.write("error: the lyrics command is not implemented yet\n")
    return EXIT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
