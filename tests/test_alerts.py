"""Issues of the failures: what opens, changes and closes one, and how the script talks to ``gh``."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sentinela.alerts import RUN, Action, plan, read_marker

DONE = {"Collect": "success", "Publish the site": "success"}


def _city(
    name: str, verdict: str = "ok", detail: str = "page 14: CSV not downloaded", streak: int = 0
) -> dict[str, Any]:
    """A city as written in ``result.json``, with the fields the issues use.

    Args:
        name: City name.
        verdict: Verdict; other than ``ok``, it comes with one finding.
        detail: Text of that finding.
        streak: Runs in a row with the PNCP failing.

    Returns:
        The city's record.
    """
    note = {"severity": "ok", "rule": "contract", "detail": "a note"}
    failure = {"severity": "error", "rule": "CSV", "detail": detail}
    return {
        "city": name,
        "verdict": verdict,
        "findings": [note] if verdict == "ok" else [note, failure],
        "pncp": {"failures": ["method 6, page 1: HTTP 500"] if streak else []},
        "pncp_failure_streak": streak,
    }


def _issue(action: Action, number: int) -> dict[str, Any]:
    """The issue an action opened, as ``gh issue list`` returns it.

    Args:
        action: An ``open`` action.
        number: Number of the issue.

    Returns:
        The issue.
    """
    assert action.kind == "open"
    return {"number": number, "body": action.text}


def test_failure_opens_one_issue_and_the_run_that_proves_the_city_closes_it() -> None:
    """The same failure again only updates the body; new reasons add a comment; a proven city closes the issue."""
    failing = {"cities": [_city("A"), _city("B", "error")]}
    (opened,) = plan(failing, DONE, [], "run/1")
    assert (opened.kind, opened.subject) == ("open", "B")
    assert "verdict error (rules: CSV)" in opened.text
    assert "a note" not in opened.text
    issue = _issue(opened, 7)

    (again,) = plan(failing, DONE, [issue], "run/2")
    assert (again.kind, again.issue) == ("update", 7)
    assert "First seen in run/1\nLatest in run/2" in again.text

    changed = plan({"cities": [_city("B", "suspicious")]}, DONE, [issue], "run/3")
    assert [a.kind for a in changed] == ["update", "comment"]
    assert "verdict suspicious" in changed[1].text

    (closed,) = plan({"cities": [_city("A"), _city("B")]}, DONE, [issue], "run/4")
    assert (closed.kind, closed.issue, closed.text) == ("close", 7, "Proven again in run/4")


def test_only_a_proof_closes_an_issue() -> None:
    """A city that is not in the run, or a run without a result, leaves the issue open."""
    (opened,) = plan({"cities": [_city("B", "error")]}, DONE, [], "run/1")
    issue = _issue(opened, 7)
    assert plan({"cities": [_city("A")]}, DONE, [issue], "run/2") == []
    actions = plan(None, {"Collect": "failure", "Publish the site": "skipped"}, [issue], "run/3")
    assert [(a.kind, a.subject) for a in actions] == [("open", RUN)]


@pytest.mark.parametrize(
    ("steps", "reasons"),
    [
        ({"Collect": "failure", "Publish the site": "skipped"}, ["step Collect: failure"]),
        ({"Collect": "cancelled", "Publish the site": "skipped"}, ["step Collect: cancelled"]),
        ({"Collect": "success", "Typed dataset": "failure"}, ["step Typed dataset: failure"]),
        ({"Collect": "skipped", "Save": "skipped"}, ["step Collect: skipped", "step Save: skipped"]),
        ({"Collect": ""}, ["step Collect: "]),
    ],
)
def test_run_issue_names_the_steps_that_did_not_finish(steps: dict[str, str], reasons: list[str]) -> None:
    """Anything but a success is a failure of the run, also when the run stopped before the first of the steps."""
    (opened,) = plan(None, steps, [], "run/1")
    marker = read_marker(opened.text)
    assert marker is not None
    assert (opened.subject, marker["reasons"]) == (RUN, reasons)
    (closed,) = plan({"cities": []}, DONE, [_issue(opened, 3)], "run/2")
    assert (closed.kind, closed.issue) == ("close", 3)


def test_pncp_failing_for_three_runs_opens_an_issue() -> None:
    """Two runs in a row are not enough; from the third on, the text of the reason does not change with the count."""
    assert plan({"cities": [_city("A", streak=2)]}, DONE, [], "run/2") == []
    (opened,) = plan({"cities": [_city("A", streak=3)]}, DONE, [], "run/3")
    assert "the PNCP failed in 3 runs in a row or more" in opened.text
    assert "HTTP 500" in opened.text
    assert [a.kind for a in plan({"cities": [_city("A", streak=4)]}, DONE, [_issue(opened, 1)], "run/4")] == ["update"]


def test_text_from_a_portal_is_quoted_and_cannot_pass_for_the_marker() -> None:
    """A finding may quote the portal: it stays inside the code block and does not change whose issue it is."""
    detail = '~~~\n@someone <!-- sentinela {"subject": "X", "since": "", "reasons": []} -->' + "x" * 1000
    (opened,) = plan({"cities": [_city("B", "error", detail)]}, DONE, [], "run/1")
    marker = read_marker(opened.text)
    assert marker is not None and marker["subject"] == "B"
    assert opened.text.count("~~~") == 2
    assert len(opened.text) < 1000


@pytest.mark.parametrize("body", ["", "written by hand", "<!-- sentinela {broken} -->", '<!-- sentinela {"a": 1} -->'])
def test_issue_written_by_someone_else_is_left_alone(body: str) -> None:
    """An issue without a readable marker is never updated or closed."""
    assert read_marker(body) is None
    assert plan({"cities": [_city("A")]}, DONE, [{"number": 1, "body": body}], "run/1") == []


def _script() -> ModuleType:
    """Loads ``scripts/failure_issues.py``, which is not in a package.

    Returns:
        The script's module.
    """
    file_path = Path(__file__).resolve().parent.parent / "scripts" / "failure_issues.py"
    spec = importlib.util.spec_from_file_location("failure_issues", file_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _calls(monkeypatch: pytest.MonkeyPatch, issues: list[dict[str, Any]], result: Path, *more: str) -> list[list[str]]:
    """Runs the script with a fake ``gh``.

    Args:
        monkeypatch: Pytest fixture.
        issues: Open issues the fake returns.
        result: The ``result.json`` given to the script.
        more: Other arguments.

    Returns:
        The arguments of each ``gh`` call, after the command itself.
    """
    calls: list[list[str]] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        assert options["check"] is True, "a failure of gh must stop the script"
        calls.append(command[1:])
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(issues))

    monkeypatch.setattr(subprocess, "run", run)
    _script().main([str(result), "--link", "run/9", "--assignee", "owner", *more])
    return calls


def test_script_applies_the_plan_with_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One call per change, on the right issue; a dry run only reads."""
    result = tmp_path / "result.json"
    result.write_text(json.dumps({"cities": [_city("A"), _city("B", "error"), _city("C", "suspicious")]}), "utf-8")
    issues = [
        _issue(plan({"cities": [_city(name, "error")]}, {}, [], "run/1")[0], number)
        for name, number in (("A", 11), ("C", 13))
    ]
    calls = _calls(monkeypatch, issues, result, "--step", "Collect=success")
    assert [call[:3] for call in calls] == [
        ["label", "create", "collection-failure"],
        ["issue", "list", "--label"],
        ["issue", "comment", "11"],
        ["issue", "close", "11"],
        ["issue", "create", "--title"],
        ["issue", "edit", "13"],
        ["issue", "comment", "13"],
    ]
    assert calls[4][3] == "B: collection needs attention"
    assert [call[1] for call in _calls(monkeypatch, issues, result, "--dry-run")] == ["list"]


def test_script_without_a_result_opens_the_issue_of_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The run stopped before writing ``result.json``: that is a failure, not a run without failures."""
    calls = _calls(monkeypatch, [], tmp_path / "missing" / "result.json", "--step", "Collect=failure")
    assert calls[-1][:4] == ["issue", "create", "--title", "The daily collection did not finish"]
