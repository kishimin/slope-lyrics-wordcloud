"""Small tests of the rules that protect committed files from changes."""

from pathlib import Path

import pytest

from slope_lyrics_wordcloud.lock_guard import (
    USAGE,
    Change,
    judge,
    main,
    parse_name_status,
)

pytestmark = pytest.mark.small

ADDED = Change("A", ("locked/new.txt",))
MODIFIED = Change("M", ("locked/existing.txt",))
USAGE_ERROR = 2


def test_parse_reads_one_change_per_path() -> None:
    """Added, modified and deleted files each become one change."""
    output = "A\0locked/new.txt\0M\0locked/existing.txt\0D\0locked/gone.txt\0"
    assert parse_name_status(output) == [
        Change("A", ("locked/new.txt",)),
        Change("M", ("locked/existing.txt",)),
        Change("D", ("locked/gone.txt",)),
    ]


def test_parse_keeps_both_paths_of_a_rename() -> None:
    """A rename carries its similarity score, which is dropped, and two paths."""
    output = "R100\0locked/old.txt\0locked/new.txt\0A\0locked/other.txt\0"
    assert parse_name_status(output) == [
        Change("R", ("locked/old.txt", "locked/new.txt")),
        Change("A", ("locked/other.txt",)),
    ]


def test_parse_keeps_both_paths_of_a_copy() -> None:
    """A copy names its source and its copy, like a rename does."""
    output = "C100\0locked/source.txt\0locked/copy.txt\0M\0locked/existing.txt\0"
    assert parse_name_status(output) == [
        Change("C", ("locked/source.txt", "locked/copy.txt")),
        Change("M", ("locked/existing.txt",)),
    ]


def test_parse_of_an_empty_diff_has_no_changes() -> None:
    """An empty diff output means nothing changed."""
    assert parse_name_status("") == []


@pytest.mark.parametrize("approved", [False, True], ids=["unlabeled", "labeled"])
def test_added_files_are_allowed(*, approved: bool) -> None:
    """A new file passes whether or not the change is approved."""
    verdict = judge([ADDED], approved=approved)
    assert verdict.ok
    assert verdict.approved_modifications == ()


@pytest.mark.parametrize("approved", [False, True], ids=["unlabeled", "labeled"])
def test_copied_files_are_allowed(*, approved: bool) -> None:
    """A copy adds a file and leaves its source, so it passes like an addition."""
    copied = Change("C", ("locked/source.txt", "locked/copy.txt"))
    verdict = judge([copied], approved=approved)
    assert verdict.ok
    assert verdict.approved_modifications == ()


def test_modified_file_is_rejected_without_approval() -> None:
    """A modified file is a violation that names the file."""
    verdict = judge([MODIFIED], approved=False)
    assert not verdict.ok
    assert any("locked/existing.txt" in text for text in verdict.violations)


def test_modified_file_is_allowed_and_listed_with_approval() -> None:
    """With approval a modification passes and is listed for the reviewer."""
    verdict = judge([ADDED, MODIFIED], approved=True)
    assert verdict.ok
    assert verdict.approved_modifications == ("locked/existing.txt",)


@pytest.mark.parametrize("approved", [False, True], ids=["unlabeled", "labeled"])
@pytest.mark.parametrize("status", ["D", "R", "T"])
def test_deleted_renamed_or_retyped_files_are_always_rejected(
    status: str,
    *,
    approved: bool,
) -> None:
    """Deletions, renames and type changes fail even with approval."""
    change = Change(status, ("locked/before.txt",))
    verdict = judge([change], approved=approved)
    assert not verdict.ok
    assert any("locked/before.txt" in text for text in verdict.violations)


@pytest.mark.parametrize("approved", [False, True], ids=["unlabeled", "labeled"])
def test_a_status_that_is_not_known_is_rejected_and_shows_its_letter(
    *,
    approved: bool,
) -> None:
    """A status the check does not know fails closed and is named in the report."""
    verdict = judge([Change("X", ("locked/odd.txt",))], approved=approved)
    assert verdict.violations == ("changed (X): locked/odd.txt",)


def test_rename_violation_names_both_paths() -> None:
    """A renamed file is reported with its old and its new path."""
    change = Change("R", ("locked/old.txt", "locked/new.txt"))
    verdict = judge([change], approved=True)
    assert any(
        "locked/old.txt" in text and "locked/new.txt" in text
        for text in verdict.violations
    )


def test_one_violation_fails_a_diff_that_also_has_allowed_changes() -> None:
    """Allowed changes do not hide a violation next to them."""
    deleted = Change("D", ("locked/gone.txt",))
    verdict = judge([ADDED, MODIFIED, deleted], approved=True)
    assert not verdict.ok
    assert verdict.approved_modifications == ("locked/existing.txt",)


def test_the_base_ref_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    """Running without a base ref fails with exit code 2 and the usage line."""
    assert main([], {}, Path.cwd()) == USAGE_ERROR
    assert capsys.readouterr().err == USAGE
