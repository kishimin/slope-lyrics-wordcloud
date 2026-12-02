"""Medium tests of the coverage gate over report files on disk."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.coverage_gate import main

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium


def _write_report(
    directory: Path,
    lines: tuple[int, int],
    branches: tuple[int, int],
) -> Path:
    """Write a coverage.py JSON report from (covered, total) pairs."""
    report = {
        "totals": {
            "covered_lines": lines[0],
            "num_statements": lines[1],
            "covered_branches": branches[0],
            "num_branches": branches[1],
        },
    }
    path = directory / "coverage.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def test_succeeds_and_prints_both_metrics_when_both_reach_80_percent(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The exit code is zero and each metric is shown with its percentage."""
    report = _write_report(tmp_path, lines=(90, 100), branches=(17, 20))
    assert main([str(report)]) == 0
    output = capsys.readouterr().out
    assert "line" in output
    assert "90.00" in output
    assert "branch" in output
    assert "85.00" in output


def test_fails_and_names_the_branch_metric_when_only_branches_are_low(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A low branch figure fails the gate and is the only metric blamed."""
    report = _write_report(tmp_path, lines=(99, 100), branches=(50, 100))
    assert main([str(report)]) != 0
    error = capsys.readouterr().err
    assert "branch" in error
    assert "line" not in error


def test_fails_and_names_the_line_metric_when_only_lines_are_low(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A low line figure fails the gate and is the only metric blamed."""
    report = _write_report(tmp_path, lines=(71, 100), branches=(100, 100))
    assert main([str(report)]) != 0
    error = capsys.readouterr().err
    assert "line" in error
    assert "branch" not in error


def test_fails_and_names_the_file_when_the_report_does_not_exist(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A missing report is an error that says which file is missing."""
    assert main([str(tmp_path / "missing.json")]) != 0
    assert "missing.json" in capsys.readouterr().err


def test_fails_and_explains_when_the_report_is_not_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A report that cannot be parsed is an error that says why."""
    report = tmp_path / "coverage.json"
    report.write_text("not json", encoding="utf-8")
    assert main([str(report)]) != 0
    assert "Expecting value" in capsys.readouterr().err


def test_fails_and_explains_when_the_report_lacks_totals(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A JSON document that is not a coverage report names what is missing."""
    report = tmp_path / "coverage.json"
    report.write_text("{}", encoding="utf-8")
    assert main([str(report)]) != 0
    assert "totals" in capsys.readouterr().err
