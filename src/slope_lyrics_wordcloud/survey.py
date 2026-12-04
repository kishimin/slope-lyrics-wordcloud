"""Survey how many of the listed songs a lyrics source has.

Run as `python -m slope_lyrics_wordcloud.survey --songs CSV --output JSON`.

Lyrics are copyrighted. They only decide whether a song counts as found, so
they are neither cached nor written to the report or to the standard output.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

from slope_lyrics_wordcloud.core import write_atomically
from slope_lyrics_wordcloud.lyrics import (
    EXIT_FAILURE,
    EXIT_USAGE,
    SourceError,
    UsageError,
    UsageErrorParser,
    build_source,
    fail,
    load_settings,
)
from slope_lyrics_wordcloud.songlist import read_song_lists

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from slope_lyrics_wordcloud.lyrics import Settings
    from slope_lyrics_wordcloud.songlist import Song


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
        songs = read_song_lists(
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
