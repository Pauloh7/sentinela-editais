"""Command line: collects, verifies, cross-checks against the PNCP and builds the panel.

Usage::

    python -m sentinela.cli collect cities.yaml data
    python -m sentinela.cli collect cities.yaml data --city Andradina --no-pncp
    python -m sentinela.cli collect cities.yaml data --concurrent-portals 1
    python -m sentinela.cli reverify data/runs/20261219T001341 data
    python -m sentinela.cli pncp data/runs/20261219T001341 cities.yaml
    python -m sentinela.cli list cities.yaml data site
    python -m sentinela.cli feed data site
    python -m sentinela.cli candidates cities.yaml candidates.yaml out --limit 10
    python -m sentinela.cli agencies 3502101
"""

from __future__ import annotations

import argparse
import gzip
import json
import socket
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from sentinela.collection import Collection, collect_city, read_stored
from sentinela.candidates import report, run_candidates
from sentinela.feed import build_feed
from sentinela.listing import build_list
from sentinela.models import Finding, Notice, Verdict
from sentinela.changes import compare_city, save_baseline, read_baseline, summary, serialize
from sentinela.panel import build_panel, pncp_status
from sentinela.pncp import Usage, purchases_from_records, cross_check_purchases, municipality_agencies, agency_records
from sentinela.text import slug
from sentinela.verification import verify_city

TIMEZONE = timezone(timedelta(hours=-3))
PNCP_WINDOW_DAYS = 60
CONCURRENT_PORTALS = 4
"""Portals collected at the same time; within each portal the collection makes one request at a time, with the pause."""


def _previous_run(data_dir: Path, current: str) -> dict[str, dict[str, Any]]:
    """Load, per city, the result of the last run before the current one.

    Args:
        data_dir: The ``data`` folder.
        current: Identifier of the current run, so it is not compared with itself.

    Returns:
        City name → result of the city in the previous run (empty if there is none).
    """
    folders = sorted(
        p for p in (data_dir / "runs").glob("*")
        if p.name < current and (p / "result.json").exists()
    )
    if not folders:
        return {}
    data = json.loads((folders[-1] / "result.json").read_text(encoding="utf-8"))
    return {c["city"]: c for c in data["cities"]}


PNCP_FILE = "pncp.json.gz"


def _download_pncp(cnpj: str, start: date, end: date, path: Path) -> None:
    """Download the PNCP records of one agency and store them as the API returned them, with the cost of the queries.

    An unexpected exception becomes a failure written to the file, so the city shows up as a PNCP failure and not as
    zero purchases, without bringing down the run.

    Args:
        cnpj: CNPJ of the city hall.
        start: First day of the window.
        end: Last day of the window.
        path: Where to write (compressed JSON).
    """
    usage = Usage()
    try:
        records, failures = agency_records(cnpj, start, end, usage=usage)
    except Exception as error:
        traceback.print_exc()
        records, failures = [], [f"unexpected PNCP failure: {type(error).__name__}: {error}"]
    content = {
        "cnpj": cnpj,
        "window": [start.isoformat(), end.isoformat()],
        "downloaded_at": datetime.now(TIMEZONE).isoformat(timespec="seconds"),
        "queries": asdict(usage),
        "failures": failures,
        "records": records,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(content, ensure_ascii=False).encode("utf-8")))


def _pncp_queries(path: Path) -> dict[str, Any] | None:
    """Read what the queries of one agency to the PNCP cost.

    Args:
        path: PNCP records written by ``_download_pncp``.

    Returns:
        The serialized ``Usage``, or ``None`` for a file from before usage was measured.
    """
    queries: dict[str, Any] | None = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8")).get(
        "queries"
    )
    return queries


def pncp_cost_text(queries: dict[str, Any] | None) -> str:
    """Summarize, for the log and the Actions summary, what the queries of one agency to the PNCP cost.

    Args:
        queries: Serialized ``Usage``, or ``None``.

    Returns:
        Requests, retries by reason and seconds; ``not measured`` when there is no measurement.
    """
    if queries is None:
        return "not measured"
    retries = ", ".join(f"{reason}: {quantity}" for reason, quantity in sorted(queries["retries"].items()))
    return f"{queries['requests']} requests in {queries['seconds']:.0f} s, retries: {retries or 'none'}"


