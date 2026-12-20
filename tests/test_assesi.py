"""Assesi listing and export, on pages saved from real sites on 2026-12-20, and mutations of them.

Tartarugalzinho (AP) is complete: 7 pages, 128 notices and the export of the whole list. Tacima (PB) has 3 notices
on one page, Serraria (PB) a module without notices.
"""

from __future__ import annotations

import dataclasses
import gzip
import json
import re
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from sentinela import assesi, portals, runner
from sentinela.assesi_verification import verify_assesi
from sentinela.collection import Collection, collect_assesi, read_stored_assesi
from sentinela.instar import StructureError
from sentinela.listing import build_list
from sentinela.models import CityResult, Verdict

FIXTURES = Path(__file__).parent / "fixtures" / "assesi"
HOST = "https://www.tartarugalzinho.ap.gov.br"


def _fixture(name: str) -> bytes:
    """Read a saved response.

    Args:
        name: File name in ``tests/fixtures/assesi``, without ``.gz``.

    Returns:
        The bytes as the site sent them.
    """
    return gzip.decompress((FIXTURES / f"{name}.gz").read_bytes())


def _site(pages: list[bytes], export: bytes) -> Callable[[httpx.Request], httpx.Response]:
    """A fake Assesi site that serves the given pages and export.

    Args:
        pages: HTML of each page, from the first.
        export: Body of the JSON export.

    Returns:
        The handler for ``httpx.MockTransport``.
    """

    def respond(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, content=_fixture("robots.txt"))
        if path == assesi.LISTING_PATH:
            index = int(request.url.params.get("pagina", "0"))
            return httpx.Response(200, content=pages[index]) if index < len(pages) else httpx.Response(404)
        if path == "/relatorio.php" and request.url.params.get("exp") == "json":
            return httpx.Response(200, content=export)
        return httpx.Response(404)

    return respond


def _collect(tmp_path: Path, pages: list[bytes], export: bytes) -> CityResult:
    """Collect and verify a fake site.

    Args:
        tmp_path: Where the raw responses go.
        pages: HTML of each page.
        export: Body of the JSON export.

    Returns:
        The verification result.
    """
    with httpx.Client(transport=httpx.MockTransport(_site(pages, export)), follow_redirects=True) as client:
        collection = collect_assesi(HOST, tmp_path / "city", pause=0, client=client)
    return verify_assesi("Tartarugalzinho", HOST, collection.pages, collection.export, None, None, collection.findings)


def _tartarugalzinho() -> tuple[list[bytes], bytes]:
    """The 7 saved pages of Tartarugalzinho and its export."""
    return [_fixture(f"tartarugalzinho_p{n}.html") for n in range(1, 8)], _fixture("tartarugalzinho_export.json")


def test_real_city_with_seven_pages_is_ok(tmp_path: Path) -> None:
    """128 notices over 7 pages, three counts per page and the export item by item: ``ok``, with nothing to note."""
    pages, export = _tartarugalzinho()
    result = _collect(tmp_path, pages, export)
    assert (result.verdict, result.reported_total, result.extracted_count, result.page_count) == (
        Verdict.OK,
        128,
        128,
        7,
    )
    assert result.findings == []
    notice = result.notices[0]
    assert notice.fields["Nº Processo"] and notice.description == notice.fields["Objeto"]
    assert notice.status in {"ABERTA", "FECHADA", "FRACASSADA", "CANCELADA", "REVOGADA"}


def test_stored_collection_reads_back_the_same(tmp_path: Path) -> None:
    """``reverify`` reads the stored pages and export and reaches the same result without the network."""
    pages, export = _tartarugalzinho()
    live = _collect(tmp_path, pages, export)
    stored = read_stored_assesi(tmp_path / "city", HOST)
    again = verify_assesi("Tartarugalzinho", HOST, stored.pages, stored.export)
    assert (again.verdict, [n.portal_id for n in again.notices]) == (live.verdict, [n.portal_id for n in live.notices])


def test_single_page_city_is_ok(tmp_path: Path) -> None:
    """Tacima: 3 notices and no pagination."""
    result = _collect(tmp_path, [_fixture("tacima_p1.html")], _fixture("tacima_export.json"))
    assert (result.verdict, result.extracted_count, result.findings) == (Verdict.OK, 3, [])


def test_module_without_notices_is_confirmed_empty(tmp_path: Path) -> None:
    """Serraria: the site's message, no table, no link, and an empty export."""
    result = _collect(tmp_path, [_fixture("serraria_p1.html")], _fixture("serraria_export.json"))
    assert result.verdict == Verdict.CONFIRMED_EMPTY


