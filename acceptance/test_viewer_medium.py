"""Acceptance test for Issue #6: the viewer site, its checks and the deploy gate."""

# The checks observe the project from the outside. They run the documented
# `bun run <script>` commands at the repository root, read the files the build
# writes (HTML parsed with html.parser, PNG compared byte for byte), read the
# CI workflow as YAML, read docs/deploy.md, ask git which paths it ignores, and
# ask the viewer's ESLint which rules apply to a file (`eslint --print-config`).
#
# They run in the repository itself rather than in a copy: the scripts need the
# installed node_modules, which CI provides with `bun install --frozen-lockfile`
# before the acceptance tests, and copying them would cost more than the run.
# The build output web/dist is git-ignored; every probe file written into the
# repository is removed again in a `finally`.
#
# Cloudflare is replaced by a local stand-in passed as CLOUDFLARE_API_BASE_URL.
# It records every request, so a deploy that went ahead, or any request at all,
# shows. Its answer to "List Access applications" has the shape of the real
# Cloudflare API v4. The token and the account ID are obviously fake.
#
# The unit names, titles and words are invented dummy text. None of it comes
# from a real song.
# Docstrings stay on one line so that either rule of the D212/D213 pair holds.

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast, override
from urllib.parse import urljoin, urlsplit

import pytest
import yaml
from PIL import Image

from acceptance.eslint_lower_bound import EXPECTED, OXLINT_DELEGATED

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DIST = WEB / "dist"
PACKAGE_JSON = ROOT / "package.json"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci-pull-request.yml"
DEPLOY_DOC = ROOT / "docs" / "deploy.md"
TIMEOUT_SECONDS = 900
DEPLOY_TIMEOUT_SECONDS = 180
OUTPUT_TAIL = 4000

CHECK_SCRIPTS = (
    "format:check",
    "lint",
    "lint:markup",
    "typecheck",
    "test:small",
    "test:medium",
    "test:storybook",
    "test:coverage",
    "e2e",
    "build",
)
LEVELS = {"off": 0, "warn": 1, "error": 2}
# `(?!\w)` rather than `\b`: no word boundary follows `:`, so `\b` would let
# `|| :` through.
MASKED_FAILURE = re.compile(r"\|\|\s*(true|:|exit 0)(?!\w)|set \+e")
SITE = "https://viewer.invalid"

# The design writes these with full-width characters, which ruff would flag as
# look-alikes of ASCII ones in a literal; code points keep them exact.
FULL_WIDTH_COLON = chr(0xFF1A)
NO_WORDS = "表示する語がありません"
STAT_NAMES = {
    "songs": "曲数",
    "tokens": "延べ語数",
    "types": "異なり語数",
    "missing": "未取得曲数",
}


# --- process helpers -----------------------------------------------------------


def _env(**settings: str) -> dict[str, str]:
    """Return the caller's environment without the viewer and Cloudflare settings."""
    hidden = ("SLW_", "CLOUDFLARE_")
    env = {
        key: value for key, value in os.environ.items() if not key.startswith(hidden)
    }
    env["NO_COLOR"] = "1"
    env.update(settings)
    return env


