"""Cross-check of the scraped notices against the purchases published on the PNCP.

The PNCP is a source independent of the portal: a city hall purchase that is on
the PNCP and was found on the portal confirms the extraction of that notice; one
that was not found points to a notice the portal did not publish or the extraction
lost, and both hypotheses go into the report to be checked.

It makes no request: the records come from ``pncp``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sentinela.models import Notice
from sentinela.subject import SUBJECT_LIMIT, SubjectIndex, notice_day
from sentinela.text import number_and_year

COMPETITIVE_PREFIXES = ("Pregão", "Concorrência", "Leilão", "Concurso", "Diálogo")
"""Competitive procurement methods, which require a published notice; direct awards (*dispensa*, *inexigibilidade*)
do not."""
LOOSE_PATTERNS = {
    "process without the year": "purchase number = Nº Licitação and process = number of Nº Processo",
    "numbers swapped": "purchase number = Nº Processo and process = Nº Licitação, with or without the year",
    "process repeats the number": "process equal to the purchase number; matches by Nº Licitação only",
    "one number and the subject": "a number in common, dates up to MAX_DAYS_APART apart and MIN_SIMILARITY",
}
"""Ways of matching a purchase without the strong key, in the order they are tried.

The first three were seen on 2026-12-19 (Januária and Alto Alegre) and the last one on 2026-12-21 (Juatuba, Valparaíso,
Iepê...). All of them require the same procurement method family and exactly one candidate notice.
"""
MAX_DAYS_APART = 60
"""Days between the notice's posting and the publication on the PNCP beyond which a weak key also needs the subject.

