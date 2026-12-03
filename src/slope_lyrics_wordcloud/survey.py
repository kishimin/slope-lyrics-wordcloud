"""Survey how many of the listed songs a lyrics source has.

Run as `python -m slope_lyrics_wordcloud.survey --songs CSV --output JSON`.

Lyrics are copyrighted. They only decide whether a song counts as found, so
they are neither cached nor written to the report or to the standard output.
"""

from __future__ import annotations

import contextlib
import csv
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, cast

from slope_lyrics_wordcloud.lyrics import (
    CREDITS,
    EXIT_FAILURE,
    EXIT_USAGE,
    SourceError,
    UsageError,
    UsageErrorParser,
    build_source,
    fail,
    load_settings,
    write_atomically,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from slope_lyrics_wordcloud.lyrics import Settings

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
    """A song to look up: its title and the credit it was released under."""

    title: str
    credit: str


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


def _build_parser() -> UsageErrorParser:
    """Describe the command line."""
    parser = UsageErrorParser(prog="python -m slope_lyrics_wordcloud.survey")
    parser.add_argument(
        "--songs",
        action="append",
        required=True,
        metavar="CSV",
        help="a song list to survey; repeatable",
    )
    parser.add_argument(
        "--output",
        required=True,
        metavar="JSON",
        help="where to write the coverage report",
    )
    return parser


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
        for column, value in zip(HEADER, values, strict=True):
            if not _VALUE_FORMS[column](value):
                message = f"{path.name} line {number}: wrong value for {column}"
                raise UsageError(message)
        songs.append(Song(title=values[0], credit=values[1]))
    if len({song.credit for song in songs}) > 1:
        message = f"{path.name} must hold the songs of a single credit"
        raise UsageError(message)
    return songs


def _read_song_lists(paths: Sequence[Path]) -> list[Song]:
    """Read every song list in order, refusing a title repeated under a credit."""
    songs = [song for path in paths for song in _read_song_list(path)]
    if not songs:
        message = "the song lists hold no song"
        raise UsageError(message)
    if len(set(songs)) != len(songs):
        message = "a title appears twice under the same credit"
        raise UsageError(message)
    return songs


def _titles_not_found(songs: Sequence[Song], settings: Settings) -> list[str]:
    """List, in order, the titles of the songs the source has no lyrics for."""
    source = build_source(settings)
    return [
        song.title for song in songs if source.fetch(song.title, song.credit) is None
    ]


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> int:
    """Run the command and return its exit code."""
    try:
        args = _build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        environment = os.environ if env is None else env
        directory = cwd or Path.cwd()
        settings = load_settings(environment, directory)
        songs = _read_song_lists(
            [directory / path for path in cast("list[str]", args.songs)],
        )
        not_found = _titles_not_found(songs, settings)
        total = len(songs)
        found = total - len(not_found)
        report = {
            "source": settings.source,
            "total": total,
            "found": found,
            "rate": found / total,
            "not_found": not_found,
        }
        output = directory / cast("str", args.output)
        text = json.dumps(report, ensure_ascii=False) + "\n"
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            write_atomically(output, text.encode("utf-8"))
        except OSError:
            # The OSError names the path of the report, so only a fixed message is
            # kept. Only these two calls are caught: an OSError from the settings
            # or the paths above would otherwise be blamed on the report.
            return fail("the report could not be written", EXIT_FAILURE)
        # The report is already on disk, so a standard output that cannot be
        # written (a closed pipe) must not turn the run into "not written".
        # The summary only repeats the counts of the report, so it is dropped.
        with contextlib.suppress(OSError):
            sys.stdout.write(
                f"total={total} found={found} not-found={len(not_found)}\n",
            )
    except UsageError as error:
        return fail(error, EXIT_USAGE)
    except SourceError as error:
        return fail(error, EXIT_FAILURE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
