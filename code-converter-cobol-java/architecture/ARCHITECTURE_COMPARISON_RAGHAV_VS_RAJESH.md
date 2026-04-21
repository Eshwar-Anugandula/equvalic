# Architecture Comparison: Your Branch (Stable) vs Manager's Branch (R&D)

**Date:** February 24, 2026  
**Your architecture:** `architecture/ARCHITECTURE_HLD_v2.md` (v2.1 — stable)  
**Manager's architecture:** `Rajesh-new_arch/High_Level_Design_documentation.pdf` (v6.2.0 — R&D)  
**Purpose:** Identify gaps, recommend what to bring from R&D into stable for best of both worlds.

---

## 1. Executive Summary

| Dimension | Your branch (Stable) | Manager's branch (R&D) |
|-----------|----------------------|-------------------------|
| **Pipeline** | 6 gates (A, B.0–B.3, C, D) | 4 gates (A, B, C, D) with B sub-gates (B.1–B.8) |
| **Input model** | Unified folder (enriched_manifest, unified_architecture, generation_manifest) | Blueprint + IR + Variable Registry (dialect-enriched) |
| **Dialects** | SQL in prompts + sql_analyzer | **Pluggable DialectRegistry** (CICS, DB2, Batch) |
| **Patterns** | Static 31-pattern library + 9 post-process fixes | **Self-learning** pattern library (vector + SQLite) |
| **Type system** | Ground Truth + Type Contract (frozen at B.0) | Variable Registry + **AutomaticTypeConsistencyEngine** + Gate C convergence |
| **Reviewer** | Stage 5 Reviewer Agent (Gate B.3), resource-aware | Gate B.2 post-LLM sanitization + **Gate B.8 guaranteed validation** (5 sanitizers) |
| **Healing** | Post-compilation healing (stub generation) | **Tree-sitter AST** structural repair + 4 healers + post-healing AST cleanup |
| **Batch** | Single-program focus | **BatchConversionOrchestrator** (1–16 workers), dependency graph, stop-ship |
| **Testing** | Gate D (test execute) in doc | **Test generation + execution** (TestingOrchestrator, math validation) |
| **DB2/SQL** | SQL variable mapping in prompts, cursor results | **Db2DialectPlugin**: SQLGlot parsing, SqlIR, JPA from SQL, host-var types |

**Bottom line:** You have a cleaner gate model (B.0 registry first), stronger LLM discipline (Two-Phase, Ground Truth, Type Contract), and Stage 5 Reviewer with resource awareness. He has production hardening: pluggable dialects, self-learning patterns, tree-sitter repair, batch orchestration, and a formal Gate B.8 + Gate C/D defense-in-depth. Bringing selected R&D pieces into your pipeline will give you both stability and production readiness.

---

## 2. Side-by-Side Comparison

### 2.1 Gate / Phase Layout

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Gate A:** Setup (POM, Config, Util) | **Gate A:** Template Generation (entities, repos, services, Spring Batch, DB2 artifacts) |
| **Gate B.0:** Registry (Ground Truth, Type Contract) | **Gate B:** Logic Generation |
| **Gate B.1:** Structure (Context, Entity, Repo, Exception) | → B.1: LLM generation |
| **Gate B.2:** Business (Two-Phase, Pattern Library) | → B.2: Post-LLM sanitization (regex) |
| **Gate B.3:** Reviewer Agent (validation, correction) | → B.7: CobolMath arity fixes |
| **Gate C:** Maven compile + healing | → B.8: **Guaranteed post-LLM validation** (5 sanitizers) |
| **Gate D:** Test execute | **Gate C:** **Type Consistency** (deterministic fixes, **tree-sitter Pass 0**, convergence loop, DB2 fixers) |
| | **Gate D:** **Semantic Healing** (4 healers, up to 20 iters, circuit breaker, **post-healing AST cleanup**) |

**What you lack:**  
- A **guaranteed post-LLM validation** step (his B.8) with fixed sanitizers (BigDecimal, CICS repo vars, logic vars, method arity, duplicate blocks).  
- **Tree-sitter AST** structural repair (garbage removal, truncated-duplicate safety) in Gate C and after each Gate D healing step.  
- Explicit **convergence loop with oscillation detection** in type consistency.

