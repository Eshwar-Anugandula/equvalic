# Implementation Plan: Authoritative Type Resolution

## Overview

Implement authoritative COBOL-to-Java type resolution across three layers: IR schema extensions with validation, IREnricher type/REDEFINES/OCCURS resolution in the analysis engine, and trust-but-verify EVR consumption with COMP-3, REDEFINES wrapper, and OCCURS array generation in the conversion engine. Tasks are ordered so each builds on the previous — schema first, then enricher, then consumer — with property tests close to each implementation step.

## Tasks

- [x] 1. IR Schema Extensions — New fields on IRField and IRFieldGroup
  - [x] 1.1 Add type resolution fields to IRField dataclass
    - Add `java_type: str = ""`, `java_precision: Optional[int] = None`, `java_scale: Optional[int] = None`, `rounding_mode: Optional[str] = None`, `resolution_source: str = ""`, `resolution_confidence: float = 0.0` to `IRField` in `ir-schema/ir_schema/models.py`
    - Add `redefines_target: Optional[str] = None`, `redefines_interpretations: List[dict] = field(default_factory=list)`, `occurs_max: Optional[int] = None`, `occurs_depending_on: Optional[str] = None` to `IRField`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 3.1, 3.2_

  - [x] 1.2 Add structural fields to IRFieldGroup dataclass
    - Add `redefines_target: Optional[str] = None`, `redefines_interpretations: List[dict] = field(default_factory=list)`, `occurs_max: Optional[int] = None`, `occurs_depending_on: Optional[str] = None` to `IRFieldGroup` in `ir-schema/ir_schema/models.py`
    - _Requirements: 2.3, 2.4, 3.3, 3.4_

  - [x] 1.3 Update IRField and IRFieldGroup serialization (to_dict / from_dict)
    - Update `IRRecord._structure_to_dict()` to include all 10 new IRField fields and 4 new IRFieldGroup fields in the output dictionary
    - Update `IRProgram.from_dict()` → `_create_elementary_field()` to read all new fields with defaults for missing keys
    - _Requirements: 1.7, 1.8_

  - [x] 1.4 Write property test for IRField round-trip serialization
    - **Property 1: IRField round-trip serialization**
    - Generate random IRField instances with valid field combinations; serialize via `to_dict` then deserialize via `from_dict`; assert all 10 new fields are identical
    - Test file: `ir-schema/tests/test_type_resolution_properties.py`
    - **Validates: Requirements 1.7, 1.8, 14.1**

  - [x] 1.5 Write property test for IRFieldGroup round-trip serialization
    - **Property 2: IRFieldGroup round-trip serialization**
    - Generate random IRFieldGroup instances; serialize/deserialize; assert all 4 new fields are identical
    - Test file: `ir-schema/tests/test_type_resolution_properties.py`
    - **Validates: Requirements 2.3, 2.4, 14.2**

- [x] 2. IR Schema Validation — Type resolution field constraints
  - [x] 2.1 Implement `validate_type_resolution_fields()` in validators.py
    - Create `validate_type_resolution_fields(ir_dict: dict) -> None` in `ir-schema/ir_schema/validators.py`
    - Define constants: `VALID_RESOLUTION_SOURCES`, `VALID_ROUNDING_MODES`, `REQUIRED_INTERP_KEYS`
    - Enforce all 9 validation rules: confidence range [0.0, 1.0], resolution_source enum, precision requires BigDecimal, scale requires precision, scale ≤ precision, rounding_mode enum, ODO requires occurs_max, occurs_max ≥ 1, REDEFINES interpretation required keys
    - Wire into existing `validate_ir()` call chain
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9_

  - [x] 2.2 Write property test for invalid confidence rejection
    - **Property 3: Validation rejects invalid confidence values**
    - Generate floats outside [0.0, 1.0]; assert `ValueError` raised
    - Test file: `ir-schema/tests/test_type_resolution_properties.py`
    - **Validates: Requirements 4.2**

  - [x] 2.3 Write property test for invalid field constraint combinations
    - **Property 4: Validation rejects invalid field constraint combinations**
    - Generate IR field dicts violating each constraint (invalid resolution_source, precision on non-BigDecimal, scale without precision, scale > precision, invalid rounding_mode, ODO without occurs_max, occurs_max < 1); assert `ValueError` raised for each
    - Test file: `ir-schema/tests/test_type_resolution_properties.py`
    - **Validates: Requirements 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9**

  - [x] 2.4 Write property test for invalid REDEFINES interpretation entries
    - **Property 5: Validation rejects invalid REDEFINES interpretation entries**
    - Generate dicts missing any of the three required keys (`interpretation_name`, `java_type`, `field_layout`); assert `ValueError` raised
    - Test file: `ir-schema/tests/test_type_resolution_properties.py`
    - **Validates: Requirements 2.6**

