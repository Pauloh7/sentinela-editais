"""Parsing of the real pages and CSVs, without mutation."""

from __future__ import annotations

import dataclasses

import pytest
from conftest import read_fixture, read_fixture_bytes, verify_single_page

from sentinela.contract import notice_violations
from sentinela.instar import StructureError, read_csv, read_page
from sentinela.models import Verdict
from sentinela.text import normalize, number_and_year
from sentinela.verification import _compare_csv


def test_full_page_reads_the_50_items_and_the_total() -> None:
    """Page 1 of Andradina has 952 notices over 20 pages, and 50 items."""
    page = read_page(read_fixture("andradina_p1.html"), "", 1)
    assert page.reported_total == 952
    assert page.reported_total_pages == 20
    assert len(page.notices) == 50 == page.anchor_count
    assert page.problems == []
    first = page.notices[0]
    assert first.portal_id == 1692
    assert first.fields["Nº Processo"] == "105/2025"
    assert first.status == "Aberto"


def test_last_page_has_the_remainder() -> None:
    """Page 20 has the 2 notices left over from 952."""
    page = read_page(read_fixture("andradina_p20.html"), "", 20)
    assert len(page.notices) == 2
    assert page.problems == []


@pytest.mark.parametrize("number", [1, 2, 14, 20])
def test_real_csv_matches_the_page(number: int) -> None:
    """Each real CSV matches, row by row, the page from the same session.

    Page 1 has ``;`` inside the description, page 2 has a line break inside the
    description and page 14 has ``&#39;`` in place of the apostrophe.
    """
    page = read_page(read_fixture(f"andradina_p{number}.html"), "", number)
    lines = read_csv(read_fixture_bytes(f"andradina_p{number}.csv"))
    assert _compare_csv(page, lines) == []
    assert all(e.confirmed_by_csv for e in page.notices)


def test_real_single_page_comes_out_ok(single_page: str, single_page_csv: bytes) -> None:
    """Without mutation, the real page adjusted to a single page passes every check."""
    result = verify_single_page(single_page, single_page_csv)
    assert result.verdict == Verdict.OK, result.findings
    assert result.extracted_count == 50


def test_real_empty_page_of_belford_roxo_is_confirmed() -> None:
    """Belford Roxo shows 0 notices with the portal's message: it is confirmed empty."""
    header = read_fixture_bytes("andradina_p1.csv").splitlines(keepends=True)[0]
    result = verify_single_page(read_fixture("belfordroxo_p1.html"), header)
    assert result.verdict == Verdict.CONFIRMED_EMPTY, result.findings


def test_page_without_listing_area_is_a_structure_error() -> None:
    """A maintenance page, without the listing area, is not read as empty."""
    with pytest.raises(StructureError):
        read_page("<html><body><h1>Em manutenção</h1></body></html>", "", 1)


def test_normalize_removes_control_and_collapses_spaces() -> None:
    """``\\x02`` goes away, nbsp becomes a space, spaces collapse and the ends are trimmed."""
    assert normalize(" FÍSICO\x02FINANCEIRO\xa0 \r\n X ") == "FÍSICOFINANCEIRO X"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("97/2026", (97, 2026)),
        ("PC 000212/2026", (212, 2026)),
        ("104/2026", (104, 2026)),
        ("39.16", None),
        ("36/16", None),
        ("1/2025 e 2/2025", None),
        ("4.849/2026", (4849, 2026)),
        ("130/12994/2026", None),
        ("56/0204/2025", None),
        ("", None),
        (None, None),
    ],
)
def test_number_and_year(text: str | None, expected: tuple[int, int] | None) -> None:
    """Only a single number/year pair with a four-digit year is accepted."""
    assert number_and_year(text) == expected


def test_estimated_value_on_the_page_matches_the_csv() -> None:
    """Tapiraí (page 1, 2026-12-20) shows `Valor Estimado` in 17 of the 50 items.

    The label is known and the page value equals the value in the CSV column.
    """
    page = read_page(read_fixture("tapirai_p1.html"), "", 1)
    lines = read_csv(read_fixture_bytes("tapirai_p1.csv"))
    with_value = [e for e in page.notices if "Valor Estimado" in e.fields]
    assert len(with_value) == 17
    assert all(e.unknown_labels == [] for e in page.notices)
    assert _compare_csv(page, lines) == []
    assert page.notices[0].estimated_value == "R$ 137.600,64"


