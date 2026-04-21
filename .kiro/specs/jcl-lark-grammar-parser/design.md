# Design Document — JCL Lark Grammar Parser

## Overview

This design replaces the handwritten 5-phase regex parser in `jcl_plugin.py` with a formal Lark grammar-based parser derived from the Zowe BNF reference. The new parser lives in a self-contained `jcl_parser/` package under `backend_conversion_engine/` and produces the same typed AST nodes (`JclJob`, `JclStep`, `JclDD`) consumed by the Spring Batch code generation pipeline.

The architecture separates concerns into a preprocessing stage (continuation assembly, column handling), a grammar parsing stage (Lark EARLEY parser), a tree transformation stage (AST construction), and post-parse resolution stages (symbol substitution, PROC inlining, INCLUDE expansion). The existing regex parser becomes a silent fallback when the `lark` package is unavailable or when the grammar parser encounters an unrecoverable error.

Key design decisions:
- **Lark with Earley parser**: Earley handles the ambiguous, context-sensitive nature of JCL (column-dependent semantics, optional fields) without requiring a separate lexer. The preprocessor normalizes column artifacts before the grammar sees them.
- **Preprocessor-first architecture**: Rather than encoding column-sensitive rules in the grammar (as the Zowe flex lexer does with ~40 states), we preprocess raw JCL into clean logical statements. This keeps the Lark grammar declarative and maintainable.
- **Additive AST extension**: New node types (`JclProc`, `JclSet`, `JclIf`, `JclInclude`, `JclConcatDD`, `JclJesControl`) are added alongside existing types. Existing fields are never removed or renamed.

## Architecture

### Module Layout

```
code-converter-cobol-java/backend_conversion_engine/jcl_parser/
├── __init__.py           # Public API: parse_jcl(source, **opts) -> ParseResult
├── preprocessor.py       # Continuation assembly, comment stripping, line mapping
├── grammar.lark          # ~700-line Lark grammar for JCL statements
├── parser.py             # Lark parser wrapper with error recovery
├── transformer.py        # Lark Transformer → typed AST nodes
├── symbol_table.py       # SET/PROC parameter scoped resolution
├── proc_resolver.py      # PROC body inlining with overrides
├── include_resolver.py   # INCLUDE MEMBER= expansion with cycle detection
├── ast.py                # Typed AST node dataclasses
├── printer.py            # Pretty printer for round-trip verification
└── tests/
    ├── __init__.py
    ├── conftest.py        # Shared fixtures, Hypothesis strategies
    ├── test_preprocessor.py
    ├── test_parser.py
    ├── test_transformer.py
    ├── test_symbol_table.py
    ├── test_proc_resolver.py
    ├── test_include_resolver.py
    ├── test_printer.py
    ├── test_round_trip.py # Property-based round-trip tests
    └── corpus/            # Real-world JCL samples (Req 13)
```

### Data Flow Pipeline

```mermaid
flowchart TD
    A[Raw JCL Source<br/>UTF-8 text] --> B[Preprocessor]
    B -->|Logical statements<br/>+ line map| C[Lark Parser]
    C -->|Lark Tree| D[Transformer]
    D -->|Typed AST nodes| E[Symbol Table]
    E -->|Resolved symbols| F[PROC Resolver]
    F -->|Inlined PROCs| G[INCLUDE Resolver]
    G -->|Expanded AST| H[ParseResult]

    B2[Regex Fallback] -.->|On Lark failure| H

    style B2 stroke-dasharray: 5 5
```

The pipeline is strictly sequential. Each stage receives the output of the previous stage and produces an enriched result. If the Lark parser fails on the entire input, the fallback regex parser is invoked instead. If individual statements fail, the Lark parser emits `TODO_Marker` nodes and continues.

### Integration with JclDialectPlugin

The existing `JclDialectPlugin.parse()` method is modified to:

1. Attempt `jcl_parser.parse_jcl(source, ...)` first
2. Convert the `ParseResult` into the existing `{"jobs": Dict[str, JclJob]}` format
3. On `ImportError` (lark not installed) or `Exception` from the grammar parser, fall back to the existing 5-phase regex parser
4. Log telemetry: parser used, source size, duration, fallback reason

