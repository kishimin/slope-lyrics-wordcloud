"""Acceptance test for Issue #5: word frequency JSON and word cloud PNG per unit."""

# The checks observe the project from the outside. They run the command
# `python -m slope_lyrics_wordcloud.analysis` in a throwaway working directory,
# hand it song lists written as CSV files, put the lyrics into the cache under
# a stand-in `$RUNNER_TEMP`, and point the stop words at a temporary file.
# The lyrics source is set to a local stand-in for LRCLIB that records every
# request, so a run that looked lyrics up instead of reading the cache shows.
# They read only what the command writes: the frequency JSON, the PNG files,
# stdout, stderr and the exit code.
#
# Every lyric used here is invented dummy text written for this test, taken
# word for word from the premise tables of the issue. None of it comes from a
# real song.
# Docstrings stay on one line so that either rule of the D212/D213 pair holds.

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, TypedDict, override

import pytest
from PIL import Image

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 600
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
HINATA = "日向坂46"
# The design writes this name with full-width parentheses, which ruff would
# flag as look-alikes of ASCII ones in a literal; code points keep them exact.
LINEAGE_NAME = f"{HINATA}{chr(0xFF08)}けやき坂46を含む{chr(0xFF09)}"

PNG_WIDTH = 1280
PNG_HEIGHT = 720
WHITE = (255, 255, 255, 255)
TOP_WORDS = 100

# Song list A of the issue. A lyric of None means the song is not cached.
TITLE_1 = "ダミー曲一"
TITLE_2 = "ダミー曲二"
TITLE_3 = "ダミー曲三"
RELEASE_1 = "ダミー作品一"
RELEASE_2 = "ダミー作品二"
LYRICS_1 = "机の上で静かにゆっくり歩く。青い空、おはよう。"
LYRICS_2 = "走った。走る。めをとじる。"
SONGS_A: tuple[tuple[dict[str, str], str | None], ...] = (
    (
        {
            "title": TITLE_1,
            "release": RELEASE_1,
            "release_type": "single",
            "track_type": "title",
            "release_date": "2019-03-27",
            "generation": "",
        },
        LYRICS_1,
    ),
    (
        {
            "title": TITLE_2,
            "release": RELEASE_1,
            "release_type": "single",
            "track_type": "coupling",
            "release_date": "2019-03-27",
            "generation": "2",
        },
        LYRICS_2,
    ),
    (
        {
            "title": TITLE_3,
            "release": RELEASE_2,
            "release_type": "album",
            "track_type": "album",
            "release_date": "2020-12-16",
            "generation": "",
        },
        None,
    ),
)
# Runs of the dummy lyrics that must never reach the output.
LYRIC_FRAGMENTS = ("机の上で静かにゆっくり歩く", "青い空、おはよう", "めをとじる")

# Song list B of the issue: only words the part-of-speech rule drops.
TITLE_4 = "ダミー曲四"
SONGS_B: tuple[tuple[dict[str, str], str | None], ...] = (
    (
        {
            "title": TITLE_4,
            "release": "ダミー作品三",
            "release_type": "digital",
            "track_type": "title",
            "release_date": "2021-01-01",
            "generation": "",
        },
        "ですね。でしょう。",
    ),
)

# Song lists C and D of the issue: 101 and 100 nouns, each once, in code point order.
TITLE_5 = "ダミー曲五"
WORDS_C = (
    "パン", "亀", "傘", "光", "兎", "切手", "卵", "台所", "味噌", "地図",
    "塩", "壁", "封筒", "屋根", "山", "岩", "島", "川", "帽子", "床",
    "庭", "廊下", "影", "扉", "手紙", "教室", "星", "時計", "月", "木",
    "机", "村", "林", "林檎", "果物", "柿", "栗", "校庭", "根", "桃",
    "梨", "森", "椅子", "橋", "海", "港", "煙突", "熊", "牛", "牛乳",
    "牧場", "犬", "狐", "狸", "猫", "玄関", "田んぼ", "町", "畑", "石",
    "砂", "砂糖", "空", "窓", "米", "羊", "船", "芋", "花", "苺",
    "茶", "草", "葉", "葡萄", "虫", "蛙", "蜂", "蜜柑", "蝶", "蟻",
    "豆", "豚", "象", "辞書", "道", "酒", "醤油", "野菜", "鉛筆", "階段",
    "雨", "雪", "雲", "靴", "鞄", "風", "馬", "駅", "魚", "鳥",
    "鶏",
)  # fmt: skip
LAST_WORD_C = "鶏"
WORDS_D = WORDS_C[:-1]


