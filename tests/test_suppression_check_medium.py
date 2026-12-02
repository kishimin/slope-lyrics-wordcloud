"""Medium tests of the suppression comment check over files on disk."""

from pathlib import Path

import pytest

from slope_lyrics_wordcloud.suppression_check import main

pytestmark = pytest.mark.medium

REASONED = "VALUE = 1  # noqa: E501  # the reason is stated here\n"
UNREASONED = "FIRST = 1\nSECOND = 2  # noqa: E501\n"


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