```python
# In jcl_plugin.py — modified parse() method
def parse(self, cobol_source, program_name, *, wave_type=None, ...):
    self._enforce_wave_type(wave_type)
    try:
        from backend_conversion_engine.jcl_parser import parse_jcl
        result = parse_jcl(cobol_source, proc_library=proc_library, ...)
        return self._convert_parse_result(result)
    except ImportError:
        logger.info("[JCL] lark not installed — using regex fallback")
    except Exception as exc:
        logger.warning("[JCL] Lark parser failed: %s — using regex fallback", exc)
    return self._regex_parse(cobol_source, program_name, ...)
```

## Components and Interfaces

### 1. Public API (`__init__.py`)

```python
@dataclass
class ParseResult:
    jobs: List[JclJob]
    procs: List[JclProc]
    warnings: List[ParseWarning]
    todo_markers: List[TodoMarker]
    line_map: Dict[int, List[int]]  # logical line → source lines

def parse_jcl(
    source: str,
    *,
    proc_library: Optional[Dict[str, str]] = None,
    include_search_paths: Optional[List[Path]] = None,
    unresolved_symbol_policy: str = "warn_preserve",  # error | warn_preserve | warn_todo
    system_symbols: Optional[Set[str]] = None,
    max_proc_depth: int = 15,
    max_include_depth: int = 15,
    max_instream_bytes: int = 10 * 1024 * 1024,
) -> ParseResult: ...
```

### 2. Preprocessor (`preprocessor.py`)

```python
@dataclass
class LogicalStatement:
    text: str                    # Assembled single-line statement
    source_lines: List[int]      # Original 1-based line numbers
    inline_comment: Optional[str]
    statement_type: str          # "statement" | "jes_control" | "null"

@dataclass
class InstreamBlock:
    content: str                 # Verbatim instream data
    source_lines: List[int]
    delimiter: str               # "/*", "//", or custom DLM=xx
    spooled_path: Optional[Path] # Set if block exceeded memory threshold

@dataclass
class PreprocessResult:
    statements: List[LogicalStatement]
    instream_blocks: Dict[int, InstreamBlock]  # keyed by statement index
    line_map: Dict[int, List[int]]
    full_line_comments: List[Tuple[int, str]]  # (line_no, text)

def preprocess(source: str, *, max_instream_bytes: int = 10_485_760) -> PreprocessResult: ...
```

**Algorithm — Continuation Assembly:**

1. Split source into physical lines. Track 1-based line numbers.
2. For each line:
   - If columns 1–3 are `//*` → full-line comment; skip.
   - If columns 1–2 are `/*` → JES control statement; emit as-is.
   - If columns 1–2 are `//` and rest is blank → null statement.
   - Strip columns 73–80 (sequence numbers) from non-instream lines.
   - If currently inside an instream block, accumulate verbatim until delimiter.
   - If previous logical statement is pending continuation:
     - Verify `//` in columns 1–2 and blanks through column 3.
     - Extract continued content starting between columns 4–16.
     - Append to current logical statement.
   - Otherwise, start a new logical statement.
   - Detect continuation: trailing comma before column 72, or non-blank in column 72.
   - Detect quoted string spanning lines: open quote without close before column 72.
3. Extract in-statement comments (text after operands separated by space).
4. Detect instream data triggers (`DD *`, `DD DATA`, `DLM=xx`) and switch to verbatim capture mode.

### 3. Lark Grammar (`grammar.lark`)

The grammar is structured in layers matching the Zowe BNF but adapted for Lark syntax:

```
// Top-level
jcl_file: statement*

statement: job_stmt | exec_stmt | dd_stmt | set_stmt
         | proc_stmt | pend_stmt | include_stmt | jcllib_stmt
         | if_stmt | null_stmt | jes_control_stmt

// JOB statement
job_stmt: NAME "JOB" params?
exec_stmt: NAME "EXEC" params?
dd_stmt: NAME? "DD" params?
set_stmt: NAME? "SET" set_assignments
proc_stmt: NAME? "PROC" proc_defaults?
pend_stmt: NAME? "PEND"
include_stmt: NAME? "INCLUDE" "MEMBER" "=" member_name
jcllib_stmt: NAME? "JCLLIB" "ORDER" "=" jcllib_order
if_stmt: NAME? "IF" if_condition "THEN" statement* else_clause? "ENDIF"
null_stmt: // empty

// Parameters
params: param ("," param)*
param: key_value_param | positional_param
key_value_param: PARAM_KEY "=" param_value
positional_param: param_value
param_value: string | tuple | symbolic_ref | temp_dsn_ref | SIMPLE_VALUE
tuple: "(" tuple_inner? ")"
tuple_inner: tuple_element ("," tuple_element)*
tuple_element: key_value_param | param_value
string: "'" STRING_CONTENT "'"
symbolic_ref: "&" SYMBOL_NAME "."?
temp_dsn_ref: "&&" SYMBOL_NAME

// IF/THEN/ELSE
if_condition: if_expr (LOGICAL_OP if_expr)*
if_expr: NOT? (if_comparison | "(" if_condition ")")
if_comparison: if_operand REL_OP if_operand
if_operand: step_ref "." property | NUMERIC | step_ref
step_ref: NAME ("." NAME)?

// Terminals
NAME: /[A-Z@#$][A-Z0-9@#$]{0,7}/i
PARAM_KEY: /[A-Z@#$][A-Z0-9@#$]*/i
SIMPLE_VALUE: /[^\s,='()]+/
STRING_CONTENT: /([^']|'')*/ 
SYMBOL_NAME: /[A-Z@#$][A-Z0-9@#$]{0,7}/i
NUMERIC: /[0-9]+/
STEP_OVERRIDE_NAME: NAME "." NAME
```

