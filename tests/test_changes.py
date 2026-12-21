"""Changes between runs: new, changed and removed notices, and when the comparison does not count."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from sentinela.changes import (
    BASELINE_FILE,
    NOTICES_DIR,
    OLD_NOTICES_FILE,
    city_file,
    compare_city,
    read_baseline,
    save_baseline,
    summary,
)
from sentinela.panel import build_panel, changes_section


def _notice(
    portal_id: int, status: str = "Aberto", updated_on: str = "01/12/2026 às 10h00", **fields: str
) -> dict[str, Any]:
    """Builds a notice as saved in the baseline files.

    Args:
        portal_id: Notice id on the portal.
        status: Status shown in the listing.
        updated_on: Update date shown by the portal.
        **fields: Extra labels for ``fields``.

    Returns:
        The notice.
    """
    return {
        "city": "Andradina",
        "portal_id": portal_id,
        "title": f"Pregão {portal_id}.2026",
        "description": f"Objeto do edital {portal_id}",
        "fields": {
            "Nº Licitação": f"{portal_id}/2026",
            "Modalidade": "Pregão Eletrônico",
            "Situação": status,
            **fields,
        },
        "status": status,
        "updated_at": updated_on,
        "restricted": False,
        "unknown_labels": [],
        "estimated_value": None,
        "awarded_value": None,
        "csv_notice_number": None,
        "confirmed_by_csv": True,
    }


def test_new_changed_removed_and_only_updated() -> None:
    """Each kind of difference lands in the right list; an unchanged notice appears in none."""
    baseline = [_notice(1), _notice(2), _notice(3), _notice(4)]
    current_notices = [
        _notice(1),
        _notice(2, status="Encerrado"),
        _notice(4, updated_on="05/12/2026 às 09h00"),
        _notice(5),
    ]
    changes = compare_city("ok", current_notices, baseline, "20261219T204129")
    assert changes.compared
    assert [e["portal_id"] for e in changes.new] == [5]
    assert [(a.portal_id, [(m.field_name, m.before, m.after) for m in a.field_changes]) for a in changes.changed] == [
        (2, [("status", "Aberto", "Encerrado"), ("Situação", "Aberto", "Encerrado")])
    ]
    assert [e["portal_id"] for e in changes.removed] == [3]
    assert [e["portal_id"] for e in changes.updated] == [4]


def test_label_that_appears_or_disappears_is_a_change() -> None:
    """A new label in ``fields`` (e.g. an opening date just published) is a change, with an empty before."""
    changes = compare_city("ok", [_notice(1, Realização="20/12/2026 às 09h00")], [_notice(1)], "x")
    assert [(m.field_name, m.before, m.after) for m in changes.changed[0].field_changes] == [
        ("Realização", None, "20/12/2026 às 09h00")
    ]


@pytest.mark.parametrize("verdict", ["error", "suspicious"])
def test_unapproved_collection_is_not_compared(verdict: str) -> None:
    """A collection with an error or a suspicion may have read only part of the list: nothing becomes removed."""
    changes = compare_city(verdict, [_notice(1)], [_notice(1), _notice(2)], "x")
    assert not changes.compared
    assert changes.reason == f"collection with verdict {verdict}"
    assert (changes.new, changes.removed) == ([], [])


def test_without_baseline_is_not_compared() -> None:
    """First approved collection of the city: there is nothing to compare with, and nothing shows up as new."""
    changes = compare_city("ok", [_notice(1)], None, None)
    assert not changes.compared
    assert changes.reason == "no earlier approved collection"
    assert changes.new == []


def test_repeated_ids_are_not_compared() -> None:
    """Two notices with the same id cannot be told apart by id: the city is left without a comparison."""
    changes = compare_city("ok", [_notice(1), _notice(1, status="Encerrado")], [_notice(1)], "x")
    assert not changes.compared
    assert changes.reason == "repeated ids in the current run: [1]"


def test_confirmed_empty_removes_everything() -> None:
    """Empty list confirmed by the portal's message: every notice of the baseline comes out as removed."""
    changes = compare_city("confirmed_empty", [], [_notice(1), _notice(2)], "x")
    assert changes.compared
    assert [e["portal_id"] for e in changes.removed] == [1, 2]


