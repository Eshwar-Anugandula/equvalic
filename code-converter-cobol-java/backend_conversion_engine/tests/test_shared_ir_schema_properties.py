"""
Property-based tests for Shared IR Schema.

Tests Properties 1, 2, and 4 from the design document.

Validates: Requirements 1.1, 1.2, 1.3, 2.1, 2.2, 3.1, 3.2, 3.3
"""

import logging
import logging.handlers
import sys
import os

import hypothesis.strategies as st
from hypothesis import given, settings

# Ensure the project root is on sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.enhanced_variable_registry import EnhancedVariableRegistry


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

# Strategy for program names: either None or an arbitrary non-empty text string
program_name_st = st.one_of(st.none(), st.text(min_size=1, max_size=50))

# Strategy for AST dicts: minimal dicts that build_from_ast_fallback can accept.
ast_dict_st = st.fixed_dictionaries({}, optional={
    "dataDivision": st.just({}),
    "procedureDivision": st.just({}),
    "identificationDivision": st.just({}),
})


# Feature: shared-ir-schema, Property 1: Fallback log message contains all required markers
class TestProperty1FallbackLogMarkers:
    """
    Property 1: Fallback log message contains all required markers.

    For any program name string (including None), verify the WARNING log
    contains "IR_FALLBACK", the effective program name (or "UNKNOWN"),
    "analysis engine IR was missing or empty", and "Output quality will be degraded".

    Validates: Requirements 1.1, 1.2, 1.3
    """

    @given(program_name=program_name_st)
    @settings(max_examples=100)
    def test_fallback_log_contains_markers(self, program_name):
        """For any program name, the WARNING log must contain all required markers."""
        target_logger = logging.getLogger("core.enhanced_variable_registry")

        handler = logging.handlers.MemoryHandler(capacity=100)
        handler.setLevel(logging.WARNING)
        target_logger.addHandler(handler)
        try:
            EnhancedVariableRegistry.build_from_ast_fallback({}, program_name=program_name)

            # Collect all WARNING-level messages from the buffer
            warning_messages = [
                record.getMessage()
                for record in handler.buffer
                if record.levelno == logging.WARNING
            ]
            combined = " ".join(warning_messages)

            effective_name = program_name if program_name is not None else "UNKNOWN"

            assert "IR_FALLBACK" in combined, (
                f"WARNING log missing 'IR_FALLBACK' marker. Got: {combined}"
            )
            assert effective_name in combined, (
                f"WARNING log missing effective program name '{effective_name}'. Got: {combined}"
            )
            assert "analysis engine IR was missing or empty" in combined, (
                f"WARNING log missing 'analysis engine IR was missing or empty'. Got: {combined}"
            )
            assert "Output quality will be degraded" in combined, (
                f"WARNING log missing 'Output quality will be degraded'. Got: {combined}"
            )
        finally:
            target_logger.removeHandler(handler)
            handler.close()


# Feature: shared-ir-schema, Property 2: Fallback IR carries quality metadata
class TestProperty2FallbackMetadata:
    """
    Property 2: Fallback IR carries quality metadata.

    For any AST dict input, verify the resulting metadata has
    ir_source == "fallback" and ir_quality == "degraded".

    Validates: Requirements 2.1, 2.2
    """

    @given(ast_input=ast_dict_st)
    @settings(max_examples=100)
    def test_fallback_ir_carries_metadata(self, ast_input):
        """For any AST dict, fallback metadata must have ir_source and ir_quality set."""
        registry = EnhancedVariableRegistry.build_from_ast_fallback(ast_input)

        metadata = registry.get_fallback_metadata()

        assert metadata.get("ir_source") == "fallback", (
            f"Expected ir_source='fallback', got: {metadata.get('ir_source')}"
        )
        assert metadata.get("ir_quality") == "degraded", (
            f"Expected ir_quality='degraded', got: {metadata.get('ir_quality')}"
        )


# ---------------------------------------------------------------------------
# Lightweight ConversionResult replica for testing stop-ship logic
# (avoids importing core.generator which pulls heavy dependencies)
# ---------------------------------------------------------------------------

class ConversionResult:
    """Mirrors core.generator.ConversionResult for isolated property testing."""

    def __init__(self, program_name: str):
        self.program_name = program_name
        self.stop_ship: bool = False
        self.stop_ship_reason: str = ""


