# Design Document: Retry Failed Program

## Overview

This feature adds a targeted, gate-aware per-program retry capability to the COBOL-to-Java conversion platform. Instead of resetting all failed programs and re-running the entire `convert_all_waves` flow, a user can retry a single failed program with a strategy tailored to the gate that failed. The system reads existing diagnostic data (conversion_report.json, gate_d_feedback.json) to auto-select the optimal retry strategy, then re-runs only the necessary pipeline stages for that program while keeping the shared module frozen.

The feature spans three layers:
1. **Conversion Engine (port 8001)** — new `POST /retry-program` endpoint with strategy selection, pipeline re-execution, and wave plan status updates.
2. **Analysis Engine (port 8000)** — proxy endpoint that resolves project paths and forwards to the conversion engine, then re-enriches the dashboard data.
3. **Frontend Dashboard** — retry button in the diagnostic detail panel with strategy override dropdown and before/after comparison display.

## Architecture

### System Flow

```mermaid
sequenceDiagram
    participant User as User (Browser)
    participant FE as Frontend Dashboard
    participant AE as Analysis Engine :8000
    participant CE as Conversion Engine :8001
    participant FS as Shared Filesystem

    User->>FE: Click "Retry Conversion" on failed program
    FE->>AE: POST /api/v1/cobol/{project_id}/retry-program<br/>{program_name, strategy?}
    AE->>AE: Resolve wave_plan_path, artifacts_base_dir,<br/>output_dir from project registry + pointer file
    AE->>CE: POST /retry-program<br/>{program_name, wave_plan_path, artifacts_base_dir,<br/>output_dir, strategy?, project_id}
    CE->>FS: Read conversion_report.json (prior run)
    CE->>CE: Auto-detect strategy from gate_failed<br/>(or use caller override)
    CE->>FS: Read wave_plan.json (locked)
    CE->>FS: Verify .shared_module_frozen marker
    CE->>CE: Set program status → IN_FLIGHT
    CE-->>AE: SSE: retry_start
    CE->>CE: Run pipeline (scoped to strategy)
    CE-->>AE: SSE: retry_gate_progress (per gate)
    CE->>FS: Write regenerated Program_Module files
    CE->>FS: Update wave_plan.json (locked) → CONVERTED/FAILED
    CE-->>AE: SSE: retry_complete
    CE->>AE: Return Retry_Result with comparison
    AE->>AE: Re-run enrich_with_conversion_health_card
    AE->>FE: Return Retry_Result + diagnostics_updated
    FE->>FE: Update status badge, show comparison card
    FE->>User: Toast notification (success/failure)
```

### Component Interaction

```mermaid
graph TD
    subgraph Frontend
        A[conversion-status.js] -->|POST /retry-program| B
    end
    subgraph Analysis Engine :8000
        B[cobol_conversion_modular.py<br/>retry-program proxy] -->|resolve paths| C[conversion_output_pointer.json]
        B -->|HTTP POST| D
        B -->|re-enrich| E[ConversionStatusService]
    end
    subgraph Conversion Engine :8001
        D[app.py<br/>POST /retry-program] -->|delegate| F[RetryOrchestrator]
        F -->|read diagnostics| G[conversion_report.json]
        F -->|select strategy| H[RetryStrategySelector]
        F -->|run pipeline| I[run_conversion]
        F -->|locked R/W| J[wave_plan.json]
        F -->|verify frozen| K[.shared_module_frozen]
        F -->|emit events| L[SSE /api/v1/events]
        F -->|load feedback| M[gate_d_feedback.json]
        F -->|pre-populate| N[IntraRunLearningCache]
    end
```

## Components and Interfaces

### 1. RetryStrategySelector (Conversion Engine — new module)

**File:** `code-converter-cobol-java/backend_conversion_engine/core/retry_strategy.py`

Responsible for reading the prior conversion report and selecting the appropriate retry strategy.