def _run(
    args: list[str],
    cwd: Path,
    env: dict[str, str],
    timeout: int = TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Run a command and capture its output without raising on failure."""
    executable = shutil.which(args[0])
    assert executable is not None, f"{args[0]} is not available on PATH"
    return subprocess.run(  # noqa: S603  # the arguments are fixed by this test
        [executable, *args[1:]],
        cwd=cwd,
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


def _mapping(value: object) -> dict[str, object]:
    """Return a mapping with string keys, or an empty one otherwise."""
    if not isinstance(value, dict):
        return {}
    items = cast("dict[object, object]", value)
    return {str(key): item for key, item in items.items()}


def _sequence(value: object) -> list[object]:
    """Return a sequence, or an empty one otherwise."""
    if not isinstance(value, list):
        return []
    return list(cast("list[object]", value))


def _has_script(script: str) -> bool:
    """Tell whether the root package.json defines the script."""
    if not PACKAGE_JSON.is_file():
        return False
    data: object = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    return script in _mapping(_mapping(data).get("scripts"))


def _require_script(script: str) -> None:
    """Fail unless the root package.json defines the script."""
    assert PACKAGE_JSON.is_file(), "package.json is missing at the repository root"
    assert _has_script(script), f"package.json defines no script {script}"


def _bun_run(
    script: str,
    env: dict[str, str],
    timeout: int = TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Run `bun run <script>` at the repository root."""
    _require_script(script)
    return _run(["bun", "run", script], ROOT, env, timeout)


@contextlib.contextmanager
def _probes(files: dict[Path, str]) -> Iterator[None]:
    """Write probe files for the duration of a check, then remove them."""
    try:
        for path, content in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        yield
    finally:
        for path in files:
            path.unlink(missing_ok=True)


# --- build input ---------------------------------------------------------------


def _png(color: tuple[int, int, int]) -> bytes:
    """Return the bytes of a tiny PNG filled with one colour."""
    buffer = io.BytesIO()
    Image.new("RGB", (4, 3), color).save(buffer, format="PNG")
    return buffer.getvalue()


@dataclass(frozen=True)
class UnitInput:
    """One unit of the build input: its frequency JSON and its PNG, if any."""

    kind: str
    unit_id: str
    name: str
    words: tuple[tuple[str, int], ...]
    stats: dict[str, int]
    png: bytes | None
    songs: tuple[tuple[str, str, str], ...] = field(default=())

    def frequency(self) -> dict[str, object]:
        """Return the frequency JSON in the shape the design defines."""
        return {
            "unit": {
                "kind": self.kind,
                "id": self.unit_id,
                "name": self.name,
                "songs": [
                    {"title": title, "credit": credit, "release": release}
                    for title, credit, release in self.songs
                ],
            },
            "words": [{"word": word, "count": count} for word, count in self.words],
            "stats": dict(self.stats),
        }


GROUP_UNIT = UnitInput(
    kind="group",
    unit_id="hinatazaka46",
    name="ダミー単位一",
    words=(("ダミー語一", 5), ("ダミー語二", 3), ("ダミー語三", 3)),
    stats={"songs": 7, "tokens": 4321, "types": 123, "missing": 2},
    png=_png((10, 20, 30)),
    songs=(
        ("ダミー曲一", "日向坂46", "ダミー作品一"),
        ("ダミー曲二", "日向坂46", "ダミー作品一"),
    ),
)
EMPTY_UNIT = UnitInput(
    kind="song",
    unit_id="song-0123456789abcdef",
    name="ダミー曲三",
    words=(),
    stats={"songs": 0, "tokens": 0, "types": 0, "missing": 1},
    png=None,
    songs=(("ダミー曲三", "日向坂46", "ダミー作品二"),),
)
TOP_WORDS = 100
FULL_UNIT = UnitInput(
    kind="release",
    unit_id="release-fedcba9876543210",
    name="ダミー作品三",
    words=tuple(
        (f"ダミー語{rank:03d}", 301 - rank) for rank in range(1, TOP_WORDS + 1)
    ),
    stats={"songs": 3, "tokens": 25050, "types": 100, "missing": 0},
    png=_png((200, 100, 50)),
    songs=(("ダミー曲四", "日向坂46", "ダミー作品三"),),
)
UNITS = (GROUP_UNIT, EMPTY_UNIT, FULL_UNIT)
UNITS_WITH_PNG = tuple(unit for unit in UNITS if unit.png is not None)


def _unit_ids(units: tuple[UnitInput, ...]) -> list[str]:
    """Name the parametrized units by kind."""
    return [unit.kind for unit in units]


def _write_input(
    directory: Path,
    frequencies: Mapping[str, object],
    pngs: Mapping[str, bytes],
) -> Path:
    """Write frequency JSON files and PNG files keyed by `<kind>/<id>`."""
    for key, data in frequencies.items():
        path = directory / "frequencies" / f"{key}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for key, content in pngs.items():
        path = directory / "wordclouds" / f"{key}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _write_units(directory: Path, units: tuple[UnitInput, ...]) -> Path:
    """Write the build input for the units."""
    return _write_input(
        directory,
        {f"{unit.kind}/{unit.unit_id}": unit.frequency() for unit in units},
        {
            f"{unit.kind}/{unit.unit_id}": unit.png
            for unit in units
            if unit.png is not None
        },
    )


@dataclass(frozen=True)
class Site:
    """One build of the units: the command's result and a copy of web/dist."""

    input_dir: Path
    pages: Path
    result: subprocess.CompletedProcess[str] | None

    def require(self) -> Path:
        """Fail unless the build succeeded; return the copy of its output."""
        _require_script("build")
        assert self.result is not None, "the build did not run"
        assert self.result.returncode == 0, _tail(self.result)
        return self.pages


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Site:
    """Build the units once and keep a copy of what the build wrote."""
    base = tmp_path_factory.mktemp("site")
    input_dir = _write_units(base / "input", UNITS)
    pages = base / "dist"
    if not _has_script("build"):
        return Site(input_dir=input_dir, pages=pages, result=None)
    result = _run(
        ["bun", "run", "build"], ROOT, _env(SLW_SITE_INPUT_DIR=str(input_dir))
    )
    if result.returncode == 0 and DIST.is_dir():
        shutil.copytree(DIST, pages)
    return Site(input_dir=input_dir, pages=pages, result=result)


# --- reading the pages ---------------------------------------------------------


class Page(HTMLParser):
    """Collect the text, links, images and table rows of an HTML page."""

    def __init__(self) -> None:
        """Start with nothing collected."""
        super().__init__(convert_charrefs=True)
        self.texts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.images: list[str] = []
        self.rows: list[tuple[list[str], bool]] = []
        self._hidden = 0
        self._href: str | None = None
        self._anchor: list[str] = []
        self._row: list[str] | None = None
        self._row_has_data = False
        self._cell: list[str] | None = None

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Note links, images, rows and cells as they open."""
        values = {name: value or "" for name, value in attrs}
        if tag in {"script", "style", "template"}:
            self._hidden += 1
        elif tag == "a":
            self._href = values.get("href", "")
            self._anchor = []
        elif tag == "img":
            self.images.append(values.get("src", ""))
        elif tag == "tr":
            self._row = []
            self._row_has_data = False
        elif tag in {"td", "th"}:
            self._cell = []
            self._row_has_data = self._row_has_data or tag == "td"

    @override
    def handle_endtag(self, tag: str) -> None:
        """Record links, rows and cells as they close."""
        if tag in {"script", "style", "template"}:
            self._hidden = max(0, self._hidden - 1)
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, _squash("".join(self._anchor))))
            self._href = None
        elif tag in {"td", "th"} and self._cell is not None:
            if self._row is not None:
                self._row.append(_squash("".join(self._cell)))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append((self._row, self._row_has_data))
            self._row = None

    @override
    def handle_data(self, data: str) -> None:
        """Collect visible text into the page, the open link and the open cell."""
        if self._hidden:
            return
        self.texts.append(data)
        if self._href is not None:
            self._anchor.append(data)
        if self._cell is not None:
            self._cell.append(data)

    def text_nodes(self) -> list[str]:
        """Return the non-empty text nodes with their white space squashed."""
        return [text for text in (_squash(node) for node in self.texts) if text]

    def data_rows(self) -> list[list[str]]:
        """Return the table rows that hold data cells, not only headings."""
        return [cells for cells, has_data in self.rows if has_data]


def _squash(text: str) -> str:
    """Collapse runs of white space and strip the ends."""
    return " ".join(text.split())


def _read_page(path: Path) -> Page:
    """Parse an HTML file the build wrote."""
    assert path.is_file(), f"{path.name} was not written"
    page = Page()
    page.feed(path.read_text(encoding="utf-8"))
    page.close()
    return page


def _unit_page_file(pages: Path, unit: UnitInput) -> Path:
    """Return the page file of a unit in the build output."""
    return pages / "units" / unit.kind / f"{unit.unit_id}.html"


def _resolved_path(page_url: str, reference: str) -> str:
    """Resolve a link or image reference against the page's URL."""
    return urlsplit(urljoin(page_url, reference)).path


def _unit_url(unit: UnitInput) -> str:
    """Return the URL of a unit's page on the site."""
    return f"{SITE}/units/{unit.kind}/{unit.unit_id}.html"


# --- build and pages -----------------------------------------------------------


def test_build_writes_the_index_and_a_page_per_unit(site: Site) -> None:
    """The build exits 0 and writes index.html and one page per unit."""
    pages = site.require()
    missing = [
        path.relative_to(pages).as_posix()
        for path in [
            pages / "index.html",
            *(_unit_page_file(pages, unit) for unit in UNITS),
        ]
        if not path.is_file()
    ]
    assert missing == []


@pytest.mark.parametrize("unit", UNITS, ids=_unit_ids(UNITS))
def test_index_names_and_links_every_unit(site: Site, unit: UnitInput) -> None:
    """The index shows the name of every unit and links to the unit's page."""
    page = _read_page(site.require() / "index.html")
    assert unit.name in "".join(page.texts)
    targets = {_resolved_path(f"{SITE}/index.html", href) for href, _ in page.links}
    expected = f"/units/{unit.kind}/{unit.unit_id}"
    assert targets & {expected, f"{expected}.html"}, sorted(targets)


@pytest.mark.parametrize("unit", UNITS_WITH_PNG, ids=_unit_ids(UNITS_WITH_PNG))
def test_unit_page_shows_a_copy_of_its_png(site: Site, unit: UnitInput) -> None:
    """A unit with a PNG shows the same bytes from wordclouds/ in an <img>."""
    pages = site.require()
    page = _read_page(_unit_page_file(pages, unit))
    expected = f"/wordclouds/{unit.kind}/{unit.unit_id}.png"
    sources = [_resolved_path(_unit_url(unit), src) for src in page.images]
    assert expected in sources, sources
    copy = pages / "wordclouds" / unit.kind / f"{unit.unit_id}.png"
    assert copy.is_file(), f"{expected} was not written"
    assert copy.read_bytes() == unit.png


def test_unit_page_without_png_has_no_image_and_says_so(site: Site) -> None:
    """A unit without a PNG has no <img> and says there are no words to show."""
    page = _read_page(_unit_page_file(site.require(), EMPTY_UNIT))
    assert page.images == []
    assert NO_WORDS in "".join(page.texts)


@pytest.mark.parametrize("unit", UNITS, ids=_unit_ids(UNITS))
def test_unit_page_lists_the_words_and_counts_in_order(
    site: Site, unit: UnitInput
) -> None:
    """The table has one row per word, in order, with the word and then its count."""
    page = _read_page(_unit_page_file(site.require(), unit))
    rows = page.data_rows()
    assert len(rows) == len(unit.words), rows
    for cells, (word, count) in zip(rows, unit.words, strict=True):
        assert word in cells, (word, cells)
        after_word = cells[cells.index(word) + 1 :]
        assert str(count) in after_word, (word, count, cells)


@pytest.mark.parametrize("unit", UNITS, ids=_unit_ids(UNITS))
def test_unit_page_shows_no_word_outside_its_words(site: Site, unit: UnitInput) -> None:
    """No word of another unit appears anywhere on the page, table or not."""
    # The dummy words of the units are distinct and none contains another, so a
    # substring match cannot report a word of this unit as foreign.
    page = _read_page(_unit_page_file(site.require(), unit))
    own = {word for word, _ in unit.words}
    foreign = {word for other in UNITS for word, _ in other.words} - own
    shown = "".join(page.texts)
    assert sorted(word for word in foreign if word in shown) == []


def _shows_stat(nodes: list[str], name: str, value: int) -> bool:
    """Tell whether a stat name is shown together with its value."""
    separator = rf"\s*[:{FULL_WIDTH_COLON}]?\s*"
    together = re.compile(rf"{re.escape(name)}{separator}{value}")
    alone = re.compile(rf"{re.escape(name)}{separator}")
    for index, node in enumerate(nodes):
        if together.fullmatch(node):
            return True
        following = nodes[index + 1] if index + 1 < len(nodes) else None
        if alone.fullmatch(node) and following == str(value):
            return True
    return False


@pytest.mark.parametrize("unit", UNITS, ids=_unit_ids(UNITS))
@pytest.mark.parametrize("stat", list(STAT_NAMES))
def test_unit_page_shows_each_stat_with_its_name(
    site: Site,
    unit: UnitInput,
    stat: str,
) -> None:
    """Each stat of the frequency JSON appears unchanged next to its name."""
    page = _read_page(_unit_page_file(site.require(), unit))
    nodes = page.text_nodes()
    assert _shows_stat(nodes, STAT_NAMES[stat], unit.stats[stat]), nodes


def _dist_state() -> dict[str, tuple[int, int, str]]:
    """Record every file under web/dist with its size, mtime and digest."""
    if not DIST.is_dir():
        return {}
    return {
        path.relative_to(DIST).as_posix(): (
            path.stat().st_size,
            path.stat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(DIST.rglob("*"))
        if path.is_file()
    }


def _build_must_refuse(input_dir: Path) -> None:
    """Run the build on the input; it must fail and leave web/dist untouched."""
    _require_script("build")
    before = _dist_state()
    result = _bun_run("build", _env(SLW_SITE_INPUT_DIR=str(input_dir)))
    assert result.returncode != 0, _tail(result)
    assert _dist_state() == before, "the build wrote into web/dist"


def test_build_fails_without_writing_when_the_input_is_empty(tmp_path: Path) -> None:
    """An input directory with no frequency JSON at all is refused."""
    _build_must_refuse(_write_input(tmp_path / "input", {}, {}))


def test_build_fails_without_writing_when_the_input_has_only_pngs(
    tmp_path: Path,
) -> None:
    """An input directory with PNG files but no frequency JSON is refused."""
    assert GROUP_UNIT.png is not None
    pngs = {f"{GROUP_UNIT.kind}/{GROUP_UNIT.unit_id}": GROUP_UNIT.png}
    _build_must_refuse(_write_input(tmp_path / "input", {}, pngs))


def _malformed(change: str) -> dict[str, object]:
    """Return the frequency JSON of the group unit with one change applied."""
    song: dict[str, object] = {
        "title": "ダミー曲一",
        "credit": "日向坂46",
        "release": "ダミー作品一",
    }
    unit: dict[str, object] = {
        "kind": GROUP_UNIT.kind,
        "id": GROUP_UNIT.unit_id,
        "name": GROUP_UNIT.name,
        "songs": [song],
    }
    word: dict[str, object] = {"word": "ダミー語一", "count": 5}
    stats: dict[str, object] = {**GROUP_UNIT.stats}
    data: dict[str, object] = {"unit": unit, "words": [word], "stats": stats}
    changes: dict[str, Callable[[], object]] = {
        "top-level-extra-key": lambda: data.update({"lyrics": "ダミーの本文"}),
        "unit-extra-key": lambda: unit.update({"lyrics": "ダミーの本文"}),
        "song-extra-key": lambda: song.update({"lyrics": "ダミーの本文"}),
        "word-extra-key": lambda: word.update({"context": "ダミーの前後"}),
        "stats-extra-key": lambda: stats.update({"lines": 1}),
        "stats-missing-key": lambda: stats.pop("missing"),
        "words-missing": lambda: data.pop("words"),
        "count-not-a-number": lambda: word.update({"count": "5"}),
        "word-not-a-string": lambda: word.update({"word": 5}),
        "songs-not-a-list": lambda: unit.update({"songs": "ダミー曲一"}),
    }
    changes[change]()
    return data


MALFORMED = (
    "top-level-extra-key",
    "unit-extra-key",
    "song-extra-key",
    "word-extra-key",
    "stats-extra-key",
    "stats-missing-key",
    "words-missing",
    "count-not-a-number",
    "word-not-a-string",
    "songs-not-a-list",
)


@pytest.mark.parametrize("change", MALFORMED)
def test_build_fails_without_writing_on_a_malformed_frequency_json(
    tmp_path: Path,
    change: str,
) -> None:
    """One frequency JSON off the design's shape fails the whole build."""
    frequencies = {
        f"{EMPTY_UNIT.kind}/{EMPTY_UNIT.unit_id}": EMPTY_UNIT.frequency(),
        f"{GROUP_UNIT.kind}/{GROUP_UNIT.unit_id}": _malformed(change),
    }
    _build_must_refuse(_write_input(tmp_path / "input", frequencies, {}))


# --- generated files -----------------------------------------------------------


def test_generated_files_are_git_ignored() -> None:
    """The analysis output and the build output are ignored by git."""
    paths = (
        "out/frequencies/song/x.json",
        "out/wordclouds/song/x.png",
        "web/dist/index.html",
    )
    tracked = [
        path
        for path in paths
        if _run(
            ["git", "check-ignore", "-q", "--no-index", path], ROOT, _env()
        ).returncode
        != 0
    ]
    assert tracked == [], f"not ignored by git: {tracked}"


# --- development scripts -------------------------------------------------------


@pytest.mark.parametrize("script", CHECK_SCRIPTS)
def test_script_exits_zero_on_the_unchanged_repository(site: Site, script: str) -> None:
    """Every check script, and the build, succeeds on the repository as committed."""
    # The build needs an input; the units of this test stand in for out/.
    result = _bun_run(script, _env(SLW_SITE_INPUT_DIR=str(site.input_dir)))
    assert result.returncode == 0, _tail(result)


PROBE_DIR = WEB / "src"


def test_format_check_fails_on_an_unformatted_file() -> None:
    """The format check exits non-zero when a file under web/ is not formatted."""
    _require_script("format:check")
    probe = {PROBE_DIR / "at-probe-format.ts": "export const atProbe   =   {a:1}\n"}
    with _probes(probe):
        result = _bun_run("format:check", _env())
    assert result.returncode != 0, _tail(result)


def test_lint_fails_on_an_eslint_violation() -> None:
    """The lint exits non-zero when a file under web/ breaks an ESLint rule."""
    # A function declaration breaks Zipnami's no-restricted-syntax rule, which
    # only ESLint checks; the file is formatted and type-correct otherwise.
    _require_script("lint")
    source = (
        "/** Probe written by the acceptance test. */\n"
        "export function atProbe(): number {\n"
        "  return 1;\n"
        "}\n"
    )
    with _probes({PROBE_DIR / "at-probe-lint.ts": source}):
        result = _bun_run("lint", _env())
    assert result.returncode != 0, _tail(result)


def test_typecheck_fails_on_a_type_error() -> None:
    """The type check exits non-zero when a file under web/ has a type error."""
    _require_script("typecheck")
    probe = {
        PROBE_DIR / "at-probe-types.ts": 'export const atProbe: number = "text";\n'
    }
    with _probes(probe):
        result = _bun_run("typecheck", _env())
    assert result.returncode != 0, _tail(result)


# --- CI workflow ---------------------------------------------------------------


def _ci_jobs() -> list[dict[str, object]]:
    """Return the jobs of the pull_request CI workflow."""
    assert CI_WORKFLOW.is_file(), ".github/workflows/ci-pull-request.yml is missing"
    loaded: object = yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))
    jobs = _mapping(_mapping(loaded).get("jobs"))
    return [_mapping(job) for job in jobs.values()]


