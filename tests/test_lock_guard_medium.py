"""Medium tests of the lock check against real git repositories."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lock_guard import main

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium

LOCKED = "acceptance"
EXISTING = f"{LOCKED}/existing.txt"
KEPT = f"{LOCKED}/kept.txt"
ADDED_FILE = f"{LOCKED}/added.txt"
UNLOCKED: dict[str, str] = {}
APPROVED = {"ATDD_UNLOCK_APPROVED": "true"}
GIT_FAILURE = 2


def _git(repo: Path, *args: str) -> None:
    """Run git in the repository and fail the test if git fails."""
    git = shutil.which("git")
    assert git is not None, "git is not available on PATH"
    subprocess.run(  # noqa: S603  # the arguments are fixed by this test
        [git, *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _write(repo: Path, name: str, text: str) -> None:
    """Write a file of the repository."""
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commit(repo: Path, message: str) -> None:
    """Commit every change of the working tree."""
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--no-verify", "-m", message)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide a repository whose branch `base` holds two locked files."""
    empty_config = tmp_path / "gitconfig"
    empty_config.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Lock Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "lock-test@example.invalid")
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "base")
    _write(root, EXISTING, "existing\n")
    _write(root, KEPT, "kept\n")
    _write(root, "notes.txt", "outside the lock\n")
    _commit(root, "root")
    _git(root, "checkout", "-q", "-b", "feature")
    return root


def test_a_new_locked_file_passes(repo: Path) -> None:
    """Adding a file under the locked directory is allowed without approval."""
    _write(repo, ADDED_FILE, "new\n")
    _commit(repo, "add")
    assert main(["base"], UNLOCKED, repo) == 0


def test_a_modified_locked_file_fails_and_is_named(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Modifying a locked file without approval fails and names the file."""
    _write(repo, EXISTING, "weakened\n")
    _commit(repo, "modify")
    assert main(["base"], UNLOCKED, repo) != 0
    assert EXISTING in capsys.readouterr().err


@pytest.mark.parametrize("value", ["false", "TRUE", "1", "yes", ""])
def test_only_the_value_true_approves_a_modification(repo: Path, value: str) -> None:
    """Any other value of the approval variable counts as no approval."""
    _write(repo, EXISTING, "weakened\n")
    _commit(repo, "modify")
    assert main(["base"], {"ATDD_UNLOCK_APPROVED": value}, repo) != 0


def test_an_approved_modification_passes_and_is_listed(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With approval a modification passes and the file is printed."""
    _write(repo, EXISTING, "approved change\n")
    _commit(repo, "modify")
    assert main(["base"], APPROVED, repo) == 0
    assert EXISTING in capsys.readouterr().out


@pytest.mark.parametrize("environ", [UNLOCKED, APPROVED], ids=["unlabeled", "labeled"])
def test_a_deleted_locked_file_fails(repo: Path, environ: dict[str, str]) -> None:
    """Deleting a locked file fails even with approval."""
    _git(repo, "rm", "-q", EXISTING)
    _commit(repo, "delete")
    assert main(["base"], environ, repo) != 0


@pytest.mark.parametrize("environ", [UNLOCKED, APPROVED], ids=["unlabeled", "labeled"])
def test_a_renamed_locked_file_fails(repo: Path, environ: dict[str, str]) -> None:
    """Renaming a locked file fails even with approval."""
    _git(repo, "mv", EXISTING, f"{LOCKED}/renamed.txt")
    _commit(repo, "rename")
    assert main(["base"], environ, repo) != 0


def test_changes_that_base_made_after_the_branch_point_are_not_counted(
    repo: Path,
) -> None:
    """The comparison starts at the merge base, not at the tip of the base."""
    _write(repo, ADDED_FILE, "new\n")
    _commit(repo, "add")
    _git(repo, "checkout", "-q", "base")
    _write(repo, EXISTING, "changed on base\n")
    _commit(repo, "base moves on")
    _git(repo, "checkout", "-q", "feature")
    assert main(["base"], UNLOCKED, repo) == 0


def test_files_outside_the_locked_directory_are_not_examined(repo: Path) -> None:
    """Modifying a file outside the locked directory is not a violation."""
    _write(repo, "notes.txt", "edited\n")
    _commit(repo, "edit notes")
    assert main(["base"], UNLOCKED, repo) == 0


def test_an_unknown_base_fails_with_a_message(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A base that git cannot resolve is an error that names the git command."""
    assert main(["no-such-base"], UNLOCKED, repo) == GIT_FAILURE
    error = capsys.readouterr().err
    assert "git merge-base no-such-base HEAD failed" in error
