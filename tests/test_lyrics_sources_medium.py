"""Medium tests of the lyrics sources that touch the file system or a local server."""

from __future__ import annotations

import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, ClassVar, override

import pytest

from slope_lyrics_wordcloud.lyrics import (
    DirectorySource,
    SourceError,
    main,
    urlopen_transport,
)
from tests.leak_checks import assert_raised_from_none_without_the_marker

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.medium

MARKER = "QZXDUMMYMARKER"
LYRICS = f"{MARKER} 青い傘が坂道を転がっていく\n{MARKER} まだ名前のない朝に"
TITLE = "ダミーの曲"
CREDIT = "日向坂46"
EXIT_FAILURE = 1
PROXY_VARIABLES = (
    "HTTP_PROXY",
    "http_proxy",
    "HTTPS_PROXY",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
)
LOOPBACK_HOSTS = "127.0.0.1,localhost"
# A body of this many bytes arrives over TRICKLE_BYTES * TRICKLE_INTERVAL_SECONDS.
TRICKLE_BYTES = 100
TRICKLE_INTERVAL_SECONDS = 0.05


class Reply:
    """What the local server answers with, and what it was asked."""

    def __init__(self) -> None:
        """Answer 200 with an empty body until told otherwise."""
        self.status = 200
        self.body = b""
        # What Content-Length announces, when it should differ from the body.
        self.declared_length: int | None = None
        self.user_agents: list[str] = []


class ReplyHandler(BaseHTTPRequestHandler):
    """Answer every GET with the prepared reply."""

    reply: ClassVar[Reply]

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def do_GET(self) -> None:
        """Send the prepared status and body."""
        self.reply.user_agents.append(self.headers.get("User-Agent", ""))
        self.send_response(self.reply.status)
        length = self.reply.declared_length
        if length is None:
            length = len(self.reply.body)
        self.send_header("Content-Length", str(length))
        self.end_headers()
        self.wfile.write(self.reply.body)


def bypass_proxies_for_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep urllib from sending loopback requests through a proxy of the machine."""
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", LOOPBACK_HOSTS)
    monkeypatch.setenv("no_proxy", LOOPBACK_HOSTS)


@pytest.fixture
def loopback_server() -> Iterator[tuple[Reply, str]]:
    """Serve the prepared reply on a free local port, leaving the proxy settings."""
    reply = Reply()
    handler = type("BoundReplyHandler", (ReplyHandler,), {"reply": reply})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield reply, f"http://127.0.0.1:{httpd.server_address[1]}/api/search"
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.fixture
def server(
    monkeypatch: pytest.MonkeyPatch,
    loopback_server: tuple[Reply, str],
) -> tuple[Reply, str]:
    """Serve the prepared reply without a proxy of the machine in the way."""
    bypass_proxies_for_loopback(monkeypatch)
    return loopback_server


def test_the_transport_returns_the_body_and_sends_the_headers(
    server: tuple[Reply, str],
) -> None:
    """A 200 answer gives back its body, and the headers reach the server."""
    reply, url = server
    reply.body = b"[]"

    body = urlopen_transport(url, {"User-Agent": "dummy-agent"})

    assert body == b"[]"
    assert reply.user_agents == ["dummy-agent"]


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_a_loopback_request_is_not_sent_through_a_proxy(
    loopback_server: tuple[Reply, str],
    monkeypatch: pytest.MonkeyPatch,
    host: str,
) -> None:
    """A proxy in the environment must not carry requests to the local machine."""
    reply, url = loopback_server
    reply.body = b"[]"
    # urlopen reads the proxy settings once and keeps its opener, so an earlier
    # test would otherwise decide what this one sees.
    monkeypatch.setattr("urllib.request._opener", None)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    # The probe stays bound but never listens, so a request sent to the proxy fails.
    with socket.socket() as dead_proxy:
        dead_proxy.bind(("127.0.0.1", 0))
        proxy_url = f"http://127.0.0.1:{dead_proxy.getsockname()[1]}"
        for name in PROXY_VARIABLES:
            monkeypatch.setenv(name, proxy_url)

        body = urlopen_transport(url.replace("127.0.0.1", host), {})

    assert body == b"[]"


@pytest.mark.parametrize("status", [404, 429, 500, 503])
def test_the_transport_reports_an_http_error_without_the_body(
    server: tuple[Reply, str],
    status: int,
) -> None:
    """An error status raises an error that names the status and not the body."""
    reply, url = server
    reply.status = status
    reply.body = f"server error {LYRICS}".encode()

    with pytest.raises(SourceError) as raised:
        urlopen_transport(url, {})

    assert str(status) in str(raised.value)
    # urllib's HTTPError keeps the response body open, so it must not be chained.
    assert_raised_from_none_without_the_marker(raised.value, MARKER)


def test_a_404_from_the_source_ends_the_command_with_one_and_no_body(
    server: tuple[Reply, str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command reports the status of an error answer and never its body."""
    reply, url = server
    reply.status = 404
    reply.body = f"not found {LYRICS}".encode()
    base_url = url.removesuffix("/api/search")
    env = {"SLW_LYRICS_SOURCE": "lrclib", "SLW_LRCLIB_URL": base_url}

    code = main(["fetch", "--song", TITLE, CREDIT], env=env, cwd=tmp_path)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.err.startswith("error:")
    assert "404" in captured.err
    assert MARKER not in captured.err
    assert captured.out == ""


