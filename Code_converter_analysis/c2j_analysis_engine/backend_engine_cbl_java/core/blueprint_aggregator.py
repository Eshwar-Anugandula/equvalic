"""
Phase 5: Rajesh-compatible Blueprint aggregation.

Builds a single blueprint.json from enriched_manifest, classification_report,
variable_registry, and IRs (dialects.db2, dialects.cics) for conversion consumption.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.system_logging import SystemLogger
from core.blueprint_models import normalize_entity

logger = SystemLogger("core.blueprint_aggregator")


def build_blueprint(
    enriched_manifest: Dict[str, Any],
    classification_report: Dict[str, Any],
    variable_registry: Optional[Dict[str, Any]],
    ir_files: List[Path],
    project_dependency_graph: Optional[Dict[str, Any]] = None,
    ir_cache=None,
) -> Dict[str, Any]:
    """
    Build a single Blueprint document (Rajesh-compatible shape).

    Args:
        enriched_manifest: Loaded enriched_manifest.json (classes, sql_entities, dependencies).
        classification_report: classification_report.json (control_flow_patterns, etc.).
        variable_registry: variable_registry.json or manifest.variable_registry.
        ir_files: Paths to IR.json for per-program dialects.
        project_dependency_graph: Optional project_dependency_graph.json for conversion_order.

    Returns:
        Blueprint dict: entities, repositories, services, cics_metadata, db2_metadata,
        batch_jobs, control_flow_patterns, variable_registry (summary), conversion_order.
    """
    control_flow_patterns = classification_report.get("control_flow_patterns") or {}
    batch_jobs = control_flow_patterns.get("batch_jobs") or []
    batch_loops_by_program = control_flow_patterns.get("batch_loops_by_program") or {}
    artifact_type_by_program = control_flow_patterns.get("artifact_type_by_program") or {}

    # Entities: from manifest classes
    entities = enriched_manifest.get("classes") or enriched_manifest.get("entities") or []

    # Normalize entity fields/boolean_methods to prevent 'str' has no attribute 'get'
    for entity in entities:
        if isinstance(entity, dict):
            normalize_entity(entity)

    # Repositories: from sql_entities or derived from DB2
    repositories = enriched_manifest.get("sql_entities") or []

    # Services: from manifest classes, including dependencies (RCA Bug 2 fix)
    services = []
    for cls in enriched_manifest.get("classes") or []:
        name = cls.get("name") or cls.get("class_name")
        if name:
            svc = {"name": name, "type": "SERVICE", "program_source": name}
            if cls.get("dependencies"):
                svc["dependencies"] = cls["dependencies"]
            services.append(svc)

    # Per-program CICS and DB2 from IRs
    cics_metadata: Dict[str, Any] = {}
    db2_metadata: Dict[str, Any] = {}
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
        if dialects.get("cics"):
            cics_metadata[program_name] = dialects["cics"]
        if dialects.get("db2"):
            db2_metadata[program_name] = dialects["db2"]

    # Variable registry: summary for blueprint
    var_reg_summary: Optional[Dict[str, Any]] = None
    if variable_registry:
        var_reg_summary = {
            "summary": variable_registry.get("summary"),
            "by_program_keys": list((variable_registry.get("by_program") or {}).keys()),
        }

    conversion_order: List[str] = []
    if project_dependency_graph:
        conversion_order = project_dependency_graph.get("conversion_order") or []

    blueprint = {
        "schema_version": "1.0",
        "entities": entities,
        "repositories": repositories,
        "services": services,
        "cics_metadata": cics_metadata,
        "db2_metadata": db2_metadata,
        "batch_jobs": batch_jobs,
        "control_flow_patterns": {
            "batch_loops_by_program": batch_loops_by_program,
            "artifact_type_by_program": artifact_type_by_program,
        },
        "variable_registry": var_reg_summary,
        "conversion_order": conversion_order,
        "project_metadata": enriched_manifest.get("project_metadata") or {},
    }
    return blueprint


def write_blueprint(blueprint: Dict[str, Any], output_path: Path) -> Path:
    """Write blueprint.json to output_path."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(blueprint, f, indent=2)
    logger.info(f"Blueprint written: {output_path}")
    return output_path
