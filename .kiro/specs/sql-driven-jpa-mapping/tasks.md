# Implementation Plan: SQL-Driven JPA Mapping (v1.3)

## Overview

Implement three correctness fixes (composite PK detection, nullable null-guard, bulk UPDATE classification), complexity-inventory telemetry, and client-facing Known Limitations documentation. Changes are ordered by dependency: standalone fixes first, then metadata extraction, then consumers (repository generator, prompt builder), then telemetry, then integration wiring, then tests, then documentation.

All code is Python. Key files span two packages: `Code_converter_analysis/` (analysis engine) and `code-converter-cobol-java/backend_conversion_engine/` (conversion engine). Tests go in `code-converter-cobol-java/backend_conversion_engine/tests/`.

## Tasks

- [ ] 1. Fix INTO-clause column stripping in SQLAnalyzer
  - [x] 1.1 Update `_extract_columns_from_sql_string` in `code-converter-cobol-java/backend_conversion_engine/generators/sql_analyzer.py` to strip the INTO clause (`:host-var` list) before extracting projected columns from SELECT statements
    - Ensure `INTO :VAR1, :VAR2` tokens are removed before column parsing
    - Preserve the host-variable list separately for downstream use by PromptBuilder
    - _Requirements: R2_

  - [ ]* 1.2 Write unit tests for INTO-clause stripping
    - Test SELECT with INTO clause: columns extracted without host-var contamination
    - Test SELECT without INTO clause: no change in behavior
    - Test edge cases: multiple INTO vars, hyphenated COBOL host-var names
    - _Requirements: R2_

- [ ] 2. Extend EntityGenerator for composite primary key detection
  - [x] 2.1 Add `_determine_primary_keys` method to `code-converter-cobol-java/backend_conversion_engine/generators/entity_generator.py`
    - Return ordered `list` of all PK fields (not just the first one)
    - Detection order: (a) explicit `is_primary_key: True`, (b) `config_loader.is_primary_key_field` pattern match, (c) fallback to first field with WARNING log
    - Keep existing `_determine_primary_key` as thin wrapper returning `pks[0] if pks else None`
    - _Requirements: R1a.1, R1a.2_

  - [x] 2.2 Emit `primary_key_fields` and `primary_key_columns` in entity catalog output
    - `primary_key_fields`: Java camelCase names (e.g., `["orderId", "lineNumber"]`)
    - `primary_key_columns`: DB column names (e.g., `["ORDER_ID", "LINE_NUMBER"]`)
    - Add `nullable` flag per field (derive from DDL if available, default `True`)
    - _Requirements: R1a.1, R4.3_

  - [ ]* 2.3 Write unit tests for composite PK detection
    - Test explicit `is_primary_key` metadata → multi-field list
    - Test pattern-matched PK → multi-field list
    - Test no PK detected → fallback to first field with warning
    - Test empty fields list → empty list
    - _Requirements: R1a.1, R1a.2_

- [x] 3. Checkpoint — INTO fix and entity catalog changes
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 4. Extend sqlglot enricher and IR enricher for metadata propagation
  - [x] 4.1 Add `where_columns` extraction to `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/core/sql_glot_enricher.py`
    - Extract individual column names from WHERE clause AST nodes in `_extract_select`, `_extract_update`, `_extract_delete`
    - Add `where_columns: List[str]` to the returned metadata dict
    - Handle compound WHERE (AND/OR) by collecting all column references
    - _Requirements: R3, R1.1_

  - [x] 4.2 Merge `where_columns` into paragraph IR in `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/core/ir_enricher.py`
    - In `_enrich_statements`, propagate `where_columns` from sqlglot metadata into each SQL statement's `parsed_sql` dict
    - Preserve existing fallback: if sqlglot is unavailable, `where_columns` remains absent and SQLAnalyzer uses regex extraction
    - _Requirements: R3_

  - [ ]* 4.3 Write unit tests for sqlglot WHERE column extraction
    - Test simple `WHERE COL1 = :VAR` → `["COL1"]`
    - Test compound `WHERE COL1 = :VAR AND COL2 > :VAR2` → `["COL1", "COL2"]`
    - Test WHERE with table alias `WHERE t.COL1 = :VAR` → `["COL1"]`
    - Test no WHERE clause → empty list
    - _Requirements: R3_

