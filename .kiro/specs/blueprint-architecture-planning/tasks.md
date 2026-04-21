# Implementation Plan: Blueprint Architecture Planning

## Overview

Implement Phase 4.5 (Gate A.5) in the COBOL-to-Java conversion engine pipeline. This introduces a deterministic `BlueprintPlanner` that transforms IR + EnhancedVariableRegistry into a holistic Java blueprint JSON, then wires it into ServiceGenerator (Gate B) and GateDIntegration (Gate D). All code lives under `code-converter-cobol-java/backend_conversion_engine/`.

## Tasks

### Task 1: Create BlueprintPlanner Core Module

- [ ] 1. Create BlueprintPlanner core module
  - [x] 1.1 Create `core/blueprint_planner.py` with `BlueprintPlanner` class, `__init__`, and the `plan()` entry point
    - Define `BLUEPRINT_SCHEMA_VERSION = "1.0"` as a module-level constant
    - Define `EXCLUDED_PARAGRAPH_TYPES = frozenset({'EXIT', 'GOBACK', 'SECTION_TERMINUS', 'DECLARATIVE'})` as a module-level constant. This is the single source of truth for paragraph exclusion — import and use this constant everywhere paragraph filtering is applied. Never restate the set inline anywhere in the codebase.
    - Define `CONSOLIDATION_THRESHOLD = 3` as a module-level constant
    - Implement EVR validation: non-None check and `validate_immutability()` call. IF `validate_immutability()` raises, allow the exception to propagate to the caller — do NOT catch it inside `plan()`
    - Implement `detect_artifact_type()` — classify IR as `CLI_APP`, `SPRING_BATCH_JOB`, or `REST_SERVICE` from I/O patterns
    - Implement `_analyze_patterns()` — extract lookups, enums, static_data, batch_loops, evaluate_strategies from IR
    - Wire the 10-step plan algorithm: detect artifact → analyze patterns → map IR → compute persistence → build file-entity map → attach business keys → enrich CICS → rewrite references → populate consolidation_map → stamp version
    - `map_ir_to_blueprint()` MUST return a 3-tuple `(skeleton, simple_records, consolidation_occurred)` so Steps 8 and 9 of `plan()` have access to these variables in scope
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 16.1, 16.3_

  - [x] 1.2 Implement entity mapping and consolidation in `core/blueprint_planner.py`
    - Implement `_map_ir_to_blueprint()` returning `(skeleton, simple_records, consolidation_occurred)`
    - Implement record classification: shared copybook → own entity with `is_shared_copybook=True`; lookup/static_data → config class; simple → simple_records; complex → complex_records. Every level-01 record falls into exactly one category (invariant from Req 2 AC6)
    - Implement `_create_entity_from_record()` with EVR field type resolution (fallback to `"String"` and `registry_enhanced=False` when no mapping)
    - Implement `_consolidate_entities()` with `CONSOLIDATION_THRESHOLD` — merge simple records into `{PascalCase}WorkingStorage` entity
    - Implement below-threshold path: each simple record becomes its own entity with `is_persistent=False`
    - Implement duplicate record name deduplication via `seen_record_names` set
    - Implement paragraph filtering using `EXCLUDED_PARAGRAPH_TYPES` (the constant defined in Task 1.1 — never restate the set inline): exclude paragraphs whose type is in `EXCLUDED_PARAGRAPH_TYPES` from method mapping
    - Implement method mapping from qualifying paragraphs with registry-enhanced constraints
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 3.3, 4.1, 4.2, 4.3, 5.1, 5.2_

  - [x] 1.3 Write property test: Entity Completeness (Property 1) — **MANDATORY**
    - Property 1: Entity Completeness — For any valid IR with N level-01 records (not in lookups/static_data), every record is represented in `blueprint.entities` either directly or via consolidation. Entity count ≤ N.
    - _Validates: Requirements 2.1_

  - [x] 1.4 Write property test: Consolidation Threshold (Property 3) — **MANDATORY**
    - Property 3: Consolidation Threshold — For IR with ≥3 simple records, exactly one WorkingStorage entity exists containing all simple record fields. For <3 simple records, no WorkingStorage entity exists and each simple record maps to its own entity with `is_persistent=False`.
    - _Validates: Requirements 3.1, 3.2, 3.3_

  - [x] 1.5 Write property test: Shared Copybook Exclusion (Property 12 / PBT 6) — **MANDATORY**
    - Property 12: Shared Copybook Exclusion — Records with `is_shared_copybook=True` always map to their own entity with `is_shared_copybook=True`, never inside a WorkingStorage entity.
    - _Validates: Requirements 4.1, 4.2, 4.3_

  - [x] 1.6 Write property test: Method-Paragraph Bijection (Property 8 / PBT 9) — **MANDATORY**
    - Property 8: Method-Paragraph Bijection — For paragraphs whose type is not in `EXCLUDED_PARAGRAPH_TYPES`, exactly one method exists. For paragraphs whose type is in `EXCLUDED_PARAGRAPH_TYPES`, no method entry is produced.
    - _Validates: Requirements 5.1, 5.2_

