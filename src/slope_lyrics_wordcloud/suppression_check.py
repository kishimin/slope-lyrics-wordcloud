"""Find suppression comments that do not state a reason.

A suppression comment (`# noqa`, `# type: ignore` or `# pyright: ignore`) must
be followed on the same line by `# <reason>`.
"""

from __future__ import annotations

import io
import re
import sys
import tokenize
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

SUPPRESSION = re.compile(
    r"#\s*(?:noqa|type:\s*ignore|pyright:\s*ignore)\b",
    re.IGNORECASE,
)
REASON = re.compile(r"#\s*\S")


def find_unreasoned_suppressions(source: str) -> list[int]:
    """Return the line numbers of suppression comments without a reason."""
    lines: list[int] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        suppression = SUPPRESSION.search(token.string)
        if suppression is None:
            continue
        if REASON.search(token.string, suppression.end()) is None:
            lines.append(token.start[0])
    return lines


def _python_files(arguments: Sequence[str]) -> Iterator[Path]:
    """Yield the given files and the Python files inside the given directories."""
    for argument in arguments:
        path = Path(argument)
        if path.is_dir():
            yield from sorted(path.rglob("*.py"))
        else:
            yield path


def main(arguments: Sequence[str]) -> int:
    """Check the given files and directories and return the exit code."""
    failed = False
    for path in _python_files(arguments):
        source = path.read_text(encoding="utf-8")
        for line in find_unreasoned_suppressions(source):
            sys.stderr.write(
                f"{path}:{line}: suppression comment without a `# <reason>`\n",
            )
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