- [x] 3. IR Version Bump — Schema version 2.0 → 2.1
  - [x] 3.1 Create version.py with version constants
    - Create `ir-schema/ir_schema/version.py` with `IR_SCHEMA_VERSION = "2.1"` and `MIN_SUPPORTED_VERSION = "2.1"`
    - Update any existing version references in the ir-schema package to import from `version.py`
    - _Requirements: 12.2, 12.3_

- [x] 4. Checkpoint — IR Schema layer complete


  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. IREnricher — Authoritative Type Resolution
  - [x] 5.1 Implement `resolve_types()` method on IREnricher
    - Add `resolve_types(ir_program: dict) -> dict` to `IREnricher` in `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/core/ir_enricher.py`
    - Implement PIC clause resolution rules: `X` → String, `9` no V ≤9 → Integer, `9` no V >9 → Long, any V → BigDecimal, `S9` no V ≤9 → Integer, `S9` no V >9 → Long
    - Implement USAGE clause resolution rules: COMP-3 → BigDecimal (with precision/scale/rounding_mode=HALF_UP), COMP/COMP-4 ≤9 → Integer, COMP/COMP-4 >9 → Long, COMP-5 same as COMP/COMP-4, COMP-2 → Double (confidence=0.8 + WARNING log)
    - Implement fallback: no PIC + no USAGE → String, naming_heuristic, confidence=0.7
    - Ensure every IRField in every IRRecord gets resolved before writing IR JSON output
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14_

  - [x] 5.2 Write property test for PIC clause type resolution
    - **Property 6: PIC clause type resolution**
    - Generate random PIC clauses (X, 9, S9, V combinations with varying digit counts); assert correct java_type, resolution_source=pic_clause, resolution_confidence=1.0
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

  - [x] 5.3 Write property test for USAGE clause type resolution
    - **Property 7: USAGE clause type resolution**
    - Generate random USAGE clauses (COMP-3, COMP, COMP-4, COMP-5, COMP-2); assert correct java_type, resolution_source=usage_clause, and correct precision/scale/rounding for COMP-3, confidence=0.8 for COMP-2
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 5.6, 5.9, 5.10, 5.11, 5.12**

  - [x] 5.4 Write property test for fallback type resolution
    - **Property 8: Fallback type resolution for fields without PIC or USAGE**
    - Generate fields with no PIC and no USAGE; assert java_type=String, resolution_source=naming_heuristic, resolution_confidence=0.7
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 5.7**

  - [x] 5.5 Write property test for all-fields-resolved invariant
    - **Property 9: IREnricher resolves all fields**
    - Generate random IR programs with multiple records and fields; after resolve_types(), assert every IRField has non-empty java_type and non-empty resolution_source
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 5.8**

