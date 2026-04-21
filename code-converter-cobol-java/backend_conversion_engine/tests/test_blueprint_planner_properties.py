"""
Property-based tests for BlueprintPlanner correctness.

Uses the hypothesis library to verify universal properties hold across
all valid inputs.

Test file for Tasks 1.3–1.6 and 2.6–2.8.
"""

import sys
import os
import pytest
from unittest.mock import MagicMock

import hypothesis.strategies as st
from hypothesis import given, settings, assume

# Ensure the project root is on sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.blueprint_planner import (
    BlueprintPlanner,
    BLUEPRINT_SCHEMA_VERSION,
    CONSOLIDATION_THRESHOLD,
    EXCLUDED_PARAGRAPH_TYPES,
)
from core.gate_d_integration import GateDIntegration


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


# ── Hypothesis strategies ──────────────────────────────────────────────────

# Strategy for valid COBOL-like record names (uppercase, unique)
_COBOL_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

cobol_name_segment_st = st.text(
    alphabet=st.sampled_from(_COBOL_ALPHA),
    min_size=2,
    max_size=6,
)

cobol_record_name_st = st.builds(
    lambda parts: "-".join(parts),
    st.lists(cobol_name_segment_st, min_size=1, max_size=2),
)

# Strategy for a single simple record (1 field, no children)
simple_record_st = st.builds(
    lambda name, field_name: _make_record(
        name=name,
        level=1,
        fields=[_make_field(field_name)],
    ),
    name=cobol_record_name_st,
    field_name=cobol_record_name_st,
)

# Strategy for a complex record (2+ fields)
complex_record_st = st.builds(
    lambda name, f1, f2: _make_record(
        name=name,
        level=1,
        fields=[_make_field(f1), _make_field(f2)],
    ),
    name=cobol_record_name_st,
    f1=cobol_record_name_st,
    f2=cobol_record_name_st,
)

# Strategy for a list of level-01 records with unique names
# Mix of simple and complex records
def _deduplicate_records(records):
    """Ensure unique record names (first occurrence wins)."""
    seen = set()
    result = []
    for rec in records:
        name = rec["name"]
        if name not in seen:
            seen.add(name)
            result.append(rec)
    return result


records_list_st = st.builds(
    _deduplicate_records,
    st.lists(
        st.one_of(simple_record_st, complex_record_st),
        min_size=1,
        max_size=10,
    ),
)


# ── Property 1: Entity Completeness ────────────────────────────────────────
# Validates: Requirements 2.1
#
# For any valid IR with N level-01 records (not in lookups/static_data),
# every record is represented in blueprint.entities either directly or
# via consolidation. Entity count ≤ N.


class TestEntityCompleteness:
    """**Validates: Requirements 2.1**"""

    @given(records=records_list_st)
    @settings(max_examples=50, deadline=5000)
    def test_entity_completeness_all_records_represented(self, records):
        """
        Property 1: Entity Completeness — For any valid IR with N level-01
        records (not in lookups/static_data), every record is represented
        in blueprint.entities either directly or via consolidation.
        Entity count ≤ N.

        **Validates: Requirements 2.1**
        """
        # Ensure we have at least one record
        assume(len(records) >= 1)

        # Build IR with the generated records and a qualifying paragraph
        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entities = blueprint["entities"]
        entity_names = {e["name"] for e in entities}

        # Collect all record names that are NOT in lookups/static_data
        # (our generated IR has no lookups/static_data patterns, so all
        # level-01 records qualify)
        qualifying_record_names = set()
        for rec in records:
            if rec.get("level", 0) == 1:
                qualifying_record_names.add(rec["name"])

        N = len(qualifying_record_names)

        # Every qualifying record must be represented in entities either:
        # 1. Directly as its own entity (mapped_from_record matches), OR
        # 2. Via consolidation into the WorkingStorage entity
        mapped_from_records = {e.get("mapped_from_record", "") for e in entities}

        # Check for consolidated entity
        ws_entity = None
        for e in entities:
            if e["name"].endswith("WorkingStorage"):
                ws_entity = e
                break

        # If consolidation occurred, the consolidated records are represented
        # via the WorkingStorage entity. Their individual names appear in
        # consolidation_map.
        consolidated_record_names = set(blueprint.get("consolidation_map", {}).keys())

        for rec_name in qualifying_record_names:
            # Record is either directly mapped or consolidated
            directly_mapped = rec_name in mapped_from_records
            consolidated = rec_name in consolidated_record_names
            assert directly_mapped or consolidated, (
                f"Record '{rec_name}' is not represented in blueprint.entities "
                f"either directly or via consolidation. "
                f"mapped_from_records={mapped_from_records}, "
                f"consolidated_record_names={consolidated_record_names}"
            )

        # Entity count must be ≤ N (consolidation can only reduce count)
        assert len(entities) <= N, (
            f"Entity count ({len(entities)}) exceeds qualifying record count ({N}). "
            f"Entities: {[e['name'] for e in entities]}"
        )


