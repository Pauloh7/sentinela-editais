"""Summarizes a run for GitHub Actions and fails when some city did not come out certain.

Usage: ``python scripts/check_verdicts.py data/runs/<timestamp>/result.json``.

Prints the verdict and the PNCP status of each city. A city with ``error`` or ``suspicious`` becomes an Actions error
annotation and makes the script exit with 1, so that the scheduled run turns red and GitHub sends a notification. A
PNCP failure is only a warning, because the PNCP is not part of the collection verdict, until
``PNCP_FAILURE_LIMIT`` runs in a row on the same city: from then on it is an error, so that the failure does not go
unnoticed.

With the ``GITHUB_STEP_SUMMARY`` variable (which Actions sets), it also writes a table to the run summary.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinela.changes import summary as changes_summary
from sentinela.panel import pncp_status
from sentinela.pncp_store import cost_text

PASSING = ("ok", "confirmed_empty")
PNCP_FAILURE_LIMIT = 3
"""Runs in a row with the PNCP failing on a city from which the failure turns the run red."""


def _cell(value: Any) -> str:
    """Escapes a value for a Markdown table cell.

    Args:
        value: Any value; ``None`` becomes an em dash.

    Returns:
        The text, without line breaks and with ``|`` escaped.
    """
    return "—" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def summary_table(run: dict[str, Any]) -> str:
    """Markdown table with each city: verdict, totals, PNCP, PNCP cost and changes.

    Args:
        run: Contents of ``result.json``.

    Returns:
        The Markdown, with a heading.
    """
    queried = run.get("pncp_window") is not None
    lines = [
        f"## Collection {run['run']}",
        "",
        "| City | Verdict | Total on the portal | Extracted | PNCP | PNCP queries | Changes |",
        "|---|---|--:|--:|---|---|---|",
    ]
    for city in run["cities"]:
        pncp = pncp_status(city.get("pncp"), queried)
        streak = city.get("pncp_failure_streak") or 0
        if streak > 1:
            pncp += f" ({streak} runs in a row)"
        cost = cost_text(city.get("pncp_queries")) if city.get("pncp") is not None else None
        changes = changes_summary(city["changes"]) if city.get("changes") else None
        cells = (
            city["city"],
            city["verdict"],
            city.get("reported_total"),
            city.get("extracted_count"),
            pncp,
            cost,
            changes,
        )
        lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    return "\n".join(lines) + "\n"


def main(file_path: Path) -> None:
    """Prints the summary, writes the table to the Actions summary and exits with 1 if something needs attention.

    Args:
        file_path: ``result.json`` file of the run.
    """
    run = json.loads(file_path.read_text(encoding="utf-8"))
    queried = run.get("pncp_window") is not None
    uncertain = stalled_pncp = 0
    for city in run["cities"]:
        name, verdict = city["city"], city["verdict"]
        status = pncp_status(city.get("pncp"), queried)
        print(f"{name}: {verdict}; PNCP: {status}")
        if verdict not in PASSING:
            uncertain += 1
            rules = sorted({f["rule"] for f in city["findings"] if f["severity"] != "ok"})
            print(f"::error title={name}::verdict {verdict} (rules: {', '.join(rules) or 'none'})")
        streak = city.get("pncp_failure_streak") or 0
        if streak >= PNCP_FAILURE_LIMIT:
            stalled_pncp += 1
            print(f"::error title={name}::PNCP failed in {streak} runs in a row ({status})")
        elif queried and city.get("pncp") is not None and city["pncp"]["failures"]:
            print(f"::warning title={name}::PNCP {status}")
    actions_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if actions_summary:
        with open(actions_summary, "a", encoding="utf-8") as output:
            output.write(summary_table(run))
    total = len(run["cities"])
    print(f"{total - uncertain} of {total} cities came out certain")
    if stalled_pncp:
        print(
            f"{stalled_pncp} {'city' if stalled_pncp == 1 else 'cities'} with the PNCP failing for "
            f"{PNCP_FAILURE_LIMIT} runs or more"
        )
    sys.exit(1 if uncertain or stalled_pncp else 0)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
