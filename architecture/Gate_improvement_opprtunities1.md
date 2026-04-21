# Gate-by-Gate Improvement Opportunities

## Pipeline Overview (Current State)

```
Phase 1:   Maven Structure                (Gate A)
Phase 2:   Exceptions + Utilities         (Gate A)
Dialect:   Detection + IR Enrichment
Phase 3:   DTOs, Contexts, Copybooks      (Gate A)
Phase 4:   JPA Entities, SQL Entities     (Gate A)
Phase 4.5: Blueprint Planning             (Gate A.5)
Phase 4.5b: Documentation Agent
Phase 5:   Services (LLM generation)      (Gate B: B.1 -> B.2 -> B.3 -> B.7 -> B.8)
Phase 6:   Repositories                   (Gate A)
Phase 7:   Configuration, Runners, JCL    (Gate A)
Phase 8:   Type Consistency (7-pass)      (Gate C)
Phase 9:   Compilation + Healing          (Gate D, D.5)
Phase 9+:  Idiomatic Agent               (Phase 5.5)
Post:      Testing                        (Gate E)
Post:      Strict Quality Gates
```

---

## Gate A (Phases 1-4, 6-7): Structural Code Generation

### Phase 1: Maven Structure
**Current:** Generates pom.xml and directory layout.
**Gap:** No validation that the generated pom.xml actually resolves dependencies before proceeding.
**Improvement:** Run `mvn dependency:resolve -q` immediately after Phase 1. If it fails (bad groupId, missing parent, typo in dependency version), catch it here — not 8 phases later in Gate D when `mvn compile` fails with cryptic classpath errors. Cost: 2-3 seconds. Saves: entire Gate D healing cycles wasted on dependency issues.

### Phase 2: Exceptions + Utilities
**Current:** Generates exception hierarchy and CobolMathUtility. Skipped in append mode.
**Gap:** No inventory check — Phase 5 (services) may reference utility classes that Phase 2 didn't generate. Example: `DB2CursorHelper`, `FileStatusHelper`, `CICSAbendHandler`. These show up as "cannot find symbol" in Gate D.
**Improvement:** After Phase 2, build a registry of all generated utility class names. In Phase 5 (Gate B.1), when the LLM prompt includes available utilities, feed it this actual registry — not a hardcoded list. If the LLM generates a reference to a class not in the registry, either (a) generate a stub utility immediately, or (b) flag it pre-emptively before Gate D.

