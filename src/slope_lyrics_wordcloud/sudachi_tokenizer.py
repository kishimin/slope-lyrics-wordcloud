"""Adapt SudachiPy to the analysis: split mode C and the core dictionary.

docs/design.md, "品詞とストップワードの扱い", takes both from the porting source.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Protocol, cast

from slope_lyrics_wordcloud.frequency import Morpheme

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable


class _SudachiMorpheme(Protocol):
    """The part of a SudachiPy morpheme that is used."""

    def part_of_speech(self) -> tuple[str, ...]:
        """Return the part of speech, from the top-level class downwards."""
        ...

    def dictionary_form(self) -> str:
        """Return the dictionary form of the morpheme."""
        ...


class _SudachiTokenizer(Protocol):
    """The part of a SudachiPy tokenizer that is used."""

    def tokenize(self, text: str) -> Iterable[_SudachiMorpheme]:
        """Split the text into morphemes."""
        ...


def build_tokenizer() -> Callable[[str], list[Morpheme]]:
    """Load the dictionary and return a function that splits a text into morphemes."""
    # SudachiPy ships no py.typed marker, so pyright cannot check an import of it;
    # looking it up at run time and describing the used part by the protocols above
    # keeps the rest of the code checked. Loading it and its large dictionary also
    # takes a moment, so it is imported only when a run analyzes lyrics.
    sudachipy = importlib.import_module("sudachipy")
    sudachi = cast(
        "_SudachiTokenizer",
        sudachipy.Dictionary(dict="core").tokenizer(mode=sudachipy.SplitMode.C),
    )

    def tokenize(text: str) -> list[Morpheme]:
        return [
            Morpheme(
                part_of_speech=morpheme.part_of_speech()[0],
                dictionary_form=morpheme.dictionary_form(),
            )
            for morpheme in sudachi.tokenize(text)
        ]

    return tokenize
