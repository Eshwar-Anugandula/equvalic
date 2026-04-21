# Design Document: Authoritative Type Resolution

## Overview

This feature extends the IR schema with resolved type fields and makes the Analysis Engine's IREnricher the single authoritative source for COBOL-to-Java type resolution. The Conversion Engine's EVR becomes a trust-but-verify consumer that reads pre-resolved types directly from IR fields, only falling back to re-derivation when resolution confidence is below 0.8.

The design spans three layers:

1. **IR Schema Layer** (`ir-schema/ir_schema/`) — New fields on `IRField` and `IRFieldGroup` for type resolution metadata (`java_type`, `java_precision`, `java_scale`, `rounding_mode`, `resolution_source`, `resolution_confidence`), REDEFINES overlay data (`redefines_target`, `redefines_interpretations`), and OCCURS array metadata (`occurs_max`, `occurs_depending_on`). Validation rules enforce field constraints. Schema version bumps from 2.0 → 2.1.

2. **Analysis Engine Layer** (`Code_converter_analysis/.../core/ir_enricher.py`) — The IREnricher gains a `resolve_types()` pipeline that maps PIC/USAGE clauses to Java types deterministically, captures REDEFINES overlay interpretations with circular chain detection, and populates OCCURS metadata for both variable-length and fixed-length arrays.

3. **Conversion Engine Layer** (`code-converter-cobol-java/backend_conversion_engine/`) — The EVR trusts fields with confidence ≥ 0.8, re-derives for < 0.8, and circuit-breaks at 0.0 (→ `byte[]`). The Blueprint Planner generates typed getter/setter pairs for REDEFINES wrappers, and `List<T>` / `T[]` for variable/fixed OCCURS. Metrics are written to `resolution_metrics.json`.

### Key Design Decisions

| Decision | Rationale |
|---|---|
| Confidence threshold 0.8 for EVR trust | Balances trust in deterministic PIC/USAGE resolution (1.0) while catching heuristic-based (0.7) and degraded (0.5) resolutions for re-derivation |
| `byte[]` fallback for confidence 0.0 | Circular REDEFINES chains are unresolvable — raw bytes match COBOL's memory model and prevent infinite recursion |
| Target-field rounding mode with `DOWN` default | IBM Enterprise COBOL truncates by default (no `ROUNDED` phrase); `HALF_UP` only applies when explicitly specified in source |
| Getter + setter pairs for REDEFINES | COBOL REDEFINES is a memory overlay — write-back is required to keep aliased interpretations consistent |
| `T[]` for fixed OCCURS, `List<T>` for variable | Fixed arrays have compile-time size; variable arrays need runtime bounds checking against `occurs_max` |
| Schema version 2.0 → 2.1 | Additive fields with defaults preserve backward compatibility for readers, but the Conversion Engine requires 2.1 to guarantee type resolution fields are present |

## Architecture

```mermaid
flowchart TD
    subgraph Analysis_Engine["Analysis Engine"]
        ANTLR["ANTLR Parser"] --> AST["COBOL AST"]
        AST --> IRE["IREnricher"]
        IRE --> TR["resolve_types()"]
        IRE --> RR["resolve_redefines()"]
        IRE --> OR["resolve_occurs()"]
        TR --> IROut["IR JSON v2.1"]
        RR --> IROut
        OR --> IROut
    end

    subgraph IR_Schema["ir-schema Package"]
        IRF["IRField\n+ java_type\n+ java_precision\n+ java_scale\n+ rounding_mode\n+ resolution_source\n+ resolution_confidence\n+ redefines_target\n+ redefines_interpretations\n+ occurs_max\n+ occurs_depending_on"]
        IRFG["IRFieldGroup\n+ redefines_target\n+ redefines_interpretations\n+ occurs_max\n+ occurs_depending_on"]
        VAL["validators.py\n+ validate_type_resolution_fields()"]
        VER["version.py\nIR_SCHEMA_VERSION = 2.1\nMIN_SUPPORTED_VERSION = 2.1"]
    end

    subgraph Conversion_Engine["Conversion Engine"]
        ML["ManifestLoader\n_validate_ir_version()"] --> EVR["EVR\n(trust-but-verify)"]
        EVR -->|"conf >= 0.8"| TRUST["Use java_type directly"]
        EVR -->|"conf < 0.8"| REDERIVE["Re-derive from PIC"]
        EVR -->|"conf == 0.0"| CIRCUIT["byte[] fallback"]
        EVR --> BP["Blueprint Planner"]
        BP --> REDEF["REDEFINES wrapper\nget/set per interpretation"]
        BP --> OCCURS["OCCURS generation\nList<T> / T[]"]
        BP --> COMP3["COMP-3 BigDecimal\nprecision/scale/rounding"]
        EVR --> METRICS["resolution_metrics.json"]
    end

    IROut -->|"IR JSON"| ML
    IR_Schema -.->|"imported by"| Analysis_Engine
    IR_Schema -.->|"imported by"| Conversion_Engine
```