### Task 2: Implement Persistence, Business Keys, and CICS Enrichment

- [ ] 2. Implement persistence, business keys, and CICS enrichment
  - [x] 2.1 Implement `_compute_entity_persistence()` in `core/blueprint_planner.py`
    - Implement the 5-step decision chain: FD section → CICS repo → INDEXED file → CICS heuristic (name ends with `Record`, not `Working`/`Ws`) → not persistent
    - First-match-wins semantics, deterministic (no randomness)
    - Set `is_persistent` to boolean on every entity
    - Skip persistence chain for consolidated WorkingStorage entity — always set `is_persistent=False` unconditionally, regardless of chain outcome
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9_

  - [x] 2.2 Implement `_attach_business_keys()` in `core/blueprint_planner.py`
    - Attach business keys from RECORD KEY (`source="RECORD_KEY"`), ALTERNATE KEY (`source="ALTERNATE_KEY"`), CICS RIDFLD (`source="CICS_RIDFLD"`)
    - Set `field`, `cobol_name`, `type`, `is_primary` on each business key
    - Ensure every persistent entity has a `business_keys` list (may be empty)
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [x] 2.3 Implement `_extract_cics_metadata()` in `core/blueprint_planner.py`
    - When `uses_cics=False`, return `{"uses_cics": False}`
    - When `uses_cics=True`, populate `repositories` (scored fuzzy matching), `transactional_paragraphs` (SYNCPOINT), `linked_services` (LINK/XCTL), `paragraph_cics_ops`, `paragraph_cics_details`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

  - [x] 2.4 Implement `_enrich_methods_with_cics_operations()` in `core/blueprint_planner.py`
    - Attach `cics_intent` list to methods whose paragraphs perform CICS file ops (READ/WRITE/REWRITE/DELETE)
    - Set `repository_class`, `repository_field`, `spring_operation`, `target_entity`, `key_field` on each intent
    - Collapse BROWSE patterns (STARTBR/READNEXT/ENDBR) into single browse intent
    - Ensure referential integrity: `repository_class` exists in `cics_metadata.repositories`, `target_entity` exists in `blueprint.entities`
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_

  - [x] 2.5a Implement `_build_file_entity_map()` in `core/blueprint_planner.py`
    - Build `file_entity_map` from FD section, SELECT clauses, and CICS commands
    - Set `source` on each entry to one of `{"FD", "SELECT", "CICS", "CICS_REPO"}`
    - Ensure every entry's `entity` value references an entity in `blueprint.entities`
    - Return empty dict when IR has no FD sections, SELECT clauses, or CICS file commands
    - _Requirements: 17.1, 17.2, 17.3, 17.4_

  - [x] 2.5b Implement `_rewrite_consolidated_references()` and populate `consolidation_map` in `core/blueprint_planner.py`
    - Rewrite all method `required_classes` entries referencing consolidated record names to the WorkingStorage entity name
    - Ensure every class name in every method's `required_classes` references an entity that exists in `blueprint["entities"]` after rewriting
    - Populate `consolidation_map` as `{old_record_name: WorkingStorage_entity_name}` for every consolidated record
    - Set `consolidation_map` to empty dict when no consolidation occurred
    - Note: `simple_records` and `consolidation_occurred` are available in scope here because `map_ir_to_blueprint()` returns them as part of its 3-tuple (Task 1.1)
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 11.1, 11.2_

  - [x] 2.6 Write property test: Persistence Determinism (Property 5 / PBT 4) — **MANDATORY**
    - Property 5: Persistence Determinism — Calling persistence computation twice on the same IR produces identical results. Every entity has `is_persistent` set to a boolean. WorkingStorage entity always has `is_persistent=False`.
    - _Validates: Requirements 6.1, 6.7, 6.8, 6.9_

  - [x] 2.7 Write property test: No Phantom Classes (Property 4 / PBT 2) — **MANDATORY**
    - Property 4: No Phantom Classes — For any method in any service, every class name in `required_classes` references an entity that exists in `blueprint.entities`.
    - _Validates: Requirements 10.1, 10.2_

  - [x] 2.8 Write property test: CICS Metadata Consistency (Property 7 / PBT 3) — **MANDATORY**
    - Property 7: CICS Metadata Consistency — For IR with `uses_cics=True`, `cics_metadata.uses_cics` is `True`. For `uses_cics=False`, `cics_metadata` equals `{"uses_cics": False}`.
    - _Validates: Requirements 8.1, 8.2_