Iepê, 2026-12-21: purchase 28 (process "28") of 2026-11-26 has the numbers of a notice posted on 2026-05-19, about
something else; its own notice is 48/2026, whose ``Nº Edital`` is 28/2026. The date alone does not refuse a notice:
Avanhandava sent to the PNCP in December 2026 purchases posted on its portal since January, with the same subject.
"""
MIN_SIMILARITY = 0.4
"""Smallest ``SubjectIndex.similarity`` that confirms a single number in common; docs/pncp.md says how it was chosen."""
_PURCHASE_NUMBERS = (
    re.compile(r"[A-Z]{2,4} (\d+)"),
    re.compile(r"(\d+) \| Processo \d+"),
    re.compile(r"(\d+)-\d"),
    re.compile(r"(\d+)/(\d{2}|\d{4})(?:-R)?"),
)
"""Purchase numbers that are not digits only, seen on 2026-12-21: the method before it (Vera Cruz, ``PCE 87``), the
process after it (Cachoeira do Sul, ``139 | Processo 8271``), a digit after it (Inocência, ``168-1``) and the year
(Santa Ernestina, ``008/2026``; Votorantim, ``045/26`` and ``045/26-R``)."""
_PROCESS_IN_NUMBER = re.compile(r"\d+ \| Processo (\d+)")


@dataclass
class Purchase:
    """A PNCP purchase, with only what the cross-check uses."""

    control_number: str
    number: tuple[int, int] | None
    process: tuple[int, int] | None
    method: str
    subject: str
    published_on: str
    process_text: str = ""
    system: str = ""
    """System that sent the purchase to the PNCP (``usuarioNome``): shows where the city hall publishes the
    procurement."""
    number_text: str = ""
    """Purchase number as the PNCP has it (``numeroCompra``); some city halls send a code such as ``07.007/2026-DE``,
    which has no ``number`` but still carries the number and year."""


@dataclass
class CrossCheck:
    """Result of the cross-check of one city.

    ``matched`` use the strong key (purchase number/year and process/year).
    ``loosely_matched`` are purchases whose process on the PNCP comes without the year,
    or that share a single number with the notice, matched by one of ``LOOSE_PATTERNS`` (the third item says which).
    ``keyless`` are purchases with no readable number or with more than one candidate.
    """

    window: tuple[str, str]
    purchases: int = 0
    matched: list[tuple[str, int]] = field(default_factory=list)
    loosely_matched: list[tuple[str, int, str]] = field(default_factory=list)
    process_only: list[tuple[str, int]] = field(default_factory=list)
    keyless: list[str] = field(default_factory=list)
    missing: list[Purchase] = field(default_factory=list)
    missing_competitive: int = 0
    failures: list[str] = field(default_factory=list)
    key: str = "number and process"
    """What ``matched`` used: Instar's bid number and process, or Assesi's number/year and method family."""


def _purchase_number(text: str, year: int) -> tuple[int, int] | None:
    """Number and year of a purchase, from the forms of ``numeroCompra`` seen on the PNCP.

    Args:
        text: ``numeroCompra``.
        year: ``anoCompra``; a year written in the number must agree with it.

    Returns:
        ``(number, year)``, or ``None`` when the text has another form or another year.
    """
    if text.isdigit():
        return int(text), year
    for form in _PURCHASE_NUMBERS:
        if found := form.fullmatch(text.strip()):
            written = found.group(2) if form.groups == 2 else str(year)
            return (int(found.group(1)), year) if str(year).endswith(written) else None
    return None


def purchases_from_records(cnpj: str, records: list[dict[str, Any]]) -> tuple[list[Purchase], list[str]]:
    """Convert PNCP records into purchases, rejecting those of another agency.

    Args:
        cnpj: CNPJ of the queried agency.
        records: Records as the API returns them.

    Returns:
        The purchases and the failures (record from another agency).
    """
    purchases: list[Purchase] = []
    failures: list[str] = []
    for record in records:
        if record.get("orgaoEntidade", {}).get("cnpj") != cnpj:
            failures.append(f"record from another agency: {record.get('numeroControlePNCP')}")
            continue
        year = record.get("anoCompra")
        purchase_number = str(record.get("numeroCompra") or "")
        purchases.append(
            Purchase(
                control_number=record.get("numeroControlePNCP", ""),
                number=_purchase_number(purchase_number, int(year)) if year else None,
                process=number_and_year(record.get("processo")),
                method=record.get("modalidadeNome", ""),
                subject=(record.get("objetoCompra") or "")[:SUBJECT_LIMIT],
                published_on=record.get("dataPublicacaoPncp", ""),
                process_text=str(record.get("processo") or ""),
                system=str(record.get("usuarioNome") or ""),
                number_text=purchase_number,
            )
        )
    return purchases, failures


def method_family(name: str) -> str:
    """First word of the procurement method, without accents and in lowercase.

    The portal writes "Concorrência Eletrônica" and the PNCP "Concorrência - Eletrônica";
    both become ``concorrencia``.

    Args:
        name: Name of the procurement method.

    Returns:
        The family, or an empty string.
    """
    without_accents = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    words = without_accents.lower().replace("-", " ").split()
    return words[0] if words else ""


def _process_number(purchase: Purchase) -> int | None:
    """Number of a process without the year, such as ``"149"`` or ``"179a"``.

    Args:
        purchase: PNCP purchase; when the purchase number carries the process (``139 | Processo 8271``), that one is
            used, because the process field then only repeats the number.

    Returns:
        The number, or ``None`` if the text does not start with digits or has a separator.
    """
    if found := _PROCESS_IN_NUMBER.fullmatch(purchase.number_text):
        return int(found.group(1))
    match = re.fullmatch(r"0*(\d+)[a-zA-Z]?", purchase.process_text.strip())
    return int(match.group(1)) if match else None


def _numbers(*texts: str) -> set[int]:
    """Every number of some identifiers, except the years after a slash.

    Args:
        texts: Identifiers such as ``90018/2026``, ``PCE 87`` or ``3546504.414.00000041/2026-50``.

    Returns:
        The numbers greater than zero.
    """
    without_years = (re.sub(r"/\s*(?:20)?\d{2}(?!\d)", " ", text) for text in texts)
    return {int(number) for text in without_years for number in re.findall(r"\d+", text) if int(number)}


@dataclass
class InstarNotices:
    """The notices of a city with what the cross-check compares, read once."""

    notices: list[Notice]

    def __post_init__(self) -> None:
        """Read the numbers, the family and the day of each notice."""
        self.subjects = SubjectIndex(self.notices)
        self.procurement = {n.portal_id: number_and_year(n.fields.get("Nº Licitação")) for n in self.notices}
        self.process = {n.portal_id: number_and_year(n.fields.get("Nº Processo")) for n in self.notices}
        self.family = {n.portal_id: method_family(n.fields.get("Modalidade", "")) for n in self.notices}
        self.day = {n.portal_id: notice_day(n) for n in self.notices}
        self.numbers = {
            n.portal_id: _numbers(*(n.fields.get(f, "") for f in ("Nº Licitação", "Nº Edital", "Nº Processo")))
            for n in self.notices
        }

    def alike(self, purchase: Purchase, notice: Notice) -> bool:
        """Whether the notice has enough of the purchase's subject."""
        return self.subjects.similarity(purchase.subject, notice) >= MIN_SIMILARITY

    def near(self, purchase: Purchase, notice: Notice) -> bool:
        """Whether both dates are known and at most ``MAX_DAYS_APART`` days apart."""
        day = self.day[notice.portal_id]
        if day is None or not purchase.published_on:
            return False
        return abs((day - date.fromisoformat(purchase.published_on[:10])).days) <= MAX_DAYS_APART

    def plausible(self, purchase: Purchase, notice: Notice) -> bool:
        """Whether a weak key may stand: near dates, a date missing on the portal, or a similar subject."""
        return self.day[notice.portal_id] is None or self.near(purchase, notice) or self.alike(purchase, notice)


