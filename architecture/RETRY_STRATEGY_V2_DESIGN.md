# Retry Strategy V2 → Repair Engine V3 — Design Document

Date: April 2026
Status: Proposed (updated with manager review feedback)
Author: Architecture Review
Based on: Observed retry failures for ORDINV (4→34 error regression), Gate D oscillation patterns, product architect review, and manager architectural feedback.

---

## 0. Manager Feedback Analysis

| Feedback Point | Verdict | Rationale |
|---|---|---|
| Rename RetryOrchestrator → RepairOrchestrator | **Defer** (Phase 7) | Valid mental model shift, but renaming 5+ files now slows actual fixes. Do it after the repair pipeline works. |
| Error Impact Analyzer (class vs method scope) | **Partially accept** | Add scope guard to Phase 1 (10 lines), not a full new module. Our error classifier already distinguishes IMPORT_POISON (class-level) from CONTRACT_MISMATCH (method-level). |
| AST Patch Engine (pre-LLM layer) | **Reject** | We already have 18+ deterministic healers in PostCompilationHealingModule. JavaParser can't parse broken Java (chicken-and-egg). Enhance existing healers instead. |
| Phase 0: Error Root Cause Collapsing | **Accept** | Strongest point. 1 missing import → 12 errors. Fix root cause first, recompile, then process remaining. |
| Stop condition: fix_rate instead of delta-only | **Accept** | Track net improvement + fix efficiency, not just error count delta. |
| 6-layer pipeline (Collapsing → Deterministic → AST → Micro → Regen → Rollback) | **Partially accept** | Accept layers 0,1,3,4,5,6. Reject layer 2 (AST Patch) as separate layer — fold into existing deterministic healers. |
| Transparent Diagnostics UX | **Accept** | "Collapsed 14 errors into 4 root causes, 2 fixed deterministically, 1 via LLM, 1 manual" — this is the target UX. |

---

## 1. Executive Summary

The current retry mechanism re-runs the entire Gate B→E pipeline for all methods in a program, even when only 1-2 methods have compilation errors. This causes regressions (working methods get broken), wastes LLM credits (~$1.50 per retry with 0 fixes), and frustrates users. This document proposes a phased strategy to make retries targeted, error-aware, and self-correcting.

---

## 2. Current Architecture (As-Is)

```
User clicks Retry
    → RetryOrchestrator.execute_retry()
        → select_retry_strategy() → from_gate_b_enhanced
        → _write_retry_error_context() → retry_error_context.json
        → _write_retry_config_overrides() → retry_config_overrides.json
        → run_conversion(program_name=ORDINV)
            → Gate B: regenerate ALL 10 methods (15 LLM calls)
            → Gate C: type consistency
            → Gate D: compile + heal (3 iterations, 0 fixes)
            → Gate E: test
        → compare before/after
        → regression_detected = True (4 → 34 errors)
```

Problems:
- All 10 methods regenerated when only 1 has errors
- LLM sees generic "avoid these patterns" but not method-specific errors
- Gate D deterministic healers run first but can't fix most errors
- No auto-rollback on regression
- $1.50 spent for 0 fixes

---

## 3. Proposed Architecture (To-Be) — Repair Engine V3

### Updated Pipeline (incorporating manager feedback)

```
Layer 0: Error Root Cause Collapsing (NEW — from manager feedback)
    → Group errors by root symbol
    → Collapse derivative errors (1 import → 12 "cannot find symbol")
    → Fix primary cause first, recompile

Layer 1: Deterministic Healers (existing PostCompilationHealingModule)
    → Import injection, type casting, duplicate removal
    → Enhanced with classpath scanner (Phase 4)

Layer 2: Error-Type Micro Prompts (Phase 2)
    → Targeted LLM fix for TYPE_DRIFT, CONTRACT_MISMATCH
    → Method-specific context, not generic "avoid these patterns"

Layer 3: Full Method Regeneration (Phase 1 — only for failed methods)
    → Freeze working methods from snapshot
    → Regenerate only methods with errors
    → Error scope guard: if IMPORT_POISON, regenerate all (class-level)

Layer 4: Snapshot Compare + Auto-Rollback (Phase 3)
    → Compare before/after error counts
    → Auto-rollback if regression detected

Layer 5: Metrics + Stop Conditions (Phase 6)
    → Track fix_rate, cost_per_fix, net_improvement
    → Stop when fix_rate < 10% across 2 retries
```

