"""Acceptance test for Issue #2: the development foundation and pull_request CI."""

# The checks observe the project from the outside. They run the documented
# `uv run poe <task>` commands in a throwaway copy of the project, read the CI
# workflow as YAML, and read the configuration files a contributor would read.
# Docstrings stay on one line so that either rule of the D212/D213 pair holds.

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pytest
import yaml

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS_DIR = ROOT / ".github" / "workflows"
CI_WORKFLOW = WORKFLOWS_DIR / "ci-pull-request.yml"
TIMEOUT_SECONDS = 280
OUTPUT_TAIL = 4000

CHECK_TASKS = (
    "format-check",
    "lint",
    "typecheck",
    "test-small",
    "test-medium",
    "coverage",
)

# Ruff rules that docs/design.md allows to be ignored: the formatter conflicts,
# plus one rule of each mutually exclusive pair.
ALLOWED_IGNORES = frozenset(
    {
        "W191",
        "E111",
        "E114",
        "E117",
        "D206",
        "D300",
        "Q000",
        "Q001",
        "Q002",
        "Q003",
        "COM812",
        "COM819",
        "ISC001",
        "ISC002",
        "D203",
        "D211",
        "D212",
        "D213",
    },
)
EXCLUSIVE_PAIRS = (("D203", "D211"), ("D212", "D213"))

# Built by concatenation so that this file itself never contains a suppression
# comment that a line-based checker would report.
NOQA = "# no" + "qa"
TYPE_IGNORE = "# type" + ": ignore"
PYRIGHT_IGNORE = "# pyright" + ": ignore"
REASON = "  # the acceptance test needs this suppression"

PROBE_DOCSTRING = '"""Probe module written by the acceptance test."""'
LONG_LINE = 'LONG_TEXT = "' + "a" * 400 + '"'
NOQA_LINE = f"{LONG_LINE}  {NOQA}: E501"
TYPE_LINE = f"VALUE: int = 1  {TYPE_IGNORE}[assignment]"
PYRIGHT_LINE = f"VALUE: int = 1  {PYRIGHT_IGNORE}[reportAssignmentType]"

REASONED_SUPPRESSIONS = {
    "noqa": f"{NOQA_LINE}{REASON}",
    "type-ignore": f"{TYPE_LINE}{REASON}",
    "pyright-ignore": f"{PYRIGHT_LINE}{REASON}",
}
UNREASONED_SUPPRESSIONS = {
    "noqa-without-reason": NOQA_LINE,
    "noqa-with-empty-reason": f"{NOQA_LINE}  #",
    "type-ignore-without-reason": TYPE_LINE,
    "pyright-ignore-without-reason": PYRIGHT_LINE,
}

MASKED_FAILURE = re.compile(r"\|\|\s*(true|:|exit 0)\b|set \+e")
FORBIDDEN_USES = re.compile(
    r"^\s*actions/(upload-artifact|cache)(/|@|\s*$)",
    re.IGNORECASE,
)
LOCK_TARGET = "acceptance/at_lock_target.txt"
LOCK_KEPT = "acceptance/at_lock_kept.txt"
LOCK_ADDED = "acceptance/at_lock_added.txt"


# --- process helpers -----------------------------------------------------------


