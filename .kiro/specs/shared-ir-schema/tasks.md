# Implementation Plan: Shared IR Schema

## Overview

Two-step implementation: (1) Harden the fallback path in `build_from_ast_fallback()` with logging, metadata flags, and stop-ship gating, then (2) create a shared `ir-schema/` package, migrate both engines to import from it, add schema versioning, and enable version validation. Each migration step is independently deployable.

## Tasks

- [x] 1. Fallback path hardening — WARNING logging and quality metadata
  - [x] 1.1 Add WARNING-level logging and `ir_source`/`ir_quality` metadata to `build_from_ast_fallback()`
    - In `code-converter-cobol-java/backend_conversion_engine/core/enhanced_variable_registry.py`, modify `build_from_ast_fallback()`:
      - Add `program_name: str = None` parameter
      - Compute `safe_name = program_name or "UNKNOWN"`
      - Emit `logger.warning(f"IR_FALLBACK: analysis engine IR was missing or empty for program '{safe_name}'. Output quality will be degraded.")`
      - After building the registry, set `registry._fallback_metadata = {"ir_source": "fallback", "ir_quality": "degraded"}`
    - Add a `get_fallback_metadata()` method that returns `self._fallback_metadata` (defaulting to `{}`)
    - _Requirements: 1.1, 1.2, 1.3, 2.1, 2.2_

  - [x] 1.2 Write property tests for fallback logging and metadata (Properties 1, 2)
    - **Property 1: Fallback log message contains all required markers**
      - For any program name string (including None), verify the WARNING log contains `"IR_FALLBACK"`, the effective program name (or `"UNKNOWN"`), `"analysis engine IR was missing or empty"`, and `"Output quality will be degraded"`
    - **Property 2: Fallback IR carries quality metadata**
      - For any AST dict input, verify the resulting metadata has `ir_source == "fallback"` and `ir_quality == "degraded"`
    - Create test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_shared_ir_schema_properties.py`
    - Use `hypothesis` with `@settings(max_examples=100)`
    - **Validates: Requirements 1.1, 1.2, 1.3, 2.1, 2.2**

- [x] 2. Stop-ship gate for fallback IR in the conversion engine
  - [x] 2.1 Add stop-ship check in `generate_services()` for fallback IR
    - In `code-converter-cobol-java/backend_conversion_engine/core/generator.py`, inside the `for program_name, ir_data in self.ir_files.items()` loop in `generate_services()`:
      - After the EVR deserialization block, check `if ir_data.get('ir_source') == 'fallback'`
      - Set `result.stop_ship = True` and `result.stop_ship_reason = "Conversion used fallback IR — analysis engine IR was missing. Manual review required."`
      - Ensure `stop_ship` and `stop_ship_reason` fields exist on the conversion result object (add if needed)
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 2.2 Write property test for stop-ship logic (Property 4)
    - **Property 4: Stop-ship is set for fallback IR and not for normal IR**
      - For any IR dict, if `ir_source == "fallback"` then `stop_ship == True` and `stop_ship_reason` contains `"fallback IR"` and `"Manual review required"`; if `ir_source` is not `"fallback"`, `stop_ship` is not set to `True` based on `ir_source`
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 3.1, 3.2, 3.3**

- [x] 3. Checkpoint — Verify Step 1 (fallback hardening)
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Create the shared `ir-schema/` Python package
  - [x] 4.1 Create package structure and `pyproject.toml`
    - Create `ir-schema/pyproject.toml` with package metadata and `ir_schema` as the package
    - Create `ir-schema/ir_schema/__init__.py` exporting key symbols
    - _Requirements: 4.1_

  - [x] 4.2 Create `ir_schema/models.py` with superset IR model classes
    - Extract the union of both engines' IR model classes into `ir-schema/ir_schema/models.py`
    - Include all classes from the analysis engine's `ir_model_v2.py` plus `IRRewriteStatement`, `IRDeleteStatement`, and `IRProgram.from_dict()` from the conversion engine
    - Full class list: `IRFieldType`, `IRField`, `IRFieldGroup`, `IRCondition`, `IRRecord`, `IRFileRole`, `IRFileOrganization`, `IRAccessMode`, `IRFileDescriptor`, `IRExpressionType`, `IRExpression`, `IRLiteral`, `IRIdentifier`, `IRBinaryOperation`, `IRUnaryOperation`, `IRFunctionCall`, `IRConditionName`, `IRStatementType`, `IRStatement`, `IRMoveStatement`, `IRMoveCorrespondingStatement`, `IRComputeStatement`, `IRPerformStatement`, `IRIfStatement`, `IRWhenClause`, `IREvaluateStatement`, `IRCallStatement`, `IRDisplayStatement`, `IRFileIOStatement`, `IRReadStatement`, `IRWriteStatement`, `IRRewriteStatement`, `IRDeleteStatement`, `IRParagraph`, `IRSection`, `IRControlFlow`, `IRProgram`, `IRDependencyGraph`
    - _Requirements: 4.2_

  - [x] 4.3 Create `ir_schema/version.py` with version constants
    - Define `IR_SCHEMA_VERSION = "2.0"` and `MIN_SUPPORTED_VERSION = "2.0"`
    - _Requirements: 4.3_

  - [x] 4.4 Create `ir_schema/validators.py` with `validate_ir()` and `IRVersionError`
    - Implement `validate_ir(ir_dict: dict) -> None` that checks required top-level fields (`program_name`, `ir_schema_version`, `data_model`) and validates `data_model.records` entries are dicts
    - Define `IRVersionError(Exception)` for version mismatch errors
    - _Requirements: 4.4, 9.1, 9.2, 9.3_

  - [x] 4.5 Write property tests for `validate_ir` (Properties 5, 6)
    - **Property 5: validate_ir rejects dicts missing required fields**
      - For any dict missing one or more of `program_name`, `ir_schema_version`, `data_model`, `validate_ir()` raises `ValueError` naming the missing field
    - **Property 6: validate_ir rejects invalid records entries**
      - For any dict where `data_model["records"]` contains a non-dict entry, `validate_ir()` raises `ValueError`
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 9.1, 9.2, 9.3**

  - [x] 4.6 Write property test for IRProgram round-trip validation (Property 7)
    - **Property 7: IRProgram serialization round-trip passes validation**
      - For any valid `IRProgram` object (with `ir_schema_version` stamped), `to_dict()` then `validate_ir()` succeeds without error
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 9.4**

- [x] 5. Checkpoint — Verify shared package creation
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Migrate Analysis Engine to shared schema
  - [x] 6.1 Add `ir-schema` dependency to Analysis Engine
    - Update `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/` dependency config (pyproject.toml or requirements.txt) to include `ir-schema` as an editable local dependency
    - _Requirements: 5.1_

  - [x] 6.2 Replace Analysis Engine imports from local `ir_model_v2` with `ir_schema.models`
    - Update imports in these files to use `from ir_schema.models import ...`:
      - `core/advanced_ir_models.py`
      - `core/advanced_processors.py`
      - `core/enhanced_ir_conversion.py`
      - `core/variable_registry.py`
      - `core/variable_registry_integration.py`
    - Delete or convert `core/ir_model_v2.py` to a re-export shim (`from ir_schema.models import *`) for backward compatibility
    - _Requirements: 5.2_

  - [x] 6.3 Write property test for shared model equivalence (Property 8)
    - **Property 8: Shared model produces identical dict output**
      - For any valid `IRProgram` constructed with arbitrary field values, `to_dict()` from `ir_schema.models.IRProgram` is identical to the original local class output
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 5.3, 6.3**

- [x] 7. Migrate Conversion Engine to shared schema
  - [x] 7.1 Add `ir-schema` dependency to Conversion Engine
    - Update `code-converter-cobol-java/backend_conversion_engine/pyproject.toml` to include `ir-schema` as an editable local dependency
    - _Requirements: 6.1_

  - [x] 7.2 Replace Conversion Engine imports from local `ir_model_v2` with `ir_schema.models`
    - Update imports in these files to use `from ir_schema.models import ...`:
      - `core/advanced_ir_models.py`
      - `core/enhanced_variable_registry.py`
      - `core/variable_registry.py`
      - `core/variable_registry_integration.py`
      - `core/redefines_code_generator.py`
      - `core/jpa_spring_data_integration.py`
      - `core/generator.py` (the inline `from core.ir_model_v2 import` in `_apply_jpa_enhancement`)
    - Delete or convert `core/ir_model_v2.py` to a re-export shim for backward compatibility
    - _Requirements: 6.2_

- [x] 8. Checkpoint — Verify both engine migrations
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Add schema version stamping to Analysis Engine IR output
  - [x] 9.1 Stamp `ir_schema_version` on IR output in the Analysis Engine's IR builder
    - In the Analysis Engine's IR builder (e.g., `modules/analysis/core/ir_builder.py` or `core/enhanced_ir_conversion.py`), after `dataclass_to_dict(ir)` or equivalent serialization, set `ir_dict['ir_schema_version'] = IR_SCHEMA_VERSION`
    - Import `IR_SCHEMA_VERSION` from `ir_schema.version`
    - _Requirements: 7.1, 7.2, 7.3_

  - [x] 9.2 Write property test for IR output version stamping (Property 11)
    - **Property 11: IR output carries schema version**
      - For any IR output produced by the builder, the top-level dict contains `ir_schema_version` equal to `IR_SCHEMA_VERSION`
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 7.1, 7.3**

- [x] 10. Add version validation to Conversion Engine IR loader
  - [x] 10.1 Implement version validation in `manifest_loader.py`
    - In `code-converter-cobol-java/backend_conversion_engine/core/manifest_loader.py`, in the IR loading path:
      - Import `MIN_SUPPORTED_VERSION` from `ir_schema.version`, `validate_ir` from `ir_schema.validators`, `IRVersionError` from `ir_schema.validators`
      - After loading each IR dict, read `ir_schema_version` (default `"0.0"` if missing)
      - If version is below `MIN_SUPPORTED_VERSION`, raise `IRVersionError` with message containing actual version, minimum version, and `"Re-run analysis engine"`
      - If version is valid, call `validate_ir(ir_dict)`
    - _Requirements: 8.1, 8.2, 8.3, 8.4_

  - [x] 10.2 Write property tests for version validation (Properties 9, 10, 12)
    - **Property 9: Version validation rejects old versions**
      - For any version string numerically below `MIN_SUPPORTED_VERSION`, raises `IRVersionError` with message containing actual version, minimum version, and `"Re-run analysis engine"`
    - **Property 10: Version validation accepts valid versions and calls validate_ir**
      - For any IR dict with `ir_schema_version` at or above `MIN_SUPPORTED_VERSION` and valid structure, no `IRVersionError` is raised and `validate_ir()` is called
    - **Property 12: Pre-step-5 backward compatibility**
      - For any IR dict (with or without `ir_schema_version`), the loader before step 5 accepts the IR without raising `IRVersionError`
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 8.3, 8.4, 10.4**

  - [x] 10.3 Write property test for normal IR path (Property 3)
    - **Property 3: Normal IR path does not set fallback metadata**
      - For any valid IRProgram produced through the normal build path, the serialized IR dict does not contain `ir_source` set to `"fallback"`
    - Add to `tests/test_shared_ir_schema_properties.py`
    - **Validates: Requirements 2.3**

- [x] 11. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Step 1 (tasks 1–3) is the immediate production risk fix — no architecture change, independently deployable
- Step 2 (tasks 4–11) creates the shared package and migrates both engines in sequence
- Each migration step (tasks 6, 7, 9, 10) is independently deployable and rollback-safe per Requirement 10
- Property tests use `hypothesis` with `@settings(max_examples=100)` and are tagged with `# Feature: shared-ir-schema, Property N: title`
- Test runner: `python -m pytest tests/test_shared_ir_schema_properties.py -v --tb=short` from `code-converter-cobol-java/backend_conversion_engine/`
