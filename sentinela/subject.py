"""How much two descriptions of the same purchase look alike: the evidence that backs a number in common.

City halls retype the subject of a purchase for the PNCP, so equal texts are rare. What they keep is the uncommon
words (the item, the street, the health unit), so each word weighs more the fewer notices of the city have it.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from datetime import date

from sentinela.models import Notice

_WORD = re.compile(r"[a-z]{3,}|\d+")
_SYSTEM_TAG = re.compile(r"^\[[^\]]*\]\s*-?\s*")
"""Name of the sending system before the subject, such as ``[Portal de Compras Públicas] - ``."""
_DAY = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
SUBJECT_LIMIT = 200
"""Characters of the subject a ``Purchase`` keeps; a text of this size may end in half a word, which is dropped."""


def words(text: str) -> set[str]:
    """The distinct words of three letters or more and the numbers of a text, without accents and in lowercase.

    Args:
        text: Any text of a notice or a purchase.

    Returns:
        The words.
    """
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return set(_WORD.findall(plain))


def subject_words(subject: str) -> set[str]:
    """Words of a PNCP subject, without the tag of the sending system and without the word cut by the limit.

    Args:
        subject: Subject as ``Purchase`` keeps it.

    Returns:
        The words.
    """
    if len(subject) >= SUBJECT_LIMIT:
        subject = subject.rsplit(" ", 1)[0]
    return words(_SYSTEM_TAG.sub("", subject))


def notice_day(notice: Notice) -> date | None:
    """Day the notice was posted (``Postagem``).

    Args:
        notice: Instar notice.

    Returns:
        The day, or ``None`` when the field is empty or is not a date.
    """
    found = _DAY.search(notice.fields.get("Postagem", ""))
    if not found:
        return None
    day, month, year = (int(part) for part in found.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


class SubjectIndex:
    """The words of every notice of a city and how rare each one is."""

    def __init__(self, notices: list[Notice]) -> None:
        """Index the title and the description of the notices.

        Args:
            notices: Notices of one city.
        """
        self._words = {n.portal_id: words(f"{n.title} {n.description}") for n in notices}
        self._frequency = Counter(word for found in self._words.values() for word in found)
        self._total = len(notices)

    def similarity(self, subject: str, notice: Notice) -> float:
        """Share of the subject that the notice also has, each word weighed by its rarity in the city.

        Args:
            subject: Subject of the PNCP purchase.
            notice: One of the indexed notices.

        Returns:
            From 0 (no word in common, or a subject without words) to 1 (the notice has every word).
        """
        weights = {
            word: math.log((self._total + 1) / (self._frequency[word] + 1)) + 1 for word in subject_words(subject)
        }
        if not weights:
            return 0.0
        return sum(weights[word] for word in weights.keys() & self._words[notice.portal_id]) / sum(weights.values())
