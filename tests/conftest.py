"""Saved real pages, and a one-page city built from them for the tests."""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest

from sentinela.instar import StructureError, read_csv, read_page
from sentinela.models import CityResult, CsvRow
from sentinela.verification import verify_city

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any real HTTP request in a test fail at once: the tests use fake transports, never a portal or the PNCP.

    Args:
        monkeypatch: pytest fixture.
    """

    def refuse(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"test tried the network: {request.method} {request.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)


def read_fixture(name: str) -> str:
    """Read a saved page as text.

    Args:
        name: File name in ``tests/fixtures``.

    Returns:
        The content decoded as UTF-8.
    """
    return (FIXTURES / name).read_text(encoding="utf-8")


def read_fixture_bytes(name: str) -> bytes:
    """Read a saved file as bytes.

    Args:
        name: File name in ``tests/fixtures``.

    Returns:
        The file bytes.
    """
    return (FIXTURES / name).read_bytes()


def as_single_page(html: str) -> str:
    """Turn a full page (50 items) into a single-page listing.

    Replaces the reported total with 50 and removes the pagination field, so that the
    real page alone makes a consistent city.

    Args:
        html: HTML of page 1 of a longer listing.

    Returns:
        The adjusted HTML.
    """
    html = re.sub(r'(<span class="sw_qtde_resultados">)\d+(</span>)', r"\g<1>50\g<2>", html, count=1)
    return re.sub(r'<input type="number"[^>]*id="campoPaginacao"[^>]*>', "", html, count=1)


def verify_single_page(html: str, csv: bytes | None) -> CityResult:
    """Read and verify a city with a single page.

    Args:
        html: HTML of the only page.
        csv: Bytes of the page's CSV, or ``None`` to simulate a missing CSV.

    Returns:
        The verification result.

    Raises:
        StructureError: If the page has no listing area.
    """
    page = read_page(html, "https://example/portal/editais/1", 1)
    lines: list[CsvRow] | StructureError
    if csv is None:
        lines = StructureError("CSV not downloaded")
    else:
        try:
            lines = read_csv(csv)
        except StructureError as error:
            lines = error
    return verify_city("Test", "https://example", [page], [lines])


@pytest.fixture
def single_page() -> str:
    """Real page 1 of Andradina (2026-12-18), adjusted to a single page."""
    return as_single_page(read_fixture("andradina_p1.html"))


@pytest.fixture
def single_page_csv() -> bytes:
    """Real CSV of page 1 of Andradina, downloaded in the same session as the page."""
    return read_fixture_bytes("andradina_p1.csv")
