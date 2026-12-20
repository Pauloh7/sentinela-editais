"""Tests city halls that are candidates to join ``cities.yaml``.

Each candidate goes through the full collection, with the same rules as the daily collection, and is approved only
with an ``ok`` verdict and some notice posted in the last ``DAYS_WITHOUT_NOTICE`` days: ``confirmed_empty`` (a
module without any notice), any other verdict and a stalled module are left out, with the reason. The CNPJ comes
from the PNCP: the agency "MUNICIPIO DE <NAME>" among those that published with the city's IBGE code or, if none
published in the window, the CNPJ in the site's footer, accepted only if the PNCP's agency registry has the same
corporate name.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

from sentinela.collection import USER_AGENT, collect_city
from sentinela.listing import iso_date
from sentinela.models import Notice, Verdict
from sentinela.pncp import PACER, Pacer, municipality_agencies
from sentinela.verification import verify_city

IBGE_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios/{ibge}"
PNCP_AGENCY_URL = "https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}"
PNCP_DAYS = 180
"""Window, in days, of the search for the municipality's agencies on the PNCP."""
DAYS_WITHOUT_NOTICE = 365
"""With no notice posted within this many days, the module is stalled: on 2026-12-20 Campo Belo's latest notice
was from 2019-05-31, while the PNCP had 121 of its purchases in the previous 60 days."""
_CNPJ = re.compile(r"\b(\d{2})\.(\d{3})\.(\d{3})/(\d{4})-(\d{2})\b")


@dataclass
class Candidate:
    """A city hall to test."""

    host: str
    ibge: str
    name: str = ""
    state: str = ""


@dataclass
class Evaluation:
    """Result of testing one candidate."""

    name: str
    state: str
    host: str
    ibge: str
    verdict: str | None = None
    total: int | None = None
    approved: bool = False
    reason: str = ""
    cnpj: str | None = None
    cnpj_source: str = ""
    findings: list[str] = field(default_factory=list)
    last_posted: str | None = None


