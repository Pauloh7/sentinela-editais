"""Static HTML page with the health of each city in a run."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

from sentinela.changes import summary as changes_summary
from sentinela.pncp import COMPETITIVE_PREFIXES

SEVERITY_LABEL = {"ok": "note", "suspicious": "suspicious", "error": "error"}
"""Word shown before each finding, by its severity."""

ITEMS_PER_LIST = 30
"""Notices shown in each list of changes; the rest appear only in the count and in ``result.json``."""

COLORS = {
    "ok": "#1f7a3a",
    "confirmed_empty": "#4a6fa5",
    "suspicious": "#b26b00",
    "error": "#b3261e",
}
"""Badge color of each verdict."""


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
    """Counts the purchases matched with a process lacking the year, by pattern.

    Args:
        matched: Items ``[control_number, portal_id, pattern]``.

    Returns:
        (quantity, description) pairs, one per pattern present.
    """
    count = Counter(item[2] for item in matched)
    return [
        (quantity, f"matched with process lacking the year ({pattern})") for pattern, quantity in sorted(count.items())
    ]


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
    return "<h2>Changes since the last approved collection</h2>" + "".join(blocks) + "<h2>Collection health</h2>"


def build_panel(run: dict[str, Any], with_list: bool = False) -> str:
    """Builds the panel's HTML from the ``result.json`` of a run.

    Args:
        run: Content of ``result.json``.
        with_list: Whether the panel links to the notice list (``notices.html``, in the same folder) and the feed,
            as on the published page.

    Returns:
        The full HTML document.
    """
    lines: list[str] = []
    links = (
        " <a href='notices.html'>List of all notices</a> · <a href='feed.xml'>Subscribe to the changes (Atom)</a>."
        if with_list
        else ""
    )
    feed_link = (
        "<link rel='alternate' type='application/atom+xml' title='Changes' href='feed.xml'>" if with_list else ""
    )
    queried = run.get("pncp_window") is not None
    for city in run["cities"]:
        color = COLORS.get(city["verdict"], "#555")
        cross_check = city.get("pncp")
        pncp = _cell(pncp_status(cross_check, queried))
        if queried and cross_check is not None and not cross_check["failures"]:
            not_found = [c for c in cross_check["missing"] if c["method"].startswith(COMPETITIVE_PREFIXES)]
            if not_found:
                items = "".join(
                    f"<li>{_cell(c['method'])} {_number(c['number'])}, "
                    f"process {_cell(c.get('process_text') or _number(c['process']))}, "
                    f"published on {_cell(c['published_on'][:10])}: {_cell(c['subject'][:90])}</li>"
                    for c in not_found
                )
                pncp += (
                    f"<br>Not found, competitive, sent to the PNCP by: {_cell(source_systems(not_found))}"
                    f"<ul>{items}</ul>"
                )
        findings = "".join(
            f"<li><b>{_cell(SEVERITY_LABEL.get(a['severity'], a['severity']))}</b> "
            f"[{_cell(a['rule'])}] {_cell(a['detail'])}</li>"
            for a in city["findings"]
        )
        lines.append(
            "<tr>"
            f"<td>{_cell(city['city'])}</td>"
            f"<td><span class='v' style='background:{color}'>{_cell(city['verdict'])}</span></td>"
            f"<td class='n'>{_cell(city['reported_total'])}</td>"
            f"<td class='n'>{_cell(city['extracted_count'])}</td>"
            f"<td class='n'>{_cell(city['page_count'])}</td>"
            f"<td>{pncp}</td>"
            f"<td><ul>{findings or '<li>none</li>'}</ul></td>"
            "</tr>"
        )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>sentinela-editais: run {_cell(run["run"])}</title>{feed_link}
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #ddd; padding: .5rem; vertical-align: top; text-align: left; }}
td.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
.v {{ color: #fff; padding: .15rem .5rem; border-radius: .3rem; font-size: .85rem; }}
ul {{ margin: 0; padding-left: 1.1rem; font-size: .85rem; }}
details {{ margin: .4rem 0; }}
summary {{ cursor: pointer; }}
</style></head><body>
<h1>sentinela-editais</h1>
<p>Run {_cell(run["run"])}. PNCP window: {_cell(run.get("pncp_window"))}.{links}</p>
{changes_section(run)}
<table>
<thead><tr><th>City</th><th>Verdict</th><th>Total on the portal</th><th>Extracted</th>
<th>Pages</th><th>PNCP</th><th>Findings</th></tr></thead>
<tbody>
{"".join(lines)}
</tbody></table>
</body></html>
"""