# ── Property 3: Consolidation Threshold ─────────────────────────────────────
# Validates: Requirements 3.1, 3.2, 3.3
#
# For IR with ≥3 simple records, exactly one WorkingStorage entity exists
# containing all simple record fields. For <3 simple records, no
# WorkingStorage entity exists and each simple record maps to its own
# entity with is_persistent=False.


class TestConsolidationThreshold:
    """**Validates: Requirements 3.1, 3.2, 3.3**"""

    @given(
        count=st.integers(min_value=CONSOLIDATION_THRESHOLD, max_value=8),
    )
    @settings(max_examples=50, deadline=5000)
    def test_above_threshold_produces_one_working_storage(self, count):
        """
        Property 3 (above threshold): For IR with ≥3 simple records,
        exactly one WorkingStorage entity exists containing all simple
        record fields.

        **Validates: Requirements 3.1, 3.2, 3.3**
        """
        # Build unique simple records (1 field each)
        records = [
            _make_record(
                name=f"REC-{i}",
                level=1,
                fields=[_make_field(f"FIELD-{i}")],
            )
            for i in range(count)
        ]

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entities = blueprint["entities"]

        # Exactly one WorkingStorage entity
        ws_entities = [e for e in entities if e["name"].endswith("WorkingStorage")]
        assert len(ws_entities) == 1, (
            f"Expected exactly 1 WorkingStorage entity for {count} simple records, "
            f"got {len(ws_entities)}. Entities: {[e['name'] for e in entities]}"
        )

        ws = ws_entities[0]

        # WorkingStorage entity must contain all simple record fields
        ws_field_cobol_names = {f["cobol_name"] for f in ws["fields"]}
        for i in range(count):
            assert f"FIELD-{i}" in ws_field_cobol_names, (
                f"Field FIELD-{i} not found in WorkingStorage entity fields. "
                f"WS fields: {ws_field_cobol_names}"
            )

    @given(
        count=st.integers(min_value=1, max_value=CONSOLIDATION_THRESHOLD - 1),
    )
    @settings(max_examples=50, deadline=5000)
    def test_below_threshold_no_working_storage(self, count):
        """
        Property 3 (below threshold): For IR with <3 simple records,
        no WorkingStorage entity exists and each simple record maps to
        its own entity with is_persistent=False.

        **Validates: Requirements 3.1, 3.2, 3.3**
        """
        records = [
            _make_record(
                name=f"REC-{i}",
                level=1,
                fields=[_make_field(f"FIELD-{i}")],
            )
            for i in range(count)
        ]

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entities = blueprint["entities"]

        # No WorkingStorage entity
        ws_entities = [e for e in entities if e["name"].endswith("WorkingStorage")]
        assert len(ws_entities) == 0, (
            f"Expected no WorkingStorage entity for {count} simple records, "
            f"got {len(ws_entities)}. Entities: {[e['name'] for e in entities]}"
        )

        # Each simple record maps to its own entity with is_persistent=False
        for i in range(count):
            matching = [
                e for e in entities
                if e.get("mapped_from_record") == f"REC-{i}"
            ]
            assert len(matching) == 1, (
                f"Expected exactly 1 entity for REC-{i}, got {len(matching)}. "
                f"Entities: {[e['name'] for e in entities]}"
            )
            assert matching[0]["is_persistent"] is False, (
                f"Entity for REC-{i} should have is_persistent=False, "
                f"got {matching[0]['is_persistent']}"
            )



# ── Property 12: Shared Copybook Exclusion ──────────────────────────────────
# Validates: Requirements 4.1, 4.2, 4.3
#
# Records with is_shared_copybook=True always map to their own entity
# with is_shared_copybook=True, never inside a WorkingStorage entity.


# Strategy for a shared copybook record
shared_copybook_record_st = st.builds(
    lambda name, field_name: _make_record(
        name=name,
        level=1,
        fields=[_make_field(field_name)],
        metadata={"is_shared_copybook": True},
    ),
    name=cobol_record_name_st,
    field_name=cobol_record_name_st,
)


