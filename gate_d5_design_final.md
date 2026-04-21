# Design: Semantic Validation Gate (Gate D.5)

## 1. Overview

Gate D currently fires only on Maven compilation failures. Structural logic omissions that compile successfully — missing EVALUATE branches, dropped SQL calls, absent PERFORM loops, omitted CICS error handlers — pass through undetected. Gate D.5 is a structural completeness checker that runs after Gate C & D Pass 1 produce Maven exit 0, but before Phase 5.5 IdiomaticAgent transforms.

It classifies COBOL procedure-division statements into three buckets (Exact Match, Ratio Bounded, Ignore), extracts corresponding Java AST counts via tree-sitter, computes coverage ratios, and triggers targeted structural-diff LLM repair prompts for any shortfall — without blind regeneration.

### 1.1 Pipeline Position

```
Gate C & D Pass 1 (Maven exit 0)
        │
        ▼
  ┌─────────────┐
  │  Gate D.5   │  ← Structural Completeness Checker
  │  (new)      │
  └──────┬──────┘
         │
         ▼
  Phase 5.5 IdiomaticAgent
         │
         ▼
  Gate C & D Pass 2 (re-compile after D.5 + 5.5)
```

Gate C & D Pass 2 is NOT optional. It catches both Phase 5.5 errors AND any compilation errors introduced by Gate D.5 correction rounds (see §5.2).

## 2. Architecture

### 2.1 Module Layout

```
core/
  structural_completeness_checker.py   # Main checker module
  gate_d_integration.py                # Wiring (existing, extended)
  generator.py                         # Pipeline orchestration (existing, extended)
  java_ast_service.py                  # Tree-sitter Java parser (existing, reused)
```

**Scope**: One `StructuralCompletenessChecker` instance corresponds to exactly one program and one service Java file. The iteration over all service files happens in `gate_d_integration.py`, not inside the checker. The checker is stateless across programs — instantiate fresh per file.

### 2.2 Data Flow

```
IR data (COBOL statements)  ──┐
                               ├──▶ StructuralCompletenessChecker
Java source files (on disk) ──┘          │
                                         ├── classify_cobol_statements()
                                         ├── extract_java_ast_counts()
                                         ├── compute_coverage()
                                         ├── generate_verdict()
                                         └── emit StructuralCheckResult
                                                  │
                                         ┌────────┴────────┐
                                         │                 │
                                      PASS              FAIL
                                    (proceed)     (correction loop)
                                                         │
                                                  build_repair_prompt()
                                                         │
                                                    LLM correction
                                                         │
                                                  re-check structure
                                                  (max N rounds)
```

## 3. Components

### 3.1 Statement Classifier

Classifies each COBOL procedure-division statement from IR into one of three buckets.

> **PERFORM THRU is not a loop.** `PERFORM PARA-A THRU PARA-B` executes a range of paragraphs sequentially — it is not a loop construct. Only `PERFORM … UNTIL`, `PERFORM … TIMES`, and `PERFORM … VARYING` are loops. THRU maps to sequential method calls (`paraA(ctx); paraB(ctx);`) which are not a structurally distinct countable node type. PERFORM THRU is classified as IGNORE.

| Bucket | COBOL Statement | Java Counterpart | Ratio |
|--------|----------------|-------------------|-------|
| EXACT_MATCH | EVALUATE | switch / if-else chain | 1:1 |
| EXACT_MATCH | EXEC SQL (non-cursor) | repository method call | 1:1 |
| EXACT_MATCH | PERFORM … UNTIL / TIMES / VARYING (loop forms only) | while / for loop | 1:1 |
| EXACT_MATCH | ON SIZE ERROR / AT END / INVALID KEY | catch / throw / Optional guard | 1:1 |
| EXACT_MATCH | EXEC CICS (non-RETURN) — data access | repository or service call | 1:1 |
| EXACT_MATCH | EXEC CICS (non-RETURN) — error handling | switch(resp) block | 1:1 |
| RATIO_BOUNDED | COMPUTE | BigDecimal assignment | ≥ 0.8 |
| RATIO_BOUNDED | IF | if-branch | ≥ 0.9 |
| IGNORE | MOVE, DISPLAY, ACCEPT, STOP RUN, GOBACK, EXIT, PERFORM THRU | (no distinct structural element) | — |

