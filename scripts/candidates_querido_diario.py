"""Lists the city halls with an Instar portal, from the Querido Diário scrapers.

Querido Diário (okfn-brasil/querido-diario) has one scraper per municipality; those that inherit from
``BaseInstarSpider`` read the official gazette on an Instar portal and carry the IBGE code (``TERRITORY_ID``) and the
address (``base_url``). The script finds these files with GitHub's code search, which requires a token, and writes
the candidates file of the ``candidates`` command. The notice module is not checked here: that is what the
``candidates`` command tests.

Usage::

    GITHUB_TOKEN=$(gh auth token) python scripts/candidates_querido_diario.py candidates.yaml
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

REPOSITORY = "okfn-brasil/querido-diario"
SEARCH = f"BaseInstarSpider repo:{REPOSITORY} language:Python"
RAW_URL = f"https://raw.githubusercontent.com/{REPOSITORY}/main/{{path}}"
_TERRITORY = re.compile(r"""TERRITORY_ID\s*=\s*["'](\d{7})["']""")
_BASE_URL = re.compile(r"""base_url\s*=\s*["']([^"']+)["']""")


def instar_paths(client: httpx.Client) -> list[str]:
    """Paths of the scrapers that mention ``BaseInstarSpider``, without the base class itself.

    Args:
        client: HTTP client with the GitHub token.

    Returns:
        The paths, in alphabetical order.

    Raises:
        httpx.HTTPError: On an API failure.
        RuntimeError: If the search returned fewer items than the total it reports.
    """
    paths: set[str] = set()
    total = None
    page = 1
    while total is None or len(paths) < total:
        response = client.get(
            "https://api.github.com/search/code", params={"q": SEARCH, "per_page": 100, "page": page}
        )
        response.raise_for_status()
        data = response.json()
        total = data["total_count"]
        new = {item["path"] for item in data["items"]}
        if not new:
            break
        paths |= new
        page += 1
        time.sleep(2)
    if len(paths) < (total or 0):
        raise RuntimeError(f"the search reports {total} files and returned {len(paths)}")
    return sorted(p for p in paths if not p.endswith("/base/instar.py"))


def candidate(content: str, file_path: str) -> dict[str, str] | None:
    """IBGE code and host of a scraper.

    Args:
        content: Source code of the scraper.
        file_path: Path of the file in the repository, kept as the origin.

    Returns:
        ``{host, ibge, origin}``, or ``None`` if the file does not have exactly one of each.
    """
    territories, urls = _TERRITORY.findall(content), _BASE_URL.findall(content)
    if len(territories) != 1 or len(urls) != 1:
        return None
    parts = urlsplit(urls[0])
    return {"host": f"{parts.scheme}://{parts.netloc}", "ibge": territories[0], "origin": file_path}


def main() -> None:
    """Writes the candidates file to the path given on the command line."""
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("set GITHUB_TOKEN (GitHub's code search requires authentication)")
    destination = Path(sys.argv[1])
    candidates: list[dict[str, str]] = []
    ignored: list[str] = []
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=60) as api:
        paths = instar_paths(api)
    with httpx.Client(timeout=60) as raw:
        for file_path in paths:
            response = raw.get(RAW_URL.format(path=file_path))
            response.raise_for_status()
            found = candidate(response.text, file_path)
            if found is None:
                ignored.append(file_path)
            else:
                candidates.append(found)
    destination.write_text(
        f"# Instar scrapers of Querido Diário ({REPOSITORY}, main branch), read by "
        "scripts/candidates_querido_diario.py.\n"
        + yaml.safe_dump({"candidates": candidates}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(
        f"{len(candidates)} candidates in {destination}; "
        f"{len(ignored)} files without one TERRITORY_ID and one base_url"
    )
    for file_path in ignored:
        print(f"  {file_path}")


if __name__ == "__main__":
    main()
