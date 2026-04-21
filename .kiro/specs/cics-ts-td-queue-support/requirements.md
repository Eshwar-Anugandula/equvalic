# Requirements Document

## Introduction

This feature adds CICS Temporary Storage (TS) and Transient Data (TD) queue command support to the COBOL-to-Java code converter. COBOL programs frequently use `EXEC CICS WRITEQ TS`, `READQ TS`, `DELETEQ TS`, `WRITEQ TD`, and `READQ TD` commands for inter-program communication, scratch-pad storage, and logging. The converter currently has no handling for these commands — they fall through to the unsupported-command placeholder. This feature extends every pipeline stage (detection, IR enrichment, code generation, Gate C fixing, Gate D hints) so that queue operations are converted to idiomatic Spring Boot Java using an in-memory or pluggable queue abstraction.

## Glossary

- **Converter**: The COBOL-to-Java backend conversion engine (the overall system under change).
- **CicsCodeGenerator**: The component (`core/cics_code_generator.py`) that maps `CicsCommand` objects to Java code patterns.
- **CicsDialectPlugin**: The dialect plugin (`core/dialect/cics_plugin.py`) responsible for detecting EXEC CICS blocks and enriching the IR.
- **CicsFixers**: The Gate C component (`core/gate_c/cics_fixers.py`) that applies data-driven compilation-error fixes for CICS-generated Java code.
- **IR**: Intermediate Representation — the structured model of a parsed COBOL program.
- **CicsCommandType**: The enum (`core/advanced_ir_models.py`) listing all recognized CICS command verbs.
- **CicsCommand**: The dataclass representing a single parsed CICS command with its parameters, resource info, and error-handling fields.
- **TS_Queue**: A CICS Temporary Storage queue — a named, item-numbered, in-memory or auxiliary storage area.
- **TD_Queue**: A CICS Transient Data queue — a named destination for sequential record I/O (intrapartition or extrapartition).
- **Queue_Item**: A single data record stored in a TS queue, identified by queue name and item number.
- **WRITEQ_TS**: The CICS command that writes (appends or rewrites) an item to a Temporary Storage queue.
- **READQ_TS**: The CICS command that reads an item from a Temporary Storage queue by item number.
- **DELETEQ_TS**: The CICS command that deletes an entire Temporary Storage queue.
- **WRITEQ_TD**: The CICS command that writes a record to a Transient Data queue destination.
- **READQ_TD**: The CICS command that reads the next record from a Transient Data queue destination.
- **DELETEQ_TD**: The CICS command that purges all records from a Transient Data queue destination.
- **CicsQueueService**: The generated Spring service class that provides the Java runtime abstraction for TS and TD queue operations.
- **CicsQueueException**: The exception class raised when a queue operation fails (e.g., QIDERR, ITEMERR, NOSPACE).
- **QueueDataSerializer**: A utility class providing toBytes(String) and fromBytes(byte[]) methods for converting between String values and the byte[] wire format used at the CicsQueueService API boundary, using UTF-8 encoding.
- **Queue_Name**: A 1-to-16 character identifier for a CICS TS or TD queue.
- **Item_Number**: A 1-based integer identifying a specific item within a TS queue.

## Requirements

### Requirement 1: CicsCommandType Enum Extension

**User Story:** As a converter developer, I want the CicsCommandType enum to include queue command variants, so that the IR can represent TS and TD queue operations.

#### Acceptance Criteria

1. THE CicsCommandType enum SHALL include the values WRITEQ_TS, READQ_TS, DELETEQ_TS, WRITEQ_TD, READQ_TD, and DELETEQ_TD.
2. WHEN a queue command value is accessed, THE CicsCommandType enum SHALL return the string representation matching the command name (e.g., "WRITEQ_TS").

### Requirement 2: CICS Queue Command Detection

**User Story:** As a converter developer, I want the CicsDialectPlugin to detect EXEC CICS queue commands in COBOL source, so that programs using TS/TD queues are identified during the detection phase.

#### Acceptance Criteria

