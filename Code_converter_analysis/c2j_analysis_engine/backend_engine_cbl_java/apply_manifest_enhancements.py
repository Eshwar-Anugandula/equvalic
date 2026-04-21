"""
Apply Manifest Enhancements Script
Integrates analysis-relevant enhancements into the conversion pipeline.

This script:
1. Enhances AST with 88-level condition extraction
2. Enhances AST with improved statement parsing (INSPECT, STRING, ACCEPT, EVALUATE, arithmetic)
3. Adds working storage variable extraction to manifests
4. Adds program classification (MAIN_PROGRAM / SUBPROGRAM)

Note: Java-generation concerns (Spring annotations, method signatures, repositories,
imports, exceptions, utilities, class naming) have been moved to the Java generation repo.
"""

import re
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from core.antlr_ir_builder_enhancements import AntlrIrBuilderEnhancements
from core.blueprint_models import normalize_blueprint_entities
from utils.system_logging import SystemLogger

logger = SystemLogger("apply_manifest_enhancements")


class ManifestEnhancementPipeline:
    """Pipeline to apply analysis-relevant manifest enhancements"""

    def __init__(self):
        self.ir_enhancements = AntlrIrBuilderEnhancements()

    # =========================================================================
    # PUBLIC ENHANCEMENT METHODS (called by batch_orchestrator)
    # =========================================================================

    def enhance_ir_with_conditions(self, ir_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Enhance IR/AST with 88-level condition names.
        Adds condition_names to each field that has 88-level conditions.
        """
        logger.info("🔧 Enhancing AST with 88-level condition names...")

        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])

        for record in records:
            fields = record.get("fields", [])
            conditions = record.get("conditions", [])

            if not conditions:
                continue

            # Map conditions to their parent fields
            condition_map: Dict[str, list] = {}
            for condition in conditions:
                parent = condition.get("parent_field")
                if parent not in condition_map:
                    condition_map[parent] = []
                condition_map[parent].append(condition)

            # Add condition_names to fields
            for field in fields:
                field_name = field.get("name")
                if field_name in condition_map:
                    field_conditions = condition_map[field_name]
                    condition_list = []
                    for cond in field_conditions:
                        method_name = self._generate_condition_method_name(cond.get("name"))
                        cond_info = {
                            "name": cond.get("name"),
                            "method_name": method_name,
                            "values": cond.get("condition_values", []),
                            "parent_field": field_name,
                        }
                        condition_list.append(cond_info)
                    field["condition_names"] = condition_list
                    logger.info(f"   ✅ Added {len(condition_list)} condition names to field {field_name}")

        return ir_data

    def enhance_ir_with_statement_parsing(self, ir_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Enhance IR/AST with better statement parsing:
        INSPECT, STRING, ACCEPT, EVALUATE, arithmetic operations.
        """
        logger.info("🔧 Enhancing AST with improved statement parsing...")

        procedure_div = ir_data.get("procedure_division", {})
        paragraphs = procedure_div.get("paragraphs", [])

        # Build symbol table for type lookups
        symbol_table = self._build_symbol_table(ir_data)
        # Build condition name map
        condition_names = self._build_condition_name_map(ir_data)

        enhanced_count = 0

        for paragraph in paragraphs:
            statements = paragraph.get("statements", [])
            for i, stmt in enumerate(statements):
                stype = stmt.get("stype")

                if stype == "INSPECT":
                    if stmt.get("data", {}).get("raw"):
                        logger.debug("   Found INSPECT statement to enhance")
                        enhanced_count += 1
                elif stype == "STRING":
                    if stmt.get("data", {}).get("raw"):
                        logger.debug("   Found STRING statement to enhance")
                        enhanced_count += 1
                elif stype == "ACCEPT":
                    stmt = self.ir_enhancements._enhance_accept_statement(stmt, symbol_table)
                    statements[i] = stmt
                    enhanced_count += 1
                elif stype == "EVALUATE":
                    stmt = self.ir_enhancements._enhance_evaluate_statement(stmt, condition_names)
                    statements[i] = stmt
                    enhanced_count += 1
                elif stype in ["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"]:
                    stmt = self.ir_enhancements._enhance_arithmetic_operation(stmt, symbol_table)
                    statements[i] = stmt
                    enhanced_count += 1

        logger.info(f"   ✅ Enhanced {enhanced_count} statements")
        return ir_data

    def enhance_manifest_with_working_storage(self, manifest: Dict[str, Any],
                                              ir_data: Dict[str, Any],
                                              program_name: str) -> Dict[str, Any]:
        """Add working storage variables to manifest."""
        logger.info("🔧 Adding working storage variables to manifest...")

        ws_vars = self._extract_working_storage_variables(ir_data, program_name)

        classes = manifest.get("classes", [])
        for cls in classes:
            if cls.get("mapped_from") == program_name and cls.get("type") == "SERVICE":
                cls["working_storage_variables"] = ws_vars
                logger.info(f"   ✅ Added {len(ws_vars)} working storage variables to {cls['name']}")
                break

        return manifest

    def enhance_manifest_with_program_classification(self, manifest: Dict[str, Any],
                                                     ir_data: Dict[str, Any],
                                                     program_name: str) -> Dict[str, Any]:
        """Add program classification (MAIN_PROGRAM / SUBPROGRAM) to manifest."""
        logger.info("🔧 Adding program classification to manifest...")

        classification = self._classify_program_type(ir_data, program_name)

        if "programs" not in manifest:
            manifest["programs"] = []
        manifest["programs"].append(classification)
        logger.info(f"   ✅ Classified {program_name} as {classification['type']}")

        return manifest

    # =========================================================================
    # ANALYSIS HELPER METHODS (inlined from archived BlueprintGeneratorEnhancements)
    # =========================================================================

    def _classify_program_type(self, ir_data: Dict[str, Any],
                               program_name: str) -> Dict[str, Any]:
        """
        Classify program as MAIN_PROGRAM or SUBPROGRAM.
        Criteria: LINKAGE SECTION, PROCEDURE DIVISION USING, GOBACK → SUBPROGRAM
                  STOP RUN → MAIN_PROGRAM
        """
        data_model = ir_data.get("data_model", {})
        has_linkage = any(
            r.get("metadata", {}).get("section") == "LINKAGE"
            for r in data_model.get("records", [])
        )

        # RCA: antlr_ir_builder._extract_using_parameters writes to metadata["using_parameters"],
        # not procedure_division["using_parameters"]. Reading only the latter left manifest
        # has_using_clause false / using_parameters [] for subprograms like BALQUERY.
        procedure_div = ir_data.get("procedure_division", {})
        meta = ir_data.get("metadata", {}) or {}
        if "using_parameters" in meta:
            using_params = meta.get("using_parameters") or []
        else:
            using_params = procedure_div.get("using_parameters") or []
        if not isinstance(using_params, list):
            using_params = []
        has_using = len(using_params) > 0

        has_goback = self._contains_statement_type(ir_data, "GOBACK")

        if has_linkage or has_using or has_goback:
            program_type = "SUBPROGRAM"
            entry_point = False
            termination = "GOBACK"
        else:
            program_type = "MAIN_PROGRAM"
            entry_point = True
            termination = "STOP_RUN"

        return {
            "name": program_name,
            "type": program_type,
            "entry_point": entry_point,
            "has_linkage_section": has_linkage,
            "has_using_clause": has_using,
            "using_parameters": using_params,
            "termination_type": termination,
            "description": f"{'Main program' if program_type == 'MAIN_PROGRAM' else 'Subprogram'} {program_name}",
        }

    def _contains_statement_type(self, ir_data: Dict[str, Any],
                                 statement_type: str) -> bool:
        """Check if IR/AST contains a specific statement type."""
        procedure_div = ir_data.get("procedure_division", {})
        paragraphs = procedure_div.get("paragraphs", [])
        for paragraph in paragraphs:
            for stmt in paragraph.get("statements", []):
                if stmt.get("stype") == statement_type:
                    return True
        return False

    def _extract_working_storage_variables(self, ir_data: Dict[str, Any],
                                           program_name: str) -> List[Dict[str, Any]]:
        """Extract ALL working storage variables for a program (excluding copybook records)."""
        working_storage = []
        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])

        for record in records:
            metadata = record.get("metadata", {})
            if metadata.get("section", "") != "WORKING-STORAGE":
                continue
            if record.get("copybook_source"):
                continue
            var_info = self._create_working_storage_variable_info(record, program_name)
            if var_info:
                working_storage.append(var_info)

        return working_storage

    def _create_working_storage_variable_info(self, record: Dict[str, Any],
                                              program_name: str) -> Optional[Dict[str, Any]]:
        """Create detailed variable information for a working storage record."""
        name = record.get("name")
        if not name:
            return None

        fields = record.get("fields", [])
        is_group = len(fields) > 0 and not any(f.get("pic") for f in fields[:1])

        if is_group:
            return self._create_group_variable_info(record, program_name)
        else:
            return self._create_elementary_variable_info(record, program_name)

    def _create_elementary_variable_info(self, record: Dict[str, Any],
                                         program_name: str) -> Dict[str, Any]:
        """Create info for an elementary working storage variable."""
        name = record.get("name")
        fields = record.get("fields", [])

        pic = None
        usage = None
        initial_value = None
        if fields:
            first_field = fields[0]
            pic = first_field.get("pic")
            usage = first_field.get("usage")
            initial_value = first_field.get("initial_value")

        cobol_type = self._map_cobol_type(pic, usage)

        var_info = {
            "name": name,
            "cobol_type": cobol_type,
            "pic": pic,
            "usage": usage,
            "level": record.get("level", 1),
            "initial_value": initial_value,
            "scope": "working_storage",
            "program": program_name,
        }

        conditions = record.get("conditions", [])
        if conditions:
            var_info["condition_names"] = self._convert_conditions_to_list(conditions, name)

        return var_info

    def _create_group_variable_info(self, record: Dict[str, Any],
                                    program_name: str) -> Dict[str, Any]:
        """Create info for a group working storage variable."""
        name = record.get("name")
        fields = record.get("fields", [])

        var_info = {
            "name": name,
            "cobol_type": "GROUP",
            "level": record.get("level", 1),
            "scope": "working_storage",
            "program": program_name,
            "fields": [],
        }

        for field in fields:
            field_info = {
                "name": field.get("name"),
                "cobol_type": self._map_cobol_type(field.get("pic"), field.get("usage")),
                "pic": field.get("pic"),
                "level": field.get("level"),
                "parent_field": name,
            }
            var_info["fields"].append(field_info)

        return var_info

    @staticmethod
    def _map_cobol_type(pic: Optional[str], usage: Optional[str]) -> str:
        """Map COBOL PIC clause to a generic type descriptor (not Java-specific)."""
        if not pic:
            return "GROUP"

        pic_upper = pic.upper()

        if usage and ("COMP-3" in usage.upper() or "COMPUTATIONAL-3" in usage.upper()):
            return "PACKED_DECIMAL"

        if '9' in pic_upper:
            if 'V' in pic_upper or '.' in pic_upper:
                return "DECIMAL"
            digit_count = pic_upper.count('9')
            if digit_count <= 4:
                return "SHORT_INTEGER"
            elif digit_count <= 9:
                return "INTEGER"
            else:
                return "LARGE_INTEGER"

        if 'X' in pic_upper or 'A' in pic_upper:
            return "ALPHANUMERIC"

        return "ALPHANUMERIC"

    @staticmethod
    def _generate_condition_method_name(condition_name: str) -> str:
        """Generate a clean method name for a condition (e.g., WS-OP-ADD → isOpAdd)."""
        name = condition_name
        if name.startswith("WS-"):
            name = name[3:]
        parts = name.split("-")
        if len(parts) == 1:
            camel = parts[0].lower()
        else:
            camel = parts[0].lower() + "".join(p.capitalize() for p in parts[1:])
        return f"is{camel[0].upper()}{camel[1:]}" if camel else "is"

    def _convert_conditions_to_list(self, conditions: List[Dict],
                                    parent_field: str) -> List[Dict[str, Any]]:
        """Convert IR conditions to a list of condition descriptors."""
        result = []
        for condition in conditions:
            cond_name = condition.get("name")
            values = condition.get("condition_values", [])
            result.append({
                "name": cond_name,
                "method_name": self._generate_condition_method_name(cond_name),
                "values": values,
                "parent_field": parent_field,
            })
        return result

    def _build_symbol_table(self, ir_data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Build symbol table for variable type lookups."""
        symbol_table: Dict[str, Dict[str, Any]] = {}
        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])

        for record in records:
            symbol_table[record.get("name")] = {
                "type": "GROUP",
                "level": record.get("level"),
                "pic": None,
            }
            for field in record.get("fields", []):
                field_name = field.get("name")
                pic = field.get("pic")
                usage = field.get("usage")
                symbol_table[field_name] = {
                    "type": self._map_cobol_type(pic, usage),
                    "pic": pic,
                    "usage": usage,
                    "level": field.get("level"),
                }

        return symbol_table

    def _build_condition_name_map(self, ir_data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Build map of condition names to their descriptors."""
        condition_map: Dict[str, Dict[str, Any]] = {}
        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])

        for record in records:
            for field in record.get("fields", []):
                for cond in field.get("condition_names", []):
                    condition_map[cond["name"]] = cond

        return condition_map
