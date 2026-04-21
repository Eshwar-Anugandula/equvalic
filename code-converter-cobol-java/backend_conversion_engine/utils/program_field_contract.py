"""
Single source of truth for ProgramContext field list and LLM variable mapping.

Both ContextGenerator (Java DTO) and ServiceGenerator (COBOL→Java name map) must use
the same IR walk and naming rules so generated services reference getters that exist.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

from utils.naming_utils import NamingUtils
from utils.type_mapper import TypeMapper


class ProgramFieldContractBuilder:
    """Builds the canonical field list for a program's ProgramContext from IR."""

    def __init__(self) -> None:
        self.naming = NamingUtils()
        self.type_mapper = TypeMapper()

    def build_fields(self, ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])

        fields: List[Dict[str, Any]] = []
        seen_field_names: Set[str] = set()

        for record in records:
            metadata = record.get("metadata", {})
            section = metadata.get("section", "")
            if section and section not in ("WORKING-STORAGE", "LINKAGE"):
                continue

            record_fields = record.get("fields", [])
            if not record_fields:
                continue

            for field in record_fields:
                self._walk_ir_field_tree(field, seen_field_names, fields)

        fields = self._add_sql_fields(fields, ir_data)
        return fields

    def _walk_ir_field_tree(
        self,
        field: Dict[str, Any],
        seen_field_names: Set[str],
        out: List[Dict[str, Any]],
    ) -> None:
        """Depth-first walk: emit elementary leaves; recurse into nested groups."""
        children = field.get("fields") or []
        if children:
            for child in children:
                self._walk_ir_field_tree(child, seen_field_names, out)
            return

        field_name = field.get("name", "")
        if not field_name:
            return

        field_type = (field.get("type") or "").upper()
        if field_type == "GROUP":
            return

        java_name = self.naming.to_camel_case(field_name)
        if java_name in seen_field_names:
            return
        seen_field_names.add(java_name)

        java_type = self.type_mapper.map_field_type(field)
        field_info = {
            "name": java_name,
            "type": java_type,
            "description": f"COBOL: {field_name} PIC {field.get('pic', 'N/A')}",
            "cobol_name": field_name,
            "pic": field.get("pic", ""),
            "level": field.get("level", 1),
        }
        out.append(field_info)

    def _add_sql_fields(
        self, fields: List[Dict[str, Any]], ir_data: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        if not ir_has_sql_statements(ir_data):
            return fields

        fields.append(
            {
                "name": "sqlCode",
                "type": "Integer",
                "description": "SQL return code (0 = success, non-zero = error)",
                "cobol_name": "SQLCODE",
                "pic": "S9(9) COMP",
                "level": 1,
            }
        )
        fields.append(
            {
                "name": "sqlerrmc",
                "type": "String",
                "description": "SQL error message text",
                "cobol_name": "SQLERRMC",
                "pic": "X(70)",
                "level": 1,
            }
        )

        for cursor_def in self._get_cursor_definitions(ir_data):
            fields.append(
                {
                    "name": cursor_def["field_name"],
                    "type": f"java.util.List<{cursor_def['dto_type']}>",
                    "description": f"Cursor result set for {cursor_def['cursor_name']}",
                    "cobol_name": f"{cursor_def['cursor_name']}-RESULTS",
                    "pic": "N/A",
                    "level": 1,
                }
            )

        return fields

    def _get_cursor_definitions(self, ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        definitions = []
        for stmt in self._find_cursor_statements(ir_data):
            original_sql = stmt.get("data", {}).get("original_sql", "")
            parsed_sql = stmt.get("data", {}).get("parsed_sql", {})
            cursor_name = self._extract_cursor_name_from_sql(original_sql) or "CURSOR"
            dto_type = self._get_cursor_dto_type_from_stmt(stmt)
            field_name = self._cursor_field_name(cursor_name, original_sql, parsed_sql)
            definitions.append(
                {
                    "cursor_name": cursor_name,
                    "dto_type": dto_type,
                    "field_name": field_name,
                }
            )
        return definitions

    def _find_cursor_statements(self, ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []

        def find_all(obj: Any) -> None:
            if isinstance(obj, dict):
                if obj.get("stype") == "SQL":
                    if obj.get("data", {}).get("sql_type") == "DECLARE":
                        results.append(obj)
                for value in obj.values():
                    find_all(value)
            elif isinstance(obj, list):
                for item in obj:
                    find_all(item)

        find_all(ir_data)
        return results

    def _get_cursor_dto_type_from_stmt(self, cursor_stmt: Dict[str, Any]) -> str:
        parsed_sql = cursor_stmt.get("data", {}).get("parsed_sql", {})
        original_sql = cursor_stmt.get("data", {}).get("original_sql", "")
        if "DECLARE" in original_sql.upper():
            parts = original_sql.upper().split()
            if "DECLARE" in parts:
                idx = parts.index("DECLARE")
                if idx + 1 < len(parts):
                    cursor_name = parts[idx + 1]
                    cursor_name = (
                        cursor_name.replace("_CURSOR", "")
                        .replace("-CURSOR", "")
                        .replace("CURSOR", "")
                    )
                    if len(cursor_name) <= 2 and cursor_name.startswith("C") and cursor_name[
                        1:
                    ].isdigit():
                        tables = parsed_sql.get("tables", [])
                        if tables:
                            table_name = tables[0]
                            table_name = (
                                table_name.replace("_MASTER", "")
                                .replace("_TABLE", "")
                                .replace("_FILE", "")
                            )
                            return self.naming.to_pascal_case(table_name) + "Result"
                    return self.naming.to_pascal_case(cursor_name)
        tables = parsed_sql.get("tables", [])
        if tables:
            table_name = tables[0]
            table_name = (
                table_name.replace("_MASTER", "")
                .replace("_TABLE", "")
                .replace("_FILE", "")
            )
            return self.naming.to_pascal_case(table_name) + "Result"
        return "CursorResult"

    def _extract_cursor_name_from_sql(self, sql: str) -> Optional[str]:
        if not sql:
            return None
        sql_upper = sql.upper()
        if "DECLARE" in sql_upper:
            parts = sql_upper.split()
            if "DECLARE" in parts:
                idx = parts.index("DECLARE")
                if idx + 1 < len(parts):
                    return parts[idx + 1].strip()
        return None

    def _extract_primary_table_from_cursor_sql(self, sql: str) -> str | None:
        if not sql:
            return None
        sql_upper = sql.upper()
        if "CURSOR FOR" in sql_upper:
            query = sql_upper.split("CURSOR FOR", 1)[1]
        else:
            query = sql_upper
        match = re.search(r"\bFROM\s+(\w+)", query)
        if match:
            return match.group(1).strip()
        return None

    def _cursor_field_name(
        self, cursor_name: str, original_sql: str, parsed_sql: Dict[str, Any]
    ) -> str:
        base_name = cursor_name or ""
        base_name = base_name.replace("_CURSOR", "").replace("-CURSOR", "").replace("CURSOR", "")
        if len(base_name) <= 2 and base_name.startswith("C") and base_name[1:].isdigit():
            base_name = self._extract_primary_table_from_cursor_sql(original_sql) or ""
            if not base_name:
                tables = parsed_sql.get("tables", [])
                base_name = tables[0] if tables else "cursor"
            base_name = (
                base_name.replace("_MASTER", "").replace("_TABLE", "").replace("_FILE", "")
            )
        return self.naming.to_camel_case(base_name) + "Rows"


def _builder() -> ProgramFieldContractBuilder:
    return ProgramFieldContractBuilder()


def build_program_context_fields(ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return the same field list used to render ProgramContext (IR-driven, no program-specific rules)."""
    return _builder().build_fields(ir_data)


def fields_to_variable_mapping(fields: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Build COBOL name → {java_name, type, pic} from the canonical ProgramContext field list.
    Adds cursor aliases (NAME-ROWS) matching NAME-RESULTS for the same Java field.
    """
    mapping: Dict[str, Any] = {}
    for f in fields:
        cobol = f.get("cobol_name")
        if not cobol:
            continue
        mapping[cobol] = {
            "java_name": f["name"],
            "type": f["type"],
            "pic": f.get("pic", ""),
        }

    for f in fields:
        cobol = f.get("cobol_name") or ""
        if cobol.endswith("-RESULTS"):
            cursor_name = cobol[: -len("-RESULTS")]
            if cursor_name:
                mapping[f"{cursor_name}-ROWS"] = {
                    "java_name": f["name"],
                    "type": f["type"],
                    "pic": f.get("pic", ""),
                }

    return mapping


def ir_has_ws_or_linkage_records(ir_data: Dict[str, Any]) -> bool:
    """True if data_model has a non–FILE-section record with fields (empty section allowed)."""
    for record in ir_data.get("data_model", {}).get("records", []):
        metadata = record.get("metadata") or {}
        section = metadata.get("section", "")
        if section and section not in ("WORKING-STORAGE", "LINKAGE"):
            continue
        if record.get("fields"):
            return True
    return False


def ir_has_sql_statements(ir_data: Dict[str, Any]) -> bool:
    """True if any SQL node exists anywhere in IR (aligned with ProgramContext SQL injection)."""

    def find_sql(obj: Any) -> bool:
        if isinstance(obj, dict):
            if obj.get("stype") == "SQL":
                return True
            return any(find_sql(v) for v in obj.values())
        if isinstance(obj, list):
            return any(find_sql(item) for item in obj)
        return False

    return find_sql(ir_data)
