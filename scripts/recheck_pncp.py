"""Applies the current PNCP cross-check to a run already published, without the network, and prints its coverage.

Usage: ``python scripts/recheck_pncp.py <data> <timestamp> [--measure]``, where ``<data>`` is a checkout of the
``dados`` branch at the commit of that run: the notices and the PNCP records there are the ones the run used. With
``--measure`` it prints how often the subject pattern agrees with the purchases matched by both numbers, instead of the
coverage.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinela.changes import city_file
from sentinela.coverage import report
from sentinela.models import Notice
from sentinela.pncp_match import InstarNotices, Purchase, match_by_subject, purchases_from_records
from sentinela.portals import PORTALS, portal_of

_NOTICE_FIELDS = {field.name for field in fields(Notice)}


def _json_lines(path: Path) -> list[dict[str, Any]]:
    """Read a JSON Lines file; a file that does not exist has no lines."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def read_city(data: Path, city: dict[str, Any], window: list[str]) -> tuple[list[Notice], list[Purchase]]:
    """Read the notices of a city and its PNCP purchases published in the window.

    Args:
        data: A checkout of the ``dados`` branch.
        city: The city, from ``cities.yaml``.
        window: First and last day.

    Returns:
        The notices and the purchases.
    """
    notices = [
        Notice(**{key: value for key, value in line.items() if key in _NOTICE_FIELDS})
        for line in _json_lines(city_file(data, city["name"]))
    ]
    records = [
        record
        for record in _json_lines(data / "pncp" / f"{city['cnpj']}.jsonl")
        if window[0] <= record["dataPublicacaoPncp"][:10] <= window[1]
    ]
    return notices, purchases_from_records(city["cnpj"], records)[0]


def recheck(data: Path, result: dict[str, Any], cities: list[dict[str, Any]]) -> dict[str, Any]:
    """Replace the cross-check of each city by the one the current rules give.

    Args:
        data: A checkout of the ``dados`` branch, with ``notices/`` and ``pncp/`` as the run left them.
        result: The run's ``result.json``; it is changed in place.
        cities: The cities of ``cities.yaml``.

    Returns:
        The same ``result``.

    Raises:
        ValueError: If the folder does not have the notices or the purchases the run counted.
    """
    by_name = {city["name"]: city for city in cities}
    for block in result["cities"]:
        old = block.get("pncp")
        if not old or old["failures"]:
            continue
        city = by_name[block["city"]]
        notices, purchases = read_city(data, city, old["window"])
        if (len(notices), len(purchases)) != (block["extracted_count"], old["purchases"]):
            raise ValueError(
                f"{city['name']}: {len(notices)} notices and {len(purchases)} purchases in {data}, but the run had "
                f"{block['extracted_count']} and {old['purchases']}; is it the commit of that run?"
            )
        block["pncp"] = asdict(PORTALS[portal_of(city)].match(notices, purchases, tuple(old["window"])))
    return result


def measure(data: Path, result: dict[str, Any], cities: list[dict[str, Any]]) -> dict[str, int]:
    """Test the subject pattern where the answer is known: the purchases matched by both numbers.

    Args:
        data: A checkout of the ``dados`` branch.
        result: The result as ``recheck`` returns it.
        cities: The cities of ``cities.yaml``.

    Returns:
        How many of those purchases the pattern sends to the same procurement, to another, to more than one and to
        none; then the tries of each purchase in every other Instar city, where any match is wrong, and the matches.
    """
    by_name = {city["name"]: city for city in cities}
    counts = Counter[str](same=0, other=0, ambiguous=0, none=0)
    read: dict[str, tuple[InstarNotices, list[Purchase]]] = {}
    for block in result["cities"]:
        city = by_name[block["city"]]
        check = block.get("pncp")
        if not check or portal_of(city) != "instar":
            continue
        notices, purchases = read_city(data, city, check["window"])
        index = InstarNotices(notices)
        read[city["name"]] = (index, purchases)
        both = ("process without the year", "numbers swapped")
        known = dict(check["matched"]) | {c: i for c, i, pattern in check["loosely_matched"] if pattern in both}
        for purchase in purchases:
            if purchase.control_number not in known:
                continue
            found = {_procurement(index, n.portal_id) for n in match_by_subject(purchase, index)}
            right = _procurement(index, known[purchase.control_number])
            outcome = "none" if not found else "ambiguous" if len(found) > 1 else "same" if right in found else "other"
            counts[outcome] += 1
    for name, (_, purchases) in read.items():
        for other, (index, _) in read.items():
            if other != name and index.notices:
                counts["tries in other cities"] += len(purchases)
                counts["matches in other cities"] += sum(1 for p in purchases if len(match_by_subject(p, index)) == 1)
    return dict(counts)


def _procurement(index: InstarNotices, portal_id: int) -> tuple[Any, Any]:
    """Number and process of a notice, which are the same when a procurement is posted twice."""
    return index.procurement[portal_id], index.process[portal_id]


def main() -> None:
    """Print the coverage report, or the measure, of the run given on the command line."""
    data, run = Path(sys.argv[1]), sys.argv[2]
    result = json.loads((data / "runs" / run / "result.json").read_text(encoding="utf-8"))
    cities = yaml.safe_load((Path(__file__).resolve().parent.parent / "cities.yaml").read_text(encoding="utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    recheck(data, result, cities["cities"])
    print(measure(data, result, cities["cities"]) if "--measure" in sys.argv else report(result))


if __name__ == "__main__":
    main()
