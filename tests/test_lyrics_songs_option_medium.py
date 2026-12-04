"""Medium tests of `fetch --songs`, run in-process against a directory source."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from slope_lyrics_wordcloud.lyrics import main
from slope_lyrics_wordcloud.songlist import HEADER

pytestmark = pytest.mark.medium

EXIT_USAGE = 2
MARKER = "QZXSONGSMARKER"
HINATA = "日向坂46"
HIRAGANA = "けやき坂46"
FIRST = "ダミー曲一"
SECOND = "ダミー曲二"
THIRD = "ダミー曲三"
MISSING = "どこにも無いダミー曲"
OTHER_CREDIT_SONG = "ダミー曲四"


def _lyrics(title: str) -> str:
    return f"{MARKER} {title}の青い傘が坂道を転がっていく"


def _row(title: str, credit: str = HINATA, **changes: str) -> list[str]:
    values = {
        "title": title,
        "credit": credit,
        "release": "ダミー作品",
        "release_type": "single",
        "track_type": "title",
        "release_date": "2019-03-27",
        "generation": "",
        **changes,
    }
    return [values[column] for column in HEADER]


def _write_list(path: Path, rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    """Stand in for the working directory of the command."""
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    """Hold dummy lyrics in a directory source and put the cache under a temp."""
    for credit, title in (
        (HINATA, FIRST),
        (HINATA, SECOND),
        (HINATA, THIRD),
        (HIRAGANA, OTHER_CREDIT_SONG),
    ):
        song_dir = tmp_path / "source" / credit
        song_dir.mkdir(parents=True, exist_ok=True)
        (song_dir / f"{title}.txt").write_text(_lyrics(title), encoding="utf-8")
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    return {
        "SLW_LYRICS_SOURCE": "directory",
        "SLW_LYRICS_SOURCE_DIR": str(tmp_path / "source"),
        "RUNNER_TEMP": str(runner_temp),
        "SLW_LYRICS_CACHE_DIR": str(runner_temp / "lyrics"),
    }


def _cached_texts(env: dict[str, str]) -> list[str]:
    cache_dir = Path(env["SLW_LYRICS_CACHE_DIR"])
    return sorted(
        path.read_text(encoding="utf-8")
        for path in cache_dir.rglob("*")
        if path.is_file()
    )


def test_every_row_of_a_song_list_is_cached_and_counted(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The rows of the list are fetched; the one output line counts them."""
    songs = _write_list(
        cwd / "songs.csv",
        [_row(FIRST), _row(MISSING), _row(SECOND)],
    )

    code = main(["fetch", "--songs", str(songs)], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "found=2 not-found=1\n"
    assert captured.err == ""
    assert _cached_texts(env) == sorted([_lyrics(FIRST), _lyrics(SECOND)])


def test_song_lists_and_single_songs_are_fetched_together(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Two lists and a `--song` add up to one count."""
    hinata = _write_list(cwd / "hinata.csv", [_row(FIRST), _row(MISSING)])
    hiragana = _write_list(
        cwd / "hiragana.csv",
        [_row(OTHER_CREDIT_SONG, HIRAGANA)],
    )
    argv = ["fetch", "--songs", str(hiragana), "--song", THIRD, HINATA]
    argv += ["--songs", str(hinata)]

    code = main(argv, env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "found=3 not-found=1\n"
    assert captured.err == ""


def test_a_relative_song_list_is_read_from_the_working_directory(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The path of a list is relative to the working directory, as in survey."""
    _write_list(cwd / "songs.csv", [_row(FIRST)])

    code = main(["fetch", "--songs", "songs.csv"], env=env, cwd=cwd)

    assert code == 0
    assert capsys.readouterr().out == "found=1 not-found=0\n"


@pytest.mark.parametrize(
    "rows",
    [
        [_row(FIRST), _row(SECOND, "ダミー坂46")],
        [_row(FIRST), _row(SECOND, release_type="ep")],
        [_row(FIRST), _row(FIRST)],
        [],
    ],
    ids=["unknown-credit", "wrong-value", "repeated-title", "no-songs"],
)
def test_a_wrong_song_list_fetches_and_writes_nothing(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    rows: list[list[str]],
) -> None:
    """A list that survey rejects ends with 2 before any lyrics are cached."""
    songs = _write_list(cwd / "songs.csv", rows)

    code = main(
        ["fetch", "--song", THIRD, HINATA, "--songs", str(songs)], env=env, cwd=cwd
    )

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error:")
    assert _cached_texts(env) == []


def test_a_wrong_second_list_fetches_nothing_from_the_valid_first(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Every list is checked before any fetch, so a valid first one is not cached."""
    valid = _write_list(cwd / "valid.csv", [_row(FIRST)])
    wrong = _write_list(cwd / "wrong.csv", [_row(SECOND, release_type="ep")])

    code = main(
        ["fetch", "--songs", str(valid), "--songs", str(wrong)], env=env, cwd=cwd
    )

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error:")
    assert _cached_texts(env) == []


def test_a_title_repeated_across_two_lists_fetches_nothing(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The same credit and title in two lists is refused, as survey refuses it."""
    first = _write_list(cwd / "first.csv", [_row(FIRST)])
    second = _write_list(cwd / "second.csv", [_row(FIRST), _row(SECOND)])

    code = main(
        ["fetch", "--songs", str(first), "--songs", str(second)], env=env, cwd=cwd
    )

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error:")
    assert _cached_texts(env) == []


def test_a_missing_song_list_is_a_usage_error(
    cwd: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A path that cannot be read ends with 2 and nothing is cached."""
    code = main(["fetch", "--songs", "absent.csv"], env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error:")
    assert _cached_texts(env) == []
