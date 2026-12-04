"""Split the songs of the song lists into the aggregation units.

docs/design.md, "集計単位" and "解析のコマンド", fix which songs a unit holds and
what its kind, id and name are.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from slope_lyrics_wordcloud.lyrics import CREDITS, cache_key

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from slope_lyrics_wordcloud.songlist import Song

KIND_SONG = "song"
KIND_RELEASE = "release"
KIND_GENERATION = "generation"
KIND_YEAR = "year"
KIND_GROUP = "group"

# How many hex digits of a hash an id keeps.
_ID_HASH_LENGTH = 16

# The lineage group each credit belongs to: its id and its name.
_LINEAGES = {
    "乃木坂46": ("nogizaka46", "乃木坂46"),
    "欅坂46": ("sakurazaka46", "櫻坂46"),
    "櫻坂46": ("sakurazaka46", "櫻坂46"),
    "けやき坂46": ("hinatazaka46", "日向坂46"),
    "日向坂46": ("hinatazaka46", "日向坂46"),
}
_CREDIT_IDS = {
    "乃木坂46": "nogizaka46",
    "欅坂46": "keyakizaka46",
    "櫻坂46": "sakurazaka46",
    "けやき坂46": "hiragana-keyakizaka46",
    "日向坂46": "hinatazaka46",
}


def _including(name: str, included: str) -> str:
    """Name a group that includes another, with full-width parentheses."""
    # The code points keep ruff from flagging the look-alikes of ASCII ones.
    return f"{name}{chr(0xFF08)}{included}を含む{chr(0xFF09)}"


# The groups made of several credits: id, name and the credits they include.
_LINEAGE_GROUPS = (
    (
        "hinatazaka46-lineage",
        _including("日向坂46", "けやき坂46"),
        ("けやき坂46", "日向坂46"),
    ),
    (
        "sakurazaka46-lineage",
        _including("櫻坂46", "欅坂46"),
        ("欅坂46", "櫻坂46"),
    ),
)


@dataclass(frozen=True)
class Unit:
    """An aggregation unit: what it is called and the songs it holds in order."""

    kind: str
    id: str
    name: str
    songs: tuple[Song, ...]


def _grouped[K](songs: Sequence[Song], key: Callable[[Song], K]) -> dict[K, list[Song]]:
    """Group the songs by key, in order of first appearance and of the list."""
    groups: defaultdict[K, list[Song]] = defaultdict(list)
    for song in songs:
        groups[key(song)].append(song)
    return dict(groups)


def _song_units(songs: Sequence[Song]) -> list[Unit]:
    return [
        Unit(
            kind=KIND_SONG,
            id=f"song-{cache_key(song.credit, song.title)[:_ID_HASH_LENGTH]}",
            name=song.title,
            songs=(song,),
        )
        for song in songs
    ]


def _release_units(songs: Sequence[Song]) -> list[Unit]:
    return [
        Unit(
            kind=KIND_RELEASE,
            id=f"release-{cache_key(credit, release)[:_ID_HASH_LENGTH]}",
            name=release,
            songs=tuple(members),
        )
        for (credit, release), members in _grouped(
            songs,
            lambda song: (song.credit, song.release),
        ).items()
    ]


def _generation_units(songs: Sequence[Song]) -> list[Unit]:
    generation_songs = [song for song in songs if song.generation is not None]
    return [
        Unit(
            kind=KIND_GENERATION,
            id=f"{_LINEAGES[members[0].credit][0]}-gen{generation}",
            name=f"{_LINEAGES[members[0].credit][1]} {generation}期生",
            songs=tuple(members),
        )
        for (_, generation), members in _grouped(
            generation_songs,
            lambda song: (_LINEAGES[song.credit][0], song.generation),
        ).items()
    ]


def _year_units(songs: Sequence[Song]) -> list[Unit]:
    return [
        Unit(
            kind=KIND_YEAR,
            id=f"{_LINEAGES[members[0].credit][0]}-{year}",
            name=f"{_LINEAGES[members[0].credit][1]} {year}年",
            songs=tuple(members),
        )
        for (_, year), members in _grouped(
            songs,
            lambda song: (_LINEAGES[song.credit][0], song.year),
        ).items()
    ]


def _group_units(songs: Sequence[Song]) -> list[Unit]:
    credit_groups = [(_CREDIT_IDS[credit], credit, (credit,)) for credit in CREDITS]
    units: list[Unit] = []
    for unit_id, name, included in [*credit_groups, *_LINEAGE_GROUPS]:
        members = tuple(song for song in songs if song.credit in included)
        # A group of credits that have no song yet is not made.
        if members:
            units.append(Unit(kind=KIND_GROUP, id=unit_id, name=name, songs=members))
    return units


def build_units(songs: Sequence[Song]) -> list[Unit]:
    """Make every unit the songs fall into, each holding its songs in list order."""
    return [
        *_song_units(songs),
        *_release_units(songs),
        *_generation_units(songs),
        *_year_units(songs),
        *_group_units(songs),
    ]
