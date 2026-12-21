"""How the panel and the command line show the cross-check with the PNCP.

On 2026-12-19 at 15:33 every PNCP query failed on the certificate and the cross-check ended with zero purchases.
These tests lock in that a failure, total or partial, never shows up as a purchase count, and that "not queried"
gives the right reason.
"""

from __future__ import annotations

from typing import Any

import pytest

from sentinela.panel import build_panel
from sentinela.pncp_store import pncp_status, report_lines

CERTIFICATE_FAILURE = (
    "method 1, page 1: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
    "Hostname mismatch, certificate is not valid for 'pncp.gov.br'. (_ssl.c:1010)"
)


def _cross_check(purchases: int, matched: int, failures: list[str]) -> dict[str, Any]:
    """Builds a minimal ``pncp`` block, in the format saved in ``result.json``.

    Args:
        purchases: Total of purchases read.
        matched: How many matched by number and process.
        failures: Messages of the queries that failed.

    Returns:
        A city's ``pncp`` block.
    """
    return {
        "window": ["2026-10-20", "2026-12-19"],
        "purchases": purchases,
        "matched": [[f"44428506000171-1-{i:06d}/2026", 1000 + i] for i in range(matched)],
        "loosely_matched": [],
        "process_only": [],
        "keyless": [],
        "missing": [],
        "missing_competitive": 0,
        "failures": failures,
    }


def _run(cross_check: dict[str, Any] | None, queried: bool) -> dict[str, Any]:
    """Builds a ``result.json`` with one city.

    Args:
        cross_check: The city's ``pncp`` block, or ``None``.
        queried: Whether the run queried the PNCP.

    Returns:
        The content of ``result.json``.
    """
    return {
        "run": "20261219T153309",
        "pncp_window": "2026-10-20 a 2026-12-19" if queried else None,
        "cities": [
            {
                "city": "Andradina",
                "verdict": "ok",
                "reported_total": 952,
                "extracted_count": 952,
                "page_count": 20,
                "findings": [],
                "pncp": cross_check,
            }
        ],
    }


def test_all_queries_failed_does_not_become_zero_purchases() -> None:
    """Case of 2026-12-19: 20 queries with a certificate error and zero purchases come out as "failed"."""
    cross_check = _cross_check(purchases=0, matched=0, failures=[CERTIFICATE_FAILURE] * 20)
    assert pncp_status(cross_check, queried=True) == "failed (20 queries)"
    panel = build_panel(_run(cross_check, queried=True))
    assert "failed (20 queries)" in panel
    assert "purchases: 0" not in panel


def test_partial_failure_hides_the_incomplete_count() -> None:
    """One query failed and the others brought purchases: the incomplete count is not shown."""
    cross_check = _cross_check(purchases=5, matched=3, failures=[CERTIFICATE_FAILURE])
    assert pncp_status(cross_check, queried=True) == "failed (1 query)"
    panel = build_panel(_run(cross_check, queried=True))
    assert "failed (1 query)" in panel
    assert "purchases: 5" not in panel
    assert "matched by number and process" not in panel


def test_without_failure_shows_the_groups() -> None:
    """Without failures, the summary has the purchase total and the cross-check groups."""
    cross_check = _cross_check(purchases=3, matched=3, failures=[])
    assert pncp_status(cross_check, queried=True) == "purchases: 3; matched by number and process: 3"


@pytest.mark.parametrize(
    ("queried", "expected"),
    [
        (False, "not queried (collected with --no-pncp)"),
        (True, "not queried (no CNPJ)"),
    ],
)
def test_not_queried_gives_the_reason(queried: bool, expected: str) -> None:
    """Without a cross-check, the text tells a collection with ``--no-pncp`` from a city without a CNPJ."""
    assert pncp_status(None, queried) == expected
    assert expected in build_panel(_run(None, queried))


def test_collection_without_pncp_does_not_say_no_cnpj() -> None:
    """Inocência has a CNPJ; collected with ``--no-pncp`` on 2026-12-19, the panel said "no CNPJ"."""
    assert "no CNPJ" not in build_panel(_run(None, queried=False))


def test_command_line_shows_the_failure() -> None:
    """The log shows the status and the first failure, which used to appear only on the panel."""
    output = "\n".join(report_lines(_cross_check(purchases=0, matched=0, failures=[CERTIFICATE_FAILURE] * 20), True))
    assert "PNCP: failed (20 queries)" in output
    assert "CERTIFICATE_VERIFY_FAILED" in output


