# Exception Hierarchy Requirements v1.1
**COBOL-to-Java Conversion Engine**

| Field | Value |
|---|---|
| Status | DRAFT v1.1 — Architecturally Reviewed |
| IR Schema | Bumps IR schema 2.1 → 2.2 (merges with Auth. Type Resolution) |
| Scope | Gate B (generation) + Gate D (validation) |
| Conditions | AT END · INVALID KEY · ON SIZE ERROR · SQLCODE · CICS RESP/RESP2 |
| Replaces | None (new document) |

---

## 1. Purpose and Scope

In production COBOL programs, 30–40% of business logic lives in error-handling paths — AT END clauses on file reads, ON SIZE ERROR guards on arithmetic, EXEC SQL WHENEVER blocks, and CICS RESP/RESP2 checks on every EXEC CICS command. When the COBOL-to-Java conversion engine generates structurally valid but semantically wrong Java for these paths — catching a generic `RuntimeException` instead of a typed exception, swallowing errors that must propagate, mapping SQLCODE -803 to an unchecked exception that is never caught — the resulting service passes all four compilation gates and enters production carrying silent correctness defects.

This document specifies the requirements for eliminating that class of defect through two coordinated mechanisms:

- **Gate B code generation**: emit correct Java exception types from COBOL error-handling IR on the first pass.
- **Gate D validation and correction**: detect and repair incorrect exception mappings during the sandbox healing phase.

These requirements apply to all four COBOL error condition families present in the portfolio: AT END / INVALID KEY (file I/O), ON SIZE ERROR (arithmetic), SQLCODE / DB2 SQL, and CICS RESP / RESP2.

---

## 2. Terminology

| Term | Definition |
|---|---|
| COBOL Condition | An error-handling construct in COBOL source — AT END, INVALID KEY, ON SIZE ERROR, EXEC SQL WHENEVER, or CICS RESP/RESP2 check. |
| Condition Handler | The COBOL code block executed when a condition fires (e.g., the statements following AT END). |
| Java Exception Type | The specific Java class that must be thrown or caught to represent a COBOL condition. Must be a named class in the CobolException hierarchy, never `java.lang.RuntimeException` directly. |
| Error Signature | The canonical identifier for a SQLCODE or CICS RESP/RESP2 value used as a lookup key in the mapping tables defined in this document. |
| Gate B Generation | The code generation step that produces Java source from the IR. The primary location where correct exception types must be emitted. |
| Gate D Correction | The sandbox healing step. The secondary location that detects and repairs exception type mismatches produced by incorrect Gate B generation. |
| Taxonomy | The Java exception class hierarchy defined in Requirement 1, residing in package `com.migration.runtime.exception`. |
| SQLCODE Group | A named set of DB2 SQLCODE values that share the same Java exception type (e.g., DEADLOCK covers -911 and -913). |
| RESP Group | A named set of CICS RESP values that share the same Java exception type. |
| Swallowed Error | An exception that is caught but not re-thrown, not logged, and not reflected in the method's return value — a silent failure. |

---

## 3. Requirement 1 — Java Exception Taxonomy

### 3.1 Overview

The conversion engine SHALL produce Java that uses a purpose-built exception hierarchy rooted at `CobolRuntimeException`. Every COBOL error condition maps to exactly one leaf class in this hierarchy. No generated code SHALL throw or catch `java.lang.RuntimeException` directly in place of a taxonomy class.

All classes reside in package: `com.migration.runtime.exception`

### 3.2 Hierarchy Definition

Classes marked *(abstract)* are never instantiated directly.

