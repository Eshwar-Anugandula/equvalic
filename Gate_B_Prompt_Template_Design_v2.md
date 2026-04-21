# Gate B Prompt Template Design — v2.0

**Aligned to:** HLD v2.0 / LLD v2.0  
**Source files:** `core/generator.py`, `generators/service_generator.py`  
**Date:** March 2026

---

## 1. Correction of v1.0 Design

The v1.0 design contained fundamental architectural errors derived from inspecting
only `java_design_agent.py` and `java_template_generator.py`, which are **blueprint
refinement** tools at Gate A.5, not Gate B generation tools. The actual Gate B
implementation operates entirely inside `service_generator.py` and `generator.py`.

| v1.0 Assumption | v2.0 Correction |
|---|---|
| LLM receives a full Java class skeleton and fills `// TODO` blocks | LLM generates **one Java method body per COBOL paragraph** — no skeleton exists before the LLM call |
| `JavaTemplateGenerator` produces the skeleton for Gate B | `JavaTemplateGenerator` is a Gate A.5 blueprint tool; Gate B uses `PromptBuilder` + Jinja2 `service.java.j2` |
| Primary parameter is injected entity instances | Primary parameter is always `{ProgramName}ProgramContext ctx` — all fields accessed via `ctx.getXxx()` / `ctx.setXxx()` |
| Gate B is a single LLM call with `GateBServiceGenerator` class | Gate B is a **5-sub-gate pipeline** (B.1→B.2→B.3→B.7→B.8) inside `ServiceGenerator.generate_service()` |
| Output is the complete `.java` file | Output of LLM (B.1) is a **single method body**; `service.java.j2` assembles all methods into the class |
| Fallback is returning the skeleton | Fallback is `_generate_stub_method()` which throws `UnsupportedOperationException` |
| `GateBResult` dataclass is the return type | Return type is a `str` (method code) per paragraph; no GateBResult class exists |

---

## 2. Gate B in the Nine-Phase Pipeline

Gate B is Phase 5 in the HLD v2.0 pipeline:

```
Phase 0  IR Dedup + Shared Copybook Detection    ──┐
Phase 1  Maven Project Structure                    │ Gate A
Phase 2  Exception Hierarchy + Utilities            │ (Deterministic
Phase 3  DTOs, Contexts, Shared Copybook Classes    │  Jinja2 only)
Phase 4  JPA Entities                               │
Phase 4.5 Blueprint Architecture Planning       ─Gate A.5 (BlueprintPlanner)
Phase 5  Services — LLM Business Logic         ──Gate B  ← THIS DOCUMENT
Phase 6  Spring Data JPA Repositories              │ Gate A
Phase 7  Configuration, Batch Jobs, JCL Runners ───┘
Phase 8  Type Consistency — Gate C (7-pass repair)
Phase 9  Compilation + Semantic Healing — Gate D
```

Phase 4.5 (Blueprint) feeds Phase 5 (Gate B) directly:
- `generator.py` stores `self.blueprints: Dict[str, Dict]` (one per program)
- `generate_services()` retrieves `blueprint = self.blueprints.get(program_name)`
- Blueprint is passed into `ServiceGenerator.generate_service(..., blueprint=blueprint)`
- `ServiceGenerator` stores it as `self._blueprint` and `self._consolidation_map` for use in every
  per-paragraph prompt call

---

## 3. Gate B Sub-Gate Pipeline — B.1 → B.2 → B.3 → B.7 → B.8

Gate B runs the following 5 sub-gates **per program** in `generate_services()`:

```
ConversionEngine.generate_services()
  │
  ├─ [Optional: Self-Learning check]
  │   learning_system.convert_with_learning(ir_data)
  │   → if combined_score >= 0.6: use pattern, skip B.1
  │
  ├─ B.1 LLM Generation         ← ServiceGenerator.generate_service()
  │   For each COBOL paragraph:
  │     _generate_method_from_paragraph()
  │       → Single LLM generation pass (no self-correction loop — see §10)
  │       → _generate_stub_method() (fallback on LLM API failure)
  │     _post_process_llm_code()
  │     _apply_gate_b8()
  │   All methods assembled via service.java.j2
  │
  ├─ B.2 Reviewer Agent          ← _run_reviewer_agent_on_service()
  │   Multi-agent intent + compilation validation
  │   Up to 3 correction loops  ← sole correction loop in the pipeline
  │   Max loops exceeded → continue (graceful)
  │
  ├─ B.3 Regex Sanitization      ← try/except (may fail silently)
  │   _apply_method_naming_enforcement()
  │   _apply_alter_handling()
  │
  ├─ B.7 CobolMath Arity Fix     ← apply_cobolmath_arity_fixes()
  │   Balanced-paren scanning
  │   Flags mismatches for B.8 — NEVER modifies code
  │
  └─ B.8 Guaranteed Validation   ← gate_b8.validate_and_fix()
      5 critical sanitizers — never skipped, never fails silently
```

> **CP-3 Correctness Property:** Sub-gates execute in strict B.1→B.2→B.3→B.7→B.8 order.
> This is enforced by sequential code in `generate_services()` — no sub-gate may run
> before its predecessor.

---

## 4. Architecture — Paragraph-by-Method Generation

The LLM is called **once per COBOL paragraph** to produce one Java method body.
The generated method bodies are collected into `generated_methods: List[str]` and
rendered into a complete service class via the Jinja2 template `service/service.java.j2`.