def nouns_song(words: Sequence[str]) -> tuple[tuple[dict[str, str], str | None], ...]:
    """Build song list C or D: one song whose lyric is the words, each ended by `。`."""
    row = {
        "title": TITLE_5,
        "release": "ダミー作品四",
        "release_type": "digital",
        "track_type": "title",
        "release_date": "2022-01-01",
        "generation": "",
    }
    return ((row, "".join(f"{word}。" for word in words)),)


class SongEntry(TypedDict):
    """One element of `unit.songs`."""

    title: str
    credit: str
    release: str


class Unit(TypedDict):
    """The `unit` of a frequency JSON."""

    kind: str
    id: str
    name: str
    songs: list[SongEntry]


class Word(TypedDict):
    """One element of `words`."""

    word: str
    count: int


class Stats(TypedDict):
    """The `stats` of a frequency JSON."""

    songs: int
    tokens: int
    types: int
    missing: int


class Frequency(TypedDict):
    """A frequency JSON as the design describes it."""

    unit: Unit
    words: list[Word]
    stats: Stats


@dataclass(frozen=True)
class Run:
    """One finished run of the command and where it wrote."""

    result: subprocess.CompletedProcess[str]
    output: Path
    # Requests the stand-in LRCLIB received while this run was going on.
    requests: tuple[str, ...] = ()


class StubHandler(BaseHTTPRequestHandler):
    """Stand in for LRCLIB: record every request and answer with no result."""

    requests: ClassVar[list[str]]

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def do_GET(self) -> None:
        """Record the request and answer an empty result list."""
        self.requests.append(self.path)
        body = b"[]"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@dataclass(frozen=True)
class Lrclib:
    """The stand-in LRCLIB: its URL and the paths it was asked for."""

    url: str
    requests: list[str]


@pytest.fixture(scope="module")
def lrclib() -> Iterator[Lrclib]:
    """Serve the stand-in LRCLIB on a free local port for the whole module."""
    requests: list[str] = []
    handler = type("BoundStubHandler", (StubHandler,), {"requests": requests})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield Lrclib(url=f"http://{host!s}:{port}", requests=requests)
    finally:
        server.shutdown()
        server.server_close()


@dataclass(frozen=True)
class Setup:
    """A working directory, a song list, a cache and stop words for one run."""

    workdir: Path
    songs: Path
    env: dict[str, str]


def cache_key(credit: str, name: str) -> str:
    """Return the cache key: SHA-256 of the credit, a NUL and the name, in hex."""
    return hashlib.sha256(f"{credit}\0{name}".encode()).hexdigest()


def song_id(title: str) -> str:
    """Return the `id` of a song unit of 日向坂46."""
    return f"song-{cache_key(HINATA, title)[:16]}"


def release_id(release: str) -> str:
    """Return the `id` of a release unit of 日向坂46."""
    return f"release-{cache_key(HINATA, release)[:16]}"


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


def write_songs(
    path: Path,
    rows: Sequence[dict[str, str]],
    header: Sequence[str] = HEADER,
) -> Path:
    """Write a song list of 日向坂46 as UTF-8 CSV with the header on the first line."""
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        for values in rows:
            full = {"credit": HINATA, **values}
            writer.writerow([full.get(column, "") for column in header])
    return path


def prepare(
    base: Path,
    lrclib: Lrclib,
    songs: Sequence[tuple[dict[str, str], str | None]],
    stopwords: str = "",
) -> Setup:
    """Write the song list, cache the lyrics, and write the stop words file."""
    workdir = base / "work"
    workdir.mkdir(parents=True)
    runner_temp = base / "runner-temp"
    cache_dir = runner_temp / "lyrics"
    cache_dir.mkdir(parents=True)
    for row, lyrics in songs:
        if lyrics is not None:
            path = cache_dir / f"{cache_key(HINATA, row['title'])}.txt"
            path.write_text(lyrics, encoding="utf-8")
    stopwords_file = base / "stopwords.txt"
    stopwords_file.write_text(stopwords, encoding="utf-8")
    # The source points at the stand-in, so any lookup of an uncached song
    # would be recorded there instead of reaching the network.
    env = base_env(
        SLW_LYRICS_SOURCE="lrclib",
        SLW_LRCLIB_URL=lrclib.url,
        RUNNER_TEMP=str(runner_temp),
        SLW_LYRICS_CACHE_DIR=str(cache_dir),
        SLW_STOPWORDS_FILE=str(stopwords_file),
    )
    song_list = write_songs(base / "songs.csv", [row for row, _ in songs])
    return Setup(workdir=workdir, songs=song_list, env=env)