```
CobolRuntimeException  (abstract, extends RuntimeException)
├── CobolFileException  (abstract)
│   ├── CobolAtEndException
│   ├── CobolInvalidKeyException
│   └── CobolFileStatusException          # any non-zero file status
├── CobolArithmeticException  (abstract)
│   ├── CobolSizeOverflowException         # ON SIZE ERROR / overflow
│   └── CobolDivisionByZeroException       # DIVIDE BY ZERO
├── CobolSqlException  (abstract)
│   ├── CobolSqlNotFoundException          # SQLCODE +100
│   ├── CobolDuplicateKeyException         # SQLCODE -803
│   ├── CobolDeadlockException             # SQLCODE -911, -913
│   ├── CobolSqlIntegrityException         # SQLCODE -530, -531, -532
│   ├── CobolSqlConnectionException        # SQLCODE -900, -901, -902
│   └── CobolSqlGenericException           # all other negative SQLCODEs
└── CobolCicsException  (abstract)
    ├── CobolCicsNotFoundException         # RESP=13 (NOTFND)
    ├── CobolCicsInvalidRequestException   # RESP=16 (INVREQ)
    ├── CobolCicsQueueException            # RESP=2,3,28 (TSQ/TDQ)
    ├── CobolCicsLengthException           # RESP=22 (LENGERR)
    └── CobolCicsGenericException          # all other non-zero RESP values
```

### 3.3 Acceptance Criteria — Taxonomy

- **AC 1.1**: THE system SHALL provide all classes listed in section 3.2 in package `com.migration.runtime.exception`. Each class SHALL compile independently with no external dependencies beyond `java.lang`.
- **AC 1.2**: `CobolRuntimeException` SHALL extend `java.lang.RuntimeException` and provide three constructors: no-arg, message-only, and message+cause.
- **AC 1.3**: All abstract intermediate classes (`CobolFileException`, `CobolArithmeticException`, `CobolSqlException`, `CobolCicsException`) SHALL extend `CobolRuntimeException` and be declared `abstract`.
- **AC 1.4**: All leaf classes SHALL extend their immediate abstract parent (e.g., `CobolAtEndException extends CobolFileException`), not `CobolRuntimeException` directly.
- **AC 1.5**: `CobolSqlException` and all SQL leaf classes SHALL carry an `int sqlCode` field set at construction time and readable via `getSqlCode()`. The value SHALL be the raw SQLCODE integer from the DB2 WHENEVER or FETCH block.
- **AC 1.6**: `CobolCicsException` and all CICS leaf classes SHALL carry `int resp` and `int resp2` fields set at construction time and readable via `getResp()` and `getResp2()`. The value SHALL be the raw RESP/RESP2 integer from the EXEC CICS condition handler. Each CICS leaf class SHALL provide two overloaded constructors: (a) `CobolCicsXxxException(int resp, int resp2)` — used when the IR `cics_context.resp2_variable` is non-null; (b) `CobolCicsXxxException(int resp)` — defaulting `resp2` to 0 internally, used when `resp2_variable` is null. Gate B SHALL select the single-argument constructor when `cics_context.resp2_variable` is null, preventing compiler errors on legacy CICS programs that omit RESP2.
- **AC 1.7**: `CobolFileStatusException` SHALL carry a `String fileStatus` field set at construction time and readable via `getFileStatus()`. The value SHALL be the two-character COBOL file status code (e.g., `"35"`, `"22"`).
- **AC 1.8**: No class in the taxonomy SHALL be `final`. All classes MUST be subclassable to allow portfolio-specific extensions.
- **AC 1.9**: A unit test class `TaxonomyHierarchyTest` SHALL verify: (a) each leaf is an `instanceof` its abstract parent; (b) each abstract parent is an `instanceof CobolRuntimeException`; (c) `CobolRuntimeException` is an `instanceof RuntimeException`.

---

## 4. Requirement 2 — IR Schema Extensions for Error Handling

### 4.1 Motivation

Gate B cannot emit correct exception types unless the IR carries the COBOL error-handling structure. Currently the IR captures the happy-path logic of each paragraph but does not represent AT END handlers, ON SIZE ERROR clauses, EXEC SQL WHENEVER conditions, or CICS RESP checks. This requirement extends the IR schema to carry that information.

### 4.2 File I/O Extensions

Each file READ, WRITE, REWRITE, DELETE, and START statement in `procedure_division.paragraphs.statements` SHALL carry an optional `error_handlers` object:

```json
{
  "statement_type": "READ",
  "file_name": "CUSTOMER-FILE",
  "error_handlers": {
    "at_end": {
      "condition": "AT_END",
      "statements": [ ]
    },
    "invalid_key": {
      "condition": "INVALID_KEY",
      "statements": [ ]
    },
    "not_at_end": {
      "condition": "NOT_AT_END",
      "statements": [ ]
    },
    "not_invalid_key": {
      "condition": "NOT_INVALID_KEY",
      "statements": [ ]
    },
    "file_status_code": "WS-FILE-STATUS"
  }
}
```