def _failure_streak(cross_check: dict[str, Any] | None, queried: bool, previous_count: int) -> int:
    """How many runs in a row, up to this one, the PNCP failed for the city.

    Args:
        cross_check: The ``pncp`` block of this run, or ``None``.
        queried: Whether this run queried the PNCP for the city.
        previous_count: The same counter in the previous run.

    Returns:
        ``previous_count + 1`` if it failed, ``0`` if it succeeded, ``previous_count`` if the PNCP was not queried.
    """
    if not queried or cross_check is None:
        return previous_count
    return previous_count + 1 if cross_check["failures"] else 0


def _cross_check(notices: list[Notice], path: Path) -> dict[str, Any]:
    """Cross-check the notices against the stored PNCP records.

    Args:
        notices: Notices of the city.
        path: PNCP records written by ``_download_pncp``.

    Returns:
        The serialized cross-check.
    """
    content = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    purchases, failures = purchases_from_records(content["cnpj"], content["records"])
    cross_check = cross_check_purchases(notices, purchases, tuple(content["window"]))
    cross_check.failures = content["failures"] + failures
    return asdict(cross_check)


def _print_pncp(cross_check: dict[str, Any] | None, queried: bool) -> None:
    """Print the PNCP status of a city and, if there was a failure, the first one.

    Args:
        cross_check: The ``pncp`` block of the city's result, or ``None``.
        queried: Whether the run queried the PNCP.
    """
    print(f"    PNCP: {pncp_status(cross_check, queried)}", flush=True)
    if queried and cross_check is not None and cross_check["failures"]:
        print(f"      first failure: {cross_check['failures'][0][:160]}", flush=True)


@dataclass
class _TimedCollection:
    """Collection of one city with the time it started and ended."""

    collection: Collection
    start: datetime
    end: datetime


def _host_name(host: str) -> str:
    """Name of the portal, in lowercase and without ``www.``.

    Args:
        host: Base URL of the portal.

    Returns:
        The name, e.g. ``andradina.sp.gov.br``.
    """
    return urlparse(host).netloc.lower().removeprefix("www.")


def _addresses(name: str) -> frozenset[str]:
    """IP addresses of a name, from DNS.

    Args:
        name: Name of the portal.

    Returns:
        The IPs; empty when the name does not resolve (the collection of that city will fail on its own).
    """
    try:
        return frozenset(str(info[4][0]) for info in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP))
    except OSError:
        return frozenset()


