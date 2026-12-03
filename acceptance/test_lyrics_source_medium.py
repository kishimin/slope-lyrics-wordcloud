"""Acceptance test for Issue #3: a replaceable lyrics source with LRCLIB first."""

# The checks observe the project from the outside. They run the command
# `python -m slope_lyrics_wordcloud.lyrics` in a throwaway working directory,
# choose the source and the cache through environment variables, and stand in
# for LRCLIB with a local HTTP server, so nothing here reaches the network.
#
# Every lyric used here is invented dummy text written for this test. It carries
# a marker that no real song contains, so a leak of the lyrics into the output
# or onto the disk can be found by searching for the marker.
# Docstrings stay on one line so that either rule of the D212/D213 pair holds.

from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, override
from urllib.parse import parse_qs, urlparse

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 120
EXIT_USAGE = 2

CREDITS = ("乃木坂46", "欅坂46", "櫻坂46", "けやき坂46", "日向坂46")
CREDIT = "日向坂46"

USER_AGENT_PROJECT = "slope-lyrics-wordcloud"
USER_AGENT_URL = "https://github.com/kishimin/slope-lyrics-wordcloud"

FOUND_TITLE = "ダミーの曲"
MISSING_TITLE = "存在しないダミーの曲"
BROKEN_TITLE = "壊れた応答のダミーの曲"
ERROR_TITLE = "エラーになるダミーの曲"
EMPTY_TITLE = "歌詞が空のダミーの曲"
LATER_TITLE = "二件目に歌詞があるダミーの曲"
EMPTY_FILE_TITLE = "空のファイルのダミーの曲"

DUMMY_MARKER = "QZXDUMMYMARKER"
DUMMY_LYRICS = (
    f"{DUMMY_MARKER} 青い傘が坂道を転がっていく\n"
    "まだ名前のない朝に 手紙を折りたたむ\n"
    f"{DUMMY_MARKER} おわり"
)


class StubLrclib:
    """A local stand-in for the LRCLIB search API that records every request."""

    def __init__(self) -> None:
        """Start with no recorded requests."""
        self.requests: list[tuple[float, str, str, dict[str, list[str]]]] = []
        self.lock = threading.Lock()

    def record(self, user_agent: str, path: str, query: dict[str, list[str]]) -> None:
        """Remember when a request arrived, with its User-Agent, path and query."""
        with self.lock:
            self.requests.append((time.monotonic(), user_agent, path, query))


