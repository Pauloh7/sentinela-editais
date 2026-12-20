"""Mutation test: plausible changes on the portal can never come out as success.

Each mutation starts from the real page and CSV (Andradina, 2026-12-18, adjusted
to a single page) or from the real empty page of Belford Roxo, and changes one thing.
The test requires the verdict to be neither ``ok`` nor ``confirmed_empty``: if a
mutation passed, the scraper would deliver wrong data as correct.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest

from conftest import as_single_page, read_fixture, read_fixture_bytes, verify_single_page
from sentinela.instar import StructureError
from sentinela.models import Verdict

Mutation = Callable[[str, bytes], tuple[str, bytes | None]]

_ITEM_START = re.compile(r'<div\s+class="ed_edital"')
_DIV_TAG = re.compile(r"<div\b|</div>")


def _blocks(html: str) -> list[tuple[int, int]]:
    """Find the start and end of each ``div.ed_edital`` by pairing the ``div`` tags.

    Args:
        html: Listing HTML.

    Returns:
        (start, end) pairs of each item, in order.
    """
    blocks = []
    for start in _ITEM_START.finditer(html):
        depth = 0
        for tag in _DIV_TAG.finditer(html, start.start()):
            depth += 1 if tag.group(0) == "<div" else -1
            if depth == 0:
                blocks.append((start.start(), tag.end()))
                break
    return blocks


def _in_item(index: int, swap: Callable[[str], str]) -> Callable[[str], str]:
    """Apply a text change only inside one item.

    Args:
        index: Item position (negative counts from the end).
        swap: Function that takes and returns the item's HTML.

    Returns:
        Function that takes and returns the HTML of the whole page.
    """
    def apply(html: str) -> str:
        start, end = _blocks(html)[index]
        return html[:start] + swap(html[start:end]) + html[end:]
    return apply


def _without_item(index: int) -> Callable[[str], str]:
    """Remove an item from the listing.

    Args:
        index: Item position (negative counts from the end).

    Returns:
        Function that takes and returns the page HTML.
    """
    def apply(html: str) -> str:
        start, end = _blocks(html)[index]
        return html[:start] + html[end:]
    return apply


def _swap_items(a: int, b: int) -> Callable[[str], str]:
    """Swap two items.

    Args:
        a: Position of the first item.
        b: Position of the second item (greater than ``a``).

    Returns:
        Function that takes and returns the page HTML.
    """
    def apply(html: str) -> str:
        blocks = _blocks(html)
        (start_a, end_a), (start_b, end_b) = blocks[a], blocks[b]
        return html[:start_a] + html[start_b:end_b] + html[end_a:start_b] + html[start_a:end_a] + html[end_b:]
    return apply


def _duplicate_first_into_second(html: str) -> str:
    """Put a copy of the first item in place of the second.

    Args:
        html: Page HTML.

    Returns:
        The HTML with the repeated item.
    """
    (start_1, end_1), (start_2, end_2) = _blocks(html)[:2]
    return html[:start_2] + html[start_1:end_1] + html[end_2:]


def _label_value(label: str, new_value: str) -> Callable[[str], str]:
    """Replace the value that comes with a label inside an item.

    Args:
        label: Label text, such as ``Nº Processo``.
        new_value: Value put in its place.

    Returns:
        Function that takes and returns the item's HTML.
    """
    pattern = re.compile(rf"({re.escape(label)}:</span>\s*<span[^>]*>)[^<]*(</span>)")
    return lambda block: pattern.sub(rf"\g<1>{new_value}\g<2>", block, count=1)


def _html_only(swap: Callable[[str], str]) -> Mutation:
    """Mutation that changes only the HTML and keeps the real CSV.

    Args:
        swap: Function that changes the HTML.

    Returns:
        The mutation.
    """
    return lambda html, csv: (swap(html), csv)


def _csv_only(swap: Callable[[list[str]], list[str]]) -> Mutation:
    """Mutation that changes only the CSV lines and keeps the real HTML.

    Args:
        swap: Function that takes and returns the physical lines of the CSV.

    Returns:
        The mutation.
    """
    def apply(html: str, csv: bytes) -> tuple[str, bytes]:
        lines = csv.decode("utf-8-sig").split("\n")
        return html, "\n".join(swap(lines)).encode("utf-8")
    return apply


def _swap_csv_fields(lines: list[str], a: int, b: int) -> list[str]:
    """Swap two fields in every data line of the CSV.

    Args:
        lines: Physical lines of the CSV.
        a: Index of the first field, counted from the end.
        b: Index of the second field, counted from the end.

    Returns:
        The changed lines.
    """
    output = [lines[0]]
    for line in lines[1:]:
        fields = line.split(";")
        if len(fields) > 12:
            fields[a], fields[b] = fields[b], fields[a]
        output.append(";".join(fields))
    return output


PAGE_MUTATIONS: dict[str, Mutation] = {
    "first item removed": _html_only(_without_item(0)),
    "a middle item removed": _html_only(_without_item(25)),
    "last item removed": _html_only(_without_item(-1)),
    "item class renamed": _html_only(lambda h: h.replace('class="ed_edital"', 'class="ed_edital_v2"')),
    "title class renamed": _html_only(lambda h: h.replace("ed_titulo_edital", "ed_titulo")),
    "total removed from the page": _html_only(lambda h: re.sub(r'<span class="sw_qtde_resultados">\d+</span>', "", h)),
    "reported total lowered": _html_only(lambda h: h.replace('sw_qtde_resultados">50<', 'sw_qtde_resultados">49<')),
    "\"no results\" message with items on the page": _html_only(
        lambda h: h.replace("<span>editais encontrados</span>", "<span>Nenhum edital foi encontrado</span>")
    ),
    "label \"Situação\" becomes \"Status\" in a middle item": _html_only(
        _in_item(25, lambda b: b.replace("Situação:</span>", "Status:</span>"))
    ),
    "empty \"Nº Processo\" in the last item": _html_only(_in_item(-1, _label_value("Nº Processo", ""))),
    "empty \"Situação\" in the first item": _html_only(_in_item(0, _label_value("Situação", ""))),
    "new posting date format in the first item": _html_only(
        _in_item(0, _label_value("Postagem", "2025-08-25T16:30"))
    ),
    "item duplicated over the next one": _html_only(_duplicate_first_into_second),
    "two items swapped": _html_only(_swap_items(10, 11)),
    "detail link points to another notice": _html_only(
        _in_item(5, lambda b: re.sub(r'href="/portal/editais/0/1/\d+/"', 'href="/portal/editais/0/1/1/"', b, count=1))
    ),
    "empty title in the last item": _html_only(
        _in_item(-1, lambda b: re.sub(r'(class="ed_titulo_edital[^"]*">)[^<]*', r"\g<1>", b, count=1))
    ),
    "extra word in a middle item's title": _html_only(
        _in_item(25, lambda b: re.sub(r'(class="ed_titulo_edital[^"]*">)', r"\g<1>NOVO ", b, count=1))
    ),
    "description changed in a middle item": _html_only(
        _in_item(25, lambda b: re.sub(r'(class="ed_descricao_edital[^"]*">)', r"\g<1>ALTERADO ", b, count=1))
    ),
    "CSV missing its last row": _csv_only(lambda ls: [line for line in ls if line.strip()][:-1]),
    "CSV with a changed title in the middle": _csv_only(lambda ls: ls[:26] + ["X" + ls[26]] + ls[27:]),
    "CSV with posting and opening dates swapped": _csv_only(lambda ls: _swap_csv_fields(ls, -8, -7)),
    "CSV cut in the middle of a record": lambda h, c: (h, c[: len(c) // 2]),
    "CSV with only the header": _csv_only(lambda ls: ls[:1]),
    "CSV not downloaded": lambda h, c: (h, None),
}


@pytest.mark.parametrize("name", list(PAGE_MUTATIONS))
def test_full_page_mutation_does_not_come_out_ok(name: str, single_page: str, single_page_csv: bytes) -> None:
    """No mutation of the page with 50 notices can come out as success."""
    html, csv = PAGE_MUTATIONS[name](single_page, single_page_csv)
    try:
        result = verify_single_page(html, csv)
    except StructureError:
        return
    assert result.verdict not in (Verdict.OK, Verdict.CONFIRMED_EMPTY), name
    assert any(f.severity == Verdict.ERROR for f in result.findings), result.findings


def _empty() -> str:
    """Real empty page of Belford Roxo (2026-12-18)."""
    return read_fixture("belfordroxo_p1.html")


def _real_item() -> str:
    """A real item (Inocência, 2026-12-18) to inject into an empty page."""
    html = read_fixture("inocencia_p1.html")
    start, end = _blocks(html)[0]
    return html[start:end]


EMPTY_MUTATIONS: dict[str, Callable[[str], str]] = {
    "\"no results\" message removed": lambda h: h.replace("<span>Nenhum edital foi encontrado</span>", ""),
    "\"unavailable\" message instead": lambda h: h.replace(
        "Nenhum edital foi encontrado", "Serviço temporariamente indisponível"
    ),
    "total 0 with one item on the page": lambda h: h.replace(
        "<!-- FIM LISTAGENS DOS EDITIAS -->", _real_item() + "<!-- FIM LISTAGENS DOS EDITIAS -->"
    ),
    "\"no results\" phrase outside the result area": lambda h: h.replace(
        "<span>Nenhum edital foi encontrado</span>", ""
    ).replace("<body", "<p>Nenhum edital foi encontrado</p><body", 1),
    "listing area missing": lambda h: h.replace("ed_area_listagem_editais", "ed_area_aviso"),
}


@pytest.mark.parametrize("name", list(EMPTY_MUTATIONS))
def test_empty_page_mutation_does_not_become_confirmed_empty(name: str) -> None:
    """No mutation of the empty page can come out as confirmed empty."""
    header = read_fixture_bytes("andradina_p1.csv").splitlines(keepends=True)[0]
    html = EMPTY_MUTATIONS[name](_empty())
    assert html != _empty(), "the mutation changed nothing"
    try:
        result = verify_single_page(html, header)
    except StructureError:
        return
    assert result.verdict not in (Verdict.OK, Verdict.CONFIRMED_EMPTY), name


def test_mutations_change_the_page(single_page: str, single_page_csv: bytes) -> None:
    """Every mutation does change the page or the CSV (a replacement that did not match would pass unnoticed)."""
    for name, mutation in PAGE_MUTATIONS.items():
        assert mutation(single_page, single_page_csv) != (single_page, single_page_csv), name


def test_single_page_is_consistent() -> None:
    """The single-page adjustment leaves the page with total 50 and no pagination."""
    html = as_single_page(read_fixture("andradina_p1.html"))
    assert 'sw_qtde_resultados">50<' in html
    assert 'id="campoPaginacao"' not in html