```
COBOL IR
  └── control_flow.paragraphs: [P1, P2, P3, ..., Pn]
        │
        │  For each paragraph Pi:
        ▼
  _generate_method_from_paragraph(Pi, variable_mapping, entity_list, repo_list, ...)
        │
        ├── [Single LLM pass: llm.generate(prompt)]
        │       Temperature: 0.2 (low, for determinism)
        │       max_tokens: 2000
        │       Retry on API failure only (timeout / empty response)
        │       → _generate_stub_method() on exhausted retries
        │
        ├── _clean_llm_response()              ← strip class wrapper, imports, markdown
        ├── _post_process_llm_code()           ← Pattern Library + Ground Truth + fixers
        └── _apply_gate_b8()                   ← 5 guaranteed sanitizers
              │
              ▼
        method_code: str  (one Java method)
              │
generated_methods: List[str]  (all methods collected)
              │
              ▼
  service.java.j2 renders:
    package, imports, @Service class, constructor,
    repository injections, all generated_methods
              │
              ▼
  service_code: str  (complete Java class)
              │
              ▼
  B.2 Reviewer Agent  ← sole semantic correction loop; up to 3 iterations
```

---

## 5. Generation Context — What the Prompt Receives

`ServiceGenerator._generate_method_from_paragraph()` builds a `context` dict that is
passed to `PromptBuilder.build_prompt(method_def, context, tier)`. This is the data
the LLM sees for each method.

### 5.1 Core Context Fields

| Field | Source | Purpose |
|---|---|---|
| `ir_statements` | `paragraph["statements"]` | The COBOL IR statements for this paragraph |
| `variable_mapping` | `_build_variable_mapping(ir_data)` | COBOL name → Java name + type mapping |
| `paragraph_summary` | Derived from paragraph name | Human-readable description |
| `entities` | `_prune_entities_for_paragraph(paragraph, entity_list)` | **Pruned** — only entities referenced in this paragraph |
| `repositories` | `_prune_repos_for_paragraph(paragraph, repo_list)` | **Pruned** — only repositories referenced in this paragraph |
| `complexity` | `_calculate_complexity(statements)` | Cyclomatic complexity score |
| `perform_calls` | `_extract_perform_calls(paragraph)` | PERFORM targets in this paragraph |
| `cursor_pattern` | `_detect_cursor_pattern(...)` | DB2 cursor usage pattern |
| `all_paragraphs` | `_prune_perform_targets(paragraph, all_para_names)` | **Pruned** — only PERFORM targets actually called by this paragraph |
| `service_dependencies` | `service_def["dependencies"]` | Other injected services (for CALL conversion) |

**Context pruning is mandatory.** A COBOL program may have 150 paragraphs, 20 DB2
entities, and 10 repositories. Injecting all of them into every per-paragraph prompt
inflates token consumption, pushes the program cost target above $0.40, and degrades
LLM instruction-following due to the "needle in a haystack" effect on large context
windows.

The three pruning functions operate as follows:

**`_prune_entities_for_paragraph(paragraph, entity_list) → List`**

Scans the paragraph's IR statements recursively for entity class name references
(SQL table names, CICS FILE names resolved via `file_entity_map`, MOVE/SET targets
that match entity fields). Returns only the subset of `entity_list` that is
actually referenced. Falls back to the full `entity_list` if the scan yields nothing
(defensive — never inject zero entities into a paragraph that uses them).

```python
def _prune_entities_for_paragraph(
    paragraph: Dict, entity_list: List[Dict]
) -> List[Dict]:
    referenced = _collect_referenced_names(paragraph["statements"])
    pruned = [
        e for e in entity_list
        if e["name"].upper() in referenced
        or e.get("mapped_from", "").upper() in referenced
    ]
    return pruned if pruned else entity_list   # defensive fallback
```

**`_prune_repos_for_paragraph(paragraph, repo_list) → List`**

A repository is relevant to a paragraph only if:
- Its entity name appears in the paragraph's CICS `FILE` parameter (via `file_entity_map`), or
- Its entity name appears in an SQL statement's table reference, or
- Its name is explicitly in the paragraph's `cics_intent` from the blueprint.

Returns only matching repositories. Defaults to full list if nothing matches.

**`_prune_perform_targets(paragraph, all_para_names) → List[str]`**

Scans the paragraph's IR statements for `stype == "PERFORM"` and collects the
`data["target"]` values. Returns only those paragraph names. The LLM needs this
list to know which sibling methods it may call — it does not need the full 150-entry
list for every method.

### 5.2 Enhanced Variable Registry Constraints (B.1 Type-Aware Prompts — Defense Layer 2)

```python
if self._enhanced_registry is not None:
    constraints_str = self._enhanced_registry.get_enhanced_constraints_for_llm(method_name)
    if constraints_str and constraints_str.strip():
        context['enhanced_type_constraints'] = constraints_str
```

This injects the `FIELD_TYPES` instruction — exact Java types for all COBOL fields
accessed in this method. The EVR derives these types from PIC clauses in the IR,
resolving COMP-3 → `BigDecimal`, PIC 9 → `Integer` or `Long`, PIC X → `String`.

When `enhanced_type_constraints` is present in context, `PromptBuilder` should include
it as an authoritative type reference the LLM must follow. This is **Defense-in-Depth
Layer 2** in the HLD.

### 5.3 Blueprint Context (Architecture-Aware Generation)

When `self._blueprint` is not None (normal operation after Phase 4.5):

```python
context['blueprint_entities']    = self._blueprint.get('entities', [])
context['blueprint_methods']     = [m for svc in services for m in svc.get('methods', [])]
context['blueprint_cics_intent'] = self._blueprint.get('cics_metadata', {})
context['consolidation_map']     = self._consolidation_map
```

