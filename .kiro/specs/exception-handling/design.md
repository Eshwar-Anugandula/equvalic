# Design Document: Exception Handling

## Overview

This design adds semantically correct Java exception handling to the COBOL-to-Java conversion pipeline. Today, Gate B emits generic `catch(RuntimeException)` blocks for all COBOL error conditions, and Gate D has no awareness of exception type correctness. The result: generated code compiles but silently mishandles errors in production.

The solution has three layers:

1. **Taxonomy** — A 19-class Java exception hierarchy rooted at `CobolRuntimeException` in `com.migration.runtime.exception`, with four abstract intermediate classes covering file I/O, arithmetic, SQL, and CICS conditions.
2. **Mappers** — Two stateless pure-function classes (`SqlcodeMapper`, `CicsRespMapper`) that deterministically resolve SQLCODE/RESP values to the correct taxonomy leaf class. Shared by Gate B and Gate D.
3. **Pipeline integration** — Gate B's prompt builder injects taxonomy mappings so the LLM emits correct exception types on the first pass. Gate D gains six new detection patterns and a 4-level correction hierarchy to catch and repair any remaining mismatches.

The IR schema bumps from 2.1 → 2.2 to carry `error_handlers`, `size_error_handler`, `sql_context`, and `cics_context` on statement nodes. Backward compatibility is maintained via feature flags and IR version gating.

### Design Decisions

| Decision | Rationale |
|---|---|
| Taxonomy classes are non-final, non-sealed | Allows customer extensions without modifying the hierarchy |
| `SqlcodeMapper` and `CicsRespMapper` are Python classes with static methods | Stateless pure functions; thread-safe; testable without instantiation |
| Mappers live in a new `exception_mapping.py` module | Keeps mapping logic separate from Gate B/D agent code; single import for both consumers |
| IR error-handling fields are optional (default `None`) | Backward-compatible with IR 2.1 documents; no migration needed |
| Feature flag `exception_taxonomy_enabled` defaults to `false` | Existing pipelines unaffected; opt-in for new conversions |
| Gate D detection patterns are string constants in `deep_agent_models.py` | Consistent with existing `ErrorFamily` / `GateBErrorType` enum pattern |
| Prompt builder gets a new `_build_exception_mappings_section()` | Follows existing `_build_error_handling_section()` pattern; injected conditionally |
| EXEC_SQL and EXEC_CICS added to `IRStatementType` enum | Required for IR nodes to carry `sql_context` / `cics_context` fields |

## Architecture

```mermaid
graph TD
    subgraph "IR Schema (ir_schema/models.py)"
        IR_STMT[IRStatement nodes]
        IR_SQL[IRExecSqlStatement]
        IR_CICS[IRExecCicsStatement]
        IR_READ[IRReadStatement.error_handlers]
        IR_COMP[IRComputeStatement.size_error_handler]
    end

    subgraph "exception_mapping.py (new)"
        SM[SqlcodeMapper.to_exception]
        CM[CicsRespMapper.to_exception]
    end

    subgraph "Gate B Pipeline"
        PB[PromptBuilder._build_exception_mappings_section]
        GB[GateBDeepAgent.run]
        PB -->|EXCEPTION_MAPPINGS context| GB
    end

    subgraph "Gate D Pipeline"
        GD_DETECT[ExceptionPatternDetector]
        GD_CORRECT[ExceptionCorrector]
        GD_AGENT[GateDDeepAgent._observe]
    end

    IR_STMT --> GB
    IR_SQL --> GB
    IR_CICS --> GB
    IR_READ --> GB
    IR_COMP --> GB

    SM --> PB
    CM --> PB
    SM --> GD_CORRECT
    CM --> GD_CORRECT

    GB -->|generated Java| GD_DETECT
    GD_DETECT -->|anti-patterns| GD_CORRECT
    GD_CORRECT -->|corrected Java| GD_AGENT
```

### Data Flow

