"""Medium tests of reading lyrics back from the cache, which `analysis` relies on."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lyrics import (
    LyricsCache,
    SourceError,
    UsageError,
    cache_key,
    resolve_cache_dir,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium

TITLE = "ダミーの曲"
CREDIT = "日向坂46"
# Invented text: lyrics are copyrighted, so no real lyric may appear in a test.
LYRICS = (
    "QZXDUMMYMARKER 青い傘が坂道を転がっていく\r\nQZXDUMMYMARKER まだ名前のない朝に"
)
# The SHA-256 of "日向坂46", a NUL and "ダミー曲一": the key of the design.
DESIGN_KEY = "c6c3c16eaab9bd3dfc5af1d19bb2018f538dc55244f0949b830373a64d50ed9d"


def test_the_cache_key_is_the_sha256_of_credit_nul_and_name() -> None:
    """The key is the lower-case hex SHA-256 of credit, a NUL and name in UTF-8."""
    assert cache_key(CREDIT, "ダミー曲一") == DESIGN_KEY


def test_a_stored_song_is_read_back_unchanged(tmp_path: Path) -> None:
    """Every character and line ending survives the round trip."""
    cache = LyricsCache(tmp_path / "cache")
    cache.store(TITLE, CREDIT, LYRICS)

    assert cache.read(TITLE, CREDIT) == LYRICS


def test_a_song_that_was_never_stored_reads_as_none(tmp_path: Path) -> None:
    """The cache has no entry for it, so there is nothing to read."""
    cache = LyricsCache(tmp_path / "cache")
    cache.store(TITLE, CREDIT, LYRICS)

    assert cache.read("別のダミーの曲", CREDIT) is None
    assert cache.read(TITLE, "けやき坂46") is None


def test_reading_from_a_cache_directory_that_does_not_exist_gives_none(
    tmp_path: Path,
) -> None:
    """A cache that was never filled is simply empty."""
    assert LyricsCache(tmp_path / "absent").read(TITLE, CREDIT) is None


def test_an_entry_that_is_not_utf8_is_a_source_error_without_its_bytes(
    tmp_path: Path,
) -> None:
    """The error does not quote the bytes of the entry."""
    cache = LyricsCache(tmp_path)
    (tmp_path / f"{cache_key(CREDIT, TITLE)}.txt").write_bytes(b"\xffQZXDUMMYMARKER")

    with pytest.raises(SourceError) as raised:
        cache.read(TITLE, CREDIT)

    assert "QZXDUMMYMARKER" not in str(raised.value)


def test_an_entry_that_cannot_be_read_raises_an_os_error(tmp_path: Path) -> None:
    """A directory in the place of the entry is a failure of the file system."""
    cache = LyricsCache(tmp_path)
    (tmp_path / f"{cache_key(CREDIT, TITLE)}.txt").mkdir()

    with pytest.raises(OSError):  # noqa: PT011  # the kind of OSError differs by platform
        cache.read(TITLE, CREDIT)


def test_the_cache_location_below_the_runner_temp_is_resolved(tmp_path: Path) -> None:
    """`SLW_LYRICS_CACHE_DIR` below `RUNNER_TEMP` is the cache directory."""
    env = {"RUNNER_TEMP": str(tmp_path), "SLW_LYRICS_CACHE_DIR": str(tmp_path / "x")}

    assert resolve_cache_dir(env, tmp_path) == (tmp_path / "x").resolve()


def test_a_cache_location_outside_the_runner_temp_is_a_usage_error(
    tmp_path: Path,
) -> None:
    """Lyrics may only be held below `RUNNER_TEMP` when the location is moved."""
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    env = {"RUNNER_TEMP": str(runner_temp), "SLW_LYRICS_CACHE_DIR": str(tmp_path / "x")}

    with pytest.raises(UsageError):
        resolve_cache_dir(env, tmp_path)
