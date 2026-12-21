"""Page and CSV with every notice in the baseline; the page filters by city, procurement method, status and text.

Both come from the baseline of the changes (``notices/<city>.jsonl`` and ``baseline.json`` in the data folder): for
each city, the notices of its last approved collection. The page carries the newest notices; the full list is in a
file next to it, asked for on the first search, filter or "Show more". That file is a script and not a JSON because a
page opened straight from disk can load a script, but cannot fetch a file.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from sentinela.changes import read_baseline
from sentinela.page import STYLE, navigation
from sentinela.panel import DETAIL_PATHS, notice_url

LIST_FILE = "notices.html"
"""Name of the page written to the destination folder."""
DATA_FILE = "notices.js"
"""Name of the script with the full list, written next to the page."""
FIRST_NOTICES = 100
"""Newest notices that go inside the page, which is also how many "Show more" adds."""
CSV_FILE = "notices.csv"
"""Name of the CSV written next to the page."""
CSV_COLUMNS = (
    "city",
    "run",
    "portal_id",
    "number",
    "process",
    "method",
    "status",
    "title",
    "subject",
    "posted",
    "opening",
    "updated_on",
    "estimated_value",
    "awarded_value",
    "url",
)
"""CSV columns: the subject goes in full, and the dates as the portal shows them."""
PORTAL_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?: às (\d{2})h(\d{2}))?$")
"""Date as the portal shows it: ``25/08/2025 às 16h30`` or just ``25/08/2025``."""
SUBJECT_LENGTH = 300
"""Characters of the description carried into the page."""
COLUMNS = ("city", "number", "method", "status", "subject", "posted", "opening", "portal_id", "updated_on")
"""Order of each notice's fields in the page's data (a list, not an object, to keep the files smaller)."""
INDEXED = ("city", "method", "status")
"""Columns that repeat a few values: each notice has the position of its value in a table kept once in the page."""


def iso_date(text: str | None) -> str | None:
    """Converts a portal date to ``YYYY-MM-DD HH:MM``, which sorts as text.

    Args:
        text: Date as the portal shows it.

    Returns:
        The converted date, or ``None`` if the text is not in a known format.
    """
    match = PORTAL_DATE.match((text or "").strip())
    if match is None:
        return None
    day, month, year, hour, minute = match.groups()
    return f"{year}-{month}-{day} {hour or '00'}:{minute or '00'}"


def _newest_first(rows: list[list[Any]]) -> list[list[Any]]:
    """Orders the rows by the date they were posted or, without one, updated; those with neither go last.

    The page orders the full list the same way (``newestFirst``).

    Args:
        rows: Rows in the order of ``COLUMNS``.

    Returns:
        The rows in the order of the page.
    """
    posted, updated = COLUMNS.index("posted"), COLUMNS.index("updated_on")
    return sorted(rows, key=lambda row: row[posted] or row[updated] or "", reverse=True)


def _row(notice: dict[str, Any], tables: dict[str, dict[str, int]]) -> list[Any]:
    """The fields of a notice in the order of ``COLUMNS``; the update date only when there is no posting date.

    Args:
        notice: Notice as saved in the baseline of the changes.
        tables: Position of each value of the ``INDEXED`` columns; a value not seen yet is added.

    Returns:
        The row for the page's data.
    """

    def position(column: str, value: str | None) -> int | None:
        return tables[column].setdefault(value, len(tables[column])) if value else None

    fields = notice.get("fields") or {}
    number = fields.get("Nº Licitação") or fields.get("Nº Edital") or fields.get("Nº Processo") or notice.get("title")
    posted = iso_date(fields.get("Postagem") or fields.get("Publicação"))
    return [
        position("city", notice["city"]),
        number,
        position("method", fields.get("Modalidade")),
        position("status", notice.get("status")),
        (notice.get("description") or notice.get("title") or "")[:SUBJECT_LENGTH],
        posted,
        iso_date(fields.get("Realização") or fields.get("Abertura")),
        notice["portal_id"],
        None if posted else iso_date(notice.get("updated_at")),
    ]


def _csv_row(notice: dict[str, Any], host: tuple[str, str] | None, run: str) -> list[Any]:
    """The fields of a notice in the order of ``CSV_COLUMNS``.

    Args:
        notice: Notice as saved in the baseline of the changes.
        host: Base URL and portal software of the city, or ``None`` if the city left the cities file.
        run: Run the notice comes from.

    Returns:
        The CSV row.
    """
    fields = notice.get("fields") or {}
    return [
        notice["city"],
        run,
        notice["portal_id"],
        fields.get("Nº Licitação") or fields.get("Nº Edital"),
        fields.get("Nº Processo"),
        fields.get("Modalidade"),
        notice.get("status"),
        notice.get("title"),
        notice.get("description"),
        fields.get("Postagem") or fields.get("Publicação"),
        fields.get("Realização") or fields.get("Abertura"),
        notice.get("updated_at"),
        notice.get("estimated_value"),
        notice.get("awarded_value"),
        notice_url(host[0], notice["portal_id"], host[1]) if host else None,
    ]


def _compact_json(content: Any) -> str:
    """Writes JSON without the optional spaces.

    Args:
        content: What to write.

    Returns:
        The JSON text.
    """
    return json.dumps(content, ensure_ascii=False, separators=(",", ":"))


def build_list(cities_file: Path, data_dir: Path, destination: Path) -> Path:
    """Builds the page and the CSV with the notices of the baseline.

    Args:
        cities_file: YAML with the cities (where each city's portal address comes from).
        data_dir: The ``data`` folder with the baseline of the changes.
        destination: Folder to write ``notices.html``, ``notices.js`` and ``notices.csv`` to.

    Returns:
        The path of the generated page.

    Raises:
        FileNotFoundError: If the data folder has no baseline of the changes.
    """
    notices, origin = read_baseline(data_dir)
    if not origin:
        raise FileNotFoundError(f"no notice baseline in {data_dir}")
    hosts = {
        c["name"]: (c["host"], c.get("portal", "instar"))
        for c in yaml.safe_load(cities_file.read_text(encoding="utf-8"))["cities"]
    }
    tables: dict[str, dict[str, int]] = {column: {} for column in INDEXED}
    rows = [_row(e, tables) for listing in notices.values() for e in listing]
    # City by city and one list per column: on Dec 21, 2026 it compressed to 1.4 MB, against 1.9 MB newest first.
    everything = _compact_json(list(zip(*rows, strict=True)))
    version = hashlib.sha256(everything.encode("utf-8")).hexdigest()[:12]
    first = {
        "columns": COLUMNS,
        "values": {column: list(table) for column, table in tables.items()},
        "links": [hosts[c][0] + DETAIL_PATHS[hosts[c][1]] if c in hosts else None for c in tables["city"]],
        "notices": _newest_first(rows)[:FIRST_NOTICES],
        "total": len(rows),
        "file": DATA_FILE,
        "version": version,
        "baseline": origin,
    }
    page = TEMPLATE.replace("__STYLE__", STYLE).replace("__NAV__", navigation(LIST_FILE))
    page = page.replace("__TOTAL__", f"{len(rows):,}")
    page = page.replace("__DATA__", _compact_json(first).replace("</", "<\\/"))
    destination.mkdir(parents=True, exist_ok=True)
    file_path = destination / LIST_FILE
    file_path.write_text(page, encoding="utf-8")
    (destination / DATA_FILE).write_text(f'receiveNotices("{version}", {everything});\n', encoding="utf-8")
    with (destination / CSV_FILE).open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(CSV_COLUMNS)
        for city, listing in notices.items():
            writer.writerows(_csv_row(e, hosts.get(city), origin[city]) for e in listing)
    return file_path


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sentinela-editais: all notices</title>
<style>__STYLE__
.band { padding-bottom: 1.5rem; }
form { position: sticky; top: 0; z-index: 1; display: flex; flex-wrap: wrap; gap: .6rem; padding: 1rem 0 .75rem;
  background: var(--bg); border-bottom: 1px solid var(--rule); }
input, select, button { height: 2.75rem; padding: 0 .8rem; font: inherit; color: var(--ink); background: var(--bg);
  border: 1px solid var(--other); border-radius: .5rem; }
input[type=search] { flex: 3 1 16rem; }
select { flex: 1 1 10rem; max-width: 16rem; text-overflow: ellipsis; }
button { cursor: pointer; padding-inline: 1.25rem; font-weight: 600; }
button:hover { background: var(--panel); }
#more { display: block; margin: 1.5rem auto; background: var(--band); border-color: var(--band); color: #fff; }
[hidden], #more[hidden] { display: none; }
#rows b, #rows span { display: block; }
#rows span { color: var(--soft); font-size: .88rem; }
.s { display: inline-block; padding: .1rem .6rem; border: 1px solid var(--rule); border-radius: 99px;
  font-size: .85rem; font-style: normal; }
td.d { white-space: nowrap; font-variant-numeric: tabular-nums; }
@media (min-width: 761px) { td:first-child { width: 17%; } td:nth-child(2) { width: 42%; } }
@media (max-width: 760px) { form { position: static; } select { max-width: none; } }
</style></head><body>
<header class="band">
__NAV__
<h1>__TOTAL__ procurement notices</h1>
<p>From the last approved collection of each city. The subject, the method and the status are as the
city halls write them, in Portuguese.</p>
</header>
<main>
<form id="filters" onsubmit="return false">
  <input type="search" id="search" placeholder="Search the number or the subject" aria-label="Search">
  <select id="city" aria-label="City"><option value="">All cities</option></select>
  <select id="method" aria-label="Procurement method"><option value="">All procurement methods</option></select>
  <select id="status" aria-label="Status"><option value="">All statuses</option></select>
  <button id="clear" type="button">Clear</button>
</form>
<p id="count" class="note" aria-live="polite"></p>
<noscript><p>This page needs JavaScript. The <a href="notices.csv">CSV</a> has every notice.</p></noscript>
<table>
<thead><tr><th>Notice</th><th>Subject</th><th>City</th><th>Status</th><th>Posted</th><th>Opening</th></tr></thead>
<tbody id="rows"></tbody></table>
<button id="more" type="button">Show more</button>
<details class="note"><summary>Source collection of each city</summary><p id="baseline"></p></details>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
const PAGE = JSON.parse(document.getElementById("data").textContent);
const C = Object.fromEntries(PAGE.columns.map((name, i) => [name, i]));
const FILTERS = ["city", "method", "status"];
const STEP = PAGE.notices.length;
let visible = STEP;
let all = PAGE.total === PAGE.notices.length ? PAGE.notices : null;
let searchable = null;
let loading = null;
const byId = (id) => document.getElementById(id);
const normalize = (t) => (t || "").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase();
const value = (e, column) => PAGE.values[column][e[C[column]]] ?? null;
const sortDate = (e) => e[C.posted] ?? e[C.updated_on] ?? "";
const newestFirst = (notices) => notices.sort((a, b) => {
  const [first, second] = [sortDate(a), sortDate(b)];
  return first < second ? 1 : first > second ? -1 : 0;
});
function loadAll() {
  loading ??= new Promise((resolve, reject) => {
    // Called by the file itself. A page and a file from different collections do not match: that is an error.
    window.receiveNotices = (version, columns) => {
      if (version !== PAGE.version || columns[0].length !== PAGE.total) return;
      all = newestFirst(columns[0].map((_, i) => columns.map((column) => column[i])));
    };
    const script = document.createElement("script");
    script.src = `${PAGE.file}?v=${PAGE.version}`;
    script.onload = () => (all ? resolve() : reject(new Error("version")));
    script.onerror = () => reject(new Error("network"));
    document.head.append(script);
  }).catch((error) => { loading = null; throw error; });
  return loading;
}
function fillOptions(column) {
  // The values come from the portals, in Portuguese: sort them with Portuguese collation.
  const options = PAGE.values[column].map((name, i) => [name, i]).sort((a, b) => a[0].localeCompare(b[0], "pt-BR"));
  for (const [name, i] of options) byId(column).add(new Option(name, i));
}
FILTERS.forEach(fillOptions);
function formatDate(iso) {
  if (!iso) return "—";
  const [day, time] = iso.split(" ");
  return day + (time && time !== "00:00" ? ` ${time}` : "");
}
function addCell(row, text, className, label) {
  const td = row.insertCell();
  td.textContent = text ?? "—";
  if (className) td.className = className;
  if (label) td.dataset.l = label;
  return td;
}
function addNotice(row, e) {
  const td = addCell(row, "");
  const number = document.createElement("b");
  const link = PAGE.links[e[C.city]];
  if (link) {
    const a = document.createElement("a");
    a.href = link.replace("{id}", e[C.portal_id]);
    a.textContent = e[C.number] ?? "—";
    number.append(a);
  } else {
    number.textContent = e[C.number] ?? "—";
  }
  const method = document.createElement("span");
  method.textContent = value(e, "method") ?? "";
  td.append(number, method);
}
function addStatus(row, status) {
  const td = addCell(row, status ? "" : null);
  if (!status) return;
  const chip = document.createElement("i");
  chip.className = "s";
  chip.textContent = status;
  td.append(chip);
}
function matching(words, filter) {
  if (!words.length && !filter.length) return all ?? PAGE.notices;
  searchable ??= all.map((e) => normalize(e[C.number] + " " + e[C.subject]));
  return all.filter((e, i) => filter.every(([column, position]) => e[C[column]] === position)
    && words.every((word) => searchable[i].includes(word)));
}
async function render() {
  const words = normalize(byId("search").value).split(/\\s+/).filter(Boolean);
  const filter = FILTERS.filter((id) => byId(id).value !== "").map((id) => [id, Number(byId(id).value)]);
  const filtered = words.length > 0 || filter.length > 0;
  if (!all && (filtered || visible > STEP)) {
    byId("count").textContent = "Loading every notice…";
    try {
      await loadAll();
    } catch (error) {
      byId("rows").replaceChildren();
      byId("more").hidden = true;
      byId("count").textContent = error.message === "version"
        ? "The list was updated after this page was opened. Reload the page."
        : "The full list could not be loaded, so nothing was searched. Check the connection and try again.";
      return;
    }
    return render();  // with what is in the form now, which may have changed during the download
  }
  const matches = matching(words, filter);
  const body = byId("rows");
  body.replaceChildren();
  for (const e of matches.slice(0, visible)) {
    const row = body.insertRow();
    addNotice(row, e);
    addCell(row, e[C.subject]);
    addCell(row, value(e, "city"));
    addStatus(row, value(e, "status"));
    addCell(row, formatDate(e[C.posted]), "d", "Posted");
    addCell(row, formatDate(e[C.opening]), "d", "Opening");
  }
  const total = filtered ? matches.length : PAGE.total;
  const [found, shown] = [total, Math.min(visible, total)].map((n) => n.toLocaleString("en-US"));
  byId("count").textContent = `${found} notice(s); showing ${shown}, newest first.`;
  byId("more").hidden = total <= visible;
}
for (const id of ["search", ...FILTERS]) byId(id).addEventListener("input", () => { visible = STEP; render(); });
byId("filters").addEventListener("focusin", () => { if (!all) loadAll().catch(() => {}); }, { once: true });
byId("more").addEventListener("click", () => { visible += STEP; render(); });
byId("clear").addEventListener("click", () => {
  byId("filters").reset();
  visible = STEP;
  render();
});
byId("baseline").textContent =
  Object.entries(PAGE.baseline).map(([city, run]) => `${city} ${run}`).join("; ") + ".";
render();
</script>
</body></html>
"""
"""HTML of the notice list; ``__STYLE__``, ``__NAV__``, ``__TOTAL__`` and ``__DATA__`` are replaced when it is built."""