```python
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Dict, Any

class RetryStrategy(str, Enum):
    FULL_PIPELINE = "full_pipeline"
    FROM_GATE_B = "from_gate_b"
    FROM_GATE_B_ENHANCED = "from_gate_b_enhanced"
    GATE_E_ONLY = "gate_e_only"

@dataclass
class StrategySelection:
    strategy: RetryStrategy
    reason: str
    gate_failed: Optional[str]

def select_retry_strategy(
    program_name: str,
    output_dir: str,
    override: Optional[str] = None,
) -> StrategySelection:
    """
    Read conversion_report.json from output_dir, find the program's
    first failing gate, and return the appropriate strategy.
    
    If override is provided, use it directly.
    If no report data exists, default to full_pipeline.
    """
    ...

def load_before_snapshot(
    program_name: str,
    output_dir: str,
) -> Dict[str, Any]:
    """
    Capture pre-retry metrics from existing reports:
    gate_failed, compilation_error_count, semantic_coverage_pct, test_pass_count.
    """
    ...
```

### 2. RetryOrchestrator (Conversion Engine — new module)

**File:** `code-converter-cobol-java/backend_conversion_engine/core/retry_orchestrator.py`

Coordinates the full retry lifecycle: validation, strategy selection, pipeline execution, status updates, and result assembly.

```python
from dataclasses import dataclass
from typing import Optional, Dict, Any, List

@dataclass
class RetryResult:
    success: bool
    program_name: str
    strategy_used: str
    gate_results: Dict[str, str]       # gate_name -> "pass"/"fail"/"skip"
    compilation_status: Optional[bool]
    error_count_before: int
    error_count_after: int
    errors: List[str]
    comparison: Dict[str, Any]         # {before: {...}, after: {...}}

class RetryOrchestrator:
    def __init__(
        self,
        wave_plan_path: str,
        artifacts_base_dir: str,
        output_dir: str,
        config_path: Optional[str] = None,
        project_id: Optional[str] = None,
    ):
        ...

    def execute_retry(
        self,
        program_name: str,
        strategy_override: Optional[str] = None,
    ) -> RetryResult:
        """
        Full retry lifecycle:
        1. Validate frozen marker exists
        2. Check program not IN_FLIGHT (concurrency guard)
        3. Capture before snapshot
        4. Select strategy (auto or override)
        5. Set status to IN_FLIGHT (locked)
        6. Emit retry_start SSE
        7. Execute pipeline per strategy
        8. Capture after snapshot
        9. Update wave plan status (locked)
        10. Record retry in history
        11. Emit retry_complete SSE
        12. Return RetryResult with comparison
        """
        ...
```

### 3. Conversion Engine Endpoint (app.py addition)

**File:** `code-converter-cobol-java/backend_conversion_engine/api/app.py`

```python
class RetryProgramRequest(BaseModel):
    program_name: str
    wave_plan_path: str
    artifacts_base_dir: str
    output_dir: str
    config_path: Optional[str] = None
    strategy: Optional[str] = None  # full_pipeline|from_gate_b|from_gate_b_enhanced|gate_e_only
    project_id: Optional[str] = None

@app.post("/retry-program")
async def retry_program(request: RetryProgramRequest):
    """
    Retry a single failed program with gate-aware strategy.
    Returns RetryResult with before/after comparison.
    """
    ...
```

### 4. Analysis Engine Proxy Endpoint

**File:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/api/routers/cobol_conversion_modular.py`

```python
class RetryProgramProxyRequest(BaseModel):
    program_name: str
    strategy: Optional[str] = None

@router.post("/{project_id}/retry-program")
async def retry_program_proxy(
    project_id: str,
    request: RetryProgramProxyRequest,
    x_session_id: str = Header(None),
):
    """
    Resolve project paths, forward to conversion engine,
    re-enrich conversion_status.json, return result.
    """
    ...
