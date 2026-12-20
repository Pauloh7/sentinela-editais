"""Text normalization used to compare what comes from the page and from the CSV."""

from __future__ import annotations

import re
import unicodedata

_SPACES = re.compile(r"\s+")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize(text: str | None) -> str:
    """Remove control characters, turn non-breaking spaces into plain spaces, collapse spaces and trim.

    Control characters (other than tab and line break) appear in the portals' text,
    such as ``\\x02`` inside descriptions in Januária on 2026-12-19. The HTML parser
    drops them and the CSV keeps them; removing them here makes the two sources
    comparable.

    Args:
        text: Text read from the HTML or the CSV; ``None`` becomes an empty string.

    Returns:
        The normalized text.
    """
    if text is None:
        return ""
    return _SPACES.sub(" ", _CONTROL.sub("", text).replace("\xa0", " ")).strip()


_NUMBER_AND_YEAR = re.compile(r"(?<![\d./])(\d{1,3}(?:\.\d{3})+|\d+)\s*/\s*(\d{4})(?![\d/])")


def number_and_year(text: str | None) -> tuple[int, int] | None:
    """Extract the (number, year) pair from identifiers such as ``97/2026`` or ``PC 000212/2026``.

    The year must have four digits; ``39.16`` or ``36/16`` are not accepted, because a
    two-digit year cannot be matched with the PNCP without guessing the century. A
    thousands separator is accepted (``4.849/2026`` is 4849). A pair inside a longer code,
    such as ``130/12994/2026``, is not accepted: there is no telling which part is the number.

    Args:
        text: Identifier as it appears on the portal or in the PNCP.

    Returns:
        ``(number, year)``, or ``None`` when the text does not have exactly one pair in this format.
    """
    if not text:
        return None
    matches = _NUMBER_AND_YEAR.findall(text)
    if len(matches) != 1:
        return None
    number, year = matches[0]
    return int(number.replace(".", "")), int(year)


def slug(name: str) -> str:
    """File or folder name for a city.

    Args:
        name: City name.

    Returns:
        The name in lowercase, without accents or spaces.
    """
    without_accents = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return "".join(ch for ch in without_accents.lower() if ch.isalnum())
