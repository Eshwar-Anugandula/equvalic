# Improvement Roadmap: Retry Engine & UI Enhancements

Date: April 2026
Based on: Actual conversion runs for test3 project (ORDVAL, ORDINV), observed Gate D oscillation patterns, and current diagnostic drilldown UI.

---

## Part 1: Retry Engine Improvements

### 1.1 Targeted Method-Level Retry

**Current state:** The retry re-runs Gate B for all 10 paragraphs even when only 1-2 methods have compilation errors. This wastes LLM calls (~15 per retry) and can introduce new errors in previously-working methods.

**Observed in logs:** ORDINV retry regenerated all 10 methods, but only `checkInventory` and `updateInventory` had errors. The retry then stubbed `insertOrderStatus`, `insertBackorder`, and `writeUpdatedOrder` — methods that were working before.

**Proposed improvement:** Add a `method_level` strategy that only regenerates the specific methods that failed. The conversion engine already knows which methods have errors from `manual_review_methods` in Gate D telemetry. The `ServiceGenerator` could accept a list of paragraph names to regenerate, keeping all other methods frozen from the previous run.

**Impact:** Reduces LLM calls from ~15 to 2-3 per retry. Prevents regression in working methods.

**Files to modify:**
- `core/retry_strategy.py` — add `METHOD_LEVEL` strategy
- `generators/service_generator.py` — accept `frozen_methods` parameter
- `core/retry_orchestrator.py` — extract failed method list from diagnostics

**Priority:** HIGH — directly addresses the regression problem observed in retries.

---

### 1.2 Pre-Inject Specific Compilation Error into LLM Prompt

**Current state:** The `from_gate_b_enhanced` strategy loads `gate_d_feedback.json` which contains generic error patterns from the previous run. But it doesn't inject the specific compilation error for the specific method being regenerated.

**Observed in logs:** Gate D feedback had 12 error patterns, but the LLM still generated code with `DataAccessResourceFailureException` (missing import) and type mismatches because the feedback was too generic.

**Proposed improvement:** When retrying, extract the exact compilation error message (e.g. "cannot find symbol: class DataAccessResourceFailureException at OrdvalService.java:85") and inject it directly into the Gate B prompt for that specific paragraph as a "MUST AVOID" instruction. The `PromptBuilder` already supports additional context blocks via `_build_variable_mapping()`.

**Impact:** The LLM sees exactly what went wrong and can avoid the same mistake. Expected to reduce repeat errors by 60-80%.

**Files to modify:**
- `core/retry_orchestrator.py` — extract per-method errors from conversion report
- `utils/prompt_builder.py` — add `prior_compilation_errors` context block
- `generators/service_generator.py` — pass error context to prompt builder

**Priority:** HIGH — low effort, high impact.

---

### 1.3 Incremental Gate D Healing with Higher Iteration Budget

**Current state:** Gate D deep agent has a 3-iteration limit with oscillation detection that triggers after 2 stagnation cycles. For retries, this budget is the same as the initial conversion.

**Observed in logs:** Gate D consistently hits 3 iterations with 0 fixes, oscillation detected, then gives up. The error fingerprint stays the same across all iterations.

**Proposed improvement:** When running via retry, pass a `retry_mode=True` flag to the `ConversionEngine` that increases Gate D's `max_iterations` from 3 to 6 and `circuit_breaker_threshold` from 3 to 5. The `generation_config.yaml` already supports these as configurable values. Also increase the `maven_stagnation_count` threshold before escalating LLM phases.

**Impact:** Gives Gate D more room to find a fix before giving up. Combined with the Maven continuation line fix (§17.1), this should allow the deterministic healer to resolve IMPORT_POISON errors.

**Files to modify:**
- `core/retry_orchestrator.py` — pass retry_mode flag
- `core/gate_d_deep_agent.py` — respect retry_mode for budget overrides
- `config/generation_config.yaml` — add `retry.gate_d_max_iterations` setting

**Priority:** MEDIUM — easy to implement, moderate impact.

---

### 1.4 Dynamic Classpath-Based Import Resolution

**Current state:** Gate D's `_heal_missing_import()` relies on a static `_JDK_IMPORT_MAP` dictionary. Many Spring/Jakarta classes are missing (we just added 6 Spring DAO exceptions, but there are hundreds more).

**Observed in logs:** `DataAccessResourceFailureException` was not in the map until we added it manually. Any new Spring class the LLM uses will hit the same problem.

**Proposed improvement:** Add a classpath scanner that:
1. Runs `mvn dependency:build-classpath` once at Gate D initialization
2. Scans the classpath JARs for all public class names
3. Builds a dynamic `class_name → fully_qualified_name` map
4. When Gate D sees `IMPORT_POISON` for class X, looks up X in the dynamic map and adds the import deterministically

**Impact:** Eliminates the entire class of "cannot find symbol: class" errors. No more manual additions to the static map.

**Files to modify:**
- `core/post_compilation_healing_module.py` — add `_build_dynamic_import_map()`
- `core/gate_d_integration.py` — call classpath scanner at init

