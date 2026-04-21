# Implementation Plan: CICS TS/TD Queue Support

## Overview

Extend the COBOL-to-Java code converter pipeline to handle CICS Temporary Storage (TS) and Transient Data (TD) queue commands across all stages: enum/IR models, detection, IR enrichment, code generation, Gate C fixing, Gate D hints, configuration, Jinja2 template, and end-to-end smoke tests. Implementation is in Python (pipeline) producing Java (generated output). Testing uses Hypothesis for property-based tests.

## Tasks

- [x] 1. Extend IR models with queue command types and resource types
  - [x] 1.1 Add six new CicsCommandType enum members (WRITEQ_TS, READQ_TS, DELETEQ_TS, WRITEQ_TD, READQ_TD, DELETEQ_TD) and two new CicsResourceType members (QUEUE_TS, QUEUE_TD) in `core/advanced_ir_models.py`
    - Add enum values after existing members
    - Preserve existing QUEUE resource type for backward compatibility
    - _Requirements: 1.1, 1.2, 3.9_

  - [x] 1.2 Add `queues_accessed: List[str]` field to the CicsIR dataclass in `core/advanced_ir_models.py`
    - Default to empty list via `field(default_factory=list)`
    - _Requirements: 12.1, 12.2, 12.3_

  - [x] 1.3 Add `to_dict()` and `from_dict()` classmethods to CicsCommand, CicsParameter, and CicsIR in `core/advanced_ir_models.py`
    - `to_dict()` serializes all fields including enum values as their string representations
    - `from_dict()` reconstructs enum fields (CicsCommandType, CicsResourceType) from their string values
    - CicsParameter serialization must preserve `name`, `value`, and `is_expression` fields
    - CicsIR serialization must include `queues_accessed` list
    - Required for Property 16 (dict round-trip) — without these methods the property test has nothing to call
    - _Requirements: 13.6_

  - [ ]* 1.4 Write property test for CicsIR queues_accessed uniqueness invariant
    - **Property 4: CicsIR queues_accessed uniqueness invariant**
    - **Validates: Requirements 3.8, 12.2, 12.3**

  - [ ]* 1.5 Write property test for backward compatibility of non-queue QUEUE parameters
    - **Property 3: Backward compatibility for non-queue QUEUE parameters**
    - **Validates: Requirements 3.9**

  - [ ]* 1.6 Write unit tests for enum values and CicsIR field existence
    - Verify all 6 new CicsCommandType values exist with correct `.value` strings
    - Verify QUEUE_TS and QUEUE_TD resource types exist
    - Verify CicsIR has queues_accessed attribute defaulting to empty list
    - _Requirements: 1.1, 1.2, 12.1_

- [x] 2. Extend CicsDialectPlugin for queue command detection and IR enrichment
  - [x] 2.1 Extend `detect()` in `core/dialect/cics_plugin.py` to count queue-specific commands
    - Add regex for `EXEC\s+CICS\s+(?:WRITEQ|READQ|DELETEQ)\s+(?:TS|TD)` 
    - Include `cics_queue_commands_count` in metadata when queue_count > 0
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [x] 2.2 Extend `enrich_ir()` in `core/dialect/cics_plugin.py` — TS/TD qualifier detection and CicsCommandType/CicsResourceType mapping
    - Detect WRITEQ/READQ/DELETEQ verbs followed by TS or TD qualifier in EXEC CICS blocks
    - Map verb+qualifier to the correct CicsCommandType (e.g., WRITEQ + TS → WRITEQ_TS)
    - Set CicsResourceType to QUEUE_TS or QUEUE_TD for queue commands
    - Non-queue commands with QUEUE param keep generic CicsResourceType.QUEUE (backward compat)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.9_

  - [x] 2.3 Implement shared queue parameter extraction helper in `core/dialect/cics_plugin.py`
    - Extract 9 parameters: QUEUE, FROM/INTO, LENGTH, ITEM, NUMITEMS, REWRITE, NEXT, RESP, RESP2
    - Set CicsParameter.is_expression=True for field references (e.g., QUEUE(WS-VAR)), False for literals (e.g., QUEUE('NAME'))
    - REWRITE and NEXT are boolean flags: is_expression=False, value="true"
    - Populate CicsCommand.resp_field and resp2_field when RESP/RESP2 present
    - Shared across all 6 queue command types — one helper, not six copy-pasted blocks
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [x] 2.4 Populate CicsIR.queues_accessed with deduplicated queue names in `core/dialect/cics_plugin.py`
    - After building each queue CicsCommand, extract queue name from resource_name
    - Append to CicsIR.queues_accessed only if not already present
    - _Requirements: 3.8, 12.2, 12.3_

  - [x] 2.5 Extend `get_gate_d_hints()` in `core/dialect/cics_plugin.py` with queue-specific hints
    - Add hint for errors containing "CicsQueueException" or "CicsQueueService"
    - Add hint for missing queue method names (writeTsQueue, readTsQueue, etc.)
    - _Requirements: 9.1, 9.2_

  - [ ]* 2.6 Write property test for queue command detection
    - **Property 1: Queue command detection**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7**

  - [ ]* 2.7 Write property test for queue command parsing preserves all parameters
    - **Property 2: Queue command parsing preserves all parameters**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7**

  - [ ]* 2.8 Write property test for Gate D queue hints
    - **Property 18: Gate D queue hints for error messages**
    - **Validates: Requirements 9.1, 9.2**