## Components and Interfaces

### Component 1: IR Schema Extensions (`ir-schema/ir_schema/models.py`)

**IRField additions** — Six type resolution fields and four structural fields added to the existing `@dataclass`:

```python
@dataclass
class IRField:
    # ... existing fields ...

    # Type resolution (Req 1)
    java_type: str = ""
    java_precision: Optional[int] = None
    java_scale: Optional[int] = None
    rounding_mode: Optional[str] = None
    resolution_source: str = ""
    resolution_confidence: float = 0.0

    # REDEFINES overlay (Req 2)
    redefines_target: Optional[str] = None
    redefines_interpretations: List[dict] = field(default_factory=list)

    # OCCURS array (Req 3)
    occurs_max: Optional[int] = None
    occurs_depending_on: Optional[str] = None
```

**IRFieldGroup additions** — Four structural fields:

```python
@dataclass
class IRFieldGroup:
    # ... existing fields ...

    # REDEFINES overlay (Req 2)
    redefines_target: Optional[str] = None
    redefines_interpretations: List[dict] = field(default_factory=list)

    # OCCURS array (Req 3)
    occurs_max: Optional[int] = None
    occurs_depending_on: Optional[str] = None
```

**Serialization** — `to_dict()` on `IRRecord._structure_to_dict()` must include all new fields. `IRProgram.from_dict()` → `_create_elementary_field()` must read them with defaults for missing keys.

### Component 2: IR Schema Validation (`ir-schema/ir_schema/validators.py`)

A new `validate_type_resolution_fields()` function is added and called from `validate_ir()`. It iterates all fields in all records and enforces:

| Rule | Condition | Error |
|---|---|---|
| Confidence range | `resolution_confidence < 0.0 or > 1.0` | `ValueError` |
| Resolution source enum | `resolution_source` not in `["pic_clause", "usage_clause", "naming_heuristic", "manual", ""]` | `ValueError` |
| Precision requires BigDecimal | `java_precision is not None and java_type != "BigDecimal"` | `ValueError` |
| Scale requires precision | `java_scale is not None and java_precision is None` | `ValueError` |
| Scale ≤ precision | `java_scale > java_precision` (both non-None) | `ValueError` |
| Rounding mode enum | `rounding_mode` not in `["HALF_UP", "HALF_DOWN", "HALF_EVEN", "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY", None]` | `ValueError` |
| ODO requires max | `occurs_depending_on is not None and occurs_max is None` | `ValueError` |
| Occurs max ≥ 1 | `occurs_max is not None and occurs_max < 1` | `ValueError` |
| REDEFINES interpretation keys | Each dict in `redefines_interpretations` must have exactly `interpretation_name`, `java_type`, `field_layout` | `ValueError` |

```python
VALID_RESOLUTION_SOURCES = {"pic_clause", "usage_clause", "naming_heuristic", "manual", ""}
VALID_ROUNDING_MODES = {"HALF_UP", "HALF_DOWN", "HALF_EVEN", "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY"}
REQUIRED_INTERP_KEYS = {"interpretation_name", "java_type", "field_layout"}

def validate_type_resolution_fields(ir_dict: dict) -> None:
    """Validate type resolution, REDEFINES, and OCCURS fields on all IR fields."""
    ...
```

### Component 3: IR Version Bump (`ir-schema/ir_schema/version.py`)

