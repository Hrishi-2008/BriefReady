"""Structured, privacy-safe logging helpers (never log raw user text or secrets)."""

import json
import logging
from typing import Any

# Explicit allowlist prevents accidental leakage of request text, prompts, or PII.
SAFE_LOG_FIELDS = frozenset(
    {
        "event",
        "correlation_id",
        "run_id",
        "source_id",
        "revision_id",
        "status_code",
        "processing_status",
        "error_code",
        "privacy_status",
        "warning_count",
        "duration_ms",
        "method",
        "path",
    }
)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger level without altering existing test capture handlers."""
    logger = logging.getLogger("briefready")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))


def log_safe_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Emit a JSON log line containing only allowlisted non-sensitive metadata fields."""
    payload: dict[str, Any] = {"event": event}
    for key, value in fields.items():
        if key in SAFE_LOG_FIELDS and value is not None:
            payload[key] = value
    logger.log(level, json.dumps(payload, sort_keys=True, separators=(",", ":")))
