# Requirements Document

## Introduction

This document specifies the requirements for the Blueprint Architecture Planning feature, which introduces a new pipeline phase ("Phase 4.5" / "Gate A.5") into the COBOL-to-Java Conversion Engine. This phase runs after Gate A (GroundTruthRegistry + TypeContract + EnhancedVariableRegistry) but before Gate B (ServiceGenerator), producing a holistic Java blueprint JSON artifact that describes the entire target Java project architecture — entities, services, methods, fields, persistence patterns, and CICS metadata — before any code generation begins. The blueprint becomes the single source of truth for downstream phases: ServiceGenerator (Gate B) uses it for architecture-aware code generation, and GateDIntegration (Gate D) uses it for architecture-aware compilation healing.

## Glossary

- **Blueprint_Planner**: The `BlueprintPlanner` class in `core/blueprint_planner.py` that deterministically transforms IR + EnhancedVariableRegistry into a holistic Java project blueprint JSON
- **Blueprint**: The JSON dict artifact produced by Blueprint_Planner containing entities, services, methods, fields, persistence patterns, CICS metadata, and consolidation context
- **Conversion_Engine**: The main `ConversionEngine` class in `core/generator.py` that orchestrates the multi-phase conversion pipeline
- **Service_Generator**: The `ServiceGenerator` class in `generators/service_generator.py` that generates Java service code via LLM
- **Gate_D_Integration**: The `GateDIntegration` class in `core/gate_d_integration.py` that performs compilation healing across all programs in a wave
- **Enhanced_Variable_Registry (EVR)**: The `EnhancedVariableRegistry` class providing finalized, immutable COBOL-to-Java field type mappings
- **IR**: Intermediate Representation — the per-program JSON ground truth produced by the Analysis Engine, containing `program_name`, `data_model`, `control_flow`, `metadata`, and `io` sections
- **Consolidation**: The process of merging multiple simple level-01 COBOL records into a single `WorkingStorageContext` Java class to avoid the Component Anti-Pattern
- **Consolidation_Map**: A dict mapping each consolidated record name to the merged WorkingStorage entity name, used by downstream consumers to translate stale EVR ownership references
- **Simple_Record**: A level-01 COBOL record with a single field and no children, candidate for consolidation
- **Complex_Record**: A level-01 COBOL record with multiple fields or nested children, mapped to its own Java entity
- **Shared_Copybook**: A COBOL copybook referenced by 2+ programs in a wave, flagged with `is_shared_copybook=True` in IR metadata by the SharedCopybookDetector
- **Artifact_Type**: The detected Java project archetype: `CLI_APP`, `SPRING_BATCH_JOB`, or `REST_SERVICE`
- **Persistence_Decision_Chain**: The ordered rule set (FD section → CICS repo → INDEXED file → CICS heuristic → not persistent) that determines entity persistence
- **Combined_Blueprint**: The program-namespaced merged blueprint structure passed to Gate D, containing `programs`, `shared_entities`, and aggregate counts
- **Minimal_Fallback_Blueprint**: A structurally valid but unenriched blueprint produced when EVR is absent or plan() fails, enabling degraded-mode downstream processing
- **CICS_Metadata**: The extracted CICS transaction metadata including repositories, transactional paragraphs, linked services, maps, and per-paragraph command details
- **Business_Key**: A field identified as a primary or alternate key from RECORD KEY, ALTERNATE KEY, CICS RIDFLD, or field heuristic sources
- **CICS_Intent**: The semantic annotation on a service method describing its CICS file operation (repository, operation, key, target entity)
- **EXCLUDED_PARAGRAPH_TYPES**: The exclusion set `{EXIT, GOBACK, SECTION_TERMINUS, DECLARATIVE}` applied to IR paragraphs before method mapping. Any requirement referencing paragraph exclusion SHALL use this defined term rather than restating the set, so that additions to the exclusion set require only a single-point update here.
- **Blueprint_Version**: A non-empty string stamp (e.g. "1.0") present on every blueprint for schema version detection

## Requirements

### Requirement 1: Blueprint Planner Core Planning

**User Story:** As a platform engineer, I want the Blueprint_Planner to produce a holistic Java blueprint from IR and EVR, so that downstream phases have a single source of truth for the target Java architecture before code generation begins.

#### Acceptance Criteria

