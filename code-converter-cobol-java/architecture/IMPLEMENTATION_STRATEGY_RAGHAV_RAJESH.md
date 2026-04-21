# Implementation Strategy: Bringing R&D Features into Stable

**Date:** February 24, 2026  
**Reference:** [ARCHITECTURE_COMPARISON_RAGHAV_VS_RAJESH.md](./ARCHITECTURE_COMPARISON_RAGHAV_VS_RAJESH.md)  
**Codebase:** `backend_conversion_engine/`

This document defines a phased implementation strategy to integrate the recommended R&D capabilities into your stable pipeline. Each phase has clear deliverables, acceptance criteria, and integration points.

---

## Quick reference checklist

| Phase | Key deliverable | Main files to touch |
|-------|-----------------|----------------------|
| **0** | IR deduplication before Gate A | ✅ Done: `core/ir_deduplication.py`, `core/generator.py` |
| **1** | Gate B.8 guaranteed validation | ✅ Done: `core/guaranteed_post_llm_validation.py`, `generators/service_generator.py` |
| **2** | Phase 7 type consistency loop | ✅ Done: `core/post_generation_type_consistency.py`, `core/generator.py` |
| **3** | Healing: circuit breaker, max iters, cleanup | ✅ Done: `core/post_compilation_healing_module.py`, `core/generator.py` |
| **4** | Testing report + config | ✅ Done: `core/generator.py` (testing_report.json), `include_math_validation` |
| **5** | Structural repair (regex, no tree-sitter) | ✅ Done: `core/java_structural_repair.py`, called after each heal |
| **6** | DB2 host-var table + hints | ✅ Done: `config`, `utils/prompt_builder.py`, healing DB2 hints |
| **7** | Batch + dialects (later) | New: orchestrator, API, dialect registry |

**Order:** 0 → 1 → 2 → 3 → 4, then 5/6 as needed, 7 when scaling.

---

## Strategy Overview

| Phase | Name | Effort | Dependencies | Outcome |
|-------|------|--------|--------------|---------|
| **0** | IR deduplication (optional) | 1–2 days | None | Clean IR for multi-program input |
| **1** | Gate B.8 – Guaranteed post-LLM validation | 3–4 days | None | 5 critical sanitizers always run |
| **2** | Phase 7 – Type consistency engine | 4–5 days | Phase 1 optional | Convergence loop + oscillation detection |
| **3** | Healing hardening | 3–4 days | None | Circuit breaker, max iterations, optional AST cleanup |
| **4** | Phase 9 – Testing module wiring | 2–3 days | None | Test generation + execution from augmentation |
| **5** | Tree-sitter structural repair (optional) | 5–7 days | Phase 3 | Pass 0 garbage + truncated-duplicate safety |
| **6** | DB2/SQL enhancements | 2–3 days | None | Host-var table, DB2 fixers/hints |
| **7** | Batch + dialects (later) | 10+ days | Phases 1–4 | Orchestrator, stop-ship, REST, plugins |

**Recommended order:** 0 → 1 → 2 → 3 → 4, then 5 and 6 as needed, 7 when you need scale/dialects.

---

## Phase 0: IR Deduplication (Optional)

**When to do it:** Only if you support multi-program or repo-level conversion with shared copybooks.

### Objectives
- Run a deduplication pass before any generation so IR has no duplicate entities across programs.
- Merge shared copybook definitions.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 0.1 | Copy and adapt `ir_deduplication_service.py` from `augmentation_files_to_copy/priority_1_critical/modules_generation_services/` into `core/` (e.g. `core/ir_deduplication.py`). | Dev | New module with imports fixed for your package layout. |
| 0.2 | Add config flag `generation.ir_deduplication.enabled` (default `false`) and `generation.ir_deduplication.min_programs` (e.g. 2). | Dev | Config schema and default in `generation_config.yaml`. |
| 0.3 | At the start of `ConversionEngine.generate_all()`, if `artifacts_dir` contains multiple programs (or a repo manifest) and dedup is enabled, call deduplication and replace in-memory IR/manifest with deduplicated result. | Dev | Single call site before Gate A. |
| 0.4 | Unit test: two programs sharing a copybook → one merged entity set. | Dev | Test in `tests/` or equivalent. |

### Integration point
- **File:** `core/generator.py`  
- **Method:** `generate_all()`  
- **Insert:** Before the first `with FlowTracker("Gate A", ...)` block:
  ```python
  if self._should_run_ir_deduplication():
      self._run_ir_deduplication()
  ```

### Acceptance criteria
- [ ] When enabled with multi-program input, duplicate entities are merged; single-program input is unchanged.
- [ ] No regression in single-program conversion.

---

## Phase 1: Gate B.8 – Guaranteed Post-LLM Validation

**Goal:** A single, always-on step that runs after LLM + Pattern Library + your 9 fixes and applies 5 critical sanitizers. No try/except that can skip this step.

