"""
Lightweight pipeline correlation (run id + optional structured logs).

Inspired by agent-style telemetry: single ``run_id`` ties phases, gates, and
reports without refactoring existing gate code. Extend with OTel later if needed.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict


def new_conversion_run_id() -> str:
    """UUID4 string for one ``generate_all`` execution."""
    return str(uuid.uuid4())


def emit_pipeline_event(
    logger: logging.Logger,
    run_id: str,
    event: str,
    *,
    enabled: bool = True,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit one JSON object on a single log line: ``[pipeline] {...}``.

    ``fields`` may include ``phase``, ``program_name``, ``gate``, etc.
    Disabled when ``pipeline_envelope.emit_structured_pipeline_logs`` is false.
    """
    if not enabled or not run_id:
        return
    payload: Dict[str, Any] = {"run_id": run_id, "event": event}
    for k, v in fields.items():
        if v is not None:
            payload[k] = v
    line = json.dumps(payload, default=str, ensure_ascii=False)
    logger.log(level, "[pipeline] %s", line)
