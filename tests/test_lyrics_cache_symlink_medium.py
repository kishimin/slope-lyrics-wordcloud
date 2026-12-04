"""Medium tests that a cache entry never lets a write leave the cache."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lyrics import LyricsCache, SourceError, cache_key

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium

TITLE = "ダミーの曲"
CREDIT = "日向坂46"
LYRICS = "QZXDUMMYMARKER 青い傘が坂道を転がっていく"
OUTSIDE_CONTENT = b"unrelated file outside the cache"


def test_a_symlinked_entry_is_replaced_without_writing_through_it(
    tmp_path: Path,
) -> None:
    """The file a planted symlink points to stays untouched."""
    cache_dir = tmp_path / "cache"
    cache = LyricsCache(cache_dir)
    cache.store(TITLE, CREDIT, "first")
    [entry] = cache_dir.iterdir()
    outside = tmp_path / "outside.txt"
    outside.write_bytes(OUTSIDE_CONTENT)
    entry.unlink()
    try:
        entry.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available on this machine")

    cache.store(TITLE, CREDIT, LYRICS)

    assert outside.read_bytes() == OUTSIDE_CONTENT
    assert not entry.is_symlink()
    assert entry.read_text(encoding="utf-8") == LYRICS


def test_a_symlinked_entry_is_refused_on_read(tmp_path: Path) -> None:
    """A planted symlink must not make the cache read a file outside it."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text(LYRICS, encoding="utf-8")
    entry = cache_dir / f"{cache_key(CREDIT, TITLE)}.txt"
    try:
        entry.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available on this machine")

    with pytest.raises(SourceError) as raised:
        LyricsCache(cache_dir).read(TITLE, CREDIT)

    assert "QZXDUMMYMARKER" not in str(raised.value)


def test_a_failed_write_leaves_neither_a_temporary_file_nor_an_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An interrupted store does not leave half a file in the cache."""
    cache_dir = tmp_path / "cache"

    def refuse(_source: object, _destination: object) -> None:
        raise OSError

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(OSError):  # noqa: PT011  # the message names a path
        LyricsCache(cache_dir).store(TITLE, CREDIT, LYRICS)

    assert list(cache_dir.iterdir()) == []


def test_clear_removes_a_leftover_temporary_file(tmp_path: Path) -> None:
    """A temporary file from an earlier crash is lyrics too, and goes."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "tmpabc123.tmp").write_bytes(LYRICS.encode())

    LyricsCache(cache_dir).clear()

    assert list(cache_dir.iterdir()) == []