**What to bring:**  
1. Add a **Gate B.8-style guaranteed validation** step after your current post-processing (or fold key sanitizers into your Reviewer Agent).  
2. Optionally adopt **tree-sitter Pass 0** (and truncated-duplicate guard) from his Gate C / Gate D for structural repair.  
3. If you add a separate type-consistency phase, use a **convergence loop** with a max iteration and oscillation check.

---

### 2.2 Dialects and DB2/SQL

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| SQL variable mapping in prompts (SQLCODE, SQLERRMC, cursor results) | **DialectRegistry** + **Db2DialectPlugin** |
| `sql_analyzer.py` (10+ SQL types, fallback extraction) | **Db2SqlExtractor**: regex + **SQLGlot** (pip, in-process) enrichment |
| Prompt guidance for SQL (getSqlCode, cursor rows) | **SqlIR** (statements, cursors, transactions, error_handling, host_variables) |
| Context/entity/repo from unified manifests | **JPA entities/repos from SQL analysis** (Tier 1/2/3 mapping, `@Query` JPQL/native) |
| | **Host variable type mapping** (*-AMT→BigDecimal, *-ID→Long, *-DATE→LocalDate, etc.) |
| | **SQLCA error handling** conversion (SQLCODE 0/100 → try/catch) |

**What you lack:**  
- **Pluggable dialect architecture** (detect → parse → enrich IR → enrich blueprint → generate artifacts).  
- **SQLGlot-based SQL parsing** (tables, columns, joins, WHERE, cursor info) when the **sqlglot** package is installed (`pip install sqlglot`).  
- **Formal SqlIR** and **host variable type table** (COBOL pattern → Java type).  
- **DB2-specific fixers** in type consistency and **DB2 hints** in healing.

**What to bring:**  
1. **Short term:** Keep your SQL variable mapping and prompt guidance; optionally add a **host variable type table** (pattern → Java type) to your prompt/context.  
2. **Medium term:** Introduce a **DialectRegistry**-style interface and a **DB2 plugin** that: detects EXEC SQL, parses (regex + optional SQLGlot), builds SqlIR, enriches blueprint/IR. You can keep your current generators and feed them from the enriched blueprint.  
3. **Healing:** Add **DB2 Gate D hints** (SQLCA, host variable errors) to your post-compilation healing so the healer can suggest SQL-specific fixes.

---

### 2.3 Pattern Library and Self-Learning

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Static** Pattern Library: 31 patterns (context, entity, type, syntax, date/time, general) | **Self-learning** system (optional, quality-gated) |
| Apply in post-processing after LLM | **PatternLibrary** (SQLite), **PatternExtractor**, **PatternMatcher** (cosine similarity) |
| No learning from conversions | **PatternSignature**: 30+ dim vector (statement_count, nesting_depth, complexity, has_loops, has_file_io, control-flow shape, node-type bag) |
| | Lifecycle: CANDIDATE → VALIDATED (≥3 programs, conf ≥0.8) → ACTIVE (≥5 programs, ≥10 uses) → DEPRECATED/ARCHIVED |
| | **convert_with_learning()**: match first; if score ≥0.6 use pattern and skip LLM; else LLM + capture + learn |

**What you lack:**  
- **Self-learning**: no persistent pattern store, no similarity-based reuse, no confidence/feedback loop.  
- **Vector-based matching** and **learning metrics** (usage rate, success rate of learned vs LLM).

**What to bring:**  
1. **Keep** your static 31-pattern library; it’s simple and maintainable.  
2. **Optional (R&D):** Add a **self-learning path** behind a feature flag:  
   - PatternExtractor (COBOL AST → signature), PatternMatcher (cosine similarity), SQLite-backed PatternLibrary.  
   - Before calling the LLM, try `find_matches(signature)`; if `combined_score >= 0.6`, use learned pattern and skip LLM.  
   - After successful compilation, call `report_outcome(success)` for reinforcement.  
3. Activation only when **≥3 distinct programs** (or similar quality gate) to avoid bad patterns.

---

