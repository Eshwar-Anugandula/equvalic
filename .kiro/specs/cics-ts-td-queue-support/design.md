# Design Document: CICS TS/TD Queue Support

## Overview

This feature extends the COBOL-to-Java code converter pipeline to handle CICS Temporary Storage (TS) and Transient Data (TD) queue commands. Today, `EXEC CICS WRITEQ TS`, `READQ TS`, `DELETEQ TS`, `WRITEQ TD`, `READQ TD`, and `DELETEQ TD` fall through to the unsupported-command placeholder. After this change, every pipeline stage — detection, IR enrichment, code generation, Gate C fixing, Gate D hints, and configuration — will understand queue operations and produce idiomatic Spring Boot Java backed by an in-memory `CicsQueueService`.

The design touches six existing modules and adds one new Jinja2 template. It preserves backward compatibility: non-queue CICS commands that happen to carry a `QUEUE` parameter keep the existing generic `CicsResourceType.QUEUE` value.

### Key Design Decisions

| Decision | Rationale |
|---|---|
| `byte[]` at `CicsQueueService` API boundary | Faithful to CICS memory-block semantics; callers use `QueueDataSerializer` for String↔byte[] conversion |
| TS items numbered 1-based, sequential | Matches CICS TS queue item-numbering semantics exactly |
| TS reads are non-destructive; TD reads are destructive | Mirrors real CICS behavior (TS = scratch-pad, TD = sequential I/O) |
| `CicsQueueException extends CicsOperationException` | Slots into the existing exception hierarchy without breaking current catch blocks |
| Explicit dispatch branches in Gate C (not just dict entries) | Requirement 8.5 mandates that each new error pattern has a corresponding handler branch in the dispatch loop |
| Configurable storage limit via `queue_max_bytes_per_queue` | Allows operators to cap memory usage; 0 = no limit (default) |

## Architecture

The queue feature threads through the existing five-stage pipeline. No new stages are introduced.

```mermaid
flowchart LR
    subgraph Detection["Stage 1: Detection"]
        CP[CicsDialectPlugin.detect]
    end
    subgraph IR["Stage 2: IR Enrichment"]
        EP[CicsDialectPlugin.enrich_ir]
        AM[advanced_ir_models]
    end
    subgraph CodeGen["Stage 3: Code Generation"]
        CG[CicsCodeGenerator]
        J2[cics_queue_service.java.j2]
    end
    subgraph GateC["Stage 4: Gate C"]
        CF[CicsFixers]
    end
    subgraph GateD["Stage 5: Gate D"]
        DH[CicsDialectPlugin.get_gate_d_hints]
    end

    CP -->|queue command count| EP
    EP -->|CicsCommand objects| AM
    AM -->|CicsIR with queues_accessed| CG
    CG -->|renders| J2
    CG -->|Java source| CF
    CF -->|fixed source| DH
```

### Module Dependency Map

```mermaid
graph TD
    A[core/advanced_ir_models.py] -->|CicsCommandType, CicsCommand, CicsIR| B[core/dialect/cics_plugin.py]
    A -->|CicsCommandType, CicsCommand, CicsIR| C[core/cics_code_generator.py]
    C -->|renders| D[templates/config/cics_queue_service.java.j2]
    C -->|generates| E[CicsQueueException.java]
    C -->|generates| F[QueueDataSerializer.java]
    G[config/generation_config.yaml] -->|generate_queue_service, queue_max_bytes_per_queue| C
    H[core/gate_c/cics_fixers.py] -->|fixes queue compilation errors| I[Java output]
    B -->|Gate D hints| J[LLM healing]
```

## Components and Interfaces

### 1. CicsCommandType Enum Extension (`core/advanced_ir_models.py`)

Six new enum members added to the existing `CicsCommandType(str, Enum)`:

