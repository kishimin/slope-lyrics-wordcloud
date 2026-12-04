"""Small tests of the aggregation units a song list is split into."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.songlist import Song
from slope_lyrics_wordcloud.units import build_units

if TYPE_CHECKING:
    from collections.abc import Sequence

    from slope_lyrics_wordcloud.units import Unit

pytestmark = pytest.mark.small

HINATA = "日向坂46"
HIRAGANA = "けやき坂46"
KEYAKI = "欅坂46"
SAKURA = "櫻坂46"
NOGI = "乃木坂46"
# The design writes these names with full-width parentheses, which ruff would
# flag as look-alikes of ASCII ones in a literal; code points keep them exact.
OPEN, CLOSE = chr(0xFF08), chr(0xFF09)


def song(
    title: str,
    credit: str = HINATA,
    release: str = "ダミー作品一",
    year: int = 2019,
    generation: int | None = None,
) -> Song:
    """Build a song of a song list."""
    return Song(
        title=title,
        credit=credit,
        release=release,
        year=year,
        generation=generation,
    )


def sha16(credit: str, name: str) -> str:
    """Return the first 16 hex digits of the SHA-256 of credit, NUL and name."""
    return hashlib.sha256(f"{credit}\0{name}".encode()).hexdigest()[:16]


def of_kind(units: Sequence[Unit], kind: str) -> list[Unit]:
    """Pick the units of one kind, in order."""
    return [unit for unit in units if unit.kind == kind]


def only(units: Sequence[Unit], kind: str, unit_id: str) -> Unit:
    """Find the one unit of the kind and id."""
    [found] = [unit for unit in units if unit.kind == kind and unit.id == unit_id]
    return found


def test_every_song_is_a_song_unit_named_after_its_title() -> None:
    """Each song makes one unit that holds only that song, in list order."""
    first, second = song("ダミー曲一"), song("ダミー曲二")

    units = of_kind(build_units([first, second]), "song")

    assert [(unit.name, unit.songs) for unit in units] == [
        ("ダミー曲一", (first,)),
        ("ダミー曲二", (second,)),
    ]


def test_a_song_id_is_song_and_the_hash_of_its_credit_and_title() -> None:
    """The id is `song-` and 16 hex digits of the SHA-256 of credit, NUL, title."""
    [unit] = of_kind(build_units([song("ダミー曲一")]), "song")

    assert unit.id == f"song-{sha16(HINATA, 'ダミー曲一')}"


def test_songs_of_one_release_share_a_release_unit_in_list_order() -> None:
    """A release unit holds its songs in the order of the list, and is named by it."""
    first = song("ダミー曲一", release="ダミー作品一")
    other = song("ダミー曲二", release="ダミー作品二")
    third = song("ダミー曲三", release="ダミー作品一")

    units = of_kind(build_units([first, other, third]), "release")

    assert [(unit.name, unit.songs) for unit in units] == [
        ("ダミー作品一", (first, third)),
        ("ダミー作品二", (other,)),
    ]


def test_a_release_id_is_release_and_the_hash_of_its_credit_and_name() -> None:
    """The id is `release-` and 16 hex digits of the SHA-256 of credit, NUL, name."""
    [unit] = of_kind(
        build_units([song("ダミー曲一", release="ダミー作品一")]), "release"
    )

    assert unit.id == f"release-{sha16(HINATA, 'ダミー作品一')}"


def test_the_same_release_name_under_two_credits_is_two_releases() -> None:
    """A release is told apart by its credit as well as its name."""
    hinata = song("ダミー曲一", HINATA, release="ダミー作品一")
    hiragana = song("ダミー曲二", HIRAGANA, release="ダミー作品一")

    units = of_kind(build_units([hinata, hiragana]), "release")

    assert [unit.songs for unit in units] == [(hinata,), (hiragana,)]
    assert len({unit.id for unit in units}) == len(units)


def test_a_generation_unit_holds_the_songs_of_that_generation_only() -> None:
    """Songs with no generation make no generation unit."""
    member = song("ダミー曲二", generation=2)
    other = song("ダミー曲一")

    units = of_kind(build_units([other, member]), "generation")

    assert [(unit.id, unit.name, unit.songs) for unit in units] == [
        ("hinatazaka46-gen2", f"{HINATA} 2期生", (member,)),
    ]


def test_a_generation_is_shared_by_the_credits_of_one_lineage() -> None:
    """けやき坂46 and 日向坂46 songs of one generation fall into the same unit."""
    hiragana = song("ダミー曲一", HIRAGANA, generation=2)
    hinata = song("ダミー曲二", HINATA, generation=2)

    [unit] = of_kind(build_units([hiragana, hinata]), "generation")

    assert unit.songs == (hiragana, hinata)


def test_different_generations_are_different_units() -> None:
    """Generation 1 and generation 2 do not mix."""
    ids = [
        unit.id
        for unit in of_kind(
            build_units(
                [song("ダミー曲一", generation=1), song("ダミー曲二", generation=2)]
            ),
            "generation",
        )
    ]

    assert ids == ["hinatazaka46-gen1", "hinatazaka46-gen2"]


def test_a_generation_is_shared_by_keyakizaka46_and_sakurazaka46() -> None:
    """欅坂46 and 櫻坂46 songs of one generation fall into one sakurazaka46 unit."""
    keyaki = song("ダミー曲一", KEYAKI, generation=2)
    sakura = song("ダミー曲二", SAKURA, generation=2)

    [unit] = of_kind(build_units([keyaki, sakura]), "generation")

    assert (unit.id, unit.name, unit.songs) == (
        "sakurazaka46-gen2",
        f"{SAKURA} 2期生",
        (keyaki, sakura),
    )


def test_nogizaka46_generation_and_year_units_are_named_after_it() -> None:
    """The generation and year ids of 乃木坂46 start with nogizaka46."""
    member = song("ダミー曲一", NOGI, year=2020, generation=3)

    units = build_units([member])

    [generation] = of_kind(units, "generation")
    [year] = of_kind(units, "year")
    assert (generation.id, generation.name) == ("nogizaka46-gen3", f"{NOGI} 3期生")
    assert (year.id, year.name) == ("nogizaka46-2020", f"{NOGI} 2020年")


def test_songs_of_one_calendar_year_share_a_year_unit() -> None:
    """A year unit is named after the lineage and the year, and keeps list order."""
    first = song("ダミー曲一", year=2019)
    second = song("ダミー曲二", year=2020)
    third = song("ダミー曲三", year=2019)

    units = of_kind(build_units([first, second, third]), "year")

    assert [(unit.id, unit.name, unit.songs) for unit in units] == [
        ("hinatazaka46-2019", f"{HINATA} 2019年", (first, third)),
        ("hinatazaka46-2020", f"{HINATA} 2020年", (second,)),
    ]


def test_a_year_is_shared_by_the_credits_of_one_lineage_but_not_across() -> None:
    """The lineage separates the years: 櫻坂46 and 日向坂46 of 2020 are two units."""
    keyaki = song("ダミー曲一", KEYAKI, year=2020)
    sakura = song("ダミー曲二", SAKURA, year=2020)
    hinata = song("ダミー曲三", HINATA, year=2020)

    units = of_kind(build_units([keyaki, sakura, hinata]), "year")

    assert [(unit.id, unit.name, unit.songs) for unit in units] == [
        ("sakurazaka46-2020", f"{SAKURA} 2020年", (keyaki, sakura)),
        ("hinatazaka46-2020", f"{HINATA} 2020年", (hinata,)),
    ]


def test_a_credit_with_songs_makes_a_group_unit_named_after_it() -> None:
    """Each credit's group unit has the id and the name of the design's table."""
    songs = [
        song("あ", NOGI),
        song("い", KEYAKI),
        song("う", SAKURA),
        song("え", HIRAGANA),
        song("お", HINATA),
    ]

    units = of_kind(build_units(songs), "group")

    credit_units = [unit for unit in units if len(unit.songs) == 1]
    assert [(unit.id, unit.name) for unit in credit_units] == [
        ("nogizaka46", NOGI),
        ("keyakizaka46", KEYAKI),
        ("sakurazaka46", SAKURA),
        ("hiragana-keyakizaka46", HIRAGANA),
        ("hinatazaka46", HINATA),
    ]


def test_the_lineage_groups_hold_both_credits_in_list_order() -> None:
    """The two lineage units name the credits they include and hold all their songs."""
    hinata = song("あ", HINATA)
    keyaki = song("い", KEYAKI)
    hiragana = song("う", HIRAGANA)
    sakura = song("え", SAKURA)

    units = build_units([hinata, keyaki, hiragana, sakura])

    hinata_lineage = only(units, "group", "hinatazaka46-lineage")
    sakura_lineage = only(units, "group", "sakurazaka46-lineage")
    assert hinata_lineage.name == f"{HINATA}{OPEN}{HIRAGANA}を含む{CLOSE}"
    assert hinata_lineage.songs == (hinata, hiragana)
    assert sakura_lineage.name == f"{SAKURA}{OPEN}{KEYAKI}を含む{CLOSE}"
    assert sakura_lineage.songs == (keyaki, sakura)


def test_a_credit_without_songs_makes_no_group_unit() -> None:
    """A song list of 日向坂46 only makes no unit for the other credits."""
    groups = of_kind(build_units([song("あ", HINATA)]), "group")

    assert sorted(unit.id for unit in groups) == [
        "hinatazaka46",
        "hinatazaka46-lineage",
    ]


def test_nogizaka46_has_no_lineage_group_beyond_its_own() -> None:
    """乃木坂46 is its own lineage, so it makes just one group unit."""
    groups = of_kind(build_units([song("あ", NOGI)]), "group")

    assert [unit.id for unit in groups] == ["nogizaka46"]
