"""
Unit tests for the Java exception taxonomy hierarchy validation.

Property 1: Leaf classes extend intermediate parents only
Property 2: Taxonomy classes are non-final
Validates: Requirements 1.4, 1.8, 1.9

Verifies all 19 specs have correct parent relationships, constructor signatures,
extra fields, and instanceof chains per the taxonomy design.
"""

from __future__ import annotations

from backend_conversion_engine.core.exception_mapping import (
    TAXONOMY_SPECS,
    JavaExceptionSpec,
)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ROOT_CLASS = "CobolRuntimeException"
ROOT_PARENT = "RuntimeException"

ABSTRACT_INTERMEDIATES = {
    "CobolFileException",
    "CobolArithmeticException",
    "CobolSqlException",
    "CobolCicsException",
}

FILE_LEAVES = {
    "CobolAtEndException",
    "CobolInvalidKeyException",
    "CobolFileStatusException",
}

ARITHMETIC_LEAVES = {
    "CobolSizeOverflowException",
    "CobolDivisionByZeroException",
}

SQL_LEAVES = {
    "CobolSqlNotFoundException",
    "CobolDuplicateKeyException",
    "CobolDeadlockException",
    "CobolSqlIntegrityException",
    "CobolSqlConnectionException",
    "CobolSqlGenericException",
}

CICS_LEAVES = {
    "CobolCicsNotFoundException",
    "CobolCicsInvalidRequestException",
    "CobolCicsQueueException",
    "CobolCicsLengthException",
    "CobolCicsGenericException",
}

ALL_LEAVES = FILE_LEAVES | ARITHMETIC_LEAVES | SQL_LEAVES | CICS_LEAVES

LEAF_TO_PARENT = {
    # File
    "CobolAtEndException": "CobolFileException",
    "CobolInvalidKeyException": "CobolFileException",
    "CobolFileStatusException": "CobolFileException",
    # Arithmetic
    "CobolSizeOverflowException": "CobolArithmeticException",
    "CobolDivisionByZeroException": "CobolArithmeticException",
    # SQL
    "CobolSqlNotFoundException": "CobolSqlException",
    "CobolDuplicateKeyException": "CobolSqlException",
    "CobolDeadlockException": "CobolSqlException",
    "CobolSqlIntegrityException": "CobolSqlException",
    "CobolSqlConnectionException": "CobolSqlException",
    "CobolSqlGenericException": "CobolSqlException",
    # CICS
    "CobolCicsNotFoundException": "CobolCicsException",
    "CobolCicsInvalidRequestException": "CobolCicsException",
    "CobolCicsQueueException": "CobolCicsException",
    "CobolCicsLengthException": "CobolCicsException",
    "CobolCicsGenericException": "CobolCicsException",
}

ALL_TAXONOMY_CLASSES = {ROOT_CLASS} | ABSTRACT_INTERMEDIATES | ALL_LEAVES


# ---------------------------------------------------------------------------
# Test: Taxonomy completeness — all 19 classes present
# ---------------------------------------------------------------------------


class TestTaxonomyCompleteness:
    """Verify TAXONOMY_SPECS contains exactly the expected classes.

    The hierarchy has 21 classes: 1 root + 4 intermediates + 16 leaves.
    """

    def test_taxonomy_has_expected_count(self) -> None:
        """**Validates: Requirements 1.1**"""
        assert len(TAXONOMY_SPECS) == len(ALL_TAXONOMY_CLASSES), (
            f"Expected {len(ALL_TAXONOMY_CLASSES)} taxonomy specs, "
            f"got {len(TAXONOMY_SPECS)}: {sorted(TAXONOMY_SPECS.keys())}"
        )

    def test_all_expected_classes_present(self) -> None:
        """**Validates: Requirements 1.1**"""
        missing = ALL_TAXONOMY_CLASSES - set(TAXONOMY_SPECS.keys())
        assert not missing, f"Missing taxonomy specs: {sorted(missing)}"

    def test_no_unexpected_classes(self) -> None:
        """**Validates: Requirements 1.1**"""
        extra = set(TAXONOMY_SPECS.keys()) - ALL_TAXONOMY_CLASSES
        assert not extra, f"Unexpected taxonomy specs: {sorted(extra)}"


