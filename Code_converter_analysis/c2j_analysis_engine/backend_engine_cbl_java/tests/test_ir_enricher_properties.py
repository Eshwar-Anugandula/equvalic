"""
Property-based tests for IREnricher type resolution.

Feature: authoritative-type-resolution
Properties 6–9: PIC clause, USAGE clause, fallback, and all-fields-resolved.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
import hypothesis.strategies as st
from hypothesis import given, settings

from core.ir_enricher import IREnricher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_ir(fields):
    """Build a minimal IR program dict with one record containing the given field dicts."""
    children = []
    for f in fields:
        child = {
            "type": "field",
            "name": f.get("name", "TEST-FIELD"),
            "level": f.get("level", 5),
            "pic": f.get("pic"),
            "usage": f.get("usage"),
        }
        children.append(child)
    return {
        "program_name": "TEST",
        "data_model": {
            "records": [
                {
                    "name": "WS-RECORD",
                    "structure": {
                        "type": "group",
                        "name": "WS-RECORD",
                        "level": 1,
                        "children": children,
                    },
                }
            ]
        },
    }


# ---------------------------------------------------------------------------
# Strategies for Property 6: PIC clause type resolution
# ---------------------------------------------------------------------------

# PIC X(n) → String
_pic_x_st = st.integers(min_value=1, max_value=100).map(lambda n: f"X({n})")

# PIC 9(n) no V, n in 1..9 → Integer
_pic_9_int_st = st.integers(min_value=1, max_value=9).map(lambda n: f"9({n})")

# PIC 9(n) no V, n in 10..18 → Long
_pic_9_long_st = st.integers(min_value=10, max_value=18).map(lambda n: f"9({n})")

# PIC 9(n)V9(m) → BigDecimal (unsigned decimal)
_pic_9v_st = st.tuples(
    st.integers(min_value=1, max_value=15),
    st.integers(min_value=1, max_value=15),
).map(lambda t: (f"9({t[0]})V9({t[1]})", t[0] + t[1], t[1]))

# PIC S9(n) no V, n in 1..9 → Integer (signed)
_pic_s9_int_st = st.integers(min_value=1, max_value=9).map(lambda n: f"S9({n})")

# PIC S9(n) no V, n in 10..18 → Long (signed)
_pic_s9_long_st = st.integers(min_value=10, max_value=18).map(lambda n: f"S9({n})")

# PIC S9(n)V9(m) → BigDecimal (signed decimal)
_pic_s9v_st = st.tuples(
    st.integers(min_value=1, max_value=15),
    st.integers(min_value=1, max_value=15),
).map(lambda t: (f"S9({t[0]})V9({t[1]})", t[0] + t[1], t[1]))


# ---------------------------------------------------------------------------
# Property 6: PIC clause type resolution
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 6: PIC clause type resolution
class TestProperty6PICClauseTypeResolution:
    """
    For any IRField with a PIC clause, the IREnricher shall set java_type
    according to the PIC pattern, resolution_source to 'pic_clause', and
    resolution_confidence to 1.0.

    **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**
    """

    @given(pic=_pic_x_st)
    @settings(max_examples=100)
    def test_pic_x_resolves_to_string(self, pic: str):
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "String"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(pic=_pic_9_int_st)
    @settings(max_examples=100)
    def test_pic_9_le9_resolves_to_integer(self, pic: str):
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(pic=_pic_9_long_st)
    @settings(max_examples=100)
    def test_pic_9_gt9_resolves_to_long(self, pic: str):
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(data=_pic_9v_st)
    @settings(max_examples=100)
    def test_pic_9v_resolves_to_bigdecimal(self, data):
        pic, expected_precision, expected_scale = data
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"
        assert fd["java_precision"] == expected_precision
        assert fd["java_scale"] == expected_scale
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(pic=_pic_s9_int_st)
    @settings(max_examples=100)
    def test_pic_s9_le9_resolves_to_integer(self, pic: str):
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(pic=_pic_s9_long_st)
    @settings(max_examples=100)
    def test_pic_s9_gt9_resolves_to_long(self, pic: str):
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(data=_pic_s9v_st)
    @settings(max_examples=100)
    def test_pic_s9v_resolves_to_bigdecimal(self, data):
        pic, expected_precision, expected_scale = data
        ir = _make_ir([{"name": "WS-FIELD", "pic": pic}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"
        assert fd["java_precision"] == expected_precision
        assert fd["java_scale"] == expected_scale
        assert fd["resolution_source"] == "pic_clause"
        assert fd["resolution_confidence"] == 1.0


# ---------------------------------------------------------------------------
# Strategies for Property 7: USAGE clause type resolution
# ---------------------------------------------------------------------------

# COMP-3 with PIC S9(n)V9(m) → BigDecimal
_comp3_st = st.tuples(
    st.integers(min_value=1, max_value=15),  # integer digits
    st.integers(min_value=0, max_value=15),  # decimal digits
    st.sampled_from(["COMP-3", "COMPUTATIONAL-3"]),
).map(lambda t: {
    "pic": f"S9({t[0]})V9({t[1]})" if t[1] > 0 else f"S9({t[0]})",
    "usage": t[2],
    "expected_precision": t[0] + t[1],
    "expected_scale": t[1],
})

# COMP / COMP-4 with PIC 9(n), n ≤ 9 → Integer
_comp_int_st = st.tuples(
    st.integers(min_value=1, max_value=9),
    st.sampled_from(["COMP", "COMPUTATIONAL", "COMP-4", "COMPUTATIONAL-4"]),
).map(lambda t: {"pic": f"9({t[0]})", "usage": t[1]})

# COMP / COMP-4 with PIC 9(n), n > 9 → Long
_comp_long_st = st.tuples(
    st.integers(min_value=10, max_value=18),
    st.sampled_from(["COMP", "COMPUTATIONAL", "COMP-4", "COMPUTATIONAL-4"]),
).map(lambda t: {"pic": f"9({t[0]})", "usage": t[1]})

# COMP-5 with PIC 9(n), n ≤ 9 → Integer
_comp5_int_st = st.tuples(
    st.integers(min_value=1, max_value=9),
    st.sampled_from(["COMP-5", "COMPUTATIONAL-5"]),
).map(lambda t: {"pic": f"9({t[0]})", "usage": t[1]})

# COMP-5 with PIC 9(n), n > 9 → Long
_comp5_long_st = st.tuples(
    st.integers(min_value=10, max_value=18),
    st.sampled_from(["COMP-5", "COMPUTATIONAL-5"]),
).map(lambda t: {"pic": f"9({t[0]})", "usage": t[1]})

# COMP-2 → Double (no PIC needed)
_comp2_st = st.sampled_from(["COMP-2", "COMPUTATIONAL-2"])


# ---------------------------------------------------------------------------
# Property 7: USAGE clause type resolution
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 7: USAGE clause type resolution
class TestProperty7USAGEClauseTypeResolution:
    """
    For any IRField with a USAGE clause, the IREnricher shall set java_type
    according to the USAGE type, resolution_source to 'usage_clause', and
    correct precision/scale/rounding for COMP-3, confidence=0.8 for COMP-2.

    **Validates: Requirements 5.6, 5.9, 5.10, 5.11, 5.12**
    """

    @given(data=_comp3_st)
    @settings(max_examples=100)
    def test_comp3_resolves_to_bigdecimal(self, data):
        ir = _make_ir([{"name": "WS-PACKED", "pic": data["pic"], "usage": data["usage"]}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "BigDecimal"
        assert fd["java_precision"] == data["expected_precision"]
        assert fd["java_scale"] == data["expected_scale"]
        assert fd["rounding_mode"] == "HALF_UP"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(data=_comp_int_st)
    @settings(max_examples=100)
    def test_comp_le9_resolves_to_integer(self, data):
        ir = _make_ir([{"name": "WS-BIN", "pic": data["pic"], "usage": data["usage"]}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(data=_comp_long_st)
    @settings(max_examples=100)
    def test_comp_gt9_resolves_to_long(self, data):
        ir = _make_ir([{"name": "WS-BIN-BIG", "pic": data["pic"], "usage": data["usage"]}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(data=_comp5_int_st)
    @settings(max_examples=100)
    def test_comp5_le9_resolves_to_integer(self, data):
        ir = _make_ir([{"name": "WS-NAT", "pic": data["pic"], "usage": data["usage"]}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Integer"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(data=_comp5_long_st)
    @settings(max_examples=100)
    def test_comp5_gt9_resolves_to_long(self, data):
        ir = _make_ir([{"name": "WS-NAT-BIG", "pic": data["pic"], "usage": data["usage"]}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Long"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 1.0

    @given(usage=_comp2_st)
    @settings(max_examples=100)
    def test_comp2_resolves_to_double(self, usage: str):
        ir = _make_ir([{"name": "WS-FLOAT", "usage": usage}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "Double"
        assert fd["resolution_source"] == "usage_clause"
        assert fd["resolution_confidence"] == 0.8


# ---------------------------------------------------------------------------
# Strategies for Property 8: Fallback type resolution
# ---------------------------------------------------------------------------

# Field names without PIC or USAGE
_fallback_name_st = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
    min_size=1,
    max_size=30,
).filter(lambda s: s[0].isalpha())


# ---------------------------------------------------------------------------
# Property 8: Fallback type resolution for fields without PIC or USAGE
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 8: Fallback type resolution
class TestProperty8FallbackTypeResolution:
    """
    For any IRField with no PIC clause and no USAGE clause, the IREnricher
    shall set java_type to 'String', resolution_source to 'naming_heuristic',
    and resolution_confidence to 0.7.

    **Validates: Requirements 5.7**
    """

    @given(name=_fallback_name_st)
    @settings(max_examples=100)
    def test_no_pic_no_usage_resolves_to_string_fallback(self, name: str):
        ir = _make_ir([{"name": name}])
        IREnricher().resolve_types(ir)
        fd = ir["data_model"]["records"][0]["structure"]["children"][0]
        assert fd["java_type"] == "String"
        assert fd["resolution_source"] == "naming_heuristic"
        assert fd["resolution_confidence"] == 0.7


# ---------------------------------------------------------------------------
# Strategies for Property 9: All-fields-resolved invariant
# ---------------------------------------------------------------------------

# Generate a random field that may or may not have PIC/USAGE
_random_field_st = st.one_of(
    # PIC X field
    st.integers(min_value=1, max_value=50).map(
        lambda n: {"name": f"FLD-X-{n}", "pic": f"X({n})"}
    ),
    # PIC 9 field
    st.integers(min_value=1, max_value=18).map(
        lambda n: {"name": f"FLD-9-{n}", "pic": f"9({n})"}
    ),
    # PIC with V
    st.tuples(
        st.integers(min_value=1, max_value=10),
        st.integers(min_value=1, max_value=10),
    ).map(lambda t: {"name": f"FLD-V-{t[0]}", "pic": f"9({t[0]})V9({t[1]})"}),
    # USAGE COMP-2
    st.just({"name": "FLD-COMP2", "usage": "COMP-2"}),
    # USAGE COMP-3
    st.just({"name": "FLD-COMP3", "pic": "S9(5)V99", "usage": "COMP-3"}),
    # No PIC, no USAGE (fallback)
    st.just({"name": "FLD-FALLBACK"}),
)

# Generate a list of 1–10 random fields
_random_fields_st = st.lists(_random_field_st, min_size=1, max_size=10)

# Generate multiple records with random fields
_random_records_st = st.lists(
    st.tuples(
        st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-", min_size=3, max_size=15).filter(lambda s: s[0].isalpha()),
        _random_fields_st,
    ),
    min_size=1,
    max_size=3,
)


def _make_multi_record_ir(records_data):
    """Build an IR program dict with multiple records."""
    records = []
    for rec_name, fields in records_data:
        children = []
        for f in fields:
            child = {
                "type": "field",
                "name": f.get("name", "TEST-FIELD"),
                "level": 5,
                "pic": f.get("pic"),
                "usage": f.get("usage"),
            }
            children.append(child)
        records.append({
            "name": rec_name,
            "structure": {
                "type": "group",
                "name": rec_name,
                "level": 1,
                "children": children,
            },
        })
    return {
        "program_name": "TEST-MULTI",
        "data_model": {"records": records},
    }


# ---------------------------------------------------------------------------
# Property 9: IREnricher resolves all fields
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 9: IREnricher resolves all fields
class TestProperty9AllFieldsResolved:
    """
    For any IR program with one or more IRRecords containing IRFields, after
    the IREnricher runs resolve_types(), every IRField shall have a non-empty
    java_type and a non-empty resolution_source.

    **Validates: Requirements 5.8**
    """

    @given(records_data=_random_records_st)
    @settings(max_examples=100)
    def test_all_fields_have_type_and_source_after_resolve(self, records_data):
        ir = _make_multi_record_ir(records_data)
        IREnricher().resolve_types(ir)

        for record in ir["data_model"]["records"]:
            for child in record["structure"]["children"]:
                assert child.get("java_type", "") != "", (
                    f"Field {child['name']} has empty java_type"
                )
                assert child.get("resolution_source", "") != "", (
                    f"Field {child['name']} has empty resolution_source"
                )


# ---------------------------------------------------------------------------
# Helpers for REDEFINES tests
# ---------------------------------------------------------------------------

def _make_redefines_ir(redefining_fields, target_field=None):
    """Build an IR program with a target field and redefining fields.

    Args:
        redefining_fields: list of dicts, each with at least 'name' and 'redefines'.
            May also have 'pic', 'usage', 'type', 'children'.
        target_field: optional dict for the target field. If None, a default is created
            from the first redefining field's 'redefines' value.
    """
    if target_field is None and redefining_fields:
        target_name = redefining_fields[0].get("redefines", "WS-TARGET")
        target_field = {
            "type": "field",
            "name": target_name,
            "level": 5,
            "pic": "X(10)",
        }

    children = [target_field] if target_field else []
    for f in redefining_fields:
        child = {
            "type": f.get("type", "field"),
            "name": f.get("name", "REDEF-FIELD"),
            "level": f.get("level", 5),
            "pic": f.get("pic"),
            "usage": f.get("usage"),
            "redefines": f.get("redefines"),
        }
        if f.get("children"):
            child["children"] = f["children"]
        children.append(child)

    return {
        "program_name": "TEST-REDEFINES",
        "data_model": {
            "records": [
                {
                    "name": "WS-RECORD",
                    "structure": {
                        "type": "group",
                        "name": "WS-RECORD",
                        "level": 1,
                        "children": children,
                    },
                }
            ]
        },
    }


# ---------------------------------------------------------------------------
# Strategies for Property 10: REDEFINES target and interpretations
# ---------------------------------------------------------------------------

# Generate a COBOL-like field name
_cobol_name_st = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    min_size=2,
    max_size=8,
).map(lambda s: f"WS-{s}")

# Generate a redefining elementary field with a PIC clause
_redefining_field_st = st.tuples(
    _cobol_name_st,
    st.sampled_from(["X(10)", "9(5)", "S9(7)V99", "X(20)", "9(3)"]),
).map(lambda t: {
    "name": t[0],
    "redefines": "WS-TARGET",
    "pic": t[1],
    "type": "field",
})


# ---------------------------------------------------------------------------
# Property 10: REDEFINES resolution populates target and interpretations
# ---------------------------------------------------------------------------

REQUIRED_INTERP_KEYS = {"interpretation_name", "java_type", "field_layout"}

# Feature: authoritative-type-resolution, Property 10: REDEFINES resolution populates target and interpretations
class TestProperty10RedefinesTargetAndInterpretations:
    """
    For any IRField or IRFieldGroup with a redefines clause, after the
    IREnricher runs resolve_redefines(), redefines_target shall be set to
    the name of the redefined field, and each entry in
    redefines_interpretations shall contain exactly the keys
    interpretation_name, java_type, and field_layout.

    **Validates: Requirements 2.5, 6.1, 6.2**
    """

    @given(redef_field=_redefining_field_st)
    @settings(max_examples=100)
    def test_elementary_redefines_sets_target_and_interpretations(self, redef_field):
        """Elementary field with redefines gets target and valid interpretations."""
        ir = _make_redefines_ir([redef_field])
        # Resolve types first so java_type is populated
        enricher = IREnricher()
        enricher.resolve_types(ir)
        enricher.resolve_redefines(ir)

        # Find the redefining field
        children = ir["data_model"]["records"][0]["structure"]["children"]
        redef_node = None
        for c in children:
            if c.get("name") == redef_field["name"]:
                redef_node = c
                break

        assert redef_node is not None, f"Redefining field {redef_field['name']} not found"
        assert redef_node["redefines_target"] == "WS-TARGET"
        assert len(redef_node["redefines_interpretations"]) >= 1

        for interp in redef_node["redefines_interpretations"]:
            assert set(interp.keys()) == REQUIRED_INTERP_KEYS, (
                f"Interpretation keys {set(interp.keys())} != {REQUIRED_INTERP_KEYS}"
            )

    @given(
        pic1=st.sampled_from(["X(10)", "9(5)", "S9(3)V99"]),
        pic2=st.sampled_from(["X(20)", "9(8)", "S9(5)V9(3)"]),
    )
    @settings(max_examples=100)
    def test_group_redefines_sets_target_and_interpretations(self, pic1, pic2):
        """Group field with redefines gets target and valid interpretations."""
        group_field = {
            "name": "WS-REDEF-GROUP",
            "redefines": "WS-TARGET",
            "type": "group",
            "children": [
                {"type": "field", "name": "CHILD-A", "level": 10, "pic": pic1},
                {"type": "field", "name": "CHILD-B", "level": 10, "pic": pic2},
            ],
        }
        ir = _make_redefines_ir([group_field])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        enricher.resolve_redefines(ir)

        children = ir["data_model"]["records"][0]["structure"]["children"]
        group_node = None
        for c in children:
            if c.get("name") == "WS-REDEF-GROUP":
                group_node = c
                break

        assert group_node is not None
        assert group_node["redefines_target"] == "WS-TARGET"
        assert len(group_node["redefines_interpretations"]) >= 1

        for interp in group_node["redefines_interpretations"]:
            assert set(interp.keys()) == REQUIRED_INTERP_KEYS


# ---------------------------------------------------------------------------
# Strategies for Property 11: Distinct REDEFINES layouts
# ---------------------------------------------------------------------------

# Generate a list of PIC clauses (2–6 items) with possible duplicates
_pic_list_st = st.lists(
    st.sampled_from(["X(10)", "9(5)", "S9(7)V99", "X(20)", "9(3)", "S9(5)", "9(9)V9(2)"]),
    min_size=2,
    max_size=6,
)


# ---------------------------------------------------------------------------
# Property 11: REDEFINES creates one interpretation per distinct layout
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 11: REDEFINES creates one interpretation per distinct layout
class TestProperty11DistinctRedefinesLayouts:
    """
    For any REDEFINES group containing multiple elementary fields with
    different PIC clauses, the IREnricher shall create exactly one
    interpretation entry per distinct field layout.

    **Validates: Requirements 6.3**
    """

    @given(pic_list=_pic_list_st)
    @settings(max_examples=100)
    def test_one_interpretation_per_distinct_layout(self, pic_list):
        """Group REDEFINES produces exactly one interpretation per distinct PIC."""
        children = []
        for i, pic in enumerate(pic_list):
            children.append({
                "type": "field",
                "name": f"CHILD-{i}",
                "level": 10,
                "pic": pic,
            })

        group_field = {
            "name": "WS-REDEF-GROUP",
            "redefines": "WS-TARGET",
            "type": "group",
            "children": children,
        }

        ir = _make_redefines_ir([group_field])
        enricher = IREnricher()
        enricher.resolve_types(ir)
        enricher.resolve_redefines(ir)

        # Find the redefining group
        all_children = ir["data_model"]["records"][0]["structure"]["children"]
        group_node = None
        for c in all_children:
            if c.get("name") == "WS-REDEF-GROUP":
                group_node = c
                break

        assert group_node is not None
        interps = group_node["redefines_interpretations"]

        # Count distinct PIC layouts in the input
        distinct_layouts = set(pic_list)

        # There should be exactly one interpretation per distinct layout
        interp_layouts = [entry["field_layout"] for entry in interps]
        assert len(interp_layouts) == len(distinct_layouts), (
            f"Expected {len(distinct_layouts)} interpretations for "
            f"{len(distinct_layouts)} distinct layouts, got {len(interp_layouts)}"
        )
        assert set(interp_layouts) == distinct_layouts


# ---------------------------------------------------------------------------
# Helpers for OCCURS tests
# ---------------------------------------------------------------------------

def _make_occurs_ir(nodes, extra_fields=None):
    """Build an IR program with nodes that may have OCCURS clauses.

    Args:
        nodes: list of dicts representing fields/groups with occurs info.
        extra_fields: optional list of additional field dicts to include
            in the same record (e.g. controlling fields for ODO).
    """
    children = []
    for f in (extra_fields or []):
        child = {
            "type": f.get("type", "field"),
            "name": f.get("name", "EXTRA-FIELD"),
            "level": f.get("level", 5),
            "pic": f.get("pic"),
        }
        children.append(child)

    for n in nodes:
        child = {
            "type": n.get("type", "field"),
            "name": n.get("name", "OCCURS-FIELD"),
            "level": n.get("level", 5),
            "pic": n.get("pic"),
            "occurs": n.get("occurs"),
            "occurs_depending": n.get("occurs_depending"),
        }
        if n.get("children"):
            child["children"] = n["children"]
        children.append(child)

    return {
        "program_name": "TEST-OCCURS",
        "data_model": {
            "records": [
                {
                    "name": "WS-RECORD",
                    "structure": {
                        "type": "group",
                        "name": "WS-RECORD",
                        "level": 1,
                        "children": children,
                    },
                }
            ]
        },
    }


# ---------------------------------------------------------------------------
# Strategies for Property 12: Variable OCCURS resolution
# ---------------------------------------------------------------------------

# Generate variable OCCURS: max value (y) and controlling field name (z)
_var_occurs_st = st.tuples(
    st.integers(min_value=1, max_value=999),   # max value (y)
    st.text(
        alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        min_size=2,
        max_size=8,
    ).map(lambda s: f"WS-{s}-CTL"),            # controlling field name (z)
    st.sampled_from(["field", "group"]),        # node type
)


# ---------------------------------------------------------------------------
# Property 12: Variable OCCURS resolution
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 12: Variable OCCURS resolution
class TestProperty12VariableOCCURSResolution:
    """
    For any IRField or IRFieldGroup with an OCCURS x TO y DEPENDING ON z
    clause, after the IREnricher runs resolve_occurs(), occurs_max shall
    equal y and occurs_depending_on shall equal z.

    **Validates: Requirements 3.5, 3.6, 7.1**
    """

    @given(data=_var_occurs_st)
    @settings(max_examples=100)
    def test_variable_occurs_sets_max_and_depending_on(self, data):
        max_val, ctrl_field, node_type = data

        if node_type == "group":
            node = {
                "type": "group",
                "name": "WS-VAR-ARRAY",
                "occurs": max_val,
                "occurs_depending": ctrl_field,
                "children": [
                    {"type": "field", "name": "CHILD-A", "level": 10, "pic": "X(5)"},
                ],
            }
        else:
            node = {
                "type": "field",
                "name": "WS-VAR-ARRAY",
                "occurs": max_val,
                "occurs_depending": ctrl_field,
                "pic": "X(10)",
            }

        # Include the controlling field in the record so it's found
        extra = [{"name": ctrl_field, "pic": "9(4)"}]
        ir = _make_occurs_ir([node], extra_fields=extra)
        IREnricher().resolve_occurs(ir)

        # Find the OCCURS node
        all_children = ir["data_model"]["records"][0]["structure"]["children"]
        occurs_node = None
        for c in all_children:
            if c.get("name") == "WS-VAR-ARRAY":
                occurs_node = c
                break

        assert occurs_node is not None
        assert occurs_node["occurs_max"] == max_val
        assert occurs_node["occurs_depending_on"] == ctrl_field

    @given(data=_var_occurs_st)
    @settings(max_examples=100)
    def test_variable_occurs_missing_ctrl_field_sets_low_confidence(self, data):
        """When controlling field is not in the same record, confidence = 0.5."""
        max_val, ctrl_field, node_type = data

        node = {
            "type": node_type,
            "name": "WS-VAR-ARRAY",
            "occurs": max_val,
            "occurs_depending": ctrl_field,
            "pic": "X(10)" if node_type == "field" else None,
        }
        if node_type == "group":
            node["children"] = [
                {"type": "field", "name": "CHILD-A", "level": 10, "pic": "X(5)"},
            ]

        # Do NOT include the controlling field → should trigger warning
        ir = _make_occurs_ir([node])
        IREnricher().resolve_occurs(ir)

        all_children = ir["data_model"]["records"][0]["structure"]["children"]
        occurs_node = None
        for c in all_children:
            if c.get("name") == "WS-VAR-ARRAY":
                occurs_node = c
                break

        assert occurs_node is not None
        assert occurs_node["occurs_max"] == max_val
        assert occurs_node["occurs_depending_on"] == ctrl_field
        assert occurs_node.get("resolution_confidence") == 0.5


# ---------------------------------------------------------------------------
# Strategies for Property 13: Fixed OCCURS resolution
# ---------------------------------------------------------------------------

# Generate fixed OCCURS: n (array size) and node type
_fixed_occurs_st = st.tuples(
    st.integers(min_value=1, max_value=999),   # fixed size (n)
    st.sampled_from(["field", "group"]),        # node type
)


# ---------------------------------------------------------------------------
# Property 13: Fixed OCCURS resolution
# ---------------------------------------------------------------------------

# Feature: authoritative-type-resolution, Property 13: Fixed OCCURS resolution
class TestProperty13FixedOCCURSResolution:
    """
    For any IRField or IRFieldGroup with a fixed OCCURS n TIMES clause
    (no DEPENDING ON), after the IREnricher runs resolve_occurs(),
    occurs_max shall equal n and occurs_depending_on shall be None.

    **Validates: Requirements 5.14, 7.3**
    """

    @given(data=_fixed_occurs_st)
    @settings(max_examples=100)
    def test_fixed_occurs_sets_max_and_no_depending_on(self, data):
        n, node_type = data

        if node_type == "group":
            node = {
                "type": "group",
                "name": "WS-FIXED-ARRAY",
                "occurs": n,
                "children": [
                    {"type": "field", "name": "CHILD-A", "level": 10, "pic": "X(5)"},
                ],
            }
        else:
            node = {
                "type": "field",
                "name": "WS-FIXED-ARRAY",
                "occurs": n,
                "pic": "X(10)",
            }

        ir = _make_occurs_ir([node])
        IREnricher().resolve_occurs(ir)

        all_children = ir["data_model"]["records"][0]["structure"]["children"]
        occurs_node = None
        for c in all_children:
            if c.get("name") == "WS-FIXED-ARRAY":
                occurs_node = c
                break

        assert occurs_node is not None
        assert occurs_node["occurs_max"] == n
        assert occurs_node["occurs_depending_on"] is None
