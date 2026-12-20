"""Testing of candidate city halls and reading of the Querido Diário scrapers."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from sentinela import candidates
from sentinela.candidates import (
    Candidate,
    Evaluation,
    cnpj_from_pncp,
    cnpjs_on_site,
    evaluate,
    find_cnpj,
    read_candidates,
    report,
    run_candidates,
    without_accents,
    yaml_line,
)
from sentinela.collection import Collection
from sentinela.models import CityResult, Finding, Notice, Verdict
from sentinela.pncp import Pacer

NO_PACER = Pacer(0)
CANDIDATE = Candidate("https://macaubal.sp.gov.br", "3528106", "Macaubal", "SP")


def _script() -> Any:
    """Loads ``scripts/candidates_querido_diario.py`` as a module.

    Returns:
        The module.
    """
    file_path = Path(__file__).parent.parent / "scripts" / "candidates_querido_diario.py"
    spec = importlib.util.spec_from_file_location("candidates_querido_diario", file_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_without_accents() -> None:
    """IBGE and PNCP names become comparable."""
    assert without_accents("Município de  Inocência") == "MUNICIPIO DE INOCENCIA"


def test_cnpj_from_pncp_picks_the_city_hall() -> None:
    """City council, funds and consortia publish with the same IBGE code; only the city hall counts."""
    agencies = {
        "1": "CAMARA MUNICIPAL DE INOCENCIA",
        "2": "MUNICIPIO DE INOCÊNCIA",
        "3": "FUNDO MUNICIPAL DE SAUDE DE INOCENCIA",
    }
    assert cnpj_from_pncp(agencies, "Inocência") == "2"
    assert cnpj_from_pncp({"1": "CAMARA MUNICIPAL DE INOCENCIA"}, "Inocência") is None
    assert cnpj_from_pncp({"1": "MUNICIPIO DE X", "2": "Municipio de X"}, "X") is None


def test_site_cnpjs_only_with_punctuation() -> None:
    """Macaubal's footer writes the CNPJ with punctuation; the same HTML has 11111111111111 in a validation script."""
    html = (
        "<script>var invalidos = ['00000000000000', '11111111111111'];</script>"
        "<p>CNPJ: 51.848.943/0001-00</p><p>51.848.943/0001-00</p><p>00.000.000/0000-00</p>"
    )
    assert cnpjs_on_site(html) == ["51848943000100"]


