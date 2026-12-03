"""Fetch lyrics into the local cache and clear it again.

Run as `python -m slope_lyrics_wordcloud.lyrics fetch --song TITLE CREDIT` or
`python -m slope_lyrics_wordcloud.lyrics clear-cache`.
"""

from __future__ import annotations

import sys

EXIT_FAILURE = 1


def main(argv: list[str] | None = None) -> int:
    """Run the command and return its exit code."""
    del argv
    sys.stderr.write("error: the lyrics command is not implemented yet\n")
    return EXIT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
