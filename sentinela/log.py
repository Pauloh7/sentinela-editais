"""Logging of the runs: readable lines by default, or one JSON object per line.

Every module logs to a child of the ``sentinela`` logger and passes the facts of the event in ``extra``
(``city``, ``verdict``, ``requests``...). The text format shows only the message, as the Actions log always did;
the JSON format keeps the facts as fields, for a log tool to filter and add up.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from typing import Any, TextIO

from sentinela.models import TIMEZONE

ROOT = "sentinela"
"""Name of the logger every module of the package logs under."""
_STANDARD = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}
"""Attributes every ``LogRecord`` has; whatever else a record carries came in ``extra``."""


def facts(record: logging.LogRecord) -> dict[str, Any]:
    """The fields a call passed in ``extra``.

    Args:
        record: Log record.

    Returns:
        Field name → value, in the order they were passed.
    """
    return {key: value for key, value in record.__dict__.items() if key not in _STANDARD}


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time, level, logger, message and the ``extra`` fields."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize the record.

        Args:
            record: Log record.

        Returns:
            The JSON line, without the newline.
        """
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, TIMEZONE).isoformat(timespec="seconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            **facts(record),
        }
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=str)


def configure(json_format: bool = False, stream: TextIO | None = None) -> None:
    """Send the package's logs to a stream, replacing any handler set before.

    Args:
        json_format: ``True`` for one JSON object per line; ``False`` for the message only.
        stream: Where to write; standard output by default.
    """
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter() if json_format else logging.Formatter("%(message)s"))
    logger = logging.getLogger(ROOT)
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
