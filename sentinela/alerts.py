"""Which failures of a run need someone, and what to do with the GitHub issue of each one.

One issue per city, and one for the run itself. It is opened when the failure shows up, gets a comment only when the
reasons change, and is closed only by a run that proves the city again: a city missing from the run proves nothing, so
its issue stays open. This module only decides; ``scripts/failure_issues.py`` applies the decisions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

PASSING = ("ok", "confirmed_empty")
"""Verdicts that prove the collection of a city."""
PNCP_FAILURE_LIMIT = 3
"""Runs in a row with the PNCP failing on a city from which the failure needs someone."""
RUN = "the run"
"""Subject of the issue about the run itself; the others have the name of the city."""
DETAIL_LIMIT = 300
"""Characters of each finding that go into the issue."""
DETAILS = 10
"""Findings listed in the issue."""
_MARKER = re.compile(r"<!-- sentinela (\{.*\}) -->")
"""Where the issue keeps its subject, the run it was opened by and the reasons, for the next run to read."""


@dataclass
class Problem:
    """What is wrong with a city, or with the run."""

    reasons: list[str]
    """Short and stable: a change here is news and becomes a comment."""
    details: list[str] = field(default_factory=list)
    """Findings of this run, which may quote the portal and change on every run."""


@dataclass
class Action:
    """One change to the issues: ``open``, ``update`` (body only), ``comment`` or ``close``."""

    kind: str
    subject: str
    text: str
    """Body of the issue in ``open`` and ``update``; text of the comment in ``comment`` and ``close``."""
    issue: int | None = None
    """Number of the issue; ``None`` in ``open``."""


def city_problem(city: dict[str, Any]) -> Problem | None:
    """What in a city needs someone: a verdict that proves nothing, or the PNCP failing for several runs.

    Args:
        city: The city's block in ``result.json``.

    Returns:
        The problem, or ``None`` if the city is proven and its PNCP query is not stalled.
    """
    reasons: list[str] = []
    details: list[str] = []
    if city["verdict"] not in PASSING:
        findings = [f for f in city["findings"] if f["severity"] != "ok"]
        rules = ", ".join(sorted({f["rule"] for f in findings})) or "none"
        reasons.append(f"verdict {city['verdict']} (rules: {rules})")
        details += [f"{f['severity']}, {f['rule']}: {f['detail']}" for f in findings]
    streak = city.get("pncp_failure_streak") or 0
    if streak >= PNCP_FAILURE_LIMIT:
        reasons.append(f"the PNCP failed in {PNCP_FAILURE_LIMIT} runs in a row or more")
        details += [f"PNCP: {failure}" for failure in (city.get("pncp") or {}).get("failures", [])]
    return Problem(reasons, details) if reasons else None


def run_problem(steps: dict[str, str]) -> Problem | None:
    """What in the run itself needs someone: a step that failed, was cancelled by the time limit or did not run.

    The steps after a failed one are skipped, so a skipped step is only a reason when none of the others failed: then
    what failed came before all of them, such as the installation.

    Args:
        steps: Step → its outcome in GitHub Actions (``success``, ``failure``, ``cancelled`` or ``skipped``).

    Returns:
        The problem, or ``None`` if every step succeeded.
    """
    unfinished = {name: outcome for name, outcome in steps.items() if outcome != "success"}
    failed = {name: outcome for name, outcome in unfinished.items() if outcome != "skipped"}
    reasons = [f"step {name}: {outcome}" for name, outcome in (failed or unfinished).items()]
    return Problem(reasons) if reasons else None


def _quote(details: list[str]) -> str:
    """Lists the findings in a code block, where text copied from a portal is neither markup nor a mention.

    Args:
        details: The findings.

    Returns:
        The Markdown, empty if there is no finding.
    """
    if not details:
        return ""
    lines = [" ".join(d.replace("~", "-").split())[:DETAIL_LIMIT] for d in details[:DETAILS]]
    if len(details) > DETAILS:
        lines.append(f"... and {len(details) - DETAILS} more")
    return "\n~~~\n" + "\n".join(lines) + "\n~~~\n"


def issue_body(subject: str, problem: Problem, since: str, link: str) -> str:
    """Writes the body of an issue.

    Args:
        subject: City, or ``RUN``.
        problem: What is wrong.
        since: Address of the run that opened the issue.
        link: Address of the latest run that failed.

    Returns:
        The Markdown, with the marker the next run reads.
    """
    marker = json.dumps({"subject": subject, "since": since, "reasons": problem.reasons}, ensure_ascii=False)
    reasons = "\n".join(f"- {reason}" for reason in problem.reasons)
    return (
        f"{reasons}\n{_quote(problem.details)}\nFirst seen in {since}\nLatest in {link}\n\n"
        f"The next run that proves it again closes this issue.\n\n<!-- sentinela {marker} -->\n"
    )


def read_marker(body: str) -> dict[str, Any] | None:
    """Reads back what ``issue_body`` left at the end of an issue; a marker before it may be text of a portal.

    Args:
        body: Body of the issue.

    Returns:
        ``subject``, ``since`` and ``reasons``, or ``None`` if the issue was not written by this module.
    """
    found = _MARKER.findall(body)
    if not found:
        return None
    try:
        marker: dict[str, Any] = json.loads(found[-1])
    except ValueError:
        return None
    return marker if {"subject", "since", "reasons"} <= marker.keys() else None


def plan(
    run: dict[str, Any] | None, steps: dict[str, str], open_issues: list[dict[str, Any]], link: str
) -> list[Action]:
    """Decides what to do with the issues after a run.

    Args:
        run: Contents of ``result.json``, or ``None`` if the run did not get to write it.
        steps: Step → its outcome in GitHub Actions.
        open_issues: Open issues, with ``number`` and ``body``.
        link: Address of the run.

    Returns:
        The actions, in order.
    """
    current: dict[str, Problem | None] = {c["city"]: city_problem(c) for c in run["cities"]} if run else {}
    if steps:
        current[RUN] = run_problem(steps)
    known: dict[str, tuple[int, dict[str, Any]]] = {}
    for issue in open_issues:
        if marker := read_marker(issue["body"]):
            known[marker["subject"]] = (issue["number"], marker)
    actions: list[Action] = []
    for subject, problem in current.items():
        if subject not in known:
            if problem:
                actions.append(Action("open", subject, issue_body(subject, problem, link, link)))
            continue
        number, marker = known[subject]
        if problem is None:
            actions.append(Action("close", subject, f"Proven again in {link}", number))
        else:
            actions.append(Action("update", subject, issue_body(subject, problem, marker["since"], link), number))
            if problem.reasons != marker["reasons"]:
                changed = "\n".join(f"- {reason}" for reason in problem.reasons)
                actions.append(Action("comment", subject, f"The reasons changed in {link}\n\n{changed}", number))
    return actions