class TestSharedCopybookExclusion:
    """**Validates: Requirements 4.1, 4.2, 4.3**"""

    @given(
        shared_records=st.lists(shared_copybook_record_st, min_size=1, max_size=4),
        simple_count=st.integers(min_value=CONSOLIDATION_THRESHOLD, max_value=6),
    )
    @settings(max_examples=50, deadline=5000)
    def test_shared_copybooks_never_in_working_storage(
        self, shared_records, simple_count
    ):
        """
        Property 12: Shared Copybook Exclusion — Records with
        is_shared_copybook=True always map to their own entity with
        is_shared_copybook=True, never inside a WorkingStorage entity.

        **Validates: Requirements 4.1, 4.2, 4.3**
        """
        # Build simple records that will trigger consolidation
        simple_records = [
            _make_record(
                name=f"SIMPLE-{i}",
                level=1,
                fields=[_make_field(f"SFIELD-{i}")],
            )
            for i in range(simple_count)
        ]

        # Deduplicate shared records by name
        seen = set()
        deduped_shared = []
        for rec in shared_records:
            if rec["name"] not in seen:
                seen.add(rec["name"])
                deduped_shared.append(rec)

        # Ensure shared record names don't collide with simple record names
        all_records = deduped_shared + simple_records

        ir = _make_ir(
            program_name="TESTPROG",
            records=all_records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entities = blueprint["entities"]

        # Find WorkingStorage entity (should exist since simple_count >= threshold)
        ws_entities = [e for e in entities if e["name"].endswith("WorkingStorage")]

        # Shared copybook records must each have their own entity
        for rec in deduped_shared:
            shared_entities = [
                e for e in entities
                if e.get("mapped_from_record") == rec["name"]
            ]
            assert len(shared_entities) == 1, (
                f"Shared copybook record '{rec['name']}' should have exactly "
                f"1 entity, got {len(shared_entities)}. "
                f"Entities: {[e['name'] for e in entities]}"
            )
            assert shared_entities[0].get("is_shared_copybook") is True, (
                f"Entity for shared copybook '{rec['name']}' should have "
                f"is_shared_copybook=True"
            )

        # No shared copybook field should appear inside WorkingStorage
        if ws_entities:
            ws = ws_entities[0]
            ws_cobol_fields = {f["cobol_name"] for f in ws["fields"]}
            for rec in deduped_shared:
                for field in rec.get("fields", []):
                    field_name = field.get("name", "")
                    assert field_name not in ws_cobol_fields, (
                        f"Shared copybook field '{field_name}' from record "
                        f"'{rec['name']}' should NOT appear in WorkingStorage "
                        f"entity. WS fields: {ws_cobol_fields}"
                    )



# ── Property 8: Method-Paragraph Bijection ──────────────────────────────────
# Validates: Requirements 5.1, 5.2
#
# For paragraphs whose type is not in EXCLUDED_PARAGRAPH_TYPES, exactly
# one method exists. For paragraphs whose type is in EXCLUDED_PARAGRAPH_TYPES,
# no method entry is produced.


# Strategy for paragraph types — mix of qualifying and excluded types
_QUALIFYING_TYPES = ["PERFORM", "CALL", "COMPUTE", "MOVE", "IF", "EVALUATE"]
_ALL_TYPES = _QUALIFYING_TYPES + list(EXCLUDED_PARAGRAPH_TYPES)

paragraph_st = st.builds(
    lambda name, ptype: _make_paragraph(name=name, ptype=ptype),
    name=cobol_record_name_st,
    ptype=st.sampled_from(_ALL_TYPES),
)


class TestMethodParagraphBijection:
    """**Validates: Requirements 5.1, 5.2**"""

    @given(
        paragraphs=st.lists(paragraph_st, min_size=1, max_size=10),
    )
    @settings(max_examples=50, deadline=5000)
    def test_method_paragraph_bijection(self, paragraphs):
        """
        Property 8: Method-Paragraph Bijection — For paragraphs whose type
        is not in EXCLUDED_PARAGRAPH_TYPES, exactly one method exists. For
        paragraphs whose type is in EXCLUDED_PARAGRAPH_TYPES, no method
        entry is produced.

        **Validates: Requirements 5.1, 5.2**
        """
        # Deduplicate paragraphs by name (first occurrence wins)
        seen = set()
        deduped = []
        for p in paragraphs:
            if p["name"] not in seen:
                seen.add(p["name"])
                deduped.append(p)

        # Need at least one qualifying paragraph for a valid blueprint
        qualifying = [p for p in deduped if p["type"] not in EXCLUDED_PARAGRAPH_TYPES]
        excluded = [p for p in deduped if p["type"] in EXCLUDED_PARAGRAPH_TYPES]
        assume(len(qualifying) >= 1)

        ir = _make_ir(
            program_name="TESTPROG",
            records=[_make_record("DUMMY-REC", level=1, fields=[_make_field("F1")])],
            paragraphs=deduped,
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        # Collect all methods across all services
        all_methods = []
        for svc in blueprint.get("services", []):
            all_methods.extend(svc.get("methods", []))

        method_paragraph_names = [
            m.get("mapped_from_paragraph", "") for m in all_methods
        ]

        # Each qualifying paragraph -> exactly one method
        for p in qualifying:
            count = method_paragraph_names.count(p["name"])
            assert count == 1, (
                f"Qualifying paragraph '{p['name']}' (type={p['type']}) "
                f"should map to exactly 1 method, got {count}. "
                f"Methods: {method_paragraph_names}"
            )

        # Each excluded paragraph -> no method
        for p in excluded:
            count = method_paragraph_names.count(p["name"])
            assert count == 0, (
                f"Excluded paragraph '{p['name']}' (type={p['type']}) "
                f"should produce no method, but found {count}. "
                f"Methods: {method_paragraph_names}"
            )

        # Bijection: total methods == total qualifying paragraphs
        assert len(all_methods) == len(qualifying), (
            f"Expected {len(qualifying)} methods for {len(qualifying)} "
            f"qualifying paragraphs, got {len(all_methods)}"
        )


# ── Property 5: Persistence Determinism ─────────────────────────────────────
# Validates: Requirements 6.1, 6.7, 6.8, 6.9
#
# Calling persistence computation twice on the same IR produces identical
# results. Every entity has is_persistent set to a boolean. WorkingStorage
# entity always has is_persistent=False.


# Strategy for records with optional FD section metadata
fd_record_st = st.builds(
    lambda name, field_name: _make_record(
        name=name,
        level=1,
        fields=[_make_field(field_name), _make_field(field_name + "-B")],
        metadata={"section": "FD-MYFILE"},
    ),
    name=cobol_record_name_st,
    field_name=cobol_record_name_st,
)

non_fd_record_st = st.builds(
    lambda name, field_name: _make_record(
        name=name,
        level=1,
        fields=[_make_field(field_name), _make_field(field_name + "-B")],
        metadata={"section": "WORKING-STORAGE"},
    ),
    name=cobol_record_name_st,
    field_name=cobol_record_name_st,
)

persistence_records_st = st.builds(
    _deduplicate_records,
    st.lists(
        st.one_of(fd_record_st, non_fd_record_st, simple_record_st),
        min_size=3,
        max_size=8,
    ),
)


class TestPersistenceDeterminism:
    """**Validates: Requirements 6.1, 6.7, 6.8, 6.9**"""

    @given(records=persistence_records_st)
    @settings(max_examples=50, deadline=5000)
    def test_persistence_determinism(self, records):
        """
        Property 5: Persistence Determinism — Calling persistence computation
        twice on the same IR produces identical results. Every entity has
        is_persistent set to a boolean. WorkingStorage entity always has
        is_persistent=False.

        **Validates: Requirements 6.1, 6.7, 6.8, 6.9**
        """
        assume(len(records) >= 1)

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})

        # Run plan() twice on the same input
        blueprint1 = planner.plan(ir, evr)
        blueprint2 = planner.plan(ir, evr)

        entities1 = blueprint1["entities"]
        entities2 = blueprint2["entities"]

        # Same number of entities
        assert len(entities1) == len(entities2), (
            f"Run 1 produced {len(entities1)} entities, "
            f"run 2 produced {len(entities2)} entities"
        )

        # Build name->is_persistent maps for both runs
        persist_map1 = {e["name"]: e["is_persistent"] for e in entities1}
        persist_map2 = {e["name"]: e["is_persistent"] for e in entities2}

        # Identical persistence results (Req 6.8: deterministic)
        assert persist_map1 == persist_map2, (
            f"Persistence results differ between runs.\n"
            f"Run 1: {persist_map1}\nRun 2: {persist_map2}"
        )

        # Every entity has is_persistent as a boolean (Req 6.1)
        for entity in entities1:
            assert isinstance(entity["is_persistent"], bool), (
                f"Entity '{entity['name']}' has is_persistent="
                f"{entity['is_persistent']!r} (type={type(entity['is_persistent']).__name__}), "
                f"expected bool"
            )

        # WorkingStorage entity always has is_persistent=False (Req 6.9)
        for entity in entities1:
            if entity["name"].endswith("WorkingStorage"):
                assert entity["is_persistent"] is False, (
                    f"WorkingStorage entity '{entity['name']}' should have "
                    f"is_persistent=False, got {entity['is_persistent']}"
                )