```mermaid
sequenceDiagram
    participant IR as IR Parser
    participant PB as PromptBuilder
    participant GB as Gate B (LLM)
    participant SM as SqlcodeMapper
    participant CM as CicsRespMapper
    participant GD as Gate D Detector
    participant GC as Gate D Corrector

    IR->>IR: Parse COBOL → populate error_handlers, sql_context, cics_context
    IR->>PB: IR with error-handling fields
    PB->>PB: _build_exception_mappings_section()
    PB->>GB: Prompt with EXCEPTION_MAPPINGS + taxonomy rules
    GB->>GB: LLM generates Java with typed catch blocks
    GB-->>GD: Generated Java source
    GD->>GD: Scan for 6 anti-patterns
    alt Anti-patterns found
        GD->>SM: Resolve correct SQL exception type
        GD->>CM: Resolve correct CICS exception type
        GD->>GC: Apply 4-level correction hierarchy
        GC-->>GD: Corrected Java source
    end
    GD->>GD: Cross-reference corrections against IR
    GD->>GD: Emit telemetry record
```

## Components and Interfaces

### 1. Exception Taxonomy (Java classes)

Package: `com.migration.runtime.exception`

19 classes organized in a 3-level hierarchy. All classes are non-final, non-sealed, and have no external dependencies beyond `java.lang`.

```
CobolRuntimeException (abstract, extends RuntimeException)
  ├── CobolFileException (abstract)
  │   ├── CobolAtEndException
  │   ├── CobolInvalidKeyException
  │   └── CobolFileStatusException          [String fileStatus]
  ├── CobolArithmeticException (abstract)
  │   ├── CobolSizeOverflowException
  │   └── CobolDivisionByZeroException
  ├── CobolSqlException (abstract)           [int sqlCode]
  │   ├── CobolSqlNotFoundException
  │   ├── CobolDuplicateKeyException
  │   ├── CobolDeadlockException
  │   ├── CobolSqlIntegrityException
  │   ├── CobolSqlConnectionException
  │   └── CobolSqlGenericException
  └── CobolCicsException (abstract)          [int resp, int resp2]
      ├── CobolCicsNotFoundException
      ├── CobolCicsInvalidRequestException
      ├── CobolCicsQueueException
      ├── CobolCicsLengthException
      └── CobolCicsGenericException
```

Constructor signatures:
- `CobolRuntimeException`: `()`, `(String message)`, `(String message, Throwable cause)`
- All leaf classes in file/arithmetic families: same 3 constructors
- `CobolFileStatusException`: adds `(String fileStatus)`, `(String fileStatus, String message)`
- SQL leaf classes: `(int sqlCode)`, `(int sqlCode, String message)`, `(int sqlCode, String message, Throwable cause)`
- CICS leaf classes: `(int resp, int resp2)`, `(int resp, int resp2, String message)`

### 2. SqlcodeMapper (`exception_mapping.py`)

```python
class SqlcodeMapper:
    """Stateless SQLCODE → Java exception type mapper."""

    # Group definitions (externalizable via config override)
    SQLCODE_GROUPS = {
        100:  "CobolSqlNotFoundException",
        -803: "CobolDuplicateKeyException",
        -911: "CobolDeadlockException",
        -913: "CobolDeadlockException",
        -530: "CobolSqlIntegrityException",
        -531: "CobolSqlIntegrityException",
        -532: "CobolSqlIntegrityException",
        -900: "CobolSqlConnectionException",
        -901: "CobolSqlConnectionException",
        -902: "CobolSqlConnectionException",
    }

    @staticmethod
    def to_exception(sql_code: int) -> Optional[str]:
        """Return the taxonomy class name for the given SQLCODE, or None for SQLCODE 0."""
        if sql_code == 0:
            return None
        return SqlcodeMapper.SQLCODE_GROUPS.get(sql_code, "CobolSqlGenericException")
```

### 3. CicsRespMapper (`exception_mapping.py`)

```python
class CicsRespMapper:
    """Stateless CICS RESP/RESP2 → Java exception type mapper."""

    RESP_GROUPS = {
        0:  None,           # NORMAL
        13: "CobolCicsNotFoundException",
        16: "CobolCicsInvalidRequestException",
        2:  "CobolCicsQueueException",
        3:  "CobolCicsQueueException",
        28: "CobolCicsQueueException",
        22: "CobolCicsLengthException",
    }

    @staticmethod
    def to_exception(resp: int, resp2: int = 0) -> Optional[str]:
        """Return the taxonomy class name for the given RESP/RESP2, or None for RESP=0."""
        if resp == 0:
            return None
        return CicsRespMapper.RESP_GROUPS.get(resp, "CobolCicsGenericException")
```

### 4. PromptBuilder Extension

New method `_build_exception_mappings_section()` in `prompt_builder.py`:

- Injected into the Gate B prompt when `exception_taxonomy_enabled` is `true`
- Contains:
  - Full taxonomy hierarchy with import paths
  - SQLCODE → exception class mapping table
  - CICS RESP → exception class mapping table
  - 6 prohibited anti-patterns with examples of correct vs. incorrect code
  - Instruction to emit `import com.migration.runtime.exception.*` statements

Injection point: called from `build_prompt()` after `_build_error_handling_section()`, gated on the feature flag.

### 5. Gate D Exception Pattern Detector

New detection patterns added to Gate D's `_observe` / `_plan` cycle:

| Pattern ID | Name | Detection Logic |
|---|---|---|
| `SWALLOWED_GENERIC` | Generic RuntimeException catch | Regex: `catch\s*\(\s*RuntimeException` in files with IR error-handling nodes |
| `EMPTY_CATCH` | Empty catch block | Regex: `catch\s*\([^)]+\)\s*\{\s*\}` |
| `LOG_NO_RETHROW` | Log-only catch (no rethrow) | Catch block contains `log`/`System.out`/`System.err` but no `throw` or error return |
| `WRONG_SQL_TYPE` | Incorrect SQL exception leaf | SQLCODE value in catch block maps to different leaf than `SqlcodeMapper.to_exception()` |
| `WRONG_CICS_TYPE` | Incorrect CICS exception leaf | RESP value in catch block maps to different leaf than `CicsRespMapper.to_exception()` |
| `UNHANDLED_SQL` | Missing SQL catch block | IR node has `sql_context` but generated Java has no corresponding try-catch |
| `UNHANDLED_CICS` | Missing CICS catch block | IR node has `cics_context` but generated Java has no corresponding try-catch |
| `EXCEPTION_MISMATCH` | IR/code exception type mismatch | IR error_handlers type doesn't match the catch clause type in generated Java |

### 6. Gate D Exception Corrector

4-level correction hierarchy applied in priority order:

| Level | Action | Trigger |
|---|---|---|
| L1 | Replace `RuntimeException` with correct taxonomy class | `SWALLOWED_GENERIC` |
| L2 | Add missing catch block for IR error-handling node | `UNHANDLED_SQL`, `UNHANDLED_CICS` |
| L3 | Replace incorrect taxonomy leaf with correct one | `WRONG_SQL_TYPE`, `WRONG_CICS_TYPE`, `EXCEPTION_MISMATCH` |
| L4 | Add re-throw / error-return to swallowed catch | `EMPTY_CATCH`, `LOG_NO_RETHROW` |

Each correction is cross-referenced against the IR node's error-handling fields before application.

### 7. Feature Flag Integration

In `generation_config.yaml`:

```yaml
generation:
  exception_handling:
    exception_taxonomy_enabled: false   # default off for existing configs
    exception_detection:
      disabled_patterns: []             # list of pattern IDs to skip
```

In code, the flag is read from the config dict and threaded through:
- `PromptBuilder.build_prompt()` — gates `_build_exception_mappings_section()`
- `GateDDeepAgent._observe()` — gates exception pattern detection
- `GateDIntegration._run_healing_iteration()` — gates exception correction

## Data Models

### IR Schema Extensions (version 2.2)

New statement types added to `IRStatementType`:

```python
class IRStatementType(str, Enum):
    # ... existing values ...
    EXEC_SQL = "EXEC_SQL"
    EXEC_CICS = "EXEC_CICS"
```

New IR statement classes:

```python
@dataclass
class IRErrorHandler:
    """Represents a single COBOL error handler (AT END, INVALID KEY, etc.)."""
    handler_type: str          # "AT_END", "INVALID_KEY", "NOT_AT_END", "NOT_INVALID_KEY"
    body: List[IRStatement]    # Statements in the handler block

@dataclass
class IRSqlContext:
    """SQL context for EXEC SQL blocks."""
    sqlcode_check: Optional[str] = None      # e.g., "WHENEVER SQLERROR"
    whenever_directive: Optional[str] = None  # e.g., "CONTINUE", "GOTO ..."
    host_variables: List[str] = field(default_factory=list)

@dataclass
class IRCicsContext:
    """CICS context for EXEC CICS blocks."""
    resp_field: Optional[str] = None    # COBOL field name for RESP
    resp2_field: Optional[str] = None   # COBOL field name for RESP2
    command: Optional[str] = None       # e.g., "READ", "WRITE", "SEND"

class IRExecSqlStatement(IRStatement):
    """EXEC SQL statement with SQL context."""
    def __init__(self, sql_text: str):
        super().__init__(stmt_type=IRStatementType.EXEC_SQL)
        self.sql_text = sql_text
        self.sql_context: Optional[IRSqlContext] = None

class IRExecCicsStatement(IRStatement):
    """EXEC CICS statement with CICS context."""
    def __init__(self, command: str):
        super().__init__(stmt_type=IRStatementType.EXEC_CICS)
        self.command = command
        self.cics_context: Optional[IRCicsContext] = None
```