@pytest.mark.parametrize("script", CHECK_SCRIPTS)
def test_ci_runs_the_script_and_fails_the_job_when_it_fails(script: str) -> None:
    """The workflow runs `bun run <script>` in a step whose failure fails the job."""
    command = re.compile(r"\bbun run " + re.escape(script) + r"(?![\w:-])")
    found = [
        (job, step, run)
        for job in _ci_jobs()
        for step in (_mapping(item) for item in _sequence(job.get("steps")))
        for run in [step.get("run")]
        if isinstance(run, str) and command.search(run)
    ]
    assert found, f"no step runs `bun run {script}`"
    for job, step, run in found:
        assert job.get("continue-on-error") in {None, False}
        assert step.get("continue-on-error") in {None, False}
        assert MASKED_FAILURE.search(run) is None, run


# --- ESLint lower bound --------------------------------------------------------

# A rule Zipnami enables but hands over to oxlint (eslint-plugin-oxlint turns it
# off in ESLint, and `lint` runs oxlint before ESLint) is satisfied when the
# viewer's ESLint leaves it off as well, provided Zipnami delegates that very
# rule (OXLINT_DELEGATED). Any other rule must be at least as severe as in
# Zipnami: off < warn < error. The same allowance applies to the rules of
# strictTypeChecked and stylisticTypeChecked.


