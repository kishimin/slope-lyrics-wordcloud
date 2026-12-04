"""Small tests of reading the stop words from their text."""

from __future__ import annotations

import pytest

from slope_lyrics_wordcloud.stopwords import parse_stop_words

pytestmark = pytest.mark.small


def test_each_line_is_one_stop_word() -> None:
    """Lines make the words, whatever the line ending."""
    assert parse_stop_words("する\nなる\r\nこと\n") == {"する", "なる", "こと"}


def test_surrounding_whitespace_is_removed() -> None:
    """Spaces, tabs and ideographic spaces around a word are not part of it."""
    assert parse_stop_words("  する\t\n　なる　\n") == {"する", "なる"}


def test_blank_lines_are_ignored() -> None:
    """Empty and whitespace-only lines are not stop words."""
    assert parse_stop_words("\n  \nする\n\t\n") == {"する"}


def test_an_empty_text_has_no_stop_words() -> None:
    """No line, no stop word."""
    assert parse_stop_words("") == frozenset()


def test_a_line_is_taken_literally() -> None:
    """There is no comment syntax: a leading `#` is part of the word."""
    assert parse_stop_words("#する\n") == {"#する"}


def test_a_line_with_inner_spaces_stays_one_word() -> None:
    """Only the ends are trimmed."""
    assert parse_stop_words("a b\n") == {"a b"}
