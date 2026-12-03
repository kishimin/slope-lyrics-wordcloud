"""Medium tests of how the survey command fails: exit codes, messages, output."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.survey import main
from tests.survey_support import (
    BROKEN_TITLE,
    FOUND_TITLE,
    MARKER,
    directory_env,
    make_source_dir,
    row,
    write_songs,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium

EXIT_FAILURE = 1
EXIT_USAGE = 2
PREVIOUS_OUTPUT = '{"previous": "kept as it was"}\n'


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    """Stand in for the working directory of the command."""
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    """Select a directory source holding dummy lyrics."""
    return directory_env(make_source_dir(tmp_path / "source"))


def test_a_source_that_fails_midway_leaves_the_earlier_report_alone(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exit 1, and no half-counted report, when a lookup fails after some succeeded."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE), row(BROKEN_TITLE)])
    output = cwd / "coverage.json"
    output.write_text(PREVIOUS_OUTPUT, encoding="utf-8")

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert MARKER not in captured.err
    assert output.read_text(encoding="utf-8") == PREVIOUS_OUTPUT


def test_a_source_that_fails_creates_no_report(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """With no earlier report, a failing source leaves no file and no directory."""
    songs = write_songs(tmp_path / "songs.csv", [row(BROKEN_TITLE)])
    output = cwd / "reports" / "coverage.json"

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert code == EXIT_FAILURE
    assert not output.parent.exists()


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--output", "coverage.json"],
        ["--songs", "songs.csv"],
        ["--songs", "songs.csv", "--output", "coverage.json", "--unknown"],
    ],
    ids=["no-arguments", "no-songs", "no-output", "unknown-option"],
)
def test_wrong_arguments_are_a_usage_error(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    """A missing or unknown argument ends with 2 and a one-line message."""
    code = main(argv, env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.err.startswith("error: ")
    assert not (cwd / "coverage.json").exists()


def test_a_missing_song_list_is_a_usage_error(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A song list that cannot be read ends with 2 and writes no report."""
    argv = ["--songs", "absent.csv", "--output", "coverage.json"]

    code = main(argv, env=env, cwd=cwd)

    assert code == EXIT_USAGE
    assert capsys.readouterr().err.startswith("error: absent.csv could not be read")
    assert not (cwd / "coverage.json").exists()


def test_a_song_list_that_is_not_utf8_is_a_usage_error(
    cwd: Path,
    env: dict[str, str],
) -> None:
    """A song list whose bytes are no UTF-8 ends with 2 and writes no report."""
    (cwd / "songs.csv").write_bytes(b"\xff\xfe\x00")

    code = main(["--songs", "songs.csv", "--output", "coverage.json"], env=env, cwd=cwd)

    assert code == EXIT_USAGE
    assert not (cwd / "coverage.json").exists()


def test_wrong_settings_are_a_usage_error(
    tmp_path: Path,
    cwd: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A source setting that load_settings refuses ends with 2 and writes no report."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE)])
    output = cwd / "coverage.json"
    env = {"SLW_LYRICS_SOURCE": "unknown"}

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert code == EXIT_USAGE
    assert capsys.readouterr().err.startswith("error: SLW_LYRICS_SOURCE must be")
    assert not output.exists()


def test_a_report_that_cannot_be_written_ends_with_1_and_no_path_in_the_message(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An `--output` that is a directory fails cleanly and leaves nothing behind."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE)])
    output = cwd / "occupied"
    output.mkdir()

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.out == ""
    assert captured.err == "error: the report could not be written\n"
    assert list(cwd.iterdir()) == [output]
    assert list(output.iterdir()) == []
