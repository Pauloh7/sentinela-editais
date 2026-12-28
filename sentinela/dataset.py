"""The notices as a typed dataset: ``notices.parquet``, with the JSON Schemas of the files a run writes.

``notices.csv`` keeps each value as the portal shows it (``25/08/2026 às 16h30``, ``R$ 1.234,56``). The Parquet file
has the same notices with types: dates as timestamps (a date without a time becomes 00:00), money as ``decimal(15, 2)``.
A value in a format the conversion does not know stops the export instead of becoming null: the verification already
requires these formats, so an unknown one means a rule is missing.

The timestamps have no time zone, because the dates come without one. A fixed -03:00 would be the wrong instant under
daylight saving time, which ended in 2019, and for a local time in Mato Grosso do Sul, which is one hour behind.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from sentinela.changes import read_baseline
from sentinela.portals import notice_url, portal_of

PARQUET_FILE = "notices.parquet"
SCHEMAS = Path(__file__).parent / "schemas"
"""JSON Schemas of ``result.json`` and of each line of ``notices.jsonl``, shipped with the package."""
_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?: às (\d{2})h(\d{2}))?$")
_YEARS = range(1990, 2101)
"""Years kept as a date. Outside them the portals only had typing errors (0201, 0820, 2202) and "no deadline" (9999)."""
_MONEY = re.compile(r"^R\$ (\d{1,3}(?:\.\d{3})*),(\d{2})$")
COLUMNS: tuple[tuple[str, str], ...] = (
    ("city", "string"),
    ("state", "string"),
    ("portal", "string"),
    ("run", "string"),
    ("portal_id", "int64"),
    ("number", "string"),
    ("process", "string"),
    ("method", "string"),
    ("status", "string"),
    ("title", "string"),
    ("subject", "string"),
    ("posted", "timestamp"),
    ("opening", "timestamp"),
    ("updated_on", "timestamp"),
    ("estimated_value", "decimal"),
    ("awarded_value", "decimal"),
    ("url", "string"),
)
"""Columns of the Parquet file and their type; the names are those of ``notices.csv`` plus ``state`` and ``portal``."""


def portal_datetime(text: str | None) -> datetime | None:
    """Convert a portal date to a datetime without a time zone: the day and the time the portal shows.

    A day, month or year of zeros ("00/00/2013", "09/00/0000") is how the portals show a date that was not filled in,
    and a year outside ``_YEARS`` is a typing error or a stand-in for no deadline ("31/12/9999 às 23h59", which is past
    the last date Python can represent in UTC). Both become no date here, and the CSV keeps the text.

    Args:
        text: ``dd/mm/yyyy`` or ``dd/mm/yyyy às HHhMM``; empty or ``None`` for no date.

    Returns:
        The datetime, or ``None`` for no date.

    Raises:
        ValueError: If the text is in another format, or is a date that does not exist, such as 31/02.
    """
    if not text:
        return None
    found = _DATE.fullmatch(text.strip())
    if found is None:
        raise ValueError(f"date in an unknown format: {text!r}")
    day, month, year, hour, minute = found.groups()
    if 0 in (int(day), int(month)) or int(year) not in _YEARS:
        return None
    return datetime(int(year), int(month), int(day), int(hour or 0), int(minute or 0))


def portal_money(text: str | None) -> Decimal | None:
    """Convert a portal amount to a decimal.

    Args:
        text: ``R$ 1.234,56``; empty or ``None`` for no amount.

    Returns:
        The amount, or ``None`` for no amount.

    Raises:
        ValueError: If the text is in another format.
    """
    if not text:
        return None
    found = _MONEY.fullmatch(text.strip())
    if found is None:
        raise ValueError(f"amount in an unknown format: {text!r}")
    return Decimal(f"{found.group(1).replace('.', '')}.{found.group(2)}")


def typed_row(notice: dict[str, Any], city: dict[str, Any], run: str) -> dict[str, Any]:
    """One notice of the baseline with the types of ``COLUMNS``.

    Args:
        notice: Notice as saved in the baseline of the changes.
        city: Its city in ``cities.yaml``.
        run: Run the notice comes from.

    Returns:
        The row.

    Raises:
        ValueError: If a date or amount is in an unknown format; the message names the city and the notice.
    """
    fields = notice.get("fields") or {}
    try:
        return {
            "city": notice["city"],
            "state": city.get("state"),
            "portal": portal_of(city),
            "run": run,
            "portal_id": notice["portal_id"],
            "number": fields.get("Nº Licitação") or fields.get("Nº Edital"),
            "process": fields.get("Nº Processo"),
            "method": fields.get("Modalidade"),
            "status": notice.get("status"),
            "title": notice.get("title"),
            "subject": notice.get("description"),
            "posted": portal_datetime(fields.get("Postagem") or fields.get("Publicação")),
            "opening": portal_datetime(fields.get("Realização") or fields.get("Abertura")),
            "updated_on": portal_datetime(notice.get("updated_at")),
            "estimated_value": portal_money(notice.get("estimated_value")),
            "awarded_value": portal_money(notice.get("awarded_value")),
            "url": notice_url(city, notice["portal_id"]),
        }
    except ValueError as error:
        raise ValueError(f"{notice['city']}, notice {notice['portal_id']}: {error}") from error


def build_dataset(cities_file: Path, data_dir: Path, destination: Path) -> Path:
    """Write ``notices.parquet`` with the notices of the baseline and copy the JSON Schemas next to it.

    Args:
        cities_file: YAML with the cities (state, portal and address of each one).
        data_dir: The ``data`` folder with the baseline of the changes.
        destination: Folder of the site.

    Returns:
        The path of the Parquet file.

    Raises:
        FileNotFoundError: If the data folder has no baseline of the changes.
        ValueError: If a value cannot be converted, or a city of the baseline left the cities file.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    notices, origin = read_baseline(data_dir)
    if not origin:
        raise FileNotFoundError(f"no notice baseline in {data_dir}")
    cities = {c["name"]: c for c in yaml.safe_load(cities_file.read_text(encoding="utf-8"))["cities"]}
    missing = sorted(set(notices) - set(cities))
    if missing:
        raise ValueError(f"cities in the baseline but not in {cities_file.name}: {missing}")
    rows = [typed_row(n, cities[city], origin[city]) for city, listing in notices.items() for n in listing]
    types = {
        "string": pa.string(),
        "int64": pa.int64(),
        "timestamp": pa.timestamp("ms"),
        "decimal": pa.decimal128(15, 2),
    }
    schema = pa.schema([pa.field(name, types[kind]) for name, kind in COLUMNS])
    table = pa.Table.from_pylist(rows, schema=schema)
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / PARQUET_FILE
    pq.write_table(table, path, compression="zstd")
    (destination / "schemas").mkdir(exist_ok=True)
    for schema_file in SCHEMAS.glob("*.schema.json"):
        shutil.copyfile(schema_file, destination / "schemas" / schema_file.name)
    return path
