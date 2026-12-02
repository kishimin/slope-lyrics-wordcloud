"""Judge line and branch coverage of a coverage.py JSON report separately.

coverage.py's own `fail_under` compares one combined figure, which lets a high
line figure hide a low branch figure and the other way around.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

THRESHOLD_PERCENT = 80
TOTALS = "totals"
USAGE = "usage: python -m slope_lyrics_wordcloud.coverage_gate <coverage.json>\n"


class ReportFormatError(Exception):
    """Raised when the report lacks a figure the gate needs."""

    def __init__(self, field: str) -> None:
        """Name the missing or malformed field of the report."""
        super().__init__(f"the coverage report has no integer `{field}`")


@dataclass(frozen=True)
class Metric:
    """One coverage metric: how many of its units a test run covered."""

    name: str
    covered: int
    total: int

    @property
    def percent(self) -> float:
        """The covered share in percent; a metric with nothing to cover is 100."""
        if self.total == 0:
            return 100.0
        return self.covered * 100 / self.total

    @property
    def passes(self) -> bool:
        """Whether the metric reaches the threshold, without rounding."""
        return self.covered * 100 >= THRESHOLD_PERCENT * self.total


def _totals(report: object) -> dict[str, object]:
    """Return the `totals` table of the report."""
    if isinstance(report, dict):
        totals = cast("dict[str, object]", report).get(TOTALS)
        if isinstance(totals, dict):
            return cast("dict[str, object]", totals)
    raise ReportFormatError(TOTALS)


def _count(totals: dict[str, object], field: str) -> int:
    """Return an integer figure of the totals."""
    value = totals.get(field)
    if isinstance(value, int):
        return value
    raise ReportFormatError(field)


def metrics_from_report(report: object) -> list[Metric]:
    """Read the line and the branch metric from a coverage.py JSON report."""
    totals = _totals(report)
    return [
        Metric(
            "line",
            _count(totals, "covered_lines"),
            _count(totals, "num_statements"),
        ),
        Metric(
            "branch",
            _count(totals, "covered_branches"),
            _count(totals, "num_branches"),
        ),
    ]


def main(arguments: Sequence[str]) -> int:
    """Judge the report named by the argument and return the exit code."""
    if len(arguments) != 1:
        sys.stderr.write(USAGE)
        return 2
    try:
        report: object = json.loads(Path(arguments[0]).read_text(encoding="utf-8"))
        metrics = metrics_from_report(report)
    except (OSError, ValueError, ReportFormatError) as error:
        sys.stderr.write(f"{error}\n")
        return 2
    for metric in metrics:
        sys.stdout.write(
            f"{metric.name:<8}{metric.covered:>8}/{metric.total:<8}"
            f"{metric.percent:>8.2f}%\n",
        )
    failing = [metric for metric in metrics if not metric.passes]
    for metric in failing:
        sys.stderr.write(
            f"{metric.name} coverage {metric.percent:.2f}% "
            f"is below {THRESHOLD_PERCENT}%\n",
        )
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
