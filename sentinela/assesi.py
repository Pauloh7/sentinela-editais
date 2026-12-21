"""Reading of the notice listing of the Assesi municipal-site platform and of its export.

Assesi Brasil makes a PHP site for city halls, also resold under other names (MS Soluções, SIASP, TLX Soluções, JRN).
The listing ``/licitacaolista.php`` is a table with one notice per row and a label in every cell (``data-title``);
the page states the total (``Foram encontradas N registros``) and links to an export of the whole list in JSON,
whose URL carries a signature and so is read from the page, never built.

Every page can be counted in three ways that do not depend on each other: the rows of the table, the detail links
(``licitacaolista?id=N``) and the cells marked with the TCE-PB microdata (``itemprop='bidID'``). The export is the
second reading: it has no id, so it is compared with the listing as a multiset of (process, subject, opening,
status). Pages checked on 2026-12-20 in Canindé (CE), Riachão and Tacima (PB), Tartarugalzinho (AP) and Serraria
(PB, module without notices).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin

from parsel import Selector

from sentinela.instar import StructureError
from sentinela.models import Notice, ParsedPage
from sentinela.text import normalize

LISTING_PATH = "/licitacaolista.php"
EMPTY_MESSAGE = "Não existe nenhuma LICITAÇÃO cadastrada até a presente data."
"""What the page says, in its result area, when the module has no notice (Serraria, 2026-12-20)."""
NO_MATCH_MESSAGE = "Nenhum registro encontrado para a opção selecionada."
"""What a filter without results says (Tacima, 2026-12-20); the collection never filters, so it is an error."""
LABELS = (
    "Modalidade",
    "Nº Processo",
    "Exercício",
    "Publicação",
    "Valor estimado",
    "Tipo",
    "Objeto",
    "Secretaria",
    "Abertura",
    "Situação",
    "Data situação",
    "Mais",
)
"""Cell labels of the table on 2026-12-20; ``Sequencial`` also appears on some sites (Garrafão do Norte)."""
OPTIONAL_LABELS = ("Sequencial",)
EXPORT_KEYS = ("Número", "Modalidade", "Publicação", "Objeto", "Abertura", "Situação")
"""Keys every item of the JSON export had on 2026-12-20 (with ``Valor estimado``, ``Tipo``, ``Justificativa`` and
``Secretaria``)."""

NO_DATE = "31/12/1969"
"""What the listing shows for a notice without an opening date: the Unix epoch (1970-01-01 00:00 UTC) in Brasília
time. The export leaves the same field empty (Riachão, 24 of 286 notices, 2026-12-20), so the reader does too."""

_TOTAL = re.compile(r"Foram encontradas\s+(\d+)\s+registros?")
_DETAIL = re.compile(r"licitacaolista\?id=(\d+)")
_PAGE_LINK = re.compile(r"[?&]pagina=(\d+)")


@dataclass(frozen=True)
class ExportRow:
    """An item of the JSON export, with what the comparison with the listing uses."""

    process: str
    method: str
    subject: str
    opening: str
    status: str

    @property
    def key(self) -> tuple[str, str, str, str]:
        """Process, subject, opening and status: what an export item and a listing row must share."""
        return (self.process, self.subject, self.opening, self.status)


def listing_url(host: str, page_number: int) -> str:
    """URL of one page of the listing.

    Args:
        host: Scheme and domain of the site, without a trailing slash.
        page_number: Page, counted from 1 (the site counts from 0).

    Returns:
        The URL.
    """
    return f"{host}{LISTING_PATH}?pagina={page_number - 1}"


def notice_key(notice: Notice) -> tuple[str, str, str, str]:
    """The fields of a listing row that the export also has, in the order of ``ExportRow.key``.

    Args:
        notice: A notice read from the listing.

    Returns:
        Process, subject, opening and status.
    """
    fields = notice.fields
    return (fields.get("Nº Processo", ""), fields.get("Objeto", ""), fields.get("Abertura", ""), notice.status or "")


def _row(row: Selector, host: str) -> tuple[Notice | None, list[str]]:
    """Read one row of the table.

    Args:
        row: The ``tr``.
        host: Base URL of the site, for the detail link.

    Returns:
        The notice, or ``None`` with the reason when the row has no detail link.
    """
    fields: dict[str, str] = {}
    for cell in row.xpath("./td[@data-title]"):
        label = normalize(cell.attrib.get("data-title"))
        fields[label] = normalize(" ".join(cell.xpath(".//text()").getall()))
    if fields.get("Abertura") == NO_DATE:
        fields["Abertura"] = ""
    links = {int(i) for i in _DETAIL.findall(" ".join(row.xpath(".//a/@href").getall()))}
    if len(links) != 1:
        return None, [f"row with {len(links)} detail links: {fields.get('Nº Processo', '?')}"]
    portal_id = links.pop()
    fields.pop("Mais", None)
    unknown = [label for label in fields if label not in LABELS and label not in OPTIONAL_LABELS]
    notice = Notice(
        portal_id=portal_id,
        title=normalize(f"{fields.get('Modalidade', '')} {fields.get('Nº Processo', '')}"),
        description=fields.get("Objeto", ""),
        fields=fields,
        status=fields.get("Situação"),
        updated_at=fields.get("Data situação"),
        restricted=False,
        unknown_labels=unknown,
        estimated_value=fields.get("Valor estimado"),
    )
    return notice, []


def read_listing(html: str, host: str, page_number: int) -> ParsedPage:
    """Read one page of the listing, without judging it.

    Args:
        html: The page.
        host: Base URL of the site.
        page_number: Page, counted from 1.

    Returns:
        The page read; ``anchor_count`` counts the detail links anywhere on the page, and ``problems`` notes a row
        without its link or a microdata count different from the rows.

    Raises:
        StructureError: If the page has neither the result area of the listing nor the table.
    """
    selector = Selector(html)
    area = selector.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' licitacoes-page ')]")
    table = selector.xpath("//table[@id='licitacaolista']")
    if not area and not table:
        raise StructureError("no listing area (.licitacoes-page) and no table#licitacaolista")
    titles = " ".join(selector.xpath("//div[contains(@class, 'titulo')]//text()").getall())
    found = _TOTAL.search(normalize(titles))
    # The result area can come twice in the tree (one inside the other): each message is read once.
    messages = dict.fromkeys(normalize(" ".join(h.xpath(".//text()").getall())) for h in area.xpath(".//h2"))
    message = " ".join(m for m in messages if m)
    rows = table.xpath(".//tr[td[@data-title]]")
    notices: list[Notice] = []
    problems: list[str] = []
    for row in rows:
        notice, row_problems = _row(row, host)
        problems += row_problems
        if notice is not None:
            notices.append(notice)
    microdata = len(table.xpath(".//td[@itemprop='bidID'][not(ancestor::thead)]"))
    if microdata != len(rows):
        problems.append(f"{len(rows)} rows and {microdata} cells marked bidID")
    pages = [
        int(n) + 1 for n in _PAGE_LINK.findall(" ".join(selector.xpath("//ul[@class='pagination']//a/@href").getall()))
    ]
    labels = sorted({normalize(t) for t in table.xpath(".//td/@data-title").getall()})
    return ParsedPage(
        url=listing_url(host, page_number),
        page_number=page_number,
        reported_total=int(found.group(1)) if found else None,
        result_message=message,
        reported_total_pages=max(pages, default=1),
        notices=notices,
        anchor_count=len(set(_DETAIL.findall(html))),
        structure=[*(["table:licitacaolista"] if table else []), *(f"label:{label}" for label in labels)],
        problems=problems,
    )


def export_link(html: str, host: str) -> str | None:
    """The URL of the JSON export of the whole list, as the page gives it.

    Only a link with empty ``rel`` and ``val`` exports the list without a filter; the signature (``sig``) differs
    per site and covers the filter, so the URL cannot be built or changed.

    Args:
        html: First page of the listing.
        host: Base URL of the site.

    Returns:
        The absolute URL, or ``None`` when the page has no such link, or has two different ones.
    """
    links = {
        link
        for link in re.findall(r"""relatorio\.php\?[^'"\s>]+""", html)
        if "exp=json" in link and "&rel=&" in link and "&val=&" in link
    }
    return urljoin(f"{host}/", links.pop()) if len(links) == 1 else None


def read_export(content: bytes) -> list[ExportRow]:
    """Read the JSON export.

    Args:
        content: Bytes of ``relatorio.php?...&exp=json``.

    Returns:
        The items, in file order.

    Raises:
        StructureError: If it is not a JSON list of objects with every key of ``EXPORT_KEYS``.
    """
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as error:
        raise StructureError(f"export is not JSON: {error}") from error
    if not isinstance(data, list):
        raise StructureError(f"export is a {type(data).__name__}, not a list")
    rows: list[ExportRow] = []
    for position, item in enumerate(data, start=1):
        if not isinstance(item, dict) or any(key not in item for key in EXPORT_KEYS):
            raise StructureError(f"export item {position} without the known keys: {str(item)[:80]!r}")
        rows.append(
            ExportRow(
                process=normalize(str(item["Número"])),
                method=normalize(str(item["Modalidade"])),
                subject=normalize(str(item["Objeto"])),
                opening=normalize(str(item["Abertura"])),
                status=normalize(str(item["Situação"])),
            )
        )
    return rows
