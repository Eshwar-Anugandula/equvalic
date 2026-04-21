"""
Phase 3: PERFORM-UNTIL (batch) pattern detection from IR.

Detects driver paragraph -> processor paragraph from PERFORM UNTIL so
blueprint/classification can set artifact_type = SPRING_BATCH_JOB and batch_jobs.
"""

from __future__ import annotations
from typing import Any, Dict, List, Optional

from utils.system_logging import SystemLogger

logger = SystemLogger("core.batch_pattern_detector")


def _stmt_is_perform_until(stmt: Dict[str, Any]) -> bool:
    """True if statement is PERFORM with UNTIL (loop)."""
    stype = (stmt.get("stype") or "").upper()
    if stype != "PERFORM":
        return False
    data = stmt.get("data") or {}
    if data.get("loop_type") == "until":
        return True
    if data.get("perform_type") == "until":
        return True
    if data.get("condition"):
        return True
    # CobolIrBuilder / legacy may use perform_kind
    if (data.get("perform_kind") or "").upper() == "UNTIL":
        return True
    return False


def _get_perform_target(stmt: Dict[str, Any]) -> Optional[str]:
    """Return target paragraph name for PERFORM, or None."""
    data = stmt.get("data") or {}
    return data.get("target") or data.get("paragraph_name")


def detect_batch_patterns(ir_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Detect PERFORM-UNTIL batch pattern: driver paragraph -> processor paragraph.

    Args:
        ir_data: Loaded IR (program_name, control_flow.paragraphs).

    Returns:
        {
          "batch_loops": { "driver_paragraph": "processor_paragraph", ... },
          "artifact_type": "SPRING_BATCH_JOB" if any batch loop else None,
          "batch_jobs": [ { "job_name": program_name, "processor_service": processor_para } ],
        }
    """
    program_name = ir_data.get("program_name", "UNKNOWN")
    control_flow = ir_data.get("control_flow") or {}
    paragraphs = control_flow.get("paragraphs") or []
    batch_loops: Dict[str, str] = {}
    seen_driver_processor: set = set()

    for para in paragraphs:
        para_name = para.get("name")
        if not para_name:
            continue
        statements = para.get("statements") or []
        for stmt in statements:
            if not _stmt_is_perform_until(stmt):
                continue
            target = _get_perform_target(stmt)
            if not target:
                continue
            key = (para_name, target)
            if key not in seen_driver_processor:
                seen_driver_processor.add(key)
                batch_loops[para_name] = target

    artifact_type = "SPRING_BATCH_JOB" if batch_loops else None
    batch_jobs: List[Dict[str, Any]] = []
    if batch_loops:
        # One logical job per program; processor = first processor paragraph
        processors = list(set(batch_loops.values()))
        batch_jobs.append({
            "job_name": program_name,
            "steps": [],
            "processor_service": processors[0] if processors else None,
            "driver_paragraphs": list(batch_loops.keys()),
            "processor_paragraphs": processors,
        })

    return {
        "batch_loops": batch_loops,
        "artifact_type": artifact_type,
        "batch_jobs": batch_jobs,
    }


def detect_batch_patterns_from_ir_path(ir_path: str) -> Dict[str, Any]:
    """Load IR from path and run detect_batch_patterns."""
    import json
    from pathlib import Path
    path = Path(ir_path)
    if not path.exists():
        return {"batch_loops": {}, "artifact_type": None, "batch_jobs": []}
    with open(path, "r", encoding="utf-8") as f:
        ir_data = json.load(f)
    return detect_batch_patterns(ir_data)