def test_the_transport_reports_a_body_cut_short_without_quoting_it(
    server: tuple[Reply, str],
) -> None:
    """A connection that ends before Content-Length bytes is an error of the source."""
    reply, url = server
    reply.body = f"cut {LYRICS}".encode()
    reply.declared_length = len(reply.body) + 100

    with pytest.raises(SourceError) as raised:
        urlopen_transport(url, {})

    # IncompleteRead keeps the bytes read so far in .partial, so it must not be chained.
    assert_raised_from_none_without_the_marker(raised.value, MARKER)


class TrickleHandler(BaseHTTPRequestHandler):
    """Announce a body and send it one byte at a time, never going quiet."""

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def do_GET(self) -> None:
        """Send a byte every TRICKLE_INTERVAL_SECONDS until the client hangs up."""
        self.send_response(200)
        self.send_header("Content-Length", str(TRICKLE_BYTES))
        self.end_headers()
        data = MARKER.encode()
        try:
            for index in range(TRICKLE_BYTES):
                self.wfile.write(data[index % len(data) :][:1])
                time.sleep(TRICKLE_INTERVAL_SECONDS)
        except OSError:
            return


@pytest.fixture
def trickle_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Serve a body that takes TRICKLE_BYTES * TRICKLE_INTERVAL_SECONDS to arrive."""
    bypass_proxies_for_loopback(monkeypatch)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), TrickleHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}/api/search"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_transport_gives_up_on_a_body_that_trickles_past_the_deadline(
    trickle_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cutoff covers the whole answer, not each wait for the next bytes."""
    # Every byte arrives well inside the per-read wait, so only a deadline over the
    # whole request can stop this answer, which takes 5 s against a 0.3 s cutoff.
    monkeypatch.setattr("slope_lyrics_wordcloud.lyrics.REQUEST_TIMEOUT_SECONDS", 0.3)
    started = time.monotonic()

    with pytest.raises(SourceError) as raised:
        urlopen_transport(trickle_server, {})

    assert time.monotonic() - started < TRICKLE_BYTES * TRICKLE_INTERVAL_SECONDS / 2
    assert_raised_from_none_without_the_marker(raised.value, MARKER)


@pytest.mark.parametrize(
    "url",
    [f"{MARKER}-without-a-scheme", f"http://[::1/{MARKER}"],
    ids=["no-scheme", "broken-host"],
)
def test_the_transport_reports_a_url_it_cannot_open_without_quoting_it(
    url: str,
) -> None:
    """The ValueError of urllib repeats the URL, so the error must not chain it."""
    with pytest.raises(SourceError) as raised:
        urlopen_transport(url, {})

    assert_raised_from_none_without_the_marker(raised.value, MARKER)