```python
IR_SCHEMA_VERSION = "2.1"
MIN_SUPPORTED_VERSION = "2.1"
```

The ManifestLoader's `_validate_ir_version()` already compares against `MIN_SUPPORTED_VERSION` using tuple comparison. No code change needed in ManifestLoader — only the constant values change.

### Component 4: IREnricher Type Resolution (`Code_converter_analysis/.../core/ir_enricher.py`)

Three new methods are added to the `IREnricher` class:

**`resolve_types(ir_program: dict) -> dict`** — Main entry point. Iterates all records and fields, dispatching to PIC/USAGE resolution rules:

```
PIC X(n)           → String,     pic_clause,    1.0
PIC 9(n) no V, ≤9  → Integer,    pic_clause,    1.0
PIC 9(n) no V, >9  → Long,       pic_clause,    1.0
PIC ...V...        → BigDecimal,  pic_clause,    1.0
PIC S9(n) no V, ≤9 → Integer,    pic_clause,    1.0
PIC S9(n) no V, >9 → Long,       pic_clause,    1.0
COMP-3             → BigDecimal,  usage_clause,  1.0  (+ precision/scale/rounding)
COMP / COMP-4 ≤9   → Integer,    usage_clause,  1.0
COMP / COMP-4 >9   → Long,       usage_clause,  1.0
COMP-5 ≤9          → Integer,    usage_clause,  1.0
COMP-5 >9          → Long,       usage_clause,  1.0
COMP-2             → Double,     usage_clause,  0.8  (+ WARNING log)
No PIC, no USAGE   → String,     naming_heuristic, 0.7
```

**`resolve_redefines(ir_program: dict) -> dict`** — For each field/group with a `redefines` clause:
- Sets `redefines_target` to the redefined field name
- Builds `redefines_interpretations` list with `{interpretation_name, java_type, field_layout}` per overlay
- Detects circular chains via a visited-set traversal; on cycle detection: logs WARNING, sets `resolution_confidence = 0.0`, skips processing

**`resolve_occurs(ir_program: dict) -> dict`** — For each field/group with OCCURS:
- Variable: sets `occurs_max = y`, `occurs_depending_on = z`; if controlling field `z` not found in same record → WARNING + `resolution_confidence = 0.5`
- Fixed: sets `occurs_max = n`, leaves `occurs_depending_on = None`

### Component 5: EVR Trust-But-Verify (`code-converter-cobol-java/.../core/generator.py`)

The existing `_map_field_to_java_type()` method is refactored into a trust-but-verify pattern:

```python
def _map_field_to_java_type(self, field: dict) -> str:
    java_type = field.get('java_type', '')
    confidence = field.get('resolution_confidence', 0.0)

    # Circuit breaker: confidence == 0.0 → unresolvable (circular REDEFINES)
    if confidence == 0.0 and java_type:
        logger.warning(f"Field '{field.get('name')}': confidence=0.0, "
                       "circular REDEFINES or unresolvable — assigned raw byte[]")
        self._evr_rederivation_count += 1
        return 'byte[]'

    # Trust path: confidence >= 0.8 and non-empty java_type
    if java_type and confidence >= 0.8:
        return java_type

    # Re-derive path: confidence < 0.8 or empty java_type
    rederived = self._rederive_from_pic(field)
    logger.warning(f"EVR_REDERIVATION: field='{field.get('name')}', "
                   f"analysis_type='{java_type}', rederived='{rederived}'")
    self._evr_rederivation_count += 1
    return rederived
```

A maximum REDEFINES traversal depth of 3 is enforced in `_rederive_from_pic()` to prevent infinite recursion on any residual circular chains.

### Component 6: COMP-3 Consumption

When `java_type == "BigDecimal"` and `java_precision is not None`, the code generator emits:

```java
private BigDecimal fieldName = BigDecimal.ZERO.setScale(java_scale, RoundingMode.DOWN);
```

Rounding mode for arithmetic operations uses the target-field rule: the `rounding_mode` of the left-hand-side field in a COMPUTE statement governs the operation. Default is `DOWN` (truncation) when no rounding mode is specified.