Existing statement classes already have the required fields:
- `IRReadStatement`: `at_end`, `not_at_end`, `invalid_key` (already present)
- `IRWriteStatement`, `IRRewriteStatement`, `IRDeleteStatement`: `invalid_key`, `not_invalid_key` (already present)
- `IRComputeStatement`: `on_size_error` (already present)

The `error_handlers` field from Req 2.1 maps to these existing list fields. No structural change needed for file I/O and arithmetic statements — only the new `IRExecSqlStatement` and `IRExecCicsStatement` classes are added.

### Gate D Telemetry Extension

New fields on `IterationTelemetry` in `deep_agent_models.py`:

```python
@dataclass
class ExceptionTelemetry:
    """Telemetry for exception handling corrections in a single file."""
    file_name: str
    patterns_detected: Dict[str, int]    # pattern_id → count
    corrections_applied: Dict[str, int]  # level (L1-L4) → count
    manual_review_flags: List[Dict[str, str]]  # [{pattern_id, location, description}]
```

### Exception Detection Pattern Enum

New enum in `deep_agent_models.py`:

```python
class ContractMismatchSubType(str, Enum):
    """Anti-patterns detected by Gate D exception validation.

    Routes through existing ErrorFamily.CONTRACT_MISMATCH.
    EMPTY_CATCH and LOG_NO_RETHROW are sub-cases of SWALLOWED_GENERIC,
    detected via _is_trivial_body() helper - not separate enum members.
    """
    SWALLOWED_GENERIC = "SWALLOWED_GENERIC"
    WRONG_SQL_TYPE = "WRONG_SQL_TYPE"
    WRONG_CICS_TYPE = "WRONG_CICS_TYPE"
    UNHANDLED_SQL = "UNHANDLED_SQL"
    UNHANDLED_CICS = "UNHANDLED_CICS"
    EXCEPTION_MISMATCH = "EXCEPTION_MISMATCH"
```

### IR Version Gating

In `validators.py`, the `validate_ir()` function is extended:

```python
def validate_ir(ir_dict: dict) -> None:
    # ... existing validation ...
    version = ir_dict.get("ir_schema_version", "2.1")
    if _version_gte(version, "2.2"):
        validate_error_handling_fields(ir_dict)
    # IR 2.1 documents pass through — missing fields treated as None
```

New validation function:

```python
def validate_error_handling_fields(ir_dict: dict) -> None:
    """Validate error-handling fields on IR 2.2+ documents."""
    # Validates sql_context, cics_context structure when present
    # Validates error_handlers entries have valid handler_type values
```

### File Change Summary

