"""Medium tests that the survey command rejects song lists of the wrong form."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.survey import main
from tests.survey_support import (
    FOUND_TITLE,
    FOUND_TITLE_2,
    HEADER,
    HINATA,
    HIRAGANA,
    directory_env,
    make_source_dir,
    read_output,
    row,
    write_songs,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

pytestmark = pytest.mark.medium

EXIT_USAGE = 2
PREVIOUS_OUTPUT = '{"previous": "kept as it was"}\n'

type Reject = Callable[[Sequence[Path]], None]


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


@pytest.fixture(params=[False, True], ids=["no-output-before", "output-before"])
def reject(
    request: pytest.FixtureRequest,
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> Reject:
    """Survey the given song lists and check exit code 2 and an untouched output.

    One run has no report at the `--output` path beforehand, the other has an
    earlier report there, which must stay as it was.
    """
    output = cwd / "coverage.json"
    if request.param:
        output.write_text(PREVIOUS_OUTPUT, encoding="utf-8")

    def run(song_lists: Sequence[Path]) -> None:
        argv = [item for path in song_lists for item in ("--songs", str(path))]

        code = main([*argv, "--output", str(output)], env=env, cwd=cwd)

        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert captured.out == ""
        assert captured.err.startswith("error: ")
        if request.param:
            assert output.read_text(encoding="utf-8") == PREVIOUS_OUTPUT
        else:
            assert not output.exists()

    return run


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
def test_a_different_header_is_rejected(
    tmp_path: Path,
    reject: Reject,
    header: tuple[str, ...],
) -> None:
    """A header other than the song-list header is a usage error."""
    values = row(FOUND_TITLE) | {"曲名": FOUND_TITLE, "lyrics": "ダミー"}
    songs = write_songs(tmp_path / "songs.csv", [values], header=header)

    reject([songs])


@pytest.mark.parametrize(
    "row_credits",
    [(HINATA, HIRAGANA), ("ダミー坂46",), (HINATA, "ダミー坂46")],
    ids=["mixed-credits", "unknown-credit", "unknown-credit-in-second-row"],
)
def test_a_wrong_credit_is_rejected(
    tmp_path: Path,
    reject: Reject,
    row_credits: tuple[str, ...],
) -> None:
    """Mixed credits in one file, or a credit outside the table, are usage errors."""
    rows = [
        row(f"{FOUND_TITLE}{index}", credit) for index, credit in enumerate(row_credits)
    ]
    songs = write_songs(tmp_path / "songs.csv", rows)

    reject([songs])


@pytest.mark.parametrize(
    "change",
    [
        {"title": ""},
        {"release": ""},
        {"release_type": "ep"},
        {"release_type": "Single"},
        {"release_type": ""},
        {"track_type": "unit"},
        {"track_type": "title "},
        {"track_type": ""},
        {"release_date": "2026-02-30"},
        {"release_date": "2025-02-29"},
        {"release_date": "2026-13-01"},
        {"release_date": "2026/01/01"},
        {"release_date": "2026-1-01"},
        {"release_date": "20260101"},
        {"release_date": ""},
        {"generation": "0"},
        {"generation": "01"},
        {"generation": "+2"},
        {"generation": "-1"},
        {"generation": "1.0"},
        {"generation": "二"},
        {"generation": " 2"},
    ],
    ids=lambda change: "-".join(f"{key}={value!r}" for key, value in change.items()),
)
def test_a_value_of_the_wrong_form_is_rejected(
    tmp_path: Path,
    reject: Reject,
    change: dict[str, str],
) -> None:
    """A value that does not have the documented form of its column is rejected."""
    rows = [row(FOUND_TITLE), row(FOUND_TITLE_2) | change]
    songs = write_songs(tmp_path / "songs.csv", rows)

    reject([songs])


@pytest.mark.parametrize("generation", ["", "2", "12"])
def test_a_generation_that_is_blank_or_a_positive_integer_is_accepted(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
    generation: str,
) -> None:
    """The counterpart of the rejections: this generation does not stop the survey."""
    songs = write_songs(
        tmp_path / "songs.csv",
        [row(FOUND_TITLE, generation=generation)],
    )
    output = cwd / "coverage.json"

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert code == 0
    assert read_output(output)["total"] == 1


@pytest.mark.parametrize("across_files", [False, True], ids=["same-file", "two-files"])
def test_a_title_repeated_under_one_credit_is_rejected(
    tmp_path: Path,
    reject: Reject,
    *,
    across_files: bool,
) -> None:
    """The same title twice under the same credit is a usage error, in any file."""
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

    reject(song_lists)


def test_titles_that_are_not_the_same_string_are_kept_apart(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """Only an exact match under one credit repeats; other pairs are counted."""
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
    output = cwd / "coverage.json"
    argv = ["--songs", str(hiragana), "--songs", str(hinata), "--output", str(output)]

    code = main(argv, env=env, cwd=cwd)

    assert code == 0
    assert read_output(output)["total"] == 5  # noqa: PLR2004  # no row repeats


@pytest.mark.parametrize("files", [1, 2], ids=["one-file", "two-files"])
def test_song_lists_without_songs_are_rejected(
    tmp_path: Path,
    reject: Reject,
    files: int,
) -> None:
    """Song lists that hold no song between them are a usage error, not a 0 rate."""
    song_lists = [
        write_songs(tmp_path / f"empty{index}.csv", []) for index in range(files)
    ]

    reject(song_lists)


@pytest.mark.parametrize("line", ["", "title-only", "a,b,c,d,e,f,g,h"])
def test_a_row_without_seven_columns_is_rejected(
    tmp_path: Path,
    reject: Reject,
    line: str,
) -> None:
    """A blank row, a short row or a long row is a usage error, not a skipped line."""
    songs = tmp_path / "songs.csv"
    songs.write_text(f"{','.join(HEADER)}\n{line}\n", encoding="utf-8")

    reject([songs])


def test_a_utf8_bom_before_the_header_is_accepted(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """The BOM that spreadsheet software adds is not part of the header."""
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE)])
    songs.write_bytes(b"\xef\xbb\xbf" + songs.read_bytes())
    output = cwd / "coverage.json"

    code = main(["--songs", str(songs), "--output", str(output)], env=env, cwd=cwd)

    assert code == 0
    assert read_output(output)["found"] == 1
