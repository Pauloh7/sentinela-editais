"""Parsing of the notice listing and of the export CSV of Instar portals.

The parser only extracts; ``verification`` decides whether the extraction can be trusted.
Anything that does not match the known structure becomes a text in ``problems``,
never an item silently dropped.
"""

from __future__ import annotations

import html
import re

from parsel import Selector

from sentinela.models import CsvRow, Notice, ParsedPage
from sentinela.text import normalize

ITEMS_PER_PAGE = 50
"""Page size seen on Instar portals on 2026-12-18."""

KNOWN_LABELS: frozenset[str] = frozenset(
    {
        "Nº Licitação",
        "Nº Edital",
        "Nº Processo",
        "Postagem",
        "Realização",
        "Modalidade",
        "Situação",
        "Valor Estimado",
        "Valor Homologado",
    }
)
"""Labels seen in the listings.

The two value labels appear on some portals (14 of the 99 candidates tested on
2026-12-20); when they appear, they are compared with the CSV columns.
"""

CSV_HEADER: tuple[str, ...] = (
    "Título",
    "Descrição",
    "Nº Licitação",
    "Nº Edital",
    "Nº Processo",
    "Postagem",
    "Realização",
    "Modalidade",
    "Situação",
    "Valor Estimado",
    "Valor Homologado",
    "Data Atualização",
    "",
)
"""CSV header, already normalized (the original has a space before ``Nº Edital``)."""

_FIXED_CSV_COLUMNS = len(CSV_HEADER) - 2
_DETAIL_LINK = re.compile(r"^/portal/editais/0/1/(\d+)/?$")
_ANY_DETAIL_LINK = re.compile(r"^(?:https?://[^/]+)?/portal/editais/0/1/(\d+)/?$")
_ITEM_ID = re.compile(r"^ed(\d+)$")
_UPDATE = re.compile(r"Atualizado em: (\d{2}/\d{2}/\d{4} às \d{2}h\d{2})")
_CSV_DATE = re.compile(r"^\d{2}/\d{2}/\d{4}")
_CSV_SHAPES: dict[str, re.Pattern[str]] = {
    "procurement_number": re.compile(r"^(\d+(/\d+)?)?$"),
    "notice_number": re.compile(r"^(\d+(/\d+)?)?$"),
    "process_number": re.compile(r"^(\d+(/\d+)?)?$"),
    "posted": re.compile(r"^(\d{2}/\d{2}/\d{4}( às \d{2}h\d{2})?)?$"),
    "opening": re.compile(r"^(\d{2}/\d{2}/\d{4}( às \d{2}h\d{2})?)?$"),
    "updated_at": re.compile(r"^(\d{2}/\d{2}/\d{4}( às \d{2}h\d{2})?)?$"),
    "estimated_value": re.compile(r"^(R\$ \d{1,3}(\.\d{3})*,\d{2})?$"),
    "awarded_value": re.compile(r"^(R\$ \d{1,3}(\.\d{3})*,\d{2})?$"),
}
"""Shape of each fixed CSV column, empty included. They are the only shapes in the 18,300 rows of the 378 CSVs of the
runs of 2026-12-19 and 2026-12-20 and of the fixtures. A value outside them means the columns shifted, as in a file
cut in the middle of a record (the ``;`` of ``&#39;`` in the title then counts as a separator)."""


class StructureError(Exception):
    """The page or the CSV lacks the minimum structure for any parsing."""


def page_url(host: str, page_number: int) -> str:
    """Build the URL of one page of the full listing, without filters.

    Args:
        host: Scheme and domain of the portal, without a trailing slash.
        page_number: Page, starting at 1.

    Returns:
        The page URL.
    """
    return f"{host}/portal/editais/{page_number}/1/0/0/0/0/0/0/0/data-realizacao-decrescente/0"


def _text(selector: Selector) -> str:
    """Join and normalize all the text of a node.

    Args:
        selector: Node already selected.

    Returns:
        The normalized text.
    """
    return normalize(" ".join(selector.xpath(".//text()").getall()))


def _read_fields(item: Selector) -> tuple[dict[str, str], list[str]]:
    """Read the label → value pairs of a listing item.

    Args:
        item: The ``div.ed_edital``.

    Returns:
        The fields and the list of problems found (line without a label, repeated label).
    """
    fields: dict[str, str] = {}
    problems: list[str] = []
    for line in item.css("div.ed_info_edital > div"):
        labels = line.css("span.sw_lato_bold")
        if not labels:
            problems.append(f"info line without a label: {_text(line)[:80]!r}")
            continue
        label = _text(labels[0]).rstrip(":").strip()
        value = normalize(" ".join(_text(span) for span in line.xpath("./span") if span.root is not labels[0].root))
        if label in fields:
            problems.append(f"label repeated in the item: {label!r}")
            continue
        fields[label] = value
    return fields, problems


