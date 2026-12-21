"""Summary for GitHub Actions and when the run turns red."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sentinela import pncp_store


def _script() -> ModuleType:
    """Loads ``scripts/check_verdicts.py``, which is not in a package.

    Returns:
        The script's module.
    """
    file_path = Path(__file__).resolve().parent.parent / "scripts" / "check_verdicts.py"
    spec = importlib.util.spec_from_file_location("check_verdicts", file_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _city(name: str, verdict: str = "ok", pncp_failures: list[str] | None = None, streak: int = 0) -> dict[str, Any]:
    """A city as written in ``result.json``.

    Args:
        name: City name.
        verdict: Verdict of the collection.
        pncp_failures: PNCP failures (empty = it worked).
        streak: Runs in a row with the PNCP failing.

    Returns:
        The city's record.
    """
    return {
        "city": name,
        "verdict": verdict,
        "reported_total": 2,
        "extracted_count": 2,
        "findings": [],
        "pncp": {
            "window": ["2026-10-21", "2026-12-20"],
            "purchases": 0,
            "matched": [],
            "loosely_matched": [],
            "process_only": [],
            "keyless": [],
            "missing": [],
            "missing_competitive": 0,
            "failures": pncp_failures or [],
        },
        "pncp_queries": {"requests": 20, "retries": {"429": 1}, "seconds": 50.4},
        "pncp_failure_streak": streak,
        "changes": {
            "compared": True,
            "since": "e1",
            "reason": None,
            "new": [{}],
            "changed": [],
            "updated": [],
            "removed": [],
        },
    }


def _run_command(tmp_path: Path, cities: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    """Runs the script on a test ``result.json``.

    Args:
        tmp_path: Temporary folder.
        cities: Cities of the result.
        monkeypatch: Pytest fixture.

    Returns:
        The exit code and the summary written for Actions.
    """
    result = tmp_path / "result.json"
    result.write_text(json.dumps({"run": "e2", "pncp_window": "a", "cities": cities}), encoding="utf-8")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with pytest.raises(SystemExit) as output:
        _script().main(result)
    return int(output.value.code or 0), summary.read_text(encoding="utf-8")


def test_all_fine_exits_0_and_writes_the_table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without errors, the script exits with 0 and the summary has the PNCP cost and the changes."""
    code, summary = _run_command(tmp_path, [_city("A")], monkeypatch)
    assert code == 0
    assert "| A | ok | 2 | 2 | purchases: 0 |" in summary
    assert "20 requests in 50 s, retries: 429: 1" in summary
    assert "1 new, 0 changed, 0 removed (since e1)" in summary


def test_failing_pncp_becomes_error_only_from_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The PNCP failing 2 times in a row is a warning; on the 3rd the run turns red."""
    failure = ["method 1, page 1: HTTP 503"]
    code, summary = _run_command(tmp_path, [_city("A", pncp_failures=failure, streak=2)], monkeypatch)
    assert code == 0
    assert "(2 runs in a row)" in summary
    code, _ = _run_command(tmp_path, [_city("A", pncp_failures=failure, streak=3)], monkeypatch)
    assert code == 1


def test_bad_verdict_exits_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A city with ``error`` turns the run red, as before."""
    code, _ = _run_command(tmp_path, [_city("A"), _city("B", verdict="error")], monkeypatch)
    assert code == 1


@pytest.mark.parametrize(
    ("failures", "queried", "previous_count", "expected"),
    [([], True, 2, 0), (["x"], True, 2, 3), (["x"], True, 0, 1), ([], False, 2, 2)],
)
def test_failure_streak(failures: list[str], queried: bool, previous_count: int, expected: int) -> None:
    """A failure adds 1, a success resets to zero, and a run without the PNCP keeps the count."""
    cross_check = {"failures": failures} if queried else None
    assert pncp_store.failure_streak(cross_check, queried, previous_count) == expected
