"""Medium tests of the word cloud adapter, which draws with the real library."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from slope_lyrics_wordcloud.wordcloud_renderer import FONT_PATH, render_png

pytestmark = pytest.mark.medium

ROOT = Path(__file__).resolve().parents[1]
FREQUENCIES = {"空": 3, "海": 2, "山": 1}
WIDTH = 1280
HEIGHT = 720
WHITE = (255, 255, 255, 255)


def test_the_font_is_the_ipaex_gothic_of_the_repository() -> None:
    """The font file is `assets/fonts/ipaexg.ttf`, wherever the command runs."""
    assert FONT_PATH == ROOT / "assets" / "fonts" / "ipaexg.ttf"
    assert FONT_PATH.is_file()


def test_the_png_is_1280_by_720() -> None:
    """The picture has the size of the design."""
    with Image.open(io.BytesIO(render_png(FREQUENCIES))) as image:
        assert image.format == "PNG"
        assert image.size == (WIDTH, HEIGHT)


def test_the_corners_are_opaque_white() -> None:
    """The background is white, so the four corners are."""
    with Image.open(io.BytesIO(render_png(FREQUENCIES))) as image:
        rgba = image.convert("RGBA")
        right, bottom = rgba.width - 1, rgba.height - 1
        corners = [
            rgba.getpixel(point)
            for point in ((0, 0), (right, 0), (0, bottom), (right, bottom))
        ]

    assert corners == [WHITE] * 4


def test_the_words_are_drawn() -> None:
    """The picture is not blank: some pixel is not white."""
    with Image.open(io.BytesIO(render_png(FREQUENCIES))) as image:
        colors = image.convert("RGB").getcolors(maxcolors=WIDTH * HEIGHT)

    assert colors is not None
    assert len(colors) > 1


def test_the_same_frequencies_give_the_same_bytes() -> None:
    """The random state is fixed, so a second drawing is byte for byte the same."""
    assert render_png(FREQUENCIES) == render_png(dict(FREQUENCIES))


def test_the_working_directory_does_not_change_the_picture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The font is found from the package, not from the working directory."""
    expected = render_png(FREQUENCIES)
    monkeypatch.chdir(tmp_path)

    assert render_png(FREQUENCIES) == expected


def test_other_frequencies_give_another_picture() -> None:
    """The picture is made from the frequencies it is given."""
    assert render_png({"空": 1}) != render_png({"海": 1})