def _read_update(item: Selector) -> tuple[str | None, list[str]]:
    """Read the update date of a listing item.

    The portal gives the block of the notice's tags ("COVID-19", "SAÚDE") the same class as the block of the date,
    and puts it first. The tags are recognized by their own class, and any other text is a problem.

    Args:
        item: The ``div.ed_edital``.

    Returns:
        The date as shown (or ``None`` if the item has none) and the problems found.
    """
    texts = [_text(block) for block in item.css(".ed_atualizacao_edital") if not block.css(".ed_tags")]
    dates = [found.group(1) for text in texts if (found := _UPDATE.fullmatch(text))]
    problems = [f"update date in an unknown format: {text[:80]!r}" for text in texts if not _UPDATE.fullmatch(text)]
    if len(dates) > 1:
        problems.append(f"{len(dates)} update dates")
    return (dates[0] if len(dates) == 1 else None), problems


def _read_item(item: Selector) -> tuple[Notice | None, list[str]]:
    """Read a listing item.

    Args:
        item: The ``div.ed_edital``.

    Returns:
        The notice (or ``None`` if not even the identifier could be read) and the item's problems.
    """
    problems: list[str] = []
    id_match = _ITEM_ID.match(item.attrib.get("id", ""))
    if not id_match:
        return None, [f"item without a recognizable id: {item.attrib.get('id')!r}"]
    portal_id = int(id_match.group(1))

    link_ids = {int(m.group(1)) for href in item.css("a::attr(href)").getall() if (m := _DETAIL_LINK.match(href))}
    if link_ids != {portal_id}:
        problems.append(f"ed{portal_id}: detail link points to {sorted(link_ids)}")

    titles = item.css(".ed_titulo_edital")
    if len(titles) != 1:
        problems.append(f"ed{portal_id}: {len(titles)} title nodes")
    title = _text(titles[0]) if titles else ""

    descriptions = item.css(".ed_descricao_edital")
    if len(descriptions) != 1:
        problems.append(f"ed{portal_id}: {len(descriptions)} description nodes")
    description = _text(descriptions[0]) if descriptions else ""

    fields, field_problems = _read_fields(item)
    problems.extend(f"ed{portal_id}: {p}" for p in field_problems)

    updated_at, update_problems = _read_update(item)
    problems.extend(f"ed{portal_id}: {p}" for p in update_problems)

    notice = Notice(
        portal_id=portal_id,
        title=title,
        description=description,
        fields=fields,
        status=fields.get("Situação"),
        updated_at=updated_at,
        restricted=bool(item.css(".ed_restricao_edital")),
        unknown_labels=sorted(set(fields) - KNOWN_LABELS),
    )
    return notice, problems


def _structure(area: Selector, notices: list[Notice]) -> list[str]:
    """List the structural elements of the listing, without the notices' content.

    It holds the ``ed_*``/``sw_*`` classes used inside the listing area
    (prefix ``class:``) and the field labels (prefix ``label:``).

    Args:
        area: The ``div.ed_area_listagem_editais``.
        notices: Notices read from the page.

    Returns:
        The elements, in alphabetical order.
    """
    classes = {
        f"class:{token}"
        for value in area.xpath(".//@class").getall()
        for token in value.split()
        if token.startswith(("ed_", "sw_"))
    }
    labels = {f"label:{label}" for notice in notices for label in notice.fields}
    return sorted(classes | labels)