### Sanitizers to implement (from R&D Gate B.8)

1. **BigDecimal constructors** – Balanced-paren scan; fix invalid `new BigDecimal(...)` patterns (e.g. wrong arg count, double-wrapping).
2. **Undeclared CICS/repository variables** – Infer entity type from usage (e.g. `repository.findBy...`) and add correct type if variable is used but not declared.
3. **Undeclared logic variables** – For-loop indices and if-condition variables that are used but not declared; add declaration or fix scope.
4. **Intra-class method arity** – Method call arity mismatches within the same class; fix or add overload.
5. **Duplicate CICS/repository blocks** – Duplicate `Optional.empty()` or similar repository-result blocks; deduplicate.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 1.1 | Add new module `core/guaranteed_post_llm_validation.py` with class `GuaranteedPostLLMValidation` and method `validate_and_fix(java_method_code: str, context: dict) -> str`. | Dev | Module with all 5 sanitizers implemented (or stubbed with TODO for 1.2). |
| 1.2 | Implement each sanitizer (regex or simple AST) and add unit tests per sanitizer (from augmentation or from R&D HLD description). | Dev | 5 sanitizer functions + tests. |
| 1.3 | In `generators/service_generator.py`, after every path that produces final method code (e.g. after `_post_process_llm_code` and after Reviewer Agent correction), call `GuaranteedPostLLMValidation.validate_and_fix()` and use the returned string as the final method body. | Dev | Single helper used in all code paths that set method body. |
| 1.4 | Add config `generation.gate_b8.enabled` (default `true`) and `generation.gate_b8.sanitizers` (list of sanitizer names to run). | Dev | Config and conditional execution. |
| 1.5 | Document in ARCHITECTURE_HLD_v2.md as “Gate B.8: Guaranteed Post-LLM Validation”. | Dev | HLD section. |

### Integration points
- **File:** `generators/service_generator.py`  
- **Places:**  
  - After `_post_process_llm_code(...)` in `_generate_method_from_paragraph` (and any path that returns method code).  
  - After Reviewer Agent returns corrected code: run B.8 on the corrected code before writing.  
- **Example (conceptual):**
  ```python
  method_code = self._post_process_llm_code(method_code, variable_mapping)
  if self.gate_b8:
      method_code = self.gate_b8.validate_and_fix(method_code, {...})
  return method_code
  ```

### Acceptance criteria
- [x] Gate B.8 runs on every generated method when enabled; no code path skips it.
- [ ] Each of the 5 sanitizers has at least one unit test (optional follow-up).
- [ ] First-pass compilation rate improves or stays the same (no regression).

---

## Phase 2: Phase 7 – Type Consistency Engine

**Goal:** After all Java files are generated and written, run a type-consistency pass that builds a registry from generated code, applies deterministic type fixes, and recompiles in a loop with max iterations and oscillation detection.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 2.1 | Decide engine: use existing `core/type_consistency_engine.py` (TypeConsistencyEngine) or integrate `augmentation_files_to_copy/priority_1_critical/core/automatic_type_consistency_engine.py` (and `enhanced_variable_registry.py`). If the latter, copy into `core/`, fix imports, and wrap in a thin adapter that matches your existing interface (e.g. `run(java_output_dir) -> success, report`). | Dev | Single entry point: e.g. `TypeConsistencyEngine.run(self.writer.output_dir)` or `AutomaticTypeConsistencyEngine.ensure_consistency(...)`. |
| 2.2 | Add **oscillation detection**: track applied fixes per iteration (e.g. set of (file, line, fix_type)); if the same set reappears or no progress for 2 consecutive runs, break and log. | Dev | Logic inside the engine or in generator. |
| 2.3 | In `core/generator.py`, after the “Code generation complete!” summary and **before** `_run_compilation_healing_pipeline()`, add Phase 7: write all files to disk if not already (your writer already writes incrementally), then call the type consistency engine with `max_iterations=5` and oscillation check. If the engine modifies files, ensure `self.writer` state (e.g. `files_written`) stays consistent. | Dev | New block in `generate_all()` between summary and Gate C. |
| 2.4 | Config: `generation.type_consistency_phase.enabled`, `max_iterations`, `oscillation_check`. | Dev | Config schema. |
| 2.5 | Log Phase 7 result (fixes applied, iterations, oscillation detected). | Dev | Logs and optional report file. |

### Integration point
- **File:** `core/generator.py`  
- **Method:** `generate_all()`  
- **Insert:** After the “Code generation complete!” / summary block and before:
  ```python
  # Gate C: Compilation & Healing
  with FlowTracker("Gate C", "Compilation"):
  ```
  Add:
  ```python
  # Phase 7: Type consistency (post–file-writing)
  with FlowTracker("Phase 7", "Type Consistency"):
      if self._should_run_type_consistency_phase():
          self._run_type_consistency_phase()
  ```

