"""Medium test that `poe survey` really starts the survey command."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.survey_support import (
    FOUND_TITLE,
    MISSING_TITLE,
    directory_env,
    make_source_dir,
    read_output,
    row,
    write_songs,
)

pytestmark = pytest.mark.medium

ROOT = Path(__file__).resolve().parents[1]


def test_poe_survey_passes_its_arguments_to_the_module_under_src(
    tmp_path: Path,
) -> None:
    """`poe survey --songs ... --output ...` finds the module in src and reports."""
    env = {
        name: value for name, value in os.environ.items() if not name.startswith("SLW_")
    }
    env.update(directory_env(make_source_dir(tmp_path / "source")))
    # The `python` that the task runs is the first one on PATH, which must be the
    # interpreter of this test and not another one that happens to come first.
    interpreter_dir = str(Path(sys.executable).parent)
    env["PATH"] = os.pathsep.join([interpreter_dir, env.get("PATH", "")])
    env["PYTHONIOENCODING"] = "utf-8"
    songs = write_songs(tmp_path / "songs.csv", [row(FOUND_TITLE), row(MISSING_TITLE)])
    output = tmp_path / "coverage.json"

    result = subprocess.run(  # noqa: S603  # fixed interpreter and module, dummy arguments
        [
            sys.executable,
            "-m",
            "poethepoet",
            "-q",
            "-C",
            str(ROOT),
            "survey",
            "--songs",
            str(songs),
            "--output",
            str(output),
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "total=2 found=1 not-found=1\n"
    assert read_output(output)["not_found"] == [MISSING_TITLE]
