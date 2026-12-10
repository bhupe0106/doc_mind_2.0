"""Structured-ish logging with secret redaction."""

from __future__ import annotations

import logging
import re

REDACTION_PATTERNS = [
    re.compile(r"(?i)(authorization:\s*bearer\s+)[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)(api[_-]?key[\"'=:\s]+)[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)(sk-[A-Za-z0-9]{10,})"),
    re.compile(r"(?i)(gsk_[A-Za-z0-9]{10,})"),
    re.compile(r"(?i)(password[\"'=:\s]+)[^\s,}\"]+"),
    re.compile(r"(?i)(token[\"'=:\s]+)[A-Za-z0-9._\-]{12,}"),
]


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - defensive
            return True
        for pattern in REDACTION_PATTERNS:
            message = pattern.sub(r"\1[REDACTED]", message)
        record.msg = message
        record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s :: %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in (
        "uvicorn.access",
        "httpx",
        "httpcore",
        "qdrant_client",
        "aiosqlite",
        "sqlalchemy.engine",
        "sentence_transformers",
        "filelock",
        "huggingface_hub",
        "urllib3",
    ):
        logging.getLogger(noisy).setLevel(logging.WARNING)