```python
class CicsCommandType(str, Enum):
    # ... existing members ...
    
    # Queue Operations (new)
    WRITEQ_TS = "WRITEQ_TS"
    READQ_TS = "READQ_TS"
    DELETEQ_TS = "DELETEQ_TS"
    WRITEQ_TD = "WRITEQ_TD"
    READQ_TD = "READQ_TD"
    DELETEQ_TD = "DELETEQ_TD"
```

### 2. CicsResourceType Extension (`core/advanced_ir_models.py`)

Two new resource types to distinguish TS and TD queues from the generic `QUEUE`:

```python
class CicsResourceType(str, Enum):
    # ... existing members ...
    QUEUE_TS = "QUEUE_TS"
    QUEUE_TD = "QUEUE_TD"
```

The existing `QUEUE` value is retained for backward compatibility with non-WRITEQ/READQ/DELETEQ commands.

### 3. CicsIR Extension (`core/advanced_ir_models.py`)

Add `queues_accessed` to `CicsIR`:

```python
@dataclass
class CicsIR:
    # ... existing fields ...
    queues_accessed: List[str] = field(default_factory=list)
```

### 4. CicsDialectPlugin Changes (`core/dialect/cics_plugin.py`)

#### Detection

Extend `detect()` to count queue-specific commands and include `cics_queue_commands_count` in metadata:

```python
def detect(self, cobol_source: str) -> DialectDetectionResult:
    upper = cobol_source.upper()
    if "EXEC CICS" not in upper:
        return DialectDetectionResult(detected=False)
    count = len(re.findall(r"EXEC\s+CICS", upper))
    queue_count = len(re.findall(
        r"EXEC\s+CICS\s+(?:WRITEQ|READQ|DELETEQ)\s+(?:TS|TD)", upper
    ))
    metadata = {"cics_commands_count": count}
    if queue_count > 0:
        metadata["cics_queue_commands_count"] = queue_count
    return DialectDetectionResult(
        detected=True, dialect_name=self.name,
        confidence=1.0, metadata=metadata,
    )
```

#### IR Enrichment

Extend `enrich_ir()` to parse queue command parameters from EXEC CICS blocks and build `CicsCommand` objects with the correct `CicsCommandType` and `CicsResourceType`. Queue names are appended to `CicsIR.queues_accessed` (deduplicated).

Parameter extraction for each command type:

| Command | Required Params | Optional Params |
|---|---|---|
| WRITEQ TS | QUEUE, FROM | LENGTH, ITEM, NUMITEMS, REWRITE |
| READQ TS | QUEUE, INTO | LENGTH, ITEM, NUMITEMS, NEXT |
| DELETEQ TS | QUEUE | — |
| WRITEQ TD | QUEUE, FROM | LENGTH |
| READQ TD | QUEUE, INTO | LENGTH |
| DELETEQ TD | QUEUE | — |

All commands also support RESP and RESP2 options, populating `CicsCommand.resp_field` and `CicsCommand.resp2_field`.

#### Gate D Hints

Extend `get_gate_d_hints()` with two new hint patterns:

1. Error messages containing `CicsQueueException` or `CicsQueueService` → hint about queue runtime class generation/imports.
2. Error messages referencing missing queue methods (`writeTsQueue`, `readTsQueue`, etc.) → hint identifying the specific missing method.

### 5. CicsCodeGenerator Changes (`core/cics_code_generator.py`)

#### New CicsJavaPattern Entries

Add six new patterns to `_initialize_cics_patterns()` for `WRITEQ_TS`, `READQ_TS`, `DELETEQ_TS`, `WRITEQ_TD`, `READQ_TD`, `DELETEQ_TD`. Each pattern generates a Java method that:

- Calls the appropriate `CicsQueueService` method
- Uses `QueueDataSerializer.toBytes()` for FROM parameters (WRITEQ) — converts String to byte[]
- Uses `QueueDataSerializer.fromBytes()` for INTO parameters (READQ) — converts byte[] to String
- Handles RESP field setting in catch blocks via `CicsResponseCodes`

