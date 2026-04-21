# Requirements Document — SQL-Driven JPA Mapping

**Version:** 1.3
**Status:** Draft — Ready for Design
**Changes from v1.2:** Added Gotcha 1 (composite PK), Gotcha 3 (nullable null-guard), Gotcha 2 Option B (bulk UPDATE detection with telemetry), plus complexity-inventory telemetry and client-facing Known Limitations. `@Modifying @Query` generation remains deferred to v1.4.

## Introduction

The COBOL-to-Java conversion pipeline suffers from recurring TYPE_DRIFT compilation errors in Gate D. The root cause is that the LLM must guess repository method signatures and SQL-to-JPA mappings because the pipeline provides no authoritative answers. v1.1 and v1.2 addressed this through three coordinated changes: derive repository methods from SQL, fix INTO-clause column contamination, and inject an authoritative JPA mapping spec into the LLM prompt.

v1.3 adds three correctness fixes discovered during design review:

1. **Composite primary key detection** — Property 2's single-row-vs-multi-row classification rule fails silently when entities have composite PKs (e.g., `ORDER_ID + LINE_NUMBER`). The entity catalog currently returns one PK field per entity, so a WHERE clause referencing all composite-PK fields is incorrectly classified as multi-row and the derived method returns `List<Entity>` instead of `Optional<Entity>`.

2. **Nullable column → primitive setter NPE** — When a database column is nullable (e.g., `AVAILABLE_QTY INTEGER NULL`) and the corresponding host variable in ProgramContext has a primitive type (`int`), the naive assignment `ctx.setSqlAvailableQty(entity.getAvailableQty())` throws `NullPointerException` at runtime via auto-unboxing. The JPA mapping block needs null-guard rendering when the types disagree.

3. **Bulk UPDATE performance awareness** — UPDATE statements whose WHERE clause does not reference the primary key are semantically bulk operations. The v1.2 fetch-mutate-save pattern handles them correctly but at O(N) cost in rows affected. v1.3 detects these statements and emits structured telemetry so they can be targeted for `@Modifying @Query` generation in v1.4. v1.3 itself does not generate bulk-update queries.

Additionally, v1.3 adds a **complexity inventory** — structured telemetry for other SQL patterns (CTEs, subqueries, MERGE, composite PKs, indicator variables) that will require v1.4 work. This inventory is produced alongside the regular conversion output so that v1.4 scope can be driven by observed patterns rather than imagined ones.

## Scope Boundaries

The following remain **out of scope** for v1.3 and are deferred to v1.4 or later:

- **SQL-to-JPQL translator** for `@Modifying @Query` generation on bulk UPDATE statements. v1.3 detects bulk UPDATEs and records telemetry; v1.4 will address translation.
- **Composite PK repository parameter** (`@IdClass` / `@EmbeddedId`). v1.3 handles composite-PK detection in the SQL-derivation path (so `findBy` methods correctly return `Optional`), but the repository's `JpaRepository<Entity, PkType>` parameter remains scalar. `findById` on composite-PK entities is not supported in v1.3.
- **Indicator variable semantics** (`INTO :VAR :VAR-IND`). v1.3's null-guard renders a default value for null; v1.4 will preserve indicator-variable behavior.
- **CTE, MERGE, FETCH FIRST, subquery, DB2-function translation**. v1.3 telemeters these patterns; v1.4 will address them.
- **DTO projections** for partial-column SELECTs.
- **Native queries** via `@Query(nativeQuery = true)`.

## Glossary

Terms from v1.2 are unchanged. New terms for v1.3:

- **Composite_Primary_Key**: A primary key consisting of two or more fields. In the entity catalog, exposed as `primary_key_fields: List[str]` with more than one entry.
- **Primary_Key_Fields**: The ordered list of field names comprising an entity's primary key. Single-field PKs have a one-element list; composite PKs have two or more.
- **Bulk_Update**: An UPDATE statement whose WHERE clause does not reference the entity's `primary_key_fields` set (or the set is empty/missing). Semantically operates on a set of rows rather than one.
- **Targeted_Update**: An UPDATE statement whose WHERE clause is a superset of the entity's `primary_key_fields` set. Semantically operates on exactly one row; fetch-mutate-save is safe.
- **Nullable_Column**: A database column declared with `NULL` nullability in the DDL. Exposed in the entity catalog via the field's `nullable` attribute.
- **Null_Guard**: A ternary expression `expr != null ? expr : default` rendered in the JPA mapping block when assigning a nullable entity field to a primitive host variable setter.
- **Complexity_Inventory**: A structured telemetry artifact (`bulk_updates.jsonl` and `complexity_inventory.jsonl`) produced during conversion, listing SQL patterns that require v1.4 or later work. First-class conversion output.