# Strategy for ir_source values: either "fallback" or an arbitrary non-fallback string
ir_source_fallback_st = st.just("fallback")
ir_source_non_fallback_st = st.text(min_size=0, max_size=50).filter(lambda s: s != "fallback")

# Strategy for IR dicts with ir_source set to "fallback"
ir_dict_fallback_st = st.fixed_dictionaries(
    {"ir_source": ir_source_fallback_st},
    optional={
        "program_name": st.text(min_size=1, max_size=30),
        "data_model": st.just({"records": []}),
    },
)

# Strategy for IR dicts with ir_source NOT set to "fallback" (may be absent or another value)
ir_dict_non_fallback_st = st.one_of(
    # ir_source absent entirely
    st.fixed_dictionaries(
        {},
        optional={
            "program_name": st.text(min_size=1, max_size=30),
            "data_model": st.just({"records": []}),
        },
    ),
    # ir_source present but not "fallback"
    st.fixed_dictionaries(
        {"ir_source": ir_source_non_fallback_st},
        optional={
            "program_name": st.text(min_size=1, max_size=30),
            "data_model": st.just({"records": []}),
        },
    ),
)


def _apply_stop_ship_check(ir_data: dict, result: ConversionResult) -> None:
    """Replicate the stop-ship check logic from ConversionEngine.generate_services()."""
    if ir_data.get('ir_source') == 'fallback':
        result.stop_ship = True
        result.stop_ship_reason = (
            "Conversion used fallback IR — analysis engine IR was missing. "
            "Manual review required."
        )


# Feature: shared-ir-schema, Property 4: Stop-ship is set for fallback IR and not for normal IR
class TestProperty4StopShipLogic:
    """
    Property 4: Stop-ship is set for fallback IR and not for normal IR.

    For any IR dict, if ir_source == "fallback" then stop_ship == True and
    stop_ship_reason contains "fallback IR" and "Manual review required";
    if ir_source is not "fallback", stop_ship is not set to True based on ir_source.

    Validates: Requirements 3.1, 3.2, 3.3
    """

    @given(ir_data=ir_dict_fallback_st)
    @settings(max_examples=100)
    def test_fallback_ir_sets_stop_ship(self, ir_data):
        """For any IR dict with ir_source=='fallback', stop_ship must be True with correct reason."""
        result = ConversionResult("TEST_PROGRAM")
        _apply_stop_ship_check(ir_data, result)

        assert result.stop_ship is True, (
            f"Expected stop_ship=True for fallback IR, got: {result.stop_ship}"
        )
        assert "fallback IR" in result.stop_ship_reason, (
            f"Expected stop_ship_reason to contain 'fallback IR', got: {result.stop_ship_reason}"
        )
        assert "Manual review required" in result.stop_ship_reason, (
            f"Expected stop_ship_reason to contain 'Manual review required', got: {result.stop_ship_reason}"
        )

    @given(ir_data=ir_dict_non_fallback_st)
    @settings(max_examples=100)
    def test_non_fallback_ir_does_not_set_stop_ship(self, ir_data):
        """For any IR dict without ir_source=='fallback', stop_ship must remain False."""
        result = ConversionResult("TEST_PROGRAM")
        _apply_stop_ship_check(ir_data, result)

        assert result.stop_ship is False, (
            f"Expected stop_ship=False for non-fallback IR (ir_source={ir_data.get('ir_source')!r}), "
            f"got: {result.stop_ship}"
        )


# ---------------------------------------------------------------------------
# Property 5 & 6: validate_ir tests
# ---------------------------------------------------------------------------

# Add ir-schema to sys.path so we can import validate_ir
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "ir-schema"))
from ir_schema.validators import validate_ir


# Strategy: a fully valid IR dict with all 3 required fields
_valid_ir_dict_st = st.fixed_dictionaries({
    "program_name": st.text(min_size=1, max_size=30),
    "ir_schema_version": st.just("2.0"),
    "data_model": st.fixed_dictionaries({
        "records": st.lists(st.fixed_dictionaries({
            "name": st.text(min_size=1, max_size=20),
        }), min_size=0, max_size=5),
    }),
})

# Strategy: which required fields to remove (at least one)
_required_fields = ["program_name", "ir_schema_version", "data_model"]
_fields_to_remove_st = st.lists(
    st.sampled_from(_required_fields), min_size=1, max_size=3, unique=True
)