def _severity(value: object) -> int:
    """Return the numeric severity of a rule entry from --print-config."""
    # A rule is either a bare severity or a list that starts with it.
    first = (_sequence(value) or [value])[0]
    if isinstance(first, int):
        return first
    return LEVELS[str(first)]


def _print_config(file: str, *config: str) -> dict[str, int]:
    """Ask ESLint, from web/, which rules apply to the file and how severely."""
    assert WEB.is_dir(), "web/ is missing"
    result = _run(
        ["bun", "x", "--no-install", "eslint", *config, "--print-config", file],
        WEB,
        _env(),
    )
    assert result.returncode == 0, _tail(result)
    rules = _mapping(_mapping(json.loads(result.stdout)).get("rules"))
    return {name: _severity(value) for name, value in rules.items()}


def _weaker(actual: dict[str, int], expected: dict[str, int]) -> list[str]:
    """List the expected rules the actual config leaves weaker."""
    return [
        f"{rule}: at least {wanted}, got {actual.get(rule, 0)}"
        for rule, wanted in sorted(expected.items())
        if actual.get(rule, 0) < wanted
        and not (actual.get(rule, 0) == 0 and rule in OXLINT_DELEGATED)
    ]


@pytest.mark.parametrize("file", list(EXPECTED))
def test_eslint_enables_zipnami_rules_at_least_as_strictly(file: str) -> None:
    """Each rule Zipnami enables for a file group is as severe for the same files."""
    actual = _print_config(file)
    expected = {rule: LEVELS[severity] for rule, severity in EXPECTED[file].items()}
    assert _weaker(actual, expected) == []