**Key grammar design decisions:**

- **Earley parser**: Handles ambiguity in JCL parameter parsing (positional vs keyword, unquoted values containing special characters) without backtracking failures.
- **No column logic in grammar**: The preprocessor has already assembled continuation lines and stripped sequence numbers. The grammar operates on clean logical statements.
- **Instream data handled externally**: Instream blocks are captured by the preprocessor and attached to DD nodes post-parse, not parsed by the grammar.
- **Step override names**: `STEP.DDNAME` in the name field is parsed as a dotted name, matching the Zowe BNF `OPERATOR_FULL_NAME` rule.

### 4. Transformer (`transformer.py`)

A Lark `Transformer` subclass that converts the parse tree into typed AST nodes:

```python
class JclTransformer(Transformer):
    def job_stmt(self, items) -> JclJob: ...
    def exec_stmt(self, items) -> JclStep: ...
    def dd_stmt(self, items) -> JclDD: ...
    def set_stmt(self, items) -> JclSet: ...
    def proc_stmt(self, items) -> JclProc: ...
    def include_stmt(self, items) -> JclInclude: ...
    def if_stmt(self, items) -> JclIf: ...
    def jes_control_stmt(self, items) -> JclJesControl: ...
    def params(self, items) -> Dict[str, Any]: ...
    def tuple(self, items) -> List[Any]: ...
    def string(self, items) -> str: ...
    def symbolic_ref(self, items) -> SymbolicRef: ...
```

### 5. Symbol Table (`symbol_table.py`)

```python
class SymbolScope:
    """A single scope level in the symbol table."""
    parent: Optional[SymbolScope]
    bindings: Dict[str, str]

class SymbolTable:
    """Scoped symbol resolution for JCL symbolic variables."""
    
    def push_scope(self, defaults: Dict[str, str] = None) -> None: ...
    def pop_scope(self) -> None: ...
    def define(self, name: str, value: str) -> None: ...
    def resolve(self, name: str) -> Optional[str]: ...
    def substitute(self, text: str) -> str: ...
```

**Scoping model:**
- Global scope: SET statements at job level
- PROC scope: pushed when entering a PROC invocation, popped on exit
- Override precedence: EXEC overrides > PROC defaults > global SET
- Period delimiter: `&NAME.` consumes exactly one period; `&NAME..X` → `[value].X`
- System symbols (`&YYMMDD`, `&SYSUID`, etc.) and temp DSN refs (`&&NAME`) pass through unchanged
- Unresolved symbols follow the configured policy (error / warn_preserve / warn_todo)

### 6. PROC Resolver (`proc_resolver.py`)

```python
class ProcResolver:
    def __init__(
        self,
        proc_library: Dict[str, str],
        symbol_table: SymbolTable,
        max_depth: int = 15,
    ): ...
    
    def resolve(self, exec_node: JclStep, ast: List[AstNode]) -> List[AstNode]:
        """Inline PROC body at the EXEC point, applying overrides."""
        ...
```

**Algorithm:**
1. When an EXEC references a PROC (no `PGM=`, positional name matches a known PROC, or explicit `PROC=`):
   a. Look up PROC body from inline definitions first, then JCLLIB-specified libraries.
   b. Push a new symbol scope with PROC defaults.
   c. Apply EXEC parameter overrides into the scope.
   d. Parse the PROC body through the full pipeline (preprocess → parse → transform).
   e. Apply step-override DD references from the calling EXEC.
   f. Insert the resolved steps at the EXEC point.
   g. Pop the symbol scope.
