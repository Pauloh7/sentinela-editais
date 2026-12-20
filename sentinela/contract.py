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
    violations: list[tuple[Verdict, str]] = []
    if not notice.title:
        if notice.confirmed_by_csv:
            violations.append((Verdict.OK, "the portal shows an empty title (page and CSV empty)"))
        else:
            violations.append((Verdict.ERROR, "empty title"))
    for field_name in _REQUIRED_FIELDS:
        if field_name in notice.fields:
            continue
        if notice.confirmed_by_csv:
            violations.append((Verdict.OK, f"the portal does not give {field_name} (page and CSV empty)"))
        else:
            violations.append((Verdict.ERROR, f"required field missing: {field_name}"))
    for field_name, value in notice.fields.items():
        if value:
            continue
        if notice.confirmed_by_csv:
            violations.append((Verdict.OK, f"the portal shows {field_name} without a value (page and CSV empty)"))
        else:
            violations.append((Verdict.ERROR, f"label without a value: {field_name}"))
    for field_name in _DATE_FIELDS:
        when = notice.fields.get(field_name)
        if when and not _DATE.match(when):
            violations.append((Verdict.ERROR, f"date in an unknown format in {field_name}"))
    status = notice.status
    if status and status != STATUS_NOT_GIVEN and status not in KNOWN_STATUSES:
        violations.append((Verdict.SUSPICIOUS, f"unknown status: {status}"))
    for label in notice.unknown_labels:
        violations.append((Verdict.SUSPICIOUS, f"unknown label: {label}"))
    return violations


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
            detail=f"{rule}: {len(ids)} notice(s), e.g. {['ed%d' % i for i in ids[:examples]]}",
        )
        for (severity, rule), ids in sorted(by_rule.items(), key=lambda pair: pair[0][1])
    ]
