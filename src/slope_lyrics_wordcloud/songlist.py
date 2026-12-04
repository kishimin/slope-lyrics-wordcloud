"""Read the song lists that every command takes (docs/design.md, "楽曲一覧")."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from slope_lyrics_wordcloud.lyrics import CREDITS, UsageError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

# The columns of a song list, in order (docs/design.md, "楽曲一覧").
HEADER = (
    "title",
    "credit",
    "release",
    "release_type",
    "track_type",
    "release_date",
    "generation",
)
RELEASE_TYPES = ("single", "album", "digital")
TRACK_TYPES = ("title", "coupling", "album")
_DATE_FORM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_GENERATION_FORM = re.compile(r"[1-9][0-9]*")


@dataclass(frozen=True)
class Song:
    """A song of a song list, with what the aggregation units are made from."""

    title: str
    credit: str
    release: str
    year: int
    generation: int | None


def _is_not_empty(value: str) -> bool:
    return value != ""


def _is_credit(value: str) -> bool:
    return value in CREDITS


def _is_release_type(value: str) -> bool:
    return value in RELEASE_TYPES


def _is_track_type(value: str) -> bool:
    return value in TRACK_TYPES


def _is_calendar_date(value: str) -> bool:
    """Tell whether the value is a real date written as `YYYY-MM-DD`."""
    if not _DATE_FORM.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_blank_or_generation(value: str) -> bool:
    return value == "" or _GENERATION_FORM.fullmatch(value) is not None


# The form each column's value must have (docs/design.md, "楽曲一覧").
_VALUE_FORMS: dict[str, Callable[[str], bool]] = {
    "title": _is_not_empty,
    "credit": _is_credit,
    "release": _is_not_empty,
    "release_type": _is_release_type,
    "track_type": _is_track_type,
    "release_date": _is_calendar_date,
    "generation": _is_blank_or_generation,
}


def _read_song_list(path: Path) -> list[Song]:
    """Read and check one song list, which holds the songs of a single credit."""
    try:
        # utf-8-sig drops the BOM that spreadsheet software puts before the header.
        with path.open(encoding="utf-8-sig", newline="") as file:
            lines = list(csv.reader(file))
    except (OSError, UnicodeDecodeError, csv.Error):
        # Their messages may name the path or quote the file, so none is chained.
        message = f"{path.name} could not be read as a UTF-8 CSV file"
        raise UsageError(message) from None
    if lines[:1] != [list(HEADER)]:
        message = f"the header of {path.name} must be {','.join(HEADER)}"
        raise UsageError(message)
    songs: list[Song] = []
    for number, values in enumerate(lines[1:], start=2):
        if len(values) != len(HEADER):
            message = f"{path.name} line {number} must have {len(HEADER)} columns"
            raise UsageError(message)
        fields = dict(zip(HEADER, values, strict=True))
        for column, value in fields.items():
            if not _VALUE_FORMS[column](value):
                message = f"{path.name} line {number}: wrong value for {column}"
                raise UsageError(message)
        generation = fields["generation"]
        songs.append(
            Song(
                title=fields["title"],
                credit=fields["credit"],
                release=fields["release"],
                year=date.fromisoformat(fields["release_date"]).year,
                generation=int(generation) if generation else None,
            ),
        )
    if len({song.credit for song in songs}) > 1:
        message = f"{path.name} must hold the songs of a single credit"
        raise UsageError(message)
    return songs


def read_song_lists(paths: Sequence[Path]) -> list[Song]:
    """Read every song list in order, refusing a title repeated under a credit."""
    songs = [song for path in paths for song in _read_song_list(path)]
    if not songs:
        message = "the song lists hold no song"
        raise UsageError(message)
    if len({(song.credit, song.title) for song in songs}) != len(songs):
        message = "a title appears twice under the same credit"
        raise UsageError(message)
    return songs
