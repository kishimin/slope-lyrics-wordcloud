"""Medium tests of the lyrics command, run in-process against a directory source."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lyrics import (
    DirectorySource,
    LrclibSource,
    Settings,
    build_source,
    main,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

pytestmark = pytest.mark.medium

EXIT_FAILURE = 1
EXIT_USAGE = 2
MARKER = "QZXDUMMYMARKER"
LYRICS = f"{MARKER} 青い傘が坂道を転がっていく"
FOUND = "ダミーの曲"
MISSING = "存在しないダミーの曲"
EMPTY = "歌詞が空のダミーの曲"
BROKEN = "壊れたファイルのダミーの曲"
CREDIT = "日向坂46"
LONE_SURROGATE = "\ud800"


@pytest.fixture
def source_dir(tmp_path: Path) -> Path:
    """Hold dummy song files where the directory source looks."""
    credit_dir = tmp_path / "source" / CREDIT
    credit_dir.mkdir(parents=True)
    (credit_dir / f"{FOUND}.txt").write_text(LYRICS, encoding="utf-8")
    (credit_dir / f"{EMPTY}.txt").write_text("", encoding="utf-8")
    (credit_dir / f"{BROKEN}.txt").write_bytes(b"\xff" + MARKER.encode())
    return tmp_path / "source"


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    """Stand in for the working directory of the command."""
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def env(source_dir: Path) -> dict[str, str]:
    """Select the directory source."""
    return {"SLW_LYRICS_SOURCE": "directory", "SLW_LYRICS_SOURCE_DIR": str(source_dir)}


def cached_texts(cwd: Path) -> list[str]:
    """Read every file below the default cache."""
    cache_dir = cwd / ".cache" / "lyrics"
    return [
        path.read_text(encoding="utf-8")
        for path in cache_dir.rglob("*")
        if path.is_file()
    ]


def test_fetch_caches_found_songs_and_prints_only_the_counts(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing and empty songs are counted as not found, and the exit code is 0."""
    argv = ["fetch", "--song", FOUND, CREDIT, "--song", MISSING, CREDIT]
    argv += ["--song", EMPTY, CREDIT]

    code = main(argv, env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "found=1 not-found=2\n"
    assert captured.err == ""
    assert cached_texts(cwd) == [LYRICS]


@pytest.mark.parametrize(
    "credit",
    ["乃木坂46", "欅坂46", "櫻坂46", "けやき坂46", "日向坂46"],
)
def test_every_credit_of_the_design_table_is_accepted(
    cwd: Path,
    env: dict[str, str],
    credit: str,
) -> None:
    """The five credits of docs/design.md are valid."""
    assert main(["fetch", "--song", FOUND, credit], env=env, cwd=cwd) == 0


def test_an_unknown_credit_is_a_usage_error_that_fetches_nothing(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A credit outside the table ends with 2 before any song is looked up."""
    argv = ["fetch", "--song", FOUND, CREDIT, "--song", FOUND, "某坂46"]

    code = main(argv, env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.err.startswith("error:")
    assert captured.out == ""
    assert cached_texts(cwd) == []


@pytest.mark.parametrize(
    "argv",
    [[], ["fetch"], ["fetch", "--song", FOUND], ["unknown-command"]],
    ids=["no-command", "no-song", "song-without-credit", "unknown-command"],
)
def test_wrong_arguments_are_a_usage_error(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    """Bad arguments end with 2 and an error line."""
    code = main(argv, env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.err.startswith("error:")
    assert captured.out == ""


def test_a_wrong_setting_is_a_usage_error(
    cwd: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An unknown source ends with 2 and an error line."""
    code = main(
        ["fetch", "--song", FOUND, CREDIT],
        env={"SLW_LYRICS_SOURCE": "somewhere-else"},
        cwd=cwd,
    )

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.err.startswith("error:")


def test_an_unusable_source_ends_with_one_and_leaks_nothing(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A source error ends with 1, an error line and no lyrics in the output."""
    code = main(["fetch", "--song", BROKEN, CREDIT], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.err.startswith("error:")
    assert captured.out == ""
    assert MARKER not in captured.err


def test_lyrics_that_cannot_be_written_as_utf8_end_with_one_and_leak_nothing(
    cwd: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lone surrogate in a JSON answer is an error line, not a traceback."""
    # json.loads turns the escape "\ud800" into a lone surrogate, which has no UTF-8.
    body = json.dumps([{"plainLyrics": f"{MARKER} {LONE_SURROGATE}"}]).encode()

    def answer(_url: str, _headers: Mapping[str, str]) -> bytes:
        return body

    source = LrclibSource("http://lrclib.test", transport=answer)

    def build_the_source(_settings: Settings) -> LrclibSource:
        return source

    monkeypatch.setattr(
        "slope_lyrics_wordcloud.lyrics.build_source",
        build_the_source,
    )

    code = main(["fetch", "--song", FOUND, CREDIT], env={}, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.err.startswith("error:")
    assert captured.out == ""
    assert MARKER not in captured.err
    assert LONE_SURROGATE not in captured.err
    assert list(cwd.rglob("*")) == []


def test_a_cache_that_cannot_be_written_ends_with_one_and_leaks_nothing(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A file where the cache directory belongs is an error line, not a traceback."""
    (cwd / ".cache").write_text("a file, not a directory", encoding="utf-8")

    code = main(["fetch", "--song", FOUND, CREDIT], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.err.startswith("error:")
    assert captured.out == ""
    assert MARKER not in captured.err
    assert str(cwd) not in captured.err


def test_a_cache_that_cannot_be_cleared_ends_with_one_and_leaks_nothing(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file that cannot be deleted is an error line, not a traceback."""
    assert main(["fetch", "--song", FOUND, CREDIT], env=env, cwd=cwd) == 0
    capsys.readouterr()

    def refuse(self: Path, *, missing_ok: bool = False) -> None:
        del missing_ok
        message = f"the file is locked: {self}"
        raise PermissionError(message)

    monkeypatch.setattr("pathlib.Path.unlink", refuse)

    code = main(["clear-cache"], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.err.startswith("error:")
    assert captured.out == ""
    assert str(cwd) not in captured.err


def test_clear_cache_removes_the_cached_lyrics_quietly(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """After clear-cache the cache holds nothing and the command prints nothing."""
    assert main(["fetch", "--song", FOUND, CREDIT], env=env, cwd=cwd) == 0
    capsys.readouterr()

    code = main(["clear-cache"], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == ""
    assert captured.err == ""
    assert cached_texts(cwd) == []


@pytest.mark.parametrize(
    "leftover",
    [
        {"SLW_LYRICS_SOURCE": "somewhere-else"},
        {"SLW_LYRICS_SOURCE": "directory"},
        {"SLW_LRCLIB_URL": "ftp://lrclib.test"},
    ],
    ids=["unknown-source", "directory-without-dir", "unusable-url"],
)
def test_clear_cache_does_not_depend_on_the_source_settings(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    leftover: dict[str, str],
) -> None:
    """A source setting left behind in the environment cannot block the deletion."""
    assert main(["fetch", "--song", FOUND, CREDIT], env=env, cwd=cwd) == 0
    capsys.readouterr()

    code = main(["clear-cache"], env=leftover, cwd=cwd)

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert cached_texts(cwd) == []


def test_clear_cache_with_a_cache_outside_the_runner_temp_is_a_usage_error(
    cwd: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The same cache rule holds for clear-cache, and nothing is deleted."""
    # RUNNER_TEMP is set, so the cache alone is what lies outside it.
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "keep.txt").write_text("keep", encoding="utf-8")

    code = main(
        ["clear-cache"],
        env={
            "RUNNER_TEMP": str(runner_temp),
            "SLW_LYRICS_CACHE_DIR": str(elsewhere),
        },
        cwd=cwd,
    )

    assert code == EXIT_USAGE
    # The message of the "outside" rule, not the one for an unset RUNNER_TEMP.
    assert "must be a directory below RUNNER_TEMP" in capsys.readouterr().err
    assert (elsewhere / "keep.txt").exists()


def test_the_source_follows_the_setting(tmp_path: Path) -> None:
    """The LRCLIB setting builds the LRCLIB source, the other the directory source."""
    cache_dir = tmp_path / "cache"
    lrclib = Settings("lrclib", None, "http://lrclib.test", cache_dir)
    directory = Settings("directory", tmp_path, "http://lrclib.test", cache_dir)

    assert isinstance(build_source(lrclib), LrclibSource)
    assert isinstance(build_source(directory), DirectorySource)
