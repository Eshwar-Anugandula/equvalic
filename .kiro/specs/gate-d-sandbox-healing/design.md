# Design Document: Gate D Sandbox Healing

## Overview

This design integrates six proven improvements from the sandbox codebase into the production Gate D healing pipeline. The changes affect two consumers — `GateDDeepAgent` (preferred LangGraph path) and `GateDIntegration` (legacy fallback) — and the shared data models in `deep_agent_models.py`.

The core principle: **five module-level functions** (`classify_error`, `cluster_errors`, `detect_oscillation`, `snapshot_and_rollback`, `get_llm_phase`) are defined once in `gate_d_deep_agent.py` and called by both paths. No new files are created.

All Maven compilation goes through `docker_maven.py` — Maven is installed on Docker, not the Windows host.

### Design Decisions

| Decision | Rationale |
|---|---|
| Shared functions live in `gate_d_deep_agent.py` as module-level | Both consumers already import from this module; avoids a new file |
| `classify_error()` is a pure function (no `self`) | Enables property-based testing without instantiation; thread-safe by construction |
| `GateDState` extended via new optional keys (not a new TypedDict) | Backward-compatible with existing 95+ tests that construct `GateDState` dicts |
| Oscillation state tracked in a separate `OscillationTracker` dataclass | Keeps `_should_continue` clean; single-responsibility; testable in isolation |
| Best-snapshot stored in-memory dict by default, temp-dir for >100 files | Matches Req 4.9; avoids unnecessary I/O for typical projects |
| LLM_Attempt_Ledger is a plain `dict[str, bool]` on the agent instance | No persistence across runs needed; O(1) lookup per error |

## Architecture

```mermaid
graph TD
    subgraph "gate_d_deep_agent.py (module level)"
        CF[classify_error]
        CE[cluster_errors]
        DO[detect_oscillation]
        SR[snapshot_and_rollback]
        GP[get_llm_phase]
    end

    subgraph "GateDDeepAgent (LangGraph)"
        OBS[_observe] --> PLAN[_plan] --> ACT[_act]
        ACT -->|conditional| OBS
        ACT -->|halt/done| RESULT[GateDResult]
    end

    subgraph "GateDIntegration (Legacy)"
        PIPE[_run_gate_d_healing_pipeline]
        ITER[_run_healing_iteration]
        PIPE --> ITER
    end

    OBS --> CF
    OBS --> CE
    PLAN --> GP
    ACT --> DO
    ACT --> SR

    PIPE --> CF
    PIPE --> CE
    PIPE --> DO
    PIPE --> SR
    PIPE --> GP
```

### Data Flow (Deep Agent Path)

```mermaid
sequenceDiagram
    participant O as _observe
    participant P as _plan
    participant A as _act
    participant SC as _should_continue

    Note over O: Before first iteration: capture_initial_snapshot()
    O->>O: compile_module()
    O->>O: cluster_errors(raw_errors)
    O-->>P: GateDState{errors, cluster, iteration}
    P->>P: get_llm_phase(iteration)
    P->>P: classify each error → plan
    P-->>A: GateDState{plan}
    A->>A: apply healers by category
    A->>A: if structural_change → recompile, return early
    A->>A: detect_oscillation(tracker)
    A->>A: snapshot_and_rollback(tracker) if halting
    A-->>SC: GateDState{updated}
    SC->>SC: check halt conditions
    SC-->>O: "observe" or END
```

## Components and Interfaces

### 1. Module-Level Shared Functions (in `gate_d_deep_agent.py`)

#### `classify_error(message: str) -> str`

Pure function. Maps a javac error message to one of nine `ErrorFamily` values. Evaluation order is total: CONSTRUCTOR → ARITHMETIC → CONTRACT_MISMATCH → IMPORT_POISON → TYPE_DRIFT → ANNOTATION → STUB_COLLISION → SYNTAX → OTHER. First match wins.

```python
def classify_error(message: str) -> str:
    """Classify a javac error message into one of nine root-cause families.

    Evaluation order (total priority): CONSTRUCTOR → ARITHMETIC →
    CONTRACT_MISMATCH → IMPORT_POISON → TYPE_DRIFT → ANNOTATION →
    STUB_COLLISION → SYNTAX → OTHER.  First match wins.

    Returns one of: "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH",
    "IMPORT_POISON", "TYPE_DRIFT", "STUB_COLLISION", "ANNOTATION",
    "SYNTAX", "OTHER".
    """
```

