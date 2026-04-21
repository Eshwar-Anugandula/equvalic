"""
Stage 6.9 — Duplicate logic discovery (shared Util candidates).

Scans all program IR.json files under analysis/analysis/batch_*/ir/, fingerprints
procedure paragraph ``statements`` trees, and clusters identical logic appearing
in multiple programs. Writes ``analysis/unified/shared_util_candidates.json``.

Advisory only: does not mutate enriched_manifest or unified_blueprint.
Conversion / manual review may promote entries to real shared Util classes.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.duplicate_logic_agent")

MIN_PROGRAMS_DEFAULT = 2
MIN_STATEMENTS_PER_PARAGRAPH = 1
"""Skip trivial paragraphs (empty bodies)."""
MIN_JSON_BYTES_FOR_CLUSTER = 24
"""Ignore tiny statement lists (likely noise)."""


def _program_name_from_ir(ir_data: Dict[str, Any], ir_path: Path) -> str:
    return (
        (ir_data.get("program_name") or ir_data.get("program_id") or "").strip()
        or ir_path.parent.parent.name.replace("batch_", "")
        or "UNKNOWN"
    )


def _iter_paragraphs(ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    pd = ir_data.get("procedure_division") or {}
    paras = pd.get("paragraphs")
    if isinstance(paras, list):
        return [p for p in paras if isinstance(p, dict)]
    return []


def fingerprint_statements(statements: Any) -> Optional[str]:
    """SHA-256 of canonical JSON for statements (order-preserving list)."""
    if not isinstance(statements, list) or len(statements) < MIN_STATEMENTS_PER_PARAGRAPH:
        return None
    try:
        blob = json.dumps(statements, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return None
    if len(blob) < MIN_JSON_BYTES_FOR_CLUSTER:
        return None
    h = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    return f"sha256:{h}"


def aggregate_duplicate_logic(
    ir_paths: List[Path],
    project_root: Optional[Path] = None,
) -> Tuple[Dict[str, List[Dict[str, Any]]], int]:
    """
    Map fingerprint -> list of occurrences {program, paragraph_name, source_ir}.

    Returns (buckets, skipped_paragraphs).
    """
    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    skipped = 0

    for ir_path in ir_paths:
        try:
            with open(ir_path, "r", encoding="utf-8") as f:
                ir_data = json.load(f)
        except Exception as e:
            logger.warning(f"Duplicate logic: skip IR {ir_path}: {e}")
            skipped += 1
            continue

        pname = _program_name_from_ir(ir_data, ir_path)
        for para in _iter_paragraphs(ir_data):
            statements = para.get("statements")
            fp = fingerprint_statements(statements)
            if not fp:
                continue
            para_name = (para.get("name") or para.get("paragraph_name") or "UNKNOWN").strip()
            if project_root:
                try:
                    src = str(ir_path.relative_to(project_root))
                except ValueError:
                    src = str(ir_path)
            else:
                src = str(ir_path)
            buckets[fp].append(
                {
                    "program": pname,
                    "paragraph": para_name,
                    "source_ir": src,
                }
            )

    return buckets, skipped


def _suggest_java_util_class(index: int) -> str:
    return f"CrossProgramSharedUtil{index:03d}"


def build_candidates_document(
    buckets: Dict[str, List[Dict[str, Any]]],
    *,
    min_programs: int = MIN_PROGRAMS_DEFAULT,
    base_package_hint: str = "util.shared",
) -> Dict[str, Any]:
    candidates: List[Dict[str, Any]] = []
    idx = 0

    for fp, occ in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        programs = {o["program"] for o in occ if o.get("program")}
        if len(programs) < min_programs:
            continue
        idx += 1
        names = [o.get("paragraph") for o in occ]
        sample = occ[:15]
        candidates.append(
            {
                "fingerprint": fp,
                "occurrence_count": len(occ),
                "program_count": len(programs),
                "programs": sorted(programs),
                "paragraph_names_sample": names[:20],
                "suggested_java_util_class": _suggest_java_util_class(idx),
                "suggested_package_suffix": base_package_hint,
                "confidence": "high" if len(programs) >= 4 else "medium",
                "evidence": sample,
            }
        )

    now = datetime.now(timezone.utc).isoformat()
    return {
        "meta": {
            "schema_version": "1.0",
            "stage": "6.9",
            "generated_at": now,
            "min_programs": min_programs,
            "description": (
                "Cross-program duplicate procedure logic (statement-tree fingerprint). "
                "Promote to manifest / util-module manually or via future codegen."
            ),
        },
        "candidates": candidates,
    }


def generate_shared_util_candidates(project_output: Path, project_name: str) -> Dict[str, Any]:
    """
    Write ``analysis/unified/shared_util_candidates.json``.

    Returns result dict with path, counts, success flag.
    """
    analysis_dir = project_output / "analysis" / "analysis"
    unified_dir = project_output / "analysis" / "unified"
    unified_dir.mkdir(parents=True, exist_ok=True)
    out_path = unified_dir / "shared_util_candidates.json"

    ir_paths = sorted(analysis_dir.glob("batch_*/ir/IR.json"))
    if not ir_paths:
        doc = {
            "meta": {
                "schema_version": "1.0",
                "stage": "6.9",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "warning": "no_ir_files_found",
            },
            "candidates": [],
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
        logger.warning(f"Duplicate logic 6.9: no IR under {analysis_dir}; wrote empty {out_path}")
        return {"success": True, "path": str(out_path), "ir_files": 0, "candidates": 0}

    buckets, _skipped = aggregate_duplicate_logic(ir_paths, project_root=project_output)
    doc = build_candidates_document(buckets)
    doc["meta"]["project_name"] = project_name
    doc["meta"]["ir_files_scanned"] = len(ir_paths)
    doc["meta"]["fingerprints_seen"] = len(buckets)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

    nc = len(doc["candidates"])
    logger.info(
        f"Duplicate logic 6.9: wrote {out_path} "
        f"(irs={len(ir_paths)}, clusters={nc})"
    )
    return {
        "success": True,
        "path": str(out_path),
        "ir_files": len(ir_paths),
        "candidates": nc,
    }