These four fields give the LLM architecture-aware context:

**`blueprint_entities`** — entity list with fields, persistence flag, and business keys.
The LLM uses this to know which entities have repositories and which are WorkingStorage
DTOs accessed via the ProgramContext.

**`blueprint_methods`** — **pruned to PERFORM targets only.** Do not inject all methods
for the program. Use `_prune_perform_targets()` to extract the paragraph names this
specific paragraph actually calls via PERFORM, then filter `blueprint_methods` to
only those entries. The LLM does not need the full method list to call `paraName(ctx)`;
it needs only the signatures of the methods it will directly invoke.

**`blueprint_cics_intent`** — top-level CICS metadata: `uses_cics`, `repositories`,
`transactional_paragraphs`, `linked_services`, `paragraph_cics_details`. When the
current paragraph has CICS operations, this tells the LLM which repository to use.

**`consolidation_map`** — maps stale record class names to their merged WorkingStorage
class name (e.g., `{"AccountTypeRecord": "BankcicsWorkingStorage"}`). The LLM must
use the WorkingStorage name when generating field access code.

### 5.4 Method Definition

```python
method_def = {
    'name': method_name,                    # camelCase from paragraph name
    'mapped_from_paragraph': paragraph_name,
    'return_type': 'void',
    'parameters': [
        {'type': f'{ProgramName}ProgramContext', 'name': 'ctx'}
    ]
}
```

**CRITICAL:** Every method's primary (and usually only) parameter is `ctx` of type
`{ProgramName}ProgramContext`. All working-storage fields, flags, counters, and
intermediate values are accessed via `ctx.getXxx()` / `ctx.setXxx()`. The LLM must
never declare or use field variables from other sources unless they are repository
or service objects injected into the service class.

### 5.5 Tier Determination

```python
complexity = _calculate_complexity(statements)   # cyclomatic: 1 + branching count
tier = _determine_tier(complexity)               # maps complexity → prompt tier
```

`PromptBuilder.build_prompt()` selects a different prompt template based on tier.
Higher-complexity paragraphs receive richer context and more explicit instructions.

---

## 6. The Prompt Structure

The prompt is built by `utils/prompt_builder.py:PromptBuilder.build_prompt()`.
Based on the context dict described in §5, the prompt must communicate:

### 6.1 System Prompt

The system prompt establishes the LLM's role and invariant rules. It must not change
between retries unless validation feedback is added via `_enhance_prompt_with_feedback()`.

```
You are a Java developer converting COBOL business logic to Spring Boot Java 17.

You will receive:
- The COBOL paragraph's IR statements (structured as JSON/pseudocode)
- The Java method signature to implement
- Available field type mappings (FIELD_TYPES)
- Available entities and repositories injected into the service class
- Blueprint context (entity structure, CICS intent, method signatures)

YOUR TASK:
Generate the body of the Java method described. Return only the method body
(from the opening { to the closing }), including the method signature.
No class declaration. No import statements. No markdown fences.

ABSOLUTE RULES:

RULE 1 — ProgramContext is the field store:
Every working-storage field is on the ProgramContext object passed as `ctx`.
Access all fields via ctx.getFieldName() and ctx.setFieldName(value).
Never declare standalone local variables for COBOL working-storage fields.

RULE 2 — Getter/setter naming:
All getters: ctx.getWsFieldName() (camelCase, get prefix)
All setters: ctx.setWsFieldName(value) (camelCase, set prefix)
Never access ctx fields directly (e.g., ctx.wsFieldName is WRONG).

RULE 3 — COBOL arithmetic uses CobolMath:
COMPUTE A = B + C  →  ctx.setA(CobolMath.add(ctx.getB(), ctx.getC()))
COMPUTE A ROUNDED  →  ctx.setA(CobolMath.round(...))
DIVIDE with ROUNDED →  ctx.setA(CobolMath.divideRounded(dividend, divisor))
Never use raw Java +, -, *, / operators for BigDecimal arithmetic.
CobolMath methods always take exactly 2 arguments.

RULE 4 — Respect FIELD_TYPES:
The FIELD_TYPES instruction lists exact Java types for each COBOL field.
Use BigDecimal for decimal fields, Integer for short counters, Long for large
integers, String for PIC X fields. Never assign a String value to an Integer
field or a BigDecimal value to a String field.

RULE 5 — PERFORM → method calls:
PERFORM PARA-NAME  →  paraName(ctx);
PERFORM PARA-NAME UNTIL cond  →  while (!(cond)) { paraName(ctx); }
Call only methods listed in the all_paragraphs context. Never invent method names.

RULE 6 — CICS repository calls:
When the blueprint_cics_intent shows a repository for this paragraph, use the
exact repository_field, spring_operation, and target_entity specified.
Pattern for READ: Optional<Entity> result = repo.findById(key);
                  if (result.isPresent()) { ... } else { ... }

RULE 7 — Return type and STOP RUN:
Every method is void unless explicitly stated otherwise in the method definition.
Do not add bare `return;` statements to void methods.

STOP RUN is NOT a `return;`. STOP RUN terminates the entire COBOL program — it
does not merely exit the current paragraph. If you translate it as `return;`, you
only exit the current Java method and control returns to the PERFORM loop that
called it. That is semantically wrong.

STOP RUN must always be translated as:
  throw new CobolStopRunException("STOP RUN in {paragraph_name}");

EXEC CICS RETURN signals end-of-transaction at the controller boundary, not inside
a service method. In a service method, translate it as:
  throw new CobolStopRunException("EXEC CICS RETURN in {paragraph_name}");

The CobolStopRunException is an unchecked RuntimeException declared in the shared
exception hierarchy. The entry-point controller catches it and terminates cleanly.

RULE 8 — Output format:
Return only the Java method — from the Javadoc comment (if any) through the
closing brace. No class wrapper. No imports. No package declaration.
No markdown code fences (``` or ```java).
```

