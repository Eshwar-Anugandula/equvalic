# Design Document: Repair Engine V3

## Overview

Repair Engine V3 enhances the existing retry pipeline with four targeted improvements that address the most impactful failure modes observed in production retries (e.g., ORDINV 4→34 error regression):

1. **Error Root Cause Collapsing** — A new `ErrorCollapser` module groups cascading compilation errors by root symbol before any fix attempt, reducing wasted LLM calls by 60-70%.
2. **Auto-Rollback on Regression** — The `RetryOrchestrator` automatically restores the pre-retry snapshot when a retry increases error count, guaranteeing users never see a worse result.
3. **Error Scope Guard** — The `load_before_snapshot()` function classifies errors as class-level or method-local, preventing incorrect method freezing when a broken import poisons the entire class.
4. **Improved Stop Conditions** — Fix-rate-based stop logic replaces the current retry-count-only check, stopping retries when two consecutive attempts produce <10% improvement.

All changes are scoped to the backend conversion engine (`code-converter-cobol-java/backend_conversion_engine/`). No frontend changes are required in this phase.

## Architecture

```mermaid
flowchart TD
    A[RetryOrchestrator.execute_retry] --> B[load_before_snapshot]
    B --> B1[Classify error scope: class_level / method_local / none]
    A --> C[Check fix-rate stop condition]
    C -->|fix_rate < 10% x2| STOP[DiminishingReturnsWarning]
    C -->|OK| D[Create disk snapshot]
    D --> E[Run pipeline]
    E --> F[Gate D Deep Agent _observe]
    F --> G[ErrorCollapser.collapse]
    G --> H[Log collapse ratio]
    H --> I[Pass collapsed errors to _plan]
    E --> J[Capture after snapshot]
    J --> K{errors_after > errors_before?}
    K -->|Yes| L[Auto-rollback via SnapshotManager]
    L --> M[RetryResult: auto_rolled_back=True]
    K -->|No| N[RetryResult: normal]
    M --> O[Persist fix_rate in wave plan history]
    N --> O
```

### Key Integration Points

| Component | File | Change Type |
|---|---|---|
| ErrorCollapser | `core/error_collapser.py` | NEW |
| GateDDeepAgent._observe | `core/gate_d_deep_agent.py` | MODIFY — call ErrorCollapser before plan phase |
| RetryOrchestrator.execute_retry | `core/retry_orchestrator.py` | MODIFY — auto-rollback, fix-rate stop, scope-aware method scope |
| RetryResult dataclass | `core/retry_orchestrator.py` | MODIFY — add `auto_rolled_back`, `rollback_reason` fields |
| load_before_snapshot | `core/retry_strategy.py` | MODIFY — add `error_scope` to returned snapshot |
| _check_diminishing_returns | `core/retry_orchestrator.py` | MODIFY — use fix-rate history instead of retry count |

## Components and Interfaces

### 1. ErrorCollapser (`core/error_collapser.py`)

New standalone module with zero dependencies on Gate D internals.

```python
@dataclass
class ErrorGroup:
    root_symbol: str
    primary_error: Dict[str, Any]
    derivatives: List[Dict[str, Any]]

@dataclass
class CollapseSummary:
    original_count: int
    collapsed_count: int
    root_symbols: Dict[str, int]  # symbol -> derivative_count

class ErrorCollapser:
    def collapse(self, errors: List[Dict[str, Any]]) -> List[ErrorGroup]:
        """Group errors by root symbol, sort by derivative count descending."""
        ...

    def summary(self, groups: List[ErrorGroup]) -> CollapseSummary:
        """Produce collapse summary from groups."""
        ...

    def _extract_root_symbol(self, error: Dict[str, Any]) -> str:
        """Extract root symbol from javac error message.
        
        Handles:
        - "cannot find symbol; symbol: class Foo" → "Foo"
        - "package com.example does not exist" → "com.example"
        - Unrecognizable → unique fallback key (e.g., hash of message)
        """
        ...
```

### 2. GateDDeepAgent._observe Integration

The `_observe` method gains a call to `ErrorCollapser.collapse()` after `compile_module()` and before passing errors to the plan phase. The collapsed groups are stored in state for the plan phase to prioritize root causes.

```python
# In _observe, after errors = self.tools.compile_module():
from core.error_collapser import ErrorCollapser

collapser = ErrorCollapser()
groups = collapser.collapse(errors)
if len(groups) < len(errors):
    logger.info("Collapsed %d errors into %d root causes", len(errors), len(groups))
# Store groups in state for plan phase
new_state["error_groups"] = groups
```

### 3. RetryResult Extensions

