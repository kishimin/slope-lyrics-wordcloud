"""Small tests of the coverage gate that judges line and branch coverage."""

import pytest

from slope_lyrics_wordcloud.coverage_gate import (
    ReportFormatError,
    main,
    metrics_from_report,
)

pytestmark = pytest.mark.small


def _report(
    lines: tuple[int, int],
    branches: tuple[int, int],
) -> dict[str, object]:
    """Build a coverage.py JSON report from (covered, total) pairs."""
    return {
        "totals": {
            "covered_lines": lines[0],
            "num_statements": lines[1],
            "covered_branches": branches[0],
            "num_branches": branches[1],
        },
    }


def _verdicts(report: dict[str, object]) -> dict[str, bool]:
    """Return whether each metric of the report reaches the threshold."""
    return {metric.name: metric.passes for metric in metrics_from_report(report)}


def test_line_and_branch_coverage_are_judged_separately() -> None:
    """The report yields one metric for lines and one for branches."""
    verdicts = _verdicts(_report(lines=(100, 100), branches=(10, 10)))
    assert verdicts == {"line": True, "branch": True}


def test_low_branch_coverage_fails_even_when_line_coverage_is_high() -> None:
    """A branch figure below the threshold is not hidden by the line figure."""
    verdicts = _verdicts(_report(lines=(99, 100), branches=(50, 100)))
    assert verdicts == {"line": True, "branch": False}


def test_low_line_coverage_fails_even_when_branch_coverage_is_high() -> None:
    """A line figure below the threshold is not hidden by the branch figure."""
    verdicts = _verdicts(_report(lines=(71, 100), branches=(100, 100)))
    assert verdicts == {"line": False, "branch": True}


def test_exactly_80_percent_passes() -> None:
    """The threshold is inclusive."""
    verdicts = _verdicts(_report(lines=(80, 100), branches=(8, 10)))
    assert verdicts == {"line": True, "branch": True}


def test_a_figure_that_only_rounds_up_to_80_percent_fails() -> None:
    """79.6% is below the threshold even though it displays as 80%."""
    verdicts = _verdicts(_report(lines=(796, 1000), branches=(796, 1000)))
    assert verdicts == {"line": False, "branch": False}


def test_a_report_without_branches_passes_the_branch_metric() -> None:
    """With nothing to measure there is nothing below the threshold."""
    verdicts = _verdicts(_report(lines=(10, 10), branches=(0, 0)))
    assert verdicts == {"line": True, "branch": True}


def test_percent_is_the_covered_share() -> None:
    """The percentage is covered divided by total."""
    metrics = metrics_from_report(_report(lines=(1, 4), branches=(3, 4)))
    assert [metric.percent for metric in metrics] == [25.0, 75.0]


def test_a_report_without_totals_is_rejected() -> None:
    """A report that is not coverage.py JSON raises a clear error."""
    with pytest.raises(ReportFormatError):
        metrics_from_report({})


def test_a_report_with_a_non_integer_figure_is_rejected() -> None:
    """A figure that is not an integer raises a clear error."""
    report = _report(lines=(1, 1), branches=(1, 1))
    report["totals"] = {"covered_lines": "many"}
    with pytest.raises(ReportFormatError):
        metrics_from_report(report)


def test_the_report_path_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    """Running without a report path fails and explains the usage."""
    assert main([]) != 0
    assert "usage" in capsys.readouterr().err.lower()