### 6.2 User Prompt Template

```
FIELD_TYPES (use these exact Java types for all COBOL fields):
{enhanced_type_constraints}

COBOL PARAGRAPH: {paragraph_name}
JAVA METHOD TO IMPLEMENT:
  public void {method_name}({ProgramName}ProgramContext ctx)

IR STATEMENTS (what this paragraph does):
{ir_statements_formatted}

AVAILABLE METHODS YOU MAY CALL (PERFORM targets for this paragraph only):
{pruned_perform_targets}

AVAILABLE REPOSITORIES (only those used by this paragraph):
{pruned_repositories}

AVAILABLE ENTITIES (only those referenced by this paragraph):
{pruned_entities}

BLUEPRINT CONTEXT:
  Artifact type: {artifact_type}
  Consolidation map (old record name → merged WorkingStorage class):
    {consolidation_map}
  CICS metadata for this paragraph:
    {paragraph_cics_details}

SERVICE DEPENDENCIES (injected services, for CICS LINK/CALL conversion):
{service_dependencies}

Generate the Java method body for {method_name}:
```

### 6.3 Blueprint Context in the Prompt

The `blueprint_cics_intent` → `cics_metadata` → `paragraph_cics_details` should be
scoped to the **current paragraph only** for the user prompt. Injecting the entire
CICS metadata object is noisy. The prompt builder should extract:

```python
# Extract per-paragraph CICS detail
para_name = paragraph.get("name", "")
paragraph_cics = (
    self._blueprint
    .get("cics_metadata", {})
    .get("paragraph_cics_details", {})
    .get(para_name, {})
)
```

If `paragraph_cics` is non-empty, include:
- `command_type` (READ / WRITE / REWRITE / DELETE)
- `repository_field` (exact camelCase field name on the service)
- `spring_operation` (findById / save / delete / existsById)
- `target_entity` (PascalCase entity class name)
- `key_field` (field name for the repository key argument)

### 6.4 Validation Feedback Prompt (Retry Path)

When `BusinessLogicValidator` reports failures, `_enhance_prompt_with_feedback()`
**prepends** the original prompt with:

```
======================================================================
⚠️  PREVIOUS ATTEMPT FAILED VALIDATION — PLEASE FIX:
======================================================================

CRITICAL ERRORS:
  ❌ {error_1}
  ❌ {error_2}

MISSING PATTERNS:
  ❌ EVALUATE: 2 occurrence(s) — all EVALUATE statements must be converted

REMINDER: You MUST convert ALL EVALUATE statements to if-else or switch!
Do NOT skip EVALUATE statements — they contain critical business logic!

======================================================================

{original_prompt}
```

This prepend approach means the LLM sees its failure context immediately before the
task, maximizing relevance.

---

## 7. Post-Processing Pipeline (After B.1 LLM Output)

The LLM response for each method passes through a deterministic post-processing
pipeline before being added to `generated_methods`. This pipeline runs inside
`_generate_method_from_paragraph()` after the LLM call succeeds.

### 7.1 `_clean_llm_response(response)`

Strips everything that is not the method:
- Removes explanatory prose before the method
- Strips markdown code fences (` ```java ` / ` ``` `)
- Skips `import`, `package`, `@Service`, class declarations, Logger declarations
- Brace-counts to find the end of the method and truncates there

### 7.2 `_post_process_llm_code(method_code, variable_mapping)`

Applies the full deterministic correction pipeline:

| Step | Fixer | What it fixes |
|---|---|---|
| 1 | Pattern Library (`pattern_library.apply_all_fixes()`) | Known LLM hallucination patterns (most common errors first) |
| 2 | `_fix_abbreviated_method_names()` | LLM shortens method names (e.g. `custRtn` instead of `customerReturnRtn`) |
| 3 | `_fix_type_mismatches()` | Wrong Integer vs Long vs BigDecimal assignments |
| 4 | `_fix_nested_method_definitions()` | LLM puts helper methods inside method bodies (illegal Java) |
| 5 | `_validate_with_ground_truth()` | GroundTruthRegistry auto-correction for known bad patterns |
| 6 | `_fix_integer_substring()` | Integer/Long values needing `.toString()` before `.substring()` |
| 7 | `_fix_entity_method_names()` | Entity getter/setter name mismatches |
| 8 | `_fix_variable_casing()` | camelCase inconsistencies |
| 9 | `_fix_context_method_hallucinations()` | `ctx.getTransAmount()` used as a date/time getter |
| 10 | `_fix_substring_to_integer_setter()` | String `.substring()` result assigned to Integer setter |
| 11 | `_fix_try_catch_variable_scoping()` | Variables declared inside `try {}` used in `catch {}` |
| 12 | `_fix_cobol_substring_syntax()` | COBOL `(start:length)` → Java `.substring(start-1, start-1+len)` |
| 13 | `_fix_perform_todos()` | `// TODO: PERFORM para-name` replaced with actual `paraName(ctx);` calls |
| 14 | `_fix_stop_is_stop()` and flag fixers | `ctx.isStop()` → correct flag comparison |

### 7.3 `_apply_gate_b8(method_code)`

