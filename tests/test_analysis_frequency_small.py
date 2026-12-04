"""Small tests of counting words and of the frequency record of a unit."""

from __future__ import annotations

from collections import Counter

import pytest

from slope_lyrics_wordcloud.frequency import (
    Morpheme,
    build_frequency,
    count_words,
)
from slope_lyrics_wordcloud.songlist import Song
from slope_lyrics_wordcloud.units import Unit

pytestmark = pytest.mark.small

NOUN = "名詞"
COUNTED_PARTS_OF_SPEECH = ("名詞", "動詞", "形容詞", "形状詞", "副詞", "感動詞")
DROPPED_PARTS_OF_SPEECH = ("助詞", "助動詞", "補助記号", "接続詞", "代名詞", "連体詞")
TOP_WORDS = 100
HINATA = "日向坂46"
SONG_1 = Song("ダミー曲一", HINATA, "ダミー作品一", 2019, None)
SONG_2 = Song("ダミー曲二", HINATA, "ダミー作品一", 2019, 2)
SONG_3 = Song("ダミー曲三", HINATA, "ダミー作品二", 2020, None)


def nouns(*words: str) -> list[Morpheme]:
    """Make nouns whose dictionary forms are the words."""
    return [Morpheme(NOUN, word) for word in words]


def unit_of(*songs: Song) -> Unit:
    """Make a unit that holds the songs."""
    return Unit(kind="group", id="dummy", name="ダミー", songs=songs)


# Counting the words of one song.


@pytest.mark.parametrize("part_of_speech", COUNTED_PARTS_OF_SPEECH)
def test_the_parts_of_speech_of_the_design_are_counted(part_of_speech: str) -> None:
    """Nouns, verbs, adjectives, na-adjectives, adverbs and interjections count."""
    counts = count_words([Morpheme(part_of_speech, "ダミー")], set())

    assert counts == Counter({"ダミー": 1})


@pytest.mark.parametrize("part_of_speech", DROPPED_PARTS_OF_SPEECH)
def test_other_parts_of_speech_are_not_counted(part_of_speech: str) -> None:
    """Particles, auxiliary verbs, symbols and the rest are dropped."""
    counts = count_words([Morpheme(part_of_speech, "ダミー")], set())

    assert counts == Counter()


def test_a_word_is_counted_once_per_occurrence() -> None:
    """The same dictionary form seen twice counts twice."""
    counts = count_words(nouns("走る", "歩く", "走る"), set())

    assert counts == Counter({"走る": 2, "歩く": 1})


@pytest.mark.parametrize("word", ["あ", "ん", "ぁ", "ゟ"])
def test_a_single_hiragana_word_is_not_counted(word: str) -> None:
    """Dictionary forms of one hiragana character are dropped."""
    assert count_words(nouns(word), set()) == Counter()


@pytest.mark.parametrize("word", ["ア", "空", "ab", "とじる", "ゆっくり", "ー"])
def test_other_short_words_are_counted(word: str) -> None:
    """One katakana or kanji, and hiragana runs longer than one, still count."""
    assert count_words(nouns(word), set()) == Counter({word: 1})


def test_a_stop_word_is_not_counted() -> None:
    """A dictionary form that is a stop word is dropped."""
    counts = count_words(nouns("する", "空"), {"する"})

    assert counts == Counter({"空": 1})


def test_a_stop_word_matches_the_whole_dictionary_form_only() -> None:
    """`すること` and `ある` stay when only `する` is a stop word."""
    counts = count_words(nouns("すること", "する"), {"する"})

    assert counts == Counter({"すること": 1})


# The frequency record of one unit.


def test_words_come_by_count_descending_then_by_code_point() -> None:
    """The words are ordered by count, and equal counts by code point."""
    counts = Counter({"b": 1, "a": 1, "c": 3, "空": 2})

    frequency = build_frequency(unit_of(SONG_1), {SONG_1: counts})

    assert [(word.word, word.count) for word in frequency.words] == [
        ("c", 3),
        ("空", 2),
        ("a", 1),
        ("b", 1),
    ]


def test_equal_counts_are_ordered_by_code_point_not_by_utf16_unit() -> None:
    """A character beyond the BMP follows a high BMP one: its code point is larger."""
    high_bmp = chr(0xFF9F)
    beyond_bmp = chr(0x20BB7)
    counts = Counter({beyond_bmp: 1, high_bmp: 1})

    frequency = build_frequency(unit_of(SONG_1), {SONG_1: counts})

    assert [word.word for word in frequency.words] == [high_bmp, beyond_bmp]


