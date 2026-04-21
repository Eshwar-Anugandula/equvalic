# Design Document: Shared IR Schema

## Overview

This design addresses two sequenced initiatives for the COBOL-to-Java conversion platform's IR layer:

**Step 1 — Fallback Path Hardening:** The `build_from_ast_fallback()` method in the Enhanced Variable Registry silently produces degraded IR. We add WARNING-level logging with `IR_FALLBACK` marker, quality metadata flags (`ir_source`, `ir_quality`) on the IR dict, and an automatic stop-ship gate in the conversion engine pipeline so fallback-sourced conversions are routed to manual review.

**Step 2 — Shared IR Schema Package:** Both engines maintain duplicate `ir_model_v2.py` files that have already drifted (the conversion engine has `IRRewriteStatement`, `IRDeleteStatement`, and `from_dict()` on `IRProgram` that the analysis engine lacks). A new `ir-schema/` Python package at the repo root becomes the single source of truth. Migration is sequenced so each step is independently deployable.

### Key Design Decisions

1. **Metadata flags on the IR dict, not on dataclass fields** — `ir_source` and `ir_quality` are set on the dict returned by `build_from_ast_fallback()`, not as new dataclass attributes. This avoids changing the IR model for a quality-gate concern and keeps the fallback fix (Step 1) independent of the schema package (Step 2).

2. **Superset model in shared package** — The shared `ir_schema.models` will contain the union of both engines' models (including `IRRewriteStatement`, `IRDeleteStatement`, `IRProgram.from_dict()`). This ensures zero behaviour change for both consumers.

3. **Version validation is opt-in until migration step 5** — The conversion engine accepts IR with or without `ir_schema_version` until the final migration step enables `IRVersionError` rejection. This allows the analysis engine to be deployed with version stamping before the conversion engine enforces it.

4. **`ir-schema` is an editable local package** — Both engines add `ir-schema` as an editable dependency (`-e ../../ir-schema` or equivalent path dep in `pyproject.toml`). No PyPI publishing needed.

## Architecture

```mermaid
graph TD
    subgraph "Repository Root"
        IR["ir-schema/<br/>ir_schema/models.py<br/>ir_schema/version.py<br/>ir_schema/validators.py<br/>pyproject.toml"]
    end

    subgraph "Analysis Engine"
        AE_BUILDER["antlr_ir_builder.py<br/>ir_builder.py"]
        AE_BUILDER -->|"from ir_schema.models import *"| IR
        AE_BUILDER -->|"stamps ir_schema_version"| IR_JSON["IR.json"]
    end

    subgraph "Conversion Engine"
        CE_LOADER["manifest_loader.py<br/>load_ir_files()"]
        CE_GEN["generator.py<br/>ConversionEngine"]
        CE_EVR["enhanced_variable_registry.py<br/>build_from_ast_fallback()"]
        
        CE_LOADER -->|"from ir_schema.validators import validate_ir"| IR
        CE_LOADER -->|"from ir_schema.version import MIN_SUPPORTED_VERSION"| IR
        CE_LOADER -->|"reads"| IR_JSON
        CE_LOADER --> CE_GEN
        CE_GEN -->|"checks ir_source == fallback"| STOP_SHIP["stop_ship=True"]
        CE_EVR -->|"sets ir_source, ir_quality"| FALLBACK_IR["Fallback IR dict"]
    end
```

### Migration Sequence

```mermaid
sequenceDiagram
    participant S1 as Step 1: Create ir-schema
    participant S2 as Step 2: Migrate Analysis Engine
    participant S3 as Step 3: Migrate Conversion Engine
    participant S4 as Step 4: Add ir_schema_version
    participant S5 as Step 5: Enable version validation

    Note over S1: Create package, copy superset model
    Note over S1: Both engines still use local copies
    S1->>S2: Analysis engine imports from ir_schema
    Note over S2: Delete local ir_model_v2.py from analysis engine
    S2->>S3: Conversion engine imports from ir_schema
    Note over S3: Delete local ir_model_v2.py from conversion engine
    S3->>S4: Analysis engine stamps ir_schema_version
    Note over S4: Conversion engine accepts with or without version
    S4->>S5: Conversion engine enforces MIN_SUPPORTED_VERSION
    Note over S5: IRVersionError on old/missing versions
```

## Components and Interfaces

### Component 1: Fallback Path Hardening (Step 1 — Requirements 1, 2, 3)

**File:** `code-converter-cobol-java/backend_conversion_engine/core/enhanced_variable_registry.py`

Changes to `EnhancedVariableRegistry.build_from_ast_fallback()`:

