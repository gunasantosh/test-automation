"""
Central logging configuration for the FastAPI app and pipeline modules.
Controlled with environment variables:
  LOG_LEVEL   — DEBUG, INFO, WARNING, ERROR (default: INFO)
  LOG_FILE    — optional path; when set, logs are also appended there (UTF-8)
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler


def configure_logging() -> None:
    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    fmt = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"
    handlers: list[logging.Handler] = []

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(logging.Formatter(fmt, datefmt=datefmt))
    handlers.append(stream)

    log_file = os.environ.get("LOG_FILE", "").strip()
    if log_file:
        fh = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        fh.setFormatter(logging.Formatter(fmt, datefmt=datefmt))
        handlers.append(fh)

    logging.basicConfig(level=level, handlers=handlers, force=True)

    # Third-party noise control
    for name in ("strands", "botocore", "boto3", "urllib3", "httpcore", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)

    logging.getLogger(__name__).debug(
        "Logging configured level=%s log_file=%s", level_name, log_file or "(stdout only)"
    )