1. WHEN COBOL source contains an EXEC CICS WRITEQ TS block, THE CicsDialectPlugin SHALL detect the program as a CICS program.
2. WHEN COBOL source contains an EXEC CICS READQ TS block, THE CicsDialectPlugin SHALL detect the program as a CICS program.
3. WHEN COBOL source contains an EXEC CICS DELETEQ TS block, THE CicsDialectPlugin SHALL detect the program as a CICS program.
4. WHEN COBOL source contains an EXEC CICS WRITEQ TD block, THE CicsDialectPlugin SHALL detect the program as a CICS program.
5. WHEN COBOL source contains an EXEC CICS READQ TD block, THE CicsDialectPlugin SHALL detect the program as a CICS program.
6. WHEN COBOL source contains an EXEC CICS DELETEQ TD block, THE CicsDialectPlugin SHALL detect the program as a CICS program.
7. WHEN COBOL source contains queue commands, THE CicsDialectPlugin SHALL include the queue command count in the detection metadata under the key "cics_queue_commands_count".

### Requirement 3: IR Enrichment for Queue Commands

**User Story:** As a converter developer, I want queue commands to be represented in the IR with their full parameter set, so that code generation has all the information needed to produce correct Java.

#### Acceptance Criteria

1. WHEN a WRITEQ TS command is parsed, THE Converter SHALL create a CicsCommand with command_type WRITEQ_TS, resource_type QUEUE, and parameters for QUEUE, FROM, LENGTH, ITEM, NUMITEMS, and REWRITE (when present in the COBOL source).
2. WHEN a READQ TS command is parsed, THE Converter SHALL create a CicsCommand with command_type READQ_TS, resource_type QUEUE, and parameters for QUEUE, INTO, LENGTH, ITEM, NUMITEMS, and NEXT (when present in the COBOL source).
3. WHEN a DELETEQ TS command is parsed, THE Converter SHALL create a CicsCommand with command_type DELETEQ_TS, resource_type QUEUE, and parameters for QUEUE.
4. WHEN a WRITEQ TD command is parsed, THE Converter SHALL create a CicsCommand with command_type WRITEQ_TD, resource_type QUEUE, and parameters for QUEUE, FROM, and LENGTH (when present in the COBOL source).
5. WHEN a READQ TD command is parsed, THE Converter SHALL create a CicsCommand with command_type READQ_TD, resource_type QUEUE, and parameters for QUEUE, INTO, and LENGTH (when present in the COBOL source).
6. WHEN a DELETEQ TD command is parsed, THE Converter SHALL create a CicsCommand with command_type DELETEQ_TD, resource_type QUEUE, and parameters for QUEUE.
7. WHEN a queue command includes RESP and RESP2 options, THE Converter SHALL populate the resp_field and resp2_field attributes on the CicsCommand.
8. THE CicsIR SHALL track queue names accessed by the program in a new "queues_accessed" list attribute.
9. CICS commands other than WRITEQ, READQ, and DELETEQ that contain a QUEUE parameter SHALL retain the existing generic resource_type QUEUE behavior. The new QUEUE_TS and QUEUE_TD resource types SHALL only be assigned to WRITEQ/READQ/DELETEQ commands with the TS or TD qualifier.

### Requirement 4: TS Queue Java Code Generation

**User Story:** As a converter developer, I want the CicsCodeGenerator to produce Spring Boot Java code for TS queue operations, so that converted programs can read, write, and delete temporary storage queue items.

#### Acceptance Criteria

1. WHEN a WRITEQ_TS command is processed, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.writeTsQueue with the queue name, a byte[] data payload, and optional item number.
2. WHEN a WRITEQ_TS command has the REWRITE parameter, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.rewriteTsQueue with the queue name, item number, and byte[] data payload.
3. WHEN a READQ_TS command is processed, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.readTsQueue with the queue name and item number, receiving a byte[] result.
4. WHEN a READQ_TS command has the NEXT parameter, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.readNextTsQueue with the queue name, receiving a byte[] result.
5. WHEN a DELETEQ_TS command is processed, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.deleteTsQueue with the queue name.
6. WHEN a TS queue command has a RESP field, THE CicsCodeGenerator SHALL produce error-handling code that sets the RESP field to the appropriate CICS response code on failure.
7. THE CicsCodeGenerator SHALL add CicsQueueService as an @Autowired dependency in the generated service class when any queue command is present.
8. WHEN a WRITEQ_TS or WRITEQ_TD command references a COBOL FROM(data-area), THE CicsCodeGenerator SHALL emit a QueueDataSerializer.toBytes() call to convert the String representation to byte[] before passing it to CicsQueueService.
9. WHEN a READQ_TS or READQ_TD command references a COBOL INTO(data-area), THE CicsCodeGenerator SHALL emit a QueueDataSerializer.fromBytes() call to convert the byte[] result back to a String for assignment to the target variable.

