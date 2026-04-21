# Requirements Document: Authoritative Type Resolution

**Version:** 1.2
**Status:** Reviewed and Updated
**Changelog from v1.1:**
- Fix Issue 1 (Critical): Req 9 AC 2 — Corrected fallback rounding mode from `HALF_UP`
  to `DOWN` (truncation). IBM Enterprise COBOL default arithmetic without the `ROUNDED`
  phrase is truncation, not rounding. `HALF_UP` default causes penny-level errors in
  financial calculations that accumulate into reconciliation failures.
- Fix Issue 2 (Critical): Req 10 AC 4–5 — Added setter generation (`set<InterpretationName>()`)
  for the REDEFINES write-back path. Getter-only pattern leaves no valid write path;
  Gate B LLM would generate setters that do not exist, causing Gate C failures.
- Fix Issue 3 (Critical): Req 8 AC 2a — Added EVR circuit breaker for fields with
  `resolution_confidence == 0.0` (circular REDEFINES). Without this, the EVR's
  re-derivation path traverses the same circular chain the IREnricher already failed on,
  causing infinite recursion and ThreadPoolExecutor worker crash. Safe fallback: `byte[]`.
- Fix Minor: Req 13 AC 1 — Added `comp2_field_count` key to `resolution_metrics.json`
  so programs with COMP-2 floating-point risk are formally tracked, not only logged.

**Changelog from v1.0 (carried forward from v1.1):**
- Fix C1 (Critical): Req 5 AC 5 — Corrected PIC S9 without V from `BigDecimal` to
  `Integer`/`Long`; added explicit S9 with V → `BigDecimal` rule (covered by AC 4)
- Fix C2 (Critical): Req 5 AC 9–13 — Added COMP/COMP-4 (binary integer), COMP-5
  (native binary), and COMP-2 (floating point) USAGE clause rules
- Fix C3 (Critical): Req 5 AC 14 + Req 7 AC 3 + Req 11 AC 4 — Added fixed
  OCCURS n TIMES coverage in IREnricher and Conversion_Engine
- Fix S1 (Significant): Req 2 AC 6 — Aligned `redefines_interpretations` minimum keys
  with Req 6 AC 2: all three keys (`interpretation_name`, `java_type`, `field_layout`)
  are required
- Fix S2a (Significant): Req 4 AC 6 — Added: `java_scale` set without `java_precision`
  raises `ValueError`
- Fix S2b (Significant): Req 4 AC 7 — Added: `java_scale > java_precision` raises
  `ValueError`
- Fix S2c (Significant): Req 4 AC 8 — Added: `rounding_mode` validated against Java
  `RoundingMode` enum values
- Fix S3 (Significant): Req 8 AC 2 — Specified that EVR uses the re-derived type when
  re-derivation is triggered, regardless of the analysis engine's value
- Fix S4 (Significant): Req 9 AC 2 — Replaced ambiguous "involving the field" with
  target-field rounding mode rule matching COBOL COMPUTE semantics
- Fix S5 (Significant): Req 10 AC 1–2 — Replaced "union-type accessor pattern" with
  concrete wrapper-with-typed-getters Java specification
- Fix M1 (Minor): Req 4 AC 9 — Added: `occurs_max` must be >= 1 when set
- Fix M2 (Minor): Req 12 AC 2–3 — Specified version numbers: 2.0 → 2.1 and
  `MIN_SUPPORTED_VERSION = "2.1"` as a named constant
- Fix M3 (Minor): Req 13 AC 1–2 — Specified output as `metrics/resolution_metrics.json`
  with required keys
- Fix M4 (Minor): Req 6 AC 4 — Added circular REDEFINES detection and safe termination
- Fix M5 (Minor): Req 11 AC 5 — Added fallback when `occurs_depending_on` controlling
  field is absent from generated Java

---

## Introduction

The Authoritative Type Resolution feature eliminates the EVR re-derivation problem by
having the analysis engine resolve COBOL-to-Java types once, authoritatively, and store
the results in new IR schema fields. The conversion engine then reads these pre-resolved
fields directly instead of re-deriving types from PIC clauses. This is the prerequisite
for correctly handling COBOL edge cases (COMP-3, REDEFINES, OCCURS DEPENDING ON) and
provides observability into resolution strategy and confidence.

---

## Glossary

- **IR_Schema**: The shared intermediate representation library (`ir-schema`) defining
  `IRProgram`, `IRRecord`, `IRField`, and `IRFieldGroup` dataclasses consumed by both
  the Analysis_Engine and Conversion_Engine.
