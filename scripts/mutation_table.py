"""Prints, in Markdown, which rules caught each mutation of the tests.

Usage: ``python scripts/mutation_table.py [--pt]`` from the project root. With ``--pt``, the table comes out in
Portuguese, as in docs/mutation-testing.pt-BR.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]

import translation  # noqa: E402
from conftest import as_single_page, read_fixture, read_fixture_bytes, verify_single_page  # noqa: E402
from sentinela.instar import StructureError  # noqa: E402
from sentinela.models import Verdict  # noqa: E402
from test_mutation import PAGE_MUTATIONS, EMPTY_MUTATIONS, _empty  # noqa: E402


def _rules(html: str, csv: bytes | None) -> tuple[str, str]:
    """Runs the verification and summarizes the result.

    Args:
        html: Mutated page.
        csv: Mutated CSV, or ``None``.

    Returns:
        The verdict and the rules that caught it, separated by commas.
    """
    try:
        result = verify_single_page(html, csv)
    except StructureError as error:
        return Verdict.ERROR.value, f"structure ({error})"
    rules = sorted({f.rule for f in result.findings if f.severity != Verdict.OK})
    return result.verdict.value, ", ".join(rules)


def main(in_portuguese: bool) -> None:
    """Prints the table.

    Args:
        in_portuguese: Translates the header, the mutation names and the rules (``scripts/translation.py``).
    """
    page = as_single_page(read_fixture("andradina_p1.html"))
    csv = read_fixture_bytes("andradina_p1.csv")
    header = csv.splitlines(keepends=True)[0]
    cases = [(name, _rules(*mutation(page, csv)), False) for name, mutation in PAGE_MUTATIONS.items()]
    cases += [(name, _rules(mutation(_empty()), header), True) for name, mutation in EMPTY_MUTATIONS.items()]
    if in_portuguese:
        print("| Mutação | Veredito | Regras que acusaram |")
    else:
        print("| Mutation | Verdict | Rules that caught it |")
    print("|---|---|---|")
    for name, (verdict, rules), empty_page in cases:
        if in_portuguese:
            name = ("página vazia: " if empty_page else "") + translation.MUTATIONS[name]
            rules = ", ".join(translation.rule(r) for r in rules.split(", "))
        elif empty_page:
            name = f"empty page: {name}"
        print(f"| {name} | {verdict} | {rules} |")


if __name__ == "__main__":
    main("--pt" in sys.argv[1:])