Calls `gate_b8.validate_and_fix(method_code, context={})` — the 5 guaranteed
sanitizers that run after every code path (LLM success, Two-Phase, ADD fix path).
These are the same 5 sanitizers referenced in HLD Defense Layer 4.

### 7.4 ADD/MULTIPLY/DIVIDE Statement Renderers

For arithmetic IR statements detected in `_collect_add_statements()` and related
collectors, the engine renders them **deterministically** rather than asking the LLM:

- `_render_add_statement()` — BigDecimal and Integer ADD with null guards
- `_render_multiply_statement()` — BigDecimal MULTIPLY with null guards
- `_render_divide_statement()` — BigDecimal DIVIDE with configurable scale and
  `RoundingMode.HALF_UP` (ROUNDED) or `RoundingMode.HALF_EVEN` (no ROUNDED)

Scale is derived from the target field's PIC clause via `_get_decimal_scale_from_pic()`.
This is the correct treatment for COMP-3 arithmetic fidelity.

---

## 8. Fallback — `_generate_stub_method()`

When the LLM fails on all retries, the fallback is not a silent skeleton return.
`_generate_stub_method()` produces a method that:

1. Logs three `log.warn()` lines (method name, COBOL paragraph, statement types)
2. Contains `// TODO` comments summarising what the paragraph contained
   (SQL operations, EVALUATE statements, COMPUTE statements)
3. Throws `UnsupportedOperationException` so the failure is never silent

```java
public void processCustomerRead(BankcicsProgramContext ctx) {
    log.warn("Stub method processCustomerRead called - LLM generation failed");
    log.warn("COBOL paragraph: PROCESS-CUSTOMER-READ");
    log.warn("Statement types: EXEC_CICS, IF, MOVE");

    // TODO: Implement SQL operations (CONNECT, SELECT, INSERT, etc.)

    // Temporary implementation - remove when actual logic is added
    throw new UnsupportedOperationException(
        "processCustomerRead not yet implemented - LLM generation failed for PROCESS-CUSTOMER-READ"
    );
}
```

This satisfies **Stop-Ship criterion #2**: stub TODO markers are detectable by the
`BatchConversionOrchestrator`'s stop-ship scan and will trigger `STOP_SHIP` status.

---

## 9. `CobolStopRunException` — STOP RUN Contract

### 9.1 Semantics

In COBOL, `STOP RUN` terminates the **entire program** and returns control to the
operating system or the calling batch environment. It is fundamentally different from
a method `return` in Java. A `return;` in a nested service method only exits that
method and unwinds one stack frame — the `PERFORM` loop or the calling paragraph
continues executing, producing incorrect business logic.

The correct Java equivalent is an **unchecked exception** thrown from the service
method and caught at the program entry point (controller or batch step). This
faithfully propagates termination upward through the entire call stack regardless
of nesting depth, matching COBOL's OS-level halt.

### 9.2 Class Declaration

`CobolStopRunException` is generated in **Phase 2 (Gate A)** as part of the COBOL
file exception hierarchy, alongside `CobolFileException` and its subclasses:

```java
// Package: {base_package}.shared.exception
// Module:  shared-module
// Generated by: ExceptionGenerator (Phase 2, Gate A)

/**
 * Thrown when a COBOL STOP RUN or EXEC CICS RETURN statement is reached.
 *
 * <p>This is an unchecked exception that propagates through the entire call
 * stack, faithfully replicating the program-termination semantics of COBOL's
 * STOP RUN. It must be caught only at the outermost entry point of the
 * converted program (controller or batch step), never inside service methods.
 */
public class CobolStopRunException extends RuntimeException {

    public CobolStopRunException(String message) {
        super(message);
    }

    public CobolStopRunException(String message, Throwable cause) {
        super(message, cause);
    }
}
```

### 9.3 Throw Site (Gate B LLM Output)

The LLM must generate exactly this pattern wherever STOP RUN appears in the IR:

```java
// COBOL: STOP RUN
throw new CobolStopRunException("STOP RUN in VALIDATE-CUSTOMER-RTN");

// COBOL: EXEC CICS RETURN END-EXEC (inside a service method)
throw new CobolStopRunException("EXEC CICS RETURN in SEND-RESPONSE-RTN");
```

The paragraph name must be included in the message for log traceability. The LLM
receives the current `{paragraph_name}` in its context, so it has this information
without guessing.

### 9.4 Catch Site (Entry-Point Controller)

The exception is caught once, at the entry point generated by Phase 7 (Gate A).
For a CICS online program this is `CicsTransactionController`; for a batch program
it is the Spring Batch `Tasklet` or `JclBatchRunner`:

```java
// CicsTransactionController — generated by ConfigGenerator (Phase 7)
public void executeTRXN(BankcicsProgramContext ctx) {
    try {
        bankcicsService.mainRtn(ctx);
    } catch (CobolStopRunException e) {
        logger.info("Program terminated normally via STOP RUN: {}", e.getMessage());
        // Normal program end — do not rethrow; transaction closes cleanly
    }
}

// Spring Batch Tasklet — generated by ConfigGenerator (Phase 7)
@Override
public RepeatStatus execute(StepContribution contribution, ChunkContext chunkContext) {
    try {
        payrollService.mainRtn(ctx);
    } catch (CobolStopRunException e) {
        logger.info("Batch step terminated via STOP RUN: {}", e.getMessage());
        contribution.setExitStatus(ExitStatus.COMPLETED);
        return RepeatStatus.FINISHED;
    }
    return RepeatStatus.FINISHED;
}
```

### 9.5 What Must NOT Happen