### 4.3 Arithmetic Extensions

Each COMPUTE, ADD, SUBTRACT, MULTIPLY, DIVIDE, and MOVE statement that operates on numeric fields SHALL carry an optional `size_error_handler` object:

```json
{
  "statement_type": "COMPUTE",
  "size_error_handler": {
    "on_size_error": {
      "condition": "ON_SIZE_ERROR",
      "statements": [ ]
    },
    "not_on_size_error": {
      "condition": "NOT_ON_SIZE_ERROR",
      "statements": [ ]
    }
  }
}
```

### 4.4 SQL Extensions

Each EXEC SQL statement SHALL carry a `sql_context` object:

```json
{
  "statement_type": "EXEC_SQL",
  "sql_verb": "FETCH",
  "sql_text": "FETCH CUST-CURSOR INTO :WS-CUST-ID",
  "sql_context": {
    "whenever_not_found": "CONTINUE",
    "whenever_sqlerror": "GOTO error-para",
    "whenever_sqlwarning": "CONTINUE",
    "host_variables": ["WS-CUST-ID"],
    "cursor_name": "CUST-CURSOR"
  }
}
```

`whenever_not_found` and `whenever_sqlerror` values are either `"CONTINUE"` or `"GOTO <paragraph-name>"`.

### 4.5 CICS Extensions

Each EXEC CICS statement SHALL carry a `cics_context` object:

```json
{
  "statement_type": "EXEC_CICS",
  "cics_command": "READ",
  "cics_context": {
    "resp_variable": "WS-RESP",
    "resp2_variable": "WS-RESP2",
    "resp_checks": [
      { "resp_value": 0,  "condition": "NORMAL", "action": "CONTINUE" },
      { "resp_value": 13, "condition": "NOTFND",  "action": "GOTO not-found-para" }
    ]
  }
}
```

When no RESP variable is referenced, `resp_variable` SHALL be `null` and `resp_checks` SHALL be an empty array.

### 4.6 Acceptance Criteria — IR Schema

- **AC 2.1**: THE IR parser SHALL populate `error_handlers` for every READ, WRITE, REWRITE, DELETE, and START statement that contains an AT END, INVALID KEY, NOT AT END, or NOT INVALID KEY phrase in the source COBOL.
- **AC 2.2**: THE IR parser SHALL populate `size_error_handler` for every arithmetic statement (COMPUTE, ADD, SUBTRACT, MULTIPLY, DIVIDE) that contains an ON SIZE ERROR or NOT ON SIZE ERROR phrase.
- **AC 2.3**: THE IR parser SHALL populate `sql_context` for every EXEC SQL ... END-EXEC block, capturing the effective WHENEVER state at the point of execution (i.e., the most recently executed WHENEVER NOT FOUND, WHENEVER SQLERROR, and WHENEVER SQLWARNING directives that are in scope).
- **AC 2.4**: THE IR parser SHALL populate `cics_context` for every EXEC CICS ... END-EXEC block. If no RESP variable is referenced, `resp_variable` SHALL be `null` and `resp_checks` SHALL be an empty array.
- **AC 2.5**: All new IR fields SHALL be optional — absence of the field means the COBOL statement has no error handler of that type. Existing IR consumers MUST NOT break when the new fields are absent.
- **AC 2.6**: THE IR schema SHALL be versioned. This feature set bumps the schema version from `2.1` (introduced by Authoritative Type Resolution) to `2.2`. The `ir_schema_version` field in every generated IR file SHALL be set to `"2.2"` when error-handling extensions are present. Gate B SHALL reject IR files whose schema version is below `"2.2"` when `exception_hierarchy_enabled` is `true`, logging the rejection at ERROR level with the program name and actual schema version. The `MIN_SUPPORTED_VERSION` constant in `ir_schema.py` SHALL be updated from `"2.1"` to `"2.2"` in the same commit that introduces these IR fields. Programs with IR at schema version `2.1` SHALL be re-parsed to upgrade to `2.2` before exception-aware generation can proceed.
- **AC 2.7**: A set of IR parser unit tests SHALL verify that each error handler type (AT END, INVALID KEY, ON SIZE ERROR, EXEC SQL WHENEVER, CICS RESP check) is correctly extracted from representative COBOL source fragments for all four condition families.

