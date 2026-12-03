"""Helpers shared by the tests of the coverage survey command."""

from __future__ import annotations

import csv
import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

HEADER = (
    "title",
    "credit",
    "release",
    "release_type",
    "track_type",
    "release_date",
    "generation",
)
HINATA = "日向坂46"
HIRAGANA = "けやき坂46"

# Titles the directory source answers in a fixed way: the files are made by
# `make_source_dir`, so each title has lyrics, an empty file, or no file at all.
FOUND_TITLE = "見つかるダミーの曲"
FOUND_TITLE_2 = "もう一つ見つかるダミーの曲"
EMPTY_TITLE = "歌詞が空のダミーの曲"
MISSING_TITLE = "どこにも無いダミーの曲"
BROKEN_TITLE = "壊れたファイルのダミーの曲"

# Invented text: lyrics are copyrighted, so no real lyric may appear in a test.
MARKER = "QZXDUMMYMARKER"
LYRICS = f"{MARKER} 青い傘が坂道を転がっていく"


def row(title: str, credit: str = HINATA, **values: str) -> dict[str, str]:
    """Return one valid song-list row, with the given values replaced."""
    result = {
        "title": title,
        "credit": credit,
        "release": "ダミーの作品",
        "release_type": "single",
        "track_type": "title",
        "release_date": "2020-01-01",
        "generation": "",
    }
    result.update(values)
    return result


def write_songs(
    path: Path,
    rows: Sequence[dict[str, str]],
    header: Sequence[str] = HEADER,
) -> Path:
    """Write a song list as UTF-8 CSV with the header on the first line."""
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        for values in rows:
            writer.writerow([values.get(column, "") for column in header])
    return path


def make_source_dir(root: Path) -> Path:
    """Hold dummy lyrics where the directory source looks for them."""
    for credit in (HINATA, HIRAGANA):
        song_dir = root / credit
        song_dir.mkdir(parents=True)
        for title in (FOUND_TITLE, FOUND_TITLE_2):
            (song_dir / f"{title}.txt").write_text(LYRICS, encoding="utf-8")
        (song_dir / f"{EMPTY_TITLE}.txt").write_text("", encoding="utf-8")
        # Bytes that are no UTF-8, so the source reports the file as unreadable.
        (song_dir / f"{BROKEN_TITLE}.txt").write_bytes(b"\xff" + MARKER.encode())
    return root


def directory_env(source_dir: Path) -> dict[str, str]:
    """Select the directory source, which never touches the network."""
    return {
        "SLW_LYRICS_SOURCE": "directory",
        "SLW_LYRICS_SOURCE_DIR": str(source_dir),
    }


def read_output(output: Path) -> dict[str, object]:
    """Read the coverage JSON the command wrote."""
    data: dict[str, object] = json.loads(output.read_text(encoding="utf-8"))
    return data
