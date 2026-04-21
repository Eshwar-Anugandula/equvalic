# Deep Agent Deployment Analysis
## COBOL-to-Java Conversion Engine

**Based on:** HLD v2.0 / LLD v3.0  
**Quality Targets:** Functional accuracy >90% · Idiomatic accuracy >90% · Readability  
**Date:** March 2026  
**Revision:** v1.1 — Scale and performance analysis added (§9); per-agent scale
provisions added (§4.5, §6.6, §7.6, §8.5); deployment decision table updated (§10.1)  
**Revision:** v1.2 — Three architectural refinements integrated: AST-first
requirement for Idiomatic Agent (§6.3, §6.4, §6.6); Cross-Program API Contract
Safety for Consistency Agent (§8.3 Phase 5 rewritten, §8.6 new); `query_variable_registry`
tool added to Gate D Agent (§5.3, §5.4)

---

## 1. The Three Targets Require Different Things From the Architecture

Before identifying where to deploy agents, it is important to understand that the
three quality targets have almost entirely different failure modes, and the current
architecture serves them very unevenly.

### 1.1 What the Current Architecture Already Serves Well

Every one of the seven defense-in-depth layers in the HLD targets a single outcome:
**code that compiles**. The 7-pass Gate C structural repair, the 4-phase Gate D
governor, the 18+ specialized healers in `PostCompilationHealingModule`, the 5
guaranteed B.8 sanitizers — all of it is oriented toward compilation success.

This is not wrong. Compilation is a necessary precondition for everything else.
But it means the architecture has made a large investment in one dimension of
functional accuracy (structural correctness) while making almost no investment in
the other two targets.

| Target | Current Investment | Gap |
|---|---|---|
| Functional accuracy — code compiles | **7 layers, 18+ healers, 20-iteration Gate C** | Low — architecture is well-equipped here |
| Functional accuracy — code does what COBOL did | B.1 LLM + FIELD_TYPES instruction + blueprint context | High — no agent verifies semantic correctness against the COBOL source |
| Idiomatic accuracy — code looks like Spring Boot Java 17 | **Zero dedicated layers** | Critical — nothing in the architecture asks "is this idiomatic?" |
| Readability — a Java developer can understand it | `program_summary.json` exists but does not flow into code | High — business intent is captured but not rendered into Javadocs or comments |

### 1.2 The Critical Insight

The architecture currently produces code on a spectrum from "compiles but is ugly
and hard to maintain" to "compiles and is semantically wrong in non-obvious ways."
Reaching >90% on all three targets requires three different agents targeting three
different failure modes:

```
Functional accuracy (semantic)  ←  Gate B Deep Agent + Gate D Deep Agent
Idiomatic accuracy              ←  Idiomatic Refactoring Agent  [NEW — MISSING]
Readability                     ←  Business Rule Documentation Agent  [NEW — MISSING]
```

The Gate B and Gate D agents close the functional accuracy gap by introducing
real compiler feedback into the generation and healing loops. The two new agents
address the architectural blind spots — idiomatic quality and readability — that
the current design does not touch at all.

---

## 2. Current Architecture Ceiling — Where It Maxes Out Today

### 2.1 Functional Accuracy Ceiling

The LLM in B.1 generates each COBOL paragraph independently as a Java method.
After generation, the code goes through `_post_process_llm_code()` (14-step fixer),
then B.8 (5 sanitizers), then the static Reviewer Agent in B.2 (3 correction loops),
then Gate C (7 passes, 20 iterations), then Gate D (4-phase governor, 18+ healers).

This is a deep repair pipeline — but every layer in it is operating on the
**output of B.1 generation**. None of them can go back and regenerate a method
from scratch with better context. When Gate D identifies that `processCustomerRead`
is semantically wrong — returning before a CICS WRITE that COBOL required — it can
patch the symptom (add the missing write) but it does not have access to the COBOL
IR to verify the fix is semantically complete.

**Current ceiling: ~85–90% functional accuracy.** The HLD claims 99–100% overall
at Gate D, but that measures *compilation success*, not semantic correctness.
A program that compiles but processes a negative balance as a credit instead of an
error is a compilation success and a functional failure.

### 2.2 Idiomatic Accuracy Ceiling — The Architecture's Blind Spot

The system prompt rules in Gate B ensure the LLM uses:
- `ctx.getXxx()` / `ctx.setXxx()` for all field access (Rule 1)
- `CobolMath.add()` for all BigDecimal arithmetic (Rule 3)
- Method calls for PERFORM (Rule 5)
- `CobolStopRunException` for STOP RUN (Rule 7)

These rules are necessary for compilation correctness, but they actively prevent
idiomatic Java. Consider:

**What the LLM generates (correct but not idiomatic):**
```java
public void processPayment(PayrollProgramContext ctx) {
    ctx.setWsNetPay(CobolMath.subtract(ctx.getWsGrossPay(), ctx.getWsTaxAmount()));
    ctx.setWsNetPay(CobolMath.subtract(ctx.getWsNetPay(), ctx.getWsDeductions()));
    if ("Y".equalsIgnoreCase(ctx.getWsErrorFlag())) {
        ctx.setWsNetPay(BigDecimal.ZERO);
    }
}
```

**What idiomatic Spring Boot Java 17 looks like:**
```java
public void processPayment(PayrollProgramContext ctx) {
    BigDecimal netPay = ctx.getWsGrossPay()
        .subtract(ctx.getWsTaxAmount())
        .subtract(ctx.getWsDeductions());

    if (netPay.compareTo(BigDecimal.ZERO) < 0) {
        logger.warn("Negative net pay calculated — clamping to zero");
        netPay = BigDecimal.ZERO;
    }
    ctx.setWsNetPay(netPay);
}
```

The difference is not cosmetic. CobolMath wraps every arithmetic operation in a
utility call. BigDecimal has a native fluent API. Java developers reading CobolMath
code cannot pattern-match on familiar idioms. EVALUATE-to-if/else chains, flag-based
state management, and absence of Java 17 switch expressions all compound the problem.

**Current ceiling: ~50–60% idiomatic accuracy.** The code is correct in structure
but reads like COBOL translated word-for-word, not Java written by a Java developer.

### 2.3 Readability Ceiling

The `program_summary.json` artifact contains human-readable business rule descriptions
for every program, and `IR.json` contains paragraph-level intent. This is valuable
information — but it currently flows only into the service class-level Javadoc
rendered by `service.java.j2`. It does not flow into:
- Method-level Javadoc explaining what business rule the method implements
- Inline comments on non-obvious conditions
- Naming improvements where COBOL paragraph names translate poorly

A Java developer looking at the generated service class sees:
- `processCustomerRead()`, `validateCustomerRtn()`, `sendResponseRtn()` — decipherable
  but cryptic without context
- No comment explaining that `WS-ERROR-FLAG` is a yes/no sentinel from the original
  COBOL data division
- No explanation that `PROCESS-CUSTOMER-READ` implements "retrieve customer account
  and validate credit standing before authorising transaction" (which is in
  `program_summary.json` but not in the code)
- Complex EVALUATE chains rendered as nested if/else with no explanation of the
  decision logic

**Current ceiling: ~60–65% readability.** The code is organized correctly but opaque
to any developer who does not already know the business domain.

---

## 3. Deep Agent Deployment Map

Five deployment points are identified. Two (Gate B, Gate D) address functional
accuracy. Two (Idiomatic Refactoring, Business Rule Documentation) address the
architectural blind spots. One (Cross-Program Consistency) addresses a wave-level
quality problem that individual agents cannot see.

**All five agents are tiered by program complexity.** Not every program runs every
agent at full depth. Simple programs (cyclomatic complexity < 5, < 20 paragraphs)
run a lightweight path; complex programs (> 15 complexity, > 100 paragraphs) run
the full path. This is computable from the IR before generation begins — see §9.2
for the full tiering specification.

```
Program enters Phase 5:
  │
  ├─ Complexity tier determined from IR (SIMPLE / STANDARD / COMPLEX)
  │
  ├─ Self-learning score >= 0.6?
  │    YES → use pattern, skip B.1 AND Gate B Deep Agent entirely
  │    NO  → continue with tier-appropriate agent depth
  │
Phase 4.5  Blueprint Planning     → [Agent 4] Business Rule Documentation Agent
                                     Async, non-blocking, batched single LLM call
                                     Enriches blueprint with method Javadoc plans
                                     and naming recommendations before B.1 runs
                ↓
Phase 5    Gate B
  B.1       Single-pass LLM generation (unchanged)
  B.2       [Agent 1] Gate B Deep Agent    ← already designed (Gate_B design doc)
                       Compiler-feedback loop: javac → classify → correct → recompile
                       MAX_ITERATIONS: SIMPLE=1, STANDARD=3, COMPLEX=3+extended timeout
                       Incremental compile on iterations 2+ (single file, not full module)
                       Method-level caching on large files (>200 methods)
  B.3       Regex sanitization (unchanged)
  B.7       CobolMath arity fix (unchanged)
  B.8       Guaranteed validation (unchanged)
                ↓
           [Agent 3] Idiomatic Refactoring Agent  ← NEW GATE (Phase 5.5)
                       Runs after Gate B exits clean
                       Transformations: SIMPLE=T4+T3 only, STANDARD/COMPLEX=all 7
                       Applied in 20-method chunks on files >200 methods
                       Zero LLM cost — deterministic AST rewrites + compile verify
                ↓
Phase 8    Gate C — 7-pass structural repair (unchanged, lighter load)
                ↓
Phase 9    Gate D
           [Agent 2] Gate D Deep Agent    ← replaces 4-phase governor
                       Tool-equipped: compile, read, write, rollback
                       True plan→act→observe loop
                       Receives smaller, harder error set after Gate B Deep Agent
                ↓
POST-WAVE  [Agent 5] Cross-Program Consistency Agent  ← NEW
                       Runs on sub-wave cohorts (shared entities/copybooks)
                       NEVER on full 5000-program wave
                       Flags naming inconsistencies, shared pattern opportunities
```

