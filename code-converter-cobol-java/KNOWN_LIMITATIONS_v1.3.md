# Known Limitations — v1.3

This document lists limitations of the COBOL-to-Java conversion pipeline in v1.3. Each item includes the current behavior, its impact, and the planned resolution timeline.

## 1. Bulk UPDATE Performance

**Current behavior:** UPDATE statements whose WHERE clause does not reference the entity's primary key are converted using the fetch-mutate-save pattern (`findBy` + loop + `save`). This is functionally correct but has O(N) performance in the number of rows affected.

**Impact:** Programs with high-volume bulk UPDATEs may experience degraded runtime performance compared to the original COBOL.

**Mitigation:** All bulk UPDATE occurrences are detected and recorded in `complexity_inventory.jsonl` and `bulk_updates.jsonl` during conversion. Review these files to identify hotspots.

**Planned resolution:** v1.4 will introduce `@Modifying @Query` generation with SQL-to-JPQL translation for bulk UPDATE statements, reducing the operation to a single database round-trip.

## 2. Composite Primary Keys

**Current behavior:** SQL-derived `findBy` methods correctly return `Optional<Entity>` when the WHERE clause covers all composite PK columns. However, the `JpaRepository<Entity, PkType>` type parameter remains a scalar type (e.g., `Long`), and `findById` on composite-PK entities is not supported.

**Impact:** Generated repository interfaces compile and work for `findBy` queries, but `findById` calls on composite-PK entities will fail at runtime. A WARNING is logged during generation identifying affected entities.

**Planned resolution:** v1.4 will generate `@IdClass` or `@EmbeddedId` classes and update the repository type parameter accordingly.

## 3. Nullable Columns

**Current behavior:** When a nullable database column maps to a primitive host-variable setter (e.g., `int`, `long`), the generated JPA mapping block includes a null-guard with an explicit default value (0 for numeric types, false for boolean). Indicator-variable semantics from the original COBOL (`INTO :VAR :VAR-IND`) are not preserved.

**Impact:** The null-guard prevents `NullPointerException` from auto-unboxing, but the default value may differ from the original COBOL indicator-variable behavior where the program could distinguish between "value is null" and "value is zero."

**Planned resolution:** v1.4 will preserve indicator-variable semantics by generating a separate boolean flag or using wrapper types where appropriate.

## 4. CTEs, Subqueries, MERGE, FETCH FIRST, WHERE CURRENT OF

**Current behavior:** These SQL patterns are detected and recorded in `complexity_inventory.jsonl` during conversion but are not transformed into JPA equivalents. The original SQL is included in the GROUND TRUTH section of the LLM prompt, where the LLM attempts direct translation with variable success.

**Impact:** Conversion succeeds (no blocking errors), but the LLM-generated Java code for these patterns may require manual review and correction.

**Planned resolution:** v1.4 will address these patterns based on frequency data collected from v1.3 telemetry. The scope and priority will be determined by the pattern-frequency analysis of `complexity_inventory.jsonl` files from real conversions.

## 5. DB2-Specific Functions

**Current behavior:** DB2 functions (`VALUE`, `DAYS`, `TIMESTAMP_FORMAT`, multi-argument `DECIMAL`) are detected and recorded in telemetry. The LLM attempts translation from the raw SQL in the GROUND TRUTH section.

**Impact:** LLM translations of DB2 functions may be incorrect or incomplete. Manual review is recommended for programs using these functions.

**Planned resolution:** v1.4 will include an explicit function-mapping library that translates DB2 functions to their Java/JPA equivalents deterministically.

---

*This document should be included in any client-facing release notes or documentation for v1.3. Items resolved in v1.4 will be moved to a "Resolved in v1.4" section.*