### Requirement 5: TD Queue Java Code Generation

**User Story:** As a converter developer, I want the CicsCodeGenerator to produce Spring Boot Java code for TD queue operations, so that converted programs can read from and write to transient data destinations.

#### Acceptance Criteria

1. WHEN a WRITEQ_TD command is processed, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.writeTdQueue with the queue name and byte[] data payload.
2. WHEN a READQ_TD command is processed, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.readTdQueue with the queue name, receiving a byte[] result.
3. WHEN a DELETEQ_TD command is processed, THE CicsCodeGenerator SHALL produce a Java method that calls CicsQueueService.deleteTdQueue with the queue name.
4. WHEN a TD queue command has a RESP field, THE CicsCodeGenerator SHALL produce error-handling code that sets the RESP field to the appropriate CICS response code on failure.

### Requirement 6: CicsQueueService Runtime Abstraction

**User Story:** As a converter developer, I want a generated CicsQueueService class that provides the runtime queue abstraction, so that converted Java programs have a working implementation for queue operations.

#### Acceptance Criteria

1. THE CicsCodeGenerator SHALL generate a CicsQueueService class annotated with @Service.
2. THE CicsQueueService SHALL use byte[] as the data type for all queue read and write operations at its API boundary, faithful to CICS memory-block semantics.
3. THE CicsQueueService SHALL provide a writeTsQueue method that stores a byte[] item in a named TS queue and returns the assigned item number.
4. THE CicsQueueService SHALL provide a rewriteTsQueue method that replaces an existing byte[] item in a named TS queue at a specified item number.
5. THE CicsQueueService SHALL provide a readTsQueue method that retrieves a byte[] item from a named TS queue by item number.
6. THE CicsQueueService SHALL provide a readNextTsQueue method that retrieves the next sequential byte[] item from a named TS queue.
7. THE CicsQueueService SHALL provide a deleteTsQueue method that removes all items from a named TS queue.
8. THE CicsQueueService SHALL provide a writeTdQueue method that appends a byte[] record to a named TD queue.
9. THE CicsQueueService SHALL provide a readTdQueue method that retrieves and removes the next byte[] record from a named TD queue.
10. THE CicsQueueService SHALL provide a deleteTdQueue method that purges all records from a named TD queue.
11. IF a queue operation references a Queue_Name that does not exist, THEN THE CicsQueueService SHALL throw a CicsQueueException with response code QIDERR.
12. IF a TS queue read operation references an Item_Number that does not exist, THEN THE CicsQueueService SHALL throw a CicsQueueException with response code ITEMERR.
13. IF a TS queue write operation exceeds the configured storage limit, THEN THE CicsQueueService SHALL throw a CicsQueueException with response code NOSPACE. The storage limit is configured via the generation_config.yaml key cics_generation.queue_max_bytes_per_queue (integer, bytes). IF the key is absent or set to 0, THE CicsQueueService SHALL impose no storage limit.
14. Items in a TS queue SHALL be numbered starting at 1 and assigned sequentially in write order; WHEN writeTsQueue is called without an explicit item number, THE CicsQueueService SHALL assign the next sequential integer.
15. WHEN writeTsQueue is called with an explicit item number that already exists, THE CicsQueueService SHALL treat it as a rewrite of that item.
16. WHEN readTsQueue is called with item number n, THE CicsQueueService SHALL return the n-th item written to the queue (1-based). readTsQueue SHALL NOT remove the item from the queue; the same item may be read repeatedly.
17. WHEN readNextTsQueue is called, THE CicsQueueService SHALL return the item after the last item read, starting from item 1 on the first call for a given queue. readNextTsQueue SHALL NOT remove the item from the queue.
18. THE CicsCodeGenerator SHALL generate a QueueDataSerializer utility class providing a static toBytes(String) method that converts a String to byte[] using UTF-8 encoding, and a static fromBytes(byte[]) method that converts byte[] back to String using UTF-8 encoding. The v1 API boundary accepts only String and byte[] — not generic Object — because COBOL queue data is typically raw record bytes or formatted strings, and not all generated DTOs (e.g., ProgramContext) implement java.io.Serializable.
19. THE QueueDataSerializer SHALL use java.nio.charset.StandardCharsets.UTF_8 for all encoding/decoding. The class shall be designed to allow future extension with additional overloads if structured object serialization is needed.

