# Design: Semantic Validation Gate (Gate D.5)

## 1. Overview

Gate D currently fires only on Maven compilation failures. Structural logic omissions that compile successfully — missing EVALUATE branches, dropped SQL calls, absent PERFORM loops, omitted CICS error handlers — pass through undetected. Gate D.5 is a structural completeness checker that runs after Gate C & D Pass 1 produce Maven exit 0, but before Phase 5.5 IdiomaticAgent transforms.

It classifies COBOL procedure-division statements into three buckets (Exact Match, Ratio Bounded, Ignore), extracts corresponding Java AST counts via tree-sitter, computes coverage ratios, and triggers targeted structural-diff LLM repair prompts for any shortfall — without blind regeneration.

### 1.1 Pipeline Position

```
Gate C & D Pass 1 (Maven exit 0)
        |
        v
  +-------------+
  |  Gate D.5   |  <- Structural Completeness Checker
  |  (new)      |
  +------+------+
         |
         v
  Phase 5.5 IdiomaticAgent
         |
         v
  Gate C & D Pass 2 (re-compile after D.5 + 5.5)
```

Gate C & D Pass 2 is NOT optional. It catches both Phase 5.5 errors AND any compilation errors introduced by Gate D.5 correction rounds (see S5.2).

## 2. Architecture

### 2.1 Module Layout

```
core/
  structural_completeness_checker.py   # Main checker module
  gate_d_integration.py                # Wiring (existing, extended)
  generator.py                         # Pipeline orchestration (existing, extended)
  java_ast_service.py                  # Tree-sitter Java parser (existing, reused)
```

Scope: One StructuralCompletenessChecker instance corresponds to exactly one program and one service Java file. The iteration over all service files happens in gate_d_integration.py, not inside the checker. The checker is stateless across programs — instantiate fresh per file.

### 2.2 Data Flow

```
IR data (COBOL statements)  --+
                               +-->  StructuralCompletenessChecker
Java source files (on disk) --+          |
                                         +-- classify_cobol_statements()
                                         +-- extract_java_ast_counts()
                                         +-- compute_coverage()
                                         +-- generate_verdict()
                                         +-- emit StructuralCheckResult
                                                  |
                                         +--------+--------+
                                         |                 |
                                      PASS              FAIL
                                    (proceed)     (correction loop)
                                                         |
                                                  build_repair_prompt()
                                                         |
                                                    LLM correction
                                                         |
                                                  re-check structure
                                                  (max N rounds)
```

## 3. Components

### 3.1 Statement Classifier

Classifies each COBOL procedure-division statement from IR into one of three buckets.

PERFORM THRU is not a loop. PERFORM PARA-A THRU PARA-B executes a range of paragraphs sequentially — it is not a loop construct. Only PERFORM UNTIL, PERFORM TIMES, and PERFORM VARYING are loops. THRU maps to sequential method calls (paraA(ctx); paraB(ctx);) which are not a structurally distinct countable node type. PERFORM THRU is classified as IGNORE.

| Bucket | COBOL Statement | Java Counterpart | Ratio |
|--------|----------------|-------------------|-------|
| EXACT_MATCH | EVALUATE | switch / if-else chain | 1:1 |
| EXACT_MATCH | EXEC SQL (non-cursor) | repository method call | 1:1 |
| EXACT_MATCH | PERFORM UNTIL / TIMES / VARYING (loop forms only) | while / for loop | 1:1 |
| EXACT_MATCH | ON SIZE ERROR / AT END / INVALID KEY | catch / throw / Optional guard | 1:1 |
| EXACT_MATCH | EXEC CICS (non-RETURN) — data access | repository or service call | 1:1 |
| EXACT_MATCH | EXEC CICS (non-RETURN) — error handling | switch(resp) block | 1:1 |
| RATIO_BOUNDED | COMPUTE | BigDecimal assignment | >= 0.8 |
| RATIO_BOUNDED | IF | if-branch | >= 0.9 |
| IGNORE | MOVE, DISPLAY, ACCEPT, STOP RUN, GOBACK, EXIT, PERFORM THRU | (no distinct structural element) | — |

