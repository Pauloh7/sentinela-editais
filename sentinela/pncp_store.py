"""PNCP records of a run: download them, store them next to the portal pages, and cross-check from the file.

The records are stored exactly as the API returned them, with what the queries cost, so that ``reverify`` can redo
the cross-check without the network.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sentinela.models import TIMEZONE, Notice
from sentinela.pncp import Usage, agency_records
from sentinela.pncp_match import CrossCheck, Purchase, cross_check_purchases, purchases_from_records

Matcher = Callable[[list[Notice], list[Purchase], tuple[str, str]], CrossCheck]
"""How a portal matches PNCP purchases to its notices (``pncp_match.cross_check_purchases`` for Instar)."""

PNCP_FILE = "pncp.json.gz"
"""Name of the file with the PNCP records, inside the folder of the city in the run."""

log = logging.getLogger(__name__)


def write_records(
    path: Path,
    cnpj: str,
    start: date,
    end: date,
    usage: Usage,
    failures: list[str],
    records: list[dict[str, Any]],
    scope: str | None = None,
    shared_by: int = 1,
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
        scope: What was queried (``CNPJ ...``, ``state SP`` or ``kept records``); by default the CNPJ.
        shared_by: How many cities the same queries served, so the cost of a run counts them once.
    """
    content = {
        "cnpj": cnpj,
        "window": [start.isoformat(), end.isoformat()],
        "downloaded_at": datetime.now(TIMEZONE).isoformat(timespec="seconds"),
        "queries": {**asdict(usage), "scope": scope or f"CNPJ {cnpj}", "shared_by": shared_by},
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
    if queries.get("scope") == "kept records":
        return "no request: the kept records already reach the end of the window"
    retries = ", ".join(f"{reason}: {quantity}" for reason, quantity in sorted(queries["retries"].items()))
    text = f"{queries['requests']} requests in {queries['seconds']:.0f} s, retries: {retries or 'none'}"
    if queries.get("shared_by", 1) > 1:
        text += f" ({queries['scope']}, shared by {queries['shared_by']} cities)"
    return text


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


def cross_check(notices: list[Notice], path: Path, match: Matcher = cross_check_purchases) -> dict[str, Any]:
    """Cross-check the notices against the stored PNCP records.

    Args:
        notices: Notices of the city.
        path: PNCP records written by ``write_records``.
        match: How purchases are matched to notices on the city's portal.

    Returns:
        The serialized cross-check.
    """
    content = read_records(path)
    purchases, failures = purchases_from_records(content["cnpj"], content["records"])
    result = match(notices, purchases, tuple(content["window"]))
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


def distinct_queries(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cost blocks of a run with each set of queries once, even when it served several cities.

    Args:
        blocks: The ``pncp_queries`` of the cities (``None`` entries are skipped).

    Returns:
        One block per scope; blocks from before the scope was recorded are each their own scope.
    """
    seen: dict[str, dict[str, Any]] = {}
    for index, block in enumerate(blocks):
        if block:
            seen.setdefault(str(block.get("scope", index)), block)
    return list(seen.values())


def _loose(matched: list[list[Any]]) -> list[tuple[int, str]]:
    """Counts the purchases matched without the strong key, by pattern.

    Args:
        matched: Items ``[control_number, portal_id, pattern]``.

    Returns:
        (quantity, description) pairs, one per pattern present.
    """
    count = Counter(item[2] for item in matched)
    return [(quantity, f"matched by a looser key ({pattern})") for pattern, quantity in sorted(count.items())]


def cross_check_summary(cross_check: dict[str, Any]) -> list[str]:
    """Describes each group of the cross-check with the PNCP; the numbers add up to the total of purchases.

    Args:
        cross_check: The ``pncp`` block of a city's result.

    Returns:
        Short phrases in the form ``group: quantity``, one per non-empty group, starting with the total.
    """
    missing = len(cross_check["missing"])
    competitive = cross_check["missing_competitive"]
    groups = [
        (len(cross_check["matched"]), f"matched by {cross_check.get('key') or 'number and process'}"),
        *_loose(cross_check.get("loosely_matched", [])),
        (len(cross_check["process_only"]), "same process, another number on the portal"),
        (len(cross_check["keyless"]), "no key to match"),
        (competitive, "not found, competitive (pregão, concorrência…)"),
        (missing - competitive, "not found, direct awards (dispensa, inexigibilidade…)"),
    ]
    return [f"purchases: {cross_check['purchases']}"] + [f"{text}: {quantity}" for quantity, text in groups if quantity]


def source_systems(purchases: list[dict[str, Any]]) -> str:
    """Counts the systems that sent the purchases to the PNCP, from most to least frequent.

    When the competitive procurements are not on the portal, the source system tells where the city hall publishes
    them.

    Args:
        purchases: Purchases of the result's ``pncp`` block.

    Returns:
        ``"System A (3), System B (1)"``; purchases without a system (older results) count as "not reported".
    """
    count = Counter(c.get("system") or "not reported" for c in purchases)
    ranked = sorted(count.items(), key=lambda i: (-i[1], i[0]))
    return ", ".join(f"{system} ({quantity})" for system, quantity in ranked)


def pncp_status(cross_check: dict[str, Any] | None, queried: bool) -> str:
    """Sums up in one line a city's cross-check with the PNCP.

    One failed query is enough for the summary to say "failed": with any failure the purchase count is incomplete
    and is not shown, so that zero purchases is never read as "the PNCP has nothing".

    Args:
        cross_check: The ``pncp`` block of the city's result, or ``None`` when the PNCP was not queried for it.
        queried: Whether the run queried the PNCP (``False`` when the collection ran with ``--no-pncp``).

    Returns:
        The summary: not queried (and why), failed (with the number of queries) or the cross-check groups.
    """
    if not queried:
        return "not queried (collected with --no-pncp)"
    if cross_check is None:
        return "not queried (no CNPJ)"
    failures = len(cross_check["failures"])
    if failures:
        return f"failed ({failures} quer{'ies' if failures > 1 else 'y'})"
    return "; ".join(cross_check_summary(cross_check))