- **IRField**: The elementary data item dataclass in `ir-schema/ir_schema/models.py`
  representing a lowest-level COBOL field.
- **IRFieldGroup**: The group item dataclass representing a COBOL group-level field
  containing children.
- **Analysis_Engine**: The COBOL analysis engine (`Code_converter_analysis`) that parses
  COBOL source via ANTLR, builds the AST, and produces enriched IR JSON.
- **IREnricher**: The enrichment service in the Analysis_Engine (`core/ir_enricher.py`)
  that augments IR data with SQL metadata, CICS info, and authoritative type resolution.
- **Conversion_Engine**: The code generation engine (`code-converter-cobol-java`) that
  loads IR JSON and produces Java source code.
- **EVR**: Enhanced Variable Registry — the Conversion_Engine component that maps COBOL
  fields to Java types. This feature makes it a trust-but-verify consumer of
  pre-resolved types from the Analysis_Engine.
- **ManifestLoader**: The Conversion_Engine component (`core/manifest_loader.py`) that
  loads and validates IR JSON files.
- **Blueprint_Planner**: The Conversion_Engine component that plans Java class structure
  and method generation from IR data.
- **COMP_3**: COBOL USAGE COMPUTATIONAL-3 (packed decimal) — a numeric storage format
  requiring `BigDecimal` in Java with explicit precision, scale, and `HALF_UP` rounding.
- **COMP / COMP-4**: COBOL USAGE COMPUTATIONAL / COMPUTATIONAL-4 — binary integer
  storage. Maps to `Integer` (≤ 9 digits) or `Long` (> 9 digits) in Java.
- **COMP-5**: COBOL USAGE COMPUTATIONAL-5 — native binary integer (same storage
  semantics as COMP/COMP-4, platform-width). Maps to `Integer` or `Long` in Java.
- **COMP-2**: COBOL USAGE COMPUTATIONAL-2 — 64-bit floating-point storage. Maps to
  `Double` in Java. Carries a precision warning because COBOL floating-point and Java
  `double` have different rounding characteristics.
- **REDEFINES**: A COBOL clause allowing multiple data descriptions to share the same
  memory area, producing overlay interpretations.
- **OCCURS_DEPENDING_ON**: A COBOL clause for variable-length arrays where the actual
  element count is stored in a separate controlling field.
- **Fixed_OCCURS**: A COBOL `OCCURS n TIMES` clause without a DEPENDING ON phrase —
  a compile-time fixed-size array.
- **Resolution_Confidence**: A float value (0.0–1.0) indicating certainty of the type
  resolution. 1.0 = deterministic from PIC/USAGE clause; 0.7 = heuristic-based;
  0.5 = degraded (e.g., controlling field not found); 0.0 = unresolvable.
- **Resolution_Source**: A string indicating the method used to resolve the type.
  Valid values: `"pic_clause"`, `"usage_clause"`, `"naming_heuristic"`, `"manual"`, `""`.
- **EVR_REDERIVATION**: A WARNING-level log event emitted when the EVR falls back to
  re-deriving a type because `resolution_confidence` is below the trust threshold (0.8).
- **Target_Field**: In a COBOL COMPUTE or arithmetic statement, the field on the
  left-hand side of the assignment that receives the result. Its `rounding_mode`
  governs the arithmetic operation per COBOL ROUNDED clause semantics.

---

## Requirements

---

### Requirement 1: IR Schema Extension — Type Resolution Fields

**User Story:** As a conversion engine developer, I want each IR field to carry its
resolved Java type and resolution metadata, so that the conversion engine can consume
types directly without re-derivation.

#### Acceptance Criteria

1. THE IRField dataclass SHALL include a `java_type` attribute of type `str` with default
   value `""`.
2. THE IRField dataclass SHALL include a `java_precision` attribute of type
   `Optional[int]` with default value `None`.
3. THE IRField dataclass SHALL include a `java_scale` attribute of type `Optional[int]`
   with default value `None`.
4. THE IRField dataclass SHALL include a `rounding_mode` attribute of type `Optional[str]`
   with default value `None`.
5. THE IRField dataclass SHALL include a `resolution_source` attribute of type `str` with
   default value `""`.
6. THE IRField dataclass SHALL include a `resolution_confidence` attribute of type
   `float` with default value `0.0`.
7. WHEN an IRField is serialized via `to_dict`, THE IR_Schema SHALL include all six new
   fields in the output dictionary.
8. WHEN an IRField is deserialized via `from_dict`, THE IR_Schema SHALL populate all six
   new fields from the input dictionary, using defaults for missing keys.