- [ ] 5. Implement table-to-entity resolution and method derivation in SQLAnalyzer
  - [x] 5.1 Add `_resolve_table_to_entity` to `code-converter-cobol-java/backend_conversion_engine/generators/sql_analyzer.py`
    - Deterministic table-name-to-entity-definition resolution using the entity catalog
    - Match by `table_name` field (case-insensitive), then by `mapped_from` / `cobol_record_name` fallback
    - Return `None` with WARNING log if no match found (R1a.5 / R6.3 skip behavior)
    - _Requirements: R1.5, R1a.5, R6_

  - [x] 5.2 Update `_is_single_row_query` for composite-PK set-superset comparison
    - Replace single-field PK check with `pk_cols.issubset(where_cols)` using `primary_key_columns`
    - Retain `SELECT INTO` → `True` as first rule
    - Raise `ValueError` when `entity_def` is None or missing `primary_key_fields` (R1a.4)
    - Normalize both sides to UPPER for case-insensitive comparison
    - _Requirements: R1.6, R1a.3, R1a.4_

  - [x] 5.3 Add `_classify_update` method for bulk vs targeted UPDATE classification
    - Targeted: WHERE columns ⊇ PK columns → generate `findBy` for fetch-mutate-save
    - Bulk: WHERE columns ⊅ PK columns → still generate `findBy` as fallback, emit telemetry
    - Return `'targeted'` or `'bulk'` string
    - _Requirements: R1.10_

  - [x] 5.4 Update `extract_repository_methods` to use new resolution and classification
    - Call `_resolve_table_to_entity` for each SQL statement
    - Skip method derivation when entity catalog is empty or entity not found (R6.3)
    - For UPDATE statements, call `_classify_update` and store classification on the method dict
    - For SELECT/DELETE, call existing `_generate_find_method` / `_generate_delete_method`
    - Add `is_locked: True` when `FOR UPDATE` detected (R1.9)
    - Deduplicate methods by signature; sort alphabetically (R7)
    - _Requirements: R1.1, R1.2, R1.3, R1.4, R1.7, R1.9, R1.10, R6, R7_

  - [ ]* 5.5 Write property test for composite PK superset matching (Property 18)
    - **Property 18: Composite PK superset matching**
    - Generate random PK column sets and WHERE column sets; assert single-row verdict iff WHERE ⊇ PK
    - **Validates: Requirements R1.6, R1.10, R1a.3**

  - [ ]* 5.6 Write property test for PK attribute enforcement (Property 19)
    - **Property 19: PK attribute enforcement**
    - Generate random entity_def dicts with/without `primary_key_fields`; assert ValueError when missing
    - **Validates: Requirement R1a.4**

- [x] 6. Checkpoint — SQL analysis core logic
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 7. Update RepositoryGenerator for SQL-derived methods and composite-PK warning
  - [x] 7.1 Update `_determine_pk_type` in `code-converter-cobol-java/backend_conversion_engine/generators/repository_generator.py` to log WARNING for composite-PK entities
    - Check `len(primary_key_fields) >= 2` → log warning with entity name, PK field list, v1.4 tracking note
    - Continue returning scalar type (existing behavior preserved)
    - _Requirements: R1a.5_

  - [x] 7.2 Add SQL-derived method inclusion in `_generate_repository`
    - Accept `sql_derived_methods` dict from ServiceGenerator
    - Include derived `findBy` / `deleteBy` methods in the repository interface template context
    - Add `@Lock(LockModeType.PESSIMISTIC_WRITE)` annotation for methods with `is_locked: True`
    - Import `jakarta.persistence.LockModeType` and `org.springframework.data.jpa.repository.Lock` when needed
    - _Requirements: R1.7, R1.9_

  - [x] 7.3 Update `repository.java.j2` template to render SQL-derived methods
    - Add loop over `sql_derived_methods` list in `code-converter-cobol-java/backend_conversion_engine/templates/repository/repository.java.j2`
    - Render method signature with return type (`Optional<Entity>` or `List<Entity>`), method name, and parameters
    - Conditionally render `@Lock` annotation
    - _Requirements: R1.7, R1.9, R5_

  - [ ]* 7.4 Write property test for composite-PK warning (Property 24)
    - **Property 24: Composite-PK warning is logged for repository generation**
    - Generate entities with PK field counts 0, 1, 2, 3+; assert WARNING emitted exactly once per composite-PK entity
    - **Validates: Requirement R1a.5**