def analyze(setup: Setup, output: Path) -> Run:
    """Run the analysis command for the song list into the output directory."""
    result = subprocess.run(  # noqa: S603  # the command line is built from constants
        [
            sys.executable,
            "-m",
            "slope_lyrics_wordcloud.analysis",
            "--songs",
            str(setup.songs),
            "--output",
            str(output),
        ],
        cwd=setup.workdir,
        env=setup.env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_SECONDS,
        check=False,
    )
    return Run(result=result, output=output)


def run_once(
    base: Path,
    lrclib: Lrclib,
    songs: Sequence[tuple[dict[str, str], str | None]],
    stopwords: str = "",
) -> Run:
    """Prepare the inputs under the base directory and run the command once."""
    setup = prepare(base, lrclib, songs, stopwords)
    before = len(lrclib.requests)
    run = analyze(setup, base / "out")
    return Run(
        result=run.result,
        output=run.output,
        requests=tuple(lrclib.requests[before:]),
    )


def frequency(run: Run, kind: str, unit_id: str) -> Frequency:
    """Read the frequency JSON of one unit."""
    path = run.output / "frequencies" / kind / f"{unit_id}.json"
    data: Frequency = json.loads(path.read_text(encoding="utf-8"))
    return data


def words_of(run: Run, kind: str, unit_id: str) -> list[str]:
    """Return the words of one unit, in their order."""
    return [entry["word"] for entry in frequency(run, kind, unit_id)["words"]]


def files_under(directory: Path) -> list[Path]:
    """List the files under the directory; none when it does not exist."""
    return sorted(path for path in directory.rglob("*") if path.is_file())


def relative_files(directory: Path) -> set[str]:
    """Return the paths of the files under the directory, relative and with `/`."""
    return {path.relative_to(directory).as_posix() for path in files_under(directory)}


def run_ok(
    factory: pytest.TempPathFactory,
    name: str,
    lrclib: Lrclib,
    songs: Sequence[tuple[dict[str, str], str | None]],
    stopwords: str = "",
) -> Run:
    """Run the command in a fresh directory and require that it succeeded."""
    run = run_once(factory.mktemp(name), lrclib, songs, stopwords)
    assert run.result.returncode == 0, run.result.stderr
    return run


@pytest.fixture(scope="module")
def run_a(tmp_path_factory: pytest.TempPathFactory, lrclib: Lrclib) -> Run:
    """Run the command once on song list A with no stop words."""
    return run_ok(tmp_path_factory, "list-a", lrclib, SONGS_A)


@pytest.fixture(scope="module")
def run_a_again(tmp_path_factory: pytest.TempPathFactory, lrclib: Lrclib) -> Run:
    """Run the command a second time on song list A into another directory."""
    return run_ok(tmp_path_factory, "list-a-again", lrclib, SONGS_A)


@pytest.fixture(scope="module")
def run_a_desk_stopword(
    tmp_path_factory: pytest.TempPathFactory,
    lrclib: Lrclib,
) -> Run:
    """Run the command on song list A with `机` as the only stop word."""
    return run_ok(tmp_path_factory, "list-a-stop", lrclib, SONGS_A, "机\n")


@pytest.fixture(scope="module")
def run_b(tmp_path_factory: pytest.TempPathFactory, lrclib: Lrclib) -> Run:
    """Run the command on song list B."""
    return run_ok(tmp_path_factory, "list-b", lrclib, SONGS_B)


@pytest.fixture(scope="module")
def run_c(tmp_path_factory: pytest.TempPathFactory, lrclib: Lrclib) -> Run:
    """Run the command on song list C (101 nouns)."""
    return run_ok(tmp_path_factory, "list-c", lrclib, nouns_song(WORDS_C))


