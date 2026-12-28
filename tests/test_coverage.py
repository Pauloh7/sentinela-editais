"""The PNCP coverage report, on a small result with every kind of purchase."""

from __future__ import annotations

from typing import Any

from sentinela import coverage


def _purchase(method: str, system: str) -> dict[str, Any]:
    """A PNCP purchase not found on the portal, with what the report reads."""
    return {"control_number": "x", "method": method, "system": system}


def _check(found: int, missing: list[dict[str, Any]], failures: list[str] | None = None) -> dict[str, Any]:
    """A cross-check with ``found`` purchases matched by the strong key, plus one by a pattern, one by process only
    and one without a key."""
    return {
        "purchases": found + 3 + len(missing),
        "matched": [["m", 1]] * found,
        "loosely_matched": [["l", 2, "pattern"]],
        "process_only": [["p", 3]],
        "keyless": ["k"],
        "missing": missing,
        "failures": failures or [],
    }


RESULT: dict[str, Any] = {
    "run": "20261220T182711",
    "pncp_window": "2026-10-21 to 2026-12-20",
    "cities": [
        {
            "city": "A",
            "verdict": "ok",
            "extracted_count": 10,
            "pncp": _check(3, [_purchase("Dispensa", "S1"), _purchase("Pregão - Eletrônico", "S2")]),
        },
        {"city": "B", "portal": "assesi", "verdict": "confirmed_empty", "extracted_count": 0, "pncp": _check(0, [])},
        {"city": "C", "verdict": "ok", "extracted_count": 5, "pncp": None},
        {"city": "D", "verdict": "ok", "extracted_count": 5, "pncp": _check(0, [], ["state SP: HTTP 500"])},
        {"city": "E", "verdict": "error", "extracted_count": 0, "pncp": _check(0, [_purchase("Pregão", "S3")])},
        {"city": "F", "verdict": "suspicious", "extracted_count": 2, "pncp": _check(0, [_purchase("Pregão", "S3")])},
    ],
}


def test_rows_add_up_the_three_ways_of_matching_and_skip_cities_without_a_reliable_check() -> None:
    """C has no cross-check, D's failed, and E and F were not read in full: none enters the table or the total."""
    assert coverage.city_rows(RESULT) == [
        ["A", "instar", "ok", 10, 8, 5, 1, 2, 1],
        ["B", "assesi", "confirmed_empty", 0, 3, 2, 1, 0, 0],
        ["**total**", "", "", 10, 11, 7, 2, 2, 1],
    ]


def test_missing_purchases_by_family_and_by_system() -> None:
    """By family all purchases not found count; by system only the competitive ones."""
    assert coverage.missing_by(RESULT, "family") == {("dispensa", "direct"): 1, ("pregao", "competitive"): 1}
    assert coverage.missing_by(RESULT, "system") == {("A", "S2"): 1}


def test_report_is_markdown_with_the_three_tables() -> None:
    """The report starts with the run and has a header line for each table."""
    text = coverage.report(RESULT)
    assert text.startswith("Run `20261220T182711`, PNCP window 2026-10-21 to 2026-12-20.")
    assert sum(1 for line in text.splitlines() if line.startswith("|---")) == 3


def test_report_names_the_cities_left_out_and_why() -> None:
    """A city that was not counted is never just absent."""
    lines = coverage.report(RESULT).splitlines()
    start = lines.index("Left out of every count, 4 of 6 cities:")
    assert lines[start + 2 : start + 6] == [
        "- C: no cross-check with the PNCP",
        "- D: the PNCP query failed: state SP: HTTP 500",
        "- E: the collection ended `error`",
        "- F: the collection ended `suspicious`",
    ]
    assert "Left out" not in coverage.report({**RESULT, "cities": RESULT["cities"][:2]})
