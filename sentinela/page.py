"""What the published pages share: the stylesheet, the navigation and how a run's date is written.

The pages make no outside request (no web font, script or stylesheet), so they also open straight from disk.
"""

from __future__ import annotations

import html
from datetime import datetime

REPOSITORY = "https://github.com/Pauloh7/sentinela-editais"
"""Address of the source code, linked from every page."""

PAGES = (
    ("index.html", "Panel"),
    ("notices.html", "Notices"),
    ("notices.csv", "CSV"),
    ("notices.parquet", "Parquet"),
    ("feed.xml", "Feed"),
)
"""Files of the published site, in the order of the navigation."""

STYLE = """
:root { color-scheme: light dark;
  --bg: light-dark(#fff, #10191b); --ink: light-dark(#14161a, #e8eeee); --soft: light-dark(#55606a, #a3b1b3);
  --rule: light-dark(#d9dfe1, #2b3a3d); --panel: light-dark(#f2f6f6, #172427); --link: light-dark(#0b5d63, #6fd0c8);
  --band: light-dark(#0b5d63, #0a3a3f); --found: light-dark(#00876c, #2aa198); --miss: light-dark(#d9480f, #e8672f);
  --other: light-dark(#aab4bb, #5c6b70); --bad: light-dark(#b3261e, #ff8a80); }
* { box-sizing: border-box; min-width: 0; }
html { scroll-padding-top: 1rem; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.5 system-ui, "Segoe UI", sans-serif;
  overflow-x: clip; }
a { color: var(--link); text-underline-offset: .15em; }
:focus-visible { outline: 3px solid var(--miss); outline-offset: 2px; }
.band, main { padding-inline: max(1rem, calc((100% - 77rem) / 2)); }
.band { background: var(--band); color: #fff; padding-block: 1rem 2rem; }
main { padding-block: 1.5rem 4rem; }
nav { display: flex; flex-wrap: wrap; align-items: center; gap: .4rem; }
nav b { margin-right: auto; padding-block: .5rem; font-size: 1.05rem; }
nav a { padding: .5rem .85rem; border-radius: 99px; color: #fff; text-decoration: none; font-size: .95rem; }
nav a:hover { background: #ffffff26; }
nav a[aria-current] { background: #fff; color: #0b5d63; font-weight: 600; }
h1 { margin: 2rem 0 .8rem; font-size: clamp(2rem, 5vw, 3.1rem); line-height: 1.05; letter-spacing: -.02em;
  text-wrap: balance; }
h2 { margin: 2.5rem 0 .75rem; font-size: 1.5rem; line-height: 1.2; }
main > h2:first-child { margin-top: .75rem; }
.band p { margin: 0; max-width: 46rem; color: #d7e8e8; }
.note { color: var(--soft); font-size: .9rem; }
table { border-collapse: collapse; width: 100%; font-size: .95rem; }
th, td { padding: .8rem .75rem; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: top; }
th { color: var(--soft); font-size: .85rem; font-weight: 600; border-bottom-width: 2px; }
th.n, td.n { text-align: right; font-variant-numeric: tabular-nums; }
td { overflow-wrap: anywhere; }
@media (max-width: 760px) {
  thead { display: none; }
  table, tbody, tr, td { display: block; }
  tr { padding-block: .9rem; border-bottom: 1px solid var(--rule); }
  td, td.n { padding: .15rem 0; border: 0; text-align: left; }
  td[data-l]::before { content: attr(data-l) ": "; color: var(--soft); }
}
"""
"""Colors, type, navigation and tables, in light and dark; below 760px each table row becomes a block."""


def run_date(run: str) -> str:
    """Writes the date of a run for a person to read.

    Args:
        run: Timestamp that names the run, in Brasília time, e.g. ``20261221T132843``.

    Returns:
        ``Dec 21, 2026 at 13:28 (Brasília time)``, or the text as it came if it is not a timestamp.
    """
    try:
        moment = datetime.strptime(run, "%Y%m%dT%H%M%S")
    except ValueError:
        return run
    return f"{moment:%b} {moment.day}, {moment:%Y} at {moment:%H:%M} (Brasília time)"


def navigation(current: str, published: bool = True) -> str:
    """Navigation bar of a page.

    Args:
        current: File of the page being built, marked as the current one.
        published: Whether the other files are in the same folder; if not, only the source code is linked.

    Returns:
        The ``<nav>`` element.
    """
    links = "".join(
        f'<a href="{file}"{" aria-current=page" if file == current else ""}>{html.escape(label)}</a>'
        for file, label in (PAGES if published else ())
    )
    return f'<nav aria-label="Site"><b>sentinela-editais</b>{links}<a href="{REPOSITORY}">GitHub</a></nav>'
