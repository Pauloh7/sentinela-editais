"""Collection of several cities: portals and PNCP in parallel, shared server queued and output in file order."""

from __future__ import annotations

import dataclasses
import gzip
import json
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_collection import _inocencia_portal

from sentinela import cli, pncp, pncp_cache, pncp_store, runner, servers
from sentinela import collection as collection_module
from sentinela import portals as portal_registry

DELAY = {"lenta": 0.4, "vizinha": 0.4, "media": 0.2, "rapida": 0.0}
"""Seconds each fake portal takes per response, so the first city of the file finishes last."""
ADDRESSES = {
    "lenta.sp.gov.br": "10.0.0.1",
    "vizinha.sp.gov.br": "10.0.0.1",
    "media.sp.gov.br": "10.0.0.2",
    "rapida.sp.gov.br": "10.0.0.3",
    "quebrado.sp.gov.br": "10.0.0.4",
}
"""Fake IP of each portal: ``vizinha`` shares the server of ``lenta``, like Candeias and Itapuí."""


class Counter:
    """Counts how many calls are in progress at the same time, in total and per key."""

    def __init__(self) -> None:
        """Start with no call in progress."""
        self._lock = threading.Lock()
        self._now: dict[str, int] = {}
        self.maximum: dict[str, int] = {}

    def enter(self, key: str) -> None:
        """Record the start of a call.

        Args:
            key: Group of the call (e.g. the server).
        """
        with self._lock:
            for k in (key, "*"):
                self._now[k] = self._now.get(k, 0) + 1
                self.maximum[k] = max(self.maximum.get(k, 0), self._now[k])

    def leave(self, key: str) -> None:
        """Record the end of a call.

        Args:
            key: Group of the call.
        """
        with self._lock:
            for k in (key, "*"):
                self._now[k] -= 1


def _write_cities(folder: Path, cities: list[tuple[str, str, str | None]]) -> Path:
    """Write a test ``cities.yaml``.

    Args:
        folder: Where to write.
        cities: Tuples (name, host, cnpj).

    Returns:
        The path of the file.
    """
    lines = ["cities:"]
    for name, host, cnpj in cities:
        lines.append(f'  - {{name: {name}, state: SP, host: "{host}", cnpj: {json.dumps(cnpj)}}}')
    path = folder / "cities.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def portals(monkeypatch: pytest.MonkeyPatch) -> Counter:
    """Replace the network with fake portals serving the real Inocência page and count the concurrent collections.

    The ``quebrado`` portal raises an exception that is not a network one, as a programming error would. DNS is fake
    too (``ADDRESSES``).

    Args:
        monkeypatch: pytest fixture.

    Returns:
        The counter of collections in progress, per server IP.
    """
    counter = Counter()
    real = collection_module.collect_city

    def fake_collect(host: str, folder: Path) -> collection_module.Collection:
        name = servers.host_name(host)
        server = ADDRESSES[name]
        label = name.split(".")[0]
        if label == "quebrado":
            raise RuntimeError("simulated defect")

        def respond(request: httpx.Request) -> httpx.Response:
            time.sleep(DELAY.get(label, 0.0))
            return _inocencia_portal(request)

        counter.enter(server)
        try:
            with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
                return real(host, folder, pause=0, client=client)
        finally:
            counter.leave(server)

    instar = portal_registry.PORTALS["instar"]
    monkeypatch.setitem(portal_registry.PORTALS, "instar", dataclasses.replace(instar, collect=fake_collect))
    monkeypatch.setattr(servers, "addresses", lambda name: frozenset({ADDRESSES[name]}))
    return counter


def _read(run_dir: Path) -> tuple[dict[str, Any], list[str]]:
    """Read the result and the city of each stored notice.

    Args:
        run_dir: Folder returned by ``collect``.

    Returns:
        The ``result.json`` and the list of cities of the lines of ``notices.jsonl``, in order.
    """
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    lines = (run_dir / "notices.jsonl").read_text(encoding="utf-8").splitlines()
    return result, [json.loads(line)["city"] for line in lines]


def test_portals_in_parallel_and_output_in_file_order(tmp_path: Path, portals: Counter) -> None:
    """The first city finishes last, but the result and the notices come out in the order of the file."""
    cities = _write_cities(
        tmp_path,
        [
            ("Lenta", "https://lenta.sp.gov.br", None),
            ("Media", "https://media.sp.gov.br", None),
            ("Rapida", "https://rapida.sp.gov.br", None),
        ],
    )
    folder = runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=3)
    result, city_notices = _read(folder)
    assert [c["city"] for c in result["cities"]] == ["Lenta", "Media", "Rapida"]
    assert [c["verdict"] for c in result["cities"]] == ["ok", "ok", "ok"]
    assert city_notices == ["Lenta", "Media", "Rapida"]
    assert portals.maximum["*"] == 3


