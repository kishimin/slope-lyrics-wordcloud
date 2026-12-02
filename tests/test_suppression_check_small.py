"""Small tests of the suppression comment check."""

import pytest

from slope_lyrics_wordcloud.suppression_check import find_unreasoned_suppressions

pytestmark = pytest.mark.small

SUPPRESSIONS = (
    "# noqa",
    "# noqa: E501",
    "# type: ignore",
    "# type: ignore[assignment]",
    "# pyright: ignore",
    "# pyright: ignore[reportAssignmentType]",
)

# Directives that switch a check off for a whole file.
FILE_LEVEL_SUPPRESSIONS = (
    "# ruff: noqa",
    "# ruff: noqa: E501",
    "# flake8: noqa",
    "# pyright: basic",
    "# pyright: standard",
    "# pyright: off",
    "# pyright: reportMissingImports=false",
    "# pyright: reportMissingImports=none",
    "# pyright: strict, reportUnusedImport=false",
)


@pytest.mark.parametrize("suppression", SUPPRESSIONS)
def test_suppression_followed_by_a_reason_has_no_finding(suppression: str) -> None:
    """A suppression comment followed by `# <reason>` is accepted."""
    source = f"VALUE = 1  {suppression}  # the reason is stated here\n"
    assert find_unreasoned_suppressions(source) == []


@pytest.mark.parametrize("suppression", SUPPRESSIONS)
def test_suppression_without_a_reason_is_reported(suppression: str) -> None:
    """A suppression comment that ends the line is reported with its line."""
    source = f"VALUE = 1  {suppression}\n"
    assert find_unreasoned_suppressions(source) == [1]


@pytest.mark.parametrize("tail", ["  #", "  #   ", "  # "])
def test_suppression_with_an_empty_reason_is_reported(tail: str) -> None:
    """A `#` that is followed by nothing is not a reason."""
    source = f"VALUE = 1  # noqa: E501{tail}\n"
    assert find_unreasoned_suppressions(source) == [1]


@pytest.mark.parametrize(
    "tail",
    [
        "  #reason",
        "  ##",
        "  ## reason",
        "  # noqa",
        "  # type: ignore",
        "  # pyright: ignore[reportAssignmentType]",
    ],
)
def test_text_that_is_not_a_reason_after_the_suppression_is_reported(
    tail: str,
) -> None:
    """A reason is `# ` and text; `#text`, `##` and another suppression are not."""
    source = f"VALUE = 1  # noqa: E501{tail}\n"
    assert find_unreasoned_suppressions(source) == [1]


@pytest.mark.parametrize(
    "tail",
    [
        "  # long URL",
        "  # the line holds a URL, which cannot be wrapped",
        "  # explain why noqa is needed here",
    ],
)
def test_a_hash_space_and_text_after_the_suppression_is_a_reason(tail: str) -> None:
    """Any text after `# ` is a reason unless it is itself a suppression."""
    source = f"VALUE = 1  # noqa: E501{tail}\n"
    assert find_unreasoned_suppressions(source) == []


def test_several_codes_before_the_reason_are_accepted() -> None:
    """The codes of a noqa comment do not get in the way of its reason."""
    source = "VALUE = 1  # noqa: E501, F401  # long URL\n"
    assert find_unreasoned_suppressions(source) == []


@pytest.mark.parametrize("directive", FILE_LEVEL_SUPPRESSIONS)
def test_file_level_suppression_without_a_reason_is_reported(directive: str) -> None:
    """A directive that weakens the checks of a whole file needs a reason too."""
    source = f"{directive}\nVALUE = 1\n"
    assert find_unreasoned_suppressions(source) == [1]


@pytest.mark.parametrize("directive", FILE_LEVEL_SUPPRESSIONS)
def test_file_level_suppression_with_a_reason_has_no_finding(directive: str) -> None:
    """A file-level directive followed by `# <reason>` is accepted."""
    source = f"{directive}  # the reason is stated here\nVALUE = 1\n"
    assert find_unreasoned_suppressions(source) == []


@pytest.mark.parametrize(
    "directive",
    ["# pyright: strict", "# pyright: reportUnusedImport=true"],
)
def test_pyright_directive_that_does_not_weaken_the_checks_is_ignored(
    directive: str,
) -> None:
    """A directive that keeps or raises the strictness needs no reason."""
    source = f"{directive}\nVALUE = 1\n"
    assert find_unreasoned_suppressions(source) == []


def test_every_unreasoned_suppression_is_reported_with_its_line() -> None:
    """The result lists the line of each unreasoned suppression in order."""
    source = (
        "FIRST = 1\n"
        "SECOND = 2  # noqa: E501\n"
        "THIRD = 3  # noqa: E501  # reason\n"
        "FOURTH = 4  # type: ignore\n"
    )
    assert find_unreasoned_suppressions(source) == [2, 4]


def test_suppression_text_inside_a_string_is_ignored() -> None:
    """Only real comments count, not string literals that look like them."""
    source = 'TEXT = "# noqa: E501"\n'
    assert find_unreasoned_suppressions(source) == []


def test_comment_that_only_mentions_a_suppression_word_is_ignored() -> None:
    """A comment is a suppression only when it starts with the directive."""
    source = "VALUE = 1  # explain why noqa is not needed\n"
    assert find_unreasoned_suppressions(source) == []
