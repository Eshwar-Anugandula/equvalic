# Implementation Plan: JCL Lark Grammar Parser

## Overview

Replace the handwritten regex-based JCL parser with a Lark grammar-based parser, organized as a `jcl_parser/` package under `backend_conversion_engine/`. Tasks are ordered by dependency: AST nodes first (no dependencies), then preprocessor, grammar, parser wrapper, transformer, symbol table, PROC resolver, INCLUDE resolver, pretty printer, public API, and finally fallback integration. Each task builds incrementally on the previous, with checkpoints to validate progress.

## Tasks

- [x] 1. Create package structure and AST node definitions
  - [x] 1.1 Create `jcl_parser/` package skeleton with `__init__.py` and `ast.py`
    - Create `code-converter-cobol-java/backend_conversion_engine/jcl_parser/__init__.py` (empty initially)
    - Create `code-converter-cobol-java/backend_conversion_engine/jcl_parser/ast.py` with all typed AST node dataclasses: `SourceLocation`, `TodoMarker`, `AstNode`, `JclDD`, `JclStep`, `JclJob`, `JclProc`, `JclSet`, `JclIf`, `JclInclude`, `JclConcatDD`, `JclJesControl`, `JclJcllib`, `JclNull`, `ParseWarning`, `ParseError`
    - All new fields must default to `None` or empty collections per design Data Models section
    - Existing types (`JclJob`, `JclStep`, `JclDD`) must retain backward-compatible fields (`job_name`, `steps`, `pgm`, `dd_name`, `dsn`, `disp`, `sysout`, `space`) alongside new `params`, `instream_data`, `location`, `inline_comment` fields
    - _Requirements: 4.1, 4.2, 14.1, 14.2, 14.3_

  - [ ]* 1.2 Write property test for AST schema additivity
    - **Property 19: AST Schema Additivity**
    - Parametrize over all new node types (`JclProc`, `JclSet`, `JclIf`, `JclInclude`, `JclConcatDD`, `JclJesControl`, `JclJcllib`, `JclNull`) — each must be constructable with no arguments, all fields default to `None` or empty
    - Verify existing types retain original fields and defaults
    - **Validates: Requirements 14.1**

  - [ ]* 1.3 Write unit tests for AST node construction
    - Test that `JclJob`, `JclStep`, `JclDD` can be constructed with only legacy fields
    - Test that new fields (`params`, `instream_data`, `location`) default correctly
    - _Requirements: 4.1, 14.1, 14.2_

- [x] 2. Implement the preprocessor
  - [x] 2.1 Create `preprocessor.py` with `LogicalStatement`, `InstreamBlock`, `PreprocessResult` dataclasses and `preprocess()` function
    - Implement continuation assembly: trailing comma before column 72, non-blank column 72
    - Implement sequence number stripping (columns 73–80) for non-instream lines
    - Implement full-line comment detection (`//*` in columns 1–3) and exclusion
    - Implement null statement detection (`//` followed by whitespace only)
    - Implement JES control statement detection (`/*` prefix)
    - Implement line mapping from logical statements to original source line numbers
    - Implement in-statement comment extraction
    - Implement quoted string continuation across lines (open quote without close before column 72)
    - Implement instream data capture for `DD *`, `DD DATA`, `DLM=xx` with verbatim preservation
    - Implement large instream protection: spool to temp file if block exceeds `max_instream_bytes` (default 10 MB)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12_

  - [ ]* 2.2 Write property test for continuation assembly
    - **Property 2: Continuation Assembly**
    - Generate JCL source with trailing-comma continuations and column-72 continuations
    - Verify merged `LogicalStatement.text` contains combined operand content and `source_lines` spans all contributing physical lines
    - **Validates: Requirements 1.2, 1.3**

  - [ ]* 2.3 Write property test for instream data verbatim preservation
    - **Property 3: Instream Data Verbatim Preservation**
    - Generate `DD *`, `DD DATA`, `DD DATA,DLM=xx` blocks with random content
    - Verify captured content is byte-for-byte identical to original source lines within block boundaries
    - **Validates: Requirements 1.5, 2.10, 2.14**

  - [ ]* 2.4 Write property test for sequence number stripping
    - **Property 4: Sequence Number Stripping**
    - Generate lines with content in columns 73–80
    - Verify logical statement text contains only columns 1–72
    - **Validates: Requirements 1.6**

  - [ ]* 2.5 Write property test for full-line comment exclusion
    - **Property 5: Full-Line Comment Exclusion**
    - Generate lines starting with `//*` and lines starting with `// *` or `//` alone
    - Verify `//*` lines are excluded from logical statements; `// *` lines are not
    - **Validates: Requirements 1.7**

  - [ ]* 2.6 Write property test for line mapping consistency
    - **Property 6: Line Mapping Consistency**
    - Generate multi-line JCL source with continuations, comments, instream data
    - Verify every `LogicalStatement` has non-empty `source_lines`, all line numbers are valid 1-based indices, and the union covers every non-comment non-blank source line exactly once
    - **Validates: Requirements 1.8**

