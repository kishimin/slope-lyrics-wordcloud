"""Medium tests of the poe task that runs the analysis command."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_the_analyze_task_runs_the_module_from_src() -> None:
    """`uv run poe analyze` runs `python -m slope_lyrics_wordcloud.analysis`."""
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    task = project["tool"]["poe"]["tasks"]["analyze"]

    assert task["cmd"] == "python -m slope_lyrics_wordcloud.analysis"
    assert task["env"] == {"PYTHONPATH": "src"}