def test_empty_message_with_an_export_that_has_items_is_an_error(tmp_path: Path) -> None:
    """The page says there is nothing, the export disagrees: never empty by elimination."""
    result = _collect(tmp_path, [_fixture("serraria_p1.html")], _fixture("tacima_export.json"))
    assert result.verdict == Verdict.ERROR


def test_filter_without_results_is_an_error(tmp_path: Path) -> None:
    """The "no record for the option selected" page is not the empty module: no total, so an error."""
    result = _collect(tmp_path, [_fixture("tacima_filter_no_match.html")], _fixture("tacima_export.json"))
    assert result.verdict == Verdict.ERROR
    assert "total" in {f.rule for f in result.findings}


def _replace_in(
    page: int, old: str, new: str, count: int = 1
) -> Callable[[list[bytes], bytes], tuple[list[bytes], bytes]]:
    """A mutation that replaces text in one page.

    Args:
        page: Page, from 1.
        old: Regular expression to replace.
        new: Replacement.
        count: How many occurrences (0 = all).

    Returns:
        The mutation.
    """

    def mutate(pages: list[bytes], export: bytes) -> tuple[list[bytes], bytes]:
        changed = list(pages)
        html = changed[page - 1].decode("utf-8")
        mutated = re.sub(old, new, html, count=count, flags=re.S)
        assert mutated != html, f"mutation did not apply on page {page}: {old}"
        changed[page - 1] = mutated.encode("utf-8")
        return changed, export

    return mutate


def _change_export(
    change: Callable[[list[dict[str, str]]], list[dict[str, str]] | object],
) -> Callable[..., tuple[list[bytes], bytes]]:
    """A mutation of the export.

    Args:
        change: Receives the items and returns the new JSON content.

    Returns:
        The mutation.
    """

    def mutate(pages: list[bytes], export: bytes) -> tuple[list[bytes], bytes]:
        items = json.loads(export)
        return pages, json.dumps(change(items), ensure_ascii=False).encode("utf-8")

    return mutate


def _set(items: list[dict[str, str]], index: int, key: str, value: str) -> list[dict[str, str]]:
    """Change one field of one export item.

    Args:
        items: Export items.
        index: Item to change.
        key: Field.
        value: New value.

    Returns:
        The items.
    """
    items[index] = {**items[index], key: value}
    return items


_ROW = r"<tr style=''>\s*<td data-title='Modalidade'.*?</tr>"
MUTATIONS: dict[str, Callable[[list[bytes], bytes], tuple[list[bytes], bytes]]] = {
    "first row of a middle page removed": _replace_in(4, _ROW, ""),
    "last row of the last page removed": _replace_in(7, r"(.*)" + _ROW, r"\1"),
    "detail link of one row removed": _replace_in(3, r"<a href='licitacaolista\?id=\d+'", "<a href='#'"),
    "microdata of one row removed": _replace_in(5, r"(<td data-title='Nº Processo'[^>]*?) itemprop='bidID'", r"\1"),
    "subject changed in the last row of a page": _replace_in(
        2, r"(.*<td data-title='Objeto'[^>]*>\s*)", r"\1ALTERADO "
    ),
    "status changed in a middle row": _replace_in(6, r"(<td data-title='Situação'[^>]*>\s*)\w+", r"\1SUSPENSA"),
    "total missing from one page": _replace_in(3, r"Foram encontradas \d+ registros", "Foram encontrados"),
    "total changed on the first page": _replace_in(
        1, r"Foram encontradas 128 registros", "Foram encontradas 120 registros"
    ),
    "column label renamed": _replace_in(2, r"data-title='Situação'", "data-title='Status'", count=0),
    "table id changed": _replace_in(4, r"id='licitacaolista'", "id='lista'"),
    "export link removed": _replace_in(1, r"relatorio\.php\?[^'\"]*exp=json", "relatorio.php?x", count=0),
    "export missing its last item": _change_export(lambda items: items[:-1]),
    "export with one item repeated in place of another": _change_export(lambda items: [items[0], *items[:-1]]),
    "export with an opening date changed": _change_export(lambda items: _set(items, 64, "Abertura", "01/01/2001")),
    "export with a status changed": _change_export(lambda items: _set(items, 127, "Situação", "ABERTA X")),
    "export that is an object": _change_export(lambda items: {"items": items}),
    "export without a key": _change_export(
        lambda items: [{k: v for k, v in i.items() if k != "Abertura"} for i in items]
    ),
    "export empty": _change_export(lambda items: []),
}
"""Changes that a real problem could cause: none of them may leave the city ``ok``."""


