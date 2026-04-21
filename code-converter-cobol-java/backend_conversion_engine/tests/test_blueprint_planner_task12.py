"""
Tests for BlueprintPlanner Task 1.2 — Entity mapping, consolidation,
persistence, file-entity map, business keys, CICS metadata/intent,
and post-consolidation reference rewriting.
"""

import pytest
from unittest.mock import MagicMock
from core.blueprint_planner import (
    BlueprintPlanner,
    BLUEPRINT_SCHEMA_VERSION,
    CONSOLIDATION_THRESHOLD,
    EXCLUDED_PARAGRAPH_TYPES,
)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _make_evr(field_mappings=None):
    """Create a mock EnhancedVariableRegistry."""
    evr = MagicMock()
    evr.field_type_mappings = field_mappings or {}
    evr.type_validation_errors = []
    evr.enhanced_method_constraints = {}
    evr.registry_version = "1.0"
    evr.validate_immutability = MagicMock()

    def _flexible_lookup(name):
        for key, mapping in evr.field_type_mappings.items():
            if name == key or name.upper() == key.upper():
                return mapping
        return None

    evr.get_field_mapping_flexible = MagicMock(side_effect=_flexible_lookup)
    return evr


def _make_field_mapping(domain_type="String"):
    m = MagicMock()
    m.domain_type = domain_type
    return m


def _make_ir(
    program_name="TESTPROG",
    records=None,
    paragraphs=None,
    uses_cics=False,
    cics_commands=None,
    io_files=None,
):
    """Build a minimal IR dict."""
    return {
        "program_name": program_name,
        "data_model": {"records": records or []},
        "control_flow": {"paragraphs": paragraphs or []},
        "metadata": {
            "uses_cics": uses_cics,
            "cics_commands": cics_commands or [],
        },
        "io": {"files": io_files or []},
    }


def _make_record(name, level=1, fields=None, metadata=None):
    return {
        "name": name,
        "level": level,
        "fields": fields or [],
        "metadata": metadata or {},
    }


def _make_field(name, pic="PIC X(10)", conditions=None):
    return {
        "name": name,
        "pic": pic,
        "type": pic,
        "conditions": conditions or [],
    }


def _make_paragraph(name, ptype="PERFORM", statements=None):
    return {
        "name": name,
        "type": ptype,
        "statements": statements or [],
    }


# ── Test: Record classification and entity mapping (Req 2) ─────────────────

class TestEntityMapping:
    """Req 2.1-2.6: Entity mapping and field type resolution."""

    def test_complex_record_mapped_to_entity(self):
        """Req 2.1: Level-01 records map to entities."""
        evr = _make_evr({"CUST-NAME": _make_field_mapping("String"),
                         "CUST-ID": _make_field_mapping("int")})
        ir = _make_ir(records=[
            _make_record("CUSTOMER-RECORD", fields=[
                _make_field("CUST-NAME"),
                _make_field("CUST-ID", "PIC 9(5)"),
            ]),
        ])
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)
        entities = blueprint.get("entities", [])
        mapped = {e.get("mapped_from_record") for e in entities}
        names = {e.get("name", "") for e in entities}
        assert "CUSTOMER-RECORD" in mapped or any(
            "CUSTOMER" in n.upper() for n in names
        ), f"expected CUSTOMER-RECORD in blueprint entities, got mapped={mapped} names={names}"
        assert blueprint.get("blueprint_version") == BLUEPRINT_SCHEMA_VERSION