## Requirements

### Requirement 1: Derive Spring Data JPA Query Methods from SQL WHERE Clauses

*Inherited from v1.2 unchanged, with R1.3 scoped to targeted updates only (bulk updates now follow R1.10).*

#### Acceptance Criteria

1. WHEN the SQL_Analyzer encounters a SELECT statement with a WHERE clause referencing one or more columns on a matched entity table, THE SQL_Analyzer SHALL generate a `findBy` method with parameter names and types derived from the WHERE column names and the entity field catalog.
2. WHEN the SQL_Analyzer encounters a DELETE statement with a WHERE clause, THE SQL_Analyzer SHALL generate a `deleteBy` method with parameter names and types derived from the WHERE column names.
3. WHEN the SQL_Analyzer encounters a **targeted UPDATE** statement (see R1.10 for classification), THE SQL_Analyzer SHALL generate a `findBy` method derived from the UPDATE's WHERE columns to support the fetch-mutate-save pattern. THE SQL_Analyzer SHALL NOT generate an `@Modifying` method for any UPDATE in v1.3.
4. WHEN a WHERE clause contains multiple columns joined by AND, THE SQL_Analyzer SHALL generate a single method with all columns as parameters using Spring Data JPA `And` keyword composition.
5. WHEN a WHERE clause column name cannot be mapped to an entity field, THE SQL_Analyzer SHALL log a warning and exclude that column. IF all columns are unmappable, THE SQL_Analyzer SHALL skip the method and log a second warning.
6. THE SQL_Analyzer SHALL set the return type of derived `findBy` methods according to the following rule (updated for composite PKs — see R1a):
   - IF the SQL statement uses `SELECT ... INTO :host-var` → `Optional<Entity>`.
   - ELSE IF the normalized set of WHERE column names is a **superset of** the entity's `primary_key_fields` set → `Optional<Entity>`.
   - ELSE → `List<Entity>`.
7. THE Repository_Generator SHALL include all SQL-derived methods in the generated repository interface.
8. THE Service_Generator SHALL pass the SQL-derived repository methods to the Prompt_Builder context.
9. WHEN a SELECT contains `FOR UPDATE` or `FOR UPDATE OF`, THE SQL_Analyzer SHALL mark the derived method `is_locked: True`. THE Repository_Generator SHALL emit `@Lock(LockModeType.PESSIMISTIC_WRITE)`. THE JPA_Mapping_Spec SHALL include a `**Locking**:` line.
10. WHEN the SQL_Analyzer encounters an UPDATE statement, it SHALL classify the statement as either a **targeted update** or a **bulk update** using the same set-superset rule as R1.6:
    - IF the normalized set of WHERE column names is a superset of the entity's `primary_key_fields` → **targeted update**; generate `findBy` per R1.3 for fetch-mutate-save.
    - ELSE → **bulk update**; emit telemetry per R9 and still generate `findBy` as fallback (v1.3 has no bulk-UPDATE code path — the fallback keeps the conversion successful at O(N) cost).

### Requirement 1a: Primary Key Detection Supports Composite Keys

**User Story:** As a conversion pipeline operator, I want the entity field catalog to correctly expose composite primary keys so that SQL-derived `findBy` methods on composite-PK entities return `Optional<Entity>` rather than `List<Entity>`.

#### Acceptance Criteria

1. THE entity field catalog SHALL expose, per entity, a `primary_key_fields` attribute as an ordered list of field names (Java camelCase) comprising the full primary key. Scalar-PK entities SHALL have a one-element list. Composite-PK entities SHALL have two or more elements in declaration order. Entities without any detectable PK SHALL have an empty list.
2. THE EntityGenerator SHALL detect PK fields using: (a) fields matching the `is_primary_key_field` config pattern, (b) fields explicitly marked `is_primary_key: True` in the domain class definition, and (c) as a degenerate fallback for entities with no detected PK, the first field in declaration order. The fallback SHALL log a warning.
3. THE `_is_single_row_query` helper SHALL compare the normalized set of WHERE column names (converted to Java field-name camelCase) against the entity's `primary_key_fields` set. IF the WHERE set is a superset of the PK set, the query SHALL be classified as single-row.
4. THE `_is_single_row_query` helper SHALL raise `ValueError` when invoked with a None or missing `primary_key_fields` attribute. Callers SHALL NOT invoke the helper for entities whose PK attribute is None; per R6.3 they SHALL skip method derivation in that case.
5. THE RepositoryGenerator's `_determine_pk_type` function SHALL continue to return a scalar type (e.g., `Long`) for v1.3, even for composite-PK entities. This is a known limitation — the `JpaRepository<Entity, PkType>` parameter on composite-PK repositories will be incorrect until v1.4 adds `@IdClass` / `@EmbeddedId` generation. v1.3 SHALL log a WARNING when generating the interface for a composite-PK entity, identifying the entity and listing the composite PK fields.

