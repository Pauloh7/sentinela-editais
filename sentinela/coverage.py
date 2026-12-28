"""How much of what a city hall sent to the PNCP its own portal lists: a Markdown report from one ``result.json``.

The cross-check of each city classifies every PNCP purchase of the window as found on the portal (by the strong key,
by a looser pattern, or by the process only), without a usable key, or not found. This module adds them up per city
and, for the purchases not found, per procurement family and per system that sent them to the PNCP. Not found on the
portal does not mean not published: the system column says where the city hall did publish it.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sentinela.models import Verdict
from sentinela.pncp_match import COMPETITIVE_PREFIXES, method_family
from sentinela.portals import portal_of

HEADER = ("city", "portal", "verdict", "notices", "PNCP purchases", "found", "no key", "not found", "competitive")
"""Columns of the per-city table; ``found`` adds the three ways of matching, ``competitive`` counts the purchases not
found that require a published notice (*pregão*, *concorrência*...)."""


PROVEN = (Verdict.OK, Verdict.CONFIRMED_EMPTY)
"""Verdicts of a complete collection. After any other, a purchase not found may be a notice that was not read."""


def _left_out(city: dict[str, Any]) -> str | None:
    """Why a city cannot be counted, or ``None`` if it can."""
    if city["verdict"] not in PROVEN:
        return f"the collection ended `{city['verdict']}`"
    check = city.get("pncp")
    if not check:
        return "no cross-check with the PNCP"
    if check["failures"]:
        return f"the PNCP query failed: {'; '.join(check['failures'])}"
    return None


def _competitive(purchase: dict[str, Any]) -> bool:
    """Whether a PNCP purchase is of a procurement method that requires a published notice."""
    return str(purchase["method"]).startswith(COMPETITIVE_PREFIXES)


def city_rows(result: dict[str, Any]) -> list[list[Any]]:
    """One row per city with a cross-check, in the order of the result, plus the total.

    Args:
        result: A ``result.json``.

    Returns:
        The rows, with the cells of ``HEADER``. Cities whose collection was not proven complete, or without a
        cross-check (no CNPJ, PNCP not queried or failed), are left out; ``report`` names them.
    """
    rows: list[list[Any]] = []
    total = Counter[str]()
    for city in result["cities"]:
        if _left_out(city):
            continue
        check = city["pncp"]
        found = len(check["matched"]) + len(check["loosely_matched"]) + len(check["process_only"])
        missing = check["missing"]
        competitive = sum(1 for p in missing if _competitive(p))
        counts = {
            "notices": city["extracted_count"],
            "purchases": check["purchases"],
            "found": found,
            "keyless": len(check["keyless"]),
            "missing": len(missing),
            "competitive": competitive,
        }
        total.update(counts)
        rows.append([city["city"], portal_of(city), city["verdict"], *counts.values()])
    keys = ("notices", "purchases", "found", "keyless", "missing", "competitive")
    rows.append(["**total**", "", "", *(total[k] for k in keys)])
    return rows


def missing_by(result: dict[str, Any], key: str) -> Counter[tuple[str, str]]:
    """The purchases not found on the portal, counted by procurement family or by sending system.

    Args:
        result: A ``result.json``.
        key: ``"family"`` (family of the procurement method, and whether it is competitive) or ``"system"`` (city and
            the system that sent the purchase to the PNCP, competitive only).

    Returns:
        The counts.
    """
    counts: Counter[tuple[str, str]] = Counter()
    for city in result["cities"]:
        if _left_out(city):
            continue
        for purchase in city["pncp"]["missing"]:
            if key == "family":
                kind = "competitive" if _competitive(purchase) else "direct"
                counts[(method_family(purchase["method"]), kind)] += 1
            elif _competitive(purchase):
                counts[(city["city"], purchase.get("system") or "?")] += 1
    return counts


def _table(header: tuple[str, ...], rows: list[list[Any]]) -> list[str]:
    """A Markdown table."""
    return [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
        *("| " + " | ".join(str(cell) for cell in row) + " |" for row in rows),
    ]


def report(result: dict[str, Any]) -> str:
    """The whole report.

    Args:
        result: A ``result.json``.

    Returns:
        Markdown: the per-city table, the cities left out and why, the purchases not found by family and the
        competitive ones by sending system.
    """
    lines = [f"Run `{result['run']}`, PNCP window {result.get('pncp_window')}.", ""]
    lines += _table(HEADER, city_rows(result))
    left_out = [f"- {city['city']}: {why}" for city in result["cities"] if (why := _left_out(city))]
    if left_out:
        lines += ["", f"Left out of every count, {len(left_out)} of {len(result['cities'])} cities:", "", *left_out]
    family = missing_by(result, "family")
    lines += ["", "Not found on the portal, by procurement family:", ""]
    lines += _table(("family", "kind", "purchases"), [[f, k, n] for (f, k), n in family.most_common()])
    system = missing_by(result, "system")
    lines += ["", "Competitive purchases not found on the portal, by the system that sent them to the PNCP:", ""]
    lines += _table(("city", "system", "purchases"), [[c, s, n] for (c, s), n in system.most_common()])
    return "\n".join(lines)
