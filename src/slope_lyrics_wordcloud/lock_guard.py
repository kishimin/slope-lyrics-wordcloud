"""Keep committed test files frozen unless a human approved changing them.

Added files are always allowed. A modified file is allowed only with the
approval, and is then listed so that a reviewer sees it. Deleted, renamed and
type-changed files are never allowed, because they remove a committed check.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

LOCKED_DIRECTORY = "acceptance"
APPROVAL_VARIABLE = "ATDD_UNLOCK_APPROVED"
USAGE = "usage: python -m slope_lyrics_wordcloud.lock_guard <base>\n"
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


class GitError(Exception):
    """Raised when a git command the check depends on fails."""

    def __init__(self, arguments: Sequence[str], detail: str) -> None:
        """Describe the failed command and why it failed."""
        super().__init__(f"git {' '.join(arguments)} failed: {detail}")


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


def _git(repo: Path, *arguments: str) -> str:
    """Run git in the repository and return its standard output."""
    git = shutil.which("git")
    if git is None:
        raise GitError(arguments, "git is not available on PATH")
    result = subprocess.run(  # noqa: S603  # git is resolved above and the caller fixes the arguments
        [git, *arguments],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        raise GitError(arguments, result.stderr.strip())
    return result.stdout


def main(arguments: Sequence[str], environ: Mapping[str, str], repo: Path) -> int:
    """Check the locked directory against the base ref and return the exit code."""
    if len(arguments) != 1:
        sys.stderr.write(USAGE)
        return 2
    approved = environ.get(APPROVAL_VARIABLE) == "true"
    try:
        merge_base = _git(repo, "merge-base", arguments[0], "HEAD").strip()
        output = _git(
            repo,
            "diff",
            "-z",
            "--name-status",
            "-M",
            merge_base,
            "HEAD",
            "--",
            LOCKED_DIRECTORY,
        )
    except GitError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    verdict = judge(parse_name_status(output), approved=approved)
    for path in verdict.approved_modifications:
        sys.stdout.write(f"approved modification: {path}\n")
    for violation in verdict.violations:
        sys.stderr.write(f"violation: {violation}\n")
    return 0 if verdict.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, Path.cwd()))