# ---------------------------------------------------------------------------
# Property 1: Leaf classes extend intermediate parents only (Req 1.4)
# ---------------------------------------------------------------------------


class TestProperty1LeafParentRelationships:
    """Every leaf class extends its correct intermediate parent, never the root."""

    def test_no_leaf_extends_root_directly(self) -> None:
        """**Validates: Requirements 1.4**

        No leaf class should have CobolRuntimeException as its direct parent.
        """
        for leaf_name in ALL_LEAVES:
            spec = TAXONOMY_SPECS[leaf_name]
            assert spec.parent_class != ROOT_CLASS, (
                f"Leaf {leaf_name} extends {ROOT_CLASS} directly — "
                f"should extend an intermediate parent"
            )

    def test_each_leaf_extends_correct_intermediate(self) -> None:
        """**Validates: Requirements 1.4**

        Each leaf class extends its designated intermediate parent.
        """
        for leaf_name, expected_parent in LEAF_TO_PARENT.items():
            spec = TAXONOMY_SPECS[leaf_name]
            assert spec.parent_class == expected_parent, (
                f"{leaf_name}: expected parent {expected_parent}, "
                f"got {spec.parent_class}"
            )

    def test_file_leaves_extend_cobol_file_exception(self) -> None:
        """**Validates: Requirements 1.4**"""
        for leaf_name in FILE_LEAVES:
            assert TAXONOMY_SPECS[leaf_name].parent_class == "CobolFileException"

    def test_arithmetic_leaves_extend_cobol_arithmetic_exception(self) -> None:
        """**Validates: Requirements 1.4**"""
        for leaf_name in ARITHMETIC_LEAVES:
            assert TAXONOMY_SPECS[leaf_name].parent_class == "CobolArithmeticException"

    def test_sql_leaves_extend_cobol_sql_exception(self) -> None:
        """**Validates: Requirements 1.4**"""
        for leaf_name in SQL_LEAVES:
            assert TAXONOMY_SPECS[leaf_name].parent_class == "CobolSqlException"

    def test_cics_leaves_extend_cobol_cics_exception(self) -> None:
        """**Validates: Requirements 1.4**"""
        for leaf_name in CICS_LEAVES:
            assert TAXONOMY_SPECS[leaf_name].parent_class == "CobolCicsException"

    def test_intermediates_extend_root(self) -> None:
        """**Validates: Requirements 1.3**

        All four abstract intermediates extend CobolRuntimeException directly.
        """
        for name in ABSTRACT_INTERMEDIATES:
            spec = TAXONOMY_SPECS[name]
            assert spec.parent_class == ROOT_CLASS, (
                f"{name}: expected parent {ROOT_CLASS}, got {spec.parent_class}"
            )

    def test_root_extends_runtime_exception(self) -> None:
        """**Validates: Requirements 1.2**

        CobolRuntimeException extends java.lang.RuntimeException.
        """
        root = TAXONOMY_SPECS[ROOT_CLASS]
        assert root.parent_class == ROOT_PARENT


# ---------------------------------------------------------------------------
# Property 2: Taxonomy classes are non-final (Req 1.8)
# ---------------------------------------------------------------------------


class TestProperty2NonFinal:
    """No class in the taxonomy is marked final — all remain subclassable."""

    def test_no_class_is_abstract_false_when_should_be_abstract(self) -> None:
        """**Validates: Requirements 1.8**

        Root and intermediates must be abstract.
        """
        assert TAXONOMY_SPECS[ROOT_CLASS].is_abstract is True
        for name in ABSTRACT_INTERMEDIATES:
            assert TAXONOMY_SPECS[name].is_abstract is True, (
                f"{name} should be abstract"
            )

    def test_leaf_classes_are_not_abstract(self) -> None:
        """**Validates: Requirements 1.8**

        Leaf classes are concrete (not abstract), but still non-final.
        """
        for name in ALL_LEAVES:
            spec = TAXONOMY_SPECS[name]
            assert spec.is_abstract is False, (
                f"Leaf {name} should not be abstract"
            )

    def test_no_spec_has_final_marker(self) -> None:
        """**Validates: Requirements 1.8**

        JavaExceptionSpec has no 'is_final' field set to True.
        The design mandates all classes are non-final and subclassable.
        """
        for name, spec in TAXONOMY_SPECS.items():
            # JavaExceptionSpec is frozen dataclass — if is_final existed
            # it would be an attribute. Verify it doesn't exist or is False.
            is_final = getattr(spec, "is_final", False)
            assert is_final is False, (
                f"{name} is marked final — taxonomy classes must be non-final"
            )


