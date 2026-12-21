"""The typed dataset and the JSON Schemas, on runs of the real Inocência (Instar) and Tartarugalzinho (Assesi) pages."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pyarrow.parquet as pq
import pytest
from jsonschema import Draft202012Validator
from test_assesi import HOST, _site, _tartarugalzinho
from test_collection import _inocencia_portal

from sentinela import collection as collection_module
from sentinela import dataset, portals, runner
from sentinela.collection import Collection, collect_assesi
from sentinela.models import TIMEZONE


def _schema(name: str) -> Draft202012Validator:
    """A validator for one of the shipped schemas, checked against the 2020-12 meta-schema first."""
    schema = json.loads((dataset.SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@pytest.fixture
def run_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A run with one Instar and one Assesi city, both served by fake transports with real pages."""
    pages, export = _tartarugalzinho()
    real_instar = collection_module.collect_city

    def instar(host: str, folder: Path) -> Collection:
        with httpx.Client(transport=httpx.MockTransport(_inocencia_portal), follow_redirects=True) as client:
            return real_instar(host, folder, pause=0, client=client)

    def assesi(host: str, folder: Path) -> Collection:
        with httpx.Client(transport=httpx.MockTransport(_site(pages, export)), follow_redirects=True) as client:
            return collect_assesi(host, folder, pause=0, client=client)

    for name, collect in (("instar", instar), ("assesi", assesi)):
        monkeypatch.setitem(portals.PORTALS, name, dataclasses.replace(portals.PORTALS[name], collect=collect))
    cities = tmp_path / "cities.yaml"
    cities.write_text(
        "cities:\n"
        '  - {name: Inocência, state: MS, host: "https://www.inocencia.ms.gov.br", cnpj: null}\n'
        f'  - {{name: Tartarugalzinho, state: AP, host: "{HOST}", cnpj: null, portal: assesi}}\n',
        encoding="utf-8",
    )
    return runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=1)


def test_run_files_follow_their_schemas(run_dir: Path) -> None:
    """``result.json`` and every line of ``notices.jsonl`` of a run with both portals are valid."""
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    assert [c["verdict"] for c in result["cities"]] == ["ok", "ok"]
    assert list(_schema("result").iter_errors(result)) == []
    notice_schema = _schema("notice")
    lines = (run_dir / "notices.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 129
    assert [e.message for line in lines for e in notice_schema.iter_errors(json.loads(line))] == []


def test_schema_refuses_an_unknown_verdict_and_a_missing_field(run_dir: Path) -> None:
    """The schema is a contract: a verdict outside the four and a city without its total are both refused."""
    result: dict[str, Any] = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    result["cities"][0]["verdict"] = "probably_ok"
    del result["cities"][1]["reported_total"]
    messages = [e.message for e in _schema("result").iter_errors(result)]
    assert len(messages) == 2


def test_parquet_has_typed_columns(run_dir: Path, tmp_path: Path) -> None:
    """Dates become timestamps in Brasília time and amounts decimals, for both portals."""
    path = dataset.build_dataset(tmp_path / "cities.yaml", tmp_path / "data", tmp_path / "site")
    table = pq.read_table(path)
    assert table.schema.names == [name for name, _ in dataset.COLUMNS]
    assert str(table.schema.field("posted").type) == "timestamp[ms, tz=-03:00]"
    assert str(table.schema.field("estimated_value").type) == "decimal128(15, 2)"
    rows = table.to_pylist()
    assert len(rows) == 129
    assert {r["portal"] for r in rows} == {"instar", "assesi"}
    assesi = [r for r in rows if r["portal"] == "assesi"]
    assert all(r["url"].startswith(f"{HOST}/licitacaolista?id=") for r in assesi)
    assert any(isinstance(r["estimated_value"], Decimal) for r in assesi)
    assert sorted(p.name for p in (tmp_path / "site" / "schemas").iterdir()) == [
        "notice.schema.json",
        "result.schema.json",
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("25/08/2026 às 16h30", datetime(2026, 8, 25, 16, 30, tzinfo=TIMEZONE)),
        ("25/08/2026", datetime(2026, 8, 25, tzinfo=TIMEZONE)),
        ("", None),
        (None, None),
        ("00/00/2013", None),
        ("09/00/0000 às 20h00", None),
        ("31/12/9999 às 23h59", None),
        ("30/03/0820 às 09h00", None),
        ("07/12/2202 às 08h30", None),
        ("31/12/2099 às 23h59", datetime(2099, 12, 31, 23, 59, tzinfo=TIMEZONE)),
    ],
)
def test_portal_dates(text: str | None, expected: datetime | None) -> None:
    """The two date formats of the portals, no date, and texts seen on portals that are not a usable date."""
    assert dataset.portal_datetime(text) == expected


@pytest.mark.parametrize("text", ["2026-08-25", "25/8/2026", "31/02/2026", "25/08/2026 16:30", "COVID-19"])
def test_unknown_date_stops_the_export(text: str) -> None:
    """A date in another format, or one that does not exist, is never written as null."""
    with pytest.raises(ValueError):
        dataset.portal_datetime(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("R$ 1.441.535,30", Decimal("1441535.30")), ("R$ 0,99", Decimal("0.99")), ("", None)],
)
def test_portal_money(text: str, expected: Decimal | None) -> None:
    """Brazilian amounts, exact to the cent."""
    assert dataset.portal_money(text) == expected


@pytest.mark.parametrize("text", ["1441535,30", "R$ 1,441,535.30", "R$ 12,5"])
def test_unknown_amount_stops_the_export(text: str) -> None:
    """An amount in another format is never written as null."""
    with pytest.raises(ValueError):
        dataset.portal_money(text)