Note: We rejected the AST Patch Engine as a separate layer. The existing 18+ deterministic healers in `PostCompilationHealingModule` already serve this role. JavaParser-based patching would require parsing broken Java, which is a chicken-and-egg problem.

### Phase 0: Error Root Cause Collapsing (NEW — from manager feedback)

**Goal**: Before any fix attempt, collapse cascading errors to their root cause. Fix the root cause first, recompile, then process remaining errors.

**Why this matters**: From ORDINV logs, `"cannot find symbol" count: 4` but 2 are continuation lines of the same 2 errors. In larger programs, 1 missing import can cause 12+ "cannot find symbol" errors. Fixing the import eliminates 11 for free.

```python
class ErrorCollapser:
    """Collapse cascading compilation errors to root causes."""
    
    def collapse(self, errors: List[Dict]) -> List[ErrorGroup]:
        groups: Dict[str, ErrorGroup] = {}
        for error in errors:
            root = self._extract_root_symbol(error)
            if root not in groups:
                groups[root] = ErrorGroup(root_symbol=root, primary_error=error, derivatives=[])
            else:
                groups[root].derivatives.append(error)
        return sorted(groups.values(), key=lambda g: len(g.derivatives), reverse=True)
```

Integration: In Gate D's deep agent, before the healing loop — collapse first, fix primary causes, recompile, re-collapse remaining.

Files: New `core/error_collapser.py`, modify `core/gate_d_deep_agent.py`.

Expected impact: 14 errors → 4 root causes → fix 2 deterministically → recompile → 2 remaining. Reduces LLM calls by 60-70%.

---

## 3. Proposed Architecture (To-Be)

### Phase 1: Method-Level Freeze (Highest Impact, Medium Effort)

**Goal**: Only regenerate the methods that have compilation errors. Freeze all working methods.

```
User clicks Retry
    → RetryOrchestrator.execute_retry()
        → identify_failed_methods() → ["checkInventory"]
        → freeze_working_methods() → 9 methods frozen from previous output
        → run_conversion(program_name=ORDINV, frozen_methods=[...])
            → Gate B: regenerate ONLY checkInventory (1-2 LLM calls)
            → Gate B: inject frozen methods from snapshot
            → Gate C/D/E: validate full service
```

Implementation:
- `ServiceGenerator._generate_method_from_paragraph()` checks `retry_method_scope.json`
- If paragraph NOT in `failed_methods`, read the method body from the snapshot `.java` file instead of calling LLM
- If paragraph IS in `failed_methods`, generate normally with error-specific context

Files to modify:
- `generators/service_generator.py` — add `_load_frozen_methods()`, skip LLM for frozen paragraphs
- `core/retry_orchestrator.py` — extract failed methods from `gate_d.result.manual_review_methods`
- `core/snapshot_manager.py` — add `read_method_from_snapshot()` to extract individual method bodies

Expected impact:
- LLM calls: 15 → 2 per retry
- Cost: $1.50 → $0.20 per retry
- Regression risk: eliminated for frozen methods

---

### Phase 2: Error-Type-Specific Micro Prompts (High Impact, Low Effort)

**Goal**: Instead of one generic retry prompt, classify the error and use a targeted fix prompt.