---

## 5. Requirement 3 — Gate B Code Generation Mapping

### 5.1 File I/O Generation Rules

| COBOL Condition | IR Field | Java Exception Type | Generation Pattern |
|---|---|---|---|
| AT END | `at_end` | `CobolAtEndException` | `catch(CobolAtEndException e)` |
| INVALID KEY | `invalid_key` | `CobolInvalidKeyException` | `catch(CobolInvalidKeyException e)` |
| NOT AT END | `not_at_end` | none — normal path | `else` branch after try |
| NOT INVALID KEY | `not_invalid_key` | none — normal path | `else` branch after try |
| File Status ≠ 0 | `file_status_code` | `CobolFileStatusException` | `if(!"00".equals(status)) throw` |

Generated Java pattern for AT END:

```java
try {
    customerFile.read(record);
} catch (CobolAtEndException e) {
    // AT END handler statements
    setEndOfFile(true);
}
```

### 5.2 Arithmetic Generation Rules

Generated Java pattern for ON SIZE ERROR:

```java
try {
    wsTotal = CobolMath.add(wsTotal, wsAmount);
} catch (CobolSizeOverflowException e) {
    // ON SIZE ERROR handler statements
    performSizeErrorRoutine();
}
```

DIVIDE statements that can produce division-by-zero SHALL generate a preliminary guard that throws `CobolDivisionByZeroException` when the divisor is zero, executed before the `CobolMath.divide()` call.

### 5.3 SQL Generation Rules

The SQLCODE-to-exception mapping is defined in Requirement 5. Gate B SHALL consult this mapping for every EXEC SQL block. The effective WHENEVER state in `sql_context.whenever_sqlerror` determines the error handling strategy:

| WHENEVER State | Generated Behaviour | Exception Class |
|---|---|---|
| `WHENEVER NOT FOUND CONTINUE` | No exception on SQLCODE +100 — caller checks return | none |
| `WHENEVER NOT FOUND GOTO para` | throw `CobolSqlNotFoundException` on SQLCODE +100 | `CobolSqlNotFoundException` |
| `WHENEVER SQLERROR CONTINUE` | Swallow SQL errors — log at WARN level only | none (logged) |
| `WHENEVER SQLERROR GOTO para` | throw mapped exception on any negative SQLCODE | per SQLCODE group table |
| No WHENEVER (default) | throw `CobolSqlGenericException` on any negative SQLCODE | `CobolSqlGenericException` |

### 5.4 CICS Generation Rules

For every EXEC CICS statement with a `resp_variable` in `cics_context`, Gate B SHALL generate a RESP check switch immediately after the CICS call:

```java
int resp = 0, resp2 = 0;
cicsChannel.read(fileName, record, resp, resp2);
switch (resp) {
    case CicsResp.NORMAL: break;
    case CicsResp.NOTFND:
        throw new CobolCicsNotFoundException(resp, resp2);
    default:
        throw new CobolCicsGenericException(resp, resp2);
}
```

When `cics_context.resp2_variable` is `null`, Gate B SHALL use the single-argument constructor: `throw new CobolCicsNotFoundException(resp)`.

The `CicsResp` class SHALL define integer constants for all RESP values listed in Requirement 6.

### 5.5 Anti-Patterns Prohibited in Generated Code

Gate B SHALL NOT generate any of the following patterns. Gate D SHALL detect and flag these as exception mapping violations:

- `catch (RuntimeException e) { }` — swallowed generic exception with no logging.
- `catch (Exception e) { }` — overly broad catch with empty body.
- `catch (RuntimeException e) { throw e; }` — re-throw without type narrowing where a specific type is determinable from IR.
- `if (sqlCode != 0) { /* no action */ }` — SQLCODE check with no exception or error propagation.
- `if (resp != 0) { /* no action */ }` — CICS RESP check with no exception.
- `throw new RuntimeException("SQL error: " + sqlCode)` — generic throw where a typed exception is required.

