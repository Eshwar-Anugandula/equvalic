# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Enrichment Data Lost After Cache Expiry
  - **CRITICAL**: This test MUST FAIL on unfixed code — failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior — it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate enrichment data is discarded after cache TTL expires
  - **Scoped PBT Approach**: Scope the property to the concrete failing case: a project with an expired `conversion_status.json` (>5 min old) AND a valid `conversion_output_pointer.json` pointing to a directory with `conversion_report.json`
  - **Test setup**:
    1. Create a mock project directory with analysis artifacts (batch_PROG1 with ast/ir/summary/preprocessed)
    2. Create `conversion_output_pointer.json` at `project_dir/analysis/conversion_output_pointer.json` with `{"output_dir": "<temp_conversion_dir>", "project_id": "test"}`
    3. Create a `conversion_report.json` in the conversion output dir with `compilation_report.programs.PROG1.compilation_status: "FAIL"` and program_outcomes
    4. Call `get_conversion_status()` to generate initial status, then call `enrich_with_conversion_health_card()` to enrich it
    5. Set `conversion_status.json` mtime to >5 minutes ago (simulate cache expiry)
    6. Call `get_conversion_status()` again
  - **Assertions** (expected behavior from design):
    - `"conversion_health_card"` key is present in the returned status
    - Per-file stages include `"Compilation (Gate D)"` entries
    - `output_counts["partial"]` > 0 for projects with compilation failures (not 0)
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct — it proves the bug exists: `conversion_health_card` is absent, gate stages are missing, output_counts show partial=0)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Analysis-Only Projects Unchanged After Fix
  - **IMPORTANT**: Follow observation-first methodology
  - **Test setup**: Generate random project directory structures WITHOUT `conversion_output_pointer.json` (analysis-only projects)
  - **Observation phase** (run on UNFIXED code):
    - Observe: project with full artifacts (ast/ir/summary/preprocessed) and expired cache → status has no `conversion_health_card`, output_counts derived from artifact directories
    - Observe: project with no `conversion_status.json` at all → fresh generation from analysis artifacts only
    - Observe: project with fresh cache (<5 min) → cached status returned as-is
    - Observe: project with partial artifacts → output_counts reflect partial status correctly
  - **Property-based test**: For all project configurations where `conversion_output_pointer.json` does NOT exist:
    - `"conversion_health_card"` key MUST NOT be present in the returned status
    - `output_counts` are derived solely from analysis artifact directories (ast/ir/summary/preprocessed presence)
    - File stages contain only analysis stages (Discovery, Preprocess, Parse, IR Generation, SQL Extraction, Summarization) — no Gate A/B/C/D stages
    - Result from fixed code matches result from original code exactly
  - **Additional preservation cases**:
    - Within-TTL cache hit: create fresh `conversion_status.json` (<5 min old), verify it is returned as-is without regeneration
    - First-time generation: no cached file exists, verify fresh generation from analysis artifacts
    - Pointer file exists but `output_dir` path is invalid/missing → graceful fallback to base status (no crash)
    - Pointer file exists but contains invalid JSON → graceful fallback to base status (no crash)
  - Verify tests PASS on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.4, 3.5_

- [x] 3. Fix for status cache enrichment loss on cache expiry
  - [x] 3.1 Implement the fix in `get_conversion_status()`
    - In `Code_converter_analysis/c2j_analysis_engine/backend_engine_cbl_java/services/conversion_status_service.py`, modify `get_conversion_status()`
    - After the base status is built and saved to disk (after `self._save_status_to_disk(project_dir, status)`), add re-enrichment logic:
      1. Check if `conversion_output_pointer.json` exists at `project_dir / "analysis" / "conversion_output_pointer.json"`
      2. If it exists, parse it to get the `output_dir` path
      3. Validate that `output_dir` is a directory that exists
      4. Call `self.enrich_with_conversion_health_card(project_dir, Path(output_dir))` to re-apply enrichment
      5. Use the return value as the final status
    - Wrap in try/except so if re-enrichment fails, the base status is still returned
    - Log info on successful re-enrichment, warning on failure
    - _Bug_Condition: isBugCondition(input) where cached_file age > 5 min AND conversion_output_pointer.json exists_
    - _Expected_Behavior: returned status includes conversion_health_card, gate stages, accurate output_counts when conversion data exists_
    - _Preservation: analysis-only projects (no pointer file) are completely unaffected; within-TTL cache hits unchanged; enrich_with_conversion_health_card() itself unchanged_
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 3.5_
  - [x] 3.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Enrichment Data Preserved After Cache Expiry
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - The test from task 1 encodes the expected behavior (conversion_health_card present, gate stages present, output_counts accurate)
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.1, 2.3, 2.4_
  - [x] 3.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Analysis-Only Projects Still Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)
    - _Requirements: 3.1, 3.2, 3.4, 3.5_

- [x] 4. Checkpoint - Ensure all tests pass
  - Run the full test suite to confirm no regressions
  - Verify bug condition test (Property 1) passes — enrichment data preserved after cache expiry
  - Verify preservation tests (Property 2) pass — analysis-only projects unchanged
  - Ensure no other tests in the project are broken by the change
  - Ask the user if questions arise
