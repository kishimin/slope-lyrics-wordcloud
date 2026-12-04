"""Read the stop words, which are managed in a file (docs/design.md)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from slope_lyrics_wordcloud.lyrics import UsageError

if TYPE_CHECKING:
    from collections.abc import Mapping

# Where the stop words are read from when `SLW_STOPWORDS_FILE` is not set.
DEFAULT_STOP_WORDS_FILE = Path("data") / "stopwords.txt"


def parse_stop_words(text: str) -> frozenset[str]:
    """Take one stop word from each line, trimmed, and skip the blank lines."""
    return frozenset(word for line in text.splitlines() if (word := line.strip()))


def load_stop_words(env: Mapping[str, str], cwd: Path) -> frozenset[str]:
    """Read the file `SLW_STOPWORDS_FILE` names, or `data/stopwords.txt` by default."""
    setting = env.get("SLW_STOPWORDS_FILE")
    path = cwd / (setting or DEFAULT_STOP_WORDS_FILE)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        # Their messages name the path or quote the bytes, so none is chained.
        message = "the stop words file could not be read as a UTF-8 text file"
        raise UsageError(message) from None
    return parse_stop_words(text)
