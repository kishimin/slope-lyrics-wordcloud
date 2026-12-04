"""Medium tests of finding and reading the stop words file."""

from __future__ import annotations

from pathlib import Path

import pytest

from slope_lyrics_wordcloud.lyrics import UsageError
from slope_lyrics_wordcloud.stopwords import load_stop_words, parse_stop_words

pytestmark = pytest.mark.medium

ROOT = Path(__file__).resolve().parents[1]
# The STOP_WORDS of the porting source, which the design takes as the initial value.
SOURCE_STOP_WORDS = {
    "する",
    "なる",
    "こと",
    "ﾟ",
    "いる",
    "ござい",
    "よう",
    "なっ",
    "おり",
    "方",
    "事",
}


def write_default(cwd: Path, text: str) -> None:
    """Put the stop words where the command looks without a setting."""
    (cwd / "data").mkdir()
    (cwd / "data" / "stopwords.txt").write_text(text, encoding="utf-8")


def test_the_file_named_by_the_setting_is_read(tmp_path: Path) -> None:
    """`SLW_STOPWORDS_FILE` names the file of stop words."""
    file = tmp_path / "words.txt"
    file.write_text("机\n", encoding="utf-8")

    assert load_stop_words({"SLW_STOPWORDS_FILE": str(file)}, tmp_path) == {"机"}


def test_a_relative_setting_is_resolved_from_the_working_directory(
    tmp_path: Path,
) -> None:
    """The path of the setting is read from the directory the command runs in."""
    (tmp_path / "words.txt").write_text("机\n", encoding="utf-8")

    assert load_stop_words({"SLW_STOPWORDS_FILE": "words.txt"}, tmp_path) == {"机"}


@pytest.mark.parametrize("env", [{}, {"SLW_STOPWORDS_FILE": ""}])
def test_without_a_setting_the_data_file_of_the_working_directory_is_read(
    tmp_path: Path,
    env: dict[str, str],
) -> None:
    """Unset and empty both mean `data/stopwords.txt`."""
    write_default(tmp_path, "空\n")

    assert load_stop_words(env, tmp_path) == {"空"}


def test_the_setting_wins_over_the_data_file(tmp_path: Path) -> None:
    """The data file is not read when the setting names another."""
    write_default(tmp_path, "空\n")
    file = tmp_path / "words.txt"
    file.write_text("机\n", encoding="utf-8")

    assert load_stop_words({"SLW_STOPWORDS_FILE": str(file)}, tmp_path) == {"机"}


def test_a_missing_file_is_a_usage_error_that_names_no_content(
    tmp_path: Path,
) -> None:
    """A file that does not exist is a mistake of the settings."""
    with pytest.raises(UsageError):
        load_stop_words({"SLW_STOPWORDS_FILE": str(tmp_path / "none.txt")}, tmp_path)


def test_a_missing_default_file_is_a_usage_error(tmp_path: Path) -> None:
    """No setting and no `data/stopwords.txt` is also a mistake of the settings."""
    with pytest.raises(UsageError):
        load_stop_words({}, tmp_path)


def test_a_directory_is_a_usage_error(tmp_path: Path) -> None:
    """A path that is not a file cannot be read."""
    with pytest.raises(UsageError):
        load_stop_words({"SLW_STOPWORDS_FILE": str(tmp_path)}, tmp_path)


def test_a_file_that_is_not_utf8_is_a_usage_error(tmp_path: Path) -> None:
    """Bytes that are no UTF-8 are refused, without quoting them."""
    file = tmp_path / "words.txt"
    file.write_bytes(b"\xff\xfe")

    with pytest.raises(UsageError) as raised:
        load_stop_words({"SLW_STOPWORDS_FILE": str(file)}, tmp_path)

    assert "\xff" not in str(raised.value)


def test_the_committed_stop_words_are_those_of_the_porting_source() -> None:
    """`data/stopwords.txt` starts with the STOP_WORDS of blog-wordcloud."""
    text = (ROOT / "data" / "stopwords.txt").read_text(encoding="utf-8")

    assert parse_stop_words(text) == SOURCE_STOP_WORDS
