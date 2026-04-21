"""
Structured evidence references for target preview (trust / provenance).
Uses stable artifact filenames and JSON logical paths (not absolute paths in payloads).
"""
from __future__ import annotations

from typing import Any, Dict, Optional


def ref(
    artifact: str,
    json_path: str,
    *,
    selector: Optional[Dict[str, Any]] = None,
    note: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an evidence object for UI and audit."""
    out: Dict[str, Any] = {
        "artifact": artifact,
        "json_path": json_path,
    }
    if selector:
        out["selector"] = selector
    if note:
        out["note"] = note
    return out


# Canonical generator template filenames (conversion engine) — for transparency only.
GENERATOR_TEMPLATE_REFS = {
    "cics_transaction_controller": "cics_transaction_controller.java.j2",
    "rest_controller": "rest_controller.java.j2",
    "jcl_batch_runner": "jcl_batch_runner.java.j2",
}
