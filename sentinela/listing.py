"""Page and CSV with every notice in the baseline; the page filters by city, procurement method, status and text.

Both come from the baseline of the changes (``notices/<city>.jsonl`` and ``baseline.json`` in the data folder): for
each city, the notices of its last approved collection. The data goes inside the HTML itself, so the page also opens
straight from disk.
"""

from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path
from typing import Any

import yaml

from sentinela.changes import read_baseline
from sentinela.page import STYLE, navigation
from sentinela.panel import notice_url

LIST_FILE = "notices.html"
"""Name of the page written to the destination folder."""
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
COLUMNS = ("city", "number", "method", "status", "subject", "posted", "opening", "updated_on", "url")
"""Order of each notice's fields in the page's JSON (a list, not an object, to keep the page smaller)."""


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


def _row(notice: dict[str, Any], host: tuple[str, str] | None) -> list[Any]:
    """The fields of a notice in the order of ``COLUMNS``.

    Args:
        notice: Notice as saved in the baseline of the changes.
        host: Base URL and portal software of the city, or ``None`` if the city left the cities file.

    Returns:
        The row for the page's JSON.
    """
    fields = notice.get("fields") or {}
    number = fields.get("Nº Licitação") or fields.get("Nº Edital") or fields.get("Nº Processo") or notice.get("title")
    return [
        notice["city"],
        number,
        fields.get("Modalidade"),
        notice.get("status"),
        (notice.get("description") or notice.get("title") or "")[:SUBJECT_LENGTH],
        iso_date(fields.get("Postagem") or fields.get("Publicação")),
        iso_date(fields.get("Realização") or fields.get("Abertura")),
        iso_date(notice.get("updated_at")),
        notice_url(host[0], notice["portal_id"], host[1]) if host else None,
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


def build_list(cities_file: Path, data_dir: Path, destination: Path) -> Path:
    """Builds the page and the CSV with the notices of the baseline.

    Args:
        cities_file: YAML with the cities (where each city's portal address comes from).
        data_dir: The ``data`` folder with the baseline of the changes.
        destination: Folder to write ``notices.html`` and ``notices.csv`` to.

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
    rows = [_row(e, hosts.get(city)) for city, listing in notices.items() for e in listing]
    data = json.dumps({"columns": COLUMNS, "notices": rows, "baseline": origin}, ensure_ascii=False)
    total = html.escape(f"{len(rows):,}")
    page = TEMPLATE.replace("__STYLE__", STYLE).replace("__NAV__", navigation(LIST_FILE))
    page = page.replace("__TOTAL__", total).replace("__DATA__", data.replace("</", "<\\/"))
    destination.mkdir(parents=True, exist_ok=True)
    file_path = destination / LIST_FILE
    file_path.write_text(page, encoding="utf-8")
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
<table>
<thead><tr><th>Notice</th><th>Subject</th><th>City</th><th>Status</th><th>Posted</th><th>Opening</th></tr></thead>
<tbody id="rows"></tbody></table>
<button id="more" type="button">Show more</button>
<details class="note"><summary>Source collection of each city</summary><p id="baseline"></p></details>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById("data").textContent);
const C = Object.fromEntries(DATA.columns.map((name, i) => [name, i]));
const FILTERS = ["city", "method", "status"];
const STEP = 200;
let visible = STEP;
const normalize = (t) => (t || "").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase();
const searchable = DATA.notices.map((e) => normalize(e[C.number] + " " + e[C.subject]));
const order = DATA.notices.map((_, i) => i).sort((a, b) => {
  const da = DATA.notices[a][C.posted] || DATA.notices[a][C.updated_on] || "";
  const db = DATA.notices[b][C.posted] || DATA.notices[b][C.updated_on] || "";
  return db.localeCompare(da);
});
function fillOptions(column) {
  // The values come from the portals, in Portuguese: sort them with Portuguese collation.
  const values = [...new Set(DATA.notices.map((e) => e[C[column]]).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, "pt-BR"));
  const select = document.getElementById(column);
  for (const value of values) select.add(new Option(value, value));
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
  if (e[C.url]) {
    const a = document.createElement("a");
    a.href = e[C.url];
    a.textContent = e[C.number] ?? "—";
    number.append(a);
  } else {
    number.textContent = e[C.number] ?? "—";
  }
  const method = document.createElement("span");
  method.textContent = e[C.method] ?? "";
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
function render() {
  const words = normalize(document.getElementById("search").value).split(/\\s+/).filter(Boolean);
  const filter = Object.fromEntries(FILTERS.map((id) => [id, document.getElementById(id).value]));
  const matches = order.filter((i) => {
    const e = DATA.notices[i];
    return Object.entries(filter).every(([column, value]) => !value || e[C[column]] === value)
      && words.every((word) => searchable[i].includes(word));
  });
  const body = document.getElementById("rows");
  body.replaceChildren();
  for (const i of matches.slice(0, visible)) {
    const e = DATA.notices[i];
    const row = body.insertRow();
    addNotice(row, e);
    addCell(row, e[C.subject]);
    addCell(row, e[C.city]);
    addStatus(row, e[C.status]);
    addCell(row, formatDate(e[C.posted]), "d", "Posted");
    addCell(row, formatDate(e[C.opening]), "d", "Opening");
  }
  const total = matches.length.toLocaleString("en-US");
  const shown = Math.min(visible, matches.length).toLocaleString("en-US");
  document.getElementById("count").textContent = `${total} notice(s); showing ${shown}, newest first.`;
  document.getElementById("more").hidden = matches.length <= visible;
}
for (const id of ["search", ...FILTERS]) {
  document.getElementById(id).addEventListener("input", () => { visible = STEP; render(); });
}
document.getElementById("more").addEventListener("click", () => { visible += STEP; render(); });
document.getElementById("clear").addEventListener("click", () => {
  document.getElementById("filters").reset();
  visible = STEP;
  render();
});
document.getElementById("baseline").textContent =
  Object.entries(DATA.baseline).map(([city, run]) => `${city} ${run}`).join("; ") + ".";
render();
</script>
</body></html>
"""
"""HTML of the notice list; ``__STYLE__``, ``__NAV__``, ``__TOTAL__`` and ``__DATA__`` are replaced when it is built."""
