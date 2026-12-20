"""Changes in each city since its last approved collection: new, changed and removed notices.

The baseline lives in the data folder: ``notices/<city>.jsonl``, one file per city with the notices of its last
approved collection, and ``baseline.json``, with the run each city's list came from. Only a collection with verdict
``ok`` or ``confirmed_empty`` is compared and replaces the city's baseline: the others may have read only part of
the listing, and every notice missing from it would come out as removed. In those cases the city is "not compared"
and its baseline stays the previous one.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from sentinela.text import slug

NOTICES_DIR = "notices"
"""Folder, inside the data folder, with one ``<city>.jsonl`` per city: the notices of its last approved collection.

One file per city keeps each file small and keeps the same content in git for a city that did not change. The
single file had 5,952,886 bytes with 8,564 notices on 2026-12-20; the 12 cities in that file and the 63 candidates
approved that day add up to about 85 thousand notices, and at the same ratio the file would pass the 50 MiB at which
GitHub warns on push.
"""
OLD_NOTICES_FILE = "editais.jsonl"
"""Single baseline file from before ``NOTICES_DIR``: read if the folder does not exist, deleted on the next save."""
BASELINE_FILE = "baseline.json"
"""City → run its notices came from."""
COMPARABLE_VERDICTS = frozenset({"ok", "confirmed_empty"})
"""Verdicts in which the whole listing was read and checked."""
COMPARED_FIELDS = ("title", "description", "status", "restricted", "estimated_value", "awarded_value")
"""Notice fields compared between runs, besides each label in ``fields``."""
UPDATE_FIELD = "updated_at"
"""Update date the portal shows; it also changes when only something outside the listing changes (e.g. attachments)."""
DESCRIPTION_LENGTH = 200
"""Characters of the description kept in each notice of the changes."""


@dataclass
class FieldChange:
    """A field of a notice that changed between the baseline and the current run."""

    field_name: str
    before: Any
    after: Any


@dataclass
class Changed:
    """A notice present in both runs, with what changed in it."""

    portal_id: int
    title: str
    field_changes: list[FieldChange]


@dataclass
class Changes:
    """Comparison of a city with its baseline.

    ``compared`` is ``False`` when no comparison was made; ``reason`` says why, and the lists stay empty.
    ``updated`` holds notices in which only the portal's update date changed.
    """

    compared: bool
    since: str | None = None
    reason: str | None = None
    new: list[dict[str, Any]] = field(default_factory=list)
    changed: list[Changed] = field(default_factory=list)
    updated: list[dict[str, Any]] = field(default_factory=list)
    removed: list[dict[str, Any]] = field(default_factory=list)


def city_file(data_dir: Path, city: str) -> Path:
    """Baseline file of a city.

    Args:
        data_dir: The ``data`` folder.
        city: City name.

    Returns:
        ``<data_dir>/notices/<city slug>.jsonl``.
    """
    return data_dir / NOTICES_DIR / f"{slug(city)}.jsonl"


def _read_lines(path: Path) -> list[dict[str, Any]]:
    """Reads a JSON Lines file.

    Args:
        path: File with one notice per line.

    Returns:
        The notices, in file order.
    """
    with path.open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def read_baseline(data_dir: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """Reads the baseline from the data folder.

    Reads ``notices/<city>.jsonl`` for each city in ``baseline.json``; without the folder, reads the old single file.

    Args:
        data_dir: The ``data`` folder.

    Returns:
        City → baseline notices (in saved order) and city → source run. Both empty if there is no baseline.
        A city with a source run and no notices (confirmed empty list) has an empty baseline, not a missing one.

    Raises:
        FileNotFoundError: If a city with a source run has no file in the folder (its baseline is gone and every
            notice would come out as new).
        ValueError: If a city file holds a notice of another city.
    """
    baseline_path, folder = data_dir / BASELINE_FILE, data_dir / NOTICES_DIR
    old = data_dir / OLD_NOTICES_FILE
    if not baseline_path.exists() or not (folder.is_dir() or old.exists()):
        return {}, {}
    origin: dict[str, str] = json.loads(baseline_path.read_text(encoding="utf-8"))
    notices: dict[str, list[dict[str, Any]]] = {city: [] for city in origin}
    if not folder.is_dir():
        for notice in _read_lines(old):
            notices.setdefault(notice["city"], []).append(notice)
        return notices, origin
    for city in origin:
        path = city_file(data_dir, city)
        if not path.exists():
            raise FileNotFoundError(f"baseline of {city} has no file: {path}")
        notices[city] = _read_lines(path)
        others = {e.get("city") for e in notices[city]} - {city}
        if others:
            raise ValueError(f"{path} holds notices of another city: {sorted(map(str, others))}")
    return notices, origin


def _repeated(notices: list[dict[str, Any]]) -> list[int]:
    """Ids that appear more than once in a list of notices.

    Args:
        notices: Notices of one city.

    Returns:
        The repeated ids, sorted.
    """
    return sorted(i for i, times in Counter(e["portal_id"] for e in notices).items() if times > 1)


def _compact(notice: dict[str, Any]) -> dict[str, Any]:
    """What the changes keep of a new, removed or only updated notice.

    Args:
        notice: Full notice.

    Returns:
        Id, number, procurement method, status, title, truncated description and update date.
    """
    fields = notice.get("fields") or {}
    return {
        "portal_id": notice["portal_id"],
        "number": fields.get("Nº Licitação") or fields.get("Nº Processo"),
        "method": fields.get("Modalidade"),
        "status": notice.get("status"),
        "title": notice.get("title"),
        "description": (notice.get("description") or "")[:DESCRIPTION_LENGTH],
        UPDATE_FIELD: notice.get(UPDATE_FIELD),
    }


def _field_changes(before: dict[str, Any], after: dict[str, Any]) -> list[FieldChange]:
    """Fields shown in the listing that changed between two versions of the same notice.

    Args:
        before: Notice in the baseline.
        after: Notice in the current run.

    Returns:
        The changes, first those of ``COMPARED_FIELDS``, then those of the ``fields`` labels in alphabetical order.
    """
    field_changes = [
        FieldChange(c, before.get(c), after.get(c)) for c in COMPARED_FIELDS if before.get(c) != after.get(c)
    ]
    fields_before, fields_after = before.get("fields") or {}, after.get("fields") or {}
    for label in sorted(set(fields_before) | set(fields_after)):
        if fields_before.get(label) != fields_after.get(label):
            field_changes.append(FieldChange(label, fields_before.get(label), fields_after.get(label)))
    return field_changes


def compare_city(
    verdict: str,
    current_notices: list[dict[str, Any]],
    baseline: list[dict[str, Any]] | None,
    since: str | None,
) -> Changes:
    """Compares a city's notices with its baseline, by the notice id on the portal.

    Args:
        verdict: Verdict of the current collection.
        current_notices: Notices of the current collection.
        baseline: Baseline notices, or ``None`` if the city has no baseline.
        since: Run the baseline comes from.

    Returns:
        The changes, or ``compared=False`` with the reason.
    """
    if verdict not in COMPARABLE_VERDICTS:
        return Changes(False, reason=f"collection with verdict {verdict}")
    if baseline is None:
        return Changes(False, reason="no earlier approved collection")
    for label, listing in (("current run", current_notices), ("baseline", baseline)):
        if repeated := _repeated(listing):
            return Changes(False, since=since, reason=f"repeated ids in the {label}: {repeated[:10]}")
    by_id = {e["portal_id"]: e for e in baseline}
    current_ids = {e["portal_id"] for e in current_notices}
    changes = Changes(True, since=since)
    for notice in current_notices:
        previous = by_id.get(notice["portal_id"])
        if previous is None:
            changes.new.append(_compact(notice))
        elif field_changes := _field_changes(previous, notice):
            changes.changed.append(Changed(notice["portal_id"], notice["title"], field_changes))
        elif previous.get(UPDATE_FIELD) != notice.get(UPDATE_FIELD):
            changes.updated.append(_compact(notice))
    changes.removed = [_compact(e) for e in baseline if e["portal_id"] not in current_ids]
    return changes


def save_baseline(
    data_dir: Path,
    cities: list[str],
    verdicts: dict[str, str],
    current_notices: dict[str, list[dict[str, Any]]],
    run: str,
) -> None:
    """Saves the new baseline: the current collection of the approved cities and the previous baseline of the others.

    A city removed from the cities file leaves the baseline and its file is deleted; so is the old single file.
    The files are written to temporary files and only swapped in after all of them were written.

    Args:
        data_dir: The ``data`` folder.
        cities: City names in the order of the YAML file.
        verdicts: City → verdict of the current run.
        current_notices: City → notices of the current run.
        run: Identifier of the current run.

    Raises:
        ValueError: If two cities would get the same file name.
    """
    baseline, origin = read_baseline(data_dir)
    new_origin: dict[str, str] = {}
    new_files: dict[Path, list[dict[str, Any]]] = {}
    for city in cities:
        if verdicts.get(city) in COMPARABLE_VERDICTS:
            notices, new_origin[city] = current_notices.get(city, []), run
        elif city in origin:
            notices, new_origin[city] = baseline.get(city, []), origin[city]
        else:
            continue
        path = city_file(data_dir, city)
        if path in new_files:
            raise ValueError(f"two cities with the same baseline file: {path.name}")
        new_files[path] = [{**notice, "city": city} for notice in notices]
    folder = data_dir / NOTICES_DIR
    folder.mkdir(parents=True, exist_ok=True)
    temporaries: list[tuple[Path, Path]] = []
    for path, notices in new_files.items():
        temporary = path.with_name(f"{path.name}.tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as output:
            for notice in notices:
                output.write(json.dumps(notice, ensure_ascii=False) + "\n")
        temporaries.append((temporary, path))
    for temporary, path in temporaries:
        temporary.replace(path)
    (data_dir / BASELINE_FILE).write_text(
        json.dumps(new_origin, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    for path in folder.glob("*.jsonl"):
        if path not in new_files:
            path.unlink()
    (data_dir / OLD_NOTICES_FILE).unlink(missing_ok=True)


def summary(changes: dict[str, Any]) -> str:
    """One line with a city's changes, for the log and the panel.

    Args:
        changes: Serialized ``Changes`` (``asdict``).

    Returns:
        The summary, e.g. ``3 new, 1 changed, 0 removed (since 20261219T204129)``.
    """
    if not changes["compared"]:
        return f"not compared ({changes['reason']})"
    parts = [
        f"{len(changes['new'])} new",
        f"{len(changes['changed'])} changed",
        f"{len(changes['removed'])} removed",
    ]
    if changes["updated"]:
        parts.append(f"{len(changes['updated'])} with only a new update date")
    return f"{', '.join(parts)} (since {changes['since']})"


def serialize(changes: Changes) -> dict[str, Any]:
    """Converts the changes for ``result.json``.

    Args:
        changes: Changes of one city.

    Returns:
        A dict ready for JSON.
    """
    return asdict(changes)
