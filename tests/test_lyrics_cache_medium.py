"""Medium tests of the lyrics cache, the only place that may hold lyrics."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lyrics import LyricsCache

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium

MARKER = "QZXDUMMYMARKER"
TITLE = "ダミーの曲"
CREDIT = "日向坂46"
LYRICS = f"{MARKER} 青い傘が坂道を転がっていく\r\n{MARKER} まだ名前のない朝に"


def files_under(directory: Path) -> list[Path]:
    """List every file below the directory."""
    return [path for path in directory.rglob("*") if path.is_file()]


def test_a_stored_song_is_a_file_with_exactly_the_utf8_bytes_of_the_lyrics(
    tmp_path: Path,
) -> None:
    """Line endings and every character survive the round trip to disk."""
    cache = LyricsCache(tmp_path / "cache" / "lyrics")

    cache.store(TITLE, CREDIT, LYRICS)

    [stored] = files_under(tmp_path / "cache" / "lyrics")
    assert stored.read_bytes() == LYRICS.encode("utf-8")


def test_the_same_title_under_two_credits_is_two_files(tmp_path: Path) -> None:
    """The credit is part of the identity of a song."""
    cache = LyricsCache(tmp_path)

    cache.store(TITLE, CREDIT, "first")
    cache.store(TITLE, "けやき坂46", "second")

    assert sorted(
        path.read_text(encoding="utf-8") for path in files_under(tmp_path)
    ) == [
        "first",
        "second",
    ]


def test_storing_a_song_again_replaces_its_file(tmp_path: Path) -> None:
    """A second fetch of the same song does not pile up files."""
    cache = LyricsCache(tmp_path)

    cache.store(TITLE, CREDIT, "old")
    cache.store(TITLE, CREDIT, "new")

    [stored] = files_under(tmp_path)
    assert stored.read_text(encoding="utf-8") == "new"


def test_a_title_cannot_place_a_file_outside_the_cache(tmp_path: Path) -> None:
    """Separators and parent-directory parts in a title stay inside the cache."""
    cache_dir = tmp_path / "cache"
    cache = LyricsCache(cache_dir)

    cache.store("../../escape", "../credit", LYRICS)

    [stored] = files_under(tmp_path)
    assert cache_dir in stored.parents


def test_clear_removes_every_file_and_folder_in_the_cache(tmp_path: Path) -> None:
    """Nothing is left in the cache directory after clearing."""
    cache_dir = tmp_path / "cache"
    cache = LyricsCache(cache_dir)
    cache.store(TITLE, CREDIT, LYRICS)
    nested = cache_dir / "nested" / "deeper"
    nested.mkdir(parents=True)
    (nested / "leftover.txt").write_text(LYRICS, encoding="utf-8")

    cache.clear()

    assert list(cache_dir.rglob("*")) == []


def test_clearing_a_cache_that_does_not_exist_is_not_an_error(
    tmp_path: Path,
) -> None:
    """There is nothing to remove before the first fetch."""
    LyricsCache(tmp_path / "never-created").clear()

    assert list(tmp_path.iterdir()) == []
