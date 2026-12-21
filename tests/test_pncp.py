"""Cross-check against the PNCP and reading of the API responses."""

from __future__ import annotations

import itertools
import json
import threading
import time
from datetime import date

import httpx
import pytest

from sentinela import pncp
from sentinela.models import Notice
from sentinela.pncp_match import Purchase, cross_check_purchases, purchases_from_records
from sentinela.subject import SUBJECT_LIMIT, SubjectIndex, notice_day, subject_words

NO_PACER = pncp.Pacer(0)
"""Pacer without waiting, for the tests with a fake transport."""


def _agency_purchases(client: httpx.Client) -> tuple[list[Purchase], list[str]]:
    """Queries the purchases of agency ``1`` and converts them, as a run does.

    Args:
        client: Client with a fake transport.

    Returns:
        The purchases, and the failures of the query and of the conversion.
    """
    records, failures = pncp.agency_records("1", date(2026, 12, 1), date(2026, 12, 18), NO_PACER, client)
    purchases, rejected = purchases_from_records("1", records)
    return purchases, failures + rejected


def _notice(portal_id: int, procurement: str, process: str, method: str = "Pregão Eletrônico") -> Notice:
    """Build a minimal notice for the cross-check.

    Args:
        portal_id: Id of the notice on the portal.
        procurement: Value of ``Nº Licitação``.
        process: Value of ``Nº Processo``.
        method: Procurement method.

    Returns:
        The notice.
    """
    fields = {"Nº Licitação": procurement, "Nº Processo": process, "Modalidade": method}
    return Notice(portal_id, "t", "d", fields, "Aberto", None, False)


def _purchase(number: tuple[int, int] | None, process: tuple[int, int] | None, method: str) -> Purchase:
    """Build a PNCP purchase.

    Args:
        number: (number, year) of the purchase.
        process: (number, year) of the process.
        method: Name of the procurement method on the PNCP.

    Returns:
        The purchase.
    """
    return Purchase(f"pncp-{number}-{process}", number, process, method, "subject", "2026-12-01")


def test_matches_by_number_and_process() -> None:
    """Equal number and process match (Andradina: *pregão* 83/2026, process 104/2026)."""
    result = cross_check_purchases(
        [_notice(1, "83/2026", "104/2026")],
        [_purchase((83, 2026), (104, 2026), "Pregão - Eletrônico")],
        ("a", "b"),
    )
    assert result.matched == [("pncp-(83, 2026)-(104, 2026)", 1)]
    assert result.missing == []


def test_same_number_in_another_method_does_not_match() -> None:
    """*Dispensa* 83/2026 must not match *pregão* 83/2026 of another process."""
    result = cross_check_purchases(
        [_notice(1, "83/2026", "104/2026")],
        [_purchase((83, 2026), (1679, 2026), "Dispensa")],
        ("a", "b"),
    )
    assert result.matched == []
    assert len(result.missing) == 1
    assert result.missing_competitive == 0


def test_same_process_with_another_number_is_kept_apart() -> None:
    """Same process with another number is not a match; it goes to ``process_only`` to be checked."""
    result = cross_check_purchases(
        [_notice(7, "90/2026", "111/2026")],
        [_purchase((89, 2026), (111, 2026), "Pregão - Eletrônico")],
        ("a", "b"),
    )
    assert result.matched == []
    assert result.process_only == [("pncp-(89, 2026)-(111, 2026)", 7)]


def test_missing_pregao_counts_as_competitive() -> None:
    """A PNCP *pregão* with no notice on the portal counts among the competitive missing purchases."""
    result = cross_check_purchases([], [_purchase((89, 2026), (110, 2026), "Pregão - Eletrônico")], ("a", "b"))
    assert result.missing_competitive == 1


def test_agency_purchases_handles_204_429_and_another_agency() -> None:
    """204 is zero, 429 is retried, and a record of another CNPJ is rejected and noted."""
    calls: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        method = int(request.url.params["codigoModalidadeContratacao"])
        calls.append(method)
        if method == 6 and calls.count(6) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if method == 6:
            data = {
                "totalPaginas": 1,
                "totalRegistros": 2,
                "data": [
                    {
                        "numeroControlePNCP": "a",
                        "numeroCompra": "83",
                        "anoCompra": 2026,
                        "processo": "104/2026",
                        "modalidadeNome": "Pregão - Eletrônico",
                        "orgaoEntidade": {"cnpj": "1"},
                        "usuarioNome": "Compras.gov.br",
                    },
                    {"numeroControlePNCP": "b", "orgaoEntidade": {"cnpj": "2"}},
                ],
            }
            return httpx.Response(200, content=json.dumps(data).encode())
        return httpx.Response(204)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        purchases, failures = _agency_purchases(client)
    assert [c.number for c in purchases] == [(83, 2026)]
    assert purchases[0].process == (104, 2026)
    assert purchases[0].system == "Compras.gov.br"
    assert failures == ["record from another agency: b"]
    assert calls.count(6) == 2