def test_find_cnpj_from_footer_checked_on_pncp(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no PNCP agency for the IBGE code, the site CNPJ whose corporate name the PNCP confirms is used."""
    monkeypatch.setattr(candidates, "municipality_agencies", lambda *a, **k: {"9": "CAMARA MUNICIPAL DE MACAUBAL"})

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "macaubal.sp.gov.br":
            return httpx.Response(200, text="<p>11.111.111/0001-11</p><p>CNPJ: 51.848.943/0001-00</p>")
        corporate_name = {"51848943000100": "MUNICIPIO DE MACAUBAL", "11111111000111": "OUTRO ORGAO"}
        cnpj = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"razaoSocial": corporate_name[cnpj]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        cnpj, origin = find_cnpj(CANDIDATE, client, date(2026, 12, 20), NO_PACER)
    assert cnpj == "51848943000100"
    assert origin.startswith("site footer")


def test_find_cnpj_without_confirmation_finds_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """A site CNPJ that the PNCP does not know or registers under another name is not accepted."""
    monkeypatch.setattr(candidates, "municipality_agencies", lambda *a, **k: {})

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "macaubal.sp.gov.br":
            return httpx.Response(200, text="<p>CNPJ: 51.848.943/0001-00</p>")
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        cnpj, origin = find_cnpj(CANDIDATE, client, date(2026, 12, 20), NO_PACER)
    assert cnpj is None
    assert "no site CNPJ" in origin


def _result(
    verdict: Verdict, findings: list[Finding], postings: tuple[str, ...] = ("07/12/2026 às 09h00",)
) -> CityResult:
    """Verification result with the given verdict.

    Args:
        verdict: Verdict of the city.
        findings: Findings.
        postings: ``Postagem`` field of each notice, as the portal shows it.

    Returns:
        The result.
    """
    notices = [
        Notice(i, f"Edital {i}", "", {"Postagem": p} if p else {}, "Aberto", None, False)
        for i, p in enumerate(postings, start=1)
    ]
    return CityResult("Macaubal", CANDIDATE.host, verdict, 924, 924, 19, findings, [], notices)


@pytest.mark.parametrize(
    ("verdict", "findings", "approved", "reason"),
    [
        (Verdict.OK, [Finding(Verdict.OK, "contract", "note")], True, ""),
        (Verdict.CONFIRMED_EMPTY, [], False, "notice module without any notice"),
        (
            Verdict.SUSPICIOUS,
            [Finding(Verdict.SUSPICIOUS, "structure", "class ed_item missing")],
            False,
            "verdict suspicious: class ed_item missing",
        ),
        (
            Verdict.ERROR,
            [Finding(Verdict.OK, "contract", "note"), Finding(Verdict.ERROR, "structure", "0 listing areas")],
            False,
            "verdict error: 0 listing areas",
        ),
    ],
)
def test_evaluate_approves_only_ok(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    verdict: Verdict,
    findings: list[Finding],
    approved: bool,
    reason: str,
) -> None:
    """Only an ok verdict approves; the CNPJ is looked for only for an approved candidate."""
    looked_up: list[str] = []
    monkeypatch.setattr(candidates, "collect_city", lambda host, folder: Collection())
    monkeypatch.setattr(candidates, "verify_city", lambda *a, **k: _result(verdict, findings))

    def find(candidate: Candidate, *_: object) -> tuple[str, str]:
        looked_up.append(candidate.ibge)
        return "51848943000100", "PNCP"

    monkeypatch.setattr(candidates, "find_cnpj", find)
    evaluation = evaluate(CANDIDATE, tmp_path, date(2026, 12, 20))
    assert (evaluation.approved, evaluation.reason) == (approved, reason)
    assert evaluation.verdict == verdict.value
    assert looked_up == (["3528106"] if approved else [])
    assert evaluation.cnpj == ("51848943000100" if approved else None)


@pytest.mark.parametrize(
    ("postings", "reason"),
    [
        (("31/05/2019 às 13h00", "29/05/2019"), "stalled module: latest notice posted on 2019-05-31"),
        (("", "sem data"), "no notice with a readable posted date"),
    ],
)
def test_stalled_module_is_not_approved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, postings: tuple[str, ...], reason: str
) -> None:
    """Ok verdict with no notice posted in the last year: Campo Belo was like this on 2026-12-20, since 2019-05-31."""
    monkeypatch.setattr(candidates, "collect_city", lambda host, folder: Collection())
    monkeypatch.setattr(candidates, "verify_city", lambda *a, **k: _result(Verdict.OK, [], postings))
    monkeypatch.setattr(candidates, "find_cnpj", lambda *a: pytest.fail("CNPJ looked for for a stalled module"))
    evaluation = evaluate(CANDIDATE, tmp_path, date(2026, 12, 20))
    assert (evaluation.approved, evaluation.reason) == (False, reason)


def test_posted_at_the_deadline_still_approves(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A notice posted exactly 365 days ago still counts as a module in use; one day more does not."""
    monkeypatch.setattr(candidates, "collect_city", lambda host, folder: Collection())
    monkeypatch.setattr(candidates, "find_cnpj", lambda *a: ("1", "PNCP"))
    monkeypatch.setattr(candidates, "verify_city", lambda *a, **k: _result(Verdict.OK, [], ("20/12/2025",)))
    assert evaluate(CANDIDATE, tmp_path, date(2026, 12, 20)).approved
    assert not evaluate(CANDIDATE, tmp_path, date(2026, 12, 21)).approved


def test_yaml_line_in_cities_format() -> None:
    """The printed line is valid YAML, with the fields of ``cities.yaml``; no CNPJ becomes ``null``."""
    evaluation = Evaluation("Alto Alegre", "SP", "https://www.altoalegre.sp.gov.br", "3501103", approved=True)
    assert yaml.safe_load(yaml_line(evaluation)) == [
        {
            "name": "Alto Alegre",
            "state": "SP",
            "host": "https://www.altoalegre.sp.gov.br",
            "ibge": "3501103",
            "cnpj": None,
        }
    ]


def test_read_candidates(tmp_path: Path) -> None:
    """The host keeps only scheme and domain; a candidate without a valid IBGE code is an error."""
    path = tmp_path / "c.yaml"
    path.write_text("candidates:\n- {host: 'https://www.x.sp.gov.br/portal/diario-oficial', ibge: '3500105'}\n")
    assert read_candidates(path) == [Candidate("https://www.x.sp.gov.br", "3500105")]
    path.write_text("candidates:\n- {host: 'https://www.x.sp.gov.br', ibge: '35001'}\n")
    with pytest.raises(ValueError):
        read_candidates(path)


def test_run_skips_cities_already_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A candidate with the same domain (with or without www) or the same IBGE code as a current city is not tested."""
    cities = tmp_path / "cities.yaml"
    cities.write_text(
        "cities:\n- {name: A, state: SP, host: 'https://www.a.sp.gov.br', ibge: '3500001', cnpj: null}\n",
        encoding="utf-8",
    )
    path = tmp_path / "candidates.yaml"
    path.write_text(
        "candidates:\n"
        "- {host: 'https://a.sp.gov.br', ibge: '3500009'}\n"
        "- {host: 'https://www.outro.sp.gov.br', ibge: '3500001'}\n"
        "- {host: 'https://www.b.sp.gov.br', ibge: '3500002'}\n"
        "- {host: 'https://www.c.sp.gov.br', ibge: '3500003'}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(candidates, "municipality_from_ibge", lambda ibge, client: (f"City {ibge[-1]}", "SP"))
    monkeypatch.setattr(
        candidates, "evaluate", lambda c, folder, today: Evaluation(c.name, c.state, c.host, c.ibge, "ok", 3, True)
    )
    evaluations = run_candidates(cities, path, tmp_path / "output", limit=1)
    assert [e.host for e in evaluations] == ["https://www.b.sp.gov.br"]
    assert json.loads((tmp_path / "output" / "candidates.json").read_text(encoding="utf-8"))[0]["name"] == "City 2"


def test_report_separates_approved_and_rejected() -> None:
    """The report has the lines of the approved candidates and the reason for each rejection."""
    text = report(
        [
            Evaluation("B", "SP", "https://www.b.sp.gov.br", "3500002", "ok", 10, True, cnpj="1"),
            Evaluation("C", "SP", "https://www.c.sp.gov.br", "3500003", "error", None, False, "verdict error: 404"),
        ]
    )
    assert text.splitlines()[0] == "1 of 2 candidates approved"
    assert '  - {name: B, state: SP, host: "https://www.b.sp.gov.br", ibge: "3500002", cnpj: "1"}' in text
    assert "  C/SP https://www.c.sp.gov.br: verdict error: 404" in text


def test_script_reads_the_querido_diario_scraper() -> None:
    """Instar scraper of Itapuí in Querido Diário (main branch, read on 2026-12-20)."""
    content = (
        "class SpItapuiSpider(BaseInstarSpider):\n"
        '    TERRITORY_ID = "3522901"\n'
        '    name = "sp_itapui"\n'
        '    base_url = "https://www.itapui.sp.gov.br/portal/diario-oficial"\n'
    )
    script = _script()
    assert script.candidate(content, "sp/sp_itapui.py") == {
        "host": "https://www.itapui.sp.gov.br",
        "ibge": "3522901",
        "origin": "sp/sp_itapui.py",
    }
    assert script.candidate(content + '    base_url = "https://outro"\n', "x.py") is None