- [x] 3. Checkpoint — Preprocessor validation
  - Ensure all tests pass, ask the user if questions arise.

- [-] 4. Implement the Lark grammar and parser wrapper
  - [x] 4.1 Create `grammar.lark` with full JCL grammar
    - Define top-level `jcl_file: statement*` rule
    - Define statement rules: `job_stmt`, `exec_stmt`, `dd_stmt`, `set_stmt`, `proc_stmt`, `pend_stmt`, `include_stmt`, `jcllib_stmt`, `if_stmt`, `null_stmt`, `jes_control_stmt`
    - Define parameter rules: `params`, `param`, `key_value_param`, `positional_param`, `param_value`, `tuple`, `string`, `symbolic_ref`, `temp_dsn_ref`
    - Define IF/THEN/ELSE rules with comparison and logical operators
    - Define terminals: `NAME`, `PARAM_KEY`, `SIMPLE_VALUE`, `STRING_CONTENT`, `SYMBOL_NAME`, `NUMERIC`, `STEP_OVERRIDE_NAME`
    - Use Earley parser for ambiguity handling
    - _Requirements: 2.1–2.21_

  - [x] 4.2 Create `parser.py` — Lark parser wrapper with error recovery
    - Load `grammar.lark` as package data
    - Wrap Lark parser instantiation with lazy import of `lark`
    - Implement per-statement error recovery: on parse failure, emit `TODO_Marker` and continue with remaining statements
    - Include original source line numbers, column positions, expected/actual tokens in error reports
    - _Requirements: 2.1–2.21, 9.1, 9.2, 9.3, 10.2_

  - [ ]* 4.3 Write property test for statement parsing produces correctly-typed AST
    - **Property 7: Statement Parsing Produces Correctly-Typed AST**
    - Generate valid JCL source with mixed statement types
    - Verify each parsed node is the correct dataclass type, node order matches source order, required fields populated
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 4.1, 4.2**

  - [ ]* 4.4 Write property test for nested tuple parsing
    - **Property 8: Nested Tuple Parsing Preserves Structure**
    - Generate nested parenthesized tuples to depth 5 with mixed positional/keyword elements
    - Verify parsed structure preserves nesting depth, element count, and values
    - **Validates: Requirements 2.16**

  - [ ]* 4.5 Write property test for quoted string escape round-trip
    - **Property 9: Quoted String Escape Round-Trip**
    - Generate strings with embedded `''` escape sequences
    - Verify parse then print produces identical string
    - **Validates: Requirements 2.17**

  - [ ]* 4.6 Write property test for error recovery continues parsing
    - **Property 17: Error Recovery Continues Parsing**
    - Generate JCL source with mix of valid and invalid statements
    - Verify AST nodes + TODO_Markers count equals total logical statements
    - **Validates: Requirements 9.2**

  - [ ]* 4.7 Write property test for IF construct semantics
    - **Property 18: IF Construct Semantics**
    - Generate IF/THEN/ELSE/ENDIF constructs with various conditions
    - Verify `JclIf` node captures referenced steps, predicate kind, then_body, else_body; nested IFs produce recursive `JclIf` nodes
    - **Validates: Requirements 11.1, 11.2, 11.3**

