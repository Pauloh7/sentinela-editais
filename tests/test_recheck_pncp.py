"""Recomputing the PNCP cross-check of a run already published."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import asdict
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sentinela.changes import city_file
from sentinela.models import Notice


def _script() -> ModuleType:
    """Loads ``scripts/recheck_pncp.py``, which is not in a package."""
    file_path = Path(__file__).resolve().parent.parent / "scripts" / "recheck_pncp.py"
    spec = importlib.util.spec_from_file_location("recheck_pncp", file_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT = _script()
CITY = {"name": "Vera Cruz", "cnpj": "1"}


def _data(folder: Path) -> dict[str, Any]:
    """Write one notice and two PNCP records, one of them outside the window, and return the run's result."""
    fields = {"Nº Licitação": "87/2026", "Nº Processo": "594/2026", "Modalidade": "Pregão Eletrônico"}
    notices = city_file(folder, "Vera Cruz")
    notices.parent.mkdir()
    notices.write_text(json.dumps(asdict(Notice(6719, "t", "d", fields, "Aberto", None, False))), encoding="utf-8")
    record = {
        "orgaoEntidade": {"cnpj": "1"},
        "numeroControlePNCP": "in",
        "numeroCompra": "PCE 87",
        "anoCompra": 2026,
        "processo": "594/2026",
        "modalidadeNome": "Pregão - Eletrônico",
        "dataPublicacaoPncp": "2026-10-22T14:55:41",
    }
    old = {**record, "numeroControlePNCP": "out", "dataPublicacaoPncp": "2026-10-01T08:00:00"}
    (folder / "pncp").mkdir()
    (folder / "pncp" / "1.jsonl").write_text(f"{json.dumps(record)}\n{json.dumps(old)}\n", encoding="utf-8")
    check = {"window": ["2026-10-22", "2026-12-20"], "purchases": 1, "keyless": ["in"], "failures": []}
    return {"cities": [{"city": "Vera Cruz", "extracted_count": 1, "pncp": check}, {"city": "X", "pncp": None}]}


def test_recheck_applies_the_current_rules(tmp_path: Path) -> None:
    """The purchase the run had left without a key is matched, and the one outside the window stays out."""
    check = SCRIPT.recheck(tmp_path, _data(tmp_path), [CITY])["cities"][0]["pncp"]
    assert (check["purchases"], check["matched"], check["keyless"]) == (1, [("in", 6719)], [])


def test_recheck_refuses_the_data_of_another_run(tmp_path: Path) -> None:
    """Notices that are not the ones the run counted would give a wrong report."""
    result = _data(tmp_path)
    result["cities"][0]["extracted_count"] = 2
    with pytest.raises(ValueError, match="is it the commit of that run"):
        SCRIPT.recheck(tmp_path, result, [CITY])


def test_measure_counts_where_the_subject_pattern_sends_a_known_purchase(tmp_path: Path) -> None:
    """The notice of the fixture has no posting date, so the subject pattern finds nothing for the known purchase."""
    result = SCRIPT.recheck(tmp_path, _data(tmp_path), [CITY])
    result["cities"].pop()
    assert SCRIPT.measure(tmp_path, result, [CITY]) == {"same": 0, "other": 0, "ambiguous": 0, "none": 1}