---

### Requirement 2: IR Schema Extension — REDEFINES Fields

**User Story:** As a conversion engine developer, I want REDEFINES overlay information
stored in the IR, so that the Blueprint_Planner can generate a typed accessor per
interpretation at each call site.

#### Acceptance Criteria

1. THE IRField dataclass SHALL include a `redefines_target` attribute of type
   `Optional[str]` with default value `None`.
2. THE IRField dataclass SHALL include a `redefines_interpretations` attribute of type
   `List[dict]` with default value `[]`.
3. THE IRFieldGroup dataclass SHALL include a `redefines_target` attribute of type
   `Optional[str]` with default value `None`.
4. THE IRFieldGroup dataclass SHALL include a `redefines_interpretations` attribute of
   type `List[dict]` with default value `[]`.
5. WHEN a field has a `redefines` clause, THE IREnricher SHALL populate `redefines_target`
   with the name of the field being redefined.
6. WHEN a field has a `redefines` clause, THE IREnricher SHALL populate
   `redefines_interpretations` with a list of dictionaries each containing exactly the
   three required keys: `interpretation_name`, `java_type`, and `field_layout`. A
   dictionary missing any of these three keys is invalid and SHALL cause a
   `ValueError` during IR schema validation.
   _(Fix S1: `field_layout` is required, not optional — aligned with Req 6 AC 2)_

---

### Requirement 3: IR Schema Extension — OCCURS Fields

**User Story:** As a conversion engine developer, I want both variable-length and
fixed-length array metadata stored in the IR, so that the conversion engine can generate
`List<T>` for variable arrays and `T[]` for fixed arrays.

#### Acceptance Criteria

1. THE IRField dataclass SHALL include an `occurs_max` attribute of type `Optional[int]`
   with default value `None`.
2. THE IRField dataclass SHALL include an `occurs_depending_on` attribute of type
   `Optional[str]` with default value `None`.
3. THE IRFieldGroup dataclass SHALL include an `occurs_max` attribute of type
   `Optional[int]` with default value `None`.
4. THE IRFieldGroup dataclass SHALL include an `occurs_depending_on` attribute of type
   `Optional[str]` with default value `None`.
5. WHEN a field has an `OCCURS x TO y DEPENDING ON z` clause, THE IREnricher SHALL set
   `occurs_max` to `y` and `occurs_depending_on` to `z`.
6. WHEN a field has an `OCCURS x TO y DEPENDING ON z` clause, THE IREnricher SHALL set
   `occurs_depending_on` to the name of the controlling field `z`.

---

### Requirement 4: IR Schema Validation

**User Story:** As a developer, I want the IR schema validator to enforce type resolution
field constraints, so that malformed IR is caught at load time before any conversion work
begins.

#### Acceptance Criteria

1. WHEN an IR dictionary contains a field with `java_type` set to a non-empty string,
   THE IR_Schema validator SHALL accept the field without error.
2. WHEN an IR dictionary contains a field with `resolution_confidence` outside the range
   0.0–1.0, THE IR_Schema validator SHALL raise a `ValueError`.
3. WHEN an IR dictionary contains a field with `resolution_source` set to a value not in
   `["pic_clause", "usage_clause", "naming_heuristic", "manual", ""]`, THE IR_Schema
   validator SHALL raise a `ValueError`.
4. WHEN an IR dictionary contains a field with `java_precision` set to a non-None value
   and `java_type` not equal to `"BigDecimal"`, THE IR_Schema validator SHALL raise a
   `ValueError`.
5. WHEN an IR dictionary contains a field with `occurs_depending_on` set to a non-None
   value and `occurs_max` set to `None`, THE IR_Schema validator SHALL raise a
   `ValueError`.
6. WHEN an IR dictionary contains a field with `java_scale` set to a non-None value and
   `java_precision` set to `None`, THE IR_Schema validator SHALL raise a `ValueError`.
   Rationale: scale without precision is mathematically meaningless for BigDecimal — the
   `setScale()` constructor requires a total digit count.
   _(Fix S2a)_
7. WHEN an IR dictionary contains a field where `java_scale` and `java_precision` are
   both non-None and `java_scale > java_precision`, THE IR_Schema validator SHALL raise a
   `ValueError`.
   Rationale: BigDecimal cannot represent a value where the decimal digit count exceeds
   the total digit count (e.g., precision=3 scale=5 implies 0.00000 with no integer
   digits).
   _(Fix S2b)_