Replaces: `GateDIntegration._classify_error_family()` (static method) and `GateDDeepAgent._is_mechanical()`.

The Deep Agent derives the mechanical/semantic split from the family:
- Mechanical: SYNTAX, IMPORT_POISON, STUB_COLLISION, ANNOTATION
- Semantic: CONTRACT_MISMATCH, TYPE_DRIFT, ARITHMETIC, CONSTRUCTOR, OTHER

#### `cluster_errors(errors: List[dict], *, priority_order: tuple = FAMILY_PRIORITY) -> dict`

Takes a list of parsed error dicts (each with at least a `"message"` key). Returns an `ErrorCluster` dict:

```python
{
    "total_errors": int,
    "families": {"CONTRACT_MISMATCH": 3, "SYNTAX": 1, ...},
    "top_family": str,       # highest-count family; ties broken by priority_order
    "sample_errors": {"CONTRACT_MISMATCH": ["msg1", "msg2", "msg3"], ...},
}
```

Deduplicates by Error_Signature (message text after stripping file path and "error:" prefix). Merges Maven continuation lines (`symbol:`, `location:`) into the primary message before classification.

Empty input returns `{"total_errors": 0, "families": {}, "top_family": "NONE", "sample_errors": {}}`.

#### `detect_oscillation(tracker: OscillationTracker, error_fp: str, fix_fp: str, error_count: int, prev_error_count: int) -> Optional[str]`

Evaluates three oscillation conditions against the tracker's history. Returns the oscillation reason string if an event is detected, else `None`. Mutates `tracker` by appending to its history lists and incrementing `oscillation_event_count`.

Exactly one oscillation event is recorded per call, even if multiple conditions are true simultaneously. The event's `reasons` list captures all matched condition names for telemetry accuracy, but the event count increments by 1 regardless. Evaluation priority when multiple conditions match: stagnation wins as the logged primary reason (it subsumes the other two), then two-cycle, then repeated-fix.

Conditions (evaluated in order; first match sets the primary reason, all matches recorded in `reasons`):
1. Two-cycle: `error_fp[N] == error_fp[N-2] and error_fp[N] != error_fp[N-1]` — requires `len(error_fingerprint_history) >= 3`.
2. Repeated ineffective fix: `fix_fp[N] == fix_fp[N-1] and error_count >= prev_error_count` — requires `len(fix_fingerprint_history) >= 2`.
3. Stagnation: error count did not decrease for two consecutive iterations — requires `len(prev_error_counts) >= 2`.

Each condition is silently skipped if the tracker does not yet have sufficient history for that condition.

#### `snapshot_and_rollback(tracker: OscillationTracker, project_path: Path, current_error_count: int) -> bool`

If `tracker.oscillation_event_count >= 2` and the best snapshot has fewer errors than `current_error_count`, restores all Java files from the snapshot. Returns `True` if rollback was performed.

Snapshot source resolution: if `tracker.best_snapshot` is not None, restores from the in-memory dict. If `tracker.best_snapshot` is None and `tracker.best_snapshot_dir` is not None (the >100 files escape hatch), reads files from the temp directory. If both are None, rollback is not possible and returns `False`.

#### `get_llm_phase(iteration: int) -> str`

Pure function. Returns one of: `"DETERMINISTIC_ONLY"` (1–2), `"SELECTIVE_LLM"` (3–4), `"FINAL_REFACTORING"` (5), `"MANUAL_REVIEW"` (>5).


### 2. `GateDDeepAgent` Changes (in `gate_d_deep_agent.py`)

#### Initial Snapshot Capture

The initial `Best_Snapshot` is captured in the `run()` entry point (or `__init__` if `run()` does not exist) immediately before the first call to `_observe`. This ensures the pre-healing file state is preserved as the rollback baseline. The capture reads all Java files under `project_path` into `tracker.best_snapshot` (or `tracker.best_snapshot_dir` for >100 files). At capture time, `tracker.best_error_count` remains at the sentinel value `999_999` because `compile_module()` has not yet been called and the initial error count is unknown. After the first `_observe` completes (which calls `compile_module()`), `_observe` updates `tracker.best_error_count` to the actual initial error count. This avoids an extra Docker Maven compilation in `run()` while still preserving the pre-healing file state. This happens once per healing run, not per iteration.