### Requirement 1a.5: Warning for Unresolved Entity Tables (from v1.2)

*Unchanged from v1.2 R1a.*

### Requirement 2: Strip INTO Clause Before Column Extraction

*Unchanged from v1.2.*

### Requirement 3: Propagate sqlglot Metadata to Paragraph IR

*Unchanged from v1.2.*

### Requirement 4: Generate Authoritative JPA Mapping Spec in LLM Prompt

*Inherited from v1.2; R4.3 updated for nullable null-guard and R4.11 added for composite-PK documentation in the block.*

#### Acceptance Criteria

1. WHEN the Prompt_Builder formats a paragraph containing SQL statements, THE Prompt_Builder SHALL generate a `SQL → JPA MAPPING` block for each SQL statement including the target entity name, the repository variable name, the exact method signature, the empty-result handling pattern, and the column-to-host-variable assignment mapping.
2. THE JPA_Mapping_Spec SHALL use SQL-derived methods when available; IF no derived method exists, THEN THE Prompt_Builder SHALL fall back to the closest standard CRUD method.
3. WHEN a SELECT projects columns into host variables, THE JPA_Mapping_Spec SHALL render each projected-column-to-host-variable assignment using one of two forms:
   - **Direct form** (entity field type is compatible with host var setter type, OR entity field is not nullable):
     `ctx.set<HostVar>(entity.get<Column>());`
   - **Null-guarded form** (entity field is nullable AND host var setter accepts a primitive, AND the primitive cannot accept null via auto-unbox):
     `ctx.set<HostVar>(entity.get<Column>() != null ? entity.get<Column>() : <default>);`
   
   The default values SHALL be: `int` → `0`, `long` → `0L`, `double` → `0.0`, `boolean` → `false`. No other primitives are expected for host variables in COBOL contexts.
4. SQLCODE handling (unchanged from v1.2):
   - SELECT returning `Optional<Entity>` → `ctx.setSqlcode(100)` / `ctx.setSqlcode(0)` pattern.
   - SELECT returning `List<Entity>` outside a cursor loop → no SQLCODE manipulation.
   - SELECT inside a cursor FETCH loop → defer to existing cursor-handling path.
   - Canonical method name: `setSqlcode` (lowercase `c`).
5. UPDATE renders fetch-mutate-save (unchanged from v1.2). This applies to both targeted and bulk updates in v1.3.
6. INSERT renders construct-save (unchanged from v1.2).
7. THE Prompt_Builder SHALL render the block between GROUND TRUTH and REPOSITORIES sections.
8. WHEN no SQL statements are present, THE Prompt_Builder SHALL omit the block.
9. THE JPA_Mapping_Spec SHALL include the original SQL text as a comment.
10. `FOR UPDATE` → `**Locking**:` line (unchanged from v1.2).
11. WHEN the entity has a composite primary key, THE JPA_Mapping_Spec SHALL include a `**PK basis**:` line documenting why the return type was chosen:
    - `**PK basis**: Single-field primary key ({field_name}). Return type is Optional.`
    - `**PK basis**: Composite primary key ({field_list}). WHERE clause is a superset; return type is Optional.`
    - `**PK basis**: WHERE clause does not match primary key. Return type is List.`
    
    This documentation line helps operators debug unexpected return-type choices and makes the composite-PK logic visible in the prompt.
12. WHEN the JPA_Mapping_Spec renders a bulk UPDATE (per R1.10), the block SHALL include a `**Performance note**:` line:
    `**Performance note**: This UPDATE operates on a set of rows (WHERE does not reference primary key). v1.3 uses fetch-mutate-save which is O(N) in rows affected. Flagged for v1.4 bulk-update optimization.`

### Requirement 5: End-to-End Consistency Between Repository Interface and Prompt

*Unchanged from v1.2.*

