# Design Document — SQL-Driven JPA Mapping

**Version:** 1.3
**Status:** Draft

## Changelog

### v1.3 (from v1.1)

- **Composite primary key support**: `_is_single_row_query` now uses set-superset comparison of WHERE columns against `primary_key_fields: List[str]` per entity. Entity catalog exposes ordered PK field list. EntityGenerator detects PK fields via config pattern, domain class flag, or first-field fallback with warning. `_determine_pk_type` remains scalar for v1.3 (known limitation, logs WARNING for composite-PK entities).
- **Nullable column null-guard**: PromptBuilder renders null-guarded form (`entity.get<Col>() != null ? entity.get<Col>() : <default>`) when entity field is nullable AND host var setter accepts primitive. Defaults: int→0, long→0L, double→0.0, boolean→false. Direct form used when field is not nullable or setter accepts wrapper type. New helpers: `_is_nullable_field`, `_needs_null_guard`.
- **Bulk UPDATE classification**: UPDATE WHERE set ⊇ primary_key_fields → targeted update (generate findBy per R1.3). UPDATE WHERE set ⊄ primary_key_fields → bulk update (still generate findBy as fallback, emit telemetry per R9). Both use fetch-mutate-save in v1.3.
- **JPA mapping block additions**: `**PK basis**:` line documenting return-type reasoning. `**Performance note**:` line for bulk UPDATEs noting O(N) cost and v1.4 flag.
- **Component 8: ComplexityInventoryEmitter** (new): Detects 9 SQL patterns (bulk_update, cte, subquery, merge, fetch_first, where_current_of, db2_function, composite_pk, indicator_var). Emits structured JSONL to `{output_dir}/complexity_inventory.jsonl` and `{output_dir}/bulk_updates.jsonl`. Telemetry is observational only — does NOT block conversion. Deterministic ordering by (program_name, line_number, pattern).
- **Known Limitations design note** (R10): Client-facing documentation artifact listing v1.3 limitations for release docs.
- **Data-driven v1.4 scoping** (R11): NFR requiring at least 3 real conversions of telemetry before v1.4 scope decisions.
- **Updated scope boundaries**: Explicitly defers SQL-to-JPQL translator, composite-PK repository parameter (@IdClass/@EmbeddedId), indicator variable semantics, CTE/MERGE/FETCH FIRST translation, DB2 function translation.
- **Updated correctness properties**: 26 properties (up from 17), adding composite PK, null-guard, bulk UPDATE, and telemetry properties.

### v1.1 (from v1.0)

- Removed `_generate_update_method`: UPDATE statements now derive a `findBy` method from the WHERE clause to support the fetch-mutate-save pattern. `@Modifying @Query` is explicitly out of scope.
- Removed `is_modifying` and `query` from the method spec dict. All derived methods are standard Spring Data JPA query methods.
- Added `is_locked: bool` to the method spec dict for `FOR UPDATE` → `@Lock(LockModeType.PESSIMISTIC_WRITE)` support (R1.9).
- Added `_resolve_table_to_entity` component to SQLAnalyzer for deterministic table-to-entity resolution (R1a).
- Updated `_is_single_row_query` to use deterministic rules: `SELECT INTO` → Optional, PK-only WHERE → Optional, else → List (R1.6).
- Updated JPA mapping spec format: canonical `setSqlcode` (lowercase c), fetch-mutate-save pattern for UPDATE (R4.5), construct-save pattern for INSERT (R4.6), `**Locking**:` line for `FOR UPDATE` (R4.10).
- Updated error handling for R6.3: empty entity field catalog now skips method derivation entirely instead of falling back to `Object`.
- Added determinism/deduplication design (R7): alphabetical method sorting, source-order JPA mapping, signature-based deduplication.
- Added ORDINV regression test to testing strategy (R8).
- Updated repository warning design (R5.4): warning is retained but becomes enumerative, listing exact methods per repository.
- Updated SQL-derived method catalog examples: removed UPDATE `@Query` example, all methods are now `findBy`/`deleteBy` only.
- Updated correctness properties to align with v1.1 requirements (17 properties, up from 8).

## Overview

This design addresses TYPE_DRIFT compilation errors in Gate D caused by the LLM guessing repository method signatures. Three coordinated changes form a pipeline: (1) derive repository methods from actual SQL WHERE clauses, (2) fix INTO-clause column contamination and propagate sqlglot metadata, and (3) inject an authoritative JPA mapping spec into the LLM prompt.

v1.3 adds three correctness fixes discovered during design review:

1. **Composite primary key detection** — The entity catalog now exposes `primary_key_fields: List[str]` per entity, and `_is_single_row_query` uses set-superset comparison (WHERE columns ⊇ PK fields → Optional) instead of single-field PK matching.
2. **Nullable column null-guard** — PromptBuilder renders a null-guarded ternary when assigning a nullable entity field to a primitive host variable setter, preventing NPE via auto-unboxing.
3. **Bulk UPDATE classification** — SQLAnalyzer classifies UPDATEs as targeted (WHERE ⊇ PK) or bulk (WHERE ⊄ PK), emitting telemetry for bulk UPDATEs while still generating findBy as fallback.

Additionally, v1.3 adds a **complexity inventory** — structured telemetry for SQL patterns requiring v1.4 work — and a **Known Limitations** documentation artifact for client-facing release docs.

The data flows linearly:

```
SQL in IR → IREnricher (sqlglot merge) → SQLAnalyzer (table resolution + method derivation + telemetry)
         → RepositoryGenerator (interface) + PromptBuilder (JPA mapping block + null-guard)
         → ComplexityInventoryEmitter (JSONL telemetry)
         → SymbolResolutionChecker (validation)
```

All changes are additive — existing regex-based paths remain as fallbacks when sqlglot is unavailable or metadata is incomplete.
# Design Document — SQL-Driven JPA Mapping

**Version:** 1.3.1
**Status:** Draft — Ready for Implementation
**Derived from:** Requirements v1.3

## Changelog from v1.3

### Patch 1 — ComplexityInventory deduplication key