### 3.2 Java AST Extractor

Uses `JavaAstService` (tree-sitter) to count structural elements in generated Java. All queries return all matches; the Python layer filters results and applies depth-limiting (see §6).

### 3.3 Coverage Computer

For each statement type per paragraph:

```python
if cobol_count == 0:
    continue  # Nothing to check — not a defect. Zero guard is mandatory.
coverage_ratio = java_count / cobol_count
```

**Zero guard is mandatory.** Dividing by zero occurs on every utility paragraph with no Bucket 1 statements. This is not an edge case — it is the normal path for many paragraphs.

Compare against threshold (1.0 for EXACT_MATCH, configurable for RATIO_BOUNDED). Produce `ShortfallRecord` for any gap.

**Over-generation policy (EXACT_MATCH):** Gate D.5 only detects under-generation — missing business logic. If Java has more branches or repository calls than COBOL has statements, this is not flagged. The LLM may legitimately add defensive null checks or Spring-idiomatic guards beyond the COBOL source. If over-generation becomes a concern, it should be addressed in Gate E behavioral testing, not here.

### 3.4 Correction Loop

On FAIL verdict:
1. Build targeted repair prompt with shortfall details + COBOL/Java context
2. Send to LLM for structural correction (add missing elements only)
3. Re-run structural checker on corrected code
4. Repeat up to `max_correction_rounds` (default: 3)

**Important**: The correction loop does NOT re-compile between rounds. If the LLM's structural correction introduces a compilation error (e.g., adds a missing EVALUATE branch but uses a wrong type), the structural checker re-runs on potentially broken code. Tree-sitter can parse broken Java and produces `ERROR` nodes which the depth-limited counting logic skips — so a correction-round error does not cause a false positive but is not caught until Gate C & D Pass 2. This is acceptable and documented.

## 4. Data Models

### 4.1 Enums and Core Types

```python
class StatementBucket(Enum):
    EXACT_MATCH   = "exact_match"
    RATIO_BOUNDED = "ratio_bounded"
    IGNORE        = "ignore"

class DefectType(Enum):
    MISSING_BRANCH          = "missing_branch"
    MISSING_SQL_CALL        = "missing_sql_call"
    MISSING_PERFORM_LOOP    = "missing_perform_loop"       # Loop node entirely absent
    MISSING_PERFORM_CONTENT = "missing_perform_content"    # Loop inlined but content incomplete
    MISSING_ERROR_HANDLER   = "missing_error_handler"
    MISSING_CICS_HANDLER    = "missing_cics_handler"       # switch(resp) block absent
    LOW_COMPUTE_RATIO       = "low_compute_ratio"
    LOW_IF_RATIO            = "low_if_ratio"
    PARSE_FAILURE           = "parse_failure"

class Verdict(Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"   # Used when parse_failed=True
```

### 4.2 Result Dataclasses

```python
@dataclass
class StructuralDefect:
    defect_type: DefectType
    statement_type: str           # e.g. "EVALUATE", "EXEC SQL"
    cobol_count: int
    java_count: int
    expected_ratio: float
    actual_ratio: float
    source_paragraphs: List[str]  # COBOL paragraphs where gap originates
    method_name: str              # Java method containing the gap
    missing_items: List[str]      # Human-readable description of missing constructs

@dataclass
class StructuralCheckResult:
    defects: List[StructuralDefect]
    passed: bool
    parse_failed: bool = False         # True = tree-sitter could not parse; result is
                                       # indeterminate — treat as SKIP, NOT as pass
    cursor_collapsed: bool = False     # True = SQL cursor collapse detected (legitimate low ratio)
    perform_inlined: List[str] = field(default_factory=list)  # Paragraphs inlined rather than looped
```

### 4.3 PERFORM Inlining Resolution

When a COBOL `PERFORM paragraph-name` targets a paragraph that is missing from the Java output as a method call:

**Step 0 — Size gate.** If the missing target paragraph has **> 3 IR statements**, flag immediately as `MISSING_PERFORM_LOOP` — do not attempt content matching. The paragraph is too large to have been safely inlined.

**Step 1**: Identify the N missing PERFORM targets from the IR (paragraphs with ≤ 3 statements only).

**Step 2**: For each missing target with ≤ 3 statements, extract the IR statement signatures.