@pytest.fixture(scope="module")
def run_d(tmp_path_factory: pytest.TempPathFactory, lrclib: Lrclib) -> Run:
    """Run the command on song list D (100 nouns)."""
    return run_ok(tmp_path_factory, "list-d", lrclib, nouns_song(WORDS_D))


SONG_1 = SongEntry(title=TITLE_1, credit=HINATA, release=RELEASE_1)
SONG_2 = SongEntry(title=TITLE_2, credit=HINATA, release=RELEASE_1)
SONG_3 = SongEntry(title=TITLE_3, credit=HINATA, release=RELEASE_2)

# Every unit song list A makes: kind, id, name and songs in song-list order.
UNITS_A: tuple[Unit, ...] = (
    Unit(kind="song", id=song_id(TITLE_1), name=TITLE_1, songs=[SONG_1]),
    Unit(kind="song", id=song_id(TITLE_2), name=TITLE_2, songs=[SONG_2]),
    Unit(kind="song", id=song_id(TITLE_3), name=TITLE_3, songs=[SONG_3]),
    Unit(
        kind="release",
        id=release_id(RELEASE_1),
        name=RELEASE_1,
        songs=[SONG_1, SONG_2],
    ),
    Unit(kind="release", id=release_id(RELEASE_2), name=RELEASE_2, songs=[SONG_3]),
    Unit(
        kind="generation",
        id="hinatazaka46-gen2",
        name="日向坂46 2期生",
        songs=[SONG_2],
    ),
    Unit(
        kind="year",
        id="hinatazaka46-2019",
        name="日向坂46 2019年",
        songs=[SONG_1, SONG_2],
    ),
    Unit(kind="year", id="hinatazaka46-2020", name="日向坂46 2020年", songs=[SONG_3]),
    Unit(
        kind="group",
        id="hinatazaka46",
        name=HINATA,
        songs=[SONG_1, SONG_2, SONG_3],
    ),
    Unit(
        kind="group",
        id="hinatazaka46-lineage",
        name=LINEAGE_NAME,
        songs=[SONG_1, SONG_2, SONG_3],
    ),
)
UNIT_IDS = [f"{unit['kind']}/{unit['id']}" for unit in UNITS_A]
EMPTY_UNITS = (
    ("song", song_id(TITLE_3)),
    ("release", release_id(RELEASE_2)),
    ("year", "hinatazaka46-2020"),
)
WORDED_UNITS = [
    (unit["kind"], unit["id"])
    for unit in UNITS_A
    if (unit["kind"], unit["id"]) not in EMPTY_UNITS
]
NO_LYRICS_STATS = Stats(songs=0, tokens=0, types=0, missing=1)


# Units (集計単位).


def test_list_a_writes_exactly_the_ten_frequency_files(run_a: Run) -> None:
    """Song list A writes exactly one frequency JSON for each of its ten units."""
    expected = {f"{unit['kind']}/{unit['id']}.json" for unit in UNITS_A}

    assert relative_files(run_a.output / "frequencies") == expected


@pytest.mark.parametrize("unit", UNITS_A, ids=UNIT_IDS)
def test_each_unit_has_the_kind_id_and_name_of_the_design(
    run_a: Run,
    unit: Unit,
) -> None:
    """`unit.kind`, `unit.id` and `unit.name` follow the table of the design."""
    written = frequency(run_a, unit["kind"], unit["id"])["unit"]

    assert (written["kind"], written["id"], written["name"]) == (
        unit["kind"],
        unit["id"],
        unit["name"],
    )


@pytest.mark.parametrize("unit", UNITS_A, ids=UNIT_IDS)
def test_each_unit_lists_all_its_songs_in_song_list_order(
    run_a: Run,
    unit: Unit,
) -> None:
    """`unit.songs` lists every song of the unit, cached or not, in row order."""
    written = frequency(run_a, unit["kind"], unit["id"])["unit"]

    assert written["songs"] == unit["songs"]


# Words and statistics (語と統計値).


def test_group_stats_count_songs_tokens_types_and_missing(run_a: Run) -> None:
    """The group unit counts 2 songs, 11 tokens, 10 types and 1 missing song."""
    stats = frequency(run_a, "group", "hinatazaka46")["stats"]

    assert stats == Stats(songs=2, tokens=11, types=10, missing=1)