def _save(folder: Path, notices: list[dict[str, Any]], origin: dict[str, str]) -> None:
    """Saves a baseline to the data folder, in the old single file.

    Args:
        folder: The ``data`` folder.
        notices: Baseline notices.
        origin: City → run.
    """
    folder.mkdir(parents=True, exist_ok=True)
    (folder / OLD_NOTICES_FILE).write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in notices), encoding="utf-8"
    )
    (folder / BASELINE_FILE).write_text(json.dumps(origin), encoding="utf-8")


def test_saving_baseline_replaces_only_the_approved_cities(tmp_path: Path) -> None:
    """An approved city gets a new baseline; one with an error or that did not run keeps it; one not in the YAML goes.

    The previous baseline is in the old single file: after saving it is split into one file per city and the old
    file is gone.
    """
    baseline_b = {**_notice(20), "city": "B"}
    baseline_c = {**_notice(30), "city": "C"}
    _save(
        tmp_path,
        [{**_notice(1), "city": "A"}, baseline_b, baseline_c, {**_notice(40), "city": "Antiga"}],
        {"A": "e1", "B": "e1", "C": "e2", "Antiga": "e1"},
    )
    current_notices = {"A": [{**_notice(2), "city": "A"}], "B": [{**_notice(21), "city": "B"}]}
    save_baseline(tmp_path, ["A", "B", "C"], {"A": "ok", "B": "error"}, current_notices, "e3")
    notices, origin = read_baseline(tmp_path)
    assert origin == {"A": "e3", "B": "e1", "C": "e2"}
    assert {city: [e["portal_id"] for e in listing] for city, listing in notices.items()} == {
        "A": [2],
        "B": [20],
        "C": [30],
    }
    assert notices["B"] == [baseline_b]
    assert not (tmp_path / OLD_NOTICES_FILE).exists()
    assert sorted(a.name for a in (tmp_path / NOTICES_DIR).iterdir()) == ["a.jsonl", "b.jsonl", "c.jsonl"]


def test_dropped_city_loses_its_file_and_unchanged_city_keeps_the_same_bytes(tmp_path: Path) -> None:
    """With one file per city, a city not in the YAML loses its file and one that kept its baseline keeps its bytes."""
    current_notices = {"São Paulo": [{**_notice(1), "city": "São Paulo"}], "Antiga": [{**_notice(2), "city": "Antiga"}]}
    save_baseline(tmp_path, ["São Paulo", "Antiga"], {"São Paulo": "ok", "Antiga": "ok"}, current_notices, "e1")
    path = city_file(tmp_path, "São Paulo")
    assert path.name == "saopaulo.jsonl"
    before = path.read_bytes()
    save_baseline(tmp_path, ["São Paulo"], {"São Paulo": "error"}, {}, "e2")
    assert path.read_bytes() == before
    assert not city_file(tmp_path, "Antiga").exists()
    assert read_baseline(tmp_path)[1] == {"São Paulo": "e1"}
    assert [a.name for a in (tmp_path / NOTICES_DIR).iterdir()] == ["saopaulo.jsonl"]


def test_city_with_source_run_and_no_file_is_an_error(tmp_path: Path) -> None:
    """Without the city's file, reading fails: an empty baseline would make every notice of it come out as new."""
    save_baseline(tmp_path, ["A", "B"], {"A": "ok", "B": "ok"}, {"A": [], "B": [{**_notice(1), "city": "B"}]}, "e1")
    city_file(tmp_path, "B").unlink()
    with pytest.raises(FileNotFoundError, match="baseline of B"):
        read_baseline(tmp_path)