- [x] 5. Implement the Lark Transformer
  - [x] 5.1 Create `transformer.py` — `JclTransformer(Transformer)` class
    - Implement transform methods for each statement type: `job_stmt`, `exec_stmt`, `dd_stmt`, `set_stmt`, `proc_stmt`, `include_stmt`, `if_stmt`, `jes_control_stmt`, `jcllib_stmt`, `null_stmt`
    - Implement parameter transform methods: `params`, `tuple`, `string`, `symbolic_ref`, `temp_dsn_ref`
    - Map Lark tree nodes to typed AST dataclasses from `ast.py`
    - Attach `SourceLocation` to each node using preprocessor line map
    - Handle concatenated DDs (blank name field) as `JclConcatDD` nodes
    - Handle step-override names (`STEP.DDNAME`) in DD name field
    - Capture instream data from preprocessor's `instream_blocks` and attach to DD nodes
    - _Requirements: 2.1–2.21, 4.1, 4.2, 11.1, 11.2, 11.3_

  - [ ]* 5.2 Write unit tests for transformer
    - Test each statement type transforms to correct AST node type
    - Test parameter parsing with positional, keyword, tuple, quoted string, symbolic ref values
    - Test concatenated DD and step-override DD handling
    - Test IF/THEN/ELSE produces correct `JclIf` structure with nested bodies
    - _Requirements: 4.1, 4.2, 11.1_

- [x] 6. Checkpoint — Grammar and transformer validation
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Implement the symbol table
  - [x] 7.1 Create `symbol_table.py` with `SymbolScope` and `SymbolTable` classes
    - Implement `push_scope()`, `pop_scope()`, `define()`, `resolve()` with innermost-scope-first lookup
    - Implement `substitute()` for text containing `&NAME` references
    - Handle period delimiter consumption: `&NAME.` consumes one period, `&NAME..X` → `[value].X`
    - Pass through system symbols (`&YYMMDD`, `&SYSUID`, `&JOBNAME`, `&SYSPLEX`, `&LYYMMDD`) and temporary DSN refs (`&&NAME`) unchanged
    - Make recognized system symbols configurable via a `system_symbols` set parameter
    - Implement configurable `unresolved_symbol_policy`: `error`, `warn_preserve`, `warn_todo`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7_

  - [ ]* 7.2 Write property test for symbol table scoping
    - **Property 11: Symbol Table Scoping**
    - Generate random sequences of push_scope/define/resolve/pop_scope operations
    - Verify `resolve()` returns value from innermost scope; overrides take precedence within PROC scope; popped scope values no longer visible
    - **Validates: Requirements 5.1, 5.2, 5.3**

  - [ ]* 7.3 Write property test for period delimiter consumption
    - **Property 12: Symbolic Variable Period Delimiter Consumption**
    - Generate `&NAME`, `&NAME.`, `&NAME..X` references
    - Verify exactly one period consumed as terminator
    - **Validates: Requirements 5.4**

  - [ ]* 7.4 Write property test for system symbol and temp DSN passthrough
    - **Property 13: System Symbol and Temporary DSN Passthrough**
    - Generate text with `&&NAME` and recognized system symbols mixed with resolvable `&NAME` refs
    - Verify system symbols and temp DSN refs pass through unchanged while other variables resolve
    - **Validates: Requirements 5.5**

  - [ ]* 7.5 Write unit tests for unresolved symbol policies
    - Test `error` policy raises exception on unresolved variable
    - Test `warn_preserve` policy keeps `&NAME` literal and emits warning
    - Test `warn_todo` policy emits `TODO_Marker`
    - _Requirements: 5.6_