**Priority:** MEDIUM — moderate effort, eliminates a whole error category.

---

### 1.5 Retry History and Diminishing Returns Detection

**Current state:** Each retry is independent — it doesn't know how many times the user has already retried or whether previous retries made things better or worse.

**Observed in logs:** The second retry for ORDINV made things worse (3 methods stubbed vs 2 in the first retry). The user has no way to know this without comparing manually.

**Proposed improvement:** Track retry count per program in the wave plan's `conversion_statuses`. After 3 retries with no improvement (same or higher error count), show a "Manual intervention recommended" message instead of allowing more retries. Display the retry history timeline in the diagnostic panel.

**Impact:** Prevents users from burning LLM credits on programs that need manual code fixes. Provides transparency on retry effectiveness.

**Files to modify:**
- `core/retry_orchestrator.py` — check retry count before executing
- `core/retry_strategy.py` — add diminishing returns check
- Frontend: `conversion-status.js` — show retry history in diagnostic panel

**Priority:** LOW — quality-of-life improvement.

---

### 1.6 Partial Success Preservation (Method-Level Rollback)

**Current state:** When a retry makes some methods better but others worse, the entire retry output is kept. The good fixes and the regressions are both applied.

**Observed in logs:** First retry fixed `checkInventory` type mismatch but the second retry stubbed `insertOrderStatus`, `insertBackorder`, and `writeUpdatedOrder` — methods that were working before.

**Proposed improvement:** After retry, compare each method's compilation status individually against the pre-retry state. If method A was broken and is now fixed, keep method A's new code. If method B was working and is now broken, rollback method B to the pre-retry version. This requires method-level file diffing using the Gate D snapshot mechanism that already exists.

**Impact:** Monotonic improvement — retries can only make things better, never worse.

**Files to modify:**
- `core/retry_orchestrator.py` — add per-method comparison and selective rollback
- `core/gate_d_deep_agent.py` — expose snapshot/rollback at method granularity

**Priority:** MEDIUM — significant impact but complex implementation.

---

## Part 2: UI Improvements

### 2.1 Real-Time Conversion Progress Panel

**Current state:** During the 3-4 minute conversion, the user sees nothing except "Converting All..." on the button. No progress indication.

**Proposed improvement:** Show a real-time progress panel on the Plan Conversion page that updates via SSE events:
- Current program being converted (e.g. "ORDVAL (1/2)")
- Current gate (e.g. "Gate B: Generating methods — 7/10 paragraphs")
- LLM calls made and estimated cost
- Time elapsed and estimated remaining
- Per-gate status indicators (checkmarks as each gate completes)

The conversion engine already emits SSE events on `/api/v1/events/{project_id}`. The frontend just needs to subscribe and render.

**Priority:** HIGH — the biggest UX gap right now.

---

### 2.2 Error-to-COBOL Source Split View

**Current state:** The diagnostic panel shows "OrdvalService.java:85:56 cannot find symbol" but doesn't show the actual Java code or the original COBOL code.

**Proposed improvement:** Add a split-view code panel in the diagnostic detail:
- Left side: the relevant Java method (fetched from the output directory via a new API endpoint)
- Right side: the original COBOL paragraph (fetched from the IR)
- Error line highlighted in red in the Java code
- Corresponding COBOL statement highlighted in the COBOL view

The `/conversion-artifacts` endpoint could be extended to serve individual Java files, or a new `GET /{project_id}/program/{name}/source` endpoint could return both Java and COBOL source.

**Priority:** MEDIUM — very useful for debugging but requires new API endpoints.

---

### 2.3 Conversion Quality Score Per Program

**Current state:** The user has to mentally combine compilation status, semantic coverage, stub count, and test results to assess quality. There's no single number.

**Proposed improvement:** Compute a "Conversion Quality Score" (0-100) per program:
- Compilation success: 40 points (0 if failed, 40 if passed)
- Semantic coverage: 30 points (proportional to coverage %)
- Stub count penalty: -5 points per stubbed method (max -20)
- Test pass rate: 10 points (proportional to pass rate)

Display as a colored badge next to each file in the file table:
- Green badge (80-100): "Ready for review"
- Yellow badge (50-79): "Needs attention"
- Red badge (0-49): "Significant issues"

**Priority:** HIGH — gives users an instant quality assessment.

---

### 2.4 Paragraph-Level Heatmap

**Current state:** The paragraph breakdown is a table with coverage percentages. Hard to scan visually when there are 10+ paragraphs.

**Proposed improvement:** Replace the table with a visual heatmap grid:
- Each cell is a paragraph, sized proportionally to statement count
- Color: green (100%), yellow (50-99%), red (<50%), gray (no data)
- Hover tooltip: paragraph name, coverage %, matched/total, missing operations
- Click: opens the paragraph's COBOL source alongside the generated Java method

**Priority:** LOW — nice visual but the table works fine for small programs.

---

### 2.5 Retry Progress Indicator

**Current state:** When the user clicks Retry, they see "Retrying..." with a spinner but no progress detail. The retry takes 2-3 minutes.