def test_file_with_a_notice_of_another_city_is_an_error(tmp_path: Path) -> None:
    """A city file with a notice of another city is refused, instead of mixing the two baselines."""
    save_baseline(tmp_path, ["A"], {"A": "ok"}, {"A": [{**_notice(1), "city": "A"}]}, "e1")
    city_file(tmp_path, "A").write_text(json.dumps({**_notice(1), "city": "B"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="another city"):
        read_baseline(tmp_path)


def test_two_cities_with_the_same_file_is_an_error(tmp_path: Path) -> None:
    """Names that differ only in accents or spaces would share a file: saving stops before overwriting."""
    with pytest.raises(ValueError, match="same baseline file"):
        save_baseline(tmp_path, ["Vera Cruz", "Veracruz"], {"Vera Cruz": "ok", "Veracruz": "ok"}, {}, "e1")
    assert not (tmp_path / BASELINE_FILE).exists()


def test_saving_without_previous_baseline_saves_only_the_approved(tmp_path: Path) -> None:
    """Without a previous baseline, a city with an error is left out: on the next run it also has no comparison."""
    save_baseline(tmp_path, ["A", "B"], {"A": "ok", "B": "error"}, {"A": [{**_notice(1), "city": "A"}], "B": []}, "e1")
    notices, origin = read_baseline(tmp_path)
    assert origin == {"A": "e1"}
    assert list(notices) == ["A"]


def test_summary() -> None:
    """The summary counts each list and gives the source run, or the reason it did not compare."""
    changes = compare_city("ok", [_notice(1, updated_on="02/12/2026"), _notice(2)], [_notice(1)], "e1")
    assert summary(asdict(changes)) == "1 new, 0 changed, 0 removed, 1 with only a new update date (since e1)"
    assert summary(asdict(compare_city("error", [], None, None))) == "not compared (collection with verdict error)"


def test_panel_shows_link_and_escapes_the_text() -> None:
    """The panel links the new notice to its page on the portal and escapes the text that came from the portal."""
    new_notice = _notice(7)
    new_notice["description"] = "<script>alert(1)</script>"
    changes = asdict(compare_city("ok", [new_notice], [], "e1"))
    run: dict[str, Any] = {
        "run": "e2",
        "pncp_window": None,
        "cities": [
            {
                "city": "Andradina",
                "host": "https://www.andradina.sp.gov.br",
                "verdict": "ok",
                "reported_total": 1,
                "extracted_count": 1,
                "page_count": 1,
                "findings": [],
                "pncp": None,
                "changes": changes,
            }
        ],
    }
    panel = build_panel(run)
    assert "href='https://www.andradina.sp.gov.br/portal/editais/0/1/7/'" in panel
    assert "<script>" not in panel
    assert "&lt;script&gt;" in panel


def test_cities_with_no_change_share_one_line() -> None:
    """Only a city compared with no difference goes to the shared line; one not compared keeps its reason in sight."""
    same, moved = _notice(7), _notice(7)
    moved["updated_at"] = "01/01/2027 às 08h00"
    results = {
        "Quiet A": compare_city("ok", [same], [same], "e1"),
        "Quiet B": compare_city("ok", [same], [same], "e1"),
        "New": compare_city("ok", [same], [], "e1"),
        "Moved": compare_city("ok", [moved], [same], "e1"),
        "Failed": compare_city("error", [], None, None),
    }
    cities = [{"city": name, "host": "https://a", "changes": asdict(changes)} for name, changes in results.items()]
    before, shared = changes_section({"cities": cities}).split("<summary>2 cities with no change</summary>")
    assert all(f"<b>{name}</b>" in before for name in ("New", "Moved", "Failed"))
    assert "not compared (collection with verdict error)" in before
    assert "Quiet" not in before
    assert all(f"<b>{name}</b>" in shared for name in ("Quiet A", "Quiet B"))


def test_run_without_changes_has_no_section() -> None:
    """A ``result.json`` from before the changes existed yields the panel without the section."""
    run = {"run": "e1", "pncp_window": None, "cities": [{"city": "A", "host": "https://a"}]}
    assert changes_section(run) == ""


def test_confirmed_empty_baseline_is_compared_on_the_next_run(tmp_path: Path) -> None:
    """An approved city with zero notices (confirmed empty) has an empty baseline: next run, a notice comes in as new.

    On 2026-12-20 Belford Roxo, with its empty list confirmed, came out as "no earlier approved collection".
    """
    save_baseline(tmp_path, ["Belford Roxo"], {"Belford Roxo": "confirmed_empty"}, {"Belford Roxo": []}, "e1")
    notices, origin = read_baseline(tmp_path)
    assert (notices, origin) == ({"Belford Roxo": []}, {"Belford Roxo": "e1"})
    changes = compare_city("ok", [_notice(9)], notices["Belford Roxo"], origin["Belford Roxo"])
    assert changes.compared
    assert [e["portal_id"] for e in changes.new] == [9]