STRICT_PROBE = (
    'import tseslint from "typescript-eslint";\n'
    "\n"
    "export default [\n"
    "  ...tseslint.configs.strictTypeChecked,\n"
    "  ...tseslint.configs.stylisticTypeChecked,\n"
    "];\n"
)


def test_eslint_enables_every_strict_and_stylistic_type_checked_rule() -> None:
    """Every rule of the installed strict and stylistic type-checked configs is on."""
    # The probe config holds only the two typescript-eslint configs, so ESLint
    # reports the rules they enable in the installed version.
    assert WEB.is_dir(), "web/ is missing"
    probe = WEB / "at-probe-strict.eslint.mjs"
    with _probes({probe: STRICT_PROBE}):
        presets = _print_config("src/x.ts", "--config", probe.name)
    enabled = {rule: 1 for rule, severity in presets.items() if severity > 0}
    assert enabled, "the typescript-eslint configs enabled no rule"
    assert _weaker(_print_config("src/x.tsx"), enabled) == []


# --- deploy documentation ------------------------------------------------------


def _deploy_doc() -> str:
    """Read docs/deploy.md."""
    assert DEPLOY_DOC.is_file(), "docs/deploy.md is missing"
    return DEPLOY_DOC.read_text(encoding="utf-8")


def test_deploy_doc_exists() -> None:
    """The deploy procedure is written down in docs/deploy.md."""
    assert DEPLOY_DOC.is_file(), "docs/deploy.md is missing"