### Task 3: Checkpoint — BlueprintPlanner Tests

- [x] 3. Checkpoint — Ensure all BlueprintPlanner tests pass
  - Run the full test suite including all new property tests from Tasks 1.3–1.6 and 2.6–2.8
  - Confirm all new property tests pass AND all 332 existing regression tests continue to pass with no failures
  - Ask the user if questions arise before proceeding to Task 4

### Task 4: Integrate BlueprintPlanner into ConversionEngine Pipeline

- [ ] 4. Integrate BlueprintPlanner into ConversionEngine pipeline
  - [x] 4.1 Add Phase 4.5 orchestration to `core/generator.py`
    - Import `BlueprintPlanner`, `BLUEPRINT_SCHEMA_VERSION`, and `EXCLUDED_PARAGRAPH_TYPES` from `core/blueprint_planner.py` — do NOT redefine any of these constants in `generator.py`
    - Instantiate `BlueprintPlanner` with `self.config` in `__init__`
    - Add `self.blueprints: Dict[str, Dict[str, Any]] = {}` instance variable
    - Implement `generate_blueprints()` with the following steps per program:
      - Attempt to deserialize EVR from `ir_data.get(EVR_KEY)` using `from_dict()`
      - Call `evr.validate_immutability()` immediately after deserialization — this call must be inside the try/except block so a corrupt registry is caught at the `generate_blueprints()` level and triggers the fallback path rather than propagating from inside `plan()`
      - If EVR is absent or `validate_immutability()` raises, log warning with `exc_info=True` and produce a Minimal_Fallback_Blueprint — do NOT skip the program
      - Call `plan(ir_data, evr, program_summary)` inside try/except
      - On any exception, log warning with `exc_info=True`, produce Minimal_Fallback_Blueprint, continue to next program (error isolation)
      - Store result in `self.blueprints[program_name]`
    - Insert Phase 4.5 call in `generate_all()` between Phase 4 (entities) and Phase 5 (services) with `FlowTracker("Gate A.5", "Phase 4.5 — Blueprint Planning")`
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_

  - [x] 4.2 Implement `_build_minimal_blueprint()` in `core/generator.py`
    - Import `BLUEPRINT_SCHEMA_VERSION` and `EXCLUDED_PARAGRAPH_TYPES` from `core/blueprint_planner.py` — there must be exactly one definition of each constant; never redefine them in `generator.py`
    - Return structurally valid blueprint with all required top-level keys and non-None values (no KeyError on key access)
    - Set `blueprint_version` to imported `BLUEPRINT_SCHEMA_VERSION`
    - Set `artifact_type` to `"CLI_APP"`, `entities` to `[]`, `cics_metadata` to `{"uses_cics": False}`, `consolidation_map` to `{}`
    - Build one service with methods mapped from qualifying paragraphs — exclude paragraphs whose type is in `EXCLUDED_PARAGRAPH_TYPES` (using the imported constant, not an inline literal)
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 16.2_

  - [x] 4.3 Write property test: Field Type Fidelity (Property 2) — **MANDATORY**
    - Property 2: Field Type Fidelity — When EVR has a mapping, field type equals EVR domain type. When EVR has no mapping, field type is `"String"` and `registry_enhanced` is `False`.
    - _Validates: Requirements 2.2, 2.3, 18.2, 18.3_

  - [ ]\* 4.4 Write property test: Zero-Registry Fallback (Property 11)
    - Property 11: Zero-Registry Fallback — When EVR's `field_type_mappings` is empty, `plan()` returns a structurally complete blueprint with all fields typed as `"String"` and `registry_enhanced=False`.
    - _Validates: Requirements 18.1, 18.2, 18.3_

  - [ ]\* 4.5 Write property test: Blueprint Version Presence (Property 15)
    - Property 15: Blueprint Version Presence — Every blueprint from `plan()` or `_build_minimal_blueprint()` has `blueprint_version` as a non-empty string equal to `BLUEPRINT_SCHEMA_VERSION`.
    - _Validates: Requirements 16.1, 16.2, 16.3_

  - [ ]\* 4.6 Write property test: Consolidation Map Consistency (Property 13 / PBT 7)
    - Property 13: Consolidation Map Consistency — Every key in `consolidation_map` corresponds to a consolidated simple record, every value is the WorkingStorage entity name. Empty dict when no consolidation.
    - _Validates: Requirements 10.3, 10.4, 11.1, 11.2_