**Step 3**: Search the calling Java method's AST for the specific content signatures:
- `MOVE WS-FIELD-A TO WS-FIELD-B` → look for `ctx.setWsFieldB(...)` **specifically** — derived from the COBOL target field name via the standard camelCase naming rule. A generic "any setter exists" check produces false negatives where a different setter satisfies the match.
- `EXEC SQL SELECT/INSERT/UPDATE/DELETE` → look for a repository method call on the correct entity (by entity name derived from IR table reference).
- `PERFORM … UNTIL/TIMES/VARYING` → look for a while or for loop in the calling method's AST.
- `EXEC CICS command` → **not checked for inlining** (see §4.4). A paragraph containing EXEC CICS is always flagged as `MISSING_PERFORM_LOOP` if its method call is absent, regardless of statement count.

**Step 4**: If all statement signatures are found in the calling method body, classify as `perform_inlined` — not a defect.

**Step 5**: If any signature is missing, classify as `MISSING_PERFORM_CONTENT` (content omitted) if a loop node exists in the calling method, or `MISSING_PERFORM_LOOP` (loop entirely absent) if it does not.

### 4.4 EXEC CICS Inline Restriction

Paragraphs containing `EXEC CICS` commands are **never accepted as inlined**, regardless of statement count. The CICS-to-repository mapping (command → entity → repository) requires blueprint `file_entity_map` data that is not available inside the structural checker. Rather than introduce blueprint dependency into the checker, any paragraph with EXEC CICS that is missing as a method call is always flagged as `MISSING_PERFORM_LOOP`.

## 5. Module Design

### 5.1 StructuralCompletenessChecker

```python
class StructuralCompletenessChecker:
    """
    One instance per program per service file.
    Stateless across programs — instantiate fresh per file.
    """
    def __init__(self, ir_data: dict, java_ast_service: JavaAstService,
                 config: Optional[dict] = None):
        self.ir_data = ir_data           # Full program IR.json (not just one paragraph)
        self.ast_service = java_ast_service
        self.config = config or {}
        self.compute_ratio_threshold = self.config.get("compute_ratio", 0.8)
        self.if_ratio_threshold = self.config.get("if_ratio", 0.9)
        self.max_correction_rounds = self.config.get("max_correction_rounds", 3)

    def run_semantic_validation(self, program_name: str,
                                java_file_path: str) -> StructuralCheckResult:
        """
        Main entry point. Returns check result for one program/service file pair.

        If tree-sitter cannot parse the Java file, returns StructuralCheckResult
        with parse_failed=True. Caller MUST treat this as SKIP, not as a pass.
        """
        parse_result = self.ast_service.parse_file(java_file_path)
        if parse_result is None or parse_result.has_fatal_error:
            return StructuralCheckResult(
                defects=[], passed=False, parse_failed=True
            )

        defects = []
        for paragraph in self._get_paragraphs(program_name):
            method_name = self._cobol_to_java_method_name(paragraph["name"])
            method_node = parse_result.find_method(method_name)
            if method_node is None:
                continue  # Method not generated — separate concern, not D.5's job

            method_body = method_node.child_by_field_name("body")
            ir_counts = self._extract_ir_counts(paragraph)
            java_counts = self._extract_java_counts(method_body, parse_result)
            defects.extend(
                self._compute_defects(ir_counts, java_counts,
                                      paragraph["name"], method_name)
            )

        return StructuralCheckResult(
            defects=defects,
            passed=len(defects) == 0,
        )
```

`run_semantic_validation()` must treat `parse_failed=True` as a `PARSE_FAILURE` log + skip, not as a pass.

### 5.2 Correction Loop

```python
def run_correction_loop(self, program_name: str, java_file_path: str,
                        check_result: StructuralCheckResult,
                        llm_client) -> StructuralCheckResult:
    """Iteratively correct structural defects via targeted LLM prompts."""
    for round_num in range(self.max_correction_rounds):
        if check_result.passed or check_result.parse_failed:
            break
        prompt = self._build_repair_prompt(check_result, program_name, java_file_path)
        corrected_code = llm_client.generate(prompt)
        self._write_corrected_method(java_file_path, corrected_code)
        check_result = self.run_semantic_validation(program_name, java_file_path)

    if not check_result.passed and not check_result.parse_failed:
        logger.warning(
            "UNRESOLVED_STRUCTURAL_DEFECT program=%s after %d rounds",
            program_name, self.max_correction_rounds
        )
        # Caller marks program as NEEDS_REVIEW in wave plan

    return check_result
```

