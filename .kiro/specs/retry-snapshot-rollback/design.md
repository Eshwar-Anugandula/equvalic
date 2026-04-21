# Design Document: Retry Snapshot & Rollback

## Overview

This feature adds a disk-based snapshot-and-rollback mechanism to the existing per-program retry flow. Before each retry, the `SnapshotManager` captures the program's module directory and conversion reports into a timestamped `.snapshots/` tree. After retry, if regression is detected, the user can rollback to the previous version via new API endpoints and frontend controls.

The design follows the existing in-memory snapshot pattern from `GateDIntegration._snapshot_java_files()` but extends it to persistent, disk-based storage with manifest metadata, retention pruning, and API-driven restore.

### Key Design Decisions

1. **Standalone SnapshotManager** — Implemented as `core/snapshot_manager.py` with zero dependencies on `RetryOrchestrator`, enabling reuse by other components (e.g., future batch rollback).
2. **Disk-based snapshots** — Unlike Gate D's in-memory `Dict[str, str]` snapshots, these persist across process restarts and are browsable via the snapshot listing API.
3. **Snapshot-before-rollback** — Rolling back first snapshots the current (regressed) state, so no version is ever irrecoverably lost.
4. **Proxy pattern reuse** — The analysis engine rollback proxy follows the identical pattern as `retry_program_proxy`: resolve paths → forward to conversion engine → re-enrich → return.
5. **`pathlib.Path` everywhere** — All path construction uses `pathlib` per the cross-platform convention. No string concatenation for paths.

## Architecture

```mermaid
sequenceDiagram
    participant FE as Frontend Dashboard
    participant AE as Analysis Engine :8000
    participant CE as Conversion Engine :8001
    participant SM as SnapshotManager
    participant FS as File System

    Note over FE,FS: Pre-Retry Snapshot Flow
    FE->>AE: POST /api/v1/cobol/{pid}/retry-program
    AE->>CE: POST /retry-program
    CE->>SM: create_snapshot(program, output_dir)
    SM->>FS: copytree(module_dir → .snapshots/{prog}/{id}/)
    SM->>FS: copy reports → .snapshots/{prog}/{id}/reports/
    SM->>FS: write snapshot_manifest.json
    SM->>SM: prune_snapshots(retention_limit)
    CE->>CE: execute_retry() pipeline
    CE-->>AE: RetryResult {regression_detected, rollback_available, latest_snapshot_id}
    AE-->>FE: enriched result

    Note over FE,FS: Rollback Flow
    FE->>AE: POST /api/v1/cobol/{pid}/rollback-program
    AE->>CE: POST /rollback-program
    CE->>SM: create_snapshot() [snapshot current regressed state]
    CE->>SM: restore_snapshot(program, snapshot_id)
    SM->>FS: copytree(.snapshots/{prog}/{id}/ → module_dir)
    SM->>FS: copy reports back
    SM->>FS: update manifest is_active flags
    CE->>CE: update wave plan status
    CE->>CE: emit SSE rollback_complete
    CE-->>AE: rollback result
    AE->>AE: re-enrich conversion_status.json
    AE-->>FE: {success, restored_snapshot_id, diagnostics_updated}

    Note over FE,FS: Snapshot Listing Flow
    FE->>AE: GET /api/v1/cobol/{pid}/snapshots/{prog}
    AE->>CE: GET /snapshots/{prog}?output_dir=...
    CE->>SM: list_snapshots(program)
    SM->>FS: read snapshot_manifest.json from each dir
    CE-->>AE: [manifest, manifest, ...]
    AE-->>FE: sorted snapshot list
```

### Directory Layout

```
output/{project_name}/{timestamp}/
├── batch/repo/
│   ├── PROGNAME-module/          ← live program module
│   └── ...
├── .snapshots/
│   └── PROGNAME/
│       ├── 2025-01-15T10-30-00Z/
│       │   ├── module/           ← copy of PROGNAME-module/
│       │   ├── reports/
│       │   │   ├── conversion_report.json
│       │   │   ├── gate_d_feedback.json
│       │   │   ├── semantic_equivalence_report.json
│       │   │   └── testing_report.json
│       │   └── snapshot_manifest.json
│       ├── 2025-01-15T11-45-00Z/
│       │   └── ...
│       └── 2025-01-15T12-00-00Z/
│           └── ...
├── conversion_report.json
├── gate_d_feedback.json
├── semantic_equivalence_report.json
└── testing_report.json
```

## Components and Interfaces

### 1. SnapshotManager (`core/snapshot_manager.py`)

