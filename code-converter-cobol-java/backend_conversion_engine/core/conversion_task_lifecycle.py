"""
Shared task lifecycle labels for batch/wave runs (ids + terminal states).

Keeps a small, stable vocabulary for orchestrators without refactoring existing enums.
"""

from __future__ import annotations

import uuid
from enum import Enum


class ConversionTaskState(str, Enum):
    """Lifecycle for a single program conversion task (batch / wave)."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    STOP_SHIP = "stop_ship"
    QUARANTINED = "quarantined"


def new_conversion_task_id(prefix: str = "ct") -> str:
    """Correlation id for one program conversion within a batch (stable, grep-friendly)."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"