### 2.4 Type System and Type Consistency

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Ground Truth Registry** (valid getters/setters, entity/repo methods) frozen at B.0 | **Variable Registry** (field → Java type, parent_record, PIC) fed to LLM and Gate C |
| **Type Contract** (PIC→Java, immutable at B.0) | **Enhanced Variable Registry** built from all Java files |
| Two-Phase + Pattern Library + post-processing use both | **AutomaticTypeConsistencyEngine**: scan for inconsistencies, apply fixes, **iterate until convergence** |
| | **Oscillation detection** in convergence loop |
| | Gate C: **tree-sitter Pass 0** (garbage removal), then regex passes (brace repair, truncated duplicates with **safety guard**) |

**What you lack:**  
- A **post–file-writing type consistency pass** that scans generated Java and fixes type mismatches in a loop (you do type-aware generation but don’t re-scan all output).  
- **Oscillation detection** to avoid infinite fix loops.  
- **Tree-sitter** for structural cleanup (garbage, truncated duplicates with domain-class preservation).

**What to bring:**  
1. **Phase 7 (Type Consistency):** After file writing, run an **AutomaticTypeConsistencyEngine**-style step: build registry from generated Java, apply deterministic type fixes, recompile, repeat with **max iterations + oscillation check**. You already have augmentation files: `automatic_type_consistency_engine.py`, `enhanced_variable_registry.py`.  
2. **Optional:** Add **tree-sitter Pass 0** (garbage removal + truncated-duplicate guard) before or alongside your existing healing so you don’t strip valid getters/setters (use his `_AMBIGUOUS_LEAD_TOKENS`-style guard).

---

### 2.5 Reviewer Agent vs Post-LLM Validation

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Stage 5 Reviewer Agent** (Gate B.3): Intent, Compilation, Registry, Import validators | **Gate B.2:** Regex-based post-LLM sanitization (StringBuilder, BigDecimal, etc.) |
| CorrectionCycleManager (multi-pass, max 5) | **Gate B.8:** **Guaranteed** post-LLM validation (runs after B.2, never skipped) |
| ResourceManager, ConcurrentProcessor, MetricsCollector | 5 sanitizers: invalid BigDecimal constructors, undeclared CICS repo vars, undeclared logic vars, intra-class method arity, duplicate CICS repository blocks |
| Feedback → LLM self-correct | No separate “reviewer agent”; validation is deterministic |

**What you lack:**  
- A **guaranteed** step that always runs after LLM + post-process and that applies a fixed set of **critical sanitizers** (so no run depends on try/except or optional paths).  
- Some of his **specific sanitizers** (e.g. balanced-paren BigDecimal, entity type inference for CICS repos, method arity, duplicate Optional blocks) may not be in your Reviewer or post-processing.

**What to bring:**  
1. **Keep** your Reviewer Agent (Gate B.3) and resource-aware design.  
2. Add a **Gate B.8-style guaranteed validation** step (after Pattern Library + your 9 fixes): one dedicated function that always runs and applies 5 critical sanitizers (or their equivalents). Document it as “Guaranteed Post-LLM Validation” so the pipeline is defense-in-depth.  
3. **Cross-check** his 5 sanitizers with your `pattern_library` and post-processing; add any missing ones (e.g. duplicate CICS/optional blocks, method arity) either in this step or in the Reviewer.

---

### 2.6 Healing and Structural Repair

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Post-compilation healing** (stub generation, module-aware) | **Gate D:** 4 healers (expression error, field shadow, missing semicolon, etc.) |
| Error pattern recognition (package/symbol/method missing, incompatible types) | **Tree-sitter AST**: lazy edit strategy, Pass 1 (structural), Pass 2 (expression), Pass 3 (integrity) |
| | **Post-healing AST cleanup** after **each** LLM healing step: `_remove_garbage_via_ast()`, `_remove_truncated_duplicates()` with **safety guard** (domain class preservation) |
| | Up to **20 iterations** with circuit breaker |
| | **DB2 hints** for SQLCA/host variable errors |

**What you lack:**  
- **AST-based structural repair** (tree-sitter) for garbage and truncated duplicates.  
- **Post-healing AST cleanup** after every LLM healing step (so the healer doesn’t leave garbage).  
- **Truncated-duplicate safety guard** so that getters/setters and same-prefix fields aren’t removed.  
- **Circuit breaker** and **max 20 iterations** for healing.  
- **DB2-specific hints** in the healer.

**What to bring:**  
1. **Optional but high value:** Integrate **tree-sitter** for Java:  
   - Pass 0: remove ERROR nodes / garbage.  
   - Truncated-duplicate removal with his **safety guard** (keyword + second/third token check).  