### 5.6 Acceptance Criteria — Gate B Generation

- **AC 3.1**: THE Gate B code generator SHALL produce a `try/catch` block using the correct taxonomy exception class for every IR statement that has a populated `at_end`, `invalid_key`, or `size_error_handler` field.
- **AC 3.2**: THE Gate B code generator SHALL consult the SQLCODE group table (Requirement 5) to select the correct exception class for every EXEC SQL block whose `sql_context.whenever_sqlerror` is `GOTO`. It SHALL NOT emit `RuntimeException` for any SQLCODE that has a defined group mapping.
- **AC 3.3**: THE Gate B code generator SHALL generate a RESP switch block using the correct taxonomy exception class for every EXEC CICS statement whose `cics_context.resp_variable` is non-null.
- **AC 3.4**: THE Gate B code generator SHALL add the correct import statement for every taxonomy exception class it uses. Generated files SHALL NOT have unresolved imports for exception classes.
- **AC 3.5**: THE Gate B code generator SHALL NOT generate any of the six prohibited anti-patterns listed in section 5.5.
- **AC 3.6**: A Gate B integration test suite SHALL verify correct exception generation for: (a) a file READ with AT END and INVALID KEY; (b) a COMPUTE with ON SIZE ERROR; (c) an EXEC SQL FETCH with WHENEVER NOT FOUND GOTO; (d) an EXEC CICS READ with RESP check covering NOTFND and default.
- **AC 3.7**: When the IR field for a condition handler is absent (null or missing), Gate B SHALL NOT generate an exception handler for that condition. It SHALL generate only the happy-path code.
- **AC 3.8**: THE Gate B prompt builder SHALL inject an `EXCEPTION_MAPPINGS` instruction block into the LLM system prompt for any paragraph whose IR contains at least one populated error-handling field (`at_end`, `invalid_key`, `size_error_handler`, `sql_context`, or `cics_context`). The `EXCEPTION_MAPPINGS` block SHALL: (a) list each COBOL condition present in the paragraph alongside its required Java exception class name (e.g., `"AT END → throw new CobolAtEndException()"`); (b) explicitly state the fully-qualified class name including package `com.migration.runtime.exception`; (c) include the instruction `"DO NOT use java.lang.RuntimeException, java.io.EOFException, java.io.IOException, or java.lang.Exception in place of the listed exception types"`; (d) provide one concrete example of the correct try/catch pattern for the dominant condition in the paragraph. The prompt builder SHALL NOT inject the full taxonomy — only the subset of exception classes applicable to the conditions present in the current paragraph's IR.

---

## 6. Requirement 4 — Gate D Validation and Correction

### 6.1 Detection Strategy

Gate D SHALL detect exception mapping violations in compiled Java as a specialised sub-class of the `CONTRACT_MISMATCH` error family. Detection operates in two modes: static pattern matching (deterministic, no LLM) and IR-cross-reference validation (semantic, may use LLM).

### 6.2 Static Detection Patterns (Deterministic)

| Detection Pattern | Violation Type | Correction Action |
|---|---|---|
| `catch (RuntimeException e) { }` | `SWALLOWED_GENERIC` | Replace with typed catch; body from IR handler statements |
| `catch (Exception e) { }` | `SWALLOWED_GENERIC` | Replace with typed catch; body from IR handler statements |
| `throw new RuntimeException(msg)` where msg contains `"sql"` | `WRONG_SQL_TYPE` | Replace with `CobolSqlGenericException(sqlCode)` |
| `throw new RuntimeException(msg)` where msg contains `"cics"` or `"resp"` | `WRONG_CICS_TYPE` | Replace with `CobolCicsGenericException(resp, resp2)` |
| `if (sqlCode != 0) { }` with empty or logging-only body AND no method call | `UNHANDLED_SQL` | Emit throw mapped exception per SQLCODE group |
| `if (resp != 0) { }` with empty or logging-only body AND no method call | `UNHANDLED_CICS` | Emit throw `CobolCicsGenericException(resp, resp2)` |

