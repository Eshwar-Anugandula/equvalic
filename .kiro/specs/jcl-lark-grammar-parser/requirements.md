Requirements Document — JCL Parser Replacement
Version: 2.1
Status: Draft for implementation
Supersedes: v2.0

Introduction
Replace the existing handwritten regex-based JCL parser in jcl_plugin.py with a proper Lark grammar-based parser derived from the Zowe BNF reference. The regex parser becomes a fallback for graceful degradation. The new parser must handle the full complexity of real-world JCL: continuation lines, nested tuples, quoted strings, symbolic substitution, PROC inlining, INCLUDE expansion, IF/THEN/ELSE conditionals, instream data, concatenated DDs, and JES control statements — all while producing the same typed AST nodes (JclJob, JclStep, JclDD) consumed by the existing Spring Batch code generation pipeline.

It is assumed that upstream ingestion layers will provide the parser with UTF-8 encoded text; EBCDIC-to-ASCII translation falls outside the boundary of this parser.

Glossary
Lark_Parser: The new grammar-based JCL parser built on the Lark parsing library, responsible for tokenizing and parsing preprocessed JCL source into a concrete syntax tree.

Preprocessor: The module that normalizes raw JCL source before grammar parsing — assembles continuation lines, strips sequence numbers (col 73-80), preserves line numbering, and removes full-line comments.

Symbol_Table: The module that tracks symbolic variable definitions from SET statements and PROC parameter defaults, supporting scoped resolution during PROC inlining.

Proc_Resolver: The module that inlines PROC bodies referenced by EXEC statements, applying symbolic parameter overrides and step-level DD overrides.

Include_Resolver: The module that expands INCLUDE MEMBER= directives by locating and inserting the referenced member source from JCLLIB-specified libraries.

AST_Builder: The Lark Transformer that converts the Lark parse tree into typed AST nodes (JclJob, JclStep, JclDD, JclProc, JclSet, JclIf, JclInclude, JclConcatDD, JclJesControl).

Regex_Parser: The existing 5-phase handwritten parser in jcl_plugin.py that serves as the fallback when the Lark_Parser is unavailable or fails.

JCL_Statement: A single logical JCL statement after continuation assembly, beginning with // in columns 1–2.

Continuation_Line: A JCL source line that continues the previous statement, indicated either by a trailing comma in the operand field before column 72 or by any non-blank character in column 72.

Symbolic_Variable: A parameter reference of the form &NAME that is resolved by substitution from SET statements or PROC parameter defaults.

System_Symbol: A JES-provided symbolic variable such as &YYMMDD, &LYYMMDD, &JOBNAME, &SYSUID, &SYSPLEX. Recognized but not resolved by this parser.

Temporary_Dataset_Reference: A token of the form &&NAME denoting a temporary dataset whose lifetime is the job. Not a Symbolic_Variable.

Instream_Data: Data lines embedded within a JCL stream following a DD *, DD DATA, or DD DATA,DLM=xx statement, terminated by the corresponding delimiter.

Step_Override: A qualified DD reference of the form STEP.DDNAME used to override a DD statement within an invoked PROC.

Concatenated_DD: A DD statement with a blank name field whose data is concatenated to the immediately preceding named DD.

