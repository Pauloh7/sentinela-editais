"""Collection of the listing pages and of the second reading of a portal: the CSV of each page on Instar, the JSON
export of the whole list on Assesi.

An Instar city is collected in sequence, with a single session: ``/csv.php`` exports the
last listing opened in the session, so each CSV is requested right after its
page. Everything received is stored compressed, so a failure can be reproduced later.

A connection drop (connection closed without a response, refused, or timed out) gets
a single retry, after the pause, and is recorded as a note. HTTP statuses,
redirects and content in an unexpected format get no retry.
"""

from __future__ import annotations

import gzip
import math
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from sentinela import assesi
from sentinela.assesi import ExportRow
from sentinela.instar import (
    ITEMS_PER_PAGE,
    StructureError,
    page_url,
    read_csv,
    read_page,
)
from sentinela.models import CsvRow, Finding, ParsedPage, Verdict

USER_AGENT = "sentinela-editais/0.2 (portfolio project; collecting public data)"
DEFAULT_PAUSE = 2.0
"""Seconds between two requests to the same portal."""

CONNECTION_DROPS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
"""Network failures that get a retry: none of them carries a response from the portal."""


@dataclass
class Collection:
    """What the collection of one city produced, before verification."""

    pages: list[ParsedPage] = field(default_factory=list)
    csvs: list[list[CsvRow] | StructureError] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    requests: int = 0
    """HTTP requests sent to the portal, retries included."""
    export: list[ExportRow] | StructureError | None = None
    """Assesi only: the export read, its error, or ``None`` when the page had no export link."""


def _store(folder: Path, name: str, content: bytes) -> None:
    """Write the raw response, compressed.

    Args:
        folder: Folder of the city in this run.
        name: File name, without the ``.gz``.
        content: Bytes received.
    """
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.gz").write_bytes(gzip.compress(content))


def _robots(client: httpx.Client, host: str) -> RobotFileParser | None:
    """Download and parse the portal's robots.txt.

    Args:
        client: HTTP client of the collection.
        host: Scheme and domain of the portal.

    Returns:
        The parsed robots file, or ``None`` when the portal has no robots.txt (HTTP 404).

    Raises:
        httpx.HTTPError: On a network failure or a status other than 200 and 404.
    """
    response = client.get(f"{host}/robots.txt")
    if response.status_code == 404:
        return None
    response.raise_for_status()
    robots = RobotFileParser()
    robots.parse(response.text.splitlines())
    return robots


def _download(client: httpx.Client, url: str) -> httpx.Response:
    """Send a GET and require 200 with no redirect to another path.

    The portals answer ``200`` on ``/?pagina=404`` when the module does not exist,
    so the final path is compared with the requested one.

    Args:
        client: HTTP client of the collection.
        url: Requested URL.

    Returns:
        The response.

    Raises:
        httpx.HTTPError: On a network failure, a status other than 200, or a redirect.
    """
    response = client.get(url)
    response.raise_for_status()
    request, final = urlparse(url), urlparse(str(response.url))
    if (request.path.rstrip("/"), request.query) != (final.path.rstrip("/"), final.query):
        raise httpx.HTTPError(f"redirected to {response.url}")
    return response


def _with_retry[T](fetch: Callable[[], T], pause: float, collection: Collection, label: str) -> T:
    """Make a request and, if the connection drops, wait for the pause and try a second and last time.

    Args:
        fetch: Function that makes the request.
        pause: Seconds to wait before the second attempt.
        collection: Collection that counts the requests and receives the note when the second attempt succeeds.
        label: What was requested, for the note (e.g. ``page 14``).

    Returns:
        What ``fetch`` returned.

    Raises:
        httpx.HTTPError: If the second attempt also fails, or if the first one fails for another reason.
    """
    collection.requests += 1
    try:
        return fetch()
    except CONNECTION_DROPS as error:
        time.sleep(pause)
        collection.requests += 1
        result = fetch()
        detail = f"{label}: downloaded on the 2nd attempt ({error})"
        collection.findings.append(Finding(Verdict.OK, "collection", detail))
        return result


