"""Atom feed with the new and changed notices of the latest runs.

The feed is built from the ``result.json`` files kept in the data folder: each run holds, per city, the comparison
with the last approved collection. A city that was not compared (collection with an error, no baseline) yields no
entries, so the feed never announces as new a notice that only reappeared after a partial read.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree

from sentinela.models import TIMEZONE
from sentinela.panel import notice_url

FEED_FILE = "feed.xml"
"""Name of the feed written to the destination folder."""
SITE_URL = "https://pauloh7.github.io/sentinela-editais/"
"""Address of the published site, base of the feed links."""
RUNS_IN_FEED = 30
"""How many of the most recent runs go into the feed (one a day: about a month)."""
MAX_ENTRIES = 500
"""Cap on entries, so the feed does not grow without limit on a day with many notices."""
ATOM = "http://www.w3.org/2005/Atom"


def run_date(run: str) -> datetime:
    """Converts the run name into the date and time the run started.

    Args:
        run: Run name, ``YYYYMMDDTHHMMSS`` in Brasília time.

    Returns:
        The time-zone-aware date and time.

    Raises:
        ValueError: If the name is not in that format.
    """
    return datetime.strptime(run, "%Y%m%dT%H%M%S").replace(tzinfo=TIMEZONE)


def _notice_title(notice: dict[str, Any]) -> str:
    """Title of the notice on the portal, preceded by procurement method and number when the title lacks the number.

    Args:
        notice: Notice as ``Changes.new`` keeps it.

    Returns:
        The title text.
    """
    number = notice.get("number")
    head = " ".join(str(p) for p in (notice.get("method"), number) if p)
    title = notice.get("title") or ""
    if not title:
        return head
    return title if not number or str(number) in title else f"{head}: {title}"


def entries(data_dir: Path, runs: int = RUNS_IN_FEED) -> list[dict[str, Any]]:
    """Reads the feed entries from the most recent runs, newest first.

    Args:
        data_dir: The ``data`` folder, with ``runs/<name>/result.json``.
        runs: How many runs to read.

    Returns:
        Entries with ``id``, ``title``, ``link``, ``updated`` and ``summary``, at most ``MAX_ENTRIES``.
    """
    results = sorted((data_dir / "runs").glob("*/result.json"), reverse=True)[:runs]
    found: list[dict[str, Any]] = []
    for path in results:
        data = json.loads(path.read_text(encoding="utf-8"))
        name = data["run"]
        when = run_date(name)
        for city in data["cities"]:
            changes = city.get("changes")
            if not changes or not changes.get("compared"):
                continue
            host, portal = city["host"], city.get("portal", "instar")
            prefix = f"tag:pauloh7.github.io,2026:sentinela-editais/{name}/{quote(city['city'])}"
            # The id suffixes "novo" (new) and "alterado" (changed) stay in Portuguese: an Atom entry id must not
            # change, or feed readers show the entries already published again.
            for notice in changes["new"]:
                found.append(
                    {
                        "id": f"{prefix}/{notice['portal_id']}/novo",
                        "title": f"{city['city']}: {_notice_title(notice)}",
                        "link": notice_url(host, notice["portal_id"], portal),
                        "updated": when,
                        "summary": "; ".join(
                            str(p) for p in (f"status: {notice.get('status')}", notice.get("description")) if p
                        ),
                    }
                )
            for changed in changes["changed"]:
                found.append(
                    {
                        "id": f"{prefix}/{changed['portal_id']}/alterado",
                        "title": f"{city['city']} (changed): {changed['title']}",
                        "link": notice_url(host, changed["portal_id"], portal),
                        "updated": when,
                        "summary": "; ".join(
                            f"{m['field_name']}: {m['before']} → {m['after']}" for m in changed["field_changes"]
                        ),
                    }
                )
    return found[:MAX_ENTRIES]


def build_feed(data_dir: Path, destination: Path, site_url: str = SITE_URL) -> Path:
    """Writes the Atom feed of the changes.

    Args:
        data_dir: The ``data`` folder with the runs.
        destination: Folder to write ``feed.xml`` to.
        site_url: Address of the published site, ending in ``/``.

    Returns:
        The path of the generated feed.

    Raises:
        FileNotFoundError: If the data folder has no run.
    """
    if not any((data_dir / "runs").glob("*/result.json")):
        raise FileNotFoundError(f"no runs in {data_dir / 'runs'}")
    last = sorted((data_dir / "runs").glob("*/result.json"))[-1].parent.name
    ElementTree.register_namespace("", ATOM)

    def child(
        parent: ElementTree.Element, name: str, text: str | None = None, **attributes: str
    ) -> ElementTree.Element:
        """Creates an Atom element inside ``parent``."""
        element = ElementTree.SubElement(parent, f"{{{ATOM}}}{name}", attributes)
        if text is not None:
            element.text = text
        return element

    feed = ElementTree.Element(f"{{{ATOM}}}feed")
    child(feed, "title", "sentinela-editais: changes")
    child(feed, "subtitle", "New and changed notices on the city hall portals since the last approved collection.")
    child(feed, "id", site_url + FEED_FILE)
    child(feed, "link", href=site_url + FEED_FILE, rel="self", type="application/atom+xml")
    child(feed, "link", href=site_url, rel="alternate", type="text/html")
    child(feed, "updated", run_date(last).isoformat())
    author = child(feed, "author")
    child(author, "name", "sentinela-editais")
    for entry in entries(data_dir):
        item = child(feed, "entry")
        child(item, "id", entry["id"])
        child(item, "title", entry["title"])
        child(item, "link", href=entry["link"], rel="alternate")
        child(item, "updated", entry["updated"].isoformat())
        if entry["summary"]:
            child(item, "summary", entry["summary"])
    destination.mkdir(parents=True, exist_ok=True)
    file_path = destination / FEED_FILE
    ElementTree.ElementTree(feed).write(file_path, encoding="utf-8", xml_declaration=True)
    return file_path