2. Track call stack for cycle detection. If a PROC name appears in the current call stack, halt and emit `TODO_Marker`.
3. If nesting exceeds `max_depth` (default 15), halt and emit `TODO_Marker`.
4. Each invocation of the same PROC gets an independent symbol scope.

### 7. INCLUDE Resolver (`include_resolver.py`)

```python
class IncludeResolver:
    def __init__(
        self,
        search_paths: List[Path],
        max_depth: int = 15,
    ): ...
    
    def resolve(self, ast: List[AstNode]) -> List[AstNode]:
        """Expand INCLUDE MEMBER= directives in-place."""
        ...
```

**Algorithm:**
1. Walk the AST looking for `JclInclude` nodes.
2. For each INCLUDE:
   a. Search `JCLLIB ORDER=` paths (in declared order), then default search paths.
   b. Read the member source.
   c. Parse it through the full pipeline.
   d. Replace the INCLUDE node with the parsed statements.
   e. Update line mappings to reflect the expansion.
3. Track visited members in a set. If a member appears again in the current chain, halt and emit `TODO_Marker` (circular include).
4. If nesting exceeds `max_depth`, halt and emit `TODO_Marker`.

### 8. Pretty Printer (`printer.py`)

```python
def print_jcl(nodes: List[AstNode]) -> str:
    """Format AST nodes back into syntactically valid JCL source."""
    ...
```

**Rules:**
- Name field right-padded to column 3 (after `//`).
- Operation keyword starts at column 12 (or after name + space).
- Parameters start after operation + space.
- If a parameter would extend past column 71, emit a continuation: end current line with comma, next line starts with `//` + blanks + continued content at column 16.
- Preserve in-statement comments.
- Quoted strings with embedded `''` are preserved.


## Data Models

### AST Node Hierarchy

All AST nodes extend a common base and are defined as frozen dataclasses for immutability after construction.

```python
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

@dataclass
class SourceLocation:
    """Maps an AST node back to original source."""
    line: int                    # 1-based logical line
    source_lines: List[int]      # Original physical lines
    source_member: Optional[str] # INCLUDE member name, if expanded

@dataclass
class TodoMarker:
    """Sentinel for unresolvable constructs."""
    kind: str                    # "unresolved_proc" | "unresolved_include" | "parse_error" | ...
    reason: str
    original_text: str
    source_line: int
    source_member: Optional[str] = None

@dataclass
class AstNode:
    """Base for all JCL AST nodes."""
    location: Optional[SourceLocation] = None
    inline_comment: Optional[str] = None

# --- Existing types (preserved for backward compatibility) ---

@dataclass
class JclDD(AstNode):
    dd_name: str = ""
    dsn: Optional[str] = None
    disp: Optional[str] = None
    sysout: Optional[str] = None
    space: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)       # NEW: all parsed params
    instream_data: Optional[str] = None                         # NEW: verbatim instream content
    instream_delimiter: Optional[str] = None                    # NEW: DLM= value

@dataclass
class JclStep(AstNode):
    step_name: str = ""
    pgm: Optional[str] = None
    proc: Optional[str] = None
    dd_statements: List[JclDD] = field(default_factory=list)
    cond: Optional[str] = None
    parm: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)       # NEW: all parsed params
    overrides: List['JclDD'] = field(default_factory=list)      # NEW: step-override DDs

@dataclass
class JclJob(AstNode):
    job_name: str = ""
    job_class: str = "A"
    steps: List[JclStep] = field(default_factory=list)
    symbolic_vars: Dict[str, str] = field(default_factory=dict)
    accounting: Optional[str] = None                            # NEW: positional accounting info
    params: Dict[str, Any] = field(default_factory=dict)       # NEW: all parsed params

# --- New types (additive, all fields Optional or defaulted) ---

@dataclass
class JclProc(AstNode):
    proc_name: str = ""
    defaults: Dict[str, str] = field(default_factory=dict)
    body: List[AstNode] = field(default_factory=list)

@dataclass
class JclSet(AstNode):
    assignments: Dict[str, str] = field(default_factory=dict)

@dataclass
class JclIf(AstNode):
    condition_text: str = ""
    referenced_steps: List[str] = field(default_factory=list)   # Step names in condition
    predicate_kind: Optional[str] = None                        # "RC" | "ABEND" | "RUN" | "NOT_RUN"
    then_body: List[AstNode] = field(default_factory=list)
    else_body: List[AstNode] = field(default_factory=list)

@dataclass
class JclInclude(AstNode):
    member_name: str = ""
    resolved: bool = False
    expanded_body: List[AstNode] = field(default_factory=list)

@dataclass
class JclConcatDD(AstNode):
    """A DD with blank name field, concatenated to the preceding named DD."""
    dd: JclDD = field(default_factory=JclDD)

@dataclass
class JclJesControl(AstNode):
    """Opaque JES2/JES3 control statement."""
    verb: str = ""               # "JOBPARM" | "OUTPUT" | "ROUTE" | etc.
    original_text: str = ""

@dataclass
class JclJcllib(AstNode):
    order: List[str] = field(default_factory=list)

@dataclass
class JclNull(AstNode):
    pass
```

