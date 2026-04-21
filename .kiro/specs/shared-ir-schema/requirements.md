# Requirements Document

## Introduction

This specification covers two sequenced initiatives for the COBOL-to-Java conversion platform's Intermediate Representation (IR) layer:

**Step 1 — Fix the Fallback Path (immediate, no architecture change):** The `build_from_ast_fallback()` method in the Enhanced Variable Registry silently produces degraded IR when the analysis engine's IR is missing or empty. This is a production risk. The fix adds WARNING-level logging, quality metadata flags on the IR itself, and an automatic stop-ship gate in the conversion engine so fallback-sourced conversions are routed to manual review.

**Step 2 — Create the Shared IR Schema Library (foundational decision):** The analysis engine and conversion engine each maintain their own copy of the IR model (`ir_model_v2.py`). This duplication causes silent drift and makes schema versioning impossible. A new shared `ir-schema` Python package will become the single source of truth for IR model classes, schema version, and validation. Both engines will import from this package. A migration sequence ensures each step is independently deployable with zero behaviour change until the version-validation safety net is added last.

## Glossary

- **Conversion_Engine**: The backend service at `code-converter-cobol-java/backend_conversion_engine/` that consumes IR data and produces Java source code from COBOL programs.
- **Analysis_Engine**: The backend service at `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/` that parses COBOL source, builds the AST, and produces the canonical IR.
- **EVR**: Enhanced Variable Registry — the component in the Conversion_Engine (`core/enhanced_variable_registry.py`) responsible for building field-type mappings from IR data. Contains the `build_from_ast_fallback()` method.
- **IR**: Intermediate Representation — the structured data model (IRProgram, IRRecord, IRField, etc.) that captures a parsed COBOL program's semantics for downstream Java generation.
- **Fallback_IR**: The degraded IR produced by `EVR.build_from_ast_fallback()` when the Analysis_Engine's IR is missing or empty. Uses raw AST extraction with safe String defaults.
- **IR_Schema_Package**: The new shared Python package (`ir-schema/ir_schema/`) that will contain the canonical IR model classes, schema version constant, and validation logic.
- **IR_Schema_Version**: A semantic version string (e.g., `"2.0"`) embedded in every IR output to identify which schema produced it.
- **Stop_Ship**: A flag on a conversion result that prevents the output from being delivered without manual review.
- **Conversion_Result**: The output object produced by the Conversion_Engine for a single program conversion, carrying the generated Java code, metadata, and quality flags.

## Requirements

### Requirement 1: Fallback Path WARNING-Level Logging

**User Story:** As a platform operator, I want the fallback IR path to emit a WARNING-level log message, so that I can detect degraded conversions in log monitoring without reading code.

#### Acceptance Criteria

1. WHEN `build_from_ast_fallback()` is invoked, THE EVR SHALL emit a WARNING-level log message containing the string `IR_FALLBACK` and the program name.
2. THE EVR SHALL include the text "analysis engine IR was missing or empty" and "Output quality will be degraded" in the fallback warning log message.
3. WHEN `build_from_ast_fallback()` is invoked and the program name is not available, THE EVR SHALL use the string `"UNKNOWN"` as the program name in the warning log message.

### Requirement 2: Fallback IR Quality Metadata Flags

**User Story:** As a downstream consumer of IR data, I want the IR itself to carry metadata indicating it was produced by the fallback path, so that I can programmatically detect degraded IR without inspecting logs.

#### Acceptance Criteria

1. WHEN `build_from_ast_fallback()` produces an IR program dict, THE EVR SHALL set the field `ir_source` to the string value `"fallback"` on the IR program dict.
2. WHEN `build_from_ast_fallback()` produces an IR program dict, THE EVR SHALL set the field `ir_quality` to the string value `"degraded"` on the IR program dict.
3. WHEN the Analysis_Engine produces IR through the normal (non-fallback) path, THE IR program dict SHALL NOT contain `ir_source` set to `"fallback"`.

### Requirement 3: Automatic Stop-Ship on Fallback IR

**User Story:** As a quality gate owner, I want conversions produced from fallback IR to be automatically flagged as stop-ship, so that degraded output is never delivered without manual review.

#### Acceptance Criteria

1. WHEN the Conversion_Engine processes IR data where `ir_data.get('ir_source')` equals `"fallback"`, THE Conversion_Engine SHALL set `result.stop_ship` to `True` on the Conversion_Result.
2. WHEN the Conversion_Engine sets `stop_ship` to `True` due to fallback IR, THE Conversion_Engine SHALL set `result.stop_ship_reason` to a string containing "fallback IR" and "Manual review required".
3. WHEN the Conversion_Engine processes IR data where `ir_source` is not `"fallback"`, THE Conversion_Engine SHALL NOT set `stop_ship` to `True` solely based on the `ir_source` field.

### Requirement 4: Shared IR Schema Package Structure

**User Story:** As a platform developer, I want a single shared Python package that defines the canonical IR model, so that both engines import from one source of truth and model drift is eliminated.

#### Acceptance Criteria