- **Dedup key uses full `sql_text`, not a 100-character prefix.** Previous behavior could falsely deduplicate two distinct SQL statements that happened to share the same first 100 characters (common in macro-expanded COBOL where multiple `EXEC SQL` statements may be on the same line, or when long table names eat up the prefix before the WHERE clause becomes distinctive).
- Memory impact: negligible (dedup set lives only during `write()`; even pathological runs produce a few MB at most).
- Determinism: unchanged (Python tuple equality on full strings is deterministic; hash-based alternatives like `hash()` would have broken Property 23 due to PEP 456 hash randomization).
- Property 23 text updated to match.

### Patch 2 — Multi-statement-per-line documentation

- Added note under "Error Handling" documenting that multiple `EXEC SQL` statements on a single source line are disambiguated by `sql_text` in telemetry records. Not a bug — operators reading the JSONL see two records with the same line and different sql_text and can interpret both. Flagged as a consideration for v1.4 if auto-correlation to IR nodes becomes needed.

## Changelog from v1.2

### Added for v1.3
- **Composite PK support in derivation path**: `EntityGenerator` now produces `primary_key_fields: List[str]`; `_is_single_row_query` uses set-superset comparison.
- **Null-guard rendering**: new `_render_assignment` helper on PromptBuilder emits ternary guard when nullable entity field maps to primitive host-var setter.
- **Bulk UPDATE classification and telemetry**: new `_classify_update` method in SQLAnalyzer; fetch-mutate-save fallback preserved.
- **Complexity inventory emitter**: new `ComplexityInventory` component writes structured JSONL telemetry for 9 pattern classes (R9).
- **Composite-PK repository warning**: `RepositoryGenerator._determine_pk_type` logs warning for composite-PK entities; scalar type retained.
- **JPA mapping block annotations**: `**PK basis**:` and `**Performance note**:` lines added to the rendered block.

### Out of scope (deferred to v1.4)
- SQL-to-JPQL translator
- `@Modifying @Query` generation
- `@IdClass` / `@EmbeddedId` composite-PK repository generation
- Indicator-variable semantics
- CTE, MERGE, FETCH FIRST, WHERE CURRENT OF transformation
- DB2-specific function translation

## Overview

v1.3 extends v1.2 with three correctness fixes (composite PK, nullable null-guard, bulk-update detection) and two client-readiness additions (complexity-inventory telemetry, client-facing Known Limitations documentation). The conversion pipeline remains single-pass and deterministic — all new paths degrade gracefully when inputs are incomplete.

```
Entity Catalog (now with primary_key_fields)
       ↓
SQL in IR → IREnricher (sqlglot merge, unchanged) → SQLAnalyzer
       ↓                                                 ↓
  ComplexityInventory ← telemetry (R9)          ServiceGenerator
  (writes JSONL)                                        ↓
                                       RepositoryGenerator + PromptBuilder
                                       (read-only views of same dict)
                                                        ↓
                                            SymbolResolutionChecker
```

All v1.2 correctness properties remain in force. v1.3 adds 7 new properties (18–24) covering the new behaviors.

## Architecture

```mermaid
flowchart TD
    subgraph Analysis ["Analysis Engine"]
        IRE[IREnricher]
        SGE[sql_glot_enricher]
        EG[EntityGenerator<br/>+ _determine_primary_keys<br/>returns List]
    end

    subgraph Conversion ["Conversion Engine"]
        SA[SQLAnalyzer<br/>+ _classify_update<br/>+ _is_single_row_query<br/>  uses set-superset]
        CI[ComplexityInventory<br/>JSONL emitter<br/>NEW]
        RG[RepositoryGenerator<br/>+ composite-PK warning]
        SG[ServiceGenerator<br/>single mutation point]
        PB[PromptBuilder<br/>+ _render_assignment<br/>+ PK basis line<br/>+ Performance note line]
        SRC[SymbolResolutionChecker]
    end

    EG -->|primary_key_fields: List[str]| SA
    EG -->|nullable flag per field| PB
    IRE --> SA
    SGE --> IRE

    SA -->|sql_derived_methods<br/>frozen| SG
    SA -->|pattern events| CI
    CI -->|writes| JSONL["complexity_inventory.jsonl<br/>bulk_updates.jsonl"]

    SG -->|same ref, read-only| RG
    SG -->|same ref, read-only| PB

    RG -->|.java interfaces<br/>composite-PK warning logged| SRC
    PB -->|prompt with PK basis,<br/>null-guarded assignments,<br/>Performance note| LLM[LLM]
    SRC -->|validates| LLM
```

### Data Flow Changes from v1.2

1. **EntityGenerator** (analysis engine) now produces `primary_key_fields: List[str]` per entity. Composite PKs are detected and emitted as multi-element lists.
2. **SQLAnalyzer** receives the expanded catalog. `_is_single_row_query` uses set-superset comparison against `primary_key_fields`. UPDATE statements go through a new `_classify_update` method that labels them targeted or bulk; both paths still derive a `findBy` in v1.3 (bulk label is telemetered but does not change code generation).
3. **ComplexityInventory** (new component) receives pattern-detection events from SQLAnalyzer and writes structured JSONL to two output files. Non-blocking.
4. **RepositoryGenerator** logs a WARNING when it generates an interface for a composite-PK entity; the `JpaRepository<Entity, PkType>` parameter remains scalar in v1.3 (v1.4 scope).
5. **PromptBuilder** uses entity-field nullability info (from the catalog) plus host-var-setter-type info (from ProgramContext variable registry) to decide direct vs null-guarded assignment rendering. It also emits `**PK basis**:` and `**Performance note**:` annotation lines in the JPA mapping block.

## Components and Interfaces

### 1. EntityGenerator — Composite PK Detection (R1a)

**File:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/generators/entity_generator.py`

**Change:** Replace scalar `_determine_primary_key` with list-returning `_determine_primary_keys`. Expose `primary_key_fields` as a first-class entity attribute in the generated catalog.

```python
def _determine_primary_keys(self, fields: list) -> list:
    """Return ordered list of all fields comprising the entity's primary key.

    Detection order:
      1. Fields with explicit is_primary_key: True in domain class metadata
      2. Fields matching the config_loader.is_primary_key_field pattern
      3. Degenerate fallback: first field in declaration order (warning logged)

    For composite keys, returns fields in COBOL-level / declaration order.
    Returns empty list only when fields is empty.
    """
    explicit = [f for f in fields if f.get('is_primary_key') is True]
    if explicit:
        return explicit

    pattern_matched = [
        f for f in fields
        if self.config_loader.is_primary_key_field(f['name'])
    ]
    if pattern_matched:
        return pattern_matched

    if fields:
        logger.warning(
            f"No primary key detected for entity; falling back to first field "
            f"'{fields[0]['name']}'. Consider explicit is_primary_key metadata."
        )
        return [fields[0]]

    return []
