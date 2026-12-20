"""Collection with fake HTTP: robots, redirects and network failures."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from conftest import read_fixture, read_fixture_bytes

from sentinela.collection import Collection, collect_city
from sentinela.models import Verdict
from sentinela.verification import verify_city

HOST = "https://exemplo.sp.gov.br"


def _client(respond: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    """HTTP client with a fake transport.

    Args:
        respond: Function that takes the request and returns the response.

    Returns:
        The client.
    """
    return httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True)


def _inocencia_portal(request: httpx.Request) -> httpx.Response:
    """Fake portal with the real Inocência page and a CSV consistent with it.

    Args:
        request: HTTP request.

    Returns:
        The response.
    """
    if request.url.path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nDisallow: /editais/\n")
    if request.url.path.startswith("/portal/editais/1/"):
        return httpx.Response(200, text=read_fixture("inocencia_p1.html"))
    if request.url.path == "/csv.php":
        header = read_fixture_bytes("andradina_p1.csv").splitlines(keepends=True)[0]
        line = (
            "Contratação de diversos profissionais para ministrar aulas para crianças, adolescentes "
            "e idosos incluídos no programa ;;;;36/2016;10/03/2016;10/03/2016;Pregão Presencial;-;;;;\r\n"
        )
        return httpx.Response(200, content=header + line.encode("utf-8"))
    return httpx.Response(404)


def test_collection_of_one_real_page(tmp_path: Path) -> None:
    """A consistent page and CSV come out ``ok`` and the responses are stored."""
    with _client(_inocencia_portal) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    result = verify_city("Inocência", HOST, collection.pages, collection.csvs, collection_findings=collection.findings)
    assert result.verdict == Verdict.OK, result.findings
    assert sorted(p.name for p in tmp_path.iterdir()) == ["csv_001.csv.gz", "page_001.html.gz"]


def test_robots_that_forbids_the_listing_stops_the_collection(tmp_path: Path) -> None:
    """If robots.txt forbids the listing, nothing is downloaded and the city comes out as an error."""

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /portal/\n")
        raise AssertionError(f"should not request {request.url}")

    with _client(respond) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    assert [f.rule for f in collection.findings] == ["robots"]
    result = verify_city("X", HOST, collection.pages, collection.csvs, collection_findings=collection.findings)
    assert result.verdict == Verdict.ERROR


def test_redirect_to_page_404_is_an_error(tmp_path: Path) -> None:
    """A portal without the module redirects to ``/?pagina=404`` with 200; that is an error, not an empty list."""

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path.startswith("/portal/editais/"):
            return httpx.Response(302, headers={"Location": f"{HOST}/?pagina=404"})
        return httpx.Response(200, text="<html>Página não encontrada</html>")

    with _client(respond) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    assert [f.rule for f in collection.findings] == ["collection"]
    assert "redirected" in collection.findings[0].detail


def test_server_error_is_an_error(tmp_path: Path) -> None:
    """HTTP 500 on the listing stops the collection with an error."""

    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404 if request.url.path == "/robots.txt" else 500)

    with _client(respond) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    result = verify_city("X", HOST, collection.pages, collection.csvs, collection_findings=collection.findings)
    assert result.verdict == Verdict.ERROR


def _crashes(url_path: str, times: int) -> tuple[Callable[[httpx.Request], httpx.Response], list[str]]:
    """Inocência portal where the first ``times`` connections to a path drop without a response.

    Reproduces the failure of the scheduled collection of 2026-12-19, in which the CSV of page 14 of Candeias came
    back as "Server disconnected without sending a response".

    Args:
        url_path: Path whose connection drops (``/csv.php``, ``/robots.txt`` or the listing prefix).
        times: How many times the connection drops before the portal answers.

    Returns:
        The response function and the list of requested paths, in order.
    """
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path.startswith(url_path) and requests.count(request.url.path) <= times:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=request)
        return _inocencia_portal(request)

    return respond, requests


def _verify(collection: Collection) -> Verdict:
    """Verdict of the fake Inocência collection.

    Args:
        collection: Result of ``collect_city``.

    Returns:
        The verdict of the verification.
    """
    result = verify_city("Inocência", HOST, collection.pages, collection.csvs, collection_findings=collection.findings)
    return result.verdict


@pytest.mark.parametrize(
    ("url_path", "label"),
    [("/csv.php", "CSV of page 1"), ("/portal/editais/1/", "page 1"), ("/robots.txt", "robots.txt")],
)
def test_connection_drop_gets_one_retry_with_a_note(tmp_path: Path, url_path: str, label: str) -> None:
    """A connection that drops once is requested again; the city comes out ``ok`` and the note says what happened."""
    respond, requests = _crashes(url_path, times=1)
    with _client(respond) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    assert _verify(collection) == Verdict.OK
    assert sum(p.startswith(url_path) for p in requests) == 2
    assert [(f.severity, f.rule) for f in collection.findings] == [(Verdict.OK, "collection")]
    assert collection.findings[0].detail.startswith(f"{label}: downloaded on the 2nd attempt (Server disconnected")


def test_connection_drop_twice_is_an_error(tmp_path: Path) -> None:
    """If the second attempt also drops, there is no third: the CSV stays undownloaded and the city is an error."""
    respond, requests = _crashes("/csv.php", times=2)
    with _client(respond) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    assert requests.count("/csv.php") == 2
    assert collection.findings == []
    assert _verify(collection) == Verdict.ERROR


def test_http_status_gets_no_retry(tmp_path: Path) -> None:
    """HTTP 500 is an answer from the portal, not a connection drop: a single request, and the city is an error."""
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(500) if request.url.path == "/csv.php" else _inocencia_portal(request)

    with _client(respond) as client:
        collection = collect_city(HOST, tmp_path, pause=0, client=client)
    assert requests.count("/csv.php") == 1
    assert _verify(collection) == Verdict.ERROR