```python
ERROR_FIX_STRATEGIES = {
    "IMPORT_POISON": {
        "approach": "deterministic",
        "action": "scan classpath → inject import",
        "llm_needed": False,
    },
    "TYPE_DRIFT": {
        "approach": "micro_prompt",
        "template": "Field {field} is {expected_type}, not {actual_type}. Fix line {line}.",
        "llm_needed": True,
        "max_tokens": 200,
    },
    "CONTRACT_MISMATCH": {
        "approach": "micro_prompt",
        "template": "Method {method} expects ({expected_params}) but called with ({actual_params}). Fix the call site.",
        "llm_needed": True,
        "max_tokens": 300,
    },
    "DUPLICATE_VARIABLE": {
        "approach": "deterministic",
        "action": "rename duplicate or remove redeclaration",
        "llm_needed": False,
    },
    "EXPRESSION_ERROR": {
        "approach": "full_method_regen",
        "reason": "structural issue requires complete rewrite",
        "llm_needed": True,
    },
}
```

Implementation:
- New module: `core/error_fix_router.py`
- Before calling LLM, classify each error via `classify_error()`
- Route deterministic errors to `PostCompilationHealingModule` directly
- Route LLM-fixable errors to targeted micro-prompts
- Only fall back to full method regeneration for EXPRESSION_ERROR

Files to modify:
- New: `core/error_fix_router.py` — error classification → fix strategy routing
- `core/gate_d_deep_agent.py` — use router instead of generic healing loop
- `utils/prompt_builder.py` — add `_build_micro_fix_prompt()` for targeted fixes

Expected impact:
- 30% of errors fixed deterministically (no LLM needed)
- 50% of remaining errors fixed with micro-prompts (cheaper, faster)
- Only 20% need full method regeneration

---

### Phase 3: Auto-Rollback on Regression (Medium Impact, Low Effort)

**Goal**: If a retry makes things worse, automatically rollback without user intervention.

```python
# In RetryOrchestrator.execute_retry(), after step 12:

if regression and snapshot_id:
    logger.warning("[Retry] Auto-rolling back due to regression: %d → %d errors",
                   err_before, err_after)
    snapshot_mgr.restore_snapshot(program_name, snapshot_id)
    result.auto_rolled_back = True
    result.rollback_reason = f"Regression: {err_before} → {err_after} errors"
```

Threshold: auto-rollback when `error_count_after > error_count_before` (any increase).

Implementation:
- `core/retry_orchestrator.py` — add auto-rollback logic after comparison
- `RetryResult` — add `auto_rolled_back: bool` and `rollback_reason: str` fields
- Frontend — show "Auto-rolled back" message instead of rollback buttons

Files to modify:
- `core/retry_orchestrator.py` — 15 lines of code
- `Frontend2/conversion-status.js` — update comparison card for auto-rollback

Expected impact:
- Users never see a worse result after retry
- Eliminates the "retry made it worse" frustration

---

### Phase 4: Dynamic Classpath Scanner (Medium Impact, Medium Effort)

**Goal**: Eliminate IMPORT_POISON errors entirely by scanning the Maven classpath for all available classes.

```python
class ClasspathScanner:
    """Scans Maven classpath JARs for public class names."""
    
    def __init__(self, project_path: Path):
        self.class_map: Dict[str, str] = {}  # simple_name → fqn
        self._scan(project_path)
    
    def _scan(self, project_path: Path):
        # Run: mvn dependency:build-classpath -q -DincludeScope=compile
        # Parse classpath string → list of JAR paths
        # For each JAR: list class entries → extract simple name + package
        # Build lookup: {"DataAccessResourceFailureException": "org.springframework.dao.DataAccessResourceFailureException"}
        pass
    
    def resolve(self, simple_name: str) -> Optional[str]:
        return self.class_map.get(simple_name)
```

Integration point: `PostCompilationHealingModule._heal_missing_import()` uses `ClasspathScanner.resolve()` instead of static `_JDK_IMPORT_MAP`.

Files to modify:
- New: `core/classpath_scanner.py`
- `core/post_compilation_healing_module.py` — use scanner as fallback after static map
- `core/gate_d_integration.py` — initialize scanner once at Gate D start

