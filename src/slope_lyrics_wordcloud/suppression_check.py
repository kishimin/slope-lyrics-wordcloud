"""Find suppression comments that do not state a reason.

A suppression comment (`# noqa`, `# type: ignore` or `# pyright: ignore`) must
be followed on the same line by `# <reason>`.
"""

import io
import re
import tokenize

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
