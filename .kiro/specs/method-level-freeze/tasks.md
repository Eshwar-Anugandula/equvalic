# Implementation Plan: Method-Level Freeze

## Overview

Implement method-level freeze for retry: extract working method bodies from snapshot Java files and inject them directly into the regenerated service class, skipping LLM calls for non-failed methods. Build incrementally — snapshot extraction first, then scope loading, then freeze integration in the paragraph loop, then observability, then tests.

## Tasks

- [x] 1. Implement method extraction in SnapshotManager
  - [x] 1.1 Add `_find_service_java_in_snapshot()` private helper to `core/snapshot_manager.py`
    - Walk the `module/` directory tree inside a snapshot looking for `{PascalCase(program_name)}Service.java`
    - Return `Optional[Path]` — `None` if not found
    - Use `pathlib` for all path construction
    - _Requirements: 3.1, 3.4_

  - [x] 1.2 Add `_extract_methods_from_java()` private helper to `core/snapshot_manager.py`
    - Implement the brace-depth counting state machine from the design (SCANNING → IN_METHOD)
    - Handle nested braces, string/char literals, single-line comments (`//`), and block comments (`/* */`)
    - Capture annotations, Javadoc, method signature, and body through the matching closing brace
    - Use the `_METHOD_SIG_RE` regex pattern from the design to detect method signatures
    - Return `Dict[str, str]` mapping method names to their full method text
    - _Requirements: 3.2, 3.5_

  - [x] 1.3 Add `read_method_from_snapshot()` public method to `SnapshotManager`
    - Accept `program_name`, `method_name`, and optional `snapshot_id`
    - When `snapshot_id` is omitted, use `get_latest_snapshot_id()`
    - Locate the service Java file via `_find_service_java_in_snapshot()`
    - Extract the requested method via `_extract_methods_from_java()` and return its body, or `None`
    - Log a warning and return `None` when snapshot dir or Java file is missing
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.6_

  - [x] 1.4 Add `read_all_methods_from_snapshot()` public method to `SnapshotManager`
    - Accept `program_name` and optional `snapshot_id`
    - Single-pass extraction returning `Dict[str, str]` for all methods in the file
    - Return empty dict when snapshot or file not found
    - _Requirements: 4.1_

- [x] 2. Checkpoint — Verify SnapshotManager extraction
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Implement scope file loading in ServiceGenerator
  - [x] 3.1 Add `_load_retry_method_scope()` private method to `ServiceGenerator` in `generators/service_generator.py`
    - Read `retry_method_scope.json` from the output directory
    - Parse JSON and extract `scope`, `failed_methods`, `program_name`
    - Return `None` if file missing, malformed JSON (log WARNING), or `program_name` mismatch (log WARNING)
    - Log at DEBUG level when file does not exist
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

- [x] 4. Integrate freeze logic into the paragraph loop
  - [x] 4.1 Add `_build_frozen_method_cache()` private method to `ServiceGenerator`
    - Instantiate or receive a `SnapshotManager` and call `read_all_methods_from_snapshot()`
    - Return the method cache dict; return empty dict on failure
    - _Requirements: 4.2_

  - [x] 4.2 Modify `generate_service()` in `ServiceGenerator` to wire freeze logic
    - Before the paragraph loop: call `_load_retry_method_scope()` with the output directory and `program_name`
    - When scope is `"method_local"` and scope data is valid: call `_build_frozen_method_cache()`
    - If cache is empty: log warning and fall back to full LLM generation
    - Inside the paragraph loop: map paragraph name via `NamingUtils.paragraph_to_method_name()`, check if method is in `failed_methods`
    - If not in `failed_methods` and found in cache: use frozen body, append to `generated_methods`, skip LLM call
    - If not in `failed_methods` but missing from cache: log warning, fall back to LLM for that method, record as fallback
    - If in `failed_methods` or scope is `"class_level"`: use existing LLM generation path
    - Track frozen, regenerated, and fallback method lists throughout the loop
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 4.2, 4.3_

