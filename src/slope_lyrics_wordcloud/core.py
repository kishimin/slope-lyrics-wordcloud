"""What the analysis commands and the lyrics commands share.

It holds the exit codes, the errors, the credits, the lyrics cache and the file
writing, and imports nothing that talks to a lyrics source, so the analysis never
loads the HTTP fetching code.

Lyrics are copyrighted. They may only be held in the cache directory, so no
message built in this module may contain them.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, override

if TYPE_CHECKING:
    from collections.abc import Mapping

EXIT_FAILURE = 1
EXIT_USAGE = 2

# The credits of docs/design.md, "グループと名義".
CREDITS = ("乃木坂46", "欅坂46", "櫻坂46", "けやき坂46", "日向坂46")

DEFAULT_CACHE_DIR = Path(".cache") / "lyrics"


class SourceError(Exception):
    """A source answered in a way that cannot be used."""


class UsageError(Exception):
    """The settings or the arguments are wrong."""


def _default_cache_dir(cwd: Path) -> Path:
    """Resolve `.cache/lyrics` below the working directory, refusing a redirect."""
    # A symlink at `.cache` or `.cache/lyrics` would make another directory the
    # cache root, and clear-cache would empty it. The working directory itself may
    # be reached through a link, so it is resolved on both sides of the comparison.
    location = cwd / DEFAULT_CACHE_DIR
    resolved = location.resolve()
    redirected = (
        location.is_symlink()
        or location.parent.is_symlink()
        or resolved != cwd.resolve() / DEFAULT_CACHE_DIR
    )
    if redirected:
        message = "the default cache .cache/lyrics must not be a symlink"
        raise UsageError(message)
    return resolved


def resolve_cache_dir(env: Mapping[str, str], cwd: Path) -> Path:
    """Resolve the cache location, which may only be moved below $RUNNER_TEMP."""
    cache_setting = env.get("SLW_LYRICS_CACHE_DIR")
    if not cache_setting:
        return _default_cache_dir(cwd)
    runner_temp_setting = env.get("RUNNER_TEMP")
    if not runner_temp_setting:
        message = "SLW_LYRICS_CACHE_DIR needs RUNNER_TEMP to be set"
        raise UsageError(message)
    runner_temp = (cwd / runner_temp_setting).resolve()
    cache_dir = (cwd / cache_setting).resolve()
    # The runner temp itself is refused: clearing it would delete more than the cache.
    if runner_temp not in cache_dir.parents:
        message = "SLW_LYRICS_CACHE_DIR must be a directory below RUNNER_TEMP"
        raise UsageError(message)
    return cache_dir


def write_atomically(target: Path, data: bytes) -> None:
    """Put the bytes at the target as a new regular file, never through a link."""
    # Writing to the target itself would follow a symlink an entry was swapped for,
    # and put lyrics in the file it points to, outside the cache. A new file made
    # in the same directory is renamed over the target instead: the rename replaces
    # a link rather than following it, and an interrupted write leaves no half file.
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        Path(temporary).replace(target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def cache_key(credit: str, name: str) -> str:
    """Name a song or a release by the hash of its credit and name, in hex."""
    return hashlib.sha256(f"{credit}\0{name}".encode()).hexdigest()


class LyricsCache:
    """A directory holding fetched lyrics, the only place they may be kept."""

    def __init__(self, directory: Path) -> None:
        """Remember the cache directory, which need not exist yet."""
        self._directory = directory

    def store(self, title: str, credit: str, lyrics: str) -> None:
        """Write the lyrics as UTF-8 bytes into a file named after a hash."""
        # A hash instead of the title: titles may hold path separators.
        key = cache_key(credit, title)
        # Encoding comes first so that a failure leaves nothing on disk. Any source
        # can hand over text without a UTF-8 form, such as a lone surrogate that a
        # JSON escape decodes to, so the check sits here, where every source ends up.
        try:
            data = lyrics.encode("utf-8")
        except UnicodeEncodeError:
            # Chaining the encode error would print the character in a traceback.
            message = "the lyrics cannot be encoded as UTF-8"
            raise SourceError(message) from None
        self._directory.mkdir(parents=True, exist_ok=True)
        write_atomically(self._directory / f"{key}.txt", data)

    def read(self, title: str, credit: str) -> str | None:
        """Return the cached lyrics of the song, or None if it has no entry."""
        entry = self._directory / f"{cache_key(credit, title)}.txt"
        # A link could point at any file, and its content would be taken for lyrics.
        if entry.is_symlink():
            message = "a cached lyrics file must not be a symlink"
            raise SourceError(message)
        try:
            data = entry.read_bytes()
        except FileNotFoundError:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            # Chaining the decode error would print the bytes in a traceback.
            message = "a cached lyrics file is not valid UTF-8"
            raise SourceError(message) from None

    def clear(self) -> None:
        """Remove everything in the cache directory, keeping the directory."""
        if not self._directory.is_dir():
            return
        for child in self._directory.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()


class UsageErrorParser(argparse.ArgumentParser):
    """An argument parser that reports mistakes as usage errors, not by exiting."""

    @override
    def error(self, message: str) -> NoReturn:
        """Raise instead of printing a usage text and exiting."""
        raise UsageError(message)


def fail(error: object, code: int) -> int:
    """Report the error on stderr and return the exit code."""
    sys.stderr.write(f"error: {error}\n")
    return code
