"""
Simple Type Consistency Engine

This version of Gate C runs over the loaded IR files, normalizes any
inconsistent COBOL field -> Java type assignments, and logs the changes.
It is intentionally lightweight: it does not require the full Enhanced
Variable Registry stack or IR AST models, yet it still enforces a single
type contract for each COBOL field before any generator phase begins.
"""

import logging
from dataclasses import dataclass
from typing import Dict, List, Any, Optional

from core.type_mapper import TypeMapper, CobolField

logger = logging.getLogger(__name__)


PRIORITY_SCALE = {
    "BigDecimal": 5,
    "Double": 4,
    "Long": 3,
    "Integer": 3,
    "Boolean": 2,
    "String": 1,
    "Object": 0
}


@dataclass
class ModificationRecord:
    program: str
    record: str
    field: str
    previous_type: str
    normalized_type: str
    reason: str


class TypeConsistencyEngine:
    """Lightweight Gate C implementation that ensures consistent types per field."""

    def __init__(self, type_mapper: Optional[TypeMapper] = None, max_modifications: int = 100):
        self.type_mapper = type_mapper or TypeMapper()
        self.max_modifications = max_modifications
        self.field_type_book: Dict[str, str] = {}

    def enforce(self, ir_files: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """
        Normalize every IR record so that each COBOL field has a single Java type.
        Returns a report describing the changes.
        """
        total_fields = 0
        normalized = 0
        modifications: List[ModificationRecord] = []

        for program_name, ir_data in ir_files.items():
            records = self._extract_records(ir_data)
            for record in records:
                record_name = record.get("name", "<unknown record>")
                for field in record.get("fields", []):
                    field_name = field.get("name")
                    if not field_name:
                        continue

                    total_fields += 1
                    preferred = self._determine_java_type(field)
                    canonical_type = self._update_field_book(field_name, preferred)
                    existing_type = field.get("type")

                    if existing_type != canonical_type:
                        field["type"] = canonical_type
                        normalized += 1
                        if len(modifications) < self.max_modifications:
                            modifications.append(
                                ModificationRecord(
                                    program=program_name,
                                    record=record_name,
                                    field=field_name,
                                    previous_type=existing_type or "<unset>",
                                    normalized_type=canonical_type,
                                    reason="normalized to canonical type"
                                )
                            )

        report = {
            "programs_analyzed": len(ir_files),
            "fields_scanned": total_fields,
            "fields_normalized": normalized,
            "modifications": modifications
        }

        self._log_report(report)
        return report

    def _extract_records(self, ir_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Return the list of records found in the IR (supporting multiple formats)."""
        data_model = ir_data.get("data_model") or {}
        records = data_model.get("records") or []
        if isinstance(records, dict):
            records = list(records.values())
        return records

    def _determine_java_type(self, field: Dict[str, Any]) -> str:
        """Choose the most appropriate Java type for a COBOL field."""
        explicit = field.get("type") or field.get("java_type") or field.get("domain_type")
        if explicit:
            return explicit

        pic_clause = field.get("pic") or field.get("pic_clause") or field.get("picture") or ""
        length = field.get("length") or field.get("size") or len(pic_clause)
        decimals = field.get("decimals") or field.get("scale") or 0
        usage = field.get("usage")

        cobol_field = CobolField(
            name=field.get("name", "unknown"),
            pic_clause=pic_clause,
            length=length or 0,
            decimals=decimals or 0,
            is_signed="S" in (pic_clause or "").upper(),
            usage=usage,
            level=field.get("level", 5)
        )

        mapping = self.type_mapper.get_type_mapping(cobol_field)
        return mapping.domain_type

    def _update_field_book(self, field_name: str, candidate: str) -> str:
        """Keep a single canonical type per field name."""
        existing = self.field_type_book.get(field_name)
        if not existing:
            self.field_type_book[field_name] = candidate
            return candidate

        if existing == candidate:
            return existing

        chosen = self._resolve_conflict(existing, candidate)
        self.field_type_book[field_name] = chosen
        return chosen

    def _resolve_conflict(self, known: str, candidate: str) -> str:
        """Choose the highest-priority type when there is a conflict."""
        known_priority = PRIORITY_SCALE.get(known, 0)
        candidate_priority = PRIORITY_SCALE.get(candidate, 0)
        if candidate_priority > known_priority:
            return candidate
        return known

    def _log_report(self, report: Dict[str, Any]):
        """Log the outcome of Gate C."""
        logger.info(
            "[Gate C] Type consistency enforced over %d programs (%d fields normalized)",
            report["programs_analyzed"],
            report["fields_normalized"]
        )
        if report["fields_normalized"] > 0:
            for mod in report["modifications"]:
                logger.debug(
                    "[Gate C] %s/%s/%s: %s -> %s (%s)",
                    mod.program,
                    mod.record,
                    mod.field,
                    mod.previous_type,
                    mod.normalized_type,
                    mod.reason
                )
