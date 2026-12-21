"""Rules that decide whether a city's collection can be taken as correct.

No rule presumes success: the city comes out ``ok`` only if every check passes,
and comes out ``confirmed_empty`` only if the portal itself says there is no
notice, with its own message, in the result area.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from sentinela.contract import contract_findings
from sentinela.instar import ITEMS_PER_PAGE, StructureError
from sentinela.models import (
    SEVERITY,
    CityResult,
    CsvRow,
    Finding,
    Notice,
    ParsedPage,
    Verdict,
)
from sentinela.text import normalize

EMPTY_MESSAGE = "Nenhum edital foi encontrado"
SUSPICIOUS_DROP = 0.5
"""Fraction by which the total drops, relative to the previous run, that makes the city suspicious."""
MIN_FOR_DROP = 20
"""Minimum previous total for the drop rule to apply (below it, swings are normal)."""

NO_PAGE_READ = "no page read"
"""Detail of the ``collection`` finding the verification itself adds when there is no page; ``reverify`` rebuilds
it from the files, so it is not one of the network findings carried over."""


def expected_message(total: int) -> str:
    """Text the portal shows next to the result total.

    Args:
        total: Reported total.

    Returns:
        The message that comes with this total on Instar portals.
    """
    if total == 0:
        return EMPTY_MESSAGE
    if total == 1:
        return "edital encontrado"
    return "editais encontrados"


def _page_rules(pages: list[ParsedPage]) -> tuple[int | None, list[Finding]]:
    """Check the total, the pagination and the item count on each page.

    Args:
        pages: Pages read, in order.

    Returns:
        The reported total (``None`` if unreadable or unstable) and the findings.
    """
    findings: list[Finding] = []
    reported_totals = {p.reported_total for p in pages}
    if None in reported_totals:
        findings.append(Finding(Verdict.ERROR, "total", "result total unreadable on some page"))
        return None, findings
    totals = {t for t in reported_totals if t is not None}
    if len(totals) != 1:
        findings.append(Finding(Verdict.ERROR, "total", f"total changed during the collection: {sorted(totals)}"))
        return None, findings
    total = totals.pop()

    for page in pages:
        if normalize(page.result_message) != expected_message(total):
            findings.append(
                Finding(
                    Verdict.ERROR,
                    "message",
                    f"page {page.page_number}: message {page.result_message!r} does not match the total {total}",
                )
            )

    expected_pages = max(1, math.ceil(total / ITEMS_PER_PAGE))
    if len(pages) != expected_pages:
        findings.append(Finding(Verdict.ERROR, "pagination", f"{len(pages)} pages read, {expected_pages} expected"))
    for page in pages:
        reported = page.reported_total_pages
        if expected_pages > 1 and reported != expected_pages:
            findings.append(
                Finding(
                    Verdict.ERROR,
                    "pagination",
                    f"page {page.page_number}: portal reports {reported} pages, the total calls for {expected_pages}",
                )
            )
        remaining = total - ITEMS_PER_PAGE * (page.page_number - 1)
        expected = max(0, min(ITEMS_PER_PAGE, remaining))
        if len(page.notices) != expected:
            findings.append(
                Finding(
                    Verdict.ERROR,
                    "items per page",
                    f"page {page.page_number}: {len(page.notices)} items read, {expected} expected",
                )
            )
        for problem in page.problems:
            findings.append(Finding(Verdict.ERROR, "parsing", f"page {page.page_number}: {problem}"))
    return total, findings


def _compare_csv(page: ParsedPage, lines: list[CsvRow]) -> list[Finding]:
    """Compare the page with the CSV the portal generated for it and copy the CSV values.

    The estimated and awarded values and the notice number exist only in the CSV; they
    are copied to the notice only when the whole row matched the page.

    Args:
        page: Page read.
        lines: CSV rows of the same page.

    Returns:
        Mismatch findings.
    """
    if len(lines) != len(page.notices):
        return [
            Finding(
                Verdict.ERROR,
                "CSV",
                f"page {page.page_number}: CSV with {len(lines)} rows, page with {len(page.notices)} items",
            )
        ]
    mismatches: list[str] = []
    for position, (notice, line) in enumerate(zip(page.notices, lines, strict=True), start=1):
        differences = _differences(notice, line)
        if differences:
            mismatches.append(f"item {position} (ed{notice.portal_id}): {', '.join(differences)}")
            continue
        notice.estimated_value = line.estimated_value or None
        notice.awarded_value = line.awarded_value or None
        notice.csv_notice_number = line.notice_number or None
        notice.confirmed_by_csv = True
    if not mismatches:
        return []
    return [
        Finding(
            Verdict.ERROR,
            "CSV",
            f"page {page.page_number}: {len(mismatches)} row(s) differ from the page, e.g. {mismatches[:3]}",
        )
    ]


def _text_key(text: str) -> str:
    """Normalize "title;description" to compare the page with the CSV.

    The page trims the space at the end of the title and the CSV does not; so the spaces
    around ``;`` are removed on both sides before comparing.

    Args:
        text: Title and description separated by ``;``.

    Returns:
        The normalized text.
    """
    return re.sub(r"\s*;\s*", ";", normalize(text))


def _differences(notice: Notice, line: CsvRow) -> list[str]:
    """List the fields in which the CSV row does not match the page item.

    The estimated and awarded values enter the comparison only when the page shows
    the label; on portals that do not show it, they exist only in the CSV.

    Args:
        notice: Page item.
        line: CSV row at the same position.

    Returns:
        Names of the mismatched fields.
    """
    pairs = {
        "title/description": (
            _text_key(f"{notice.title};{notice.description}"),
            _text_key(line.title_and_description),
        ),
        "procurement number": (notice.fields.get("Nº Licitação", ""), line.procurement_number),
        "notice number": (notice.fields.get("Nº Edital", ""), line.notice_number),
        "process number": (notice.fields.get("Nº Processo", ""), line.process_number),
        "posted": (notice.fields.get("Postagem", ""), line.posted),
        "opening": (notice.fields.get("Realização", ""), line.opening),
        "method": (notice.fields.get("Modalidade", ""), line.method),
        "status": (notice.status or "", line.status),
        "update date": (notice.updated_at or "", line.updated_at),
    }
    for label, name, from_csv in (
        ("Valor Estimado", "estimated value", line.estimated_value),
        ("Valor Homologado", "awarded value", line.awarded_value),
    ):
        if label in notice.fields:
            pairs[name] = (notice.fields[label], from_csv)
    return [name for name, (from_page, from_csv) in pairs.items() if from_page != from_csv]


def _uniqueness_rules(ids: list[int], total: int | None) -> list[Finding]:
    """Check that no notice repeats and that the distinct ones add up to the reported total.

    Args:
        ids: Id of each notice read, in order.
        total: Reported total, or ``None`` if unreadable.

    Returns:
        The findings.
    """
    findings: list[Finding] = []
    repeated = sorted(i for i, times in Counter(ids).items() if times > 1)
    if repeated:
        findings.append(Finding(Verdict.ERROR, "uniqueness", f"ids repeated across pages: {repeated[:10]}"))
    if total is not None and len(set(ids)) != total:
        findings.append(
            Finding(Verdict.ERROR, "total", f"{len(set(ids))} distinct notices extracted, portal reports {total}")
        )
    return findings


def _csv_rules(pages: list[ParsedPage], csvs: list[list[CsvRow] | StructureError]) -> list[Finding]:
    """Compare each page with its CSV, which also copies the CSV values to the notices.

    Args:
        pages: Pages read, in order.
        csvs: For each page, the CSV rows or the error raised while reading it.

    Returns:
        The findings.
    """
    findings: list[Finding] = []
    if len(csvs) != len(pages):
        findings.append(Finding(Verdict.ERROR, "CSV", f"{len(csvs)} CSVs for {len(pages)} pages"))
    for page, page_csv in zip(pages, csvs, strict=False):  # a count mismatch is reported above
        if isinstance(page_csv, StructureError):
            findings.append(Finding(Verdict.ERROR, "CSV", f"page {page.page_number}: {page_csv}"))
        else:
            findings.extend(_compare_csv(page, page_csv))
    return findings


def _history_rules(
    structure: list[str], previous_structure: list[str] | None, total: int | None, previous_total: int | None
) -> list[Finding]:
    """Compare the listing with the previous run: new elements and a large drop of the total.

    Args:
        structure: Elements of the listing in this run.
        previous_structure: Elements in the previous run, if any.
        total: Reported total, or ``None`` if unreadable.
        previous_total: Total reported in the previous run, if any.

    Returns:
        The findings.
    """
    findings: list[Finding] = []
    new = [] if previous_structure is None else sorted(set(structure) - set(previous_structure))
    if new:
        findings.append(Finding(Verdict.SUSPICIOUS, "structure", f"new elements in the listing: {new[:10]}"))
    if (
        total is not None
        and previous_total is not None
        and previous_total >= MIN_FOR_DROP
        and total < previous_total * (1 - SUSPICIOUS_DROP)
    ):
        findings.append(Finding(Verdict.SUSPICIOUS, "history", f"total dropped from {previous_total} to {total}"))
    return findings


def _is_confirmed_empty(pages: list[ParsedPage], total: int | None) -> bool:
    """Tell whether the portal itself says there is no notice, and nothing on the page contradicts it.

    Args:
        pages: Pages read, at least one.
        total: Reported total, or ``None`` if unreadable.

    Returns:
        ``True`` only with a total of 0, the portal's own message on a single page, and no notice item or link there.
    """
    first = pages[0]
    return (
        total == 0
        and len(pages) == 1
        and first.result_message == EMPTY_MESSAGE
        and not first.notices
        and first.anchor_count == 0
    )


def _verdict(findings: list[Finding], confirmed_empty: bool) -> Verdict:
    """The verdict of the city: the most severe finding, or what the portal gave when there is none.

    Args:
        findings: Findings of every rule.
        confirmed_empty: Whether the portal itself says there is no notice.

    Returns:
        The verdict.
    """
    serious = [f.severity for f in findings if f.severity != Verdict.OK]
    if serious:
        return max(serious, key=SEVERITY.__getitem__)
    return Verdict.CONFIRMED_EMPTY if confirmed_empty else Verdict.OK


def verify_city(
    city: str,
    host: str,
    pages: list[ParsedPage],
    csvs: list[list[CsvRow] | StructureError],
    previous_structure: list[str] | None = None,
    previous_total: int | None = None,
    collection_findings: list[Finding] | None = None,
) -> CityResult:
    """Apply every rule to a city's collection.

    Args:
        city: City name, for the report.
        host: Portal the pages came from.
        pages: Pages read, in order (empty if the collection failed before the first one).
        csvs: For each page, the CSV rows or the error raised while reading it.
        previous_structure: Structure from the previous run, if any.
        previous_total: Total reported in the previous run, if any.
        collection_findings: Failures of the collection step (HTTP, robots, redirect).

    Returns:
        The city result with the verdict and every finding.
    """
    findings: list[Finding] = list(collection_findings or [])
    notices = [e for p in pages for e in p.notices]
    structure = sorted({element for p in pages for element in p.structure})

    if not pages:
        findings.append(Finding(Verdict.ERROR, "collection", NO_PAGE_READ))
        return CityResult(city, host, Verdict.ERROR, None, 0, 0, findings, structure, notices)

    ids = [e.portal_id for e in notices]
    total, page_findings = _page_rules(pages)
    findings += page_findings
    findings += _uniqueness_rules(ids, total)
    findings += _csv_rules(pages, csvs)  # before the contract, which accepts an empty field only if the CSV agrees
    findings += contract_findings(notices)
    findings += _history_rules(structure, previous_structure, total, previous_total)

    confirmed_empty = _is_confirmed_empty(pages, total)
    if total == 0 and not confirmed_empty and all(f.severity == Verdict.OK for f in findings):
        findings.append(Finding(Verdict.ERROR, "empty", 'total 0 without the "no results" message from the portal'))
    verdict = _verdict(findings, confirmed_empty)
    return CityResult(city, host, verdict, total, len(set(ids)), len(pages), findings, structure, notices)