- [x] 3. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Extend CicsCodeGenerator for queue code generation
  - [x] 4.1 Add six new CicsJavaPattern entries to `_initialize_cics_patterns()` in `core/cics_code_generator.py`
    - WRITEQ_TS → calls `cicsQueueService.writeTsQueue(queueName, QueueDataSerializer.toBytes(fromVar))`
    - WRITEQ_TS with REWRITE → calls `cicsQueueService.rewriteTsQueue(queueName, itemNumber, QueueDataSerializer.toBytes(fromVar))`
    - READQ_TS → calls `cicsQueueService.readTsQueue(queueName, itemNumber)` with `QueueDataSerializer.fromBytes()` for INTO
    - READQ_TS with NEXT → calls `cicsQueueService.readNextTsQueue(queueName)` with `QueueDataSerializer.fromBytes()` for INTO
    - DELETEQ_TS → calls `cicsQueueService.deleteTsQueue(queueName)`
    - WRITEQ_TD → calls `cicsQueueService.writeTdQueue(queueName, QueueDataSerializer.toBytes(fromVar))`
    - READQ_TD → calls `cicsQueueService.readTdQueue(queueName)` with `QueueDataSerializer.fromBytes()` for INTO
    - DELETEQ_TD → calls `cicsQueueService.deleteTdQueue(queueName)`
    - Each pattern includes RESP field error handling via CicsResponseCodes when resp_field is set
    - LENGTH and NUMITEMS parsed for IR fidelity but not passed to runtime methods
    - When CicsParameter.is_expression is True for the QUEUE parameter, emit `ctx.getWsQueueName()` using the existing variable-mapping lookup (same helper as CICS READ/WRITE filename handling); when False, emit the literal string directly
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 5.1, 5.2, 5.3, 5.4_

  - [x] 4.2 Add `@Autowired private CicsQueueService cicsQueueService;` injection in `generate_cics_service_class()` when any queue command is present in CicsIR
    - _Requirements: 4.7_

  - [x] 4.3 Generate CicsQueueException class in `generate_cics_exception_classes()` in `core/cics_code_generator.py`
    - CicsQueueException extends CicsOperationException with responseCode field
    - Constructor accepts message and responseCode
    - Getter method getResponseCode()
    - _Requirements: 7.1, 7.2_

  - [x] 4.4 Generate QueueDataSerializer utility class in `generate_cics_exception_classes()` in `core/cics_code_generator.py`
    - Static toBytes(String) using StandardCharsets.UTF_8
    - Static fromBytes(byte[]) using StandardCharsets.UTF_8
    - No generic Object serialization, no Serializable requirement
    - _Requirements: 6.18, 6.19_

  - [x] 4.5 Extend CicsResponseCodes generation in `generate_cics_exception_classes()` in `core/cics_code_generator.py`
    - ADD QIDERR="44" and ITEMERR="26" constants to existing set (do not overwrite NORMAL, NOTFND, DUPKEY, INVREQ, IOERR, NOSPACE, NOTOPEN)
    - Add `else if (e instanceof CicsQueueException)` branch to getErrorCode() before the generic IOERR fallback
    - _Requirements: 7.3, 7.4_

  - [ ]* 4.6 Write Python property test for code generation mapping queue commands to correct service calls
    - **Property 5: Code generation maps queue commands to correct service calls**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 5.1, 5.2, 5.3, 5.4**

  - [ ]* 4.7 Write Python property test for queue command IR dict round-trip
    - **Property 16: Queue command IR dict round-trip**
    - **Validates: Requirements 13.6**

