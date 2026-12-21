"""Queries to the PNCP, Brazil's national procurement portal: pacing, retries and the check of each answer.

It only downloads records; ``pncp_match`` turns them into purchases and matches them to the notices.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

QUERY_URL = "https://www.pncp.gov.br/api/consulta/v1/contratacoes/publicacao"
"""With ``www.``: since 2026-12-19, ``pncp.gov.br`` serves a certificate valid only for ``www.pncp.gov.br``."""
METHODS = range(1, 21)
"""Codes of ``/api/pncp/v1/modalidades``, all active on 2026-12-18."""
PAGE_SIZE = 50
"""Largest size the API accepts (100 returns HTTP 400, checked on 2026-12-18)."""
ATTEMPTS = 6
"""Attempts of each query when the API answers 429 or 5xx, or the connection drops."""
STATUS_TO_RETRY = frozenset({429, 500, 502, 503, 504})
"""Rate limit (429) and server errors that the API returns without saying anything about the query."""
CONNECTION_DROPS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
"""Network failures that get a retry: none of them carries a response from the API."""
MIN_WAIT = 5.0
"""Seconds to wait before retrying, when the API sends no ``Retry-After``; doubles on every attempt."""
MAX_WAIT = 60.0
"""Cap on the wait between attempts, in seconds."""
INTERVAL = 2.5
"""Minimum seconds between the start of two requests to the PNCP, counting every thread.

The API sends no ``Retry-After`` and does not state its limit. Measured on 2026-12-20, from a machine in Brazil: with
2 s between requests, 45 in a row without a 429; with about 1.5 s (the old 1 s pause plus the response), 429 from the
8th on; in a burst, from the 13th on, and the API answered again about 40 s later.
"""


class Pacer:
    """Spaces the requests to the PNCP: each one starts at least ``interval`` seconds after the previous one.

    It is shared between threads, because the API limit applies to the source address, not to the query.
    """

    def __init__(self, interval: float) -> None:
        """Create the pacer with no request made.

        Args:
            interval: Seconds between the start of two requests.
        """
        self.interval = interval
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        """Reserve the next slot and sleep until it."""
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next)
            self._next = slot + self.interval
        if slot > now:
            time.sleep(slot - now)


PACER = Pacer(INTERVAL)
"""Single pacer for every request to the PNCP in this process."""


@dataclass
class Usage:
    """What the queries of one agency cost: requests made, retries by reason and total time."""

    requests: int = 0
    retries: dict[str, int] = field(default_factory=dict)
    seconds: float = 0.0

    def retry(self, reason: str) -> None:
        """Count one retry.

        Args:
            reason: HTTP status (e.g. ``"429"``) or name of the connection drop.
        """
        self.retries[reason] = self.retries.get(reason, 0) + 1


def _query(
    client: httpx.Client,
    params: dict[str, str | int],
    pacer: Pacer,
    usage: Usage | None = None,
) -> httpx.Response:
    """Send one query to the PNCP, waiting and retrying on 429, 5xx and connection drops.

    Args:
        client: HTTP client.
        params: Query parameters.
        pacer: Spacing between requests.
        usage: Where to count requests and retries, if given.

    Returns:
        The final response, which may be 429 or 5xx if the attempts run out.

    Raises:
        httpx.HTTPError: If the last attempt ends in a connection drop, or in another network failure.
    """
    usage = usage or Usage()
    backoff = 0.0
    for attempt in range(1, ATTEMPTS + 1):
        last = attempt == ATTEMPTS
        if backoff:
            time.sleep(backoff)
        pacer.wait()
        usage.requests += 1
        try:
            response = client.get(QUERY_URL, params=params)
        except CONNECTION_DROPS as error:
            if last:
                raise
            usage.retry(type(error).__name__)
            backoff = min(max(backoff * 2, MIN_WAIT), MAX_WAIT)
            continue
        if response.status_code not in STATUS_TO_RETRY or last:
            return response
        usage.retry(str(response.status_code))
        indicated = response.headers.get("Retry-After", "")
        backoff = float(indicated) if indicated.isdigit() else min(max(backoff * 2, MIN_WAIT), MAX_WAIT)
    raise AssertionError("unreachable: the last attempt always returns or raises")


def _method_records(
    client: httpx.Client,
    pacer: Pacer,
    usage: Usage,
    scope: dict[str, str],
    start: date,
    end: date,
    method: int,
) -> tuple[list[dict[str, Any]], str | None]:
    """Read every page of one procurement method and check them against the total the API reports.

    Args:
        client: HTTP client.
        pacer: Spacing between requests.
        usage: Where to count requests and retries.
        scope: ``{"cnpj": ...}`` or ``{"uf": ...}``.
        start: First day of the publication window.
        end: Last day of the window.
        method: Code of the procurement method.

    Returns:
        The records and ``None``; or no records and the failure, so a partial reading is never kept.
    """
    records: list[dict[str, Any]] = []
    page, total_pages, total = 1, 1, 0
    while page <= total_pages:
        params: dict[str, str | int] = {
            "dataInicial": start.strftime("%Y%m%d"),
            "dataFinal": end.strftime("%Y%m%d"),
            "codigoModalidadeContratacao": method,
            **scope,
            "pagina": page,
            "tamanhoPagina": PAGE_SIZE,
        }
        try:
            response = _query(client, params, pacer, usage)
        except httpx.HTTPError as error:
            return [], f"method {method}, page {page}: {error}"
        if response.status_code == 204:
            if page == 1:
                return [], None
            break
        if response.status_code != 200:
            return [], f"method {method}, page {page}: HTTP {response.status_code}"
        try:
            data = response.json()
        except ValueError as error:
            return [], f"method {method}, page {page}: unreadable JSON ({error})"
        if not isinstance(data.get("totalRegistros"), int):
            return [], f"method {method}, page {page}: no totalRegistros in the answer"
        total_pages = int(data.get("totalPaginas") or 1)
        total = data["totalRegistros"]
        records.extend(data.get("data") or [])
        page += 1
    distinct = {r.get("numeroControlePNCP") for r in records}
    if not len(records) == total == len(distinct):
        return [], f"method {method}: read {len(records)} records ({len(distinct)} distinct), the API reports {total}"
    return records, None


def query_records(
    scope: dict[str, str],
    start: date,
    end: date,
    pacer: Pacer = PACER,
    client: httpx.Client | None = None,
    usage: Usage | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Download from the PNCP the purchase records of one agency or one state in a date window.

    The API requires the procurement method, so the search goes through all of them. HTTP 204 is the "no results"
    the API returns; any other status that is not 200 is a failure and is recorded. The records read for a method
    must add up to the ``totalRegistros`` the API reports for it, with no control number repeated: a page that
    shifted while the search went through the pages would otherwise lose or repeat a purchase in silence.

    Args:
        scope: The filter, ``{"cnpj": ...}`` for one agency or ``{"uf": ...}`` for every agency of a state.
        start: First day of the publication window.
        end: Last day of the window.
        pacer: Spacing between requests (the default is the single one of the process).
        client: HTTP client to use.
        usage: Where to record requests, retries and time, if given.

    Returns:
        The records as the API returns them, and the failures (procurement method and reason).
    """
    usage = usage or Usage()
    began = time.monotonic()
    own = client is None
    client = client or httpx.Client(timeout=60)
    records: list[dict[str, Any]] = []
    failures: list[str] = []
    try:
        for method in METHODS:
            method_records, failure = _method_records(client, pacer, usage, scope, start, end, method)
            if failure:
                failures.append(failure)
            else:
                records.extend(method_records)
    finally:
        usage.seconds += time.monotonic() - began
        if own:
            client.close()
    return records, failures