- [x] 6. IREnricher — REDEFINES Resolution
  - [x] 6.1 Implement `resolve_redefines()` method on IREnricher
    - Add `resolve_redefines(ir_program: dict) -> dict` to `IREnricher`
    - For each field/group with a `redefines` clause: set `redefines_target` to the redefined field name, build `redefines_interpretations` list with `{interpretation_name, java_type, field_layout}` per overlay
    - Create one interpretation entry per distinct PIC layout in a REDEFINES group
    - Implement circular REDEFINES detection via visited-set traversal: on cycle detection, log WARNING with all field names in cycle, set `resolution_confidence = 0.0` for each field, skip further processing
    - _Requirements: 2.5, 2.6, 6.1, 6.2, 6.3, 6.4_

  - [x] 6.2 Write property test for REDEFINES target and interpretations
    - **Property 10: REDEFINES resolution populates target and interpretations**
    - Generate fields with redefines clauses; assert redefines_target is set and each interpretation entry has exactly the three required keys
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 2.5, 6.1, 6.2**

  - [x] 6.3 Write property test for distinct REDEFINES layouts
    - **Property 11: REDEFINES creates one interpretation per distinct layout**
    - Generate REDEFINES groups with varying PIC clauses; assert exactly one interpretation entry per distinct field layout
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 6.3**