```python
@classmethod
def build_from_ast_fallback(cls, ast_json: Dict[str, Any], program_name: str = None) -> 'EnhancedVariableRegistry':
    safe_name = program_name or "UNKNOWN"
    logger.warning(
        f"IR_FALLBACK: analysis engine IR was missing or empty for program '{safe_name}'. "
        f"Output quality will be degraded."
    )
    registry = cls()
    # ... existing field extraction logic ...
    
    # Set quality metadata on the registry's IR dict representation
    registry._fallback_metadata = {
        "ir_source": "fallback",
        "ir_quality": "degraded",
    }
    registry._is_finalized = True
    return registry
```

The `_fallback_metadata` dict is merged into the IR data dict when the EVR is serialized via `to_dict()`, or the caller reads it after construction.

**File:** `code-converter-cobol-java/backend_conversion_engine/core/generator.py`

Stop-ship check in the Phase 0 EVR-building loop or at the start of `generate_services()`:

```python
# In the per-program IR processing loop
if ir_data.get('ir_source') == 'fallback':
    result.stop_ship = True
    result.stop_ship_reason = (
        "Conversion used fallback IR — analysis engine IR was missing. "
        "Manual review required."
    )
```

### Component 2: Shared IR Schema Package (Step 2 — Requirements 4, 9)

**Package location:** `ir-schema/` at repository root.

```
ir-schema/
├── pyproject.toml
├── ir_schema/
│   ├── __init__.py
│   ├── models.py        # Canonical IR model classes (superset)
│   ├── version.py        # IR_SCHEMA_VERSION, MIN_SUPPORTED_VERSION
│   └── validators.py     # validate_ir() function
```

**`ir_schema/version.py`:**
```python
IR_SCHEMA_VERSION = "2.0"
MIN_SUPPORTED_VERSION = "2.0"
```

**`ir_schema/validators.py`:**
```python
def validate_ir(ir_dict: dict) -> None:
    """Validate an IR dict against the schema. Raises ValueError on failure."""
    required_fields = ["program_name", "ir_schema_version", "data_model"]
    for field in required_fields:
        if field not in ir_dict:
            raise ValueError(f"IR validation failed: missing required field '{field}'")
    
    data_model = ir_dict.get("data_model", {})
    records = data_model.get("records", [])
    if records is not None:
        for i, record in enumerate(records):
            if not isinstance(record, dict):
                raise ValueError(f"IR validation failed: data_model.records[{i}] is not a dict")
```

**`ir_schema/models.py`:** Contains the full superset of IR model classes extracted from both engines' `ir_model_v2.py`. This includes all classes listed in Requirement 4.2 plus `IRRewriteStatement`, `IRDeleteStatement`, and `IRProgram.from_dict()`.

### Component 3: Analysis Engine Migration (Step 2 — Requirements 5, 7)

**Files changed:**
- `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/core/ir_model_v2.py` — deleted (replaced by import from `ir_schema.models`)
- `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/core/antlr_ir_builder.py` — imports changed to `from ir_schema.models import *`
- `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/modules/analysis/core/ir_builder.py` — after `dataclass_to_dict(ir)`, stamp `ir_dict['ir_schema_version'] = IR_SCHEMA_VERSION`

### Component 4: Conversion Engine Migration (Step 2 — Requirements 6, 8)

**Files changed:**
- `code-converter-cobol-java/backend_conversion_engine/core/ir_model_v2.py` — deleted (replaced by import from `ir_schema.models`)
- All files importing from `core.ir_model_v2` — imports changed to `from ir_schema.models import *`
- `code-converter-cobol-java/backend_conversion_engine/core/manifest_loader.py` — version validation added to `load_ir_files()`:

```python
from ir_schema.version import MIN_SUPPORTED_VERSION
from ir_schema.validators import validate_ir

class IRVersionError(Exception):
    pass

# In load_ir_files(), after loading each IR dict:
version = ir_dict.get('ir_schema_version', '0.0')
if tuple(map(int, version.split('.'))) < tuple(map(int, MIN_SUPPORTED_VERSION.split('.'))):
    raise IRVersionError(
        f"IR schema version {version} is below minimum supported version "
        f"{MIN_SUPPORTED_VERSION}. Re-run analysis engine."
    )
validate_ir(ir_dict)
```


## Data Models

### IR Quality Metadata (Step 1)

Added to the IR program dict (not to the dataclass) by the fallback path:

| Field | Type | Values | Set By |
|-------|------|--------|--------|
| `ir_source` | `str` | `"fallback"` or absent | `build_from_ast_fallback()` |
| `ir_quality` | `str` | `"degraded"` or absent | `build_from_ast_fallback()` |

### Stop-Ship Fields on Conversion Result

| Field | Type | Default | Set By |
|-------|------|---------|--------|
| `stop_ship` | `bool` | `False` | `ConversionEngine` when `ir_source == "fallback"` |
| `stop_ship_reason` | `str` | `""` | `ConversionEngine` with explanation string |

