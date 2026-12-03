"""Acceptance test for Issue #4: a command that surveys how many songs a source has."""

# The checks observe the project from the outside. They run the command
# `python -m slope_lyrics_wordcloud.survey` in a throwaway working directory,
# hand it song lists written as CSV files, choose the source through
# environment variables, and stand in for LRCLIB with a local HTTP server, so
# nothing here reaches the network.
#
# Every lyric and every song title used here is invented dummy text written for
# this test. Each lyric line is unlike any real song, so a leak of the lyrics
# into the output or onto the disk can be found by searching for the lines.
# The checks of the repository's own song lists read the real files under
# `data/songs/`; those files hold titles only, never lyrics.
# Docstrings stay on one line so that either rule of the D212/D213 pair holds.

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, override
from urllib.parse import parse_qs, urlparse

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 120
EXIT_SOURCE_ERROR = 1
EXIT_USAGE = 2

HEADER = (
    "title",
    "credit",
    "release",
    "release_type",
    "track_type",
    "release_date",
    "generation",
)
HEADER_LINE = ",".join(HEADER)
CREDITS = ("乃木坂46", "欅坂46", "櫻坂46", "けやき坂46", "日向坂46")
HINATA = "日向坂46"
HIRAGANA = "けやき坂46"
RELEASE_TYPES = ("single", "album", "digital")
TRACK_TYPES = ("title", "coupling", "album")

REPOSITORY_SONG_LISTS = {
    HIRAGANA: ROOT / "data" / "songs" / "hiragana-keyakizaka46.csv",
    HINATA: ROOT / "data" / "songs" / "hinatazaka46.csv",
}

# Titles the stand-in sources answer in a fixed way.
FOUND_TITLE = "見つかるダミーの曲"
FOUND_TITLE_2 = "もう一つ見つかるダミーの曲"
EMPTY_TITLE = "歌詞が空のダミーの曲"
MISSING_TITLE = "どこにも無いダミーの曲"
BROKEN_TITLE = "壊れた応答のダミーの曲"
NOT_ARRAY_TITLE = "配列でない応答のダミーの曲"
ERROR_TITLE = "エラーになるダミーの曲"

# Invented lines; the blank line is there because blank lines are exempt.
DUMMY_LINES = (
    "QZXDUMMY 青い傘が坂道を転がっていく",
    "まだ名前のない朝に 手紙を折りたたむ QZXDUMMY",
    "QZXDUMMY 七つ目の信号で 影だけが先に笑った",
)
DUMMY_LYRICS = f"{DUMMY_LINES[0]}\n{DUMMY_LINES[1]}\n\n{DUMMY_LINES[2]}"

PREVIOUS_OUTPUT = '{"previous": "kept as it was"}\n'


class StubHandler(BaseHTTPRequestHandler):
    """Answer `/api/search` the way LRCLIB does, with dummy lyrics."""

    requests: ClassVar[list[str]]

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def do_GET(self) -> None:
        """Return a result list, or a broken answer, for the requested track name."""
        url = urlparse(self.path)
        track = parse_qs(url.query).get("track_name", [""])[0]
        self.requests.append(track)
        status = 200
        if url.path != "/api/search":
            status = 404
            body = b"[]"
        elif track == BROKEN_TITLE:
            # Not JSON, and it carries the dummy lyrics: a parser that quotes
            # the body in its error message would leak them.
            body = f"<html>{DUMMY_LYRICS}".encode()
        elif track == NOT_ARRAY_TITLE:
            body = json.dumps({"id": 1, "plainLyrics": DUMMY_LYRICS}).encode()
        elif track == ERROR_TITLE:
            status = 500
            body = f"server error {DUMMY_LYRICS}".encode()
        elif track in {MISSING_TITLE, EMPTY_TITLE}:
            body = b"[]"
        else:
            body = json.dumps([{"id": 1, "plainLyrics": DUMMY_LYRICS}]).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def lrclib() -> Iterator[tuple[list[str], str]]:
    """Serve the stand-in LRCLIB on a free local port and record the titles asked."""
    requests: list[str] = []
    handler = type("BoundStubHandler", (StubHandler,), {"requests": requests})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield requests, f"http://{host!s}:{port}"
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
        for title in (FOUND_TITLE, FOUND_TITLE_2):
            (song_dir / f"{title}.txt").write_text(DUMMY_LYRICS, encoding="utf-8")
        (song_dir / f"{EMPTY_TITLE}.txt").write_text("", encoding="utf-8")
    return path