```python
@dataclass
class RetryResult:
    # ... existing fields ...
    auto_rolled_back: bool = False
    rollback_reason: Optional[str] = None
```

### 4. Auto-Rollback Logic in execute_retry

After step 12 (comparison), before returning:

```python
if regression and snapshot_id and err_before > 0:
    try:
        snapshot_mgr.restore_snapshot(program_name, snapshot_id)
        result.auto_rolled_back = True
        result.rollback_reason = f"Regression: {err_before} → {err_after} errors"
        # Restore pre-retry wave plan status
        self._set_program_status(program_name, pre_retry_status)
    except Exception as exc:
        logger.error("[Retry] Auto-rollback failed: %s", exc)
        result.auto_rolled_back = False
```

### 5. Error Scope in load_before_snapshot

```python
def load_before_snapshot(...) -> Dict[str, Any]:
    snapshot = { ..., "error_scope": "none" }
    # After classifying error_types:
    class_level_families = {"IMPORT_POISON", "Missing Package"}
    method_local_families = {"CONTRACT_MISMATCH", "TYPE_DRIFT", "CONSTRUCTOR", "ARITHMETIC"}
    
    families_present = set(type_counts.keys())
    has_class = bool(families_present & class_level_families)
    has_method = bool(families_present & method_local_families)
    
    if has_class:
        snapshot["error_scope"] = "class_level"
    elif has_method:
        snapshot["error_scope"] = "method_local"
    else:
        snapshot["error_scope"] = "none" if not families_present else "class_level"
```

### 6. Fix-Rate Stop Condition

```python
def _check_diminishing_returns(self, program_name: str, retry_count: int) -> None:
    # Read fix_rate history from wave plan
    history = self._get_fix_rate_history(program_name)
    if len(history) < 2:
        return  # Not enough data
    last_two = history[-2:]
    if all(rate < 0.10 for rate in last_two):
        raise DiminishingReturnsWarning(
            f"Program {program_name}: fix rate below 10% for last 2 retries "
            f"({last_two[0]:.0%}, {last_two[1]:.0%}). Manual intervention recommended."
        )
```

## Data Models

### ErrorGroup

| Field | Type | Description |
|---|---|---|
| root_symbol | str | The identifier causing cascading errors |
| primary_error | Dict[str, Any] | First error referencing this symbol |
| derivatives | List[Dict[str, Any]] | All subsequent errors referencing same symbol |

### CollapseSummary

| Field | Type | Description |
|---|---|---|
| original_count | int | Total errors before collapsing |
| collapsed_count | int | Number of root cause groups |
| root_symbols | Dict[str, int] | Map of symbol → derivative count |

### RetryResult (extended)

| Field | Type | Default | Description |
|---|---|---|---|
| auto_rolled_back | bool | False | Whether auto-rollback was performed |
| rollback_reason | Optional[str] | None | Human-readable reason for rollback |

### Wave Plan Retry History Entry (extended)

| Field | Type | Description |
|---|---|---|
| fix_rate | float | (errors_before - errors_after) / errors_before |
| error_scope | str | "class_level", "method_local", or "none" |

### load_before_snapshot Return (extended)

| Field | Type | Description |
|---|---|---|
| error_scope | str | "class_level", "method_local", or "none" |


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Collapse Round-Trip (No Error Loss or Duplication)

*For any* list of compilation error dicts, collapsing via `ErrorCollapser.collapse()` then flattening all `primary_error` and `derivatives` from every `ErrorGroup` SHALL produce a set equal to the original error list — no errors lost, no errors duplicated.

**Validates: Requirements 1.11**

### Property 2: Collapse Structural Invariants

*For any* non-empty list of compilation errors, after collapsing:
- All errors sharing the same extracted root symbol SHALL be in the same `ErrorGroup`
- Each group's `primary_error` SHALL be the first error (by original list order) with that root symbol
- The returned list of `ErrorGroup`s SHALL be sorted by `len(derivatives)` descending
- The `CollapseSummary.original_count` SHALL equal the input list length, and `collapsed_count` SHALL equal the number of groups

**Validates: Requirements 1.1, 1.2, 1.3, 1.6**

### Property 3: Root Symbol Extraction from javac Messages

*For any* randomly generated symbol name `S`, an error message of the form `"cannot find symbol; symbol: class S; location: ..."` SHALL cause `_extract_root_symbol()` to return `S`. Similarly, *for any* randomly generated package name `P`, an error message `"package P does not exist"` SHALL cause `_extract_root_symbol()` to return `P`.

**Validates: Requirements 1.9, 1.10**

### Property 4: Auto-Rollback Correctness

