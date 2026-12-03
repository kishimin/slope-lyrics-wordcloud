"""Medium tests of the settings of the lyrics command, which resolve file paths."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lyrics import UsageError, load_settings

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium


@pytest.fixture
def runner_temp(tmp_path: Path) -> Path:
    """Stand in for the temporary directory of a CI runner."""
    path = tmp_path / "runner-temp"
    path.mkdir()
    return path


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    """Stand in for the working directory of the command."""
    path = tmp_path / "work"
    path.mkdir()
    return path


def test_the_defaults_are_lrclib_and_a_cache_in_the_working_directory(
    cwd: Path,
) -> None:
    """Without any setting, LRCLIB is the source and the cache is .cache/lyrics."""
    settings = load_settings({}, cwd)

    assert settings.source == "lrclib"
    assert settings.source_dir is None
    assert settings.lrclib_url == "https://lrclib.net"
    assert settings.cache_dir == (cwd / ".cache" / "lyrics").resolve()


def test_empty_settings_count_as_unset(cwd: Path) -> None:
    """A workflow expression that expands to nothing leaves an empty string."""
    env = {
        "SLW_LYRICS_SOURCE": "",
        "SLW_LYRICS_SOURCE_DIR": "",
        "SLW_LRCLIB_URL": "",
        "SLW_LYRICS_CACHE_DIR": "",
    }

    settings = load_settings(env, cwd)

    assert settings.source == "lrclib"
    assert settings.source_dir is None
    assert settings.lrclib_url == "https://lrclib.net"
    assert settings.cache_dir == (cwd / ".cache" / "lyrics").resolve()


def test_the_lrclib_url_can_be_pointed_elsewhere(cwd: Path) -> None:
    """The base URL of LRCLIB is a setting so that tests can use a stand-in."""
    settings = load_settings({"SLW_LRCLIB_URL": "http://127.0.0.1:9"}, cwd)

    assert settings.lrclib_url == "http://127.0.0.1:9"


@pytest.mark.parametrize("url", ["http://lrclib.test", "https://lrclib.test/base"])
def test_an_http_or_https_lrclib_url_is_accepted(cwd: Path, url: str) -> None:
    """Both schemes with a host name are valid bases for the search API."""
    assert load_settings({"SLW_LRCLIB_URL": url}, cwd).lrclib_url == url


@pytest.mark.parametrize(
    "url",
    [
        "secret-token.test",
        "ftp://secret-token.test",
        "file:///secret-token",
        "http://",
        "https:///secret-token",
    ],
    ids=["no-scheme", "other-scheme", "file-scheme", "no-host", "empty-host"],
)
def test_an_lrclib_url_that_is_not_http_is_rejected_without_echoing_it(
    cwd: Path,
    url: str,
) -> None:
    """A URL the source cannot open is a setting error, and the URL stays unquoted."""
    with pytest.raises(UsageError, match="SLW_LRCLIB_URL") as raised:
        load_settings({"SLW_LRCLIB_URL": url}, cwd)

    assert "secret-token" not in str(raised.value)


def test_the_directory_source_needs_its_directory(cwd: Path, tmp_path: Path) -> None:
    """The directory source reads the directory given in the settings."""
    source_dir = tmp_path / "source"

    settings = load_settings(
        {"SLW_LYRICS_SOURCE": "directory", "SLW_LYRICS_SOURCE_DIR": str(source_dir)},
        cwd,
    )

    assert settings.source == "directory"
    assert settings.source_dir == source_dir


def test_a_relative_source_directory_is_resolved_against_the_working_directory(
    cwd: Path,
) -> None:
    """A relative path counts from where the command runs, not from the process."""
    env = {"SLW_LYRICS_SOURCE": "directory", "SLW_LYRICS_SOURCE_DIR": "songs"}

    settings = load_settings(env, cwd)

    assert settings.source_dir == cwd / "songs"


def test_the_directory_source_without_a_directory_is_rejected(cwd: Path) -> None:
    """Choosing the directory source without saying where is a setting error."""
    with pytest.raises(UsageError):
        load_settings({"SLW_LYRICS_SOURCE": "directory"}, cwd)


def test_an_unknown_source_is_rejected(cwd: Path) -> None:
    """Only lrclib and directory are sources."""
    with pytest.raises(UsageError):
        load_settings({"SLW_LYRICS_SOURCE": "somewhere-else"}, cwd)


def test_a_cache_under_the_runner_temp_is_accepted(
    cwd: Path,
    runner_temp: Path,
) -> None:
    """The cache may be moved anywhere below the runner temp."""
    env = {
        "RUNNER_TEMP": str(runner_temp),
        "SLW_LYRICS_CACHE_DIR": str(runner_temp / "deep" / "lyrics"),
    }

    settings = load_settings(env, cwd)

    assert settings.cache_dir == (runner_temp / "deep" / "lyrics").resolve()


def test_a_relative_cache_is_resolved_against_the_working_directory(
    runner_temp: Path,
) -> None:
    """A relative path counts from where the command runs, not from the process."""
    env = {"RUNNER_TEMP": str(runner_temp), "SLW_LYRICS_CACHE_DIR": "lyrics"}

    settings = load_settings(env, runner_temp)

    assert settings.cache_dir == (runner_temp / "lyrics").resolve()


@pytest.mark.parametrize("case", ["outside", "dot-dot", "unset", "empty", "itself"])
def test_a_cache_outside_the_runner_temp_is_rejected(
    cwd: Path,
    tmp_path: Path,
    runner_temp: Path,
    case: str,
) -> None:
    """The cache must resolve to a place below the runner temp, else usage error."""
    cache_dirs = {
        "outside": tmp_path / "elsewhere",
        "dot-dot": runner_temp / ".." / "elsewhere",
        "unset": runner_temp / "lyrics",
        "empty": runner_temp / "lyrics",
        # Clearing the runner temp itself would delete more than the cache.
        "itself": runner_temp,
    }
    # An unset RUNNER_TEMP is another mistake than a cache that lies outside it.
    messages = {
        "outside": "must be a directory below RUNNER_TEMP",
        "dot-dot": "must be a directory below RUNNER_TEMP",
        "unset": "needs RUNNER_TEMP",
        "empty": "needs RUNNER_TEMP",
        "itself": "must be a directory below RUNNER_TEMP",
    }
    env = {"SLW_LYRICS_CACHE_DIR": str(cache_dirs[case])}
    if case != "unset":
        env["RUNNER_TEMP"] = "" if case == "empty" else str(runner_temp)

    with pytest.raises(UsageError, match=messages[case]):
        load_settings(env, cwd)


def test_the_default_cache_does_not_need_the_runner_temp(
    cwd: Path,
    runner_temp: Path,
) -> None:
    """Only an explicit cache setting is held to the runner temp."""
    settings = load_settings({"RUNNER_TEMP": str(runner_temp)}, cwd)

    assert settings.cache_dir == (cwd / ".cache" / "lyrics").resolve()