# ── Property 4: No Phantom Classes ──────────────────────────────────────────
# Validates: Requirements 10.1, 10.2
#
# For any method in any service, every class name in required_classes
# references an entity that exists in blueprint.entities.


class TestNoPhantomClasses:
    """**Validates: Requirements 10.1, 10.2**"""

    @given(
        simple_count=st.integers(min_value=CONSOLIDATION_THRESHOLD, max_value=8),
    )
    @settings(max_examples=50, deadline=5000)
    def test_no_phantom_classes_with_consolidation(self, simple_count):
        """
        Property 4: No Phantom Classes — For any method in any service,
        every class name in required_classes references an entity that
        exists in blueprint.entities. Tested with consolidation (≥3 simple
        records).

        **Validates: Requirements 10.1, 10.2**
        """
        # Build simple records that will trigger consolidation
        records = [
            _make_record(
                name=f"REC-{i}",
                level=1,
                fields=[_make_field(f"FIELD-{i}")],
            )
            for i in range(simple_count)
        ]

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entity_names = {e["name"] for e in blueprint["entities"]}

        # Every class name in every method's required_classes must exist
        # in blueprint.entities
        for service in blueprint.get("services", []):
            for method in service.get("methods", []):
                for cls_name in method.get("required_classes", []):
                    assert cls_name in entity_names, (
                        f"Phantom class '{cls_name}' in method "
                        f"'{method.get('name', '')}' required_classes does not "
                        f"reference any entity in blueprint.entities. "
                        f"Entity names: {entity_names}"
                    )

    @given(
        records=records_list_st,
    )
    @settings(max_examples=50, deadline=5000)
    def test_no_phantom_classes_any_ir(self, records):
        """
        Property 4: No Phantom Classes — For any valid IR, every class name
        in every method's required_classes references an entity that exists
        in blueprint.entities.

        **Validates: Requirements 10.1, 10.2**
        """
        assume(len(records) >= 1)

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entity_names = {e["name"] for e in blueprint["entities"]}

        for service in blueprint.get("services", []):
            for method in service.get("methods", []):
                for cls_name in method.get("required_classes", []):
                    assert cls_name in entity_names, (
                        f"Phantom class '{cls_name}' in method "
                        f"'{method.get('name', '')}' required_classes does not "
                        f"reference any entity in blueprint.entities. "
                        f"Entity names: {entity_names}"
                    )


