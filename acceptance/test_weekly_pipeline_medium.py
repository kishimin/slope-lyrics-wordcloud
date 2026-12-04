"""Acceptance test for Issue #7: the weekly pipeline from fetching to deploying."""

# The checks observe the project from the outside. They run the commands
# `python -m slope_lyrics_wordcloud.lyrics` and `python -m
# slope_lyrics_wordcloud.analysis` (what `uv run poe lyrics` and `uv run poe
# analyze` run) in a throwaway working directory, with the `directory` lyrics
# source, song lists written as CSV files and a stand-in `$RUNNER_TEMP`. They
# read the workflow as YAML, ask git which paths it ignores, and run `bun run
# build` and `bun run deploy` at the repository root, with Cloudflare replaced
# by a local stand-in passed as CLOUDFLARE_API_BASE_URL.
#
# Every lyric used here is invented dummy text written for this test. It
# carries a marker that no real song contains, so a leak of the lyrics into the
# output or onto the disk can be found by searching for the marker. The token,
# account ID and email address are obviously fake.
# Docstrings stay on one line so that either rule of the D212/D213 pair holds.

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast, override
from urllib.parse import urlsplit

import pytest
import yaml

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS_DIR = ROOT / ".github" / "workflows"
PIPELINE = WORKFLOWS_DIR / "weekly-pipeline.yml"
TIMEOUT_SECONDS = 600
BUILD_TIMEOUT_SECONDS = 900
DEPLOY_TIMEOUT_SECONDS = 180
OUTPUT_TAIL = 4000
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
HIRAGANA = "けやき坂46"

DUMMY_MARKER = "QZXWEEKLYMARKER"


def _dummy_lyrics(number: int) -> tuple[str, ...]:
    """Return the invented lines of dummy song number `number`."""
    return (
        f"{DUMMY_MARKER}{number} 机の上で青い傘が静かに眠る",
        f"坂道の途中で手紙を{number}通ゆっくり折りたたむ",
        f"{DUMMY_MARKER}{number} 窓の外の雲を数えて歩く",
    )


@dataclass(frozen=True)
class Song:
    """One row of a song list and the dummy lyrics the source holds for it."""

    title: str
    credit: str
    lines: tuple[str, ...] | None

    def row(self, **changes: str) -> dict[str, str]:
        """Return the CSV row of the song, with the given values changed."""
        values = {
            "title": self.title,
            "credit": self.credit,
            "release": "ダミー作品一",
            "release_type": "single",
            "track_type": "title",
            "release_date": "2019-03-27",
            "generation": "",
        }
        values.update(changes)
        return values

    def text(self) -> str:
        """Return the dummy lyrics as one text."""
        assert self.lines is not None
        return "\n".join(self.lines)


FOUND_1 = Song("ダミー曲一", HINATA, _dummy_lyrics(1))
FOUND_2 = Song("ダミー曲二", HINATA, _dummy_lyrics(2))
FOUND_3 = Song("ダミー曲三", HINATA, _dummy_lyrics(3))
MISSING = Song("どこにも無いダミー曲", HINATA, None)
HIRAGANA_FOUND = Song("ダミー曲四", HIRAGANA, _dummy_lyrics(4))
HIRAGANA_MISSING = Song("どこにも無いダミー曲五", HIRAGANA, None)
ALL_SONGS = (FOUND_1, FOUND_2, FOUND_3, MISSING, HIRAGANA_FOUND, HIRAGANA_MISSING)
ALL_LINES = tuple(line for song in ALL_SONGS for line in song.lines or ())

COUNTS = re.compile(r"found=(\d+) not-found=(\d+)")
ANALYSIS_COUNTS = re.compile(r"units=\d+ missing=\d+")


# --- process helpers -----------------------------------------------------------