| Anti-pattern | Why it is wrong |
|---|---|
| `return;` for STOP RUN in a nested method | Exits only that method; PERFORM loop continues — logic is broken |
| `System.exit(0)` | Kills the entire JVM; terminates the Spring container and all other concurrent programs |
| `ctx.setHaltFlag("Y")` with a guard check | Every subsequent method must check the flag — missed checks silently skip logic; fragile |
| Swallowing the exception at service level | Prevents the controller from knowing the program ended — transaction may commit partial work |

### 9.6 Gate B.8 Enforcement

Gate B.8 sanitizer #6 (to be added) scans for the pattern `STOP RUN` appearing in
IR statements and verifies the corresponding generated code contains
`CobolStopRunException`, not `return;`. If `return;` is found for a STOP RUN
statement, the sanitizer replaces it:

```python
# Gate B.8 sanitizer addition — CobolStopRunException enforcer
STOP_RUN_RETURN_PATTERN = re.compile(
    r'//\s*STOP\s+RUN.*\n\s*return\s*;',
    re.IGNORECASE
)

def _enforce_stop_run_exception(code: str) -> str:
    def replace_return(match: re.Match) -> str:
        comment = match.group(0).split('\n')[0]   # keep the comment
        para = _extract_paragraph_from_comment(comment)
        return f'{comment}\n    throw new CobolStopRunException("STOP RUN in {para}");'
    return STOP_RUN_RETURN_PATTERN.sub(replace_return, code)
```

### 9.7 Impact on §19 — What Gate B Does NOT Handle

`CobolStopRunException` is generated in Phase 2 (Gate A) by `ExceptionGenerator`.
Gate B only emits the `throw` site. Catch-site generation at the controller and
batch step level is a Gate A (Phase 7) responsibility. Gate B has no dependency on
Phase 7 completing — the `throw` compiles against the shared-module exception class
generated in Phase 2.

---

## 10. Self-Learning Integration (Gate B.1 Skip)

Before calling Gate B.1, `generate_services()` queries the Self-Learning System:

```python
if self.learning_system is not None:
    adaptation = self.learning_system.convert_with_learning(ir_data)
    if adaptation.java_code and adaptation.confidence >= 0.6:
        service_code = adaptation.java_code
        _used_learned_pattern = True
        # B.1 LLM call is entirely skipped
```

This is **CP-23 Correctness Property**: patterns with `combined_score < 0.6` are never
used. The threshold ensures the pattern is both similar enough (similarity) and
reliable enough (confidence) before bypassing the LLM.

After a successful B.1 LLM generation (not pattern reuse), the result is captured
for future training:

```python
self.learning_system.capture_conversion(
    cobol_ast=ir_data,
    ir_structure=ir_data,
    java_code=service_code,
    method="llm",
    program_name=program_name,
)
```

Patterns progress through CANDIDATE → VALIDATED → ACTIVE lifecycle and require
≥3 distinct source programs before activation (prevents single-program overfitting).

---

## 11. Two-Phase Generation — Deprecated

**Status: DEPRECATED. Do not enable. `enable_two_phase` MUST be `false` in
`generation_config.yaml`.**

### 11.1 Why It Was Built

`TwoPhaseGenerator` was introduced before Gate B.2 (Reviewer Agent) existed. Its
purpose was to give the LLM a self-correction loop: generate a method, validate it
against `GroundTruthRegistry` + `TypeContract`, then ask the LLM to fix any issues
found — up to `max_iterations=3` correction cycles per paragraph.

### 11.2 Why It Is Now Harmful

With Gate B.2 (Reviewer Agent) also running up to 3 correction loops at the whole-class
level, the combined system creates a worst-case LLM call explosion per paragraph:

```
Worst-case call budget per paragraph (before deprecation):
  B.1 Two-Phase:     1 generation + 3 correction iterations = 4 LLM calls
  B.1 Standard:      1 generation + max_retries (e.g. 2) = 3 LLM calls (fallback)
  B.2 Reviewer:      up to 3 correction iterations = 3 LLM calls
  ──────────────────────────────────────────────────────────────────────
  Worst case total:  4 + 3 = 7 LLM calls for ONE paragraph

For a 50-paragraph program: 7 × 50 = 350 LLM calls
At $0.003/call: $1.05 per program — 3× over the $0.30–$0.40 target
```

Beyond cost, running two independent correction loops on the same output creates
conflicting correction signals: Two-Phase corrects for `GroundTruthRegistry` rules,
then B.2 may undo those corrections to satisfy intent-validation rules. The two
agents have no shared state and cannot reason about each other's changes.

### 11.3 The Correct Single-Loop Architecture

B.1 is a **strict single generation pass**. It may retry only for infrastructure
failures (LLM API timeout or empty response) — not for semantic correctness.

```python
# CORRECT: B.1 retries only on API failure
for attempt in range(max_api_retries):         # max_api_retries = 3 (backoff)
    try:
        response = self.llm.generate(prompt, ...)
        if response and response.strip():
            break                              # success — exit retry loop
    except LLMProviderError:
        if attempt == max_api_retries - 1:
            return self._generate_stub_method(...)
        time.sleep(backoff[attempt])

# WRONG: retrying for validation failure (now handled by B.2)
# for attempt in range(self.max_retries):
#     ...validate...
#     if not valid: continue retry
```

All semantic correction (intent correctness, type correctness, missing patterns)
is the **exclusive responsibility of Gate B.2 (Reviewer Agent)**. This gives B.2
a clean, unmodified first draft to evaluate, and a single correction signal the
developer can reason about.

### 11.4 Deterministic Validation Preserved