# ── Property 7: CICS Metadata Consistency ───────────────────────────────────
# Validates: Requirements 8.1, 8.2
#
# For IR with uses_cics=True, cics_metadata.uses_cics is True.
# For uses_cics=False, cics_metadata equals {"uses_cics": False}.


class TestCicsMetadataConsistency:
    """**Validates: Requirements 8.1, 8.2**"""

    @given(records=records_list_st)
    @settings(max_examples=50, deadline=5000)
    def test_cics_true_metadata_uses_cics_true(self, records):
        """
        Property 7: CICS Metadata Consistency — For IR with uses_cics=True,
        cics_metadata.uses_cics is True.

        **Validates: Requirements 8.1, 8.2**
        """
        assume(len(records) >= 1)

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
            uses_cics=True,
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        cics_meta = blueprint.get("cics_metadata", {})
        assert cics_meta.get("uses_cics") is True, (
            f"For uses_cics=True IR, cics_metadata.uses_cics should be True, "
            f"got {cics_meta.get('uses_cics')!r}. "
            f"Full cics_metadata: {cics_meta}"
        )

    @given(records=records_list_st)
    @settings(max_examples=50, deadline=5000)
    def test_cics_false_metadata_equals_minimal(self, records):
        """
        Property 7: CICS Metadata Consistency — For IR with uses_cics=False,
        cics_metadata equals {"uses_cics": False}.

        **Validates: Requirements 8.1, 8.2**
        """
        assume(len(records) >= 1)

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
            uses_cics=False,
        )

        evr = _make_evr()
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        cics_meta = blueprint.get("cics_metadata", {})
        assert cics_meta == {"uses_cics": False}, (
            f"For uses_cics=False IR, cics_metadata should be "
            f'{{"uses_cics": False}}, got {cics_meta}'
        )


# ── Property 2: Field Type Fidelity ─────────────────────────────────────────
# Validates: Requirements 2.2, 2.3, 18.2, 18.3
#
# When EVR has a mapping, field type equals EVR domain type.
# When EVR has no mapping, field type is "String" and registry_enhanced
# is False.

# Strategy for Java domain types that EVR might provide
_DOMAIN_TYPES = ["BigDecimal", "int", "long", "boolean", "LocalDate", "String", "double"]

domain_type_st = st.sampled_from(_DOMAIN_TYPES)


