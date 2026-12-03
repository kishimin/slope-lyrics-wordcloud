"""Medium tests that `poe lyrics` really starts the lyrics command."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Mapping

pytestmark = pytest.mark.medium

ROOT = Path(__file__).resolve().parents[1]
EXIT_USAGE = 2
TITLE = "ダミーの曲"
UNKNOWN_CREDIT = "ダミー名義"


def run_poe_lyrics(
    arguments: list[str],
    extra_env: Mapping[str, str],
) -> subprocess.CompletedProcess[str]:
    """Run `poe lyrics <arguments>` with none of the developer's SLW_* settings."""
    env = {
        name: value for name, value in os.environ.items() if not name.startswith("SLW_")
    }
    env.update(extra_env)
    # The `python` that the task runs is the first one on PATH, which must be the
    # interpreter of this test and not another one that happens to come first.
    interpreter_dir = str(Path(sys.executable).parent)
    env["PATH"] = os.pathsep.join([interpreter_dir, env.get("PATH", "")])
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(  # noqa: S603  # fixed interpreter and module, dummy arguments
        [
            sys.executable,
            "-m",
            "poethepoet",
            "-q",
            "-C",
            str(ROOT),
            "lyrics",
            *arguments,
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )


def test_poe_lyrics_passes_the_command_to_the_module_under_src(
    tmp_path: Path,
) -> None:
    """`poe lyrics clear-cache` finds the module in src and empties the cache."""
    cache = tmp_path / "lyrics"
    cache.mkdir()
    (cache / "dummy.txt").write_text("dummy", encoding="utf-8")

    result = run_poe_lyrics(
        ["clear-cache"],
        {"RUNNER_TEMP": str(tmp_path), "SLW_LYRICS_CACHE_DIR": str(cache)},
    )

    assert result.returncode == 0, result.stderr
    assert list(cache.iterdir()) == []


def test_poe_lyrics_passes_its_arguments_to_the_module(tmp_path: Path) -> None:
    """Arguments after `lyrics` reach the module, which rejects an unknown credit."""
    result = run_poe_lyrics(
        ["fetch", "--song", TITLE, UNKNOWN_CREDIT],
        {
            "RUNNER_TEMP": str(tmp_path),
            "SLW_LYRICS_CACHE_DIR": str(tmp_path / "lyrics"),
        },
    )

    assert result.returncode == EXIT_USAGE
    # poe may print its own banner first, so look at the module's line, not the start.
    # The credit rule is what rejects the song: if the arguments were dropped, the
    # parser would complain about a missing argument with another message.
    assert any(
        line.startswith("error: the credit must be one of")
        for line in result.stderr.splitlines()
    )
