"""What the published pages share."""

from __future__ import annotations

from sentinela.page import run_date


def test_run_date_is_readable_and_never_invented() -> None:
    """The timestamp becomes a date; a text that is not a timestamp comes out as it is."""
    assert run_date("20261221T132843") == "Dec 21, 2026 at 13:28 (Brasília time)"
    assert run_date("latest") == "latest"