1. WHEN `plan()` is called with valid IR and a finalized EVR, THE Blueprint_Planner SHALL return a Blueprint dict containing all required top-level keys: `blueprint_version`, `artifact_type`, `base_package`, `entities`, `enums`, `config_classes`, `services`, `batch_jobs`, `cics_metadata`, `file_entity_map`, `registry_metadata`, `control_flow_patterns`, and `consolidation_map`.
2. WHEN `plan()` is called, THE Blueprint_Planner SHALL validate that the EVR is non-None and immutable by calling `validate_immutability()` before any processing. IF `validate_immutability()` raises a `ValueError`, THE Blueprint_Planner SHALL allow the exception to propagate to the caller — it SHALL NOT catch it internally. The caller (`generate_blueprints()`) is responsible for handling the exception per Req 12 AC5.
3. THE Blueprint_Planner SHALL detect the artifact type as exactly one of `CLI_APP`, `SPRING_BATCH_JOB`, or `REST_SERVICE` based on IR I/O patterns.
4. THE Blueprint_Planner SHALL analyze COBOL patterns (lookups, enums, static data, batch loops, EVALUATE strategies) from IR data before entity and method mapping.
5. THE Blueprint_Planner SHALL produce at least one service entry in `blueprint["services"]` for every valid IR input.
6. THE Blueprint_Planner SHALL execute all planning steps deterministically without any LLM calls.

### Requirement 2: Entity Mapping and Field Type Resolution

**User Story:** As a platform engineer, I want every level-01 COBOL record to be mapped to a Java entity with registry-enhanced field types, so that the blueprint accurately represents the target data model.

#### Acceptance Criteria

1. WHEN IR contains level-01 records that are not in the lookups or static_data pattern sets, THE Blueprint_Planner SHALL map each record to an entity in `blueprint["entities"]` either directly or via consolidation.
2. WHEN the EVR contains a field type mapping for a COBOL field, THE Blueprint_Planner SHALL use the EVR domain type as the Java field type.
3. WHEN the EVR has no mapping for a COBOL field, THE Blueprint_Planner SHALL default the field type to `"String"` and set `registry_enhanced` to `False` on the owning entity.
4. WHEN duplicate record names appear in IR, THE Blueprint_Planner SHALL process only the first occurrence and skip subsequent duplicates.
5. THE Blueprint_Planner SHALL set every entity field's `name`, `type`, `cobol_name`, and `cobol_type` attributes to non-empty values.
6. THE Blueprint_Planner SHALL classify every level-01 record into exactly one category: shared copybook, simple, complex, config, or skipped. A record SHALL appear in at most one category. This invariant applies across all record processing steps in Req 2, Req 3, and Req 4.

### Requirement 3: Entity Consolidation

**User Story:** As a platform engineer, I want simple level-01 records to be consolidated into a single WorkingStorageContext class when the count meets the threshold, so that the blueprint avoids the Component Anti-Pattern.

#### Acceptance Criteria

1. WHEN the number of simple records is greater than or equal to 3 (CONSOLIDATION_THRESHOLD), THE Blueprint_Planner SHALL create exactly one consolidated entity named `{PascalCase(program_name)}WorkingStorage` containing all simple record fields.
2. WHEN the number of simple records is less than 3, THE Blueprint_Planner SHALL map each simple record to its own individual entity with `is_persistent` set to `False`.
3. WHEN consolidation occurs, THE Blueprint_Planner SHALL ensure no duplicate field names exist in the consolidated entity.

### Requirement 4: Shared Copybook Exclusion

**User Story:** As a platform engineer, I want shared copybook records excluded from consolidation, so that they map directly to their shared-module DTO representation and are never merged into a WorkingStorage entity.

#### Acceptance Criteria

1. WHEN a record has `metadata.is_shared_copybook` set to `True`, THE Blueprint_Planner SHALL map the record directly to its own entity with `is_shared_copybook` set to `True`.
2. WHEN a record has `metadata.is_shared_copybook` set to `True`, THE Blueprint_Planner SHALL exclude the record from the simple_records list used for consolidation.
3. THE Blueprint_Planner SHALL ensure no shared copybook field ever appears inside a WorkingStorage consolidated entity.

### Requirement 5: Paragraph Filtering for Method Mapping

**User Story:** As a platform engineer, I want non-generatable paragraphs excluded from method mapping, so that the blueprint contains only methods that can be meaningfully generated by Gate B.

#### Acceptance Criteria

1. WHEN an IR paragraph has a type in EXCLUDED_PARAGRAPH_TYPES (as defined in the Glossary), THE Blueprint_Planner SHALL exclude the paragraph from method mapping and produce no method entry for it.
2. THE Blueprint_Planner SHALL ensure a bijective mapping between qualifying paragraphs and service methods: each qualifying paragraph (whose type is not in EXCLUDED_PARAGRAPH_TYPES) maps to exactly one method in exactly one service, and each method maps from exactly one qualifying paragraph.