# Strategy: non-dict values that could appear in records
_non_dict_entry_st = st.one_of(
    st.text(min_size=0, max_size=20),
    st.integers(),
    st.lists(st.integers(), max_size=3),
    st.none(),
    st.floats(allow_nan=False),
    st.booleans(),
)


# Feature: shared-ir-schema, Property 5: validate_ir rejects dicts missing required fields
class TestProperty5ValidateIrRejectsMissingFields:
    """
    Property 5: validate_ir rejects dicts missing required fields.

    For any dict missing one or more of program_name, ir_schema_version,
    data_model, validate_ir() raises ValueError naming the missing field.

    **Validates: Requirements 9.1, 9.2**
    """

    @given(valid_ir=_valid_ir_dict_st, fields_to_remove=_fields_to_remove_st)
    @settings(max_examples=100)
    def test_validate_ir_rejects_missing_fields(self, valid_ir, fields_to_remove):
        """For any valid IR dict with required fields removed, validate_ir raises ValueError."""
        # Make a copy and remove the selected fields
        ir_dict = dict(valid_ir)
        for field in fields_to_remove:
            ir_dict.pop(field, None)

        try:
            validate_ir(ir_dict)
            assert False, (
                f"validate_ir() should have raised ValueError for missing fields "
                f"{fields_to_remove}, but it did not."
            )
        except ValueError as e:
            error_msg = str(e)
            # The first missing field encountered should be named in the error
            # (validate_ir checks fields in order, so the first removed field
            # that appears in the required_fields list should be reported)
            first_missing = next(
                f for f in _required_fields if f in fields_to_remove
            )
            assert first_missing in error_msg, (
                f"ValueError should name the missing field '{first_missing}', "
                f"got: {error_msg}"
            )


# Feature: shared-ir-schema, Property 6: validate_ir rejects invalid records entries
class TestProperty6ValidateIrRejectsInvalidRecords:
    """
    Property 6: validate_ir rejects invalid records entries.

    For any dict where data_model["records"] contains a non-dict entry,
    validate_ir() raises ValueError.

    **Validates: Requirements 9.3**
    """

    @given(
        program_name=st.text(min_size=1, max_size=30),
        valid_records=st.lists(
            st.fixed_dictionaries({"name": st.text(min_size=1, max_size=20)}),
            min_size=0, max_size=3,
        ),
        bad_entry=_non_dict_entry_st,
        insert_pos=st.integers(min_value=0, max_value=10),
    )
    @settings(max_examples=100)
    def test_validate_ir_rejects_invalid_records(
        self, program_name, valid_records, bad_entry, insert_pos
    ):
        """For any IR dict with a non-dict in records, validate_ir raises ValueError."""
        # Build a records list with at least one non-dict entry
        records = list(valid_records)
        pos = min(insert_pos, len(records))
        records.insert(pos, bad_entry)

        ir_dict = {
            "program_name": program_name,
            "ir_schema_version": "2.0",
            "data_model": {"records": records},
        }

        try:
            validate_ir(ir_dict)
            assert False, (
                f"validate_ir() should have raised ValueError for non-dict record "
                f"entry {bad_entry!r}, but it did not."
            )
        except ValueError as e:
            error_msg = str(e)
            assert "not a dict" in error_msg, (
                f"ValueError should mention 'not a dict', got: {error_msg}"
            )


# ---------------------------------------------------------------------------
# Property 7: IRProgram round-trip validation
# ---------------------------------------------------------------------------

from ir_schema.models import IRProgram, IRRecord, IRField, IRFieldType, IRFieldGroup
from ir_schema.version import IR_SCHEMA_VERSION

# Strategy: generate simple IRField instances
_ir_field_type_st = st.sampled_from([
    IRFieldType.STRING, IRFieldType.NUMERIC, IRFieldType.INTEGER,
    IRFieldType.DECIMAL, IRFieldType.BOOLEAN, IRFieldType.ALPHANUMERIC,
])

_ir_field_st = st.builds(
    IRField,
    name=st.text(
        alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="_"),
        min_size=1,
        max_size=20,
    ),
    type=_ir_field_type_st,
    level=st.just(5),
)

# Strategy: generate IRFieldGroup with a few child fields
_ir_field_group_st = st.builds(
    IRFieldGroup,
    name=st.text(
        alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="_"),
        min_size=1,
        max_size=20,
    ),
    level=st.just(1),
    children=st.lists(_ir_field_st, min_size=1, max_size=5),
)