### Requirement 7: Queue Exception Hierarchy

**User Story:** As a converter developer, I want queue-specific exception classes, so that generated Java code can handle queue errors with the same granularity as CICS RESP codes.

#### Acceptance Criteria

1. THE CicsCodeGenerator SHALL generate a CicsQueueException class that extends CicsOperationException.
2. THE CicsQueueException SHALL carry a response code field corresponding to CICS RESP values (QIDERR, ITEMERR, NOSPACE).
3. THE CicsResponseCodes class SHALL include constants for QIDERR, ITEMERR, and NOSPACE.
4. WHEN a CicsQueueException is thrown, THE CicsResponseCodes.getErrorCode method SHALL return the correct queue-specific response code.

### Requirement 8: Gate C Queue Compilation Fixers

**User Story:** As a converter developer, I want Gate C to handle compilation errors specific to queue-generated Java code, so that common queue-related type mismatches and missing declarations are auto-corrected.

#### Acceptance Criteria

1. WHEN a compilation error indicates an incompatible type for a queue item number (String to int or Integer), THE CicsFixers SHALL apply an Integer.parseInt wrapper to the offending expression.
2. WHEN a compilation error indicates a missing CicsQueueService variable declaration, THE CicsFixers SHALL inject an @Autowired CicsQueueService field into the service class.
3. WHEN a compilation error indicates a missing CicsQueueException import, THE CicsFixers SHALL add the correct import statement to the file.
4. THE CicsFixers SHALL include queue-specific error patterns in the CICS_ERROR_PATTERNS dictionary.
5. FOR EACH new queue error pattern added to CICS_ERROR_PATTERNS, THE CicsFixers SHALL include a corresponding handler branch in the error-driven dispatch loop (fix_cics_repository_errors) that matches the pattern and invokes the appropriate fix method. Adding a pattern to the dictionary alone is not sufficient — an explicit dispatch branch is required to activate the fix.

### Requirement 9: Gate D Queue Hints

**User Story:** As a converter developer, I want Gate D to provide LLM hints for queue-related runtime issues, so that the deep agent can diagnose and fix queue operation failures.

#### Acceptance Criteria

1. WHEN a compilation or runtime error message contains "CicsQueueException" or "CicsQueueService", THE CicsDialectPlugin SHALL return a hint explaining that the error involves CICS queue runtime classes and suggesting verification of CicsQueueService generation and imports.
2. WHEN a compilation error references a missing queue method (writeTsQueue, readTsQueue, deleteTsQueue, writeTdQueue, readTdQueue, deleteTdQueue), THE CicsDialectPlugin SHALL return a hint identifying the specific missing queue method.

### Requirement 10: Configuration Integration

**User Story:** As a converter developer, I want queue generation to be controlled by the existing cics_generation configuration, so that queue support can be enabled or disabled without code changes.

#### Acceptance Criteria