### Requirement 6: Persistence Computation

**User Story:** As a platform engineer, I want entity persistence determined by a deterministic decision chain, so that JPA annotations are applied consistently based on COBOL I/O patterns.

#### Acceptance Criteria

1. THE Blueprint_Planner SHALL set `is_persistent` to a boolean value on every entity in the blueprint.
2. WHEN an entity's record originates from an FD section, THE Blueprint_Planner SHALL set `is_persistent` to `True`.
3. WHEN an entity is mapped to a CICS file in `cics_metadata.repositories`, THE Blueprint_Planner SHALL set `is_persistent` to `True`.
4. WHEN an entity's record is associated with an INDEXED file, THE Blueprint_Planner SHALL set `is_persistent` to `True`.
5. WHEN the program uses CICS with file operations and the entity name ends with `Record` (excluding names starting with `Working` or `Ws`), THE Blueprint_Planner SHALL set `is_persistent` to `True`.
6. WHEN none of the above conditions match, THE Blueprint_Planner SHALL set `is_persistent` to `False`.
7. THE Blueprint_Planner SHALL apply the persistence decision chain in the specified order with first-match-wins semantics.
8. THE Blueprint_Planner SHALL produce identical persistence results for identical IR input (deterministic, no randomness).
9. THE Blueprint_Planner SHALL set `is_persistent` to `False` on the consolidated WorkingStorage entity regardless of the persistence decision chain outcome. Working storage is never a database entity; the chain SHALL NOT be applied to it.

### Requirement 7: Business Key Attachment

**User Story:** As a platform engineer, I want business keys attached to persistent entities from COBOL key definitions, so that JPA entity identity is correctly derived from the source program.

#### Acceptance Criteria

1. WHEN an entity has `is_persistent` set to `True`, THE Blueprint_Planner SHALL include a `business_keys` list on the entity (the list may be empty).
2. WHEN a RECORD KEY is defined for a persistent entity's record, THE Blueprint_Planner SHALL include a business key entry with `source` set to `"RECORD_KEY"`.
3. WHEN an ALTERNATE KEY is defined for a persistent entity's record, THE Blueprint_Planner SHALL include a business key entry with `source` set to `"ALTERNATE_KEY"`.
4. WHEN a CICS RIDFLD references a persistent entity, THE Blueprint_Planner SHALL include a business key entry with `source` set to `"CICS_RIDFLD"`.
5. THE Blueprint_Planner SHALL set each business key's `field`, `cobol_name`, `type`, and `is_primary` attributes.

### Requirement 8: CICS Metadata Extraction

**User Story:** As a platform engineer, I want CICS metadata extracted and normalized from IR, so that the blueprint captures transaction management, repository mappings, and linked service information for CICS programs.

#### Acceptance Criteria

1. WHEN `ir_data.metadata.uses_cics` is `True`, THE Blueprint_Planner SHALL set `blueprint.cics_metadata.uses_cics` to `True` and populate `repositories`, `transactional_paragraphs`, `linked_services`, `paragraph_cics_ops`, and `paragraph_cics_details`.
2. WHEN `ir_data.metadata.uses_cics` is `False`, THE Blueprint_Planner SHALL set `cics_metadata` to `{"uses_cics": False}`.
3. WHEN CICS files are matched to entities, THE Blueprint_Planner SHALL create repository entries using scored fuzzy matching.
4. WHEN paragraphs contain SYNCPOINT commands, THE Blueprint_Planner SHALL include those paragraph names in `transactional_paragraphs`.
5. WHEN LINK or XCTL commands reference other programs, THE Blueprint_Planner SHALL include those programs in `linked_services`.

### Requirement 9: CICS Intent Enrichment

**User Story:** As a platform engineer, I want service methods enriched with CICS operation semantics, so that Gate B can generate Spring Data repository calls aligned with the original CICS file operations.

#### Acceptance Criteria