def test_agency_purchases_records_unexpected_status() -> None:
    """A status that is not 200, 204 or transient becomes a failure on the first attempt, not an empty list."""
    calls: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(400)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        purchases, failures = _agency_purchases(client)
    assert purchases == []
    assert len(failures) == 20
    assert len(calls) == 20


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace the PNCP waits with a record, so the retry tests do not sleep.

    Args:
        monkeypatch: pytest fixture.

    Returns:
        The requested waits, in seconds.
    """
    waits: list[float] = []
    monkeypatch.setattr("sentinela.pncp.time.sleep", waits.append)
    return waits


@pytest.mark.parametrize("failure", [503, 502, httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_5xx_and_connection_drop_are_retried(failure: int | httpx.HTTPError, no_wait: list[float]) -> None:
    """503 or a connection drop on the first attempt: the second succeeds, with no failure, and the usage counts the
    retry."""
    calls: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        method = int(request.url.params["codigoModalidadeContratacao"])
        calls.append(method)
        if method == 6 and calls.count(6) == 1:
            if isinstance(failure, int):
                return httpx.Response(failure)
            raise failure
        return httpx.Response(204)

    usage = pncp.Usage()
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        records, failures = pncp.agency_records(
            "1", date(2026, 12, 1), date(2026, 12, 18), pacer=NO_PACER, client=client, usage=usage
        )
    assert (records, failures) == ([], [])
    assert calls.count(6) == 2
    reason = str(failure) if isinstance(failure, int) else type(failure).__name__
    assert usage.retries == {reason: 1}
    assert usage.requests == 21
    assert pncp.MIN_WAIT in no_wait


def test_503_on_every_attempt_is_a_failure(no_wait: list[float]) -> None:
    """If the 503 does not clear, each method uses up its attempts and becomes a failure; none becomes "no results"."""
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        purchases, failures = _agency_purchases(client)
    assert purchases == []
    assert failures == [f"method {m}, page 1: HTTP 503" for m in range(1, 21)]
    assert len(no_wait) == 20 * (pncp.ATTEMPTS - 1)
    assert max(no_wait) <= pncp.MAX_WAIT


def test_connection_drop_on_every_attempt_is_a_failure(no_wait: list[float]) -> None:
    """A connection that drops on every attempt becomes a failure of the method."""

    def drop(request: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("closed without a response")

    with httpx.Client(transport=httpx.MockTransport(drop)) as client:
        _, failures = _agency_purchases(client)
    assert len(failures) == 20
    assert all("closed without a response" in failure for failure in failures)


def test_unreadable_json_is_a_failure() -> None:
    """A 200 response that is not JSON becomes a failure of the method, without bringing down the agency's query."""
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"<html>"))) as client:
        purchases, failures = _agency_purchases(client)
    assert purchases == []
    assert len(failures) == 20
    assert all("unreadable JSON" in failure for failure in failures)


def _yearless_purchase(number: tuple[int, int], process: str, method: str) -> Purchase:
    """PNCP purchase with a process without the year.

    Args:
        number: (number, year) of the purchase.
        process: Process as text, without the year.
        method: Name of the procurement method on the PNCP.

    Returns:
        The purchase.
    """
    return Purchase(f"pncp-{number}-{process}", number, None, method, "subject", "2026-12-01", process)


def test_process_without_year_matches_by_process_number() -> None:
    """Januária: *pregão* 53/2026, process "185", has two notices 53/2026; only one has process 185."""
    purchase = _yearless_purchase((53, 2026), "185", "Pregão - Eletrônico")
    notices = [_notice(3244, "53/2026", "12/2026"), _notice(3308, "53/2026", "185/2026")]
    result = cross_check_purchases(notices, [purchase], ("a", "b"))
    assert result.loosely_matched == [(purchase.control_number, 3308, "process without the year")]


def test_numbers_swapped_between_purchase_and_process() -> None:
    """Januária: the PNCP says *pregão* 166/2026, process "43"; the portal has procurement 43/2026, process 166/2026."""
    purchase = _yearless_purchase((166, 2026), "43", "Pregão - Eletrônico")
    result = cross_check_purchases([_notice(3298, "43/2026", "166/2026")], [purchase], ("a", "b"))
    assert result.loosely_matched == [(purchase.control_number, 3298, "numbers swapped")]