1. THE generation_config.yaml cics_generation section SHALL include a "generate_queue_service" boolean option defaulting to true.
2. WHILE the generate_queue_service option is set to false, THE CicsCodeGenerator SHALL skip generation of CicsQueueService and queue-related exception classes.
3. WHILE the generate_queue_service option is set to true, THE CicsCodeGenerator SHALL generate CicsQueueService and queue-related exception classes when any queue command is present in the IR.
4. THE generation_config.yaml cics_generation section SHALL include a "queue_max_bytes_per_queue" integer option defaulting to 0 (no limit). WHEN set to a positive value, THE generated CicsQueueService SHALL enforce that per-queue storage limit and throw CicsQueueException with NOSPACE when exceeded.

### Requirement 11: Queue Code Generation Template

**User Story:** As a converter developer, I want a Jinja2 template for the CicsQueueService, so that the generated Java class follows the same template-driven pattern as other CICS artifacts.

#### Acceptance Criteria

1. THE Converter SHALL include a Jinja2 template file at templates/config/cics_queue_service.java.j2.
2. THE template SHALL accept parameters for package name, queue names used (to emit public static final String constants for each queue name), and TS vs TD queue type indicators.
3. WHEN rendered, THE template SHALL produce a compilable Java class with correct Spring annotations and imports.
4. FOR ALL valid template parameter combinations, rendering then compiling the output SHALL produce zero compilation errors (round-trip property).

### Requirement 12: CicsIR Queue Tracking

**User Story:** As a converter developer, I want the CicsIR to track which queues a program accesses, so that dependency analysis and service wiring can account for queue usage.

#### Acceptance Criteria

1. THE CicsIR dataclass SHALL include a "queues_accessed" attribute of type List[str].
2. WHEN a queue command is added to the CicsIR, THE CicsIR SHALL append the queue name to queues_accessed if not already present.
3. THE CicsIR queues_accessed list SHALL contain only unique queue names.

### Requirement 13: Queue Parameter Parsing

**User Story:** As a converter developer, I want the COBOL parser to extract all CICS queue command parameters accurately, so that the IR faithfully represents the original COBOL intent.

#### Acceptance Criteria

1. WHEN a WRITEQ TS command specifies QUEUE('name'), THE Converter SHALL extract the queue name as a string literal parameter.
2. WHEN a WRITEQ TS command specifies QUEUE(WS-QUEUE-NAME), THE Converter SHALL extract the queue name as a field reference parameter with is_expression set to true.
3. WHEN a READQ TS command specifies ITEM(WS-ITEM-NUM), THE Converter SHALL extract the item number as a field reference parameter.
4. WHEN a WRITEQ TS command specifies NUMITEMS(WS-COUNT), THE Converter SHALL extract the item count as a field reference parameter.
5. WHEN a queue command specifies LENGTH(WS-LEN), THE Converter SHALL extract the length as a field reference parameter.
6. FOR ALL valid CICS queue command parameter combinations, serializing a CicsCommand to its dictionary form via to_dict() and reconstructing it via from_dict() SHALL produce an equivalent CicsCommand object (dict round-trip property). This validates IR fidelity without requiring a COBOL pretty-printer.

### Requirement 14: End-to-End Queue Smoke Test

**User Story:** As a converter developer, I want a sample COBOL program with queue commands and a corresponding smoke test, so that I can verify the full pipeline produces working Java code — not just code that compiles.

#### Acceptance Criteria

1. THE test fixtures SHALL include a sample COBOL program containing at least one WRITEQ TS, READQ TS, DELETEQ TS, WRITEQ TD, READQ TD, and DELETEQ TD command.
2. THE sample program SHALL exercise both literal queue names (QUEUE('TESTQ')) and field-reference queue names (QUEUE(WS-QUEUE-NAME)).
3. THE converted Java output from the sample program SHALL compile without errors.
4. A smoke test SHALL verify that writing a value to a TS queue via writeTsQueue and then reading it back via readTsQueue returns the original value.
5. A smoke test SHALL verify that writing a value to a TD queue via writeTdQueue and then reading it back via readTdQueue returns the original value and removes it from the queue (destructive read).
6. A smoke test SHALL verify that deleteTsQueue removes all items and a subsequent readTsQueue throws CicsQueueException with QIDERR.
7. A smoke test SHALL verify that readTsQueue with a non-existent item number throws CicsQueueException with ITEMERR.