LENGTH and NUMITEMS parameters are parsed into `CicsCommand.parameters` for IR completeness and round-trip fidelity (Property 16) but are not passed to `CicsQueueService` methods. Java `byte[]` carries length implicitly, and `CicsQueueService` manages item counts internally.

#### Dependency Injection

When any queue command is present in the `CicsIR`, `generate_cics_service_class()` adds:

```java
@Autowired
private CicsQueueService cicsQueueService;
```

#### Generated Artifacts

Three new Java classes are generated (when `generate_queue_service` is true and queue commands exist):

1. **CicsQueueService** — rendered from `cics_queue_service.java.j2`
2. **CicsQueueException** — generated inline by `CicsCodeGenerator`
3. **QueueDataSerializer** — generated inline by `CicsCodeGenerator`

### 6. CicsQueueService Runtime Class (generated Java)

```mermaid
classDiagram
    class CicsQueueService {
        -Map~String, List~byte[]~~ tsQueues
        -Map~String, Integer~ tsReadPositions
        -Map~String, Queue~byte[]~~ tdQueues
        -Map~String, AtomicLong~ tdByteCounts
        -int maxBytesPerQueue
        +writeTsQueue(String queueName, byte[] data) int
        +writeTsQueue(String queueName, byte[] data, int itemNumber) int
        +rewriteTsQueue(String queueName, int itemNumber, byte[] data) void
        +readTsQueue(String queueName, int itemNumber) byte[]
        +readNextTsQueue(String queueName) byte[]
        +deleteTsQueue(String queueName) void
        +writeTdQueue(String queueName, byte[] data) void
        +readTdQueue(String queueName) byte[]
        +deleteTdQueue(String queueName) void
    }

    class CicsQueueException {
        -String responseCode
        +getResponseCode() String
    }

    class QueueDataSerializer {
        +toBytes(String s)$ byte[]
        +fromBytes(byte[] data)$ String
    }

    class CicsOperationException {
        <<existing>>
    }

    CicsQueueException --|> CicsOperationException
    CicsQueueService ..> CicsQueueException : throws
    CicsQueueService ..> QueueDataSerializer : uses
```

#### TS Queue Semantics

- Items stored in an `ArrayList<byte[]>` per queue name.
- Item numbers are 1-based. `writeTsQueue` without an explicit item number appends and returns `list.size()` (the new 1-based index).
- `writeTsQueue` with an explicit item number that already exists overwrites that slot (rewrite semantics).
- `readTsQueue(name, itemNumber)` returns `list.get(itemNumber - 1)` — non-destructive.
- `readNextTsQueue(name)` tracks a per-queue read cursor (starts at 1), returns the item at that position, and advances the cursor — non-destructive.
- `deleteTsQueue(name)` removes the entire list and resets the cursor.

#### TD Queue Semantics

- Records stored in a `LinkedList<byte[]>` (FIFO) per queue name.
- `writeTdQueue(name, data)` appends to the tail.
- `readTdQueue(name)` polls from the head — destructive.
- `deleteTdQueue(name)` clears the entire queue.

#### Error Conditions

| Condition | CICS RESP Code | When Thrown |
|---|---|---|
| Queue name not found on read/delete | QIDERR | `tsQueues`/`tdQueues` does not contain the key |
| Item number out of range (TS) | ITEMERR | `itemNumber < 1` or `itemNumber > list.size()` |
| Storage limit exceeded (TS/TD) | NOSPACE | Total bytes in queue + new data > `maxBytesPerQueue` (when > 0) |

#### Thread Safety

`CicsQueueService` is a Spring `@Service` singleton shared across all request threads. All internal state must be safe for concurrent access:

