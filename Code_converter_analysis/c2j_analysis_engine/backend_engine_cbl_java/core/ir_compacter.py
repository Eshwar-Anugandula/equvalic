"""
IR Compacter - Issue 11: Reduce IR payload size for tooling.

Produces IR.compact.json by factoring repeated metadata and pic_details into
shared sections, using ID references instead of inline copies.

Strategy:
1. Extract unique pic_details from all fields; build _shared.pic_details registry
2. Replace inline metadata.pic_details with metadata.pic_details_id
3. Optionally factor other repeated structures (metadata patterns)
"""
import copy
import json
from pathlib import Path
from typing import Dict, Any, List

from utils.system_logging import SystemLogger

logger = SystemLogger("core.ir_compacter")


def _make_hashable(obj: Any) -> Any:
    """Convert dict/list to hashable form for deduplication."""
    if isinstance(obj, dict):
        return tuple(sorted((k, _make_hashable(v)) for k, v in obj.items()))
    if isinstance(obj, list):
        return tuple(_make_hashable(x) for x in obj)
    return obj


def compact_ir(ir_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Produce compact IR by factoring pic_details into shared section.
    
    Modifies ir_data in place and returns it (caller can also use return value).
    Adds _shared.pic_details registry and replaces inline pic_details with IDs.
    """
    shared_pic: Dict[str, Dict[str, Any]] = {}
    seen_hashes: Dict[tuple, str] = {}
    next_id = [0]

    def get_or_register(pic_details: Dict[str, Any]) -> str:
        if not pic_details:
            return ""
        h = _make_hashable(pic_details)
        if h in seen_hashes:
            return seen_hashes[h]
        pid = f"pd_{next_id[0]}"
        next_id[0] += 1
        shared_pic[pid] = dict(pic_details)
        seen_hashes[h] = pid
        return pid

    def process_fields(fields: List[Dict]) -> None:
        for f in fields or []:
            if f.get("level") == 88:
                continue
            meta = f.get("metadata")
            if isinstance(meta, dict) and "pic_details" in meta:
                pic = meta.pop("pic_details")
                pid = get_or_register(pic)
                if pid:
                    meta["pic_details_id"] = pid
            # Recurse into nested groups
            nested = f.get("fields")
            if nested:
                process_fields(nested)

    # Process all records
    records = ir_data.get("data_model", {}).get("records", [])
    for rec in records:
        process_fields(rec.get("fields", []))

    if shared_pic:
        if "_shared" not in ir_data:
            ir_data["_shared"] = {}
        ir_data["_shared"]["pic_details"] = shared_pic
        ir_data["_compact_format"] = True
        ir_data["_compact_version"] = 1
        logger.debug(f"IR compact: {len(shared_pic)} unique pic_details, {next_id[0]} total refs")

    return ir_data


def write_compact_ir(ir_path: Path, ir_data: Dict[str, Any]) -> Path:
    """
    Write IR.compact.json alongside IR.json.
    
    Args:
        ir_path: Path to IR.json (e.g. .../ir/IR.json)
        ir_data: IR dict (unchanged; compact version is written separately)
    
    Returns:
        Path to IR.compact.json
    """
    compact_path = ir_path.parent / "IR.compact.json"
    compact_data = compact_ir(copy.deepcopy(ir_data))
    with open(compact_path, "w", encoding="utf-8") as f:
        json.dump(compact_data, f, indent=2)
    logger.info(f"Wrote compact IR: {compact_path}")
    return compact_path
