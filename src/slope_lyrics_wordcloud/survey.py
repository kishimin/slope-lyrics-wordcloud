"""Survey how many of the listed songs a lyrics source has.

Run as `python -m slope_lyrics_wordcloud.survey --songs CSV --output JSON`.

Lyrics are copyrighted. They only decide whether a song counts as found, so
they are neither cached nor written to the report or to the standard output.
"""

from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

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

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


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


def _read_titles(path: Path) -> list[tuple[str, str]]:
    """Read the credit and title of every row of a song list."""
    with path.open(encoding="utf-8", newline="") as file:
        return [(row["credit"], row["title"]) for row in csv.DictReader(file)]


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
        songs = [
            song
            for path in cast("list[str]", args.songs)
            for song in _read_titles(directory / path)
        ]
        source = build_source(settings)
        not_found = [
            title for credit, title in songs if source.fetch(title, credit) is None
        ]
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
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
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
