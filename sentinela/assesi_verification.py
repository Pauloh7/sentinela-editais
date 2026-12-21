"""Verification rules for the Assesi listing: the same standard of proof as for Instar, with this portal's evidence.

A city comes out ``ok`` only when the total the page states is matched by three independent counts on every page
(rows, detail links, microdata), the pages are the ones the total calls for, the ids do not repeat, and the JSON
export of the whole list has exactly as many items, each matching one listing row on (process, subject, opening,
status). ``confirmed_empty`` needs the site's own message, a page without table, links or microdata, and an empty
export. Anything else is ``error``, or ``suspicious`` when the listing structure is new or the total dropped.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from sentinela.assesi import EMPTY_MESSAGE, ExportRow, notice_key
from sentinela.instar import StructureError
from sentinela.models import SEVERITY, CityResult, Finding, Notice, ParsedPage, Verdict
from sentinela.verification import MIN_FOR_DROP, NO_PAGE_READ, SUSPICIOUS_DROP

REQUIRED_FIELDS = ("Modalidade", "Nº Processo", "Objeto", "Situação", "Publicação")
"""Fields every notice had on 2026-12-20; an empty one means the column moved or the row was cut."""
DATE_FIELDS = ("Publicação", "Abertura", "Data situação")
"""Fields that hold a date; each is ``dd/mm/yyyy`` or empty, anything else is an error."""
DATE = re.compile(r"^(\d{2}/\d{2}/\d{4})?$")
VALUE = re.compile(r"^(R\$ \d{1,3}(\.\d{3})*,\d{2})?$")
"""``Valor estimado``: ``R$ 1.234,56`` or empty (210 of the 828 notices of 4 sites on 2026-12-20 had none)."""
EXAMPLES = 5
"""Examples quoted in a finding."""


def _confirmed_empty(pages: list[ParsedPage], export: list[ExportRow] | StructureError | None) -> bool:
    """Whether the site says, in every way it can, that it has no notice.

    Args:
        pages: Pages read.
        export: The export read, its error, or ``None`` if it was not downloaded.

    Returns:
        ``True`` with one page holding exactly the empty-module message, no total, no row, no detail link, and an
        export that is an empty list.
    """
    return (
        len(pages) == 1
        and pages[0].result_message == EMPTY_MESSAGE
        and pages[0].reported_total is None
        and not pages[0].notices
        and pages[0].anchor_count == 0
        and export == []
    )


def _page_findings(pages: list[ParsedPage]) -> tuple[int | None, list[Finding]]:
    """Total, pagination and the three counts of every page.

    Args:
        pages: Pages read, in order.

    Returns:
        The total (``None`` if missing or unstable) and the findings.
    """
    findings: list[Finding] = []
    known = [page.reported_total for page in pages if page.reported_total is not None]
    if len(known) != len(pages):
        findings.append(Finding(Verdict.ERROR, "total", 'no "Foram encontradas N registros" on some page'))
        return None, findings
    if len(set(known)) != 1:
        findings.append(Finding(Verdict.ERROR, "total", f"total changed during the collection: {sorted(set(known))}"))
        return None, findings
    total = known[0]
    page_size = len(pages[0].notices)
    expected_pages = max(1, math.ceil(total / page_size)) if page_size else 1
    if len(pages) != expected_pages:
        findings.append(Finding(Verdict.ERROR, "pagination", f"{len(pages)} pages read, {expected_pages} expected"))
    for page in pages:
        if expected_pages > 1 and page.reported_total_pages != expected_pages:
            findings.append(
                Finding(
                    Verdict.ERROR,
                    "pagination",
                    f"page {page.page_number}: links go to page {page.reported_total_pages}, "
                    f"the total calls for {expected_pages}",
                )
            )
        expected = max(0, min(page_size, total - page_size * (page.page_number - 1)))
        if page.page_number > 1 and len(page.notices) != expected:
            findings.append(
                Finding(
                    Verdict.ERROR,
                    "items per page",
                    f"page {page.page_number}: {len(page.notices)} rows read, {expected} expected",
                )
            )
        if page.anchor_count != len(page.notices):
            findings.append(
                Finding(
                    Verdict.ERROR,
                    "parsing",
                    f"page {page.page_number}: {len(page.notices)} rows and {page.anchor_count} detail links",
                )
            )
        for problem in page.problems:
            findings.append(Finding(Verdict.ERROR, "parsing", f"page {page.page_number}: {problem}"))
    return total, findings


def _export_findings(
    notices: list[Notice], total: int | None, export: list[ExportRow] | StructureError | None
) -> list[Finding]:
    """Compare the export with the listing, item by item.

    Args:
        notices: Notices of every page.
        total: Total the page states.
        export: The export read, its error, or ``None`` if the page had no export link.

    Returns:
        The findings of the ``export`` rule.
    """
    if export is None:
        return [Finding(Verdict.ERROR, "export", "no link to the JSON export of the whole list")]
    if isinstance(export, StructureError):
        return [Finding(Verdict.ERROR, "export", str(export))]
    findings: list[Finding] = []
    if total is not None and len(export) != total:
        findings.append(
            Finding(Verdict.ERROR, "export", f"{len(export)} items in the export, the page reports {total}")
        )
    listing = Counter(notice_key(notice) for notice in notices)
    exported = Counter(row.key for row in export)
    only_listing = sorted((listing - exported).elements())
    only_export = sorted((exported - listing).elements())
    if only_listing or only_export:
        findings.append(
            Finding(
                Verdict.ERROR,
                "export",
                f"{len(only_listing)} listing rows without an equal export item (e.g. {only_listing[:EXAMPLES]}), "
                f"{len(only_export)} export items without an equal row (e.g. {only_export[:EXAMPLES]})",
            )
        )
    return findings


def _contract_findings(notices: list[Notice]) -> list[Finding]:
    """Fields every notice must have, and labels nobody has seen.

    Args:
        notices: Notices of every page.

    Returns:
        ``error`` for a required field empty, or a date or amount in another format; ``suspicious`` for an unknown
        label.
    """
    findings: list[Finding] = []
    for label in REQUIRED_FIELDS:
        missing = [notice.portal_id for notice in notices if not notice.fields.get(label)]
        if missing:
            findings.append(
                Finding(
                    Verdict.ERROR, "contract", f"{label} empty in {len(missing)} notice(s), e.g. {missing[:EXAMPLES]}"
                )
            )
    for label in DATE_FIELDS:
        odd = [notice.fields[label] for notice in notices if not DATE.match(notice.fields.get(label, ""))]
        if odd:
            detail = f"{label} not dd/mm/yyyy in {len(odd)} notice(s), e.g. {odd[:EXAMPLES]}"
            findings.append(Finding(Verdict.ERROR, "contract", detail))
    odd_values = [n.estimated_value for n in notices if not VALUE.match(n.estimated_value or "")]
    if odd_values:
        detail = f"Valor estimado not R$ 0,00 in {len(odd_values)} notice(s), e.g. {odd_values[:EXAMPLES]}"
        findings.append(Finding(Verdict.ERROR, "contract", detail))
    unknown = sorted({label for notice in notices for label in notice.unknown_labels})
    if unknown:
        findings.append(Finding(Verdict.SUSPICIOUS, "contract", f"labels not seen before: {unknown}"))
    return findings


def verify_assesi(
    city: str,
    host: str,
    pages: list[ParsedPage],
    export: list[ExportRow] | StructureError | None,
    previous_structure: list[str] | None = None,
    previous_total: int | None = None,
    collection_findings: list[Finding] | None = None,
) -> CityResult:
    """Apply the rules to the collection of one Assesi city.

    Args:
        city: Name of the city.
        host: Base URL of the site.
        pages: Pages read, in order.
        export: The export read, its error, or ``None`` if the page had no export link.
        previous_structure: Structure from the previous run, if any.
        previous_total: Total reported in the previous run, if any.
        collection_findings: Failures of the collection step (HTTP, robots, redirect).

    Returns:
        The city result with the verdict and every finding.
    """
    findings: list[Finding] = list(collection_findings or [])
    notices = [notice for page in pages for notice in page.notices]
    structure = sorted({element for page in pages for element in page.structure})
    if not pages:
        findings.append(Finding(Verdict.ERROR, "collection", NO_PAGE_READ))
        return CityResult(city, host, Verdict.ERROR, None, 0, 0, findings, structure, notices)

    if _confirmed_empty(pages, export) and not [f for f in findings if f.severity != Verdict.OK]:
        return CityResult(city, host, Verdict.CONFIRMED_EMPTY, 0, 0, 1, findings, structure, notices)

    total, page_findings = _page_findings(pages)
    findings += page_findings
    ids = [notice.portal_id for notice in notices]
    repeated = sorted(i for i, times in Counter(ids).items() if times > 1)
    if repeated:
        findings.append(Finding(Verdict.ERROR, "uniqueness", f"ids repeated across pages: {repeated[:10]}"))
    if total is not None and len(set(ids)) != total:
        findings.append(
            Finding(Verdict.ERROR, "total", f"{len(set(ids))} distinct notices extracted, the page reports {total}")
        )
    if total == 0:
        findings.append(Finding(Verdict.ERROR, "empty", "total 0 without the site's empty-module message"))
    findings += _export_findings(notices, total, export)
    findings += _contract_findings(notices)
    if previous_structure is not None:
        new = sorted(set(structure) - set(previous_structure))
        if new:
            findings.append(Finding(Verdict.SUSPICIOUS, "structure", f"new elements in the listing: {new[:10]}"))
    if (
        total is not None
        and previous_total is not None
        and previous_total >= MIN_FOR_DROP
        and total < previous_total * (1 - SUSPICIOUS_DROP)
    ):
        findings.append(Finding(Verdict.SUSPICIOUS, "history", f"total dropped from {previous_total} to {total}"))

    serious = [f.severity for f in findings if f.severity != Verdict.OK]
    verdict = max(serious, key=SEVERITY.__getitem__) if serious else Verdict.OK
    return CityResult(city, host, verdict, total, len(set(ids)), len(pages), findings, structure, notices)
