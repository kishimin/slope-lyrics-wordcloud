"""Medium tests of the analysis command, run in process with a fake analyzer.

The command reads song lists, the lyrics cache and the stop words file, and
writes files, so these tests use the file system. Sudachi and wordcloud are
replaced by fakes that take the words of a lyric from its spaces, so the tests
check what the command does with the results, not how the libraries behave.
Every lyric is invented dummy text.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.analysis import main
from slope_lyrics_wordcloud.core import LyricsCache, cache_key
from slope_lyrics_wordcloud.frequency import Morpheme
from tests.survey_support import HEADER, HINATA, row, write_songs

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

pytestmark = pytest.mark.medium

EXIT_FAILURE = 1
EXIT_USAGE = 2
UNITS = 10
TOP_WORDS = 100
FIRST = "ダミー曲一"
SECOND = "ダミー曲二"
THIRD = "ダミー曲三"
LYRICS_FIRST = "alpha beta alpha"
LYRICS_SECOND = "beta gamma"
ROWS = (
    row(FIRST, release="ダミー作品一", release_date="2019-03-27"),
    row(SECOND, release="ダミー作品一", release_date="2019-03-27", generation="2"),
    row(THIRD, release="ダミー作品二", release_date="2020-12-16"),
)
SONG_ENTRIES = [
    {"title": FIRST, "credit": HINATA, "release": "ダミー作品一"},
    {"title": SECOND, "credit": HINATA, "release": "ダミー作品一"},
    {"title": THIRD, "credit": HINATA, "release": "ダミー作品二"},
]


@dataclass
class RecordingTokenizer:
    """Take the words of a lyric from its spaces, and remember what it was given."""

    texts: list[str] = field(default_factory=list[str])

    def __call__(self, text: str) -> list[Morpheme]:
        """Return every space-separated word as a noun."""
        self.texts.append(text)
        return [Morpheme("名詞", word) for word in text.split()]


@dataclass
class RecordingRenderer:
    """Stand in for the word cloud: remember the frequencies, return fake bytes."""

    calls: list[list[tuple[str, int]]] = field(
        default_factory=list[list[tuple[str, int]]],
    )

    def __call__(self, frequencies: Mapping[str, int]) -> bytes:
        """Return bytes that tell the frequencies they were made from."""
        items = list(frequencies.items())
        self.calls.append(items)
        return b"fake-png " + json.dumps(items).encode()


@dataclass(frozen=True)
class Setup:
    """The working directory, cache, stop words and song list of one run."""

    cwd: Path
    cache_dir: Path
    env: dict[str, str]
    songs: Path
    output: Path
    tokenizer: RecordingTokenizer
    renderer: RecordingRenderer


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    """Cache the lyrics of the first two songs only, with no stop words."""
    cwd = tmp_path / "work"
    cwd.mkdir()
    runner_temp = tmp_path / "runner"
    cache_dir = runner_temp / "lyrics"
    cache_dir.mkdir(parents=True)
    cache = LyricsCache(cache_dir)
    cache.store(FIRST, HINATA, LYRICS_FIRST)
    cache.store(SECOND, HINATA, LYRICS_SECOND)
    stop_words = tmp_path / "stopwords.txt"
    stop_words.write_text("", encoding="utf-8")
    env = {
        "RUNNER_TEMP": str(runner_temp),
        "SLW_LYRICS_CACHE_DIR": str(cache_dir),
        "SLW_STOPWORDS_FILE": str(stop_words),
    }
    return Setup(
        cwd=cwd,
        cache_dir=cache_dir,
        env=env,
        songs=write_songs(tmp_path / "songs.csv", ROWS),
        output=tmp_path / "out",
        tokenizer=RecordingTokenizer(),
        renderer=RecordingRenderer(),
    )


def run(setup: Setup) -> int:
    """Run the command for the setup's song list and output."""
    return main(
        ["--songs", str(setup.songs), "--output", str(setup.output)],
        env=setup.env,
        cwd=setup.cwd,
        tokenize=setup.tokenizer,
        render=setup.renderer,
    )


def run_lists(setup: Setup, *lists: Path) -> int:
    """Run the command for the song lists, given in this order."""
    arguments = [part for path in lists for part in ("--songs", str(path))]
    return main(
        [*arguments, "--output", str(setup.output)],
        env=setup.env,
        cwd=setup.cwd,
        tokenize=setup.tokenizer,
        render=setup.renderer,
    )


def frequency_path(setup: Setup, kind: str, unit_id: str) -> Path:
    """Return where the frequency JSON of the unit is written."""
    return setup.output / "frequencies" / kind / f"{unit_id}.json"