- [x] 5. Add configuration keys and create Jinja2 template
  - [x] 5.1 Add `generate_queue_service: true` and `queue_max_bytes_per_queue: 0` to `cics_generation` section in `config/generation_config.yaml`
    - _Requirements: 10.1, 10.4_

  - [x] 5.2 Create `templates/config/cics_queue_service.java.j2` Jinja2 template
    - Accept parameters: package, queue_names, has_ts_queues, has_td_queues, max_bytes_per_queue, exception_package
    - Emit `public static final String QUEUE_XXX = "XXX"` constants from queue_names
    - Produce @Service class with ConcurrentHashMap-based TS storage (synchronized inner lists, AtomicInteger cursors)
    - Produce ConcurrentLinkedQueue-based TD storage
    - Include per-TD-queue `AtomicLong` byte counter alongside each `ConcurrentLinkedQueue` for NOSPACE enforcement — `ConcurrentLinkedQueue.size()` is O(N) and doesn't track bytes; the counter is updated atomically on write/read/delete
    - Include all queue methods: writeTsQueue, rewriteTsQueue, readTsQueue, readNextTsQueue, deleteTsQueue, writeTdQueue, readTdQueue, deleteTdQueue
    - Include error conditions: QIDERR, ITEMERR, NOSPACE with CicsQueueException throws
    - Include thread-safe compound operations with synchronized blocks
    - Conditionally include TS/TD sections based on has_ts_queues/has_td_queues flags
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10, 6.11, 6.12, 6.13, 6.14, 6.15, 6.16, 6.17, 11.1, 11.2, 11.3, 11.4_

  - [x] 5.3 Wire template rendering into CicsCodeGenerator — render `cics_queue_service.java.j2` when `generate_queue_service` is true and queue commands exist in CicsIR
    - Pass queue_names from CicsIR.queues_accessed, has_ts_queues/has_td_queues from command types, max_bytes_per_queue from config
    - Skip generation when generate_queue_service is false
    - _Requirements: 10.2, 10.3_

  - [ ]* 5.4 Write property test for Jinja2 template rendering produces valid Java
    - **Property 19: Jinja2 template rendering produces valid Java**
    - **Validates: Requirements 11.2, 11.3, 11.4**

  - [ ]* 5.5 Write unit tests for configuration toggle behavior
    - Test generate_queue_service=false skips queue service generation
    - Test generate_queue_service=true with queue commands produces queue service
    - _Requirements: 10.1, 10.2, 10.3, 10.4_