### IR Schema Version Field (Step 2)

Added to the top-level IR JSON dict by the analysis engine's IR builder:

| Field | Type | Example | Set By |
|-------|------|---------|--------|
| `ir_schema_version` | `str` | `"2.0"` | `ir_builder.py` after `dataclass_to_dict()` |

### Shared IR Model Classes (Superset)

The `ir_schema.models` module exports these classes (union of both engines):

**Enums:** `IRFieldType`, `IRFileRole`, `IRFileOrganization`, `IRAccessMode`, `IRExpressionType`, `IRStatementType`

**Data Division:**
- `IRField` — elementary field with PIC, usage, value, occurs, redefines
- `IRFieldGroup` — group-level field containing children
- `IRCondition` — 88-level condition with parent field linking
- `IRRecord` — top-level record (01-level) with structure tree
- `IRFileDescriptor` — FD entry with file organization and access mode

**Procedure Division:**
- `IRExpression`, `IRLiteral`, `IRIdentifier`, `IRBinaryOperation`, `IRUnaryOperation`, `IRFunctionCall`, `IRConditionName`
- `IRStatement`, `IRMoveStatement`, `IRMoveCorrespondingStatement`, `IRComputeStatement`, `IRPerformStatement`, `IRIfStatement`, `IRWhenClause`, `IREvaluateStatement`, `IRCallStatement`, `IRDisplayStatement`, `IRFileIOStatement`, `IRReadStatement`, `IRWriteStatement`, `IRRewriteStatement`, `IRDeleteStatement`
- `IRParagraph`, `IRSection`, `IRControlFlow`

**Top-Level:**
- `IRProgram` — complete program IR with `to_dict()` and `from_dict()` class method
- `IRDependencyGraph` — inter-program dependency tracking

### Version Constants

| Constant | Value | Location |
|----------|-------|----------|
| `IR_SCHEMA_VERSION` | `"2.0"` | `ir_schema/version.py` |
| `MIN_SUPPORTED_VERSION` | `"2.0"` | `ir_schema/version.py` |

### IRVersionError Exception

```python
class IRVersionError(Exception):
    """Raised when IR schema version is below MIN_SUPPORTED_VERSION."""
    pass
```

Defined in `ir_schema/validators.py` and importable from `ir_schema`.


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Fallback log message contains all required markers

*For any* program name string (including None), when `build_from_ast_fallback()` is invoked, the emitted WARNING log message shall contain the string `"IR_FALLBACK"`, the effective program name (or `"UNKNOWN"` when None), `"analysis engine IR was missing or empty"`, and `"Output quality will be degraded"`.

**Validates: Requirements 1.1, 1.2, 1.3**

### Property 2: Fallback IR carries quality metadata

*For any* AST dict input, when `build_from_ast_fallback()` produces output, the resulting metadata shall have `ir_source == "fallback"` and `ir_quality == "degraded"`.

**Validates: Requirements 2.1, 2.2**

### Property 3: Normal IR path does not set fallback metadata

*For any* valid IRProgram produced through the normal `AntlrIrBuilder.build()` path, the serialized IR dict shall not contain `ir_source` set to `"fallback"`.

**Validates: Requirements 2.3**

### Property 4: Stop-ship is set for fallback IR and not for normal IR

*For any* IR dict, if `ir_source == "fallback"` then the stop-ship check shall set `stop_ship = True` and `stop_ship_reason` shall contain `"fallback IR"` and `"Manual review required"`. If `ir_source` is not `"fallback"`, the stop-ship check shall not set `stop_ship = True` based on `ir_source`.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 5: validate_ir rejects dicts missing required fields

*For any* dict that is missing one or more of the required top-level fields (`program_name`, `ir_schema_version`, `data_model`), `validate_ir()` shall raise a `ValueError` whose message contains the name of the missing field.

**Validates: Requirements 9.1, 9.2**

### Property 6: validate_ir rejects invalid records entries

*For any* dict where `data_model["records"]` contains a non-dict entry, `validate_ir()` shall raise a `ValueError`.

**Validates: Requirements 9.3**

### Property 7: IRProgram serialization round-trip passes validation

*For any* valid `IRProgram` object (with `ir_schema_version` stamped), serializing via `to_dict()` and then passing the result to `validate_ir()` shall succeed without error.

**Validates: Requirements 9.4**

### Property 8: Shared model produces identical dict output

*For any* valid `IRProgram` constructed with arbitrary field values, the `to_dict()` output from the shared `ir_schema.models.IRProgram` shall be identical to the `to_dict()` output from the original local `IRProgram` class (given the same input data).

**Validates: Requirements 5.3, 6.3**

### Property 9: Version validation rejects old versions