def test_command_line_without_failure_shows_the_groups() -> None:
    """Without failures, the log shows the same summary as the panel, on one line."""
    lines = report_lines(_cross_check(purchases=3, matched=3, failures=[]), queried=True)
    assert lines == ["    PNCP: purchases: 3; matched by number and process: 3"]


def _missing(number: int, method: str, system: str | None) -> dict[str, Any]:
    """A PNCP purchase that is not on the portal, as saved in ``result.json``.

    Args:
        number: Purchase number.
        method: Procurement method on the PNCP.
        system: System that sent the purchase to the PNCP; ``None`` mimics a result saved before the field existed.

    Returns:
        The purchase.
    """
    purchase: dict[str, Any] = {
        "control_number": f"03342938000188-1-{number:06d}/2026",
        "number": [number, 2026],
        "process": [number + 100, 2026],
        "method": method,
        "subject": "obra",
        "published_on": "2026-11-03T10:09:37",
        "process_text": f"{number + 100}/2026",
    }
    if system is not None:
        purchase["system"] = system
    return purchase


def test_competitive_not_found_show_the_source_system() -> None:
    """The panel counts the competitive purchases not found by source system; a dispensa is not counted.

    The names mimic the ``usuarioNome`` field of Inocência's ``pncp.json.gz`` in run 20261220T083545.
    """
    cross_check = _cross_check(4, 0, [])
    cross_check["missing"] = [
        _missing(1, "Concorrência - Eletrônica", "AZ INFORMATICA LTDA"),
        _missing(2, "Pregão - Eletrônico", "AZ INFORMATICA LTDA"),
        _missing(3, "Pregão - Eletrônico", "Licitar Digital"),
        _missing(4, "Dispensa", "Fiorilli Software"),
    ]
    cross_check["missing_competitive"] = 3
    page = build_panel(_run(cross_check, queried=True))
    assert "sent to the PNCP by: AZ INFORMATICA LTDA (2), Licitar Digital (1)<ul>" in page
    assert "Fiorilli" not in page


def test_old_result_without_system_does_not_break_the_panel() -> None:
    """A result saved before the ``system`` field existed shows "not reported" instead of failing."""
    cross_check = _cross_check(1, 0, [])
    cross_check["missing"] = [_missing(1, "Pregão - Eletrônico", None)]
    cross_check["missing_competitive"] = 1
    assert "sent to the PNCP by: not reported (1)" in build_panel(_run(cross_check, queried=True))


def test_headline_counts_only_the_approved_cities() -> None:
    """A city that failed a check is left out of the headline, and its findings come open."""
    run = _run(_cross_check(1, 1, []), queried=True)
    failed = dict(run["cities"][0], city="Aparecida", verdict="suspicious")
    failed["findings"] = [{"severity": "suspicious", "rule": "total", "detail": "952 reported, 951 extracted"}]
    assert "1 of 1 city passed every check" in build_panel(run)
    run["cities"].append(failed)
    page = build_panel(run)
    assert "1 of 2 cities passed every check" in page
    assert "<details open><summary>1 finding</summary>" in page
    run["cities"][1] = dict(run["cities"][0], verdict="confirmed_empty")
    assert "All 2 cities passed every check" in build_panel(run)


def test_pncp_total_is_left_out_when_a_city_failed() -> None:
    """With a failed query in one city, the sum of purchases would be incomplete: the page does not show it."""
    run = _run(_cross_check(3, 2, []), queried=True)
    run["cities"][0]["pncp"]["keyless"] = ["x"]
    page = build_panel(run)
    assert "<dd>2</dd><dt>of 3 PNCP purchases found on the portals</dt>" in page
    assert "2 on the portal · 1 no key to match" in page
    run["cities"].append(dict(run["cities"][0], pncp=_cross_check(0, 0, [CERTIFICATE_FAILURE])))
    assert "PNCP purchases found on the portals" not in build_panel(run)


def test_only_the_published_panel_links_to_the_other_files() -> None:
    """The panel saved in the run's folder has no notice list beside it, so it does not link to one."""
    run = _run(None, queried=False)
    assert "notices.html" not in build_panel(run)
    assert '<a href="index.html" aria-current=page>Panel</a><a href="notices.html">' in build_panel(run, with_list=True)