---

## 4. Agent 1 — Gate B Deep Agent (Phase 5, B.2)

**Target:** Functional accuracy (structural correctness at generation time)  
**Replaces:** Static Reviewer Agent (`reviewer_agent/`)  
**Already designed:** See `Gate_B_Prompt_Template_Design_v2.md` §12

### 4.1 What It Does

After B.1 assembles the complete service class via `service.java.j2`, the agent
runs a real `javac` compile against Phase 2–4 classes and stub repository
interfaces. It uses the exact compiler error messages — not LLM guesses about
what might be wrong — to form targeted correction prompts, one per failing method.

The same-error-twice circuit breaker stubs methods that cannot be fixed in
`MAX_ITERATIONS` (default 3), ensuring the pipeline never loops forever.

### 4.2 Why This Matters for Functional Accuracy

The static Reviewer Agent in `reviewer_agent/` validates:
- Intent correctness (LLM judgment — no compiler)
- Compilation correctness (static analysis — no compiler)
- Import validation (static analysis — no compiler)
- Registry validation (type lookup — no compiler)

None of these actually invoke `javac`. The agent knows the code *looks* like it
should compile. The Gate B Deep Agent *knows* it compiles, because it just ran
`javac`. This is not an incremental improvement — it is a categorical shift in
what "B.2 passed" means.

### 4.3 Contribution to Each Target

| Target | Contribution |
|---|---|
| Functional accuracy | Ensures every method that exits Gate B either compiles cleanly or throws `UnsupportedOperationException`. Type errors and wrong getter names are resolved before Gate C. |
| Idiomatic accuracy | Neutral — the agent fixes compilation errors, not idiomatic issues. CobolMath stays. EVALUATE chains stay. |
| Readability | Neutral — compilation errors and readability are orthogonal. |

### 4.4 Impact on Gate C and Gate D

Gate C's 7-pass structural repair pipeline was built partly to fix errors Gate B
routinely introduces. After the deep agent, passes 0–0d (AST garbage removal, bare
semicolons, brace closure, block comment closure) become rare edge cases. Gate D's
error load also decreases: it receives semantic failures, not LLM type mistakes.
Both downstream gates become cheaper and faster.

### 4.5 Scale Provisions

**Incremental compilation on iterations 2+.** The first compile of a service class
compiles the full file against Phase 2–4 classes. On correction iterations 2 and 3,
only the patched file needs recompilation — the unchanged Phase 2–4 classes are
already compiled. This drops per-iteration compile time from ~300ms (full module)
to ~50ms (single file) on repositories with large shared-module class hierarchies.

```python
# Iteration 1: full compile
javac -classpath <phase2-4>:<stubs> <full_service_file>

# Iterations 2+: single-file incremental
javac -classpath <phase2-4>:<stubs>:<already_compiled_classes> \
      <single_changed_service_file>
```

**Method-level compile caching for large programs (>200 methods).** After a method
passes `javac` in one iteration, it is marked clean and excluded from subsequent
compile cycles. Only methods that were patched in the current iteration are
recompiled. This prevents a 500-method service class from triggering a full
recompile every iteration when only 3 methods need correction.

```python
@dataclass
class MethodCompileCache:
    clean_methods: Set[str]        # methods that have passed javac — never recompiled
    patched_this_iteration: Set[str]  # only these are recompiled next cycle

def _incremental_compile(
    self,
    changed_methods: List[str],
    source: str,
    cache: MethodCompileCache,
) -> CompileResult:
    # Write only changed methods to temp file
    # Compile against cached .class of clean methods
    # Update cache on success
```

**Tiered MAX_ITERATIONS by complexity:**

| Complexity Tier | Paragraphs | MAX_ITERATIONS | Compile Timeout |
|---|---|---|---|
| SIMPLE | < 20 | 1 (compile check only, no correction) | 5 000 ms |
| STANDARD | 20–100 | 3 (full correction loop) | 10 000 ms |
| COMPLEX | > 100 | 3 + extended timeout | 20 000 ms |

SIMPLE programs receive a single compile check with no correction loop. If they
fail, the failing methods are immediately stubbed. This is safe because SIMPLE
programs have low B.1 error rates — the single-pass LLM almost always produces
clean code for simple COBOL logic.

---

## 5. Agent 2 — Gate D Deep Agent (Phase 9)

**Target:** Functional accuracy (semantic correctness — code does what COBOL did)  
**Replaces:** 4-phase LLM Governor + `PostCompilationHealingModule` orchestration  
**New source files:** `core/gate_d_agent.py`, `core/gate_d_agent_tools.py`

### 5.1 What It Does

The current Gate D is a 4-phase budget system: DETERMINISTIC_ONLY → SELECTIVE_LLM
→ FINAL_REFACTORING → MANUAL_REVIEW. It is a scaffolding system that approximates
what an agent loop handles naturally. The deep agent replaces it with:

```
Gate D Deep Agent loop:

  OBSERVE:  Run mvn compile -pl <module> --no-transfer-progress
            Parse structured error list with file + line + type
            Read the failing file for context

  PLAN:     Classify error
            Cross-reference against IR ground truth for the failing program
            Identify if the fix requires: (a) mechanical patch, (b) logic re-generation

  ACT:      (a) Mechanical: apply deterministic fix from PostCompilationHealingModule
            (b) Logic: extract failing method → read original COBOL paragraph from IR
                       → re-generate with targeted prompt including exact error + IR ground truth
            Write patched file

  OBSERVE:  Re-compile module
  → If clean: commit fix, move to next error file
  → If same error appears twice: call PostCompilationHealingModule._create_stub_class()
                                  flag MANUAL_REVIEW, continue to next error
  → Repeat until budget (max_iterations) exhausted
```

### 5.2 Why the Current Governor Is Not Enough

The 4-phase budget was designed for a world where Gate D receives many errors. Each
phase restricts LLM use differently. But the logic is entirely about *when* to call
the LLM, not *what* to tell it. The governor does not:
- Re-read the COBOL IR source when deciding how to fix a semantic error
- Know that a method was generated from a specific COBOL paragraph it can retrieve
- Roll back a file if a fix introduces a new error (it only aborts if the *same* fix
  is applied twice — a much weaker guarantee)

The deep agent can do all of these things because it has tools.

### 5.3 Tool Set

```python
class GateDAgentTools:

    def compile_module(self, module_path: Path) -> CompileResult:
        # Run: mvn compile -pl <module> --no-transfer-progress -DskipTests
        # Returns structured error list with file, line, type, message

    def read_java_file(self, path: Path) -> str:
        # Read current file content

    def write_java_file(self, path: Path, content: str) -> None:
        # Write patched content atomically (write to temp, rename)

    def rollback_file(self, path: Path) -> None:
        # Restore file to its state at the start of this agent iteration
        # (snapshot taken at the start of each compile cycle)

    def read_ir_for_method(self, program_name: str, method_name: str) -> dict:
        # Retrieve the original COBOL IR paragraph for a method
        # Maps method_name → paragraph_name via blueprint
        # Returns IR paragraph dict with statements

    def query_variable_registry(self, field_name: str) -> Optional[FieldDef]:
        # Query EnhancedVariableRegistry for the authoritative Java type of a
        # COBOL field name.
        #
        # When the agent regenerates a method from COBOL IR, the LLM must not
        # hallucinate Java types for fields it encounters in the IR statements.
        # This tool gives it the same FIELD_TYPES authority that B.1 used during
        # original generation — the same EnhancedVariableRegistry instance that
        # was constructed from IR.json in generator.__init__().
        #
        # Returns: FieldDef(java_name, java_type, cobol_pic, is_numeric, precision)
        # Returns None if field_name is not in the registry (unknown field —
        # agent should preserve the existing type rather than guessing)
        #
        # Usage in correction prompt:
        #   field_def = tools.query_variable_registry("WS-ACCOUNT-BALANCE")
        #   if field_def:
        #       prompt += f"\nFIELD TYPE AUTHORITY: {field_def.java_name} is {field_def.java_type}"

    def apply_deterministic_healer(
        self, error: CompileError, file_path: Path
    ) -> HealingResult:
        # Delegate to PostCompilationHealingModule specialized healer
        # for mechanical errors (MISSING_IMPORT, DUPLICATE_VARIABLE, etc.)
        # Returns HealingResult with success flag
```