### Requirement 6: Backward Compatibility and Graceful Degradation

*Inherited from v1.2 unchanged. R6.3 (skip on empty catalog) remains.*

### Requirement 7 (NFR): Determinism and Idempotency

*Unchanged from v1.2.*

### Requirement 8 (Regression Test): ORDINV checkInventory End-to-End

*Unchanged from v1.2.*

### Requirement 9: Complexity Inventory Telemetry (new)

**User Story:** As a conversion pipeline operator, I want the pipeline to produce structured telemetry about SQL patterns that require v1.4 work, so that v1.4 scope can be driven by observed patterns in real conversions (including client code) rather than imagined patterns in the test corpus.

#### Acceptance Criteria

1. THE SQL_Analyzer SHALL detect and emit telemetry for the following patterns during conversion:
   - **Bulk UPDATE** (per R1.10 classification)
   - **SQL containing CTEs** (regex detection of `WITH\s+\w+\s+AS\s*\(`)
   - **SQL containing subqueries** (sqlglot-detected or regex fallback matching `\(\s*SELECT\s+`)
   - **MERGE statements** (regex detection of `^\s*MERGE\s+`)
   - **FETCH FIRST clauses** (regex detection of `FETCH\s+FIRST\s+`)
   - **WHERE CURRENT OF cursor updates** (regex detection of `WHERE\s+CURRENT\s+OF`)
   - **DB2-specific functions**: `VALUE(`, `DAYS(`, `TIMESTAMP_FORMAT(`, `DECIMAL(` (when followed by `,` indicating multi-arg form)
   - **Composite primary key entities** (detected from `primary_key_fields` length > 1)
   - **Host variables with indicator variables** (regex detection of `:VAR\s+:VAR-IND` pattern in INTO clause)
2. THE SQL_Analyzer SHALL emit telemetry as structured JSON records, one per detected pattern per occurrence, written to `{output_dir}/complexity_inventory.jsonl` (one record per line). Bulk UPDATE records SHALL also be written to `{output_dir}/bulk_updates.jsonl` (subset duplication for operational convenience).
3. Each telemetry record SHALL contain at minimum:
   ```json
   {
     "pattern": "bulk_update" | "cte" | "subquery" | "merge" | "fetch_first" | "where_current_of" | "db2_function" | "composite_pk" | "indicator_var",
     "program": "<program_name>",
     "paragraph": "<paragraph_name or null>",
     "line": <line_number or null>,
     "entity": "<entity_name or null>",
     "table": "<table_name or null>",
     "sql_text": "<original SQL text, truncated to 500 chars>",
     "context": { /* pattern-specific fields */ },
     "severity": "performance_hotspot" | "partial_support" | "no_support",
     "deferred_to": "v1.4"
   }
   ```
4. THE conversion pipeline SHALL succeed even when telemetry patterns are detected. Telemetry is observational only — it does NOT block conversion. All patterns in R9.1 have fallback code paths in v1.3 (fetch-mutate-save, scalar PK type, default-value null guard, raw-SQL fallback in GROUND TRUTH).
5. WHEN the conversion run completes, THE pipeline SHALL emit a summary line to the main log: `Complexity inventory: {bulk_update_count} bulk UPDATEs, {total_patterns} total patterns telemetered. See complexity_inventory.jsonl for details.`
6. THE telemetry output SHALL be deterministic — identical input produces identical telemetry records in identical order. Ordering SHALL be by (program_name, line_number, pattern) alphabetically.

### Requirement 10 (Client-Facing): Known Limitations Section

**User Story:** As a client integrator receiving the conversion platform, I want an explicit list of v1.3 limitations so that I can plan around them and know what v1.4 will address.

#### Acceptance Criteria

1. THE v1.3 release documentation SHALL include a "Known Limitations" section listing:
   - **Bulk UPDATE performance**: UPDATEs with non-PK WHERE clauses convert via fetch-mutate-save, which has O(N) performance in rows affected. Planned for v1.4 optimization. Patterns are telemetered per R9.
   - **Composite primary keys**: SQL-derived `findBy` methods return correct types, but `JpaRepository<Entity, PkType>` parameter remains scalar, and `findById` on composite-PK entities is not supported. Planned for v1.4 via `@IdClass` / `@EmbeddedId` generation.
   - **Nullable columns**: Null-guard uses explicit default (0 for numeric, false for boolean). Indicator-variable semantics not preserved. Planned for v1.4.
   - **CTEs, subqueries, MERGE, FETCH FIRST, WHERE CURRENT OF**: Detected and telemetered in v1.3 but not transformed. Fall back to raw SQL in the GROUND TRUTH section of the prompt, where the LLM attempts direct translation with variable success. Planned for v1.4 (translator scope to be determined by v1.3 telemetry).
   - **DB2-specific functions** (`VALUE`, `DAYS`, `TIMESTAMP_FORMAT`, multi-arg `DECIMAL`): Detected and telemetered. LLM attempts translation from the raw SQL in GROUND TRUTH. Planned for v1.4 with explicit function mapping library.