#### `_observe` Changes

- After `compile_module()`, calls `cluster_errors()` on the raw error list.
- Stores the `ErrorCluster` in `GateDState["error_cluster"]`.
- Computes `Error_Fingerprint` via SHA-1 of sorted error signatures and stores in state.

#### `_plan` Changes

- Calls `get_llm_phase(state["iteration"])` to determine the current phase.
- Stores `llm_phase` in state for telemetry.
- Replaces `_is_mechanical(error)` with `classify_error(error["message"])` and derives mechanical/semantic from the family.
- For `SELECTIVE_LLM` phase: only permits LLM for TYPE_DRIFT, CONTRACT_MISMATCH, CONSTRUCTOR families.
- For `DETERMINISTIC_ONLY` phase: marks all errors as mechanical regardless of family.
- For `MANUAL_REVIEW` phase: flags all errors for manual review, skips LLM.
- Consults `LLM_Attempt_Ledger` before permitting LLM calls in SELECTIVE_LLM phase.

#### `_act` Changes

- Applies healers in Healer_Category order: field_discovery → semantic_logic → root_cause_analysis → post_compilation.
- After each Healer_Category, checks if any fix was structural (line insertion/deletion).
- If structural: immediately recompiles via `compile_module()`, sets `early_return=True` in state, returns to observe.
- If non-structural: continues to next Healer_Category.
- After all fixes applied, computes Fix_Fingerprint.
- Calls `detect_oscillation()` with the tracker.
- Updates best snapshot if error count improved.
- If oscillation threshold reached, calls `snapshot_and_rollback()`.
- Records LLM attempt results in `LLM_Attempt_Ledger`.

**Oscillation halt and incomplete ledger recording:** If the oscillation halt fires mid-act (after `detect_oscillation` returns an event that pushes `oscillation_event_count` to 2), any planned LLM calls that have not yet executed are abandoned. Their error hashes are NOT recorded in the `LLM_Attempt_Ledger`. This is acceptable because the ledger is scoped to a single healing run and the run is terminating. The halt takes precedence: `_act` skips remaining healer categories, discards unapplied LLM results (Req 4.12), and proceeds to `snapshot_and_rollback()`.

#### `_should_continue` Changes

- Adds oscillation halt condition: if `tracker.oscillation_event_count >= 2`, returns END.
- Existing conditions (empty errors, halt flag, max iterations, no progress) remain unchanged.

#### Removed: `_is_mechanical()`

Replaced by `classify_error()` + family-to-mechanical mapping. The method is deleted to avoid dead code.

### 3. `GateDIntegration` Changes (in `gate_d_integration.py`)

#### `_run_gate_d_healing_pipeline` Changes

- Replaces inline `_classify_error_family()` calls with `classify_error()`.
- Replaces inline `_cluster_errors()` calls with module-level `cluster_errors()`.
- Replaces inline oscillation detection logic with `detect_oscillation()` + `OscillationTracker`.
- Replaces inline snapshot/rollback logic with `snapshot_and_rollback()`.
- Adds `get_llm_phase()` call to gate LLM invocations per iteration.
- Emits `Iteration_Telemetry` records matching the Deep Agent format.

#### Removed Static Methods

- `_classify_error_family()` → replaced by module-level `classify_error()`
- `_cluster_errors()` → replaced by module-level `cluster_errors()`
- `_error_fingerprint()` and `_fix_fingerprint()` remain as thin wrappers calling the shared signature-extraction logic, or are inlined into `detect_oscillation`.

#### `_run_healing_iteration` Preserved

The existing return-early behavior in `_run_healing_iteration()` is maintained (Req 3.7). The legacy path retains its own healer application order — it does NOT adopt the Deep Agent's four-category ordering (field_discovery → semantic_logic → root_cause_analysis → post_compilation). The legacy path's existing ordering is preserved because Req 7 requires parity on the shared functions (classifier, clustering, oscillation, LLM phase), not on healer ordering. The legacy path's return-early logic continues to trigger on structural changes within its own category structure.