- [x] 7. IREnricher — OCCURS Resolution
  - [x] 7.1 Implement `resolve_occurs()` method on IREnricher
    - Add `resolve_occurs(ir_program: dict) -> dict` to `IREnricher`
    - Variable OCCURS: set `occurs_max = y`, `occurs_depending_on = z`; if controlling field `z` not found in same IRRecord → log WARNING + set `resolution_confidence = 0.5`
    - Fixed OCCURS: set `occurs_max = n`, leave `occurs_depending_on = None`
    - Handle both IRField and IRFieldGroup
    - _Requirements: 3.5, 3.6, 5.14, 7.1, 7.2, 7.3_

  - [x] 7.2 Write property test for variable OCCURS resolution
    - **Property 12: Variable OCCURS resolution**
    - Generate OCCURS DEPENDING ON clauses; assert occurs_max equals y and occurs_depending_on equals z
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 3.5, 3.6, 7.1**

  - [x] 7.3 Write property test for fixed OCCURS resolution
    - **Property 13: Fixed OCCURS resolution**
    - Generate fixed OCCURS clauses; assert occurs_max equals n and occurs_depending_on is None
    - Test file: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/tests/test_ir_enricher_properties.py`
    - **Validates: Requirements 5.14, 7.3**

- [x] 8. Checkpoint — Analysis Engine layer complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Conversion Engine — EVR Trust-But-Verify
  - [x] 9.1 Refactor `_map_field_to_java_type()` to trust-but-verify pattern
    - Modify `_map_field_to_java_type()` in `code-converter-cobol-java/backend_conversion_engine/core/generator.py` (or `advanced_ir_models.py` depending on where EVR logic lives)
    - Implement three-branch logic: confidence == 0.0 → circuit breaker returning `byte[]` with WARNING log; confidence >= 0.8 and non-empty java_type → trust directly; confidence < 0.8 or empty java_type → re-derive from PIC clause with `EVR_REDERIVATION` WARNING
    - Add `_evr_rederivation_count` counter, increment on every re-derivation or circuit-breaker event
    - Enforce maximum REDEFINES traversal depth of 3 in `_rederive_from_pic()` to prevent infinite recursion
    - _Requirements: 8.1, 8.2, 8.2a, 8.3, 8.4_

  - [x] 9.2 Write property test for EVR trust-but-verify type selection
    - **Property 14: EVR trust-but-verify type selection**
    - Generate fields with varying confidence levels (0.0, 0.1–0.79, 0.8–1.0) and java_type values (empty, non-empty); assert correct type returned per branch
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 8.1, 8.2, 8.2a, 8.3**

  - [x] 9.3 Write property test for EVR rederivation count accuracy
    - **Property 15: EVR rederivation count accuracy**
    - Generate programs with mixed confidence fields; assert `evr_rederivation_count` equals the number of fields that triggered re-derivation or circuit-breaker
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 8.4**

- [x] 10. Conversion Engine — COMP-3 BigDecimal Consumption
  - [x] 10.1 Implement COMP-3 BigDecimal generation from IR fields
    - When `java_type == "BigDecimal"` and `java_precision is not None`, generate `BigDecimal.ZERO.setScale(java_scale, RoundingMode.<rounding_mode>)` initialization
    - Implement target-field rounding mode precedence: in COMPUTE statements, use the target field's `rounding_mode`; default to `DOWN` (truncation) when no rounding mode is available — matching IBM Enterprise COBOL default arithmetic behavior
    - When `java_type == "BigDecimal"` and `java_precision is None`, generate unscaled `BigDecimal` with WARNING log
    - _Requirements: 9.1, 9.2, 9.3_

  - [x] 10.2 Write property test for COMP-3 BigDecimal initialization
    - **Property 16: COMP-3 BigDecimal initialization**
    - Generate BigDecimal fields with precision/scale/rounding_mode; assert generated Java code contains correct `setScale` call with matching values
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 9.1**

  - [x] 10.3 Write property test for target-field rounding mode precedence
    - **Property 17: Target-field rounding mode precedence**
    - Generate COMPUTE statements with BigDecimal fields having different rounding modes; assert generated arithmetic uses target field's rounding_mode, defaulting to DOWN
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 9.2**

- [x] 11. Conversion Engine — REDEFINES Wrapper Generation
  - [x] 11.1 Implement REDEFINES wrapper class generation with getter/setter pairs
    - Enhance `_generate_redefines_classes()` in the Blueprint Planner / code generator to consume `redefines_interpretations` from IR fields
    - When `redefines_interpretations` is non-empty: generate a wrapper class with one typed getter (`get<InterpretationName>()`) and one typed setter (`set<InterpretationName>(Type value)`) per interpretation entry, using PascalCase method names derived from `interpretation_name`
    - Use `byte[]` as the internal primary memory representation for all REDEFINES blocks — this is mutable in place, simplifies generated code, and directly mimics COBOL's contiguous memory model (per design Component 7 implementation note on Java String immutability). Typed getters decode from `byte[]`; typed setters encode back into `byte[]` at the correct offset and length
    - Setter methods write back to the primary field (`redefines_target`) to maintain overlay consistency matching COBOL memory overlay semantics
    - When `redefines_interpretations` is empty but `redefines_target` is set: generate a `getRawBytes()` fallback accessor with WARNING log
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5_

  - [x] 11.2 Write property test for REDEFINES wrapper getter/setter generation
    - **Property 18: REDEFINES wrapper getter/setter generation**
    - Generate fields with redefines_target and redefines_interpretations containing one or more entries; assert generated wrapper class has exactly one getter and one setter per interpretation entry with correct PascalCase names and matching types
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 10.1, 10.2, 10.4**

- [x] 12. Conversion Engine — OCCURS Array Generation
  - [x] 12.1 Implement OCCURS array generation in Blueprint Planner
    - When `occurs_depending_on` is set (variable OCCURS): generate `List<T>` field with bounds-checking logic asserting `list.size() <= occurs_max`, referencing the controlling field's getter method
    - When `occurs_max` is set and `occurs_depending_on` is None (fixed OCCURS): generate `T[]` array field of size `occurs_max` (e.g., `private String[] wsMonthName = new String[12]`)
    - When `occurs_depending_on` is set but controlling field is absent from generated Java class: generate bounds check against `static final int MAX = occurs_max` constant with WARNING log
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5_

  - [x] 12.2 Write property test for variable OCCURS List generation
    - **Property 19: Variable OCCURS generates List with bounds checking**
    - Generate fields with occurs_depending_on set; assert generated Java declares `List<T>` and includes bounds-checking logic
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 11.1, 11.2, 11.3**

  - [x] 12.3 Write property test for fixed OCCURS T[] array generation
    - **Property 20: Fixed OCCURS generates T[] array**
    - Generate fields with occurs_max set and occurs_depending_on as None; assert generated Java declares `T[]` array of correct size
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 11.4**

- [x] 13. Checkpoint — Conversion Engine core generation complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 14. IR Version Validation in ManifestLoader
  - [x] 14.1 Update ManifestLoader to validate IR version against MIN_SUPPORTED_VERSION
    - Update `_validate_ir_version()` in `code-converter-cobol-java/backend_conversion_engine/core/manifest_loader.py` to import `MIN_SUPPORTED_VERSION` from `ir_schema.version` and compare against it
    - Raise `IRVersionError` when `ir_schema_version` is below `"2.1"` with message: `"IR schema version {version} is below minimum supported version 2.1. Re-run the analysis engine to produce compatible IR."`
    - Ensure no hardcoded string literal is used for the version comparison — use the named constant
    - _Requirements: 12.1, 12.2, 12.3_

  - [x] 14.2 Write property test for IR version rejection
    - **Property 21: IR version rejection**
    - Generate version strings below "2.1" (e.g., "1.0", "2.0", "1.9"); assert `IRVersionError` raised by ManifestLoader
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 12.1**

- [x] 15. Resolution Metrics — Observability
  - [x] 15.1 Implement resolution_metrics.json generation
    - At the end of conversion per program, aggregate `resolution_source` values across all fields and write counts to `metrics/resolution_metrics.json` in the program's output directory
    - Required keys: `pic_clause`, `usage_clause`, `naming_heuristic`, `manual`, `empty` (fields with empty java_type), `comp2_field_count` (COMP-2 fields), `evr_rederivation_count`
    - When `evr_rederivation_count > 10`, log WARNING: `"Program {program_name}: {count} EVR_REDERIVATION events — consider re-running the analysis engine for higher confidence type resolution."`
    - _Requirements: 13.1, 13.2, 13.3_

  - [x] 15.2 Write property test for resolution metrics completeness
    - **Property 22: Resolution metrics contain all required keys**
    - Generate programs and process through the conversion engine; assert `resolution_metrics.json` contains all 7 required keys with integer values, and the sum of source counts equals the total number of fields processed
    - Test file: `code-converter-cobol-java/backend_conversion_engine/tests/test_evr_properties.py`
    - **Validates: Requirements 13.1, 13.2**

- [x] 16. Integration Wiring — End-to-end pipeline connection
  - [x] 16.1 Wire IREnricher resolve methods into the enrichment pipeline
    - Call `resolve_types()`, `resolve_redefines()`, and `resolve_occurs()` in the IREnricher's main enrichment flow, after AST processing and before IR JSON output
    - Ensure the IR JSON output includes `ir_schema_version: "2.1"` using the constant from `version.py`
    - _Requirements: 5.8, 12.2_

  - [x] 16.2 Wire EVR trust-but-verify and generation into ConversionEngine pipeline
    - Ensure ManifestLoader validates IR version before EVR processes fields
    - Ensure COMP-3 consumption, REDEFINES wrapper generation, and OCCURS array generation are invoked during the code generation phase
    - Ensure resolution metrics are written after all fields are processed
    - _Requirements: 8.1, 9.1, 10.1, 11.1, 13.1_

- [x] 17. Final checkpoint — All layers integrated and tested
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints at tasks 4, 8, 13, and 17 ensure incremental validation per layer
- Property tests validate universal correctness properties from the design document (22 properties total)
- The REDEFINES wrapper (task 11.1) uses `byte[]` as internal primary memory representation per the design Component 7 implementation note — this avoids Java String immutability issues and directly mimics COBOL's contiguous memory model
- The default rounding mode is `DOWN` (truncation), not `HALF_UP` — matching IBM Enterprise COBOL default arithmetic behavior when the ROUNDED phrase is absent
