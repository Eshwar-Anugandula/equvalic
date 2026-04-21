"""
Integration tests for Enhanced Variable Registry pipeline wiring.

Tests CP-8 (Phase 0 serialization presence) and CP-9 (Gate B.1 graceful degradation).

Validates: Requirements 2, 5, 9

NOTE: Does NOT import ConversionEngine (too many dependencies). Directly exercises
the Phase 0 build loop and Gate B.1 deserialization logic extracted from generator.py.
"""

import logging
import sys
import os
from unittest.mock import patch, MagicMock

import pytest

# Ensure the project root is on sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.constants import EVR_KEY
from core.enhanced_variable_registry import EnhancedVariableRegistry


# ---------------------------------------------------------------------------
# Helpers — minimal IR data builders
# ---------------------------------------------------------------------------

def _make_ir(program_name: str, field_names: list[str]) -> dict:
    """Build a minimal IR dict with records containing the given field names."""
    return {
        "program_name": program_name,
        "data_model": {
            "records": [
                {
                    "name": "WS-RECORD",
                    "fields": [
                        {"name": fn, "type": "STRING", "level": 5, "pic": "X(10)"}
                        for fn in field_names
                    ],
                    "conditions": [],
                }
            ],
        },
        "control_flow": {"paragraphs": []},
    }


def _run_phase0_evr_loop(ir_files: dict[str, dict], logger_obj=None) -> None:
    """
    Reproduce the Phase 0 Enhanced Variable Registry build loop from
    ConversionEngine.__init__ (generator.py).  Mutates ir_files in-place.
    """
    log = logger_obj or logging.getLogger(__name__)
    for program_name, ir_data in ir_files.items():
        try:
            evr = EnhancedVariableRegistry()
            evr.register_from_ir_program(ir_data)
            evr.finalize_registry()
            ir_data[EVR_KEY] = evr.to_dict()
            log.info(
                f"  ✓ Enhanced Variable Registry built for {program_name} "
                f"({len(evr.field_type_mappings)} fields)"
            )
        except Exception as e:
            log.warning(
                f"  ⚠ Enhanced Variable Registry failed for {program_name}: {e}",
                exc_info=True,
            )


def _run_gate_b1_evr_deserialize(ir_data: dict, program_name: str = "TEST",
                                  logger_obj=None) -> "EnhancedVariableRegistry | None":
    """
    Reproduce the Gate B.1 Enhanced Variable Registry deserialization logic
    from generate_services() in generator.py.  Returns the deserialized
    registry or None on failure/absence.
    """
    log = logger_obj or logging.getLogger(__name__)
    enhanced_registry = None
    evr_data = ir_data.get(EVR_KEY)
    if evr_data:
        try:
            enhanced_registry = EnhancedVariableRegistry.from_dict(evr_data)
            enhanced_registry.validate_immutability()
        except Exception as e:
            log.warning(
                f"  ⚠ Enhanced registry deserialization failed for {program_name}: {e}. "
                f"Falling back to GroundTruthRegistry for Gate B.1.",
                exc_info=True,
            )
            enhanced_registry = None
    else:
        log.warning(
            f"  ⚠ Enhanced registry absent for {program_name}. "
            f"Falling back to GroundTruthRegistry for Gate B.1."
        )
    return enhanced_registry


# ===========================================================================
# CP-8: Phase 0 serialization presence
# Validates: Requirement 2 AC 3
# ===========================================================================


