"""Structured logging configuration with automatic secret redaction."""

from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

from info_engine.config import REDACTED, mask_database_url

# Substrings that identify secret-bearing field names while avoiding false positives
# on benign LLM usage counters such as `input_tokens` or `output_tokens`.
_SENSITIVE_KEY_SUBSTRINGS = (
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "authorization",
    "credential",
    "access_token",
    "auth_token",
    "bearer_token",
    "refresh_token",
    "api_token",
)

_SENSITIVE_EXACT_KEYS = frozenset({"token"})

_DB_URL_KEYS = ("database_url", "db_url", "sqlalchemy_url", "connection_url")


def _scrub_value(key: str, value: Any) -> Any:
    """Recursively redact sensitive keys and mask passwords inside database URLs."""
    lowered = key.lower()
    if lowered in _SENSITIVE_EXACT_KEYS or any(
        part in lowered for part in _SENSITIVE_KEY_SUBSTRINGS
    ):
        return REDACTED if value is not None else None
    if any(part in lowered for part in _DB_URL_KEYS) and isinstance(value, str):
        return mask_database_url(value)
    if isinstance(value, dict):
        return {k: _scrub_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_value(key, item) for item in value]
    return value


def redact_secrets_processor(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Structlog processor that redacts sensitive keys and DB credentials before emission."""
    for key in list(event_dict.keys()):
        event_dict[key] = _scrub_value(str(key), event_dict[key])
    return event_dict


def configure_logging(log_level: str = "INFO", log_format: str = "console") -> None:
    """Configure stdlib logging and structlog with UTC timestamps and secret redaction."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    # Route structured logs to stderr so stdout remains clean for JSON CLI output.
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stderr,
        level=numeric_level,
        force=True,
    )

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        redact_secrets_processor,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer: Any = (
        structlog.processors.JSONRenderer()
        if log_format == "json"
        else structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())
    )

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a module-scoped bound structlog logger."""
    return structlog.get_logger(name)