2. After each **LLM healing** action, run a **post-healing AST cleanup** (garbage + truncated duplicates) before recompiling.  
3. Add **circuit breaker** and **max iterations** (e.g. 20) to your healing loop.  
4. In your healing module, add **DB2 hints** when the error message suggests SQLCA or host variable issues.

---

### 2.7 Batch and Orchestration

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| Single-program conversion flow | **BatchConversionOrchestrator**: 1–16 workers, parallel conversion of whole repos |
| | **System dependency graph** (pre-scan): programs, copybooks, DB2 tables, files, CICS links |
| | **Interface contract generation** for cross-program CALL/LINK |
| | **Shared LLM cache** and **shared pattern library** across workers |
| | **Stop-ship validation**: missing repo/DAO, critical compilation errors, TODO markers, unsupported features, security/data-integrity |
| | REST: **POST /batch/convert**, **GET /batch/{id}/status**, **POST /batch/{id}/cancel**, etc. |

**What you lack:**  
- **Multi-program batch** conversion (orchestrator, worker pool).  
- **Dependency graph** and **conversion order** (topological sort).  
- **Interface contracts** for cross-program calls.  
- **Stop-ship** rules (block on critical errors, security, data integrity).  
- **REST API** for batch (async status, cancel, list jobs).

**What to bring:**  
1. **If you need repo-level conversion:** Add a **BatchConversionOrchestrator** that:  
   - Scans repo, builds **dependency graph**, computes order.  
   - Runs N workers (configurable), each running your existing pipeline (A → B.0–B.3 → C → D).  
   - Shares an **LLM cache** (and optionally pattern library).  
2. **Stop-ship:** After compilation/healing, run a small **Stop-Ship Validation** (e.g. missing repositories, critical compile errors, TODO in DAO); block or flag the program.  
3. **REST:** Add **/batch/convert** (async), **/batch/{id}/status**, **/batch/{id}/cancel**, **/batch/jobs** if you need API-driven batch.

---

### 2.8 Testing

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Gate D:** “Test Execute” in HLD | **TestingOrchestrator**: generate + execute tests |
| | **Test generator / executor / validator** services |
| | **Math validation service** (arithmetic correctness) |
| | Unit tests for services, entity validation, repository integration |

**What you lack:**  
- **Automated test generation** from COBOL/IR and **test execution** (e.g. JUnit + Maven).  
- **Math validation** for arithmetic correctness.

**What to bring:**  
1. Use or adapt the **testing module** from augmentation (e.g. `testing_orchestrator`, `test_generator_service`, `test_executor_service`, `test_validator_service`, `math_validation_service`).  
2. Add **Phase 9** (or extend Gate D): after compile/heal, run test generation and then test execution; report pass/fail.  
3. Optionally feed **Reviewer Agent** or confidence metrics into test selection (e.g. run more tests on low-confidence methods).

---

### 2.9 IR and Blueprint

| Your branch (Stable) | Manager's branch (R&D) |
|----------------------|-------------------------|
| **Unified folder**: enriched_manifest, unified_architecture, generation_manifest, IR per program | **Blueprint** (entities, repos, services, CICS/DB2/batch metadata) + **IR** (dialect-enriched) |
| Repo-level, single source of truth for design | **IR deduplication** (merge shared copybooks, dedupe entities across programs) |

**What you lack:**  
- **IR deduplication** step: remove duplicate entities and merge shared copybook definitions across programs (useful for multi-program or repo-level conversion).

**What to bring:**  
1. **Phase 0 (IR Deduplication):** Before your Gate A, run an **IR deduplication** pass (you have `ir_deduplication_service.py` in augmentation).  
2. Keep your **unified folder** as the source of truth; use deduplication only when you have multiple programs or shared copybooks.

---

## 3. What You Lack (Summary)