def agency_records(
    cnpj: str,
    start: date,
    end: date,
    pacer: Pacer = PACER,
    client: httpx.Client | None = None,
    usage: Usage | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Download from the PNCP the purchase records of one agency in a date window (``query_records`` by CNPJ).

    Args:
        cnpj: CNPJ of the agency, digits only.
        start: First day of the publication window.
        end: Last day of the window.
        pacer: Spacing between requests (the default is the single one of the process).
        client: HTTP client to use.
        usage: Where to record requests, retries and time, if given.

    Returns:
        The records as the API returns them, and the failures (procurement method and reason).
    """
    return query_records({"cnpj": cnpj}, start, end, pacer, client, usage)


def municipality_agencies(
    ibge_code: str,
    start: date,
    end: date,
    methods: tuple[int, ...] = (6, 8),
    pacer: Pacer = PACER,
) -> dict[str, str]:
    """List the agencies based in a municipality that published on the PNCP.

    Used to find the CNPJ of the city hall: the same municipality has a city council,
    local authorities, consortia and state agencies publishing with the same IBGE code.

    Args:
        ibge_code: IBGE code of the municipality, 7 digits.
        start: First day of the window.
        end: Last day of the window.
        methods: Procurement methods queried (electronic *pregão* and *dispensa* are the most common).
        pacer: Spacing between requests.

    Returns:
        CNPJ → corporate name, of the agencies found.
    """
    agencies: dict[str, str] = {}
    with httpx.Client(timeout=60) as client:
        for method in methods:
            response = _query(
                client,
                {
                    "dataInicial": start.strftime("%Y%m%d"),
                    "dataFinal": end.strftime("%Y%m%d"),
                    "codigoModalidadeContratacao": method,
                    "codigoMunicipioIbge": ibge_code,
                    "pagina": 1,
                    "tamanhoPagina": PAGE_SIZE,
                },
                pacer,
            )
            if response.status_code == 204:
                continue
            response.raise_for_status()
            for record in response.json().get("data") or []:
                agency = record.get("orgaoEntidade", {})
                agencies[agency.get("cnpj", "")] = agency.get("razaoSocial", "")
    return agencies