### Relationship to Existing Types

The existing `JclJob`, `JclStep`, and `JclDD` dataclasses in `jcl_plugin.py` are the canonical types consumed by `_generate_job_configuration()` and the rest of the Spring Batch pipeline. The new AST types in `jcl_parser/ast.py` extend these with additional fields:

- All new fields default to `None` or empty collections → existing code that only reads `job_name`, `steps`, `pgm`, `dd_name`, `dsn`, `disp`, `sysout`, `space` continues to work unchanged.
- The `parse_jcl()` return value includes a `jobs` list of `JclJob` instances that are drop-in compatible with the existing plugin's output format.
- A thin adapter in `JclDialectPlugin._convert_parse_result()` maps the new `ParseResult` to the existing `{"jobs": Dict[str, JclJob]}` dict format.

### ParseWarning Model

```python
@dataclass
class ParseWarning:
    code: str          # "W001" | "W002" | ...
    message: str
    line: int
    severity: str      # "warning" | "info"
```

Warning codes:
- `W001`: Unresolved symbolic variable (when policy is `warn_preserve`)
- `W002`: PROC not found in library
- `W003`: INCLUDE member not found
- `W004`: Instream data spooled to disk (exceeded memory threshold)
- `W005`: Statement parse failure (individual statement, not fatal)


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

The following properties were derived from the acceptance criteria in the requirements document. Each property is universally quantified and suitable for property-based testing with the Hypothesis framework. Criteria that are not amenable to PBT (smoke tests, integration benchmarks, process requirements) are covered by example-based tests in the Testing Strategy section.

### Property 1: Parse–Print Round-Trip

*For any* valid JCL AST (a list of `AstNode` instances representing a syntactically valid JCL stream), printing the AST via `print_jcl()` and then parsing the result via the full pipeline (preprocess → parse → transform) SHALL produce an AST that is structurally equivalent to the original, including parameter values, in-statement comments, and node ordering.

**Validates: Requirements 2.21, 3.1, 3.3, 3.4**

### Property 2: Continuation Assembly

*For any* JCL source containing continuation lines — whether triggered by a trailing comma before column 72 or by a non-blank character in column 72 — the preprocessor SHALL merge the continuation line into the preceding logical statement, producing a single `LogicalStatement` whose `text` contains the combined operand content and whose `source_lines` spans all contributing physical lines.

**Validates: Requirements 1.2, 1.3**

### Property 3: Instream Data Verbatim Preservation

*For any* instream data block (following `DD *`, `DD DATA`, or `DD DATA,DLM=xx`), the preprocessor SHALL preserve the block content byte-for-byte without applying continuation assembly, sequence number stripping, or any other transformation. The captured content in the AST's `instream_data` field SHALL equal the original source lines within the block boundaries.

**Validates: Requirements 1.5, 2.10, 2.14**

### Property 4: Sequence Number Stripping

*For any* non-instream JCL source line that has content in columns 73–80, the preprocessor SHALL produce a logical statement whose `text` contains only the content from columns 1–72 (or fewer if the line is shorter). The stripped columns SHALL NOT appear in any assembled logical statement.

**Validates: Requirements 1.6**

### Property 5: Full-Line Comment Exclusion

*For any* JCL source line beginning with exactly `//*` in columns 1–3, the preprocessor SHALL classify it as a full-line comment and exclude it from the list of assembled logical statements. Lines beginning with `// *` (space before asterisk) or `//` alone SHALL NOT be classified as full-line comments.

**Validates: Requirements 1.7**

### Property 6: Line Mapping Consistency