def _group_by_server(cities: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group the cities that share a server, so two of them are never collected at the same time.

    Two portals go in the same group when they have the same name (with or without ``www.``) or any IP in common:
    different Instar domains answer from the same IP (on 2026-12-20, Candeias, Itapuí and Inocência on 177.70.14.19).
    Portals behind Cloudflare show the Cloudflare IP, not the server's; when two of them share an IP, they are
    grouped too.

    Args:
        cities: Cities of the YAML file.

    Returns:
        The groups, each with its cities in the order of the file.
    """
    groups: list[tuple[set[str], set[str], list[int]]] = []
    for position, city in enumerate(cities):
        name = _host_name(city["host"])
        names, ips, members = {name}, set(_addresses(name)), [position]
        remaining = []
        for group in groups:
            if group[0] & names or group[1] & ips:
                names |= group[0]
                ips |= group[1]
                members += group[2]
            else:
                remaining.append(group)
        groups = [*remaining, (names, ips, members)]
    groups.sort(key=lambda group: min(group[2]))
    return [[cities[position] for position in sorted(group[2])] for group in groups]


def _collect_server(cities: list[dict[str, Any]], run_dir: Path) -> dict[str, _TimedCollection]:
    """Collect, one after the other, the cities of the same server.

    An unexpected exception in a city becomes an error finding of that city, with the traceback printed, and does not
    bring down the other cities or the run.

    Args:
        cities: Cities of the YAML file that are on the same server.
        run_dir: Folder of the run.

    Returns:
        City name → its timed collection.
    """
    collections: dict[str, _TimedCollection] = {}
    for city in cities:
        start = datetime.now(TIMEZONE)
        try:
            collection = collect_city(city["host"], run_dir / slug(city["name"]))
        except Exception as error:
            traceback.print_exc()
            detail = f"unexpected collection failure: {type(error).__name__}: {error}"
            collection = Collection(findings=[Finding(Verdict.ERROR, "collection", detail)])
        collections[city["name"]] = _TimedCollection(collection, start, datetime.now(TIMEZONE))
    return collections


def collect(
    cities_file: Path,
    data_dir: Path,
    only_city: str | None,
    with_pncp: bool,
    concurrent: int = CONCURRENT_PORTALS,
) -> Path:
    """Run the collection and verification of every city in the file.

    Up to ``concurrent`` portals are collected at the same time, each server (``_group_by_server``) by a single
    thread. The PNCP does not depend on the portal and starts at the same time, on its own thread, one agency at a
    time, at the pace of ``sentinela.pncp.PACER``. Verification, cross-check and writing follow the order of the YAML
    file, as each city becomes ready in both sources. Each city is compared with its last approved collection
    (``sentinela.changes``), and the baseline is rewritten at the end; with ``only_city``, the other cities keep the
    baseline they had.

    Args:
        cities_file: YAML with the cities.
        data_dir: Folder that holds the runs and the panel.
        only_city: If given, runs only the city with this name.
        with_pncp: If ``False``, skips the cross-check against the PNCP.
        concurrent: How many portals to collect at the same time (1 = one after the other).

    Returns:
        The folder of the run.
    """
    all_cities = yaml.safe_load(cities_file.read_text(encoding="utf-8"))["cities"]
    cities = [c for c in all_cities if c["name"] == only_city] if only_city else all_cities
    now = datetime.now(TIMEZONE)
    run = now.strftime("%Y%m%dT%H%M%S")
    run_dir = data_dir / "runs" / run
    previous = _previous_run(data_dir, run)
    end = now.date()
    start = end - timedelta(days=PNCP_WINDOW_DAYS)

    baseline, baseline_origin = read_baseline(data_dir)
    notices_by_city: dict[str, list[dict[str, Any]]] = {}
    results: list[dict[str, Any]] = []
    run_dir.mkdir(parents=True, exist_ok=True)
    with (
        ThreadPoolExecutor(max_workers=max(1, concurrent)) as executor,
        ThreadPoolExecutor(max_workers=1) as pncp_executor,
        (run_dir / "notices.jsonl").open("w", encoding="utf-8") as notices_output,
    ):
        pncp_futures: dict[str, Future[None]] = {}
        if with_pncp:
            for city in cities:
                if city.get("cnpj"):
                    pncp_path = run_dir / slug(city["name"]) / PNCP_FILE
                    pncp_futures[city["name"]] = pncp_executor.submit(
                        _download_pncp, str(city["cnpj"]), start, end, pncp_path
                    )
        futures_by_city: dict[str, Future[dict[str, _TimedCollection]]] = {}
        for group in _group_by_server(cities):
            future = executor.submit(_collect_server, group, run_dir)
            futures_by_city.update({city["name"]: future for city in group})
        for city in cities:
            name = city["name"]
            timed = futures_by_city[name].result()[name]
            collection = timed.collection
            print(f"[{timed.start:%H:%M:%S}-{timed.end:%H:%M:%S}] {name}", flush=True)
            prior = previous.get(name, {})
            result = verify_city(
                name,
                city["host"],
                collection.pages,
                collection.csvs,
                previous_structure=prior.get("structure"),
                previous_total=prior.get("reported_total"),
                collection_findings=collection.findings,
            )
            record: dict[str, Any] = {
                "city": name,
                "state": city.get("state"),
                "host": city["host"],
                "verdict": result.verdict.value,
                "reported_total": result.reported_total,
                "extracted_count": result.extracted_count,
                "page_count": result.page_count,
                "findings": [_finding(f) for f in result.findings],
                "structure": result.structure,
                "pncp": None,
            }
            if name in pncp_futures:
                pncp_futures[name].result()
                pncp_path = run_dir / slug(name) / PNCP_FILE
                record["pncp"] = _cross_check(result.notices, pncp_path)
                record["pncp_queries"] = _pncp_queries(pncp_path)
            record["pncp_failure_streak"] = _failure_streak(
                record["pncp"], name in pncp_futures, int(prior.get("pncp_failure_streak") or 0)
            )
            notices_by_city[name] = [{"city": name, **asdict(notice)} for notice in result.notices]
            record["changes"] = serialize(
                compare_city(result.verdict.value, notices_by_city[name], baseline.get(name), baseline_origin.get(name))
            )
            results.append(record)
            for notice in notices_by_city[name]:
                notices_output.write(json.dumps(notice, ensure_ascii=False) + "\n")
            print(
                f"    {result.verdict.value}: total {result.reported_total}, "
                f"extracted {result.extracted_count}, findings {len(result.findings)}",
                flush=True,
            )
            _print_pncp(record["pncp"], with_pncp)
            if name in pncp_futures:
                print(f"      queries: {pncp_cost_text(record['pncp_queries'])}", flush=True)
            print(f"    changes: {summary(record['changes'])}", flush=True)

    data = {
        "run": run,
        "pncp_window": f"{start.isoformat()} to {end.isoformat()}" if with_pncp else None,
        "cities": results,
    }
    (run_dir / "result.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    panel = build_panel(data)
    (run_dir / "panel.html").write_text(panel, encoding="utf-8")
    (data_dir / "panel.html").write_text(build_panel(data, with_list=True), encoding="utf-8")
    verdicts = {r["city"]: r["verdict"] for r in results}
    save_baseline(data_dir, [c["name"] for c in all_cities], verdicts, notices_by_city, run)
    return run_dir


NETWORK_RULES = ("collection", "robots")
"""Rules of findings that come from the network and cannot be redone from the files."""


def reverify(run_dir: Path, data_dir: Path) -> None:
    """Apply the current rules to a stored run, without touching the network.

    Reads back the stored pages, CSVs and PNCP records of each city and
    rewrites ``result.json``, ``notices.jsonl`` and the panel. The network findings
    come from the original result. A city without stored PNCP records keeps the
    original cross-check.

    Args:
        run_dir: Folder of the run to redo.
        data_dir: The ``data`` folder, to find the previous run and write the panel.
    """
    path = run_dir / "result.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    previous = _previous_run(data_dir, data["run"])
    with (run_dir / "notices.jsonl").open("w", encoding="utf-8") as notices_output:
        for record in data["cities"]:
            name = record["city"]
            collection = read_stored(run_dir / slug(name), record["host"])
            from_network = [
                Finding(Verdict(f["severity"]), f["rule"], f["detail"])
                for f in record["findings"]
                if f["rule"] in NETWORK_RULES
            ]
            prior = previous.get(name, {})
            result = verify_city(
                name,
                record["host"],
                collection.pages,
                collection.csvs,
                previous_structure=prior.get("structure"),
                previous_total=prior.get("reported_total"),
                collection_findings=from_network + collection.findings,
            )
            pncp_path = run_dir / slug(name) / PNCP_FILE
            if pncp_path.exists():
                record["pncp"] = _cross_check(result.notices, pncp_path)
            record.update(
                verdict=result.verdict.value,
                reported_total=result.reported_total,
                extracted_count=result.extracted_count,
                page_count=result.page_count,
                findings=[_finding(f) for f in result.findings],
                structure=result.structure,
            )
            for notice in result.notices:
                notices_output.write(json.dumps({"city": name, **asdict(notice)}, ensure_ascii=False) + "\n")
            print(f"{name}: {result.verdict.value}, {len(result.findings)} finding(s)")
            _print_pncp(record["pncp"], data["pncp_window"] is not None)
    data["reverified_at"] = datetime.now(TIMEZONE).isoformat(timespec="seconds")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    panel = build_panel(data)
    (run_dir / "panel.html").write_text(panel, encoding="utf-8")
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "panel.html").write_text(build_panel(data, with_list=True), encoding="utf-8")


def download_pncp_for_run(run_dir: Path, cities_file: Path) -> None:
    """Download the PNCP for a stored run, in its window, for the cities with a CNPJ.

    Used for runs collected without the PNCP records stored, or in which the
    PNCP failed; afterwards, ``reverify`` redoes the cross-check from them.

    Args:
        run_dir: Folder of the run.
        cities_file: YAML with the cities (where the CNPJ comes from).
    """
    data = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    start, end = (date.fromisoformat(d) for d in data["pncp_window"].split(" to "))
    cnpjs = {c["name"]: c.get("cnpj") for c in yaml.safe_load(cities_file.read_text(encoding="utf-8"))["cities"]}
    for record in data["cities"]:
        cnpj = cnpjs.get(record["city"])
        if not cnpj:
            continue
        print(f"[{datetime.now(TIMEZONE):%H:%M:%S}] PNCP {record['city']}", flush=True)
        path = run_dir / slug(record["city"]) / PNCP_FILE
        _download_pncp(str(cnpj), start, end, path)
        content = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        failures = content["failures"]
        print(f"    records: {len(content['records'])}, failed queries: {len(failures)}", flush=True)
        print(f"    queries: {pncp_cost_text(_pncp_queries(path))}", flush=True)
        if failures:
            print(f"      first failure: {failures[0][:160]}", flush=True)
    print("the cross-check is only redone with: python -m sentinela.cli reverify <run> <data>")


def _finding(finding: Finding) -> dict[str, str]:
    """Serialize a finding.

    Args:
        finding: Finding of the verification.

    Returns:
        Dictionary ready for JSON.
    """
    return {"severity": Verdict(finding.severity).value, "rule": finding.rule, "detail": finding.detail}


def main() -> None:
    """Entry point of the command line."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_collect = sub.add_parser("collect", help="collect, verify and build the panel")
    p_collect.add_argument("cities", type=Path)
    p_collect.add_argument("data", type=Path)
    p_collect.add_argument("--city")
    p_collect.add_argument("--no-pncp", dest="without_pncp", action="store_true")
    p_collect.add_argument("--concurrent-portals", type=int, default=CONCURRENT_PORTALS)
    p_reverify = sub.add_parser("reverify", help="apply the current rules to a stored run")
    p_reverify.add_argument("run", type=Path)
    p_reverify.add_argument("data", type=Path)
    p_pncp = sub.add_parser("pncp", help="download the PNCP for a stored run")
    p_pncp.add_argument("run", type=Path)
    p_pncp.add_argument("cities", type=Path)
    p_list = sub.add_parser("list", help="build the page with every notice of the baseline")
    p_list.add_argument("cities", type=Path)
    p_list.add_argument("data", type=Path)
    p_list.add_argument("destination", type=Path)
    p_feed = sub.add_parser("feed", help="build the Atom feed with the changes of the latest runs")
    p_feed.add_argument("data", type=Path)
    p_feed.add_argument("destination", type=Path)
    p_candidates = sub.add_parser("candidates", help="test candidate city halls for cities.yaml")
    p_candidates.add_argument("cities", type=Path)
    p_candidates.add_argument("candidates", type=Path)
    p_candidates.add_argument("destination", type=Path)
    p_candidates.add_argument("--limit", type=int, help="maximum number of candidates to test")
    p_agencies = sub.add_parser("agencies", help="list the agencies of a municipality on the PNCP")
    p_agencies.add_argument("ibge")
    p_agencies.add_argument("--days", type=int, default=120)
    args = parser.parse_args()

    if args.command == "collect":
        folder = collect(args.cities, args.data, args.city, not args.without_pncp, args.concurrent_portals)
        print(f"result in {folder}")
    elif args.command == "reverify":
        reverify(args.run, args.data)
    elif args.command == "pncp":
        download_pncp_for_run(args.run, args.cities)
    elif args.command == "list":
        print(f"list in {build_list(args.cities, args.data, args.destination)}")
    elif args.command == "candidates":
        print(report(run_candidates(args.cities, args.candidates, args.destination, args.limit)))
    elif args.command == "feed":
        print(f"feed in {build_feed(args.data, args.destination)}")
    else:
        today = date.today()
        agencies = municipality_agencies(args.ibge, today - timedelta(days=args.days), today)
        for cnpj, corporate_name in sorted(agencies.items()):
            print(cnpj, corporate_name)


if __name__ == "__main__":
    main()
