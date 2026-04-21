"""
Blueprint Architecture Planner — Phase 4.5 / Gate A.5

Deterministic mapper that transforms IR + EnhancedVariableRegistry into a
holistic Java project blueprint JSON.  No LLM calls — purely rule-based.

The blueprint becomes the single source of truth for downstream phases:
  • ServiceGenerator (Gate B) — architecture-aware code generation
  • GateDIntegration (Gate D) — architecture-aware compilation healing
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from utils.type_mapper import TypeMapper

from utils.naming_utils import NamingUtils

logger = logging.getLogger(__name__)

# ── Module-level constants ──────────────────────────────────────────────────

BLUEPRINT_SCHEMA_VERSION: str = "1.0"
"""Non-empty version stamp present on every blueprint for schema detection."""

EXCLUDED_PARAGRAPH_TYPES: frozenset = frozenset(
    {"EXIT", "GOBACK", "SECTION_TERMINUS", "DECLARATIVE"}
)
"""Single source of truth for paragraph exclusion — import this constant
everywhere paragraph filtering is applied.  Never restate the set inline."""

CONSOLIDATION_THRESHOLD: int = 3
"""Minimum number of simple records required to trigger consolidation into
a single WorkingStorage entity."""


def _pascal_case(name: str) -> str:
    """Convenience wrapper around NamingUtils.to_pascal_case."""
    return NamingUtils.to_pascal_case(name)


def _camel_case(name: str) -> str:
    """Convenience wrapper around NamingUtils.to_camel_case."""
    return NamingUtils.to_camel_case(name)


def _generate_package_name(program_name: str, config: Dict[str, Any]) -> str:
    """Generate a sanitized Java package name from the program name + config."""
    package_name = program_name.lower().replace("-", "").replace("_", "")
    base = config.get("base_package", "com.company")
    if "." in base:
        base = base.rsplit(".", 1)[0]
    full_package = f"{base}.{package_name}"
    # Sanitize: only lowercase letters, digits, dots
    return re.sub(r"[^a-z0-9.]", "", full_package)


# ── BlueprintPlanner ────────────────────────────────────────────────────────


class BlueprintPlanner:
    """Pure deterministic mapper: IR + EVR -> Java project blueprint JSON."""

    def __init__(self, config: Dict[str, Any]):
        """
        Args:
            config: Generation config dict (for base_package, group_id, etc.)
        """
        self.config = config
        self._type_mapper = TypeMapper()

    # ── Public entry point ──────────────────────────────────────────────────

    def plan(
        self,
        ir_data: Dict[str, Any],
        variable_registry: "EnhancedVariableRegistry",
        program_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Produce a complete Java blueprint from IR + registry.

        Returns:
            Blueprint dict with keys: blueprint_version, artifact_type,
            base_package, entities, enums, config_classes, services,
            batch_jobs, cics_metadata, file_entity_map, registry_metadata,
            control_flow_patterns, consolidation_map

        Raises:
            ValueError: If *variable_registry* is ``None`` or not immutable.
                        The exception from ``validate_immutability()`` is
                        intentionally **not** caught here — the caller
                        (``generate_blueprints()``) is responsible for
                        handling it per Req 12 AC5.
        """
        # ── Validate preconditions ──────────────────────────────────────
        if variable_registry is None:
            raise ValueError(
                "variable_registry must not be None — "
                "BlueprintPlanner requires a finalized EVR"
            )
        # Let ValueError propagate if registry is not immutable.
        variable_registry.validate_immutability()

        program_name: str = ir_data["program_name"]
        base_package: str = _generate_package_name(program_name, self.config)

        # Step 1: Detect artifact type from I/O patterns
        artifact_type: str = self.detect_artifact_type(ir_data)

        # Step 2: Analyze COBOL patterns (lookups, enums, batch loops, etc.)
        patterns: Dict[str, Any] = self._analyze_patterns(ir_data)

        # Step 3: Map IR to blueprint skeleton (deterministic, no LLM).
        # Returns the skeleton AND the consolidation context so that
        # Steps 8-9 have access to simple_records / consolidation_occurred.
        skeleton, simple_records, consolidation_occurred = self._map_ir_to_blueprint(
            ir_data, artifact_type, base_package, patterns, variable_registry
        )

        # Step 4: Compute persistence for each entity
        self._compute_entity_persistence(skeleton, ir_data)

        # Step 5: Build file->entity mapping
        skeleton["file_entity_map"] = self._build_file_entity_map(
            ir_data, skeleton["entities"], skeleton["cics_metadata"]
        )

        # Step 6: Attach business keys to persistent entities
        self._attach_business_keys(skeleton, ir_data, variable_registry)

        # Step 7: Enrich methods with CICS operation semantics
        self._enrich_methods_with_cics_operations(skeleton)

        # Step 8: Rewrite phantom required_classes after consolidation.
        self._rewrite_consolidated_references(skeleton, simple_records, program_name)

        # Step 9: Populate consolidation_map for downstream EVR ownership
        # translation.  Gate B.1 prompt builder uses this map to resolve
        # stale EVR ownership references to the merged entity name.
        if consolidation_occurred:
            consolidated_entity_name = f"{_pascal_case(program_name)}WorkingStorage"
            skeleton["consolidation_map"] = {
                rec.get("name", "") if isinstance(rec, dict) else getattr(rec, "name", ""):
                    consolidated_entity_name
                for rec in simple_records
            }
        else:
            skeleton["consolidation_map"] = {}

        # Step 10: Stamp schema version
        skeleton["blueprint_version"] = BLUEPRINT_SCHEMA_VERSION

        return skeleton

    # ── Step 1: Artifact type detection ─────────────────────────────────────

    def detect_artifact_type(self, ir_data: Dict[str, Any]) -> str:
        """
        Classify IR as exactly one of ``CLI_APP``, ``SPRING_BATCH_JOB``,
        or ``REST_SERVICE`` based on I/O patterns.

        Decision logic:
        1. If batch processing patterns (PERFORM…UNTIL with file reads,
           or INPUT + OUTPUT files) -> SPRING_BATCH_JOB
        2. If CICS commands present -> REST_SERVICE
        3. Otherwise -> CLI_APP
        """
        io_files = ir_data.get("io", {}).get("files", [])

        has_input = any(f.get("role") == "INPUT" for f in io_files)
        has_output = any(f.get("role") == "OUTPUT" for f in io_files)
        has_file_io = len(io_files) > 0

        # Check for DISPLAY/ACCEPT statements (interactive CLI behaviour)
        has_display_or_accept = self._has_display_or_accept_statements(ir_data)

        # Interactive CLI with no/minimal file I/O -> CLI_APP
        if has_display_or_accept and not has_file_io:
            return "CLI_APP"
        if has_display_or_accept and len(io_files) <= 1:
            return "CLI_APP"

        # Traditional batch: both input and output files
        if has_input and has_output:
            return "SPRING_BATCH_JOB"

        # CICS online programs -> REST services
        metadata = ir_data.get("metadata", {})
        if metadata.get("uses_cics", False):
            return "REST_SERVICE"

        # Fallback: check for DFHCOMMAREA in data model records (a strong
        # CICS indicator that may not be reflected in metadata.uses_cics).
        records = ir_data.get("data_model", {}).get("records", [])
        for rec in records:
            if "DFHCOMMAREA" in rec.get("name", "").upper():
                return "REST_SERVICE"

        return "CLI_APP"

    # ── Step 2: Pattern analysis ────────────────────────────────────────────

    def _analyze_patterns(self, ir_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract lookups, enums, static_data, batch_loops, and
        evaluate_strategies from IR data.

        Returns:
            dict with keys: lookups (set), enums (set), static_data (set),
            batch_loops (dict), evaluate_strategies (list)
        """
        patterns: Dict[str, Any] = {
            "lookups": set(),
            "enums": set(),
            "static_data": set(),
            "batch_loops": {},
            "evaluate_strategies": [],
        }

        records = ir_data.get("data_model", {}).get("records", [])
        condition_names: Dict[str, List[str]] = {}

        # ── Scan records ────────────────────────────────────────────────
        for rec in records:
            rec_name = rec.get("name", "")

            # Level-88 conditions -> enums
            conditions = rec.get("conditions", [])
            for condition in conditions:
                parent_field = condition.get("parent_field")
                cond_name = condition.get("name")
                if parent_field and cond_name:
                    condition_names.setdefault(parent_field, []).append(cond_name)
                    patterns["enums"].add(parent_field)

            # Also check fields for level-88 children
            for field in rec.get("fields", []):
                field_name = field.get("name", "")
                field_conditions = field.get("conditions", [])
                if len(field_conditions) >= 2:
                    patterns["enums"].add(field_name)
                    for fc in field_conditions:
                        fc_name = fc.get("name", "")
                        if fc_name:
                            condition_names.setdefault(field_name, []).append(fc_name)

            # Static reference data: REDEFINES + VALUE
            if rec.get("redefines") and rec.get("value"):
                patterns["static_data"].add(rec.get("redefines"))

        # ── Scan control flow paragraphs ────────────────────────────────
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        for para in paragraphs:
            para_name = para.get("name", "")
            statements = para.get("statements", [])

            for stmt_idx, stmt in enumerate(statements):
                stype = self._get_stmt_attr(stmt, "stype", "").upper()
                verb = self._get_stmt_attr(stmt, "verb", "").upper()

                # EVALUATE statements -> evaluate_strategies
                if stype == "EVALUATE":
                    eval_info = self._analyze_evaluate_statement(
                        stmt, statements[stmt_idx:], condition_names
                    )
                    if eval_info:
                        eval_info["paragraph"] = para_name
                        patterns["evaluate_strategies"].append(eval_info)

                # SEARCH verbs -> lookups
                if verb in ("SEARCH", "SEARCH ALL"):
                    table_name = self._extract_table_from_search(stmt)
                    if table_name:
                        patterns["lookups"].add(table_name)

                # PERFORM … UNTIL -> batch_loops
                if verb == "PERFORM" and "UNTIL" in str(stmt).upper():
                    target_para = (
                        stmt.get("target")
                        if isinstance(stmt, dict)
                        else getattr(stmt, "target", None)
                    )
                    if target_para:
                        patterns["batch_loops"][para_name] = target_para

        return patterns

    # ── Step 3: Map IR to blueprint skeleton ───────────────────────────────

    def _map_ir_to_blueprint(
        self,
        ir_data: Dict[str, Any],
        artifact_type: str,
        base_package: str,
        patterns: Dict[str, Any],
        variable_registry: "EnhancedVariableRegistry",
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], bool]:
        """
        Map IR records to Java entities and paragraphs to service methods.

        Returns:
            3-tuple ``(skeleton, simple_records, consolidation_occurred)``
            so that ``plan()`` Steps 8-9 have access to consolidation context.
        """
        program_name = ir_data.get("program_name", "UNKNOWN")
        records = ir_data.get("data_model", {}).get("records", [])

        entities: List[Dict[str, Any]] = []
        simple_records: List[Dict[str, Any]] = []
        complex_records: List[Dict[str, Any]] = []
        config_classes: List[Dict[str, Any]] = []
        seen_record_names: Set[str] = set()

        # Phase 0.5: Build shared copybook exclusion set
        shared_copybook_names: Set[str] = set()
        for rec in records:
            rec_meta = rec.get("metadata", {}) if isinstance(rec, dict) else {}
            if rec_meta.get("is_shared_copybook", False):
                rec_name = rec.get("name", "") if isinstance(rec, dict) else ""
                if rec_name:
                    shared_copybook_names.add(rec_name.upper())

        # Phase 1: Classify records — every level-01 record falls into
        # exactly one category (Req 2 AC6)
        for rec in records:
            rec_level = rec.get("level", 0) if isinstance(rec, dict) else 0
            if rec_level != 1:
                continue

            rec_name = rec.get("name", "") if isinstance(rec, dict) else ""
            if not rec_name:
                continue

            # Req 2.4: Skip duplicate record names (first occurrence wins)
            if rec_name in seen_record_names:
                continue
            seen_record_names.add(rec_name)

            # Shared copybooks bypass consolidation (Req 4.1, 4.2)
            rec_meta = rec.get("metadata", {}) if isinstance(rec, dict) else {}
            if rec_name.upper() in shared_copybook_names:
                entity = self._create_entity_from_record(
                    rec, patterns, variable_registry
                )
                entity["is_shared_copybook"] = True
                entities.append(entity)
                continue

            # Lookup / static_data -> config class
            if rec_name in patterns.get("lookups", set()) or \
               rec_name in patterns.get("static_data", set()):
                config_classes.append({
                    "name": _pascal_case(rec_name),
                    "mapped_from_record": rec_name,
                    "type": "config",
                })
                continue

            # Simple vs complex classification
            if self._is_simple_record(rec, patterns):
                simple_records.append(rec)
            else:
                complex_records.append(rec)

        # Phase 2: Consolidation decision
        consolidation_occurred = False
        if len(simple_records) >= CONSOLIDATION_THRESHOLD:
            consolidated_entity, _ = self._consolidate_entities(
                simple_records, variable_registry, program_name
            )
            entities.append(consolidated_entity)
            consolidation_occurred = True
        else:
            # Below threshold: each simple record becomes its own entity
            # with is_persistent=False (Req 3.2)
            for rec in simple_records:
                entity = self._create_entity_from_record(
                    rec, patterns, variable_registry
                )
                entity["is_persistent"] = False
                entities.append(entity)

        # Phase 3: Process complex records
        for rec in complex_records:
            entity = self._create_entity_from_record(
                rec, patterns, variable_registry
            )
            entities.append(entity)

        # Phase 4: Map qualifying paragraphs to service methods
        # Use EXCLUDED_PARAGRAPH_TYPES constant (Req 5.1, 5.2)
        service_name = f"{_pascal_case(program_name)}Service"
        methods: List[Dict[str, Any]] = []
        service_registry_enhanced = True

        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        for para in paragraphs:
            para_type = para.get("type", "")
            if para_type in EXCLUDED_PARAGRAPH_TYPES:
                continue
            para_name = para.get("name", "")
            method = self._map_method_from_registry(
                para_name, para, variable_registry, patterns, entities
            )
            if not method.get("registry_enhanced", True):
                service_registry_enhanced = False
            methods.append(method)

        cics_metadata = self._extract_cics_metadata(ir_data, entities)

        skeleton: Dict[str, Any] = {
            "artifact_type": artifact_type,
            "base_package": base_package,
            "entities": entities,
            "enums": [],
            "config_classes": config_classes,
            "services": [
                {
                    "name": service_name,
                    "methods": methods,
                    "registry_enhanced": service_registry_enhanced,
                }
            ],
            "batch_jobs": [],
            "cics_metadata": cics_metadata,
            "registry_metadata": self._build_registry_metadata(variable_registry),
            "control_flow_patterns": {},
        }

        return skeleton, simple_records, consolidation_occurred

    # ── Entity creation from a single record ────────────────────────────────

    def _create_entity_from_record(
        self,
        record: Dict[str, Any],
        patterns: Dict[str, Any],
        variable_registry: "EnhancedVariableRegistry",
    ) -> Dict[str, Any]:
        """
        Create an entity dict from a single IR record with EVR field type
        resolution.  Falls back to ``"String"`` and ``registry_enhanced=False``
        when no EVR mapping exists (Req 2.2, 2.3).
        """
        rec_name = record.get("name", "")
        entity_name = _pascal_case(rec_name)
        fields: List[Dict[str, Any]] = []
        boolean_methods: List[Dict[str, Any]] = []
        virtual_views: List[Dict[str, Any]] = []
        registry_enhanced = True
        seen_field_names: Set[str] = set()

        # Process fields from the record
        rec_fields = record.get("fields", [])
        for field in rec_fields:
            field_name_cobol = field.get("name", "")
            if not field_name_cobol:
                continue

            java_field_name = _camel_case(field_name_cobol)
            # Ensure unique field names (Req 3.3)
            if java_field_name in seen_field_names:
                java_field_name = f"{java_field_name}{len(seen_field_names)}"
            seen_field_names.add(java_field_name)

            pic_clause = field.get("pic", "") or field.get("picture", "") or ""
            cobol_type = field.get("type", "") or pic_clause

            # EVR field type resolution (Req 2.2, 2.3)
            mapping = variable_registry.get_field_mapping_flexible(field_name_cobol)
            if mapping:
                java_type = mapping.domain_type or "String"
            else:
                # Fallback: derive Java type from PIC clause instead of defaulting
                # to String.  A PIC S9(9)V99 should become BigDecimal, not String.
                java_type = self._type_mapper.map_field_type(
                    {"pic": pic_clause, "name": field_name_cobol}
                ) if pic_clause else "String"
                registry_enhanced = False

            # Determine access pattern
            access_pattern = "getter_setter"
            if field.get("redefines"):
                access_pattern = "computed"
            elif field.get("is_read_only", False):
                access_pattern = "read_only"

            # Req 2.5: Every field must have non-empty name, type,
            # cobol_name, cobol_type
            field_def: Dict[str, Any] = {
                "name": java_field_name or "field",
                "type": java_type or "String",
                "cobol_name": field_name_cobol or "UNKNOWN",
                "cobol_type": cobol_type or "PIC X",
                "access_pattern": access_pattern,
            }
            fields.append(field_def)

            # Level-88 conditions -> boolean methods
            conditions = field.get("conditions", [])
            for cond in conditions:
                cond_name = cond.get("name", "")
                if cond_name:
                    boolean_methods.append({
                        "name": _camel_case(cond_name),
                        "field": java_field_name,
                        "values": cond.get("values", []),
                    })

        # RENAMES -> virtual views
        for field in rec_fields:
            if field.get("renames"):
                virtual_views.append({
                    "name": _camel_case(field.get("name", "")),
                    "renames": field.get("renames"),
                })

        entity: Dict[str, Any] = {
            "name": entity_name or "UnknownEntity",
            "mapped_from_record": rec_name,
            "fields": fields,
            "boolean_methods": boolean_methods,
            "virtual_views": virtual_views,
            "is_persistent": False,
            "business_keys": [],
            "registry_enhanced": registry_enhanced,
            "is_shared_copybook": False,
        }
        return entity

    # ── Entity consolidation ────────────────────────────────────────────────

    def _consolidate_entities(
        self,
        simple_records: List[Dict[str, Any]],
        variable_registry: "EnhancedVariableRegistry",
        program_name: str,
    ) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """
        Merge simple records into a single ``{PascalCase}WorkingStorage``
        entity.  Returns ``(entity, consolidation_map)``.

        Precondition: ``len(simple_records) >= CONSOLIDATION_THRESHOLD``.
        """
        consolidated_name = f"{_pascal_case(program_name)}WorkingStorage"
        fields: List[Dict[str, Any]] = []
        seen_field_names: Set[str] = set()
        registry_enhanced = True
        consolidation_map: Dict[str, str] = {}

        for rec in simple_records:
            rec_name = rec.get("name", "") if isinstance(rec, dict) else ""
            consolidation_map[rec_name] = consolidated_name

            rec_fields = rec.get("fields", []) if isinstance(rec, dict) else []
            for field in rec_fields:
                field_name_cobol = field.get("name", "")
                if not field_name_cobol:
                    continue

                java_field_name = _camel_case(field_name_cobol)
                # Req 3.3: No duplicate field names in consolidated entity
                if java_field_name in seen_field_names:
                    java_field_name = f"{java_field_name}{len(seen_field_names)}"
                seen_field_names.add(java_field_name)

                pic_clause = field.get("pic", "") or field.get("picture", "") or ""
                cobol_type = field.get("type", "") or pic_clause

                # EVR field type resolution
                mapping = variable_registry.get_field_mapping_flexible(field_name_cobol)
                if mapping:
                    java_type = mapping.domain_type or "String"
                else:
                    # Fallback: derive Java type from PIC clause
                    java_type = self._type_mapper.map_field_type(
                        {"pic": pic_clause, "name": field_name_cobol}
                    ) if pic_clause else "String"
                    registry_enhanced = False

                fields.append({
                    "name": java_field_name or "field",
                    "type": java_type or "String",
                    "cobol_name": field_name_cobol or "UNKNOWN",
                    "cobol_type": cobol_type or "PIC X",
                    "access_pattern": "getter_setter",
                })

        entity: Dict[str, Any] = {
            "name": consolidated_name,
            "mapped_from_record": "CONSOLIDATED",
            "fields": fields,
            "boolean_methods": [],
            "virtual_views": [],
            "is_persistent": False,  # Req 6.9: WorkingStorage always non-persistent
            "business_keys": [],
            "registry_enhanced": registry_enhanced,
            "is_shared_copybook": False,
        }
        return entity, consolidation_map

    # ── Simple record classification ────────────────────────────────────────

    @staticmethod
    def _is_simple_record(record: Dict[str, Any], patterns: Dict[str, Any]) -> bool:
        """
        A record is 'simple' if it has at most one field and no nested
        children (groups).
        """
        fields = record.get("fields", [])
        if len(fields) > 1:
            return False
        # Check for nested children (group items)
        for f in fields:
            if f.get("children") or f.get("fields"):
                return False
        return True

    # ── Method mapping from registry ────────────────────────────────────────

    def _map_method_from_registry(
        self,
        para_name: str,
        paragraph: Dict[str, Any],
        variable_registry: "EnhancedVariableRegistry",
        patterns: Dict[str, Any],
        entities: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Map a qualifying paragraph to a service method with
        registry-enhanced constraints.
        """
        method_name = _camel_case(para_name)
        method_registry_enhanced = True

        # Determine parameters from EVR enhanced method constraints
        parameters: List[Dict[str, Any]] = []
        constraints = getattr(variable_registry, "enhanced_method_constraints", {})
        method_constraint = constraints.get(para_name, {})

        if method_constraint:
            for param_name, param_info in method_constraint.get(
                "type_validation_rules", {}
            ).items():
                parameters.append({
                    "name": _camel_case(param_name),
                    "type": param_info if isinstance(param_info, str) else "String",
                    "cobol_name": param_name,
                })
        else:
            method_registry_enhanced = False

        # Determine required_classes from paragraph's variable references
        required_classes: List[str] = []
        entity_names = {e["name"] for e in entities}
        statements = paragraph.get("statements", [])
        for stmt in statements:
            refs = []
            if isinstance(stmt, dict):
                refs = stmt.get("variable_references", [])
            for ref in refs:
                ref_name = ref if isinstance(ref, str) else ref.get("name", "")
                pascal_ref = _pascal_case(ref_name)
                if pascal_ref in entity_names and pascal_ref not in required_classes:
                    required_classes.append(pascal_ref)

        # Determine role for batch processing
        role = None
        batch_loops = patterns.get("batch_loops", {})
        if para_name in batch_loops.values():
            role = "ITEM_PROCESSOR"

        return {
            "name": method_name,
            "mapped_from_paragraph": para_name,
            "return_type": "void",
            "parameters": parameters,
            "required_classes": required_classes,
            "cics_intent": [],
            "role": role,
            "registry_enhanced": method_registry_enhanced,
        }

    # ── Step 4: Persistence computation ────────────────────────────────────

    def _compute_entity_persistence(
        self,
        skeleton: Dict[str, Any],
        ir_data: Dict[str, Any],
    ) -> None:
        """
        Set ``is_persistent`` on every entity using the persistence
        decision chain (FD -> CICS repo -> INDEXED -> CICS heuristic -> False).

        Mutates *skeleton["entities"]* in place.
        Req 6.9: WorkingStorage consolidated entity is ALWAYS non-persistent.
        """
        # Pre-compute lookup sets
        records = ir_data.get("data_model", {}).get("records", [])
        fd_record_names: Set[str] = set()
        for rec in records:
            section = rec.get("metadata", {}).get("section", "") if isinstance(rec, dict) else ""
            if isinstance(section, str) and section.upper().startswith("FD"):
                rec_name = rec.get("name", "").upper()
                if rec_name:
                    fd_record_names.add(rec_name)

        # CICS repo entities
        cics_repos = skeleton.get("cics_metadata", {}).get("repositories", [])
        cics_repo_entity_names: Set[str] = set()
        for repo in cics_repos:
            ename = repo.get("entity_name", "") or repo.get("target_entity", "")
            if ename:
                cics_repo_entity_names.add(ename)

        # INDEXED file records
        indexed_record_names: Set[str] = set()
        io_files = ir_data.get("io", {}).get("files", [])
        for f in io_files:
            org = f.get("organization", "").upper() if isinstance(f.get("organization"), str) else ""
            if "INDEXED" in org:
                frec = f.get("record", "") or f.get("fd_record", "")
                if frec:
                    indexed_record_names.add(frec.upper())

        # CICS heuristic: program uses CICS with file operations
        uses_cics = ir_data.get("metadata", {}).get("uses_cics", False)
        cics_has_file_ops = False
        if uses_cics:
            cics_cmds = ir_data.get("metadata", {}).get("cics_commands", [])
            file_op_types = {"READ", "WRITE", "REWRITE", "DELETE"}
            for cmd in cics_cmds:
                cmd_type = cmd.get("type", "").upper() if isinstance(cmd, dict) else ""
                if cmd_type in file_op_types:
                    cics_has_file_ops = True
                    break

        for entity in skeleton.get("entities", []):
            # Req 6.9: WorkingStorage is ALWAYS non-persistent
            if entity.get("mapped_from_record") == "CONSOLIDATED" or \
               entity.get("name", "").endswith("WorkingStorage"):
                entity["is_persistent"] = False
                continue

            rec_name = entity.get("mapped_from_record", "").upper()
            entity_name = entity.get("name", "")
            persistent = False

            # Decision chain — first match wins (Req 6.7)
            if rec_name in fd_record_names:
                persistent = True
            elif entity_name in cics_repo_entity_names:
                persistent = True
            elif rec_name in indexed_record_names:
                persistent = True
            elif cics_has_file_ops and entity_name.endswith("Record") \
                    and not entity_name.startswith("Working") \
                    and not entity_name.startswith("Ws"):
                persistent = True

            entity["is_persistent"] = persistent

    # ── Step 5: File->entity mapping ────────────────────────────────────────

    def _build_file_entity_map(
        self,
        ir_data: Dict[str, Any],
        entities: List[Dict[str, Any]],
        cics_metadata: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Build deterministic file->entity mapping from FD section records,
        SELECT clauses, and CICS commands.

        Req 17.1-17.4: Every entry's ``entity`` references an entity in
        ``blueprint["entities"]``, and ``source`` is one of
        ``"FD"``, ``"SELECT"``, ``"CICS"``, ``"CICS_REPO"``.
        """
        file_entity_map: Dict[str, Any] = {}
        entity_name_set = {e["name"] for e in entities}
        # Build record->entity lookup
        record_to_entity: Dict[str, str] = {}
        for e in entities:
            mapped = e.get("mapped_from_record", "")
            if mapped and mapped != "CONSOLIDATED":
                record_to_entity[mapped.upper()] = e["name"]

        records = ir_data.get("data_model", {}).get("records", [])

        # FD section records -> source "FD"
        for rec in records:
            section = rec.get("metadata", {}).get("section", "") if isinstance(rec, dict) else ""
            if isinstance(section, str) and section.upper().startswith("FD"):
                rec_name = rec.get("name", "")
                entity_name = record_to_entity.get(rec_name.upper())
                if entity_name and entity_name in entity_name_set:
                    file_key = section.replace("FD-", "").replace("FD", "") or rec_name
                    file_entity_map[file_key] = {
                        "entity": entity_name,
                        "record": rec_name,
                        "source": "FD",
                    }

        # SELECT clauses -> source "SELECT"
        io_files = ir_data.get("io", {}).get("files", [])
        for f in io_files:
            file_name = f.get("name", "") or f.get("file_name", "")
            fd_record = f.get("record", "") or f.get("fd_record", "")
            if fd_record:
                entity_name = record_to_entity.get(fd_record.upper())
                if entity_name and entity_name in entity_name_set:
                    if file_name not in file_entity_map:
                        file_entity_map[file_name] = {
                            "entity": entity_name,
                            "record": fd_record,
                            "source": "SELECT",
                        }

        # CICS commands -> source "CICS"
        cics_commands = ir_data.get("metadata", {}).get("cics_commands", [])
        for cmd in cics_commands:
            if not isinstance(cmd, dict):
                continue
            cics_file = cmd.get("file", "") or cmd.get("dataset", "")
            if not cics_file:
                continue
            # Try to match CICS file to an entity via fuzzy name matching
            matched_entity = self._match_cics_file_to_entity(
                cics_file, entities
            )
            if matched_entity and matched_entity in entity_name_set:
                if cics_file not in file_entity_map:
                    file_entity_map[cics_file] = {
                        "entity": matched_entity,
                        "record": cics_file,
                        "source": "CICS",
                    }

        # CICS repositories -> source "CICS_REPO"
        repos = cics_metadata.get("repositories", [])
        for repo in repos:
            repo_file = repo.get("cics_file", "") or repo.get("file_name", "")
            entity_name = repo.get("entity_name", "") or repo.get("target_entity", "")
            if repo_file and entity_name and entity_name in entity_name_set:
                if repo_file not in file_entity_map:
                    file_entity_map[repo_file] = {
                        "entity": entity_name,
                        "record": repo_file,
                        "source": "CICS_REPO",
                    }

        return file_entity_map

    # ── Step 6: Business key attachment ────────────────────────────────────

    def _attach_business_keys(
        self,
        skeleton: Dict[str, Any],
        ir_data: Dict[str, Any],
        variable_registry: "EnhancedVariableRegistry",
    ) -> None:
        """
        Attach business keys to persistent entities from RECORD KEY,
        ALTERNATE KEY, CICS RIDFLD, and field heuristics.

        Req 7.1-7.5: Every persistent entity gets a ``business_keys`` list.
        Each key has ``field``, ``cobol_name``, ``type``, ``is_primary``.
        """
        # Build record->entity lookup for persistent entities
        persistent_entities: Dict[str, Dict[str, Any]] = {}
        for entity in skeleton.get("entities", []):
            if entity.get("is_persistent"):
                rec_name = entity.get("mapped_from_record", "").upper()
                persistent_entities[rec_name] = entity
                # Ensure business_keys list exists
                if "business_keys" not in entity:
                    entity["business_keys"] = []

        io_files = ir_data.get("io", {}).get("files", [])

        # RECORD KEY -> source "RECORD_KEY"
        for f in io_files:
            record_key = f.get("record_key") or f.get("key")
            fd_record = (f.get("record", "") or f.get("fd_record", "")).upper()
            if record_key and fd_record in persistent_entities:
                entity = persistent_entities[fd_record]
                key_name = record_key if isinstance(record_key, str) else record_key.get("name", "")
                if key_name:
                    java_field = _camel_case(key_name)
                    # Resolve type from EVR
                    mapping = variable_registry.get_field_mapping_flexible(key_name)
                    java_type = mapping.domain_type if mapping else "String"
                    entity["business_keys"].append({
                        "field": java_field,
                        "cobol_name": key_name,
                        "type": java_type or "String",
                        "source": "RECORD_KEY",
                        "is_primary": True,
                    })

            # ALTERNATE KEY -> source "ALTERNATE_KEY"
            alt_keys = f.get("alternate_keys", []) or f.get("alternate_record_keys", [])
            if fd_record in persistent_entities:
                entity = persistent_entities[fd_record]
                for alt_key in alt_keys:
                    alt_name = alt_key if isinstance(alt_key, str) else alt_key.get("name", "")
                    if alt_name:
                        java_field = _camel_case(alt_name)
                        mapping = variable_registry.get_field_mapping_flexible(alt_name)
                        java_type = mapping.domain_type if mapping else "String"
                        entity["business_keys"].append({
                            "field": java_field,
                            "cobol_name": alt_name,
                            "type": java_type or "String",
                            "source": "ALTERNATE_KEY",
                            "is_primary": False,
                        })

        # CICS RIDFLD -> source "CICS_RIDFLD"
        cics_commands = ir_data.get("metadata", {}).get("cics_commands", [])
        for cmd in cics_commands:
            if not isinstance(cmd, dict):
                continue
            ridfld = cmd.get("ridfld") or cmd.get("RIDFLD")
            cics_file = cmd.get("file", "") or cmd.get("dataset", "")
            if not ridfld or not cics_file:
                continue

            # Match CICS file to a persistent entity
            for entity in skeleton.get("entities", []):
                if not entity.get("is_persistent"):
                    continue
                entity_name = entity.get("name", "")
                # Fuzzy match: CICS file name appears in entity name
                if self._fuzzy_match_name(cics_file, entity_name):
                    ridfld_name = ridfld if isinstance(ridfld, str) else ridfld.get("name", "")
                    if ridfld_name:
                        java_field = _camel_case(ridfld_name)
                        mapping = variable_registry.get_field_mapping_flexible(ridfld_name)
                        java_type = mapping.domain_type if mapping else "String"
                        # Avoid duplicate keys
                        existing = {k["cobol_name"] for k in entity.get("business_keys", [])}
                        if ridfld_name not in existing:
                            entity["business_keys"].append({
                                "field": java_field,
                                "cobol_name": ridfld_name,
                                "type": java_type or "String",
                                "source": "CICS_RIDFLD",
                                "is_primary": False,
                            })
                    break

    # ── Step 7: CICS intent enrichment ─────────────────────────────────────

    def _enrich_methods_with_cics_operations(
        self,
        skeleton: Dict[str, Any],
    ) -> None:
        """
        Enrich service methods with CICS operation semantics
        (cics_intent: repository, operation, key).

        Req 9.1-9.5: Methods whose paragraphs perform CICS file operations
        get ``cics_intent`` list attached.  BROWSE patterns collapsed.
        """
        cics_meta = skeleton.get("cics_metadata", {})
        if not cics_meta.get("uses_cics", False):
            return

        paragraph_details = cics_meta.get("paragraph_cics_details", {})
        repos = cics_meta.get("repositories", [])
        entities = skeleton.get("entities", [])
        entity_name_set = {e["name"] for e in entities}

        # Build repo lookup: cics_file -> repo info
        repo_lookup: Dict[str, Dict[str, Any]] = {}
        for repo in repos:
            cics_file = repo.get("cics_file", "") or repo.get("file_name", "")
            if cics_file:
                repo_lookup[cics_file.upper()] = repo

        file_op_types = {"READ", "WRITE", "REWRITE", "DELETE"}
        browse_types = {"STARTBR", "READNEXT", "READPREV", "ENDBR"}

        for service in skeleton.get("services", []):
            for method in service.get("methods", []):
                para_name = method.get("mapped_from_paragraph", "")
                details = paragraph_details.get(para_name, [])
                if not details:
                    continue

                intents: List[Dict[str, Any]] = []
                has_browse = False
                browse_file = ""

                for detail in details:
                    cmd_type = detail.get("type", "").upper() if isinstance(detail, dict) else ""
                    cics_file = (detail.get("file", "") or detail.get("dataset", "")).upper() if isinstance(detail, dict) else ""

                    if cmd_type in file_op_types:
                        repo_info = repo_lookup.get(cics_file, {})
                        target_entity = repo_info.get("entity_name", "") or repo_info.get("target_entity", "")
                        repo_class = repo_info.get("repository_class", "")
                        repo_field = repo_info.get("repository_field", "")

                        # Determine spring operation
                        spring_op_map = {
                            "READ": "findById",
                            "WRITE": "save",
                            "REWRITE": "save",
                            "DELETE": "deleteById",
                        }
                        spring_op = spring_op_map.get(cmd_type, "findById")

                        # Key field from RIDFLD
                        key_field = ""
                        ridfld = detail.get("ridfld") or detail.get("RIDFLD", "")
                        if ridfld:
                            key_field = _camel_case(ridfld) if isinstance(ridfld, str) else ""

                        intent: Dict[str, Any] = {
                            "operation": cmd_type,
                            "target_file": cics_file,
                            "target_entity": target_entity,
                            "key_field": key_field or None,
                            "key_type": "String",
                            "result_wrapper": "Optional" if cmd_type == "READ" else None,
                            "into_variable": detail.get("into") if isinstance(detail, dict) else None,
                            "from_variable": detail.get("from") if isinstance(detail, dict) else None,
                            "spring_operation": spring_op,
                            "repository_field": repo_field or _camel_case(cics_file.lower()) if cics_file else "",
                            "repository_class": repo_class or f"{_pascal_case(cics_file.lower())}Repository" if cics_file else "",
                        }
                        intents.append(intent)

                    elif cmd_type in browse_types:
                        has_browse = True
                        if cics_file:
                            browse_file = cics_file

                # Req 9.5: Collapse BROWSE patterns into single browse intent
                if has_browse and browse_file:
                    repo_info = repo_lookup.get(browse_file, {})
                    target_entity = repo_info.get("entity_name", "") or repo_info.get("target_entity", "")
                    repo_class = repo_info.get("repository_class", "")
                    repo_field = repo_info.get("repository_field", "")

                    intents.append({
                        "operation": "BROWSE",
                        "target_file": browse_file,
                        "target_entity": target_entity,
                        "key_field": None,
                        "key_type": "String",
                        "result_wrapper": "List",
                        "into_variable": None,
                        "from_variable": None,
                        "spring_operation": "findAll",
                        "repository_field": repo_field or _camel_case(browse_file.lower()),
                        "repository_class": repo_class or f"{_pascal_case(browse_file.lower())}Repository",
                    })

                if intents:
                    method["cics_intent"] = intents

    # ── Step 8: Post-consolidation reference rewriting ─────────────────────

    def _rewrite_consolidated_references(
        self,
        skeleton: Dict[str, Any],
        simple_records: List[Dict[str, Any]],
        program_name: str,
    ) -> None:
        """
        Rewrite phantom ``required_classes`` entries that reference
        consolidated record names to reference the WorkingStorage entity.

        Req 10.1-10.4: After rewriting, every class name in every method's
        ``required_classes`` references an entity that exists in the blueprint.
        """
        if not simple_records:
            return

        entity_names = {e["name"] for e in skeleton.get("entities", [])}
        consolidated_name = f"{_pascal_case(program_name)}WorkingStorage"

        # Build mapping from PascalCase record names to consolidated name
        phantom_map: Dict[str, str] = {}
        for rec in simple_records:
            rec_name = rec.get("name", "") if isinstance(rec, dict) else ""
            if rec_name:
                pascal_name = _pascal_case(rec_name)
                # Only rewrite if the pascal name is NOT in entities
                # (i.e., it was consolidated away)
                if pascal_name not in entity_names:
                    phantom_map[pascal_name] = consolidated_name

        if not phantom_map:
            return

        # Rewrite required_classes in all service methods
        for service in skeleton.get("services", []):
            for method in service.get("methods", []):
                required = method.get("required_classes", [])
                rewritten: List[str] = []
                seen: Set[str] = set()
                for cls_name in required:
                    new_name = phantom_map.get(cls_name, cls_name)
                    if new_name not in seen:
                        rewritten.append(new_name)
                        seen.add(new_name)
                method["required_classes"] = rewritten

    # ── CICS metadata extraction ───────────────────────────────────────────

    def _extract_cics_metadata(
        self,
        ir_data: Dict[str, Any],
        entities: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Extract and normalize CICS metadata from IR.

        Req 8.1-8.5: When ``uses_cics`` is True, populate repositories,
        transactional_paragraphs, linked_services, paragraph_cics_ops,
        and paragraph_cics_details.
        """
        metadata = ir_data.get("metadata", {})
        if not metadata.get("uses_cics", False):
            return {"uses_cics": False}

        cics_commands = metadata.get("cics_commands", [])
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])

        # Repositories: CICS files matched to entities via scored fuzzy matching
        repositories: List[Dict[str, Any]] = []
        cics_files_accessed: Set[str] = set()
        seen_repo_files: Set[str] = set()

        for cmd in cics_commands:
            if not isinstance(cmd, dict):
                continue
            cics_file = cmd.get("file", "") or cmd.get("dataset", "")
            if cics_file:
                cics_files_accessed.add(cics_file)
                if cics_file not in seen_repo_files:
                    matched_entity = self._match_cics_file_to_entity(
                        cics_file, entities
                    )
                    if matched_entity:
                        seen_repo_files.add(cics_file)
                        repo_class = f"{matched_entity}Repository"
                        repo_field = _camel_case(matched_entity) + "Repository"
                        repositories.append({
                            "cics_file": cics_file,
                            "entity_name": matched_entity,
                            "target_entity": matched_entity,
                            "repository_class": repo_class,
                            "repository_field": repo_field,
                        })

        # Transactional paragraphs: paragraphs containing SYNCPOINT commands
        transactional_paragraphs: List[str] = []
        paragraph_cics_ops: Dict[str, List[str]] = {}
        paragraph_cics_details: Dict[str, List[Dict[str, Any]]] = {}

        for para in paragraphs:
            para_name = para.get("name", "")
            statements = para.get("statements", [])
            ops: List[str] = []
            details: List[Dict[str, Any]] = []
            has_syncpoint = False

            for stmt in statements:
                if not isinstance(stmt, dict):
                    continue
                stype = stmt.get("stype", "").upper()
                verb = stmt.get("verb", "").upper()

                # Check for CICS commands in statements
                cics_cmd_type = stmt.get("cics_type", "") or stmt.get("command_type", "")
                if cics_cmd_type:
                    cics_cmd_type = cics_cmd_type.upper()
                    ops.append(cics_cmd_type)
                    details.append({
                        "type": cics_cmd_type,
                        "file": stmt.get("file", ""),
                        "dataset": stmt.get("dataset", ""),
                        "ridfld": stmt.get("ridfld", ""),
                        "into": stmt.get("into", ""),
                        "from": stmt.get("from", ""),
                        "program": stmt.get("program", ""),
                    })
                    if cics_cmd_type == "SYNCPOINT":
                        has_syncpoint = True

                # Also check for EXEC CICS in verb/stype
                if "CICS" in stype or "CICS" in verb:
                    cmd_data = stmt.get("data", {}) if isinstance(stmt.get("data"), dict) else {}
                    cmd_type = cmd_data.get("command", "") or cmd_data.get("type", "")
                    if cmd_type:
                        cmd_type = cmd_type.upper()
                        if cmd_type not in ops:
                            ops.append(cmd_type)
                            details.append({
                                "type": cmd_type,
                                "file": cmd_data.get("file", ""),
                                "dataset": cmd_data.get("dataset", ""),
                                "ridfld": cmd_data.get("ridfld", ""),
                                "into": cmd_data.get("into", ""),
                                "from": cmd_data.get("from", ""),
                                "program": cmd_data.get("program", ""),
                            })
                            if cmd_type == "SYNCPOINT":
                                has_syncpoint = True

            if ops:
                paragraph_cics_ops[para_name] = ops
                paragraph_cics_details[para_name] = details
            if has_syncpoint:
                transactional_paragraphs.append(para_name)

        # Also check top-level cics_commands for SYNCPOINT
        for cmd in cics_commands:
            if isinstance(cmd, dict):
                cmd_type = cmd.get("type", "").upper()
                if cmd_type == "SYNCPOINT":
                    para_name = cmd.get("paragraph", "")
                    if para_name and para_name not in transactional_paragraphs:
                        transactional_paragraphs.append(para_name)

        # Linked services: programs referenced by LINK/XCTL commands
        linked_services: List[Dict[str, Any]] = []
        seen_linked: Set[str] = set()
        for cmd in cics_commands:
            if not isinstance(cmd, dict):
                continue
            cmd_type = cmd.get("type", "").upper()
            if cmd_type in ("LINK", "XCTL"):
                program = cmd.get("program", "")
                if program and program not in seen_linked:
                    seen_linked.add(program)
                    linked_services.append({
                        "program": program,
                        "command": cmd_type,
                        "commarea": cmd.get("commarea", ""),
                    })

        # Maps used
        maps_used: List[str] = []
        for cmd in cics_commands:
            if isinstance(cmd, dict):
                map_name = cmd.get("map", "") or cmd.get("mapset", "")
                if map_name and map_name not in maps_used:
                    maps_used.append(map_name)

        return {
            "uses_cics": True,
            "repositories": repositories,
            "transactional_paragraphs": transactional_paragraphs,
            "linked_services": linked_services,
            "maps_used": maps_used,
            "paragraph_cics_ops": paragraph_cics_ops,
            "paragraph_cics_details": paragraph_cics_details,
            "cics_files_accessed": sorted(cics_files_accessed),
            "total_cics_commands": len(cics_commands),
        }

    # ── CICS / file matching helpers ───────────────────────────────────────

    @staticmethod
    def _match_cics_file_to_entity(
        cics_file: str,
        entities: List[Dict[str, Any]],
    ) -> Optional[str]:
        """
        Match a CICS file name to an entity using scored fuzzy matching.
        Returns the best-matching entity name, or ``None``.
        """
        if not cics_file or not entities:
            return None

        cics_upper = cics_file.upper().replace("-", "").replace("_", "")
        best_score = 0
        best_entity: Optional[str] = None

        for entity in entities:
            entity_name = entity.get("name", "")
            rec_name = entity.get("mapped_from_record", "").upper().replace("-", "").replace("_", "")
            entity_upper = entity_name.upper().replace("-", "").replace("_", "")

            # Exact match on record name
            if rec_name == cics_upper:
                return entity_name

            # Substring containment scoring
            score = 0
            if cics_upper in entity_upper:
                score = len(cics_upper) / max(len(entity_upper), 1)
            elif entity_upper in cics_upper:
                score = len(entity_upper) / max(len(cics_upper), 1)
            elif cics_upper in rec_name:
                score = len(cics_upper) / max(len(rec_name), 1)

            if score > best_score and score > 0.3:
                best_score = score
                best_entity = entity_name

        return best_entity

    @staticmethod
    def _fuzzy_match_name(cics_name: str, entity_name: str) -> bool:
        """
        Check if a CICS file/resource name fuzzy-matches an entity name.
        """
        if not cics_name or not entity_name:
            return False
        c = cics_name.upper().replace("-", "").replace("_", "")
        e = entity_name.upper().replace("-", "").replace("_", "")
        return c in e or e in c

    # ── Internal helpers ────────────────────────────────────────────────────

    def _build_registry_metadata(
        self, variable_registry: "EnhancedVariableRegistry"
    ) -> Dict[str, Any]:
        """Build registry_metadata dict from the EVR."""
        ftm = getattr(variable_registry, "field_type_mappings", {})
        tve = getattr(variable_registry, "type_validation_errors", [])
        emc = getattr(variable_registry, "enhanced_method_constraints", {})
        return {
            "total_field_mappings": len(ftm),
            "type_validation_errors": len(tve),
            "enhanced_method_constraints": len(emc),
            "registry_version": getattr(variable_registry, "registry_version", ""),
        }

    @staticmethod
    def _get_stmt_attr(stmt: Any, key: str, default: str = "") -> str:
        """Safely read an attribute from a statement (dict or object)."""
        if isinstance(stmt, dict):
            return stmt.get(key, default)
        return str(getattr(stmt, key, default))

    def _has_display_or_accept_statements(self, ir_data: Dict[str, Any]) -> bool:
        """Check if the procedure division contains DISPLAY or ACCEPT."""
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        for para in paragraphs:
            for stmt in para.get("statements", []):
                stype = self._get_stmt_attr(stmt, "stype", "").upper()
                if stype in ("DISPLAY", "ACCEPT"):
                    return True
        return False

    def _extract_table_from_search(self, stmt: Dict[str, Any]) -> Optional[str]:
        """Extract table name from a SEARCH statement."""
        tokens = stmt.get("tokens", []) if isinstance(stmt, dict) else []
        if len(tokens) > 1:
            return tokens[1]
        return None

    def _analyze_evaluate_statement(
        self,
        evaluate_stmt: Dict[str, Any],
        following_stmts: List[Dict[str, Any]],
        condition_names: Dict[str, List[str]],
    ) -> Optional[Dict[str, Any]]:
        """Analyze an EVALUATE statement for strategy pattern detection."""
        subject = None
        if isinstance(evaluate_stmt, dict):
            subject = evaluate_stmt.get("data", {}).get("subject")
        elif hasattr(evaluate_stmt, "data"):
            subject = evaluate_stmt.data.get("subject")

        if not subject:
            return None

        subject = subject.strip().upper()
        is_true_pattern = subject == "TRUE"

        when_clauses: List[str] = []
        for stmt in following_stmts:
            stype = self._get_stmt_attr(stmt, "stype", "").upper()
            if stype == "WHEN":
                condition = None
                if isinstance(stmt, dict):
                    condition = stmt.get("data", {}).get("condition")
                elif hasattr(stmt, "data"):
                    condition = stmt.data.get("condition")
                if condition:
                    when_clauses.append(condition.strip())
            if stype == "END-EVALUATE":
                break

        if not when_clauses:
            return None

        uses_88_conditions: List[Dict[str, Any]] = []
        for when_cond in when_clauses:
            for field, cond_list in condition_names.items():
                for cond_name in cond_list:
                    if cond_name.upper() in when_cond.upper():
                        uses_88_conditions.append({
                            "condition_name": cond_name,
                            "parent_field": field,
                            "when_clause": when_cond,
                        })

        strategy_type = "if_else_chain"
        if not is_true_pattern and subject in condition_names:
            strategy_type = "switch_or_if_else"

        return {
            "subject": subject,
            "is_true_pattern": is_true_pattern,
            "when_clauses": when_clauses,
            "uses_88_conditions": uses_88_conditions,
            "strategy_type": strategy_type,
            "condition_count": len(when_clauses),
        }
