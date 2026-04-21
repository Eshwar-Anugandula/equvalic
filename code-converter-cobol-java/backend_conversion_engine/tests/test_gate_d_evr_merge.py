"""Tests for Gate D EVR merge conflict detection."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_d_evr_merge import merge_field_type_mappings_with_conflict_log


class _M:
    def __init__(self, gt: str):
        self.getter_return_type = gt
        self.domain_type = gt


class _Reg:
    def __init__(self, mapping):
        self.field_type_mappings = dict(mapping)


def test_merge_logs_conflict_when_types_differ():
    base = _Reg({"WS-A": _M("String")})
    incoming = _Reg({"WS-A": _M("Integer")})
    conflicts = merge_field_type_mappings_with_conflict_log(
        base, incoming, "PROG2", first_program="PROG1",
    )
    assert len(conflicts) == 1
    assert conflicts[0]["field"] == "WS-A"
    assert "String" in conflicts[0]["kept_java_type"]


def test_merge_adds_new_field_without_conflict():
    base = _Reg({"WS-A": _M("String")})
    incoming = _Reg({"WS-B": _M("Long")})
    conflicts = merge_field_type_mappings_with_conflict_log(
        base, incoming, "PROG2", first_program="PROG1",
    )
    assert conflicts == []
    assert "WS-B" in base.field_type_mappings