**Conversion engine** (this spec's scope):

| File | Change Type | Description |
|---|---|---|
| ir-schema/ir_schema/models.py | Modified | Add statement types, IRErrorHandler, IRSqlContext (3 WHENEVER fields), IRCicsContext (with 
esp_checks) |
| ir-schema/ir_schema/validators.py | Modified | Add alidate_error_handling_fields(); version-gate to 2.2+ |
| ackend_conversion_engine/core/deep_agent_models.py | Modified | ContractMismatchSubType (6 members), ExceptionTelemetry (split correction dicts) |
| ackend_conversion_engine/core/exception_mapping.py | New | JavaExceptionSpec, SqlcodeMapper, CicsRespMapper with YAML externalization, _ensure_exception_imports() |
| ackend_conversion_engine/resources/sqlcode_groups.yaml | New | Externalised SQLCODE table |
| ackend_conversion_engine/resources/cics_resp_groups.yaml | New | Externalised CICS RESP table |
| ackend_conversion_engine/generators/service_generator.py | Modified | ExceptionTemplate, _select_exception_templates(), IR version guard |
| ackend_conversion_engine/utils/prompt_builder.py | Modified | _build_exception_mappings_block(templates) - receives pre-built list |
| ackend_conversion_engine/core/gate_d_deep_agent.py | Modified | 6-pattern detection, heal_exception_violation() module-level function |
| ackend_conversion_engine/core/gate_d_integration.py | Modified | Imports detect_exception_mismatches() and heal_exception_violation() directly |
| ackend_conversion_engine/core/generator.py | Modified | Taxonomy Java scaffolding in generate_exceptions() |
| ackend_conversion_engine/config/generation_config.yaml | Modified | exception_hierarchy_enabled: true |

**Analysis engine dependency** (outside this spec's scope):

| File | Change Type | Description |
|---|---|---|
| Code_converter_analysis/.../core/ir_parser.py | Modified | ANTLR AST traversal for sql_context, cics_context, error_handlers; 3 WHENEVER state variables; 
esp_checks population; 
eset_program_state() |

The analysis engine owns the ANTLR AST and writes these fields into IR.json at generation time. The conversion engine reads them from disk via ManifestLoader - no ANTLR dependency in the conversion engine.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Leaf classes extend intermediate parents only

*For any* leaf class in the taxonomy hierarchy, its direct superclass must be one of the four abstract intermediate classes (`CobolFileException`, `CobolArithmeticException`, `CobolSqlException`, `CobolCicsException`), and never `CobolRuntimeException` directly.

**Validates: Requirements 1.4**

### Property 2: Taxonomy classes are non-final

*For any* class in the taxonomy hierarchy (all 19 classes), the class must not be declared `final`, ensuring it remains subclassable.

**Validates: Requirements 1.8**

### Property 3: IR error-handling field round-trip

*For any* IR statement node carrying error-handling fields (`error_handlers`, `size_error_handler`, `sql_context`, `cics_context`), serializing the node to a dict and deserializing it back must produce an equivalent node with all error-handling fields preserved. Statements without error-handling fields must have those fields default to `None`.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5**

### Property 4: SqlcodeMapper deterministic mapping

*For any* integer SQLCODE value, `SqlcodeMapper.to_exception(sqlcode)` must return: `None` for SQLCODE 0, the specific leaf class name for each explicitly mapped SQLCODE (100, -803, -911, -913, -530, -531, -532, -900, -901, -902), and `"CobolSqlGenericException"` for all other negative values.

**Validates: Requirements 5.1**

### Property 5: CicsRespMapper deterministic mapping

*For any* pair of integers `(resp, resp2)`, `CicsRespMapper.to_exception(resp, resp2)` must return: `None` for RESP=0, the specific leaf class name for each explicitly mapped RESP (13, 16, 2, 3, 28, 22), and `"CobolCicsGenericException"` for all other non-zero RESP values.

**Validates: Requirements 6.1**

### Property 6: Prompt builder includes taxonomy when enabled

*For any* IR method definition containing error-handling fields, when `exception_taxonomy_enabled` is `true`, the prompt output from `PromptBuilder.build_prompt()` must contain the taxonomy class names and SQLCODE/RESP mapping tables.

**Validates: Requirements 3.7**

### Property 7: Prompt builder excludes taxonomy when disabled

*For any* IR method definition, when `exception_taxonomy_enabled` is `false`, the prompt output from `PromptBuilder.build_prompt()` must not contain any taxonomy class names from `com.migration.runtime.exception`.

**Validates: Requirements 7.1**

### Property 8: Gate D anti-pattern detection completeness

*For any* generated Java code snippet containing exactly one of the six defined anti-patterns (`SWALLOWED_GENERIC`, `EMPTY_CATCH`, `LOG_NO_RETHROW`, `WRONG_SQL_TYPE`, `WRONG_CICS_TYPE`, `UNHANDLED_SQL`/`UNHANDLED_CICS`, `EXCEPTION_MISMATCH`), the Gate D exception pattern detector must identify the anti-pattern and return its correct pattern ID.

**Validates: Requirements 4.1**

### Property 9: Gate D correction order and IR cross-reference

*For any* set of detected anti-patterns in a single file, Gate D must apply corrections in strict priority order (L1 before L2 before L3 before L4), and each correction's resulting exception type must match the exception type implied by the corresponding IR node's error-handling fields.

**Validates: Requirements 4.2, 4.3**

### Property 10: Gate D telemetry completeness

*For any* file processed by Gate D exception validation, the emitted telemetry record must contain the file name, a count for each of the six anti-pattern types (zero if not detected), and a count of corrections applied at each of the four levels.

**Validates: Requirements 4.4**

### Property 11: RuntimeException fallback when taxonomy enabled

*For any* generated Java file where `exception_taxonomy_enabled` is `true` and the file contains a taxonomy catch block, the outermost exception handler must also include a `catch(RuntimeException)` fallback clause.

**Validates: Requirements 7.3**

### Property 12: IR 2.1 backward compatibility

*For any* valid IR document at schema version 2.1, the IR validator must accept it without error, treating missing error-handling fields (`error_handlers`, `size_error_handler`, `sql_context`, `cics_context`) as `None`.

**Validates: Requirements 7.5**

## Error Handling

### Mapper Errors

- `SqlcodeMapper.to_exception()` and `CicsRespMapper.to_exception()` never raise exceptions. Unknown codes map to the generic leaf class. SQLCODE 0 and RESP 0 return `None`.
- If the mapping config file is missing or malformed, the mappers fall back to the hardcoded default mappings and log a warning.

### IR Validation Errors

- IR 2.2 documents with malformed `sql_context` or `cics_context` fields raise `ValueError` from `validate_error_handling_fields()`.
- IR 2.1 documents skip error-handling validation entirely — no error possible.

### Gate D Correction Failures

- If a correction cannot be applied (e.g., the Java source is too malformed to parse), the file is flagged for manual review with the anti-pattern description and location in the telemetry record.
- Corrections that would introduce new compilation errors are rolled back via the existing snapshot/rollback mechanism in `GateDDeepAgent`.

### Feature Flag Edge Cases

- If `exception_taxonomy_enabled` is missing from config, it defaults to `false`.
- If `exception_detection.disabled_patterns` contains an invalid pattern ID, it is ignored with a warning log.

## Testing Strategy

### Property-Based Tests

All correctness properties (Properties 1–12) are implemented as property-based tests using `hypothesis` (Python) with a minimum of 100 iterations per test.

Each test is tagged with a comment referencing the design property:
```python
# Feature: exception-handling, Property 4: SqlcodeMapper deterministic mapping
```

Key generators:
- `st_sqlcode()`: generates integers in range [-999, +999] with bias toward mapped values
- `st_resp()`: generates integers in range [0, 99] with bias toward mapped RESP values
- `st_ir_statement_with_handlers()`: generates random IR statement nodes with optional error-handling fields
- `st_java_snippet_with_antipattern()`: generates Java code snippets containing exactly one anti-pattern

### Unit Tests

Unit tests cover specific examples and edge cases:
- `TaxonomyHierarchyTest`: verifies all 19 classes, constructor signatures, field accessors (Req 1.9)
- `SqlcodeMapper` boundary tests: SQLCODE 0, +100, -803, -911, -913, -530, -531, -532, -900, -901, -902, -1 (generic), +1 (no exception)
- `CicsRespMapper` boundary tests: RESP 0, 13, 16, 2, 3, 28, 22, 99 (generic)
- IR schema version bump verification (Req 2.6)
- Feature flag default value check (Req 7.2)
- Gate D integration tests for each of the 6 anti-patterns (Req 4.6)

### Integration Tests

- End-to-end: COBOL source with AT END → IR → Gate B prompt → verify prompt contains `CobolAtEndException`
- End-to-end: COBOL source with EXEC SQL → IR → Gate B prompt → verify prompt contains SQLCODE mapping table
- Gate D healing: inject Java with `catch(RuntimeException)` for a file I/O operation → verify Gate D replaces with `CobolAtEndException`
- Backward compatibility: run full test suite with `exception_taxonomy_enabled: false` → all existing tests pass

### Test File Locations

| Test File | Covers |
|---|---|
| `tests/test_exception_mapping_properties.py` | Properties 4, 5 (SqlcodeMapper, CicsRespMapper) |
| `tests/test_ir_error_handling_properties.py` | Properties 3, 12 (IR round-trip, backward compat) |
| `tests/test_taxonomy_hierarchy.py` | Properties 1, 2 (hierarchy, non-final) |
| `tests/test_prompt_builder_exception.py` | Properties 6, 7 (prompt inclusion/exclusion) |
| `tests/test_gate_d_exception_detection.py` | Properties 8, 9, 10 (detection, correction, telemetry) |
| `tests/test_exception_integration.py` | Property 11 (RuntimeException fallback) + end-to-end |