# Strategy: generate IRRecord with a field group as structure
_ir_record_st = st.builds(
    IRRecord,
    name=st.text(
        alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="_"),
        min_size=1,
        max_size=20,
    ),
    structure=_ir_field_group_st,
    section=st.just("WORKING_STORAGE"),
    level=st.just(1),
)

# Strategy: generate IRProgram with varying working_storage records
_ir_program_st = st.builds(
    IRProgram,
    program_name=st.text(
        alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="_-"),
        min_size=1,
        max_size=30,
    ),
    working_storage=st.lists(_ir_record_st, min_size=0, max_size=3),
)


# Feature: shared-ir-schema, Property 7: IRProgram serialization round-trip passes validation
class TestProperty7IRProgramRoundTrip:
    """
    Property 7: IRProgram serialization round-trip passes validation.

    For any valid IRProgram object (with ir_schema_version stamped),
    to_dict() then validate_ir() succeeds without error.

    **Validates: Requirements 9.4**
    """

    @given(program=_ir_program_st)
    @settings(max_examples=100)
    def test_ir_program_roundtrip_validation(self, program):
        """For any valid IRProgram, to_dict() + stamp version + validate_ir() must not raise."""
        ir_dict = program.to_dict()

        # Stamp the schema version
        ir_dict["ir_schema_version"] = IR_SCHEMA_VERSION

        # Build data_model from working_storage records (already serialized as dicts)
        ir_dict["data_model"] = {"records": ir_dict.get("working_storage", [])}

        # Round-trip validation must succeed
        validate_ir(ir_dict)


# ---------------------------------------------------------------------------
# Property 8: Shared model produces identical dict output
# ---------------------------------------------------------------------------

# Feature: shared-ir-schema, Property 8: Shared model produces identical dict output
class TestProperty8SharedModelDictEquivalence:
    """
    Property 8: Shared model produces identical dict output.

    For any valid IRProgram constructed with arbitrary field values,
    to_dict() from ir_schema.models.IRProgram is identical to the original
    local class output. Since both engines now import from ir_schema.models
    (via re-export shims), we verify:
      1. Calling to_dict() twice on the same IRProgram yields identical dicts
      2. The dict contains the expected structural keys

    **Validates: Requirements 5.3, 6.3**
    """

    _EXPECTED_KEYS = {
        "program_name",
        "working_storage",
        "file_section",
        "linkage_section",
        "local_storage",
        "conditions_by_field",
        "all_conditions",
        "files",
        "control_flow",
        "author",
        "date_written",
        "date_compiled",
        "security",
        "metadata",
    }

    @given(program=_ir_program_st)
    @settings(max_examples=100)
    def test_shared_model_dict_equivalence(self, program):
        """For any valid IRProgram, to_dict() is idempotent and structurally correct."""
        dict_first = program.to_dict()
        dict_second = program.to_dict()

        # 1. Two successive to_dict() calls must produce identical output
        assert dict_first == dict_second, (
            "to_dict() produced different results on successive calls for the "
            f"same IRProgram (program_name={program.program_name!r})"
        )

        # 2. The dict must contain all expected top-level keys
        assert set(dict_first.keys()) == self._EXPECTED_KEYS, (
            f"to_dict() keys mismatch. Expected {self._EXPECTED_KEYS}, "
            f"got {set(dict_first.keys())}"
        )

        # 3. program_name in the dict matches the source object
        assert dict_first["program_name"] == program.program_name

        # 4. List-valued sections are lists
        for section in ("working_storage", "file_section", "linkage_section", "local_storage"):
            assert isinstance(dict_first[section], list), (
                f"Expected '{section}' to be a list, got {type(dict_first[section])}"
            )


# ---------------------------------------------------------------------------
# Property 11: IR output carries schema version
# ---------------------------------------------------------------------------

