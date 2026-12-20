"""Page with every notice in the baseline."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

import pytest

from sentinela.changes import save_baseline
from sentinela.listing import COLUMNS, CSV_COLUMNS, build_list, iso_date


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("25/08/2025 às 16h30", "2025-08-25 16:30"),
        ("09/04/2026", "2026-04-09 00:00"),
        (" 01/12/2026 às 09h05 ", "2026-12-01 09:05"),
        ("-", None),
        ("2026-12-01", None),
        (None, None),
    ],
)
def test_iso_date(text: str | None, expected: str | None) -> None:
    """Portal dates become text that sorts; an unknown format has no date, rather than a made-up one."""
    assert iso_date(text) == expected


def _page_data(page: str) -> dict[str, Any]:
    """Extracts the JSON embedded in the page.

    Args:
        page: Generated HTML.

    Returns:
        The content of ``<script id="data">``.
    """
    raw = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.DOTALL)
    assert raw is not None
    content: dict[str, Any] = json.loads(raw.group(1))
    return content


def test_list_has_every_notice_with_link_and_escapes_the_script_end(tmp_path: Path) -> None:
    """Every notice of the baseline goes into the page; text with ``</script>`` does not close the data block."""
    cities = tmp_path / "cities.yaml"
    cities.write_text('cities:\n  - {name: A, host: "https://a.sp.gov.br"}\n', encoding="utf-8")
    notices = [
        {
            "city": "A",
            "portal_id": 7,
            "title": "Pregão 7.2026",
            "description": "Objeto </script><b>x</b>",
            "fields": {"Nº Licitação": "7/2026", "Modalidade": "Pregão", "Postagem": "01/12/2026 às 10h00"},
            "status": "Aberto",
            "updated_at": "02/12/2026 às 08h00",
        },
        {
            "city": "B",
            "portal_id": 8,
            "title": "Dispensa 8.2026",
            "description": "",
            "fields": {"Modalidade": "Dispensa"},
            "status": "Concluído",
            "updated_at": None,
        },
    ]
    data = tmp_path / "data"
    save_baseline(data, ["A", "B"], {"A": "ok", "B": "ok"}, {"A": notices[:1], "B": notices[1:]}, "e1")
    page = build_list(cities, data, tmp_path / "site").read_text(encoding="utf-8")
    content = _page_data(page)
    assert content["columns"] == list(COLUMNS)
    assert content["baseline"] == {"A": "e1", "B": "e1"}
    rows = [dict(zip(COLUMNS, row, strict=True)) for row in content["notices"]]
    assert rows[0] == {
        "city": "A",
        "number": "7/2026",
        "method": "Pregão",
        "status": "Aberto",
        "subject": "Objeto </script><b>x</b>",
        "posted": "2026-12-01 10:00",
        "opening": None,
        "updated_on": "2026-12-02 08:00",
        "url": "https://a.sp.gov.br/portal/editais/0/1/7/",
    }
    assert rows[1]["number"] == "Dispensa 8.2026"
    assert rows[1]["subject"] == "Dispensa 8.2026"
    assert rows[1]["url"] is None
    assert "2 notices from the last approved collection" in page
    with (tmp_path / "site" / "notices.csv").open(encoding="utf-8-sig", newline="") as path:
        table = list(csv.DictReader(path))
    assert list(table[0]) == list(CSV_COLUMNS)
    assert [(r["city"], r["portal_id"], r["run"]) for r in table] == [("A", "7", "e1"), ("B", "8", "e1")]
    assert table[0]["subject"] == "Objeto </script><b>x</b>"
    assert table[0]["posted"] == "01/12/2026 às 10h00"
    assert table[1]["url"] == ""


def test_list_without_baseline_is_an_error(tmp_path: Path) -> None:
    """Without the baseline there is nothing to list: the page does not come out empty as if there were no notices."""
    cities = tmp_path / "cities.yaml"
    cities.write_text("cities: []\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        build_list(cities, tmp_path / "data", tmp_path / "site")