```

**Catalog attribute:** Each entity in the emitted catalog gains:
```python
{
    "name": "OrderLineItem",
    "primary_key_fields": ["orderId", "lineNumber"],  # Java camelCase
    "primary_key_columns": ["ORDER_ID", "LINE_NUMBER"],  # DB column names
    "fields": [...],
    ...
}
```

Two parallel lists are provided: `primary_key_fields` (Java-side names, used by prompt and repository code) and `primary_key_columns` (SQL-side names, used by SQL analyzer when matching WHERE columns). This avoids case-conversion ambiguity at each call site.

**Backward compatibility:** The existing `_determine_primary_key` function (scalar-returning) remains as a thin wrapper that returns `pks[0] if pks else None`. Callers that genuinely need the first PK (e.g., the existing RepositoryGenerator scalar pk_type path) continue to work.

### 2. SQLAnalyzer — Composite-PK Superset Matching + Bulk UPDATE Classification

**File:** `code-converter-cobol-java/backend_conversion_engine/generators/sql_analyzer.py`

#### 2a. Updated `_is_single_row_query`

```python
def _is_single_row_query(
    self, parsed_sql: dict, original_sql: str,
    entity_def: dict
) -> bool:
    """Determine if a SELECT returns at most one row.

    Rules (v1.3, set-superset):
      1. IF _has_into_clause(parsed_sql, original_sql) → True
      2. ELSE IF normalized_where_columns ⊇ primary_key_fields → True
      3. ELSE → False

    Args:
        parsed_sql: Statement's parsed_sql dict.
        original_sql: Original SQL for regex INTO fallback.
        entity_def: Entity definition dict including 'primary_key_fields'
            and 'primary_key_columns'. MUST NOT be None; MUST have the
            primary_key_fields attribute. Raises ValueError otherwise.

    Comparison:
        WHERE columns come from parsed_sql['where_columns'] (sqlglot) or
        regex fallback. They are in DB-column form (SNAKE_CASE).
        Compare against entity_def['primary_key_columns'] (same form).
        Normalization: UPPER() both sides, compare as sets.
    """
    if entity_def is None or 'primary_key_fields' not in entity_def:
        raise ValueError(
            "_is_single_row_query requires entity_def with primary_key_fields"
        )

    if self._has_into_clause(parsed_sql, original_sql):
        return True

    pk_cols = {c.upper() for c in entity_def.get('primary_key_columns', [])}
    if not pk_cols:
        return False  # No PK detected; multi-row by default

    where_cols = {
        c.upper()
        for c in parsed_sql.get('where_columns', [])
    }
    if not where_cols:
        # Fall back to regex-extracted where columns if sqlglot absent
        where_cols = {c.upper() for c in self._extract_where_columns_regex(original_sql)}

    return pk_cols.issubset(where_cols)
```

The key change from v1.2 is `pk_cols.issubset(where_cols)` — the WHERE set must be a superset of the PK set. This correctly handles `WHERE ORDER_ID = ? AND LINE_NUMBER = ? AND STATUS = ?` on a composite-PK entity (all PK columns present → single-row) and `WHERE STATUS = ?` on the same entity (no PK columns → multi-row).

#### 2b. UPDATE Classification

```python
def _classify_update(
    self, parsed_sql: dict, original_sql: str, entity_def: dict
) -> str:
    """Classify an UPDATE statement as 'targeted' or 'bulk'.

    Rule: targeted if WHERE columns are a superset of the entity's PK columns.
    Same set-superset logic as _is_single_row_query (R1.10).

    Returns:
        'targeted' — fetch-mutate-save is semantically safe, O(1) rows
        'bulk'     — fetch-mutate-save works but is O(N); telemeter
    """
    if entity_def is None or not entity_def.get('primary_key_columns'):
        return 'bulk'  # No PK → can't be targeted

    pk_cols = {c.upper() for c in entity_def['primary_key_columns']}
    where_cols = {
        c.upper()
        for c in parsed_sql.get('where_columns', [])
    } or {
        c.upper() for c in self._extract_where_columns_regex(original_sql)
    }

    return 'targeted' if pk_cols.issubset(where_cols) and where_cols else 'bulk'
```

**Integration in `extract_repository_methods`:** When a UPDATE is encountered, call `_classify_update` to get the label. If bulk, emit telemetry via `self.complexity_inventory.record(...)` before falling through to the standard `_generate_find_method` call (which produces the fetch-mutate-save `findBy`). The code path for method derivation is identical for both labels — only the telemetry emission differs.

#### 2c. Composite PK Handling in Method Derivation

`_generate_find_method` continues to work unchanged for composite PKs — the WHERE columns simply include multiple PK fields and `_compose_method_name` produces `findByOrderIdAndLineNumber`. No new code path needed. The only behavioral change is that `_is_single_row_query` now returns True for composite-PK supersets, so the return type is `Optional<Entity>` instead of `List<Entity>`.

### 3. ComplexityInventory — Telemetry Emitter (new, R9)

**File:** `code-converter-cobol-java/backend_conversion_engine/generators/complexity_inventory.py` (new)

**Purpose:** Collect pattern-detection events during conversion and write them to structured JSONL output. Non-blocking, deterministic.

```python
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional
import json

@dataclass(frozen=True)
class PatternEvent:
    pattern: str  # one of: bulk_update, cte, subquery, merge, fetch_first,
                  #         where_current_of, db2_function, composite_pk, indicator_var
    program: str
    paragraph: Optional[str]
    line: Optional[int]
    entity: Optional[str]
    table: Optional[str]
    sql_text: str  # truncated to 500 chars
    context: dict  # pattern-specific fields
    severity: str  # performance_hotspot | partial_support | no_support
    deferred_to: str = "v1.4"

