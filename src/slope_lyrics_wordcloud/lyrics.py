"""Fetch lyrics into the local cache and clear it again.

Run as `python -m slope_lyrics_wordcloud.lyrics fetch --song TITLE CREDIT` or
`python -m slope_lyrics_wordcloud.lyrics clear-cache`.

Lyrics are copyrighted. They may only be held in the cache directory, so no
message built in this module may contain them, nor the body of a response that
might.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, Protocol, cast, override
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener, urlopen

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from http.client import HTTPResponse

EXIT_FAILURE = 1
EXIT_USAGE = 2

COMMAND_FETCH = "fetch"
COMMAND_CLEAR_CACHE = "clear-cache"
# The credits of docs/design.md, "グループと名義".
CREDITS = ("乃木坂46", "欅坂46", "櫻坂46", "けやき坂46", "日向坂46")

USER_AGENT = (
    "slope-lyrics-wordcloud (https://github.com/kishimin/slope-lyrics-wordcloud)"
)
MIN_REQUEST_INTERVAL_SECONDS = 1.0
# One request, from connecting to the last byte of the body, may take this long.
REQUEST_TIMEOUT_SECONDS = 30.0
READ_CHUNK_BYTES = 64 * 1024

SOURCE_LRCLIB = "lrclib"
SOURCE_DIRECTORY = "directory"
SOURCES = (SOURCE_LRCLIB, SOURCE_DIRECTORY)
DEFAULT_LRCLIB_URL = "https://lrclib.net"
DEFAULT_CACHE_DIR = Path(".cache") / "lyrics"

type Transport = Callable[[str, Mapping[str, str]], bytes]


class SourceError(Exception):
    """A source answered in a way that cannot be used."""


class UsageError(Exception):
    """The settings or the arguments are wrong."""


@dataclass(frozen=True)
class Settings:
    """The settings of one run, read from the environment."""

    source: str
    source_dir: Path | None
    lrclib_url: str
    cache_dir: Path


def _check_lrclib_url(url: str) -> None:
    """Refuse a URL that is not http or https with a host, without quoting it."""
    try:
        parts = urlsplit(url)
    except ValueError:
        usable = False
    else:
        usable = parts.scheme in ("http", "https") and bool(parts.netloc)
    if not usable:
        message = "SLW_LRCLIB_URL must be an http or https URL with a host"
        raise UsageError(message)


def load_settings(env: Mapping[str, str], cwd: Path) -> Settings:
    """Read the settings, treating an empty value as unset."""
    source = env.get("SLW_LYRICS_SOURCE") or SOURCE_LRCLIB
    if source not in SOURCES:
        message = f"SLW_LYRICS_SOURCE must be one of {', '.join(SOURCES)}"
        raise UsageError(message)
    source_dir_setting = env.get("SLW_LYRICS_SOURCE_DIR")
    if source == SOURCE_DIRECTORY and not source_dir_setting:
        message = "SLW_LYRICS_SOURCE_DIR is required for the directory source"
        raise UsageError(message)
    lrclib_url = env.get("SLW_LRCLIB_URL") or DEFAULT_LRCLIB_URL
    _check_lrclib_url(lrclib_url)
    return Settings(
        source=source,
        source_dir=cwd / source_dir_setting if source_dir_setting else None,
        lrclib_url=lrclib_url,
        cache_dir=resolve_cache_dir(env, cwd),
    )


def _default_cache_dir(cwd: Path) -> Path:
    """Resolve `.cache/lyrics` below the working directory, refusing a redirect."""
    # A symlink at `.cache` or `.cache/lyrics` would make another directory the
    # cache root, and clear-cache would empty it. The working directory itself may
    # be reached through a link, so it is resolved on both sides of the comparison.
    location = cwd / DEFAULT_CACHE_DIR
    resolved = location.resolve()
    redirected = (
        location.is_symlink()
        or location.parent.is_symlink()
        or resolved != cwd.resolve() / DEFAULT_CACHE_DIR
    )
    if redirected:
        message = "the default cache .cache/lyrics must not be a symlink"
        raise UsageError(message)
    return resolved


def resolve_cache_dir(env: Mapping[str, str], cwd: Path) -> Path:
    """Resolve the cache location, which may only be moved below $RUNNER_TEMP."""
    cache_setting = env.get("SLW_LYRICS_CACHE_DIR")
    if not cache_setting:
        return _default_cache_dir(cwd)
    runner_temp_setting = env.get("RUNNER_TEMP")
    if not runner_temp_setting:
        message = "SLW_LYRICS_CACHE_DIR needs RUNNER_TEMP to be set"
        raise UsageError(message)
    runner_temp = (cwd / runner_temp_setting).resolve()
    cache_dir = (cwd / cache_setting).resolve()
    # The runner temp itself is refused: clearing it would delete more than the cache.
    if runner_temp not in cache_dir.parents:
        message = "SLW_LYRICS_CACHE_DIR must be a directory below RUNNER_TEMP"
        raise UsageError(message)
    return cache_dir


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


class DirectorySource:
    """Read lyrics from `<root>/<credit>/<title>.txt` files, offline."""

    def __init__(self, root: Path) -> None:
        """Remember the directory that holds the song files."""
        self._root = root.resolve()

    def fetch(self, title: str, credit: str) -> str | None:
        """Return the text of the song's file, or None if it is absent or empty."""
        path = (self._root / credit / f"{title}.txt").resolve()
        if not path.is_relative_to(self._root) or not path.is_file():
            return None
        try:
            lyrics = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Chaining the decode error would print the bytes in a traceback.
            message = "a lyrics file is not valid UTF-8"
            raise SourceError(message) from None
        except OSError:
            # The OSError names the path and may repeat text, so it is not chained.
            message = "a lyrics file could not be read"
            raise SourceError(message) from None
        return lyrics or None


