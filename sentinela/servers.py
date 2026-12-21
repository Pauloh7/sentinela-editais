"""Grouping of the portals by server, so that two portals on the same machine are never collected at the same time."""

from __future__ import annotations

import socket
from typing import Any
from urllib.parse import urlparse


def host_name(host: str) -> str:
    """Name of the portal, in lowercase and without ``www.``.

    Args:
        host: Base URL of the portal.

    Returns:
        The name, e.g. ``andradina.sp.gov.br``.
    """
    return urlparse(host).netloc.lower().removeprefix("www.")


def addresses(name: str) -> frozenset[str]:
    """IP addresses of a name, from DNS.

    Args:
        name: Name of the portal.

    Returns:
        The IPs; empty when the name does not resolve (the collection of that city will fail on its own).
    """
    try:
        return frozenset(str(info[4][0]) for info in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP))
    except OSError:
        return frozenset()


def group_by_server(cities: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group the cities that share a server, so two of them are never collected at the same time.

    Two portals go in the same group when they have the same name (with or without ``www.``) or any IP in common:
    different Instar domains answer from the same IP (on 2026-12-20, Candeias, Itapuí and Inocência on 177.70.14.19).
    Portals behind Cloudflare show the Cloudflare IP, not the server's; when two of them share an IP, they are
    grouped too.

    Args:
        cities: Cities of the YAML file.

    Returns:
        The groups, each with its cities in the order of the file.
    """
    groups: list[tuple[set[str], set[str], list[int]]] = []
    for position, city in enumerate(cities):
        name = host_name(city["host"])
        names, ips, members = {name}, set(addresses(name)), [position]
        remaining = []
        for group in groups:
            if group[0] & names or group[1] & ips:
                names |= group[0]
                ips |= group[1]
                members += group[2]
            else:
                remaining.append(group)
        groups = [*remaining, (names, ips, members)]
    groups.sort(key=lambda group: min(group[2]))
    return [[cities[position] for position in sorted(group[2])] for group in groups]