class TestPhase0SerializationPresence:
    """After the Phase 0 EVR build loop, every program's ir_data must contain
    EVR_KEY with a valid deserializable dict — unless the build failed, in
    which case a warning was logged and other programs are unaffected.
    """

    def test_evr_key_present_for_all_programs(self):
        """Two programs -> both get EVR_KEY in ir_data."""
        ir_files = {
            "PROG1": _make_ir("PROG1", ["FIELD-A", "FIELD-B"]),
            "PROG2": _make_ir("PROG2", ["FIELD-X"]),
        }

        _run_phase0_evr_loop(ir_files)

        for prog_name, ir_data in ir_files.items():
            assert EVR_KEY in ir_data, f"{prog_name} missing {EVR_KEY}"

    def test_evr_value_is_deserializable_dict(self):
        """The stored value must be a dict that from_dict() can consume."""
        ir_files = {
            "PROG1": _make_ir("PROG1", ["ACCT-NUM", "CUST-NAME"]),
            "PROG2": _make_ir("PROG2", ["BAL-AMT"]),
        }

        _run_phase0_evr_loop(ir_files)

        for prog_name, ir_data in ir_files.items():
            evr_dict = ir_data[EVR_KEY]
            assert isinstance(evr_dict, dict), f"{prog_name}: EVR value is not a dict"
            # Must round-trip through from_dict without error
            registry = EnhancedVariableRegistry.from_dict(evr_dict)
            assert isinstance(registry, EnhancedVariableRegistry)

    def test_deserialized_registry_is_finalized(self):
        """The deserialized registry must have _is_finalized == True."""
        ir_files = {"PROG1": _make_ir("PROG1", ["FIELD-A"])}

        _run_phase0_evr_loop(ir_files)

        registry = EnhancedVariableRegistry.from_dict(ir_files["PROG1"][EVR_KEY])
        assert registry._is_finalized is True

    def test_deserialized_registry_has_expected_fields(self):
        """The deserialized registry must contain the fields from the IR."""
        ir_files = {"PROG1": _make_ir("PROG1", ["ACCT-NUM", "CUST-NAME"])}

        _run_phase0_evr_loop(ir_files)

        registry = EnhancedVariableRegistry.from_dict(ir_files["PROG1"][EVR_KEY])
        assert "ACCT-NUM" in registry.field_type_mappings
        assert "CUST-NAME" in registry.field_type_mappings

    def test_one_program_failure_does_not_block_others(self):
        """If one program's build fails, other programs still get EVR_KEY."""
        ir_files = {
            "GOOD-PROG": _make_ir("GOOD-PROG", ["FIELD-A"]),
            "BAD-PROG": _make_ir("BAD-PROG", ["FIELD-X"]),
        }

        # Patch register_from_ir_program to raise only for BAD-PROG
        original_register = EnhancedVariableRegistry.register_from_ir_program

        def _failing_register(self_evr, ir_data):
            prog = ir_data.get("program_name", "")
            if prog == "BAD-PROG":
                raise RuntimeError("Simulated build failure")
            return original_register(self_evr, ir_data)

        with patch.object(
            EnhancedVariableRegistry, "register_from_ir_program", _failing_register
        ):
            _run_phase0_evr_loop(ir_files)

        # GOOD-PROG must still have EVR_KEY
        assert EVR_KEY in ir_files["GOOD-PROG"]
        registry = EnhancedVariableRegistry.from_dict(ir_files["GOOD-PROG"][EVR_KEY])
        assert "FIELD-A" in registry.field_type_mappings

        # BAD-PROG must NOT have EVR_KEY (build failed)
        assert EVR_KEY not in ir_files["BAD-PROG"]

    def test_one_program_failure_logs_warning(self, caplog):
        """A failing program must produce a warning log entry."""
        ir_files = {
            "GOOD-PROG": _make_ir("GOOD-PROG", ["FIELD-A"]),
            "BAD-PROG": _make_ir("BAD-PROG", ["FIELD-X"]),
        }

        original_register = EnhancedVariableRegistry.register_from_ir_program

        def _failing_register(self_evr, ir_data):
            prog = ir_data.get("program_name", "")
            if prog == "BAD-PROG":
                raise RuntimeError("Simulated build failure")
            return original_register(self_evr, ir_data)

        with patch.object(
            EnhancedVariableRegistry, "register_from_ir_program", _failing_register
        ):
            with caplog.at_level(logging.WARNING):
                _run_phase0_evr_loop(ir_files)

        assert any(
            "Enhanced Variable Registry failed" in msg and "BAD-PROG" in msg
            for msg in caplog.messages
        ), "Expected warning about BAD-PROG failure"

    def test_three_programs_all_get_evr_key(self):
        """Three programs -> all three get EVR_KEY."""
        ir_files = {
            "PROG1": _make_ir("PROG1", ["F1"]),
            "PROG2": _make_ir("PROG2", ["F2", "F3"]),
            "PROG3": _make_ir("PROG3", ["F4", "F5", "F6"]),
        }

        _run_phase0_evr_loop(ir_files)

        for prog_name in ir_files:
            assert EVR_KEY in ir_files[prog_name], f"{prog_name} missing {EVR_KEY}"


# ===========================================================================
# CP-9: Gate B.1 graceful degradation
# Validates: Requirement 5 AC 5, Requirement 9
# ===========================================================================