def test_group_words_are_ordered_by_count_then_code_point(run_a: Run) -> None:
    """`走る` with count 2 comes first; the other nine words follow by code point."""
    words = frequency(run_a, "group", "hinatazaka46")["words"]

    assert words[0] == Word(word="走る", count=2)
    rest = words[1:]
    assert len(rest) == 9  # noqa: PLR2004  # the nine words after the first, per the issue
    assert all(entry["count"] == 1 for entry in rest), rest
    rest_words = [entry["word"] for entry in rest]
    assert rest_words == sorted(rest_words)


def test_counted_parts_of_speech_appear(run_a: Run) -> None:
    """Nouns, a na-adjective, an adverb, a verb, an adjective and an interjection."""
    words = words_of(run_a, "group", "hinatazaka46")

    for word in ("机", "上", "空", "静か", "ゆっくり", "歩く", "青い", "おはよう"):
        assert word in words, word


def test_particles_and_auxiliaries_do_not_appear(run_a: Run) -> None:
    """Particles and auxiliary verbs are not counted."""
    words = words_of(run_a, "group", "hinatazaka46")

    for word in ("の", "で", "に", "た", "だ"):
        assert word not in words, word


def test_a_song_of_only_dropped_parts_of_speech_has_no_words(run_b: Run) -> None:
    """Song list B's song has an empty `words` and zero tokens."""
    data = frequency(run_b, "song", song_id(TITLE_4))

    assert data["words"] == []
    assert data["stats"]["tokens"] == 0


def test_a_song_with_no_words_gets_no_png(run_b: Run) -> None:
    """Song list B's song, having no words, has no PNG under `wordclouds/song/`."""
    unit_id = song_id(TITLE_4)

    assert (run_b.output / "frequencies" / "song" / f"{unit_id}.json").is_file()
    assert not (run_b.output / "wordclouds" / "song" / f"{unit_id}.png").exists()


def test_words_are_counted_in_their_dictionary_form(run_a: Run) -> None:
    """`走った` and `走る` count as `走る` twice, and `走っ` does not appear."""
    words = frequency(run_a, "group", "hinatazaka46")["words"]

    assert Word(word="走る", count=2) in words
    assert "走っ" not in [entry["word"] for entry in words]


def test_single_hiragana_words_are_not_counted(run_a: Run) -> None:
    """`め` is dropped as one hiragana character, while `とじる` is counted."""
    words = words_of(run_a, "group", "hinatazaka46")

    assert "め" not in words
    assert "とじる" in words


def test_a_stop_word_is_not_counted(run_a_desk_stopword: Run) -> None:
    """With `机` in the stop words file, `机` does not appear."""
    words = words_of(run_a_desk_stopword, "group", "hinatazaka46")

    assert "机" not in words
    assert "空" in words


def test_a_stop_word_is_left_out_of_the_stats(run_a_desk_stopword: Run) -> None:
    """With `机` in the stop words file, the group counts 10 tokens and 9 types."""
    stats = frequency(run_a_desk_stopword, "group", "hinatazaka46")["stats"]

    assert (stats["tokens"], stats["types"]) == (10, 9)


def test_only_the_top_100_words_are_kept(run_c: Run) -> None:
    """Of song list C's 101 words, 100 are kept and `鶏` is left out."""
    words = words_of(run_c, "song", song_id(TITLE_5))

    assert len(words) == TOP_WORDS
    assert LAST_WORD_C not in words


def test_a_unit_of_100_words_keeps_them_all(run_d: Run) -> None:
    """Song list D's song keeps all of its 100 words."""
    words = words_of(run_d, "song", song_id(TITLE_5))

    assert len(words) == TOP_WORDS
    assert set(words) == set(WORDS_D)


# Shape of the output and absence of the lyrics (出力の形と歌詞の非出現).


@pytest.mark.parametrize("unit", UNITS_A, ids=UNIT_IDS)
def test_a_frequency_json_has_only_the_keys_of_the_design(
    run_a: Run,
    unit: Unit,
) -> None:
    """The JSON has `unit`, `words` and `stats` with only their documented keys."""
    data = frequency(run_a, unit["kind"], unit["id"])

    assert set(data.keys()) == {"unit", "words", "stats"}
    assert set(data["unit"].keys()) == {"kind", "id", "name", "songs"}
    for song in data["unit"]["songs"]:
        assert set(song.keys()) == {"title", "credit", "release"}
    for entry in data["words"]:
        assert set(entry.keys()) == {"word", "count"}
    assert set(data["stats"].keys()) == {"songs", "tokens", "types", "missing"}


