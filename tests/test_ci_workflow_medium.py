"""Medium tests of the pull request workflow file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.medium

WORKFLOW = (
    Path(__file__).resolve().parents[1]
    / ".github"
    / "workflows"
    / "ci-pull-request.yml"
)


def _concurrency() -> dict[str, Any]:
    """Return the top-level `concurrency` table of the workflow."""
    workflow: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    concurrency: dict[str, Any] = workflow.get("concurrency", {})
    return concurrency


def test_a_newer_run_cancels_the_older_run_of_the_same_pull_request() -> None:
    """Runs for one pull request share a group and the older one is cancelled."""
    assert _concurrency().get("cancel-in-progress") is True


def test_the_concurrency_group_is_per_workflow_and_per_pull_request() -> None:
    """Two pull requests must not cancel each other's runs."""
    group = str(_concurrency().get("group", ""))
    assert "github.workflow" in group
    assert "github.event.pull_request.number" in group