*For any* pair of error counts `(before, after)` where `before > 0` and `after > before`, and a valid snapshot exists, the `RetryOrchestrator` SHALL invoke `restore_snapshot()`, set `RetryResult.auto_rolled_back` to `True`, and populate `RetryResult.rollback_reason` with a string containing both error counts. When `before == 0` or `after <= before`, no rollback SHALL occur and `auto_rolled_back` SHALL remain `False`.

**Validates: Requirements 2.1, 2.2, 2.6**

### Property 5: Error Scope Classification

*For any* set of compilation errors with known Error_Family values:
- If all families are in `{IMPORT_POISON, "package does not exist"}`, the scope SHALL be `"class_level"`
- If all families are in `{CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR, ARITHMETIC}`, the scope SHALL be `"method_local"`
- If the set contains a mix of class-level and method-local families, the scope SHALL be `"class_level"` (class-level takes precedence)
- If the error set is empty, the scope SHALL be `"none"`

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.7**

### Property 6: Method Scope File Content Matches Error Scope

*For any* error scope value and list of failed methods, when `_write_method_scope_file()` is called:
- If scope is `"class_level"`, the written JSON SHALL have `failed_methods` as an empty list and `scope` as `"class_level"`
- If scope is `"method_local"`, the written JSON SHALL have `failed_methods` populated with the actual failed methods and `scope` as `"method_local"`

**Validates: Requirements 3.5, 3.6**

### Property 7: Fix-Rate Stop Condition

*For any* sequence of fix rate values, `_check_diminishing_returns()` SHALL raise `DiminishingReturnsWarning` if and only if the last two entries are both below 0.10. If fewer than two entries exist, no warning SHALL be raised. Regression attempts (negative delta) SHALL be recorded as fix rate 0%.

**Validates: Requirements 4.2, 4.3, 4.5, 4.6**

## Error Handling

| Scenario | Handling |
|---|---|
| `_extract_root_symbol` cannot parse a symbol | Return a unique fallback key (SHA-1 hash of message[:80]) so the error gets its own group |
| `restore_snapshot()` raises during auto-rollback | Log error, set `auto_rolled_back=False`, return RetryResult with `regression_detected=True` |
| Wave plan file locked during fix-rate history read | Use existing `_load_wave_plan_locked()` with exponential backoff; if all attempts fail, skip stop-condition check and allow retry |
| `ErrorCollapser.collapse()` receives non-dict errors | Coerce to `{"message": str(err)}` before processing |
| Fix rate computation with `errors_before == 0` | Return fix_rate = 0.0 (avoid division by zero) |

## Testing Strategy

### Property-Based Tests (Hypothesis, min 100 iterations each)

The following properties will be tested using the `hypothesis` library with `@given` decorators and custom strategies for generating compilation error lists, error count pairs, error family sets, and fix rate sequences.

| Property | Test File | Iterations |
|---|---|---|
| Property 1: Collapse Round-Trip | `tests/test_error_collapser_props.py` | 100 |
| Property 2: Collapse Structural Invariants | `tests/test_error_collapser_props.py` | 100 |
| Property 3: Root Symbol Extraction | `tests/test_error_collapser_props.py` | 100 |
| Property 4: Auto-Rollback Correctness | `tests/test_retry_orchestrator_props.py` | 100 |
| Property 5: Error Scope Classification | `tests/test_retry_strategy_props.py` | 100 |
| Property 6: Method Scope File Content | `tests/test_retry_orchestrator_props.py` | 100 |
| Property 7: Fix-Rate Stop Condition | `tests/test_retry_orchestrator_props.py` | 100 |

Each test will be tagged: `# Feature: repair-engine-v3, Property N: <property_text>`

### Unit Tests (pytest)

- `ErrorCollapser.collapse([])` returns `[]` (Req 1.5)
- `ErrorCollapser` with unrecognizable errors → singleton groups (Req 1.4)
- Auto-rollback logs warning with program name and counts (Req 2.3)
- `RetryResult` dataclass has `auto_rolled_back` and `rollback_reason` fields with correct defaults (Req 2.7)
- Fix rate computation with known values (Req 4.1)
- Fewer than 2 retries → no stop condition (Req 4.6)
- `restore_snapshot` failure during auto-rollback → graceful degradation (Req 2.5)
- Empty error set → scope "none" (Req 3.7)

### Integration Tests

- Gate D `_observe` calls `ErrorCollapser` and logs collapse ratio (Req 1.7, 1.8)
- Fix rate persisted in wave plan history entries (Req 4.4)
- Auto-rollback restores wave plan status (Req 2.4)
- `_check_diminishing_returns` uses fix rate history, not retry count (Req 4.7)