- [x] 6. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Extend Gate C fixers for queue compilation errors
  - [x] 7.1 Add three new error patterns to `CICS_ERROR_PATTERNS` in `core/gate_c/cics_fixers.py`
    - `cics_queue_item_number_type`: incompatible types String to int/Integer for queue item numbers
    - `cics_missing_queue_service`: cannot find symbol variable cicsQueueService
    - `cics_missing_queue_exception_import`: cannot find symbol class CicsQueueException
    - _Requirements: 8.4_

  - [x] 7.2 Add three explicit dispatch branches in `fix_cics_repository_errors()` for the new queue error patterns
    - Each pattern gets its own `elif re.search(...)` branch in the error-driven dispatch loop
    - `cics_queue_item_number_type` → calls `_fix_queue_item_number_type`
    - `cics_missing_queue_service` → calls `_fix_missing_queue_service`
    - `cics_missing_queue_exception_import` → calls `_fix_missing_queue_exception_import`
    - _Requirements: 8.5_

  - [x] 7.3 Implement three new fix methods in CicsFixers
    - `_fix_queue_item_number_type`: wraps String expression with `Integer.parseInt()`
    - `_fix_missing_queue_service`: injects `@Autowired private CicsQueueService cicsQueueService;` field
    - `_fix_missing_queue_exception_import`: adds the import statement for CicsQueueException
    - Each fix is idempotent
    - _Requirements: 8.1, 8.2, 8.3_

  - [ ]* 7.4 Write Python property test for Gate C queue fixers
    - **Property 17: Gate C queue fixers correct compilation errors**
    - **Validates: Requirements 8.1, 8.2, 8.3**

  - [ ]* 7.5 Write unit tests for Gate C dispatch branches
    - Verify each new pattern has a corresponding dispatch branch (not just dict entry)
    - _Requirements: 8.4, 8.5_

- [x] 8. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Create end-to-end smoke test fixtures, JUnit runtime tests, and integration test
  - [x] 9.1 Create sample COBOL test fixture containing all six queue command types
    - Include WRITEQ TS, READQ TS, DELETEQ TS, WRITEQ TD, READQ TD, DELETEQ TD
    - Exercise both literal queue names (QUEUE('TESTQ')) and field-reference queue names (QUEUE(WS-QUEUE-NAME))
    - _Requirements: 14.1, 14.2_

  - [x] 9.2 Create CicsQueueServiceIT JUnit integration test class (generated alongside queue service) covering Java runtime properties
    - **Properties 6-15, 20 must be tested in Java (not Python) because they exercise the generated CicsQueueService runtime**
    - TS write-read round-trip: writeTsQueue → readTsQueue returns original value, items numbered 1..N, non-destructive reads (Property 6)
    - TS rewrite: rewriteTsQueue replaces item data at index, other items unchanged (Property 7)
    - TS sequential cursor: readNextTsQueue returns items in write order, non-destructive (Property 8)
    - TS delete then QIDERR: deleteTsQueue → subsequent read throws CicsQueueException QIDERR (Property 9)
    - TD FIFO destructive read: writeTdQueue → readTdQueue returns FIFO order, removes item (Property 10)
    - TD delete purges: deleteTdQueue → subsequent read throws QIDERR (Property 11)
    - QIDERR on non-existent queue: read/delete on never-written queue throws QIDERR (Property 12)
    - ITEMERR on out-of-range item: readTsQueue with k < 1 or k > N throws ITEMERR (Property 13)
    - NOSPACE on storage limit: write exceeding maxBytesPerQueue throws NOSPACE; 0 = no limit (Property 14)
    - QueueDataSerializer round-trip: toBytes(s) → fromBytes returns original String (Property 15)
    - Concurrent writes: N threads calling writeTsQueue produce N items with unique item numbers (Property 20)
    - Wire into docker_maven.py execution via `mvn test`
    - _Requirements: 6.1-6.19, 14.3, 14.4, 14.5, 14.6, 14.7_

  - [x] 9.3 Write Python integration test verifying sample COBOL → IR → Java → compile pipeline
    - Run full pipeline on sample COBOL fixture
    - Verify generated Java compiles without errors
    - _Requirements: 14.1, 14.2, 14.3_

- [ ] 10. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- **Test language split**: Properties 1-5, 16-19 are Python Hypothesis tests (they exercise Python pipeline code: detection, parsing, codegen, template rendering, Gate C fixers). Properties 6-15 and 20 are JUnit tests in CicsQueueServiceIT.java (they exercise the generated Java runtime: queue semantics, thread safety, error conditions). You cannot test Java `synchronized` blocks or `ConcurrentHashMap` behavior from Python.
- Python property tests use Hypothesis with ≥100 iterations per property
- Java runtime tests in CicsQueueServiceIT use JUnit parameterized tests, executed via `mvn test` through docker_maven.py
- Python pipeline code is in `code-converter-cobol-java/backend_conversion_engine/`
- Generated Java output uses Spring Boot 3.x with JDK 17