def test_the_counts_of_the_songs_of_a_unit_are_added() -> None:
    """A word in two songs has the sum of their counts."""
    counts = {
        SONG_1: Counter({"走る": 1, "空": 1}),
        SONG_2: Counter({"走る": 1}),
    }

    frequency = build_frequency(unit_of(SONG_1, SONG_2), counts)

    assert [(word.word, word.count) for word in frequency.words] == [
        ("走る", 2),
        ("空", 1),
    ]


def test_only_the_top_100_words_are_kept_but_every_type_is_counted() -> None:
    """With 101 distinct words the last one is cut, yet `types` stays 101."""
    words = [f"{number:03d}" for number in range(TOP_WORDS + 1)]
    counts = Counter(dict.fromkeys(words, 1))

    frequency = build_frequency(unit_of(SONG_1), {SONG_1: counts})

    assert [word.word for word in frequency.words] == words[:TOP_WORDS]
    assert (frequency.tokens, frequency.types) == (TOP_WORDS + 1, TOP_WORDS + 1)


def test_a_unit_of_exactly_100_words_keeps_them_all() -> None:
    """The boundary: 100 distinct words are all kept."""
    words = [f"{number:03d}" for number in range(TOP_WORDS)]

    frequency = build_frequency(
        unit_of(SONG_1),
        {SONG_1: Counter(dict.fromkeys(words, 1))},
    )

    assert [word.word for word in frequency.words] == words


def test_the_cut_is_made_after_ranking_not_by_insertion_order() -> None:
    """Words inserted from the largest code point down, the last with a high count."""
    words = [f"{number:03d}" for number in range(TOP_WORDS, -1, -1)]
    counts = Counter({word: 2 if word == "000" else 1 for word in words})

    frequency = build_frequency(unit_of(SONG_1), {SONG_1: counts})

    kept = [word.word for word in frequency.words]
    # The dropped word is the largest code point of those that occur once.
    assert kept == ["000", *(f"{number:03d}" for number in range(1, TOP_WORDS))]
    assert f"{TOP_WORDS:03d}" not in kept


def test_stats_count_the_songs_with_lyrics_the_tokens_the_types_and_the_missing() -> (
    None
):
    """`songs` and `missing` split the unit's songs by whether they have lyrics."""
    counts = {
        SONG_1: Counter({"走る": 2, "空": 1}),
        SONG_2: Counter({"走る": 1}),
    }

    frequency = build_frequency(unit_of(SONG_1, SONG_2, SONG_3), counts)

    assert (
        frequency.songs,
        frequency.tokens,
        frequency.types,
        frequency.missing,
    ) == (2, 4, 2, 1)


def test_a_song_with_lyrics_but_no_counted_word_is_still_a_song() -> None:
    """Its lyrics were found, so it is not missing, though it adds no token."""
    frequency = build_frequency(unit_of(SONG_1), {SONG_1: Counter()})

    assert (frequency.songs, frequency.tokens, frequency.types, frequency.missing) == (
        1,
        0,
        0,
        0,
    )
    assert frequency.words == ()


def test_a_unit_without_any_lyrics_has_no_words_and_only_missing_songs() -> None:
    """All of its songs are missing."""
    frequency = build_frequency(unit_of(SONG_1, SONG_3), {})

    assert (frequency.songs, frequency.tokens, frequency.types, frequency.missing) == (
        0,
        0,
        0,
        2,
    )
    assert frequency.words == ()


def test_the_json_has_the_unit_the_words_and_the_stats_of_the_design() -> None:
    """The JSON object has exactly `unit`, `words` and `stats`, with their keys."""
    unit = Unit(
        kind="release", id="release-x", name="ダミー作品一", songs=(SONG_1, SONG_3)
    )
    counts = {SONG_1: Counter({"走る": 2, "空": 1})}

    document = build_frequency(unit, counts).as_json()

    assert document == {
        "unit": {
            "kind": "release",
            "id": "release-x",
            "name": "ダミー作品一",
            "songs": [
                {"title": "ダミー曲一", "credit": HINATA, "release": "ダミー作品一"},
                {"title": "ダミー曲三", "credit": HINATA, "release": "ダミー作品二"},
            ],
        },
        "words": [{"word": "走る", "count": 2}, {"word": "空", "count": 1}],
        "stats": {"songs": 1, "tokens": 3, "types": 2, "missing": 1},
    }