@pytest.mark.parametrize(
    ("original", "mutated"),
    [
        ("R$ 137.600,64", "R$ 137.600,65"),
        ("R$ 126.529,70", "R$ 126.529,07"),
        ("R$ 137.600,64", "137.600,64"),
    ],
    ids=["first item", "last item with a value", "without R$"],
)
def test_page_value_different_from_the_csv_is_an_error(original: str, mutated: str) -> None:
    """A page value that is not the CSV's becomes a mismatch in the notice's row."""
    html = read_fixture("tapirai_p1.html")
    assert html.count(original) == 1
    page = read_page(html.replace(original, mutated), "", 1)
    lines = read_csv(read_fixture_bytes("tapirai_p1.csv"))
    findings = _compare_csv(page, lines)
    assert len(findings) == 1
    assert findings[0].severity == Verdict.ERROR
    assert "estimated value" in findings[0].detail


def test_value_on_the_page_with_empty_csv_is_an_error() -> None:
    """If the page shows the value and the CSV does not, the row is not confirmed."""
    page = read_page(read_fixture("tapirai_p1.html"), "", 1)
    lines = read_csv(read_fixture_bytes("tapirai_p1.csv"))
    lines[0] = dataclasses.replace(lines[0], estimated_value="")
    findings = _compare_csv(page, lines)
    assert len(findings) == 1 and "item 1 (ed725): estimated value" in findings[0].detail
    assert page.notices[0].confirmed_by_csv is False


@pytest.mark.parametrize("status", ["Redesignado", "Encerrada"])
def test_statuses_seen_on_2026_12_20_are_known(status: str) -> None:
    """The two statuses seen in the candidate test produce no violation."""
    page = read_page(read_fixture("andradina_p1.html"), "", 1)
    notice = dataclasses.replace(page.notices[0], status=status)
    assert notice_violations(notice) == []


def test_update_date_is_read_behind_the_tags() -> None:
    """Page 23 of Salinas has notices tagged "COVID-19", in a block with the class of the date and before it."""
    html = read_fixture("salinas_p23.html")
    page = read_page(html, "", 23)
    assert html.count('class="ed_tags"') > 0
    assert page.problems == []
    assert {n.portal_id: n.updated_at for n in page.notices}[1273] == "08/04/2021 às 13h44"
    assert _compare_csv(page, read_csv(read_fixture_bytes("salinas_p23.csv"))) == []


@pytest.mark.parametrize(
    ("original", "mutated", "problem"),
    [
        ("Atualizado em: 08/04/2021 às 13h44", "COVID-19", "update date in an unknown format: 'COVID-19'"),
        ("Atualizado em: 08/04/2021 às 13h44", "", "update date in an unknown format: ''"),
        ('<span class="ed_tags">', '<span class="tags">', "update date in an unknown format: 'COVID-19'"),
        (
            "Atualizado em: 08/04/2021 às 13h44</div>",
            "Atualizado em: 08/04/2021 às 13h44</div>"
            '<div class="ed_atualizacao_edital sw_lato">Atualizado em: 09/04/2021 às 13h44</div>',
            "2 update dates",
        ),
    ],
)
def test_block_that_is_neither_tag_nor_date_is_a_problem(original: str, mutated: str, problem: str) -> None:
    """Only a block with ``ed_tags`` is skipped, and an item has one date at most."""
    html = read_fixture("salinas_p23.html")
    assert original in html
    page = read_page(html.replace(original, mutated), "", 23)
    assert any(problem in found for found in page.problems), page.problems


def test_update_date_different_from_the_csv_is_an_error() -> None:
    """The date on the page is checked against the CSV of the same session."""
    html = read_fixture("salinas_p23.html").replace("08/04/2021 às 13h44", "09/04/2021 às 13h44")
    findings = _compare_csv(read_page(html, "", 23), read_csv(read_fixture_bytes("salinas_p23.csv")))
    assert [f.severity for f in findings] == [Verdict.ERROR]
    assert "update date" in findings[0].detail