def test_process_repeats_the_purchase_number() -> None:
    """Alto Alegre: *concorrência* 5/2026 with process "5"; the portal has 5/2026 with process 37/2026."""
    purchase = _yearless_purchase((5, 2026), "5", "Concorrência - Eletrônica")
    notices = [_notice(1006, "5/2026", "37/2026", "Concorrência Eletrônica")]
    result = cross_check_purchases(notices, [purchase], ("a", "b"))
    assert result.loosely_matched == [(purchase.control_number, 1006, "process repeats the number")]


def test_process_without_year_does_not_match_another_method() -> None:
    """*Pregão* 5/2026 on the portal does not serve for the PNCP *dispensa* 5/2026, process "5"."""
    result = cross_check_purchases(
        [_notice(9, "5/2026", "37/2026", "Pregão Eletrônico")],
        [_yearless_purchase((5, 2026), "5", "Dispensa")],
        ("a", "b"),
    )
    assert result.loosely_matched == []
    assert len(result.missing) == 1


def test_repeated_process_with_two_candidates_is_keyless() -> None:
    """Two notices 5/2026 of the same family and a process that only repeats the number: no choice is made."""
    purchase = _yearless_purchase((5, 2026), "5", "Pregão - Eletrônico")
    notices = [_notice(1, "5/2026", "10/2026"), _notice(2, "5/2026", "11/2026", "Pregão Presencial")]
    result = cross_check_purchases(notices, [purchase], ("a", "b"))
    assert result.loosely_matched == []
    assert result.keyless == [purchase.control_number]


def test_process_without_year_unlike_any_notice_is_missing() -> None:
    """Process "334" with no notice having that process nor swapped numbers: it does not match by number alone."""
    purchase = _yearless_purchase((215, 2026), "334", "Pregão - Eletrônico")
    result = cross_check_purchases([_notice(1, "215/2026", "300/2026")], [purchase], ("a", "b"))
    assert result.loosely_matched == []
    assert len(result.missing) == 1


def test_pacer_spaces_requests_from_several_threads() -> None:
    """Four threads requesting together start one by one, with the interval between them."""
    pacer = pncp.Pacer(0.1)
    starts: list[float] = []
    lock = threading.Lock()

    def fetch() -> None:
        pacer.wait()
        with lock:
            starts.append(time.monotonic())

    threads = [threading.Thread(target=fetch) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    starts.sort()
    assert all(b - a >= 0.09 for a, b in itertools.pairwise(starts))


def _dated(portal_id: int, numbers: tuple[str, str, str], day: str, description: str, method: str) -> Notice:
    """A notice with number, *edital*, process, posting date and description, as the subject pattern reads it."""
    procurement, edital, process = numbers
    fields = {"Nº Licitação": procurement, "Nº Edital": edital, "Nº Processo": process, "Modalidade": method}
    return Notice(portal_id, "", description, {**fields, "Postagem": f"{day} às 08h00"}, "Aberto", None, False)


def _record(number: str, process: str, day: str, subject: str, method: str = "Pregão - Eletrônico") -> Purchase:
    """A purchase as ``purchases_from_records`` reads it from the PNCP."""
    record = {
        "orgaoEntidade": {"cnpj": "1"},
        "numeroControlePNCP": f"1-1-{number}",
        "numeroCompra": number,
        "anoCompra": 2026,
        "processo": process,
        "modalidadeNome": method,
        "objetoCompra": subject,
        "dataPublicacaoPncp": f"{day}T10:00:00",
    }
    return purchases_from_records("1", [record])[0][0]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("87", (87, 2026)),
        ("PCE 87", (87, 2026)),
        ("139 | Processo 8271", (139, 2026)),
        ("168-1", (168, 2026)),
        ("008/2026", (8, 2026)),
        ("045/26-R", (45, 2026)),
        ("045/25", None),
        ("12.003/2026-PERP", None),
        ("", None),
    ],
)
def test_forms_of_the_purchase_number(text: str, expected: tuple[int, int] | None) -> None:
    """The forms seen on the PNCP on 2026-12-21; another year or another form has no number."""
    assert _record(text, "", "2026-12-01", "subject").number == expected