| # | Gap | Impact | Where in his design |
|---|-----|--------|----------------------|
| 1 | Guaranteed post-LLM validation (B.8) with 5 critical sanitizers | High | Gate B.8 |
| 2 | Tree-sitter AST structural repair (garbage + truncated-duplicate safety) | High | Gate C Pass 0, Gate D post-healing |
| 3 | Type consistency pass with convergence loop + oscillation detection | High | Gate C, AutomaticTypeConsistencyEngine |
| 4 | Pluggable dialect architecture (CICS, DB2, Batch) | Medium | DialectRegistry, plugins |
| 5 | DB2: SQLGlot parsing, SqlIR, host-var type table, JPA from SQL, DB2 fixers/hints | Medium | Db2DialectPlugin, Gate C/D |
| 6 | Self-learning pattern library (vector match, SQLite, feedback) | Medium | Self-learning system |
| 7 | Batch orchestration (workers, dependency graph, interface contracts, stop-ship) | Medium | BatchConversionOrchestrator |
| 8 | Test generation + execution + math validation | Medium | TestingOrchestrator, math_validation_service |
| 9 | IR deduplication | Low | Phase 0 |
| 10 | Healing: circuit breaker, 20-iteration cap, post-healing AST cleanup, DB2 hints | Medium | Gate D |

---

## 4. What to Bring from His Branch (Prioritized)

### P1 – High impact, fits your pipeline

1. **Guaranteed post-LLM validation (Gate B.8 style)**  
   - **What:** A single step that always runs after LLM + Pattern Library + your 9 fixes; applies 5 critical sanitizers (BigDecimal, CICS repo vars, logic vars, method arity, duplicate CICS blocks).  
   - **Where:** After `_post_process_method_code` in `service_generator.py`, or as part of Reviewer Agent pre-submit.  
   - **Source:** His Gate B.8 sanitizers; implement or adapt from his code if available in augmentation.

2. **Type consistency phase (Phase 7)**  
   - **What:** After file writing, run AutomaticTypeConsistencyEngine: build Enhanced Variable Registry from generated Java, apply type fixes, recompile, iterate with max iterations and oscillation detection.  
   - **Where:** In `generator.py` after Phase 6 (file writing).  
   - **Source:** `augmentation_files_to_copy/priority_1_critical/core/automatic_type_consistency_engine.py`, `enhanced_variable_registry.py`, etc.

3. **Post-compilation healing enhancements**  
   - **What:** Circuit breaker, max iterations (e.g. 20), and optional tree-sitter **post-healing AST cleanup** (garbage + truncated-duplicate with safety guard) after each LLM healing step.  
   - **Where:** In your `post_compilation_healing_module.py`.  
   - **Source:** His Gate D description; tree-sitter logic from his structural_fixers / Pass 0 if you have access.

4. **IR deduplication (Phase 0)**  
   - **What:** Before Gate A, run IR deduplication (merge copybooks, dedupe entities).  
   - **Where:** Start of `generator.generate()`, before any gate.  
   - **Source:** `ir_deduplication_service.py` in augmentation.

### P2 – High value, more effort

5. **Tree-sitter structural repair (Pass 0)**  
   - **What:** Parse generated Java with tree-sitter; remove ERROR nodes (garbage); remove truncated duplicates with safety guard (preserve domain class getters/setters).  
   - **Where:** Gate C (before or after your current fixes) and after each Gate D LLM healing step.  
   - **Source:** His HLD Gate C / Gate D sections; implementation may be in his repo (structural_fixers, _remove_garbage_via_ast, _remove_truncated_duplicates).

6. **DB2/SQL enhancements**  
   - **What:** (a) Host variable type table in prompt/config; (b) DB2-specific fixers in type consistency; (c) DB2 hints in post-compilation healing for SQLCA/host variable errors.  
   - **Where:** Prompt builder, type consistency step, healing module.  
   - **Source:** His DB2 section; you already have SQL variable mapping—extend with his host-var type table and healing hints.

7. **Testing module (Phase 9)**  
   - **What:** Generate tests from IR/blueprint, run via Maven, validate results; optional math validation.  
   - **Where:** After Gate C (compile/heal) as Phase 9 or extended Gate D.  
   - **Source:** `augmentation_files_to_copy/priority_3_testing/` (testing_orchestrator, test_generator/executor/validator, math_validation_service).

### P3 – When you need scale and dialects

8. **Batch conversion orchestrator**  
   - **What:** Worker pool (1–16), dependency graph, interface contracts, shared LLM cache, stop-ship validation, REST for batch jobs.  
   - **Where:** New API + orchestrator that calls your existing pipeline per program.  
   - **Source:** His Batch section; implementation in his repo.