**Note**: The correction loop does not re-compile between rounds. Gate C & D Pass 2 catches both Phase 5.5 errors and correction-round errors. This is a known, documented limitation.

## 6. Tree-sitter Query Design

All counts are **depth-limited to direct children of the method body block**. Nested control flow must not inflate counts.

### 6.1 Branch Counting (EVALUATE → switch/if-else)

**Critical implementation requirement — two separate problems must be handled:**

**Problem A — if-else-if chains:** In tree-sitter Java, `else if` is NOT a direct child of the method body block. It is a child of the `else_clause` of the parent `if_statement`. A 3-branch if/else-if/else has only 1 direct-child `if_statement` node. Counting direct children returns 1, not 3. The chain must be walked recursively.

**Problem B — switch statements:** A `switch` with 4 cases must count as 4 branches (one per `switch_block_statement_group`), not 1.

```python
def _count_branches(self, method_body_node) -> int:
    """Count top-level branches. Walks if-else-if chains; counts switch cases."""
    count = 0
    for child in method_body_node.children:
        if child.type in ("switch_expression", "switch_statement"):
            count += self._count_switch_cases(child)
        elif child.type == "if_statement":
            count += self._count_if_chain(child)
    return count

def _count_if_chain(self, if_node) -> int:
    """Recursively count branches in an if / else-if / else chain."""
    count = 1  # the 'if' itself
    alt = if_node.child_by_field_name("alternative")
    if alt:
        nested_if = next(
            (c for c in alt.children if c.type == "if_statement"), None
        )
        if nested_if:
            count += self._count_if_chain(nested_if)  # recurse into else-if
        else:
            count += 1  # plain else block
    return count

def _count_switch_cases(self, switch_node) -> int:
    """Count switch_block_statement_group nodes — one per WHEN equivalent."""
    block = switch_node.child_by_field_name("body")
    if not block:
        return 0
    return sum(
        1 for c in block.children
        if c.type == "switch_block_statement_group"
    )
```

### 6.2 Repository Call Counting (EXEC SQL → repository calls)

Tree-sitter queries are static patterns compiled at parse time. Dynamic variable injection (e.g., `repo_var_pattern` from Pass 1 results) is NOT supported by tree-sitter's `#match?` predicate.

**Fix**: Implementation is two separate Python operations, not two chained tree-sitter queries:

```python
def _count_repo_calls(self, method_body_node, parse_result) -> int:
    """
    Pass 1: collect repository field names from the class declaration (Python set).
    Pass 2: filter method invocations in Python — no dynamic tree-sitter injection.
    """
    # Pass 1: extract repository variable names from class-level @Autowired fields
    repo_vars = {
        field.variable_name
        for field in parse_result.class_fields()
        if field.type_name.endswith("Repository")
    }

    # Pass 2: count invocations on those specific variables within this method
    count = 0
    for child in method_body_node.children:
        for invocation in self._find_invocations(child):
            if invocation.object_name in repo_vars:
                count += 1
    return count
```

`_find_invocations()` walks the subtree of a single statement node (not the full method body), keeping counting shallow.

### 6.3 Loop Counting (PERFORM → while/for)

Count only direct children of the method body block. Nested loops (e.g., a `for` inside a `while`) must not inflate the count.

**Concrete false positive prevented:** COBOL has 1 `PERFORM UNTIL` → Java has 1 `while` containing a `for` iterating a result list. The nested `for` is NOT a direct child of the method body block — `_count_loops()` returns 1. Correct.

```python
def _count_loops(self, method_body_node) -> int:
    """Count top-level loops only (direct children of method body block)."""
    return sum(
        1 for child in method_body_node.children
        if child.type in (
            "while_statement", "for_statement",
            "do_statement", "enhanced_for_statement"
        )
    )
```

### 6.4 Error Handler Counting (ON SIZE ERROR / INVALID KEY / AT END)

Four patterns counted independently. Each COBOL error handler branch must correspond to at least one of the four Java node types. Depth-limited to the method body's direct children for try-statements; catch clauses are extracted from within found try blocks.