- **`tsQueues`**: `ConcurrentHashMap<String, List<byte[]>>`. The inner `List<byte[]>` is a `Collections.synchronizedList(new ArrayList<>())`. Compound operations (rewrite at index, cursor advance + read) use `synchronized(list)` blocks to prevent read-modify-write races.
- **`tsReadPositions`**: `ConcurrentHashMap<String, AtomicInteger>`. The `AtomicInteger` provides lock-free cursor advances for `readNextTsQueue`.
- **`tdQueues`**: `ConcurrentHashMap<String, ConcurrentLinkedQueue<byte[]>>`. `ConcurrentLinkedQueue` provides thread-safe FIFO without explicit locking.
- **`tdByteCounts`**: `ConcurrentHashMap<String, AtomicLong>`. Tracks total bytes per TD queue for NOSPACE enforcement — `ConcurrentLinkedQueue.size()` is O(N) and doesn't track bytes. Updated atomically on write (add), read (subtract), and delete (reset to 0).
- **`maxBytesPerQueue` check**: The size check + write is a compound operation on TS queues and must be inside the same `synchronized(list)` block as the write to prevent TOCTOU races.

All public methods are safe for concurrent invocation from multiple Spring-managed threads.

### 7. Gate C Queue Fixers (`core/gate_c/cics_fixers.py`)

Three new error patterns added to `CICS_ERROR_PATTERNS`:

```python
"cics_queue_item_number_type": r"incompatible types:.*String cannot be converted to.*int|Integer",
"cics_missing_queue_service": r"cannot find symbol.*variable\s+cicsQueueService",
"cics_missing_queue_exception_import": r"cannot find symbol.*class\s+CicsQueueException",
```

Each pattern gets a corresponding dispatch branch in `fix_cics_repository_errors()`:

- `_fix_queue_item_number_type`: wraps the expression with `Integer.parseInt()`
- `_fix_missing_queue_service`: injects `@Autowired private CicsQueueService cicsQueueService;`
- `_fix_missing_queue_exception_import`: adds the import statement

### 8. Configuration (`config/generation_config.yaml`)

Two new keys under `cics_generation`:

```yaml
cics_generation:
  enabled: true
  generate_exception_hierarchy: true
  generate_message_service: true
  generate_queue_service: true          # NEW
  queue_max_bytes_per_queue: 0          # NEW (0 = no limit)
```

### 9. Jinja2 Template (`templates/config/cics_queue_service.java.j2`)

Template parameters:

| Parameter | Type | Description |
|---|---|---|
| `package` | `str` | Java package name |
| `queue_names` | `List[str]` | Queue names accessed by the program — used to emit `public static final String QUEUE_XXX = "XXX"` constants for each queue, providing type-safe references and documenting which queues the program uses |
| `has_ts_queues` | `bool` | Whether any TS queue commands exist |
| `has_td_queues` | `bool` | Whether any TD queue commands exist |
| `max_bytes_per_queue` | `int` | Storage limit (0 = no limit) |
| `exception_package` | `str` | Package for CicsQueueException import |

The template produces a compilable `@Service` class with correct Spring annotations, `ConcurrentHashMap`-based storage, and all queue methods. The `queue_names` parameter generates named constants at the top of the class:

```java
/** Queue names used by this program */
public static final String QUEUE_MYTSQ = "MYTSQ";
public static final String QUEUE_LOGTDQ = "LOGTDQ";
```

These constants are not required by the runtime (queues are keyed by String in the `ConcurrentHashMap`), but they provide compile-time references and serve as documentation of the program's queue dependencies.

## Data Models

### CicsCommand (extended usage)

For queue commands, the existing `CicsCommand` dataclass is populated as follows:

```
CicsCommand(
    command_type=CicsCommandType.WRITEQ_TS,
    resource_name="MYQUEUE",           # from QUEUE parameter
    resource_type=CicsResourceType.QUEUE_TS,
    parameters=[
        CicsParameter(name="QUEUE", value="MYQUEUE"),
        CicsParameter(name="FROM", value="WS-DATA-AREA", is_expression=True),
        CicsParameter(name="LENGTH", value="WS-LEN", is_expression=True),
        CicsParameter(name="ITEM", value="WS-ITEM-NUM", is_expression=True),
    ],
    resp_field="WS-RESP",
    resp2_field="WS-RESP2",
    line_number=42,
    paragraph_name="WRITE-TO-QUEUE",
)
```

