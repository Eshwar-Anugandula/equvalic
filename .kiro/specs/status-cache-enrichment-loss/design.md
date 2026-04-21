# Status Cache Enrichment Loss — Bugfix Design

## Overview

When `ConversionStatusService.get_conversion_status()` is called after the 5-minute cache TTL expires, it regenerates the status from analysis artifacts only, discarding all conversion enrichment data (health card, gate stages, compilation status, diagnostics). The regenerated status overwrites the enriched `conversion_status.json` on disk, causing the UI to show compilation-failed programs as "Success" with no gate information.

The fix modifies `get_conversion_status()` to detect when a `conversion_output_pointer.json` exists (written by the convert-all endpoint after enrichment) and re-apply enrichment by calling `enrich_with_conversion_health_card()` with the stored output directory. This ensures cache regeneration always produces a fully enriched status when conversion data is available.

## Glossary

- **Bug_Condition (C)**: Cache TTL expires for a project that has been through conversion enrichment, causing `_load_cached_status()` to return `None` and triggering a from-scratch regeneration that loses enrichment data
- **Property (P)**: After cache expiry, the regenerated status SHALL include conversion health card, gate stages, compilation status, diagnostics, and correct output_counts when conversion data exists
- **Preservation**: Analysis-only projects (no conversion), within-TTL cache hits, and the `enrich_with_conversion_health_card()` function itself must remain unchanged
- **`get_conversion_status()`**: The method in `conversion_status_service.py` that returns project status, using a 5-minute disk cache with from-scratch regeneration on expiry
- **`enrich_with_conversion_health_card()`**: The method that merges conversion engine reports (compilation, semantic, testing) into the status dict and saves to disk
- **`conversion_output_pointer.json`**: A file written by the convert-all endpoint at `project_dir/analysis/conversion_output_pointer.json` containing `{"output_dir": "...", "project_id": "..."}` — the path to the conversion output directory

## Bug Details

### Bug Condition

The bug manifests when `get_conversion_status()` is called after the 5-minute cache TTL expires for a project that has previously been enriched with conversion data. The method regenerates the status from analysis artifacts only (input counts, output artifact directories, stage status), which does not include any conversion engine data. It then overwrites the enriched `conversion_status.json` on disk with this stripped-down version.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type {project_id, project_dir, current_time}
  OUTPUT: boolean

  cached_file := project_dir / "analysis" / "conversion_status.json"
  pointer_file := project_dir / "analysis" / "conversion_output_pointer.json"

  RETURN cached_file.exists()
         AND file_age(cached_file, current_time) > 5 minutes
         AND pointer_file.exists()
         AND cached_file_contains_key("conversion_health_card")
