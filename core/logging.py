"""Logging setup: one consistent format across API, worker and tests."""

import logging
import sys

from core.config import settings

_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def configure_logging(level: str | None = None) -> None:
    """Install a single stream handler on the root logger.

    Calling it more than once is safe: existing handlers are replaced instead of
    duplicated, which keeps test output readable.
    """
    resolved_level = (level or settings.log_level).upper()
    root = logging.getLogger()
    root.setLevel(resolved_level)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(handler)

    # uvicorn installs its own handlers; keep them consistent with ours.
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(logger_name).handlers = []
        logging.getLogger(logger_name).propagate = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
