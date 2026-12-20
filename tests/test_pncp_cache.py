"""PNCP records kept between runs: what is asked for, what is kept, and what a failure leaves untouched."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from sentinela import pncp, pncp_cache
from sentinela.pncp_store import cost_text, read_records

START, END = date(2026, 10, 21), date(2026, 12, 19)
NO_PACER = pncp.Pacer(0)
CITIES = [
    {"name": "A", "state": "SP", "cnpj": "1"},
    {"name": "B", "state": "MG", "cnpj": "2"},
    {"name": "C", "state": "SP", "cnpj": "3"},
]


def _record(control: str, cnpj: str, published: str) -> dict[str, Any]:
    """A PNCP record with only what the cache and the cross-check read.

    Args:
        control: ``numeroControlePNCP``.
        cnpj: CNPJ of the agency.
        published: Day of publication, ISO.

    Returns:
        The record.
    """
    return {
        "numeroControlePNCP": control,
        "orgaoEntidade": {"cnpj": cnpj},
        "dataPublicacaoPncp": f"{published}T10:00:00",
    }


def _refresh(data: Path, run: Path, end: date = END) -> list[str]:
    """Run ``refresh`` for ``CITIES`` and return the cities released, in order.

    Args:
        data: The ``data`` folder.
        run: Folder of the run, where the snapshots go.
        end: Last day of the window.

    Returns:
        The names passed to ``ready``.
    """
    released: list[str] = []
    pncp_cache.refresh(
        CITIES, data, START, end, lambda city: run / city["name"] / "pncp.json.gz", released.append, NO_PACER
    )
    return released


class FakePncp:
    """Stands in for the PNCP: records every query and answers with the records of its scope and days."""

    def __init__(self) -> None:
        """Start with no query, no record and no failing scope."""
        self.made: list[dict[str, Any]] = []
        self.records: list[dict[str, Any]] = []
        self.failing: set[str] = set()

    def query(
        self, scope: dict[str, str], start: date, end: date, *args: object, **kwargs: Any
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Answer one query like ``pncp.query_records``.

        Args:
            scope: ``{"cnpj": ...}`` or ``{"uf": ...}``.
            start: First day.
            end: Last day.
            *args: Ignored (pacer, client).
            **kwargs: ``usage``, which gets 20 requests.

        Returns:
            The records of the scope published in the days, and the failures.
        """
        self.made.append({**scope, "start": start, "end": end})
        kwargs["usage"].requests += 20
        key = scope.get("cnpj") or scope["uf"]
        if key in self.failing:
            return [], ["method 6, page 1: HTTP 500"]
        state_of = {c["cnpj"]: c["state"] for c in CITIES}
        records = [
            r
            for r in self.records
            if start.isoformat() <= r["dataPublicacaoPncp"][:10] <= end.isoformat()
            and key in (r["orgaoEntidade"]["cnpj"], state_of.get(r["orgaoEntidade"]["cnpj"]))
        ]
        return records, []


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> FakePncp:
    """Replace the PNCP queries with a ``FakePncp``.

    Args:
        monkeypatch: pytest fixture.

    Returns:
        The fake, to fill with records and to read the queries made.
    """
    fake = FakePncp()
    monkeypatch.setattr(pncp, "query_records", fake.query)
    return fake


def test_first_run_asks_each_city_by_cnpj_for_the_whole_window(tmp_path: Path, answers: FakePncp) -> None:
    """Nothing kept: one query per CNPJ, over the window, and the cities are released in file order."""
    answers.records += [_record("a1", "1", "2026-11-02"), _record("b1", "2", "2026-12-01")]
    released = _refresh(tmp_path / "data", tmp_path / "run")
    assert released == ["A", "B", "C"]
    assert answers.made == [
        {"cnpj": "1", "start": START, "end": END},
        {"cnpj": "2", "start": START, "end": END},
        {"cnpj": "3", "start": START, "end": END},
    ]
    snapshot = read_records(tmp_path / "run" / "A" / "pncp.json.gz")
    assert [r["numeroControlePNCP"] for r in snapshot["records"]] == ["a1"]
    assert snapshot["window"] == [START.isoformat(), END.isoformat()]
    coverage = pncp_cache.read_coverage(tmp_path / "data")
    assert coverage["1"] == {"since": START.isoformat(), "through": END.isoformat()}


def test_next_run_asks_once_per_state_for_the_new_days(tmp_path: Path, answers: FakePncp) -> None:
    """With the window kept, the next day is one query per state, merged into what each city has."""
    data = tmp_path / "data"
    answers.records.append(_record("a1", "1", "2026-11-02"))
    _refresh(data, tmp_path / "run1")
    answers.made.clear()
    answers.records.append(_record("a2", "1", "2026-12-20"))
    answers.records.append(_record("other", "9", "2026-12-20"))
    released = _refresh(data, tmp_path / "run2", end=date(2026, 12, 20))
    assert answers.made == [
        {"uf": "SP", "start": date(2026, 12, 20), "end": date(2026, 12, 20)},
        {"uf": "MG", "start": date(2026, 12, 20), "end": date(2026, 12, 20)},
    ]
    assert released == ["A", "C", "B"]
    snapshot = read_records(tmp_path / "run2" / "A" / "pncp.json.gz")
    assert [r["numeroControlePNCP"] for r in snapshot["records"]] == ["a1", "a2"]
    assert snapshot["queries"]["scope"] == "state SP" and snapshot["queries"]["shared_by"] == 2
    assert "shared by 2 cities" in cost_text(snapshot["queries"])
    assert sorted(pncp_cache.read_kept(data, "3")) == []