# ---------------------------------------------------------------------------
# Constructor signatures (Req 1.2, 1.5, 1.6, 1.7)
# ---------------------------------------------------------------------------


class TestConstructorSignatures:
    """Verify constructor signatures match the design for each class family."""

    # Base constructors: (), (String,), (String, Throwable)
    _BASE_CTORS = [(), ("String",), ("String", "Throwable")]

    # SQL constructors: (int,), (int, String), (int, String, Throwable)
    _SQL_CTORS = [("int",), ("int", "String"), ("int", "String", "Throwable")]

    # CICS constructors: (int, int), (int, int, String)
    _CICS_CTORS = [("int", "int"), ("int", "int", "String")]

    def test_root_has_three_base_constructors(self) -> None:
        """**Validates: Requirements 1.2**

        CobolRuntimeException: (), (String), (String, Throwable).
        """
        spec = TAXONOMY_SPECS[ROOT_CLASS]
        assert spec.constructors == self._BASE_CTORS

    def test_file_intermediates_have_base_constructors(self) -> None:
        """**Validates: Requirements 1.3**"""
        spec = TAXONOMY_SPECS["CobolFileException"]
        assert spec.constructors == self._BASE_CTORS

    def test_arithmetic_intermediate_has_base_constructors(self) -> None:
        """**Validates: Requirements 1.3**"""
        spec = TAXONOMY_SPECS["CobolArithmeticException"]
        assert spec.constructors == self._BASE_CTORS

    def test_sql_intermediate_has_sql_constructors(self) -> None:
        """**Validates: Requirements 1.5**

        CobolSqlException: (int), (int, String), (int, String, Throwable).
        """
        spec = TAXONOMY_SPECS["CobolSqlException"]
        assert spec.constructors == self._SQL_CTORS

    def test_cics_intermediate_has_cics_constructors(self) -> None:
        """**Validates: Requirements 1.6**

        CobolCicsException: (int, int), (int, int, String).
        """
        spec = TAXONOMY_SPECS["CobolCicsException"]
        assert spec.constructors == self._CICS_CTORS

    def test_file_leaf_at_end_has_base_constructors(self) -> None:
        """**Validates: Requirements 1.4**"""
        assert TAXONOMY_SPECS["CobolAtEndException"].constructors == self._BASE_CTORS

    def test_file_leaf_invalid_key_has_base_constructors(self) -> None:
        """**Validates: Requirements 1.4**"""
        assert TAXONOMY_SPECS["CobolInvalidKeyException"].constructors == self._BASE_CTORS

    def test_file_status_exception_has_extended_constructors(self) -> None:
        """**Validates: Requirements 1.7**

        CobolFileStatusException has base ctors plus fileStatus-specific ones.
        """
        spec = TAXONOMY_SPECS["CobolFileStatusException"]
        # Must include base ctors plus (String, String) for fileStatus + message
        assert len(spec.constructors) == 4, (
            f"CobolFileStatusException should have 4 constructors, got {len(spec.constructors)}"
        )
        # Check the fileStatus-specific constructor is present
        assert ("String", "String") in spec.constructors

    def test_arithmetic_leaves_have_base_constructors(self) -> None:
        """**Validates: Requirements 1.4**"""
        for name in ARITHMETIC_LEAVES:
            assert TAXONOMY_SPECS[name].constructors == self._BASE_CTORS, (
                f"{name} should have base constructors"
            )

    def test_all_sql_leaves_have_sql_constructors(self) -> None:
        """**Validates: Requirements 1.5**

        All SQL leaf classes: (int), (int, String), (int, String, Throwable).
        """
        for name in SQL_LEAVES:
            spec = TAXONOMY_SPECS[name]
            assert spec.constructors == self._SQL_CTORS, (
                f"{name}: expected SQL constructors, got {spec.constructors}"
            )

    def test_all_cics_leaves_have_cics_constructors(self) -> None:
        """**Validates: Requirements 1.6**

        All CICS leaf classes: (int, int), (int, int, String).
        """
        for name in CICS_LEAVES:
            spec = TAXONOMY_SPECS[name]
            assert spec.constructors == self._CICS_CTORS, (
                f"{name}: expected CICS constructors, got {spec.constructors}"
            )


