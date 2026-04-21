# Implementation Plan: Dependency-Aware Healing

## Overview

Implement the `DependencyResolver` class in `core/dependency_resolver.py`, integrate it into `PostCompilationHealingModule`, and add property-based tests (Hypothesis) plus unit tests. Each task builds incrementally — data models first, then resolver logic, then healing module integration, then wiring and tests.

## Tasks

- [x] 1. Create DependencyResolver scaffolding and data models
  - [x] 1.1 Create `core/dependency_resolver.py` with data models and class skeleton
    - Create `TypeSignature`, `ImportResolution`, and `DependencyResolverState` dataclasses
    - Create `DependencyResolver` class with `__init__`, `reset()`, and `get_module_for_file()` stubs
    - Import Maven validator functions: `_parse_pom_modules`, `_parse_pom_dependencies`, `_build_package_to_module_map`, `_add_dependency_to_pom`
    - `__init__` should parse parent POM modules list and raise `ValueError` if parent `pom.xml` is missing or unparseable
    - `reset()` clears `pom_deps_cache`, `pkg_module_map`, and `type_sig_cache`
    - _Requirements: 4.1, 4.2, 4.7_

  - [x] 1.2 Write property test for reset (Property 8: Reset clears all cached state)
    - **Property 8: Reset clears all cached state**
    - **Validates: Requirements 4.7**
    - Use Hypothesis to generate random module names and populate caches, then call `reset()` and assert all caches are empty

- [x] 2. Implement POM dependency caching and ensure_pom_dependency
  - [x] 2.1 Implement `_get_pom_deps()` and `ensure_pom_dependency()`
    - `_get_pom_deps(module_name)` parses POM deps on first access, caches result in `pom_deps_cache`
    - `ensure_pom_dependency(failing_module, target_module)` checks cache, calls `_add_dependency_to_pom` if missing, updates cache on success
    - Same-module case (`failing_module == target_module`) returns `True` immediately without POM check
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_

  - [x] 2.2 Write property test for same-module bypass (Property 2)
    - **Property 2: Same-module bypass**
    - **Validates: Requirements 1.6**
    - Generate random (module, file_path) pairs in the same module; verify `ensure_pom_dependency` returns `True` without calling `_parse_pom_dependencies`

  - [x] 2.3 Write property test for POM-aware import resolution (Property 1)
    - **Property 1: POM-aware import resolution correctness**
    - **Validates: Requirements 1.1, 1.2, 1.3**
    - Generate random multi-module layouts with POM dep lists; verify `ensure_pom_dependency` returns `True` only when dep exists or was added, `False` when addition fails

  - [x] 2.4 Write property test for cache-once-per-pass (Property 3)
    - **Property 3: Cache-once-per-pass invariant**
    - **Validates: Requirements 1.7, 2.5, 3.6**
    - Generate random sequences of resolver calls; count underlying parse/scan invocations via mocks; verify each called at most once per unique module

- [x] 3. Implement package→module map resolution
  - [x] 3.1 Implement `_get_package_to_module_map()` and `resolve_import()`
    - `_get_package_to_module_map()` calls `_build_package_to_module_map` on first access, caches result
    - `resolve_import(class_name, failing_module, failing_file)` implements the resolution order: unique match → POM-dep preferred → priority heuristic tiebreaker → None
    - Priority heuristic order: domain > repository > model > other > service
    - Log resolution path at DEBUG level
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.7_

  - [x] 3.2 Write property test for unique class direct resolution (Property 4)
    - **Property 4: Unique class direct resolution**
    - **Validates: Requirements 2.2**
    - Generate random package→module maps with unique class entries; verify `resolve_import` returns the correct FQN without consulting priority heuristic

  - [x] 3.3 Write property test for ambiguous class disambiguation (Property 5)
    - **Property 5: Ambiguous class disambiguation**
    - **Validates: Requirements 2.3, 2.4**
    - Generate random maps with duplicate class names across modules, varying POM dep declarations; verify POM-dep preference and priority tiebreaker