### Acceptance criteria
- [ ] Phase 7 runs after all generation, before Maven compile.
- [ ] Type consistency loop runs at most N times and stops on oscillation or no change.
- [ ] Compilation success rate after Phase 7 is measured (baseline vs with Phase 7).

---

## Phase 3: Healing Hardening

**Goal:** Circuit breaker, configurable max healing iterations (e.g. 20), and optional post-healing AST cleanup so that each LLM healing step doesn’t leave garbage in the source.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 3.1 | **Circuit breaker:** In `core/post_compilation_healing_module.py`, add a simple circuit breaker: after N consecutive healing attempts that don’t reduce the error count (e.g. same or more errors), stop healing and return. Config: `generation.compilation.healing_circuit_breaker_failures` (e.g. 3). | Dev | Circuit breaker in healing loop. |
| 3.2 | **Max iterations:** Make `max_healing_attempts` (or equivalent) configurable; raise default from 3 to 20 (or 10) and document. Config: `generation.compilation.max_healing_attempts`. | Dev | Config and loop limit. |
| 3.3 | **Post-healing AST cleanup (optional):** After each LLM healing action (when the healer modifies a file), run a cleanup step: remove garbage (ERROR nodes / obvious fragments) and remove truncated-duplicate blocks with a **safety guard** (e.g. require keyword + 2nd/3rd token match so getters/setters and same-prefix fields aren’t removed). If tree-sitter is not yet integrated, implement a minimal regex-based “truncated duplicate” remover with the same safety guard. | Dev | Function `_post_healing_ast_cleanup(file_path)` or `_post_healing_cleanup(java_code) -> java_code` called after each heal. |
| 3.4 | Call this cleanup from the healing loop in `_run_maven_compile_with_healing` (after `healing_module.heal_compilation_errors` and before next `mvn compile`). | Dev | Integration in `generator.py` or inside healing module. |

### Integration points
- **File:** `core/post_compilation_healing_module.py` – circuit breaker, max iterations, cleanup.
- **File:** `core/generator.py` – `_run_maven_compile_with_healing` calls cleanup after healing when applicable.

### Acceptance criteria
- [ ] Healing stops after max_healing_attempts or circuit breaker.
- [ ] Post-healing cleanup runs after each healing step when enabled; no removal of valid getters/setters (safety guard tested).

---

## Phase 4: Phase 9 – Testing Module Wiring

**Goal:** Use the augmentation testing module (test generator, executor, validator, math validation) so that after compile/heal you generate and run tests and report pass/fail.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 4.1 | Confirm whether `core/testing_orchestrator.py` (already imported in `generator.py`) is the same as or different from `augmentation_files_to_copy/priority_3_testing/modules_testing/services/testing_orchestrator.py`. If different and augmentation is richer, replace or wrap so that `TestingOrchestrator.run_tests(output_dir, service_files)` generates tests, runs them (e.g. Maven), and returns a report with generated paths and test result. | Dev | Single testing entry point used by Gate D. |
| 4.2 | If math validation is missing, add a step that runs `math_validation_service.generate_math_tests(...)` (or equivalent) and include in the test suite. | Dev | Optional math validation in test phase. |
| 4.3 | Ensure Gate D (`_run_testing_phase`) uses this orchestrator and that the report is stored (e.g. `self.testing_report`) and optionally written to disk (e.g. `testing_report.json`). | Dev | Report format and persistence. |
| 4.4 | Add config `generation.testing.include_math_validation`. | Dev | Config flag. |

### Integration point
- **File:** `core/generator.py` – `_run_testing_phase()` already exists; ensure it uses the chosen TestingOrchestrator and report format.

### Acceptance criteria
- [ ] After compile/heal, tests are generated and executed.
- [ ] Test pass/fail and count are logged and available in the report.

---

## Phase 5: Tree-sitter Structural Repair (Optional)

**Goal:** Use tree-sitter for Java to remove garbage (ERROR nodes) and truncated-duplicate blocks with a safety guard, in Gate C and after each healing step.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 5.1 | Add dependency: `tree-sitter` and `tree-sitter-java` (or equivalent). Create a small module `core/java_structural_repair.py` with: `remove_garbage_via_ast(java_code: str) -> str`, `remove_truncated_duplicates(java_code: str, safety_guard=True) -> str`, and `post_healing_ast_cleanup(java_code: str) -> str` (calls both). | Dev | Module with AST-based cleanup. |
| 5.2 | Implement safety guard for truncated duplicates: e.g. require that the duplicate block start with a keyword from a safe set and that the 2nd/3rd tokens match, to avoid stripping valid getters/setters or same-prefix fields. | Dev | Safe duplicate removal. |
| 5.3 | Run `post_healing_ast_cleanup` in Gate C (once before first Maven compile) and in the healing loop (after each LLM healing step, on modified files). | Dev | Two call sites. |
| 5.4 | Config: `generation.compilation.use_tree_sitter_cleanup` (default `false` until stable). | Dev | Feature flag. |