*For any* JCL source processed by the preprocessor, every `LogicalStatement` in the output SHALL have a non-empty `source_lines` list, every line number in `source_lines` SHALL be a valid 1-based index into the original source, and the union of all `source_lines` across all logical statements SHALL cover every non-comment, non-blank source line exactly once.

**Validates: Requirements 1.8**

### Property 7: Statement Parsing Produces Correctly-Typed AST

*For any* valid JCL source containing a mix of JOB, EXEC, DD, SET, PROC/PEND, INCLUDE, JCLLIB, and IF/THEN/ELSE/ENDIF statements, parsing SHALL produce an ordered list of AST nodes where: each node is an instance of the correct dataclass type for its statement kind, the node order matches the source statement order, and all required fields (names, operation keywords, parameter keys) are populated.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 4.1, 4.2**

### Property 8: Nested Tuple Parsing Preserves Structure

*For any* JCL parameter value containing nested parenthesized tuples (to arbitrary depth up to 5), parsing SHALL produce a nested list structure in the AST that preserves the original nesting depth, element count at each level, and element values (including mixed positional and keyword elements).

**Validates: Requirements 2.16**

### Property 9: Quoted String Escape Round-Trip

*For any* string value containing embedded `''` escape sequences, parsing the quoted string and then printing it back SHALL produce a string identical to the original. The parser SHALL correctly unescape `''` to `'` in the AST value, and the printer SHALL re-escape `'` to `''` in the output.

**Validates: Requirements 2.17**

### Property 10: Printed Lines Respect Column 71

*For any* AST node printed by `print_jcl()`, every line in the output SHALL have at most 71 characters of content (excluding the continuation indicator). When a parameter value would cause a line to exceed this limit, the printer SHALL emit a properly formatted continuation line.

**Validates: Requirements 3.2**

### Property 11: Symbol Table Scoping

*For any* sequence of symbol table operations (push_scope, define, resolve, pop_scope), `resolve(name)` SHALL return the value from the innermost scope that defines `name`. When a PROC scope is pushed with overrides on top of defaults, the overrides SHALL take precedence within that scope. After `pop_scope()`, the overrides and defaults from the popped scope SHALL no longer be visible.

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 12: Symbolic Variable Period Delimiter Consumption

*For any* symbolic variable reference `&NAME` followed by zero, one, or two periods, the symbol table's `substitute()` method SHALL consume exactly one period as the variable terminator (if present). Specifically: `&NAME` resolves to `[value]`, `&NAME.` resolves to `[value]` (period consumed), and `&NAME..X` resolves to `[value].X` (first period consumed, second preserved).

**Validates: Requirements 5.4**

### Property 13: System Symbol and Temporary DSN Passthrough

*For any* text containing temporary dataset references (`&&NAME`) or recognized system symbols (`&YYMMDD`, `&SYSUID`, etc.), the symbol table's `substitute()` method SHALL pass these references through unchanged, regardless of whether other symbolic variables in the same text are resolved.

**Validates: Requirements 5.5**

### Property 14: PROC Resolution with Overrides

*For any* EXEC statement that references a known PROC (by positional name or `PROC=`), the PROC resolver SHALL inline the PROC body at the EXEC point, apply parameter overrides from the EXEC statement into the PROC's symbol scope, and apply step-override DD references. The resulting AST SHALL contain the PROC's steps with all symbolic variables resolved using the override values.

**Validates: Requirements 6.1, 6.2**

### Property 15: PROC Invocation Scope Independence

*For any* JCL stream that invokes the same PROC multiple times with different override parameters, each invocation SHALL maintain an independent symbol scope. Overrides from one invocation SHALL NOT affect the resolved values in another invocation of the same PROC.

**Validates: Requirements 6.5**

### Property 16: Expansion Depth Protection

*For any* PROC or INCLUDE chain that exceeds the configured maximum nesting depth (default 15), or that contains a cycle (a PROC/member appearing in its own expansion chain), the resolver SHALL halt expansion of that branch, emit a `TODO_Marker`, and NOT enter infinite recursion. The resolver SHALL complete and return a result containing the TODO_Marker.

**Validates: Requirements 6.4, 7.4**

### Property 17: Error Recovery Continues Parsing

*For any* JCL source containing a mix of valid and syntactically invalid statements, the parser SHALL produce AST nodes for all valid statements and `TODO_Marker` nodes for all invalid statements. The count of AST nodes plus TODO_Markers SHALL equal the total number of logical statements in the input.

**Validates: Requirements 9.2**

### Property 18: IF Construct Semantics