### Task 5: Checkpoint — ConversionEngine Integration Tests

- [x] 5. Checkpoint — Ensure ConversionEngine integration tests pass
  - Run the full test suite including all new property tests from Task 4
  - Confirm all new property tests pass AND all 332 existing regression tests continue to pass with no failures
  - Ask the user if questions arise before proceeding to Task 6

### Task 6: Wire Blueprint into ServiceGenerator and GateDIntegration

- [ ] 6. Wire blueprint into ServiceGenerator and GateDIntegration
  - [x] 6.1 Modify `generators/service_generator.py` to accept optional blueprint parameter
    - Add `blueprint: Optional[Dict[str, Any]] = None` parameter to `generate_service()`
    - When `blueprint` is `None`, existing prompt construction is completely unchanged (backward compatibility)
    - When `blueprint` is provided, enrich LLM prompt context with blueprint entities, methods, and CICS intent
    - When `blueprint` is provided, the Gate B.1 prompt builder SHALL have access to `blueprint["consolidation_map"]` and use it to translate stale EVR field ownership references to the correct merged WorkingStorage entity name. An empty `consolidation_map` means no translation is needed and EVR ownership references are used unchanged.
    - _Requirements: 14.1, 14.2, 14.3, 14.4_

  - [x] 6.2 Modify `core/generator.py` `generate_services()` to pass blueprint to ServiceGenerator
    - Retrieve `blueprint = self.blueprints.get(program_name)` and pass as `blueprint=blueprint` to `generate_service()`
    - When no blueprint entry exists for a program, pass `blueprint=None` (existing behavior preserved)
    - _Requirements: 14.1_

  - [x] 6.3 Implement `_merge_blueprints_for_gate_d()` in `core/generator.py`
    - Build program-namespaced combined blueprint: store each program's full blueprint under `programs[program_name]` — no flat merge of entity arrays
    - Deduplicate `is_shared_copybook=True` entities into `shared_entities` using first-occurrence-wins semantics
    - Include aggregate counts: `total_programs`, `total_entities`, `total_methods`
    - Include Minimal_Fallback_Blueprints in `programs[program_name]` — never skip a program from the combined blueprint even if its planning failed
    - _Requirements: 15.1, 15.2, 15.3, 15.7, 15.8_

  - [x] 6.4 Implement `_resolve_entity_catalog()` in `core/gate_d_integration.py`
    - Add private method that returns the merged entity list for a specific program:
      - Retrieve `programs[program_name]["entities"]` as the program-local entity list
      - Merge in `shared_entities` entries whose names are NOT already in the program-local list
      - Program-local entities always take precedence over `shared_entities` with the same name — a program's own entity definition is never overwritten or replaced by the shared entry
      - No duplicates in the merged result: skip shared entities whose names already appear in the program's own entity list
      - When `program_name` is absent from `combined_blueprint["programs"]`, return an empty list rather than raising a KeyError
    - Update Gate D's entity catalog builder to call `_resolve_entity_catalog()` instead of direct `blueprint["entities"]` access
    - _Requirements: 15.4, 15.5, 15.6, 15.8_

  - [x] 6.5 Modify `core/generator.py` `_run_compilation_healing_pipeline()` to pass combined blueprint to Gate D
    - Call `_merge_blueprints_for_gate_d()` and pass result as `blueprint=combined_blueprint` to `GateDIntegration`
    - _Requirements: 15.1_

  - [x] 6.6 Write property test: Gate D Blueprint Namespace Isolation (Property 14 / PBT 8) — **MANDATORY**
    - Property 14: Gate D Blueprint Namespace Isolation — Each program's blueprint is stored under `programs[program_name]`. Two programs with identically-named entities remain in separate namespaces and their field sets do not corrupt each other. Shared copybook entities are deduplicated into `shared_entities`. `_resolve_entity_catalog()` checks program namespace first, then merges `shared_entities` without duplicating names, and program-local definitions always win over shared ones.
    - _Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.8_

  - [ ]\* 6.7 Write property test: CICS Intent Referential Integrity (Property 9)
    - Property 9: CICS Intent Referential Integrity — Every `cics_intent` entry's `repository_class` references a repository in `cics_metadata.repositories`, and every `target_entity` references an entity in `blueprint.entities`.
    - _Validates: Requirements 9.3, 9.4_

  - [ ]\* 6.8 Write property test: File Entity Map Referential Integrity (Property 10)
    - Property 10: File Entity Map Referential Integrity — Every `file_entity_map` entry's `entity` references an entity in `blueprint.entities`, and `source` is one of `{"FD", "SELECT", "CICS", "CICS_REPO"}`.
    - _Validates: Requirements 17.2, 17.3_

  - [ ]\* 6.9 Write property test: Business Key Coverage (Property 6)
    - Property 6: Business Key Coverage — Every persistent entity has a `business_keys` list. Each business key has `field`, `cobol_name`, `type`, and `is_primary` attributes.
    - _Validates: Requirements 7.1, 7.5_