```python
class SnapshotNotFoundError(Exception):
    """Raised when a requested snapshot does not exist."""
    pass

class SnapshotManager:
    """Manages disk-based snapshots of program module directories and reports."""

    def __init__(self, output_dir: Path, retention_limit: int = 3):
        """
        Args:
            output_dir: The conversion output root (contains batch/repo/ and reports).
            retention_limit: Max snapshots per program. Reads SNAPSHOT_RETENTION_LIMIT
                             env var if set, otherwise uses the provided default.
        """

    def create_snapshot(
        self,
        program_name: str,
        before_metrics: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """
        Create a timestamped snapshot of the program's module dir and reports.

        Returns the snapshot_id (ISO-8601 timestamp string) or None if the
        module directory does not exist (logs warning, allows retry to proceed).
        
        After creation, calls _prune_snapshots() to enforce retention limit.
        """

    def restore_snapshot(
        self,
        program_name: str,
        snapshot_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Restore a program from a snapshot. If snapshot_id is None, restores
        the most recent snapshot.

        Before restoring, creates a snapshot of the current state so the
        regressed version is recoverable.

        Returns the restored snapshot's manifest dict.
        Raises SnapshotNotFoundError if snapshot not found.
        """

    def list_snapshots(self, program_name: str) -> List[Dict[str, Any]]:
        """
        List all snapshots for a program, sorted by created_at descending.
        Returns list of manifest dicts. Returns empty list if none exist.
        """

    def get_latest_snapshot_id(self, program_name: str) -> Optional[str]:
        """Return the most recent snapshot_id for a program, or None."""

    # ── Private helpers ──

    def _snapshots_dir(self, program_name: str) -> Path:
        """Return .snapshots/{program_name}/ path."""

    def _module_dir(self, program_name: str) -> Path:
        """Return batch/repo/{PROGRAM}-module/ path."""

    def _write_manifest(
        self,
        snapshot_dir: Path,
        program_name: str,
        snapshot_id: str,
        metrics: Dict[str, Any],
        is_active: bool = False,
    ) -> None:
        """Write snapshot_manifest.json into the snapshot directory."""

    def _read_manifest(self, snapshot_dir: Path) -> Optional[Dict[str, Any]]:
        """Read and parse snapshot_manifest.json. Returns None on failure."""

    def _prune_snapshots(self, program_name: str) -> None:
        """Delete oldest snapshots exceeding retention_limit."""

    def _copy_reports(self, dest_reports_dir: Path, program_name: str) -> None:
        """Copy program-relevant report files into dest_reports_dir."""

    def _restore_reports(self, snapshot_reports_dir: Path) -> None:
        """Copy report files from snapshot back to output_dir root."""

    def _set_active_flag(self, program_name: str, active_snapshot_id: str) -> None:
        """Set is_active=True on the specified snapshot, False on all others."""
```

### 2. RetryOrchestrator Integration

Changes to `execute_retry()` in `core/retry_orchestrator.py`:

```python
# In execute_retry(), between step 3 (before metrics) and step 7 (pipeline):

from core.snapshot_manager import SnapshotManager

# After step 3: Capture before snapshot
snapshot_mgr = SnapshotManager(
    output_dir=self.output_dir,
    retention_limit=self._get_retention_limit(),
)
snapshot_id = snapshot_mgr.create_snapshot(program_name, before_metrics=before)

# ... existing steps 4-12 ...

# After step 12: Augment RetryResult with rollback info
result.rollback_available = snapshot_id is not None
result.latest_snapshot_id = snapshot_id
```

The `RetryResult` dataclass gains two new fields:

```python
@dataclass
class RetryResult:
    # ... existing fields ...
    rollback_available: bool = False
    latest_snapshot_id: Optional[str] = None
```

### 3. Conversion Engine Endpoints (`api/app.py`)

#### POST /rollback-program

```python
class RollbackProgramRequest(BaseModel):
    program_name: str
    snapshot_id: Optional[str] = None  # defaults to most recent
    wave_plan_path: str
    output_dir: str
    project_id: Optional[str] = None

@app.post("/rollback-program")
async def rollback_program(request: RollbackProgramRequest):
    """Rollback a program to a previous snapshot version."""
    # 1. Check program not IN_FLIGHT/IN_PROGRESS (reuse orchestrator helper)
    # 2. Invoke SnapshotManager.restore_snapshot()
    # 3. Update wave plan status to reflect restored gate status
    # 4. Emit SSE rollback_complete event
    # 5. Return {success, program_name, restored_snapshot_id,
    #            compilation_error_count, gate_failed}
```

#### GET /snapshots/{program_name}

```python
@app.get("/snapshots/{program_name}")
async def list_snapshots(program_name: str, output_dir: str = Query(...)):
    """List snapshot history for a program."""
    # Returns JSON array of snapshot manifests, sorted newest-first
```

### 4. Analysis Engine Proxy Endpoints (`api/routers/cobol_conversion_modular.py`)

