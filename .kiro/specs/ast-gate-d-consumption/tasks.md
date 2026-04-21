# Implementation Plan: AST Gate D Consumption

## Overview

Add AST file loading to the existing artifact pipeline. Two files are modified (`manifest_loader.py`, `generator.py`) and one test file is created. Tasks mirror the existing `load_ir_files()` pattern and follow the project's `hypothesis`-based property test conventions.

## Tasks

- [x] 1. Implement ManifestLoader.load_ast_files()
  - [x] 1.1 Add `load_ast_files(ir_keys=None)` method to `ManifestLoader` in `code-converter-cobol-java/backend_conversion_engine/core/manifest_loader.py`
    - Glob `analysis/batch_*` and `analysis/online_*` directories for `ast/{PROGRAM}_ast.json`
    - Derive program key by stripping `batch_` or `online_` prefix from directory name
    - Parse JSON; on `json.JSONDecodeError` log error with program name and file path, skip
    - Fallback: if no per-program AST files found, try `ast/*.json` at artifacts root (key = file stem)
    - If no AST files found anywhere, log warning and return `{}`
    - If `ir_keys` provided, log warning for each AST key not present in `ir_keys` (orphan detection)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 3.1, 3.3_

  - [ ]* 1.2 Write property test: AST load correctness (key derivation and content)
    - **Property 1: AST load correctness**
    - Generate random program names and valid JSON dicts, create temp directory structures with `batch_` and `online_` prefixed dirs containing AST files, call `load_ast_files()` and assert keys and values match
    - Add to `code-converter-cobol-java/backend_conversion_engine/tests/test_ast_loading_properties.py`
    - **Validates: Requirements 1.1, 1.5, 3.1, 3.2**

  - [ ]* 1.3 Write property test: Invalid JSON exclusion
    - **Property 2: Invalid JSON exclusion**
    - Generate a mix of valid JSON files and files with garbage content, assert only valid entries appear in the result
    - **Validates: Requirements 1.2**

  - [ ]* 1.4 Write property test: Fallback path loading
    - **Property 3: Fallback path loading**
    - Generate AST files only in the fallback `ast/` directory (no per-program analysis dirs), assert all loaded with file-stem keys
    - **Validates: Requirements 1.4**

  - [ ]* 1.5 Write property test: Orphan AST detection
    - **Property 5: Orphan AST detection**
    - Generate AST key sets and IR key sets with non-overlapping AST keys, assert warnings logged for orphans
    - **Validates: Requirements 3.3**

- [x] 2. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Integrate AST loading into ConversionEngine
  - [x] 3.1 Add AST loading call in `ConversionEngine.__init__()` in `code-converter-cobol-java/backend_conversion_engine/core/generator.py`
    - After `self.ir_files = self.loader.load_ir_files()`, add try/except block calling `self.loader.load_ast_files(ir_keys=set(self.ir_files.keys()))`
    - Store result in `self.ast_files`
    - Log count of loaded AST programs on success
    - On unexpected exception, log warning with traceback and set `self.ast_files = {}`
    - _Requirements: 2.1, 2.2, 2.3_

  - [ ]* 3.2 Write property test: ConversionEngine AST resilience
    - **Property 4: ConversionEngine AST resilience**
    - Mock `ManifestLoader.load_ast_files` to either return a dict or raise an exception, assert `ConversionEngine.ast_files` is always a `dict` after init
    - Add to `code-converter-cobol-java/backend_conversion_engine/tests/test_ast_loading_properties.py`
    - **Validates: Requirements 2.1, 2.3**

  - [ ]* 3.3 Write unit tests for AST loading edge cases
    - Empty analysis directory returns `{}`
    - Single program with valid AST loads correctly
    - `batch_` and `online_` prefix stripping produces expected keys
    - Fallback path only used when per-program directories yield no results
    - ConversionEngine `ast_files` is `{}` when loader raises `RuntimeError`
    - Orphan warning logged when AST exists for program not in IR keys
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 2.3, 3.1, 3.3_

- [x] 4. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests use `hypothesis` with minimum 100 examples, matching existing project conventions
- Scope is strictly load-and-store — no Gate D consumer wiring