1. THE IR_Schema_Package SHALL be a valid Python package located at `ir-schema/` in the repository root with a `pyproject.toml` and an `ir_schema/` module directory.
2. THE IR_Schema_Package SHALL export the IR model classes (IRProgram, IRRecord, IRField, IRFieldGroup, IRFieldType, IRCondition, IRSection, IRParagraph, IRStatement, IRExpression, IRFileDescriptor, IRControlFlow, IRDependencyGraph, and all statement/expression subclasses) from `ir_schema.models`.
3. THE IR_Schema_Package SHALL define `IR_SCHEMA_VERSION` and `MIN_SUPPORTED_VERSION` constants in `ir_schema.version`.
4. THE IR_Schema_Package SHALL provide a `validate_ir` function in `ir_schema.validators` that validates an IR dict against the schema and raises a descriptive error on failure.

### Requirement 5: Analysis Engine Migration to Shared Schema

**User Story:** As a platform developer, I want the Analysis_Engine to import IR model classes from the shared IR_Schema_Package, so that the Analysis_Engine no longer maintains its own copy of the IR model.

#### Acceptance Criteria

1. THE Analysis_Engine `pyproject.toml` (or `requirements.txt`) SHALL declare a dependency on the IR_Schema_Package.
2. WHEN the migration is complete, THE Analysis_Engine SHALL import all IR model classes from `ir_schema.models` instead of from its local `core.ir_model_v2` module.
3. THE Analysis_Engine SHALL produce identical IR output after the migration as it did before the migration for any given COBOL input (zero behaviour change).

### Requirement 6: Conversion Engine Migration to Shared Schema

**User Story:** As a platform developer, I want the Conversion_Engine to import IR model classes from the shared IR_Schema_Package, so that the Conversion_Engine no longer maintains its own duplicate model classes.

#### Acceptance Criteria

1. THE Conversion_Engine `pyproject.toml` SHALL declare a dependency on the IR_Schema_Package.
2. WHEN the migration is complete, THE Conversion_Engine SHALL import all IR model classes from `ir_schema.models` instead of from its local `core.ir_model_v2` module.
3. THE Conversion_Engine SHALL produce identical conversion output after the migration as it did before the migration for any given IR input (zero behaviour change).

### Requirement 7: Schema Version in IR Output

**User Story:** As a platform operator, I want every IR output from the Analysis_Engine to carry a schema version field, so that consumers can detect version mismatches before processing.

#### Acceptance Criteria

1. WHEN the Analysis_Engine produces IR output, THE Analysis_Engine SHALL include the field `ir_schema_version` set to the current `IR_SCHEMA_VERSION` value in the top-level IR dict.
2. THE `ir_schema_version` field SHALL be a string in semantic version format (e.g., `"2.0"`).
3. WHEN the IR output is serialized to JSON, THE `ir_schema_version` field SHALL be present at the top level of the JSON object.

### Requirement 8: Version Validation at IR Load Time

**User Story:** As a conversion engineer, I want the Conversion_Engine to validate the IR schema version at load time, so that incompatible IR files are rejected with a clear error before processing begins.

#### Acceptance Criteria

1. WHEN the Conversion_Engine loads an IR file, THE Conversion_Engine SHALL read the `ir_schema_version` field from the IR data.
2. IF the `ir_schema_version` field is missing from the IR data, THEN THE Conversion_Engine SHALL treat the version as `"0.0"`.
3. IF the `ir_schema_version` value is below `MIN_SUPPORTED_VERSION`, THEN THE Conversion_Engine SHALL raise an `IRVersionError` with a message containing the actual version, the minimum supported version, and the instruction "Re-run analysis engine".
4. WHEN the `ir_schema_version` value is at or above `MIN_SUPPORTED_VERSION`, THE Conversion_Engine SHALL proceed to validate the IR data using `validate_ir` from the IR_Schema_Package.

### Requirement 9: IR Schema Validation Function

**User Story:** As a platform developer, I want a validation function that checks IR dicts against the schema, so that malformed IR is caught at load time rather than causing downstream failures.

#### Acceptance Criteria

1. THE `validate_ir` function SHALL accept a dict and verify that all required top-level fields (`program_name`, `ir_schema_version`, `data_model`) are present.
2. IF a required field is missing, THEN THE `validate_ir` function SHALL raise a descriptive error identifying the missing field.
3. THE `validate_ir` function SHALL verify that `data_model` contains valid `records` entries when records are present.
4. FOR ALL valid IRProgram objects, serializing to dict via `to_dict()` and then passing to `validate_ir` SHALL succeed without error (round-trip validation property).

### Requirement 10: Migration Sequencing Safety

**User Story:** As a release manager, I want each migration step to be independently deployable, so that I can roll back any single step without affecting the others.

#### Acceptance Criteria

1. WHEN the IR_Schema_Package is created (migration step 1), THE Analysis_Engine and Conversion_Engine SHALL continue to function using their local IR model copies without modification.
2. WHEN the Analysis_Engine is migrated to import from IR_Schema_Package (migration step 2), THE Conversion_Engine SHALL continue to function using its local IR model copy without modification.
3. WHEN the Conversion_Engine is migrated to import from IR_Schema_Package (migration step 3), THE system SHALL function identically to the state after migration step 2.
4. WHEN schema version fields are added to IR output (migration step 4), THE Conversion_Engine SHALL accept IR data both with and without the `ir_schema_version` field until version validation is enabled in migration step 5.