**Context-aware detection rule for `UNHANDLED_SQL` and `UNHANDLED_CICS`**: Gate D SHALL NOT flag an `if (sqlCode != 0)` or `if (resp != 0)` block as a violation when the block body contains a non-trivial method call or sets a named return flag that corresponds to explicit error-handling statements present in the IR paragraph. Specifically, if the IR `sql_context` or `cics_context.resp_checks` array contains a handler entry for the corresponding condition, and the generated Java block calls a method or sets a variable whose name matches the IR handler statements, the pattern is treated as a correct explicit handler — not an unhandled error. Gate D SHALL cross-reference the IR before emitting an `UNHANDLED_SQL` or `UNHANDLED_CICS` violation; static text matching alone is insufficient for these two pattern types.

### 6.3 IR Cross-Reference Validation (Semantic)

For each method in the compiled Java that corresponds to a COBOL paragraph with error handlers in the IR, Gate D SHALL verify that:

- A `try/catch` block exists whose catch type is assignment-compatible with the expected taxonomy class.
- The catch block body is non-empty (not swallowed).
- The exception type matches the SQLCODE group or CICS RESP group if the method contains SQL or CICS calls.

When a mismatch is found, Gate D SHALL classify the error as `EXCEPTION_MISMATCH` within the `CONTRACT_MISMATCH` family and route it to the `SELECTIVE_LLM` phase at iteration 3 or above.

### 6.4 Correction Hierarchy

Gate D SHALL attempt corrections in the following order, stopping at the first successful correction:

1. **Deterministic replacement** — the violation type maps to a known pattern with a mechanical fix. No LLM. Always attempted first.
2. **IR-guided template substitution** — use the IR handler statements to reconstruct the correct catch block body. No LLM if IR is available.
3. **LLM-assisted regeneration** — for corrections where the IR handler is insufficient to reconstruct the body. Uses `SELECTIVE_LLM` phase gating.
4. **Stub and MANUAL_REVIEW** — if all three attempts fail or the method has been flagged twice. Generates a catch block that throws `CobolRuntimeException` with a `TODO` marker.

### 6.5 Acceptance Criteria — Gate D Validation

- **AC 4.1**: THE Gate D classifier SHALL assign the `EXCEPTION_MISMATCH` sub-type to any error classified as `CONTRACT_MISMATCH` whose message matches one of the six static detection patterns in section 6.2. For `UNHANDLED_SQL` and `UNHANDLED_CICS` patterns specifically, classification SHALL only proceed after confirming via IR cross-reference that no explicit handler method call or return-flag assignment is present in the generated block body corresponding to the IR handler statements. A block that calls a method or sets a flag matching the IR handler SHALL NOT be classified as `UNHANDLED_SQL` or `UNHANDLED_CICS`.
- **AC 4.2**: THE Gate D deterministic healer SHALL replace a `SWALLOWED_GENERIC` catch block with a typed catch block when the corresponding COBOL paragraph in the IR has a populated `error_handlers` field. The replacement SHALL use the correct taxonomy class, not a placeholder.
- **AC 4.3**: THE Gate D healer SHALL NOT swallow an exception in its own correction output. Every generated catch block SHALL either: (a) re-throw the exception, (b) call a method that handles it, or (c) set a return value that propagates the error.
- **AC 4.4**: THE Gate D healer SHALL generate the correct import statement for any taxonomy class it introduces in a correction.
- **AC 4.5**: THE Gate D healer SHALL emit an `IterationTelemetry` record with `error_family=CONTRACT_MISMATCH` and a `fixes_applied` entry describing the exception type correction for each violation it fixes.
- **AC 4.6**: A Gate D unit test suite SHALL verify detection of each of the six static patterns listed in section 6.2 and confirm that the corresponding correction produces compilable Java using the correct taxonomy class.

---

## 7. Requirement 5 — SQLCODE Group Mapping Table

### 7.1 Mapping Principles

DB2 has hundreds of SQLCODE values. The mapping operates on named groups, not individual codes, to keep the table maintainable. Each group maps to exactly one Java exception class. Groups are disjoint — no SQLCODE belongs to more than one group.

Positive SQLCODEs indicate warnings or special conditions. Negative SQLCODEs indicate errors. SQLCODE 0 indicates success and requires no exception.

