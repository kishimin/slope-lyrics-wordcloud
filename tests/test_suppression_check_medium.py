"""Medium tests of the suppression comment check over files on disk."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from slope_lyrics_wordcloud.suppression_check import main

pytestmark = pytest.mark.medium

SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src"
REASONED = "VALUE = 1  # noqa: E501  # the reason is stated here\n"
UNREASONED = "FIRST = 1\nSECOND = 2  # noqa: E501\n"


def _run_cli(project: Path) -> subprocess.CompletedProcess[str]:
    """Run the check the way `poe lint` does: no arguments, in the project root."""
    environment = {**os.environ, "PYTHONPATH": str(SOURCE_ROOT)}
    return subprocess.run(  # noqa: S603  # the command is fixed by this test
        [sys.executable, "-m", "slope_lyrics_wordcloud.suppression_check"],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_succeeds_when_every_suppression_has_a_reason(tmp_path: Path) -> None:
    """The exit code is zero when no Python file lacks a reason."""
    (tmp_path / "reasoned.py").write_text(REASONED, encoding="utf-8")
    assert main([str(tmp_path)]) == 0


def test_fails_and_reports_the_file_and_line_of_an_unreasoned_suppression(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The exit code is non-zero and the report names the file and the line."""
    unreasoned = tmp_path / "unreasoned.py"
    unreasoned.write_text(UNREASONED, encoding="utf-8")
    assert main([str(tmp_path)]) != 0
    assert f"{unreasoned}:2" in capsys.readouterr().err


def test_checks_python_files_in_nested_directories(tmp_path: Path) -> None:
    """A directory argument is searched recursively."""
    nested = tmp_path / "pkg" / "inner"
    nested.mkdir(parents=True)
    (nested / "unreasoned.py").write_text(UNREASONED, encoding="utf-8")
    assert main([str(tmp_path)]) != 0


def test_checks_a_file_given_directly(tmp_path: Path) -> None:
    """A file argument is checked as it is."""
    unreasoned = tmp_path / "unreasoned.py"
    unreasoned.write_text(UNREASONED, encoding="utf-8")
    assert main([str(unreasoned)]) != 0


def test_ignores_files_that_are_not_python(tmp_path: Path) -> None:
    """Only `.py` files are searched inside a directory."""
    (tmp_path / "notes.txt").write_text(UNREASONED, encoding="utf-8")
    assert main([str(tmp_path)]) == 0


def test_reports_every_directory_that_is_given(tmp_path: Path) -> None:
    """Each argument is checked, so a later directory can still fail."""
    clean = tmp_path / "clean"
    dirty = tmp_path / "dirty"
    clean.mkdir()
    dirty.mkdir()
    (clean / "reasoned.py").write_text(REASONED, encoding="utf-8")
    (dirty / "unreasoned.py").write_text(UNREASONED, encoding="utf-8")
    assert main([str(clean), str(dirty)]) != 0


def test_without_arguments_it_checks_a_python_file_at_the_project_root(
    tmp_path: Path,
) -> None:
    """A root-level file is not hidden from the check by a fixed directory list."""
    (tmp_path / "root_level.py").write_text(UNREASONED, encoding="utf-8")
    result = _run_cli(tmp_path)
    assert result.returncode != 0
    assert "root_level.py:2" in result.stderr


def test_without_arguments_it_checks_python_files_in_any_directory(
    tmp_path: Path,
) -> None:
    """A directory that is not one of src, tests or acceptance is checked too."""
    scripts = tmp_path / "scripts" / "tools"
    scripts.mkdir(parents=True)
    (scripts / "unreasoned.py").write_text(UNREASONED, encoding="utf-8")
    result = _run_cli(tmp_path)
    assert result.returncode != 0
    assert "unreasoned.py:2" in result.stderr


def test_without_arguments_it_succeeds_when_every_file_is_reasoned(
    tmp_path: Path,
) -> None:
    """The exit code is zero when no file in the project lacks a reason."""
    (tmp_path / "reasoned.py").write_text(REASONED, encoding="utf-8")
    assert _run_cli(tmp_path).returncode == 0


@pytest.mark.parametrize(
    "directory",
    [".venv/lib", ".git/hooks", ".hidden", "__pycache__", "node_modules/pkg"],
)
def test_without_arguments_it_skips_environments_and_tool_directories(
    tmp_path: Path,
    directory: str,
) -> None:
    """Installed packages and tool directories are not the project's code."""
    skipped = tmp_path / directory
    skipped.mkdir(parents=True)
    (skipped / "unreasoned.py").write_text(UNREASONED, encoding="utf-8")
    assert _run_cli(tmp_path).returncode == 0


def test_without_arguments_it_skips_a_virtual_environment_with_any_name(
    tmp_path: Path,
) -> None:
    """A directory that holds `pyvenv.cfg` is a virtual environment."""
    environment = tmp_path / "env" / "lib"
    environment.mkdir(parents=True)
    (tmp_path / "env" / "pyvenv.cfg").write_text("home = /usr\n", encoding="utf-8")
    (environment / "unreasoned.py").write_text(UNREASONED, encoding="utf-8")
    assert _run_cli(tmp_path).returncode == 0


def test_without_arguments_the_working_directory_is_walked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Root-level and nested files are reported; skipped directories are not."""
    nested = tmp_path / "scripts"
    hidden = tmp_path / ".venv"
    nested.mkdir()
    hidden.mkdir()
    (tmp_path / "root_level.py").write_text(UNREASONED, encoding="utf-8")
    (nested / "nested.py").write_text(UNREASONED, encoding="utf-8")
    (nested / "notes.txt").write_text(UNREASONED, encoding="utf-8")
    (hidden / "installed.py").write_text(UNREASONED, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main([]) != 0
    error = capsys.readouterr().err
    assert "root_level.py:2" in error
    assert str(Path("scripts") / "nested.py") + ":2" in error
    assert "installed.py" not in error
    assert "notes.txt" not in error


def test_without_arguments_a_clean_working_directory_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exit code is zero when the walked project has no unreasoned comment."""
    (tmp_path / "reasoned.py").write_text(REASONED, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main([]) == 0