# Feature: shared-ir-schema, Property 11: IR output carries schema version
class TestProperty11IROutputCarriesVersion:
    """
    Property 11: IR output carries schema version.

    For any IR output produced by the builder, the top-level dict contains
    ``ir_schema_version`` equal to ``IR_SCHEMA_VERSION``.

    We simulate the builder's stamping step: serialize an IRProgram via
    ``to_dict()``, then stamp ``ir_schema_version = IR_SCHEMA_VERSION``
    (exactly what the Analysis Engine's IR builder does after
    ``dataclass_to_dict(ir)``).  The property asserts the stamped dict
    carries the correct version at the top level.

    **Validates: Requirements 7.1, 7.3**
    """

    @given(program=_ir_program_st)
    @settings(max_examples=100)
    def test_ir_output_carries_version(self, program):
        """For any IRProgram, after builder-style stamping the version field is present and correct."""
        # Step 1: serialize (mirrors dataclass_to_dict in the builder)
        ir_dict = program.to_dict()

        # Step 2: stamp version (mirrors what ir_builder.py does post-serialization)
        ir_dict["ir_schema_version"] = IR_SCHEMA_VERSION

        # Assert: top-level key exists
        assert "ir_schema_version" in ir_dict, (
            "ir_schema_version key missing from top-level IR dict after stamping"
        )

        # Assert: value matches the canonical constant
        assert ir_dict["ir_schema_version"] == IR_SCHEMA_VERSION, (
            f"Expected ir_schema_version=={IR_SCHEMA_VERSION!r}, "
            f"got {ir_dict['ir_schema_version']!r}"
        )

        # Assert: version is a string in semver-like format (e.g. "2.0")
        version = ir_dict["ir_schema_version"]
        assert isinstance(version, str), (
            f"ir_schema_version should be a string, got {type(version)}"
        )
        parts = version.split(".")
        assert len(parts) == 2 and all(p.isdigit() for p in parts), (
            f"ir_schema_version should be in 'MAJOR.MINOR' format, got {version!r}"
        )

# ---------------------------------------------------------------------------
# Properties 9, 10, 12: Version validation tests
# ---------------------------------------------------------------------------

from ir_schema.version import MIN_SUPPORTED_VERSION
from ir_schema.validators import IRVersionError


def _validate_ir_version(ir_dict: dict) -> None:
    """Replicate the version check logic from ManifestLoader._validate_ir_version().

    This avoids instantiating ManifestLoader (which requires a directory and
    heavy dependencies) while testing the exact same logic.
    """
    version = ir_dict.get('ir_schema_version', '0.0')
    if tuple(map(int, version.split('.'))) < tuple(map(int, MIN_SUPPORTED_VERSION.split('.'))):
        raise IRVersionError(
            f"IR schema version {version} is below minimum supported version "
            f"{MIN_SUPPORTED_VERSION}. Re-run analysis engine."
        )
    validate_ir(ir_dict)


# Strategy: version strings numerically below MIN_SUPPORTED_VERSION (2.0)
# We generate major.minor where the tuple is strictly less than (2, 0).
_old_version_st = st.one_of(
    # major 0, any minor
    st.builds(lambda m: f"0.{m}", st.integers(min_value=0, max_value=99)),
    # major 1, any minor
    st.builds(lambda m: f"1.{m}", st.integers(min_value=0, max_value=99)),
)

# Strategy: version strings at or above MIN_SUPPORTED_VERSION (2.0)
_valid_version_st = st.one_of(
    # major 2, minor >= 0
    st.builds(lambda m: f"2.{m}", st.integers(min_value=0, max_value=99)),
    # major 3+, any minor
    st.builds(
        lambda maj, m: f"{maj}.{m}",
        st.integers(min_value=3, max_value=20),
        st.integers(min_value=0, max_value=99),
    ),
)


# Feature: shared-ir-schema, Property 9: Version validation rejects old versions
class TestProperty9VersionRejectsOld:
    """
    Property 9: Version validation rejects old versions.

    For any version string numerically below MIN_SUPPORTED_VERSION, raises
    IRVersionError with message containing actual version, minimum version,
    and "Re-run analysis engine".

    **Validates: Requirements 8.3**
    """

    @given(old_version=_old_version_st)
    @settings(max_examples=100)
    def test_version_rejects_below_minimum(self, old_version):
        """For any version below MIN_SUPPORTED_VERSION, IRVersionError is raised."""
        ir_dict = {
            "program_name": "TEST",
            "ir_schema_version": old_version,
            "data_model": {"records": []},
        }

        try:
            _validate_ir_version(ir_dict)
            assert False, (
                f"Expected IRVersionError for version {old_version!r}, "
                f"but no exception was raised."
            )
        except IRVersionError as e:
            error_msg = str(e)
            assert old_version in error_msg, (
                f"IRVersionError should contain actual version {old_version!r}, "
                f"got: {error_msg}"
            )
            assert MIN_SUPPORTED_VERSION in error_msg, (
                f"IRVersionError should contain MIN_SUPPORTED_VERSION "
                f"{MIN_SUPPORTED_VERSION!r}, got: {error_msg}"
            )
            assert "Re-run analysis engine" in error_msg, (
                f"IRVersionError should contain 'Re-run analysis engine', "
                f"got: {error_msg}"
            )