- [x] 5. Checkpoint — Verify freeze integration
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Add observability — trace file and logging
  - [x] 6.1 Add `_write_freeze_trace()` private method to `ServiceGenerator`
    - Write `method_freeze_trace.json` to the output directory with fields: `program_name`, `scope`, `snapshot_id`, `frozen_methods`, `regenerated_methods`, `fallback_methods`, `total_methods`, `frozen_count`, `regenerated_count`, `fallback_count`, `timestamp`
    - Do NOT write the trace file when scope is `"class_level"`
    - Catch and log write failures as WARNING (non-fatal)
    - _Requirements: 5.4, 5.5_

  - [x] 6.2 Add per-method and summary logging to the paragraph loop in `generate_service()`
    - Log INFO `"frozen from snapshot"` for each frozen method
    - Log INFO `"regenerated via LLM"` for each regenerated method
    - Log INFO summary after loop: total count, frozen count, regenerated count
    - Log INFO when scope is `"class_level"` indicating all methods regenerated due to class-level scope
    - Call `_write_freeze_trace()` at end of loop when scope is `"method_local"`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

- [x] 7. Checkpoint — Verify observability
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 8. Property-based tests (Hypothesis)
  - [ ]* 8.1 Write property test for scope file round-trip
    - **Property 1: Scope file round-trip**
    - Generate arbitrary valid `retry_method_scope.json` payloads with Hypothesis; write to disk, load via `_load_retry_method_scope()`, assert fields match
    - **Validates: Requirement 1.1**

  - [ ]* 8.2 Write property test for program name mismatch rejection
    - **Property 2: Program name mismatch rejects scope file**
    - Generate two distinct program names; write scope file with name A, load with name B, assert result is `None`
    - **Validates: Requirement 1.4**

  - [ ]* 8.3 Write property test for freeze/regenerate decision correctness
    - **Property 3: Freeze/regenerate decision correctness**
    - Generate arbitrary paragraph lists and `failed_methods` subsets; verify LLM is called only for failed methods and cache is used for all others
    - **Validates: Requirements 2.1, 2.2, 2.6**

  - [ ]* 8.4 Write property test for class-level scope bypass
    - **Property 4: Class-level scope bypasses freeze**
    - Generate arbitrary paragraph lists with scope `"class_level"`; verify LLM is called for every paragraph regardless of `failed_methods`
    - **Validates: Requirement 2.3**

  - [ ]* 8.5 Write property test for method extraction round-trip
    - **Property 5: Method extraction round-trip**
    - Generate syntactically valid Java service classes with varying nesting, string literals with braces, and comments; extract all methods via `_extract_methods_from_java()`, assert N entries returned and each is character-identical to the original
    - **Validates: Requirements 3.2, 3.5, 3.7, 4.1**

  - [ ]* 8.6 Write property test for trace file partition correctness
    - **Property 6: Trace file partitions methods correctly**
    - Generate arbitrary freeze scenarios; verify `frozen_count + regenerated_count + fallback_count == total_methods`, lists are disjoint, and union equals full method set
    - **Validates: Requirements 5.3, 5.4**

- [ ] 9. Unit tests for edge cases
  - [ ]* 9.1 Write unit tests for `_load_retry_method_scope()` edge cases
    - Scope file missing → returns `None`, all methods via LLM
    - Scope file malformed JSON → returns `None`, logs WARNING
    - `program_name` mismatch → returns `None`, logs WARNING
    - _Requirements: 1.2, 1.3, 1.4_

  - [ ]* 9.2 Write unit tests for `SnapshotManager` extraction edge cases
    - Snapshot directory missing → returns `None` / empty dict
    - Service Java file not found in module tree → returns `None` / empty dict
    - `read_method_from_snapshot()` with explicit `snapshot_id` parameter
    - Method name not present in file → returns `None`
    - _Requirements: 2.4, 3.3, 3.4, 3.6_

  - [ ]* 9.3 Write unit tests for freeze integration edge cases
    - `read_all_methods_from_snapshot()` returns empty dict → fallback to full LLM
    - Single method missing from cache → LLM fallback for that method only, others frozen
    - _Requirements: 2.5, 4.3_

  - [ ]* 9.4 Write unit tests for observability
    - Frozen method log contains `"frozen from snapshot"`
    - Regenerated method log contains `"regenerated via LLM"`
    - Class-level scope → no `method_freeze_trace.json` written
    - _Requirements: 5.1, 5.2, 5.5_

- [x] 10. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation after each major component
- Property tests validate universal correctness properties from the design document
- Unit tests cover specific edge cases and fallback paths
- All file paths use `pathlib.Path` per workspace cross-platform rules