@pytest.fixture
def directory_env(source_dir: Path) -> dict[str, str]:
    """Select the directory source, which never touches the network."""
    return directory_source(source_dir)


def directory_source(source_dir: Path) -> dict[str, str]:
    """Build the environment that reads lyrics from the given directory."""
    return base_env(
        SLW_LYRICS_SOURCE="directory",
        SLW_LYRICS_SOURCE_DIR=str(source_dir),
    )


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


def row(title: str, credit: str = HINATA, **values: str) -> dict[str, str]:
    """Return one valid song-list row, with the given values replaced."""
    result = {
        "title": title,
        "credit": credit,
        "release": "ダミーの作品",
        "release_type": "single",
        "track_type": "title",
        "release_date": "2020-01-01",
        "generation": "",
    }
    result.update(values)
    return result


def write_songs(
    path: Path,
    rows: Sequence[dict[str, str]],
    header: Sequence[str] = HEADER,
) -> Path:
    """Write a song list as UTF-8 CSV with the header on the first line."""
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        for values in rows:
            writer.writerow([values.get(column, "") for column in header])
    return path


def run_survey(
    workdir: Path,
    env: dict[str, str],
    songs: Sequence[Path],
    output: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the survey command with one `--songs` per song list."""
    args: list[str] = []
    for path in songs:
        args.extend(["--songs", str(path)])
    args.extend(["--output", str(output)])
    return subprocess.run(  # noqa: S603  # the command line is built from constants
        [sys.executable, "-m", "slope_lyrics_wordcloud.survey", *args],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_SECONDS,
        check=False,
    )


def read_output(output: Path) -> dict[str, object]:
    """Read the coverage JSON the command wrote."""
    data: dict[str, object] = json.loads(output.read_text(encoding="utf-8"))
    return data


def leaked_lines(text: str) -> list[str]:
    """List the non-blank dummy lyric lines that appear in the text."""
    return [line for line in DUMMY_LINES if line in text]


def files_holding_lyrics(directory: Path) -> list[Path]:
    """List the files under the directory whose bytes hold a dummy lyric line."""
    needles = [line.encode() for line in DUMMY_LINES]
    return [
        path
        for path in directory.rglob("*")
        if path.is_file() and any(needle in path.read_bytes() for needle in needles)
    ]


def prepare_output(workdir: Path, *, existing: bool) -> Path:
    """Return the `--output` path, created beforehand only when asked."""
    output = workdir / "coverage.json"
    if existing:
        output.write_text(PREVIOUS_OUTPUT, encoding="utf-8")
    return output


def assert_rejected(
    result: subprocess.CompletedProcess[str],
    output: Path,
    expected_code: int,
    *,
    existing: bool,
) -> None:
    """Check the exit code, that no JSON was written, and that nothing leaked."""
    assert result.returncode == expected_code, result.stderr
    if existing:
        assert output.read_text(encoding="utf-8") == PREVIOUS_OUTPUT
    else:
        assert not output.exists()
    assert leaked_lines(result.stdout) == []
    assert leaked_lines(result.stderr) == []


EXISTING = pytest.mark.parametrize(
    "existing",
    [False, True],
    ids=["no-output-before", "output-before"],
)


def test_the_json_carries_total_found_and_an_unrounded_rate(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
) -> None:
    """One song list gives `total`, `found` and `rate = found / total` unrounded."""
    songs = write_songs(
        tmp_path / "songs.csv",
        [row(FOUND_TITLE), row(MISSING_TITLE), row(FOUND_TITLE_2)],
    )
    output = workdir / "coverage.json"

    result = run_survey(workdir, directory_env, [songs], output)

    assert result.returncode == 0, result.stderr
    data = read_output(output)
    assert data["total"] == 3  # noqa: PLR2004  # three rows in the list
    assert data["found"] == 2  # noqa: PLR2004  # two of them have lyrics
    assert data["rate"] == 2 / 3


def test_several_song_lists_are_counted_together(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
) -> None:
    """`total` and `found` add up the songs of every `--songs` file."""
    hiragana = write_songs(
        tmp_path / "hiragana.csv",
        [row(FOUND_TITLE, HIRAGANA), row(EMPTY_TITLE, HIRAGANA)],
    )
    hinata = write_songs(
        tmp_path / "hinata.csv",
        [row(FOUND_TITLE), row(FOUND_TITLE_2), row(MISSING_TITLE)],
    )
    output = workdir / "coverage.json"

    result = run_survey(workdir, directory_env, [hiragana, hinata], output)

    assert result.returncode == 0, result.stderr
    data = read_output(output)
    assert data["total"] == 5  # noqa: PLR2004  # two rows plus three rows
    assert data["found"] == 3  # noqa: PLR2004  # one found plus two found
    assert data["rate"] == 3 / 5


def test_not_found_lists_titles_in_songs_order_then_row_order(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
) -> None:
    """`not_found` follows the `--songs` order, and the row order inside each file."""
    # The titles are chosen so that neither sorting by title nor by file name
    # gives the expected order.
    first = write_songs(
        tmp_path / "b-first.csv",
        [
            row("ダミーの曲う", HIRAGANA),
            row(FOUND_TITLE, HIRAGANA),
            row("ダミーの曲あ", HIRAGANA),
        ],
    )
    second = write_songs(
        tmp_path / "a-second.csv",
        [row("ダミーの曲え"), row(EMPTY_TITLE), row(FOUND_TITLE), row("ダミーの曲い")],
    )
    output = workdir / "coverage.json"

    result = run_survey(workdir, directory_env, [first, second], output)

    assert result.returncode == 0, result.stderr
    assert read_output(output)["not_found"] == [
        "ダミーの曲う",
        "ダミーの曲あ",
        "ダミーの曲え",
        EMPTY_TITLE,
        "ダミーの曲い",
    ]


@pytest.mark.parametrize(
    "case",
    [("directory", "directory"), ("lrclib", "lrclib"), (None, "lrclib")],
    ids=["directory", "lrclib", "unset"],
)
def test_source_names_the_selected_source(
    workdir: Path,
    tmp_path: Path,
    source_dir: Path,
    lrclib: tuple[list[str], str],
    case: tuple[str | None, str],
) -> None:
    """`source` is the value of `SLW_LYRICS_SOURCE`, and `lrclib` when it is unset."""
    setting, expected = case
    _, url = lrclib
    settings = {"SLW_LYRICS_SOURCE_DIR": str(source_dir), "SLW_LRCLIB_URL": url}
    if setting is not None:
        settings["SLW_LYRICS_SOURCE"] = setting
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE)])
    output = workdir / "coverage.json"

    result = run_survey(workdir, base_env(**settings), [songs], output)

    assert result.returncode == 0, result.stderr
    assert read_output(output)["source"] == expected


def test_stdout_is_one_line_of_counts(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
) -> None:
    """On success stdout is exactly `total=N found=M not-found=K` and a newline."""
    songs = write_songs(
        tmp_path / "songs.csv",
        [row(FOUND_TITLE), row(MISSING_TITLE), row(EMPTY_TITLE), row(FOUND_TITLE_2)],
    )
    output = workdir / "coverage.json"

    result = run_survey(workdir, directory_env, [songs], output)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "total=4 found=2 not-found=2\n"


@pytest.mark.parametrize("source", ["directory", "lrclib"])
def test_lyrics_reach_neither_the_outputs_nor_the_cache(
    workdir: Path,
    tmp_path: Path,
    source_dir: Path,
    lrclib: tuple[list[str], str],
    source: str,
) -> None:
    """No lyric line shows up in the JSON, stdout, stderr or the lyrics cache."""
    _, url = lrclib
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    cache_dir = runner_temp / "lyrics"
    env = base_env(
        SLW_LYRICS_SOURCE=source,
        SLW_LYRICS_SOURCE_DIR=str(source_dir),
        SLW_LRCLIB_URL=url,
        SLW_LYRICS_CACHE_DIR=str(cache_dir),
        RUNNER_TEMP=str(runner_temp),
    )
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE), row(MISSING_TITLE)])
    output = workdir / "coverage.json"

    result = run_survey(workdir, env, [songs], output)

    assert result.returncode == 0, result.stderr
    # The lyrics really were found, so their absence below is meaningful.
    assert read_output(output)["found"] == 1
    assert leaked_lines(output.read_text(encoding="utf-8")) == []
    assert leaked_lines(result.stdout) == []
    assert leaked_lines(result.stderr) == []
    assert files_holding_lyrics(cache_dir) == []


@pytest.mark.parametrize(
    "header",
    [
        ("credit", "title", *HEADER[2:]),
        HEADER[:-1],
        (*HEADER, "lyrics"),
        ("曲名", *HEADER[1:]),
    ],
    ids=["reordered", "missing-column", "extra-column", "renamed-column"],
)
@EXISTING
def test_a_different_header_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    header: tuple[str, ...],
    *,
    existing: bool,
) -> None:
    """A header other than the song-list header ends with 2 and writes no JSON."""
    values = row(FOUND_TITLE) | {"曲名": FOUND_TITLE, "lyrics": "ダミー"}
    songs = write_songs(tmp_path / "songs.csv", [values], header=header)
    output = prepare_output(workdir, existing=existing)

    result = run_survey(workdir, directory_env, [songs], output)

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


@pytest.mark.parametrize(
    "row_credits",
    [(HINATA, HIRAGANA), ("ダミー坂46",), (HINATA, "ダミー坂46")],
    ids=["mixed-credits", "unknown-credit", "unknown-credit-in-second-row"],
)
@EXISTING
def test_a_wrong_credit_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    row_credits: tuple[str, ...],
    *,
    existing: bool,
) -> None:
    """Mixed credits in one file, or a credit outside the table, end with 2."""
    rows = [
        row(f"{FOUND_TITLE}{index}", credit) for index, credit in enumerate(row_credits)
    ]
    songs = write_songs(tmp_path / "songs.csv", rows)
    output = prepare_output(workdir, existing=existing)

    result = run_survey(workdir, directory_env, [songs], output)

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


def survey_with_value(
    workdir: Path,
    tmp_path: Path,
    env: dict[str, str],
    change: dict[str, str],
    *,
    existing: bool,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Survey a list whose second row has the given values changed."""
    rows = [row(FOUND_TITLE), row(FOUND_TITLE_2, **change)]
    songs = write_songs(tmp_path / "songs.csv", rows)
    output = prepare_output(workdir, existing=existing)
    return run_survey(workdir, env, [songs], output), output


@pytest.mark.parametrize("value", ["ep", "Single", " single", ""])
@EXISTING
def test_a_wrong_release_type_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    value: str,
    *,
    existing: bool,
) -> None:
    """A `release_type` other than single, album or digital ends with 2."""
    result, output = survey_with_value(
        workdir,
        tmp_path,
        directory_env,
        {"release_type": value},
        existing=existing,
    )

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


