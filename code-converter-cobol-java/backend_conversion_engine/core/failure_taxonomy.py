"""
Classify failures for retries, metrics, and quarantine — without copying external agent code.

* transient: worth retrying (network, timeouts) when policy allows
* data: bad inputs / IR / parse — do not blindly retry
* policy: denied by runtime policy
* config: missing keys, invalid setup
* system: unexpected internal errors
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any, Optional, Type


class FailureKind(str, Enum):
    TRANSIENT = "transient"
    DATA = "data"
    POLICY = "policy"
    CONFIG = "config"
    SYSTEM = "system"
    UNKNOWN = "unknown"


_TRANSIENT_TYPES: tuple[Type[BaseException], ...] = (
    ConnectionError,
    TimeoutError,
    BrokenPipeError,
    InterruptedError,
)

try:
    import urllib.error

    _TRANSIENT_TYPES = _TRANSIENT_TYPES + (urllib.error.URLError,)
except Exception:  # pragma: no cover
    pass


def classify_exception(exc: BaseException) -> FailureKind:
    """Best-effort classification from an exception instance."""
    if isinstance(exc, _TRANSIENT_TYPES):
        return FailureKind.TRANSIENT
    # HTTP client errors: 5xx could be transient; we don't have response here often
    name = type(exc).__name__.lower()
    if "timeout" in name or "connection" in name:
        return FailureKind.TRANSIENT
    if isinstance(exc, (KeyError, json.JSONDecodeError)):
        return FailureKind.DATA
    if isinstance(exc, (FileNotFoundError, PermissionError)):
        return FailureKind.CONFIG
    if isinstance(exc, ValueError):
        return FailureKind.DATA
    if isinstance(exc, RuntimeError):
        msg = str(exc).lower()
        if "policy" in msg or "denied" in msg:
            return FailureKind.POLICY
        return FailureKind.SYSTEM
    return FailureKind.UNKNOWN


def should_retry_transient(kind: FailureKind, allow_retry: bool = True) -> bool:
    return allow_retry and kind == FailureKind.TRANSIENT
