"""Atom feed of the changes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from sentinela import feed
from sentinela.feed import ATOM, build_feed, run_date

A = f"{{{ATOM}}}"


def _save(data_dir: Path, run: str, cities: list[dict[str, Any]]) -> None:
    """Saves a minimal ``result.json`` in the runs folder.

    Args:
        data_dir: The ``data`` folder.
        run: Run name.
        cities: City blocks.
    """
    folder = data_dir / "runs" / run
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps({"run": run, "cities": cities}), encoding="utf-8")


def _city(name: str, changes: dict[str, Any] | None) -> dict[str, Any]:
    """A city of ``result.json`` with the changes block.

    Args:
        name: City name.
        changes: The ``changes`` block, or ``None`` to mimic a result from before the changes existed.

    Returns:
        The city block.
    """
    city: dict[str, Any] = {"city": name, "host": f"https://www.{name.lower().replace(' ', '')}.sp.gov.br"}
    if changes is not None:
        city["changes"] = changes
    return city


def _changes(new: list[dict[str, Any]], changed: list[dict[str, Any]], compared: bool = True) -> dict[str, Any]:
    """The ``changes`` block in the format the collection saves.

    Args:
        new: New notices, compact.
        changed: Changed notices.
        compared: Whether there was a comparison with the baseline.

    Returns:
        The block.
    """
    return {
        "compared": compared,
        "since": "20261219T001341" if compared else None,
        "reason": None if compared else "collection with verdict error",
        "new": new,
        "changed": changed,
        "updated": [],
        "removed": [],
    }


NEW = {
    "portal_id": 1700,
    "number": "93/2026",
    "method": "Pregão Eletrônico",
    "status": "Aberto",
    "title": "Pregão Eletrônico 93.2026",
    "description": "Aquisição de <cestas> & kits",
    "updated_at": None,
}
CHANGED = {
    "portal_id": 1600,
    "title": "Pregão Eletrônico 80.2026",
    "field_changes": [{"field_name": "status", "before": "Aberto", "after": "Encerrado"}],
}


def _read(file_path: Path) -> ElementTree.Element:
    """Reads the saved feed.

    Args:
        file_path: Feed file.

    Returns:
        The root element.
    """
    return ElementTree.parse(file_path).getroot()


def test_feed_with_new_and_changed(tmp_path: Path) -> None:
    """Each new or changed notice becomes an entry linking to the notice on the portal, newest first."""
    _save(tmp_path, "20261219T061700", [_city("Andradina", _changes([], [CHANGED]))])
    _save(tmp_path, "20261220T061700", [_city("Belford Roxo", _changes([NEW], []))])
    root = _read(build_feed(tmp_path, tmp_path / "site", "https://exemplo.github.io/s/"))
    assert root.tag == f"{A}feed"
    assert root.findtext(f"{A}updated") == "2026-12-20T06:17:00-03:00"
    own = root.find(f"{A}link[@rel='self']")
    assert own is not None and own.get("href") == "https://exemplo.github.io/s/feed.xml"
    items = root.findall(f"{A}entry")
    assert [i.findtext(f"{A}title") for i in items] == [
        "Belford Roxo: Pregão Eletrônico 93/2026: Pregão Eletrônico 93.2026",
        "Andradina (changed): Pregão Eletrônico 80.2026",
    ]
    link = items[0].find(f"{A}link")
    assert link is not None and link.get("href") == "https://www.belfordroxo.sp.gov.br/portal/editais/0/1/1700/"
    assert items[0].findtext(f"{A}summary") == "status: Aberto; Aquisição de <cestas> & kits"
    assert items[1].findtext(f"{A}summary") == "status: Aberto → Encerrado"
    assert items[0].findtext(f"{A}id") == (
        "tag:pauloh7.github.io,2026:sentinela-editais/20261220T061700/Belford%20Roxo/1700/novo"
    )
    assert len({i.findtext(f"{A}id") for i in items}) == 2


def test_city_not_compared_and_old_result_yield_no_entries(tmp_path: Path) -> None:
    """A collection not compared (error, no baseline) and a result from before the changes yield no new notice."""
    _save(
        tmp_path,
        "20261220T061700",
        [
            _city("Andradina", _changes([NEW], [], compared=False)),
            _city("Aparecida", None),
        ],
    )
    root = _read(build_feed(tmp_path, tmp_path / "site"))
    assert root.findall(f"{A}entry") == []
    assert root.findtext(f"{A}updated") == "2026-12-20T06:17:00-03:00"


def test_feed_reads_only_the_most_recent_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs beyond the limit are left out, and the entry cap cuts the oldest ones."""
    for day in (18, 19, 20):
        _save(tmp_path, f"202612{day}T061700", [_city("Andradina", _changes([{**NEW, "portal_id": day}], []))])
    assert [e["link"][-3:-1] for e in feed.entries(tmp_path, runs=2)] == ["20", "19"]
    monkeypatch.setattr(feed, "MAX_ENTRIES", 1)
    assert [e["link"][-3:-1] for e in feed.entries(tmp_path)] == ["20"]


def test_no_runs_is_an_error(tmp_path: Path) -> None:
    """Without saved runs there is no feed: it does not come out empty as if there were no changes."""
    with pytest.raises(FileNotFoundError):
        build_feed(tmp_path, tmp_path / "site")


@pytest.mark.parametrize(
    ("notice", "expected"),
    [
        (
            {"method": "Pregão Eletrônico", "number": "51/2026", "title": "Pregão Eletrônico nº 51/2026 - SRP"},
            "Pregão Eletrônico nº 51/2026 - SRP",
        ),
        (
            {"method": "Pregão Eletrônico", "number": "93/2026", "title": "Pregão Eletrônico 93.2026"},
            "Pregão Eletrônico 93/2026: Pregão Eletrônico 93.2026",
        ),
        ({"method": "Dispensa", "number": None, "title": "Dispensa 8.2026"}, "Dispensa 8.2026"),
        ({"method": "Dispensa", "number": "8/2026", "title": None}, "Dispensa 8/2026"),
    ],
)
def test_title_does_not_repeat_the_number(notice: dict[str, Any], expected: str) -> None:
    """The portal title goes alone when it already has the number (real titles from Costa Rica and Andradina)."""
    assert feed._notice_title(notice) == expected


def test_run_date_in_brasilia_time() -> None:
    """The run name is in Brasília time."""
    assert run_date("20261220T083545").isoformat() == "2026-12-20T08:35:45-03:00"
