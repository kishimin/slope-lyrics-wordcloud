"""Count the words of lyrics and make the frequency record of a unit.

Only counts leave this module: the lyrics themselves are never kept, so nothing
built here can carry them into a published file.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from collections.abc import Set as AbstractSet

    from slope_lyrics_wordcloud.songlist import Song
    from slope_lyrics_wordcloud.units import Unit

# docs/design.md, "品詞とストップワードの扱い": only these parts of speech count.
COUNTED_PARTS_OF_SPEECH = frozenset(
    ("名詞", "動詞", "形容詞", "形状詞", "副詞", "感動詞"),
)
# The most frequent words a frequency record keeps.
TOP_WORDS = 100
# A word of one hiragana character adds little meaning, so it is not counted.
_SINGLE_HIRAGANA = re.compile("[぀-ゟ]")


@dataclass(frozen=True)
class Morpheme:
    """What the analysis needs of a morpheme: its part of speech and dictionary form."""

    part_of_speech: str
    dictionary_form: str


@dataclass(frozen=True)
class WordCount:
    """A word and how often it occurs."""

    word: str
    count: int


@dataclass(frozen=True)
class Frequency:
    """The words and statistics of one unit."""

    unit: Unit
    words: tuple[WordCount, ...]
    songs: int
    tokens: int
    types: int
    missing: int

    def as_json(self) -> dict[str, object]:
        """Return the document of docs/design.md, "解析のコマンド"."""
        return {
            "unit": {
                "kind": self.unit.kind,
                "id": self.unit.id,
                "name": self.unit.name,
                "songs": [
                    {
                        "title": song.title,
                        "credit": song.credit,
                        "release": song.release,
                    }
                    for song in self.unit.songs
                ],
            },
            "words": [
                {"word": entry.word, "count": entry.count} for entry in self.words
            ],
            "stats": {
                "songs": self.songs,
                "tokens": self.tokens,
                "types": self.types,
                "missing": self.missing,
            },
        }


def count_words(
    morphemes: Iterable[Morpheme],
    stop_words: AbstractSet[str],
) -> Counter[str]:
    """Count the dictionary forms of the morphemes that pass the rules of the design."""
    return Counter(
        morpheme.dictionary_form
        for morpheme in morphemes
        if morpheme.part_of_speech in COUNTED_PARTS_OF_SPEECH
        and not _SINGLE_HIRAGANA.fullmatch(morpheme.dictionary_form)
        and morpheme.dictionary_form not in stop_words
    )


def build_frequency(unit: Unit, counts: Mapping[Song, Counter[str]]) -> Frequency:
    """Add up the counts of the unit's songs that have lyrics, and rank the words."""
    total = Counter[str]()
    songs = 0
    for song in unit.songs:
        if song in counts:
            total.update(counts[song])
            songs += 1
    # The most frequent first; the code point order of Python's str breaks ties.
    ranked = sorted(total.items(), key=lambda item: (-item[1], item[0]))
    return Frequency(
        unit=unit,
        words=tuple(WordCount(word, count) for word, count in ranked[:TOP_WORDS]),
        songs=songs,
        tokens=total.total(),
        types=len(total),
        missing=len(unit.songs) - songs,
    )