def test_one_portal_at_a_time_with_concurrent_1(tmp_path: Path, portals: Counter) -> None:
    """With ``concurrent=1`` the collection goes back to one city after the other."""
    cities = _write_cities(
        tmp_path,
        [
            ("Lenta", "https://lenta.sp.gov.br", None),
            ("Rapida", "https://rapida.sp.gov.br", None),
        ],
    )
    runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=1)
    assert portals.maximum["*"] == 1


def test_same_server_never_in_parallel(tmp_path: Path, portals: Counter) -> None:
    """Two cities on the same server (with and without ``www.``) are collected one after the other."""
    cities = _write_cities(
        tmp_path,
        [
            ("A", "https://lenta.sp.gov.br", None),
            ("B", "https://www.lenta.sp.gov.br", None),
            ("C", "https://rapida.sp.gov.br", None),
        ],
    )
    folder = runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=4)
    assert portals.maximum["10.0.0.1"] == 1
    assert portals.maximum["*"] == 2
    assert [c["verdict"] for c in _read(folder)[0]["cities"]] == ["ok", "ok", "ok"]


def test_different_names_on_the_same_ip_never_in_parallel(tmp_path: Path, portals: Counter) -> None:
    """Two portals with different domains and the same IP are collected one after the other."""
    cities = _write_cities(
        tmp_path,
        [
            ("Lenta", "https://lenta.sp.gov.br", None),
            ("Rapida", "https://rapida.sp.gov.br", None),
            ("Vizinha", "https://www.vizinha.sp.gov.br", None),
        ],
    )
    folder = runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=4)
    assert portals.maximum["10.0.0.1"] == 1
    assert portals.maximum["*"] == 2
    result, city_notices = _read(folder)
    assert [c["city"] for c in result["cities"]] == ["Lenta", "Rapida", "Vizinha"]
    assert city_notices == ["Lenta", "Rapida", "Vizinha"]


def test_grouping_merges_groups_linked_by_ip_and_keeps_the_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """A portal that shares an IP with two groups already formed merges both; a name without DNS stays alone."""
    ips = {"a.gov.br": {"1"}, "b.gov.br": {"2"}, "c.gov.br": {"3"}, "d.gov.br": {"1", "2"}, "e.gov.br": set()}
    monkeypatch.setattr(servers, "addresses", lambda name: frozenset(ips[name]))
    cities = [{"name": n.upper(), "host": f"https://{n}.gov.br"} for n in "abcde"]
    groups = servers.group_by_server(cities)
    assert [[c["name"] for c in group] for group in groups] == [["A", "B", "D"], ["C"], ["E"]]


def test_exception_in_one_city_does_not_bring_down_the_others(tmp_path: Path, portals: Counter) -> None:
    """An unexpected error becomes ``error`` for that city only, with the reason; the others come out normally."""
    cities = _write_cities(
        tmp_path,
        [
            ("Lenta", "https://lenta.sp.gov.br", None),
            ("Quebrada", "https://quebrado.sp.gov.br", None),
            ("Rapida", "https://rapida.sp.gov.br", None),
        ],
    )
    folder = runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=3)
    result, city_notices = _read(folder)
    verdicts = {c["city"]: c["verdict"] for c in result["cities"]}
    assert verdicts == {"Lenta": "ok", "Quebrada": "error", "Rapida": "ok"}
    broken = result["cities"][1]
    assert next((f["rule"], f["detail"]) for f in broken["findings"] if f["severity"] == "error") == (
        "collection",
        "unexpected collection failure: RuntimeError: simulated defect",
    )
    assert city_notices == ["Lenta", "Rapida"]


def _fake_pncp(monkeypatch: pytest.MonkeyPatch) -> tuple[Counter, list[str]]:
    """Replace the PNCP queries with ones that count the queries made at the same time.

    Args:
        monkeypatch: pytest fixture.

    Returns:
        The counter and the list of CNPJs in the order the queries started.
    """
    in_pncp = Counter()
    order: list[str] = []

    def fake_query(scope: dict[str, str], *args: object, **kwargs: object) -> tuple[list[Any], list[str]]:
        in_pncp.enter("pncp")
        try:
            order.append(scope.get("cnpj") or scope["uf"])
            time.sleep(0.2)
        finally:
            in_pncp.leave("pncp")
        return [], []

    monkeypatch.setattr(pncp, "query_records", fake_query)
    monkeypatch.setattr(pncp_store, "cross_check", lambda notices, path: {"failures": ["simulated"]})
    monkeypatch.setattr(pncp_store, "read_queries", lambda path: None)
    return in_pncp, order