### 4. SSE Callback Integration

Both `GateDDeepAgent` and `GateDIntegration` accept an optional `sse_callback: Optional[Callable[[str, dict], None]]` parameter.

After each iteration, if `sse_callback` is not None:
```python
if self.sse_callback:
    self.sse_callback("gate_d_iteration", telemetry_record)
```

The callback signature is `(event_type: str, data: dict) -> None`. This matches the existing SSE pattern used elsewhere in the conversion engine.

## Data Models

### New Types in `deep_agent_models.py`

```python
class ErrorFamily(str, Enum):
    """Nine root-cause families for javac compilation errors."""
    CONTRACT_MISMATCH = "CONTRACT_MISMATCH"
    IMPORT_POISON = "IMPORT_POISON"
    TYPE_DRIFT = "TYPE_DRIFT"
    STUB_COLLISION = "STUB_COLLISION"
    ARITHMETIC = "ARITHMETIC"
    ANNOTATION = "ANNOTATION"
    CONSTRUCTOR = "CONSTRUCTOR"
    SYNTAX = "SYNTAX"
    OTHER = "OTHER"


# Mechanical families — deterministic healers only, no LLM.
MECHANICAL_FAMILIES: frozenset = frozenset({
    ErrorFamily.SYNTAX, ErrorFamily.IMPORT_POISON,
    ErrorFamily.STUB_COLLISION, ErrorFamily.ANNOTATION,
})


class LLMPhase(str, Enum):
    """Phased LLM escalation tiers."""
    DETERMINISTIC_ONLY = "DETERMINISTIC_ONLY"
    SELECTIVE_LLM = "SELECTIVE_LLM"
    FINAL_REFACTORING = "FINAL_REFACTORING"
    MANUAL_REVIEW = "MANUAL_REVIEW"

# Families eligible for LLM in SELECTIVE_LLM phase.
SELECTIVE_LLM_FAMILIES: frozenset = frozenset({
    ErrorFamily.TYPE_DRIFT, ErrorFamily.CONTRACT_MISMATCH,
    ErrorFamily.CONSTRUCTOR,
})


@dataclass
class OscillationTracker:
    """Tracks oscillation state across healing iterations.

    Thread-safe: all mutations are append-only on lists or simple
    integer increments. No shared mutable references.
    """
    error_fingerprint_history: List[str] = field(default_factory=list)
    fix_fingerprint_history: List[str] = field(default_factory=list)
    prev_error_counts: List[int] = field(default_factory=list)
    oscillation_event_count: int = 0
    oscillation_events: List[dict] = field(default_factory=list)
    best_snapshot: Optional[Dict[str, str]] = None
    best_snapshot_dir: Optional[Path] = None  # >100 files escape hatch (Req 4.9)
    best_error_count: int = 999_999  # sentinel


@dataclass
class IterationTelemetry:
    """Per-iteration telemetry record."""
    iteration: int
    error_count: int
    error_families: Dict[str, int]
    top_family: str
    delta: int
    fixes_applied: int
    error_fingerprint: str = ""   # first 12 hex chars
    fix_fingerprint: str = ""     # first 12 hex chars
    llm_phase: str = ""
    early_return: bool = False
    early_return_category: str = ""
```

### `GateDState` Extensions

The `GateDState` TypedDict is NOT modified. The existing definition with `total=True` semantics remains unchanged to preserve backward compatibility with 95+ existing tests.

Instead, the new keys are injected as plain dict entries by the updated `_observe`, `_plan`, and `_act` methods. Since `TypedDict` is a structural type hint (not enforced at runtime), adding extra keys to the dict is valid Python. The new keys and their defaults:

| Key | Type | Default | Set by |
|---|---|---|---|
| `error_cluster` | `dict` | `{}` | `_observe` |
| `error_fingerprint` | `str` | `""` | `_observe` |
| `fix_fingerprint` | `str` | `""` | `_act` |
| `llm_phase` | `str` | `""` | `_plan` |
| `early_return` | `bool` | `False` | `_act` |
| `early_return_category` | `str` | `""` | `_act` |