Expected impact:
- Eliminates ~25% of all compilation errors (IMPORT_POISON category)
- No LLM calls needed for these fixes
- Self-updating: new Spring/Jakarta classes automatically resolved

---

### Phase 5: Structured Retry Prompt (High Impact, Medium Effort)

**Goal**: Replace the generic "MUST AVOID" error injection with a structured JSON prompt that forces minimal diff.

Current prompt (generic):
```
⚠️ PRIOR COMPILATION ERRORS — MUST AVOID THESE MISTAKES
1. OrdinvService.java:45 → cannot find symbol: variable inventoryOpt
2. OrdinvService.java:92 → incompatible types
Fix each issue in your generated code. Do NOT repeat these errors.
```

Proposed prompt (structured, method-specific):
```
╔═══════════════════════════════════════════════════════════════╗
║  FIX MODE: Targeted Error Correction                         ║
╚═══════════════════════════════════════════════════════════════╝

You are fixing a SPECIFIC compilation error in method checkInventory.

CURRENT CODE (lines 40-55 of OrdinvService.java):
```java
public void checkInventory(OrdinvProgramContext ctx) {
    Optional<InventoryRecord> inventoryOpt = inventoryRepository.findById(ctx.getWsItemNumber());
    // ... rest of method
}
```

COMPILATION ERROR:
  File: OrdinvService.java
  Line: 42
  Error: cannot find symbol: variable inventoryOpt
  Category: MISSING_VARIABLE
  Root cause: 'inventoryRepository' is not available — no repository is injected for this service.

AVAILABLE RESOURCES:
  - ProgramContext fields: wsItemNumber (Integer), wsQuantity (Integer), wsCustomerFound (String)
  - Repositories: NONE (this service has no repository injection)
  - Entities: ValidOrderRecord, UpdatedFileRecord

INSTRUCTIONS:
  1. The inventory check must use SQL via ProgramContext, not a repository
  2. Replace inventoryRepository.findById() with the SQL pattern from the IR
  3. Return ONLY the fixed method body
  4. Do NOT change any other method

OUTPUT FORMAT:
```json
{
  "reasoning": "Why this fix works (1 sentence)",
  "fixed_lines": {"42": "new line content", "43": "new line content"},
  "method_body": "complete fixed method"
}
```
```

Files to modify:
- `utils/prompt_builder.py` — add `_build_targeted_fix_prompt()`
- `generators/service_generator.py` — use targeted prompt when `retry_method_scope.json` exists
- `core/retry_orchestrator.py` — extract current Java code from snapshot for the failing method

---

### Phase 6: Retry Metrics & Observability (Medium Impact, Low Effort)

**Goal**: Track retry effectiveness to identify which errors are worth retrying vs sending to human.

```python
@dataclass
class RetryMetrics:
    program_name: str
    strategy: str
    error_families_before: Dict[str, int]
    error_families_after: Dict[str, int]
    errors_fixed: int
    errors_introduced: int
    llm_calls: int
    cost_usd: float
    duration_seconds: float
    auto_rolled_back: bool
    
    @property
    def fix_rate(self) -> float:
        total = sum(self.error_families_before.values())
        return self.errors_fixed / total if total > 0 else 0.0
    
    @property
    def cost_per_fix(self) -> float:
        return self.cost_usd / self.errors_fixed if self.errors_fixed > 0 else float('inf')
```

Dashboard metrics to show:
- Fix success rate by error family (e.g., "IMPORT_POISON: 80% fix rate, CONTRACT_MISMATCH: 15%")
- Average cost per successful fix
- Retry depth distribution (how many retries before success/giving up)
- Auto-rollback rate (what % of retries cause regression)

Files to modify:
- New: `core/retry_metrics.py` — metrics collection and persistence
- `core/retry_orchestrator.py` — emit metrics after each retry
- `Frontend2/conversion-status.js` — add metrics section to diagnostic panel

---

## 4. Stop-Condition Logic