class TestGateB1GracefulDegradation:
    """Gate B.1 must degrade gracefully in three scenarios:
    1. EVR_KEY absent from ir_data
    2. EVR_KEY present but corrupt (not a valid dict)
    3. EVR_KEY present and valid but validate_immutability() raises

    In all cases: no exception propagates, a warning is logged, and
    GroundTruthRegistry is the type authority (enhanced_registry == None).
    """

    # ── Scenario 1: EVR_KEY absent ──

    def test_absent_evr_key_returns_none(self):
        """When EVR_KEY is missing, enhanced_registry must be None."""
        ir_data = {"program_name": "PROG1", "data_model": {}}

        result = _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert result is None

    def test_absent_evr_key_logs_warning(self, caplog):
        """When EVR_KEY is missing, a warning must be logged."""
        ir_data = {"program_name": "PROG1", "data_model": {}}

        with caplog.at_level(logging.WARNING):
            _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert any(
            "Enhanced registry absent" in msg and "PROG1" in msg
            for msg in caplog.messages
        ), "Expected warning about absent EVR_KEY"

    def test_absent_evr_key_no_exception(self):
        """When EVR_KEY is missing, no exception propagates."""
        ir_data = {"program_name": "PROG1", "data_model": {}}

        # Must not raise
        _run_gate_b1_evr_deserialize(ir_data, "PROG1")

    # ── Scenario 2: EVR_KEY present but corrupt ──

    def test_corrupt_evr_value_returns_none(self):
        """When EVR_KEY is present but not a valid dict, enhanced_registry must be None."""
        ir_data = {EVR_KEY: "not-a-valid-dict"}

        result = _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert result is None

    def test_corrupt_evr_value_logs_warning_with_exc_info(self, caplog):
        """When EVR_KEY is corrupt, a warning with stack trace must be logged."""
        ir_data = {EVR_KEY: "not-a-valid-dict"}

        with caplog.at_level(logging.WARNING):
            _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert any(
            "deserialization failed" in msg and "PROG1" in msg
            for msg in caplog.messages
        ), "Expected warning about deserialization failure"

    def test_corrupt_evr_value_no_exception(self):
        """When EVR_KEY is corrupt, no exception propagates."""
        ir_data = {EVR_KEY: 12345}  # int, not a dict

        # Must not raise
        _run_gate_b1_evr_deserialize(ir_data, "PROG1")

    def test_corrupt_evr_list_value_returns_none(self):
        """When EVR_KEY is a list instead of dict, enhanced_registry must be None."""
        ir_data = {EVR_KEY: [1, 2, 3]}

        result = _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert result is None

    # ── Scenario 3: EVR_KEY valid but validate_immutability() raises ──

    def test_immutability_failure_returns_none(self):
        """When validate_immutability() raises, enhanced_registry must be None."""
        # Build a valid EVR dict, then tamper with immutability
        evr = EnhancedVariableRegistry()
        ir_data_build = _make_ir("PROG1", ["FIELD-A"])
        evr.register_from_ir_program(ir_data_build)
        evr.finalize_registry()
        evr_dict = evr.to_dict()

        # Tamper: set a field's is_immutable to False
        first_field = next(iter(evr_dict["field_type_mappings"].values()))
        first_field["is_immutable"] = False

        ir_data = {EVR_KEY: evr_dict}

        result = _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert result is None

    def test_immutability_failure_logs_warning_with_exc_info(self, caplog):
        """When validate_immutability() raises, a warning with stack trace must be logged."""
        evr = EnhancedVariableRegistry()
        ir_data_build = _make_ir("PROG1", ["FIELD-A"])
        evr.register_from_ir_program(ir_data_build)
        evr.finalize_registry()
        evr_dict = evr.to_dict()

        # Tamper: set a field's is_immutable to False
        first_field = next(iter(evr_dict["field_type_mappings"].values()))
        first_field["is_immutable"] = False

        ir_data = {EVR_KEY: evr_dict}

        with caplog.at_level(logging.WARNING):
            _run_gate_b1_evr_deserialize(ir_data, "PROG1")

        assert any(
            "deserialization failed" in msg and "PROG1" in msg
            for msg in caplog.messages
        ), "Expected warning about immutability validation failure"

    def test_immutability_failure_no_exception(self):
        """When validate_immutability() raises, no exception propagates."""
        evr = EnhancedVariableRegistry()
        ir_data_build = _make_ir("PROG1", ["FIELD-A"])
        evr.register_from_ir_program(ir_data_build)
        evr.finalize_registry()
        evr_dict = evr.to_dict()

        # Tamper: set a field's is_immutable to False
        first_field = next(iter(evr_dict["field_type_mappings"].values()))
        first_field["is_immutable"] = False

        ir_data = {EVR_KEY: evr_dict}

        # Must not raise
        _run_gate_b1_evr_deserialize(ir_data, "PROG1")

    # ── Cross-scenario: valid EVR_KEY works correctly ──

    def test_valid_evr_key_returns_registry(self):
        """When EVR_KEY is valid and immutable, enhanced_registry is returned."""
        ir_files = {"PROG1": _make_ir("PROG1", ["FIELD-A"])}
        _run_phase0_evr_loop(ir_files)

        result = _run_gate_b1_evr_deserialize(ir_files["PROG1"], "PROG1")

        assert result is not None
        assert isinstance(result, EnhancedVariableRegistry)
        assert "FIELD-A" in result.field_type_mappings

    def test_valid_evr_key_no_warning_logged(self, caplog):
        """When EVR_KEY is valid, no warning should be logged about degradation."""
        ir_files = {"PROG1": _make_ir("PROG1", ["FIELD-A"])}
        _run_phase0_evr_loop(ir_files)

        with caplog.at_level(logging.WARNING):
            _run_gate_b1_evr_deserialize(ir_files["PROG1"], "PROG1")

        degradation_warnings = [
            msg for msg in caplog.messages
            if "deserialization failed" in msg or "Enhanced registry absent" in msg
        ]
        assert len(degradation_warnings) == 0, (
            f"Unexpected degradation warnings: {degradation_warnings}"
        )