### 7.2 SQLCODE Group Table

| Group Name | SQLCODE Values | Java Exception | Common Cause |
|---|---|---|---|
| `NOT_FOUND` | `+100` | `CobolSqlNotFoundException` | No row returned from FETCH / SELECT |
| `DUPLICATE_KEY` | `-803` | `CobolDuplicateKeyException` | INSERT violates unique constraint |
| `DEADLOCK` | `-911, -913` | `CobolDeadlockException` | Resource lock / deadlock timeout |
| `INTEGRITY` | `-530, -531, -532, -533, -545` | `CobolSqlIntegrityException` | Foreign key / check constraint violation |
| `CONNECTION` | `-900, -901, -902, -904, -906` | `CobolSqlConnectionException` | DB2 unavailable / connection failure |
| `CURSOR` | `-501, -502, -503, -504, -505` | `CobolSqlGenericException` | Cursor not open / already open |
| `TIMEOUT` | `-911 (lock timeout only), -952` | `CobolDeadlockException` | Statement timeout |
| `TRUNCATION` | `+1, -302` | `CobolSqlGenericException` | Data truncation on assignment |
| `AUTH` | `-551, -552, -553, -554` | `CobolSqlGenericException` | Insufficient SQL privileges |
| `GENERIC_NEG` | Any negative SQLCODE not above | `CobolSqlGenericException` | All other SQL errors |

> **Note on SQLCODE -911**: -911 covers both deadlock and lock timeout in DB2. They are distinguishable via SQLERRMC. The mapping defaults to `CobolDeadlockException` for both. Portfolio-specific refinement may split them if SQLERRMC analysis is implemented.

### 7.3 SQLCODE Lookup Implementation

The SQLCODE mapping SHALL be implemented as a static lookup function `SqlcodeMapper.toException(int sqlCode) -> Class<? extends CobolSqlException>`. The function SHALL:

- Return `CobolSqlNotFoundException` for `sqlCode == 100`.
- Return the mapped group class for all explicitly listed negative codes.
- Return `CobolSqlGenericException` for any negative `sqlCode` not explicitly listed.
- Return `null` for `sqlCode == 0` (success — no exception).
- Return `null` for any positive `sqlCode` not explicitly listed (treated as warning, no exception).

**Acceptance Criteria:**

- **AC 5.1**: THE `SqlcodeMapper.toException()` function SHALL be a pure, stateless function with no I/O. Its return value for any given `sqlCode` SHALL be deterministic and not dependent on any external state.
- **AC 5.2**: THE `SqlcodeMapper` SHALL be independently unit-tested with at least one test case per group in section 7.2, plus boundary tests for `sqlCode=0`, `sqlCode=1`, and an unlisted negative code.
- **AC 5.3**: THE `SqlcodeMapper` table SHALL be externalizable to a configuration file (YAML or JSON) so that portfolio-specific SQLCODE additions can be made without recompilation. The file SHALL be loaded once at application startup and cached.

---

## 8. Requirement 6 — CICS RESP / RESP2 Group Mapping Table

### 8.1 CICS RESP Group Table

| RESP Value | CICS Condition | Common Command | Java Exception | Severity |
|---|---|---|---|---|
| `0` | NORMAL | Any | none (success) | — |
| `2` | DSIDERR | READ/WRITE TSQ | `CobolCicsQueueException` | ERROR |
| `3` | QIDERR | READQ TD / WRITEQ TD | `CobolCicsQueueException` | ERROR |
| `13` | NOTFND | READ / READNEXT / DELETE | `CobolCicsNotFoundException` | WARN |
| `16` | INVREQ | Any — invalid parameter | `CobolCicsInvalidRequestException` | ERROR |
| `22` | LENGERR | READ / RECEIVE / SEND | `CobolCicsLengthException` | ERROR |
| `25` | IOERR | READ / WRITE | `CobolCicsGenericException` | ERROR |
| `27` | NOSPACE | WRITE / WRITEQ | `CobolCicsGenericException` | ERROR |
| `28` | ITEMERR | READQ TS / WRITEQ TS | `CobolCicsQueueException` | ERROR |
| `44` | PGMIDERR | LINK / XCTL | `CobolCicsGenericException` | FATAL |
| `70` | NOTAUTH | Any — security violation | `CobolCicsGenericException` | FATAL |
| any other | — | — | `CobolCicsGenericException` | ERROR |