Removing the Two-Phase LLM self-correction loop does **not** remove the
`GroundTruthRegistry` validation. That validation runs deterministically inside
`_post_process_llm_code()` via `_validate_with_ground_truth()` — it applies fixes
without any additional LLM call. This is unaffected by the deprecation.

### 11.5 Migration

| Config key | Required value |
|---|---|
| `architecture.enable_two_phase_generation` | `false` |

The `TwoPhaseGenerator` class and `_generate_with_two_phase()` method in
`ServiceGenerator` are retained in the codebase but unreachable when
`enable_two_phase = false`. They should be removed in a future cleanup sprint.

---

## 12. Gate B.2 — Reviewer Agent

Reviewer Agent runs at the **whole service class level** (after all methods are
assembled via `service.java.j2`), not per-paragraph. This is important because it
can detect cross-method issues.

```python
def _run_reviewer_agent_on_service(self, package, class_name, java_code, ir_data,
                                    program_name, blueprint_entities):
    result = self.reviewer_agent.validate_method_with_correction(
        file_path=f"{package.replace('.', '/')}/{class_name}.java",
        java_code=java_code,
        ir_program=ir_data,
        blueprint={"entities": blueprint_entities, "program_name": program_name},
        variable_registry=self.service_gen._build_variable_mapping(ir_data)
    )
    return result.get('corrected_method_body', java_code)
```

The Reviewer Agent is a **multi-agent system** in `core/reviewer_agent_integration.py`
that validates:
- Intent correctness (does the Java logic match the COBOL business intent?)
- Compilation correctness (are method signatures, types, and imports valid?)

It runs up to **3 correction loops**. If max loops exceeded, it logs a warning and
continues — it never halts the pipeline.

---

## 13. Gate B.3 — Regex Sanitization

Two sanitizers run in a single `try/except` block (optional layer — silent fail):

**`_apply_method_naming_enforcement(service_code, ir_data)`**
Enforces consistent method naming across the generated class. The `MethodNamingEnforcer`
detects cases where PERFORM targets and generated method names don't align and patches
the call sites.

**`_apply_alter_handling(service_code, ir_data, program_name)`**
The `AlterStatementHandler` processes COBOL ALTER statements, which dynamically change
which paragraph a PERFORM target jumps to. These have no direct Java equivalent; the
handler inserts conditional dispatching logic or TODO markers as appropriate.

---

## 14. Gate B.7 — CobolMath Arity Fix

`apply_cobolmath_arity_fixes(service_code)` scans the entire service class for
calls to `CobolMath` methods and verifies each has exactly 2 arguments using
balanced-parenthesis counting.

```python
COBOLMATH_METHODS = {
    'CobolMath.add': 2,        'CobolMath.subtract': 2,
    'CobolMath.multiply': 2,   'CobolMath.divide': 2,
    'CobolMath.addRounded': 2, 'CobolMath.divideRounded': 2,
}
```

**B.7 never modifies code.** When an arity mismatch is found, it logs:
```
[Gate B.7] CobolMath.add arity mismatch in BankcicsService.processLoan:
  expected 2 args, found 3 — flagged for B.8
```

B.8's guaranteed sanitizers are then expected to fix the flagged calls. This is
CP-3's enforcement of the ordered sub-gate contract.

---

## 15. Gate B.8 — Guaranteed Validation

`gate_b8.validate_and_fix(code)` runs 5 critical sanitizers that **always execute**,
regardless of what happened in B.1–B.7. These are Defense-in-Depth Layer 4.

The 5 sanitizers (referenced by the HLD but implemented in
`core/guaranteed_post_llm_validation.py`):

1. **BigDecimal constructor sanitizer** — prevents `new BigDecimal(someIntVariable)`
   where `someIntVariable` is not a String; converts to `BigDecimal.valueOf()`
2. **Duplicate block remover** — removes duplicate method bodies the LLM sometimes
   generates when retrying
3. **CobolMath arity fixer** — actually modifies (unlike B.7 which only flags)
   arity errors found by B.7's scan
4. **Undeclared variable fixer** — detects variables used but not declared in scope
5. **StringBuilder error fixer** — fixes `append()` chain errors common in LLM
   string concatenation output

B.8 runs in `ServiceGenerator._apply_gate_b8()` (per method during B.1) AND
in `ConversionEngine.generate_services()` (per service class after B.1 completes).
The double application ensures coverage at both the method level and the assembled
class level.

---

## 16. Service Class Assembly — `service.java.j2`

After all methods are generated, the Jinja2 template assembles the service class.
The template context is built in `generate_service()`:

```python
context = {
    'package': package,
    'base_package': base_package,            # From generation_config.yaml
    'class_name': class_name,               # {PascalCase}Service
    'program_name': program_name,
    'purpose': purpose,                      # From program_summary
    'overview': overview,
    'use_lombok': config['generation']['use_lombok'],
    'repositories': repo_list,              # Name + variable + methods + package
    'entities': entity_list,               # Name + package
    'cursor_dtos': self._cursor_dtos,
    'generated_methods': generated_methods, # All LLM-generated method strings
    'has_business_logic': len(generated_methods) > 0,
    'main_method_name': main_method['name'] if main_method else None,
    'has_sql_statements': self._has_sql_statements(ir_data),
    'service_dependencies': service_dep_list,
}
```

The template generates:
- `package` declaration
- All required `import` statements (derived from `entities` and `repositories`)
- `@Service` annotation
- Class declaration with `private final` repository and service dependency fields
- Constructor with `@Autowired` injection of all repositories and services
- `private static final Logger logger` declaration
- All `generated_methods` concatenated
- Optional `@Transactional` annotation on CICS-flagged methods
  (from `cics_metadata.transactional_paragraphs`)