- [x] 8. Implement PROC resolver
  - [x] 8.1 Create `proc_resolver.py` with `ProcResolver` class
    - Implement PROC body lookup from inline definitions and JCLLIB-specified libraries
    - Implement PROC inlining at EXEC point: push symbol scope with defaults, apply EXEC overrides, parse PROC body through full pipeline, apply step-override DD references, insert resolved steps, pop scope
    - Implement cycle detection via call stack tracking
    - Implement depth limit enforcement (default 15 levels), emit `TODO_Marker` on exceeded
    - Implement independent symbol scopes for multiple invocations of the same PROC
    - Emit `TODO_Marker` with `kind="unresolved_proc"` when PROC not found
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [ ]* 8.2 Write property test for PROC resolution with overrides
    - **Property 14: PROC Resolution with Overrides**
    - Generate EXEC statements referencing known PROCs with override parameters
    - Verify inlined body has symbolic variables resolved using override values
    - **Validates: Requirements 6.1, 6.2**

  - [ ]* 8.3 Write property test for PROC invocation scope independence
    - **Property 15: PROC Invocation Scope Independence**
    - Generate JCL invoking the same PROC multiple times with different overrides
    - Verify each invocation's resolved values are independent
    - **Validates: Requirements 6.5**

  - [ ]* 8.4 Write property test for expansion depth protection (PROC)
    - **Property 16: Expansion Depth Protection (PROC branch)**
    - Generate recursive PROC chains and chains exceeding max depth
    - Verify resolver halts, emits `TODO_Marker`, does not recurse infinitely
    - **Validates: Requirements 6.4**

- [-] 9. Implement INCLUDE resolver
  - [x] 9.1 Create `include_resolver.py` with `IncludeResolver` class
    - Implement member source lookup from JCLLIB ORDER= paths (in declared order) then default search paths
    - Implement member content insertion and line-number mapping updates
    - Implement cycle detection via visited-member set tracking
    - Implement depth limit enforcement (default 15 levels), emit `TODO_Marker` on exceeded
    - Emit `TODO_Marker` with `kind="unresolved_include"` when member not found
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

  - [ ]* 9.2 Write property test for expansion depth protection (INCLUDE branch)
    - **Property 16: Expansion Depth Protection (INCLUDE branch)**
    - Generate circular INCLUDE chains and chains exceeding max depth
    - Verify resolver halts, emits `TODO_Marker`, does not recurse infinitely
    - **Validates: Requirements 7.4**

  - [ ]* 9.3 Write unit tests for INCLUDE resolver
    - Test successful member resolution from search paths
    - Test member not found emits `TODO_Marker`
    - Test line mapping updates after expansion
    - _Requirements: 7.1, 7.2, 7.3_

- [x] 10. Checkpoint — Resolution pipeline validation
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Implement the pretty printer
  - [x] 11.1 Create `printer.py` with `print_jcl()` function
    - Format AST nodes back into syntactically valid JCL source
    - Name field right-padded after `//`, operation keyword at column 12
    - Emit continuation lines when parameters would exceed column 71
    - Preserve in-statement comments
    - Preserve quoted strings with embedded `''` escapes
    - Handle all node types: `JclJob`, `JclStep`, `JclDD`, `JclProc`, `JclSet`, `JclIf`, `JclInclude`, `JclConcatDD`, `JclJesControl`, `JclJcllib`, `JclNull`
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

  - [ ]* 11.2 Write property test for printed lines respect column 71
    - **Property 10: Printed Lines Respect Column 71**
    - Generate AST nodes with long parameter values
    - Verify every output line has at most 71 characters of content (excluding continuation indicator)
    - **Validates: Requirements 3.2**

  - [ ]* 11.3 Write property test for parse–print round-trip
    - **Property 1: Parse–Print Round-Trip**
    - Generate valid JCL AST via `st_jcl_source()` strategy
    - Print via `print_jcl()`, parse result through full pipeline, verify structurally equivalent AST
    - **Validates: Requirements 2.21, 3.1, 3.3, 3.4**