class TestFieldTypeFidelity:
    """**Validates: Requirements 2.2, 2.3, 18.2, 18.3**"""

    @given(
        num_records=st.integers(min_value=1, max_value=6),
        mapped_domain_type=domain_type_st,
        data=st.data(),
    )
    @settings(max_examples=50, deadline=5000)
    def test_field_type_fidelity_mapped_and_unmapped(
        self, num_records, mapped_domain_type, data
    ):
        """
        Property 2: Field Type Fidelity — When EVR has a mapping, field type
        equals EVR domain type. When EVR has no mapping, field type is
        "String" and registry_enhanced is False.

        **Validates: Requirements 2.2, 2.3, 18.2, 18.3**
        """
        # Build records, each with 2 fields: one mapped, one unmapped
        records = []
        field_mappings = {}
        mapped_fields = []    # (record_name, field_cobol_name, expected_type)
        unmapped_fields = []  # (record_name, field_cobol_name)

        for i in range(num_records):
            rec_name = f"REC-{i}"
            mapped_field_name = f"MAPPED-FLD-{i}"
            unmapped_field_name = f"UNMAPPED-FLD-{i}"

            records.append(
                _make_record(
                    name=rec_name,
                    level=1,
                    fields=[
                        _make_field(mapped_field_name),
                        _make_field(unmapped_field_name),
                    ],
                )
            )

            # Draw a domain type for this record's mapped field
            dtype = data.draw(domain_type_st, label=f"dtype_{i}")
            field_mappings[mapped_field_name] = _make_field_mapping(domain_type=dtype)
            mapped_fields.append((rec_name, mapped_field_name, dtype))
            unmapped_fields.append((rec_name, unmapped_field_name))

        ir = _make_ir(
            program_name="TESTPROG",
            records=records,
            paragraphs=[_make_paragraph("MAIN-LOGIC")],
        )

        evr = _make_evr(field_mappings=field_mappings)
        planner = BlueprintPlanner(config={"base_package": "com.test"})
        blueprint = planner.plan(ir, evr)

        entities = blueprint["entities"]

        # Build a lookup: cobol_name -> (field_def, owning_entity)
        field_lookup = {}
        for entity in entities:
            for field_def in entity.get("fields", []):
                cobol_name = field_def.get("cobol_name", "")
                field_lookup[cobol_name] = (field_def, entity)

        # Scenario A: mapped fields must have the EVR domain type
        for rec_name, cobol_name, expected_type in mapped_fields:
            assert cobol_name in field_lookup, (
                f"Mapped field '{cobol_name}' from record '{rec_name}' "
                f"not found in any entity. Available: {list(field_lookup.keys())}"
            )
            field_def, _ = field_lookup[cobol_name]
            assert field_def["type"] == expected_type, (
                f"Field '{cobol_name}' should have type '{expected_type}' "
                f"(from EVR), got '{field_def['type']}'"
            )

        # Scenario B: unmapped fields must have type "String" and
        # owning entity must have registry_enhanced=False
        for rec_name, cobol_name in unmapped_fields:
            assert cobol_name in field_lookup, (
                f"Unmapped field '{cobol_name}' from record '{rec_name}' "
                f"not found in any entity. Available: {list(field_lookup.keys())}"
            )
            field_def, owning_entity = field_lookup[cobol_name]
            assert field_def["type"] == "String", (
                f"Unmapped field '{cobol_name}' should have type 'String', "
                f"got '{field_def['type']}'"
            )
            assert owning_entity.get("registry_enhanced") is False, (
                f"Entity '{owning_entity['name']}' owning unmapped field "
                f"'{cobol_name}' should have registry_enhanced=False, "
                f"got {owning_entity.get('registry_enhanced')!r}"
            )


# ── Gate D Namespace Isolation (Property 14 / PBT 8) ───────────────────────