THREE_WITH_CNPJ: list[tuple[str, str, str | None]] = [
    ("Lenta", "https://lenta.sp.gov.br", "1"),
    ("Media", "https://media.sp.gov.br", "2"),
    ("Rapida", "https://rapida.sp.gov.br", "3"),
]


def test_pncp_one_agency_at_a_time(tmp_path: Path, portals: Counter, monkeypatch: pytest.MonkeyPatch) -> None:
    """With portals in parallel, the PNCP gets one agency at a time, in the order of the file."""
    in_pncp, order = _fake_pncp(monkeypatch)
    cities = _write_cities(tmp_path, THREE_WITH_CNPJ)
    runner.collect(cities, tmp_path / "data", None, with_pncp=True, concurrent=3)
    assert in_pncp.maximum["pncp"] == 1
    assert order == ["1", "2", "3"]


def test_pncp_starts_without_waiting_for_the_portal(
    tmp_path: Path, portals: Counter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The PNCP of the slow city finishes while its portal is still being collected."""
    _, order = _fake_pncp(monkeypatch)
    collecting: list[bool] = []
    query = pncp.query_records

    def query_and_look(scope: dict[str, str], *args: object, **kwargs: object) -> tuple[list[Any], list[str]]:
        answer = query(scope, *args, **kwargs)  # type: ignore[arg-type]
        collecting.append(portals._now.get("10.0.0.1", 0) == 1)
        return answer

    monkeypatch.setattr(pncp, "query_records", query_and_look)
    cities = _write_cities(tmp_path, [("Lenta", "https://lenta.sp.gov.br", "1")])
    runner.collect(cities, tmp_path / "data", None, with_pncp=True, concurrent=1)
    assert order == ["1"]
    assert collecting == [True]


def test_unexpected_pncp_failure_becomes_a_stored_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-network exception in the PNCP stays in the file as a failure, and not as zero records."""

    def corrupt(*args: object, **kwargs: object) -> None:
        raise ValueError("simulated defect")

    monkeypatch.setattr(pncp_store, "agency_records", corrupt)
    path = tmp_path / "pncp.json.gz"
    pncp_store.download_agency("1", date(2026, 12, 1), date(2026, 12, 18), path)
    content = json.loads(gzip.decompress(path.read_bytes()))
    assert content["failures"] == ["unexpected PNCP failure: ValueError: simulated defect"]
    assert content["records"] == []
    assert pncp_store.cross_check([], path)["failures"] == content["failures"]


def test_second_run_compares_with_the_first(tmp_path: Path, portals: Counter) -> None:
    """The first run creates the baseline; the second sees the notice missing from the baseline as new, and the
    status change."""
    cities = _write_cities(tmp_path, [("Lenta", "https://lenta.sp.gov.br", None)])
    data = tmp_path / "data"
    first = runner.collect(cities, data, None, with_pncp=False, concurrent=1)
    assert _read(first)[0]["cities"][0]["changes"]["reason"] == "no earlier approved collection"
    lines = (data / "notices" / "lenta.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    baseline = json.loads(lines[0])
    changed = {**baseline, "status": "Suspenso", "portal_id": baseline["portal_id"]}
    removed = {**baseline, "portal_id": 999999}
    (data / "notices" / "lenta.jsonl").write_text(
        json.dumps(changed, ensure_ascii=False) + "\n" + json.dumps(removed, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    time.sleep(1.1)
    second = runner.collect(cities, data, None, with_pncp=False, concurrent=1)
    changes = _read(second)[0]["cities"][0]["changes"]
    assert changes["compared"] and changes["since"] == first.name
    assert [a["portal_id"] for a in changes["changed"]] == [baseline["portal_id"]]
    assert [m["field_name"] for m in changes["changed"][0]["field_changes"]] == ["status"]
    assert [e["portal_id"] for e in changes["removed"]] == [999999]
    assert changes["new"] == []
    assert json.loads((data / "baseline.json").read_text(encoding="utf-8")) == {"Lenta": second.name}


def test_run_records_what_it_cost(tmp_path: Path, portals: Counter) -> None:
    """Each city keeps the requests and seconds of its collection, and the run adds them up in ``metrics``."""
    cities = _write_cities(
        tmp_path, [("Lenta", "https://lenta.sp.gov.br", None), ("Rapida", "https://rapida.sp.gov.br", None)]
    )
    result, _ = _read(runner.collect(cities, tmp_path / "data", None, with_pncp=False, concurrent=2))
    per_city = [city["collection"]["requests"] for city in result["cities"]]
    assert per_city == [3, 3]  # robots.txt, the only page and its CSV
    metrics = result["metrics"]
    assert metrics["cities"] == 2
    assert metrics["portal_requests"] == 6
    assert metrics["pncp_requests"] == 0
    assert metrics["seconds"] >= result["cities"][0]["collection"]["seconds"]


def test_reverify_redoes_the_run_from_the_files(tmp_path: Path, portals: Counter) -> None:
    """Without the network, ``reverify`` reads the stored pages back and reaches the same verdicts and notices."""
    cities = _write_cities(
        tmp_path, [("Lenta", "https://lenta.sp.gov.br", None), ("Quebrada", "https://quebrado.sp.gov.br", None)]
    )
    data = tmp_path / "data"
    run_dir = runner.collect(cities, data, None, with_pncp=False, concurrent=2)
    before, notices_before = _read(run_dir), (run_dir / "notices.jsonl").read_text(encoding="utf-8")
    runner.reverify(run_dir, data)
    after = _read(run_dir)
    assert [(c["verdict"], c["extracted_count"]) for c in after[0]["cities"]] == [
        (c["verdict"], c["extracted_count"]) for c in before[0]["cities"]
    ]
    assert after[0]["cities"][1]["findings"] == before[0]["cities"][1]["findings"]  # network finding kept
    assert (run_dir / "notices.jsonl").read_text(encoding="utf-8") == notices_before
    assert "reverified_at" in after[0]


def test_command_line_logs_one_json_object_per_line(
    tmp_path: Path, portals: Counter, capsys: pytest.CaptureFixture[str]
) -> None:
    """With ``--log-format json``, every log line is JSON with the facts of the event as fields."""
    cities = _write_cities(tmp_path, [("Lenta", "https://lenta.sp.gov.br", None)])
    cli.main(["--log-format", "json", "collect", str(cities), str(tmp_path / "data"), "--no-pncp"])
    lines = capsys.readouterr().out.splitlines()
    events = [json.loads(line) for line in lines[:-1]]
    assert lines[-1].startswith("result in ")
    city = next(e for e in events if e.get("event") == "city")
    assert (city["city"], city["verdict"], city["collection_requests"]) == ("Lenta", "ok", 3)
    run = next(e for e in events if e.get("event") == "run")
    assert run["cities"] == 1 and run["portal_requests"] == 3
    assert {"time", "level", "logger", "message"} <= set(run)


def test_metrics_table_leaves_unmeasured_cells_empty(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A run from before the metrics has no duration: the cell stays empty instead of an estimate."""
    runs = tmp_path / "data" / "runs"
    old: dict[str, Any] = {"run": "20261219T001341", "cities": [{"verdict": "ok"}, {"verdict": "error"}]}
    new: dict[str, Any] = {
        "run": "20261221T061700",
        "metrics": {"seconds": 1500.0, "portal_requests": 400},
        "cities": [{"verdict": "ok", "pncp_queries": {"requests": 20, "retries": {"429": 2}, "seconds": 55.0}}],
    }
    for data in (old, new):
        (runs / data["run"]).mkdir(parents=True)
        (runs / data["run"] / "result.json").write_text(json.dumps(data), encoding="utf-8")
    cli.main(["metrics", str(tmp_path / "data")])
    table = capsys.readouterr().out.splitlines()
    assert table[2] == "| 20261219T001341 | 2 |  |  |  |  | 1 error, 1 ok |"
    assert table[3] == "| 20261221T061700 | 1 | 25.0 | 400 | 20 | 2 | 1 ok |"


def test_defect_in_the_pncp_refresh_becomes_a_failure_of_each_city(
    tmp_path: Path, portals: Counter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A programming error in the PNCP thread fails the cross-check of the cities, not the run."""

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated defect")

    monkeypatch.setattr(pncp_cache, "refresh", broken)
    cities = _write_cities(tmp_path, [("Lenta", "https://lenta.sp.gov.br", "1")])
    result, _ = _read(runner.collect(cities, tmp_path / "data", None, with_pncp=True, concurrent=1))
    city = result["cities"][0]
    assert city["verdict"] == "ok"
    assert city["pncp"]["failures"] == ["unexpected PNCP failure: RuntimeError: simulated defect"]
    assert city["pncp_failure_streak"] == 1