If `java_type == "BigDecimal"` but `java_precision is None`, an unscaled `BigDecimal` is generated with a WARNING log.

### Component 7: REDEFINES Wrapper Generation

The existing `_generate_redefines_classes()` method is enhanced to consume `redefines_interpretations` from IR fields. For each field with `redefines_target` set:

- If `redefines_interpretations` is non-empty: generate a wrapper class with one typed getter (`get<InterpretationName>()`) and one typed setter (`set<InterpretationName>(Type value)`) per interpretation entry
- If `redefines_interpretations` is empty but `redefines_target` is set: generate a `getRawBytes()` fallback accessor + WARNING log

Setter methods write back to the primary field (`redefines_target`) to maintain overlay consistency — matching COBOL's memory overlay semantics.

**Implementation Note — Java String Immutability:** Java `String` objects are immutable; you cannot write bytes at a specific offset into an existing `String`. When the primary field is represented as a `String`, the setter must construct a new string via `StringBuilder`, `char[]` buffer, or `substring()` concatenation and reassign the primary field reference. The recommended approach is to represent the primary memory of all REDEFINES blocks as `byte[]` internally — this is mutable in place, simplifies the generated code, and directly mimics COBOL's contiguous memory model. The typed getters then decode from `byte[]` and the typed setters encode back into `byte[]` at the correct offset and length.

### Component 8: OCCURS Array Generation

New logic in the Blueprint Planner:

| Condition | Generated Java |
|---|---|
| `occurs_max` set, `occurs_depending_on` set | `List<T>` with bounds check: `assert list.size() <= occurs_max` |
| `occurs_max` set, `occurs_depending_on` is None | `T[] field = new T[occurs_max]` |
| `occurs_depending_on` set but controlling field absent | Bounds check against `static final int MAX = occurs_max` + WARNING |

### Component 9: Resolution Metrics (`metrics/resolution_metrics.json`)

Written per program at the end of conversion:

```json
{
  "pic_clause": 42,
  "usage_clause": 8,
  "naming_heuristic": 3,
  "manual": 0,
  "empty": 1,
  "comp2_field_count": 2,
  "evr_rederivation_count": 4
}
```

When `evr_rederivation_count > 10`, a WARNING is logged recommending re-analysis.

## Data Models

### IRField Extended Schema

```python
@dataclass
class IRField:
    name: str
    type: IRFieldType
    level: int
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    pic: Optional[str] = None
    usage: Optional[str] = None
    is_signed: bool = False
    parent: Optional[str] = None
    value: Optional[Any] = None
    redefines: Optional[str] = None       # existing — raw COBOL clause
    occurs: Optional[int] = None          # existing — raw COBOL clause
    occurs_depending: Optional[str] = None # existing — raw COBOL clause
    indexed_by: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    # === NEW: Type Resolution (Req 1) ===
    java_type: str = ""                              # Resolved Java type name
    java_precision: Optional[int] = None             # BigDecimal total digits
    java_scale: Optional[int] = None                 # BigDecimal decimal digits
    rounding_mode: Optional[str] = None              # Java RoundingMode enum name
    resolution_source: str = ""                      # How type was resolved
    resolution_confidence: float = 0.0               # 0.0–1.0 confidence

    # === NEW: REDEFINES Overlay (Req 2) ===
    redefines_target: Optional[str] = None           # Name of redefined field
    redefines_interpretations: List[dict] = field(default_factory=list)

    # === NEW: OCCURS Array (Req 3) ===
    occurs_max: Optional[int] = None                 # Max array size
    occurs_depending_on: Optional[str] = None        # Controlling field name
```

### IRFieldGroup Extended Schema

```python
@dataclass
class IRFieldGroup:
    name: str
    level: int
    children: List[Union[IRFieldGroup, IRField]] = field(default_factory=list)
    parent: Optional[str] = None
    redefines: Optional[str] = None
    occurs: Optional[int] = None
    occurs_depending: Optional[str] = None
    indexed_by: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    # === NEW: REDEFINES Overlay (Req 2) ===
    redefines_target: Optional[str] = None
    redefines_interpretations: List[dict] = field(default_factory=list)

    # === NEW: OCCURS Array (Req 3) ===
    occurs_max: Optional[int] = None
    occurs_depending_on: Optional[str] = None
```