- [x] 4. Implement type signature extraction
  - [x] 4.1 Implement `_scan_type_signatures()`, `_get_type_signatures()`, and `extract_type_signature()`
    - `_scan_type_signatures(module_name)` parses Java source files for field declarations (`<access> <type> <name>;`) and method return types (`<access> <return_type> <name>(<params>)`)
    - `_get_type_signatures(module_name)` caches per module
    - `extract_type_signature(class_name, member_name, failing_module)` only scans declared POM-dep modules
    - Skip modules with missing or empty source directories, log at DEBUG
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [x] 4.2 Write property test for Java declaration parsing (Property 7)
    - **Property 7: Java declaration parsing round-trip**
    - **Validates: Requirements 3.4**
    - Generate random valid Java field/method declarations; verify extracted type matches the declared type

  - [x] 4.3 Write property test for type signature extraction scope (Property 6)
    - **Property 6: Type signature extraction scoped to POM dependencies**
    - **Validates: Requirements 3.1, 3.2, 3.5**
    - Generate random module layouts with POM deps; verify only declared-dep modules are scanned

- [x] 5. Checkpoint
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Integrate DependencyResolver into PostCompilationHealingModule
  - [x] 6.1 Modify `PostCompilationHealingModule.__init__` to accept `project_root` and `group_id`
    - Add optional `project_root: Optional[Path]` and `group_id: Optional[str]` parameters
    - Store them as instance attributes; set `_dependency_resolver = None` and `_resolver_init_failed = False`
    - _Requirements: 4.1, 4.3_

  - [x] 6.2 Implement `_get_resolver()` lazy initializer
    - Return cached resolver if already initialized
    - If `_resolver_init_failed` is `True`, return `None` immediately
    - If `project_root` is set and parent `pom.xml` exists, create `DependencyResolver`
    - On init failure, set `_resolver_init_failed = True`, log WARNING, return `None`
    - _Requirements: 4.2, 4.4, 4.5_

  - [x] 6.3 Enhance `_heal_missing_import` to use DependencyResolver
    - Call `_get_resolver()` to obtain resolver (may be `None`)
    - If resolver available: call `resolve_import()` for class resolution, then `ensure_pom_dependency()` before injecting import
    - If `ensure_pom_dependency` fails: skip import injection, log WARNING with class name, source module, target module
    - If resolver unavailable or `resolve_import` returns `None`: fall back to existing `_discover_import_in_project`
    - Log resolution path (map-based vs fallback) at DEBUG
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.6, 5.1, 5.2, 5.4_

  - [x] 6.4 Enhance `_heal_type_mismatch` to use DependencyResolver
    - Call `_get_resolver()` to obtain resolver
    - If resolver available: call `extract_type_signature()` before falling back to `enhanced_registry`
    - If type signature found: use it for the fix, log at DEBUG
    - If not found: fall back to existing `enhanced_registry` and regex-based inference
    - _Requirements: 3.1, 3.2, 3.3, 5.5_

  - [x] 6.5 Wire resolver reset into healing pass boundaries
    - In `heal_parsed_errors` and `heal_compilation_errors`, call `resolver.reset()` at the start of each pass (if resolver exists)
    - Pass `project_path` to `_get_resolver()` as fallback `project_root` when constructor arg was not provided
    - _Requirements: 4.6, 4.7_

- [x] 7. Checkpoint
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Logging, edge cases, and unit tests
  - [x] 8.1 Add logging for all dependency-aware decisions
    - INFO when POM dependency is added (source module, target module, artifact ID)
    - WARNING when import injection skipped due to failed POM addition (class name, source module, target module)
    - INFO when ambiguous class resolved via package→module map (all candidates, chosen resolution)
    - DEBUG when falling back to file-system scan (reason)
    - DEBUG when type signature extracted (class name, member name, inferred type)
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

  - [x] 8.2 Write unit tests for edge cases
    - No parent POM (single-module layout): verify all dependency-aware features disabled, existing behavior unchanged
    - Empty package→module map: verify fallback to `_discover_import_in_project`
    - `_add_dependency_to_pom` failure: verify import injection skipped, warning logged
    - Missing module source directory: verify module skipped, DEBUG logged
    - Backward compatibility: `PostCompilationHealingModule` without `project_root` behaves identically to current implementation
    - Lazy initialization: verify resolver is not created at construction time
    - _Requirements: 1.5, 1.8, 2.6, 3.3, 3.7, 4.3, 4.4, 4.5_

  - [x] 8.3 Write unit tests for logging verification
    - Verify INFO/WARNING/DEBUG messages contain required fields per Requirement 5
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

- [x] 9. Final checkpoint
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests use Hypothesis with a minimum of 100 iterations per property
- The resolver never raises exceptions that crash the healing pass — all errors are caught and logged
- All file paths use `pathlib.Path` for cross-platform compatibility