class ComplexityInventory:
    """Collects pattern events during conversion and writes to JSONL.

    Thread-safe only within a single conversion run. One instance per run.
    """

    _PATTERNS = {
        'bulk_update', 'cte', 'subquery', 'merge', 'fetch_first',
        'where_current_of', 'db2_function', 'composite_pk', 'indicator_var',
    }

    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)
        self.events: list[PatternEvent] = []

    def record(self, event: PatternEvent) -> None:
        """Record a pattern event. Idempotent — duplicate events (same program,
        paragraph, line, pattern, sql_text) are deduplicated in write()."""
        if event.pattern not in self._PATTERNS:
            raise ValueError(f"Unknown pattern: {event.pattern}")
        self.events.append(event)

    def write(self) -> dict:
        """Write JSONL output files. Returns summary dict for logging.

        Deterministic ordering: sorted by (program, line or -1, pattern).
        Deduplication: identical (program, paragraph, line, pattern,
        sql_text) tuples collapsed to one record. The full sql_text is
        used in the key (not a prefix) to avoid false-positive dedup
        when distinct SQL statements share a long common prefix —
        common in macro-expanded COBOL or queries on long-named tables.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        inventory_path = self.output_dir / 'complexity_inventory.jsonl'
        bulk_path = self.output_dir / 'bulk_updates.jsonl'

        seen = set()
        deduped = []
        for ev in sorted(
            self.events,
            key=lambda e: (e.program, e.line or -1, e.pattern)
        ):
            key = (ev.program, ev.paragraph, ev.line, ev.pattern,
                   ev.sql_text)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(ev)

        with inventory_path.open('w') as f:
            for ev in deduped:
                f.write(json.dumps(asdict(ev)) + '\n')

        bulk_events = [ev for ev in deduped if ev.pattern == 'bulk_update']
        with bulk_path.open('w') as f:
            for ev in bulk_events:
                f.write(json.dumps(asdict(ev)) + '\n')

        return {
            'total_events': len(deduped),
            'bulk_update_count': len(bulk_events),
            'by_pattern': {
                p: sum(1 for e in deduped if e.pattern == p)
                for p in self._PATTERNS
            },
        }
```

**Pattern detectors in SQLAnalyzer:**

```python
_PATTERN_DETECTORS = [
    # (pattern_name, regex, severity)
    ('cte', re.compile(r'\bWITH\s+\w+\s+AS\s*\(', re.IGNORECASE),
     'no_support'),
    ('merge', re.compile(r'^\s*MERGE\s+', re.IGNORECASE | re.MULTILINE),
     'no_support'),
    ('fetch_first', re.compile(r'\bFETCH\s+FIRST\s+', re.IGNORECASE),
     'partial_support'),
    ('where_current_of', re.compile(r'\bWHERE\s+CURRENT\s+OF\b', re.IGNORECASE),
     'no_support'),
    ('indicator_var', re.compile(r':\w[\w-]*\s+:\w[\w-]*', re.IGNORECASE),
     'partial_support'),
]

_DB2_FUNCTIONS = ['VALUE(', 'DAYS(', 'TIMESTAMP_FORMAT(']  # plus DECIMAL(x, y, z) handled separately

def _detect_patterns(
    self, sql_text: str, sql_type: str, parsed_sql: dict,
    program: str, paragraph: str, line: int, entity: str, table: str
) -> None:
    """Run all pattern detectors and record events on self.complexity_inventory."""
    # 1. Regex-based simple patterns
    for pattern_name, regex, severity in self._PATTERN_DETECTORS:
        if regex.search(sql_text):
            self.complexity_inventory.record(PatternEvent(
                pattern=pattern_name, program=program, paragraph=paragraph,
                line=line, entity=entity, table=table,
                sql_text=sql_text[:500],
                context={},
                severity=severity,
            ))

    # 2. Subquery detection (prefer sqlglot, fall back to regex)
    if self._has_subquery(parsed_sql, sql_text):
        self.complexity_inventory.record(PatternEvent(
            pattern='subquery', program=program, paragraph=paragraph,
            line=line, entity=entity, table=table,
            sql_text=sql_text[:500],
            context={'detected_by': 'sqlglot' if parsed_sql.get('where_columns') else 'regex'},
            severity='partial_support',
        ))

    # 3. DB2 function detection
    for func in self._DB2_FUNCTIONS:
        if func in sql_text.upper():
            self.complexity_inventory.record(PatternEvent(
                pattern='db2_function', program=program, paragraph=paragraph,
                line=line, entity=entity, table=table,
                sql_text=sql_text[:500],
                context={'function': func.rstrip('(')},
                severity='partial_support',
            ))

    # 4. DECIMAL with multi-arg form
    if re.search(r'\bDECIMAL\s*\(\s*[^,)]+\s*,', sql_text, re.IGNORECASE):
        self.complexity_inventory.record(PatternEvent(
            pattern='db2_function', program=program, paragraph=paragraph,
            line=line, entity=entity, table=table,
            sql_text=sql_text[:500],
            context={'function': 'DECIMAL_multiarg'},
            severity='partial_support',
        ))

    # 5. Composite PK — emitted once per entity encounter, not per SQL statement
    # (handled at entity-level in extract_repository_methods, see below)

    # 6. Bulk update — emitted by _classify_update caller
    # (handled at SQL-level in extract_repository_methods, see below)
```

**Composite PK telemetry** is emitted once per entity when it first appears in any SQL statement:

```python
def _maybe_record_composite_pk(self, entity_def: dict, program: str) -> None:
    """Record composite_pk event once per entity per program."""
    pk_fields = entity_def.get('primary_key_fields') or []
    if len(pk_fields) >= 2:
        key = (program, entity_def['name'])
        if key not in self._composite_pk_recorded:
            self.complexity_inventory.record(PatternEvent(
                pattern='composite_pk', program=program, paragraph=None,
                line=None, entity=entity_def['name'],
                table=entity_def.get('table_name'),
                sql_text='',
                context={'pk_fields': pk_fields},
                severity='partial_support',
            ))
            self._composite_pk_recorded.add(key)
```

### 4. PromptBuilder — Null-Guard + PK Basis + Performance Note

**File:** `code-converter-cobol-java/backend_conversion_engine/utils/prompt_builder.py`

#### 4a. Null-Guarded Assignment Rendering (R4.3)

```python
_PRIMITIVE_DEFAULTS = {
    'int': '0',
    'long': '0L',
    'double': '0.0',
    'float': '0.0f',
    'boolean': 'false',
    'short': '(short) 0',
    'byte': '(byte) 0',
}

_PRIMITIVE_TYPES = set(_PRIMITIVE_DEFAULTS.keys())

def _render_assignment(
    self, projected_col: str, host_var: str,
    entity_name: str, entity_field_catalog: list,
    host_var_registry: dict
) -> str:
    """Render one column-to-host-variable assignment line for the JPA mapping block.

    Decision tree:
      - Look up entity field by column → get Java type and nullable flag
      - Look up host-var setter type from host_var_registry
      - IF host_var type is primitive AND entity field is nullable → null-guard
      - ELSE → direct assignment

    Args:
        projected_col: DB column name (e.g., 'AVAILABLE_QTY')
        host_var: COBOL host-var name (e.g., 'SQL-AVAILABLE-QTY')
        entity_name: Entity class name (e.g., 'Inventory')
        entity_field_catalog: List of field dicts with 'name', 'type', 'nullable'
        host_var_registry: Dict of host-var-name → {'java_type': ...}

    Returns:
        Single-line assignment string, e.g.:
          "ctx.setSqlAvailableQty(entity.getAvailableQty());"
        or (when null-guard needed):
          "ctx.setSqlAvailableQty(entity.getAvailableQty() != null ? entity.getAvailableQty() : 0);"
    """
    entity_field_name = self._column_to_field_name(projected_col, entity_field_catalog)
    entity_field = next(
        (f for f in entity_field_catalog if f['name'] == entity_field_name),
        None,
    )
    is_nullable = entity_field.get('nullable', True) if entity_field else True

    host_var_name = self._host_var_to_field_name(host_var)
    host_var_info = host_var_registry.get(host_var, {}) \
                    or host_var_registry.get(host_var_name, {})
    setter_type = host_var_info.get('java_type', 'Object')

    entity_getter = f"entity.get{self._pascal(entity_field_name)}()"
    host_setter = f"ctx.set{self._pascal(host_var_name)}"

    if setter_type in _PRIMITIVE_TYPES and is_nullable:
        default = _PRIMITIVE_DEFAULTS[setter_type]
        return (
            f"{host_setter}({entity_getter} != null "
            f"? {entity_getter} : {default});"
        )

    return f"{host_setter}({entity_getter});"
```

Call sites: `_build_jpa_mapping_section` iterates `zip(projected_columns, output_host_vars)` and calls `_render_assignment` for each pair.

#### 4b. PK Basis Line (R4.11)

```python
def _render_pk_basis(
    self, entity_def: dict, parsed_sql: dict, original_sql: str,
    return_type: str
) -> str:
    """Render the '**PK basis**:' line documenting the return-type choice.

    Three cases:
      - Single-field PK: "**PK basis**: Single-field primary key ({field}). Return type is Optional."
      - Composite PK + superset WHERE: "**PK basis**: Composite primary key ({field_list}). WHERE clause is a superset; return type is Optional."
      - Non-PK WHERE: "**PK basis**: WHERE clause does not match primary key. Return type is List."
      - INTO clause: "**PK basis**: SELECT ... INTO :host-var (COBOL single-row convention). Return type is Optional."
    """
    pk_fields = entity_def.get('primary_key_fields') or []
    if self._has_into_clause(parsed_sql, original_sql):
        return "**PK basis**: SELECT ... INTO :host-var (COBOL single-row convention). Return type is Optional."

    if 'List' in return_type:
        return "**PK basis**: WHERE clause does not match primary key. Return type is List."

    if len(pk_fields) == 1:
        return f"**PK basis**: Single-field primary key ({pk_fields[0]}). Return type is Optional."

    field_list = ', '.join(pk_fields)
    return f"**PK basis**: Composite primary key ({field_list}). WHERE clause is a superset; return type is Optional."
```

#### 4c. Performance Note for Bulk UPDATE (R4.12)

```python
def _render_performance_note(self, update_classification: str) -> str:
    """Emit '**Performance note**:' line only for bulk updates.

    Returns empty string for targeted updates (no note needed).
    """
    if update_classification == 'bulk':
        return (
            "**Performance note**: This UPDATE operates on a set of rows "
            "(WHERE does not reference primary key). v1.3 uses fetch-mutate-save "
            "which is O(N) in rows affected. Flagged for v1.4 bulk-update "
            "optimization."
        )
    return ""
```

#### 4d. Updated `_build_jpa_mapping_section`

The existing method's SQL-statement loop adds three lines of logic:
1. Call `_render_pk_basis` after method signature
2. Call `_render_performance_note` for UPDATE statements
3. Replace inline assignment rendering with `_render_assignment` calls

```python
def _build_jpa_mapping_section(
    self, ir_statements: list, repositories: list,
    sql_derived_methods: dict, entity_catalog: list,
    host_var_registry: dict
) -> str:
    # ... existing structure ...
    for stmt in sql_statements_in_order:
        # ... existing: resolve entity, find method, render signature ...
        lines.append(f"Method: {method_signature}")
        lines.append(self._render_pk_basis(entity_def, parsed_sql, original_sql, return_type))

        if stmt['sql_type'] == 'UPDATE':
            perf_note = self._render_performance_note(update_classification)
            if perf_note:
                lines.append(perf_note)

        if is_locked:
            lines.append("**Locking**: @Lock(LockModeType.PESSIMISTIC_WRITE) is applied to this repository method.")

        lines.append("Call Pattern:")
        # ... render body per sql_type ...

        # For SELECT projecting into host vars, use _render_assignment:
        if sql_type == 'SELECT' and return_type.startswith('Optional'):
            for col, hv in zip(projected_columns, output_host_vars):
                lines.append(
                    "      " + self._render_assignment(
                        col, hv, entity_name,
                        entity_def['fields'], host_var_registry,
                    )
                )
```

### 5. RepositoryGenerator — Composite-PK Warning

**File:** `code-converter-cobol-java/backend_conversion_engine/generators/repository_generator.py`

**Change:** In `_determine_pk_type`, log a WARNING when a composite PK is detected. Continue returning the scalar type (v1.4 will handle the `@IdClass` generation).

```python
def _determine_pk_type(self, domain_class: dict) -> str:
    """Determine primary key type for JpaRepository<Entity, PkType> parameter.

    v1.3 limitation: returns scalar type even for composite PKs. A WARNING is
    logged for composite-PK entities identifying the limitation.

    v1.4 scope: generate @IdClass or @EmbeddedId and return the composite type.
    """
    pk_fields = domain_class.get('primary_key_fields') or []

    if len(pk_fields) >= 2:
        logger.warning(
            f"Entity '{domain_class.get('name')}' has composite primary key "
            f"({', '.join(pk_fields)}). v1.3 generates JpaRepository with scalar "
            f"PK type only; findById on this repository will not work. "
            f"Tracked for v1.4 @IdClass generation."
        )

    # Existing logic: find first field marked is_primary_key, return its type
    fields = domain_class.get("fields", [])
    for field in fields:
        if field.get("is_primary_key", False):
            return self._wrap_primitive(field.get("java_type", "Long"))

    logger.warning(f"No primary key found for {domain_class.get('name')}, defaulting to Long")
    return "Long"
```

### 6. ServiceGenerator — Wiring

**File:** `code-converter-cobol-java/backend_conversion_engine/generators/service_generator.py`

**Changes:**
1. Instantiate `ComplexityInventory` once per conversion run.
2. Pass it to SQLAnalyzer during initialization.
3. Pass `entity_catalog` and `host_var_registry` to PromptBuilder (already done for other purposes, but confirm they reach `_build_jpa_mapping_section`).
4. After all per-program processing completes, call `complexity_inventory.write()` and log the summary line.

```python
def _generate_services(self, manifest: dict, ir_data: dict) -> None:
    """Generate all service classes for a conversion run."""
    inventory = ComplexityInventory(output_dir=self.output_dir)
    self.sql_analyzer.complexity_inventory = inventory

    for program in manifest['programs']:
        # ... existing per-program generation ...
        pass

    summary = inventory.write()
    logger.info(
        f"Complexity inventory: {summary['bulk_update_count']} bulk UPDATEs, "
        f"{summary['total_events']} total patterns telemetered. "
        f"See complexity_inventory.jsonl for details."
    )
```

### 7. SymbolResolutionChecker — No Change

As in v1.2, the checker reads method signatures from generated `.java` files. Composite-PK changes don't affect it (the scalar PK-type issue is internal to the repository interface; the checker only cares about method names and parameter counts, which remain consistent).

## Data Models

### Extended Entity Catalog (R1a)

```python
{
    "name": "OrderLineItem",
    "table_name": "ORDER_LINE_ITEM",
    "mapped_from": "ORDER-LINE-ITEM",
    "cobol_record_name": "ORDER-LINE-ITEM",
    "primary_key_fields": ["orderId", "lineNumber"],       # NEW (v1.3)
    "primary_key_columns": ["ORDER_ID", "LINE_NUMBER"],    # NEW (v1.3)
    "fields": [
        {
            "name": "orderId",
            "type": "Long",
            "mapped_from_field": "ORDER-ID",
            "column_name": "ORDER_ID",
            "nullable": False,           # NEW (v1.3) — drives null-guard decision
            "is_primary_key": True,
            # ... existing fields ...
        },
        {
            "name": "availableQty",
            "type": "Integer",
            "mapped_from_field": "AVAILABLE-QTY",
            "column_name": "AVAILABLE_QTY",
            "nullable": True,            # DB column is NULLABLE
            "is_primary_key": False,
        },
        # ...
    ],
}
```

Two new top-level attributes (`primary_key_fields`, `primary_key_columns`) and one new per-field attribute (`nullable`). The `nullable` flag is derived from the DB2 DDL loaded during analysis — if DDL is unavailable, default to `True` (conservative — more null guards than strictly needed, but safe).

### Pattern Event Record (R9)

One JSONL line per record:

```json
{
  "pattern": "bulk_update",
  "program": "ORDINV",
  "paragraph": "2100-CHECK-INVENTORY",
  "line": 129,
  "entity": "Inventory",
  "table": "INVENTORY",
  "sql_text": "UPDATE INVENTORY SET AVAILABLE_QTY = :NEW-QTY WHERE REORDER_LEVEL < :THRESHOLD",
  "context": {},
  "severity": "performance_hotspot",
  "deferred_to": "v1.4"
}
```

Per-pattern `context` fields:

| Pattern | Context fields |
|---------|---------------|
| `bulk_update` | `{}` (no extra fields; sql_text captures everything) |
| `cte` | `{}` |
| `subquery` | `{"detected_by": "sqlglot" or "regex"}` |
| `merge` | `{}` |
| `fetch_first` | `{}` |
| `where_current_of` | `{"cursor_name": "..."}` (if parseable) |
| `db2_function` | `{"function": "VALUE" or "DAYS" or ...}` |
| `composite_pk` | `{"pk_fields": ["orderId", "lineNumber"]}` |
| `indicator_var` | `{"host_var": "...", "indicator_var": "..."}` |

### Updated JPA Mapping Block (v1.3)

Single-row SELECT with composite PK + nullable column example:

```
## SQL → JPA MAPPING (Authoritative — use these exact calls)

--- SQL Statement #1 ---
-- Original: SELECT AVAILABLE_QTY INTO :SQL-AVAILABLE-QTY FROM ORDER_LINE_ITEM WHERE ORDER_ID = :SQL-ORDER-ID AND LINE_NUMBER = :SQL-LINE-NUMBER
Entity:         OrderLineItem
Repository:     orderLineItemRepository
Method:         Optional<OrderLineItem> findByOrderIdAndLineNumber(Long orderId, Integer lineNumber)
**PK basis**:   Composite primary key (orderId, lineNumber). WHERE clause is a superset; return type is Optional.
Call Pattern:
  Optional<OrderLineItem> result = orderLineItemRepository.findByOrderIdAndLineNumber(
      ctx.getSqlOrderId(), ctx.getSqlLineNumber());
  if (result.isEmpty()) {
      ctx.setSqlcode(100);
  } else {
      OrderLineItem entity = result.get();
      ctx.setSqlAvailableQty(entity.getAvailableQty() != null ? entity.getAvailableQty() : 0);
      ctx.setSqlcode(0);
  }
```

Bulk UPDATE example:

```
--- SQL Statement #2 ---
-- Original: UPDATE INVENTORY SET REORDER_FLAG = 'Y' WHERE LAST_REVIEW_DT < :CUTOFF-DATE
Entity:         Inventory
Repository:     inventoryRepository
Method:         Optional<Inventory> findByLastReviewDtLessThan(LocalDate cutoffDate)
**PK basis**:   WHERE clause does not match primary key. Return type is List.
**Performance note**: This UPDATE operates on a set of rows (WHERE does not reference primary key). v1.3 uses fetch-mutate-save which is O(N) in rows affected. Flagged for v1.4 bulk-update optimization.
Call Pattern:
  List<Inventory> results = inventoryRepository.findByLastReviewDtLessThan(ctx.getCutoffDate());
  for (Inventory entity : results) {
      entity.setReorderFlag("Y");
      inventoryRepository.save(entity);
  }
```

Note: the WHERE on `LAST_REVIEW_DT < ...` doesn't match `findBy...` derived-query semantics exactly (it's a range query). For v1.3, we fall through to the closest Spring Data JPA derived-query name (`findByLastReviewDtLessThan`), which Spring Data does support. If the column name cannot be mapped to a Spring Data comparator method, the fallback is `findAll()` with a logged warning — producing correct but inefficient code. v1.4's JPQL translator will fix this properly.

## Correctness Properties

All v1.2 properties (1–17) remain in force. New properties for v1.3:

### Property 18: Composite PK superset matching

*For any* SELECT or UPDATE statement whose normalized WHERE column set is a superset of the target entity's `primary_key_columns` set, `_is_single_row_query` (for SELECT) and `_classify_update` (for UPDATE) SHALL return the single-row / targeted verdict. Comparison SHALL be case-insensitive and order-independent.

**Validates:** Requirements 1.6, 1.10, 1a.3

### Property 19: PK attribute enforcement

*For any* call to `_is_single_row_query` or `_classify_update` with an `entity_def` missing the `primary_key_fields` attribute (None, missing key, or key present but None value), the function SHALL raise `ValueError`. Callers SHALL be responsible for the R6.3 skip-on-empty-catalog behavior.

**Validates:** Requirement 1a.4

### Property 20: Null-guard rendering correctness

*For any* column-to-host-variable assignment where the entity field is nullable (`nullable: True`) and the host-variable setter accepts a primitive type from the set `{int, long, double, float, boolean, short, byte}`, `_render_assignment` SHALL emit a ternary null-guard expression with the appropriate default value from `_PRIMITIVE_DEFAULTS`.

*For any* assignment where either the field is non-nullable OR the setter accepts a wrapper/object type, `_render_assignment` SHALL emit the direct form.

**Validates:** Requirement 4.3

### Property 21: PK basis line is rendered for all SELECT statements in the block

*For any* SELECT statement rendered in the JPA mapping block, a `**PK basis**:` line SHALL appear exactly once, immediately after the method signature line. The line content SHALL match one of the four documented cases (INTO-clause, single-field PK, composite-PK superset, non-PK WHERE).

**Validates:** Requirement 4.11

### Property 22: Performance note appears exactly for bulk UPDATEs

*For any* UPDATE statement classified as `bulk`, the JPA mapping block SHALL include a `**Performance note**:` line. *For any* UPDATE classified as `targeted`, the line SHALL be absent. *For any* non-UPDATE statement, the line SHALL be absent.

**Validates:** Requirement 4.12

### Property 23: Complexity inventory is deterministic and deduplicated

*For any* conversion run with identical input, `ComplexityInventory.write()` SHALL produce byte-identical `complexity_inventory.jsonl` and `bulk_updates.jsonl` output. Duplicate events (same program, paragraph, line, pattern, and full `sql_text`) SHALL be collapsed to one record. The dedup key uses the full `sql_text` rather than a prefix to avoid false-positive deduplication when distinct statements share a long common prefix. Ordering SHALL be by `(program, line or -1, pattern)` ascending.

**Validates:** Requirement 9.6, 9.2

### Property 24: Composite-PK warning is logged for repository generation

*For any* entity with `len(primary_key_fields) >= 2`, `RepositoryGenerator._determine_pk_type` SHALL log exactly one WARNING per entity (not once per run) identifying the entity name, the composite PK field list, and the v1.4 tracking note.

**Validates:** Requirement 1a.5

## Error Handling

### Graceful Degradation Hierarchy (v1.3 additions)

All v1.2 hierarchy items (1–9) remain in force. New items for v1.3:

10. **Entity catalog missing `primary_key_fields`**: callers of `_is_single_row_query` and `_classify_update` SHALL check for presence before invoking; if missing, treat the SQL as multi-row / bulk (conservative default), log a WARNING, continue. The helper functions themselves raise `ValueError` if called with missing attribute — but callers catch this at the SQLAnalyzer boundary.

11. **Entity catalog missing `nullable` flag per field**: `_render_assignment` defaults to `nullable=True` (conservative — emits null-guard). Extra guards are harmless; missing guards cause NPE. Log DEBUG message on first occurrence per run.

12. **Host-variable registry missing entry**: `_render_assignment` defaults `setter_type` to `'Object'`, which routes to the direct (non-guarded) form. The LLM receives a potentially-unsafe assignment but the prompt does not crash. Log DEBUG message.

13. **ComplexityInventory write failure**: if the output directory is unwritable, log ERROR but do not fail the conversion run. Telemetry is observational; its absence should not block code generation.

14. **Unknown pattern passed to `ComplexityInventory.record`**: raises `ValueError` immediately (programmer error, not runtime-data error). This catches typos in pattern-detector code.

15. **Composite-PK entity with `findById` call in LLM output**: not a conversion-time error — surfaces at Gate D compilation. The v1.3 warning in `_determine_pk_type` is the only mitigation available; v1.4 will resolve via `@IdClass` generation.

16. **Multiple `EXEC SQL` statements on the same source line**: some macro-preprocessed or hand-coded COBOL places multiple SQL statements on a single line. Each statement is telemetered as a separate event with the same `line` number but distinct `sql_text`. The full-`sql_text` dedup key (Patch 1) ensures no false deduplication. Operators reading the JSONL see two records with identical `line` and different `sql_text` — this is correct, not a bug. v1.4 may add a per-statement offset field if auto-correlation to IR nodes becomes needed; v1.3 does not attempt this.

### Logging Strategy (v1.3 additions)

| Condition | Level | Message Pattern |
|-----------|-------|-----------------|
| No PK detected for entity, fallback to first field | WARNING | `No primary key detected for entity '{entity}'; falling back to first field '{field_name}'. Consider explicit is_primary_key metadata.` |
| Composite PK on repository generation | WARNING | `Entity '{entity}' has composite primary key ({fields}). v1.3 generates JpaRepository with scalar PK type only; findById on this repository will not work. Tracked for v1.4 @IdClass generation.` |
| Entity field missing nullable flag | DEBUG | `Entity '{entity}' field '{field}' missing nullable flag; defaulting to True` (first occurrence per run) |
| Host-var registry missing entry | DEBUG | `Host variable '{host_var}' not found in registry; defaulting setter_type to Object` (first occurrence per run) |
| Bulk UPDATE detected | INFO | `Bulk UPDATE detected: {program}.{paragraph} on {table}; telemetered to bulk_updates.jsonl` |
| Pattern detected | INFO | `Complexity pattern '{pattern}' detected: {program}.{paragraph} line {line}` |
| Complexity inventory summary | INFO | `Complexity inventory: {bulk_update_count} bulk UPDATEs, {total_events} total patterns telemetered. See complexity_inventory.jsonl for details.` |
| Inventory write failure | ERROR | `Failed to write complexity inventory to {path}: {error}. Conversion continues; telemetry lost for this run.` |

## Testing Strategy

### Property-Based Tests (Hypothesis) — New for v1.3

- **Property 18 (superset matching):** Generate random `primary_key_columns` sets and random WHERE column sets with varying overlap. Assert single-row verdict iff WHERE is a superset of PK.
- **Property 19 (ValueError on missing PK):** Generate random `entity_def` dicts with and without `primary_key_fields`. Assert `_is_single_row_query` and `_classify_update` raise when missing, succeed when present.
- **Property 20 (null-guard):** Generate random (field.nullable, setter_type) combinations. Assert ternary guard iff both conditions match (nullable AND primitive); direct form otherwise.
- **Property 21 (PK basis line):** Generate random SELECT statements with varying INTO presence, single vs composite PKs, and PK-vs-non-PK WHERE. Assert exactly one PK basis line per SELECT, matching one of four documented patterns.
- **Property 22 (Performance note):** Generate random UPDATE statements with varying PK overlap. Assert Performance note iff bulk classification; absent otherwise.
- **Property 23 (inventory determinism):** Generate random event sequences. Call `write()` twice on separate inventory instances with the same events. Assert byte-identical output.
- **Property 24 (composite-PK warning):** Generate entities with various PK field counts (0, 1, 2, 3+). Assert WARNING emitted exactly once per composite-PK entity per run.

### Unit Tests (Example-Based) — New for v1.3

- `_determine_primary_keys` with: explicit is_primary_key metadata, pattern-matched PK, no PK detected (fallback to first field), empty fields list.
- `_is_single_row_query` with composite PK and WHERE containing all PK columns + extras (superset) → True.
- `_is_single_row_query` with composite PK and WHERE containing only some PK columns → False.
- `_is_single_row_query` with missing `primary_key_fields` attribute → ValueError.
- `_classify_update` with same cases as above for UPDATE statements.
- `_render_assignment`: nullable `Integer` → primitive `int` setter = null-guard with `0`.
- `_render_assignment`: nullable `String` → wrapper `String` setter = direct form.
- `_render_assignment`: non-nullable `Integer` → primitive `int` setter = direct form.
- `_render_assignment`: all primitive defaults (`int`, `long`, `double`, `float`, `boolean`, `short`, `byte`).
- `_render_pk_basis`: four documented cases (INTO, single-field PK, composite superset, non-PK WHERE).
- `_render_performance_note`: bulk UPDATE → emits note; targeted UPDATE → empty; non-UPDATE → empty.
- `ComplexityInventory.record`: unknown pattern → ValueError.
- `ComplexityInventory.write`: deduplication across duplicate events; deterministic ordering; empty event list produces empty files (not missing).
- `ComplexityInventory.write` — **long-prefix-collision test**: two events with identical `(program, paragraph, line, pattern)` and `sql_text` values that share the same first 200 characters but differ later (e.g., only the `WHERE` clause differs). Assert both events are retained in the output (no false dedup). Regression test for Patch 1.
- All 9 pattern detectors (CTE, subquery, MERGE, FETCH FIRST, WHERE CURRENT OF, DB2 functions, composite PK, indicator variables, bulk update) with positive and negative examples.

### Integration Tests — New for v1.3

- End-to-end conversion of a synthetic program with composite-PK entity: verify `Optional<Entity>` return type on the derived `findBy`, composite-PK WARNING in log, JPA mapping block renders `**PK basis**: Composite primary key ...`.
- End-to-end conversion with nullable-column SELECT: verify null-guarded assignment in the JPA mapping block and in the LLM-generated service code.
- End-to-end conversion with bulk UPDATE: verify `bulk_updates.jsonl` is written with correct content, Performance note appears in the prompt, fetch-mutate-save code is still generated.
- End-to-end conversion producing a full `complexity_inventory.jsonl`: verify all applicable patterns are telemetered, determinism across two runs, summary log line matches actual count.

### ORDINV Regression Test (R8 from v1.2) — Unchanged

Must still pass. v1.3 changes should not affect the `checkInventory` single-row, single-PK, nullable-column path — except that the JPA mapping block now includes the `**PK basis**:` line and the `AVAILABLE_QTY` assignment uses the null-guarded form if `AVAILABLE_QTY` is nullable in the DDL.

### New ORDINV-Adjacent Regression Test (v1.3)

A dedicated test using a synthetic program that exercises all three gotcha fixes:
1. Composite-PK entity (`OrderLineItem` with `ORDER_ID + LINE_NUMBER`)
2. Nullable column (`NOTE_TEXT VARCHAR(100) NULL`)
3. Bulk UPDATE (`UPDATE ORDER_LINE_ITEM SET STATUS = 'X' WHERE ORDER_DATE < :CUTOFF`)

Golden files:
- `OrderLineItemRepository.java` — contains `findByOrderIdAndLineNumber` returning `Optional<OrderLineItem>` + composite-PK warning log
- Prompt text — contains `**PK basis**: Composite primary key` line, null-guarded assignment for NOTE_TEXT, `**Performance note**:` line for bulk UPDATE
- `complexity_inventory.jsonl` — contains one `composite_pk` record and one `bulk_update` record

The test fails on any drift from the golden files.