1. WHEN a method's paragraph performs CICS file operations (READ, WRITE, REWRITE, DELETE), THE Blueprint_Planner SHALL attach a `cics_intent` list to the method.
2. WHEN a `cics_intent` entry is created, THE Blueprint_Planner SHALL set `repository_class`, `repository_field`, `spring_operation`, `target_entity`, and `key_field` attributes.
3. WHEN a `cics_intent` entry references a repository, THE Blueprint_Planner SHALL ensure the `repository_class` exists in `cics_metadata.repositories`.
4. WHEN a `cics_intent` entry references an entity, THE Blueprint_Planner SHALL ensure the `target_entity` exists in `blueprint.entities`.
5. WHEN BROWSE patterns (STARTBR/READNEXT/ENDBR) are detected, THE Blueprint_Planner SHALL collapse the pattern into a single browse intent with a filtered query.

### Requirement 10: Post-Consolidation Reference Rewriting

**User Story:** As a platform engineer, I want phantom class references rewritten after consolidation, so that every method's `required_classes` references only entities that actually exist in the blueprint.

#### Acceptance Criteria

1. WHEN consolidation occurs, THE Blueprint_Planner SHALL rewrite all method `required_classes` entries that reference consolidated record names to reference the new WorkingStorage entity name.
2. THE Blueprint_Planner SHALL ensure that after rewriting, every class name in every method's `required_classes` list references an entity that exists in `blueprint["entities"]`.
3. THE Blueprint_Planner SHALL populate `consolidation_map` with a mapping from each consolidated record name to the WorkingStorage entity name.
4. WHEN no consolidation occurs, THE Blueprint_Planner SHALL set `consolidation_map` to an empty dict.

### Requirement 11: EVR Ownership Consistency via Consolidation Map

**User Story:** As a platform engineer, I want downstream consumers to resolve stale EVR ownership references through the consolidation map, so that Gate B prompt builders reference the correct merged entity name instead of the original record name.

#### Acceptance Criteria

1. WHEN consolidation occurs, THE Blueprint_Planner SHALL include every consolidated record name as a key in `consolidation_map` with the WorkingStorage entity name as the value.
2. WHEN no consolidation occurs, THE Blueprint_Planner SHALL set `consolidation_map` to an empty dict, and downstream consumers SHALL use EVR ownership references unchanged.

### Requirement 12: ConversionEngine Phase 4.5 Orchestration

**User Story:** As a platform engineer, I want the Conversion_Engine to orchestrate Blueprint_Planner as Phase 4.5 between Gate A entity generation and Gate B service generation, so that the blueprint is available to all downstream phases.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL execute Phase 4.5 (Blueprint Planning) after Phase 4 (JPA Entities) and before Phase 5 (Services).
2. THE Conversion_Engine SHALL instantiate Blueprint_Planner with the generation config and invoke `plan()` for each program in `self.ir_files`.
3. THE Conversion_Engine SHALL store each program's blueprint in `self.blueprints[program_name]`.
4. WHEN EVR is absent from a program's IR data, THE Conversion_Engine SHALL log a warning with full stack trace (`exc_info=True`) and produce a Minimal_Fallback_Blueprint for that program instead of skipping the program or halting the pipeline.
5. WHEN `plan()` raises an exception for a program, THE Conversion_Engine SHALL catch the exception, log a warning with full stack trace (`exc_info=True`), produce a Minimal_Fallback_Blueprint for the failed program, and continue processing remaining programs.
6. THE Conversion_Engine SHALL ensure that a failure in one program's blueprint planning never halts Phase 4.5 for other programs (error isolation).

### Requirement 13: Minimal Fallback Blueprint

**User Story:** As a platform engineer, I want a structurally valid fallback blueprint produced when EVR is absent or planning fails, so that downstream phases can operate in degraded mode without blocking the pipeline.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL produce a Minimal_Fallback_Blueprint that contains all required top-level keys matching the Blueprint schema with non-None values, such that any consumer checking for key presence will not encounter a KeyError.
2. THE Minimal_Fallback_Blueprint SHALL have `blueprint_version` set to `BLUEPRINT_SCHEMA_VERSION`.
3. THE Minimal_Fallback_Blueprint SHALL have `artifact_type` set to `"CLI_APP"`.
4. THE Minimal_Fallback_Blueprint SHALL have an empty `entities` list.
5. THE Minimal_Fallback_Blueprint SHALL have one service with methods mapped from qualifying paragraphs — paragraphs whose type is in EXCLUDED_PARAGRAPH_TYPES (as defined in the Glossary) SHALL be excluded.
6. THE Minimal_Fallback_Blueprint SHALL have `cics_metadata` set to `{"uses_cics": False}`.
7. THE Minimal_Fallback_Blueprint SHALL have `consolidation_map` set to an empty dict.

### Requirement 14: ServiceGenerator Blueprint Consumption

