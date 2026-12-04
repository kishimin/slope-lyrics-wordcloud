"""Small tests of the name a cached song is stored under."""

from __future__ import annotations

import pytest

from slope_lyrics_wordcloud.core import cache_key

pytestmark = pytest.mark.small

CREDIT = "日向坂46"
# The SHA-256 of "日向坂46", a NUL and "ダミー曲一": the key of the design.
DESIGN_KEY = "c6c3c16eaab9bd3dfc5af1d19bb2018f538dc55244f0949b830373a64d50ed9d"


def test_the_cache_key_is_the_sha256_of_credit_nul_and_name() -> None:
    """The key is the lower-case hex SHA-256 of credit, a NUL and name in UTF-8."""
    assert cache_key(CREDIT, "ダミー曲一") == DESIGN_KEY