@pytest.mark.parametrize("value", ["unit", "Title", "title ", ""])
@EXISTING
def test_a_wrong_track_type_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    value: str,
    *,
    existing: bool,
) -> None:
    """A `track_type` other than title, coupling or album ends with 2."""
    result, output = survey_with_value(
        workdir,
        tmp_path,
        directory_env,
        {"track_type": value},
        existing=existing,
    )

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


@pytest.mark.parametrize(
    "value",
    [
        "2026-02-30",
        "2025-02-29",
        "2026-13-01",
        "2026/01/01",
        "2026-1-01",
        "20260101",
        "",
    ],
)
@EXISTING
def test_a_wrong_release_date_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    value: str,
    *,
    existing: bool,
) -> None:
    """A `release_date` not of the `YYYY-MM-DD` form or not a real date ends with 2."""
    result, output = survey_with_value(
        workdir,
        tmp_path,
        directory_env,
        {"release_date": value},
        existing=existing,
    )

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


@pytest.mark.parametrize("value", ["0", "01", "+2", "-1", "1.0", "二", " 2"])
@EXISTING
def test_a_wrong_generation_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    value: str,
    *,
    existing: bool,
) -> None:
    """A `generation` neither blank nor a positive integer like `2` ends with 2."""
    result, output = survey_with_value(
        workdir,
        tmp_path,
        directory_env,
        {"generation": value},
        existing=existing,
    )

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


