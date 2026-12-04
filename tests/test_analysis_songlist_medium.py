"""Medium tests of reading song lists into the songs the units are made from."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from slope_lyrics_wordcloud.songlist import Song, read_song_lists
from tests.survey_support import HINATA, row, write_songs

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.medium


def test_the_release_date_becomes_a_year_and_the_generation_an_integer(
    tmp_path: Path,
) -> None:
    """A blank generation is None, and the year is the year of the release date."""
    path = write_songs(
        tmp_path / "songs.csv",
        [
            row(
                "ダミー曲一",
                release="ダミー作品一",
                release_date="2019-03-27",
                generation="2",
            ),
            row("ダミー曲二", release="ダミー作品二", release_date="2020-12-16"),
        ],
    )

    assert read_song_lists([path]) == [
        Song("ダミー曲一", HINATA, "ダミー作品一", 2019, 2),
        Song("ダミー曲二", HINATA, "ダミー作品二", 2020, None),
    ]