@dataclass
class _Session:
    """The requests of one city: robots.txt, the pause between requests, and where the answers are stored."""

    client: httpx.Client
    host: str
    folder: Path
    pause: float
    collection: Collection
    robots: RobotFileParser | None = None

    def read_robots(self) -> bool:
        """Read robots.txt and take its ``Crawl-delay`` when it is longer than the pause.

        Returns:
            Whether the collection can go on; if robots.txt cannot be read, the finding is recorded.
        """
        try:
            self.robots = self._request(partial(_robots, self.client, self.host), "robots.txt")
        except httpx.HTTPError as error:
            self._error("robots", f"unreadable robots.txt: {error}")
            return False
        delay = None if self.robots is None else self.robots.crawl_delay(USER_AGENT)
        if delay is not None:
            self.pause = max(self.pause, float(delay))
        return True

    def allowed(self, url: str) -> bool:
        """Tell whether robots.txt allows a URL; if it does not, the finding is recorded.

        Args:
            url: URL about to be requested.

        Returns:
            Whether the URL can be requested.
        """
        if self.robots is None or self.robots.can_fetch(USER_AGENT, url):
            return True
        self._error("robots", f"robots.txt does not allow {url}")
        return False

    def download(self, url: str, label: str, file: str, wait: bool = True) -> httpx.Response:
        """Download a URL and store the raw response.

        Args:
            url: URL to request.
            label: What is being requested, for the note of a retry.
            file: Name to store the response under.
            wait: Whether to pause before the request.

        Returns:
            The response.

        Raises:
            httpx.HTTPError: As in ``_download``, after the retry of a dropped connection.
        """
        if wait:
            time.sleep(self.pause)
        response = self._request(partial(_download, self.client, url), label)
        _store(self.folder, file, response.content)
        return response

    def page(self, url: str, number: int, read: Callable[[str], ParsedPage]) -> str | None:
        """Download, store and read a listing page, which goes into the collection.

        Args:
            url: Address of the page.
            number: Page number.
            read: Parser that turns the HTML into the page.

        Returns:
            The HTML, or ``None`` if the page failed, with the finding recorded.
        """
        try:
            response = self.download(url, f"page {number}", f"page_{number:03d}.html", wait=number > 1)
            self.collection.pages.append(read(response.text))
        except httpx.HTTPError as error:
            self._error("collection", f"page {number}: {error}")
            return None
        except StructureError as error:
            self._error("structure", f"page {number}: {error}")
            return None
        return response.text

    def _request[T](self, fetch: Callable[[], T], label: str) -> T:
        """Make a request with the retry of a dropped connection.

        Args:
            fetch: Function that makes the request.
            label: What is being requested.

        Returns:
            What ``fetch`` returned.
        """
        return _with_retry(fetch, self.pause, self.collection, label)

    def _error(self, rule: str, detail: str) -> None:
        """Record an error of the collection.

        Args:
            rule: Name of the rule.
            detail: What happened.
        """
        self.collection.findings.append(Finding(Verdict.ERROR, rule, detail))


@contextmanager
def _session(host: str, folder: Path, pause: float, client: httpx.Client | None) -> Iterator[_Session]:
    """Open the session of a city and close the HTTP client at the end, unless it came from the caller.

    Args:
        host: Scheme and domain of the portal, without a trailing slash.
        folder: Where to store the raw responses.
        pause: Seconds between requests.
        client: HTTP client to use, or ``None`` to create one.

    Yields:
        The session, with an empty collection.
    """
    if client is not None:
        yield _Session(client, host, folder, pause, Collection())
        return
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True) as own:
        yield _Session(own, host, folder, pause, Collection())


def collect_city(
    host: str,
    folder: Path,
    pause: float = DEFAULT_PAUSE,
    client: httpx.Client | None = None,
) -> Collection:
    """Collect every page of a portal's notice listing and the CSV of each one.

    Args:
        host: Scheme and domain of the portal, without a trailing slash.
        folder: Where to store the raw responses.
        pause: Seconds between requests; the robots.txt ``Crawl-delay`` wins if it is longer.
        client: HTTP client to use (the tests pass one with a fake transport).

    Returns:
        The pages, the CSVs and the collection failures. The collection stops at the first failure.
    """
    csv_url = f"{host}/csv.php"
    with _session(host, folder, pause, client) as session:
        collection = session.collection
        if not session.read_robots():
            return collection
        number, total_pages = 1, 1
        while number <= total_pages:
            url = page_url(host, number)
            if not (session.allowed(url) and session.allowed(csv_url)):
                return collection
            if session.page(url, number, partial(read_page, url=url, page_number=number)) is None:
                return collection
            collection.csvs.append(_download_csv(session, csv_url, number))
            total = collection.pages[0].reported_total
            if number == 1 and total is not None:
                total_pages = max(1, math.ceil(total / ITEMS_PER_PAGE))
            number += 1
    return collection


def _download_csv(session: _Session, url: str, number: int) -> list[CsvRow] | StructureError:
    """Download, store and read the CSV of the page just opened in the session.

    Args:
        session: Session of the city.
        url: Address of the CSV, the same for every page.
        number: Page number.

    Returns:
        The rows, or the error that stopped them; a CSV that fails does not stop the collection.
    """
    try:
        return read_csv(session.download(url, f"CSV of page {number}", f"csv_{number:03d}.csv").content)
    except httpx.HTTPError as error:
        return StructureError(f"CSV not downloaded: {error}")
    except StructureError as error:
        return error