2. THE "Known Limitations" section SHALL be included verbatim in any client-facing documentation, README, or release notes for v1.3. It SHALL NOT be hidden in internal docs only.
3. THE "Known Limitations" section SHALL be revised for v1.4 based on actual telemetry data collected from v1.3 deployments, with resolved items moved to a "Resolved in v1.4" section and any newly discovered limitations added.

### Requirement 11 (NFR): v1.4 Scoping Is Data-Driven

**User Story:** As a platform maintainer, I want v1.4 scope to be determined by real-world telemetry data rather than imagined client patterns, so that v1.4 delivers value for the patterns that actually occur.

#### Acceptance Criteria

1. THE v1.4 scope decision SHALL NOT begin until at least 3 independent conversions (client or internal realistic corpus) have produced `complexity_inventory.jsonl` output under v1.3.
2. v1.4 scope SHALL include a pattern-frequency analysis of the collected inventory JSONL files, ranking patterns by occurrence count and affected-program count.
3. v1.4 implementation priority SHALL follow the ranking: the most-frequent pattern with highest conversion-blocking impact receives the first implementation slot.
4. IF telemetry reveals patterns not listed in R9.1, those patterns SHALL be added to the inventory in a v1.3 patch release before v1.4 scope is finalized.

## Acceptance Criteria — Aggregate

v1.3 is considered complete when:

- All v1.2 acceptance criteria pass (existing regression tests hold)
- R1a test suite passes: composite-PK entities correctly classify WHERE clauses as superset matches; `_is_single_row_query` raises on missing PK attribute; warning logged for composite-PK repository PK-type limitation
- R4.3 null-guard tests pass: nullable field + primitive setter renders ternary guard with correct default; nullable field + wrapper setter renders direct form; non-nullable field renders direct form
- R4.11 PK-basis line renders correctly for all three cases (single scalar PK, composite PK with superset WHERE, non-PK WHERE)
- R9 telemetry emission tests pass: all 9 patterns detected, JSONL records schema-conformant, deterministic ordering, no conversion blocking
- R10 client-facing doc exists in the release, matches the specified content
- R11 gate holds: no v1.4 scope work begins before 3 complexity inventories are collected
- ORDINV regression test (R8) still passes with v1.3 changes

## Revision History

### v1.3 (this document) — Gotcha fixes + telemetry + client-facing additions

- **R1.3 scoped to targeted updates**: bulk UPDATEs now routed through R1.10; still produce `findBy` as fallback (no v1.3 code-path change for conversion success)
- **R1.6 updated for composite PK**: rule now uses set-superset comparison against `primary_key_fields`
- **R1.10 added**: UPDATE bulk-vs-targeted classification rule
- **R1a added (new requirement)**: primary key detection supports composite keys; R1a.5 documents scalar-type limitation with warning
- **R4.3 rewritten**: nullable column → primitive setter now renders null-guard with explicit default
- **R4.11 added**: `**PK basis**:` line in JPA mapping block documents return-type reasoning
- **R4.12 added**: `**Performance note**:` line for bulk UPDATEs
- **R9 added (new requirement)**: complexity inventory telemetry for bulk UPDATEs, CTEs, subqueries, MERGE, FETCH FIRST, WHERE CURRENT OF, DB2 functions, composite PKs, indicator variables — as structured JSONL output
- **R10 added (new requirement)**: Known Limitations section for client-facing release documentation
- **R11 added (new NFR)**: v1.4 scope is data-driven; requires at least 3 real conversions of telemetry before scope decisions
- **Scope Boundaries expanded**: explicitly defers SQL-to-JPQL translator, composite-PK repository parameter, indicator variable semantics, CTE/MERGE/FETCH FIRST translation, DB2 function translation to v1.4
- **Glossary added**: Composite_Primary_Key, Primary_Key_Fields, Bulk_Update, Targeted_Update, Nullable_Column, Null_Guard, Complexity_Inventory