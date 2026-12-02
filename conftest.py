"""Require every test to carry a size marker.

`pytest -m small` and the other size selections silently leave out a test that
has no size, so an unmarked test would never run in CI. Failing the collection
makes the omission visible instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence

SIZES = ("small", "medium", "acceptance")


# `tryfirst` makes this run before pytest deselects tests for `-m` and `-k`,
# which would hide the unmarked tests this check looks for.
@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: Sequence[pytest.Item]) -> None:
    """Fail the collection when a test has none of the size markers."""
    unmarked = [
        item.nodeid
        for item in items
        if not any(item.get_closest_marker(size) for size in SIZES)
    ]
    if unmarked:
        names = "\n  ".join(unmarked)
        message = (
            f"tests without a size marker (small, medium or acceptance):\n  {names}"
        )
        raise pytest.UsageError(message)
