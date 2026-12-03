"""Medium tests that the default cache cannot be redirected by a symlink."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.lyrics import main

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium

EXIT_USAGE = 2
CREDIT = "日向坂46"
SONG = "ダミーの曲"
KEPT = "keep.txt"
COMMANDS = [
    pytest.param(["fetch", "--song", SONG, CREDIT], id="fetch"),
    pytest.param(["clear-cache"], id="clear-cache"),
]


def link_or_skip(link: Path, target: Path) -> None:
    """Make a directory symlink, or skip where the machine may not create one."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        # Windows needs a privilege for this. CI runs Linux, where it always works.
        pytest.skip("this machine cannot create symlinks")


@pytest.fixture
def victim(tmp_path: Path) -> Path:
    """Hold an unrelated file in a `lyrics` directory that must never be touched."""
    path = tmp_path / "victim" / "lyrics"
    path.mkdir(parents=True)
    (path / KEPT).write_text("unrelated", encoding="utf-8")
    return path


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    """Stand in for the working directory of the command."""
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    """Select a directory source that has the song, so a fetch would write."""
    credit_dir = tmp_path / "source" / CREDIT
    credit_dir.mkdir(parents=True)
    (credit_dir / f"{SONG}.txt").write_text("ダミーの歌詞", encoding="utf-8")
    return {
        "SLW_LYRICS_SOURCE": "directory",
        "SLW_LYRICS_SOURCE_DIR": str(tmp_path / "source"),
    }


@pytest.fixture(params=["cache-parent", "cache-dir"])
def redirected(request: pytest.FixtureRequest, cwd: Path, victim: Path) -> Path:
    """Redirect the default cache location to the victim, and return the victim."""
    if request.param == "cache-parent":
        # `.cache` itself is the link, so `.cache/lyrics` lands on the victim.
        link_or_skip(cwd / ".cache", victim.parent)
    else:
        (cwd / ".cache").mkdir()
        link_or_skip(cwd / ".cache" / "lyrics", victim)
    return victim


@pytest.mark.parametrize("argv", COMMANDS)
def test_a_symlinked_default_cache_is_a_usage_error_that_touches_nothing(
    cwd: Path,
    redirected: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    """A symlink in the default location is refused, without writing or deleting."""
    code = main(argv, env=env, cwd=cwd)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.err.startswith("error:")
    assert str(cwd) not in captured.err
    assert str(redirected) not in captured.err
    assert captured.out == ""
    assert [path.name for path in redirected.iterdir()] == [KEPT]


def test_a_working_directory_reached_through_a_symlink_still_works(
    tmp_path: Path,
    cwd: Path,
    env: dict[str, str],
) -> None:
    """Only the cache location is checked, not the way the cwd is named."""
    via_link = tmp_path / "via-link"
    link_or_skip(via_link, cwd)

    assert main(["fetch", "--song", SONG, CREDIT], env=env, cwd=via_link) == 0
    assert main(["clear-cache"], env=env, cwd=via_link) == 0