### Queue Parameter Mapping

| COBOL Parameter | CicsParameter.name | CicsParameter.is_expression |
|---|---|---|
| `QUEUE('LITERAL')` | `"QUEUE"` | `False` |
| `QUEUE(WS-VAR)` | `"QUEUE"` | `True` |
| `FROM(data-area)` | `"FROM"` | `True` |
| `INTO(data-area)` | `"INTO"` | `True` |
| `LENGTH(field)` | `"LENGTH"` | `True` |
| `ITEM(field)` | `"ITEM"` | `True` |
| `NUMITEMS(field)` | `"NUMITEMS"` | `True` |
| `REWRITE` (flag) | `"REWRITE"` | `False`, value=`"true"` |
| `NEXT` (flag) | `"NEXT"` | `False`, value=`"true"` |

### CicsIR.queues_accessed

A deduplicated `List[str]` of queue names encountered during IR enrichment. Populated by scanning `CicsCommand.resource_name` for all queue command types. Used by the code generator to determine which queues the program touches and whether to generate `CicsQueueService`.


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Queue command detection

*For any* COBOL source string containing an `EXEC CICS {verb} {qualifier}` block (where verb ∈ {WRITEQ, READQ, DELETEQ} and qualifier ∈ {TS, TD}), `CicsDialectPlugin.detect()` shall return `detected=True` and `metadata["cics_queue_commands_count"]` shall equal the number of such blocks in the source.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7**

### Property 2: Queue command parsing preserves all parameters

*For any* valid CICS queue command type and any valid combination of parameters (QUEUE, FROM/INTO, LENGTH, ITEM, NUMITEMS, REWRITE, NEXT, RESP, RESP2), parsing the command shall produce a `CicsCommand` with `command_type` matching the verb+qualifier, `resource_type` set to `QUEUE_TS` or `QUEUE_TD` as appropriate, and a `parameters` list containing every parameter present in the source with correct `name`, `value`, and `is_expression` fields.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7**

### Property 3: Backward compatibility for non-queue QUEUE parameters

*For any* CICS command that is not WRITEQ, READQ, or DELETEQ but contains a QUEUE parameter, the resulting `CicsCommand.resource_type` shall remain `CicsResourceType.QUEUE` (not `QUEUE_TS` or `QUEUE_TD`).

**Validates: Requirements 3.9**

### Property 4: CicsIR queues_accessed uniqueness invariant

*For any* sequence of queue `CicsCommand` objects added to a `CicsIR`, the `queues_accessed` list shall contain exactly the set of unique queue names from those commands, with no duplicates.

**Validates: Requirements 3.8, 12.2, 12.3**

### Property 5: Code generation maps queue commands to correct service calls

*For any* queue `CicsCommand` with a given `command_type` and parameter set, the generated Java method shall contain a call to the correct `CicsQueueService` method (e.g., `WRITEQ_TS` → `writeTsQueue`, `WRITEQ_TS` with REWRITE → `rewriteTsQueue`, `READQ_TS` with NEXT → `readNextTsQueue`), shall use `QueueDataSerializer.toBytes(String)` for FROM parameters and `QueueDataSerializer.fromBytes(byte[])` for INTO parameters, and shall include RESP field error handling when `resp_field` is set.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 5.1, 5.2, 5.3, 5.4**

### Property 6: TS queue write-read round-trip

*For any* sequence of byte arrays written to a TS queue via `writeTsQueue`, reading back item number *n* (1-based) via `readTsQueue` shall return the exact byte array that was the *n*-th item written. The returned item numbers from successive writes shall form the sequence 1, 2, …, N. Reading the same item number multiple times shall return identical data (non-destructive).

**Validates: Requirements 6.3, 6.5, 6.14, 6.16, 14.4**

