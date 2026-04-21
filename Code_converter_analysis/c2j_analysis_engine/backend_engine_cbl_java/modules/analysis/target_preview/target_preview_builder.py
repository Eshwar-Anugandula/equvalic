from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .bms_dto_projection import flatten_bms_maps
from .evidence import GENERATOR_TEMPLATE_REFS, ref
from .folder_projection import project_folder_structure
from shared.layout_contract import target_preview_meta_layout_contract
from .route_projection import (
    compute_cics_transaction_endpoints,
    compute_online_program_endpoints,
    project_online_and_batch_programs,
)


logger = logging.getLogger("analysis.target_preview_builder")


def _read_json_if_exists(path: Path) -> Optional[Dict[str, Any]]:
    try:
        if not path or not path.exists():
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        logger.exception("Failed to read json artifact: %s", str(path))
        return None


def _build_endpoint_document(
    *,
    meta_id: str,
    category: str,
    enabled: bool,
    http: Optional[Dict[str, str]],
    controller: Optional[str],
    legacyLink: Optional[Dict[str, Any]],
    requestType: Optional[str],
    responseType: Optional[str],
    evidence: Optional[List[Dict[str, Any]]] = None,
    confidence: Optional[str] = None,
) -> Dict[str, Any]:
    doc: Dict[str, Any] = {
        "id": meta_id,
        "category": category,
        "enabled": enabled,
        "controller": controller,
        "legacyLink": legacyLink,
        "requestType": requestType,
        "responseType": responseType,
    }
    if http:
        doc["http"] = http
    if evidence:
        doc["evidence"] = evidence
    if confidence:
        doc["confidence"] = confidence
    return doc


def _compute_batch_disabled_endpoints(classification_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Preview should not invent REST endpoints for batch jobs.
    We only surface batch jobs as documentation entries with enabled=false.
    """
    control_flow = (classification_report or {}).get("control_flow_patterns") or {}
    batch_jobs = control_flow.get("batch_jobs") or []

    endpoints: List[Dict[str, Any]] = []
    if not isinstance(batch_jobs, list):
        return endpoints

    for bj in batch_jobs:
        if not isinstance(bj, dict):
            continue
        job_name = bj.get("job_name") or bj.get("jcl_job_name") or ""
        program = bj.get("program") or ""
        if not job_name:
            continue

        endpoints.append(
            _build_endpoint_document(
                meta_id=f"BATCH_JOB_{str(job_name).upper()}",
                category="BATCH",
                enabled=False,
                http=None,
                controller=None,
                legacyLink={"type": "JCL", "job": job_name, "program": program},
                requestType=None,
                responseType=None,
                confidence="high",
                evidence=[
                    ref(
                        "classification_report.json",
                        "control_flow_patterns.batch_jobs",
                        selector={"job_name": job_name, "program": program},
                        note="Batch is documented only — current generator uses jcl_batch_runner.java.j2 / runner style, not REST",
                    ),
                ],
            )
        )
    return endpoints


def _compute_not_projected(
    classification_report: Dict[str, Any],
    cics_resources: Dict[str, Any],
    valid_programs: set,
) -> List[Dict[str, Any]]:
    """
    Programs/transactions that do not get HTTP projection, with reasons (gaps + transparency).
    """
    rows: List[Dict[str, Any]] = []

    pbe = (classification_report or {}).get("programs_by_environment") or {}
    batch_programs = list(pbe.get("Batch") or [])
    control_flow = (classification_report or {}).get("control_flow_patterns") or {}
    batch_jobs = control_flow.get("batch_jobs") or []
    bj_programs = {
        bj.get("program")
        for bj in (batch_jobs or [])
        if isinstance(bj, dict) and bj.get("program")
    }

    for bp in batch_programs:
        if bp and bp not in bj_programs:
            rows.append(
                {
                    "kind": "program",
                    "name": bp,
                    "reason": "batch_program_not_in_batch_jobs_array",
                    "confidence": "medium",
                    "evidence": [
                        ref(
                            "classification_report.json",
                            "programs_by_environment.Batch",
                            selector={"program": bp},
                            note="Listed as Batch but no matching control_flow_patterns.batch_jobs[].program",
                        )
                    ],
                }
            )

    for t in (cics_resources or {}).get("transactions") or []:
        if not isinstance(t, dict):
            continue
        prog = (t.get("program") or "").strip()
        name = t.get("name") or t.get("transaction_id") or ""
        if prog and valid_programs is not None and prog not in valid_programs:
            rows.append(
                {
                    "kind": "cics_transaction",
                    "name": str(name),
                    "reason": "cics_gateway_skipped_program_not_in_classification",
                    "confidence": "high",
                    "evidence": [
                        ref(
                            "cics_resources.json",
                            "transactions",
                            selector={"transaction": name, "program": prog},
                            note="Gateway route omitted when program is absent from classified program sets",
                        )
                    ],
                }
            )

    pbr = (classification_report or {}).get("programs_by_role") or {}
    sub_list = list(pbr.get("Subprograms") or [])
    online_programs, _ = project_online_and_batch_programs(classification_report)
    online_set = set(online_programs)
    for sp in sub_list:
        if sp and sp not in online_set:
            rows.append(
                {
                    "kind": "program",
                    "name": sp,
                    "reason": "subprogram_no_direct_http_projection",
                    "confidence": "medium",
                    "evidence": [
                        ref(
                            "classification_report.json",
                            "programs_by_role.Subprograms",
                            selector={"program": sp},
                            note="Subprograms are typically invoked via CALL — no standalone REST controller in preview",
                        )
                    ],
                }
            )

    return rows


def _java_scaffold_dry_run_section(
    *,
    unified_dir: Path,
    unified_architecture: Dict[str, Any],
    classification_report: Dict[str, Any],
    cics_resources: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Planned Java FQNs + collision report (alignment with conversion generator naming).
    Requires repo-root ``shared/java_scaffold_preview.py`` on ``sys.path``.
    """
    try:
        repo_root = Path(__file__).resolve().parents[6]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))
        from shared.java_scaffold_preview import build_java_scaffold_preview
    except Exception as exc:
        logger.warning("Java scaffold dry-run unavailable: %s", exc)
        return {"error": str(exc), "skipped": True}

    enriched = _read_json_if_exists(unified_dir / "enriched_manifest.json") or {}
    manifest = enriched if isinstance(enriched, dict) else {}
    base = (unified_architecture or {}).get("base_package") or "com.example"

    programs: List[str] = []
    for p in manifest.get("programs") or []:
        if isinstance(p, dict) and p.get("name"):
            programs.append(str(p["name"]).strip())
    if not programs:
        pbe = (classification_report or {}).get("programs_by_environment") or {}
        for _env, names in pbe.items():
            for n in names or []:
                if isinstance(n, dict):
                    n = n.get("name") or n.get("program")
                if n:
                    programs.append(str(n).strip())
    programs = list(dict.fromkeys(programs))

    batch_schedule = _read_json_if_exists(unified_dir / "batch_schedule.json") or {}

    return build_java_scaffold_preview(
        manifest,
        group_id=base,
        ir_program_names=programs,
        classification_report=classification_report,
        cics_resources=cics_resources,
        batch_schedule=batch_schedule,
    )