def _match_by_numbers(purchase: Purchase, notices: list[Notice], city: InstarNotices) -> tuple[list[Notice], str]:
    """Apply the patterns that compare the purchase number and the process, in the order of ``LOOSE_PATTERNS``.

    Args:
        purchase: PNCP purchase that no notice matches by number and process.
        notices: Notices of the same procurement method family that may be the purchase.
        city: The city's notices, already read.

    Returns:
        The candidates of the first pattern that found any (empty if none) and the name of the pattern.
    """
    process = purchase.process[0] if purchase.process else _process_number(purchase)
    if purchase.number is None or process is None:
        return [], ""

    def is_process(key: tuple[int, int] | None) -> bool:
        """Whether a key of the notice is the purchase's process, comparing the year only when the PNCP has it."""
        return key is not None and (key == purchase.process if purchase.process else key[0] == process)

    procurement, processes = city.procurement, city.process
    by_number = [n for n in notices if procurement[n.portal_id] == purchase.number]
    if normal := [n for n in by_number if is_process(processes[n.portal_id])]:
        return normal, "process without the year"
    swapped = [n for n in notices if processes[n.portal_id] == purchase.number and is_process(procurement[n.portal_id])]
    if swapped:
        return swapped, "numbers swapped"
    if purchase.process is None and process == purchase.number[0]:
        return by_number, "process repeats the number"
    return [], ""


def match_by_subject(purchase: Purchase, city: InstarNotices) -> list[Notice]:
    """Notices of the same family with a number in common, a near posting date and a similar subject.

    Args:
        purchase: PNCP purchase.
        city: Notices of the city.

    Returns:
        The candidates.
    """
    family = method_family(purchase.method)
    numbers = _numbers(purchase.number_text or str((purchase.number or ("",))[0]), purchase.process_text)
    return [
        n
        for n in city.notices
        if city.family[n.portal_id] == family
        and numbers & city.numbers[n.portal_id]
        and city.near(purchase, n)
        and city.alike(purchase, n)
    ]


def _loose_match(purchase: Purchase, city: InstarNotices) -> tuple[list[Notice], str]:
    """Apply ``LOOSE_PATTERNS`` to a purchase without the strong key.

    A process that only repeats the purchase number adds no evidence to it. In that case the notices posted near the
    publication on the PNCP come first, then the subject pattern, and last the older notices with a similar subject.

    Args:
        purchase: PNCP purchase that no notice matches by number and process.
        city: Notices of the city.

    Returns:
        The candidates of the first pattern that found any (empty if none) and the name of the pattern.
    """
    family = method_family(purchase.method)
    same_family = [n for n in city.notices if city.family[n.portal_id] == family]
    repeats = (
        purchase.process is None and purchase.number is not None and _process_number(purchase) == purchase.number[0]
    )
    recent = [n for n in same_family if city.day[n.portal_id] is None or city.near(purchase, n)]
    matches, pattern = _match_by_numbers(purchase, recent if repeats else same_family, city)
    if matches:
        return matches, pattern
    alike = match_by_subject(purchase, city)
    if alike or not repeats:
        return alike, "one number and the subject"
    return _match_by_numbers(purchase, [n for n in same_family if city.alike(purchase, n)], city)