def test_deploy_doc_protects_production_and_preview_hosts() -> None:
    """The procedure protects the production and the preview host with Access."""
    text = _deploy_doc()
    assert "Access" in text
    assert re.search("アプリケーション|application", text, re.IGNORECASE)
    previews = set(re.findall(r"\*\.([^\s`'\"*/]+?)\.pages\.dev", text))
    assert previews, "no preview host *.<project>.pages.dev"
    productions = [
        project
        for project in previews
        if re.search(r"(?<![\w.*-])" + re.escape(project) + r"\.pages\.dev", text)
    ]
    assert productions, f"no production host for {sorted(previews)}"


def test_deploy_doc_allows_only_the_access_email() -> None:
    """The procedure sets the policy to allow the address in SLW_ACCESS_EMAIL."""
    text = _deploy_doc()
    assert re.search(r"\ballow\b", text, re.IGNORECASE)
    assert "SLW_ACCESS_EMAIL" in text
    assert re.search("ポリシー|policy", text, re.IGNORECASE)


# --- deploy gate ---------------------------------------------------------------

PROJECT = "at-viewer-probe"
PRODUCTION = f"{PROJECT}.pages.dev"
PREVIEW = f"*.{PROJECT}.pages.dev"
OWNER = "owner@example.com"
ACCOUNT = "0123456789abcdef0123456789abcdef"
APPS_PATH = f"/accounts/{ACCOUNT}/access/apps"
SETTINGS = {
    "CLOUDFLARE_API_TOKEN": "test-token",
    "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
    "SLW_PAGES_PROJECT": PROJECT,
    "SLW_ACCESS_EMAIL": OWNER,
}