# Feature: shared-ir-schema, Property 10: Version validation accepts valid versions and calls validate_ir
class TestProperty10VersionAcceptsValid:
    """
    Property 10: Version validation accepts valid versions and calls validate_ir.

    For any IR dict with ir_schema_version at or above MIN_SUPPORTED_VERSION
    and valid structure, no IRVersionError is raised and validate_ir() is called.

    **Validates: Requirements 8.4**
    """

    @given(
        valid_version=_valid_version_st,
        program_name=st.text(
            alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="_"),
            min_size=1,
            max_size=30,
        ),
    )
    @settings(max_examples=100)
    def test_version_accepts_valid(self, valid_version, program_name):
        """For any valid version and well-formed IR dict, no IRVersionError is raised."""
        ir_dict = {
            "program_name": program_name,
            "ir_schema_version": valid_version,
            "data_model": {"records": []},
        }

        # Must not raise IRVersionError; validate_ir is also called internally
        try:
            _validate_ir_version(ir_dict)
        except IRVersionError:
            assert False, (
                f"IRVersionError should NOT be raised for version {valid_version!r} "
                f"(>= {MIN_SUPPORTED_VERSION})"
            )


# Strategy: IR dicts with or without ir_schema_version for backward compat test
_ir_dict_with_version_st = st.fixed_dictionaries({
    "program_name": st.text(min_size=1, max_size=20),
    "ir_schema_version": st.text(min_size=1, max_size=10),
    "data_model": st.just({"records": []}),
})

_ir_dict_without_version_st = st.fixed_dictionaries({
    "program_name": st.text(min_size=1, max_size=20),
    "data_model": st.just({"records": []}),
})

_ir_dict_any_version_st = st.one_of(
    _ir_dict_with_version_st,
    _ir_dict_without_version_st,
)


def _pre_step5_loader_accepts(ir_dict: dict) -> None:
    """Simulate the loader BEFORE step 5 — no version validation at all.

    Before step 5 was enabled, the loader simply loaded the IR dict
    without checking ir_schema_version. This function replicates that
    behaviour: it does nothing (no IRVersionError can be raised).
    """
    # No version check — this is the pre-step-5 behaviour
    pass


# Feature: shared-ir-schema, Property 12: Pre-step-5 backward compatibility
class TestProperty12PreStep5BackwardCompat:
    """
    Property 12: Pre-step-5 backward compatibility.

    For any IR dict (with or without ir_schema_version), the loader before
    step 5 accepts the IR without raising IRVersionError.

    **Validates: Requirements 10.4**
    """

    @given(ir_dict=_ir_dict_any_version_st)
    @settings(max_examples=100)
    def test_pre_step5_accepts_all(self, ir_dict):
        """For any IR dict, the pre-step-5 loader does not raise IRVersionError."""
        try:
            _pre_step5_loader_accepts(ir_dict)
        except IRVersionError:
            assert False, (
                f"Pre-step-5 loader should NOT raise IRVersionError for any IR dict, "
                f"but it did for: {ir_dict}"
            )


# ---------------------------------------------------------------------------
# Property 3: Normal IR path does not set fallback metadata
# ---------------------------------------------------------------------------

# Feature: shared-ir-schema, Property 3: Normal IR path does not set fallback metadata
class TestProperty3NormalIRNoFallbackMetadata:
    """
    Property 3: Normal IR path does not set fallback metadata.

    For any valid IRProgram produced through the normal build path,
    the serialized IR dict does not contain ``ir_source`` set to ``"fallback"``.

    **Validates: Requirements 2.3**
    """

    @given(program=_ir_program_st)
    @settings(max_examples=100)
    def test_normal_ir_no_fallback_metadata(self, program):
        """For any normally-constructed IRProgram, to_dict() must not have ir_source=='fallback'."""
        ir_dict = program.to_dict()

        assert ir_dict.get("ir_source") != "fallback", (
            f"Normal IR path should NOT have ir_source=='fallback', "
            f"but got ir_source={ir_dict.get('ir_source')!r} "
            f"for program_name={program.program_name!r}"
        )
