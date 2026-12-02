"""Medium tests of the environment that the poe tasks give to pytest.

A cached bytecode file records only the mtime and the size of its source. A test
module rewritten within the same second at the same size therefore looks
unchanged, and pytest runs the old module. The poe tasks keep pytest from leaving
bytecode behind, so a rewritten test always runs as written.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
FIXED_MTIME = 1_700_000_000
PASSING = "def test_probe() -> None:\n    assert 1 == 1\n"
FAILING = "def test_probe() -> None:\n    assert 1 == 2\n"


def _poe_environment() -> dict[str, str]:
    """Return the variables that poe sets for every task."""
    pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    environment: dict[str, str] = pyproject["tool"]["poe"].get("env", {})
    return environment


def _rewrite(module: Path, source: str) -> None:
    """Write the module and pin its mtime, as two writes in one second would."""
    module.write_text(source, encoding="utf-8", newline="\n")
    os.utime(module, (FIXED_MTIME, FIXED_MTIME))


def _run_pytest(project: Path) -> subprocess.CompletedProcess[str]:
    """Run pytest in the project with the environment of the poe tasks."""
    inherited = {"PYTEST_ADDOPTS", "PYTHONDONTWRITEBYTECODE"}
    environment = {
        name: value for name, value in os.environ.items() if name not in inherited
    }
    environment.update(_poe_environment())
    return subprocess.run(  # noqa: S603  # the command is fixed by this test
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "test_probe.py"],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_a_module_rewritten_at_the_same_mtime_and_size_runs_as_written(
    tmp_path: Path,
) -> None:
    """The second run sees the failing rewrite, not the cached passing module."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    module = tmp_path / "test_probe.py"
    _rewrite(module, PASSING)
    first = _run_pytest(tmp_path)
    assert first.returncode == 0, first.stdout + first.stderr

    _rewrite(module, FAILING)
    second = _run_pytest(tmp_path)
    assert second.returncode == 1, second.stdout + second.stderr