No `TypedDict` subclass, no `total=False` migration, no `NotRequired[]` annotations. Existing tests that construct `GateDState` dicts without these keys continue to work because the methods that read them use `.get(key, default)`.

### `GateDResult` Extensions

```python
@dataclass
class GateDResult:
    """Result of a Gate D Deep Agent run."""
    success: bool
    iterations_used: int
    errors_fixed: int
    manual_review_methods: List[str] = field(default_factory=list)
    # New fields
    oscillation_detected: bool = False  # derived: set to len(oscillation_events) > 0 at run completion
    oscillation_events: List[dict] = field(default_factory=list)
    rollback_performed: bool = False
    iteration_telemetry: List[dict] = field(default_factory=list)
    initial_error_count: int = 0
    final_error_count: int = 0
    llm_attempts: int = 0
```

`GateDResult` is populated once at run completion in `run()`, not piecemeal during iterations. The `run()` method copies fields from the `OscillationTracker` and the telemetry list into the result atomically: `oscillation_detected = len(tracker.oscillation_events) > 0`, `oscillation_events = tracker.oscillation_events`, `rollback_performed` from the `snapshot_and_rollback()` return value. This ensures `oscillation_detected` and `oscillation_events` are always consistent.

### Constant: `FAMILY_PRIORITY`

```python
FAMILY_PRIORITY: tuple = (
    "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH", "IMPORT_POISON",
    "TYPE_DRIFT", "ANNOTATION", "STUB_COLLISION", "SYNTAX", "OTHER",
)
```

Used by `cluster_errors()` to break ties when two families share the highest count, and by `classify_error()` to document the evaluation order.


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Classifier output is always a valid ErrorFamily

*For any* string `s`, `classify_error(s)` returns a value in `{"CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH", "IMPORT_POISON", "TYPE_DRIFT", "ANNOTATION", "STUB_COLLISION", "SYNTAX", "OTHER"}`.

**Validates: Requirements 1.2**

### Property 2: Classifier is deterministic (idempotent)

*For any* string `s`, `classify_error(s) == classify_error(s)` — calling the function twice on the same input always produces the same output.

**Validates: Requirements 1.15**

### Property 3: Classifier respects priority ordering

*For any* error message that contains trigger patterns for two or more families, `classify_error` returns the family with the higher position in the priority order CONSTRUCTOR → ARITHMETIC → CONTRACT_MISMATCH → IMPORT_POISON → TYPE_DRIFT → ANNOTATION → STUB_COLLISION → SYNTAX → OTHER. Specifically: for any message containing "constructor" and "cannot be applied" alongside any other family's trigger pattern, the result is always CONSTRUCTOR.

**Validates: Requirements 1.1, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13**

### Property 4: Mechanical/semantic split derived from family

*For any* error message `s`, if `classify_error(s)` returns one of {SYNTAX, IMPORT_POISON, STUB_COLLISION, ANNOTATION}, the error is classified as mechanical. For all other families {CONTRACT_MISMATCH, TYPE_DRIFT, ARITHMETIC, CONSTRUCTOR, OTHER}, the error is classified as semantic.

**Validates: Requirements 1.14**

### Property 5: Error clustering sum invariant

*For any* non-empty list of error dicts, the sum of all values in `cluster_errors(errors)["families"]` equals `cluster_errors(errors)["total_errors"]`.

**Validates: Requirements 2.4, 2.8**

### Property 6: Error clustering deduplication

*For any* list of error dicts where two or more errors share the same Error_Signature, `cluster_errors` counts each unique signature once per family. The `total_errors` in the cluster is less than or equal to `len(errors)`.

**Validates: Requirements 2.3**

### Property 7: Cluster top_family tie-breaking by priority

*For any* list of error dicts where two families have equal counts, `cluster_errors` selects the family with the higher position in FAMILY_PRIORITY as `top_family`.

**Validates: Requirements 2.5**

### Property 8: Fingerprint computation is SHA-1 of sorted signatures

*For any* list of error dicts, the Error_Fingerprint is the SHA-1 hex digest of the newline-joined sorted Error_Signatures. *For any* list of fix descriptions, the Fix_Fingerprint is the SHA-1 hex digest of the newline-joined sorted descriptions. Reordering the input list does not change the fingerprint (confluence).