def read_stored(folder: Path, host: str) -> Collection:
    """Read back the raw responses of an earlier collection, without touching the network.

    Used to apply the current rules to a collection already made: each stored
    page goes through the reader again, with the CSV in the same position.

    Args:
        folder: Folder of the city inside the run.
        host: Portal the pages came from.

    Returns:
        The rebuilt collection. Network failures of the original collection are not in
        the files; the caller must bring them from the stored result.
    """
    collection = Collection()
    for path in sorted(folder.glob("page_*.html.gz")):
        page_number = int(path.name.split("_")[1].split(".")[0])
        try:
            html = gzip.decompress(path.read_bytes()).decode("utf-8")
            page = read_page(html, page_url(host, page_number), page_number)
        except (UnicodeDecodeError, StructureError) as error:
            collection.findings.append(Finding(Verdict.ERROR, "structure", f"page {page_number}: {error}"))
            return collection
        collection.pages.append(page)
        csv_path = folder / f"csv_{page_number:03d}.csv.gz"
        if not csv_path.exists():
            collection.csvs.append(StructureError("CSV not downloaded in the original collection"))
            continue
        try:
            collection.csvs.append(read_csv(gzip.decompress(csv_path.read_bytes())))
        except StructureError as error:
            collection.csvs.append(error)
    return collection


EXPORT_FILE = "export.json"
"""Name of the stored Assesi export, inside the folder of the city in the run (compressed, with ``.gz``)."""


def collect_assesi(
    host: str,
    folder: Path,
    pause: float = DEFAULT_PAUSE,
    client: httpx.Client | None = None,
) -> Collection:
    """Collect every page of an Assesi listing and the JSON export of the whole list.

    The export is requested right after the first page, whose link it comes from, so both describe the list at the
    same moment; the other pages follow.

    Args:
        host: Scheme and domain of the site, without a trailing slash.
        folder: Where to store the raw responses.
        pause: Seconds between requests; the robots.txt ``Crawl-delay`` wins if it is longer.
        client: HTTP client to use (the tests pass one with a fake transport).

    Returns:
        The pages, the export and the collection failures. The collection stops at the first failure.
    """
    with _session(host, folder, pause, client) as session:
        collection = session.collection
        if not session.read_robots():
            return collection
        number, total_pages = 1, 1
        while number <= total_pages:
            url = assesi.listing_url(host, number)
            if not session.allowed(url):
                return collection
            html = session.page(url, number, partial(assesi.read_listing, host=host, page_number=number))
            if html is None:
                return collection
            if number == 1:
                collection.export = _download_export(session, html)
                first = collection.pages[0]
                if first.reported_total and first.notices:
                    total_pages = math.ceil(first.reported_total / len(first.notices))
            number += 1
    return collection


def _download_export(session: _Session, first_page: str) -> list[ExportRow] | StructureError | None:
    """Download, store and read the JSON export linked from the first page.

    Args:
        session: Session of the city.
        first_page: HTML of the first page.

    Returns:
        The export read, the error that stopped it, or ``None`` when the page has no export link.
    """
    url = assesi.export_link(first_page, session.host)
    if url is None:
        return None
    if not session.allowed(url):
        return StructureError("export not allowed by robots.txt")
    try:
        return assesi.read_export(session.download(url, "export", EXPORT_FILE).content)
    except httpx.HTTPError as error:
        return StructureError(f"export not downloaded: {error}")
    except StructureError as error:
        return error


def read_stored_assesi(folder: Path, host: str) -> Collection:
    """Read back the raw responses of an earlier Assesi collection, without touching the network.

    Args:
        folder: Folder of the city inside the run.
        host: Site the pages came from.

    Returns:
        The rebuilt collection; network failures of the original collection are not in the files.
    """
    collection = Collection()
    for path in sorted(folder.glob("page_*.html.gz")):
        page_number = int(path.name.split("_")[1].split(".")[0])
        try:
            html = gzip.decompress(path.read_bytes()).decode("utf-8")
            collection.pages.append(assesi.read_listing(html, host, page_number))
        except (UnicodeDecodeError, StructureError) as error:
            collection.findings.append(Finding(Verdict.ERROR, "structure", f"page {page_number}: {error}"))
            return collection
    export = folder / f"{EXPORT_FILE}.gz"
    if export.exists():
        try:
            collection.export = assesi.read_export(gzip.decompress(export.read_bytes()))
        except StructureError as error:
            collection.export = error
    return collection
