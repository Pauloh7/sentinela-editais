"""Checks that the table received on standard input appears, identical and whole, in a Markdown file.

Usage: ``python scripts/mutation_table.py | python scripts/check_table.py docs/mutation-testing.md``. Exits with an
error when the file does not contain the table the script generates today, so that the published table does not fall
behind the tests.
"""

from __future__ import annotations

import sys
from pathlib import Path


def main(readme: Path) -> None:
    """Compares the table on standard input with the file.

    Args:
        readme: Markdown file that must contain the table.
    """
    table = sys.stdin.read().replace("\r\n", "\n").strip()
    text = readme.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not table:
        sys.exit("empty table on input")
    if table not in text:
        sys.exit(f"{readme}: the table does not match the script's output")
    print(f"{readme}: table matches ({len(table.splitlines())} lines)")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