**Validates: Requirements 4.1, 4.2**

### Property 9: Oscillation detection covers all three conditions

*For any* `OscillationTracker` with sufficient history, `detect_oscillation` returns a non-None reason string when: (a) the error fingerprint at position N equals position N-2 and differs from N-1 (two-cycle, requires ≥3 fingerprints), OR (b) the fix fingerprint equals the previous iteration's and error count did not decrease (repeated ineffective fix, requires ≥2 fix fingerprints), OR (c) error count did not decrease for two consecutive iterations (stagnation, requires ≥2 error counts). Exactly one oscillation event is recorded per call (incrementing `oscillation_event_count` by 1), but the event's `reasons` list contains all matched condition names. Conditions for which the tracker has insufficient history are silently skipped.

**Validates: Requirements 4.3**

### Property 10: Oscillation halt at threshold 2

*For any* `OscillationTracker` where `oscillation_event_count` reaches 2, the healing loop halts. Equivalently, `snapshot_and_rollback` is eligible to perform rollback only when `oscillation_event_count >= 2`.

**Validates: Requirements 4.4**

### Property 11: Best snapshot tracks strict minimum

*For any* sequence of error counts across iterations, the `OscillationTracker.best_snapshot` is updated only when the current error count is strictly less than `best_error_count`. An equal count does not replace the snapshot.

**Validates: Requirements 4.6, 4.8**

### Property 12: Rollback decision — best < current

*For any* oscillation halt, `snapshot_and_rollback` restores files from the best snapshot if and only if `best_error_count < current_error_count`. When `best_error_count >= current_error_count`, the current file state is retained.

**Validates: Requirements 4.10, 4.11**

### Property 13: LLM phase mapping

*For any* positive integer `iteration`, `get_llm_phase(iteration)` returns: DETERMINISTIC_ONLY if iteration ∈ {1, 2}, SELECTIVE_LLM if iteration ∈ {3, 4}, FINAL_REFACTORING if iteration == 5, MANUAL_REVIEW if iteration > 5.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4**

### Property 14: LLM attempt ledger round-trip

*For any* error signature hash `h` and boolean outcome `b`, after recording `ledger[h] = b`, consulting the ledger for `h` returns `b`. If `b` is False and the phase is SELECTIVE_LLM, the LLM call for that error is skipped.

**Validates: Requirements 5.6, 5.7**

### Property 15: Structural change triggers early return

*For any* iteration where a Healer_Category produces at least one structural change (line insertion or deletion), the act phase returns early, skips all subsequent Healer_Categories, and sets `early_return=True` with the triggering category name. When no structural change occurs, all categories are attempted.

**Validates: Requirements 3.1, 3.3, 3.4, 3.6**

### Property 16: Telemetry record structural invariant

*For any* completed healing iteration, the emitted `IterationTelemetry` record contains all required fields: iteration (int), error_count (int), error_families (dict), top_family (str), delta (int), fixes_applied (int), error_fingerprint (str, 12 hex chars), fix_fingerprint (str, 12 hex chars), and llm_phase (str). The telemetry list in GateDResult has length equal to iterations_used.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4**

### Property 17: SSE callback receives telemetry

*For any* healing iteration where an SSE callback is provided, the callback is invoked exactly once per iteration with event type `"gate_d_iteration"` and a data dict matching the IterationTelemetry structure.

**Validates: Requirements 6.7**

### Property 18: GateDResult contains oscillation fields

*For any* completed Gate D run, the `GateDResult` contains `oscillation_detected` (bool), `oscillation_events` (list), and `rollback_performed` (bool). `oscillation_detected` is True if and only if `len(oscillation_events) > 0`.

**Validates: Requirements 4.13**

## Error Handling