#### POST /api/v1/cobol/{project_id}/rollback-program

Follows the same pattern as `retry_program_proxy`:
1. Resolve `wave_plan_path` and `output_dir` from project registry + `conversion_output_pointer.json`
2. Forward to `ConversionEngineClient.rollback_program()`
3. Re-enrich `conversion_status.json` via `ConversionStatusService`
4. Return result with `diagnostics_updated` flag

#### GET /api/v1/cobol/{project_id}/snapshots/{program_name}

Resolves `output_dir` and forwards to `GET /snapshots/{program_name}?output_dir=...`.

### 5. ConversionEngineClient Extensions

```python
class ConversionEngineClient:
    # ... existing methods ...

    async def rollback_program(
        self,
        program_name: str,
        wave_plan_path: str,
        output_dir: str,
        snapshot_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """POST /rollback-program on the conversion engine."""

    async def list_snapshots(
        self,
        program_name: str,
        output_dir: str,
    ) -> Dict[str, Any]:
        """GET /snapshots/{program_name} on the conversion engine."""
```

### 6. Frontend Changes (`Frontend2/conversion-status.js`)

#### Comparison Card Rollback Buttons

When `comparison.regression_detected` is true, `renderComparisonCard()` appends:

```html
<div class="rollback-actions">
    <button id="rollback-btn-{prog}" onclick="handleRollbackClick('{prog}')">
        ⏪ Rollback to Previous
    </button>
    <button id="keep-btn-{prog}" onclick="handleKeepClick('{prog}')">
        ✅ Keep Current
    </button>
</div>
```

#### New Functions

- `handleRollbackClick(programName)` — POST to rollback endpoint, manage spinner/disabled state, show toast, refresh dashboard
- `handleKeepClick(programName)` — Dismiss rollback actions, show confirmation toast
- `loadSnapshotTimeline(programName)` — GET snapshot list, render timeline entries
- `renderSnapshotTimeline(snapshots, programName)` — Build timeline HTML with active badge, restore buttons
- `handleRestoreSnapshot(programName, snapshotId)` — POST rollback with specific snapshot_id

## Data Models

### snapshot_manifest.json

```json
{
    "snapshot_id": "2025-01-15T10-30-00Z",
    "program_name": "PROGNAME",
    "created_at": "2025-01-15T10:30:00+00:00",
    "compilation_error_count": 6,
    "gate_failed": "Gate D",
    "semantic_coverage_pct": 72.5,
    "test_pass_count": 3,
    "is_active": false
}
```

Notes:
- `snapshot_id` uses a filesystem-safe ISO-8601 format (colons replaced with hyphens) for the directory name.
- `created_at` uses standard ISO-8601 with colons for the manifest field (human/machine readable).
- `is_active` is `true` for exactly one snapshot per program (the version currently deployed as live).

### RetryResult (augmented)

```python
@dataclass
class RetryResult:
    success: bool
    program_name: str
    strategy_used: str
    gate_results: Dict[str, str]
    compilation_status: Optional[bool]
    error_count_before: int
    error_count_after: int
    errors: List[str]
    comparison: Dict[str, Any]
    retry_count: int = 0
    regression_detected: bool = False
    rollback_available: bool = False        # NEW
    latest_snapshot_id: Optional[str] = None # NEW
```

### Rollback Response

```json
{
    "success": true,
    "program_name": "PROGNAME",
    "restored_snapshot_id": "2025-01-15T10-30-00Z",
    "compilation_error_count": 6,
    "gate_failed": "Gate D",
    "diagnostics_updated": true
}
```

### Rollback Proxy Request (Analysis Engine)

```python
class RollbackProgramProxyRequest(BaseModel):
    program_name: str
    snapshot_id: Optional[str] = None
```



## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Snapshot creation completeness (round-trip)

*For any* program with an existing module directory and any set of report files in the output directory, calling `create_snapshot()` SHALL produce a snapshot directory where:
- every file in the original module directory exists in `snapshot_dir/module/` with identical content,
- every existing report file is copied to `snapshot_dir/reports/` with identical content, and
- `snapshot_manifest.json` contains all required fields (`snapshot_id`, `program_name`, `created_at`, `compilation_error_count`, `gate_failed`, `semantic_coverage_pct`, `test_pass_count`, `is_active`) with values matching the provided metrics.

**Validates: Requirements 1.1, 1.2, 1.3**

### Property 2: Retention limit enforcement

*For any* positive retention limit N and any sequence of M snapshot creations (M > N) for the same program, after all creations complete, the number of snapshot directories for that program SHALL be exactly N, and the retained snapshots SHALL be the N most recently created (by `created_at` timestamp).

**Validates: Requirements 2.1, 2.2**

### Property 3: Rollback round-trip

