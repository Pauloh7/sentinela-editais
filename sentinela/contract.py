"""Contract of a notice: what must exist and in which format.

The status list is positive: only what was seen on the portal goes in. A status
outside the list is not fitted into any category; it becomes a finding.
"""

from __future__ import annotations

import re
from collections import defaultdict

from sentinela.models import Finding, Notice, Verdict

KNOWN_STATUSES: frozenset[str] = frozenset(
    {
        "Aberto",
        "Adiado",
        "Adjudicado",
        "Anulado",
        "Cancelada",
        "Concluído",
        "Deserta",
        "Em Andamento",
        "Encerrada",
        "Em Julgamento",
        "Fracassada",
        "Homologado",
        "Ratificada",
        "Redesignado",
        "Retificado",
        "Revogado",
        "Suspenso",
    }
)
"""Statuses seen in the listings on 2026-12-18 and 2026-12-19.

Andradina gave the first eleven; `Cancelada`, `Retificado`, `Adiado` and `Ratificada`
appeared in the run over 11 cities on 2026-12-19 (Alto Alegre, Arapeí, Candeias,
Costa Rica, Itapuí and Januária) and were added only after being seen. `Redesignado`
(Carmo do Rio Claro, Itaúna, Parisi) and `Encerrada` (Santa Ernestina) appeared
in the candidate test of 2026-12-20.
"""

STATUS_NOT_GIVEN = "-"
"""The portal shows ``-`` when the notice has no status (seen in Inocência, 2026-12-18)."""

_DATE = re.compile(r"^\d{2}/\d{2}/\d{4}( às \d{2}h\d{2})?$")
_REQUIRED_FIELDS = ("Postagem", "Modalidade", "Situação")
_DATE_FIELDS = ("Postagem", "Realização")


def _absent(notice: Notice, on_the_portal: str, in_the_reading: str) -> tuple[Verdict, str]:
    """Violation for something the page does not give.

    Args:
        notice: Notice read from the listing.
        on_the_portal: Rule when the CSV, read separately, is empty too: it is the portal that does not give it.
        in_the_reading: Rule when the CSV does not confirm it: the page may have been misread.

    Returns:
        The (severity, rule) pair: a note in the first case, an error in the second.
    """
    if notice.confirmed_by_csv:
        return Verdict.OK, f"{on_the_portal} (page and CSV empty)"
    return Verdict.ERROR, in_the_reading


def _absent_violations(notice: Notice) -> list[tuple[Verdict, str]]:
    """Check that the title, the required fields and the value of each label are there.

    Args:
        notice: Notice read from the listing.

    Returns:
        (severity, rule) pairs for each violation.
    """
    violations = [] if notice.title else [_absent(notice, "the portal shows an empty title", "empty title")]
    violations += [
        _absent(notice, f"the portal does not give {name}", f"required field missing: {name}")
        for name in _REQUIRED_FIELDS
        if name not in notice.fields
    ]
    violations += [
        _absent(notice, f"the portal shows {name} without a value", f"label without a value: {name}")
        for name, value in notice.fields.items()
        if not value
    ]
    return violations


def _unknown_violations(notice: Notice) -> list[tuple[Verdict, str]]:
    """Check the date formats, the status and the labels against what was already seen on the portals.

    Args:
        notice: Notice read from the listing.

    Returns:
        (severity, rule) pairs for each violation.
    """
    violations = [
        (Verdict.ERROR, f"date in an unknown format in {name}")
        for name in _DATE_FIELDS
        if (when := notice.fields.get(name)) and not _DATE.match(when)
    ]
    status = notice.status
    if status and status != STATUS_NOT_GIVEN and status not in KNOWN_STATUSES:
        violations.append((Verdict.SUSPICIOUS, f"unknown status: {status}"))
    violations += [(Verdict.SUSPICIOUS, f"unknown label: {label}") for label in notice.unknown_labels]
    return violations


def notice_violations(notice: Notice) -> list[tuple[Verdict, str]]:
    """Check a notice against the contract.

    An empty title, a required field missing from the page or a label without a value is
    accepted only if the CSV, read separately, is also empty for the same notice: then it is
    the portal that does not give it, and the violation becomes a note (severity ``OK``).

    Args:
        notice: Notice read from the listing.

    Returns:
        (severity, rule) pairs for each violation; an empty list when the notice meets the contract.
    """
    return _absent_violations(notice) + _unknown_violations(notice)


def contract_findings(notices: list[Notice], examples: int = 3) -> list[Finding]:
    """Group the contract violations of several notices, one finding per rule.

    Args:
        notices: Notices of the city.
        examples: How many example ids to cite in each finding.

    Returns:
        One finding per violated rule, with the count and example ids.
    """
    by_rule: dict[tuple[Verdict, str], list[int]] = defaultdict(list)
    for notice in notices:
        for severity, rule in notice_violations(notice):
            by_rule[(severity, rule)].append(notice.portal_id)
    return [
        Finding(
            severity=severity,
            rule="contract",
            detail=f"{rule}: {len(ids)} notice(s), e.g. {[f'ed{i}' for i in ids[:examples]]}",
        )
        for (severity, rule), ids in sorted(by_rule.items(), key=lambda pair: pair[0][1])
    ]
