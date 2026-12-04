"""Medium tests of the Sudachi adapter, which loads the real dictionary."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.frequency import Morpheme
from slope_lyrics_wordcloud.sudachi_tokenizer import build_tokenizer

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

pytestmark = pytest.mark.medium

type Tokenize = Callable[[str], Iterable[Morpheme]]


@pytest.fixture(scope="module")
def tokenize() -> Tokenize:
    """Load the dictionary once for the module: it takes a moment."""
    return build_tokenizer()


def test_a_conjugated_verb_gives_its_dictionary_form(tokenize: Tokenize) -> None:
    """`走った` is the verb `走る` followed by an auxiliary verb."""
    morphemes = list(tokenize("走った"))

    assert Morpheme("動詞", "走る") in morphemes
    assert Morpheme("助動詞", "た") in morphemes


def test_the_part_of_speech_is_the_top_level_class(tokenize: Tokenize) -> None:
    """A noun, a particle and a na-adjective stem carry their top-level class."""
    morphemes = list(tokenize("机の静か"))

    assert Morpheme("名詞", "机") in morphemes
    assert Morpheme("助詞", "の") in morphemes
    assert Morpheme("形状詞", "静か") in morphemes


def test_the_longest_unit_is_kept_in_split_mode_c(tokenize: Tokenize) -> None:
    """A compound noun stays one morpheme, which only mode C does."""
    assert list(tokenize("国家公務員")) == [Morpheme("名詞", "国家公務員")]


def test_the_dictionary_form_is_used_not_the_normalized_form(
    tokenize: Tokenize,
) -> None:
    """Sudachi normalizes `ありがとう` to `有り難う`, but the word keeps its form."""
    assert list(tokenize("ありがとう")) == [Morpheme("感動詞", "ありがとう")]


def test_an_empty_text_has_no_morpheme(tokenize: Tokenize) -> None:
    """Nothing to analyze, nothing returned."""
    assert list(tokenize("")) == []
