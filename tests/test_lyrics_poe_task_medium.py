"""Medium test that `poe lyrics` starts the same command as `python -m`."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_the_lyrics_task_runs_the_module_with_src_on_the_path() -> None:
    """Arguments given to `poe lyrics` reach the module, which lives under src."""
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))

    task = config["tool"]["poe"]["tasks"]["lyrics"]

    assert task["cmd"] == "python -m slope_lyrics_wordcloud.lyrics"
    assert task["env"] == {"PYTHONPATH": "src"}