8. WHEN an IR dictionary contains a field with `rounding_mode` set to a non-None value
   not in `["HALF_UP", "HALF_DOWN", "HALF_EVEN", "UP", "DOWN", "CEILING", "FLOOR",
   "UNNECESSARY"]`, THE IR_Schema validator SHALL raise a `ValueError`.
   Rationale: these are the only valid Java `RoundingMode` enum values. An invalid value
   such as `"ROUND_UP"` would pass silently and cause a runtime crash in the
   Conversion_Engine.
   _(Fix S2c)_
9. WHEN an IR dictionary contains a field with `occurs_max` set to a value less than 1,
   THE IR_Schema validator SHALL raise a `ValueError`.
   Rationale: an array of zero or negative size cannot be generated.
   _(Fix M1)_

---

### Requirement 5: IREnricher — Authoritative Type Resolution

**User Story:** As an analysis engine developer, I want the IREnricher to resolve Java
types authoritatively from PIC and USAGE clauses, so that the conversion engine receives
pre-resolved types with no re-derivation needed for confident resolutions.

#### Acceptance Criteria

1. WHEN an IRField has a PIC clause starting with `X`, THE IREnricher SHALL set
   `java_type` to `"String"`, `resolution_source` to `"pic_clause"`, and
   `resolution_confidence` to `1.0`.

2. WHEN an IRField has a PIC clause starting with `9` (unsigned) without a `V`, and the
   total digit count is 9 or fewer, THE IREnricher SHALL set `java_type` to `"Integer"`,
   `resolution_source` to `"pic_clause"`, and `resolution_confidence` to `1.0`.

3. WHEN an IRField has a PIC clause starting with `9` (unsigned) without a `V`, and the
   total digit count exceeds 9, THE IREnricher SHALL set `java_type` to `"Long"`,
   `resolution_source` to `"pic_clause"`, and `resolution_confidence` to `1.0`.

4. WHEN an IRField has a PIC clause containing `V` (implicit decimal point), regardless
   of sign prefix, THE IREnricher SHALL set `java_type` to `"BigDecimal"`,
   `resolution_source` to `"pic_clause"`, and `resolution_confidence` to `1.0`.

5. WHEN an IRField has a PIC clause starting with `S9` (signed numeric) WITHOUT a `V`,
   and the digit count is 9 or fewer, THE IREnricher SHALL set `java_type` to
   `"Integer"`, `resolution_source` to `"pic_clause"`, and `resolution_confidence` to
   `1.0`.
   WHEN an IRField has a PIC clause starting with `S9` WITHOUT a `V` and the digit count
   exceeds 9, THE IREnricher SHALL set `java_type` to `"Long"`, `resolution_source` to
   `"pic_clause"`, and `resolution_confidence` to `1.0`.
   Rationale: `S9` denotes a signed integer. The `S` prefix does not introduce a decimal
   point. `PIC S9(5)` holds values like -12345 — the correct Java type is `Integer` or
   `Long`, not `BigDecimal`. `BigDecimal` applies only when `V` is present (covered by
   AC 4).
   _(Fix C1: replaces the original AC 5 which incorrectly mapped all S9 to BigDecimal)_

6. WHEN an IRField has USAGE COMP-3 (or COMPUTATIONAL-3), THE IREnricher SHALL set:
   - `java_type` to `"BigDecimal"`
   - `java_precision` to the total digit count from the PIC clause
   - `java_scale` to the number of digits after `V` (0 if no `V` present)
   - `rounding_mode` to `"HALF_UP"`
   - `resolution_source` to `"usage_clause"`
   - `resolution_confidence` to `1.0`

7. WHEN an IRField has no PIC clause and no USAGE clause, THE IREnricher SHALL set
   `java_type` to `"String"`, `resolution_source` to `"naming_heuristic"`, and
   `resolution_confidence` to `0.7`.

8. THE IREnricher SHALL resolve types for every IRField in every IRRecord of the
   IRProgram before writing the IR JSON output.

9. WHEN an IRField has USAGE COMP (or COMPUTATIONAL) or USAGE COMP-4 (or
   COMPUTATIONAL-4), and the PIC clause digit count is 9 or fewer, THE IREnricher SHALL
   set `java_type` to `"Integer"`, `resolution_source` to `"usage_clause"`, and
   `resolution_confidence` to `1.0`.
   _(Fix C2: COMP/COMP-4 binary integer, small range)_

10. WHEN an IRField has USAGE COMP (or COMPUTATIONAL) or USAGE COMP-4 (or
    COMPUTATIONAL-4), and the PIC clause digit count exceeds 9, THE IREnricher SHALL set
    `java_type` to `"Long"`, `resolution_source` to `"usage_clause"`, and
    `resolution_confidence` to `1.0`.
    _(Fix C2: COMP/COMP-4 binary integer, large range)_

