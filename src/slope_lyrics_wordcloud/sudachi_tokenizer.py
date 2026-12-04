"""Adapt SudachiPy to the analysis: split mode C and the core dictionary.

docs/design.md, "品詞とストップワードの扱い", takes both from the porting source.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from slope_lyrics_wordcloud.frequency import Morpheme

if TYPE_CHECKING:
    from collections.abc import Callable


def build_tokenizer() -> Callable[[str], list[Morpheme]]:
    """Load the dictionary and return a function that splits a text into morphemes."""
    # Imported here, not at the top: loading SudachiPy and its large dictionary
    # takes a moment, and only a run that analyzes lyrics needs them.
    from sudachipy import Dictionary, SplitMode  # noqa: PLC0415  # lazy: see above

    sudachi = Dictionary(dict="core").tokenizer(mode=SplitMode.C)

    def tokenize(text: str) -> list[Morpheme]:
        return [
            Morpheme(
                part_of_speech=morpheme.part_of_speech()[0],
                dictionary_form=morpheme.dictionary_form(),
            )
            for morpheme in sudachi.tokenize(text)
        ]

    return tokenize