```python
def _count_error_handlers(self, method_body_node) -> int:
    """
    Four patterns:
      1. catch_clause — within try_statement blocks (most common)
      2. throw_statement — direct child of method body
      3. Optional guard — isEmpty() / isPresent() check in an if_statement
      4. CICS switch(resp) — counted separately in _count_cics_handlers()
    """
    count = 0
    for child in method_body_node.children:

        # Pattern 1: catch blocks inside try statements
        if child.type == "try_statement":
            for catch in (c for c in child.children if c.type == "catch_clause"):
                body = catch.child_by_field_name("body")
                stmts = [c for c in body.children if c.type != "comment"]
                if len(stmts) == 0:
                    pass  # Empty catch — swallowed handler, not counted
                elif len(stmts) == 1 and self._is_log_only(stmts[0]):
                    pass  # Log-only catch with no rethrow/status update — swallowed
                else:
                    count += 1

        # Pattern 2: throw statement
        elif child.type == "throw_statement":
            count += 1

        # Pattern 3: Optional guard — if (result.isEmpty()) or !result.isPresent()
        elif child.type == "if_statement":
            condition = child.child_by_field_name("condition")
            if condition and self._is_optional_guard(condition):
                count += 1

    return count

def _is_optional_guard(self, condition_node) -> bool:
    """Returns True if condition is an isEmpty() or isPresent() check on an Optional."""
    for invocation in self._find_invocations(condition_node):
        if invocation.method_name in ("isEmpty", "isPresent"):
            return True
    return False
```

### 6.5 CICS Handler Counting (EXEC CICS → switch(resp) block)

Every `EXEC CICS` (non-RETURN) command in the COBOL IR requires a corresponding `switch(resp)` block in the Java method. Checked **independently** from the general error handler count — its absence is a `MISSING_CICS_HANDLER` defect regardless of what other error handling is present.

```python
def _count_cics_handlers(self, method_body_node) -> int:
    """
    Count switch statements whose condition is the identifier 'resp'.
    Matches: switch (resp) { case CicsResponseCode.NORMAL: ... }
    Does NOT match other switch statements — condition must be exactly 'resp'.
    """
    count = 0
    for child in method_body_node.children:
        if child.type != "switch_statement":
            continue
        condition = child.child_by_field_name("condition")
        if condition is None:
            continue
        # Unwrap parenthesized_expression → identifier
        inner = next(
            (c for c in condition.children if c.type == "identifier"), None
        )
        if inner and inner.text.decode("utf-8") == "resp":
            count += 1
    return count
```

**Naming dependency:** The query matches on the variable name `resp`. Gate B's prompt rules must enforce `resp` as the canonical CICS response variable name. If generated code uses a different name (e.g., `cicsResp`), this query misses it — log as a known limitation and enforce naming in Gate B.

## 7. Repair Prompt Templates

All prompts state "structural validation detected missing business logic" — not "the code compiled successfully." The compilation state is not part of the prompt context.

### 7.1 Branch Shortfall Prompt

```
Structural validation detected missing business logic in {method_name}.

COBOL EVALUATE in paragraph {paragraph_name} has {cobol_count} WHEN branches.
Java currently has {java_count} top-level branch(es).

Missing COBOL branches:
{missing_branch_details}

Add ONLY the missing branch(es) to the existing switch/if-else structure.
Do NOT regenerate the entire method. Do NOT remove existing branches.
Return the complete corrected method.
```

### 7.2 CICS Error Handler Prompt

```
Structural validation detected missing CICS response code handling in {method_name}.

COBOL paragraph {paragraph_name} contains EXEC CICS {command}.
Java has the repository/service call but no switch(resp) block.

{resp_context}

REQUIRED PATTERN:
    switch (resp) {
        case CicsResponseCode.NORMAL: break;
        case CicsResponseCode.NOTFND:
            throw new CobolCicsNotFoundException("{resource} not found");
        default:
            throw new CicsTransactionException("CICS {command} failed, RESP=" + resp);
    }

Add the switch(resp) block immediately after the CICS service call.
Return the complete corrected method.
```

Where `{resp_context}` is built from the Java AST before sending the prompt:
- If `resp` is present in the existing method: `"resp is already declared in this method — add the switch block after the CICS call."`
- If `resp` is absent: `"resp is NOT declared in this method. Declare it from the CICS service call return value before adding the switch block."`

