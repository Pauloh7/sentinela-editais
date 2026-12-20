"""Cost of the runs over time, from the ``metrics`` block that each ``result.json`` carries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sentinela.pncp_store import distinct_queries

COLUMNS = ("run", "cities", "minutes", "portal requests", "PNCP requests", "PNCP retries", "verdicts")
"""Columns of the table, in order."""


def run_history(data_dir: Path) -> list[dict[str, Any]]:
    """One line per run with what it cost and how the cities came out.

    Runs from before the metrics were written have only the PNCP requests (measured per city since 2026-12-20) and
    no duration; those cells stay empty instead of being estimated.

    Args:
        data_dir: The ``data`` folder.

    Returns:
        The lines, from the oldest run to the newest.
    """
    lines = []
    for path in sorted((data_dir / "runs").glob("*/result.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        metrics = data.get("metrics") or {}
        cities = data["cities"]
        queries = distinct_queries([c.get("pncp_queries") or {} for c in cities])
        verdicts: dict[str, int] = {}
        for city in cities:
            verdicts[city["verdict"]] = verdicts.get(city["verdict"], 0) + 1
        lines.append(
            {
                "run": data["run"],
                "cities": len(cities),
                "minutes": round(metrics["seconds"] / 60, 1) if "seconds" in metrics else None,
                "portal requests": metrics.get("portal_requests"),
                "PNCP requests": sum(q["requests"] for q in queries) if queries else None,
                "PNCP retries": sum(sum(q["retries"].values()) for q in queries) if queries else None,
                "verdicts": ", ".join(f"{v} {k}" for k, v in sorted(verdicts.items())),
            }
        )
    return lines


def markdown_table(lines: list[dict[str, Any]]) -> str:
    """Render the history as a Markdown table.

    Args:
        lines: Output of ``run_history``.

    Returns:
        The table, with a header; an empty cell is a value that was not measured.
    """
    rows = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    for line in lines:
        rows.append("| " + " | ".join("" if line[c] is None else str(line[c]) for c in COLUMNS) + " |")
    return "\n".join(rows)