- [x] 12. Wire public API and fallback integration
  - [x] 12.1 Implement `parse_jcl()` in `__init__.py`
    - Wire the full pipeline: preprocess → parse → transform → symbol table → PROC resolver → INCLUDE resolver
    - Accept all configuration parameters: `proc_library`, `include_search_paths`, `unresolved_symbol_policy`, `system_symbols`, `max_proc_depth`, `max_include_depth`, `max_instream_bytes`
    - Return `ParseResult` with `jobs`, `procs`, `warnings`, `todo_markers`, `line_map`
    - Declare `lark` as optional dependency (lazy import)
    - Include `grammar.lark` as package data
    - Release parse tree and intermediate objects after AST construction
    - _Requirements: 10.1, 10.2, 12.4_

  - [x] 12.2 Integrate with `JclDialectPlugin` in `jcl_plugin.py`
    - Modify `JclDialectPlugin.parse()` to attempt `jcl_parser.parse_jcl()` first
    - Implement `_convert_parse_result()` adapter mapping `ParseResult` to existing `{"jobs": Dict[str, JclJob]}` format
    - Fall back to existing regex parser on `ImportError` (lark not installed) or any `Exception`
    - Log telemetry: parser used, source size, duration, fallback reason
    - _Requirements: 8.1, 8.2, 9.1_

  - [ ]* 12.3 Write unit tests for fallback integration
    - Test Lark parser used when `lark` is installed
    - Test fallback to regex parser on `ImportError` (mock lark import)
    - Test fallback to regex parser on Lark parse exception
    - Test telemetry log entries contain parser name, source size, duration
    - _Requirements: 8.1, 8.2_

- [x] 13. Create test corpus and Hypothesis strategies
  - [x] 13.1 Create `tests/` package with `conftest.py` and Hypothesis strategies
    - Create `code-converter-cobol-java/backend_conversion_engine/jcl_parser/tests/__init__.py`
    - Create `conftest.py` with shared fixtures and all custom Hypothesis strategies: `st_jcl_name()`, `st_jcl_param_value()`, `st_jcl_tuple()`, `st_jcl_params()`, `st_jcl_job()`, `st_jcl_exec()`, `st_jcl_dd()`, `st_jcl_set()`, `st_jcl_proc()`, `st_jcl_if()`, `st_jcl_instream()`, `st_jcl_source()`, `st_symbol_table_ops()`, `st_jcl_line_with_seq_numbers()`
    - _Requirements: 13.1_

  - [x] 13.2 Create `tests/corpus/` directory with at least 50 real-world JCL samples
    - Include samples covering: JOB/EXEC/DD basics, continuations, nested tuples, quoted strings, SET/symbolic substitution, PROC/PEND inline definitions, INCLUDE MEMBER=, IF/THEN/ELSE/ENDIF, instream data (DD *, DD DATA, DLM=), concatenated DDs, step-override DDs, JES control statements, null statements, misaligned comments, empty statements, edge cases
    - _Requirements: 13.1_

  - [ ]* 13.3 Write parametrized corpus round-trip test
    - Run the round-trip property (Property 1) against every corpus sample
    - _Requirements: 13.2_

- [x] 14. Performance validation and expansion limits
  - [x]* 14.1 Write performance benchmark tests
    - Benchmark: 1,000-statement job stream parses in <2 seconds
    - Memory: 10 MB source file parses without exceeding default heap
    - Verify PROC/INCLUDE resolvers enforce hard limits (100,000 statements / 50 MB)
    - _Requirements: 12.1, 12.2, 12.3_

- [x] 15. Final checkpoint — Full integration validation
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation after each major pipeline stage
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- The implementation language is Python, matching the existing codebase and design document
- All file paths use `pathlib` for cross-platform compatibility per workspace rules