**Proposed improvement:** Show a step-by-step progress indicator during retry:
```
✅ Loading artifacts...
✅ Gate B: Generating methods (10/10)
🔄 Gate C: Type consistency...
⏳ Gate D: Compiling (iteration 1/3)...
⏳ Gate E: Running tests...
```

Use the SSE events from the retry orchestrator (`retry_gate_progress` events).

**Priority:** HIGH — same UX gap as 2.1 but for retries.

---

### 2.6 Before/After Diff View

**Current state:** The comparison card shows numbers (errors: 6 → 4) but doesn't show what specifically changed.

**Proposed improvement:** Add a "View Changes" button on the comparison card that opens a diff view showing:
- Which methods were regenerated vs kept
- Which compilation errors were fixed (green strikethrough)
- Which new errors appeared (red highlight)
- Which semantic gaps were closed
- Side-by-side Java code diff for changed methods

**Priority:** MEDIUM — very useful for understanding retry effectiveness.

---

### 2.7 Actionable Error Messages

**Current state:** Compilation errors show raw Maven output like "cannot find symbol; symbol: class DataAccessResourceFailureException; location: class com.company.util.service.OrdvalService". This is developer-facing but not actionable.

**Proposed improvement:** Add an "explanation" field to each compilation error that translates the raw error into a human-readable action:

| Error Pattern | Explanation |
|---|---|
| `cannot find symbol; symbol: class X` | "The generated code uses class X but the import statement is missing. Fix: add the import for X." |
| `incompatible types: A cannot be converted to B` | "Method returns type A but the caller expects type B. The COBOL data type mapping may be incorrect." |
| `method X in class Y cannot be applied to given types` | "Method X is being called with wrong argument types. Check the ProgramContext field types." |
| `package X does not exist` | "The Maven dependency for package X is missing from the module's pom.xml." |

The explanation can be generated by a simple pattern-matching engine (not LLM) based on the error family classification that already exists in `classify_error()`.

**Priority:** HIGH — low effort, makes errors understandable to non-Java developers.

---

### 2.8 Batch Retry for All Failed Programs

**Current state:** The user has to retry each failed program individually by clicking into its diagnostic panel.

**Proposed improvement:** Add a "Retry All Failed" button on the Conversion Status overview tab that:
1. Identifies all programs with status `partial` or `failed`
2. Retries them sequentially using auto-detected strategies
3. Shows a progress bar with per-program status updates
4. Displays a summary comparison card at the end

This is essentially a targeted `convert_all_waves` that only re-runs failed programs.

**Priority:** MEDIUM — useful when multiple programs fail.

---

### 2.9 Export Diagnostic Report

**Current state:** Users may need to share conversion results with team members or stakeholders who don't have access to the dashboard.

**Proposed improvement:** Add an "Export Report" button that generates a Markdown or PDF report containing:
- Project summary (programs, copybooks, JCL)
- Per-program conversion status with quality scores
- Compilation errors with COBOL traceability
- Semantic coverage per paragraph
- Healing attempts and outcomes
- Recommendations for manual intervention

The data is already available in `conversion_status.json` — just needs a report template.

**Priority:** LOW — nice-to-have for enterprise users.

---

### 2.10 Conversion History Timeline

**Current state:** No way to see how conversion quality has changed across multiple runs and retries.

**Proposed improvement:** Add a "History" tab to the Conversion Status page showing a timeline:
- Each entry: timestamp, action (convert-all / retry), strategy, programs affected
- Per-entry metrics: error count, semantic coverage, test pass rate
- Visual trend line showing error count over time
- Clickable entries to view the diagnostic snapshot from that point in time

Data source: wave plan `conversion_statuses[program].history` array (already populated by retry orchestrator).

**Priority:** LOW — useful for tracking convergence over multiple iterations.

---

## Priority Summary

| Priority | Improvement | Category | Effort |
|----------|------------|----------|--------|
| HIGH | 1.1 Method-level retry | Engine | Medium |
| HIGH | 1.2 Pre-inject compilation errors into prompt | Engine | Low |
| HIGH | 2.1 Real-time conversion progress | UI | Medium |
| HIGH | 2.3 Conversion quality score | UI | Low |
| HIGH | 2.5 Retry progress indicator | UI | Medium |
| HIGH | 2.7 Actionable error messages | UI | Low |
| MEDIUM | 1.3 Higher Gate D iteration budget for retries | Engine | Low |
| MEDIUM | 1.4 Dynamic classpath import resolution | Engine | Medium |
| MEDIUM | 1.6 Partial success preservation | Engine | High |
| MEDIUM | 2.2 Error-to-COBOL source split view | UI | Medium |
| MEDIUM | 2.6 Before/after diff view | UI | Medium |
| MEDIUM | 2.8 Batch retry all failed | UI | Medium |
| LOW | 1.5 Retry history and diminishing returns | Engine | Low |
| LOW | 2.4 Paragraph heatmap | UI | Low |
| LOW | 2.9 Export diagnostic report | UI | Medium |
| LOW | 2.10 Conversion history timeline | UI | Medium |