- [ ] 8. Implement null-guard and JPA mapping block enhancements in PromptBuilder
  - [x] 8.1 Add `_render_assignment` method to `code-converter-cobol-java/backend_conversion_engine/utils/prompt_builder.py`
    - Implement null-guard decision tree: nullable field + primitive setter → ternary with default; otherwise → direct form
    - Define `_PRIMITIVE_DEFAULTS` dict: `int→0`, `long→0L`, `double→0.0`, `float→0.0f`, `boolean→false`, `short→(short) 0`, `byte→(byte) 0`
    - Add helpers: `_column_to_field_name`, `_host_var_to_field_name`, `_pascal`
    - _Requirements: R4.3_

  - [x] 8.2 Add `_render_pk_basis` method
    - Four cases: INTO-clause, single-field PK, composite-PK superset, non-PK WHERE
    - Returns formatted `**PK basis**:` line string
    - _Requirements: R4.11_

  - [x] 8.3 Add `_render_performance_note` method
    - Emit `**Performance note**:` line only for bulk UPDATEs; empty string for targeted/non-UPDATE
    - _Requirements: R4.12_

  - [x] 8.4 Add `_build_jpa_mapping_section` method to PromptBuilder
    - Iterate SQL statements in source order; for each: resolve entity, find method, render signature
    - Call `_render_pk_basis` after method signature line
    - Call `_render_performance_note` for UPDATE statements
    - Call `_render_assignment` for each projected-column-to-host-variable pair in SELECT
    - Render `**Locking**:` line for `FOR UPDATE` methods
    - Include original SQL as comment
    - Render SQLCODE handling for `Optional<Entity>` SELECTs
    - Render fetch-mutate-save for UPDATEs, construct-save for INSERTs
    - _Requirements: R4.1, R4.2, R4.3, R4.4, R4.5, R4.6, R4.9, R4.10, R4.11, R4.12_

  - [x] 8.5 Wire `_build_jpa_mapping_section` into `build_prompt` between GROUND TRUTH and REPOSITORIES sections
    - Call only when SQL statements are present (R4.8: omit block when no SQL)
    - Pass entity catalog, host-var registry, sql_derived_methods, and update classifications
    - _Requirements: R4.7, R4.8, R5_

  - [ ]* 8.6 Write property test for null-guard rendering (Property 20)
    - **Property 20: Null-guard rendering correctness**
    - Generate random (nullable, setter_type) combinations; assert ternary guard iff nullable AND primitive
    - **Validates: Requirement R4.3**

  - [ ]* 8.7 Write property test for PK basis line (Property 21)
    - **Property 21: PK basis line rendered for all SELECTs**
    - Generate random SELECT statements with varying INTO, PK types, WHERE columns; assert exactly one PK basis line per SELECT matching one of four patterns
    - **Validates: Requirement R4.11**

  - [ ]* 8.8 Write property test for performance note (Property 22)
    - **Property 22: Performance note appears exactly for bulk UPDATEs**
    - Generate random UPDATE statements with varying PK overlap; assert note iff bulk
    - **Validates: Requirement R4.12**

- [x] 9. Checkpoint — Repository and prompt builder changes
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 10. Implement ComplexityInventory telemetry emitter
  - [x] 10.1 Create `code-converter-cobol-java/backend_conversion_engine/generators/complexity_inventory.py`
    - Implement `PatternEvent` frozen dataclass with fields: pattern, program, paragraph, line, entity, table, sql_text (truncated 500 chars), context, severity, deferred_to
    - Implement `ComplexityInventory` class with `record()` and `write()` methods
    - `write()`: deduplicate by `(program, paragraph, line, pattern, sql_text)` using full sql_text (not prefix), sort by `(program, line or -1, pattern)`, write to `complexity_inventory.jsonl` and `bulk_updates.jsonl`
    - Validate pattern names against `_PATTERNS` set; raise `ValueError` on unknown
    - _Requirements: R9.2, R9.3, R9.6_

  - [x] 10.2 Add pattern detectors to SQLAnalyzer
    - Add `_detect_patterns` method with regex detectors for: CTE, MERGE, FETCH FIRST, WHERE CURRENT OF, indicator variables
    - Add DB2 function detection: `VALUE(`, `DAYS(`, `TIMESTAMP_FORMAT(`, multi-arg `DECIMAL(`
    - Add subquery detection (prefer sqlglot, fall back to regex `\(\s*SELECT\s+`)
    - Add `_maybe_record_composite_pk` for once-per-entity composite PK telemetry
    - Call `_detect_patterns` from `extract_repository_methods` for each SQL statement
    - Emit bulk_update events from `_classify_update` caller
    - _Requirements: R9.1, R9.4_

  - [ ]* 10.3 Write property test for inventory determinism (Property 23)
    - **Property 23: Complexity inventory is deterministic and deduplicated**
    - Generate random event sequences; call `write()` twice on separate instances with same events; assert byte-identical output
    - **Validates: Requirements R9.6, R9.2**

  - [ ]* 10.4 Write unit tests for pattern detectors
    - Test each of the 9 pattern detectors with positive and negative SQL examples
    - Test deduplication: duplicate events collapsed to one record
    - Test long-prefix-collision: two events sharing first 200 chars but differing later → both retained
    - Test empty event list → empty files created (not missing)
    - Test unknown pattern → ValueError
    - _Requirements: R9.1, R9.2, R9.3_