---

## 17. Prompt Quality Issues — Current State and Improvements

Based on code review, the following issues exist in the current prompt implementation
that reduce Gate B compilation success rate.

### 17.1 Issue: Blueprint Context Not Scoped to Current Paragraph

**Current state:** `context['blueprint_cics_intent']` sends the entire `cics_metadata`
dict to the prompt builder. For large programs with many CICS operations, this is
noisy. The LLM may use a repository from a different paragraph's CICS operation.

**Fix:** Scope `paragraph_cics_details` to the current paragraph before injecting:
```python
para_cics = (
    self._blueprint
    .get("cics_metadata", {})
    .get("paragraph_cics_details", {})
    .get(paragraph_name, {})
)
context['paragraph_cics_intent'] = para_cics   # scoped, not full metadata
```

### 17.2 Issue: `consolidation_map` Not Explained to LLM

**Current state:** `context['consolidation_map']` is passed but the prompt may not
explain its semantics. If the LLM doesn't understand that
`{"AccountTypeRecord": "BankcicsWorkingStorage"}` means "do not use AccountTypeRecord,
use BankcicsWorkingStorage instead", it will generate `accountTypeRecord` field
accesses that fail to compile.

**Fix:** In the prompt builder, render the consolidation map with explicit instruction:
```
CONSOLIDATION MAP — use the right-hand class name, never the left-hand:
  AccountTypeRecord has been merged into → BankcicsWorkingStorage
  BalanceRecord has been merged into     → BankcicsWorkingStorage
  (All access to these merged fields goes via ctx.getBankcicsWorkingStorage()...)
```

### 17.3 Issue: PERFORM Stubs Not Always Resolved

**Current state:** `_fix_perform_todos()` handles some `// TODO: PERFORM` patterns
but regex coverage may miss variations. This causes compilation errors where method
calls are left as comments.

**Fix:** Add to the system prompt:
```
When you see PERFORM PARA-NAME in the IR, always generate:
  paraName(ctx);
Never generate a TODO comment for PERFORM — always generate the method call.
```

### 17.4 Issue: `ctx.isStop()` / `ctx.isContinue()` LLM Hallucinations

**Current state:** `_post_process_llm_code()` fixes these via regex. The LLM
consistently hallucinates these non-existent ProgramContext methods.

**Fix:** Add to the system prompt:
```
ProgramContext has NO isStop(), isContinue(), or similar flag-check methods.
To check a WS-CONTINUE-FLAG field:
  "Y".equalsIgnoreCase(ctx.getWsContinueFlag())  ← correct
  ctx.isContinue()                                 ← WRONG, does not exist
```

### 17.5 Issue: STOP RUN Translated as `return;`

**Current state:** B.8 has no sanitizer that specifically detects a `return;`
statement immediately following a `// STOP RUN` comment. The system prompt Rule 7
(before this fix) permitted `return;` for STOP RUN, so the LLM was never corrected.

**Fix:** Rule 7 now explicitly forbids `return;` for STOP RUN (see §6.1). B.8
sanitizer #6 provides a backstop — it scans for the pattern of a `// STOP RUN`
comment followed by `return;` and replaces it with the correct
`throw new CobolStopRunException(...)`. See §9.6 for the sanitizer implementation.

---

## 18. Correctness Properties for Gate B

| ID | Property | Verification |
|---|---|---|
| CP-3 | Sub-gate order B.1→B.2→B.3→B.7→B.8 strictly maintained | Sequential code in `generate_services()` |
| CP-23 | Self-learning patterns with `combined_score < 0.6` not used | `if adaptation.confidence >= 0.6` guard |
| P-B1 | Every non-stub method has a valid return statement for its return type | B.8 sanitizer #3 |
| P-B2 | No raw `+`, `-`, `*`, `/` on BigDecimal fields | B.7 flags, B.8 fixes |
| P-B3 | All PERFORM calls reference methods that exist in the service | `_fix_perform_todos()` + pruned `perform_targets` context |
| P-B4 | Stub methods throw `UnsupportedOperationException` (never silent) | `_generate_stub_method()` contract |
| P-B5 | CICS operations use the `repository_field` from `cics_intent` | Blueprint context in prompt + B.8 |
| P-B6 | All field access via `ctx.getXxx()` / `ctx.setXxx()` | System prompt Rule 1 + post-processing |
| P-B7 | STOP RUN produces `throw new CobolStopRunException(...)`, never `return;` | System prompt Rule 7 + B.8 sanitizer #6 |

---

## 19. What Gate B Does NOT Handle

These remain explicitly out of Gate B scope:

| Concern | Handled By |
|---|---|
| Import resolution after type changes | Gate C `structural_fixers.py` |
| Compilation error healing | Gate D `gate_d_integration.py` |
| Blueprint architecture design | `BlueprintPlanner` (Phase 4.5 / Gate A.5) |
| JPA Entity class generation | `entity_generator.py` (Phase 4 / Gate A) |
| Repository interface generation | `repository_generator.py` (Phase 6 / Gate A) |
| Spring Batch job wiring | `config_generator.py` (Phase 7 / Gate A) |
| COBOL type detection (PIC→Java) | `EnhancedVariableRegistry` (Phase 0) |
| CICS service class generation | `_generate_cics_service_for_program()` (separate path, post–Gate B) |
| JCL-to-Spring Batch conversion | `JclDialectPlugin` (final wave only) |
| Shared copybook DTO generation | `generate_shared_copybook_dtos()` (Phase 3 / Gate A) |