```python
class RetryStopConditions:
    """Determines when to stop retrying and send to human."""
    
    MAX_RETRIES = 3
    MAX_LLM_CALLS_PER_PROGRAM = 50
    REGRESSION_THRESHOLD = 1.0  # any increase = stop
    
    @staticmethod
    def should_stop(program_name: str, retry_history: List[dict]) -> Tuple[bool, str]:
        # 1. Max retries reached
        if len(retry_history) >= RetryStopConditions.MAX_RETRIES:
            return True, "Maximum retry count reached"
        
        # 2. Diminishing returns: last 2 retries both increased errors
        if len(retry_history) >= 2:
            last_two = retry_history[-2:]
            if all(h.get("error_delta", 0) >= 0 for h in last_two):
                return True, "No improvement in last 2 retries"
        
        # 3. All remaining errors are unfixable categories
        remaining_families = retry_history[-1].get("error_families_after", {})
        unfixable = {"EXPRESSION_ERROR", "STRUCTURAL_ISSUE"}
        if all(fam in unfixable for fam in remaining_families):
            return True, "Remaining errors require manual intervention"
        
        # 4. LLM budget exceeded
        total_calls = sum(h.get("llm_calls", 0) for h in retry_history)
        if total_calls >= RetryStopConditions.MAX_LLM_CALLS_PER_PROGRAM:
            return True, "LLM call budget exceeded"
        
        return False, ""
```

---

## 5. Implementation Phases & Timeline (Updated)

| Phase | Feature | Effort | Impact | Dependencies |
|-------|---------|--------|--------|-------------|
| 0 | Error Root Cause Collapsing | 2-3 days | 60-70% fewer LLM calls for cascading errors | Error classifier (exists) |
| 1 | Method-Level Freeze + Scope Guard | 3-5 days | Eliminates regression, 85% cost reduction | Snapshot manager (done) |
| 2 | Error-Type Micro Prompts | 2-3 days | 30% deterministic fixes, 50% cheaper LLM fixes | Phase 0 |
| 3 | Auto-Rollback | 1 day | Zero-regression guarantee | Snapshot manager (done) |
| 4 | Classpath Scanner | 3-4 days | Eliminates 25% of all errors | Maven available locally |
| 5 | Structured Fix Prompt | 3-4 days | Higher fix rate per LLM call | Phase 1 (method extraction) |
| 6 | Retry Metrics + Improved Stop Conditions | 2-3 days | Data-driven retry decisions | None |
| 7 | Rename RetryOrchestrator → RepairOrchestrator | 1 day | Code clarity (deferred from manager feedback) | All phases complete |

Recommended order: Phase 3 → Phase 0 → Phase 1 → Phase 2 → Phase 4 → Phase 5 → Phase 6 → Phase 7

Phase 3 first (1 day, prevents regressions). Phase 0 next (from manager feedback — collapse cascading errors before any fix attempt). Phase 1 with scope guard (freeze working methods, but skip freeze for class-level errors like IMPORT_POISON).

---

## 6. Success Criteria

| Metric | Current | Target (after all phases) |
|--------|---------|--------------------------|
| Retry regression rate | ~60% (retries often make things worse) | 0% (auto-rollback) |
| LLM calls per retry | 15 | 2-3 |
| Cost per retry | $1.50 | $0.20-0.30 |
| Fix success rate (Gate D errors) | ~10% | ~60% |
| Errors requiring human intervention | ~90% | ~40% |
| Time per retry | 3-4 minutes | 30-60 seconds |

---

## 7. Risk Assessment

| Risk | Mitigation |
|------|-----------|
| Method extraction from snapshot may fail (malformed Java) | Fall back to full regeneration for that method |
| Classpath scanner slow on large projects | Cache results; run once per conversion, not per retry |
| Micro-prompts may produce syntactically invalid patches | Validate patch compiles before applying; rollback if not |
| Auto-rollback may prevent legitimate "worse before better" patterns | Allow user override: "Force keep" button on auto-rolled-back retries |
| Metrics collection adds latency | Async write to metrics file; no blocking |
