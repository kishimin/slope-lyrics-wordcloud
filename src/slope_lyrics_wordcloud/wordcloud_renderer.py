"""Draw the word cloud PNG of a unit from its words and counts.

docs/design.md, "公開する出力の一覧", fixes the picture: 1280x720, a white
background, colormap `cool`, the IPAex Gothic font and at most 100 words. The
picture is made from the words of the frequency JSON only, never from lyrics.
"""

from __future__ import annotations

import importlib
import io
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from slope_lyrics_wordcloud.frequency import TOP_WORDS

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

# Found from this file, not from the working directory the command runs in:
# <repo>/src/slope_lyrics_wordcloud/wordcloud_renderer.py -> <repo>/assets/fonts.
FONT_PATH = Path(__file__).resolve().parents[2] / "assets" / "fonts" / "ipaexg.ttf"
WIDTH = 1280
HEIGHT = 720
BACKGROUND_COLOR = "white"
COLORMAP = "cool"
# A fixed seed makes the same frequencies give the same picture, byte for byte.
RANDOM_STATE = 0


class _Picture(Protocol):
    """The part of a Pillow image that is used."""

    def save(self, fp: io.BytesIO, fmt: str, /) -> None:
        """Write the image in the format."""
        ...


class _WordCloud(Protocol):
    """The part of wordcloud's `WordCloud` that is used."""

    def generate_from_frequencies(self, frequencies: Mapping[str, int]) -> object:
        """Lay out the words, larger for the more frequent."""
        ...

    def to_image(self) -> _Picture:
        """Draw the layout."""
        ...


def render_png(frequencies: Mapping[str, int]) -> bytes:
    """Draw the word cloud of the frequencies and return it as PNG bytes."""
    # wordcloud ships no type information, so pyright cannot check an import of
    # it; looking the class up at run time and describing the used part by the
    # protocols above keeps the rest of the code checked. It is also imported
    # only when a picture is drawn.
    module = importlib.import_module("wordcloud")
    make_cloud = cast("Callable[..., _WordCloud]", module.WordCloud)
    cloud = make_cloud(
        width=WIDTH,
        height=HEIGHT,
        background_color=BACKGROUND_COLOR,
        font_path=str(FONT_PATH),
        max_words=TOP_WORDS,
        colormap=COLORMAP,
        random_state=RANDOM_STATE,
    )
    cloud.generate_from_frequencies(frequencies)
    buffer = io.BytesIO()
    cloud.to_image().save(buffer, "PNG")
    return buffer.getvalue()