def read_page(html: str, url: str, page_number: int) -> ParsedPage:
    """Read one page of the notice listing.

    Args:
        html: Page HTML, already decoded.
        url: URL the page came from.
        page_number: Number of the requested page.

    Returns:
        The content read and the parsing problems.

    Raises:
        StructureError: If the listing area is missing or appears more than once.
    """
    selector = Selector(text=html)
    areas = selector.css("div.ed_area_listagem_editais")
    if len(areas) != 1:
        raise StructureError(f"{len(areas)} listing areas on the page")
    area = areas[0]
    problems: list[str] = []

    total_texts = area.css("span.sw_qtde_resultados::text").getall()
    reported_total: int | None = None
    if len(total_texts) == 1 and normalize(total_texts[0]).isdigit():
        reported_total = int(normalize(total_texts[0]))
    else:
        problems.append(f"unreadable result total: {total_texts!r}")

    message = normalize(" ".join(area.css("div.sw_info_resultado_busca span:not(.sw_qtde_resultados)::text").getall()))

    total_pages: int | None = None
    pages_attribute = selector.css("#campoPaginacao::attr(data-total-paginas)").get()
    if pages_attribute is not None:
        if pages_attribute.isdigit():
            total_pages = int(pages_attribute)
        else:
            problems.append(f"unreadable page total: {pages_attribute!r}")

    notices: list[Notice] = []
    for item in area.css("div.ed_edital"):
        notice, item_problems = _read_item(item)
        problems.extend(item_problems)
        if notice is not None:
            notices.append(notice)

    anchor_ids = {int(m.group(1)) for href in area.css("a::attr(href)").getall() if (m := _ANY_DETAIL_LINK.match(href))}
    ids_on_page = {
        int(m.group(1)) for href in selector.css("a::attr(href)").getall() if (m := _ANY_DETAIL_LINK.match(href))
    }
    items_outside = len(selector.css("div.ed_edital")) - len(area.css("div.ed_edital"))
    if ids_on_page != anchor_ids or items_outside:
        outside = sorted(ids_on_page - anchor_ids)
        problems.append(f"notice outside the listing area: links {outside[:10]}, {items_outside} item(s)")

    item_ids = {e.portal_id for e in notices}
    if anchor_ids != item_ids:
        anchor_only = sorted(anchor_ids - item_ids)
        item_only = sorted(item_ids - anchor_ids)
        problems.append(
            f"detail links and items do not match: link only {anchor_only[:10]}, item only {item_only[:10]}"
        )

    return ParsedPage(
        url=url,
        page_number=page_number,
        reported_total=reported_total,
        result_message=message,
        reported_total_pages=total_pages,
        notices=notices,
        anchor_count=len(anchor_ids),
        structure=_structure(area, notices),
        problems=problems,
    )


def _csv_records(text: str) -> list[list[str]]:
    """Rebuild the CSV records, which may have line breaks inside the description.

    The portal does not quote fields: a description with a line break splits the record
    into several physical lines. A record ends only when it has gathered at least the
    13 columns, ends in ``;`` and has the posted column empty or holding a date.

    Args:
        text: CSV content, already decoded.

    Returns:
        The records (header included), each as a list of fields.

    Raises:
        StructureError: If the file ends in the middle of a record.
    """
    records: list[list[str]] = []
    pending: list[str] = []
    for physical in text.split("\n"):
        physical = physical.rstrip("\r")
        if not pending and not physical:
            continue
        pending.append(physical)
        fields = "\n".join(pending).split(";")
        if not records:
            records.append(fields)
            pending = []
            continue
        if len(fields) < len(CSV_HEADER) or fields[-1] != "":
            continue
        posted = normalize(fields[-_FIXED_CSV_COLUMNS + 3])
        if posted and not _CSV_DATE.match(posted):
            continue
        records.append(fields)
        pending = []
    if pending:
        raise StructureError(f"CSV ends in the middle of a record: {pending[0][:80]!r}")
    return records


def read_csv(content: bytes) -> list[CsvRow]:
    """Read the export CSV of one page.

    The portal does not quote fields, the description may contain ``;`` and line breaks, and
    the texts come with HTML entities (``&#39;``). So the records are rebuilt, the 11
    rightmost columns are read by position from the end, what is left on the left stays
    together as "title;description", and the entities are unescaped.

    Args:
        content: Bytes of ``/csv.php``.

    Returns:
        The data rows, in file order.

    Raises:
        StructureError: If the encoding, the header or any record does not have the expected format.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise StructureError(f"CSV is not UTF-8: {error}") from error
    records = _csv_records(text)
    if not records:
        raise StructureError("empty CSV, no header")
    header = tuple(normalize(c) for c in records[0])
    if header != CSV_HEADER:
        raise StructureError(f"CSV header differs from the known one: {header!r}")

    result: list[CsvRow] = []
    for position, record in enumerate(records[1:], start=1):
        fixed = [normalize(html.unescape(c)) for c in record[-_FIXED_CSV_COLUMNS:]]
        row = CsvRow(
            title_and_description=normalize(html.unescape(";".join(record[:-_FIXED_CSV_COLUMNS]))),
            procurement_number=fixed[0],
            notice_number=fixed[1],
            process_number=fixed[2],
            posted=fixed[3],
            opening=fixed[4],
            method=fixed[5],
            status=fixed[6],
            estimated_value=fixed[7],
            awarded_value=fixed[8],
            updated_at=fixed[9],
        )
        for column, shape in _CSV_SHAPES.items():
            if not shape.match(getattr(row, column)):
                raise StructureError(f"CSV row {position}: unexpected {column} {getattr(row, column)[:40]!r}")
        result.append(row)
    return result