### 3.2 Java AST Extractor

Uses JavaAstService (tree-sitter) to count structural elements in generated Java. All queries return all matches; the Python layer filters results and applies depth-limiting (see S6).

### 3.3 Coverage Computer

For each statement type per paragraph:

```python
if cobol_count == 0:
    continue  # Nothing to check — not a defect. Zero guard is mandatory.
coverage_ratio = java_count / cobol_count
```

Zero guard is mandatory. Dividing by zero occurs on every utility paragraph with no Bucket 1 statements. This is not an edge case — it is the normal path for many paragraphs.

Compare against threshold (1.0 for EXACT_MATCH, configurable for RATIO_BOUNDED). Produce ShortfallRecord for any gap.

Over-generation policy (EXACT_MATCH): Gate D.5 only detects under-generation — missing business logic. If Java has more branches or repository calls than COBOL has statements, this is not flagged. The LLM may legitimately add defensive null checks or Spring-idiomatic guards beyond the COBOL source. If over-generation becomes a concern, it should be addressed in Gate E behavioral testing, not here.

### 3.4 Correction Loop

On FAIL verdict:
1. Build targeted repair prompt with shortfall details + COBOL/Java context
2. Send to LLM for structural correction (add missing elements only)
3. Re-run structural checker on corrected code
4. Repeat up to max_correction_rounds (default: 3)

Important: The correction loop does NOT re-compile between rounds. If the LLM's structural correction introduces a compilation error, the structural checker re-runs on potentially broken code. Tree-sitter can parse broken Java and produces ERROR nodes which the depth-limited counting logic skips — so a correction-round error does not cause a false positive but is not caught until Gate C & D Pass 2. This is acceptable and documented.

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
    MISSING_PERFORM_LOOP    = "missing_perform_loop"
    MISSING_PERFORM_CONTENT = "missing_perform_content"
    MISSING_ERROR_HANDLER   = "missing_error_handler"
    MISSING_CICS_HANDLER    = "missing_cics_handler"
    LOW_COMPUTE_RATIO       = "low_compute_ratio"
    LOW_IF_RATIO            = "low_if_ratio"
    PARSE_FAILURE           = "parse_failure"