def _python_env(**settings: str) -> dict[str, str]:
    """Build the environment with only the given lyrics and analysis settings."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("SLW_") and key != "RUNNER_TEMP"
    }
    env["PYTHONPATH"] = str(ROOT / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(settings)
    return env


def _run_module(
    module: str,
    workdir: Path,
    env: dict[str, str],
    *args: str,
) -> subprocess.CompletedProcess[str]:
    """Run a module of the project in the working directory."""
    return subprocess.run(  # noqa: S603  # the command line is built from constants
        [sys.executable, "-m", module, *args],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_SECONDS,
        check=False,
    )


def _run(
    args: list[str],
    env: dict[str, str],
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Run a command at the repository root without raising on failure."""
    executable = shutil.which(args[0])
    assert executable is not None, f"{args[0]} is not available on PATH"
    return subprocess.run(  # noqa: S603  # the arguments are fixed by this test
        [executable, *args[1:]],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _tail(result: subprocess.CompletedProcess[str]) -> str:
    """Return the end of the combined output for assertion messages."""
    return (result.stdout + result.stderr)[-OUTPUT_TAIL:]


def _output_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    """Return the non-empty lines of stdout and stderr together."""
    text = f"{result.stdout}\n{result.stderr}"
    return [line.strip() for line in text.splitlines() if line.strip()]


def _leaked_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    """List the dummy lyric lines found in stdout or stderr."""
    return [
        line for line in ALL_LINES if line in result.stdout or line in result.stderr
    ]


# --- lyrics fetching from a song list -------------------------------------------


@dataclass(frozen=True)
class Place:
    """A working directory, a source directory and a cache under a runner temp."""

    base: Path
    workdir: Path
    source: Path
    cache: Path
    env: dict[str, str]


@pytest.fixture
def place(tmp_path: Path) -> Place:
    """Hold the dummy lyrics in the directory source and point the cache at temp."""
    workdir = tmp_path / "work"
    workdir.mkdir()
    source = tmp_path / "source"
    for song in ALL_SONGS:
        if song.lines is not None:
            song_dir = source / song.credit
            song_dir.mkdir(parents=True, exist_ok=True)
            (song_dir / f"{song.title}.txt").write_text(song.text(), encoding="utf-8")
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    cache = runner_temp / "lyrics"
    env = _python_env(
        SLW_LYRICS_SOURCE="directory",
        SLW_LYRICS_SOURCE_DIR=str(source),
        RUNNER_TEMP=str(runner_temp),
        SLW_LYRICS_CACHE_DIR=str(cache),
    )
    return Place(tmp_path, workdir, source, cache, env)


def _write_songs(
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


def _fetch_songs(place: Place, *song_lists: Path) -> subprocess.CompletedProcess[str]:
    """Run `fetch` with one `--songs <CSV>` argument per song list."""
    args = ["fetch"]
    for song_list in song_lists:
        args.extend(["--songs", str(song_list)])
    return _run_module("slope_lyrics_wordcloud.lyrics", place.workdir, place.env, *args)


def _files_under(directory: Path) -> list[Path]:
    """List the files under the directory; none when it does not exist."""
    return sorted(path for path in directory.rglob("*") if path.is_file())


def _cached_texts(place: Place) -> list[str]:
    """Return the contents of every file in the cache."""
    return [path.read_text(encoding="utf-8") for path in _files_under(place.cache)]


def _holders_outside_the_source(place: Place) -> list[Path]:
    """List the files outside the source directory that carry the marker."""
    needle = DUMMY_MARKER.encode()
    return [
        path
        for path in _files_under(place.base)
        if place.source not in path.parents and needle in path.read_bytes()
    ]


def _counts(result: subprocess.CompletedProcess[str]) -> tuple[int, int]:
    """Read `found=<N> not-found=<M>` from the only line of stdout."""
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 1, lines
    match = COUNTS.fullmatch(lines[0])
    assert match is not None, lines
    return int(match.group(1)), int(match.group(2))


def test_fetch_songs_puts_every_row_of_the_song_list_into_the_cache(
    place: Place,
) -> None:
    """Every row of the song list has its lyrics fetched into the cache."""
    songs = (FOUND_1, FOUND_2, FOUND_3)
    song_list = _write_songs(place.base / "songs.csv", [song.row() for song in songs])

    result = _fetch_songs(place, song_list)

    assert result.returncode == 0, result.stderr
    cached = _cached_texts(place)
    missing = [song.title for song in songs if song.text() not in cached]
    assert missing == []


def test_fetch_songs_prints_only_one_line_of_counts(place: Place) -> None:
    """Stdout is the single line `found=2 not-found=1`."""
    rows = [FOUND_1.row(), MISSING.row(), FOUND_2.row()]
    song_list = _write_songs(place.base / "songs.csv", rows)

    result = _fetch_songs(place, song_list)

    assert result.returncode == 0, result.stderr
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    assert lines == ["found=2 not-found=1"]


@pytest.mark.parametrize("files", [1, 2], ids=["one-song-list", "two-song-lists"])
def test_found_and_not_found_add_up_to_the_rows_of_the_song_lists(
    place: Place,
    files: int,
) -> None:
    """`N + M` equals the number of rows in the song lists passed with `--songs`."""
    hinata = [FOUND_1.row(), MISSING.row(), FOUND_2.row()]
    hiragana = [HIRAGANA_FOUND.row(), HIRAGANA_MISSING.row()]
    song_lists = [_write_songs(place.base / "hinatazaka46.csv", hinata)]
    rows = len(hinata)
    if files == 2:  # noqa: PLR2004  # the second song list of the parametrization
        song_lists.insert(
            0, _write_songs(place.base / "hiragana-keyakizaka46.csv", hiragana)
        )
        rows += len(hiragana)

    result = _fetch_songs(place, *song_lists)

    assert result.returncode == 0, result.stderr
    found, not_found = _counts(result)
    assert found + not_found == rows


def _wrong_song_lists() -> dict[str, tuple[tuple[str, ...], list[dict[str, str]]]]:
    """Return song lists that `survey` rejects, each after valid rows."""
    # The valid rows come first, so a command that fetched row by row before
    # checking the whole list would already have written their lyrics.
    valid = [FOUND_1.row(), FOUND_2.row()]
    reordered = ("credit", "title", *HEADER[2:])
    return {
        "reordered-header": (reordered, valid),
        "unknown-credit": (HEADER, [*valid, FOUND_3.row(credit="ダミー坂46")]),
        "mixed-credits": (HEADER, [*valid, HIRAGANA_FOUND.row()]),
        "wrong-release-type": (HEADER, [*valid, FOUND_3.row(release_type="ep")]),
        "wrong-track-type": (HEADER, [*valid, FOUND_3.row(track_type="unit")]),
        "impossible-date": (HEADER, [*valid, FOUND_3.row(release_date="2026-02-30")]),
        "wrong-generation": (HEADER, [*valid, FOUND_3.row(generation="01")]),
        "repeated-title": (HEADER, [*valid, FOUND_1.row()]),
        "no-songs": (HEADER, []),
    }


WRONG_SONG_LISTS = _wrong_song_lists()


def _require_songs_option(place: Place) -> Path:
    """Fetch a valid song list into a separate cache; return that cache."""
    # Without this, a command that did not know `--songs` at all would end with
    # 2 and write nothing, and the rejections below would pass for that reason.
    control = place.cache.parent / "control-lyrics"
    song_list = _write_songs(place.base / "valid.csv", [FOUND_3.row()])
    env = {**place.env, "SLW_LYRICS_CACHE_DIR": str(control)}
    result = _run_module(
        "slope_lyrics_wordcloud.lyrics",
        place.workdir,
        env,
        "fetch",
        "--songs",
        str(song_list),
    )
    assert result.returncode == 0, result.stderr
    return control


@pytest.mark.parametrize("case", list(WRONG_SONG_LISTS))
def test_a_wrong_song_list_writes_nothing_into_the_cache(
    place: Place,
    case: str,
) -> None:
    """A song list `survey` would reject leaves the cache without any lyrics."""
    control = _require_songs_option(place)
    header, rows = WRONG_SONG_LISTS[case]
    song_list = _write_songs(place.base / "songs.csv", rows, header)

    _fetch_songs(place, song_list)

    assert _files_under(place.cache) == []
    holders = _holders_outside_the_source(place)
    assert [path for path in holders if control not in path.parents] == []


@pytest.mark.parametrize("case", list(WRONG_SONG_LISTS))
def test_a_wrong_song_list_ends_with_exit_code_2(place: Place, case: str) -> None:
    """A song list `survey` would reject ends `fetch` with exit code 2."""
    _require_songs_option(place)
    header, rows = WRONG_SONG_LISTS[case]
    song_list = _write_songs(place.base / "songs.csv", rows, header)

    result = _fetch_songs(place, song_list)

    assert result.returncode == EXIT_USAGE, result.stderr


# --- reading the workflow -------------------------------------------------------


def _mapping(value: object) -> dict[str, object]:
    """Return a YAML mapping with string keys, or an empty one otherwise."""
    if not isinstance(value, dict):
        return {}
    items = cast("dict[object, object]", value)
    return {str(key): item for key, item in items.items()}


def _sequence(value: object) -> list[object]:
    """Return a YAML sequence, or an empty one otherwise."""
    if not isinstance(value, list):
        return []
    return list(cast("list[object]", value))


def _load_yaml(path: Path) -> dict[str, object]:
    """Load a YAML document as a mapping."""
    loaded: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    return _mapping(loaded)


def _workflow() -> dict[str, object]:
    """Load the weekly pipeline workflow."""
    assert PIPELINE.is_file(), ".github/workflows/weekly-pipeline.yml is missing"
    return _load_yaml(PIPELINE)


def _jobs(workflow: dict[str, object]) -> list[dict[str, object]]:
    """Return the jobs of a workflow."""
    return [_mapping(job) for job in _mapping(workflow.get("jobs")).values()]


def _steps(job: dict[str, object]) -> list[dict[str, object]]:
    """Return the steps of a job."""
    return [_mapping(step) for step in _sequence(job.get("steps"))]


def _run_of(step: dict[str, object]) -> str:
    """Return the step's run script, or an empty text."""
    run = step.get("run")
    return run if isinstance(run, str) else ""


def _env_of(node: dict[str, object]) -> dict[str, str]:
    """Return the `env` of a workflow, job or step with its values as text."""
    return {key: str(value) for key, value in _mapping(node.get("env")).items()}


def _strings(node: object) -> list[str]:
    """Collect every string scalar in a YAML tree, keys included."""
    if isinstance(node, str):
        return [node]
    found: list[str] = []
    for key, value in _mapping(node).items():
        found.append(key)
        found.extend(_strings(value))
    for item in _sequence(node):
        found.extend(_strings(item))
    return found


FETCH = re.compile(r"\buv\s+run\s+poe\s+lyrics\s+fetch\b(?:\\\n|[^\n])*?--songs\b")
ANALYZE = re.compile(r"\buv\s+run\s+poe\s+analyze(?![\w-])")
BUILD = re.compile(r"\bbun\s+run\s+build(?![\w:-])")
DEPLOY = re.compile(r"\bbun\s+run\s+deploy(?![\w:-])")
STAGES = {"fetch": FETCH, "analyze": ANALYZE, "build": BUILD, "deploy": DEPLOY}


@dataclass(frozen=True)
class Pipeline:
    """The workflow, the job that runs the four steps, and where they are."""

    workflow: dict[str, object]
    job: dict[str, object]
    steps: list[dict[str, object]]
    index: dict[str, int]

    def step(self, stage: str) -> dict[str, object]:
        """Return the step of a stage."""
        return self.steps[self.index[stage]]


def _first_step(steps: list[dict[str, object]], pattern: re.Pattern[str]) -> int:
    """Return the index of the first step whose run matches, or -1."""
    for index, step in enumerate(steps):
        if pattern.search(_run_of(step)):
            return index
    return -1


def _pipeline() -> Pipeline:
    """Find the one job that runs fetching, analysis, build and deploy."""
    workflow = _workflow()
    candidates: list[Pipeline] = []
    for job in _jobs(workflow):
        steps = _steps(job)
        index = {name: _first_step(steps, pattern) for name, pattern in STAGES.items()}
        if all(position >= 0 for position in index.values()):
            candidates.append(Pipeline(workflow, job, steps, index))
    assert candidates, "no job runs all of fetch --songs, analyze, build and deploy"
    return candidates[0]


def _triggers(workflow: dict[str, object]) -> object:
    """Return the `on` of a workflow, which PyYAML reads as the key true."""
    return workflow.get("on", workflow.get("True"))


def _trigger_names(workflow: dict[str, object]) -> set[str]:
    """Return the names of the events that start a workflow."""
    triggers = _triggers(workflow)
    names = {str(item) for item in _sequence(triggers)} | set(_mapping(triggers))
    if isinstance(triggers, str):
        names.add(triggers)
    return names


# --- workflow ------------------------------------------------------------------


def test_the_weekly_pipeline_workflow_exists() -> None:
    """`.github/workflows/weekly-pipeline.yml` is in the repository."""
    assert PIPELINE.is_file(), ".github/workflows/weekly-pipeline.yml is missing"


def test_the_workflow_starts_only_on_schedule_and_workflow_dispatch() -> None:
    """The triggers are `schedule` and `workflow_dispatch` and nothing else."""
    assert _trigger_names(_workflow()) == {"schedule", "workflow_dispatch"}


WEEKDAY = re.compile(r"[0-7]|sun|mon|tue|wed|thu|fri|sat", re.IGNORECASE)
SINGLE_NUMBER = re.compile(r"\d{1,2}")


def test_the_schedule_is_one_cron_on_one_weekday() -> None:
    """`schedule` has one cron, and that cron names exactly one day of the week."""
    schedule = _sequence(_mapping(_triggers(_workflow())).get("schedule"))
    assert len(schedule) == 1, schedule
    cron = _mapping(schedule[0]).get("cron")
    assert isinstance(cron, str), schedule
    fields = cron.split()
    assert len(fields) == 5, cron  # noqa: PLR2004  # the five fields of a cron
    minute, hour, day, month, weekday = fields
    # Once a week means one weekday at one time, on every day of the month and
    # in every month; a day of the month would add runs on that day as well.
    assert WEEKDAY.fullmatch(weekday), cron
    assert (day, month) == ("*", "*"), cron
    assert SINGLE_NUMBER.fullmatch(minute), cron
    assert SINGLE_NUMBER.fullmatch(hour), cron


def test_the_workflow_only_reads_the_contents() -> None:
    """The workflow's permissions are `contents: read` and nothing else."""
    workflow = _workflow()
    assert _mapping(workflow.get("permissions")) == {"contents": "read"}
    # A job's own permissions would replace the workflow's for that job.
    for job in _jobs(workflow):
        if "permissions" in job:
            assert _mapping(job.get("permissions")) == {"contents": "read"}, job


def test_the_four_steps_are_in_one_job() -> None:
    """Fetching, analysis, build and deploy are four steps of the same job."""
    pipeline = _pipeline()
    assert len(set(pipeline.index.values())) == len(STAGES), pipeline.index


def test_the_four_steps_run_in_order() -> None:
    """The steps run in the order fetch, analyze, build, deploy."""
    index = _pipeline().index
    order = [index[stage] for stage in STAGES]
    assert order == sorted(order), index
    assert len(set(order)) == len(order), index


def test_neither_the_job_nor_its_steps_continue_on_error() -> None:
    """The job and every one of its steps lack `continue-on-error`."""
    pipeline = _pipeline()
    assert pipeline.job.get("continue-on-error") in {None, False}
    for step in pipeline.steps:
        assert step.get("continue-on-error") in {None, False}, step


@pytest.mark.parametrize("stage", list(STAGES))
def test_the_step_does_not_run_always(stage: str) -> None:
    """The step has no `if: always()`."""
    condition = str(_pipeline().step(stage).get("if", ""))
    assert re.search(r"always\s*\(\s*\)", condition) is None, condition


# `(?!\w)` rather than `\b`: no word boundary follows `:`, so `\b` would let
# `|| :` through.
MASKED_FAILURE = re.compile(r"\|\|\s*(true|:|exit 0)(?!\w)|set \+e")


@pytest.mark.parametrize("stage", list(STAGES))
def test_the_step_does_not_mask_a_failure(stage: str) -> None:
    """The step's run has none of `|| true`, `|| :`, `|| exit 0` or `set +e`."""
    run = _run_of(_pipeline().step(stage))
    assert MASKED_FAILURE.search(run) is None, run


# --- where the pipeline keeps its files ------------------------------------------

RUNNER_TEMP_FORMS = re.compile(
    r"\$\{\{\s*runner\.temp\s*\}\}|\$\{RUNNER_TEMP\}|\$RUNNER_TEMP(?!\w)",
)
RUNNER_TEMP = "<runner.temp>"
VALUE = r"(\"[^\"]*\"|'[^']*'|[^\s;\"'`]+)"


def _under_runner_temp(value: str) -> str | None:
    """Return the path in a canonical form if it lies under the runner temp."""
    path = RUNNER_TEMP_FORMS.sub(RUNNER_TEMP, value.strip().strip("\"'"))
    if not path.startswith(f"{RUNNER_TEMP}/"):
        return None
    parts = [part for part in path[len(RUNNER_TEMP) + 1 :].split("/") if part]
    if not parts or ".." in parts or any("$" in part for part in parts):
        return None
    return "/".join([RUNNER_TEMP, *parts])


def _assigned(run: str, name: str) -> str | None:
    """Return the last value a run script assigns to the variable, if any."""
    # This covers `NAME=value command`, `export NAME=value` and a line written
    # to $GITHUB_ENV with `echo "NAME=value"`.
    pattern = re.compile(r"(?:^|[\s;\"'])(?:export\s+)?" + name + "=" + VALUE)
    matches: list[str] = pattern.findall(run)
    return matches[-1] if matches else None


def _setting(pipeline: Pipeline, stage: str, name: str) -> str | None:
    """Return the value a stage's step sees for an environment variable."""
    step = pipeline.step(stage)
    if name in _env_of(step):
        return _env_of(step)[name]
    inline = _assigned(_run_of(step), name)
    if inline is not None:
        return inline
    earlier = [
        value
        for previous in pipeline.steps[: pipeline.index[stage]]
        if (value := _assigned(_run_of(previous), name)) is not None
    ]
    if earlier:
        return earlier[-1]
    for node in (pipeline.job, pipeline.workflow):
        if name in _env_of(node):
            return _env_of(node)[name]
    return None


@pytest.mark.parametrize("stage", ["fetch", "analyze"])
def test_the_lyrics_cache_lies_under_the_runner_temp(stage: str) -> None:
    """`SLW_LYRICS_CACHE_DIR` points under `runner.temp` for fetching and analysis."""
    value = _setting(_pipeline(), stage, "SLW_LYRICS_CACHE_DIR")
    assert value is not None, f"the {stage} step has no SLW_LYRICS_CACHE_DIR"
    assert _under_runner_temp(value) is not None, value


def test_fetching_and_analysis_use_the_same_cache() -> None:
    """The analysis reads the cache the fetching step wrote."""
    pipeline = _pipeline()
    places = [
        _setting(pipeline, stage, "SLW_LYRICS_CACHE_DIR")
        for stage in ("fetch", "analyze")
    ]
    assert None not in places, places
    canonical = {_under_runner_temp(place or "") for place in places}
    assert len(canonical) == 1, places
    assert None not in canonical, places


def test_the_analysis_output_is_the_build_input_under_the_runner_temp() -> None:
    """`--output` and `SLW_SITE_INPUT_DIR` name one directory under `runner.temp`."""
    pipeline = _pipeline()
    run = _run_of(pipeline.step("analyze"))
    outputs: list[str] = re.findall(r"--output(?:=|\s+)" + VALUE, run)
    assert len(outputs) == 1, run
    site_input = _setting(pipeline, "build", "SLW_SITE_INPUT_DIR")
    assert site_input is not None, "the build step has no SLW_SITE_INPUT_DIR"
    output_dir = _under_runner_temp(outputs[0])
    assert output_dir is not None, outputs[0]
    assert _under_runner_temp(site_input) == output_dir, (outputs[0], site_input)


# --- keeping lyrics and output inside the job -------------------------------------

SHELL_TRACE = re.compile(
    r"\bset\s+-[a-wyz]*x|\bset\s+-o\s+xtrace\b|\bbash\s+-[a-wyz]*x",
)


def test_the_workflow_does_not_trace_the_shell() -> None:
    """No value of the workflow turns on `set -x` or `bash -x`."""
    traced = [text for text in _strings(_workflow()) if SHELL_TRACE.search(text)]
    assert traced == []


def test_fetch_songs_prints_only_the_counts_and_no_lyric_line(place: Place) -> None:
    """With dummy lyrics, stdout and stderr together are the one line of counts."""
    rows = [FOUND_1.row(), MISSING.row(), FOUND_2.row()]
    song_list = _write_songs(place.base / "songs.csv", rows)

    result = _fetch_songs(place, song_list)

    assert result.returncode == 0, result.stderr
    # The lyrics really were fetched, so their absence below is meaningful.
    assert FOUND_1.text() in _cached_texts(place)
    lines = _output_lines(result)
    assert len(lines) == 1, lines
    assert COUNTS.fullmatch(lines[0]), lines
    assert _leaked_lines(result) == []


def _cache_key(credit: str, title: str) -> str:
    """Return the cache key: SHA-256 of the credit, a NUL and the title, in hex."""
    return hashlib.sha256(f"{credit}\0{title}".encode()).hexdigest()


def test_analyze_prints_only_the_counts_and_no_lyric_line(place: Place) -> None:
    """With a cache of dummy lyrics, analysis prints one `units= missing=` line."""
    place.cache.mkdir(parents=True)
    for song in (FOUND_1, FOUND_2):
        path = place.cache / f"{_cache_key(song.credit, song.title)}.txt"
        path.write_text(song.text(), encoding="utf-8")
    rows = [FOUND_1.row(), FOUND_2.row(), MISSING.row()]
    song_list = _write_songs(place.base / "songs.csv", rows)
    stopwords = place.base / "stopwords.txt"
    stopwords.write_text("", encoding="utf-8")
    env = {**place.env, "SLW_STOPWORDS_FILE": str(stopwords)}
    output = place.base / "runner-temp" / "out"

    result = _run_module(
        "slope_lyrics_wordcloud.analysis",
        place.workdir,
        env,
        "--songs",
        str(song_list),
        "--output",
        str(output),
    )

    assert result.returncode == 0, result.stderr
    # Words were counted from the lyrics, so their absence below is meaningful.
    assert _files_under(output / "wordclouds"), "no word cloud was written"
    lines = _output_lines(result)
    assert len(lines) == 1, lines
    assert ANALYSIS_COUNTS.fullmatch(lines[0]), lines
    assert _leaked_lines(result) == []


FORBIDDEN_ACTIONS = re.compile(
    r"^\s*actions/(upload-artifact|cache|upload-pages-artifact|deploy-pages)"
    r"(/|@|\s*$)",
    re.IGNORECASE,
)
# Any action whose name speaks of releases is taken to create one.
RELEASE_ACTION = re.compile(r"release", re.IGNORECASE)
FORBIDDEN_COMMANDS = re.compile(
    r"\bgit\b[^\n;&|]*?\s(commit|push)\b|\bgh\s+release\b|/releases\b",
)


def _workflow_files() -> list[Path]:
    """List every workflow of the repository."""
    return sorted([*WORKFLOWS_DIR.glob("*.yml"), *WORKFLOWS_DIR.glob("*.yaml")])


def _all_steps(workflow: dict[str, object]) -> list[dict[str, object]]:
    """Return every step of every job of a workflow."""
    return [step for job in _jobs(workflow) for step in _steps(job)]


def _uses_of(workflow: dict[str, object]) -> list[str]:
    """Return the `uses` of every job and step of a workflow."""
    jobs = _jobs(workflow)
    values = [job.get("uses") for job in jobs]
    values.extend(step.get("uses") for step in _all_steps(workflow))
    return [value for value in values if isinstance(value, str)]


def test_no_workflow_hands_lyrics_or_output_out_of_the_job() -> None:
    """No workflow uploads, caches, publishes to Pages, releases, commits or pushes."""
    assert PIPELINE.is_file(), ".github/workflows/weekly-pipeline.yml is missing"
    offenders: list[str] = []
    for path in _workflow_files():
        workflow = _load_yaml(path)
        offenders.extend(
            f"{path.name}: {uses}"
            for uses in _uses_of(workflow)
            if FORBIDDEN_ACTIONS.match(uses) or RELEASE_ACTION.search(uses)
        )
        offenders.extend(
            f"{path.name}: {_run_of(step)}"
            for step in _all_steps(workflow)
            if FORBIDDEN_COMMANDS.search(_run_of(step))
        )
    assert offenders == []


@pytest.mark.parametrize(
    "path",
    ["out/frequencies/song/x.json", "out/wordclouds/song/x.png", "out/coverage.json"],
)
def test_the_analysis_output_is_ignored_by_git(path: str) -> None:
    """Frequency JSON, PNG and coverage JSON under `out/` are ignored by git."""
    result = _run(
        ["git", "check-ignore", "-q", "--no-index", path], dict(os.environ), 60
    )
    assert result.returncode == 0, f"{path} is not ignored by git"


# --- deploy step and secrets ------------------------------------------------------

SECRET_NAMES = (
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "SLW_PAGES_PROJECT",
    "SLW_ACCESS_EMAIL",
)


def test_the_deploy_step_runs_bun_run_deploy_and_not_wrangler() -> None:
    """The deploy step calls `bun run deploy`; no step or action calls wrangler."""
    pipeline = _pipeline()
    assert DEPLOY.search(_run_of(pipeline.step("deploy")))
    wrangler = [
        text
        for step in pipeline.steps
        for text in (_run_of(step), str(step.get("uses", "")))
        if re.search("wrangler", text, re.IGNORECASE)
    ]
    assert wrangler == []


@pytest.mark.parametrize("name", SECRET_NAMES)
def test_the_deploy_step_takes_the_value_from_the_secret(name: str) -> None:
    """The deploy step's `env` sets the name to `${{ secrets.<name> }}` only."""
    env = _env_of(_pipeline().step("deploy"))
    assert name in env, f"the deploy step's env has no {name}"
    secret = re.compile(r"\$\{\{\s*secrets\." + name + r"\s*\}\}")
    assert secret.fullmatch(env[name].strip()), env[name]


@pytest.mark.parametrize("name", SECRET_NAMES)
def test_the_name_is_in_no_other_env(name: str) -> None:
    """Neither the workflow, any job nor any other step has the name in `env`."""
    pipeline = _pipeline()
    deploy = pipeline.step("deploy")
    others: list[dict[str, object]] = [pipeline.workflow]
    for job in _jobs(pipeline.workflow):
        others.append(job)
        others.extend(step for step in _steps(job) if step != deploy)
    holders = [node for node in others if name in _env_of(node)]
    assert holders == []


# --- deploy gate ----------------------------------------------------------------

PROJECT = "at-weekly-probe"
PRODUCTION = f"{PROJECT}.pages.dev"
PREVIEW = f"*.{PROJECT}.pages.dev"
FAKE_BEARER = "test-token-weekly-0123456789"
OWNER = "owner@example.com"
ACCOUNT = "0123456789abcdef0123456789abcdef"
APPS_PATH = f"/accounts/{ACCOUNT}/access/apps"
SETTINGS = {
    "CLOUDFLARE_API_TOKEN": FAKE_BEARER,
    "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
    "SLW_PAGES_PROJECT": PROJECT,
    "SLW_ACCESS_EMAIL": OWNER,
}


def _json(data: object) -> bytes:
    """Encode a JSON body."""
    return json.dumps(data).encode()


# Anything but the Access applications is answered with an API error, so a
# deploy that went ahead stops soon after its first request.
OTHER_REPLY = _json(
    {
        "success": False,
        "errors": [{"code": 8000007, "message": "Project not found."}],
        "messages": [],
        "result": None,
    },
)


class CloudflareHandler(BaseHTTPRequestHandler):
    """Stand in for the Cloudflare API: record every request and answer it."""

    requests: ClassVar[list[str]]
    apps_reply: ClassVar[list[bytes]]

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def _answer(self) -> None:
        """Record the request and answer the Access applications or an error."""
        self.requests.append(f"{self.command} {self.path}")
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        is_apps = urlsplit(self.path).path.endswith(APPS_PATH)
        status, body = (200, self.apps_reply[0]) if is_apps else (400, OTHER_REPLY)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        """Answer a GET request."""
        self._answer()

    def do_POST(self) -> None:
        """Answer a POST request."""
        self._answer()

    def do_PUT(self) -> None:
        """Answer a PUT request."""
        self._answer()

    def do_PATCH(self) -> None:
        """Answer a PATCH request."""
        self._answer()

    def do_DELETE(self) -> None:
        """Answer a DELETE request."""
        self._answer()


@dataclass(frozen=True)
class Cloudflare:
    """The stand-in Cloudflare API: its base URL and what it was asked."""

    url: str
    requests: list[str]
    apps_reply: list[bytes]

    def serve(self, apps: list[dict[str, object]]) -> None:
        """Answer the Access applications with the list and forget old requests."""
        body: dict[str, object] = {
            "success": True,
            "errors": [],
            "messages": [],
            "result": apps,
            "result_info": {
                "page": 1,
                "per_page": 50,
                "count": len(apps),
                "total_count": len(apps),
                "total_pages": 1,
            },
        }
        self.apps_reply[0] = _json(body)
        self.requests.clear()


@pytest.fixture(scope="module")
def cloudflare() -> Iterator[Cloudflare]:
    """Serve the stand-in Cloudflare API on a free local port."""
    requests: list[str] = []
    apps_reply = [b""]
    attributes = {"requests": requests, "apps_reply": apps_reply}
    handler = type("BoundCloudflareHandler", (CloudflareHandler,), attributes)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    try:
        yield Cloudflare(
            url=f"http://{host!s}:{port}/client/v4",
            requests=requests,
            apps_reply=apps_reply,
        )
    finally:
        server.shutdown()
        server.server_close()


def _bun_env(**settings: str) -> dict[str, str]:
    """Return the caller's environment without the viewer and Cloudflare settings."""
    hidden = ("SLW_", "CLOUDFLARE_")
    env = {
        key: value for key, value in os.environ.items() if not key.startswith(hidden)
    }
    env["NO_COLOR"] = "1"
    env.update(settings)
    return env


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Build the site once from a dummy unit, as the step before the deploy does."""
    # A unit without words needs no PNG; its frequency JSON follows the design.
    unit_id = "song-0123456789abcdef"
    song = {"title": "ダミー曲六", "credit": HINATA, "release": "ダミー作品"}
    frequency: dict[str, object] = {
        "unit": {"kind": "song", "id": unit_id, "name": "ダミー曲六", "songs": [song]},
        "words": [],
        "stats": {"songs": 0, "tokens": 0, "types": 0, "missing": 1},
    }
    input_dir = tmp_path_factory.mktemp("site-input")
    path = input_dir / "frequencies" / "song" / f"{unit_id}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(frequency, ensure_ascii=False), encoding="utf-8")
    result = _run(
        ["bun", "run", "build"],
        _bun_env(SLW_SITE_INPUT_DIR=str(input_dir)),
        BUILD_TIMEOUT_SECONDS,
    )
    assert result.returncode == 0, _tail(result)


@dataclass(frozen=True)
class DeployRun:
    """One run of `bun run deploy` and the requests the stand-in received."""

    returncode: int | None
    stdout: str
    stderr: str
    requests: tuple[str, ...]


def _deploy(
    cloudflare: Cloudflare,
    apps: list[dict[str, object]],
    settings: dict[str, str],
) -> DeployRun:
    """Run `bun run deploy` against the stand-in answering with the applications."""
    cloudflare.serve(apps)
    env = _bun_env(
        CLOUDFLARE_API_BASE_URL=cloudflare.url,
        NO_PROXY="127.0.0.1,localhost",
        no_proxy="127.0.0.1,localhost",
        CI="true",
        WRANGLER_SEND_METRICS="false",
        **settings,
    )
    try:
        result = _run(["bun", "run", "deploy"], env, DEPLOY_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return DeployRun(None, "", "timed out", tuple(cloudflare.requests))
    return DeployRun(
        result.returncode, result.stdout, result.stderr, tuple(cloudflare.requests)
    )


def _email(address: str) -> dict[str, object]:
    """Return an include rule for one email address."""
    return {"email": {"email": address}}


def _app(
    host: str,
    decision: str = "allow",
    include: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """Return a self-hosted Access application protecting one host."""
    policy: dict[str, object] = {
        "id": "00000000-0000-4000-8000-000000000001",
        "name": "Dummy policy",
        "decision": decision,
        "include": [_email(OWNER)] if include is None else include,
        "exclude": [],
        "require": [],
        "precedence": 1,
    }
    return {
        "id": "00000000-0000-4000-8000-000000000002",
        "uid": "00000000-0000-4000-8000-000000000002",
        "name": f"Dummy application for {host}",
        "type": "self_hosted",
        "domain": host,
        "self_hosted_domains": [host],
        "destinations": [{"type": "public", "uri": host}],
        "policies": [policy],
        "session_duration": "24h",
        "app_launcher_visible": True,
    }


CLOSED_GATES: dict[str, list[dict[str, object]]] = {
    "no-application": [],
    "production-only": [_app(PRODUCTION)],
    "everyone": [_app(PRODUCTION), _app(PREVIEW, include=[{"everyone": {}}])],
    "bypass": [_app(PRODUCTION, decision="bypass"), _app(PREVIEW)],
    "other-email": [_app(PRODUCTION), _app(PREVIEW, include=[_email("x@example.com")])],
}


@pytest.mark.usefixtures("built")
def test_deploy_fails_when_the_four_values_are_empty(cloudflare: Cloudflare) -> None:
    """With the four values empty, as unset Secrets give them, deploy fails."""
    empty: dict[str, str] = dict.fromkeys(SECRET_NAMES, "")
    run = _deploy(cloudflare, [_app(PRODUCTION), _app(PREVIEW)], empty)
    assert run.returncode not in {None, 0}, run.stderr[-OUTPUT_TAIL:]


@pytest.mark.usefixtures("built")
@pytest.mark.parametrize("scenario", list(CLOSED_GATES))
def test_deploy_fails_without_a_pages_request_when_access_is_not_closed(
    cloudflare: Cloudflare,
    scenario: str,
) -> None:
    """Access short of the gate fails deploy, and Pages is never asked to deploy."""
    run = _deploy(cloudflare, CLOSED_GATES[scenario], SETTINGS)
    assert run.returncode not in {None, 0}, run.stderr[-OUTPUT_TAIL:]
    wanted = f"/pages/projects/{PROJECT}"
    pages = [request for request in run.requests if wanted in request]
    assert pages == [], run.requests


@pytest.mark.usefixtures("built")
@pytest.mark.parametrize("scenario", list(CLOSED_GATES))
def test_a_closed_gate_prints_neither_the_token_nor_the_email(
    cloudflare: Cloudflare,
    scenario: str,
) -> None:
    """When the gate stops deploy, the token and the email reach no output stream."""
    run = _deploy(cloudflare, CLOSED_GATES[scenario], SETTINGS)
    assert run.returncode not in {None, 0}, run.stderr[-OUTPUT_TAIL:]
    for secret in (FAKE_BEARER, OWNER):
        assert secret not in run.stdout
        assert secret not in run.stderr
