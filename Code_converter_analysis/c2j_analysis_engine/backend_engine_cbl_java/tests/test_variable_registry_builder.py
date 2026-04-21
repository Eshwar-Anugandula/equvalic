"""Variable registry: nested IR fields and optional level-88 rows (RCA 077e132c)."""
import os
import sys
from pathlib import Path

try:
    import pytest
except ModuleNotFoundError:
    pytest = None  # type: ignore

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from core.ir_conversion import IRField, IRFieldType, IRRecord, dataclass_to_dict
from core.variable_registry_builder import build_variable_registry_from_ir_data


def test_build_registry_recurses_nested_group_fields():
    ir = {
        "program_name": "DEMO",
        "data_model": {
            "records": [
                {
                    "name": "WS-ROOT",
                    "fields": [
                        {
                            "name": "WS-GROUP",
                            "level": 5,
                            "pic": None,
                            "usage": None,
                            "fields": [
                                {
                                    "name": "WS-LEAF-A",
                                    "level": 10,
                                    "pic": "X(01)",
                                    "usage": "DISPLAY",
                                },
                                {
                                    "name": "WS-LEAF-B",
                                    "level": 10,
                                    "pic": "9(04)",
                                    "usage": "DISPLAY",
                                },
                            ],
                        }
                    ],
                }
            ]
        },
    }
    entries = build_variable_registry_from_ir_data(ir)
    names = {e["field_name"] for e in entries}
    assert "WS-GROUP" in names
    assert "WS-GROUP.WS-LEAF-A" in names
    assert "WS-GROUP.WS-LEAF-B" in names
    assert len(entries) == 3


def test_build_registry_conditions_when_env_enabled():
    ir = {
        "program_name": "DEMO",
        "data_model": {
            "records": [
                {
                    "name": "WS-ROOT",
                    "fields": [{"name": "WS-FLAG", "level": 5, "pic": "X(01)", "usage": "DISPLAY"}],
                    "conditions": [
                        {"name": "WS-FLAG-ON", "parent_field": "WS-FLAG", "condition_values": ["'Y'"]}
                    ],
                }
            ]
        },
    }
    old = os.environ.get("VARIABLE_REGISTRY_INCLUDE_CONDITIONS")
    try:
        os.environ["VARIABLE_REGISTRY_INCLUDE_CONDITIONS"] = "true"
        entries = build_variable_registry_from_ir_data(ir)
    finally:
        if old is None:
            os.environ.pop("VARIABLE_REGISTRY_INCLUDE_CONDITIONS", None)
        else:
            os.environ["VARIABLE_REGISTRY_INCLUDE_CONDITIONS"] = old

    cond_rows = [e for e in entries if e.get("cobol_type") == "CONDITION"]
    assert len(cond_rows) == 1
    assert cond_rows[0]["field_name"] == "WS-FLAG.WS-FLAG-ON"
    assert cond_rows[0]["level"] == 88


def test_build_registry_skips_conditions_by_default():
    ir = {
        "program_name": "DEMO",
        "data_model": {
            "records": [
                {
                    "name": "WS-ROOT",
                    "fields": [{"name": "WS-FLAG", "level": 5, "pic": "X(01)", "usage": "DISPLAY"}],
                    "conditions": [
                        {"name": "WS-FLAG-ON", "parent_field": "WS-FLAG", "condition_values": ["'Y'"]}
                    ],
                }
            ]
        },
    }
    os.environ.pop("VARIABLE_REGISTRY_INCLUDE_CONDITIONS", None)
    entries = build_variable_registry_from_ir_data(ir)
    assert not any(e.get("cobol_type") == "CONDITION" for e in entries)


def test_irfield_nested_fields_survive_dataclass_to_dict():
    rec = IRRecord(name="WS-ROOT", fields=[])
    grp = IRField(name="WS-GRP", type=IRFieldType.GROUP, level=5)
    grp.fields.append(IRField(name="WS-LEAF", type=IRFieldType.STRING, level=10, pic="X(01)"))
    rec.fields.append(grp)
    d = dataclass_to_dict(rec)
    assert len(d["fields"]) == 1
    assert len(d["fields"][0].get("fields") or []) == 1
    assert d["fields"][0]["fields"][0]["name"] == "WS-LEAF"


if __name__ == "__main__":
    test_build_registry_recurses_nested_group_fields()
    test_build_registry_conditions_when_env_enabled()
    test_build_registry_skips_conditions_by_default()
    test_irfield_nested_fields_survive_dataclass_to_dict()
    print("test_variable_registry_builder: ok")
