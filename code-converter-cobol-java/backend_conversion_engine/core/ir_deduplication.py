"""
Phase 0: IR Deduplication

Runs before Gate A when multiple programs or repo-level conversion.
Merges duplicate entities and shared copybook definitions across programs.
"""

from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)


def deduplicate_ir(
    ir_files: Dict[str, Dict[str, Any]],
    manifest: Optional[Dict[str, Any]] = None,
    min_programs: int = 2,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """
    Deduplicate IR across programs: merge shared copybook definitions,
    dedupe entities by name so the same logical entity is not generated twice.

    Args:
        ir_files: { program_name: ir_data }
        manifest: Optional enriched manifest (returned unchanged if no merge needed)
        min_programs: Only dedupe when at least this many programs

    Returns:
        (deduplicated_ir_files, updated_manifest or original manifest)
    """
    if len(ir_files) < min_programs:
        logger.debug(f"[Phase 0] IR deduplication skipped: {len(ir_files)} programs < {min_programs}")
        return ir_files, manifest or {}

    logger.info(f"[Phase 0] IR deduplication: {len(ir_files)} programs")
    seen_records: Dict[str, Dict[str, Any]] = {}
    merged_ir = {}

    for program_name, ir_data in ir_files.items():
        data_model = ir_data.get("data_model") or {}
        records = data_model.get("records") or []
        if isinstance(records, dict):
            records = list(records.values())

        deduped_records = []
        for rec in records:
            name = (rec.get("name") or "").strip()
            if not name:
                deduped_records.append(rec)
                continue
            if name in seen_records:
                deduped_records.append(seen_records[name])
                continue
            seen_records[name] = rec
            deduped_records.append(rec)

        if isinstance(data_model.get("records"), dict):
            data_model["records"] = {r.get("name", ""): r for r in deduped_records}
        else:
            data_model["records"] = deduped_records

        merged_ir[program_name] = {**ir_data, "data_model": data_model}

    logger.info(f"[Phase 0] IR deduplication done: {len(seen_records)} unique records across programs")
    return merged_ir, manifest or {}