*For any* IF/THEN/ELSE/ENDIF construct, the parser SHALL produce a `JclIf` node that captures: all step names referenced in the condition, the predicate kind (RC, ABEND, RUN, NOT_RUN), a `then_body` list of nested AST nodes, and an `else_body` list (possibly empty). For nested IF constructs, the body lists SHALL recursively contain `JclIf` nodes.

**Validates: Requirements 11.1, 11.2, 11.3**

### Property 19: AST Schema Additivity

*For any* new AST node type introduced by the Lark parser (`JclProc`, `JclSet`, `JclIf`, `JclInclude`, `JclConcatDD`, `JclJesControl`, `JclJcllib`, `JclNull`), the node SHALL be constructable with no arguments beyond defaults, and all fields SHALL default to `None` or an empty collection. Existing node types (`JclJob`, `JclStep`, `JclDD`) SHALL retain all original fields with their original types and defaults.

**Validates: Requirements 14.1**


## Error Handling

### Error Categories

| Category | Severity | Behavior |
|----------|----------|----------|
| **Statement parse failure** | Warning | Emit `TODO_Marker`, continue parsing remaining statements |
| **Unresolved symbolic variable** | Configurable | `error`: raise; `warn_preserve`: keep `&NAME` literal + warning; `warn_todo`: emit TODO_Marker |
| **PROC not found** | Warning | Emit `TODO_Marker` with `kind="unresolved_proc"` |
| **INCLUDE member not found** | Warning | Emit `TODO_Marker` with `kind="unresolved_include"` |
| **Recursive PROC/INCLUDE** | Error | Halt branch expansion, emit `TODO_Marker` with `kind="cycle_detected"` |
| **Depth limit exceeded** | Error | Halt branch expansion, emit `TODO_Marker` with `kind="depth_exceeded"` |
| **Expansion size exceeded** | Error | Halt expansion, emit `TODO_Marker` with `kind="expansion_limit"` |
| **Instream memory threshold** | Warning | Spool to temp file, emit `ParseWarning` with code `W004` |
| **Lark ImportError** | Info | Fall back to regex parser silently |
| **Lark unexpected exception** | Warning | Log exception, fall back to regex parser |

### Error Reporting Format