def write_atomically(target: Path, data: bytes) -> None:
    """Put the bytes at the target as a new regular file, never through a link."""
    # Writing to the target itself would follow a symlink an entry was swapped for,
    # and put lyrics in the file it points to, outside the cache. A new file made
    # in the same directory is renamed over the target instead: the rename replaces
    # a link rather than following it, and an interrupted write leaves no half file.
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        Path(temporary).replace(target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def cache_key(credit: str, name: str) -> str:
    """Name a song or a release by the hash of its credit and name, in hex."""
    return hashlib.sha256(f"{credit}\0{name}".encode()).hexdigest()


class LyricsCache:
    """A directory holding fetched lyrics, the only place they may be kept."""

    def __init__(self, directory: Path) -> None:
        """Remember the cache directory, which need not exist yet."""
        self._directory = directory

    def store(self, title: str, credit: str, lyrics: str) -> None:
        """Write the lyrics as UTF-8 bytes into a file named after a hash."""
        # A hash instead of the title: titles may hold path separators.
        key = cache_key(credit, title)
        # Encoding comes first so that a failure leaves nothing on disk. Any source
        # can hand over text without a UTF-8 form, such as a lone surrogate that a
        # JSON escape decodes to, so the check sits here, where every source ends up.
        try:
            data = lyrics.encode("utf-8")
        except UnicodeEncodeError:
            # Chaining the encode error would print the character in a traceback.
            message = "the lyrics cannot be encoded as UTF-8"
            raise SourceError(message) from None
        self._directory.mkdir(parents=True, exist_ok=True)
        write_atomically(self._directory / f"{key}.txt", data)

    def read(self, title: str, credit: str) -> str | None:
        """Return the cached lyrics of the song, or None if it has no entry."""
        try:
            data = (self._directory / f"{cache_key(credit, title)}.txt").read_bytes()
        except FileNotFoundError:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            # Chaining the decode error would print the bytes in a traceback.
            message = "a cached lyrics file is not valid UTF-8"
            raise SourceError(message) from None

    def clear(self) -> None:
        """Remove everything in the cache directory, keeping the directory."""
        if not self._directory.is_dir():
            return
        for child in self._directory.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()


def _is_loopback(url: str) -> bool:
    """Tell whether the URL names this machine, which no proxy can reach for us."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    if host is None:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _read_body(response: HTTPResponse, deadline: float) -> bytes:
    """Read the body, giving up once the monotonic clock passes the deadline."""
    # urllib's timeout limits each wait on the socket, so a source that sends a
    # byte every few seconds would never hit it. The deadline is checked between
    # reads, and read1 returns after one wait, which is why read is not used.
    chunks: list[bytes] = []
    while True:
        if time.monotonic() >= deadline:
            message = "the source did not finish its answer in time"
            # No error is being handled here, but the caller's context stays hidden too.
            raise SourceError(message) from None
        chunk = response.read1(READ_CHUNK_BYTES)
        if not chunk:
            break
        chunks.append(chunk)
    if response.length:
        # Unlike read, read1 does not raise when the body ends before Content-Length.
        message = "the source ended its answer early"
        raise SourceError(message) from None
    return b"".join(chunks)


def urlopen_transport(url: str, headers: Mapping[str, str]) -> bytes:
    """GET the URL and return the body, failing without quoting an error body."""
    deadline = time.monotonic() + REQUEST_TIMEOUT_SECONDS
    try:
        request = Request(url, headers=dict(headers))  # noqa: S310  # the URL is an operator setting
        if _is_loopback(url):
            # The proxy settings of the machine, which urlopen would apply, are meant
            # for the internet: a proxy cannot reach this machine's own loopback.
            opener = build_opener(ProxyHandler({}))
            response_context = opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS)
        else:
            response_context = urlopen(  # noqa: S310  # the URL is an operator setting
                request,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        with response_context as response:
            return _read_body(response, deadline)
    except HTTPError as error:
        # The body of an error response may hold lyrics, so only the status is kept.
        message = f"the source answered with HTTP status {error.code}"
        raise SourceError(message) from None
    except (OSError, HTTPException):
        # A body that ends early raises IncompleteRead, which is no OSError.
        message = "the source could not be reached"
        raise SourceError(message) from None
    except ValueError:
        # urllib's message repeats the URL, which may hold a credential.
        message = "the source URL cannot be opened"
        raise SourceError(message) from None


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


def build_source(settings: Settings) -> LyricsSource:
    """Create the source the settings select."""
    source_dir = settings.source_dir
    if settings.source == SOURCE_DIRECTORY and source_dir is not None:
        return DirectorySource(source_dir)
    return LrclibSource(settings.lrclib_url, transport=urlopen_transport)


class UsageErrorParser(argparse.ArgumentParser):
    """An argument parser that reports mistakes as usage errors, not by exiting."""

    @override
    def error(self, message: str) -> NoReturn:
        """Raise instead of printing a usage text and exiting."""
        raise UsageError(message)


def _build_parser() -> UsageErrorParser:
    """Describe the command line."""
    parser = UsageErrorParser(prog="python -m slope_lyrics_wordcloud.lyrics")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser(COMMAND_FETCH, help="fetch lyrics into the cache")
    fetch.add_argument(
        "--song",
        nargs=2,
        action="append",
        required=True,
        metavar=("TITLE", "CREDIT"),
        help="a song to fetch; repeatable",
    )
    commands.add_parser(COMMAND_CLEAR_CACHE, help="delete everything in the cache")
    return parser


def _fetch(
    songs: list[tuple[str, str]],
    settings: Settings,
    cache: LyricsCache,
) -> None:
    """Fetch every song into the cache and print how many were found."""
    for _, credit in songs:
        if credit not in CREDITS:
            message = f"the credit must be one of {', '.join(CREDITS)}"
            raise UsageError(message)
    source = build_source(settings)
    found = 0
    for title, credit in songs:
        lyrics = source.fetch(title, credit)
        if lyrics is None:
            continue
        cache.store(title, credit, lyrics)
        found += 1
    sys.stdout.write(f"found={found} not-found={len(songs) - found}\n")


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> int:
    """Run the command and return its exit code."""
    try:
        args = _build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        environment = os.environ if env is None else env
        directory = cwd or Path.cwd()
        if args.command == COMMAND_CLEAR_CACHE:
            # Only the cache location counts here: a source setting left behind
            # must not stand in the way of deleting the lyrics.
            LyricsCache(resolve_cache_dir(environment, directory)).clear()
        else:
            settings = load_settings(environment, directory)
            pairs = cast("list[list[str]]", args.song)
            cache = LyricsCache(settings.cache_dir)
            _fetch([(title, credit) for title, credit in pairs], settings, cache)
    except UsageError as error:
        return fail(error, EXIT_USAGE)
    except SourceError as error:
        return fail(error, EXIT_FAILURE)
    except OSError:
        # Writing or clearing the cache failed. The OSError names the path of the
        # cache, so only a fixed message is reported.
        return fail("the cache could not be written or cleared", EXIT_FAILURE)
    return 0


def fail(error: object, code: int) -> int:
    """Report the error on stderr and return the exit code."""
    sys.stderr.write(f"error: {error}\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
