import logging
from typing import Any

import structlog


_SENSITIVE_FIELDS = frozenset({
    "password", "password_hash", "token", "access_token",
    "refresh_token", "authorization", "x-internal-token", "jwt",
})


class SensitiveFieldFilter:
    """structlog processor: replaces sensitive field values with [REDACTED]."""

    def __call__(self, logger: Any, method: str, event_dict: dict) -> dict:
        for key in list(event_dict.keys()):
            if key.lower() in _SENSITIVE_FIELDS:
                event_dict[key] = "[REDACTED]"
        return event_dict


def configure_logging(log_format: str = "console", log_level: str = "INFO") -> None:
    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        SensitiveFieldFilter(),
        structlog.processors.StackInfoRenderer(),
    ]

    if log_format == "json":
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=shared_processors + [renderer],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, log_level.upper(), logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, log_level.upper(), logging.INFO),
    )