@dataclass(frozen=True)
class Reply:
    """A status and a body the stand-in answers with."""

    status: int
    body: bytes


def _json(data: object) -> bytes:
    """Encode a JSON body."""
    return json.dumps(data).encode()


# Anything but the Access applications is answered with an API error, so a
# deploy that went ahead stops soon after its first request.
OTHER_REPLY = Reply(
    400,
    _json(
        {
            "success": False,
            "errors": [{"code": 8000007, "message": "Project not found."}],
            "messages": [],
            "result": None,
        },
    ),
)


class CloudflareHandler(BaseHTTPRequestHandler):
    """Stand in for the Cloudflare API: record every request and answer it."""

    requests: ClassVar[list[str]]
    apps_reply: ClassVar[list[Reply]]

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the server quiet."""

    def _answer(self) -> None:
        """Record the request and answer with the configured reply."""
        self.requests.append(f"{self.command} {self.path}")
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        path = urlsplit(self.path).path
        reply = self.apps_reply[0] if path.endswith(APPS_PATH) else OTHER_REPLY
        self.send_response(reply.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply.body)))
        self.end_headers()
        self.wfile.write(reply.body)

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
    apps_reply: list[Reply]

    def serve(self, reply: Reply) -> None:
        """Answer the Access applications with the reply and forget old requests."""
        self.apps_reply[0] = reply
        self.requests.clear()


@pytest.fixture(scope="module")
def cloudflare() -> Iterator[Cloudflare]:
    """Serve the stand-in Cloudflare API on a free local port."""
    requests: list[str] = []
    apps_reply = [Reply(500, b"")]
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


def _email(address: str) -> dict[str, object]:
    """Return an include rule for one email address."""
    return {"email": {"email": address}}


EVERYONE: dict[str, object] = {"everyone": {}}


def _policy(
    decision: str = "allow", include: list[dict[str, object]] | None = None
) -> dict[str, object]:
    """Return an Access policy as the API embeds it in an application."""
    return {
        "id": "00000000-0000-4000-8000-000000000001",
        "name": "Dummy policy",
        "decision": decision,
        "include": [_email(OWNER)] if include is None else include,
        "exclude": [],
        "require": [],
        "precedence": 1,
    }


def _app(
    *hosts: str, policies: list[dict[str, object]] | None = None
) -> dict[str, object]:
    """Return a self-hosted Access application protecting the hosts."""
    return {
        "id": "00000000-0000-4000-8000-000000000002",
        "uid": "00000000-0000-4000-8000-000000000002",
        "name": f"Dummy application for {hosts[0]}",
        "type": "self_hosted",
        "domain": hosts[0],
        "self_hosted_domains": list(hosts),
        "destinations": [{"type": "public", "uri": host} for host in hosts],
        "policies": [_policy()] if policies is None else policies,
        "session_duration": "24h",
        "app_launcher_visible": True,
    }


def _apps(
    apps: list[dict[str, object]], *, success: object = True, status: int = 200
) -> Reply:
    """Return a "List Access applications" answer with the applications."""
    body: dict[str, object] = {
        "success": success,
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
    return Reply(status, _json(body))


def _closed_to_owner() -> list[dict[str, object]]:
    """Return applications that protect both hosts for the owner only."""
    return [_app(PRODUCTION), _app(PREVIEW)]


def _with_production_policies(*policies: dict[str, object]) -> list[dict[str, object]]:
    """Protect both hosts, the production host with the given policies."""
    return [_app(PRODUCTION, policies=list(policies)), _app(PREVIEW)]


def _with_preview_include(*include: dict[str, object]) -> list[dict[str, object]]:
    """Protect both hosts, the preview host allowing the given include rules."""
    return [_app(PRODUCTION), _app(PREVIEW, policies=[_policy(include=list(include))])]


OPEN_GATES = {
    "one-application-per-host": _apps(_closed_to_owner()),
    "one-application-for-both-hosts": _apps([_app(PRODUCTION, PREVIEW)]),
    "unrelated-application-ignored": _apps(
        [
            *_closed_to_owner(),
            _app("other.example.com", policies=[_policy(include=[EVERYONE])]),
        ],
    ),
}
CLOSED_GATES = {
    "no-application": _apps([]),
    "production-only": _apps([_app(PRODUCTION)]),
    "preview-only": _apps([_app(PREVIEW)]),
    "bypass-decision": _apps(_with_production_policies(_policy("bypass"))),
    "deny-decision": _apps(_with_production_policies(_policy("deny"))),
    "non-identity-decision": _apps(_with_production_policies(_policy("non_identity"))),
    "second-policy-bypasses-everyone": _apps(
        _with_production_policies(_policy(), _policy("bypass", [EVERYONE])),
    ),
    "everyone": _apps(_with_preview_include(EVERYONE)),
    "owner-and-everyone": _apps(_with_preview_include(_email(OWNER), EVERYONE)),
    "email-domain": _apps(
        _with_preview_include({"email_domain": {"domain": "example.com"}})
    ),
    "other-email": _apps(_with_preview_include(_email("someone@example.com"))),
    "owner-and-other-email": _apps(
        _with_preview_include(_email(OWNER), _email("someone@example.com")),
    ),
    "ip": _apps(_with_preview_include({"ip": {"ip": "192.0.2.0/24"}})),
    "country": _apps(_with_preview_include({"geo": {"country_code": "JP"}})),
    "group": _apps(
        _with_preview_include(
            {"group": {"id": "00000000-0000-4000-8000-000000000003"}}
        ),
    ),
}
UNUSABLE_ANSWERS = {
    "status-500": _apps(_closed_to_owner(), status=500),
    "status-403": _apps(_closed_to_owner(), status=403),
    "not-json": Reply(200, b"<html>not json</html>"),
    "success-false": _apps(_closed_to_owner(), success=False),
    "success-missing": Reply(
        200, _json({"errors": [], "messages": [], "result": _closed_to_owner()})
    ),
    "success-not-boolean": _apps(_closed_to_owner(), success="true"),
}


@dataclass(frozen=True)
class DeployRun:
    """One run of `bun run deploy` and the requests the stand-in received."""

    returncode: int | None
    output: str
    requests: tuple[str, ...]

    def deploy_requests(self) -> list[str]:
        """Return the requests that concern Pages."""
        return [request for request in self.requests if "/pages" in request]


def _deploy(
    cloudflare: Cloudflare, reply: Reply, settings: dict[str, str]
) -> DeployRun:
    """Run `bun run deploy` against the stand-in answering with the reply."""
    _require_script("deploy")
    cloudflare.serve(reply)
    env = _env(
        CLOUDFLARE_API_BASE_URL=cloudflare.url,
        NO_PROXY="127.0.0.1,localhost",
        no_proxy="127.0.0.1,localhost",
        CI="true",
        WRANGLER_SEND_METRICS="false",
        **settings,
    )
    try:
        result = _run(["bun", "run", "deploy"], ROOT, env, DEPLOY_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return DeployRun(None, "timed out", tuple(cloudflare.requests))
    return DeployRun(result.returncode, _tail(result), tuple(cloudflare.requests))


MISSING_SETTINGS = [
    pytest.param(name, value, id=f"{name}-{label}")
    for name in SETTINGS
    for value, label in ((None, "unset"), ("", "empty"))
]


@pytest.mark.parametrize(("name", "value"), MISSING_SETTINGS)
def test_deploy_without_a_setting_makes_no_request_and_fails(
    site: Site,
    cloudflare: Cloudflare,
    name: str,
    value: str | None,
) -> None:
    """Without one of the four settings, deploy asks Cloudflare nothing and fails."""
    site.require()
    settings = {key: setting for key, setting in SETTINGS.items() if key != name}
    if value is not None:
        settings[name] = value
    run = _deploy(cloudflare, OPEN_GATES["one-application-per-host"], settings)
    assert run.returncode not in {None, 0}, run.output
    assert run.requests == (), run.requests


@pytest.mark.parametrize("scenario", list(CLOSED_GATES))
def test_deploy_refuses_when_access_is_not_closed_to_the_owner(
    site: Site,
    cloudflare: Cloudflare,
    scenario: str,
) -> None:
    """Access that leaves a host open or lets others in stops the deploy."""
    site.require()
    run = _deploy(cloudflare, CLOSED_GATES[scenario], SETTINGS)
    assert run.returncode not in {None, 0}, run.output
    assert run.deploy_requests() == [], run.requests


@pytest.mark.parametrize("scenario", list(UNUSABLE_ANSWERS))
def test_deploy_refuses_when_the_api_answer_is_unusable(
    site: Site,
    cloudflare: Cloudflare,
    scenario: str,
) -> None:
    """A non-2xx, unreadable or unsuccessful API answer stops the deploy."""
    site.require()
    run = _deploy(cloudflare, UNUSABLE_ANSWERS[scenario], SETTINGS)
    assert run.returncode not in {None, 0}, run.output
    assert run.deploy_requests() == [], run.requests


@pytest.mark.parametrize("scenario", list(OPEN_GATES))
def test_deploy_requests_a_pages_deploy_when_access_is_closed_to_the_owner(
    site: Site,
    cloudflare: Cloudflare,
    scenario: str,
) -> None:
    """With both hosts allowed to the owner only, deploy asks for the Pages project."""
    # wrangler fails against the stand-in afterwards, so the exit code is not
    # part of this check; the request for the project is.
    site.require()
    run = _deploy(cloudflare, OPEN_GATES[scenario], SETTINGS)
    wanted = f"/pages/projects/{PROJECT}"
    assert any(wanted in request for request in run.requests), (
        run.requests,
        run.output,
    )