### 5.4 Relationship to PostCompilationHealingModule and EnhancedVariableRegistry

The `PostCompilationHealingModule` (18+ specialized healers) is **retained** as a
tool the Gate D agent uses for deterministic, mechanical fixes. The agent does not
replace it — it orchestrates it. When an error is classified as `MISSING_IMPORT`
or `DUPLICATE_VARIABLE`, the agent calls the appropriate healer directly and moves
on without an LLM call. Only genuinely semantic errors (wrong business logic,
missing CICS operation, wrong transaction boundary) trigger the LLM with COBOL
IR ground truth.

The `query_variable_registry` tool closes a specific type-safety gap in the
LLM-assisted regeneration path. When Gate D decides to regenerate a failing method
from IR ground truth, the LLM receives the raw COBOL IR statements — field names
like `WS-ACCOUNT-BALANCE`, `WS-CUST-ID`, `WS-TX-AMOUNT`. Without type authority,
the LLM will infer Java types from field name heuristics, producing the same
hallucinated types that caused the failure in the first place.

`query_variable_registry` gives the agent a direct lookup into the
`EnhancedVariableRegistry` instance that B.1 used when it originally generated the
method. The agent queries each field that appears in the failing method's IR
statements and injects the authoritative `java_type` into the regeneration prompt
before calling the LLM:

```python
# Inside _build_correction_prompt() for LLM-regeneration path:
ir_paragraph = tools.read_ir_for_method(program_name, method_name)
field_type_lines = []
for stmt in ir_paragraph.get("statements", []):
    for field_ref in _extract_field_references(stmt):
        fd = tools.query_variable_registry(field_ref)
        if fd:
            field_type_lines.append(
                f"  {fd.java_name}: {fd.java_type}  "
                f"(COBOL: {field_ref}, PIC: {fd.cobol_pic})"
            )

if field_type_lines:
    prompt += "\nFIELD TYPE AUTHORITY (do not deviate):\n"
    prompt += "\n".join(field_type_lines)
```

This ensures that a Gate D regeneration respects the same type contracts as the
original B.1 generation — the two ends of the pipeline are anchored to the same
ground truth source.

### 5.5 Contribution to Each Target

| Target | Contribution |
|---|---|
| Functional accuracy | **High** — the agent can re-generate a method from COBOL IR when semantic errors persist, not just patch symptoms. It knows what the COBOL paragraph was supposed to do. |
| Idiomatic accuracy | Low — the agent fixes compilation and semantic errors. Idiomatic quality is orthogonal to its goals. |
| Readability | Low — same reasoning. A semantically correct method is not necessarily a readable one. |

---

## 6. Agent 3 — Idiomatic Refactoring Agent (Phase 5.5 — New Gate)

**Target:** Idiomatic accuracy (>90%) + Readability  
**Position:** After Gate B exits clean, before Gate C  
**New source files:** `core/idiomatic_agent.py`, `core/idiomatic_agent_tools.py`  
**New config section:** `idiomatic_agent:` in `generation_config.yaml`

### 6.1 Why This Agent Does Not Exist Yet — and Why It Must

The current architecture has a structural constraint: all seven defense-in-depth
layers run **before** compilation is verified. None of them can safely refactor
code without risking introducing new compilation errors. Adding idiomatic
transformations to the pre-compilation pass risks breaking the compilation that
B.8 and Gate C are working hard to achieve.

The Gate B Deep Agent changes this. After it exits, the service class is
**verified to compile**. This creates a safe window for a refactoring pass that
can also verify compilation after each change. For the first time in the pipeline,
there is a point where you can ask "is this idiomatic?" and have a compiler to
verify that the idiomatic version still works.

### 6.2 What "Idiomatic" Means in This Context

Seven specific transformations cover the majority of idiomatic gap:

**T1 — CobolMath → BigDecimal fluent API**

CobolMath is correct but not Java. Every Java developer knows BigDecimal's native
API. CobolMath is a custom utility that a Java developer must learn.

```java
// Before (generated by B.1):
ctx.setWsNetPay(CobolMath.subtract(
    CobolMath.subtract(ctx.getWsGrossPay(), ctx.getWsTaxAmount()),
    ctx.getWsDeductions()
));

// After (idiomatic):
BigDecimal netPay = ctx.getWsGrossPay()
    .subtract(ctx.getWsTaxAmount())
    .subtract(ctx.getWsDeductions());
ctx.setWsNetPay(netPay);
```

CobolMath's ROUNDED variants (`CobolMath.divideRounded`) have no direct BigDecimal
equivalent and must be kept. The agent only transforms add/subtract/multiply/divide.

**T2 — EVALUATE → Java 17 switch expressions**

COBOL EVALUATE (a case statement) generates deeply nested if/else chains. Java 17
switch expressions are directly equivalent and far more readable.

```java
// Before:
if ("ACTIVE".equalsIgnoreCase(ctx.getWsStatus())) {
    processActive(ctx);
} else if ("INACTIVE".equalsIgnoreCase(ctx.getWsStatus())) {
    processInactive(ctx);
} else if ("PENDING".equalsIgnoreCase(ctx.getWsStatus())) {
    processPending(ctx);
} else {
    logger.warn("Unknown status code: " + ctx.getWsStatus());
}

// After (Java 17 switch expression):
switch (ctx.getWsStatus().toUpperCase()) {
    case "ACTIVE"   -> processActive(ctx);
    case "INACTIVE" -> processInactive(ctx);
    case "PENDING"  -> processPending(ctx);
    default         -> logger.warn("Unknown status code: {}", ctx.getWsStatus());
}
```

The agent must verify the switch expression is exhaustive (or has a default arm)
before applying this transformation, since Java switch expressions require it.

**T3 — String flag comparisons → boolean extraction**

COBOL uses `"Y"` / `"N"` as boolean flags stored in PIC X(1) fields. The generated
code tests these with `"Y".equalsIgnoreCase(ctx.getWsFlag())` throughout. These
should be extracted to clearly named booleans at the start of the method.

```java
// Before (scattered throughout the method):
if ("Y".equalsIgnoreCase(ctx.getWsErrorFlag())) { ... }
if ("Y".equalsIgnoreCase(ctx.getWsErrorFlag())) { ... }  // repeated

// After:
boolean hasError = "Y".equalsIgnoreCase(ctx.getWsErrorFlag());
if (hasError) { ... }
if (hasError) { ... }
```

**T4 — ctx.get/set chains → local variable extraction**

When a single field is read multiple times, intermediate local variables improve
readability significantly without affecting semantics.

```java
// Before:
if (ctx.getWsAccountBalance().compareTo(ctx.getWsTransactionAmount()) < 0) {
    ctx.setWsResultCode(CobolMath.subtract(ctx.getWsAccountBalance(),
                                            ctx.getWsTransactionAmount()));
}

// After:
BigDecimal balance = ctx.getWsAccountBalance();
BigDecimal amount  = ctx.getWsTransactionAmount();
if (balance.compareTo(amount) < 0) {
    ctx.setWsResultCode(balance.subtract(amount));
}
```

**T5 — Flag-based PERFORM loops → while with clear conditions**

COBOL programs frequently use flag variables to control loop termination.
The generated code inherits this pattern. Java while loops with boolean
expressions are more readable.

```java
// Before:
ctx.setWsEndOfFile("N");
while (!"Y".equalsIgnoreCase(ctx.getWsEndOfFile())) {
    readNextRecord(ctx);
}

// After:
boolean endOfFile = false;
while (!endOfFile) {
    readNextRecord(ctx);
    endOfFile = "Y".equalsIgnoreCase(ctx.getWsEndOfFile());
}
```

**T6 — Optional for nullable repository results**

CICS READ operations already generate `Optional<Entity>` patterns (per the system
prompt). But the generated `.isPresent()` / `.get()` pattern can be improved with
`.ifPresent()`, `.map()`, or `.orElse()` where the logic supports it.

**T7 — @Transactional scope tightening**

The current blueprint flags CICS-touching paragraphs for `@Transactional`. But
a single service class may have both transactional and non-transactional methods.
The agent can verify that `@Transactional` is placed at the method level where
possible, not on the class, to avoid implicit transaction propagation on methods
that don't touch the database.

### 6.3 Agent Architecture

**All structural transformations (T1–T7) operate on tree-sitter ASTs, not
regex.** This is a hard requirement. Regex applied to Java source is dangerously
brittle for the patterns this agent targets — nested `CobolMath` calls
(`CobolMath.add(CobolMath.subtract(a, b), c)`), EVALUATE chains with method
calls in each branch, and method-level `@Transactional` placement all require
understanding the syntactic structure of the code, not just its surface text.
Because the input to this agent is guaranteed to be `javac`-clean (Gate B Deep
Agent exited successfully), the tree-sitter parse will succeed 100% of the time
with no ERROR nodes. This makes AST traversal and mutation completely safe.

