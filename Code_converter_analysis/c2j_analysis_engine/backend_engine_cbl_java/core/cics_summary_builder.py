"""
Build cics_summary from IR files for enriched_manifest.json.

Scans all IRs for metadata.dialects.cics and produces a list of programs that use CICS
with command_count and link_programs, so UI/conversion can see "which programs are CICS"
without opening every IR.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List


def build_cics_summary(ir_files: List[Path], ir_cache=None) -> List[Dict[str, Any]]:
    """
    Build cics_summary list from IR files.

    Args:
        ir_files: Paths to IR .json files.

    Returns:
        List of dicts: [
            {
                "program_name": str,
                "command_count": int,
                "link_programs": list[str],
            },
            ...
        ]
        Only includes programs that have metadata.dialects.cics (non-empty commands or link_programs).
    """
    summary: List[Dict[str, Any]] = []
    for ir_path in ir_files:
        if not ir_path.exists():
            continue
        try:
            if ir_cache is not None:
                ir_data = ir_cache.get(ir_path)
            else:
                with open(ir_path, "r", encoding="utf-8") as f:
                    ir_data = json.load(f)
        except Exception:
            continue
        program_name = ir_data.get("program_name", ir_path.stem)
        metadata = ir_data.get("metadata") or {}
        dialects = metadata.get("dialects") or {}
        cics = dialects.get("cics")
        if not cics:
            continue
        commands = cics.get("commands") or []
        link_programs = cics.get("link_programs") or []
        summary.append({
            "program_name": program_name,
            "command_count": len(commands),
            "link_programs": list(link_programs),
        })
    return summary
