"""Static HTML page with the health of each city in a run."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

from sentinela.changes import summary as changes_summary
from sentinela.page import STYLE, navigation, run_date
from sentinela.pncp import COMPETITIVE_PREFIXES

SEVERITY_LABEL = {"ok": "note", "suspicious": "suspicious", "error": "error"}
"""Word shown before each finding, by its severity."""

ITEMS_PER_LIST = 30
"""Notices shown in each list of changes; the rest appear only in the count and in ``result.json``."""

VERDICTS = {
    "ok": ("ok", "✓", "ok"),
    "confirmed_empty": ("empty", "○", "confirmed empty"),
    "suspicious": ("warn", "!", "suspicious"),
    "error": ("bad", "✕", "error"),
}
"""Class, mark and label of each verdict: the mark says it without the color."""

APPROVED = ("ok", "confirmed_empty")
"""Verdicts of a collection that passed every check."""

STYLE_PANEL = """
.strip { display: flex; gap: 3px; margin: 1.5rem 0 .5rem; }
.strip a { flex: 1; height: 2.75rem; border-radius: 3px; background: #7fd8cf; }
.strip a:hover { background: #fff; }
.strip .empty { background: none; border: 2px solid #7fd8cf; }
.strip .warn { background: #ffc46b; }
.strip .bad { background: #ff8a80; }
.figures { display: grid; grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr)); gap: 1.25rem 2.5rem;
  margin: 1.75rem 0 0; }
.figures div { border-top: 1px solid #ffffff59; padding-top: .6rem; }
.figures dt { color: #d7e8e8; font-size: .95rem; }
.figures dd { margin: 0; font-size: 2rem; font-weight: 650; line-height: 1.2; letter-spacing: -.01em; }
.v { display: inline-block; padding: .1rem .6rem; border: 1px solid var(--rule); border-radius: 99px;
  font-size: .85rem; white-space: nowrap; }
.v.ok, .v.empty { color: var(--found); }
.v.warn, .v.bad { color: #fff; background: #a33a00; border-color: #a33a00; }
.v.bad { background: #b3261e; border-color: #b3261e; }
.bar { display: flex; gap: 2px; height: 8px; margin: .45rem 0; border-radius: 99px; overflow: hidden; }
.bar i, .key i { background: var(--other); }
.bar .f, .key .f { background: var(--found); }
.bar .m, .key .m { background: var(--miss); }
.key { display: flex; flex-wrap: wrap; gap: .3rem 1.25rem; }
.key i { display: inline-block; width: .7rem; height: .7rem; margin-right: .4rem; border-radius: 2px; }
details { margin: .35rem 0; }
summary { cursor: pointer; padding: .2rem 0; }
td summary { color: var(--link); font-size: .9rem; }
.changes > details, .changes > p { margin: 0; padding: .6rem .9rem; border-bottom: 1px solid var(--rule); }
.changes { border-top: 1px solid var(--rule); }
ul { margin: .3rem 0; padding-left: 1.2rem; font-size: .9rem; }
tr:target { background: var(--panel); }
@media (min-width: 761px) { td.p { width: 38%; } td.f { width: 22%; } }
@media (max-width: 760px) { .strip { flex-wrap: wrap; } .strip a { flex: 0 0 calc(10% - 3px); } }
"""
"""Styles only the panel uses."""


def _cell(value: Any) -> str:
    """Escapes a value for a table cell.

    Args:
        value: Any value; ``None`` becomes an em dash.

    Returns:
        Escaped HTML.
    """
    return "—" if value is None else html.escape(str(value))


def _number(pair: list[int] | None) -> str:
    """Formats a (number, year) pair of the cross-check.

    Args:
        pair: ``[number, year]`` as saved in the JSON, or ``None``.

    Returns:
        Escaped ``number/year``, or an em dash.
    """
    return "—" if not pair else _cell(f"{pair[0]}/{pair[1]}")


def _loose(matched: list[list[Any]]) -> list[tuple[int, str]]:
    """Counts the purchases matched without the strong key, by pattern.

    Args:
        matched: Items ``[control_number, portal_id, pattern]``.

    Returns:
        (quantity, description) pairs, one per pattern present.
    """
    count = Counter(item[2] for item in matched)
    return [(quantity, f"matched by a looser key ({pattern})") for pattern, quantity in sorted(count.items())]


def cross_check_summary(cross_check: dict[str, Any]) -> list[str]:
    """Describes each group of the cross-check with the PNCP; the numbers add up to the total of purchases.

    Args:
        cross_check: The ``pncp`` block of a city's result.

    Returns:
        Short phrases in the form ``group: quantity``, one per non-empty group, starting with the total.
    """
    missing = len(cross_check["missing"])
    competitive = cross_check["missing_competitive"]
    groups = [
        (len(cross_check["matched"]), f"matched by {cross_check.get('key') or 'number and process'}"),
        *_loose(cross_check.get("loosely_matched", [])),
        (len(cross_check["process_only"]), "same process, another number on the portal"),
        (len(cross_check["keyless"]), "no key to match"),
        (competitive, "not found, competitive (pregão, concorrência…)"),
        (missing - competitive, "not found, direct awards (dispensa, inexigibilidade…)"),
    ]
    return [f"purchases: {cross_check['purchases']}"] + [f"{text}: {quantity}" for quantity, text in groups if quantity]


def source_systems(purchases: list[dict[str, Any]]) -> str:
    """Counts the systems that sent the purchases to the PNCP, from most to least frequent.

    When the competitive procurements are not on the portal, the source system tells where the city hall publishes
    them.

    Args:
        purchases: Purchases of the result's ``pncp`` block.

    Returns:
        ``"System A (3), System B (1)"``; purchases without a system (older results) count as "not reported".
    """
    count = Counter(c.get("system") or "not reported" for c in purchases)
    ranked = sorted(count.items(), key=lambda i: (-i[1], i[0]))
    return ", ".join(f"{system} ({quantity})" for system, quantity in ranked)


def pncp_status(cross_check: dict[str, Any] | None, queried: bool) -> str:
    """Sums up in one line a city's cross-check with the PNCP.

    One failed query is enough for the summary to say "failed": with any failure the purchase count is incomplete
    and is not shown, so that zero purchases is never read as "the PNCP has nothing".

    Args:
        cross_check: The ``pncp`` block of the city's result, or ``None`` when the PNCP was not queried for it.
        queried: Whether the run queried the PNCP (``False`` when the collection ran with ``--no-pncp``).

    Returns:
        The summary: not queried (and why), failed (with the number of queries) or the cross-check groups.
    """
    if not queried:
        return "not queried (collected with --no-pncp)"
    if cross_check is None:
        return "not queried (no CNPJ)"
    failures = len(cross_check["failures"])
    if failures:
        return f"failed ({failures} quer{'ies' if failures > 1 else 'y'})"
    return "; ".join(cross_check_summary(cross_check))


DETAIL_PATHS = {"instar": "/portal/editais/0/1/{id}/", "assesi": "/licitacaolista?id={id}"}
"""Path of a notice's page on each portal, in the format of the listing's detail link."""


def notice_url(host: str, portal_id: int, portal: str = "instar") -> str:
    """Address of a notice's page on the portal.

    Args:
        host: Base URL of the portal.
        portal_id: Notice id.
        portal: Portal software (``portal`` in ``cities.yaml``).

    Returns:
        The URL, e.g. ``https://www.andradina.sp.gov.br/portal/editais/0/1/1692/``.
    """
    return host + DETAIL_PATHS[portal].format(id=portal_id)


def _short_notice(host: str, notice: dict[str, Any], with_link: bool, portal: str = "instar") -> str:
    """A notice of the changes in one line: procurement method and number (with link), status and subject.

    Args:
        host: Base URL of the portal.
        notice: Compact notice of the changes.
        with_link: Whether the number links to the notice's page (not for removed notices).
        portal: Portal software of the city.

    Returns:
        The ``<li>`` item in HTML.
    """
    label = _cell(f"{notice.get('method') or 'Notice'} {notice.get('number') or notice['title']}")
    if with_link:
        label = f"<a href='{_cell(notice_url(host, notice['portal_id'], portal))}'>{label}</a>"
    status = f" ({_cell(notice['status'])})" if notice.get("status") else ""
    return f"<li>{label}{status}: {_cell(notice.get('description') or notice.get('title'))}</li>"


def _list(title: str, items: list[str]) -> str:
    """A list of changes with at most ``ITEMS_PER_LIST`` items.

    Args:
        title: Name of the list.
        items: ``<li>`` items, already built.

    Returns:
        The list's HTML, or an empty string if there are no items.
    """
    if not items:
        return ""
    rest = len(items) - ITEMS_PER_LIST
    more = f"<li>and {rest} more, in result.json</li>" if rest > 0 else ""
    return f"<p><b>{_cell(title)}</b></p><ul>{''.join(items[:ITEMS_PER_LIST])}{more}</ul>"


def changes_section(run: dict[str, Any]) -> str:
    """Panel section with what changed in each city since its last approved collection.

    The cities compared with no difference at all share one line at the end, which opens to list them. A city that was
    not compared keeps its own line, with the reason.

    Args:
        run: Content of ``result.json``.

    Returns:
        The section's HTML, or an empty string if the run predates the changes.
    """
    blocks: list[str] = []
    unchanged: list[str] = []
    for city in run["cities"]:
        changes = city.get("changes")
        if changes is None:
            continue
        host, portal = city["host"], city.get("portal", "instar")
        body = "".join(
            [
                _list("New", [_short_notice(host, e, True, portal) for e in changes["new"]]),
                _list(
                    "Changed",
                    [
                        f"<li><a href='{_cell(notice_url(host, a['portal_id'], portal))}'>{_cell(a['title'])}</a>: "
                        + "; ".join(
                            f"{_cell(m['field_name'])}: {_cell(m['before'])} → {_cell(m['after'])}"
                            for m in a["field_changes"]
                        )
                        + "</li>"
                        for a in changes["changed"]
                    ],
                ),
                _list("Removed from the portal", [_short_notice(host, e, False) for e in changes["removed"]]),
            ]
        )
        header = f"<b>{_cell(city['city'])}</b>: {_cell(changes_summary(changes))}"
        if changes["compared"] and not body and not changes["updated"]:
            unchanged.append(f"<li>{header}</li>")
            continue
        blocks.append(f"<details><summary>{header}</summary>{body}</details>" if body else f"<p>{header}</p>")
    if unchanged:
        count = f"{len(unchanged)} {'city' if len(unchanged) == 1 else 'cities'} with no change"
        blocks.append(f"<details><summary>{count}</summary><ul>{''.join(unchanged)}</ul></details>")
    if not blocks:
        return ""
    return f"<h2>Changes since the last approved collection</h2><div class='changes'>{''.join(blocks)}</div>"


def _purchase_groups(cross_check: dict[str, Any]) -> list[tuple[str, str, int]]:
    """Splits the purchases of a cross-check into the parts of the bar.

    Args:
        cross_check: The ``pncp`` block of a city, without failures.

    Returns:
        (class, label, quantity) of each part; the quantities add up to the purchases.
    """
    missing, competitive = len(cross_check["missing"]), cross_check["missing_competitive"]
    found = sum(len(cross_check.get(group, [])) for group in ("matched", "loosely_matched", "process_only"))
    return [
        ("f", "on the portal", found),
        ("m", "competitive, not found", competitive),
        ("d", "direct award, not found", missing - competitive),
        ("k", "no key to match", len(cross_check["keyless"])),
    ]


def _bar(cross_check: dict[str, Any]) -> str:
    """Bar with the share of the purchases found on the portal, and the counts in words.

    Args:
        cross_check: The ``pncp`` block of a city, without failures.

    Returns:
        The HTML, or an empty string if there are no purchases.
    """
    if not cross_check["purchases"]:
        return ""
    groups = [group for group in _purchase_groups(cross_check) if group[2]]
    parts = "".join(
        f"<i class='{name}' style='flex:{count}' title='{label}: {count}'></i>" for name, label, count in groups
    )
    words = " · ".join(f"{count} {label}" for _, label, count in groups)
    return f"<div class='bar' aria-hidden='true'>{parts}</div>{words}"


def _pncp_cell(cross_check: dict[str, Any] | None, queried: bool) -> str:
    """The PNCP cell of a city: the bar, and the groups and purchases not found behind a click.

    Args:
        cross_check: The ``pncp`` block of the city's result, or ``None``.
        queried: Whether the run queried the PNCP.

    Returns:
        The cell's HTML; without a complete cross-check, only the reason.
    """
    status = pncp_status(cross_check, queried)
    if not queried or cross_check is None or cross_check["failures"]:
        return _cell(status)
    if not cross_check["purchases"]:
        return "no purchases in the window"
    detail = f"<ul>{''.join(f'<li>{_cell(group)}</li>' for group in cross_check_summary(cross_check))}</ul>"
    not_found = [c for c in cross_check["missing"] if c["method"].startswith(COMPETITIVE_PREFIXES)]
    if not_found:
        items = "".join(
            f"<li>{_cell(c['method'])} {_number(c['number'])}, "
            f"process {_cell(c.get('process_text') or _number(c['process']))}, "
            f"published on {_cell(c['published_on'][:10])}: {_cell(c['subject'][:90])}</li>"
            for c in not_found
        )
        detail += f"Not found, competitive, sent to the PNCP by: {_cell(source_systems(not_found))}<ul>{items}</ul>"
    return f"{_bar(cross_check)}<details><summary>How they were matched</summary>{detail}</details>"


def _findings_cell(findings: list[dict[str, Any]]) -> str:
    """The findings of a city: open when there is a problem, behind a click when they are only notes.

    Args:
        findings: The ``findings`` of the city's result.

    Returns:
        The cell's HTML.
    """
    if not findings:
        return "none"
    items = "".join(
        f"<li><b>{_cell(SEVERITY_LABEL.get(a['severity'], a['severity']))}</b> "
        f"[{_cell(a['rule'])}] {_cell(a['detail'])}</li>"
        for a in findings
    )
    is_open = " open" if any(a["severity"] != "ok" for a in findings) else ""
    count = f"{len(findings)} {'finding' if is_open else 'note'}{'s' if len(findings) > 1 else ''}"
    return f"<details{is_open}><summary>{count}</summary><ul>{items}</ul></details>"


def _city_row(position: int, city: dict[str, Any], queried: bool) -> str:
    """A city's row of the table.

    Args:
        position: Position of the city in the run, used in the row's id.
        city: The city's block of ``result.json``.
        queried: Whether the run queried the PNCP.

    Returns:
        The ``<tr>`` element.
    """
    name, mark, label = VERDICTS.get(city["verdict"], ("warn", "?", city["verdict"]))
    state = f" <span class='note'>{_cell(city['state'])}</span>" if city.get("state") else ""
    return (
        f"<tr id='city-{position}'>"
        f"<td><b>{_cell(city['city'])}</b>{state}</td>"
        f"<td><span class='v {name}'>{mark} {_cell(label)}</span></td>"
        f"<td class='n' data-l='On the portal'>{_cell(city['reported_total'])}</td>"
        f"<td class='n' data-l='Extracted'>{_cell(city['extracted_count'])}</td>"
        f"<td class='n' data-l='Pages'>{_cell(city['page_count'])}</td>"
        f"<td class='p' data-l='PNCP'>{_pncp_cell(city.get('pncp'), queried)}</td>"
        f"<td class='f' data-l='Findings'>{_findings_cell(city['findings'])}</td>"
        "</tr>"
    )


def _figures(run: dict[str, Any]) -> str:
    """The totals of the run, in large figures.

    A PNCP figure needs every query to have worked: with a failure in any city the sum would be incomplete, so it is
    left out.

    Args:
        run: Content of ``result.json``.

    Returns:
        The ``<dl>`` element.
    """
    cities = run["cities"]
    figures = [(f"{sum(c['extracted_count'] or 0 for c in cities):,}", "notices extracted")]
    checks = [c["pncp"] for c in cities if c.get("pncp")]
    if checks and not any(check["failures"] for check in checks):
        found = sum(_purchase_groups(check)[0][2] for check in checks)
        figures.append(
            (f"{found:,}", f"of {sum(c['purchases'] for c in checks):,} PNCP purchases found on the portals")
        )
        figures.append((f"{sum(c['missing_competitive'] for c in checks):,}", "competitive purchases not found"))
    compared = [c["changes"] for c in cities if c.get("changes") and c["changes"]["compared"]]
    if compared:
        new, changed, removed = (sum(len(c[key]) for c in compared) for key in ("new", "changed", "removed"))
        figures.append((f"{new:,}", f"new, {changed:,} changed and {removed:,} removed since the last collection"))
    return f"<dl class='figures'>{''.join(f'<div><dd>{n}</dd><dt>{text}</dt></div>' for n, text in figures)}</dl>"


def _headline(cities: list[dict[str, Any]]) -> str:
    """How many cities passed every check, in one sentence.

    Args:
        cities: The cities of ``result.json``.

    Returns:
        The sentence.
    """
    approved = sum(1 for city in cities if city["verdict"] in APPROVED)
    count = f"{approved} of {len(cities)}" if approved < len(cities) or approved == 1 else f"All {approved}"
    return f"{count} {'city' if len(cities) == 1 else 'cities'} passed every check"


def build_panel(run: dict[str, Any], with_list: bool = False) -> str:
    """Builds the panel's HTML from the ``result.json`` of a run.

    Args:
        run: Content of ``result.json``.
        with_list: Whether the panel links to the other files of the published site (the notice list, the CSV, the
            Parquet file and the feed), which are in the same folder there.

    Returns:
        The full HTML document.
    """
    cities = run["cities"]
    queried = run.get("pncp_window") is not None
    feed = "<link rel='alternate' type='application/atom+xml' title='Changes' href='feed.xml'>" if with_list else ""
    strip = "".join(
        f"<a href='#city-{i}' class='{VERDICTS.get(c['verdict'], ('warn', '', ''))[0]}' "
        f"title='{_cell(c['city'])}: {_cell(c['verdict'])}' aria-label='{_cell(c['city'])}: {_cell(c['verdict'])}'></a>"
        for i, c in enumerate(cities)
    )
    key = (
        "<p class='key note'><span><i class='f'></i>on the portal</span><span><i class='m'></i>competitive, not found"
        "</span><span><i></i>direct award, not found, or no key to match</span></p>"
    )
    window = f"PNCP purchases published from {_cell(run['pncp_window'])}." if queried else "The PNCP was not queried."
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sentinela-editais: run {_cell(run["run"])}</title>{feed}
<style>{STYLE}{STYLE_PANEL}</style></head><body>
<header class="band">
{navigation("index.html", with_list)}
<h1>{_headline(cities)}</h1>
<p>Procurement notices of Brazilian city halls, collected on {_cell(run_date(run["run"]))} and checked against the
portal's own export and the national procurement portal (PNCP).</p>
<div class="strip">{strip}</div>
<p>One block per city: click it to see the city. An outlined block is a portal that lists no notice, and says so.</p>
{_figures(run)}
</header>
<main>
{changes_section(run)}
<h2>City by city</h2>
<p class="note">Run {_cell(run["run"])}. {window}</p>
{key if queried else ""}
<table>
<thead><tr><th>City</th><th>Verdict</th><th class="n">On the portal</th><th class="n">Extracted</th>
<th class="n">Pages</th><th>PNCP</th><th>Findings</th></tr></thead>
<tbody>
{"".join(_city_row(i, city, queried) for i, city in enumerate(cities))}
</tbody></table>
</main>
</body></html>
"""