@pytest.mark.parametrize("value", ["2", "12"])
def test_a_generation_of_the_right_form_is_accepted(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    value: str,
) -> None:
    """A positive integer without a leading 0 is a generation the command accepts."""
    # The counterpart of the rejections above: a blank generation is covered by
    # every other check, since `row` leaves it blank.
    result, output = survey_with_value(
        workdir,
        tmp_path,
        directory_env,
        {"generation": value},
        existing=False,
    )

    assert result.returncode == 0, result.stderr
    assert read_output(output)["total"] == 2  # noqa: PLR2004  # both rows are counted


@pytest.mark.parametrize("across_files", [False, True], ids=["same-file", "two-files"])
@EXISTING
def test_a_title_repeated_under_one_credit_is_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    *,
    across_files: bool,
    existing: bool,
) -> None:
    """The same title twice under the same credit ends with 2 and writes no JSON."""
    if across_files:
        song_lists = [
            write_songs(tmp_path / "first.csv", [row(FOUND_TITLE)]),
            write_songs(
                tmp_path / "second.csv",
                [row(FOUND_TITLE_2), row(FOUND_TITLE)],
            ),
        ]
    else:
        rows = [row(FOUND_TITLE), row(FOUND_TITLE_2), row(FOUND_TITLE)]
        song_lists = [write_songs(tmp_path / "songs.csv", rows)]
    output = prepare_output(workdir, existing=existing)

    result = run_survey(workdir, directory_env, song_lists, output)

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