# ---------------------------------------------------------------------------
# Extra fields (Req 1.5, 1.6, 1.7)
# ---------------------------------------------------------------------------


class TestExtraFields:
    """Verify extra fields (sqlCode, resp/resp2, fileStatus) per requirements."""

    def test_sql_intermediate_has_sqlcode_field(self) -> None:
        """**Validates: Requirements 1.5**

        CobolSqlException has int sqlCode with getSqlCode() getter.
        """
        spec = TAXONOMY_SPECS["CobolSqlException"]
        field_names = [(f[1], f[2]) for f in spec.extra_fields]
        assert ("sqlCode", "getSqlCode") in field_names

    def test_all_sql_leaves_have_sqlcode_field(self) -> None:
        """**Validates: Requirements 1.5**

        All SQL leaf classes inherit the sqlCode field.
        """
        for name in SQL_LEAVES:
            spec = TAXONOMY_SPECS[name]
            field_names = [(f[1], f[2]) for f in spec.extra_fields]
            assert ("sqlCode", "getSqlCode") in field_names, (
                f"{name} missing sqlCode field"
            )

    def test_cics_intermediate_has_resp_fields(self) -> None:
        """**Validates: Requirements 1.6**

        CobolCicsException has int resp/resp2 with getResp()/getResp2().
        """
        spec = TAXONOMY_SPECS["CobolCicsException"]
        field_names = [(f[1], f[2]) for f in spec.extra_fields]
        assert ("resp", "getResp") in field_names
        assert ("resp2", "getResp2") in field_names

    def test_all_cics_leaves_have_resp_fields(self) -> None:
        """**Validates: Requirements 1.6**

        All CICS leaf classes inherit resp and resp2 fields.
        """
        for name in CICS_LEAVES:
            spec = TAXONOMY_SPECS[name]
            field_names = [(f[1], f[2]) for f in spec.extra_fields]
            assert ("resp", "getResp") in field_names, (
                f"{name} missing resp field"
            )
            assert ("resp2", "getResp2") in field_names, (
                f"{name} missing resp2 field"
            )

    def test_file_status_exception_has_file_status_field(self) -> None:
        """**Validates: Requirements 1.7**

        CobolFileStatusException has String fileStatus with getFileStatus().
        """
        spec = TAXONOMY_SPECS["CobolFileStatusException"]
        field_names = [(f[1], f[2]) for f in spec.extra_fields]
        assert ("fileStatus", "getFileStatus") in field_names

    def test_root_has_no_extra_fields(self) -> None:
        """**Validates: Requirements 1.2**"""
        assert TAXONOMY_SPECS[ROOT_CLASS].extra_fields == []

    def test_file_intermediate_has_no_extra_fields(self) -> None:
        """**Validates: Requirements 1.3**"""
        assert TAXONOMY_SPECS["CobolFileException"].extra_fields == []

    def test_arithmetic_intermediate_has_no_extra_fields(self) -> None:
        """**Validates: Requirements 1.3**"""
        assert TAXONOMY_SPECS["CobolArithmeticException"].extra_fields == []

    def test_plain_file_leaves_have_no_extra_fields(self) -> None:
        """CobolAtEndException and CobolInvalidKeyException have no extra fields."""
        assert TAXONOMY_SPECS["CobolAtEndException"].extra_fields == []
        assert TAXONOMY_SPECS["CobolInvalidKeyException"].extra_fields == []

    def test_arithmetic_leaves_have_no_extra_fields(self) -> None:
        """Arithmetic leaves have no extra fields."""
        for name in ARITHMETIC_LEAVES:
            assert TAXONOMY_SPECS[name].extra_fields == [], (
                f"{name} should have no extra fields"
            )