11. WHEN an IRField has USAGE COMP-5 (or COMPUTATIONAL-5), THE IREnricher SHALL apply
    the same digit-count threshold rules as COMP/COMP-4 (ACs 9–10), setting
    `resolution_source` to `"usage_clause"` and `resolution_confidence` to `1.0`.
    _(Fix C2: COMP-5 native binary — same Java mapping as COMP/COMP-4)_

12. WHEN an IRField has USAGE COMP-2 (or COMPUTATIONAL-2), THE IREnricher SHALL set
    `java_type` to `"Double"`, `resolution_source` to `"usage_clause"`, and
    `resolution_confidence` to `0.8`.
    Rationale: confidence is 0.8 rather than 1.0 because COBOL floating-point and Java
    `double` have different rounding characteristics; the storage type mapping is correct
    but arithmetic results may differ and warrant review.
    _(Fix C2: COMP-2 floating point)_

13. WHEN an IRField has USAGE COMP-2 (or COMPUTATIONAL-2), THE IREnricher SHALL log a
    WARNING in the form: `"Field '{name}': COMP-2 maps to Java Double. Floating-point
    arithmetic results may differ from COBOL behaviour. Manual review recommended."`
    _(Fix C2: COMP-2 precision warning)_

14. WHEN an IRField or IRFieldGroup has a fixed `OCCURS n TIMES` clause (without a
    DEPENDING ON phrase), THE IREnricher SHALL set `occurs_max` to `n` and leave
    `occurs_depending_on` as `None`.
    Rationale: fixed OCCURS arrays (lookup tables, month arrays, fixed work areas) are
    extremely common and must be distinguished from variable-length arrays so that the
    Conversion_Engine generates `T[]` of fixed size rather than `List<T>`.
    _(Fix C3: fixed OCCURS coverage in IREnricher)_

---

### Requirement 6: IREnricher — REDEFINES Resolution

**User Story:** As an analysis engine developer, I want the IREnricher to capture
REDEFINES overlay information, so that the conversion engine has all interpretations
available for typed accessor generation.

#### Acceptance Criteria

1. WHEN an IRField or IRFieldGroup has a `redefines` clause, THE IREnricher SHALL set
   `redefines_target` to the name of the redefined field.

2. WHEN an IRField or IRFieldGroup has a `redefines` clause, THE IREnricher SHALL
   populate `redefines_interpretations` with one entry per overlay interpretation, each
   containing exactly the keys `interpretation_name`, `java_type`, and `field_layout`.

3. WHEN a REDEFINES group contains multiple elementary fields with different PIC clauses,
   THE IREnricher SHALL create one interpretation entry per distinct layout.

4. WHEN the IREnricher detects a circular REDEFINES chain (e.g., FIELD-A REDEFINES
   FIELD-B and FIELD-B REDEFINES FIELD-A, or any longer cycle), THE IREnricher SHALL
   log a WARNING identifying all field names in the cycle, skip all circular members
   without processing them, set `resolution_confidence` to `0.0` for each field in the
   cycle, and SHALL NOT recurse further into the chain.
   _(Fix M4: circular REDEFINES termination guard)_

---

### Requirement 7: IREnricher — OCCURS Resolution

**User Story:** As an analysis engine developer, I want the IREnricher to capture both
variable-length and fixed-length array metadata, so that the conversion engine has
complete information for array generation.

#### Acceptance Criteria

1. WHEN an IRField or IRFieldGroup has an `OCCURS x TO y DEPENDING ON z` clause, THE
   IREnricher SHALL set `occurs_max` to `y` and `occurs_depending_on` to `z`.

2. WHEN the controlling field named in `occurs_depending_on` does not exist in the same
   IRRecord, THE IREnricher SHALL log a WARNING and set `resolution_confidence` to `0.5`
   for the array field.

3. WHEN an IRField or IRFieldGroup has a fixed `OCCURS n TIMES` clause (without a
   DEPENDING ON phrase), THE IREnricher SHALL set `occurs_max` to `n` and leave
   `occurs_depending_on` as `None`. This mirrors Req 5 AC 14 at the group level.
   _(Fix C3: fixed OCCURS coverage at group level)_

---

### Requirement 8: Conversion Engine — Trust-But-Verify EVR

**User Story:** As a conversion engine developer, I want the EVR to trust pre-resolved
types from the analysis engine and only re-derive when confidence is low, so that type
derivation happens once and the EVR supplements rather than re-implements.