class StubHandler(BaseHTTPRequestHandler):
    """Answer `/api/search` the way LRCLIB does, with dummy lyrics."""

    stub: ClassVar[StubLrclib]

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def do_GET(self) -> None:
        """Return a result list for the requested track name."""
        url = urlparse(self.path)
        query = parse_qs(url.query)
        self.stub.record(self.headers.get("User-Agent", ""), url.path, query)
        if url.path != "/api/search":
            self.send_error(404)
            return
        track = query.get("track_name", [""])[0]
        status = 200
        if track == BROKEN_TITLE:
            # Not JSON, and it carries the dummy lyrics: a parser that quotes
            # the body in its error message would leak them.
            body = f"<html>{DUMMY_LYRICS}".encode()
        elif track == ERROR_TITLE:
            # The same trap for an HTTP error whose body would be reported.
            status = 500
            body = f"server error {DUMMY_LYRICS}".encode()
        elif track == MISSING_TITLE:
            body = b"[]"
        elif track == EMPTY_TITLE:
            body = json.dumps(
                [{"id": 1, "plainLyrics": None}, {"id": 2, "plainLyrics": ""}],
            ).encode()
        elif track == LATER_TITLE:
            body = json.dumps(
                [
                    {"id": 1, "plainLyrics": None},
                    {"id": 2, "plainLyrics": DUMMY_LYRICS},
                ],
            ).encode()
        else:
            artist = query.get("artist_name", [""])[0]
            result = [
                {
                    "id": 1,
                    "trackName": track,
                    "artistName": artist,
                    "plainLyrics": DUMMY_LYRICS,
                },
            ]
            body = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def lrclib() -> Iterator[tuple[StubLrclib, str]]:
    """Serve the stand-in LRCLIB on a free local port."""
    stub = StubLrclib()
    handler = type("BoundStubHandler", (StubHandler,), {"stub": stub})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield stub, f"http://{host!s}:{port}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    """Give each check an empty working directory to run the command in."""
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def source_dir(tmp_path: Path) -> Path:
    """Hold dummy lyrics where the directory source looks for them."""
    path = tmp_path / "source"
    for credit in CREDITS:
        song_dir = path / credit
        song_dir.mkdir(parents=True)
        (song_dir / f"{FOUND_TITLE}.txt").write_text(DUMMY_LYRICS, encoding="utf-8")
        (song_dir / f"{EMPTY_FILE_TITLE}.txt").write_text("", encoding="utf-8")
    return path


def base_env(**settings: str) -> dict[str, str]:
    """Build the environment with only the given settings for the command."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("SLW_") and key != "RUNNER_TEMP"
    }
    env["PYTHONPATH"] = str(ROOT / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(settings)
    return env


def run_lyrics(
    workdir: Path,
    env: dict[str, str],
    *args: str,
) -> subprocess.CompletedProcess[str]:
    """Run the lyrics command in the working directory."""
    return subprocess.run(  # noqa: S603  # the command line is built from constants
        [sys.executable, "-m", "slope_lyrics_wordcloud.lyrics", *args],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_SECONDS,
        check=False,
    )


def fetch(
    workdir: Path,
    env: dict[str, str],
    *songs: tuple[str, str],
) -> subprocess.CompletedProcess[str]:
    """Run `fetch` with one `--song TITLE CREDIT` argument per song."""
    args = ["fetch"]
    for title, credit in songs:
        args.extend(["--song", title, credit])
    return run_lyrics(workdir, env, *args)


def counts(found: int, not_found: int) -> list[str]:
    """Return the stdout lines `fetch` prints: one line of counts only."""
    return [f"found={found} not-found={not_found}"]


def stdout_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    """Return the non-empty lines the command printed to stdout."""
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def files_containing(directory: Path, text: str) -> list[Path]:
    """List the files under the directory whose bytes contain the text."""
    needle = text.encode()
    return [
        path
        for path in directory.rglob("*")
        if path.is_file() and needle in path.read_bytes()
    ]


def files_equal_to(directory: Path, text: str) -> list[Path]:
    """List the files under the directory whose bytes are the text in UTF-8."""
    expected = text.encode()
    return [
        path
        for path in directory.rglob("*")
        if path.is_file() and path.read_bytes() == expected
    ]


def assert_no_leak(result: subprocess.CompletedProcess[str]) -> None:
    """Check that neither stdout nor stderr carries the dummy lyrics."""
    assert DUMMY_MARKER not in result.stdout
    assert DUMMY_MARKER not in result.stderr


@pytest.mark.parametrize("credit", CREDITS)
def test_fetch_puts_the_lyrics_of_the_source_into_the_cache(
    workdir: Path,
    source_dir: Path,
    credit: str,
) -> None:
    """A title and any credit of the table put the source's lyrics into the cache."""
    env = base_env(SLW_LYRICS_SOURCE="directory", SLW_LYRICS_SOURCE_DIR=str(source_dir))

    result = fetch(workdir, env, (FOUND_TITLE, credit))

    assert result.returncode == 0, result.stderr
    assert files_equal_to(workdir / ".cache" / "lyrics", DUMMY_LYRICS)


def test_fetch_prints_only_the_counts_and_succeeds_with_missing_songs(
    workdir: Path,
    source_dir: Path,
) -> None:
    """Missing songs are counted as not found, and the command still ends with 0."""
    env = base_env(SLW_LYRICS_SOURCE="directory", SLW_LYRICS_SOURCE_DIR=str(source_dir))

    result = fetch(
        workdir,
        env,
        (MISSING_TITLE, CREDIT),
        (FOUND_TITLE, CREDIT),
        (EMPTY_FILE_TITLE, "けやき坂46"),
    )

    assert result.returncode == 0, result.stderr
    assert stdout_lines(result) == counts(found=1, not_found=2)
    assert FOUND_TITLE not in result.stdout
    assert MISSING_TITLE not in result.stdout


def test_lrclib_search_api_is_asked_for_the_title_and_credit(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """With LRCLIB selected, the search API is queried and its lyrics are cached."""
    stub, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT), (MISSING_TITLE, "けやき坂46"))

    assert result.returncode == 0, result.stderr
    assert stdout_lines(result) == counts(found=1, not_found=1)
    # Only the parameters the issue names are compared, so that an extra
    # parameter such as a limit would not break the check.
    searched = [
        (path, query.get("track_name"), query.get("artist_name"))
        for _, _, path, query in stub.requests
    ]
    assert searched == [
        ("/api/search", [FOUND_TITLE], [CREDIT]),
        ("/api/search", [MISSING_TITLE], ["けやき坂46"]),
    ]
    assert files_equal_to(workdir / ".cache" / "lyrics", DUMMY_LYRICS)


