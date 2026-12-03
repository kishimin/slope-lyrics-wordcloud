"""Checks that an error shows nothing of the dummy lyrics that caused it."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

# Where the standard library keeps the text or bytes that an error is about:
# json.JSONDecodeError.doc, UnicodeError.object, SyntaxError-like .msg and
# http.client.IncompleteRead.partial.
CARRIER_ATTRIBUTES = ("doc", "object", "msg", "partial")


def visible_chain(error: BaseException) -> Iterator[BaseException]:
    """Yield the error and the causes a printed traceback shows after it."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        if current.__cause__ is not None:
            current = current.__cause__
        elif current.__suppress_context__:
            current = None
        else:
            current = current.__context__


def _holds(value: object, marker: str) -> bool:
    """Tell whether the text or the bytes contain the marker."""
    if isinstance(value, bytes):
        return marker.encode() in value
    return marker in str(value)


def assert_raised_from_none_without_the_marker(
    error: BaseException,
    marker: str,
) -> None:
    """Assert that the error hides what it was raised in reply to.

    `raise ... from None` leaves no cause and suppresses the context, so the
    original error, which may hold the lyrics, is not printed. The walk then
    checks that nothing a traceback would still show carries the marker.
    """
    assert error.__cause__ is None
    assert error.__suppress_context__
    for link in visible_chain(error):
        assert marker not in str(link)
        assert not _holds(link.args, marker)
        for name in CARRIER_ATTRIBUTES:
            assert not _holds(getattr(link, name, ""), marker)
