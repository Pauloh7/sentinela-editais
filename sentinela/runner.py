"""A run: collects every city, verifies it, cross-checks it against the PNCP and writes the result and the panel.

``collect`` makes a new run from the network; ``reverify`` redoes a stored run from its files, without the network;
``download_pncp_for_run`` fills in the PNCP records of a stored run.
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from sentinela import pncp_cache, pncp_store
from sentinela.changes import (
    compare_city,
    read_baseline,
    save_baseline,
    serialize,
    summary,
)
from sentinela.collection import Collection, collect_city, read_stored
from sentinela.models import TIMEZONE, Finding, Verdict
from sentinela.panel import build_panel
from sentinela.pncp import CrossCheck
from sentinela.servers import group_by_server
from sentinela.text import slug
from sentinela.verification import NO_PAGE_READ, verify_city

PNCP_WINDOW_DAYS = 60
"""Days of PNCP publications each run cross-checks, counting back from the day of the run."""
CONCURRENT_PORTALS = 4
"""Portals collected at the same time; within each portal the collection makes one request at a time, with the pause."""
NETWORK_RULES = ("collection", "robots")
"""Rules of findings that come from the network and cannot be redone from the files."""

log = logging.getLogger(__name__)


@dataclass
class _TimedCollection:
    """Collection of one city with the time it started and ended."""

    collection: Collection
    start: datetime
    end: datetime


def previous_run(data_dir: Path, current: str) -> dict[str, dict[str, Any]]:
    """Load, per city, the result of the last run before the current one.

    Args:
        data_dir: The ``data`` folder.
        current: Identifier of the current run, so it is not compared with itself.

    Returns:
        City name → result of the city in the previous run (empty if there is none).
    """
    folders = sorted(p for p in (data_dir / "runs").glob("*") if p.name < current and (p / "result.json").exists())
    if not folders:
        return {}
    data = json.loads((folders[-1] / "result.json").read_text(encoding="utf-8"))
    return {c["city"]: c for c in data["cities"]}


def serialize_finding(finding: Finding) -> dict[str, str]:
    """Serialize a finding.

    Args:
        finding: Finding of the verification.

    Returns:
        Dictionary ready for JSON.
    """
    return {"severity": Verdict(finding.severity).value, "rule": finding.rule, "detail": finding.detail}


def _collect_server(cities: list[dict[str, Any]], run_dir: Path) -> dict[str, _TimedCollection]:
    """Collect, one after the other, the cities of the same server.

    An unexpected exception in a city becomes an error finding of that city, with the traceback logged, and does not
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
            log.exception("unexpected collection failure", extra={"city": city["name"]})
            detail = f"unexpected collection failure: {type(error).__name__}: {error}"
            collection = Collection(findings=[Finding(Verdict.ERROR, "collection", detail)])
        collections[city["name"]] = _TimedCollection(collection, start, datetime.now(TIMEZONE))
    return collections


def _refresh_pncp(
    cities: list[dict[str, Any]],
    data_dir: Path,
    run_dir: Path,
    start: date,
    end: date,
    futures: dict[str, Future[None]],
) -> None:
    """Bring the kept PNCP records up to date and release each city's cross-check as soon as its records are written.

    Args:
        cities: Cities with a CNPJ.
        data_dir: The ``data`` folder.
        run_dir: Folder of the run.
        start: First day of the PNCP window.
        end: Last day of the window.
        futures: City name → future the run waits on; every one is resolved, also when the refresh raises.
    """
    try:
        pncp_cache.refresh(
            cities,
            data_dir,
            start,
            end,
            snapshot=lambda city: run_dir / slug(city["name"]) / pncp_store.PNCP_FILE,
            ready=lambda name: futures[name].set_result(None),
        )
    except Exception as error:
        log.exception("unexpected PNCP failure")
        for future in futures.values():
            if not future.done():
                future.set_exception(error)


def _write_outputs(run_dir: Path, data_dir: Path, data: dict[str, Any]) -> None:
    """Write ``result.json`` and the panel of the run, and the panel of the ``data`` folder.

    Args:
        run_dir: Folder of the run.
        data_dir: The ``data`` folder.
        data: The result of the run.
    """
    (run_dir / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "panel.html").write_text(build_panel(data), encoding="utf-8")
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "panel.html").write_text(build_panel(data, with_list=True), encoding="utf-8")