#### Acceptance Criteria

1. WHEN an IR field has `java_type` set to a non-empty string and `resolution_confidence`
   >= 0.8, THE EVR SHALL use the `java_type` value directly without re-derivation.

2. WHEN an IR field has `resolution_confidence` < 0.8, THE EVR SHALL re-derive the Java
   type from the PIC clause, log an `EVR_REDERIVATION` WARNING including the field name,
   the analysis engine's `java_type`, and the re-derived type, and SHALL use the
   re-derived type as the authoritative type for that field — regardless of the analysis
   engine's `java_type` value.
   Rationale: when confidence is below the trust threshold, the analysis engine's
   resolution is unreliable. The EVR's re-derivation from the PIC clause is more
   trustworthy in that case and must be used.
   _(Fix S3: specified that the re-derived type wins — original was silent on this)_

2a. WHEN an IR field has `resolution_confidence` equal to `0.0` (indicating an
    unresolvable field, e.g., a member of a circular REDEFINES chain flagged by the
    IREnricher per Req 6 AC 4), THE EVR SHALL NOT attempt type re-derivation from the
    PIC clause. Instead, THE EVR SHALL assign `java_type` to `"byte[]"`, log an
    `EVR_REDERIVATION` WARNING identifying the field name and the reason
    (`"confidence=0.0, circular REDEFINES or unresolvable — assigned raw byte[]"`),
    and enforce a maximum REDEFINES traversal depth of 3 during any PIC clause
    evaluation to prevent infinite recursion.
    Rationale: the IREnricher bails on circular chains and sets confidence to 0.0.
    Requirement 8 AC 2 would otherwise route this field to the EVR's re-derivation
    path, which traverses the same REDEFINES chain the IREnricher already failed on.
    Without a circuit breaker, `_build_registry_from_current_ir` recurses infinitely,
    crashing the ThreadPoolExecutor worker for that program. Assigning `byte[]` is the
    safe fallback — it matches the raw memory model of an unresolvable overlay and is
    flagged for manual review.
    _(Fix Issue 3: EVR circuit breaker for circular REDEFINES / confidence==0.0)_

3. WHEN an IR field has `java_type` set to an empty string, THE EVR SHALL re-derive the
   Java type from the PIC clause, log an `EVR_REDERIVATION` WARNING, and use the
   re-derived type.

4. THE EVR SHALL record the count of `EVR_REDERIVATION` events per program in the
   conversion metrics.

---

### Requirement 9: Conversion Engine — COMP-3 Consumption

**User Story:** As a conversion engine developer, I want the conversion engine to read
COMP-3 precision, scale, and rounding mode directly from IR fields, so that BigDecimal
generation is semantically correct without re-parsing PIC clauses.

#### Acceptance Criteria

1. WHEN an IR field has `java_type` equal to `"BigDecimal"` and `java_precision` set to a
   non-None value, THE Conversion_Engine SHALL use `java_precision` and `java_scale` to
   initialise the field as:
   `BigDecimal.ZERO.setScale(java_scale, RoundingMode.<rounding_mode>)`.

2. WHEN an IR field has `rounding_mode` set to a non-None value, THE Conversion_Engine
   SHALL apply that `rounding_mode` using the following rule: the `rounding_mode` of the
   TARGET_FIELD (the field on the left-hand side of a COMPUTE statement or assignment)
   governs the arithmetic operation. When an expression involves multiple `BigDecimal`
   fields with different `rounding_mode` values, the target field's `rounding_mode` takes
   precedence over all source field `rounding_mode` values. When no target field
   `rounding_mode` is available, the Conversion_Engine SHALL default to `DOWN`
   (truncation — discard excess digits toward zero).
   Rationale: IBM Enterprise COBOL default arithmetic behavior when the `ROUNDED` phrase
   is absent is truncation, not rounding to nearest neighbor. Defaulting to `HALF_UP`
   would alter financial calculations: a result of `12.345` moved to a `PIC 99V99`
   field must become `12.34` (truncated), not `12.35` (rounded up). In banking and
   payroll systems these penny differences accumulate across large transaction volumes
   into reconciliation failures. `HALF_UP` is only correct when the COBOL source
   explicitly uses the `ROUNDED` phrase, which is captured in `rounding_mode` from the
   IREnricher. The fallback must replicate COBOL's default truncation behavior.
   _(Fix S4: replaced ambiguous "all arithmetic operations involving the field" with
   target-field rule; default corrected from HALF_UP to DOWN per IBM COBOL standard)_