def test_lyrics_reach_neither_the_json_nor_the_output_streams(run_a: Run) -> None:
    """No run of the dummy lyrics appears in a frequency JSON, stdout or stderr."""
    texts = [run_a.result.stdout, run_a.result.stderr]
    for path in files_under(run_a.output / "frequencies"):
        raw = path.read_text(encoding="utf-8")
        texts.append(raw)
        # Escaped non-ASCII would hide a leak from a search of the raw text.
        texts.append(json.dumps(json.loads(raw), ensure_ascii=False))

    leaks = [
        fragment for fragment in LYRIC_FRAGMENTS for text in texts if fragment in text
    ]
    assert leaks == []


# Units without lyrics, and the PNG (歌詞の無い単位と PNG).


@pytest.mark.parametrize(
    ("kind", "unit_id"),
    EMPTY_UNITS,
    ids=[f"{kind}/{unit_id}" for kind, unit_id in EMPTY_UNITS],
)
def test_a_unit_without_lyrics_has_no_words_and_no_png(
    run_a: Run,
    kind: str,
    unit_id: str,
) -> None:
    """A unit whose songs all lack lyrics has empty words, zero stats and no PNG."""
    data = frequency(run_a, kind, unit_id)

    assert data["words"] == []
    assert data["stats"] == NO_LYRICS_STATS
    assert not (run_a.output / "wordclouds" / kind / f"{unit_id}.png").exists()


def test_every_unit_with_lyrics_gets_a_png(run_a: Run) -> None:
    """Each of the seven units with lyrics has `wordclouds/<kind>/<id>.png`."""
    expected = {f"{kind}/{unit_id}.png" for kind, unit_id in WORDED_UNITS}

    assert len(expected) == 7  # noqa: PLR2004  # the seven units the issue names
    assert expected <= relative_files(run_a.output / "wordclouds")


@pytest.mark.parametrize(
    ("kind", "unit_id"),
    WORDED_UNITS,
    ids=[f"{kind}/{unit_id}" for kind, unit_id in WORDED_UNITS],
)
def test_a_png_is_1280_by_720(run_a: Run, kind: str, unit_id: str) -> None:
    """The PNG of a unit with lyrics is 1280 wide and 720 high."""
    with Image.open(run_a.output / "wordclouds" / kind / f"{unit_id}.png") as image:
        size = image.size

    assert size == (PNG_WIDTH, PNG_HEIGHT)


@pytest.mark.parametrize(
    ("kind", "unit_id"),
    WORDED_UNITS,
    ids=[f"{kind}/{unit_id}" for kind, unit_id in WORDED_UNITS],
)
def test_the_corners_of_a_png_are_opaque_white(
    run_a: Run,
    kind: str,
    unit_id: str,
) -> None:
    """The four corner pixels are RGB(255,255,255), fully opaque."""
    with Image.open(run_a.output / "wordclouds" / kind / f"{unit_id}.png") as image:
        # Converting to RGBA gives a picture without alpha an opacity of 255.
        rgba = image.convert("RGBA")
        right, bottom = rgba.width - 1, rgba.height - 1
        corners = [
            rgba.getpixel(point)
            for point in ((0, 0), (right, 0), (0, bottom), (right, bottom))
        ]

    assert corners == [WHITE] * 4


def test_two_runs_write_the_same_png_bytes(run_a: Run, run_a_again: Run) -> None:
    """Two runs on the same inputs into two directories write byte-identical PNGs."""
    first = run_a.output / "wordclouds"
    second = run_a_again.output / "wordclouds"
    names = relative_files(first)

    assert names
    assert relative_files(second) == names
    differing = [
        name
        for name in sorted(names)
        if (first / name).read_bytes() != (second / name).read_bytes()
    ]
    assert differing == []


# Stdout and errors (標準出力と誤り).


def test_stdout_is_one_line_of_counts(run_a: Run) -> None:
    """Stdout is exactly `units=10 missing=1` and a newline."""
    assert run_a.result.stdout == "units=10 missing=1\n"