def test_titles_that_are_not_the_same_string_are_kept_apart(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
) -> None:
    """Only an exact match under one credit is a repeat; other pairs are counted."""
    hiragana = write_songs(tmp_path / "hiragana.csv", [row(FOUND_TITLE, HIRAGANA)])
    # Full-width and half-width letters, and an added space, differ as strings.
    hinata = write_songs(
        tmp_path / "hinata.csv",
        [
            row(FOUND_TITLE),
            row("ダミーの曲A"),
            row("ダミーの曲Ａ"),
            row("ダミーの曲 A"),
        ],
    )
    output = workdir / "coverage.json"

    result = run_survey(workdir, directory_env, [hiragana, hinata], output)

    assert result.returncode == 0, result.stderr
    assert read_output(output)["total"] == 5  # noqa: PLR2004  # no row repeats


@pytest.mark.parametrize("files", [1, 2], ids=["one-file", "two-files"])
@EXISTING
def test_song_lists_without_songs_are_rejected(
    workdir: Path,
    tmp_path: Path,
    directory_env: dict[str, str],
    files: int,
    *,
    existing: bool,
) -> None:
    """Song lists that hold no song between them end with 2 and write no JSON."""
    song_lists = [
        write_songs(tmp_path / f"empty{index}.csv", []) for index in range(files)
    ]
    output = prepare_output(workdir, existing=existing)

    result = run_survey(workdir, directory_env, song_lists, output)

    assert_rejected(result, output, EXIT_USAGE, existing=existing)