class TestGateDNamespaceIsolation:
    """
    Property 14: Gate D Blueprint Namespace Isolation — Each program's
    blueprint is stored under ``programs[program_name]``. Two programs with
    identically-named entities remain in separate namespaces and their field
    sets do not corrupt each other. Shared copybook entities are deduplicated
    into ``shared_entities``. ``_resolve_entity_catalog()`` checks program
    namespace first, then merges ``shared_entities`` without duplicating
    names, and program-local definitions always win over shared ones.

    **Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.8**
    """

    # ── helpers ─────────────────────────────────────────────────────────

    @staticmethod
    def _make_entity(name: str, fields: list, is_shared_copybook: bool = False):
        """Build a minimal entity dict matching the blueprint schema."""
        return {
            "name": name,
            "mapped_from_record": name.upper(),
            "fields": fields,
            "boolean_methods": [],
            "virtual_views": [],
            "is_persistent": False,
            "business_keys": [],
            "registry_enhanced": False,
            "is_shared_copybook": is_shared_copybook,
        }

    @staticmethod
    def _make_program_blueprint(entities, methods=None):
        """Build a minimal per-program blueprint."""
        methods = methods or [
            {
                "name": "processMain",
                "mapped_from_paragraph": "MAIN-LOGIC",
                "return_type": "void",
                "parameters": [],
                "required_classes": [],
                "cics_intent": [],
            }
        ]
        return {
            "blueprint_version": BLUEPRINT_SCHEMA_VERSION,
            "artifact_type": "CLI_APP",
            "base_package": "com.test",
            "entities": entities,
            "enums": [],
            "config_classes": [],
            "services": [
                {
                    "name": "TestService",
                    "methods": methods,
                    "registry_enhanced": False,
                }
            ],
            "batch_jobs": [],
            "cics_metadata": {"uses_cics": False},
            "file_entity_map": {},
            "registry_metadata": {
                "total_field_mappings": 0,
                "type_validation_errors": 0,
                "enhanced_method_constraints": 0,
                "registry_version": "1.0",
            },
            "control_flow_patterns": {},
            "consolidation_map": {},
        }

    @staticmethod
    def _build_combined_blueprint(program_blueprints, shared_entities=None):
        """Build a combined blueprint matching _merge_blueprints_for_gate_d output."""
        combined = {
            "programs": {},
            "shared_entities": shared_entities or {},
            "total_programs": 0,
            "total_entities": 0,
            "total_methods": 0,
        }
        for prog_name, bp in program_blueprints.items():
            combined["programs"][prog_name] = bp
            combined["total_programs"] += 1
            combined["total_entities"] += len(bp.get("entities", []))
            combined["total_methods"] += sum(
                len(s.get("methods", [])) for s in bp.get("services", [])
            )
        return combined

    @staticmethod
    def _make_gate_d():
        """Create a GateDIntegration instance with minimal dependencies."""
        return GateDIntegration(
            enhanced_registry=None,
            ir_program=None,
            llm_client=None,
            blueprint=None,
        )

    # ── property test ───────────────────────────────────────────────────

    @given(
        num_fields_prog1=st.integers(min_value=1, max_value=5),
        num_fields_prog2=st.integers(min_value=1, max_value=5),
    )
    @settings(max_examples=50, deadline=5000)
    def test_programs_with_same_entity_names_stay_isolated(
        self, num_fields_prog1, num_fields_prog2
    ):
        """
        Two programs both have an entity named 'CustomerRecord' but with
        different fields. After resolving, each program's entity catalog has
        its own version with its own fields. No cross-contamination.

        **Validates: Requirements 15.1, 15.2, 15.4**
        """
        assume(num_fields_prog1 != num_fields_prog2)

        fields_prog1 = [
            {"name": f"fieldA{i}", "type": "String", "cobol_name": f"FLD-A-{i}", "cobol_type": "PIC X(10)"}
            for i in range(num_fields_prog1)
        ]
        fields_prog2 = [
            {"name": f"fieldB{i}", "type": "int", "cobol_name": f"FLD-B-{i}", "cobol_type": "PIC 9(5)"}
            for i in range(num_fields_prog2)
        ]

        entity_prog1 = self._make_entity("CustomerRecord", fields_prog1)
        entity_prog2 = self._make_entity("CustomerRecord", fields_prog2)

        bp1 = self._make_program_blueprint([entity_prog1])
        bp2 = self._make_program_blueprint([entity_prog2])

        combined = self._build_combined_blueprint({"PROG1": bp1, "PROG2": bp2})

        gate_d = self._make_gate_d()

        # Resolve for PROG1
        catalog_prog1 = gate_d._resolve_entity_catalog(combined, "PROG1")
        # Resolve for PROG2
        catalog_prog2 = gate_d._resolve_entity_catalog(combined, "PROG2")

        # Both catalogs should have exactly one entity named CustomerRecord
        names_prog1 = [e["name"] for e in catalog_prog1]
        names_prog2 = [e["name"] for e in catalog_prog2]
        assert names_prog1.count("CustomerRecord") == 1
        assert names_prog2.count("CustomerRecord") == 1

        # Fields must match the program-specific version — no cross-contamination
        resolved_entity_1 = next(e for e in catalog_prog1 if e["name"] == "CustomerRecord")
        resolved_entity_2 = next(e for e in catalog_prog2 if e["name"] == "CustomerRecord")

        assert len(resolved_entity_1["fields"]) == num_fields_prog1
        assert len(resolved_entity_2["fields"]) == num_fields_prog2

        # Field names must be from the correct program
        assert all(f["name"].startswith("fieldA") for f in resolved_entity_1["fields"])
        assert all(f["name"].startswith("fieldB") for f in resolved_entity_2["fields"])

    # ── deterministic tests ─────────────────────────────────────────────

    def test_shared_copybook_deduplication(self):
        """
        Shared copybook entities appear in ``shared_entities`` and are merged
        into each program's resolved catalog without duplicating names.

        **Validates: Requirements 15.3, 15.5, 15.6**
        """
        shared_fields = [
            {"name": "sharedField", "type": "String", "cobol_name": "SHARED-FLD", "cobol_type": "PIC X(20)"}
        ]
        shared_entity = self._make_entity("CopybookRecord", shared_fields, is_shared_copybook=True)

        # PROG1 has its own entity but NOT CopybookRecord
        local_entity = self._make_entity("LocalEntity", [
            {"name": "localField", "type": "int", "cobol_name": "LOCAL-FLD", "cobol_type": "PIC 9(5)"}
        ])
        bp1 = self._make_program_blueprint([local_entity])

        # PROG2 also has only a local entity
        other_entity = self._make_entity("OtherEntity", [
            {"name": "otherField", "type": "String", "cobol_name": "OTHER-FLD", "cobol_type": "PIC X(10)"}
        ])
        bp2 = self._make_program_blueprint([other_entity])

        combined = self._build_combined_blueprint(
            {"PROG1": bp1, "PROG2": bp2},
            shared_entities={"CopybookRecord": shared_entity},
        )

        gate_d = self._make_gate_d()

        # Both programs should see the shared entity merged in
        catalog_prog1 = gate_d._resolve_entity_catalog(combined, "PROG1")
        catalog_prog2 = gate_d._resolve_entity_catalog(combined, "PROG2")

        names_prog1 = [e["name"] for e in catalog_prog1]
        names_prog2 = [e["name"] for e in catalog_prog2]

        assert "CopybookRecord" in names_prog1
        assert "CopybookRecord" in names_prog2

        # No duplicates
        assert names_prog1.count("CopybookRecord") == 1
        assert names_prog2.count("CopybookRecord") == 1

        # The shared entity should have the correct fields
        shared_in_prog1 = next(e for e in catalog_prog1 if e["name"] == "CopybookRecord")
        assert shared_in_prog1["fields"][0]["name"] == "sharedField"
        assert shared_in_prog1["is_shared_copybook"] is True

    def test_program_local_wins_over_shared(self):
        """
        When a program has a local entity with the same name as a shared
        entity, ``_resolve_entity_catalog()`` returns the program-local
        version, not the shared one.

        **Validates: Requirements 15.4, 15.5, 15.6**
        """
        # Shared entity with one field
        shared_fields = [
            {"name": "sharedVersion", "type": "String", "cobol_name": "SHARED-VER", "cobol_type": "PIC X(10)"}
        ]
        shared_entity = self._make_entity("CustomerRecord", shared_fields, is_shared_copybook=True)

        # Program-local entity with the SAME name but different fields
        local_fields = [
            {"name": "localVersion", "type": "int", "cobol_name": "LOCAL-VER", "cobol_type": "PIC 9(5)"},
            {"name": "localExtra", "type": "String", "cobol_name": "LOCAL-EXT", "cobol_type": "PIC X(20)"},
        ]
        local_entity = self._make_entity("CustomerRecord", local_fields)

        bp1 = self._make_program_blueprint([local_entity])

        combined = self._build_combined_blueprint(
            {"PROG1": bp1},
            shared_entities={"CustomerRecord": shared_entity},
        )

        gate_d = self._make_gate_d()
        catalog = gate_d._resolve_entity_catalog(combined, "PROG1")

        # Only one CustomerRecord — the local version
        customer_records = [e for e in catalog if e["name"] == "CustomerRecord"]
        assert len(customer_records) == 1

        resolved = customer_records[0]
        # Must be the local version (2 fields, not 1)
        assert len(resolved["fields"]) == 2
        assert resolved["fields"][0]["name"] == "localVersion"
        assert resolved["fields"][1]["name"] == "localExtra"

    def test_missing_program_returns_empty(self):
        """
        When ``program_name`` is absent from ``combined_blueprint["programs"]``,
        ``_resolve_entity_catalog()`` returns an empty list.

        **Validates: Requirements 15.8**
        """
        bp1 = self._make_program_blueprint([
            self._make_entity("SomeEntity", [
                {"name": "f1", "type": "String", "cobol_name": "F1", "cobol_type": "PIC X(5)"}
            ])
        ])

        combined = self._build_combined_blueprint({"PROG1": bp1})

        gate_d = self._make_gate_d()
        catalog = gate_d._resolve_entity_catalog(combined, "NONEXISTENT")

        assert catalog == []