END FUNCTION
```

### Examples

- **ORDINV with compilation failure**: `conversion_report.json` shows `compilation_status: "FAIL"` with 4 errors. After cache expiry, `get_conversion_status()` regenerates from analysis artifacts → status shows `output_counts.partial: 0, failed: 0` and status "success" instead of "partial" with 4 compilation errors
- **Program with Gate D healing**: A program went through 3 healing iterations. After cache expiry, all gate stages (A/B/C/D), healing telemetry, and diagnostics disappear — only analysis stages (Discovery, Preprocess, Parse, IR Generation, SQL Extraction, Summarization) remain
- **Health card loss**: The `conversion_health_card` key with overall status, gate summaries, and quality scores is completely absent after cache expiry, making the conversion quality tab empty in the UI
- **Edge case — rapid polling**: Frontend polls `/conversion-status` every 10 seconds. After 5 minutes, the first poll triggers regeneration and overwrites the enriched file. All subsequent polls serve the stripped-down version until the next conversion run

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Within-TTL cache hits must continue to return the cached status without regeneration
- Analysis-only projects (no `conversion_output_pointer.json`) must continue to generate status from analysis artifacts only
- `enrich_with_conversion_health_card()` must continue to work exactly as before — it is called by convert-all, retry-program, and rollback-program endpoints
- First-time status generation (no cached file exists) must continue to generate from analysis artifacts and save to disk
- Cache expiry for analysis-only projects must continue to regenerate from analysis artifacts without attempting conversion enrichment

**Scope:**
All inputs where `conversion_output_pointer.json` does NOT exist in the project's analysis directory should be completely unaffected by this fix. This includes:
- Projects that have only been analyzed (no conversion run)
- Projects where the conversion output directory has been deleted
- Any call to `get_conversion_status()` within the 5-minute TTL window

## Hypothesized Root Cause

Based on the code analysis, the root cause is clear and singular:

1. **Missing re-enrichment after cache expiry**: `get_conversion_status()` (lines 25-80) has only two code paths: (a) return cached status if fresh, or (b) regenerate from scratch using `_count_input_files()`, `_count_output_artifacts()`, and `_get_file_status_list()`. Path (b) has no awareness of conversion data — it only reads analysis artifacts (ast, ir, summary, preprocessed directories). After regeneration, `_save_status_to_disk()` overwrites the enriched file.

2. **No linkage between cache regeneration and enrichment**: The enrichment is performed by `enrich_with_conversion_health_card()` which is called externally (by the convert-all endpoint in `cobol_conversion_modular.py` line ~4070). The `get_conversion_status()` method has no code to detect that enrichment was previously applied or to re-apply it.

3. **Pointer file exists but is unused by status service**: The `conversion_output_pointer.json` file is written by the convert-all endpoint (line ~4084) and read by the artifacts endpoint and retry/rollback endpoints, but `get_conversion_status()` never reads it. This pointer contains exactly the information needed to re-apply enrichment.

## Correctness Properties

Property 1: Bug Condition — Re-enrichment after cache expiry

_For any_ project where the cache TTL has expired AND a `conversion_output_pointer.json` exists with a valid `output_dir` pointing to a directory containing `conversion_report.json`, the fixed `get_conversion_status()` SHALL return a status dict that includes the `conversion_health_card` key, per-file conversion gate stages (Gate A/B/C/D), and accurate `output_counts` reflecting compilation outcomes.

**Validates: Requirements 2.1, 2.3, 2.4**

Property 2: Preservation — Analysis-only projects unchanged

_For any_ project where `conversion_output_pointer.json` does NOT exist (analysis-only project), the fixed `get_conversion_status()` SHALL produce exactly the same result as the original function, with no `conversion_health_card` key and output_counts derived solely from analysis artifact directories.

**Validates: Requirements 3.2, 3.4, 3.5**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_status_service.py`

**Function**: `get_conversion_status()`

**Specific Changes**:

1. **Add re-enrichment after regeneration**: After the base status is built from analysis artifacts (after line ~72 where `status` dict is constructed), check if `conversion_output_pointer.json` exists in `project_dir / "analysis"`.

2. **Read pointer file**: If the pointer file exists, parse it to get the `output_dir` path.

3. **Validate output directory**: Verify that the `output_dir` path exists and contains conversion reports (at minimum, that the directory is accessible).

4. **Call `enrich_with_conversion_health_card()`**: If the output directory is valid, call `self.enrich_with_conversion_health_card(project_dir, Path(output_dir))` to re-apply enrichment. This method already handles loading the status from disk, merging conversion data, recomputing output_counts, and saving back to disk.

5. **Return enriched status**: Use the return value from `enrich_with_conversion_health_card()` as the final status instead of the base status, so the caller gets the fully enriched version.

**Pseudocode for the change:**
```
# After building base status dict and saving to disk...
status = { ... base status from analysis artifacts ... }
if save_to_disk:
    self._save_status_to_disk(project_dir, status)

# NEW: Re-apply conversion enrichment if conversion data exists
pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
if pointer_file.is_file():
    try:
        pointer_data = json.loads(pointer_file.read_text(encoding="utf-8"))
        output_dir = Path(pointer_data.get("output_dir", ""))
        if output_dir.is_dir():
            status = self.enrich_with_conversion_health_card(project_dir, output_dir)
            self.logger.info(f"Re-enriched status after cache expiry for {project_id}")
    except Exception as e:
        self.logger.warning(f"Could not re-enrich after cache expiry: {e}")

return status
```

