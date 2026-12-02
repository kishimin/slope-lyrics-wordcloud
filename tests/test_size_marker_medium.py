"""Medium tests of the root conftest that demands a size marker on every test.

The real `conftest.py` is copied into a throwaway project and pytest runs there
in a subprocess, so that a collection error does not abort this very run.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"
PYTEST_INI = (
    "[pytest]\n"
    "addopts = --strict-markers\n"
    "markers =\n"
    "    small: runs in one process\n"
    "    medium: uses the file system\n"
    "    acceptance: observes the project from the outside\n"
)
UNMARKED_TEST = "def test_unmarked() -> None:\n    assert True\n"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Provide a project that has the real conftest and the marker table."""
    shutil.copy(CONFTEST, tmp_path / "conftest.py")
    (tmp_path / "pytest.ini").write_text(PYTEST_INI, encoding="utf-8")
    return tmp_path


def _write_test(project: Path, source: str) -> None:
    """Write the only test module of the project."""
    (project / "test_sample.py").write_text(source, encoding="utf-8")


def _run_pytest(project: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run pytest in the project and capture what it prints."""
    environment = {
        name: value for name, value in os.environ.items() if name != "PYTEST_ADDOPTS"
    }
    return subprocess.run(  # noqa: S603  # the command is fixed by this test
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *arguments],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_a_test_without_a_size_marker_fails_the_collection(project: Path) -> None:
    """An unmarked test makes pytest fail and the message names the test."""
    _write_test(project, UNMARKED_TEST)
    result = _run_pytest(project)
    assert result.returncode != 0
    assert "test_sample.py::test_unmarked" in result.stderr
    assert "small, medium or acceptance" in result.stderr


@pytest.mark.parametrize("size", ["small", "medium", "acceptance"])
def test_a_test_with_a_size_marker_is_collected_and_run(
    project: Path,
    size: str,
) -> None:
    """Each of the three sizes is accepted."""
    _write_test(project, f"import pytest\n\n@pytest.mark.{size}\n{UNMARKED_TEST}")
    result = _run_pytest(project)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_a_module_level_size_marker_covers_every_test_of_the_module(
    project: Path,
) -> None:
    """A `pytestmark` at the top of the module is as good as a decorator."""
    _write_test(
        project, f"import pytest\n\npytestmark = pytest.mark.small\n{UNMARKED_TEST}"
    )
    assert _run_pytest(project).returncode == 0


def test_a_marker_that_is_not_a_size_does_not_count(project: Path) -> None:
    """Only small, medium and acceptance are sizes."""
    _write_test(project, f"import pytest\n\n@pytest.mark.skip\n{UNMARKED_TEST}")
    result = _run_pytest(project)
    assert result.returncode != 0
    assert "test_sample.py::test_unmarked" in result.stderr


def test_selecting_by_marker_does_not_hide_an_unmarked_test(project: Path) -> None:
    """`-m small` must not deselect the unmarked test before it is noticed."""
    _write_test(
        project,
        "import pytest\n\n"
        "@pytest.mark.small\n"
        "def test_marked() -> None:\n"
        "    assert True\n\n"
        "def test_unmarked() -> None:\n"
        "    assert True\n",
    )
    result = _run_pytest(project, "-m", "small")
    assert result.returncode != 0
    assert "test_sample.py::test_unmarked" in result.stderr