def test_list_a_ends_with_exit_code_zero(run_a: Run) -> None:
    """Song list A ends with exit code 0."""
    assert run_a.result.returncode == 0


def assert_rejected(run: Run) -> None:
    """Check exit code 2, one `error:` line on stderr, and no file in the output."""
    assert run.result.returncode == EXIT_USAGE, run.result.stderr
    lines = run.result.stderr.splitlines()
    assert len(lines) == 1, lines
    assert lines[0].startswith("error:"), lines
    assert files_under(run.output) == []


def test_the_lyrics_source_is_never_contacted(run_a: Run) -> None:
    """Song list A, with the uncached ダミー曲三, sends no request to the source."""
    assert run_a.requests == ()


def test_a_wrong_header_is_rejected(tmp_path: Path, lrclib: Lrclib) -> None:
    """A song list whose first line is not the header ends with 2 and writes nothing."""
    setup = prepare(tmp_path, lrclib, SONGS_A)
    wrong = ("name", *HEADER[1:])
    write_songs(setup.songs, [row for row, _ in SONGS_A], header=wrong)

    assert_rejected(analyze(setup, tmp_path / "out"))


def test_a_duplicated_song_is_rejected(tmp_path: Path, lrclib: Lrclib) -> None:
    """A song list with ダミー曲一 of 日向坂46 twice ends with 2 and writes nothing."""
    setup = prepare(tmp_path, lrclib, SONGS_A)
    rows = [row for row, _ in SONGS_A]
    write_songs(setup.songs, [*rows, rows[0]])

    assert_rejected(analyze(setup, tmp_path / "out"))


def test_a_song_list_of_only_the_header_is_rejected(
    tmp_path: Path,
    lrclib: Lrclib,
) -> None:
    """A song list with no song after the header ends with 2 and writes nothing."""
    setup = prepare(tmp_path, lrclib, SONGS_A)
    write_songs(setup.songs, [])

    assert_rejected(analyze(setup, tmp_path / "out"))


def test_a_missing_stop_words_file_is_rejected(tmp_path: Path, lrclib: Lrclib) -> None:
    """`SLW_STOPWORDS_FILE` naming no file ends with 2 and writes nothing."""
    setup = prepare(tmp_path, lrclib, SONGS_A)
    setup.env["SLW_STOPWORDS_FILE"] = str(tmp_path / "no-such-stopwords.txt")

    assert_rejected(analyze(setup, tmp_path / "out"))


# Record of the porting source (移植元の記録).


def porting_section() -> str:
    """Return the README from its first mention of blog-wordcloud to the next `## `."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    start = readme.find("blog-wordcloud")
    assert start >= 0, "README does not mention blog-wordcloud"
    end = readme.find("\n## ", start)
    return readme[start:] if end < 0 else readme[start:end]


def porting_sentences() -> list[str]:
    """Split the porting section into sentences at `。` and at line ends."""
    return [part for part in re.split(r"[。\n]", porting_section()) if part.strip()]


def a_sentence_says(*groups: tuple[str, ...]) -> bool:
    """Tell whether one sentence holds a word of every group."""
    # Requiring the words in one sentence keeps two unrelated mentions far
    # apart in the section from passing as the statement of one change.
    return any(
        all(any(word in sentence for word in group) for group in groups)
        for sentence in porting_sentences()
    )


def test_readme_names_the_porting_source() -> None:
    """README names blog-wordcloud's `services/analysis/analyze.py` at `7587ff9`."""
    section = porting_section()

    assert "services/analysis/analyze.py" in section
    assert "7587ff9" in section


def test_readme_says_words_are_counted_in_dictionary_form() -> None:
    """README records the change to counting words in their dictionary form."""
    assert a_sentence_says(("辞書形",))


def test_readme_says_stop_words_live_in_a_file() -> None:
    """README records the change to keeping the stop words in a file."""
    assert a_sentence_says(("ストップワード",), ("ファイル",))


def test_readme_says_the_png_randomness_is_fixed() -> None:
    """README records the change to fixing the random state of the PNG."""
    assert a_sentence_says(("乱数", "random_state"), ("固定",), ("PNG",))


def test_readme_says_the_png_is_made_from_frequencies() -> None:
    """README records the change to making the PNG from frequencies, not text."""
    assert a_sentence_says(("頻度",), ("PNG",), ("歌詞", "テキスト"))