| Scenario | Behavior |
|---|---|
| `classify_error` receives non-string input | Coerce to `str()` before matching; never raise |
| `cluster_errors` receives malformed error dicts (missing "message" key) | Treat as `message=""`, classify as OTHER |
| Maven compilation times out during early-return recompile | Treat as 0 errors fixed for that category; continue to next category |
| `snapshot_and_rollback` file write fails during restore | Log error, set `rollback_performed=False`, retain current state |
| `detect_oscillation` called with insufficient history | Each condition requires a minimum history length: two-cycle needs ≥3 error fingerprints, repeated-fix needs ≥2 fix fingerprints, stagnation needs ≥2 error counts. Conditions with insufficient history are silently skipped. If all conditions are skipped, return None |
| SSE callback raises an exception | Catch and log at WARNING; do not halt the healing loop |
| Docker Maven unavailable mid-loop | Abort healing loop immediately; return current GateDResult with errors |
| `get_llm_phase` receives iteration <= 0 | Return DETERMINISTIC_ONLY (defensive default) |
| LLM call fails during SELECTIVE_LLM or FINAL_REFACTORING | Record failure in LLM_Attempt_Ledger as `False`; continue with next error |

## Testing Strategy

### Property-Based Testing

All property tests use the `hypothesis` library with `@settings(max_examples=100)`.

Each correctness property maps to exactly one property-based test. Tests are added to the existing `test_gate_d_deep_agent_properties.py` file.

Tag format for each test: `# Feature: gate-d-sandbox-healing, Property {N}: {title}`

#### Test Organization

| Property | Test Class | Strategy |
|---|---|---|
| P1: Valid ErrorFamily output | `TestClassifierOutputRange` | `st.text()` → verify output ∈ 9 families |
| P2: Classifier determinism | `TestClassifierDeterminism` | `st.text()` → call twice, assert equal |
| P3: Priority ordering | `TestClassifierPriority` | Generate messages with overlapping family triggers |
| P4: Mechanical/semantic split | `TestMechanicalSemanticSplit` | `st.text()` → classify → check split |
| P5: Cluster sum invariant | `TestClusterSumInvariant` | `st.lists(st.fixed_dictionaries({"message": st.text()}))` |
| P6: Deduplication | `TestClusterDeduplication` | Generate error lists with duplicate signatures |
| P7: Tie-breaking | `TestClusterTieBreaking` | Generate equal-count family pairs |
| P8: Fingerprint confluence | `TestFingerprintConfluence` | Generate error lists, shuffle, assert same fingerprint |
| P9: Oscillation detection | `TestOscillationDetection` | Generate fingerprint histories matching each condition; also generate trackers with 0, 1, and 2 history entries to verify insufficient-history paths return None |
| P10: Oscillation halt threshold | `TestOscillationHaltThreshold` | Generate tracker with varying event counts |
| P11: Best snapshot strict minimum | `TestBestSnapshotStrictMin` | Generate sequences of error counts |
| P12: Rollback decision | `TestRollbackDecision` | Generate (best_count, current_count) pairs |
| P13: LLM phase mapping | `TestLLMPhaseMapping` | `st.integers(min_value=1, max_value=20)` |
| P14: LLM ledger round-trip | `TestLLMLedgerRoundTrip` | `st.text()` for hash, `st.booleans()` for outcome |
| P15: Structural early return | `TestStructuralEarlyReturn` | Mock healers with/without structural changes |
| P16: Telemetry structure | `TestTelemetryStructure` | Verify field presence and types after mock iterations |
| P17: SSE callback | `TestSSECallback` | Mock callback, verify invocation count and args |
| P18: Result oscillation fields | `TestResultOscillationFields` | Run agent with oscillation-inducing errors |

### Unit Testing

Unit tests complement property tests for specific examples and edge cases:

- Empty error list → cluster returns zero-state (Req 2.7)
- Initial snapshot captured before first iteration; best_error_count starts at sentinel 999_999 and is updated after first _observe (Req 4.5)
- detect_oscillation with 0, 1, and 2 history entries returns None (boundary cases for insufficient history per condition)
- No-fix iteration still recompiles (Req 3.5)
- Legacy integration calls shared functions (Req 7.1–7.4) — verified via `unittest.mock.patch` to confirm the module-level functions are called
- Logging format verification (Req 6.5, 6.6)

### Backward Compatibility

All 95+ existing Gate D tests must continue to pass. The `GateDState` TypedDict is not modified — new keys are added as extra dict entries by the updated methods. `GateDResult` new fields all have defaults, so existing test assertions on the original fields remain valid.