def without_accents(text: str) -> str:
    """Upper case without accents and with single spaces, to compare municipality names.

    Args:
        text: Name as it comes from the IBGE or the PNCP.

    Returns:
        The normalized name.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).upper().split())


def municipality_from_ibge(ibge: str, client: httpx.Client) -> tuple[str, str]:
    """Name and state of a municipality, from the IBGE localities API.

    Args:
        ibge: 7-digit IBGE code.
        client: HTTP client.

    Returns:
        ``(name, state)``.

    Raises:
        httpx.HTTPError: On a network failure or a status other than 200.
        ValueError: If the response does not contain the municipality.
    """
    response = client.get(IBGE_URL.format(ibge=ibge))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or not data.get("nome"):
        raise ValueError(f"IBGE has no municipality {ibge}")
    state = (data.get("microrregiao") or {}).get("mesorregiao", {}).get("UF", {}).get("sigla") or (
        (data.get("regiao-imediata") or {}).get("regiao-intermediaria", {}).get("UF", {}).get("sigla")
    )
    if not state:
        raise ValueError(f"IBGE has no state for {ibge}")
    return data["nome"], state


def _municipality_name(name: str) -> str:
    """Corporate name the PNCP uses for the city hall.

    Args:
        name: Municipality name.

    Returns:
        ``MUNICIPIO DE <NAME>``, normalized.
    """
    return without_accents(f"Municipio de {name}")


def cnpj_from_pncp(agencies: dict[str, str], name: str) -> str | None:
    """Picks the city hall among the agencies that published with the IBGE code.

    Args:
        agencies: CNPJ → corporate name, as ``municipality_agencies`` returns.
        name: Municipality name.

    Returns:
        The CNPJ, if exactly one agency has the city hall's corporate name; otherwise ``None``.
    """
    target = _municipality_name(name)
    matches = [cnpj for cnpj, corporate_name in agencies.items() if without_accents(corporate_name) == target]
    return matches[0] if len(matches) == 1 else None


def cnpjs_on_site(html: str) -> list[str]:
    """CNPJs written with punctuation in the site's HTML, in the order they appear.

    Args:
        html: HTML of the home page.

    Returns:
        The CNPJs as digits only, without repetition.
    """
    seen: list[str] = []
    for parts in _CNPJ.findall(html):
        cnpj = "".join(parts)
        if cnpj not in seen and len(set(cnpj)) > 1:
            seen.append(cnpj)
    return seen


def confirm_cnpj(cnpj: str, name: str, client: httpx.Client, pacer: Pacer) -> bool:
    """Checks in the PNCP's agency registry that the CNPJ belongs to the city hall.

    Args:
        cnpj: CNPJ, digits only.
        name: Municipality name.
        client: HTTP client.
        pacer: Spacing of the requests to the PNCP.

    Returns:
        ``True`` if the PNCP has the agency with the corporate name ``MUNICIPIO DE <NAME>``.
    """
    pacer.wait()
    response = client.get(PNCP_AGENCY_URL.format(cnpj=cnpj))
    if response.status_code != 200:
        return False
    return without_accents(response.json().get("razaoSocial") or "") == _municipality_name(name)


def find_cnpj(candidate: Candidate, client: httpx.Client, today: date, pacer: Pacer = PACER) -> tuple[str | None, str]:
    """Looks for the city hall's CNPJ on the PNCP and, if needed, in the site's footer.

    Args:
        candidate: City hall, with name and IBGE code.
        client: HTTP client for the site and the agency registry.
        today: Last day of the window of the agency search.
        pacer: Spacing of the requests to the PNCP.

    Returns:
        ``(cnpj, source)``; without a confirmed CNPJ, ``(None, reason)``.
    """
    agencies = municipality_agencies(candidate.ibge, today - timedelta(days=PNCP_DAYS), today, pacer=pacer)
    cnpj = cnpj_from_pncp(agencies, candidate.name)
    if cnpj:
        return cnpj, f"PNCP, agencies with the IBGE code in {PNCP_DAYS} days"
    try:
        response = client.get(candidate.host + "/")
        response.raise_for_status()
    except httpx.HTTPError as error:
        return None, f"no MUNICIPIO DE agency on the PNCP in {PNCP_DAYS} days; site unreadable ({error})"
    for cnpj in cnpjs_on_site(response.text):
        if confirm_cnpj(cnpj, candidate.name, client, pacer):
            return cnpj, "site footer, with the corporate name checked in the PNCP's agency registry"
    return None, f"no MUNICIPIO DE agency on the PNCP in {PNCP_DAYS} days and no site CNPJ in the PNCP's registry"


def last_posted(notices: list[Notice]) -> date | None:
    """Most recent posted date among the notices, from the portal's ``Postagem`` field.

    Args:
        notices: Notices read.

    Returns:
        The date, or ``None`` if no notice has a readable posted date.
    """
    dates = [iso_date(n.fields.get("Postagem")) for n in notices]
    readable = [datetime.strptime(d[:10], "%Y-%m-%d").date() for d in dates if d]
    return max(readable, default=None)


def evaluate(candidate: Candidate, folder: Path, today: date, pacer: Pacer = PACER) -> Evaluation:
    """Collects and verifies a candidate's portal and looks for the CNPJ.

    Args:
        candidate: City hall to test.
        folder: Where to keep the raw responses of the collection.
        today: Reference date of the CNPJ search.
        pacer: Spacing of the requests to the PNCP.

    Returns:
        The evaluation; the CNPJ is looked for only for an approved candidate.
    """
    evaluation = Evaluation(candidate.name, candidate.state, candidate.host, candidate.ibge)
    collection = collect_city(candidate.host, folder)
    result = verify_city(
        candidate.name, candidate.host, collection.pages, collection.csvs, collection_findings=collection.findings
    )
    evaluation.verdict = result.verdict.value
    evaluation.total = result.reported_total
    evaluation.findings = [f"{f.severity.value} [{f.rule}] {f.detail}" for f in result.findings]
    if result.verdict is Verdict.CONFIRMED_EMPTY:
        evaluation.reason = "notice module without any notice"
        return evaluation
    if result.verdict is not Verdict.OK:
        first = next((f for f in result.findings if f.severity is not Verdict.OK), None)
        evaluation.reason = f"verdict {result.verdict.value}" + (f": {first.detail}" if first else "")
        return evaluation
    posted = last_posted(result.notices)
    evaluation.last_posted = posted.isoformat() if posted else None
    if posted is None:
        evaluation.reason = "no notice with a readable posted date"
        return evaluation
    if (today - posted).days > DAYS_WITHOUT_NOTICE:
        evaluation.reason = f"stalled module: latest notice posted on {posted.isoformat()}"
        return evaluation
    evaluation.approved = True
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True) as client:
        evaluation.cnpj, evaluation.cnpj_source = find_cnpj(candidate, client, today, pacer)
    return evaluation


def yaml_line(evaluation: Evaluation) -> str:
    """The ``cities.yaml`` line of an approved candidate, in the file's format.

    Args:
        evaluation: Approved evaluation.

    Returns:
        The line, with the list indentation.
    """
    cnpj = f'"{evaluation.cnpj}"' if evaluation.cnpj else "null"
    return (
        f'  - {{name: {evaluation.name}, state: {evaluation.state}, host: "{evaluation.host}", '
        f'ibge: "{evaluation.ibge}", cnpj: {cnpj}}}'
    )


def read_candidates(path: Path) -> list[Candidate]:
    """Reads the candidates file: a YAML list of ``{host, ibge}``, with optional ``name`` and ``state``.

    Args:
        path: YAML file.

    Returns:
        The candidates, with the host reduced to scheme and domain.

    Raises:
        ValueError: If a candidate has no host or no 7-digit IBGE code.
    """
    candidates: list[Candidate] = []
    for item in yaml.safe_load(path.read_text(encoding="utf-8"))["candidates"]:
        parts = urlsplit(str(item.get("host") or ""))
        ibge = str(item.get("ibge") or "")
        if not parts.scheme or not parts.netloc or not re.fullmatch(r"\d{7}", ibge):
            raise ValueError(f"candidate without a valid host or IBGE code: {item}")
        host = f"{parts.scheme}://{parts.netloc}"
        candidates.append(Candidate(host, ibge, str(item.get("name") or ""), str(item.get("state") or "")))
    return candidates


def run_candidates(
    cities_file: Path, candidates_file: Path, destination: Path, limit: int | None = None
) -> list[Evaluation]:
    """Tests the candidates that are not in ``cities.yaml`` yet, one at a time.

    Writes ``candidates.json`` with every evaluation to ``destination`` after each candidate, so that what was
    already tested is not lost if the run stops halfway.

    Args:
        cities_file: Current ``cities.yaml``.
        candidates_file: Candidates file (``read_candidates``).
        destination: Folder for the raw responses and the report.
        limit: Maximum number of candidates to test.

    Returns:
        The evaluations, in file order.
    """
    current_cities = yaml.safe_load(cities_file.read_text(encoding="utf-8"))["cities"]
    already_used = {urlsplit(c["host"]).netloc.removeprefix("www.") for c in current_cities} | {
        str(c["ibge"]) for c in current_cities
    }
    pending = [
        c
        for c in read_candidates(candidates_file)
        if urlsplit(c.host).netloc.removeprefix("www.") not in already_used and c.ibge not in already_used
    ][:limit]
    evaluations: list[Evaluation] = []
    destination.mkdir(parents=True, exist_ok=True)
    today = date.today()
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60) as ibge_client:
        for number, candidate in enumerate(pending, start=1):
            if not candidate.name or not candidate.state:
                candidate.name, candidate.state = municipality_from_ibge(candidate.ibge, ibge_client)
            print(f"[{number}/{len(pending)}] {candidate.name}/{candidate.state} {candidate.host}", flush=True)
            evaluation = evaluate(candidate, destination / candidate.ibge, today)
            evaluations.append(evaluation)
            print(f"    {_summary(evaluation)}", flush=True)
            (destination / "candidates.json").write_text(
                json.dumps([asdict(e) for e in evaluations], ensure_ascii=False, indent=1), encoding="utf-8"
            )
    return evaluations


def _summary(evaluation: Evaluation) -> str:
    """One line with the result of the test.

    Args:
        evaluation: Evaluation of one candidate.

    Returns:
        Verdict, total and CNPJ, or the reason for the rejection.
    """
    if not evaluation.approved:
        return f"rejected: {evaluation.reason}"
    cnpj = evaluation.cnpj or f"no CNPJ ({evaluation.cnpj_source})"
    return f"approved: {evaluation.total} notices, the latest posted on {evaluation.last_posted}; CNPJ {cnpj}"


def report(evaluations: list[Evaluation]) -> str:
    """Final text: count, lines for ``cities.yaml`` and rejections with the reason.

    Args:
        evaluations: Evaluations of the run.

    Returns:
        The report.
    """
    approved = [e for e in evaluations if e.approved]
    lines = [f"{len(approved)} of {len(evaluations)} candidates approved"]
    if approved:
        lines += ["", "lines for cities.yaml (check before pasting):"] + [yaml_line(e) for e in approved]
    rejected = [e for e in evaluations if not e.approved]
    if rejected:
        lines += ["", "rejected:"] + [f"  {e.name}/{e.state} {e.host}: {e.reason}" for e in rejected]
    return "\n".join(lines)