### Phase 3: DTOs, Program Contexts, Shared Copybooks, BMS DTOs
**Current:** Generates from IR data. No cross-validation.
**Gap 1:** Copybook DTOs are generated per-program. If two programs share the same copybook but the IR extracted slightly different field lists (e.g., one program uses REDEFINES, the other doesn't), you get two different DTOs for the same copybook. Gate C (Phase 8) tries to fix this, but it's patching after the fact.
**Improvement:** Deduplicate copybook DTOs at Phase 3 time. Merge field lists from all programs that reference the same copybook. Generate one canonical DTO. This eliminates a class of Gate C fixes entirely.

**Gap 2:** BMS DTO generation doesn't validate that the BMS map fields match the WORKING-STORAGE fields that SEND MAP / RECEIVE MAP actually use. Mismatches become runtime bugs, not compile errors.
**Improvement:** Cross-reference BMS map fields against IR's SEND MAP/RECEIVE MAP host variable lists. Log warnings for mismatches. Add missing fields to the DTO.

### Phase 4: JPA Entities + SQL Entities
**Current:** FILE SECTION records become JPA entities. SQL tables become separate entities. DB2 DDL enriches column types.
**Gap 1:** Entity field types are derived from PIC clauses via `_map_field_to_java_type`. This mapping is the #1 source of `incompatible types` errors in Gate D. The mapping happens here but the errors surface 5 phases later.
**Improvement:** After generating each entity, do a quick cross-check: for every field, verify the Java type matches what the IR says the field is used as in SQL statements (e.g., if a field is used in `WHERE balance > :host-var`, it must be numeric, not String). Flag mismatches immediately. This is cheap — the SQL extractor data is already in the IR.

**Gap 2:** SQL entities and FILE SECTION entities can represent the same table (one from COBOL FD, one from EXEC SQL). No deduplication.
**Improvement:** Before generating SQL entities, check if a FILE SECTION entity already maps to the same table. If so, merge columns into the existing entity instead of creating a duplicate.

### Phase 4.5: Blueprint Planning (Gate A.5)
**Current:** Builds blueprint per program from IR + EVR. Falls back to minimal blueprint if EVR is missing.
**Gap:** When EVR is missing, the fallback blueprint defaults ALL field types to String. This guarantees type mismatch errors in Gate D for any numeric/date field.
**Improvement:** When EVR is missing, use the PIC clause data from the IR to derive types (same logic as `_map_field_to_java_type`). A PIC S9(9)V99 should become BigDecimal in the blueprint even without EVR. The minimal fallback should be "PIC-derived types" not "everything is String."

### Phase 6: Repositories
**Current:** Generates Spring Data JPA repository interfaces. Validates entity existence. Skips working-storage variables.
**Gap:** Custom query methods generated from SQL analysis may have parameter types that don't match the entity field types (e.g., method takes `String accountId` but entity field is `Long accountId`). This compiles but fails at runtime.
**Improvement:** After generating each repository method, validate parameter types against the entity's actual field types. Fix mismatches at generation time.

### Phase 7: Configuration + Runners
**Current:** Generates MainApplication, application.yml, CommandLineRunners (batch), REST Controllers (online), JCL batch runner.
**Gap 1:** `@ComponentScan` base packages are derived from manifest. If a service was written to a package not in the scan list, Spring won't find it at runtime. No compile error — silent runtime failure.
**Improvement:** After Phase 7, collect all packages that contain `@Service`, `@Repository`, `@Component` classes. Verify they're all covered by `@ComponentScan`. Add missing packages.

**Gap 2:** REST controller request/response types are generated from program context or BMS DTOs. If the DTO was deduplicated or renamed in Phase 3, the controller references a stale name.
**Improvement:** Controller generation should look up the actual DTO class name from the writer's file registry, not reconstruct it from naming conventions.

---

## Gate B (Phase 5): Service Generation (LLM-Driven)

### B.1: LLM Generation
**Current:** Sends IR + blueprint + program summary + EVR + entities + repositories + gate_a_signatures to LLM. Self-learning bypass if confidence >= 0.6.
**Gap 1:** The LLM prompt includes repository method signatures, but not the actual entity field types. The LLM guesses types for repository calls, often wrong.
**Improvement:** Include entity field type mappings in the prompt context. "CustomerAccount has: accountId (Long), balance (BigDecimal), status (String)". This reduces type mismatch errors by giving the LLM ground truth.

**Gap 2:** When the LLM generates a service that calls another service (inter-program CALL), it guesses the callee's method signature. If the callee hasn't been generated yet (or was generated with different signatures), you get compile errors.
**Improvement:** Since blueprints for ALL programs are available at Phase 4.5, include callee service method signatures in the caller's LLM prompt. "You will call CustomerAccountService.processAccount(String) -> void". This is the same data the stub generator would use — use it proactively.

### B.2: Reviewer Agent / Gate B Deep Agent
**Current:** GateBDeepAgent does compile -> classify -> correct -> recompile loop. Falls back to static Reviewer Agent.
**Gap:** The Deep Agent compiles against `target/classes` but at this point only Phase 2-4 classes are compiled. Service dependencies (other services) aren't compiled yet. So "cannot find symbol: class OtherService" errors are phantom errors — same problem as Gate D but at Gate B level.
**Improvement:** For Gate B.2 compilation checks, add stub `.class` files for all service classes (from blueprints) to the classpath before running javac. Same stub strategy as the file-level compilation requirement — but applied earlier.

### B.3: Regex Sanitization
**Current:** `_apply_method_naming_enforcement` and `_apply_alter_handling`. Wrapped in try/except — fails silently.
**Gap:** Silent failure means broken method names or ALTER handling slip through to Gate D.
**Improvement:** Log the specific regex that failed and the input that caused it. Don't swallow the exception — at minimum log at WARNING with the program name so the developer knows which program has unsanitized code.

### B.7: CobolMath Arity Fix
**Current:** Flags mismatches but "never modifies code."
**Gap:** It flags but doesn't fix. The flag is logged but not persisted anywhere. Gate D has to rediscover and fix the same issue.
**Improvement:** Either fix the arity mismatch here (it's a known pattern — add/remove parameters to match CobolMathUtility signatures), or persist the flag in a structured format that Gate D can consume directly instead of re-analyzing.

### B.8: Post-LLM Validation (5 Critical Sanitizers)
**Current:** Always runs. Applies structural fixes.
**Gap:** No visibility into what B.8 actually fixed. The log says "Applied 3 fixes" but not what they were. If B.8 is fixing the same patterns repeatedly across programs, that's a signal that B.1's prompt needs improvement.
**Improvement:** Persist B.8 fix details per program: `{program: "PROGA", fixes: ["removed duplicate import", "fixed unclosed brace", "added missing semicolon"]}`. Aggregate across programs to identify systematic LLM prompt issues.

---

## Gate C (Phase 8): Type Consistency

**Current:** 7-pass structural repair on written Java files. Normalizes field types across entities, DTOs, and services. Detects oscillation.
**Gap 1:** Gate C runs AFTER all code is written. It reads files from disk, patches them, writes back. If Phase 4 generated an entity with `String balance` and Phase 5 generated a service using `BigDecimal balance`, Gate C has to figure out which one is right. It often picks wrong because it has no access to the original PIC clause.
**Improvement:** Pass the IR's PIC-to-Java type mapping as the "source of truth" to Gate C. When there's a conflict between entity type and service type, the PIC clause wins. This eliminates the "which side is right?" ambiguity.

**Gap 2:** Gate C only normalizes types. It doesn't check method signatures across service boundaries. If ServiceA calls ServiceB.getBalance() expecting BigDecimal but ServiceB returns String, Gate C won't catch it.
**Improvement:** Add a cross-service method signature consistency pass. For each inter-service call, verify the caller's expected return type matches the callee's actual return type. Fix the caller to match the callee (callee is the source of truth).

---

## Gate D (Phase 9): Compilation + Healing

**Already covered in FILE_LEVEL_COMPILATION_REQ.md** — file-level compilation, stub generation, health report.

### Additional Gate D improvements:

**Gap 1:** Gate D Deep Agent merges EVR from ALL programs into one registry. If two programs define the same field name with different types, the merge silently picks one.
**Improvement:** Detect and log EVR merge conflicts. Use the program-specific EVR when healing that program's file, not the merged global EVR.

**Gap 2:** Gate D.5 (Structural Completeness) runs after compilation succeeds. It checks branch/loop coverage. But it only logs defects — it doesn't feed them back to the LLM for correction in the same pipeline run.
**Improvement:** When Gate D.5 finds defects and `gate_d5.auto_correct` is enabled, feed the defect list + original IR back to the LLM for a targeted fix. One more LLM call per defective file, but it closes the loop within the same run.

---

## Gate E (Post-Pipeline): Testing

**Current:** Generates test files, runs `mvn test`, writes testing_report.json.
**Gap 1:** Tests are generated AFTER all healing is done. If healing changed method signatures, the tests may reference stale signatures.
**Improvement:** Generate tests from the final written Java files (post-healing), not from the blueprint. Read the actual service class, extract its public methods, generate tests against those.

**Gap 2:** Test generation has no access to the COBOL program's expected behavior. Tests only verify "does it compile and not throw NPE" — not "does it produce the correct output."
**Improvement:** Use the program summary (which describes business logic in English) to generate assertion-based tests. "Given account 12345, processAccount should return status ACTIVE" — derived from the summary's description of the COBOL program's behavior.

---

## Cross-Cutting Improvements (Not Gate-Specific)

### 1. Feedback Loop from Gate D to Gate B
**Current:** Gate D fixes compilation errors. Gate B generated the code that caused them. No feedback.
**Improvement:** After a conversion run, aggregate Gate D error patterns per program. Feed the top error patterns back into Gate B.1's LLM prompt as "avoid these patterns" instructions. Over time, Gate D should have fewer errors to fix.

### 2. Conversion Report Enrichment
**Current:** `conversion_report.json` has basic stats.
**Improvement:** Add per-program: which gate fixed what, how many LLM calls per program, which programs used self-learning bypass, which programs hit stop-ship, which programs needed stubs. This gives the developer a single file to understand the full conversion health.

### 3. IR Validation Gate (New — Between Analysis and Conversion)
**Current:** The conversion engine trusts the IR from the analysis engine. If the IR is malformed (missing procedures, empty SQL statements, broken field mappings), every downstream gate suffers.
**Improvement:** Add a Gate 0 (IR Validation) that runs before Phase 1. Validate: every procedure has at least one statement, every SQL statement has at least one table, every field has a PIC clause or explicit type, every CALL target exists in the dependency graph. Reject programs with invalid IR upfront instead of discovering issues in Gate D.