*For any* program with an existing module directory and reports, if `create_snapshot()` is called, then the module directory and reports are arbitrarily modified, then `restore_snapshot()` is called with the snapshot ID from the creation step, the module directory and report files SHALL be byte-for-byte identical to their state at the time of the snapshot.

**Validates: Requirements 3.1, 3.2, 3.6**

### Property 4: Active snapshot invariant

*For any* program with one or more snapshots, after any call to `restore_snapshot()`, exactly one snapshot for that program SHALL have `is_active` set to `true` in its manifest, and all other snapshots for that program SHALL have `is_active` set to `false`.

**Validates: Requirements 3.3**

### Property 5: Snapshot listing sort order

*For any* program with N snapshots (N ≥ 0), `list_snapshots()` SHALL return exactly N manifest objects sorted by `created_at` in descending order (newest first), and each manifest SHALL contain all required fields.

**Validates: Requirements 6.1, 6.2, 6.3**

## Error Handling

| Scenario | Component | Behavior |
|---|---|---|
| Module directory missing for snapshot | SnapshotManager | Return `None`, log warning, retry proceeds without rollback target (Req 1.4) |
| Snapshot directory missing for rollback | SnapshotManager | Raise `SnapshotNotFoundError` with descriptive message (Req 3.5) |
| No snapshots exist for program | Conversion Engine `/rollback-program` | Return HTTP 404 (Req 4.4) |
| Program is IN_FLIGHT/IN_PROGRESS | Conversion Engine `/rollback-program` | Return HTTP 409 (Req 4.5) |
| Manifest JSON corrupt/missing | SnapshotManager `_read_manifest` | Return `None`; for pruning, treat as oldest (Req 2.4) |
| `shutil.copytree` fails (permissions, disk full) | SnapshotManager | Raise `OSError`, let caller handle; snapshot creation failure should not block retry |
| Conversion engine unreachable | Analysis Engine proxy | Return HTTP 502 (Req 5.7) |
| Project not found | Analysis Engine proxy | Return HTTP 404 (Req 5.6) |
| Output directory not found | Analysis Engine proxy | Return HTTP 404 (Req 5.6) |
| Rollback API fails | Frontend | Re-enable buttons, show error toast with failure reason (Req 7.6) |
| Re-enrichment fails after rollback | Analysis Engine proxy | Return result with `diagnostics_updated: false`; rollback itself is not reverted (Req 5.5) |
| FileLock timeout on wave plan update | RetryOrchestrator | Raise `RuntimeError` after 3 attempts with exponential backoff (existing pattern) |

## Testing Strategy

### Unit Tests (example-based)

- **SnapshotManager edge cases**: missing module dir returns None, missing manifest treated as oldest, SnapshotNotFoundError for invalid snapshot_id, env var override for retention limit
- **RetryResult serialization**: verify `to_dict()` includes `rollback_available` and `latest_snapshot_id`
- **Rollback endpoint validation**: HTTP 404 for no snapshots, HTTP 409 for IN_FLIGHT programs
- **Frontend**: mock fetch for rollback/keep button handlers, verify DOM state transitions (spinner, disabled, toast)

### Property-Based Tests (pytest + Hypothesis)

Each property test runs a minimum of 100 iterations with generated inputs.

| Property | Test Description | Tag |
|---|---|---|
| Property 1 | Generate random file trees and report contents, create snapshot, verify exact copy + valid manifest | `Feature: retry-snapshot-rollback, Property 1: Snapshot creation completeness` |
| Property 2 | Generate random retention limits (1-10) and create 2× limit snapshots, verify exactly limit remain and they are the newest | `Feature: retry-snapshot-rollback, Property 2: Retention limit enforcement` |
| Property 3 | Generate random file trees, snapshot, mutate files randomly, restore, verify byte-for-byte match with original | `Feature: retry-snapshot-rollback, Property 3: Rollback round-trip` |
| Property 4 | Generate 1-5 snapshots, restore to a random one, verify exactly one is_active=true across all manifests | `Feature: retry-snapshot-rollback, Property 4: Active snapshot invariant` |
| Property 5 | Generate N snapshots with random timestamps, call list_snapshots, verify descending sort and field completeness | `Feature: retry-snapshot-rollback, Property 5: Snapshot listing sort order` |

### Integration Tests

- **Retry → Snapshot → Rollback flow**: End-to-end test using the conversion engine API: trigger retry, verify snapshot created, trigger rollback, verify files restored
- **Analysis Engine proxy**: Mock ConversionEngineClient, verify path resolution, forwarding, and re-enrichment
- **SSE events**: Verify `rollback_complete` event emitted with correct metadata after rollback
- **Wave plan update**: Verify program status updated to match restored snapshot's gate status after rollback
- **Concurrency guard**: Verify rollback rejected when program is IN_FLIGHT
