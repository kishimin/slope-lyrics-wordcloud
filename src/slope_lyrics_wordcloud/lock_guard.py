"""Keep committed test files frozen unless a human approved changing them.

Added files are always allowed. A modified file is allowed only with the
approval, and is then listed so that a reviewer sees it. Deleted, renamed and
type-changed files are never allowed, because they remove a committed check.
"""

from __future__ import annotations

from dataclasses import dataclass

ADDED = frozenset({"A", "C"})
MODIFIED = "M"
LABELS = {
    MODIFIED: "modified",
    "D": "deleted",
    "R": "renamed",
    "T": "type-changed",
}


@dataclass(frozen=True)
class Change:
    """One changed entry of a diff: a one-letter status and its path or paths."""

    status: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    """The outcome of judging a diff against the lock rules."""

    violations: tuple[str, ...]
    approved_modifications: tuple[str, ...]

    @property
    def ok(self) -> bool:
        """Whether the diff respects the lock."""
        return not self.violations


def parse_name_status(output: str) -> list[Change]:
    """Parse `git diff -z --name-status` output into changes."""
    tokens = output.split("\0")
    changes: list[Change] = []
    index = 0
    while index < len(tokens) and tokens[index]:
        status = tokens[index][0]
        path_count = 2 if status in {"R", "C"} else 1
        paths = tuple(tokens[index + 1 : index + 1 + path_count])
        changes.append(Change(status, paths))
        index += 1 + path_count
    return changes


def judge(changes: list[Change], *, approved: bool) -> Verdict:
    """Judge the changes; `approved` says a human allowed modifications."""
    violations: list[str] = []
    approved_modifications: list[str] = []
    for change in changes:
        if change.status in ADDED:
            continue
        if change.status == MODIFIED and approved:
            approved_modifications.extend(change.paths)
            continue
        label = LABELS.get(change.status, f"changed ({change.status})")
        violations.append(f"{label}: {' -> '.join(change.paths)}")
    return Verdict(tuple(violations), tuple(approved_modifications))