*For any* version string that is numerically below `MIN_SUPPORTED_VERSION`, the version check shall raise `IRVersionError` with a message containing the actual version, the minimum version, and `"Re-run analysis engine"`.

**Validates: Requirements 8.3**

### Property 10: Version validation accepts valid versions and calls validate_ir

*For any* IR dict with `ir_schema_version` at or above `MIN_SUPPORTED_VERSION` and valid structure, the version check shall not raise `IRVersionError` and shall proceed to call `validate_ir()`.

**Validates: Requirements 8.4**

### Property 11: IR output carries schema version

*For any* IR output produced by the analysis engine's IR builder, the top-level dict shall contain `ir_schema_version` equal to the current `IR_SCHEMA_VERSION` constant.

**Validates: Requirements 7.1, 7.3**

### Property 12: Pre-step-5 backward compatibility

*For any* IR dict (with or without `ir_schema_version`), the conversion engine's loader (before step 5 is enabled) shall accept the IR without raising `IRVersionError`.

**Validates: Requirements 10.4**

## Error Handling

| Scenario | Behaviour | Component |
|----------|-----------|-----------|
| `build_from_ast_fallback()` field extraction fails | Logs warning, returns empty finalized registry with `ir_source=fallback`, `ir_quality=degraded` | EVR |
| `ir_schema_version` missing from IR dict | Treated as `"0.0"` by version check | Manifest Loader |
| `ir_schema_version` below `MIN_SUPPORTED_VERSION` | Raises `IRVersionError` with actionable message | Manifest Loader |
| `validate_ir()` finds missing required field | Raises `ValueError` naming the missing field | ir_schema validators |
| `validate_ir()` finds invalid `records` entry | Raises `ValueError` describing the invalid entry | ir_schema validators |
| Shared package not installed | Standard Python `ImportError` — caught at startup | Both engines |
| `program_name` is None in fallback | Uses `"UNKNOWN"` in log message | EVR |

## Testing Strategy

### Property-Based Testing

**Library:** `hypothesis` (already used in the project's test suite)

**Configuration:** Each property test runs a minimum of 100 iterations via `@settings(max_examples=100)`.

**Tag format:** Each test is tagged with a comment: `# Feature: shared-ir-schema, Property {N}: {title}`

Each correctness property above maps to exactly one Hypothesis property-based test:

| Property | Test Function | Strategy |
|----------|--------------|----------|
| P1: Fallback log markers | `test_fallback_log_contains_markers` | Generate random program name strings (including None) |
| P2: Fallback metadata | `test_fallback_ir_carries_metadata` | Generate random AST dicts |
| P3: Normal IR no fallback | `test_normal_ir_no_fallback_metadata` | Generate random valid IRProgram instances |
| P4: Stop-ship logic | `test_stop_ship_fallback_logic` | Generate random IR dicts with/without `ir_source=fallback` |
| P5: validate_ir rejects missing fields | `test_validate_ir_rejects_missing_fields` | Generate valid IR dicts, then remove one required field |
| P6: validate_ir rejects invalid records | `test_validate_ir_rejects_invalid_records` | Generate dicts with non-dict entries in records |
| P7: Serialization round-trip | `test_ir_program_roundtrip_validation` | Generate random IRProgram objects via Hypothesis |
| P8: Shared model equivalence | `test_shared_model_dict_equivalence` | Generate random IRProgram field values |
| P9: Version rejects old | `test_version_rejects_below_minimum` | Generate version strings below MIN_SUPPORTED_VERSION |
| P10: Version accepts valid | `test_version_accepts_valid` | Generate version strings at or above MIN_SUPPORTED_VERSION |
| P11: IR output has version | `test_ir_output_carries_version` | Generate random IRProgram, serialize via builder |
| P12: Pre-step-5 compat | `test_pre_step5_accepts_all` | Generate IR dicts with and without ir_schema_version |

### Unit Tests (Complementary)

Unit tests cover specific examples and edge cases not suited to property-based testing:

- **Package structure:** `ir-schema/pyproject.toml` exists, `ir_schema` is importable, all expected classes are exported (Req 4.1, 4.2, 4.3)
- **Version format:** `IR_SCHEMA_VERSION` matches `r"^\d+\.\d+$"` (Req 7.2)
- **Dependency declarations:** Both engines' `pyproject.toml` list `ir-schema` as a dependency (Req 5.1, 6.1)
- **Import paths:** No remaining `from core.ir_model_v2 import` in either engine after migration (Req 5.2, 6.2)
- **Edge case — None program name:** Fallback log contains `"UNKNOWN"` (Req 1.3)
- **Edge case — missing version field:** Treated as `"0.0"` (Req 8.2)

### Test Runner

```bash
# From code-converter-cobol-java/backend_conversion_engine/
python -m pytest tests/test_shared_ir_schema_properties.py -v --tb=short
```
