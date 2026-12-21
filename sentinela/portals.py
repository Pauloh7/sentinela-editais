"""The portal software each city runs, and how to collect, read back and verify it.

A city of ``cities.yaml`` names its portal with ``portal:``; without it, it is Instar, the first one supported. The
run, ``reverify``, the panel and the PNCP cross-check are the same for every portal: only these three steps differ.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sentinela.assesi_verification import verify_assesi
from sentinela.collection import Collection, collect_assesi, collect_city, read_stored, read_stored_assesi
from sentinela.models import CityResult
from sentinela.pncp_match import cross_check_by_number, cross_check_purchases
from sentinela.pncp_store import Matcher
from sentinela.verification import verify_city

DEFAULT = "instar"


@dataclass(frozen=True)
class Portal:
    """How one portal software is collected, read back from the stored files, verified and matched to the PNCP."""

    collect: Callable[[str, Path], Collection]
    read_stored: Callable[[Path, str], Collection]
    verify: Callable[[str, str, Collection, list[str] | None, int | None], CityResult]
    match: Matcher
    """How the PNCP purchases are matched to the notices, which depends on the numbers the portal shows."""
    detail_path: str
    """Path of a notice's page, with ``{id}``, in the format of the listing's detail link."""


def _verify_instar(
    city: str, host: str, collection: Collection, previous_structure: list[str] | None, previous_total: int | None
) -> CityResult:
    """Verify an Instar city: pages, the CSV of each page, and the collection findings.

    Args:
        city: Name of the city.
        host: Base URL of the portal.
        collection: What the collection produced.
        previous_structure: Structure from the previous run, if any.
        previous_total: Total reported in the previous run, if any.

    Returns:
        The city result.
    """
    return verify_city(
        city,
        host,
        collection.pages,
        collection.csvs,
        previous_structure=previous_structure,
        previous_total=previous_total,
        collection_findings=collection.findings,
    )


def _verify_assesi(
    city: str, host: str, collection: Collection, previous_structure: list[str] | None, previous_total: int | None
) -> CityResult:
    """Verify an Assesi city: pages, the JSON export, and the collection findings.

    Args:
        city: Name of the city.
        host: Base URL of the site.
        collection: What the collection produced.
        previous_structure: Structure from the previous run, if any.
        previous_total: Total reported in the previous run, if any.

    Returns:
        The city result.
    """
    return verify_assesi(
        city,
        host,
        collection.pages,
        collection.export,
        previous_structure=previous_structure,
        previous_total=previous_total,
        collection_findings=collection.findings,
    )


PORTALS: dict[str, Portal] = {
    "instar": Portal(
        lambda host, folder: collect_city(host, folder),
        read_stored,
        _verify_instar,
        cross_check_purchases,
        "/portal/editais/0/1/{id}/",
    ),
    "assesi": Portal(
        lambda host, folder: collect_assesi(host, folder),
        read_stored_assesi,
        _verify_assesi,
        cross_check_by_number,
        "/licitacaolista?id={id}",
    ),
}
"""Supported portals by the name used in ``cities.yaml``."""


def portal_of(city: dict[str, Any]) -> str:
    """The portal software of a city.

    Args:
        city: A city of ``cities.yaml``, or its block in ``result.json``.

    Returns:
        Its name in ``PORTALS``.

    Raises:
        ValueError: If the name is not a supported portal.
    """
    name = str(city.get("portal") or DEFAULT)
    if name not in PORTALS:
        raise ValueError(f"{city.get('name') or city.get('city')}: unknown portal {name!r}, known: {sorted(PORTALS)}")
    return name


def url_template(city: dict[str, Any]) -> str:
    """Address of the notices of a city, with ``{id}`` in the place of the notice id.

    Args:
        city: A city of ``cities.yaml``, or its block in ``result.json``.

    Returns:
        E.g. ``https://www.andradina.sp.gov.br/portal/editais/0/1/{id}/``.
    """
    return str(city["host"]) + PORTALS[portal_of(city)].detail_path


def notice_url(city: dict[str, Any], portal_id: int) -> str:
    """Address of a notice's page on the portal.

    Args:
        city: A city of ``cities.yaml``, or its block in ``result.json``.
        portal_id: Notice id.

    Returns:
        The URL, e.g. ``https://www.andradina.sp.gov.br/portal/editais/0/1/1692/``.
    """
    return url_template(city).replace("{id}", str(portal_id))
