"""PNCP records of a run: download them, store them next to the portal pages, and cross-check from the file.

The records are stored exactly as the API returned them, with what the queries cost, so that ``reverify`` can redo
the cross-check without the network.
"""

from __future__ import annotations

import gzip
import json
import logging
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sentinela.models import TIMEZONE, Notice
from sentinela.panel import pncp_status
from sentinela.pncp import (
    Usage,
    agency_records,
    cross_check_purchases,
    purchases_from_records,
)

PNCP_FILE = "pncp.json.gz"
"""Name of the file with the PNCP records, inside the folder of the city in the run."""

log = logging.getLogger(__name__)


def write_records(
    path: Path, cnpj: str, start: date, end: date, usage: Usage, failures: list[str], records: list[dict[str, Any]]
) -> None:
    """Write the PNCP records of one agency, compressed, with the window and what the queries cost.

    Args:
        path: Where to write.
        cnpj: CNPJ of the agency.
        start: First day of the window.
        end: Last day of the window.
        usage: Requests, retries and seconds spent on the queries.
        failures: Queries that failed; a city with failures is shown as a PNCP failure, never as zero purchases.
        records: Records as the API returned them.
    """
    content = {
        "cnpj": cnpj,
        "window": [start.isoformat(), end.isoformat()],
        "downloaded_at": datetime.now(TIMEZONE).isoformat(timespec="seconds"),
        "queries": asdict(usage),
        "failures": failures,
        "records": records,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(content, ensure_ascii=False).encode("utf-8")))


def read_records(path: Path) -> dict[str, Any]:
    """Read a file written by ``write_records``.

    Args:
        path: The file.

    Returns:
        Its content.
    """
    content: dict[str, Any] = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    return content


def download_agency(cnpj: str, start: date, end: date, path: Path) -> None:
    """Download the PNCP records of one agency and store them as the API returned them, with the cost of the queries.

    An unexpected exception becomes a failure written to the file, so the city shows up as a PNCP failure and not as
    zero purchases, without bringing down the run.

    Args:
        cnpj: CNPJ of the city hall.
        start: First day of the window.
        end: Last day of the window.
        path: Where to write (compressed JSON).
    """
    usage = Usage()
    try:
        records, failures = agency_records(cnpj, start, end, usage=usage)
    except Exception as error:
        log.exception("unexpected PNCP failure", extra={"cnpj": cnpj})
        records, failures = [], [f"unexpected PNCP failure: {type(error).__name__}: {error}"]
    write_records(path, cnpj, start, end, usage, failures, records)


def read_queries(path: Path) -> dict[str, Any] | None:
    """Read what the queries of one agency to the PNCP cost.

    Args:
        path: PNCP records written by ``write_records``.

    Returns:
        The serialized ``Usage``, or ``None`` for a file from before usage was measured.
    """
    queries: dict[str, Any] | None = read_records(path).get("queries")
    return queries


def cost_text(queries: dict[str, Any] | None) -> str:
    """Summarize, for the log and the Actions summary, what the queries of one agency to the PNCP cost.

    Args:
        queries: Serialized ``Usage``, or ``None``.

    Returns:
        Requests, retries by reason and seconds; ``not measured`` when there is no measurement.
    """
    if queries is None:
        return "not measured"
    retries = ", ".join(f"{reason}: {quantity}" for reason, quantity in sorted(queries["retries"].items()))
    return f"{queries['requests']} requests in {queries['seconds']:.0f} s, retries: {retries or 'none'}"


def failure_streak(cross_check: dict[str, Any] | None, queried: bool, previous_count: int) -> int:
    """How many runs in a row, up to this one, the PNCP failed for the city.

    Args:
        cross_check: The ``pncp`` block of this run, or ``None``.
        queried: Whether this run queried the PNCP for the city.
        previous_count: The same counter in the previous run.

    Returns:
        ``previous_count + 1`` if it failed, ``0`` if it succeeded, ``previous_count`` if the PNCP was not queried.
    """
    if not queried or cross_check is None:
        return previous_count
    return previous_count + 1 if cross_check["failures"] else 0


def cross_check(notices: list[Notice], path: Path) -> dict[str, Any]:
    """Cross-check the notices against the stored PNCP records.

    Args:
        notices: Notices of the city.
        path: PNCP records written by ``write_records``.

    Returns:
        The serialized cross-check.
    """
    content = read_records(path)
    purchases, failures = purchases_from_records(content["cnpj"], content["records"])
    result = cross_check_purchases(notices, purchases, tuple(content["window"]))
    result.failures = content["failures"] + failures
    return asdict(result)


def report_lines(cross_check: dict[str, Any] | None, queried: bool) -> list[str]:
    """Lines of the log with the PNCP status of a city and, if there was a failure, the first one.

    Args:
        cross_check: The ``pncp`` block of the city's result, or ``None``.
        queried: Whether the run queried the PNCP.

    Returns:
        The lines, indented under the line of the city.
    """
    lines = [f"    PNCP: {pncp_status(cross_check, queried)}"]
    if queried and cross_check is not None and cross_check["failures"]:
        lines.append(f"      first failure: {cross_check['failures'][0][:160]}")
    return lines
