"""Tests for shared consolidation_rules application."""

from shared.consolidation_rules import apply_consolidation_rules_to_ir, normalize_pic


def test_normalize_pic():
    assert normalize_pic("  x(01) ") == "X(01)"


def test_apply_consolidation_merges_flag_tag():
    ir_data = {
        "data_model": {
            "records": [
                {
                    "name": "R",
                    "fields": [
                        {
                            "name": "SW-FLAG",
                            "pic": "X(1)",
                            "condition_values": ["Y", "N"],
                        }
                    ],
                }
            ]
        }
    }
    rules = {
        "semantic_tag_overrides": [
            {
                "when": {
                    "pic_normalized": "X(1)",
                    "has_condition_values": True,
                },
                "merge_semantic_tags": ["flag"],
                "reason": "test",
            }
        ]
    }
    n = apply_consolidation_rules_to_ir(ir_data, rules)
    assert n == 1
    leaf = ir_data["data_model"]["records"][0]["fields"][0]
    assert "flag" in (leaf.get("semantic_tags") or [])