def test_lrclib_uses_the_first_result_with_non_empty_lyrics(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """Results without lyrics are skipped; none left means not found."""
    _, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (EMPTY_TITLE, CREDIT), (LATER_TITLE, CREDIT))

    assert result.returncode == 0, result.stderr
    assert stdout_lines(result) == counts(found=1, not_found=1)
    assert files_equal_to(workdir / ".cache" / "lyrics", DUMMY_LYRICS)


def test_the_directory_source_sends_no_http_request(
    workdir: Path,
    source_dir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """With the directory source selected, LRCLIB gets no request at all."""
    stub, url = lrclib
    env = base_env(
        SLW_LYRICS_SOURCE="directory",
        SLW_LYRICS_SOURCE_DIR=str(source_dir),
        SLW_LRCLIB_URL=url,
    )

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT), (MISSING_TITLE, CREDIT))

    assert result.returncode == 0, result.stderr
    assert stdout_lines(result) == counts(found=1, not_found=1)
    assert files_equal_to(workdir / ".cache" / "lyrics", DUMMY_LYRICS)
    assert stub.requests == []


def test_an_unknown_source_is_rejected_without_requests(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """A source other than lrclib or directory ends with 2 and sends nothing."""
    stub, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="somewhere-else", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT))

    assert result.returncode == EXIT_USAGE, result.stderr
    assert stub.requests == []


def test_lrclib_requests_are_at_least_one_second_apart(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """Any two consecutive requests reach LRCLIB at least one second apart."""
    stub, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)
    songs = [(f"{FOUND_TITLE}{index}", CREDIT) for index in range(3)]

    result = fetch(workdir, env, *songs)

    assert result.returncode == 0, result.stderr
    assert len(stub.requests) == len(songs)
    arrivals = [arrived for arrived, _, _, _ in stub.requests]
    gaps = [later - earlier for earlier, later in itertools.pairwise(arrivals)]
    assert all(gap >= 1.0 for gap in gaps), gaps


def test_lrclib_requests_name_the_project_and_the_repository(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """Every request's User-Agent carries the project name and the repository URL."""
    stub, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT), (MISSING_TITLE, CREDIT))

    assert result.returncode == 0, result.stderr
    assert len(stub.requests) == 2  # noqa: PLR2004  # two songs, two requests
    for _, user_agent, _, _ in stub.requests:
        assert USER_AGENT_PROJECT in user_agent
        assert USER_AGENT_URL in user_agent


def test_lyrics_are_stored_only_under_the_default_cache(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """Without a cache setting, lyrics land only under `.cache/lyrics/`."""
    _, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT))

    assert result.returncode == 0, result.stderr
    cache_dir = workdir / ".cache" / "lyrics"
    holders = files_containing(workdir, DUMMY_MARKER)
    assert holders
    assert all(cache_dir in path.parents for path in holders), holders


def test_the_default_cache_is_ignored_by_git() -> None:
    """The default cache `.cache/lyrics/` is listed in the repository's .gitignore."""
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert ".cache/lyrics/" in [line.strip() for line in ignored]


def test_the_cache_can_be_moved_under_the_runner_temp(
    workdir: Path,
    tmp_path: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """A cache under `$RUNNER_TEMP` gets the lyrics, and the workdir gets nothing."""
    _, url = lrclib
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    cache_dir = runner_temp / "lyrics"
    env = base_env(
        SLW_LYRICS_SOURCE="lrclib",
        SLW_LRCLIB_URL=url,
        SLW_LYRICS_CACHE_DIR=str(cache_dir),
        RUNNER_TEMP=str(runner_temp),
    )

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT))

    assert result.returncode == 0, result.stderr
    assert files_equal_to(cache_dir, DUMMY_LYRICS)
    assert list(workdir.rglob("*")) == []