# ---------------------------------------------------------------------------
# Instanceof chain (Req 1.9) — simulated via parent traversal
# ---------------------------------------------------------------------------


class TestInstanceofChain:
    """Verify the instanceof chain for all 14 leaf classes.

    Each leaf instanceof its abstract parent,
    each abstract parent instanceof CobolRuntimeException,
    root instanceof RuntimeException.

    **Validates: Requirements 1.9**
    """

    def _resolve_ancestors(self, class_name: str) -> list[str]:
        """Walk the parent chain from class_name up to RuntimeException."""
        ancestors = []
        current = class_name
        while current in TAXONOMY_SPECS:
            spec = TAXONOMY_SPECS[current]
            ancestors.append(spec.parent_class)
            current = spec.parent_class
        return ancestors

    def test_all_leaves_instanceof_their_abstract_parent(self) -> None:
        """**Validates: Requirements 1.9**"""
        for leaf_name, expected_parent in LEAF_TO_PARENT.items():
            ancestors = self._resolve_ancestors(leaf_name)
            assert expected_parent in ancestors, (
                f"{leaf_name} is not instanceof {expected_parent}; "
                f"ancestor chain: {ancestors}"
            )

    def test_all_leaves_instanceof_cobol_runtime_exception(self) -> None:
        """**Validates: Requirements 1.9**"""
        for leaf_name in ALL_LEAVES:
            ancestors = self._resolve_ancestors(leaf_name)
            assert ROOT_CLASS in ancestors, (
                f"{leaf_name} is not instanceof {ROOT_CLASS}; "
                f"ancestor chain: {ancestors}"
            )

    def test_all_leaves_instanceof_runtime_exception(self) -> None:
        """**Validates: Requirements 1.9**"""
        for leaf_name in ALL_LEAVES:
            ancestors = self._resolve_ancestors(leaf_name)
            assert ROOT_PARENT in ancestors, (
                f"{leaf_name} is not instanceof {ROOT_PARENT}; "
                f"ancestor chain: {ancestors}"
            )

    def test_intermediates_instanceof_cobol_runtime_exception(self) -> None:
        """**Validates: Requirements 1.9**"""
        for name in ABSTRACT_INTERMEDIATES:
            ancestors = self._resolve_ancestors(name)
            assert ROOT_CLASS in ancestors

    def test_intermediates_instanceof_runtime_exception(self) -> None:
        """**Validates: Requirements 1.9**"""
        for name in ABSTRACT_INTERMEDIATES:
            ancestors = self._resolve_ancestors(name)
            assert ROOT_PARENT in ancestors

    def test_root_instanceof_runtime_exception(self) -> None:
        """**Validates: Requirements 1.9**"""
        root = TAXONOMY_SPECS[ROOT_CLASS]
        assert root.parent_class == ROOT_PARENT

    def test_leaf_chain_depth_is_exactly_3(self) -> None:
        """**Validates: Requirements 1.9**

        Each leaf has exactly 3 ancestors: intermediate -> root -> RuntimeException.
        """
        for leaf_name in ALL_LEAVES:
            ancestors = self._resolve_ancestors(leaf_name)
            assert len(ancestors) == 3, (
                f"{leaf_name}: expected 3 ancestors, got {len(ancestors)}: {ancestors}"
            )


# ---------------------------------------------------------------------------
# Package consistency
# ---------------------------------------------------------------------------


class TestPackageConsistency:
    """All taxonomy classes belong to com.migration.runtime.exception."""

    def test_all_classes_in_correct_package(self) -> None:
        """**Validates: Requirements 1.1**"""
        expected_pkg = "com.migration.runtime.exception"
        for name, spec in TAXONOMY_SPECS.items():
            assert spec.package == expected_pkg, (
                f"{name}: expected package {expected_pkg}, got {spec.package}"
            )
