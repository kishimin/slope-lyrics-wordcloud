"""Write the frequency JSON and the word cloud PNG of every aggregation unit.

Run as `python -m slope_lyrics_wordcloud.analysis --songs CSV [--output DIR]`.

Lyrics are copyrighted. They are read from the cache only, and only counts of
words leave this module: a lyric is never written to a file, to the standard
output, to the standard error or into an error message.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

from slope_lyrics_wordcloud.core import (
    EXIT_FAILURE,
    EXIT_USAGE,
    LyricsCache,
    SourceError,
    UsageError,
    UsageErrorParser,
    fail,
    resolve_cache_dir,
    write_atomically,
)
from slope_lyrics_wordcloud.frequency import build_frequency, count_words
from slope_lyrics_wordcloud.songlist import read_song_lists
from slope_lyrics_wordcloud.stopwords import load_stop_words
from slope_lyrics_wordcloud.sudachi_tokenizer import build_tokenizer
from slope_lyrics_wordcloud.units import build_units
from slope_lyrics_wordcloud.wordcloud_renderer import render_png

if TYPE_CHECKING:
    from collections import Counter
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from slope_lyrics_wordcloud.frequency import Frequency, Morpheme
    from slope_lyrics_wordcloud.songlist import Song

    type Tokenize = Callable[[str], Iterable[Morpheme]]
    type Render = Callable[[Mapping[str, int]], bytes]

DEFAULT_OUTPUT = "out"


def _build_parser() -> UsageErrorParser:
    """Describe the command line."""
    parser = UsageErrorParser(prog="python -m slope_lyrics_wordcloud.analysis")
    parser.add_argument(
        "--songs",
        action="append",
        required=True,
        metavar="CSV",
        help="a song list to aggregate; repeatable",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        metavar="DIR",
        help=f"where to write the files (default: {DEFAULT_OUTPUT})",
    )
    return parser


def _count_cached_words(
    songs: Sequence[Song],
    cache: LyricsCache,
    tokenize: Tokenize,
    stop_words: frozenset[str],
) -> dict[Song, Counter[str]]:
    """Count the words of each song that has lyrics in the cache, song by song."""
    counts: dict[Song, Counter[str]] = {}
    for song in songs:
        try:
            lyrics = cache.read(song.title, song.credit)
        except OSError:
            # The OSError names the path of the entry, so a fixed message is kept.
            message = "the lyrics cache could not be read"
            raise SourceError(message) from None
        # A song with no entry, or with blank lyrics, is missing.
        if lyrics is not None and lyrics.strip():
            try:
                morphemes = list(tokenize(lyrics))
            except Exception:  # noqa: BLE001  # whatever the library raises
                # Its message may repeat the lyrics, so none of it is kept.
                message = "the lyrics could not be tokenized"
                raise SourceError(message) from None
            counts[song] = count_words(morphemes, stop_words)
    return counts


def _write(path: Path, data: bytes) -> None:
    """Write the file, making its directory, replacing a file of the same name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(path, data)


def _draw(render: Render, frequency: Frequency) -> bytes:
    """Make the picture from the words of the JSON, nothing else."""
    try:
        return render({entry.word: entry.count for entry in frequency.words})
    except Exception:  # noqa: BLE001  # whatever the library raises
        # Its message may name a path, so none of it is kept, and a failure of the
        # drawing is not a failure to write.
        message = "the word cloud could not be drawn"
        raise SourceError(message) from None


def _write_outputs(
    output: Path,
    frequencies: Iterable[Frequency],
    render: Render,
) -> None:
    """Write the JSON of every unit, and the PNG of every unit that has words."""
    try:
        for frequency in frequencies:
            unit = frequency.unit
            text = json.dumps(frequency.as_json(), ensure_ascii=False) + "\n"
            _write(
                output / "frequencies" / unit.kind / f"{unit.id}.json",
                text.encode("utf-8"),
            )
            picture = output / "wordclouds" / unit.kind / f"{unit.id}.png"
            if frequency.words:
                _write(picture, _draw(render, frequency))
            else:
                # A picture of an earlier run would contradict the JSON just written.
                picture.unlink(missing_ok=True)
    except OSError:
        # The OSError names the path of the file, so only a fixed message is kept.
        message = "the output could not be written"
        raise SourceError(message) from None


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
    tokenize: Tokenize | None = None,
    render: Render | None = None,
) -> int:
    """Run the command and return its exit code."""
    try:
        args = _build_parser().parse_args(sys.argv[1:] if argv is None else argv)
        environment = os.environ if env is None else env
        directory = cwd or Path.cwd()
        # Every check that ends in exit code 2 comes before the first write.
        cache = LyricsCache(resolve_cache_dir(environment, directory))
        songs = read_song_lists(
            [directory / path for path in cast("list[str]", args.songs)],
        )
        stop_words = load_stop_words(environment, directory)
        counts = _count_cached_words(
            songs,
            cache,
            tokenize or build_tokenizer(),
            stop_words,
        )
        frequencies = [build_frequency(unit, counts) for unit in build_units(songs)]
        _write_outputs(
            directory / cast("str", args.output),
            frequencies,
            render or render_png,
        )
        # The files are already on disk, so a standard output that cannot be
        # written (a closed pipe) must not turn the run into a failure.
        with contextlib.suppress(OSError):
            sys.stdout.write(
                f"units={len(frequencies)} missing={len(songs) - len(counts)}\n",
            )
    except UsageError as error:
        return fail(error, EXIT_USAGE)
    except SourceError as error:
        return fail(error, EXIT_FAILURE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