### REDEFINES Interpretation Entry Schema

Each entry in `redefines_interpretations` is a dict with exactly three required keys:

```python
{
    "interpretation_name": str,  # e.g., "AsDate", "AsNumeric"
    "java_type": str,            # e.g., "LocalDate", "BigDecimal"
    "field_layout": str          # e.g., "PIC X(8)", "PIC 9(5)V99"
}
```

### Resolution Metrics Schema

```python
{
    "pic_clause": int,
    "usage_clause": int,
    "naming_heuristic": int,
    "manual": int,
    "empty": int,
    "comp2_field_count": int,
    "evr_rederivation_count": int
}
```

### Version Constants

```python
# ir-schema/ir_schema/version.py
IR_SCHEMA_VERSION = "2.1"
MIN_SUPPORTED_VERSION = "2.1"
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: IRField round-trip serialization

*For any* valid `IRField` instance with arbitrary values in `java_type`, `java_precision`, `java_scale`, `rounding_mode`, `resolution_source`, `resolution_confidence`, `redefines_target`, `redefines_interpretations`, `occurs_max`, and `occurs_depending_on`, serializing via `to_dict` then deserializing via `from_dict` shall produce an `IRField` with identical values for all ten new fields.

**Validates: Requirements 1.7, 1.8, 14.1**

### Property 2: IRFieldGroup round-trip serialization

*For any* valid `IRFieldGroup` instance with arbitrary values in `redefines_target`, `redefines_interpretations`, `occurs_max`, and `occurs_depending_on`, serializing via `to_dict` then deserializing via `from_dict` shall produce an `IRFieldGroup` with identical values for all four new fields.

**Validates: Requirements 2.3, 2.4, 14.2**

### Property 3: Validation rejects invalid confidence values

*For any* IR field dict where `resolution_confidence` is a float outside the range [0.0, 1.0], calling `validate_type_resolution_fields` shall raise a `ValueError`.

**Validates: Requirements 4.2**

### Property 4: Validation rejects invalid field constraint combinations

*For any* IR field dict that violates one of the following constraints — `resolution_source` not in the valid enum set, `java_precision` set with `java_type != "BigDecimal"`, `java_scale` set without `java_precision`, `java_scale > java_precision`, `rounding_mode` not in valid Java RoundingMode values, `occurs_depending_on` set without `occurs_max`, or `occurs_max < 1` — calling `validate_type_resolution_fields` shall raise a `ValueError`.

**Validates: Requirements 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9**

### Property 5: Validation rejects invalid REDEFINES interpretation entries

*For any* IR field dict where `redefines_interpretations` contains a dict missing any of the three required keys (`interpretation_name`, `java_type`, `field_layout`), calling `validate_type_resolution_fields` shall raise a `ValueError`.

**Validates: Requirements 2.6**

### Property 6: PIC clause type resolution

*For any* IRField with a PIC clause, the IREnricher shall set `java_type` according to the PIC pattern: `X` → `"String"`, `9` without `V` and ≤9 digits → `"Integer"`, `9` without `V` and >9 digits → `"Long"`, any PIC containing `V` → `"BigDecimal"`, `S9` without `V` and ≤9 digits → `"Integer"`, `S9` without `V` and >9 digits → `"Long"`. In all cases, `resolution_source` shall be `"pic_clause"` and `resolution_confidence` shall be `1.0`.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

### Property 7: USAGE clause type resolution

*For any* IRField with a USAGE clause, the IREnricher shall set `java_type` according to the USAGE type: COMP-3 → `"BigDecimal"` with `java_precision`, `java_scale`, and `rounding_mode = "HALF_UP"`; COMP/COMP-4 with ≤9 digits → `"Integer"`, >9 digits → `"Long"`; COMP-5 same as COMP/COMP-4; COMP-2 → `"Double"` with `resolution_confidence = 0.8`. In all cases, `resolution_source` shall be `"usage_clause"`.

**Validates: Requirements 5.6, 5.9, 5.10, 5.11, 5.12**

### Property 8: Fallback type resolution for fields without PIC or USAGE

*For any* IRField with no PIC clause and no USAGE clause, the IREnricher shall set `java_type` to `"String"`, `resolution_source` to `"naming_heuristic"`, and `resolution_confidence` to `0.7`.

**Validates: Requirements 5.7**

### Property 9: IREnricher resolves all fields

*For any* IR program with one or more IRRecords containing IRFields, after the IREnricher runs `resolve_types()`, every IRField shall have a non-empty `java_type` and a non-empty `resolution_source`.

**Validates: Requirements 5.8**

### Property 10: REDEFINES resolution populates target and interpretations

*For any* IRField or IRFieldGroup with a `redefines` clause, after the IREnricher runs `resolve_redefines()`, `redefines_target` shall be set to the name of the redefined field, and each entry in `redefines_interpretations` shall contain exactly the keys `interpretation_name`, `java_type`, and `field_layout`.

**Validates: Requirements 2.5, 6.1, 6.2**

### Property 11: REDEFINES creates one interpretation per distinct layout

*For any* REDEFINES group containing multiple elementary fields with different PIC clauses, the IREnricher shall create exactly one interpretation entry per distinct field layout.

**Validates: Requirements 6.3**

### Property 12: Variable OCCURS resolution

*For any* IRField or IRFieldGroup with an `OCCURS x TO y DEPENDING ON z` clause, after the IREnricher runs `resolve_occurs()`, `occurs_max` shall equal `y` and `occurs_depending_on` shall equal `z`.

**Validates: Requirements 3.5, 3.6, 7.1**

### Property 13: Fixed OCCURS resolution

*For any* IRField or IRFieldGroup with a fixed `OCCURS n TIMES` clause (no DEPENDING ON), after the IREnricher runs `resolve_occurs()`, `occurs_max` shall equal `n` and `occurs_depending_on` shall be `None`.

**Validates: Requirements 5.14, 7.3**

### Property 14: EVR trust-but-verify type selection

*For any* IR field dict, the EVR shall return the correct Java type based on confidence: when `resolution_confidence >= 0.8` and `java_type` is non-empty, return `java_type` directly; when `resolution_confidence < 0.8` (but > 0.0) or `java_type` is empty, re-derive from PIC clause and return the re-derived type; when `resolution_confidence == 0.0`, return `"byte[]"` without re-derivation.

**Validates: Requirements 8.1, 8.2, 8.2a, 8.3**

### Property 15: EVR rederivation count accuracy

*For any* program processed by the EVR, the recorded `evr_rederivation_count` shall equal the number of fields where the EVR did not use the analysis engine's `java_type` directly (i.e., fields that triggered re-derivation or circuit-breaker fallback).

**Validates: Requirements 8.4**

### Property 16: COMP-3 BigDecimal initialization

*For any* IR field with `java_type == "BigDecimal"` and `java_precision` set to a non-None value, the generated Java code shall contain a `BigDecimal.ZERO.setScale(java_scale, RoundingMode.<rounding_mode>)` initialization where `java_scale` and `rounding_mode` match the IR field values.

**Validates: Requirements 9.1**

### Property 17: Target-field rounding mode precedence

*For any* COMPUTE statement involving BigDecimal fields, the generated arithmetic code shall use the target field's `rounding_mode`. When no target field rounding mode is available, the default shall be `DOWN`.

**Validates: Requirements 9.2**

### Property 18: REDEFINES wrapper getter/setter generation

*For any* IR field with `redefines_target` set and `redefines_interpretations` containing one or more entries, the generated Java wrapper class shall contain exactly one `get<InterpretationName>()` getter and one `set<InterpretationName>(Type)` setter per interpretation entry, where the method names derive from `interpretation_name` (PascalCase) and the types match `java_type`.

**Validates: Requirements 10.1, 10.2, 10.4**

### Property 19: Variable OCCURS generates List with bounds checking

*For any* IR field with `occurs_depending_on` set to a non-None value, the generated Java code shall declare a `List<T>` field (where T is the field's `java_type`) and include bounds-checking logic asserting `list.size() <= occurs_max`.

**Validates: Requirements 11.1, 11.2, 11.3**

### Property 20: Fixed OCCURS generates T[] array

*For any* IR field with `occurs_max` set and `occurs_depending_on` as `None`, the generated Java code shall declare a `T[]` array field of size `occurs_max`.

**Validates: Requirements 11.4**

### Property 21: IR version rejection

*For any* IR JSON with `ir_schema_version` below `"2.1"`, the ManifestLoader's `_validate_ir_version()` shall raise an `IRVersionError`.

**Validates: Requirements 12.1**

### Property 22: Resolution metrics contain all required keys

*For any* program processed by the Conversion Engine, the generated `resolution_metrics.json` shall contain all required keys (`pic_clause`, `usage_clause`, `naming_heuristic`, `manual`, `empty`, `comp2_field_count`, `evr_rederivation_count`) with integer values, and the sum of source counts shall equal the total number of fields processed.

**Validates: Requirements 13.1, 13.2**

## Error Handling

### IR Schema Validation Errors

| Error Condition | Exception | Recovery |
|---|---|---|
| `resolution_confidence` outside [0.0, 1.0] | `ValueError` | Reject IR at load time; program marked FAILED |
| `resolution_source` not in valid enum | `ValueError` | Reject IR at load time |
| `java_precision` set on non-BigDecimal | `ValueError` | Reject IR at load time |
| `java_scale` without `java_precision` | `ValueError` | Reject IR at load time |
| `java_scale > java_precision` | `ValueError` | Reject IR at load time |
| `rounding_mode` not in Java RoundingMode enum | `ValueError` | Reject IR at load time |
| `occurs_depending_on` without `occurs_max` | `ValueError` | Reject IR at load time |
| `occurs_max < 1` | `ValueError` | Reject IR at load time |
| REDEFINES interpretation missing required keys | `ValueError` | Reject IR at load time |
| IR version below 2.1 | `IRVersionError` | Reject IR; log error recommending re-analysis |

### IREnricher Errors

| Error Condition | Handling |
|---|---|
| Circular REDEFINES chain detected | Log WARNING with field names in cycle; set `resolution_confidence = 0.0`; skip processing |
| OCCURS DEPENDING ON controlling field not found | Log WARNING; set `resolution_confidence = 0.5` |
| COMP-2 field encountered | Log WARNING about floating-point precision risk |
| Unrecognized PIC/USAGE pattern | Fall back to `String`, `naming_heuristic`, confidence `0.7` |

### EVR Errors

| Error Condition | Handling |
|---|---|
| `resolution_confidence == 0.0` | Circuit breaker: assign `byte[]`, log WARNING, no re-derivation |
| `resolution_confidence < 0.8` | Re-derive from PIC clause; log `EVR_REDERIVATION` WARNING |
| Empty `java_type` | Re-derive from PIC clause; log `EVR_REDERIVATION` WARNING |
| REDEFINES traversal depth > 3 during re-derivation | Abort traversal; assign `byte[]` |
| `evr_rederivation_count > 10` | Log WARNING recommending re-analysis |

### Code Generation Errors

| Error Condition | Handling |
|---|---|
| `BigDecimal` without `java_precision` | Generate unscaled `BigDecimal`; log WARNING |
| `redefines_target` set but `redefines_interpretations` empty | Generate `getRawBytes()` fallback; log WARNING |
| `occurs_depending_on` controlling field absent from Java class | Use `static final int` constant for bounds; log WARNING |

## Testing Strategy

### Property-Based Testing

Property-based tests use the `hypothesis` library (Python) with a minimum of 100 iterations per property. Each test is tagged with a comment referencing the design property:

```python
# Feature: authoritative-type-resolution, Property 1: IRField round-trip serialization
```

The following properties are implemented as property-based tests:

| Property | Test Focus | Generator Strategy |
|---|---|---|
| 1: IRField round-trip | Serialize/deserialize preserves all 10 new fields | Generate random IRField instances with valid field combinations |
| 2: IRFieldGroup round-trip | Serialize/deserialize preserves 4 new fields | Generate random IRFieldGroup instances |
| 3: Invalid confidence rejection | Validator rejects out-of-range confidence | Generate floats outside [0.0, 1.0] |
| 4: Invalid constraint rejection | Validator rejects invalid field combinations | Generate IR dicts with one invalid constraint each |
| 5: Invalid REDEFINES keys | Validator rejects incomplete interpretation dicts | Generate dicts with missing required keys |
| 6: PIC clause resolution | IREnricher maps PIC patterns correctly | Generate random PIC clauses (X, 9, S9, V combinations) |
| 7: USAGE clause resolution | IREnricher maps USAGE types correctly | Generate random USAGE clauses (COMP-3, COMP, COMP-4, COMP-5, COMP-2) |
| 8: Fallback resolution | No PIC/USAGE → String, naming_heuristic, 0.7 | Generate fields with no PIC and no USAGE |
| 9: All fields resolved | Every field has non-empty java_type after enrichment | Generate random IR programs |
| 10: REDEFINES target + interpretations | Enricher populates redefines_target and valid interpretations | Generate fields with redefines clauses |
| 11: Distinct layouts | One interpretation per distinct PIC layout | Generate REDEFINES groups with varying PIC clauses |
| 12: Variable OCCURS | occurs_max and occurs_depending_on set correctly | Generate OCCURS DEPENDING ON clauses |
| 13: Fixed OCCURS | occurs_max set, occurs_depending_on None | Generate fixed OCCURS clauses |
| 14: EVR trust-but-verify | Correct type returned based on confidence threshold | Generate fields with varying confidence levels |
| 15: Rederivation count | Count matches actual rederivation events | Generate programs with mixed confidence fields |
| 16: COMP-3 initialization | BigDecimal setScale code generated correctly | Generate BigDecimal fields with precision/scale |
| 17: Target-field rounding | Target field rounding mode used in arithmetic | Generate COMPUTE statements with BigDecimal fields |
| 18: REDEFINES getters/setters | Correct getter/setter pairs generated | Generate fields with redefines_interpretations |
| 19: Variable OCCURS → List | List<T> with bounds checking generated | Generate fields with occurs_depending_on |
| 20: Fixed OCCURS → T[] | T[] array of correct size generated | Generate fields with occurs_max only |
| 21: Version rejection | IRVersionError for versions below 2.1 | Generate version strings below 2.1 |
| 22: Metrics keys | All required keys present with correct types | Generate programs and check metrics output |

### Unit Tests

Unit tests complement property tests by covering specific examples and edge cases:

| Test | Focus |
|---|---|
| New field defaults | All 10 IRField and 4 IRFieldGroup new fields have correct defaults (Req 1.1–1.6, 2.1–2.4, 3.1–3.4) |
| COMP-2 warning log | COMP-2 field triggers WARNING log message (Req 5.13) |
| Circular REDEFINES detection | Circular chain sets confidence=0.0 and logs WARNING (Req 6.4) |
| Missing controlling field | ODO with absent controlling field sets confidence=0.5 (Req 7.2) |
| EVR circuit breaker | confidence=0.0 returns byte[] without re-derivation (Req 8.2a) |
| BigDecimal without precision | Generates unscaled BigDecimal + WARNING (Req 9.3) |
| Empty interpretations fallback | getRawBytes() generated when interpretations empty (Req 10.3) |
| Absent controlling field fallback | Static constant bounds check when controlling field missing (Req 11.5) |
| Version constants | IR_SCHEMA_VERSION == "2.1", MIN_SUPPORTED_VERSION == "2.1" (Req 12.2, 12.3) |
| High rederivation WARNING | evr_rederivation_count > 10 triggers WARNING (Req 13.3) |

### Test Configuration

- Property-based testing library: `hypothesis` (Python)
- Minimum iterations per property: 100 (configured via `@settings(max_examples=100)`)
- Test files:
  - `ir-schema/tests/test_type_resolution_properties.py` — Properties 1–5 (schema layer)
  - `Code_converter_analysis/.../tests/test_ir_enricher_properties.py` — Properties 6–13 (analysis layer)
  - `code-converter-cobol-java/.../tests/test_evr_properties.py` — Properties 14–22 (conversion layer)
- Each property test is tagged: `# Feature: authoritative-type-resolution, Property N: <title>`