def test_the_transport_reports_an_unreachable_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refused connection is an error of the source, not a crash."""
    bypass_proxies_for_loopback(monkeypatch)
    # The probe stays bound but never listens, so nothing else can take the port
    # and the connection is refused for as long as the call runs.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

        with pytest.raises(SourceError):
            urlopen_transport(f"http://127.0.0.1:{port}/api/search", {})


def write_song(root: Path, credit: str, title: str, content: bytes) -> None:
    """Put a song file where the directory source looks for it."""
    song_dir = root / credit
    song_dir.mkdir(parents=True, exist_ok=True)
    (song_dir / f"{title}.txt").write_bytes(content)


def test_the_directory_source_reads_the_file_of_the_title_and_credit(
    tmp_path: Path,
) -> None:
    """The lyrics are the UTF-8 text of <dir>/<credit>/<title>.txt."""
    write_song(tmp_path, CREDIT, TITLE, LYRICS.encode())
    write_song(tmp_path, "けやき坂46", TITLE, b"another")

    assert DirectorySource(tmp_path).fetch(TITLE, CREDIT) == LYRICS


def test_windows_line_endings_in_a_file_read_as_newlines(tmp_path: Path) -> None:
    """A file saved with CRLF gives the same text as one saved with LF."""
    crlf = f"{MARKER} first line\r\n{MARKER} second line\r\n"
    write_song(tmp_path, CREDIT, TITLE, crlf.encode())

    lf = f"{MARKER} first line\n{MARKER} second line\n"
    assert DirectorySource(tmp_path).fetch(TITLE, CREDIT) == lf


def test_a_missing_file_means_not_found(tmp_path: Path) -> None:
    """No file for the song is not an error."""
    assert DirectorySource(tmp_path).fetch(TITLE, CREDIT) is None


def test_an_empty_file_means_not_found(tmp_path: Path) -> None:
    """A file without text has no lyrics."""
    write_song(tmp_path, CREDIT, TITLE, b"")

    assert DirectorySource(tmp_path).fetch(TITLE, CREDIT) is None


def test_a_directory_named_like_the_song_file_means_not_found(
    tmp_path: Path,
) -> None:
    """Only a regular file can hold lyrics."""
    (tmp_path / CREDIT / f"{TITLE}.txt").mkdir(parents=True)

    assert DirectorySource(tmp_path).fetch(TITLE, CREDIT) is None


def test_a_title_cannot_reach_files_outside_the_directory(tmp_path: Path) -> None:
    """A title with parent-directory parts finds nothing, even if the file exists."""
    root = tmp_path / "source"
    write_song(root, CREDIT, TITLE, b"inside")
    (tmp_path / "outside.txt").write_bytes(LYRICS.encode())

    assert DirectorySource(root).fetch("../../outside", CREDIT) is None


def test_a_file_that_is_not_utf8_is_rejected_without_quoting_it(
    tmp_path: Path,
) -> None:
    """The decode error carries the bytes, so the error must not chain it."""
    write_song(tmp_path, CREDIT, TITLE, b"\xff\xfe" + MARKER.encode())

    with pytest.raises(SourceError) as raised:
        DirectorySource(tmp_path).fetch(TITLE, CREDIT)

    # UnicodeDecodeError holds the bytes in .object, so it must not be chained.
    assert_raised_from_none_without_the_marker(raised.value, MARKER)


def test_a_file_that_cannot_be_read_is_rejected_without_quoting_the_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An OSError names the path and may repeat text, so the error must not chain it."""
    write_song(tmp_path, CREDIT, TITLE, LYRICS.encode())

    def refuse(self: Path, *_arguments: object, **_options: object) -> str:
        raise PermissionError(13, f"access denied {MARKER}", str(self))

    monkeypatch.setattr("pathlib.Path.read_text", refuse)

    with pytest.raises(SourceError) as raised:
        DirectorySource(tmp_path).fetch(TITLE, CREDIT)

    assert_raised_from_none_without_the_marker(raised.value, MARKER)
