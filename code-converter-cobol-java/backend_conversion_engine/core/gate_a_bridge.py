"""
Gate A -> Gate B Bridge
======================

Builds two context objects per program that flow from Gate A into Gate B:

1. **program_artifact_context** — per-program slices of analysis artifacts
   (CICS transactions, BMS maps, JCL metadata, DB2 tables) scoped to only
   what's relevant to this specific program.

2. **gate_a_signatures** — the exact class names, method signatures, and
   field accessors that Gate A template generators emitted, so the LLM
   references real classes instead of inventing names.

Both are injected into the Gate B prompt context so the LLM generates
service code that's natively aware of the surrounding generated code.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


@dataclass
class ProgramArtifactContext:
    """Per-program slice of analysis engine artifacts."""

    # CICS
    cics_transactions: List[Dict[str, Any]] = field(default_factory=list)
    cics_vsam_files: List[Dict[str, Any]] = field(default_factory=list)
    cics_mapsets: List[str] = field(default_factory=list)

    # BMS
    bms_maps: List[Dict[str, Any]] = field(default_factory=list)

    # JCL
    jcl_step_name: str = ""
    jcl_datasets: List[Dict[str, Any]] = field(default_factory=list)

    # DB2
    db2_tables: List[Dict[str, Any]] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not any([
            self.cics_transactions, self.cics_vsam_files, self.cics_mapsets,
            self.bms_maps, self.jcl_step_name, self.jcl_datasets,
            self.db2_tables,
        ])


@dataclass
class GateASignatures:
    """Exact class names and signatures emitted by Gate A generators."""

    # BMS DTOs: map_name -> {"class_name": "InqmapMapDto", "fields": [{"name":..., "getter":..., "setter":...}]}
    bms_dtos: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Repositories: entity_name -> {"class_name": "CustomerRepository", "methods": ["findById", "save", ...]}
    repositories: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # CICS exceptions: list of class names Gate A generated
    cics_exceptions: List[str] = field(default_factory=list)

    # SQL entities: table_name -> {"class_name": "DailySales", "columns": [{"name":..., "type":...}]}
    sql_entities: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Phase 2: shared exception / utility class names emitted by Gate A (for Gate B prompts)
    utility_classes: List[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not any([
            self.bms_dtos, self.repositories, self.cics_exceptions,
            self.sql_entities, self.utility_classes,
        ])


def build_program_artifact_context(
    program_name: str,
    ir_data: Dict[str, Any],
    cics_resources: Dict[str, Any],
    bms_maps: Dict[str, Any],
    bms_maps_flat: Dict[str, Any],
    batch_schedule: Dict[str, Any],
    jcl_metadata: Dict[str, Any],
    db2_ddl: Dict[str, Any],
) -> ProgramArtifactContext:
    """Build a per-program slice of analysis artifacts.

    Scopes each artifact to only what's relevant to this program.

    NOTE: ``batch_schedule`` is accepted for future use (execution sequence
    fallback when JCL metadata is absent) but is not yet consumed.
    """
    ctx = ProgramArtifactContext()
    prog_upper = program_name.upper()

    # ── CICS: transactions, files, mapsets for this program ──
    if cics_resources:
        for txn in cics_resources.get("transactions") or []:
            txn_program = (txn.get("program") or "") if isinstance(txn, dict) else ""
            if txn_program.upper().strip() == prog_upper:
                ctx.cics_transactions.append(txn)

        for f in cics_resources.get("files") or []:
            if isinstance(f, dict):
                file_programs = f.get("programs") or []
                # Normalize to uppercase for comparison
                if file_programs:
                    normalized = {(p.upper().strip() if isinstance(p, str) else "") for p in file_programs}
                    if prog_upper not in normalized:
                        continue
            ctx.cics_vsam_files.append(f)

        for ms in cics_resources.get("mapsets") or []:
            ms_name = ms if isinstance(ms, str) else (ms.get("name") or "")
            if ms_name:
                ctx.cics_mapsets.append(ms_name)

    # ── BMS: maps linked to this program (from bms_maps_flat) ──
    if bms_maps_flat:
        for map_key, info in bms_maps_flat.items():
            programs = info.get("programs") or set()
            if prog_upper in programs or map_key == prog_upper:
                ctx.bms_maps.append({
                    "map_name": info.get("map_name", map_key),
                    "mapset_name": info.get("mapset_name", ""),
                    "dto_class": info.get("dto_class", ""),
                    "fields": info.get("fields", []),
                })

    # ── JCL: step name and datasets for this program ──
    if jcl_metadata:
        jcl_meta = jcl_metadata.get(program_name) or jcl_metadata.get(prog_upper) or {}
    else:
        jcl_meta = {}
    if jcl_meta:
        # Extract step name from programs_called
        for pc in jcl_meta.get("programs_called") or []:
            if isinstance(pc, dict) and (pc.get("program") or "").upper() == prog_upper:
                ctx.jcl_step_name = pc.get("step") or program_name
                break
        if not ctx.jcl_step_name:
            ctx.jcl_step_name = program_name
        ctx.jcl_datasets = jcl_meta.get("datasets") or []

    # ── DB2: tables referenced in this program's SQL ──
    if db2_ddl:
        # Collect table names from IR SQL statements
        sql_tables: Set[str] = set()
        proc_div = ir_data.get("procedure_division") or ir_data.get("control_flow") or {}
        for para in proc_div.get("paragraphs") or []:
            for stmt in para.get("statements") or []:
                data = stmt.get("data") or {}
                parsed = data.get("parsed_sql") or {}
                for t in parsed.get("tables") or []:
                    sql_tables.add(t.upper())
                # Also check original_sql for table names
                orig = (data.get("original_sql") or "").upper()
                if "FROM" in orig or "INTO" in orig or "UPDATE" in orig:
                    for tbl in (db2_ddl.get("tables") or []):
                        tbl_name = (tbl.get("name") or "").strip().upper()
                        if tbl_name and re.search(rf'\b{re.escape(tbl_name)}\b', orig):
                            sql_tables.add(tbl_name)

        for tbl in db2_ddl.get("tables") or []:
            tbl_name = (tbl.get("name") or "").strip().upper()
            if tbl_name in sql_tables:
                ctx.db2_tables.append(tbl)

    return ctx


def build_gate_a_signatures(
    program_name: str,
    bms_maps_flat: Dict[str, Any],
    file_section_entities: List[Dict[str, Any]],
    file_section_repositories: List[str],
    sql_entities: List[Dict[str, Any]],
    sql_repo_methods: Dict[str, List[Dict[str, Any]]],
    cics_resources: Dict[str, Any],
    utility_class_names: Optional[List[str]] = None,
) -> GateASignatures:
    """Collect exact class names and signatures emitted by Gate A."""
    sigs = GateASignatures()
    prog_upper = program_name.upper()

    # ── BMS DTOs ──
    if bms_maps_flat:
        for map_key, info in bms_maps_flat.items():
            programs = info.get("programs") or set()
            if prog_upper in programs or map_key == prog_upper:
                sigs.bms_dtos[info.get("map_name", map_key)] = {
                    "class_name": info.get("dto_class", ""),
                    "fields": info.get("fields", []),
                }

    # ── Repositories (file section + SQL) ──
    for entity in file_section_entities:
        entity_name = entity.get("name", "")
        repo_name = f"{entity_name}Repository"
        sigs.repositories[entity_name] = {
            "class_name": repo_name,
            "methods": ["findById", "save", "deleteById", "findAll"],
        }

    for sql_entity in sql_entities:
        entity_name = sql_entity.get("class_name", "")
        repo_name = f"{entity_name}Repository"
        methods = sql_repo_methods.get(repo_name, [])
        method_names = [m.get("name", "") for m in methods if m.get("name")]
        if not method_names:
            method_names = ["findById", "save", "deleteById"]
        if entity_name in sigs.repositories:
            # Merge SQL methods with existing FILE SECTION CRUD methods
            existing = sigs.repositories[entity_name]["methods"]
            merged = list(dict.fromkeys(existing + method_names))
            sigs.repositories[entity_name]["methods"] = merged
        else:
            sigs.repositories[entity_name] = {
                "class_name": repo_name,
                "methods": method_names,
            }

    # ── SQL entities ──
    for sql_entity in sql_entities:
        table_name = sql_entity.get("table_name", "")
        sigs.sql_entities[table_name] = {
            "class_name": sql_entity.get("class_name", ""),
            "columns": [
                {"name": c.get("name", ""), "java_name": c.get("java_name", ""), "type": c.get("type", "String")}
                for c in sql_entity.get("columns", [])
            ],
        }

    # ── CICS exceptions ──
    if cics_resources and cics_resources.get("transactions"):
        sigs.cics_exceptions = [
            "CicsException",
            "CicsFileException",
            "CicsMapException",
            "CicsTransactionException",
        ]

    # ── Phase 2 utilities / taxonomy / shared exceptions (exact names for Gate B) ──
    if utility_class_names:
        seen: Dict[str, None] = {}
        for raw in utility_class_names:
            n = (raw or "").strip()
            if n and n not in seen:
                seen[n] = None
        sigs.utility_classes = list(seen.keys())

    return sigs