```

### 5. ConversionEngineClient Addition

**File:** `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_engine_client.py`

```python
async def retry_program(
    self,
    program_name: str,
    wave_plan_path: str,
    artifacts_base_dir: str,
    output_dir: str,
    config_path: Optional[str] = None,
    strategy: Optional[str] = None,
    project_id: Optional[str] = None,
) -> Dict[str, Any]:
    """POST /retry-program on the conversion engine."""
    ...
```

### 6. Frontend Additions

**File:** `Code_converter_analysis/c2j_analysis_engine/Frontend2/conversion-status.js`

New functions:
- `renderRetryButton(file, diagnostics)` — renders the retry button with auto-detected strategy label and dropdown override.
- `handleRetryClick(programName, strategy)` — sends POST, manages spinner state, handles response.
- `renderComparisonCard(comparison)` — renders before/after delta card.
- `showToast(message, type)` — shows success/error toast notification.

**File:** `Code_converter_analysis/c2j_analysis_engine/Frontend2/conversion-status.html`

New CSS for retry button, strategy dropdown, comparison card, spinner, and toast notifications.

## Data Models

### RetryProgramRequest (Conversion Engine)

```json
{
  "program_name": "PROG001",
  "wave_plan_path": "/path/to/analysis/wave_plan.json",
  "artifacts_base_dir": "/path/to/analysis",
  "output_dir": "/path/to/output/repo",
  "config_path": "/path/to/generation_config.yaml",
  "strategy": "from_gate_b_enhanced",
  "project_id": "abc123"
}
```

### RetryResult (Response)

```json
{
  "success": true,
  "program_name": "PROG001",
  "strategy_used": "from_gate_b_enhanced",
  "gate_results": {
    "gate_a": "pass",
    "gate_b": "pass",
    "gate_c": "pass",
    "gate_d": "pass",
    "gate_e": "skip"
  },
  "compilation_status": true,
  "error_count_before": 12,
  "error_count_after": 0,
  "errors": [],
  "comparison": {
    "before": {
      "gate_failed": "Gate D",
      "compilation_error_count": 12,
      "semantic_coverage_pct": 45.0,
      "test_pass_count": 0
    },
    "after": {
      "gate_failed": null,
      "compilation_error_count": 0,
      "semantic_coverage_pct": 82.0,
      "test_pass_count": 5
    }
  }
}
```

### Wave Plan Status History Entry (appended to conversion_statuses)

```json
{
  "status": "CONVERTED",
  "timestamp": "2025-01-15T10:30:00Z",
  "action": "retry",
  "strategy": "from_gate_b_enhanced"
}
```

### Strategy Selection Logic

| First Failing Gate | Auto Strategy | Pipeline Stages Run | Key Enhancement |
|---|---|---|---|
| Gate B (or no report) | `full_pipeline` | A → B → C → D → E | Benefits from existing gate_d_feedback |
| Gate C | `from_gate_b` | B → C → D → E | Type-consistency hints in Gate B prompt |
| Gate D | `from_gate_b_enhanced` | B → C → D → E | gate_d_feedback + IntraRunLearningCache pre-populated |
| Gate E | `gate_e_only` | E only | Re-run tests without regenerating service code |
| No data | `full_pipeline` | A → B → C → D → E | Default fallback |


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Strategy auto-detection maps gate_failed to correct strategy

*For any* conversion report containing a program with a `gate_failed` value (or no report data at all), the `select_retry_strategy` function SHALL return the strategy defined by the mapping: Gate B → `full_pipeline`, Gate C → `from_gate_b`, Gate D → `from_gate_b_enhanced`, Gate E → `gate_e_only`, missing/unknown → `full_pipeline`.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.6**

### Property 2: Strategy override always takes precedence

*For any* valid strategy override string and *any* conversion report (regardless of gate_failed value), the `select_retry_strategy` function SHALL return the override strategy, ignoring the auto-detected strategy entirely.

**Validates: Requirements 1.5**

### Property 3: RetryResult contains all required fields

*For any* retry execution (success or failure), the returned RetryResult SHALL contain all required fields: `success` (boolean), `program_name` (string), `strategy_used` (string), `gate_results` (dict), `compilation_status` (boolean or null), `error_count_before` (int), `error_count_after` (int), `errors` (list), and `comparison` (dict with `before` and `after` sub-objects).

**Validates: Requirements 2.5**

### Property 4: Wave plan status reflects retry outcome

*For any* wave plan containing a FAILED program and *any* retry outcome (success or failure), after the retry completes the program's status in the wave plan SHALL be `CONVERTED` if the retry succeeded or `FAILED` if it did not, and the status SHALL be persisted via locked file write.

**Validates: Requirements 2.6, 8.3**

### Property 5: Retry history entry records action and strategy

*For any* retry execution, the wave plan's `conversion_statuses[program_name].history` array SHALL contain a new entry with `action` set to `"retry"` and `strategy` set to the strategy that was actually used.

**Validates: Requirements 7.3**

### Property 6: Concurrency guard rejects in-flight programs

*For any* wave plan where the target program's current status is `IN_FLIGHT` or `IN_PROGRESS`, the retry request SHALL be rejected (no pipeline execution occurs), and the wave plan SHALL remain unchanged.

**Validates: Requirements 8.1**

### Property 7: Status transitions to IN_FLIGHT before pipeline execution

*For any* retry of a program whose current status is `FAILED`, the program's wave plan status SHALL be set to `IN_FLIGHT` (via locked write) before any pipeline gate begins execution.

**Validates: Requirements 8.2**

### Property 8: Comparison object contains valid before/after snapshots

*For any* retry execution that completes (success or failure), the `comparison` object in the RetryResult SHALL contain `before` and `after` sub-objects, each with fields `gate_failed` (string or null), `compilation_error_count` (non-negative int), `semantic_coverage_pct` (float 0–100), and `test_pass_count` (non-negative int). The `before` snapshot SHALL reflect the state prior to the retry, and the `after` snapshot SHALL reflect the state after.

**Validates: Requirements 7.1**

### Property 9: IntraRunLearningCache pre-populated from prior compilation errors

*For any* set of compilation errors from a prior run's conversion report for a given program, when the `from_gate_b_enhanced` strategy is used, the IntraRunLearningCache SHALL be pre-populated with failure records derived from those errors before Gate B execution begins.

**Validates: Requirements 6.2**

### Property 10: Phase A (shared module generation) is never invoked during retry

*For any* retry execution (regardless of strategy), the shared module generation step (Phase A / `run_shared_module_generation`) SHALL NOT be called. The retry SHALL only operate on the program-specific module while the shared module remains frozen.

**Validates: Requirements 5.1**

## Error Handling

| Scenario | HTTP Code | Error Response | Recovery |
|---|---|---|---|
| Frozen marker missing (shared module not generated) | 409 Conflict | `"Shared module must be generated first via a full wave conversion"` | User must run convert-all-waves first |
| Program currently IN_FLIGHT or IN_PROGRESS | 409 Conflict | `"Program {name} is currently being processed (status: {status})"` | Wait for current operation to complete |
| Program not found in wave plan | 404 Not Found | `"Program {name} not found in wave plan"` | Verify program name matches wave plan |
| Invalid strategy override value | 422 Unprocessable Entity | `"Invalid strategy: {value}. Must be one of: full_pipeline, from_gate_b, from_gate_b_enhanced, gate_e_only"` | Use a valid strategy name |
| Conversion engine unreachable (from analysis engine) | 502 Bad Gateway | `"Conversion engine is not available at {base_url}"` | Ensure conversion engine is running |
| Project not found (analysis engine) | 404 Not Found | `"Project {project_id} not found"` | Verify project ID |
| Wave plan file not found | 404 Not Found | `"Wave plan not found at {path}"` | Run analysis pipeline first |
| Wave plan file lock timeout | 500 Internal Server Error | `"Failed to acquire wave plan lock after 3 attempts"` | Check for stale lock files |
| Pipeline execution failure during retry | 200 OK (with success=false) | RetryResult with `success: false`, `errors` populated, status set to FAILED | Review errors, potentially retry with different strategy |
| Artifacts directory missing for program | 500 Internal Server Error | `"Artifacts directory not found for program {name}"` | Re-run analysis for the program |
| gate_d_feedback.json missing (for enhanced strategy) | Graceful degradation | Retry proceeds without feedback injection; logged as warning | Not an error — feedback is optional enhancement |
| SSE event emission failure | Logged warning | Retry continues; SSE is best-effort | Dashboard may not show real-time progress |

## Testing Strategy

### Unit Tests (Example-Based)

| Test | Validates |
|---|---|
| `POST /retry-program` with valid payload returns 200 | Req 2.1 |
| `POST /retry-program` without frozen marker returns 409 | Req 2.2, 2.3 |
| `POST /retry-program` with IN_FLIGHT program returns 409 | Req 8.1 |
| Analysis engine proxy resolves paths from pointer file | Req 3.2 |
| Analysis engine returns 404 for unknown project | Req 3.6 |
| Analysis engine returns 502 when conversion engine unreachable | Req 3.7 |
| Analysis engine augments result with `diagnostics_updated` | Req 3.5 |
| Retry button renders for failed/partial files only | Req 4.1 |
| Strategy dropdown contains all 4 options | Req 4.7 |
| Comparison card renders correct deltas | Req 7.2 |

### Property-Based Tests

Property-based tests use `hypothesis` (Python) with minimum 100 iterations per property. Each test is tagged with the property it validates.

| Property | Test Description | Generator Strategy |
|---|---|---|
| P1: Strategy auto-detection | Generate random `gate_failed` values (including None, unknown strings, valid gate names), verify mapping | `st.sampled_from(["Gate B", "Gate C", "Gate D", "Gate E", None, "unknown", ""])` |
| P2: Strategy override | Generate random (gate_failed, override) pairs, verify override wins | `st.tuples(gate_failed_st, strategy_st)` |
| P3: RetryResult fields | Generate random retry outcomes, verify all fields present and correctly typed | Custom `RetryResult` strategy |
| P4: Wave plan status after retry | Generate random wave plans with FAILED program, simulate success/failure, verify status | Custom wave plan + outcome strategy |
| P5: History entry | Generate random retries, verify history entry appended with correct action/strategy | Custom wave plan + strategy strategy |
| P6: Concurrency guard | Generate wave plans with IN_FLIGHT/IN_PROGRESS programs, verify rejection | Custom wave plan strategy with in-flight status |
| P7: IN_FLIGHT transition | Generate wave plans with FAILED programs, verify IN_FLIGHT set before pipeline | Custom wave plan strategy |
| P8: Comparison snapshots | Generate random before/after metrics, verify comparison structure | Custom metrics strategy |
| P9: Cache pre-population | Generate random compilation error lists, verify cache entries | Custom error list strategy |
| P10: Phase A never called | Generate random retry scenarios, verify shared module generation not invoked | Custom retry scenario strategy |

### Integration Tests

| Test | Validates |
|---|---|
| End-to-end retry via analysis engine proxy → conversion engine → file output | Req 2.4, 3.3, 3.4 |
| SSE events emitted during retry lifecycle | Req 2.7 |
| gate_d_feedback.json loaded for strategies including Gate B | Req 6.1, 6.3 |
| Only retried program's POM modified, not parent or siblings | Req 5.4 |
| Consolidated architecture correctly rebuilt from output directory | Req 5.3 |
| FileLock used for all wave plan reads/writes during retry | Req 8.4 |