### Task 7: Final Checkpoint — Full Regression Guard

- [x] 7. Final checkpoint — Ensure all tests pass
  - Run the full test suite including all new property tests from Tasks 1–6
  - Confirm all new mandatory property tests pass AND all 332 existing regression tests continue to pass with no failures
  - Gate C tests are the most sensitive — any failure there after Task 6 changes indicates the blueprint was wired into the wrong insertion point in `generate_services()`
  - Ask the user if questions arise

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Tasks with **MANDATORY** label must not be skipped — they validate correctness properties that prevent silent data corruption (phantom classes, cross-program entity pollution, stale EVR ownership, wrong field types)
- Each task references specific requirements for traceability
- Three checkpoints (Tasks 3, 5, 7) provide incremental validation gates — each requires both new and existing tests to pass before proceeding
- `EXCLUDED_PARAGRAPH_TYPES`, `BLUEPRINT_SCHEMA_VERSION`, and `CONSOLIDATION_THRESHOLD` are all defined once in `core/blueprint_planner.py` and imported everywhere else — never redefined
- Property tests use the `hypothesis` library — ensure `hypothesis` is in `requirements-test.txt` before running any property tests
- Test file: `tests/test_blueprint_planner_properties.py`
- All code is Python, located under `code-converter-cobol-java/backend_conversion_engine/`