def collect(
    cities_file: Path,
    data_dir: Path,
    only_city: str | None,
    with_pncp: bool,
    concurrent: int = CONCURRENT_PORTALS,
) -> Path:
    """Run the collection and verification of every city in the file.

    Up to ``concurrent`` portals are collected at the same time, each server (``group_by_server``) by a single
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
    began = time.monotonic()
    all_cities = yaml.safe_load(cities_file.read_text(encoding="utf-8"))["cities"]
    cities = [c for c in all_cities if c["name"] == only_city] if only_city else all_cities
    now = datetime.now(TIMEZONE)
    run = now.strftime("%Y%m%dT%H%M%S")
    run_dir = data_dir / "runs" / run
    previous = previous_run(data_dir, run)
    start, end = pncp_cache.window(now.date(), PNCP_WINDOW_DAYS)

    baseline, baseline_origin = read_baseline(data_dir)
    notices_by_city: dict[str, list[dict[str, Any]]] = {}
    results: list[dict[str, Any]] = []
    run_dir.mkdir(parents=True, exist_ok=True)
    with (
        ThreadPoolExecutor(max_workers=max(1, concurrent)) as executor,
        ThreadPoolExecutor(max_workers=1) as pncp_executor,
        (run_dir / "notices.jsonl").open("w", encoding="utf-8") as notices_output,
    ):
        with_cnpj = [city for city in cities if city.get("cnpj")] if with_pncp else []
        pncp_futures: dict[str, Future[None]] = {city["name"]: Future() for city in with_cnpj}
        if with_cnpj:
            pncp_executor.submit(_refresh_pncp, with_cnpj, data_dir, run_dir, start, end, pncp_futures)
        futures_by_city: dict[str, Future[dict[str, _TimedCollection]]] = {}
        for group in group_by_server(cities):
            future = executor.submit(_collect_server, group, run_dir)
            futures_by_city.update({city["name"]: future for city in group})
        for city in cities:
            name = city["name"]
            timed = futures_by_city[name].result()[name]
            collection = timed.collection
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
                "findings": [serialize_finding(f) for f in result.findings],
                "structure": result.structure,
                "collection": {
                    "started_at": timed.start.isoformat(timespec="seconds"),
                    "seconds": round((timed.end - timed.start).total_seconds(), 1),
                    "requests": collection.requests,
                },
                "pncp": None,
            }
            if name in pncp_futures:
                pncp_path = run_dir / slug(name) / pncp_store.PNCP_FILE
                try:
                    pncp_futures[name].result()
                    record["pncp"] = pncp_store.cross_check(result.notices, pncp_path)
                    record["pncp_queries"] = pncp_store.read_queries(pncp_path)
                except Exception as error:
                    failure = f"unexpected PNCP failure: {type(error).__name__}: {error}"
                    record["pncp"] = asdict(CrossCheck((start.isoformat(), end.isoformat()), failures=[failure]))
            record["pncp_failure_streak"] = pncp_store.failure_streak(
                record["pncp"], name in pncp_futures, int(prior.get("pncp_failure_streak") or 0)
            )
            notices_by_city[name] = [{"city": name, **asdict(notice)} for notice in result.notices]
            record["changes"] = serialize(
                compare_city(result.verdict.value, notices_by_city[name], baseline.get(name), baseline_origin.get(name))
            )
            results.append(record)
            for notice in notices_by_city[name]:
                notices_output.write(json.dumps(notice, ensure_ascii=False) + "\n")
            _log_city(record, timed, with_pncp, name in pncp_futures)

    metrics = run_metrics(results, now, time.monotonic() - began)
    data = {
        "run": run,
        "pncp_window": f"{start.isoformat()} to {end.isoformat()}" if with_pncp else None,
        "metrics": metrics,
        "cities": results,
    }
    _write_outputs(run_dir, data_dir, data)
    verdicts = {r["city"]: r["verdict"] for r in results}
    save_baseline(data_dir, [c["name"] for c in all_cities], verdicts, notices_by_city, run)
    log.info(
        "run finished in %.0f s",
        metrics["seconds"],
        extra={"event": "run", "run": run, **metrics},
    )
    return run_dir


def _log_city(record: dict[str, Any], timed: _TimedCollection, with_pncp: bool, queried: bool) -> None:
    """Log the outcome of one city: verdict, counts, PNCP and changes.

    Args:
        record: The city's block of ``result.json``.
        timed: Its collection, with start and end.
        with_pncp: Whether the run queries the PNCP.
        queried: Whether the PNCP was queried for this city.
    """
    facts = {
        "event": "city",
        "city": record["city"],
        "verdict": record["verdict"],
        "reported_total": record["reported_total"],
        "extracted_count": record["extracted_count"],
        "findings": len(record["findings"]),
        **{f"collection_{key}": value for key, value in record["collection"].items()},
    }
    log.info(f"[{timed.start:%H:%M:%S}-{timed.end:%H:%M:%S}] {record['city']}", extra=facts)
    log.info(
        f"    {record['verdict']}: total {record['reported_total']}, "
        f"extracted {record['extracted_count']}, findings {len(record['findings'])}"
    )
    for line in pncp_store.report_lines(record["pncp"], with_pncp):
        log.info(line)
    if queried:
        log.info(f"      queries: {pncp_store.cost_text(record.get('pncp_queries'))}")
    log.info(f"    changes: {summary(record['changes'])}")


def run_metrics(results: list[dict[str, Any]], started_at: datetime, seconds: float) -> dict[str, Any]:
    """What a run cost: duration, requests to the portals and to the PNCP, retries.

    Args:
        results: The blocks of the cities in ``result.json``.
        started_at: When the run started.
        seconds: How long it took, in seconds.

    Returns:
        The ``metrics`` block of ``result.json``.
    """
    queries = pncp_store.distinct_queries([r.get("pncp_queries") or {} for r in results])
    retries: dict[str, int] = {}
    for query in queries:
        for reason, quantity in query["retries"].items():
            retries[reason] = retries.get(reason, 0) + quantity
    return {
        "started_at": started_at.isoformat(timespec="seconds"),
        "seconds": round(seconds, 1),
        "cities": len(results),
        "portal_requests": sum(r["collection"]["requests"] for r in results if r.get("collection")),
        "portal_seconds": round(sum(r["collection"]["seconds"] for r in results if r.get("collection")), 1),
        "pncp_requests": sum(q["requests"] for q in queries),
        "pncp_seconds": round(sum(q["seconds"] for q in queries), 1),
        "pncp_retries": dict(sorted(retries.items())),
    }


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
    previous = previous_run(data_dir, data["run"])
    with (run_dir / "notices.jsonl").open("w", encoding="utf-8") as notices_output:
        for record in data["cities"]:
            name = record["city"]
            collection = read_stored(run_dir / slug(name), record["host"])
            from_network = [
                Finding(Verdict(f["severity"]), f["rule"], f["detail"])
                for f in record["findings"]
                if f["rule"] in NETWORK_RULES and f["detail"] != NO_PAGE_READ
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
            pncp_path = run_dir / slug(name) / pncp_store.PNCP_FILE
            if pncp_path.exists():
                record["pncp"] = pncp_store.cross_check(result.notices, pncp_path)
            record.update(
                verdict=result.verdict.value,
                reported_total=result.reported_total,
                extracted_count=result.extracted_count,
                page_count=result.page_count,
                findings=[serialize_finding(f) for f in result.findings],
                structure=result.structure,
            )
            for notice in result.notices:
                notices_output.write(json.dumps({"city": name, **asdict(notice)}, ensure_ascii=False) + "\n")
            log.info(
                f"{name}: {result.verdict.value}, {len(result.findings)} finding(s)",
                extra={"event": "city", "city": name, "verdict": result.verdict.value},
            )
            for line in pncp_store.report_lines(record["pncp"], data["pncp_window"] is not None):
                log.info(line)
    data["reverified_at"] = datetime.now(TIMEZONE).isoformat(timespec="seconds")
    _write_outputs(run_dir, data_dir, data)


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
        log.info(f"[{datetime.now(TIMEZONE):%H:%M:%S}] PNCP {record['city']}")
        path = run_dir / slug(record["city"]) / pncp_store.PNCP_FILE
        pncp_store.download_agency(str(cnpj), start, end, path)
        content = pncp_store.read_records(path)
        failures = content["failures"]
        log.info(f"    records: {len(content['records'])}, failed queries: {len(failures)}")
        log.info(f"    queries: {pncp_store.cost_text(content.get('queries'))}")
        if failures:
            log.info(f"      first failure: {failures[0][:160]}")
    log.info("the cross-check is only redone with: sentinela reverify <run> <data>")