### Property 7: TS queue rewrite replaces item data

*For any* TS queue with N items and any valid item number *k* (1 ≤ k ≤ N), calling `rewriteTsQueue(name, k, newData)` shall cause subsequent `readTsQueue(name, k)` to return `newData`, while all other items remain unchanged.

**Validates: Requirements 6.4, 6.15**

### Property 8: TS queue sequential read cursor

*For any* TS queue with N items, calling `readNextTsQueue` N times shall return items in write order (item 1, item 2, …, item N). The cursor starts at item 1 on the first call for a given queue. Reads are non-destructive.

**Validates: Requirements 6.6, 6.17**

### Property 9: TS queue delete then QIDERR

*For any* TS queue with one or more items, calling `deleteTsQueue` shall remove all items such that any subsequent `readTsQueue` or `readNextTsQueue` on that queue name throws `CicsQueueException` with response code `QIDERR`.

**Validates: Requirements 6.7, 14.6**

### Property 10: TD queue FIFO with destructive read

*For any* sequence of byte arrays written to a TD queue via `writeTdQueue`, reading them back via `readTdQueue` shall return items in FIFO order, and each read shall remove the item from the queue. After reading all N items, the next `readTdQueue` shall throw `CicsQueueException` with response code `QIDERR`.

**Validates: Requirements 6.8, 6.9, 14.5**

### Property 11: TD queue delete purges all records

*For any* TD queue with one or more records, calling `deleteTdQueue` shall remove all records such that a subsequent `readTdQueue` throws `CicsQueueException` with response code `QIDERR`.

**Validates: Requirements 6.10**

### Property 12: QIDERR on non-existent queue

*For any* queue name that has never been written to (or has been deleted), calling `readTsQueue`, `readNextTsQueue`, `readTdQueue`, `deleteTsQueue`, or `deleteTdQueue` shall throw `CicsQueueException` with response code `QIDERR`.

**Validates: Requirements 6.11**

### Property 13: ITEMERR on out-of-range TS item number

*For any* TS queue with N items and any item number *k* where k < 1 or k > N, calling `readTsQueue(name, k)` shall throw `CicsQueueException` with response code `ITEMERR`.

**Validates: Requirements 6.12, 14.7**

### Property 14: NOSPACE on storage limit exceeded

*For any* positive `maxBytesPerQueue` configuration value and any TS or TD queue, when the total bytes stored in that queue plus the size of a new write would exceed `maxBytesPerQueue`, the write operation shall throw `CicsQueueException` with response code `NOSPACE`. When `maxBytesPerQueue` is 0, no limit is enforced.

**Validates: Requirements 6.13**

### Property 15: QueueDataSerializer round-trip

*For any* String value, `QueueDataSerializer.fromBytes(QueueDataSerializer.toBytes(s))` shall produce a String equal to the original. This uses `String.getBytes(StandardCharsets.UTF_8)` and `new String(bytes, StandardCharsets.UTF_8)` — no Java serialization involved, no `Serializable` requirement on COBOL DTOs.

**Validates: Requirements 6.18, 6.19**

### Property 16: Queue command IR dict round-trip

*For any* valid `CicsCommand` representing a queue operation, serializing it to a dictionary via `to_dict()` and reconstructing it via `from_dict()` shall produce an equivalent `CicsCommand` (same `command_type`, `resource_type`, parameter names/values/is_expression flags, and resp fields). This uses the existing IR dict serialization — no COBOL pretty-printer is needed.

**Validates: Requirements 13.6**

### Property 17: Gate C queue fixers correct compilation errors

*For any* Java source file containing a queue-related compilation error matching one of the three queue error patterns (item number type mismatch, missing CicsQueueService declaration, missing CicsQueueException import), the corresponding Gate C fixer shall transform the source to eliminate that specific error pattern.

**Validates: Requirements 8.1, 8.2, 8.3**

### Property 18: Gate D queue hints for error messages