class Verdict(Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"
```

### 4.2 Result Dataclasses

```python
@dataclass
class StructuralDefect:
    defect_type: DefectType
    statement_type: str
    cobol_count: int
    java_count: int
    expected_ratio: float
    actual_ratio: float
    source_paragraphs: List[str]
    method_name: str
    missing_items: List[str]      # Human-readable description of missing constructs

@dataclass
class StructuralCheckResult:
    defects: List[StructuralDefect]
    passed: bool
    parse_failed: bool = False
    cursor_collapsed: bool = False
    perform_inlined: List[str] = field(default_factory=list)
```

### 4.3 PERFORM Inlining Resolution

When a COBOL PERFORM paragraph-name targets a paragraph missing from the Java output as a method call:

Step 0 — Size gate: If the missing target paragraph has > 3 IR statements, flag immediately as MISSING_PERFORM_LOOP — do not attempt content matching.

Step 1: Identify the N missing PERFORM targets from the IR (paragraphs with <= 3 statements only).

Step 2: For each missing target with <= 3 statements, extract the IR statement signatures.

Step 3: Search the calling Java method's AST for the specific content signatures:
- MOVE WS-FIELD-A TO WS-FIELD-B -> look for ctx.setWsFieldB(...) specifically — derived from the COBOL target field name via the standard camelCase naming rule. A generic "any setter exists" check produces false negatives.
- EXEC SQL -> look for a repository method call on the correct entity.
- PERFORM UNTIL/TIMES/VARYING -> look for a while or for loop.
- EXEC CICS -> not checked for inlining (see S4.4). Always flagged as MISSING_PERFORM_LOOP if method call absent.

Step 4: If all signatures found, classify as perform_inlined — not a defect.

Step 5: If any signature missing, classify as MISSING_PERFORM_CONTENT if a loop node exists, or MISSING_PERFORM_LOOP if it does not.

### 4.4 EXEC CICS Inline Restriction

Paragraphs containing EXEC CICS commands are never accepted as inlined, regardless of statement count. The CICS-to-repository mapping requires blueprint file_entity_map data not available inside the checker. Any paragraph with EXEC CICS missing as a method call is always flagged as MISSING_PERFORM_LOOP.

## 5. Module Design

### 5.1 StructuralCompletenessChecker

One instance per program per service file. Stateless across programs — instantiate fresh per file.

```python
class StructuralCompletenessChecker:
    def __init__(self, ir_data: dict, java_ast_service: JavaAstService,
                 config: Optional[dict] = None):
        self.ir_data = ir_data
        self.ast_service = java_ast_service
        self.config = config or {}
        self.compute_ratio_threshold = self.config.get("compute_ratio", 0.8)
        self.if_ratio_threshold = self.config.get("if_ratio", 0.9)
        self.max_correction_rounds = self.config.get("max_correction_rounds", 3)
```

run_semantic_validation() must treat parse_failed=True as a PARSE_FAILURE log + skip, not as a pass.

### 5.2 Correction Loop

The correction loop does not re-compile between rounds. Gate C & D Pass 2 catches both Phase 5.5 errors and correction-round errors. This is a known, documented limitation.

## 6. Tree-sitter Query Design

All counts are depth-limited to direct children of the method body block. Nested control flow must not inflate counts.

### 6.1 Branch Counting (EVALUATE -> switch/if-else)

Critical implementation requirement — two separate problems must be handled:

Problem A — if-else-if chains: In tree-sitter Java, else if is NOT a direct child of the method body block. It is a child of the else_clause of the parent if_statement. A 3-branch if/else-if/else has only 1 direct-child if_statement node. Counting direct children returns 1, not 3. The chain must be walked recursively.

Problem B — switch statements: A switch with 4 cases must count as 4 branches (one per switch_block_statement_group), not 1.

Three methods required:
1. _count_branches(method_body_node) -> int: Entry point. Sums if-chain count + switch-case count from direct children.
2. _count_if_chain(if_node) -> int: Recursively walks if/else-if/else chain via the alternative field. Each else-if adds 1, a final else adds 1.
3. _count_switch_cases(switch_node) -> int: Counts switch_block_statement_group child nodes. A switch with 4 cases returns 4, not 1.

### 6.2 Repository Call Counting (EXEC SQL -> repository calls)

Two separate Python operations (no dynamic tree-sitter variable injection):
- Pass 1: collect repository field names from the class declaration (Python set) — fields whose type ends with "Repository"
- Pass 2: filter method invocations in Python by object_name membership in the repo field set

### 6.3 Loop Counting (PERFORM -> while/for)

Count only direct children of the method body block: while_statement, for_statement, do_statement, enhanced_for_statement. Nested loops excluded.

### 6.4 Error Handler Counting (ON SIZE ERROR / INVALID KEY / AT END)

Four patterns counted independently:
1. catch_clause — within try_statement blocks. Empty catch or log-only catch with no rethrow is NOT counted.
2. throw_statement — direct child of method body.
3. Optional guard — isEmpty() / isPresent() check in an if_statement.
4. CICS switch(resp) — counted separately in _count_cics_handlers().

### 6.5 CICS Handler Counting (EXEC CICS -> switch(resp) block)

Every EXEC CICS (non-RETURN) command requires a corresponding switch(resp) block. Checked independently from general error handler count — its absence is a MISSING_CICS_HANDLER defect.

Method: _count_cics_handlers(method_body_node) -> int. Counts switch statements whose condition is the identifier resp. Does NOT match other switch statements.

Naming dependency: The query matches on the variable name resp. Gate B's prompt rules must enforce resp as the canonical CICS response variable name.

## 7. Repair Prompt Templates

All prompts state "structural validation detected missing business logic." The compilation state is not part of the prompt context. All prompts include "Do NOT remove existing code."

### 7.1 Branch Shortfall
Specify missing count, include COBOL EVALUATE source, "Do NOT remove existing branches." Uses missing_items for {missing_branch_details}.

### 7.2 CICS Error Handler
Extract actual resp variable from Java AST. If present: "resp is already declared — add the switch block." If absent: "resp is NOT declared — declare it from the CICS service call return value."

### 7.3 SQL Call Shortfall
Specify repo field name and missing operations. Uses missing_items for {missing_sql_details}.

### 7.4 PERFORM Loop Shortfall
Specify paragraph name, loop condition, statement count. Note target paragraph is too large to inline.

## 8. Integration Points

### 8.1 generator.py

Insert Gate D.5 after Gate C & D Pass 1 (Maven exit 0), before Phase 5.5 IdiomaticAgent:
1. Gate B — LLM generation
2. Gate C & D Pass 1 — compilation healing
3. Gate D.5 — structural validation (NEW)
4. Phase 5.5 — IdiomaticAgent
5. Gate C & D Pass 2 — catches Phase 5.5 + D.5 correction errors

### 8.2 gate_d_integration.py

Two methods added. Results mapped by file path — never aggregated into a single object.

Aggregation bug (fixed): Merging all files' defects into a single StructuralCheckResult causes cross-file defect injection. If ProgramA generates ServiceOne.java and ServiceTwo.java, and only ServiceTwo has a missing EVALUATE branch, ServiceOne's correction loop would receive ServiceTwo's defect and corrupt the wrong file. Fix: Dict[str, StructuralCheckResult] keyed by file path throughout.

run_structural_completeness_check() returns Dict[str, StructuralCheckResult]. One checker instance per file. Results NEVER merged. parse_failed files included with parse_failed=True.

run_d5_correction_loop() runs correction for each failing file independently. Each file's checker receives only that file's StructuralCheckResult.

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
| Unit: statement classifier | All bucket assignments; PERFORM THRU -> IGNORE |
| Unit: _count_branches() | if-else-if chains depth 2,3,4; switch with N cases; nested ifs not counted |
| Unit: _count_loops() | while inside while not double-counted; for inside while not counted |
| Unit: _count_repo_calls() | Pass 1 + Pass 2 Python filter; non-repo invocations excluded |
| Unit: _count_error_handlers() | All 4 patterns; empty catch not counted; log-only catch not counted |
| Unit: _count_cics_handlers() | switch(resp) matched; other switch not matched |
| Unit: zero guard | cobol_count = 0 -> no defect, no division error |
| Unit: over-generation | java_count > cobol_count -> no defect for EXACT_MATCH |
| Unit: PERFORM inlining | Step 0 size gate; specific setter match; EXEC CICS always non-inlinable |
| Unit: aggregation | Two-file program -> each file's result stays scoped |
| Integration: known pairs | Correct pair -> passed; defective pair -> correct defect type |
| Property: ratio computation | cobol_count in [0,100], java_count in [0,200] -> no exceptions |
| Mock LLM: correction loop | Max rounds respected; parse_failed -> exits; passed -> exits early |

## 11. Dependencies

- tree-sitter + tree-sitter-java (already in repo)
- JavaAstService (existing, core/java_ast_service.py)
- gate_d_integration.py (existing, extended)
- generator.py (existing, extended)
- LLM client (existing, for correction prompts)

## 12. Known Limitations

1. CICS inline check not supported. Paragraphs containing EXEC CICS are never accepted as inlined.
2. resp variable name dependency. _count_cics_handlers() matches on literal identifier resp.
3. Correction-round compilation errors not caught until Pass 2. Correction loop does not re-compile between rounds.
4. Per-method scope only. Does not detect missing cross-method interactions.
5. Over-generation not flagged. More Java than COBOL is not a defect here.
6. Service files only. Does not run on entity, DTO, or repository files.

## 13. Open Questions

1. Should Gate D.5 run on entity/DTO files or only service files? (Current design: service files only)
2. Should the correction loop have a separate LLM budget from Gate D's main healing loop?
3. Should cursor-collapse detection be configurable per-program or global?
4. Should parse_failed programs be retried after Gate C & D Pass 2 cleans up syntax, or permanently skipped?
