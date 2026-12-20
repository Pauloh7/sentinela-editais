"""Prints, in Markdown, the summary of a stored run.

Usage: ``python scripts/run_table.py data/runs/<timestamp>/result.json [--pt]``. Prints the table of cities and then
the findings and the competitive PNCP purchases missing from the portal. With ``--pt``, only the table comes out, in
Portuguese, as in docs/run-2026-12-19.pt-BR.md; the findings are left out because each detail is free text.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import translation  # noqa: E402

from sentinela.panel import pncp_status  # noqa: E402
from sentinela.pncp import COMPETITIVE_PREFIXES  # noqa: E402


def _pair(pair: list[int] | None) -> str:
    """Formats ``[number, year]`` as ``number/year``.

    Args:
        pair: Pair stored in the JSON, or ``None``.

    Returns:
        The text, or a dash when there is no pair.
    """
    return "—" if not pair else f"{pair[0]}/{pair[1]}"


def _pncp(cross_check: dict[str, Any] | None, queried: bool, in_portuguese: bool) -> str:
    """Summarizes a city's PNCP cross-check, with the same text as the panel.

    Args:
        cross_check: ``pncp`` block of the result, or ``None``.
        queried: Whether the run queried the PNCP.
        in_portuguese: Translates the text (``scripts/translation.py``).

    Returns:
        Short text for the table cell.
    """
    status = pncp_status(cross_check, queried)
    return translation.pncp_status(status) if in_portuguese else status


def main(file_path: Path, in_portuguese: bool) -> None:
    """Prints the table of cities and, in English, the list of findings.

    Args:
        file_path: ``result.json`` of the run.
        in_portuguese: Prints only the table, in Portuguese.
    """
    run = json.loads(file_path.read_text(encoding="utf-8"))
    queried = run.get("pncp_window") is not None
    if in_portuguese:
        print("| Cidade | Veredito | Total no portal | Extraídos | PNCP (60 dias) |")
    else:
        print("| City | Verdict | Total on the portal | Extracted | PNCP (60 days) |")
    print("|---|---|---|---|---|")
    for city in run["cities"]:
        print(
            f"| {city['city']} | `{city['verdict']}` | {city['reported_total']} | "
            f"{city['extracted_count']} | {_pncp(city.get('pncp'), queried, in_portuguese)} |"
        )
    if in_portuguese:
        return
    print()
    for city in run["cities"]:
        for finding in city["findings"]:
            print(f"- **{city['city']}** ({finding['severity']}, {finding['rule']}): {finding['detail']}")
        cross_check = city.get("pncp") or {}
        for purchase in cross_check.get("missing", []):
            if purchase["method"].startswith(COMPETITIVE_PREFIXES):
                print(
                    f"- **{city['city']}** (PNCP): {purchase['method']} {_pair(purchase['number'])}, "
                    f"process {purchase.get('process_text') or _pair(purchase['process'])}, "
                    f"published on {purchase['published_on'][:10]}, "
                    f"not in the portal's listing"
                )


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--pt" in sys.argv[2:])