**User Story:** As a platform engineer, I want the Service_Generator to accept an optional blueprint parameter, so that it can provide architecture-aware context to LLM code generation when a blueprint is available.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL pass the program's blueprint to Service_Generator via the `blueprint` parameter when calling `generate_service()`.
2. WHEN `blueprint` is `None`, THE Service_Generator SHALL use existing prompt construction logic unchanged (backward compatibility).
3. WHEN `blueprint` is provided, THE Service_Generator SHALL use blueprint entities, methods, and CICS intent to enrich the LLM prompt context.
4. WHEN `blueprint` is provided, THE Conversion_Engine SHALL ensure the `consolidation_map` is accessible to the Gate B.1 prompt builder via `blueprint["consolidation_map"]`, so the prompt builder can translate stale EVR ownership references to the correct merged entity name.

### Requirement 15: Gate D Combined Blueprint and Entity Resolution

**User Story:** As a platform engineer, I want Gate D to receive a program-namespaced combined blueprint and resolve entities via namespace lookup, so that compilation healing has full architecture context without entity collisions across programs.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL merge per-program blueprints into a Combined_Blueprint using program-namespaced structure before passing the Combined_Blueprint to Gate_D_Integration.
2. THE Combined_Blueprint SHALL store each program's full blueprint under `programs[program_name]` without flat merging.
3. WHEN entities with `is_shared_copybook=True` appear across programs, THE Conversion_Engine SHALL deduplicate the entities into `combined_blueprint["shared_entities"]` using first-occurrence-wins semantics.
4. WHEN two programs define entities with identical names but different field sets, THE Combined_Blueprint SHALL keep the entities isolated in their respective program namespaces without corruption.
5. THE Gate_D_Integration SHALL resolve entity references via `_resolve_entity_catalog()` which checks `programs[program_name]["entities"]` first, then merges in `shared_entities`.
6. THE `_resolve_entity_catalog()` method SHALL not include shared entities whose names already appear in the program's own entity list (no duplicates in the merged result).
7. THE Combined_Blueprint SHALL include aggregate counts: `total_programs`, `total_entities`, and `total_methods`.
8. WHEN a program's blueprint is a Minimal_Fallback_Blueprint, THE Conversion_Engine SHALL still include it in `combined_blueprint["programs"][program_name]` so that `_resolve_entity_catalog()` returns an empty entity list rather than raising a KeyError.

### Requirement 16: Blueprint Version Stamping

**User Story:** As a platform engineer, I want every blueprint stamped with a schema version, so that downstream consumers can detect format changes and maintain backward compatibility.

#### Acceptance Criteria

1. THE Blueprint_Planner SHALL set `blueprint["blueprint_version"]` to `BLUEPRINT_SCHEMA_VERSION` on every blueprint returned by `plan()`.
2. THE Conversion_Engine SHALL set `blueprint_version` to `BLUEPRINT_SCHEMA_VERSION` on every Minimal_Fallback_Blueprint.
3. THE `blueprint_version` value SHALL be a non-empty string.

### Requirement 17: File-Entity Mapping

**User Story:** As a platform engineer, I want a deterministic file-to-entity mapping in the blueprint, so that downstream phases can resolve which Java entity corresponds to each COBOL file definition.

#### Acceptance Criteria

1. THE Blueprint_Planner SHALL build a `file_entity_map` from FD section records, SELECT clauses, and CICS commands.
2. WHEN a file-entity mapping is created, THE Blueprint_Planner SHALL set the `source` attribute to one of `"FD"`, `"SELECT"`, `"CICS"`, or `"CICS_REPO"`.
3. THE Blueprint_Planner SHALL ensure every `file_entity_map` entry's `entity` value references an entity that exists in `blueprint["entities"]`.
4. WHEN the IR contains no FD sections, SELECT clauses, or CICS file commands, THE Blueprint_Planner SHALL set `file_entity_map` to an empty dict.

### Requirement 18: Zero-Registry Fallback

**User Story:** As a platform engineer, I want the Blueprint_Planner to produce a valid blueprint even when the EVR has zero field mappings, so that programs with incomplete analysis still receive architecture context.

#### Acceptance Criteria

1. WHEN the EVR's `field_type_mappings` is empty, THE Blueprint_Planner SHALL return a structurally complete blueprint with no absent keys and no exceptions raised.
2. WHEN the EVR has no mapping for any field, THE Blueprint_Planner SHALL set every entity field type to `"String"`.
3. WHEN the EVR has no mapping for any field, THE Blueprint_Planner SHALL set `registry_enhanced` to `False` on every entity.