### 8.2 CicsRespMapper Implementation

The CICS RESP mapping SHALL be implemented as a static lookup function `CicsRespMapper.toException(int resp, int resp2) -> Class<? extends CobolCicsException>`. The same externalization and caching rules as `SqlcodeMapper` apply.

- **AC 6.1**: THE `CicsRespMapper.toException()` function SHALL return `null` for `resp == 0` (NORMAL — success).
- **AC 6.2**: THE `CicsRespMapper` SHALL be independently unit-tested with at least one test case per RESP group in section 8.1, plus a test for an unlisted non-zero RESP value (must return `CobolCicsGenericException`).
- **AC 6.3**: THE generated RESP switch block SHALL always include a `default` case that throws `CobolCicsGenericException`. The default case SHALL NOT be omitted even when all known RESP values from the IR `resp_checks` array are explicitly handled.

---

## 9. Requirement 7 — Backward Compatibility

- **AC 7.1**: ALL new taxonomy exception classes SHALL extend `CobolRuntimeException` which extends `RuntimeException`. Existing `catch (RuntimeException e)` blocks in non-generated utility code will still catch taxonomy exceptions without modification.
- **AC 7.2**: Gate B exception generation SHALL be controlled by a feature flag: `exception_hierarchy_enabled` (boolean, default `true`). When `false`, Gate B reverts to pre-feature behavior. This flag SHALL be present in `generation_config.yaml`.
- **AC 7.3**: Gate D exception detection SHALL be active by default but individually disableable per detection pattern via `gate_d_config.yaml` under the key `exception_detection.disabled_patterns` (list of violation type names from section 6.2).
- **AC 7.4**: Programs converted before this feature was enabled SHALL NOT be re-converted automatically. The wave plan SHALL only apply exception hierarchy correction to programs whose IR schema version is at or above `2.2`.
- **AC 7.5**: THE 95+ existing Gate D tests SHALL continue to pass after exception detection is added. Exception detection SHALL NOT alter the classification of errors in the existing nine-family classifier that do not match the six static detection patterns.

---

## 10. Non-Functional Requirements

- **NFR-1 PERFORMANCE**: `SqlcodeMapper.toException()` and `CicsRespMapper.toException()` SHALL complete in under 1ms per call (table lookup, no I/O). Gate B exception generation SHALL add less than 50ms to total Gate B runtime per program.
- **NFR-2 COMPLETENESS**: The SQLCODE group table SHALL cover at minimum the ten groups defined in section 7.2. The CICS RESP table SHALL cover at minimum the twelve RESP values in section 8.1. Both tables SHALL be documented as extensible.
- **NFR-3 TESTABILITY**: `SqlcodeMapper`, `CicsRespMapper`, and all Gate D detection patterns SHALL be independently unit-testable without instantiating `GateDDeepAgent` or `GateDIntegration`.
- **NFR-4 OBSERVABILITY**: Every exception type correction performed by Gate D SHALL be recorded in `IterationTelemetry.fixes_applied` with the field `exception_correction` containing: `violation_type`, `original_catch_type`, `corrected_catch_type`.

---

## 11. Requirement Traceability

| Req ID | Description | Implemented In |
|---|---|---|
| Req 1 | Java exception taxonomy hierarchy | `deep_agent_models.py` + exception package |
| Req 2 | IR schema extensions for error handling | `ir_schema.py` + `ir_parser.py` |
| Req 3 | Gate B code generation mapping rules | `gate_b_code_generator.py` |
| Req 4 | Gate D validation and correction | `gate_d_deep_agent.py` + `gate_d_integration.py` |
| Req 5 | SQLCODE group mapping table | `SqlcodeMapper` (new class) |
| Req 6 | CICS RESP/RESP2 group mapping table | `CicsRespMapper` (new class) |
| Req 7 | Backward compatibility and feature flags | `generation_config.yaml` + `gate_d_config.yaml` |

---

*End of Exception Hierarchy Requirements v1.1*