*For any* error message containing "CicsQueueException", "CicsQueueService", or a reference to a missing queue method name (writeTsQueue, readTsQueue, deleteTsQueue, writeTdQueue, readTdQueue, deleteTdQueue), `CicsDialectPlugin.get_gate_d_hints()` shall return at least one non-empty hint string.

**Validates: Requirements 9.1, 9.2**

### Property 19: Jinja2 template rendering produces valid Java

*For any* valid combination of template parameters (package name, queue names, has_ts_queues, has_td_queues, max_bytes_per_queue), rendering `cics_queue_service.java.j2` shall produce a non-empty string containing `@Service`, the specified package declaration, and syntactically valid Java class structure.

**Validates: Requirements 11.2, 11.3, 11.4**

### Property 20: Concurrent TS queue writes preserve item count

*For any* sequence of N `writeTsQueue` calls on the same queue name issued concurrently from multiple threads, the final item count in the queue shall equal N (assuming no deletes or rewrites). Each write shall return a unique item number in the range [1, N], and `readTsQueue(name, k)` for any k in [1, N] shall return the data from exactly one of the N writes.

**Validates: Requirements 6.3, 6.14 (thread safety invariant)**

## Error Handling

### Exception Hierarchy

```
RuntimeException
  └── CicsOperationException          (existing)
        ├── CicsFileNotFoundException  (existing)
        ├── CicsProgramException       (existing)
        ├── CicsTerminalException      (existing)
        ├── CicsTransactionException   (existing)
        └── CicsQueueException         (NEW)
              - responseCode: String   {QIDERR, ITEMERR, NOSPACE}
```

### Error Flow in Generated Code

```java
try {
    byte[] data = cicsQueueService.readTsQueue(queueName, itemNumber);
    String targetValue = QueueDataSerializer.fromBytes(data);
} catch (CicsQueueException e) {
    // Set RESP field if present
    wsResp.setValue(CicsResponseCodes.getErrorCode(e));
}
```

### CicsResponseCodes Extension

The existing `generate_cics_exception_classes()` method in `cics_code_generator.py` (which produces `CicsResponseCodes.java`) shall be modified to **add** the following constants to the existing set (NORMAL, NOTFND, DUPKEY, INVREQ, IOERR, NOSPACE, NOTOPEN) — not replace them:

| Constant | Value | Meaning | Action |
|---|---|---|---|
| `QIDERR` | `"44"` | Queue ID not found | ADD (new) |
| `ITEMERR` | `"26"` | Item number not found in TS queue | ADD (new) |
| `NOSPACE` | `"18"` | Queue storage limit exceeded | KEEP (already exists for file operations; queue operations reuse the same code, consistent with real CICS behavior) |

The `getErrorCode(Exception e)` method shall be extended with a new `else if` branch **before** the generic fallback:

```java
} else if (e instanceof CicsQueueException) {
    return ((CicsQueueException) e).getResponseCode();
} else {
    return IOERR;  // Generic error (existing fallback)
}
```

This ensures queue exceptions return their specific response code (QIDERR, ITEMERR, or NOSPACE) rather than falling through to the generic IOERR.

### Gate C Error Recovery

When the generated Java fails to compile due to queue-related issues, Gate C applies fixes in this priority order:

1. **Missing import** — add `import ...CicsQueueException;`
2. **Missing field** — inject `@Autowired private CicsQueueService cicsQueueService;`
3. **Type mismatch** — wrap String expressions with `Integer.parseInt()` for item number parameters

Each fix is idempotent — applying it twice produces the same result as applying it once.

## Testing Strategy

### Property-Based Testing

This feature is well-suited for property-based testing because:
- Queue operations have clear input/output behavior (write data → read data back)
- Universal properties hold across all valid inputs (round-trips, invariants, error conditions)
- The input space is large (arbitrary byte arrays, queue names, item numbers, parameter combinations)