def _env(workspace: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment isolated from the caller's venv and git config."""
    empty_config = workspace / "empty-gitconfig"
    empty_config.touch()
    hidden = {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}
    env = {key: value for key, value in os.environ.items() if key not in hidden}
    env.update(
        {
            "GIT_CONFIG_GLOBAL": str(empty_config),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Acceptance Test",
            "GIT_AUTHOR_EMAIL": "acceptance@example.invalid",
            "GIT_COMMITTER_NAME": "Acceptance Test",
            "GIT_COMMITTER_EMAIL": "acceptance@example.invalid",
            "UV_OFFLINE": "1",
            "UV_LINK_MODE": "copy",
            "UV_NO_PROGRESS": "1",
        },
    )
    if extra is not None:
        env.update(extra)
    return env


def _run(
    args: list[str],
    cwd: Path,
    env: dict[str, str],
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
        timeout=TIMEOUT_SECONDS,
        check=False,
    )


def _tail(result: subprocess.CompletedProcess[str]) -> str:
    """Return the end of the combined output for assertion messages."""
    return (result.stdout + result.stderr)[-OUTPUT_TAIL:]


def _pyproject(project: Path) -> dict[str, Any]:
    """Read pyproject.toml of the given project directory."""
    path = project / "pyproject.toml"
    assert path.is_file(), "pyproject.toml is missing"
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _poe_tasks(project: Path) -> dict[str, Any]:
    """Return the poethepoet task table of the given project."""
    poe: dict[str, Any] = _pyproject(project).get("tool", {}).get("poe", {})
    return poe.get("tasks", {})


# --- sandbox: a throwaway copy of the project ----------------------------------


@pytest.fixture(scope="session")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Provide an empty directory shared by the sandbox-based checks."""
    return tmp_path_factory.mktemp("issue-2")


def _sandbox(workspace: Path) -> Path:
    """Copy the project into the workspace once and return the copy."""
    project = workspace / "project"
    copied = workspace / "copied"
    if copied.exists():
        return project
    listing = _run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        ROOT,
        dict(os.environ),
    )
    assert listing.returncode == 0, _tail(listing)
    for name in listing.stdout.split("\0"):
        source = ROOT / name
        # Running test-acceptance in the copy would rerun these very tests, so
        # the copy keeps the acceptance support files but not the test modules.
        is_acceptance_test = name.startswith("acceptance/test_")
        if name and source.is_file() and not is_acceptance_test:
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    copied.touch()
    return project


def _package_dir(project: Path) -> Path:
    """Locate the importable package named after the project."""
    name = str(_pyproject(project)["project"]["name"])
    module = re.sub(r"[-_.]+", "_", name).lower()
    candidates = [
        candidate
        for candidate in (project / "src" / module, project / module)
        if (candidate / "__init__.py").is_file()
    ]
    assert candidates, f"no package {module} under src/ or the project root"
    return candidates[0]


def _tests_dir(project: Path) -> Path:
    """Return the first configured test path that is not acceptance/."""
    tool: dict[str, Any] = _pyproject(project).get("tool", {})
    options = tool.get("pytest", {}).get("ini_options", {})
    for path in options.get("testpaths", []):
        if not str(path).strip("./").startswith("acceptance"):
            return project / str(path)
    return project / "tests"


def _poe(
    workspace: Path,
    task: str,
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `uv run poe <task>` inside the sandbox copy of the project."""
    project = _sandbox(workspace)
    assert task in _poe_tasks(project), f"poe task {task} is not defined"
    return _run(
        ["uv", "run", "poe", task, *args],
        project,
        _env(workspace, extra_env),
    )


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


def _module(*lines: str) -> str:
    """Join source lines into a module that ends with a newline."""
    return "\n".join(lines) + "\n"


# --- verification commands -----------------------------------------------------


@pytest.mark.parametrize("task", CHECK_TASKS)
def test_check_command_exits_zero_on_the_clean_project(
    workspace: Path,
    task: str,
) -> None:
    """Every verification command succeeds on the project as committed."""
    result = _poe(workspace, task)
    assert result.returncode == 0, _tail(result)


@pytest.mark.parametrize(
    ("task", "tool"),
    [
        ("format-check", "ruff format"),
        ("lint", "ruff check"),
        ("typecheck", "pyright"),
    ],
)
def test_check_command_is_backed_by_the_required_tool(task: str, tool: str) -> None:
    """The format, lint and type checks run ruff format, ruff and pyright."""
    tasks = _poe_tasks(ROOT)
    assert task in tasks, f"poe task {task} is not defined"
    # Follow references to other tasks, as sequences and refs name them.
    pending = [task]
    seen: set[str] = set()
    texts: list[str] = []
    while pending:
        current = pending.pop()
        if current in seen or current not in tasks:
            continue
        seen.add(current)
        text = json.dumps(tasks[current])
        texts.append(text)
        pending.extend(other for other in tasks if f'"{other}"' in text)
    assert tool in "\n".join(texts)


def test_format_check_fails_on_an_unformatted_file(workspace: Path) -> None:
    """The format check exits non-zero when a Python file is not formatted."""
    package = _package_dir(_sandbox(workspace))
    source = _module(PROBE_DOCSTRING, "VALUE=1")
    with _probes({package / "at_probe_format.py": source}):
        result = _poe(workspace, "format-check")
    assert result.returncode != 0, _tail(result)


def test_lint_fails_on_a_ruff_violation(workspace: Path) -> None:
    """The lint exits non-zero when a file violates a ruff rule."""
    package = _package_dir(_sandbox(workspace))
    source = _module(PROBE_DOCSTRING, "", "import os")
    with _probes({package / "at_probe_lint.py": source}):
        result = _poe(workspace, "lint")
    assert result.returncode != 0, _tail(result)


@pytest.mark.parametrize(
    "line",
    REASONED_SUPPRESSIONS.values(),
    ids=list(REASONED_SUPPRESSIONS),
)
def test_lint_accepts_a_suppression_comment_with_a_reason(
    workspace: Path,
    line: str,
) -> None:
    """A suppression comment followed by `# <reason>` does not fail the lint."""
    package = _package_dir(_sandbox(workspace))
    source = _module(PROBE_DOCSTRING, "", line)
    with _probes({package / "at_probe_suppression.py": source}):
        result = _poe(workspace, "lint")
    assert result.returncode == 0, _tail(result)


@pytest.mark.parametrize(
    "line",
    UNREASONED_SUPPRESSIONS.values(),
    ids=list(UNREASONED_SUPPRESSIONS),
)
def test_lint_fails_on_a_suppression_comment_without_a_reason(
    workspace: Path,
    line: str,
) -> None:
    """A suppression comment without `# <reason>` after it fails the lint."""
    package = _package_dir(_sandbox(workspace))
    source = _module(PROBE_DOCSTRING, "", line)
    with _probes({package / "at_probe_suppression.py": source}):
        result = _poe(workspace, "lint")
    assert result.returncode != 0, _tail(result)


def test_typecheck_fails_on_a_type_error(workspace: Path) -> None:
    """The type check exits non-zero when a file has a type error."""
    package = _package_dir(_sandbox(workspace))
    source = _module(PROBE_DOCSTRING, "", 'VALUE: int = "text"')
    with _probes({package / "at_probe_types.py": source}):
        result = _poe(workspace, "typecheck")
    assert result.returncode != 0, _tail(result)


def test_typecheck_is_strict(workspace: Path) -> None:
    """The type check rejects a missing parameter type, as only strict mode does."""
    package = _package_dir(_sandbox(workspace))
    source = _module(
        PROBE_DOCSTRING,
        "",
        "",
        "def identity(value):",
        '    """Return the value unchanged."""',
        "    return value",
    )
    with _probes({package / "at_probe_strict.py": source}):
        result = _poe(workspace, "typecheck")
    assert result.returncode != 0, _tail(result)


def _selection_probe(selected: str, other: str, sentinel: Path) -> str:
    """Return tests where only the `selected` size writes the sentinel."""
    sentinel_literal = repr(str(sentinel))
    return _module(
        '"""Probe tests written by the acceptance test."""',
        "",
        "from pathlib import Path",
        "",
        "import pytest",
        "",
        "",
        f"@pytest.mark.{selected}",
        "def test_probe_selected() -> None:",
        '    """Record that the selected size ran."""',
        f'    Path({sentinel_literal}).write_text("ran", encoding="utf-8")',
        "",
        "",
        f"@pytest.mark.{other}",
        "def test_probe_not_selected() -> None:",
        '    """Fail if a test of another size runs."""',
        f'    pytest.fail("a {other} test must not run")',
    )


def _excluded_acceptance_probe() -> str:
    """Return an acceptance-marked test that fails whenever it runs."""
    return _module(
        '"""Probe acceptance test written by the acceptance test."""',
        "",
        "import pytest",
        "",
        "pytestmark = pytest.mark.acceptance",
        "",
        "",
        "def test_probe_acceptance_not_selected() -> None:",
        '    """Fail if an acceptance test runs with the size-selected tests."""',
        '    pytest.fail("acceptance tests must not run here")',
    )


@pytest.mark.parametrize(
    ("task", "selected", "other"),
    [
        ("test-small", "small", "medium"),
        ("test-medium", "medium", "small"),
    ],
)
def test_size_command_runs_only_tests_of_its_size(
    workspace: Path,
    task: str,
    selected: str,
    other: str,
) -> None:
    """The size commands run the tests of their own size and nothing else."""
    project = _sandbox(workspace)
    _package_dir(project)
    sentinel = workspace / f"{selected}-ran"
    sentinel.unlink(missing_ok=True)
    selection = _tests_dir(project) / "test_at_probe_selection.py"
    excluded = project / "acceptance" / "test_at_probe_excluded.py"
    probes = {
        selection: _selection_probe(selected, other, sentinel),
        excluded: _excluded_acceptance_probe(),
    }
    with _probes(probes):
        result = _poe(workspace, task)
    assert result.returncode == 0, _tail(result)
    assert sentinel.is_file(), f"no {selected} test ran\n{_tail(result)}"


@pytest.mark.parametrize(
    ("task", "size"),
    [
        ("test-small", "small"),
        ("test-medium", "medium"),
    ],
)
def test_size_command_fails_when_a_test_of_its_size_fails(
    workspace: Path,
    task: str,
    size: str,
) -> None:
    """A single failing test of the selected size makes the command fail."""
    project = _sandbox(workspace)
    _package_dir(project)
    source = _module(
        '"""Probe tests written by the acceptance test."""',
        "",
        "import pytest",
        "",
        "",
        f"@pytest.mark.{size}",
        "def test_probe_passes() -> None:",
        '    """Pass."""',
        "",
        "",
        f"@pytest.mark.{size}",
        "def test_probe_fails() -> None:",
        '    """Fail on purpose."""',
        '    pytest.fail("the probe fails on purpose")',
    )
    with _probes({_tests_dir(project) / "test_at_probe_failure.py": source}):
        result = _poe(workspace, task)
    assert result.returncode != 0, _tail(result)


def _selected_acceptance_probe(sentinel: Path) -> str:
    """Return an acceptance-marked test that writes the sentinel when it runs."""
    sentinel_literal = repr(str(sentinel))
    return _module(
        '"""Probe acceptance test written by the acceptance test."""',
        "",
        "from pathlib import Path",
        "",
        "import pytest",
        "",
        "pytestmark = pytest.mark.acceptance",
        "",
        "",
        "def test_probe_acceptance_selected() -> None:",
        '    """Record that the acceptance test ran."""',
        f'    Path({sentinel_literal}).write_text("ran", encoding="utf-8")',
    )


def _failing_sized_probe() -> str:
    """Return a failing small test and a failing medium test."""
    return _module(
        '"""Probe tests written by the acceptance test."""',
        "",
        "import pytest",
        "",
        "",
        "@pytest.mark.small",
        "def test_probe_small_not_selected() -> None:",
        '    """Fail if a small test runs with the acceptance tests."""',
        '    pytest.fail("a small test must not run")',
        "",
        "",
        "@pytest.mark.medium",
        "def test_probe_medium_not_selected() -> None:",
        '    """Fail if a medium test runs with the acceptance tests."""',
        '    pytest.fail("a medium test must not run")',
    )


def test_acceptance_command_runs_only_acceptance_tests(workspace: Path) -> None:
    """The test-acceptance command runs acceptance tests and no sized tests."""
    project = _sandbox(workspace)
    _package_dir(project)
    sentinel = workspace / "acceptance-ran"
    sentinel.unlink(missing_ok=True)
    selected = project / "acceptance" / "test_at_probe_selected.py"
    sized = _tests_dir(project) / "test_at_probe_sized.py"
    probes = {
        selected: _selected_acceptance_probe(sentinel),
        sized: _failing_sized_probe(),
    }
    with _probes(probes):
        result = _poe(workspace, "test-acceptance")
    assert result.returncode == 0, _tail(result)
    assert sentinel.is_file(), f"no acceptance test ran\n{_tail(result)}"


# --- coverage ------------------------------------------------------------------


def _branchy_probe(blocks: int, body_lines: int, dead_lines: int = 0) -> str:
    """Return a module whose line and branch coverage the caller controls."""
    # `probe` holds `blocks` if-statements of `body_lines` lines each. `dead`
    # holds `dead_lines` statements and is never called.
    lines = [
        PROBE_DOCSTRING,
        "",
        "",
        "def probe(*, flag: bool) -> int:",
        '    """Count the blocks that ran."""',
        "    total = 0",
    ]
    for _ in range(blocks):
        lines.append("    if flag:")
        lines.extend(["        total += 1"] * body_lines)
    lines.append("    return total")
    if dead_lines:
        lines.extend(
            [
                "",
                "",
                "def dead() -> int:",
                '    """Never run."""',
                "    value = 0",
                *(["    value += 1"] * dead_lines),
                "    return value",
            ],
        )
    return _module(*lines)


def _coverage_probe_test(package: str, marker: str, flags: tuple[str, ...]) -> str:
    """Return a test of the given size that calls `probe` with each flag."""
    return _module(
        '"""Probe tests written by the acceptance test."""',
        "",
        "import pytest",
        "",
        f"from {package}.at_probe_coverage import probe",
        "",
        "",
        f"@pytest.mark.{marker}",
        "def test_probe_coverage() -> None:",
        '    """Exercise the probe module."""',
        *[f"    probe(flag={flag})" for flag in flags],
    )


def _run_coverage(
    workspace: Path,
    module: str,
    marker: str,
    flags: tuple[str, ...],
) -> subprocess.CompletedProcess[str]:
    """Run the coverage command with a probe module and its probe tests."""
    # The failing acceptance probe makes the command fail if coverage runs
    # acceptance tests, which the passing scenarios would then reveal.
    project = _sandbox(workspace)
    package = _package_dir(project)
    module_path = package / "at_probe_coverage.py"
    test_path = _tests_dir(project) / "test_at_probe_coverage.py"
    excluded = project / "acceptance" / "test_at_probe_excluded.py"
    probes = {
        module_path: module,
        test_path: _coverage_probe_test(package.name, marker, flags),
        excluded: _excluded_acceptance_probe(),
    }
    with _probes(probes):
        return _poe(workspace, "coverage")


@pytest.mark.parametrize("marker", ["small", "medium"])
def test_coverage_counts_small_and_medium_tests(workspace: Path, marker: str) -> None:
    """A module covered only by a small or only by a medium test is covered."""
    module = _branchy_probe(blocks=3000, body_lines=1)
    result = _run_coverage(workspace, module, marker, ("True", "False"))
    assert result.returncode == 0, _tail(result)


def test_coverage_fails_when_branch_coverage_is_below_80_percent(
    workspace: Path,
) -> None:
    """Branch coverage near 50% fails even with line coverage near 100%."""
    # Each block has 5 lines and 2 branches of which 1 runs, so the combined
    # figure that coverage.py reports stays near 86% and only the branch
    # figure is below the threshold.
    module = _branchy_probe(blocks=3000, body_lines=4)
    result = _run_coverage(workspace, module, "small", ("True",))
    assert result.returncode != 0, _tail(result)


def test_coverage_fails_when_line_coverage_is_below_80_percent(
    workspace: Path,
) -> None:
    """Line coverage near 71% fails even with branch coverage at 100%."""
    # The never-called function adds uncovered lines but no branches, so the
    # combined figure stays near 83% and only the line figure is below 80%.
    module = _branchy_probe(blocks=3000, body_lines=1, dead_lines=2400)
    result = _run_coverage(workspace, module, "small", ("True", "False"))
    assert result.returncode != 0, _tail(result)


# --- README --------------------------------------------------------------------


def _readme_section(title: str) -> str:
    """Return the README section whose heading contains `title`."""
    readme = ROOT / "README.md"
    assert readme.is_file(), "README.md is missing"
    heading = re.compile(r"^(#{1,6})\s+(.*)$")
    collected: list[str] = []
    level = 0
    in_fence = False
    for line in readme.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        match = None if in_fence else heading.match(line)
        if match is not None and level and len(match.group(1)) <= level:
            break
        if match is not None and not level and title in match.group(2):
            level = len(match.group(1))
            continue
        if level:
            collected.append(line)
    assert level, f"README.md has no {title} section"
    return "\n".join(collected)


@pytest.mark.parametrize("task", [*CHECK_TASKS, "test-acceptance", "acceptance-lock"])
def test_readme_lists_the_check_command(task: str) -> None:
    """The Available Commands section of README lists every check command."""
    section = _readme_section("Available Commands")
    command = re.compile(r"uv run poe " + re.escape(task) + r"(?![\w-])")
    assert command.search(section), f"`uv run poe {task}` is not listed"


# --- static check rules --------------------------------------------------------


def _ruff_tables() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the [tool.ruff] and [tool.ruff.lint] tables of pyproject.toml."""
    tool: dict[str, Any] = _pyproject(ROOT).get("tool", {})
    ruff: dict[str, Any] = tool.get("ruff", {})
    lint: dict[str, Any] = ruff.get("lint", {})
    return ruff, lint


def test_ruff_selects_all_rules_in_pyproject() -> None:
    """Ruff lint is configured in pyproject.toml with select = ["ALL"]."""
    ruff, lint = _ruff_tables()
    assert lint.get("select", ruff.get("select")) == ["ALL"]
    names = ("ruff.toml", ".ruff.toml")
    overriding = [name for name in names if (ROOT / name).exists()]
    assert overriding == [], "a ruff.toml would override pyproject.toml"


def test_ruff_ignores_only_the_rules_the_design_allows() -> None:
    """Only formatter conflicts and one rule of each exclusive pair are ignored."""
    ruff, lint = _ruff_tables()
    ignored = {
        str(code)
        for table in (ruff, lint)
        for key in ("ignore", "extend-ignore")
        for code in table.get(key, [])
    }
    assert sorted(ignored - ALLOWED_IGNORES) == []
    for pair in EXCLUSIVE_PAIRS:
        assert not set(pair) <= ignored, f"both {pair} are ignored"


def test_ruff_per_file_ignores_only_drop_s101_for_tests() -> None:
    """Per-file ignores may only drop S101, and only for test files."""
    ruff, lint = _ruff_tables()
    entries = [
        (str(pattern), {str(code) for code in codes})
        for table in (ruff, lint)
        for key in ("per-file-ignores", "extend-per-file-ignores")
        for pattern, codes in table.get(key, {}).items()
    ]
    for pattern, codes in entries:
        assert sorted(codes - ALLOWED_IGNORES - {"S101"}) == [], pattern
        if "S101" in codes:
            normalized = pattern.lower().lstrip("./")
            is_test = "test" in normalized or normalized.startswith("acceptance")
            assert is_test, f"S101 is ignored for non-test files: {pattern}"


# --- CI workflow ---------------------------------------------------------------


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


def _ci_workflow() -> dict[str, object]:
    """Load the pull_request CI workflow."""
    assert CI_WORKFLOW.is_file(), ".github/workflows/ci-pull-request.yml is missing"
    return _load_yaml(CI_WORKFLOW)


def _ci_jobs() -> list[dict[str, object]]:
    """Return the jobs of the pull_request CI workflow."""
    jobs = _mapping(_ci_workflow().get("jobs"))
    return [_mapping(job) for job in jobs.values()]


def _steps(job: dict[str, object]) -> list[dict[str, object]]:
    """Return the steps of a job."""
    return [_mapping(step) for step in _sequence(job.get("steps"))]


def _expanded_runs(job: dict[str, object], step: dict[str, object]) -> list[str]:
    """Return the step's run script for every value of the job's matrix."""
    run = step.get("run")
    if not isinstance(run, str):
        return []
    runs = [run]
    matrix = _mapping(_mapping(job.get("strategy")).get("matrix"))
    for key, values in matrix.items():
        placeholder = re.compile(r"\$\{\{\s*matrix\." + re.escape(key) + r"\s*\}\}")
        options = [str(value) for value in _sequence(values)]
        if options:
            runs = [
                placeholder.sub(option.replace("\\", "\\\\"), script)
                for script in runs
                for option in options
            ]
    return runs


def _job_runs(job: dict[str, object]) -> list[str]:
    """Return every run script of a job, expanded over its matrix."""
    return [run for step in _steps(job) for run in _expanded_runs(job, step)]


def test_ci_workflow_runs_on_pull_request() -> None:
    """The CI workflow is triggered by pull_request."""
    workflow = _ci_workflow()
    # PyYAML reads the bare key `on` as the boolean true.
    triggers = workflow.get("on", workflow.get("True"))
    names = {str(item) for item in _sequence(triggers)} | set(_mapping(triggers))
    if isinstance(triggers, str):
        names.add(triggers)
    assert "pull_request" in names


@pytest.mark.parametrize("task", [*CHECK_TASKS, "test-acceptance"])
def test_ci_runs_the_command_and_fails_the_job_when_it_fails(task: str) -> None:
    """The workflow runs each command in a step whose failure fails the job."""
    command = re.compile(r"\buv run poe " + re.escape(task) + r"(?![\w-])")
    found = [
        (job, step, run)
        for job in _ci_jobs()
        for step in _steps(job)
        for run in _expanded_runs(job, step)
        if command.search(run)
    ]
    assert found, f"no step runs `uv run poe {task}`"
    for job, step, run in found:
        assert job.get("continue-on-error") in {None, False}
        assert step.get("continue-on-error") in {None, False}
        assert MASKED_FAILURE.search(run) is None, run


def test_ci_has_an_acceptance_lock_job_driven_by_the_unlock_label() -> None:
    """A job runs the lock check against the PR base with the label as input."""
    lock_jobs = [
        job
        for job in _ci_jobs()
        if any("uv run poe acceptance-lock" in run for run in _job_runs(job))
    ]
    assert lock_jobs, "no job runs `uv run poe acceptance-lock`"
    for job in lock_jobs:
        envs = [_mapping(job.get("env"))]
        envs.extend(_mapping(step.get("env")) for step in _steps(job))
        key = "ATDD_UNLOCK_APPROVED"
        approvals = [str(env[key]) for env in envs if key in env]
        assert any("atdd-unlock-approved" in value for value in approvals)
        assert "github.event.pull_request.base" in json.dumps(job)


def _uses(node: object) -> list[str]:
    """Collect every `uses:` value in a YAML tree."""
    found: list[str] = []
    for key, value in _mapping(node).items():
        if key == "uses" and isinstance(value, str):
            found.append(value)
        found.extend(_uses(value))
    for item in _sequence(node):
        found.extend(_uses(item))
    return found


def test_no_workflow_uses_artifact_upload_or_cache() -> None:
    """No workflow hands files to actions/upload-artifact or actions/cache."""
    assert CI_WORKFLOW.is_file(), ".github/workflows/ci-pull-request.yml is missing"
    workflows = sorted([*WORKFLOWS_DIR.glob("*.yml"), *WORKFLOWS_DIR.glob("*.yaml")])
    offenders = [
        f"{path.name}: {uses}"
        for path in workflows
        for uses in _uses(_load_yaml(path))
        if FORBIDDEN_USES.match(uses)
    ]
    assert offenders == []


# --- acceptance lock -----------------------------------------------------------


def _git(project: Path, env: dict[str, str], *args: str) -> str:
    """Run git in the sandbox and return its standard output."""
    result = _run(["git", *args], project, env)
    assert result.returncode == 0, _tail(result)
    return result.stdout.strip()


def _lock_root(workspace: Path) -> str:
    """Turn the sandbox into a git repository once and return its root commit."""
    marker = workspace / "lock-root"
    if marker.exists():
        return marker.read_text(encoding="utf-8").strip()
    project = _sandbox(workspace)
    env = _env(workspace)
    _git(project, env, "init", "-q", "-b", "base")
    exclude = project / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    ignored = [".venv/", "__pycache__/", ".*_cache/", ".coverage*", "htmlcov/"]
    exclude.write_text("\n".join(ignored) + "\n", encoding="utf-8")
    (project / LOCK_TARGET).write_text("existing\n", encoding="utf-8")
    (project / LOCK_KEPT).write_text("existing\n", encoding="utf-8")
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-q", "--no-verify", "-m", "root")
    root = _git(project, env, "rev-parse", "HEAD")
    marker.write_text(root, encoding="utf-8")
    return root


@contextlib.contextmanager
def _pr_branch(workspace: Path, name: str) -> Iterator[tuple[Path, dict[str, str]]]:
    """Check out a new branch from the base branch, then restore the root."""
    root = _lock_root(workspace)
    project = _sandbox(workspace)
    env = _env(workspace)
    _git(project, env, "checkout", "-q", "-f", "-B", "base", root)
    _git(project, env, "checkout", "-q", "-B", name)
    try:
        yield project, env
    finally:
        _git(project, env, "checkout", "-q", "-f", "--detach", root)


def _commit(project: Path, env: dict[str, str], message: str) -> None:
    """Commit every change under acceptance/."""
    _git(project, env, "add", "-A", "--", "acceptance")
    _git(project, env, "commit", "-q", "--no-verify", "-m", message)


def _lock_check(
    workspace: Path,
    *,
    approved: bool,
) -> subprocess.CompletedProcess[str]:
    """Run the lock check against the base branch with the label state."""
    label = "true" if approved else "false"
    return _poe(
        workspace,
        "acceptance-lock",
        "base",
        extra_env={"ATDD_UNLOCK_APPROVED": label},
    )


def test_lock_allows_a_new_acceptance_file(workspace: Path) -> None:
    """A new file under acceptance/ passes without the label."""
    with _pr_branch(workspace, "adds-file") as (project, env):
        (project / LOCK_ADDED).write_text("new\n", encoding="utf-8")
        _commit(project, env, "add")
        result = _lock_check(workspace, approved=False)
    assert result.returncode == 0, _tail(result)


def test_lock_rejects_a_modified_acceptance_file(workspace: Path) -> None:
    """A modified file under acceptance/ fails without the label."""
    with _pr_branch(workspace, "modifies-file") as (project, env):
        (project / LOCK_TARGET).write_text("weakened\n", encoding="utf-8")
        _commit(project, env, "modify")
        result = _lock_check(workspace, approved=False)
    assert result.returncode != 0, _tail(result)


def test_lock_allows_a_modified_file_with_the_label_and_lists_it(
    workspace: Path,
) -> None:
    """With atdd-unlock-approved, a modification passes and is listed."""
    with _pr_branch(workspace, "modifies-approved") as (project, env):
        (project / LOCK_TARGET).write_text("approved change\n", encoding="utf-8")
        _commit(project, env, "modify")
        result = _lock_check(workspace, approved=True)
    assert result.returncode == 0, _tail(result)
    assert LOCK_TARGET in result.stdout + result.stderr, _tail(result)


@pytest.mark.parametrize("approved", [False, True], ids=["unlabeled", "labeled"])
def test_lock_rejects_a_deleted_acceptance_file(
    workspace: Path,
    *,
    approved: bool,
) -> None:
    """A deleted file under acceptance/ fails even with the label."""
    with _pr_branch(workspace, f"deletes-{approved}") as (project, env):
        (project / LOCK_TARGET).unlink()
        _commit(project, env, "delete")
        result = _lock_check(workspace, approved=approved)
    assert result.returncode != 0, _tail(result)


@pytest.mark.parametrize("approved", [False, True], ids=["unlabeled", "labeled"])
def test_lock_rejects_a_renamed_acceptance_file(
    workspace: Path,
    *,
    approved: bool,
) -> None:
    """A renamed file under acceptance/ fails even with the label."""
    with _pr_branch(workspace, f"renames-{approved}") as (project, env):
        _git(project, env, "mv", LOCK_TARGET, "acceptance/at_lock_renamed.txt")
        _commit(project, env, "rename")
        result = _lock_check(workspace, approved=approved)
    assert result.returncode != 0, _tail(result)


def test_lock_compares_from_the_merge_base(workspace: Path) -> None:
    """A base branch that moved on after the branch point is not counted."""
    with _pr_branch(workspace, "after-merge-base") as (project, env):
        (project / LOCK_ADDED).write_text("new\n", encoding="utf-8")
        _commit(project, env, "add")
        _git(project, env, "checkout", "-q", "base")
        (project / LOCK_TARGET).write_text("changed on base\n", encoding="utf-8")
        _commit(project, env, "base moves on")
        _git(project, env, "checkout", "-q", "after-merge-base")
        result = _lock_check(workspace, approved=False)
    assert result.returncode == 0, _tail(result)


# --- where lyrics may live -----------------------------------------------------


@pytest.mark.parametrize("path", [".cache/lyrics/sample.txt", "out/sample.json"])
def test_lyrics_cache_and_output_are_git_ignored(tmp_path: Path, path: str) -> None:
    """The lyrics cache and the analysis output are ignored by git."""
    result = _run(
        ["git", "check-ignore", "-q", "--no-index", path],
        ROOT,
        _env(tmp_path),
    )
    assert result.returncode == 0, f"{path} is not ignored by .gitignore"
