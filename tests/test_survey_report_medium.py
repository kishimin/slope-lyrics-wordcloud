"""Medium tests of what the survey command reports, run in-process."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.survey import main
from tests.survey_support import (
    EMPTY_TITLE,
    FOUND_TITLE,
    FOUND_TITLE_2,
    HIRAGANA,
    LYRICS,
    MISSING_TITLE,
    directory_env,
    make_source_dir,
    read_output,
    row,
    write_songs,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium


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


def test_the_json_holds_the_source_the_counts_and_the_titles_not_found(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """Songs without lyrics or with empty lyrics are listed, and `rate` is unrounded."""
    songs = write_songs(
        tmp_path / "songs.csv",
        [row(FOUND_TITLE), row(MISSING_TITLE), row(EMPTY_TITLE)],
    )
    output = tmp_path / "coverage.json"

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert code == 0
    assert read_output(output) == {
        "source": "directory",
        "total": 3,
        "found": 1,
        "rate": 1 / 3,
        "not_found": [MISSING_TITLE, EMPTY_TITLE],
    }


def test_stdout_is_one_line_of_counts_and_no_lyrics_reach_it(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The counts end with a newline, and neither output stream quotes a lyric."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE), row(MISSING_TITLE)])
    output = tmp_path / "coverage.json"

    main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert captured.out == "total=2 found=1 not-found=1\n"
    assert LYRICS not in captured.err
    assert LYRICS not in output.read_text(encoding="utf-8")


def test_song_lists_are_counted_together_in_the_order_given(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """`not_found` follows the `--songs` order, then the row order inside each file."""
    first = write_songs(
        tmp_path / "b-first.csv",
        [row("ダミーの曲う", HIRAGANA), row(FOUND_TITLE, HIRAGANA)],
    )
    second = write_songs(
        tmp_path / "a-second.csv",
        [row("ダミーの曲あ"), row(FOUND_TITLE_2)],
    )
    output = tmp_path / "coverage.json"
    argv = ["--songs", str(first), "--songs", str(second), "--output", str(output)]

    main(argv, env=env, cwd=cwd)

    data = read_output(output)
    assert data["total"] == 4  # noqa: PLR2004  # two rows in each list
    assert data["found"] == 2  # noqa: PLR2004  # one found in each list
    assert data["not_found"] == ["ダミーの曲う", "ダミーの曲あ"]


def test_the_json_is_written_with_utf8_titles_unescaped(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """The titles stay readable in the file, and a missing directory is created."""
    songs = write_songs(tmp_path / "songs.csv", [row(MISSING_TITLE)])
    output = tmp_path / "new" / "dir" / "coverage.json"

    main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    text = output.read_bytes().decode("utf-8")
    assert MISSING_TITLE in text
    assert json.loads(text)["total"] == 1


def test_an_existing_json_is_replaced(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """The file written by an earlier run is overwritten by the new report."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE)])
    output = tmp_path / "coverage.json"
    output.write_text('{"previous": true}\n', encoding="utf-8")

    main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert read_output(output)["found"] == 1


def test_the_lyrics_cache_is_never_written(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """The survey only asks whether lyrics exist, so `.cache` is not created."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE)])
    output = tmp_path / "coverage.json"

    main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert not (cwd / ".cache").exists()