**Library**: [Hypothesis](https://hypothesis.readthedocs.io/) (Python, already in use — `.hypothesis/` directory exists in repo root) for Properties 1–5, 16–19 (Python pipeline code). JUnit parameterized tests for Properties 6–15, 20 (Java runtime code in CicsQueueServiceIT.java, executed via `mvn test` through docker_maven.py).

**Configuration**: Minimum 100 iterations per Python Hypothesis property test.

**Tag format**: `# Feature: cics-ts-td-queue-support, Property {N}: {title}`

**Language split rationale**: Properties 1–5, 16–19 exercise Python code (detection, parsing, codegen, template rendering, Gate C fixers) and are naturally tested with Hypothesis. Properties 6–15 and 20 exercise the generated Java runtime (`CicsQueueService` with `synchronized` blocks, `ConcurrentHashMap`, `AtomicInteger`, `ConcurrentLinkedQueue`) and must be tested in Java — you cannot test Java thread safety from Python.

### Test Organization

| Test Category | What It Covers | Test Type |
|---|---|---|
| Enum & structural checks | Req 1, 7, 10, 11.1, 12.1 | Unit tests (example-based) |
| Detection | Req 2 | Property tests (Property 1) |
| IR parsing & enrichment | Req 3, 13 | Property tests (Properties 2, 3, 4, 16) |
| Code generation | Req 4, 5 | Property tests (Property 5) |
| CicsQueueService runtime | Req 6, 14 | Property tests (Properties 6–15) |
| Gate C fixers | Req 8 | Property tests (Property 17) |
| Gate D hints | Req 9 | Property tests (Property 18) |
| Template rendering | Req 11 | Property tests (Property 19) |
| Configuration toggle | Req 10 | Unit tests (example-based) |
| End-to-end pipeline | Req 14.1–14.3 | Integration test |

### Unit Tests (Example-Based)

- Verify all 6 new `CicsCommandType` enum values exist and have correct `.value` strings
- Verify `CicsQueueException` extends `CicsOperationException` and carries `responseCode`
- Verify `CicsResponseCodes` includes `QIDERR`, `ITEMERR`, `NOSPACE` constants
- Verify `generate_queue_service=false` skips queue service generation
- Verify `generate_queue_service=true` with queue commands produces queue service
- Verify `CicsQueueService` class has `@Service` annotation and `byte[]` API boundary
- Verify Gate C dispatch loop has explicit branches for all three queue error patterns
- Verify sample COBOL fixture contains all six queue command types

### Property Tests

Properties 1–5, 16–19: Python Hypothesis tests (≥100 iterations each). Generators produce:
- Random COBOL source with embedded queue commands (varying whitespace, casing, parameter combinations)
- Random `CicsCommand` objects with valid queue parameters
- Random queue names (1–16 characters, alphanumeric)
- Random Java source fragments for Gate C fixer testing
- Random template parameter combinations for Jinja2 rendering

Properties 6–15, 20: JUnit tests in `CicsQueueServiceIT.java` (executed via `mvn test` through docker_maven.py). These test the generated Java runtime directly:
- Random byte arrays for queue read/write operations
- Random item numbers (both valid and invalid ranges)
- Random storage limits for NOSPACE testing
- Concurrent thread execution for thread safety validation (Property 20)

### Integration Tests

- End-to-end pipeline test: sample COBOL program → IR → Java → compile (Req 14.1–14.3)
- Smoke tests for TS and TD queue runtime behavior (Req 14.4–14.7) — these overlap with property tests but run against the full generated Java rather than Python test doubles

The integration test harness invokes the generated Java via `docker_maven.py` (which already compiles and tests the reactor in the existing pipeline) and runs a JUnit test class (`CicsQueueServiceIT`) generated alongside the queue service. Smoke assertions (write-then-read round-trips, destructive TD reads, QIDERR/ITEMERR error conditions) live in this JUnit class, executed by `mvn test` through the same Docker/local Maven backend used by Gate D.