def build_target_preview(
    *,
    output_dir: Path,
    project_name: str,
    architecture_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Deterministic Target Architecture Preview:
    - Projects generator-canonical REST routes (CICS gateway + online controllers)
    - Documents batch jobs as disabled (runner/component-based truth model)
    - Projects a standardized multi-module folder structure

    Writes/returns a JSON-ready dict (caller persists to disk).
    """
    unified_dir = output_dir / "analysis" / "unified"
    analysis_dir = output_dir / "analysis"

    classification_report_path = analysis_dir / "classification_report.json"
    unified_architecture_path = (
        architecture_path if architecture_path else unified_dir / "unified_architecture.json"
    )
    cics_path = unified_dir / "cics_resources.json"
    bms_path = unified_dir / "bms_maps.json"

    classification_report = _read_json_if_exists(classification_report_path) or {}
    unified_architecture = _read_json_if_exists(unified_architecture_path) or {}
    cics_resources = _read_json_if_exists(cics_path) or {}
    bms_maps = _read_json_if_exists(bms_path) or {}

    warnings: List[str] = []

    if not classification_report:
        warnings.append("classification_report.json missing or empty; endpoints may be incomplete.")
    if not cics_resources:
        warnings.append("cics_resources.json missing or empty; CICS gateway endpoints may be incomplete.")
    if not bms_maps:
        warnings.append("bms_maps.json missing or empty; execute() DTO typing may be incomplete.")

    bms_maps_flat = flatten_bms_maps(bms_maps)

    online_programs, batch_programs = project_online_and_batch_programs(classification_report)
    valid_programs = set(online_programs) | set(batch_programs)

    # Endpoints derived from generator truth model.
    endpoints: List[Dict[str, Any]] = []
    endpoints.extend(
        compute_cics_transaction_endpoints(cics_resources=cics_resources, valid_programs=valid_programs)
    )
    endpoints.extend(
        compute_online_program_endpoints(
            online_programs=online_programs,
            bms_maps_flat=bms_maps_flat,
        )
    )
    endpoints.extend(_compute_batch_disabled_endpoints(classification_report))

    not_projected = _compute_not_projected(
        classification_report,
        cics_resources,
        valid_programs,
    )

    folder_structure = project_folder_structure(unified_architecture, project_name=project_name)

    java_scaffold_dry_run = _java_scaffold_dry_run_section(
        unified_dir=unified_dir,
        unified_architecture=unified_architecture,
        classification_report=classification_report,
        cics_resources=cics_resources,
    )

    now = datetime.now(timezone.utc).isoformat()
    preview: Dict[str, Any] = {
        "meta": {
            "route_version": "generator_routes_v1",
            "preview_schema_version": "1.2",
            "generated_at": now,
            "project_name": project_name,
            "generator_templates": dict(GENERATOR_TEMPLATE_REFS),
            "layout_contract": target_preview_meta_layout_contract(),
        },
        "endpoints": endpoints,
        "not_projected": not_projected,
        "folderStructure": folder_structure,
        "javaScaffoldDryRun": java_scaffold_dry_run,
        "warnings": warnings,
        # Helpful for debugging preview drift.
        "_provenance": {
            "inputs": {
                "classification_report": str(classification_report_path),
                "unified_architecture": str(unified_architecture_path),
                "cics_resources": str(cics_path),
                "bms_maps": str(bms_path),
            }
        },
    }
    return preview

