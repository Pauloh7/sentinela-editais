"""Data structures shared by the collection, the verification and the panel."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta, timezone
from enum import StrEnum

TIMEZONE = timezone(timedelta(hours=-3))
"""Brasília time, the clock of the run identifiers and of every timestamp the runs write."""


class Verdict(StrEnum):
    """Outcome of a run in a city.

    The severity order is ``ERROR`` > ``SUSPICIOUS`` > ``CONFIRMED_EMPTY`` > ``OK``.
    """

    OK = "ok"
    CONFIRMED_EMPTY = "confirmed_empty"
    SUSPICIOUS = "suspicious"
    ERROR = "error"


APPROVED = frozenset({Verdict.OK, Verdict.CONFIRMED_EMPTY})
"""Verdicts of a collection that passed every check."""

SEVERITY: dict[Verdict, int] = {
    Verdict.OK: 0,
    Verdict.CONFIRMED_EMPTY: 1,
    Verdict.SUSPICIOUS: 2,
    Verdict.ERROR: 3,
}


@dataclass
class Notice:
    """A notice as it appears in an item of the portal's listing.

    ``fields`` keeps each label → value pair exactly as read; the labels the parser
    does not know go to ``unknown_labels`` for the verification to flag, instead of
    being dropped. ``confirmed_by_csv`` means the CSV row at the same position matched
    the item field by field.
    """

    portal_id: int
    title: str
    description: str
    fields: dict[str, str]
    status: str | None
    updated_at: str | None
    restricted: bool
    unknown_labels: list[str] = field(default_factory=list)
    estimated_value: str | None = None
    awarded_value: str | None = None
    csv_notice_number: str | None = None
    confirmed_by_csv: bool = False


@dataclass
class ParsedPage:
    """What was read from a listing page, before any judgment.

    ``anchor_count`` counts the detail links inside the listing area by a path that
    does not depend on the item class; it catches an item the main selector failed
    to see. ``structure`` lists the ``ed_*``/``sw_*`` classes of the listing area and
    the field labels, to compare with the previous run.
    """

    url: str
    page_number: int
    reported_total: int | None
    result_message: str
    reported_total_pages: int | None
    notices: list[Notice]
    anchor_count: int
    structure: list[str]
    problems: list[str] = field(default_factory=list)


@dataclass
class CsvRow:
    """A row of the portal's export CSV, read by the fixed columns."""

    title_and_description: str
    procurement_number: str
    notice_number: str
    process_number: str
    posted: str
    opening: str
    method: str
    status: str
    estimated_value: str
    awarded_value: str
    updated_at: str


@dataclass
class Finding:
    """A verification finding, with the severity it imposes.

    Severity ``OK`` is an informative note: it shows in the report and does not worsen the verdict.
    """

    severity: Verdict
    rule: str
    detail: str


@dataclass
class CityResult:
    """Consolidated result of a city in a run."""

    city: str
    host: str
    verdict: Verdict
    reported_total: int | None
    extracted_count: int
    page_count: int
    findings: list[Finding]
    structure: list[str]
    notices: list[Notice] = field(default_factory=list)