def cross_check_purchases(notices: list[Notice], purchases: list[Purchase], window: tuple[str, str]) -> CrossCheck:
    """Look for each PNCP purchase among the scraped notices.

    Strong key: the purchase number/year is the notice's ``Nº Licitação`` **and** the
    process/year is its ``Nº Processo``. The number alone is not enough: the same number
    repeats across procurement methods in the same year (*pregão* 83/2026 and *dispensa* 83/2026).

    Without it, ``LOOSE_PATTERNS`` apply, counted separately in ``loosely_matched``, and last the
    process alone, when the date or the subject agrees. Notices with the same number and the same
    process are one procurement posted more than once, and the first one stands for it.

    Args:
        notices: Scraped notices of the city.
        purchases: PNCP purchases of the agency.
        window: Dates of the window, for the report.

    Returns:
        The cross-check, with each purchase classified.
    """
    result = CrossCheck(window=window, purchases=len(purchases))
    city = InstarNotices(notices)
    by_process: dict[tuple[int, int], list[Notice]] = {}
    for notice in notices:
        key = city.process[notice.portal_id]
        if key:
            by_process.setdefault(key, []).append(notice)
    for purchase in purchases:
        same_process = by_process.get(purchase.process, []) if purchase.process else []
        paired = [n for n in same_process if purchase.number and city.procurement[n.portal_id] == purchase.number]
        if paired:
            result.matched.append((purchase.control_number, paired[0].portal_id))
            continue
        matches, pattern = _loose_match(purchase, city)
        if len({(city.procurement[n.portal_id], city.process[n.portal_id]) for n in matches} - {(None, None)}) == 1:
            matches = matches[:1]
        by_process_only = [n for n in same_process if city.plausible(purchase, n)]
        if len(matches) == 1:
            result.loosely_matched.append((purchase.control_number, matches[0].portal_id, pattern))
        elif by_process_only:
            result.process_only.append((purchase.control_number, by_process_only[0].portal_id))
        elif matches or purchase.number is None:
            result.keyless.append(purchase.control_number)
        else:
            result.missing.append(purchase)
            if purchase.method.startswith(COMPETITIVE_PREFIXES):
                result.missing_competitive += 1
    return result


_ASSESI_CODES = (
    re.compile(r"(\d{1,3}\.\d{3})\.(\d{4})-[A-Z]+"),
    re.compile(r"(\d+)/(\d{4})/ ?[A-Z]+(?:/[A-Z]+)*"),
)
"""Codes that ``number_and_year`` refuses but whose number and year are clear, seen on 2026-12-20: a dot before the
year (Canindé: ``12.004.2026-CE``, 41 of 411 notices) and the year followed by the department (Tartarugalzinho:
``003/2026/SEMSA/PMT``, 32 of 128)."""


def _assesi_key(notice: Notice) -> tuple[int, int] | None:
    """Number and year of an Assesi notice, from its ``Nº Processo``.

    The sites write it as a code with the year (Canindé: ``07.009/2026-DL``), as one of ``_ASSESI_CODES``, or as
    digits only, with the year in ``Exercício`` (Riachão: ``00030`` and ``2026``). Any other form has no key, and a
    purchase that belongs to such a notice shows as missing.

    Args:
        notice: Notice read from an Assesi listing.

    Returns:
        ``(number, year)``, or ``None`` when no form applies.
    """
    process = notice.fields.get("Nº Processo", "")
    key = number_and_year(process)
    if key is None:
        for code in _ASSESI_CODES:
            if found := code.fullmatch(process):
                key = (int(found.group(1).replace(".", "")), int(found.group(2)))
                break
    if key is None and process.isdigit() and re.fullmatch(r"\d{4}", notice.fields.get("Exercício", "")):
        key = (int(process), int(notice.fields["Exercício"]))
    return key


def cross_check_by_number(notices: list[Notice], purchases: list[Purchase], window: tuple[str, str]) -> CrossCheck:
    """Look for each PNCP purchase among the notices of a portal without a separate bid number (Assesi).

    The key is the number/year **and** the family of the procurement method: a purchase matches the only notice of
    the same family whose ``Nº Processo`` has the number/year of its process or of its purchase number. Number and
    year alone are not enough: Canindé had *pregão*, *dispensa* and *inexigibilidade* 12.003/2026 at the same time.
    Checked on 2026-12-20 against the PNCP purchases of the last 60 days of Canindé (16) and Riachão (4): 18 had
    exactly one notice, the other two none.

    Args:
        notices: Scraped notices of the city.
        purchases: PNCP purchases of the agency.
        window: Dates of the window, for the report.

    Returns:
        The cross-check; a purchase with more than one candidate is ``keyless``, never matched to one of them.
    """
    result = CrossCheck(window=window, purchases=len(purchases), key="number and method")
    keyed = [(notice, _assesi_key(notice)) for notice in notices]
    for purchase in purchases:
        keys = {number_and_year(purchase.process_text), number_and_year(purchase.number_text), purchase.number}
        keys.discard(None)
        if not keys:
            result.keyless.append(purchase.control_number)
            continue
        family = method_family(purchase.method)
        candidates = [
            notice
            for notice, key in keyed
            if key in keys and method_family(notice.fields.get("Modalidade", "")) == family
        ]
        if len(candidates) == 1:
            result.matched.append((purchase.control_number, candidates[0].portal_id))
        elif candidates:
            result.keyless.append(purchase.control_number)
        else:
            result.missing.append(purchase)
            if purchase.method.startswith(COMPETITIVE_PREFIXES):
                result.missing_competitive += 1
    return result