3. IF `java_type` is `"BigDecimal"` and `java_precision` is `None`, THEN THE
   Conversion_Engine SHALL generate an unscaled `BigDecimal` field and log a WARNING
   identifying the field name and recommending re-analysis.

---

### Requirement 10: Conversion Engine — REDEFINES Consumption

**User Story:** As a conversion engine developer, I want the Blueprint_Planner to
generate a typed Java accessor per REDEFINES interpretation, so that call sites can
select the correct overlay using a named, type-safe method.

#### Acceptance Criteria

1. WHEN an IR field has `redefines_target` set to a non-None value, THE Blueprint_Planner
   SHALL generate a Java wrapper class for the field containing one public typed getter
   method per entry in `redefines_interpretations`. Each getter SHALL be named
   `get<InterpretationName>()` where `<InterpretationName>` is the PascalCase form of
   the entry's `interpretation_name` value, and SHALL return the Java type specified in
   that entry's `java_type` key.
   Example: an entry with `interpretation_name: "AsDate"` and `java_type: "LocalDate"`
   produces `public LocalDate getAsDate() { ... }`.
   _(Fix S5: replaced unspecified "union-type accessor pattern" with concrete
   wrapper-with-typed-getters specification. Java has no union type — this is the
   idiomatic Java equivalent)_

2. WHEN an IR field has `redefines_interpretations` populated with one or more entries,
   THE Blueprint_Planner SHALL generate exactly one typed getter method per entry, using
   the entry's `interpretation_name` for the method name and `java_type` for the return
   type. No additional overloaded or generic accessors SHALL be generated from this path.
   _(Fix S5: made the one-method-per-entry rule explicit and exclusive)_

3. IF `redefines_interpretations` is empty but `redefines_target` is set, THEN THE
   Blueprint_Planner SHALL fall back to generating a raw `byte[]` accessor named
   `getRawBytes()` and log a WARNING identifying the field name and the missing
   interpretations.