def test_failed_state_query_keeps_everything_and_shows_the_failure(tmp_path: Path, answers: FakePncp) -> None:
    """A failed query changes nothing kept: the city shows the failure, and the next run asks from the same day."""
    data = tmp_path / "data"
    answers.records.append(_record("a1", "1", "2026-11-02"))
    _refresh(data, tmp_path / "run1")
    answers.failing.add("SP")
    answers.records.append(_record("a2", "1", "2026-12-20"))
    _refresh(data, tmp_path / "run2", end=date(2026, 12, 20))
    snapshot = read_records(tmp_path / "run2" / "A" / "pncp.json.gz")
    assert snapshot["failures"] == ["method 6, page 1: HTTP 500"]
    assert [r["numeroControlePNCP"] for r in snapshot["records"]] == ["a1"]
    assert pncp_cache.read_coverage(data)["1"]["through"] == END.isoformat()
    assert pncp_cache.read_coverage(data)["2"]["through"] == "2026-12-20"
    answers.failing.clear()
    answers.made.clear()
    _refresh(data, tmp_path / "run3", end=date(2026, 12, 20))
    assert {"uf": "SP", "start": date(2026, 12, 20), "end": date(2026, 12, 20)} in answers.made
    assert [r["numeroControlePNCP"] for r in read_records(tmp_path / "run3" / "A" / "pncp.json.gz")["records"]] == [
        "a1",
        "a2",
    ]


def test_records_that_leave_the_window_are_dropped(tmp_path: Path, answers: FakePncp) -> None:
    """The window moves one day: a purchase published on its old first day is no longer kept or cross-checked."""
    data = tmp_path / "data"
    answers.records.append(_record("old", "1", START.isoformat()))
    _refresh(data, tmp_path / "run1")
    released: list[str] = []
    pncp_cache.refresh(
        CITIES[:1],
        data,
        date(2026, 10, 22),
        date(2026, 12, 20),
        lambda city: tmp_path / "run2" / city["name"] / "pncp.json.gz",
        released.append,
        NO_PACER,
    )
    assert pncp_cache.read_kept(data, "1") == {}
    assert read_records(tmp_path / "run2" / "A" / "pncp.json.gz")["records"] == []


def test_run_twice_on_the_same_day_asks_nothing(tmp_path: Path, answers: FakePncp) -> None:
    """The kept records already reach the end of the window: no request, and the cost says so."""
    data = tmp_path / "data"
    _refresh(data, tmp_path / "run1")
    answers.made.clear()
    assert _refresh(data, tmp_path / "run2") == ["A", "B", "C"]
    assert answers.made == []
    queries = read_records(tmp_path / "run2" / "B" / "pncp.json.gz")["queries"]
    assert cost_text(queries).startswith("no request")


def test_new_city_or_window_not_covered_is_asked_by_cnpj(tmp_path: Path) -> None:
    """A CNPJ without records, or whose records start after the window, gets the whole window by CNPJ."""
    coverage = {
        "1": {"since": START.isoformat(), "through": "2026-12-18"},
        "3": {"since": "2026-11-01", "through": "2026-12-18"},
    }
    batches, up_to_date = pncp_cache.plan(CITIES, coverage, START, END)
    assert [(b.label, b.start, [c["name"] for c in b.cities]) for b in batches] == [
        ("state SP", date(2026, 12, 19), ["A"]),
        ("CNPJ 2", START, ["B"]),
        ("CNPJ 3", START, ["C"]),
    ]
    assert up_to_date == []


def test_window_ends_the_day_before_the_run() -> None:
    """Every day asked for is complete: the publications of the day of the run go in the next run."""
    assert pncp_cache.window(date(2026, 12, 21), 60) == (date(2026, 10, 22), date(2026, 12, 20))


def test_kept_records_are_one_per_line_in_control_number_order(tmp_path: Path, answers: FakePncp) -> None:
    """So the daily diff of the ``dados`` branch shows only the purchases that changed."""
    answers.records += [_record("z", "1", "2026-11-03"), _record("a", "1", "2026-11-02")]
    _refresh(tmp_path / "data", tmp_path / "run")
    lines = (tmp_path / "data" / "pncp" / "1.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["numeroControlePNCP"] for line in lines] == ["a", "z"]


def test_method_count_different_from_the_total_is_a_failure() -> None:
    """A page that shifted while paging loses or repeats a record: the count no longer matches ``totalRegistros``."""

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.params["codigoModalidadeContratacao"] != "6":
            return httpx.Response(204)
        page = int(request.url.params["pagina"])
        records = [{"numeroControlePNCP": f"x{page}"}, {"numeroControlePNCP": "repeated"}]
        return httpx.Response(200, json={"totalPaginas": 2, "totalRegistros": 4, "data": records})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        records, failures = pncp.query_records({"uf": "SP"}, START, END, NO_PACER, client)
    assert records == []
    assert failures == ["method 6: read 4 records (3 distinct), the API reports 4"]


def test_answer_without_total_is_a_failure() -> None:
    """Without ``totalRegistros`` there is nothing to prove the reading complete."""

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.params["codigoModalidadeContratacao"] != "8":
            return httpx.Response(204)
        return httpx.Response(200, json={"totalPaginas": 1, "data": [{"numeroControlePNCP": "a"}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        records, failures = pncp.query_records({"cnpj": "1"}, START, END, NO_PACER, client)
    assert (records, failures) == ([], ["method 8, page 1: no totalRegistros in the answer"])
