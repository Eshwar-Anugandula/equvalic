"""
Stage 6.8 — Consolidation Agent (post Stage 6.7 repo summary).

Scans all program IR.json files under analysis/analysis/batch_*/ir/, aggregates
PIC / usage / 88-level signals across programs, and writes
``analysis/unified/consolidation_rules.json`` for the Conversion Engine.

Deterministic (no LLM). Runs in the same background thread as repo summary,
after ``generate_repo_summary`` completes (see batch_orchestrator).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.consolidation_agent")

# Promote a pattern only if it appears in at least this many distinct programs.
MIN_PROGRAMS_DEFAULT = 3
# Minimum total field occurrences for a PIC bucket to be considered.
MIN_FIELD_OCCURRENCES_DEFAULT = 8
# If this fraction of fields in a PIC bucket have 88/condition semantics, suggest flag.
FLAG_88_RATIO_THRESHOLD = 0.35


def _normalize_pic(pic: str) -> str:
    if not pic:
        return ""
    return re.sub(r"\s+", "", str(pic).strip().upper())


def _walk_fields(ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Yield field dicts under data_model (same shape as shared.semantic_tags)."""
    out: List[Dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("name") and (
                "pic" in node or "type" in node or node.get("fields") is not None
            ):
                out.append(node)
            for ch in node.get("fields") or []:
                walk(ch)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    dm = ir_data.get("data_model") or {}
    for rec in dm.get("records") or []:
        walk(rec)
    return out


def _has_88_semantics(field: Dict[str, Any]) -> bool:
    if field.get("type") == "BOOLEAN":
        return True
    cv = field.get("condition_values")
    if isinstance(cv, list) and len(cv) > 0:
        return True
    meta = field.get("metadata") or {}
    if isinstance(meta, dict) and meta.get("is_88_level"):
        return True
    return False


def aggregate_from_ir_files(ir_paths: List[Path]) -> Tuple[Dict[str, Any], Dict[str, Set[str]]]:
    """
    Aggregate stats keyed by normalized PIC string.

    Returns (stats, program_by_pic) where stats[pic] has
    fields, programs (set), with_88_count.
    """
    bucket_programs: Dict[str, Set[str]] = defaultdict(set)
    bucket_fields: Dict[str, int] = defaultdict(int)
    bucket_88: Dict[str, int] = defaultdict(int)

    for ir_path in ir_paths:
        try:
            with open(ir_path, "r", encoding="utf-8") as f:
                ir_data = json.load(f)
        except Exception as e:
            logger.warning(f"Consolidation: skip IR {ir_path}: {e}")
            continue

        program_name = (
            ir_data.get("program_name")
            or ir_path.parent.parent.name.replace("batch_", "")
            or "UNKNOWN"
        )
        for field in _walk_fields(ir_data):
            pic_raw = field.get("pic") or ""
            np = _normalize_pic(pic_raw)
            if not np:
                continue
            bucket_programs[np].add(str(program_name).strip())
            bucket_fields[np] += 1
            if _has_88_semantics(field):
                bucket_88[np] += 1

    stats: Dict[str, Any] = {}
    for pic, programs in bucket_programs.items():
        fc = bucket_fields[pic]
        c88 = bucket_88.get(pic, 0)
        stats[pic] = {
            "program_count": len(programs),
            "field_occurrences": fc,
            "with_88_semantics": c88,
            "ratio_88": (c88 / fc) if fc else 0.0,
            "sample_programs": sorted(programs)[:25],
        }
    return stats, bucket_programs


def build_consolidation_document(
    stats: Dict[str, Any],
    *,
    min_programs: int = MIN_PROGRAMS_DEFAULT,
    min_fields: int = MIN_FIELD_OCCURRENCES_DEFAULT,
) -> Dict[str, Any]:
    """Build consolidation_rules.json payload from aggregated PIC stats."""
    emergent: List[Dict[str, Any]] = []
    overrides: List[Dict[str, Any]] = []

    for pic, s in sorted(stats.items(), key=lambda x: -x[1].get("field_occurrences", 0)):
        pc = s.get("program_count", 0)
        fc = s.get("field_occurrences", 0)
        r88 = s.get("ratio_88", 0.0)
        if pc < min_programs or fc < min_fields:
            continue

        # Boolean / flag signal: narrow PIC + strong 88 presence across repo
        if pic in ("X(1)", "X(01)") and r88 >= FLAG_88_RATIO_THRESHOLD:
            emergent.append(
                {
                    "kind": "pic_boolean_signal",
                    "signature": pic,
                    "program_count": pc,
                    "field_occurrences": fc,
                    "ratio_88_semantics": round(r88, 4),
                    "recommended_semantic_tags": ["flag"],
                    "confidence": "high" if pc >= 10 else "medium",
                    "evidence": {"sample_programs": s.get("sample_programs", [])},
                }
            )
            overrides.append(
                {
                    "when": {
                        "pic_normalized": pic,
                        "has_condition_values": True,
                    },
                    "merge_semantic_tags": ["flag"],
                    "reason": (
                        f"emergent: {pc} programs, {fc} fields, "
                        f"{r88:.0%} with 88/boolean semantics for {pic}"
                    ),
                }
            )

        # Packed decimal money signal (heuristic)
        if "COMP-3" in pic or "COMP3" in pic or "PACKED" in pic:
            if "V" in pic or "." in pic or "9(" in pic:
                if pc >= min_programs and fc >= min_fields:
                    emergent.append(
                        {
                            "kind": "pic_packed_decimal",
                            "signature": pic[:120],
                            "program_count": pc,
                            "field_occurrences": fc,
                            "recommended_semantic_tags": ["money"],
                            "confidence": "medium",
                            "evidence": {"sample_programs": s.get("sample_programs", [])},
                        }
                    )

    now = datetime.now(timezone.utc).isoformat()
    return {
        "meta": {
            "schema_version": "1.0",
            "stage": "6.8",
            "generated_at": now,
            "min_programs": min_programs,
            "min_field_occurrences": min_fields,
            "description": (
                "Emergent patterns from cross-program IR aggregation; "
                "merged into IR semantic_tags in conversion engine when present."
            ),
        },
        "emergent_patterns": emergent,
        "semantic_tag_overrides": overrides,
    }


def generate_consolidation_rules(project_output: Path, project_name: str) -> Dict[str, Any]:
    """
    Scan IR files and write ``analysis/unified/consolidation_rules.json``.

    Args:
        project_output: Project output root (same as batch orchestrator output_dir).
        project_name: Project label for logging.

    Returns:
        Result dict with path, success, and summary counts.
    """
    analysis_dir = project_output / "analysis" / "analysis"
    unified_dir = project_output / "analysis" / "unified"
    unified_dir.mkdir(parents=True, exist_ok=True)
    out_path = unified_dir / "consolidation_rules.json"

    ir_paths = sorted(analysis_dir.glob("batch_*/ir/IR.json"))
    if not ir_paths:
        doc = {
            "meta": {
                "schema_version": "1.0",
                "stage": "6.8",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "warning": "no_ir_files_found",
            },
            "emergent_patterns": [],
            "semantic_tag_overrides": [],
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
        logger.warning(
            f"Consolidation 6.8: no IR under {analysis_dir}; wrote empty {out_path}"
        )
        return {"success": True, "path": str(out_path), "ir_files": 0, "patterns": 0}

    stats, _ = aggregate_from_ir_files(ir_paths)
    doc = build_consolidation_document(stats)
    doc["meta"]["project_name"] = project_name
    doc["meta"]["ir_files_scanned"] = len(ir_paths)
    doc["meta"]["pic_buckets"] = len(stats)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

    logger.info(
        f"Consolidation 6.8: wrote {out_path} "
        f"(irs={len(ir_paths)}, patterns={len(doc['emergent_patterns'])}, "
        f"overrides={len(doc['semantic_tag_overrides'])})"
    )
    return {
        "success": True,
        "path": str(out_path),
        "ir_files": len(ir_paths),
        "patterns": len(doc["emergent_patterns"]),
        "overrides": len(doc["semantic_tag_overrides"]),
    }