def test_swapped_numbers_with_the_year() -> None:
    """Salinas: the PNCP has purchase 98, process 178/2026; the portal, *licitação* 178/2026, process 98/2026."""
    purchase = _record("98", "178/2026", "2026-10-23", "Aquisição de equipamentos de informática")
    result = cross_check_purchases([_notice(3462, "178/2026", "98/2026")], [purchase], ("a", "b"))
    assert result.loosely_matched == [("1-1-98", 3462, "numbers swapped")]


IEPE_LICENSE = "Contratação de empresa especializada para serviços consistentes no fornecimento da licença de uso"
IEPE = [
    _dated(637, ("28/2026", "15/2026", "28/2026"), "19/05/2026", "Futura aquisição de carnes", "Pregão Eletrônico"),
    _dated(650, ("48/2026", "28/2026", "48/2026"), "30/09/2026", IEPE_LICENSE, "Pregão Eletrônico"),
]
"""Two notices of Iepê on 2026-12-21: purchase 28 of the PNCP is the second, whose ``Nº Edital`` is 28/2026."""


def test_number_repeated_months_apart_does_not_match_another_subject() -> None:
    """Iepê: purchase 28, process "28", has the numbers of a notice of May and the subject of one of September."""
    result = cross_check_purchases(IEPE, [_record("28", "28", "2026-11-26", IEPE_LICENSE)], ("a", "b"))
    assert result.loosely_matched == [("1-1-28", 650, "one number and the subject")]


def test_one_number_without_the_subject_is_missing() -> None:
    """The number in common alone proves nothing."""
    purchase = _record("28", "28", "2026-11-26", "Reforma do ginásio de esportes")
    result = cross_check_purchases(IEPE, [purchase], ("a", "b"))
    assert (result.loosely_matched, len(result.missing)) == ([], 1)


def test_the_subject_without_a_number_is_missing() -> None:
    """The same subject with no number in common is left for a person to read (Valparaíso, purchase 33)."""
    result = cross_check_purchases(IEPE, [_record("99", "100238/2026", "2026-11-26", IEPE_LICENSE)], ("a", "b"))
    assert (result.loosely_matched, len(result.missing)) == ([], 1)


def test_purchase_sent_months_late_matches_by_the_subject() -> None:
    """Avanhandava sent to the PNCP in December purchases posted since January: the subject makes up for the date."""
    subject = "Aquisição de uma van nova destinada ao setor de saúde"
    notice = _dated(1239, ("5/2026", "", "31/2026"), "23/03/2026", subject, "Pregão Eletrônico")
    result = cross_check_purchases([notice], [_record("5", "5", "2026-12-11", subject)], ("a", "b"))
    assert result.loosely_matched == [("1-1-5", 1239, "process repeats the number")]


def test_process_alone_months_apart_does_not_match_another_subject() -> None:
    """Costa Rica: *dispensa* 201, process 69/2026 (tests), is not the hats of April, which had process 69/2026."""
    notice = _dated(5029, ("18/2026", "", "69/2026"), "16/04/2026", "Aquisição de chapéus", "Dispensa de Licitação")
    purchase = _record("201", "69/2026", "2026-10-22", "Aquisição de testes psicopedagógicos", "Dispensa")
    result = cross_check_purchases([notice], [purchase], ("a", "b"))
    assert (result.process_only, len(result.missing)) == ([], 1)


def test_same_procurement_posted_twice_matches_the_first() -> None:
    """Cachoeira do Sul posted *pregão* 139/2026, process 8271/2026, twice: it is one procurement."""
    notices = [_notice(3506, "139/2026", "8271/2026"), _notice(3489, "139/2026", "8271/2026")]
    result = cross_check_purchases(notices, [_record("139 | Processo 8271", "139", "2026-11-03", "x")], ("a", "b"))
    assert result.loosely_matched == [("1-1-139 | Processo 8271", 3506, "process without the year")]


def test_a_posting_that_is_not_a_date_is_no_date() -> None:
    """An impossible or absent date leaves the notice without a day instead of stopping the cross-check."""
    assert notice_day(_dated(1, ("1/2026", "", "1/2026"), "31/02/2026", "", "Pregão")) is None
    assert notice_day(_notice(1, "1/2026", "1/2026")) is None


def test_similarity_ignores_the_system_tag_and_the_cut_word() -> None:
    """The tag of the sending system and a word cut at the limit are not part of the subject."""
    assert subject_words("[Portal de Compras Públicas] - Aquisição de feno") == {"aquisicao", "feno"}
    cut = ("feno " * 50)[: SUBJECT_LIMIT - 3] + "aqu"
    assert subject_words(cut) == {"feno"}
    assert SubjectIndex([]).similarity("a", IEPE[0]) == 0.0