4. FOR EACH getter method generated per AC 1–2, THE Blueprint_Planner SHALL generate a
   corresponding `set<InterpretationName>(Type value)` setter method that serializes the
   typed value back into the underlying `redefines_target` memory representation (the
   primary field's byte array or string), so that all aliased interpretations remain
   consistent after a write.
   Rationale: COBOL REDEFINES is purely a memory overlay — writing to a redefined field
   (e.g., `MOVE '20260309' TO WS-DATE-REDEFINED`) implicitly updates the shared memory
   that all other interpretations read from. A getter-only pattern leaves no valid write
   path: the LLM in Gate B will attempt to generate setters that do not exist, causing
   `WRONG_ENTITY_GETTER` or `SYNTAX_ERROR` failures in Gate C. If it instead writes
   only to a local interpretation variable without syncing back to the primary field,
   the other overlays will silently read stale data.
   _(Fix Issue 2: write-back path for REDEFINES setters)_

5. THE setter method generated per AC 4 SHALL update the field identified by
   `redefines_target` in the enclosing Java class. If the primary field is represented
   as a `String`, the setter SHALL convert the typed value to its string representation
   at the correct offset and length. If the primary field is represented as a `byte[]`,
   the setter SHALL write the encoded bytes at the correct offset.

---

### Requirement 11: Conversion Engine — OCCURS Consumption

**User Story:** As a conversion engine developer, I want the conversion engine to generate
the correct Java array type from OCCURS metadata: `List<T>` with bounds checking for
variable-length arrays, and `T[]` for fixed-length arrays.

#### Acceptance Criteria

1. WHEN an IR field has `occurs_depending_on` set to a non-None value, THE
   Conversion_Engine SHALL generate a `List<T>` field (where T is the field's
   `java_type`) instead of a fixed-size array.

2. WHEN an IR field has `occurs_max` set to a non-None value AND `occurs_depending_on`
   set to a non-None value, THE Conversion_Engine SHALL generate bounds-checking logic
   that asserts `list.size() <= occurs_max` at the point of list population.

3. WHEN an IR field has `occurs_depending_on` set to a non-None value, THE
   Conversion_Engine SHALL generate a reference to the controlling field's getter method
   in the bounds-checking logic, using the Java name derived from `occurs_depending_on`.

4. WHEN an IR field has `occurs_max` set to a non-None value AND `occurs_depending_on`
   is `None` (fixed OCCURS), THE Conversion_Engine SHALL generate a `T[]` array field of
   size `occurs_max` (e.g., `private String[] wsMonthName = new String[12]`).
   _(Fix C3: fixed OCCURS → T[] array generation rule)_

5. WHEN an IR field has `occurs_depending_on` set to a non-None value and the controlling
   field named in `occurs_depending_on` is not present in the generated Java class (e.g.,
   because that field was stubbed or stop-shipped during Gate B), THE Conversion_Engine
   SHALL generate bounds-checking logic against `occurs_max` as a `static final int`
   constant instead of calling a getter, and SHALL log a WARNING in the form:
   `"Field '{name}': controlling field '{occurs_depending_on}' not found in generated
   class. Bounds checking uses static constant occurs_max={occurs_max}."`
   _(Fix M5: fallback when controlling field is absent from generated Java)_

---

### Requirement 12: IR Version Validation

**User Story:** As a developer, I want the ManifestLoader to reject stale IR that predates
the type resolution fields, so that the conversion engine never silently runs against
incompatible IR.

#### Acceptance Criteria

1. WHEN the IR JSON `ir_schema_version` field is below `"2.1"`, THE ManifestLoader SHALL
   raise an `IRVersionError` with a message in the form:
   `"IR schema version {version} is below minimum supported version 2.1.
   Re-run the analysis engine to produce compatible IR."`

2. THE IR_Schema SHALL define `IR_SCHEMA_VERSION = "2.1"` in `ir_schema/version.py` to
   reflect the addition of type resolution, REDEFINES, and OCCURS fields introduced by
   Requirements 1–3. The previous version was `"2.0"`.
   _(Fix M2: explicit version number specified)_

3. THE ManifestLoader SHALL compare IR versions using `MIN_SUPPORTED_VERSION = "2.1"`
   defined as a named constant in `ir_schema/version.py`. It SHALL NOT use a hardcoded
   string literal for the version comparison in application code.
   _(Fix M2: MIN_SUPPORTED_VERSION as a named constant)_

---

### Requirement 13: Observability — Resolution Source Metrics

**User Story:** As a team lead, I want to see how often each resolution strategy is used
per program, so that I can track progress toward eliminating naming heuristics and
identify programs that need re-analysis.

#### Acceptance Criteria

1. THE Conversion_Engine SHALL aggregate `resolution_source` values across all fields in
   a program and write the counts to `metrics/resolution_metrics.json` in the program's
   output directory. The JSON file SHALL contain at minimum the following keys, each
   mapping to an integer count: `pic_clause`, `usage_clause`, `naming_heuristic`,
   `manual`, `empty` (for fields where `java_type` was empty string), and
   `comp2_field_count` (count of fields with USAGE COMP-2 requiring floating-point
   review).
   Rationale: COMP-2 fields carry an inherent precision risk (Req 5 AC 12–13). Making
   their count a first-class metric in `resolution_metrics.json` allows conversion
   engineers to formally identify programs with high floating-point exposure before
   sign-off, rather than relying on scanning console WARNING logs.
   _(Fix Minor: COMP-2 warning count tracked in resolution_metrics.json)_
   _(Fix M3: output location and required keys specified)_

2. THE Conversion_Engine SHALL write the total `EVR_REDERIVATION` event count for the
   program to the same `metrics/resolution_metrics.json` file under the key
   `evr_rederivation_count`.
   _(Fix M3: co-located with resolution source counts, key name specified)_

3. WHEN the `evr_rederivation_count` for a program exceeds 10, THE Conversion_Engine
   SHALL log a WARNING in the form:
   `"Program {program_name}: {count} EVR_REDERIVATION events — consider re-running
   the analysis engine for higher confidence type resolution."`

---

### Requirement 14: Round-Trip Serialization

**User Story:** As a developer, I want IR serialization and deserialization to preserve
all type resolution fields without data loss, so that IR files can be written and re-read
with identical semantics.

#### Acceptance Criteria

1. FOR ALL valid IRField instances with type resolution fields populated, serializing via
   `to_dict` then deserializing via `from_dict` SHALL produce an IRField with identical
   values for: `java_type`, `java_precision`, `java_scale`, `rounding_mode`,
   `resolution_source`, `resolution_confidence`, `redefines_target`,
   `redefines_interpretations`, `occurs_max`, and `occurs_depending_on`
   (round-trip property).

2. FOR ALL valid IRFieldGroup instances with REDEFINES and OCCURS fields populated,
   serializing via `to_dict` then deserializing via `from_dict` SHALL produce an
   IRFieldGroup with identical values for: `redefines_target`,
   `redefines_interpretations`, `occurs_max`, and `occurs_depending_on`
   (round-trip property).