- [ ] 11. Wire ComplexityInventory into ServiceGenerator orchestration
  - [x] 11.1 Update `code-converter-cobol-java/backend_conversion_engine/generators/service_generator.py`
    - Instantiate `ComplexityInventory(output_dir=self.output_dir)` once per conversion run
    - Pass inventory instance to SQLAnalyzer via `self.sql_analyzer.complexity_inventory = inventory`
    - Pass entity catalog and host-var registry through to PromptBuilder's `_build_jpa_mapping_section`
    - After all per-program processing, call `inventory.write()` and log summary line
    - _Requirements: R1.8, R5, R9.5_

  - [x] 11.2 Ensure end-to-end data flow: entity catalog → SQLAnalyzer → RepositoryGenerator + PromptBuilder
    - Confirm `primary_key_fields`, `primary_key_columns`, and `nullable` attributes flow from entity catalog through to all consumers
    - Confirm `sql_derived_methods` dict is frozen after SQLAnalyzer produces it and shared read-only with RepositoryGenerator and PromptBuilder
    - Confirm update classification (`targeted`/`bulk`) is available to PromptBuilder for performance note rendering
    - _Requirements: R5, R7_

- [x] 12. Checkpoint — Full pipeline wiring
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 13. ORDINV regression test and integration tests
  - [ ]* 13.1 Verify existing ORDINV `checkInventory` regression test still passes
    - Run existing test suite; confirm no regressions from v1.3 changes
    - The JPA mapping block now includes `**PK basis**:` line and null-guarded `AVAILABLE_QTY` assignment if nullable in DDL
    - Update golden files if the new PK basis / null-guard lines cause expected diff
    - _Requirements: R8_

  - [ ]* 13.2 Create synthetic composite-PK + nullable + bulk-UPDATE integration test
    - Create test fixture with `OrderLineItem` entity (composite PK: `ORDER_ID + LINE_NUMBER`), nullable `NOTE_TEXT` column, and bulk UPDATE on `ORDER_DATE`
    - Assert: `findByOrderIdAndLineNumber` returns `Optional<OrderLineItem>`, composite-PK WARNING logged
    - Assert: prompt contains `**PK basis**: Composite primary key` line, null-guarded `NOTE_TEXT` assignment, `**Performance note**:` for bulk UPDATE
    - Assert: `complexity_inventory.jsonl` contains `composite_pk` and `bulk_update` records
    - Golden file comparison for repository interface and prompt text
    - _Requirements: R1a, R4.3, R4.11, R4.12, R8, R9_

  - [ ]* 13.3 Write end-to-end determinism test
    - Run conversion twice with identical input; assert byte-identical `complexity_inventory.jsonl` and `bulk_updates.jsonl`
    - Assert repository methods are in alphabetical order across both runs
    - _Requirements: R7, R9.6_

- [ ] 14. Create Known Limitations documentation
  - [x] 14.1 Create `code-converter-cobol-java/KNOWN_LIMITATIONS_v1.3.md` with client-facing content
    - Bulk UPDATE performance: O(N) fetch-mutate-save, telemetered, v1.4 optimization planned
    - Composite primary keys: correct `findBy` types but scalar `JpaRepository<Entity, PkType>`, no `findById` support, v1.4 `@IdClass`/`@EmbeddedId`
    - Nullable columns: null-guard with explicit defaults, indicator-variable semantics not preserved, v1.4
    - CTEs, subqueries, MERGE, FETCH FIRST, WHERE CURRENT OF: detected and telemetered, fall back to raw SQL in GROUND TRUTH
    - DB2-specific functions: detected and telemetered, LLM attempts translation from raw SQL
    - _Requirements: R10.1, R10.2_

- [x] 15. Final checkpoint — Full test suite and documentation
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation after each logical group
- Property tests validate universal correctness properties from the design document (Properties 18–24)
- Unit tests validate specific examples and edge cases
- The `ComplexityInventory` is observational only — telemetry never blocks conversion (R9.4)
- R11 (data-driven v1.4 scoping) is an NFR gate, not a code task — it requires 3 real conversions before v1.4 scope decisions