### 7.3 SQL Call Shortfall Prompt

```
Structural validation detected missing repository call(s) in {method_name}.

COBOL paragraph {paragraph_name} contains {cobol_count} EXEC SQL statement(s).
Java currently has {java_count} repository call(s).

Missing SQL operations:
{missing_sql_details}

Add ONLY the missing repository call(s). Use the existing repository
field {repo_field_name}. Return the complete corrected method.
```

### 7.4 PERFORM Loop Shortfall Prompt

```
Structural validation detected a missing loop in {method_name}.

COBOL: PERFORM {paragraph_name} UNTIL {condition}
Expected: while loop with equivalent termination condition.

The target paragraph has {statement_count} statements — too large to inline.
Add a while loop implementing the PERFORM logic. Return the complete corrected method.
```

## 8. Integration Points

### 8.1 generator.py

Insert Gate D.5 after Gate C & D Pass 1 exits with Maven exit 0, before Phase 5.5 IdiomaticAgent:

```python
# In generator.py _generate_services_for_wave() or equivalent:

# Step 1: Gate B — LLM generation
service_code = self._generate_service(program_name, ...)

# Step 2: Gate C & D Pass 1 — compilation healing
# Guarantees syntactically valid Java before Gate D.5 runs
compilation_success = self._run_compilation_healing_pipeline(
    program_name, java_output_dir
)

# Step 3: Gate D.5 — structural validation (NEW)
if compilation_success:
    results_by_file = self.gate_d_integration.run_structural_completeness_check(
        program_name=program_name,
        java_output_dir=java_output_dir,
        ir_data=ir_data,
    )
    # results_by_file: Dict[java_file_path → StructuralCheckResult]
    any_failed = any(
        not r.passed and not r.parse_failed
        for r in results_by_file.values()
    )
    if any_failed:
        results_by_file = self.gate_d_integration.run_d5_correction_loop(
            program_name=program_name,
            java_output_dir=java_output_dir,
            ir_data=ir_data,
            check_results_by_file=results_by_file,
        )
    still_failing = any(
        not r.passed and not r.parse_failed
        for r in results_by_file.values()
    )
    if still_failing:
        self._mark_program_needs_review(program_name)

# Step 4: Phase 5.5 — IdiomaticAgent (after D.5)
self.idiomatic_agent.refactor(java_output_dir)

# Step 5: Gate C & D Pass 2 — catches Phase 5.5 errors AND D.5 correction errors
self._run_compilation_healing_pipeline(program_name, java_output_dir)
```

### 8.2 gate_d_integration.py

Add two methods. Results are mapped by file path — **never aggregated into a single object** — so the correction loop knows exactly which defects belong to which file.

> **Aggregation bug (fixed):** Merging all files' defects into a single `StructuralCheckResult` and passing it to a per-file correction loop causes cross-file defect injection. If `ProgramA` generates `ServiceOne.java` and `ServiceTwo.java`, and only `ServiceTwo` has a missing EVALUATE branch, `ServiceOne`'s correction loop would receive `ServiceTwo`'s defect and attempt to inject it — corrupting the wrong file. The fix is `Dict[str, StructuralCheckResult]` keyed by file path throughout.