9. **Pluggable dialect architecture**  
   - **What:** DialectRegistry, DialectPlugin interface (detect, parse, enrich_ir, enrich_blueprint, generate_artifacts). Start with DB2 plugin (and optionally CICS/Batch).  
   - **Where:** Before/alongside your current IR and blueprint loading.  
   - **Source:** His HLD “Pluggable Dialect Architecture” and DB2/CICS/Batch sections.

10. **Self-learning pattern library (optional)**  
    - **What:** PatternExtractor, PatternMatcher, SQLite PatternLibrary, convert_with_learning(), quality gates (e.g. ≥3 programs).  
    - **Where:** Before LLM in service generation; feedback after compilation.  
    - **Source:** His “Self-Learning Pattern Recognition System”; implement or port if you want to reduce LLM calls over time.

---

## 5. What to Keep from Your Branch (Your Strengths)

- **Unified folder input** (enriched_manifest, unified_architecture, generation_manifest) and repo-level support.  
- **Gate B.0 (Registry first):** Ground Truth + Type Contract frozen up front; keep this.  
- **Two-Phase Generator** (generate → verify → self-correct, max 3) and **Pattern Library** (31 patterns) + 9 post-processing fixes.  
- **Stage 5 Reviewer Agent** (Gate B.3): Intent, Compilation, Registry, Import validators; CorrectionCycleManager; **ResourceManager, ConcurrentProcessor** (resource-aware).  
- **SQL variable mapping** in prompts (SQLCODE, SQLERRMC, cursor results) and **SQL-specific LLM guidance**.  
- **Architecture Orchestrator**, **Confidence Scorer**, **Semantic Equivalence Validator**.  
- **Jinja2 templates** and deterministic structure generation (Context, Entity, Repo, Exception).  
- **Loguru** and INFO-level logging.

---

## 6. Suggested Integration Order

1. **Phase 0:** IR deduplication (when using multi-program or repo input).  
2. **Gate B.8:** Add guaranteed post-LLM validation (5 sanitizers) after your current post-processing.  
3. **Phase 7:** Type consistency (AutomaticTypeConsistencyEngine + convergence + oscillation check) after file writing.  
4. **Healing:** Circuit breaker, max iterations, and (if feasible) post-healing AST cleanup (garbage + truncated-duplicate guard).  
5. **Phase 9:** Test generation and execution using augmentation testing module.  
6. **Optional:** Tree-sitter Pass 0 in Gate C and after each healing step.  
7. **Optional:** DB2 host-var type table and DB2 fixers/hints.  
8. **Later:** Batch orchestrator and pluggable dialects if you need multi-program and multiple dialects.

---

## 7. Reference: Manager's HLD (Rajesh v6.2.0) Highlights

- **Four gates:** A (Template), B (Logic: B.1–B.8), C (Type Consistency), D (Semantic Healing).  
- **Dialects:** CICS, DB2 Embedded SQL, Batch (JCL/PERFORM-UNTIL); DialectRegistry + plugins.  
- **DB2:** Db2SqlExtractor (regex + in-process SQLGlot), SqlIR, host variable types, JPA tiers, SQLCA handling.  
- **Batch:** BatchConversionOrchestrator, 1–16 workers, dependency graph, interface contracts, stop-ship, REST.  
- **Self-learning:** PatternLibrary (SQLite), PatternExtractor, PatternMatcher (cosine similarity), lifecycle, quality gates.  
- **Defense-in-depth:** 7 layers from blueprint to Gate D; Gate B.8 guaranteed; tree-sitter in C and D.  
- **Gate C:** Tree-sitter Pass 0 (garbage, truncated-duplicate safety), then regex passes.  
- **Gate D:** 4 healers, up to 20 iters, circuit breaker, post-healing AST cleanup, DB2 hints.  
- **Metrics (claimed):** 100% CICS compilation, 3–4 min/program, $0.30–0.40/program LLM cost.

---

---

## Next step: implementation strategy

For a phased implementation plan with tasks, integration points, and config, see **[IMPLEMENTATION_STRATEGY_RAGHAV_RAJESH.md](./IMPLEMENTATION_STRATEGY_RAGHAV_RAJESH.md)**.

---

*Document version: 1.0 — February 24, 2026*
