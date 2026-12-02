"""Find suppression comments that do not state a reason.

A suppression comment switches a check off: `# noqa`, `# type: ignore`,
`# pyright: ignore`, the file-level `# ruff: noqa` and `# flake8: noqa`, and the
pyright directives that lower the strictness of a file. It must be followed on
the same line by `# <reason>`: a hash, a space and text that is not itself a
suppression.

Without arguments the check covers every Python file below the working
directory, so that a new top-level directory or a root-level file cannot hide a
suppression. Virtual environments and hidden or cache directories are skipped.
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

_DIRECTIVES = (
    r"noqa",
    r"(?:ruff|flake8):\s*noqa",
    r"type:\s*ignore",
    # `strict` and `=true` raise the strictness, so they are not listed.
    r"pyright:[^#]*?\b(?:ignore|basic|standard|off"
    r"|report\w+\s*=\s*(?:false|none|information|warning))",
)
SUPPRESSION = re.compile(r"#\s*(?:" + "|".join(_DIRECTIVES) + r")\b", re.IGNORECASE)
# A reason opens with one `#` (not `##`), a space and some text.
REASON = re.compile(r"(?<!#)# +(?=\S)")
SKIPPED_DIRECTORY_NAMES = frozenset({"__pycache__", "node_modules"})


def _has_reason(comment: str, start: int) -> bool:
    """Whether the comment states a reason after the suppression ending at `start`."""
    reason = REASON.search(comment, start)
    return reason is not None and SUPPRESSION.match(comment, reason.start()) is None


def find_unreasoned_suppressions(source: str) -> list[int]:
    """Return the line numbers of suppression comments without a reason."""
    lines: list[int] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        suppression = SUPPRESSION.search(token.string)
        if suppression is None:
            continue
        if not _has_reason(token.string, suppression.end()):
            lines.append(token.start[0])
    return lines


def _is_skipped(directory: Path) -> bool:
    """Whether the directory holds no code of the project."""
    return (
        directory.name.startswith(".")
        or directory.name in SKIPPED_DIRECTORY_NAMES
        or (directory / "pyvenv.cfg").is_file()
    )


def _project_files(root: Path) -> Iterator[Path]:
    """Yield every Python file below the root except those in skipped directories."""
    for directory, names, files in root.walk():
        names[:] = sorted(name for name in names if not _is_skipped(directory / name))
        for name in sorted(files):
            if name.endswith(".py"):
                yield directory / name


def _python_files(arguments: Sequence[str]) -> Iterator[Path]:
    """Yield the given files and the Python files inside the given directories."""
    if not arguments:
        yield from _project_files(Path())
        return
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