@pytest.mark.parametrize(
    "title",
    [BROKEN_TITLE, NOT_ARRAY_TITLE, ERROR_TITLE],
    ids=["not-json", "not-an-array", "http-500"],
)
@EXISTING
def test_a_broken_or_failing_lrclib_is_rejected(
    workdir: Path,
    tmp_path: Path,
    lrclib: tuple[list[str], str],
    title: str,
    *,
    existing: bool,
) -> None:
    """A body that is not JSON, not an array, or an HTTP 500 ends with 1."""
    requests, url = lrclib
    env = base_env(SLW_LYRICS_SOURCE="lrclib", SLW_LRCLIB_URL=url)
    songs = write_songs(tmp_path / "songs.csv", [row(title)])
    output = prepare_output(workdir, existing=existing)

    result = run_survey(workdir, env, [songs], output)

    assert requests == [title]
    assert_rejected(result, output, EXIT_SOURCE_ERROR, existing=existing)


def read_repository_rows(credit: str) -> list[dict[str, str]]:
    """Read the rows of the repository's song list for the credit."""
    path = REPOSITORY_SONG_LISTS[credit]
    assert path.is_file(), f"{path} is missing"
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("credit", list(REPOSITORY_SONG_LISTS))
def test_the_repository_song_list_starts_with_the_header(credit: str) -> None:
    """Each repository song list exists, and its first line is the song-list header."""
    path = REPOSITORY_SONG_LISTS[credit]
    assert path.is_file(), f"{path} is missing"

    first_line = path.read_text(encoding="utf-8").splitlines()[0]

    assert first_line == HEADER_LINE


@pytest.mark.parametrize("credit", list(REPOSITORY_SONG_LISTS))
def test_the_repository_song_list_has_one_credit(credit: str) -> None:
    """Every row of a repository song list carries the credit assigned to the file."""
    rows = read_repository_rows(credit)

    assert rows
    assert {values["credit"] for values in rows} == {credit}


def value_errors(values: dict[str, str]) -> list[str]:
    """List the columns of a row whose value does not have the song-list form."""
    errors = [column for column in ("title", "release") if not values.get(column)]
    if values.get("credit") not in CREDITS:
        errors.append("credit")
    if values.get("release_type") not in RELEASE_TYPES:
        errors.append("release_type")
    if values.get("track_type") not in TRACK_TYPES:
        errors.append("track_type")
    released = values.get("release_date") or ""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", released):
        errors.append("release_date")
    else:
        try:
            date.fromisoformat(released)
        except ValueError:
            errors.append("release_date")
    if not re.fullmatch(r"(?:[1-9][0-9]*)?", values.get("generation") or ""):
        errors.append("generation")
    return errors


@pytest.mark.parametrize("credit", list(REPOSITORY_SONG_LISTS))
def test_every_repository_row_has_values_of_the_song_list_form(credit: str) -> None:
    """Every value of every row in a repository song list has the documented form."""
    rows = read_repository_rows(credit)

    wrong = {
        values.get("title") or f"row {index}": errors
        for index, values in enumerate(rows, start=2)
        if (errors := value_errors(values))
    }

    assert rows
    assert wrong == {}


@pytest.mark.parametrize("credit", list(REPOSITORY_SONG_LISTS))
def test_no_title_repeats_in_a_repository_song_list(credit: str) -> None:
    """No title appears twice, as the exact same string, in a repository song list."""
    titles = [values["title"] for values in read_repository_rows(credit)]

    repeated = sorted({title for title in titles if titles.count(title) > 1})

    assert titles
    assert repeated == []


def test_the_repository_song_lists_survey_successfully(
    workdir: Path,
    tmp_path: Path,
) -> None:
    """Both repository song lists, with an empty directory source, end with 0."""
    for path in REPOSITORY_SONG_LISTS.values():
        assert path.is_file(), f"{path} is missing"
    empty_source = tmp_path / "empty-source"
    empty_source.mkdir()
    env = directory_source(empty_source)
    output = workdir / "coverage.json"

    result = run_survey(workdir, env, list(REPOSITORY_SONG_LISTS.values()), output)

    assert result.returncode == 0, result.stderr