The existing `JavaAstService` (tree-sitter, already used by Gate C
`structural_fixers.py` and Gate D's post-healing cleanup) provides the AST
infrastructure. Each transformation implements the `IdiomaticTransformation`
protocol:

```python
class IdiomaticTransformation(Protocol):

    name: str

    def apply(
        self,
        source: str,
        blueprint: dict,
        ast_service: JavaAstService,   # tree-sitter JavaAstService instance
    ) -> str:
        """
        Parse source into an AST, mutate relevant nodes, return updated source.
        Must return the original source unchanged if the transformation does
        not apply (no matching nodes found).
        Must never use regex on the Java source text directly.
        """
```

**T1_CobolMathToBigDecimal — AST implementation:**

```python
class T1_CobolMathToBigDecimal:
    name = "cobol_math_to_bigdecimal"

    # Only these four are safe to replace — divideRounded encodes ROUNDED
    # semantics (HALF_UP/HALF_EVEN) with no clean BigDecimal equivalent.
    REPLACEABLE = {"add", "subtract", "multiply", "divide"}

    def apply(self, source: str, blueprint: dict, ast_service: JavaAstService) -> str:
        tree = ast_service.parse(source)
        # 1. Query all MethodInvocation nodes where the receiver is "CobolMath"
        #    and the method name is in REPLACEABLE
        #    tree-sitter query: (method_invocation
        #      object: (identifier) @obj (#eq? @obj "CobolMath")
        #      name: (identifier) @method)
        # 2. For each match (innermost first — depth-first to handle nesting):
        #    Extract the two argument nodes
        #    Replace the MethodInvocation with:
        #      arg1.{method_name}(arg2)
        #    If arg1 is itself a CobolMath MethodInvocation, the recursive
        #    depth-first traversal has already converted it — it is now a
        #    fluent chain, so the outer call becomes .{method_name}(arg2)
        # 3. Serialize the mutated AST back to source text
        # 4. Return mutated source; if no nodes matched, return original source
        ...
```

**T2_EvaluateToSwitch — AST implementation:**

```python
class T2_EvaluateToSwitch:
    name = "evaluate_to_switch"

    def apply(self, source: str, blueprint: dict, ast_service: JavaAstService) -> str:
        tree = ast_service.parse(source)
        # 1. Query if_statement chains that were generated from COBOL EVALUATE:
        #    Pattern: if (X.equalsIgnoreCase(Y)) { ... }
        #             else if (X.equalsIgnoreCase(Z)) { ... }
        #             [else { ... }]
        #    where X is the same expression in every branch
        # 2. Verify all branches test the same discriminant expression X
        # 3. Verify: has a default branch OR all cases are exhaustive
        #    (no default + non-exhaustive → do not transform, return unchanged)
        # 4. Build Java 17 switch statement:
        #    switch (X.toUpperCase()) {
        #        case "Y" -> branch_body;
        #        ...
        #        default -> default_body;
        #    }
        # 5. Serialize and return
        ...
```

```python
class IdiomaticRefactoringAgent:

    # Ordered by safety — transformations that cannot affect semantics first
    TRANSFORMATION_PIPELINE = [
        T4_LocalVariableExtraction,     # always safe — pure readability
        T3_FlagBooleanExtraction,       # safe — no semantic change
        T1_CobolMathToBigDecimal,       # safe — functionally equivalent (AST, depth-first)
        T5_FlagLoopToWhile,             # safe — semantically equivalent
        T2_EvaluateToSwitch,            # requires exhaustiveness check (AST)
        T6_OptionalChaining,            # requires Optional semantics validation (AST)
        T7_TransactionalScope,          # requires blueprint cross-check (AST)
    ]

    CHUNK_SIZE = 20        # methods per compile-verify chunk for large files
    LARGE_FILE_THRESHOLD = 200   # methods — above this, chunked mode activates

    def __init__(self, ast_service: JavaAstService, ...):
        self.ast_service = ast_service   # shared JavaAstService instance (tree-sitter)

    def run(
        self,
        service_source: str,
        program_name: str,
        blueprint: dict,
        phase_output_dir: Path,
        stub_repo_dir: Path,
        complexity_tier: str,   # SIMPLE | STANDARD | COMPLEX
    ) -> IdiomaticRefactoringResult:

        source = service_source
        transformations_applied = []

        # SIMPLE tier: only safe, high-confidence transforms
        active_transforms = (
            self.TRANSFORMATION_PIPELINE[:4]    # T4, T3, T1, T5 only
            if complexity_tier == "SIMPLE"
            else self.TRANSFORMATION_PIPELINE   # all 7
        )

        method_count = self._count_methods(source)
        chunked = method_count > self.LARGE_FILE_THRESHOLD

        for transformation in active_transforms:
            if chunked:
                source, applied = self._apply_chunked(
                    transformation, source, blueprint,
                    program_name, phase_output_dir, stub_repo_dir
                )
            else:
                source, applied = self._apply_single(
                    transformation, source, blueprint,
                    program_name, phase_output_dir, stub_repo_dir
                )
            if applied:
                transformations_applied.append(transformation.name)

        return IdiomaticRefactoringResult(
            final_source=source,
            transformations_applied=transformations_applied,
            compile_verified=True,   # guaranteed — only clean transforms kept
        )

    def _apply_single(
        self, transformation, source, blueprint,
        program_name, phase_output_dir, stub_repo_dir
    ) -> Tuple[str, bool]:
        # Apply transformation via AST (not regex)
        candidate = transformation.apply(source, blueprint, self.ast_service)
        if candidate == source:
            return source, False

        result = self.tools.compile_service(
            candidate, program_name, phase_output_dir, stub_repo_dir
        )
        if result.success:
            return candidate, True
        else:
            logger.warning(
                f"[Idiomatic Agent] {transformation.name} broke compilation "
                f"in {program_name} — skipping"
            )
            return source, False   # original unchanged

    def _apply_chunked(
        self, transformation, source, blueprint,
        program_name, phase_output_dir, stub_repo_dir
    ) -> Tuple[str, bool]:
        """
        Apply transformation in CHUNK_SIZE-method batches using AST.
        Each chunk is parsed independently; mutations are applied to the
        chunk's AST and serialised back before compile-verify.
        If a chunk fails compilation, roll back only that chunk.
        Returns (updated_source, any_chunk_applied).
        """
        methods = self._split_into_methods(source)
        chunks = [methods[i:i+self.CHUNK_SIZE]
                  for i in range(0, len(methods), self.CHUNK_SIZE)]
        any_applied = False

        for chunk in chunks:
            # Apply transformation to each method in chunk via AST
            candidate_chunk = [
                transformation.apply(m, blueprint, self.ast_service)
                for m in chunk
            ]
            if candidate_chunk == chunk:
                continue   # nothing changed in this chunk

            candidate_source = self._reassemble(source, chunk, candidate_chunk)
            result = self.tools.compile_service(
                candidate_source, program_name, phase_output_dir, stub_repo_dir
            )
            if result.success:
                source = candidate_source
                any_applied = True
            else:
                logger.warning(
                    f"[Idiomatic Agent] {transformation.name} broke compilation "
                    f"in chunk — rolling back chunk, keeping rest"
                )
                # chunk rolled back; other chunks' changes already accumulated

        return source, any_applied

### 6.4 Key Design Principles

**AST-first, regex-never.** Every transformation that mutates Java source code
operates on the tree-sitter AST produced by `JavaAstService`, not on the raw
source text. This is not a preference — it is a hard requirement. Regex applied
to Java is dangerously brittle for the patterns this agent targets. Nested
`CobolMath` calls (`CobolMath.add(CobolMath.subtract(a, b), c)`), if/else chains
with method calls in every branch, and annotation placement all require structural
understanding of the code. The agent receives javac-clean input (Gate B Deep Agent
exited successfully), so the AST will parse with zero ERROR nodes — 100%
deterministic traversal and mutation is guaranteed. The existing `JavaAstService`
(already used in Gate C `structural_fixers.py` and Gate D post-healing cleanup)
is the implementation. No new dependency is introduced.

**Compile-before-commit.** Every transformation is validated against the compiler
before being committed. The agent never keeps a transformation that breaks
compilation. This is the outer safety invariant: the output of the Idiomatic
Refactoring Agent is always at least as compilable as its input.

**Transformation order matters.** T4 (local variable extraction) runs first because
it makes T1 (CobolMath removal) and T3 (flag boolean extraction) easier — once the
field reads are extracted to named locals, the CobolMath calls operate on those
locals and can be replaced with fluent BigDecimal chains straightforwardly.

**Opt-out at the method level.** For methods whose cyclomatic complexity exceeds
`complexity_threshold` (default 15), non-trivial transformations (T2, T6, T7) are
skipped. Readable but correct is better than idiomatic but broken.

**CobolMath.divideRounded is explicitly excluded from T1 by the AST query
predicate.** The tree-sitter query for T1 matches `CobolMath` receiver nodes
only when the method name is in `REPLACEABLE = {"add", "subtract", "multiply",
"divide"}`. `divideRounded` does not match. This is enforced at the AST query
level, not as a post-hoc string check.

### 6.5 Contribution to Each Target

| Target | Contribution |
|---|---|
| Functional accuracy | Neutral — the agent only keeps transformations that compile. Semantics are preserved by construction. |
| Idiomatic accuracy | **Critical** — this is the only agent in the entire pipeline that specifically targets idiomatic quality. Without it, the architecture maxes out at ~55% idiomatic accuracy. With it, the ceiling rises to ~85–90%. |
| Readability | **High** — local variable extraction (T4), boolean naming (T3), and switch expressions (T2) all directly improve readability. The code moves from "COBOL translated literally" to "Java written naturally." |

### 6.6 Configuration

```yaml
idiomatic_agent:
  enabled: true
  transformations:
    cobol_math_to_bigdecimal: true     # T1 — AST: MethodInvocation on CobolMath
    evaluate_to_switch: true           # T2 — AST: if/else chain → switch expr
    flag_boolean_extraction: true      # T3 — AST: string flag comparisons → boolean
    local_variable_extraction: true    # T4 — AST: repeated ctx.getXxx() → local var
    flag_loop_to_while: true           # T5 — AST: flag-controlled while loop
    optional_chaining: true            # T6 — AST: isPresent/get → map/orElse
    transactional_scope: true          # T7 — AST: class → method @Transactional
  complexity_threshold: 15      # skip T2, T6, T7 on methods above this
  compile_timeout_ms: 10000
  # Scale settings
  large_file_threshold: 200     # methods — above this, chunked mode activates
  chunk_size: 20                # methods per compile-verify chunk
  simple_tier_transforms: [local_variable_extraction, flag_boolean_extraction,
                            cobol_math_to_bigdecimal, flag_loop_to_while]

# Dependency: JavaAstService (tree-sitter) is shared with Gate C and Gate D.
# The IdiomaticRefactoringAgent receives the same JavaAstService instance that
# was initialised in ConversionEngine.__init__() — no new tree-sitter process.
```

---

## 7. Agent 4 — Business Rule Documentation Agent (Phase 4.5 Enhancement)

**Target:** Readability (primary) + Functional accuracy (secondary, through better prompts)  
**Position:** Runs as the final step of Phase 4.5, after `BlueprintPlanner.plan()`  
**New source files:** `core/documentation_agent.py`

### 7.1 The Problem It Solves

`program_summary.json` contains business rule descriptions like:

```json
{
  "program": "BANKCICS",
  "summary": "Online banking CICS transaction processor",
  "paragraphs": {
    "PROCESS-CUSTOMER-READ": "Reads customer account record from VSAM file and validates credit standing before authorising transaction",
    "VALIDATE-CUSTOMER-RTN": "Checks customer account status, credit limit, and transaction amount against business rules",
    "SEND-RESPONSE-RTN": "Formats and sends the transaction response to the terminal"
  }
}
```

This information is currently used only in the class-level Javadoc rendered by
`service.java.j2`. It is not used to:
- Write method-level Javadoc documenting what the method implements
- Name fields and local variables meaningfully (WS-CUST-BAL → customerBalance)
- Identify and comment non-obvious business rules inline
- Shape the B.1 generation prompt with intent context

### 7.2 What the Agent Produces

The agent produces a `DocumentationPlan` per program — a structured dict that is
attached to the blueprint before B.1 generation begins. It contains:

```python
@dataclass
class MethodDocPlan:
    method_name: str
    javadoc: str           # Complete Javadoc block the LLM should emit
    inline_comments: Dict[str, str]   # IR statement index → comment to emit above it
    naming_hints: Dict[str, str]      # ctx field name → suggested local variable name

@dataclass
class DocumentationPlan:
    program_name: str
    class_javadoc: str
    methods: List[MethodDocPlan]
```

**Example output for PROCESS-CUSTOMER-READ:**

```java
/**
 * Reads the customer account record from the VSAM file and validates
 * credit standing before authorising the transaction.
 *
 * <p>COBOL paragraph: PROCESS-CUSTOMER-READ
 *
 * @param ctx the program context holding all working-storage fields
 * @throws CobolStopRunException if a fatal CICS error occurs
 */
public void processCustomerRead(BankcicsProgramContext ctx) {
    // Retrieve customer account — sets WS-CUST-FOUND flag on success
    String customerId = ctx.getWsCustomerId();          // naming hint applied
    BigDecimal accountBalance = ctx.getWsAccountBal(); // naming hint applied

    Optional<AccountEntity> account = accountRepository.findById(customerId);
    // Business rule: account must exist and be ACTIVE before transaction proceeds
    if (account.isPresent() && "ACTIVE".equals(account.get().getStatus())) {
        ...
    }
}
```

### 7.3 How the Agent Works

```
DocumentationAgent.plan(program_summary, ir_data, blueprint)
  │
  For each method in blueprint.services[0].methods:
  │
  ├── Read paragraph description from program_summary.paragraphs
  │
  ├── Read IR statements for this paragraph
  │
  ├── Build method Javadoc:
  │     - @param ctx always present
  │     - Business rule description from program_summary
  │     - @throws CobolStopRunException if paragraph has STOP RUN / CICS RETURN
  │
  ├── Build naming hints:
  │     For each field in variable_mapping accessed in this paragraph:
  │       Strip WS- / WS_ prefix
  │       Convert to camelCase meaningful name
  │       Map: "getWsCustomerId" → local variable "customerId"
  │
  └── Build inline comments:
        For each major IR statement block (EXEC CICS, EVALUATE, PERFORM UNTIL):
          Generate one-line comment explaining the business step
  │
  Returns: DocumentationPlan
```

The `DocumentationPlan` is attached to the blueprint:

```python
blueprint['documentation_plan'] = documentation_agent.plan(
    program_summary, ir_data, blueprint
)
```

The B.1 generation prompt is then extended with an additional instruction:

```
DOCUMENTATION PLAN:
Method Javadoc (emit exactly as written):
  /**
   * Reads the customer account record from the VSAM file and validates
   * credit standing before authorising the transaction.
   * ...
   */

Naming hints (use these local variable names):
  ctx.getWsCustomerId()  → name the local variable: customerId
  ctx.getWsAccountBal()  → name the local variable: accountBalance
  ctx.getWsErrorFlag()   → name the boolean: hasError

Inline comment anchors (emit these comments at the indicated IR statements):
  Before EXEC CICS READ: "// Retrieve customer account — sets WS-CUST-FOUND flag on success"
  Before EVALUATE WS-STATUS: "// Business rule: route by account status code"
```

### 7.4 Why This Improves Functional Accuracy Too

When the LLM in B.1 receives a clear statement of what the method is supposed to
accomplish — not just "here are the IR statements, generate code" but "here is
the business rule this method implements, here is the intent" — it generates code
that is more likely to be functionally correct.

The most common functional errors in LLM-generated code come from the LLM not
knowing *why* a particular branch exists. A comment like "Business rule: account
must be ACTIVE before transaction proceeds" in the prompt prevents the LLM from
simplifying the branch away or inverting the condition.

### 7.5 Contribution to Each Target

| Target | Contribution |
|---|---|
| Functional accuracy | **Medium** — intent context in the prompt reduces LLM semantic errors at the source, before Gate B or Gate D need to fix them |
| Idiomatic accuracy | **Medium** — naming hints produce local variables with meaningful names rather than raw ctx.getWsXxx() chains throughout the method |
| Readability | **High** — method-level Javadoc and inline comments transform the code from opaque to self-documenting. A Java developer can read the generated method and understand what business rule it implements without consulting external documentation. |

### 7.6 Async Execution Design — Scale Provision

**The Documentation Agent must never block B.1 generation.** If it runs
synchronously, every program waits for one full LLM round-trip before its
first paragraph can be generated. At 5000 programs, that is 5000 sequential
LLM calls added to the critical path — approximately 15–25 minutes of extra
wall-clock time per wave even with 16 workers.

**Design: single batched call per program, executed async alongside B.1.**

```python
class DocumentationAgent:

    def plan_async(
        self,
        program_summary: dict,
        ir_data: dict,
        blueprint: dict,
        program_name: str,
    ) -> Future[DocumentationPlan]:
        """
        Submit a single batched LLM call for ALL methods in the program.
        Returns a Future — B.1 generation begins immediately without waiting.
        When a paragraph's Future resolves before B.1 reaches that paragraph,
        the doc plan is injected into the prompt.
        When B.1 reaches a paragraph before the Future resolves, B.1 falls
        back to generating without documentation hints for that paragraph.
        """
        prompt = self._build_batched_doc_prompt(
            program_summary, ir_data, blueprint
        )
        return self.llm_executor.submit(
            self.llm.generate, prompt, max_tokens=2000, temperature=0.2
        )
```

**The batched prompt** sends all method descriptions in a single call and
requests a structured JSON response covering all methods at once:

```
You are writing Javadoc and code comments for a converted COBOL program.

PROGRAM: {program_name}
BUSINESS SUMMARY: {program_summary.summary}

For each paragraph below, produce:
  - javadoc: complete /** ... */ block
  - naming_hints: {ctx_getter → suggested_local_variable_name}
  - inline_comments: {ir_statement_index → one-line comment}

Respond ONLY with a JSON object. No markdown, no preamble.

PARAGRAPHS:
{all_paragraphs_with_ir_and_summary}
```

**Graceful fallback:** If the Future has not resolved by the time B.1 needs
the doc plan for a specific method, B.1 generates that method without
documentation hints. The method is still functionally correct. The doc plan
result is written into the blueprint after B.1 completes for post-processing
by the Idiomatic Agent's T4 naming hints.

This means the Documentation Agent adds **zero latency to the critical path**
in the worst case, and reduces LLM errors proportionally to how many methods
receive their doc plan before B.1 reaches them.

---

## 8. Agent 5 — Cross-Program Consistency Agent (Post-Wave)

**Target:** Idiomatic accuracy + Readability (wave-level consistency)  
**Position:** After Gate D completes for all programs in a wave  
**New source files:** `core/consistency_agent.py`  
**Trigger:** Added to `BatchConversionOrchestrator` post-wave validation step

### 8.1 The Problem It Solves

Each program in a wave is converted independently. Agents 1–4 operate per-program.
There is no mechanism to ensure that:

- `CUSTOMER-ID` in PAYROLL01 and `CUST-ID` in PAYROLL02 both become `customerId`
  (not `customerId` in one and `custId` in the other)
- The same business rule appearing in 5 programs (a shared COBOL copybook pattern)
  is implemented consistently — not 5 different ways
- Programs sharing the same DB2 tables have consistent `@Transactional` boundaries
- Error handling patterns are consistent — not 3 programs throwing
  `CobolStopRunException` and 2 returning error flags from a method

These are wave-level quality problems. They only become visible after multiple
programs have been converted, and they require reading across programs — something
no per-program agent can do.

### 8.2 What the Agent Produces

The agent produces two outputs:

**1. A consistency report** (`consistency_report.json` per wave) listing:
- Field naming inconsistencies (same COBOL field mapped to different Java names across programs)
- Shared business rule divergence (paragraphs with identical IR structure but different generated logic)
- Transaction boundary inconsistencies (programs writing to the same table without consistent `@Transactional`)
- Error handling pattern inconsistencies

**2. Targeted patch prompts** for fixable inconsistencies (naming, error handling)
that are applied to the relevant files. Patches are compiled-and-verified using
the same compile tool as Agent 1 and Agent 3.

### 8.3 Architecture

```
CrossProgramConsistencyAgent.run(wave_programs, output_dir, blueprints)
  │
  ├── Phase 1: Field Naming Scan
  │   Read all generated service classes in the cohort
  │   Build: {cobol_field_name → {program: java_local_name}}
  │   Flag: any cobol_field_name mapping to 2+ different java_local_names
  │
  ├── Phase 2: Shared Business Rule Scan
  │   Compare IR paragraph structure across programs (feature vector similarity)
  │   Flag: paragraphs with >0.9 structural similarity but different method bodies
  │   Report: potential shared utility method candidate
  │
  ├── Phase 3: Transaction Boundary Scan
  │   Read all @Transactional annotations in the cohort
  │   Cross-reference against blueprints for shared entity writes
  │   Flag: programs writing to the same entity without @Transactional
  │
  ├── Phase 4: Error Handling Pattern Scan
  │   Detect: mixture of CobolStopRunException throws and error flag returns
  │   across programs that share business context (same wave, same module)
  │   Flag: inconsistencies for the documentation report
  │
  └── Phase 5: Apply Patches (cohort-aware — NOT file-isolated)
      For each fixable inconsistency in the cohort:
        1. Collect ALL files in the cohort that reference the item being renamed
           (field, method signature, or annotation) into a patch set
        2. Apply the patch atomically across the entire patch set
           (rename in PROGRAM-A AND all programs that call PROGRAM-A's methods)
        3. Snapshot all patched files before compile
        4. Run _compile_cohort_module():
             mvn compile -pl main-module --no-transfer-progress -DskipTests
             (compiles the full module containing all cohort programs together)
        5. If compile succeeds: commit all patches in the set
        6. If compile fails: rollback ALL files in the patch set to snapshots
           → never leave a partial rename across programs
```

### 8.4 Contribution to Each Target

| Target | Contribution |
|---|---|
| Functional accuracy | **Low direct impact** — consistency issues rarely cause functional failures. Indirect benefit: consistent error handling patterns prevent edge-case failures. |
| Idiomatic accuracy | **Medium** — idiomatic Java uses consistent naming and consistent patterns. A codebase where the same field has 5 different names across 5 programs is not idiomatic. |
| Readability | **High** — consistency is a major readability factor. A Java developer onboarding to the codebase can learn patterns once and recognize them everywhere. |

### 8.5 Scale Constraint — Sub-Wave Cohort Architecture

**The Consistency Agent MUST NOT run on the full wave.** Reading 5000 service
classes and sending them to an LLM in one context window is architecturally
infeasible — the context window limit is hit well before 5000 files, the I/O
time is significant, and the LLM analysis of 5000 programs' worth of naming
patterns produces noise, not insight.

**The correct unit is the cohort — programs that share code surfaces.**

Programs that share no entities, no COPY members, and no DB2 tables have no
consistency surface with each other. Field naming inconsistencies between
PAYROLL01 and INVENTORY01 are irrelevant because they never access the same
data. The consistency scan is only meaningful within groups of programs that
share at least one of:
- A JPA entity (same DB2 table)
- A shared copybook (annotated via `is_shared_copybook` in Phase 0)
- A dependency edge in `wave_plan.json`

This information is already present in `enriched_manifest.json`. A 5000-program
repository typically has 150–300 natural cohorts of 5–25 programs each.

```python
class CrossProgramConsistencyAgent:

    def build_cohorts(
        self,
        wave_programs: List[str],
        enriched_manifest: dict,
        blueprints: Dict[str, dict],
    ) -> List[Cohort]:
        """
        Group programs into cohorts based on shared entities and copybooks.
        Each cohort is a connected component in the sharing graph:
          - Edge exists if two programs share an entity or copybook name
          - Tarjan SCC on the sharing graph → cohorts
        Maximum cohort size: MAX_COHORT_SIZE (default 30 programs)
        Programs above this threshold are split by entity-sharing density.
        """

    def run(
        self,
        wave_programs: List[str],
        output_dir: Path,
        blueprints: Dict[str, dict],
        enriched_manifest: dict,
    ) -> ConsistencyReport:
        cohorts = self.build_cohorts(wave_programs, enriched_manifest, blueprints)
        all_findings = []

        for cohort in cohorts:
            # Each cohort is small (5–30 programs) — LLM context is manageable
            findings = self._scan_cohort(cohort, output_dir, blueprints)
            all_findings.extend(findings)

        return ConsistencyReport(cohorts=len(cohorts), findings=all_findings)
```

**Configuration:**

```yaml
consistency_agent:
  enabled: true
  max_cohort_size: 30         # split cohorts larger than this
  min_cohort_size: 2          # skip singleton programs (no peers to compare)
  scan_phases:
    field_naming: true
    shared_business_rules: true
    transaction_boundaries: true
    error_handling_patterns: true
  apply_patches: true         # set false for report-only mode
  compile_timeout_ms: 10000
```

### 8.6 Cross-Program API Contract Safety

**The recompile trap.** If Agent 5 patches a local variable name or a method
signature in `PROGRAM-A` and then compile-verifies only `PROGRAM-A` in
isolation, it will report success even if `PROGRAM-B` (in the same cohort)
calls that method and is now broken. COBOL programs within a wave frequently
call each other — the wave is dependency-ordered precisely because these
cross-program call relationships exist. Patching a method signature in one
program without recompiling the programs that call it silently produces a
broken codebase that passes per-file verification.

**Why this does not affect the other agents.** The Gate B Deep Agent and
Idiomatic Agent operate before Phase 6 (repository generation), at a point
when no cross-program call relationships exist in compiled form. Their
`compile_service` checks verify a single service class against stub
repositories — there are no cross-service method calls to break. The
Consistency Agent is the only agent that runs after the full module is
assembled and cross-program call relationships are established.

**The fix: `_compile_cohort_module()`.** When Phase 5 applies any patch that
touches a public method signature, a DTO field accessed across programs, or a
shared entity field name, it must compile the entire module that contains all
programs in the cohort — not the individual patched file.

```python
def _compile_cohort_module(
    self,
    module_path: Path,
    patched_files: List[Path],
) -> CompileResult:
    """
    Compile the full module (mvn compile -pl <module>), not just patched files.
    This catches cross-program API contract violations — if PROGRAM-A's
    method signature was renamed and PROGRAM-B calls it, the module compile
    will surface the error in PROGRAM-B even though PROGRAM-B was not patched.

    patched_files is used only for rollback on failure:
      if compile fails → restore all patched_files from their snapshots.
    """
    result = self.tools.compile_module(module_path)
    if not result.success:
        for f in patched_files:
            self.tools.rollback_file(f)
    return result
```

**What triggers module-level compile vs. file-level compile.** The agent
classifies each patch by its cross-program visibility:

| Patch type | Verification scope | Rationale |
|---|---|---|
| Local variable rename (inside a method body) | File-level `javac` | Local vars have no cross-program surface |
| `@Transactional` addition to a method | File-level `javac` | Annotation does not change the method signature |
| Public method signature change | **Module-level `mvn compile`** | Any program in the cohort may call this method |
| Shared DTO / entity field rename | **Module-level `mvn compile`** | Multiple programs access shared-module fields |
| Error handling pattern change (throw vs. return) | **Module-level `mvn compile`** | Callers may catch or check the return value |

In practice, local variable renames (the most common consistency fix) always
use file-level verification. Only the minority of patches that touch public
APIs or shared types trigger the more expensive module-level compile. The
classification is deterministic: if the patched location is inside a method
body and touches no public declarations, file-level suffices.

---

## 9. Scale and Performance Analysis

### 9.1 The Core Asymmetry — LLM vs Compiler

The single most important fact for understanding agent overhead at scale is the
cost ratio between an LLM call and a `javac` invocation:

```
LLM API call:           2–5 seconds   (network round-trip + inference)
javac single file:      50–300 ms     (local, no network)
──────────────────────────────────────────────────────
Ratio:                  10–100×
```

Most of the five agents are **compiler-bounded, not LLM-bounded**. The Gate B Deep
Agent and Idiomatic Agent run `javac`, not LLM calls, as their primary operation.
The Documentation Agent makes one LLM call per program — the same order of
magnitude as a single B.1 paragraph call. The Consistency Agent makes one LLM
call per cohort (5–30 programs). Only the Gate D Deep Agent matches the current
governor's LLM call budget.

**The agents do not meaningfully change the LLM call count.** B.1 generation is
already the bottleneck. At a 50-paragraph program, B.1 alone takes 50 × 3s =
150 seconds. All five agents together add roughly 5–7 seconds on the same program.

### 9.2 Tiered Activation by Program Complexity

Not every program needs every agent at full depth. The complexity tier is
computed from the IR before generation begins — `_calculate_complexity()` and
paragraph count are already available — at zero additional cost.

**Expected distribution in a 5000-program enterprise COBOL repository:**

```
SIMPLE   (complexity < 5,  paragraphs < 20):   ~60%  → 3000 programs
STANDARD (complexity 5–15, paragraphs 20–100): ~30%  → 1500 programs
COMPLEX  (complexity > 15, paragraphs > 100):  ~10%  →  500 programs
```

**Agent behaviour per tier:**

```
                        SIMPLE          STANDARD        COMPLEX
────────────────────────────────────────────────────────────────────
Self-learning bypass    Yes (if ≥0.6)   Yes (if ≥0.6)   Yes (if ≥0.6)
Gate B Deep Agent       1 compile check  3 iterations    3 iter + extended
  MAX_ITERATIONS        1               3               3
  Compile timeout       5 000 ms        10 000 ms       20 000 ms
  Method cache          No              No              Yes (>200 methods)
  Incremental compile   No              Yes (iter 2+)   Yes (iter 2+)
Documentation Agent     Async, best-effort  Async       Sync, on-path
Idiomatic Agent         T4+T3 only      All 7           T4+T3+T1 only
  Chunked mode          No              No              Yes (>200 methods)
Gate D Deep Agent       Standard        Standard        Extended budget
Consistency Agent       Cohort-scoped   Cohort-scoped   Cohort-scoped
────────────────────────────────────────────────────────────────────
```

COMPLEX programs receive the Documentation Agent on the critical path (sync)
because these programs have the most to gain from intent context in the B.1
prompt — complex COBOL business logic is exactly where the LLM is most likely
to misunderstand the intent without guidance.

COMPLEX programs also receive a restricted Idiomatic transformation set (T4+T3+T1
only — no switch expressions or Optional chaining) because the risk of a
transformation breaking compilation is higher on large, complex methods.

### 9.3 Wall-Clock Time at Scale — Realistic Numbers

**Assumptions:** 5000 programs, 16 workers, STANDARD tier (50 paragraphs avg).

```
Per worker, per STANDARD program (50 paragraphs):
──────────────────────────────────────────────────────────────────
B.1 LLM generation:     50 × 3s avg               =  150s
Gate B Deep Agent:      1–3 compiles × 200ms avg  =  0.2–0.6s
  (most programs: 0–1 compile failures in practice)
Idiomatic Agent:        7 transforms × 200ms      =  1.4s
Documentation Agent:    overlaps with B.1 (async)  =  0s net
Gate C:                 reduced — B exits clean    = −15s vs today
Gate D Deep Agent:      cost-neutral replacement   =  0s net
──────────────────────────────────────────────────────────────────
Per program total:      ~137s  (vs ~165s today — agents save 28s net
                                because Gate C load drops)
```

The agents reduce overall per-program time because the Gate B Deep Agent
eliminates the bulk of the errors that Gate C's 20-iteration convergence loop
was processing. Gate C becomes a thin integration check, not a heavy repair
pipeline.

**Wave-level projection (Wave 3: 2000 programs, 16 workers, 125 programs/worker):**

```
Without agents (today):   125 × 165s / worker  =  5.7 hours per wave
With all five agents:     125 × 137s / worker  =  4.8 hours per wave

Net improvement: −16% wall-clock time despite adding five new agents.
```

The improvement comes entirely from Gate C and Gate D receiving a cleaner
input — fewer errors, fewer repair iterations.

### 9.4 Large Programs — Specific Provisions for >50 000 Lines

A 50 000-line COBOL program translates to a service class of roughly 8 000–15 000
lines (after Java verbosity expansion). These programs are outliers but they are
the highest-value programs to convert correctly — they are almost always core
transaction processors.

Two provisions apply specifically to these programs:

**Gate B Deep Agent — method-level compile cache.** After a method passes `javac`
in iteration 1, it is marked clean and never recompiled in subsequent iterations.
Only the 3–5 methods that were patched in iteration 2 are recompiled. A 500-method
service class does not trigger a 500-method compile on every iteration.

**Idiomatic Agent — 20-method chunks.** For programs above 200 methods, the
Idiomatic Agent applies each transformation in chunks of 20 methods. If one chunk
fails compilation, only that chunk is rolled back. The other 24 chunks' changes
are retained. This prevents a single bad transformation target from discarding all
progress on the other 480 methods.

**Gate D Deep Agent — module-scoped compile.** Gate D uses `mvn compile -pl
<module>` which scopes the Maven compile to the specific module containing the
failing file. For a 50 000-line program, this means Maven only compiles the
main-module (containing the service class), not the full multi-module project.
Combined with Docker Maven fallback (`docker_maven.py`), this works even when
Maven is not on the host PATH.

### 9.5 Parallelism — How Agents Fit the Existing Model

The `BatchConversionOrchestrator` already uses `ThreadPoolExecutor` with 1–16
workers. Each worker processes one program end-to-end. All five per-program agents
(Gate B, Idiomatic, Documentation, Gate D) slot into this model without any
architectural change — each worker owns its own complete agent pipeline with no
synchronization required.

```
Worker 1:  PROG01 → B.1 → Gate B Agent → Idiomatic Agent → Gate C → Gate D Agent
Worker 2:  PROG02 → B.1 → Gate B Agent → Idiomatic Agent → Gate C → Gate D Agent
...
Worker 16: PROG16 → ...
                           ↑
                    Workers share:
                    - stub_repo_dir (read-only after Phase 5 pre-step)
                    - phase_output_dir (Phase 2–4 .class files, read-only)
                    - No worker writes to another worker's output directory
```

The Consistency Agent is the only agent that requires cross-worker coordination.
It runs **after all workers in the wave complete**, in a single post-wave step
inside `BatchConversionOrchestrator`. This is already the structure used for
stop-ship validation — the consistency agent slots into the same post-wave hook.

### 9.6 Compilation Infrastructure Dependency

All four compile-using agents (Gate B, Idiomatic, Gate D, and indirectly
Consistency for patch verification) require `javac` to be on the PATH or Docker
to be available. The existing `docker_maven.py` already handles the Docker
fallback case. No new infrastructure requirement is introduced.

The `generate_stub_repositories()` call (Gate B pre-step) runs once per wave,
not per program. The compiled stub `.class` files are written to a shared
temp directory at the start of `generate_services()` and reused by all workers
throughout the wave. At 5000 programs, this is one compile invocation amortised
across the entire wave.

---

## 10. Priority and Sequencing

### 10.1 Deployment Decision Table

The scale analysis changes the deployment sequencing from the original five-step
linear order. Three agents are safe to deploy immediately because they are either
compiler-bounded (not LLM-bounded) or add zero critical-path latency. One agent
requires pre-conditions. One agent requires a new architectural primitive before
it is safe at scale.

| Agent | Decision | Rationale |
|---|---|---|
| **Gate B Deep Agent** | **Deploy immediately** | Foundation for all other agents. Compiler-bounded — adds <1% wall-clock overhead at 5000 programs. Incremental compile and method-level cache make it safe on 50 000-line programs. Already designed. |
| **Idiomatic Refactoring Agent** | **Deploy immediately** | Zero LLM cost — pure AST rewrites verified by `javac`. 20-method chunking makes it safe on large files. Depends on Gate B Deep Agent output (verified-compilable input) but that is deployed first. |
| **Business Rule Documentation Agent** | **Deploy immediately, async** | One batched LLM call per program, non-blocking. Async design (§7.6) means it adds zero critical-path latency in the worst case. Fallback to no-hints if the Future hasn't resolved is already specified. |
| **Gate D Deep Agent** | **Deploy after Gate B is stable** | Cost-neutral replacement of governor. Gate B must be stable first so Gate D receives its intended input: a small set of genuine semantic failures, not the large mixed set it receives today. |
| **Cross-Program Consistency Agent** | **Deploy after sub-wave cohort grouping is implemented** | Must never run on the full wave. Requires `build_cohorts()` (§8.5) to be implemented and validated first. Once cohort grouping is in place, deploy. |

### 10.2 Expected Quality Ceiling

Ceilings reflect the tiered activation model from §9.2 — SIMPLE programs are
counted at their lightweight agent path; COMPLEX programs at the full path.
Overall figures are weighted across the ~60/30/10 distribution.

| Target | Current Ceiling | After Gate B + Doc + Idiomatic | After All Four (+ Gate D) | After All Five (+ Consistency) |
|---|---|---|---|---|
| Functional accuracy — compiles | 99–100% | 99–100% (lower Gate C cost) | 99–100% (lower Gate D cost) | 99–100% |
| Functional accuracy — semantic | ~85–90% | ~88–92% | **~92–95%** | ~93–96% |
| Idiomatic accuracy | ~50–60% | **~85–90%** | ~87–91% | ~90–93% |
| Readability | ~60–65% | **~80–85%** | ~83–87% | ~90–92% |

The >90% targets for functional and idiomatic accuracy are both achievable after
the first three immediately-deployable agents plus Gate D. Agent 5 (Consistency)
closes the final gap — turning per-program quality into wave-level uniformity.

### 10.3 Cost and Latency Model

The current engine targets <$1.00 per program and <$1.00 per program latency
budget (within the wave parallelism model). All figures below are at STANDARD
tier. SIMPLE tier costs are lower; COMPLEX tier costs are higher but represent
only 10% of the portfolio.

| Agent | Additional LLM calls per program | Wall-clock overhead per program | Cost estimate |
|---|---|---|---|
| Gate B Deep Agent | 0–3 correction calls (STANDARD, only on failures) | +0.2–0.6s (compile only) | ~$0.01–$0.03 |
| Business Rule Documentation Agent | 1 batched call (async, overlaps B.1) | +0s net (async) | ~$0.01–$0.02 |
| Idiomatic Refactoring Agent | 0 (zero LLM calls — deterministic AST only) | +1.4s (compile only) | ~$0.00 |
| Gate D Deep Agent | 2–8 calls (replaces governor, same budget) | Cost-neutral vs today | ~$0.00 net |
| Consistency Agent | ~0.1 call amortised (1 call per cohort / ~10–25 programs) | +0.1–0.3s amortised | ~$0.003–$0.005 |

**Total additional cost: ~$0.02–$0.06 per program** — well within the <$1.00 target.

**Total additional wall-clock (per STANDARD program): ~+1.6–2.0s added,
~−28s saved from Gate C/D load reduction → net −26s per program** versus today.

The Idiomatic Refactoring Agent is the only agent that is guaranteed zero LLM
cost regardless of program complexity. Its transformations are deterministic AST
rewrites; the compiler is the only validator. Compile time at COMPLEX tier
(chunked, 500 methods) adds at most 10–15s — still well under the B.1 generation
time for the same program (500 paragraphs × 3s = 1500s).

---

## 11. HLD Update Requirements

The following changes are required in HLD v2.0 to reflect the five-agent architecture:

### 11.1 Four-Gate Quality Model — Update §4

Add Phase 5.5 as a new gate between Gate B and Gate C:

| Gate | Name | Mechanism | Target |
|---|---|---|---|
| Gate A | Template Generation | Deterministic Jinja2 | Structural correctness |
| Gate A.5 | Blueprint Planning | BlueprintPlanner + **Documentation Agent** | Architecture + intent |
| Gate B | Logic Generation | LLM + B.1→**B.2 Deep Agent**→B.3→B.7→B.8 | Functional + compilation |
| **Gate B.5** | **Idiomatic Refactoring** | **Deterministic transforms + compile verify** | **Idiomatic + readability** |
| Gate C | Type Consistency | 7-pass structural repair | Cross-module types |
| Gate D | Semantic Healing | **Deep Agent + tools** (replaces governor) | Semantic correctness |
| **Post-Wave** | **Consistency** | **Cross-program consistency agent** | **Wave-level quality** |

### 11.2 Defense-in-Depth — Update §5

Add two new layers:

| # | Layer | Mechanism | Errors Prevented |
|---|---|---|---|
| 1 | Blueprint-Driven | Gate A.5 | Wrong class structure |
| 2 | Type-Aware Prompts | Gate B.1 FIELD_TYPES | Type mismatches |
| **2a** | **Intent-Aware Prompts** | **Documentation Agent — Gate A.5** | **Semantic errors from LLM not understanding intent** |
| 3 | Post-LLM Sanitize | Gate B.3 | BigDecimal constructors |
| 4 | Guaranteed Validation | Gate B.8 | Undeclared vars, arity |
| **4a** | **Compile-Verified Idiomatic** | **Gate B.5 Idiomatic Agent** | **Non-idiomatic patterns, verbose CobolMath** |
| 5 | Type Consistency | Gate C 7-pass | Type mismatches, garbage |
| 6 | Semantic Healing | Gate D Deep Agent | Symbol resolution, semantic |
| 7 | Stop-Ship Validation | 6-criteria scan | DAO gaps, security, integrity |

### 11.3 Nine-Phase Pipeline — Update §3

Rename to **Ten-Phase Pipeline** and insert Phase 5.5:

| Phase | Name | Gate | Key Outputs |
|---|---|---|---|
| ... | | | |
| 5 | Services — LLM Business Logic | Gate B | Service classes via B.1→B.2 Deep Agent→B.3→B.7→B.8 |
| **5.5** | **Idiomatic Refactoring** | **Gate B.5** | **Service classes with idiomatic Java 17 patterns, verified compile** |
| 6 | Spring Data JPA Repositories | Gate A | `JpaRepository` interfaces |
| ... | | | |

---

## 12. Summary

The architecture is already well-equipped to produce code that compiles. The two
capability gaps are idiomatic accuracy and readability — neither of which has a
single dedicated mechanism in the current design.

The five-agent plan addresses all three targets with a clear separation of concerns,
and all five agents are safe to deploy at scale. The key findings from the scale
analysis are:

**Agents are not the bottleneck.** B.1 LLM generation was already the bottleneck
before any agent existed. At a 50-paragraph STANDARD program, B.1 takes 150 seconds.
All five agents together add 1.6–2.0 seconds. They are not an overhead concern —
the Gate B Deep Agent actually reduces total pipeline time by ~28 seconds per
program by eliminating the errors that Gate C's 20-iteration convergence loop was
processing.

**Three agents deploy immediately, one requires a pre-condition, one requires a
new primitive.** Gate B Deep Agent, Idiomatic Agent, and Documentation Agent
(async) are deployable now. Gate D Deep Agent deploys after Gate B is stable.
The Consistency Agent requires `build_cohorts()` to be implemented first — it
must never run on the full wave, only on cohorts of programs that share entities
or copybooks.

**Tiered activation keeps compute proportional to need.** The ~60% of SIMPLE
programs (utility programs, data movers) receive lightweight agent paths —
one compile check, four safe transforms, async documentation. The ~10% of COMPLEX
programs (core transaction processors) receive the full path, extended timeouts,
incremental compilation, and chunked transformation. Expensive agents concentrate
their compute on the programs that most need them.

**Large programs (>50 000 lines) are handled by three specific provisions:**
method-level compile caching in the Gate B Agent, 20-method chunked transformation
in the Idiomatic Agent, and module-scoped Maven compilation in the Gate D Agent.
These provisions prevent large-program outliers from multiplying compile time
across iterations.

The five agents together:

- **Gate B Deep Agent** — delivers real `javac` feedback during generation; replaces
  static analysis with actual compilation; shrinks Gate C/D error loads significantly

- **Gate D Deep Agent** — gives the semantic healing phase IR ground truth and
  rollback tools; replaces a budget-counting governor with a true observe→plan→act loop

- **Idiomatic Refactoring Agent** — the only mechanism in the pipeline that asks
  "is this Spring Boot idiomatic?"; zero LLM cost; compile-before-commit safety
  invariant; drives idiomatic accuracy from ~55% to ~88%

- **Business Rule Documentation Agent** — surfaces business intent from
  `program_summary.json` into method-level Javadoc and inline comments; runs
  async so it adds zero critical-path latency; improves both readability and
  B.1 generation accuracy by giving the LLM intent context

- **Cross-Program Consistency Agent** — extends quality from per-program to
  per-wave; cohort-scoped so it scales safely to 5000-program repositories;
  ensures the converted codebase reads as if it were written by a consistent team