All parse errors include:
- **Original source line number** (mapped through the preprocessor's line map)
- **Column position** (when available from Lark)
- **Expected tokens** (from Lark's error recovery)
- **Actual token** (the token that caused the failure)
- **Source member** (if the error is in an INCLUDE-expanded section)

```python
@dataclass
class ParseError:
    message: str
    line: int              # Original source line (1-based)
    column: Optional[int]  # Column position (1-based), if available
    expected: List[str]    # Expected token types
    actual: Optional[str]  # Actual token text
    source_member: Optional[str]  # INCLUDE member name, if applicable
```

### Fallback Strategy

The fallback from Lark to regex is transparent to callers:

1. `JclDialectPlugin.parse()` attempts `jcl_parser.parse_jcl()`.
2. On `ImportError` → regex fallback (lark not installed).
3. On any `Exception` from the Lark pipeline → log the error with full traceback, invoke the existing 5-phase regex parser.
4. The return format is identical regardless of which parser was used.
5. Telemetry logs record which parser was used, enabling monitoring of fallback frequency.

### TODO_Marker Schema

```python
@dataclass
class TodoMarker:
    kind: str              # Enumerated: "parse_error" | "unresolved_proc" | "unresolved_include" |
                           #             "unresolved_symbol" | "cycle_detected" | "depth_exceeded" |
                           #             "expansion_limit" | "unsupported_construct"
    reason: str            # Human-readable explanation
    original_text: str     # The original JCL text that triggered the marker
    source_line: int       # Original source line number (1-based)
    source_member: Optional[str] = None  # INCLUDE member name, if applicable
```

## Testing Strategy

### Dual Testing Approach

The testing strategy combines property-based tests (for universal correctness guarantees) with example-based tests (for specific scenarios, edge cases, and integration points).

### Property-Based Tests (Hypothesis)

Each correctness property from the design document is implemented as a Hypothesis property test with a minimum of 100 iterations. Tests are tagged with the property they validate.

**Library:** [Hypothesis](https://hypothesis.readthedocs.io/) (already used in the project — `.hypothesis/` directory exists at workspace root)

**Configuration:**
```python
from hypothesis import given, settings, HealthCheck

@settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
```

**Tag format:** `# Feature: jcl-lark-grammar-parser, Property N: <property_text>`

**Hypothesis Strategies (custom generators):**

The test suite defines custom Hypothesis strategies for generating valid JCL constructs:

- `st_jcl_name()` — valid 1–8 character JCL names (`[A-Z@#$][A-Z0-9@#$]{0,7}`)
- `st_jcl_param_value()` — unquoted values, quoted strings (with `''` escapes), symbolic refs, temp DSN refs
- `st_jcl_tuple(max_depth)` — nested parenthesized tuples
- `st_jcl_params()` — comma-separated parameter lists (positional + keyword)
- `st_jcl_job()` — complete JOB statements
- `st_jcl_exec()` — complete EXEC statements (PGM= or PROC=)
- `st_jcl_dd()` — complete DD statements with various parameter combinations
- `st_jcl_set()` — SET statements with 1+ assignments
- `st_jcl_proc()` — PROC/PEND blocks with defaults and body statements
- `st_jcl_if()` — IF/THEN/ELSE/ENDIF constructs with conditions
- `st_jcl_instream()` — DD * / DD DATA with random instream content
- `st_jcl_source()` — complete multi-statement JCL streams
- `st_symbol_table_ops()` — random sequences of push/define/resolve/pop operations
- `st_jcl_line_with_seq_numbers()` — lines with content in columns 73–80

**Property test mapping:**

| Property | Test File | Strategy |
|----------|-----------|----------|
| 1: Round-trip | `test_round_trip.py` | `st_jcl_source()` |
| 2: Continuation assembly | `test_preprocessor.py` | `st_jcl_continuation_pair()` |
| 3: Instream verbatim | `test_preprocessor.py` | `st_jcl_instream()` |
| 4: Sequence number stripping | `test_preprocessor.py` | `st_jcl_line_with_seq_numbers()` |
| 5: Comment exclusion | `test_preprocessor.py` | `st_jcl_comment_line()` |
| 6: Line mapping consistency | `test_preprocessor.py` | `st_jcl_source()` |
| 7: Correct AST types | `test_parser.py` | `st_jcl_source()` |
| 8: Nested tuple parsing | `test_parser.py` | `st_jcl_tuple(max_depth=5)` |
| 9: Quoted string escapes | `test_parser.py` | `st_jcl_quoted_string()` |
| 10: Column 71 limit | `test_printer.py` | `st_jcl_source()` |
| 11: Symbol table scoping | `test_symbol_table.py` | `st_symbol_table_ops()` |
| 12: Period delimiter | `test_symbol_table.py` | `st_symbolic_ref_with_periods()` |
| 13: System symbol passthrough | `test_symbol_table.py` | `st_text_with_system_symbols()` |
| 14: PROC resolution | `test_proc_resolver.py` | `st_proc_invocation()` |
| 15: PROC scope independence | `test_proc_resolver.py` | `st_multi_proc_invocation()` |
| 16: Depth protection | `test_proc_resolver.py`, `test_include_resolver.py` | `st_recursive_chain()` |
| 17: Error recovery | `test_parser.py` | `st_jcl_with_errors()` |
| 18: IF construct semantics | `test_parser.py` | `st_jcl_if()` |
| 19: AST schema additivity | `test_transformer.py` | Parametrized over all node types |

### Example-Based Tests

| Area | Test Cases |
|------|------------|
| Null statement parsing | Single `//` line produces `JclNull` |
| DLM= custom delimiter | `DD DATA,DLM=ZZ` terminates at `ZZ` |
| Unresolved symbol policies | Each of `error`, `warn_preserve`, `warn_todo` |
| PROC not found | Emit `TODO_Marker` with correct kind |
| INCLUDE member not found | Emit `TODO_Marker` with correct kind |
| Fallback to regex | Mock `ImportError` on lark import |
| Telemetry logging | Verify log entries contain parser, size, duration |
| TODO_Marker schema | Verify all required fields present |
| Expansion size limits | PROC/INCLUDE approaching 100K statements |
| Large instream spooling | Instream block exceeding configured threshold |

### Corpus Tests (Req 13)

- The `tests/corpus/` directory contains ≥50 real-world JCL samples.
- A parametrized test runs the round-trip property against every corpus sample.
- Corpus samples are added as regression tests whenever a parser bug is fixed.

### Performance Tests (Req 12)

- Benchmark: 1,000-statement job stream parses in <2 seconds.
- Memory: 10 MB source file parses without exceeding default heap.
- These run as separate integration tests, not as part of the property test suite.