@pytest.mark.parametrize(
    "case",
    ["outside", "escapes-with-dot-dot", "runner-temp-unset"],
)
def test_a_cache_outside_the_runner_temp_is_rejected(
    workdir: Path,
    tmp_path: Path,
    lrclib: tuple[StubLrclib, str],
    case: str,
) -> None:
    """A cache setting not under `$RUNNER_TEMP` ends with 2 and sends nothing."""
    stub, url = lrclib
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    settings = {
        "SLW_LYRICS_SOURCE": "lrclib",
        "SLW_LRCLIB_URL": url,
        "RUNNER_TEMP": str(runner_temp),
    }
    if case == "outside":
        settings["SLW_LYRICS_CACHE_DIR"] = str(tmp_path / "elsewhere")
    elif case == "escapes-with-dot-dot":
        settings["SLW_LYRICS_CACHE_DIR"] = str(runner_temp / ".." / "elsewhere")
    else:
        settings["SLW_LYRICS_CACHE_DIR"] = str(runner_temp / "lyrics")
        del settings["RUNNER_TEMP"]
    env = base_env(**settings)

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT))

    assert result.returncode == EXIT_USAGE, result.stderr
    assert stub.requests == []
    assert files_containing(tmp_path, DUMMY_MARKER) == []


def test_lyrics_never_reach_stdout_or_stderr(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """Neither a successful fetch nor its output streams carry the lyrics."""
    _, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (FOUND_TITLE, CREDIT), (MISSING_TITLE, CREDIT))

    assert result.returncode == 0, result.stderr
    # The lyrics really were fetched, so their absence below is meaningful.
    assert files_equal_to(workdir / ".cache" / "lyrics", DUMMY_LYRICS)
    assert_no_leak(result)


def test_a_broken_response_fails_without_quoting_the_body(
    workdir: Path,
    tmp_path: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """A body that is not JSON ends with 1, is not quoted, and is not stored."""
    stub, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (BROKEN_TITLE, CREDIT))

    assert len(stub.requests) == 1
    assert result.returncode == 1
    assert result.stderr.lstrip().startswith("error:"), result.stderr
    assert_no_leak(result)
    assert files_containing(tmp_path, DUMMY_MARKER) == []


def test_an_http_error_fails_without_quoting_the_body(
    workdir: Path,
    lrclib: tuple[StubLrclib, str],
) -> None:
    """An HTTP error status ends with 1 and its body does not reach the output."""
    stub, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)

    result = fetch(workdir, env, (ERROR_TITLE, CREDIT))

    assert len(stub.requests) == 1
    assert result.returncode == 1
    assert result.stderr.lstrip().startswith("error:"), result.stderr
    assert_no_leak(result)


@pytest.mark.parametrize("moved", [False, True], ids=["default-cache", "runner-temp"])
def test_clear_cache_deletes_the_cached_lyrics(
    workdir: Path,
    tmp_path: Path,
    source_dir: Path,
    *,
    moved: bool,
) -> None:
    """After `clear-cache`, no lyrics remain in the cache in use."""
    settings = {
        "SLW_LYRICS_SOURCE": "directory",
        "SLW_LYRICS_SOURCE_DIR": str(source_dir),
    }
    cache_dir = workdir / ".cache" / "lyrics"
    if moved:
        runner_temp = tmp_path / "runner-temp"
        runner_temp.mkdir()
        cache_dir = runner_temp / "lyrics"
        settings["RUNNER_TEMP"] = str(runner_temp)
        settings["SLW_LYRICS_CACHE_DIR"] = str(cache_dir)
    env = base_env(**settings)
    fetched = fetch(workdir, env, (FOUND_TITLE, CREDIT))
    assert fetched.returncode == 0, fetched.stderr
    assert files_containing(cache_dir, DUMMY_MARKER)

    cleared = run_lyrics(workdir, env, "clear-cache")

    assert cleared.returncode == 0, cleared.stderr
    assert_no_leak(cleared)
    assert files_containing(cache_dir, DUMMY_MARKER) == []