@pytest.mark.parametrize("name", MUTATIONS)
def test_no_mutation_comes_out_ok(name: str, tmp_path: Path) -> None:
    """Every mutation of the real complete city is caught."""
    pages, export = MUTATIONS[name](*_tartarugalzinho())
    result = _collect(tmp_path, pages, export)
    assert result.verdict in {Verdict.ERROR, Verdict.SUSPICIOUS}, (name, result.findings)


def test_missing_last_page_is_a_pagination_error(tmp_path: Path) -> None:
    """The site stops answering after page 6: the total calls for 7."""
    pages, export = _tartarugalzinho()
    result = _collect(tmp_path, pages[:6], export)
    assert result.verdict == Verdict.ERROR
    assert {"collection", "pagination"} & {f.rule for f in result.findings}


def test_export_that_is_not_json_is_a_structure_error() -> None:
    """An HTML error page where the JSON should be."""
    with pytest.raises(StructureError):
        assesi.read_export(b"<html>erro</html>")


def test_export_link_is_read_from_the_page_and_never_built() -> None:
    """Only the unfiltered JSON link counts; its signature is kept as the page gives it."""
    link = assesi.export_link(_fixture("tartarugalzinho_p1.html").decode("utf-8"), HOST)
    assert (
        link is not None and link.startswith(f"{HOST}/relatorio.php?id=14&rel=&val=&sig=") and link.endswith("exp=json")
    )


def test_assesi_city_goes_through_the_run_the_reverify_and_the_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A city with ``portal: assesi`` in ``cities.yaml``: the run records the portal, ``reverify`` reaches the same
    verdict from the stored files, and the notice list links to the site's detail page."""
    pages, export = _tartarugalzinho()

    def fake_collect(host: str, folder: Path) -> Collection:
        with httpx.Client(transport=httpx.MockTransport(_site(pages, export)), follow_redirects=True) as client:
            return collect_assesi(host, folder, pause=0, client=client)

    assesi_portal = portals.PORTALS["assesi"]
    monkeypatch.setitem(portals.PORTALS, "assesi", dataclasses.replace(assesi_portal, collect=fake_collect))
    cities = tmp_path / "cities.yaml"
    cities.write_text(
        f'cities:\n  - {{name: Tartarugalzinho, state: AP, host: "{HOST}", cnpj: null, portal: assesi}}\n',
        encoding="utf-8",
    )
    data = tmp_path / "data"
    run_dir = runner.collect(cities, data, None, with_pncp=False, concurrent=1)
    first = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))["cities"][0]
    assert (first["portal"], first["verdict"], first["extracted_count"]) == ("assesi", "ok", 128)
    runner.reverify(run_dir, data)
    again = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))["cities"][0]
    assert (again["verdict"], again["findings"]) == ("ok", first["findings"])
    page = build_list(cities, data, tmp_path / "site").read_text(encoding="utf-8")
    assert f"{HOST}/licitacaolista?id=" in page and "/portal/editais/" not in page


def test_unknown_portal_in_the_cities_file_is_refused() -> None:
    """A typo in ``portal:`` stops the run instead of reading the site as Instar."""
    with pytest.raises(ValueError, match="unknown portal"):
        portals.portal_of({"name": "X", "portal": "asessi"})


def _riachao() -> tuple[list[bytes], bytes]:
    """The 15 pages of Riachão (PB) collected on 2026-12-20 and its export: 286 notices, 24 without opening date."""
    return [_fixture(f"riachao_p{n}.html") for n in range(1, 16)], _fixture("riachao_export.json")


def test_opening_shown_as_the_unix_epoch_is_an_empty_date(tmp_path: Path) -> None:
    """Riachão shows "31/12/1969" where the export has no opening date: the two readings agree on an empty date."""
    pages, export = _riachao()
    result = _collect(tmp_path, pages, export)
    assert (result.verdict, result.extracted_count, result.findings) == (Verdict.OK, 286, [])
    assert sum(1 for n in result.notices if n.fields["Abertura"] == "") == 24


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (r"(<td data-title='Abertura'[^>]*>\s*)\d{2}/\d{2}/\d{4}", r"\g<1>31/12/1970"),
        (r"(<td data-title='Abertura'[^>]*>\s*)\d{2}/\d{2}/\d{4}", r"\g<1>31/12/1969"),
        (r"(<td data-title='Publicação'[^>]*>\s*)\d{2}/\d{2}/\d{4}", r"\g<1>2026-12-01"),
    ],
)
def test_a_changed_date_is_caught(old: str, new: str, tmp_path: Path) -> None:
    """A date the export does not have, the epoch where the export has a date, or a date in another format."""
    pages, export = _replace_in(1, old, new)(*_riachao())
    assert _collect(tmp_path, pages, export).verdict == Verdict.ERROR