def read_frequency(setup: Setup, kind: str, unit_id: str) -> dict[str, object]:
    """Read the frequency JSON of the unit."""
    path = frequency_path(setup, kind, unit_id)
    document: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return document


def files_under(directory: Path) -> list[Path]:
    """List the files below the directory."""
    return sorted(path for path in directory.rglob("*") if path.is_file())


# What is written.


def test_the_group_frequency_json_follows_the_design(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Words are summed over the songs with lyrics; the missing song is counted."""
    assert run(setup) == 0
    capsys.readouterr()

    assert read_frequency(setup, "group", "hinatazaka46") == {
        "unit": {
            "kind": "group",
            "id": "hinatazaka46",
            "name": HINATA,
            "songs": SONG_ENTRIES,
        },
        "words": [
            {"word": "alpha", "count": 2},
            {"word": "beta", "count": 2},
            {"word": "gamma", "count": 1},
        ],
        "stats": {"songs": 2, "tokens": 5, "types": 3, "missing": 1},
    }


def test_the_standard_output_is_the_unit_and_missing_counts(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Stdout is one line, and `units` is the number of frequency files written."""
    assert run(setup) == 0

    captured = capsys.readouterr()
    written = files_under(setup.output / "frequencies")
    assert captured.out == f"units={UNITS} missing=1\n"
    assert len(written) == UNITS
    assert captured.err == ""


def test_a_unit_gets_a_png_exactly_when_it_has_words(setup: Setup) -> None:
    """The PNG of a unit with no words is not made, though its JSON is."""
    assert run(setup) == 0

    with_words = 0
    for path in files_under(setup.output / "frequencies"):
        kind, unit_id = path.parent.name, path.stem
        words = json.loads(path.read_text(encoding="utf-8"))["words"]
        png = setup.output / "wordclouds" / kind / f"{unit_id}.png"
        assert png.exists() == bool(words), (kind, unit_id)
        with_words += bool(words)
    assert with_words > 0
    assert len(setup.renderer.calls) == with_words


def test_a_png_is_made_from_the_words_of_the_json_in_their_order(
    setup: Setup,
) -> None:
    """The renderer gets the words and counts of the JSON, not the lyrics."""
    assert run(setup) == 0

    document = json.loads(
        frequency_path(setup, "group", "hinatazaka46").read_text(encoding="utf-8"),
    )
    words = [(entry["word"], entry["count"]) for entry in document["words"]]
    png = setup.output / "wordclouds" / "group" / "hinatazaka46.png"
    assert png.read_bytes() == b"fake-png " + json.dumps(words).encode()


def test_the_songs_of_a_unit_follow_the_order_of_the_song_lists_then_their_rows(
    setup: Setup,
) -> None:
    """The second list named first comes first, whatever the file names say."""
    later = write_songs(setup.cwd / "a.csv", [ROWS[2], ROWS[0]])
    earlier = write_songs(setup.cwd / "b.csv", [ROWS[1]])

    assert run_lists(setup, earlier, later) == 0

    document = json.loads(
        frequency_path(setup, "group", "hinatazaka46").read_text(encoding="utf-8"),
    )
    titles = [entry["title"] for entry in document["unit"]["songs"]]
    assert titles == [SECOND, THIRD, FIRST]


def test_at_most_100_words_reach_the_renderer_and_they_are_those_of_the_json(
    setup: Setup,
) -> None:
    """With more than 100 distinct words, the picture gets the 100 of the JSON."""
    many = " ".join(f"w{number:03d}" for number in range(TOP_WORDS + 1))
    LyricsCache(setup.cache_dir).store(FIRST, HINATA, many)

    assert run(setup) == 0

    document = json.loads(
        frequency_path(setup, "group", "hinatazaka46").read_text(encoding="utf-8"),
    )
    json_words = [(entry["word"], entry["count"]) for entry in document["words"]]
    assert len(json_words) == TOP_WORDS
    assert json_words in setup.renderer.calls
    assert all(len(call) <= TOP_WORDS for call in setup.renderer.calls)


def test_each_song_is_analyzed_on_its_own(setup: Setup) -> None:
    """The lyrics of two songs are never joined, and an absent song is not analyzed."""
    assert run(setup) == 0

    assert sorted(setup.tokenizer.texts) == sorted([LYRICS_FIRST, LYRICS_SECOND])


def test_a_song_whose_lyrics_are_only_whitespace_counts_as_missing(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Blank lyrics are as good as none."""
    LyricsCache(setup.cache_dir).store(THIRD, HINATA, " \n\t　\n")

    assert run(setup) == 0

    assert capsys.readouterr().out == f"units={UNITS} missing=1\n"
    assert " \n\t　\n" not in setup.tokenizer.texts


def test_the_stop_words_file_is_applied(setup: Setup) -> None:
    """A stop word is left out of the words and of the statistics."""
    (setup.cwd / "stop.txt").write_text("alpha\n", encoding="utf-8")
    setup.env["SLW_STOPWORDS_FILE"] = "stop.txt"

    assert run(setup) == 0

    stats = read_frequency(setup, "group", "hinatazaka46")["stats"]
    assert stats == {"songs": 2, "tokens": 3, "types": 2, "missing": 1}


def test_without_a_setting_the_stop_words_come_from_the_data_file(
    setup: Setup,
) -> None:
    """The data file of the working directory is read when nothing is set."""
    del setup.env["SLW_STOPWORDS_FILE"]
    (setup.cwd / "data").mkdir()
    (setup.cwd / "data" / "stopwords.txt").write_text("alpha\n", encoding="utf-8")

    assert run(setup) == 0

    stats = read_frequency(setup, "group", "hinatazaka46")["stats"]
    assert stats == {"songs": 2, "tokens": 3, "types": 2, "missing": 1}


def test_the_output_defaults_to_out_in_the_working_directory(setup: Setup) -> None:
    """Without `--output` the files go to `out` below the working directory."""
    code = main(
        ["--songs", str(setup.songs)],
        env=setup.env,
        cwd=setup.cwd,
        tokenize=setup.tokenizer,
        render=setup.renderer,
    )

    assert code == 0
    assert (setup.cwd / "out" / "frequencies" / "group" / "hinatazaka46.json").is_file()


def test_other_files_in_the_output_are_kept_and_the_same_names_replaced(
    setup: Setup,
) -> None:
    """The command touches only the files it writes."""
    path = frequency_path(setup, "group", "hinatazaka46")
    path.parent.mkdir(parents=True)
    path.write_text("old", encoding="utf-8")
    other = setup.output / "keep.txt"
    other.write_text("kept", encoding="utf-8")

    assert run(setup) == 0

    assert other.read_text(encoding="utf-8") == "kept"
    assert path.read_text(encoding="utf-8") != "old"


def test_a_rerun_removes_the_png_of_a_unit_that_has_no_words_any_more(
    setup: Setup,
) -> None:
    """A picture left from the first run would contradict the JSON of the second."""
    assert run(setup) == 0
    other = setup.output / "keep.txt"
    other.write_text("kept", encoding="utf-8")
    neighbour = setup.output / "wordclouds" / "song" / "unrelated.png"
    neighbour.parent.mkdir(parents=True, exist_ok=True)
    neighbour.write_bytes(b"unrelated")
    pictures_before = files_under(setup.output / "wordclouds")
    (setup.cache_dir / f"{cache_key(HINATA, FIRST)}.txt").unlink()

    assert run(setup) == 0

    pictures_after = files_under(setup.output / "wordclouds")
    assert len(pictures_after) < len(pictures_before)
    for path in files_under(setup.output / "frequencies"):
        kind, unit_id = path.parent.name, path.stem
        words = json.loads(path.read_text(encoding="utf-8"))["words"]
        png = setup.output / "wordclouds" / kind / f"{unit_id}.png"
        assert png.exists() == bool(words), (kind, unit_id)
    assert other.read_text(encoding="utf-8") == "kept"
    assert neighbour.read_bytes() == b"unrelated"



def test_the_lyrics_reach_neither_the_files_nor_the_output_streams(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No full lyric, line or run of words of either song appears anywhere."""
    assert run(setup) == 0

    captured = capsys.readouterr()
    texts = [captured.out, captured.err]
    texts += [
        path.read_bytes().decode("utf-8", "replace")
        for path in files_under(setup.output)
    ]
    fragments: set[str] = set()
    for lyrics in (LYRICS_FIRST, LYRICS_SECOND):
        fragments.add(lyrics)
        fragments.update(line for line in lyrics.splitlines() if " " in line)
        words = lyrics.split()
        # Every run of two or more words; a single word may be in `words`.
        fragments.update(
            " ".join(words[start:end])
            for start in range(len(words))
            for end in range(start + 2, len(words) + 1)
        )
    leaks = [
        fragment for fragment in sorted(fragments) for text in texts if fragment in text
    ]
    assert leaks == []


# Mistakes of the arguments and the settings: exit code 2, and nothing written.


def assert_rejected(
    setup: Setup,
    code: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Check exit code 2, one `error:` line, an empty stdout and no files written."""
    captured = capsys.readouterr()
    assert code == EXIT_USAGE, captured.err
    assert captured.out == ""
    lines = captured.err.splitlines()
    assert len(lines) == 1, lines
    assert lines[0].startswith("error:"), lines
    assert files_under(setup.output) == []
    assert setup.renderer.calls == []


def test_a_wrong_header_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The song list must have the header of the design."""
    write_songs(setup.songs, ROWS, header=("name", *HEADER[1:]))

    assert_rejected(setup, run(setup), capsys)


def test_a_repeated_song_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The same title twice under one credit is a mistake."""
    write_songs(setup.songs, [*ROWS, ROWS[0]])

    assert_rejected(setup, run(setup), capsys)


def test_a_song_list_without_songs_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A header alone leaves nothing to count."""
    write_songs(setup.songs, [])

    assert_rejected(setup, run(setup), capsys)


def test_a_missing_stop_words_file_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The stop words file must exist."""
    setup.env["SLW_STOPWORDS_FILE"] = str(setup.cwd / "no-such-file.txt")

    assert_rejected(setup, run(setup), capsys)


def test_a_cache_location_outside_the_runner_temp_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The cache location follows the rule of the `lyrics` command."""
    setup.env["SLW_LYRICS_CACHE_DIR"] = str(setup.cwd / "elsewhere")

    assert_rejected(setup, run(setup), capsys)


def test_a_song_repeated_across_two_song_lists_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The same credit and title in two lists is as wrong as in one."""
    first = write_songs(setup.cwd / "a.csv", [ROWS[0]])
    second = write_songs(setup.cwd / "b.csv", [ROWS[1], ROWS[0]])

    assert_rejected(setup, run_lists(setup, first, second), capsys)


def test_a_missing_songs_argument_is_rejected(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """At least one song list is required."""
    code = main(["--output", str(setup.output)], env=setup.env, cwd=setup.cwd)

    assert_rejected(setup, code, capsys)


# Failures of the file system: exit code 1.


def assert_failed(code: int, capsys: pytest.CaptureFixture[str]) -> None:
    """Check exit code 1, one `error:` line without lyrics and an empty stdout."""
    captured = capsys.readouterr()
    assert code == EXIT_FAILURE, captured.err
    assert captured.out == ""
    lines = captured.err.splitlines()
    assert len(lines) == 1, lines
    assert lines[0].startswith("error:"), lines
    assert LYRICS_FIRST not in captured.err
    assert LYRICS_SECOND not in captured.err


def test_a_cache_entry_that_cannot_be_read_fails(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A directory where an entry should be is a failure to read the cache."""
    (setup.cache_dir / f"{cache_key(HINATA, FIRST)}.txt").unlink()
    (setup.cache_dir / f"{cache_key(HINATA, FIRST)}.txt").mkdir()

    assert_failed(run(setup), capsys)
    assert not setup.output.exists()


def test_a_cache_entry_that_is_not_utf8_fails_without_quoting_it(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The bytes of the entry stay out of the message."""
    entry = setup.cache_dir / f"{cache_key(HINATA, FIRST)}.txt"
    entry.write_bytes(b"\xffQZXDUMMYMARKER")

    code = run(setup)

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert "QZXDUMMYMARKER" not in captured.err
    assert not setup.output.exists()


def test_an_output_that_cannot_be_written_fails(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An output path that is a file cannot hold the files of the run."""
    setup.output.write_text("a file", encoding="utf-8")

    assert_failed(run(setup), capsys)


def test_a_tokenizer_error_fails_without_quoting_the_lyrics(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A third-party error that repeats its input must not reach the output."""

    def explode(text: str) -> list[Morpheme]:
        raise RuntimeError(text)

    code = main(
        ["--songs", str(setup.songs), "--output", str(setup.output)],
        env=setup.env,
        cwd=setup.cwd,
        tokenize=explode,
        render=setup.renderer,
    )

    assert_failed(code, capsys)
    assert not setup.output.exists()


@pytest.mark.parametrize("error", [OSError, RuntimeError])
def test_a_renderer_error_is_not_reported_as_a_write_failure(
    setup: Setup,
    capsys: pytest.CaptureFixture[str],
    error: type[Exception],
) -> None:
    """Drawing and writing fail for different reasons, so the messages differ."""

    def explode(_frequencies: Mapping[str, int]) -> bytes:
        message = "QZXDUMMYMARKER"
        raise error(message)

    code = main(
        ["--songs", str(setup.songs), "--output", str(setup.output)],
        env=setup.env,
        cwd=setup.cwd,
        tokenize=setup.tokenizer,
        render=explode,
    )

    captured = capsys.readouterr()
    assert code == EXIT_FAILURE
    assert captured.out == ""
    lines = captured.err.splitlines()
    assert len(lines) == 1, lines
    assert lines[0].startswith("error:"), lines
    assert "written" not in captured.err
    assert "QZXDUMMYMARKER" not in captured.err