### Acceptance criteria
- [ ] When enabled, garbage and truncated duplicates are removed; safety guard prevents valid code removal.
- [ ] No regression in compilation rate when disabled.

---

## Phase 6: DB2/SQL Enhancements

**Goal:** Host variable type table in prompt/config, DB2-specific fixers in type consistency (if applicable), and DB2 hints in post-compilation healing for SQLCA/host variable errors.

### Tasks

| # | Task | Owner | Deliverable |
|---|------|--------|-------------|
| 6.1 | Add a **host variable type table** (COBOL pattern → Java type) to config or prompt builder (e.g. `*-AMT` → BigDecimal, `*-ID` → Long, `*-DATE` → LocalDate). Use it in `utils/prompt_builder.py` when building SQL-related prompts. | Dev | Table in config or code; prompt builder uses it. |
| 6.2 | In `core/post_compilation_healing_module.py`, add **DB2 hints**: when the compiler error message suggests SQLCA, SQLCODE, or host variable issues, append a hint (or use a dedicated healer step) that suggests the correct pattern (e.g. `ctx.getSqlCode()`, try/catch for SQLCODE 100). | Dev | DB2 hint logic in healing. |
| 6.3 | If AutomaticTypeConsistencyEngine (or your type consistency step) supports dialect fixers, add a small **DB2 fixer** that fixes common SQL type mismatches (e.g. host var type). | Dev | Optional DB2 fixer in Phase 7. |

### Acceptance criteria
- [ ] Host variable type table is used in prompts where relevant.
- [ ] DB2-related compiler errors get a hint or targeted fix where possible.

---

## Phase 7: Batch and Dialects (Later)

**Goal:** When you need repo-level scale and multiple dialects: BatchConversionOrchestrator (1–16 workers), dependency graph, interface contracts, stop-ship validation, REST for batch; optionally DialectRegistry and DB2/CICS/Batch plugins.

### Suggested sub-phases
- **7a.** Stop-ship validation: add a small module that runs after compile/heal and blocks or flags on critical errors (missing repo, critical compile failure, TODO in DAO). Integrate into single-program flow first.
- **7b.** Batch orchestrator: scan repo, build dependency graph, topological order, worker pool, shared LLM cache; call existing `ConversionEngine.generate_all()` per program.
- **7c.** REST API: POST `/batch/convert`, GET `/batch/{id}/status`, POST `/batch/{id}/cancel`, GET `/batch/jobs`.
- **7d.** DialectRegistry and DialectPlugin interface; implement DB2 plugin (detect, parse, enrich IR/blueprint).

This phase is left as a placeholder; detail when you are ready to start.

---

## Implementation Order and Timeline

| Week | Phase | Focus |
|------|--------|--------|
| 1 | 0 + 1 | IR deduplication (if needed) + Gate B.8 implementation and integration. |
| 2 | 2 | Phase 7 type consistency: adapter, oscillation detection, integration in `generate_all()`. |
| 3 | 3 + 4 | Healing hardening (circuit breaker, max iterations, cleanup) + testing module wiring. |
| 4 | 5 or 6 | Tree-sitter (optional) or DB2 enhancements; testing and regression. |
| Later | 7 | Batch, stop-ship, REST, dialects. |

---

## Config Additions Summary

Add to `config/generation_config.yaml` (or equivalent):

```yaml
# Phase 0
ir_deduplication:
  enabled: false
  min_programs: 2

# Gate B.8
gate_b8:
  enabled: true
  sanitizers:
    - bigdecimal_constructors
    - undeclared_cics_repository_vars
    - undeclared_logic_variables
    - intra_class_method_arity
    - duplicate_cics_repository_blocks

# Phase 7
type_consistency_phase:
  enabled: true
  max_iterations: 5
  oscillation_check: true

# Healing (Phase 3)
compilation:
  enabled: true
  max_healing_attempts: 20
  healing_circuit_breaker_failures: 3
  use_tree_sitter_cleanup: false   # Phase 5
  post_healing_cleanup: true

# Testing
testing:
  enabled: true
  include_math_validation: true
```

---

## Success Metrics to Track

| Metric | Baseline (before) | Target (after Phases 1–4) |
|--------|--------------------|----------------------------|
| First-pass compilation rate | Current % | +5–10% (Gate B.8 + Phase 7) |
| Compilation after healing | Current % | +5–10% (healing hardening) |
| Test generation & execution | Yes/No | Yes, reported |
| Type consistency issues (manual count) | — | Reduced (Phase 7) |

---

*Document version: 1.0 — February 24, 2026*
