"""PNCP records kept between runs, so that each run asks the PNCP only for the days it has not seen.

Asking per city costs 20 requests (one per procurement method) whatever the window, and the runs spend most of their
time on that: 640 requests, about 27 minutes, for 32 cities. The publications of one day of a whole state are few
pages (SP on 2026-12-18: 948 records in 37 requests), and filtered by CNPJ they are the same records the query by
CNPJ returns (compared on 2026-12-18 and on 2026-12-15 to 17, record by record, for the cities of SP and MG). So:

- a city without records kept, or whose records do not reach back to the start of the window, is queried by CNPJ
  for the whole window (the first run, a new city, a changed CNPJ);
- the other cities are brought up to date together, one query per state, from the day after the last day they have
  to the end of the window;
- a query that fails changes nothing that is kept: the city shows the failure on the panel, and the next run asks
  again from the same day.

The window ends the day before the run, so that every day asked for is complete. The records are kept in
``data/pncp/<cnpj>.jsonl``, one per line in control number order (so the daily diff on the ``dados`` branch is small),
and ``data/pncp/coverage.json`` says which days each CNPJ has.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from sentinela import pncp
from sentinela.pncp_store import write_records

FOLDER = "pncp"
"""Folder of the kept records, inside the ``data`` folder."""
COVERAGE_FILE = "coverage.json"
"""CNPJ → first and last day whose records are kept."""

log = logging.getLogger(__name__)


@dataclass
class Batch:
    """One set of queries to the PNCP and the cities it serves."""

    scope: dict[str, str]
    """``{"cnpj": ...}`` or ``{"uf": ...}``."""
    start: date
    end: date
    cities: list[dict[str, Any]]
    usage: pncp.Usage = field(default_factory=pncp.Usage)
    failures: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        """``CNPJ 44428506000171`` or ``state SP``, for the log and the stored cost."""
        return f"CNPJ {self.scope['cnpj']}" if "cnpj" in self.scope else f"state {self.scope['uf']}"


def window(run_day: date, days: int) -> tuple[date, date]:
    """The PNCP window of a run: the ``days`` complete days before the day of the run.

    Args:
        run_day: Day of the run.
        days: Length of the window.

    Returns:
        First and last day.
    """
    return run_day - timedelta(days=days), run_day - timedelta(days=1)


def read_coverage(data_dir: Path) -> dict[str, dict[str, str]]:
    """Read which days of PNCP records are kept for each CNPJ.

    Args:
        data_dir: The ``data`` folder.

    Returns:
        CNPJ → ``{"since": first day, "through": last day}``; empty when nothing is kept.
    """
    path = data_dir / FOLDER / COVERAGE_FILE
    if not path.exists():
        return {}
    coverage: dict[str, dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
    return coverage


def read_kept(data_dir: Path, cnpj: str) -> dict[str, dict[str, Any]]:
    """Read the records kept for one CNPJ.

    Args:
        data_dir: The ``data`` folder.
        cnpj: CNPJ of the agency.

    Returns:
        Control number → record.
    """
    path = data_dir / FOLDER / f"{cnpj}.jsonl"
    if not path.exists():
        return {}
    records = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line)
    return {record["numeroControlePNCP"]: record for record in records}


def _write_kept(data_dir: Path, cnpj: str, records: dict[str, dict[str, Any]]) -> None:
    """Write the records kept for one CNPJ, one per line in control number order.

    Args:
        data_dir: The ``data`` folder.
        cnpj: CNPJ of the agency.
        records: Control number → record.
    """
    folder = data_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(records[key], ensure_ascii=False, sort_keys=True) for key in sorted(records)]
    (folder / f"{cnpj}.jsonl").write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _write_coverage(data_dir: Path, coverage: dict[str, dict[str, str]]) -> None:
    """Write which days are kept for each CNPJ.

    Args:
        data_dir: The ``data`` folder.
        coverage: CNPJ → ``{"since", "through"}``.
    """
    folder = data_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    content = json.dumps(dict(sorted(coverage.items())), ensure_ascii=False, indent=2)
    (folder / COVERAGE_FILE).write_text(content + "\n", encoding="utf-8")


def plan(
    cities: list[dict[str, Any]], coverage: dict[str, dict[str, str]], start: date, end: date
) -> tuple[list[Batch], list[dict[str, Any]]]:
    """Decide which queries bring every city's records up to ``end``.

    Args:
        cities: Cities with a CNPJ, in the order of the YAML file.
        coverage: Output of ``read_coverage``.
        start: First day of the window.
        end: Last day of the window.

    Returns:
        The batches, in the order of their first city in the file, and the cities already up to date.
    """
    by_cnpj: list[Batch] = []
    by_state: dict[str, Batch] = {}
    up_to_date: list[dict[str, Any]] = []
    for city in cities:
        cnpj = str(city["cnpj"])
        kept = coverage.get(cnpj)
        if kept is None or date.fromisoformat(kept["since"]) > start:
            by_cnpj.append(Batch({"cnpj": cnpj}, start, end, [city]))
            continue
        first_missing = max(start, date.fromisoformat(kept["through"]) + timedelta(days=1))
        if first_missing > end:
            up_to_date.append(city)
            continue
        state = str(city["state"])
        batch = by_state.setdefault(state, Batch({"uf": state}, first_missing, end, []))
        batch.start = min(batch.start, first_missing)
        batch.cities.append(city)
    position = {city["name"]: index for index, city in enumerate(cities)}
    batches = sorted([*by_cnpj, *by_state.values()], key=lambda b: min(position[c["name"]] for c in b.cities))
    return batches, up_to_date


def refresh(
    cities: list[dict[str, Any]],
    data_dir: Path,
    start: date,
    end: date,
    snapshot: Callable[[dict[str, Any]], Path],
    ready: Callable[[str], None],
    pacer: pncp.Pacer = pncp.PACER,
) -> None:
    """Bring the kept records up to ``end`` and write, for each city, the snapshot its cross-check reads.

    Each city's snapshot holds its records in the window and the cost and failures of the batch that served it.
    ``ready`` is called for each city as soon as its snapshot is written, so its cross-check does not wait for the
    other states; it is called for every city, also when a batch raises.

    Args:
        cities: Cities with a CNPJ, in the order of the YAML file.
        data_dir: The ``data`` folder.
        start: First day of the window.
        end: Last day of the window.
        snapshot: City → path of its ``pncp.json.gz`` in the run.
        ready: Called with the name of each city whose snapshot is written.
        pacer: Spacing between requests.
    """
    coverage = read_coverage(data_dir)
    batches, up_to_date = plan(cities, coverage, start, end)
    for city in up_to_date:
        cnpj = str(city["cnpj"])
        _write_snapshot(
            snapshot(city), cnpj, start, end, read_kept(data_dir, cnpj), Batch({"cnpj": cnpj}, end, end, [city])
        )
        ready(city["name"])
    for batch in batches:
        try:
            _run_batch(batch, data_dir, coverage, start, end, pacer)
        except Exception as error:
            log.exception("unexpected PNCP failure", extra={"scope": batch.label})
            batch.failures = [f"unexpected PNCP failure: {type(error).__name__}: {error}"]
        for city in batch.cities:
            cnpj = str(city["cnpj"])
            _write_snapshot(snapshot(city), cnpj, start, end, read_kept(data_dir, cnpj), batch)
            ready(city["name"])
        log.info(
            f"PNCP {batch.label}: {batch.usage.requests} requests, {len(batch.cities)} cities, "
            f"failures {len(batch.failures)}",
            extra={"event": "pncp", "scope": batch.label, "requests": batch.usage.requests},
        )


def _run_batch(
    batch: Batch,
    data_dir: Path,
    coverage: dict[str, dict[str, str]],
    start: date,
    end: date,
    pacer: pncp.Pacer,
) -> None:
    """Query one batch and, if every query worked, merge its records into what is kept.

    Args:
        batch: The batch; its usage and failures are filled in.
        data_dir: The ``data`` folder.
        coverage: Kept days per CNPJ; updated in place and written.
        start: First day of the window: older records are dropped.
        end: Last day of the window.
        pacer: Spacing between requests.
    """
    records, batch.failures = pncp.query_records(batch.scope, batch.start, batch.end, pacer, usage=batch.usage)
    if batch.failures:
        return
    for city in batch.cities:
        cnpj = str(city["cnpj"])
        kept = {} if "cnpj" in batch.scope else read_kept(data_dir, cnpj)
        for record in records:
            if record.get("orgaoEntidade", {}).get("cnpj") == cnpj:
                kept[record["numeroControlePNCP"]] = record
        kept = {key: r for key, r in kept.items() if str(r.get("dataPublicacaoPncp", ""))[:10] >= start.isoformat()}
        _write_kept(data_dir, cnpj, kept)
        coverage[cnpj] = {"since": start.isoformat(), "through": end.isoformat()}
    _write_coverage(data_dir, coverage)


def _write_snapshot(
    path: Path, cnpj: str, start: date, end: date, kept: dict[str, dict[str, Any]], batch: Batch
) -> None:
    """Write a city's PNCP records for the run: those in the window, with the cost and failures of its batch.

    Args:
        path: ``pncp.json.gz`` of the city in the run.
        cnpj: CNPJ of the city hall.
        start: First day of the window.
        end: Last day of the window.
        kept: Records kept for the CNPJ.
        batch: Batch that served the city (no requests when it was already up to date).
    """
    in_window = [
        kept[key] for key in sorted(kept) if start.isoformat() <= str(kept[key].get("dataPublicacaoPncp", ""))[:10]
    ]
    usage = pncp.Usage(**asdict(batch.usage))
    write_records(
        path,
        cnpj,
        start,
        end,
        usage,
        list(batch.failures),
        in_window,
        scope=batch.label if batch.usage.requests else "kept records",
        shared_by=len(batch.cities),
    )