**Why this approach is minimal and safe:**
- Reuses the existing `enrich_with_conversion_health_card()` method — no new enrichment logic
- Reuses the existing `conversion_output_pointer.json` — no new files or state
- Only triggers when pointer file exists — analysis-only projects are completely unaffected
- Wrapped in try/except — if re-enrichment fails for any reason, the base status is still returned

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the bug on unfixed code, then verify the fix works correctly and preserves existing behavior.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Create a mock project directory with analysis artifacts and a `conversion_output_pointer.json`. Call `enrich_with_conversion_health_card()` to create an enriched status. Then simulate cache expiry (set file mtime to >5 minutes ago) and call `get_conversion_status()`. Assert that the returned status contains `conversion_health_card` — this will fail on unfixed code.

**Test Cases**:
1. **Enriched status lost after cache expiry**: Create enriched status with health card, set mtime to 6 minutes ago, call `get_conversion_status()` — assert `conversion_health_card` is present (will fail on unfixed code)
2. **Output counts revert to analysis-only**: After cache expiry, assert `output_counts.partial > 0` for a project with compilation failures (will fail on unfixed code — shows 0)
3. **Gate stages disappear**: After cache expiry, assert per-file stages include "Compilation (Gate D)" (will fail on unfixed code)
4. **Disk file overwritten**: After cache expiry call, read `conversion_status.json` from disk and assert it contains `conversion_health_card` (will fail on unfixed code)

**Expected Counterexamples**:
- `get_conversion_status()` returns status without `conversion_health_card` key after cache expiry
- `output_counts` show `partial: 0, failed: 0` for projects with compilation failures
- Root cause confirmed: no code path in `get_conversion_status()` reads conversion data after regeneration

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the expected behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := get_conversion_status_fixed(input.project_id, input.project_dir)
  ASSERT "conversion_health_card" IN result
  ASSERT result["files"] contains gate stages for converted programs
  ASSERT result["output_counts"]["partial"] + result["output_counts"]["failed"] reflects compilation failures
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function produces the same result as the original function.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT get_conversion_status_original(input) = get_conversion_status_fixed(input)
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many project configurations (varying numbers of COBOL/JCL/copybook files, different artifact states)
- It catches edge cases like empty projects, projects with only copybooks, projects with partial artifacts
- It provides strong guarantees that analysis-only behavior is unchanged

**Test Plan**: Generate random project directory structures without `conversion_output_pointer.json`. Run both original and fixed `get_conversion_status()` and assert identical output.

**Test Cases**:
1. **Analysis-only project preservation**: Generate projects with various analysis artifacts but no pointer file — verify identical output from original and fixed code
2. **Within-TTL cache hit preservation**: Create a fresh cached status file (< 5 min old) — verify it is returned as-is by both original and fixed code
3. **First-time generation preservation**: Projects with no `conversion_status.json` at all — verify identical fresh generation
4. **Missing output directory**: Pointer file exists but `output_dir` path is invalid — verify graceful fallback to base status (no crash)

### Unit Tests

- Test `get_conversion_status()` with expired cache and valid pointer file → returns enriched status
- Test `get_conversion_status()` with expired cache and no pointer file → returns analysis-only status (unchanged)
- Test `get_conversion_status()` with fresh cache → returns cached status (unchanged)
- Test `get_conversion_status()` with expired cache and pointer file pointing to missing directory → returns base status gracefully
- Test `get_conversion_status()` with expired cache and pointer file with invalid JSON → returns base status gracefully

### Property-Based Tests

- Generate random project structures with/without pointer files and verify: if pointer exists with valid output_dir, status contains `conversion_health_card`; if not, status does not
- Generate random analysis artifact configurations (varying batch_* directories, artifact completeness) without pointer files and verify output matches original function exactly
- Generate random cache ages and verify: age < 5 min returns cached, age >= 5 min triggers regeneration

### Integration Tests

- End-to-end: run convert-all, verify enriched status, wait for cache expiry, call status endpoint, verify enrichment preserved
- Retry-program after cache expiry: verify re-enrichment works correctly after a retry
- Frontend polling simulation: rapid calls across cache boundary, verify consistent enriched responses