JES_Control_Statement: A statement beginning with /* that is interpreted by JES2 (e.g., /*JOBPARM, /*OUTPUT, /*ROUTE) or JES3 (//*MAIN, //*FORMAT).

In_Statement_Comment: Text appearing on a JCL statement line after the operands and one or more spaces, terminated by end-of-line or column 72. Distinct from full-line //* comments.

Sequence_Numbers: Characters in columns 73–80 of a JCL source line, used for card sequencing and ignored during parsing.

TODO_Marker: A structured AST sentinel emitted when the parser cannot resolve or interpret a construct, carrying kind, reason, original_text, and source_line fields for downstream Gate D handling.

Requirements
Requirement 1: JCL Preprocessor — Continuation Assembly and Normalization
User Story: As a developer, I want raw JCL source to be normalized before grammar parsing, so that the Lark grammar can operate on clean, single-line logical statements without column-sensitive artifacts.

Acceptance Criteria:

Input Encoding: THE Preprocessor SHALL accept input as UTF-8. Any EBCDIC-specific hex sequences or raw mainframe encoding artifacts MUST be pre-translated by upstream ingestion layers.

WHEN a non-comment JCL_Statement's operand field ends with a comma followed only by whitespace or end-of-line before column 72, THE Preprocessor SHALL treat the next non-comment, non-instream line as a Continuation_Line and merge it with the current logical statement.

WHEN any non-blank character appears in column 72 of a non-comment line, THE Preprocessor SHALL treat the next non-comment, non-instream line as a Continuation_Line regardless of comma presence.

Continuation_Line content MUST have // in columns 1–2 followed by blanks through at least column 3, with continued operand content beginning between columns 4 and 16.

Instream_Data lines SHALL NOT be subject to continuation rules and SHALL be preserved verbatim.

WHEN columns 73–80 contain Sequence_Numbers on a non-instream line, THE Preprocessor SHALL strip those columns from the line before further processing.

Comment Alignment: WHEN a line begins with exactly //* in columns 1–3, THE Preprocessor SHALL classify it as a full-line comment and exclude it from the assembled logical statements. (Lines with // * or solely // are treated as statements, not full-line comments).

THE Preprocessor SHALL preserve a mapping from each assembled logical statement back to its original source line numbers (one-to-many) for error reporting.

WHEN a quoted string opens on one line and does not close before column 72, THE Preprocessor SHALL continue reading the string on subsequent lines (which must have // in columns 1–2) starting at column 16, until the closing quote is encountered, preserving embedded '' escape sequences.

WHEN a JCL_Statement contains an In_Statement_Comment (text following the operands separated by one or more spaces), THE Preprocessor SHALL extract and preserve that comment text in the line mapping for downstream attachment to the AST node.

Large Instream Protection: IF an Instream_Data block exceeds the configured memory threshold (default 10 MB), THE Preprocessor SHALL spool the block to a temporary file, emit a file reference marker to the AST, and log a memory-protection warning.

THE Preprocessor SHALL produce a list of assembled logical JCL_Statements suitable for input to the Lark_Parser.

Requirement 2: Lark Grammar — JCL Statement Parsing
User Story: As a developer, I want a Lark grammar that can parse all standard JCL statement types, so that the parser handles real-world JCL without falling back to regex.

Acceptance Criteria:

THE Lark_Parser SHALL parse JOB statements with positional accounting parameters and keyword parameters.

THE Lark_Parser SHALL parse EXEC statements with PGM=, PROC=, positional procedure names, and standard keyword parameters.

THE Lark_Parser SHALL parse DD statements with all standard DD parameters.

THE Lark_Parser SHALL parse SET statements assigning values to one or more Symbolic_Variables in a single statement.

THE Lark_Parser SHALL parse PROC and PEND statements defining inline procedure boundaries with default parameter values.

THE Lark_Parser SHALL parse INCLUDE statements with MEMBER= operand.

THE Lark_Parser SHALL parse JCLLIB statements with ORDER= operand specifying either a single dataset or a parenthesized list.

THE Lark_Parser SHALL parse IF/THEN/ELSE/ENDIF conditional constructs with comparison and logical operators.

THE Lark_Parser SHALL parse NULL statements (a line containing only // followed by whitespace).

WHEN a DD statement specifies * or DATA as the operand, THE Lark_Parser SHALL capture the subsequent Instream_Data lines.

WHEN the operand is *, instream data SHALL terminate at the first line beginning with /* OR the first line beginning with //.

WHEN the operand is DATA, instream data SHALL terminate at the first line beginning with //.

WHEN the DD specifies DLM=xx, THE Lark_Parser SHALL use xx as the instream terminator instead of the defaults above.

Instream_Data lines SHALL be captured verbatim without column 73–80 stripping or continuation processing.

THE Lark_Parser SHALL parse KEY=VALUE parameters accommodating strings, tuples, unquoted values, Symbolic_Variables, System_Symbols, or Temporary_Dataset_References.

THE Lark_Parser SHALL parse nested parenthesized tuples to arbitrary depth and SHALL support mixed positional and keyword values within a tuple.

THE Lark_Parser SHALL parse quoted strings containing embedded '' escape sequences.

THE Lark_Parser SHALL parse Step_Override references in the name field.

THE Lark_Parser SHALL parse Concatenated_DD statements where the name field is blank.

THE Lark_Parser SHALL recognize JES_Control_Statements and emit them as opaque AST nodes preserving the original text.

FOR ALL valid JCL_Statements, printing then parsing SHALL produce an equivalent parse tree (round-trip property).

Requirement 3: Lark Grammar Pretty Printer
User Story: As a developer, I want a pretty printer that formats AST nodes back into valid JCL source, so that round-trip correctness can be verified and transformed JCL can be emitted.

Acceptance Criteria:

THE AST_Builder SHALL format JclJob, JclStep, and JclDD nodes back into syntactically valid JCL statements with correct column alignment.

WHEN a parameter value would exceed column 71 on a single line, THE AST_Builder SHALL emit proper continuation lines.

THE AST_Builder SHALL preserve attached In_Statement_Comments when emitting JCL.

FOR ALL valid AST nodes, parsing the pretty-printed output SHALL produce an AST equivalent to the original (round-trip property).

Requirement 4: Typed AST Nodes
User Story: As a developer, I want the Lark parser to produce the same typed AST nodes as the existing regex parser, so that downstream code generation works without modification.

Acceptance Criteria:

THE AST_Builder SHALL produce standard dataclass instances (JclJob, JclStep, JclDD, JclProc, JclSet, JclIf, JclInclude, JclConcatDD, JclJesControl) matching the existing schema specifications.

WHEN the Lark_Parser parses a complete JCL source file, THE AST_Builder SHALL produce a top-level AST containing an ordered list of all parsed nodes preserving statement order.

Requirement 5: Symbol Table and Symbolic Substitution
User Story: As a developer, I want symbolic variables to be tracked and substituted correctly, so that parameterized JCL with SET and PROC defaults resolves to concrete values.

Acceptance Criteria:

THE Symbol_Table SHALL track variable names and values from SET and PROC defaults, maintaining scoped resolution.

WHEN an EXEC statement invokes a PROC with override parameters, THE Symbol_Table SHALL apply overrides on top of defaults for that invocation scope only.

WHEN a Symbolic_Variable reference &NAME appears, THE Symbol_Table SHALL substitute the resolved value from the innermost enclosing scope.

Delimiter Handling: WHEN a Symbolic_Variable is followed immediately by a period (.) delimiter (e.g., &SYSNAME.A), THE Symbol_Table SHALL consume exactly one period as the variable terminator. (e.g., &SYSNAME..A resolves to [Value].A).

Temporary_Dataset_References (&&NAME) and recognized System_Symbols (&YYMMDD, etc.) SHALL be passed through unchanged and NOT logged as unresolved.

IF a Symbolic_Variable has no definition, THE Symbol_Table SHALL enforce the configured unresolved_symbol_policy (error, warn_preserve, or warn_todo).

The list of recognized System_Symbols SHALL be configurable via the conversion engine configuration file.

Requirement 6: PROC Resolution
User Story: As a developer, I want PROC bodies to be inlined with parameter overrides applied, so that the final AST represents the fully expanded job stream.

Acceptance Criteria:

THE Proc_Resolver SHALL locate PROC bodies from inline definitions or JCLLIB-specified libraries and inline the steps at the point of the EXEC statement.

THE Proc_Resolver SHALL substitute overrides and apply Step_Override DD references into the inlined PROC body.

IF a referenced PROC cannot be located, THE Proc_Resolver SHALL log an error and emit a TODO_Marker.

Cycle & Depth Protection: IF a PROC inlining produces recursive calls, OR exceeds a maximum nesting depth of 15 levels, THE Proc_Resolver SHALL detect the cycle/depth limit, halt expansion of that branch, and emit a TODO_Marker.

Independent inlined copies of PROCs invoked multiple times SHALL maintain independent resolved symbol scopes.

Requirement 7: INCLUDE Resolution
User Story: As a developer, I want INCLUDE MEMBER= directives to be expanded inline, so that the parser processes the complete effective JCL stream.

Acceptance Criteria:

THE Include_Resolver SHALL locate member source from JCLLIB-specified datasets (searching in declared order) or default search paths.

THE Include_Resolver SHALL insert the member content and apply line-number mappings to expanded content for accurate error reporting.

IF the referenced member cannot be located, THE Include_Resolver SHALL emit a TODO_Marker.

IF an INCLUDE chain exceeds 15 levels of nesting, THE Include_Resolver SHALL halt expansion and log an error indicating a circular or excessively deep include chain.

Requirement 8: Fallback Integration with Existing Plugin
User Story: As a developer, I want the Lark parser to be the primary parser with the regex parser as fallback, so that parsing never fails completely even if the grammar cannot handle a particular JCL construct.

Acceptance Criteria:

THE JclDialectPlugin SHALL use the Lark_Parser as primary when the lark package is installed, falling back silently to the Regex_Parser if uninstalled or upon encountering a Lark parse error.

THE JclDialectPlugin SHALL log telemetry events for each parse operation including parser used, source size, duration, and fallback reason via OpenTelemetry or standard Python logging.

Requirement 9: Error Reporting and Diagnostics
User Story: As a developer, I want clear error messages with source line references when parsing fails, so that I can diagnose and fix JCL syntax issues.

Acceptance Criteria:

THE Lark_Parser SHALL report original source line numbers, column positions, expected tokens, and actual tokens upon syntax errors.

IF an individual statement fails to parse, THE Lark_Parser SHALL log the error, emit a TODO_Marker for that statement, and continue parsing remaining statements.

TODO_Marker AST nodes SHALL conform to a documented schema capturing kind, reason, original_text, source_line, and source_member.

Requirement 10: Installability and Dependency Management
User Story: As a developer, I want the Lark parser to be an optional pip-installable dependency, so that environments without it still function using the regex fallback.

Acceptance Criteria:

THE Lark_Parser module SHALL declare lark as an optional dependency (pip install .[jcl-grammar]).

THE Lark_Parser module SHALL use lazy imports. The grammar.lark file SHALL be included as package data.

Requirement 11: Conditional Construct Semantics
User Story: As a developer, I want IF/THEN/ELSE constructs to capture step-return-code dependencies in the AST, so that downstream code generation can wire Spring Batch flow conditions correctly.

Acceptance Criteria:

THE AST_Builder SHALL capture referenced steps and predicate kinds (RC, ABEND, RUN, NOT RUN) in JclIf nodes for downstream Spring Batch wiring.

Unqualified RC references SHALL bind to the most recently executed step in the surrounding scope.

The then-body and else-body of a JclIf node SHALL be recursive lists capable of containing nested statements to arbitrary depth.

Requirement 12: Performance and Resource Bounds
User Story: As a developer, I want the parser to handle real-world job streams without excessive memory or runtime cost, so that batch conversion at scale remains practical.

Acceptance Criteria:

THE Lark_Parser SHALL parse a 1,000-statement job stream in under 2 seconds on reference hardware.

THE Lark_Parser SHALL handle source files up to 10 MB without exhausting memory under default Python heap settings. (See Req 1.11 for instream data exceeding this).

THE Proc_Resolver and Include_Resolver SHALL maintain hard limits on expansion sizes (100,000 statements / 50 MB respectively) and halt expansion with a TODO_Marker if exceeded.

THE Lark_Parser SHALL release the parse tree and intermediate objects once AST construction is complete.

Requirement 13: Test Corpus
User Story: As a developer, I want a real-world JCL test corpus, so that the parser is validated against the syntax actually found in production rather than against synthetic examples only.

Acceptance Criteria:

THE project SHALL include a test corpus of at least 50 real-world JCL samples covering all major features (including empty statements, misaligned comments, and tuple edge cases).

THE round-trip property SHALL be verified against every sample using the Hypothesis property-based testing framework.

New JCL constructs encountered in customer pilot codebases SHALL be added to the corpus as regression samples whenever a parser bug is fixed.

Requirement 14: AST Schema Stability
User Story: As a developer, I want the new parser to extend the existing AST schema without breaking it, so that downstream consumers continue to function during and after the migration.

Acceptance Criteria:

New fields added to AST nodes SHALL be additive and default to None or empty.

Fields exclusive to the Lark_Parser SHALL be marked as Optional and NOT required by downstream consumers.

Breaking changes to existing fields SHALL NOT be bundled into this implementation.

Out of Scope
Full semantic interpretation of JES2/JES3 control statements.

Resolution of System_Symbols to actual temporal or system values.

JOBLIB / STEPLIB program resolution semantics affecting program lookup logic.

EXPORT SYMLIST= statement semantics for cross-job symbol propagation.

JCLCheck-equivalent semantic validation (dataset existence, RACF authority, dataset attribute consistency).

Implementation Notes (Non-Normative)
The Zowe IntelliJ JCL plugin serves as the canonical reference for JCL statement structure. IBM's official z/OS JCL Reference is the source of truth for disagreements.

The 2-day "JCL audit" of pilot customer codebases SHOULD precede or run in parallel with the first week of implementation to populate the test corpus required by Req 13.