```python
def run_structural_completeness_check(
    self,
    program_name: str,
    java_output_dir: str,
    ir_data: dict,
) -> Dict[str, StructuralCheckResult]:
    """
    Returns a dict mapping java_file_path → StructuralCheckResult.

    One StructuralCompletenessChecker instance per file. Results are NEVER
    merged — each file's defects remain scoped to that file so the correction
    loop can target the right file with the right defects.

    parse_failed files are included in the dict with parse_failed=True so the
    caller can distinguish SKIP from PASS. They are not treated as passing.
    """
    service_files = self._find_service_files(java_output_dir, program_name)
    results_by_file: Dict[str, StructuralCheckResult] = {}

    for java_file_path in service_files:
        checker = StructuralCompletenessChecker(
            ir_data=ir_data,
            java_ast_service=self.java_ast_service,
            config=self.config.get("gate_d5", {}),
        )
        result = checker.run_semantic_validation(program_name, java_file_path)
        if result.parse_failed:
            logger.warning(
                "PARSE_FAILURE program=%s file=%s — skipping structural check",
                program_name, java_file_path,
            )
        results_by_file[java_file_path] = result  # always stored, including parse_failed

    return results_by_file

def run_d5_correction_loop(
    self,
    program_name: str,
    java_output_dir: str,
    ir_data: dict,
    check_results_by_file: Dict[str, StructuralCheckResult],
) -> Dict[str, StructuralCheckResult]:
    """
    Runs the correction loop for each failing file independently.

    Each file's checker receives only that file's StructuralCheckResult —
    never another file's defects.
    """
    for java_file_path, check_result in check_results_by_file.items():
        if check_result.passed or check_result.parse_failed:
            continue  # clean or unparseable — skip

        checker = StructuralCompletenessChecker(
            ir_data=ir_data,
            java_ast_service=self.java_ast_service,
            config=self.config.get("gate_d5", {}),
        )
        check_results_by_file[java_file_path] = checker.run_correction_loop(
            program_name=program_name,
            java_file_path=java_file_path,
            check_result=check_result,
            llm_client=self.llm_client,
        )

    return check_results_by_file
```

## 9. Configuration

```yaml
generation:
  gate_d5:
    enabled: true
    compute_ratio: 0.8
    if_ratio: 0.9
    max_correction_rounds: 3
    skip_on_parse_failure: true
```

## 10. Testing Strategy

| Test Category | Coverage Target |
|---|---|
| Unit: statement classifier | All bucket assignments; PERFORM THRU → IGNORE |
| Unit: `_count_branches()` | if-else-if chains of depth 2, 3, 4; switch with N cases; nested ifs not counted |
| Unit: `_count_loops()` | while inside while not double-counted; for inside while not counted |
| Unit: `_count_repo_calls()` | Pass 1 + Pass 2 Python filter; non-repo invocations excluded |
| Unit: `_count_error_handlers()` | All 4 patterns; empty catch → not counted; log-only catch → not counted |
| Unit: `_count_cics_handlers()` | switch(resp) matched; other switch statements not matched |
| Unit: zero guard | `cobol_count = 0` → no defect, no division error |
| Unit: over-generation | `java_count > cobol_count` → no defect for EXACT_MATCH |
| Unit: PERFORM inlining | Step 0 size gate; specific setter match; EXEC CICS → always non-inlinable |
| Unit: aggregation | Two-file program → each file's result stays scoped to that file |
| Integration: known COBOL/Java pairs | Correct pair → passed; defective pair → correct defect type |
| Property: ratio computation | `cobol_count` in [0, 100], `java_count` in [0, 200] → no exceptions |
| Mock LLM: correction loop | Max rounds respected; parse_failed → loop exits; passed → loop exits early |

## 11. Dependencies

- `tree-sitter` + `tree-sitter-java` (already in repo)
- `JavaAstService` (existing, `core/java_ast_service.py`)
- `gate_d_integration.py` (existing, extended)
- `generator.py` (existing, extended)
- LLM client (existing, for correction prompts)

## 12. Known Limitations

1. **CICS inline check not supported.** Paragraphs containing `EXEC CICS` commands are never accepted as inlined. Blueprint dependency required for CICS-to-entity mapping is outside the checker's scope.
2. **`resp` variable name dependency.** The `_count_cics_handlers()` query matches on the literal identifier `resp`. Gate B's prompt rules must enforce this as the canonical CICS response variable name.
3. **Correction-round compilation errors not caught until Pass 2.** The correction loop does not re-compile between rounds. Gate C & D Pass 2 is the catchall — it is not optional.
4. **Per-method scope only.** Gate D.5 does not detect missing cross-method interactions (e.g., method A should call method B based on a PERFORM chain, but doesn't).
5. **Over-generation not flagged.** If Java has more branches or repository calls than COBOL, this is not a defect in Gate D.5. Address in Gate E behavioral testing.
6. **Service files only.** Gate D.5 does not run on entity, DTO, or repository files.

## 13. Open Questions

1. Should Gate D.5 run on entity/DTO files or only service files? (Current design: service files only)
2. Should the correction loop have a separate LLM budget from Gate D's main healing loop?
3. Should cursor-collapse detection be configurable per-program or global?
4. Should `parse_failed` programs be retried after Gate C & D Pass 2 cleans up syntax, or permanently skipped?
