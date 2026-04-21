# Design Document: Method-Level Freeze

## Overview

Method-Level Freeze implements Phase 1 of the Retry Strategy V2: during retry, only methods that failed compilation are regenerated via LLM. Working methods are "frozen" — their bodies are extracted verbatim from the pre-retry snapshot Java file and injected directly into the regenerated service class, bypassing the LLM entirely.

The feature modifies two existing modules:
- `ServiceGenerator` (generators/service_generator.py) — reads `retry_method_scope.json`, decides per-paragraph whether to freeze or regenerate, and injects frozen method bodies into the template context.
- `SnapshotManager` (core/snapshot_manager.py) — gains method extraction capability via brace-depth counting, exposing `read_method_from_snapshot()` and `read_all_methods_from_snapshot()`.

A new observability artifact (`method_freeze_trace.json`) records per-method decisions for debugging and audit.

## Architecture

```mermaid
sequenceDiagram
    participant RO as RetryOrchestrator
    participant SG as ServiceGenerator
    participant SM as SnapshotManager
    participant LLM as LLM Client
    participant FS as Filesystem

    RO->>FS: write retry_method_scope.json
    RO->>SG: generate_service(program_name, ...)
    SG->>FS: load retry_method_scope.json
    alt scope == "method_local" and snapshot exists
        SG->>SM: read_all_methods_from_snapshot(program_name)
        SM->>FS: read snapshot Java file
        SM-->>SG: {method_name: body, ...}
        loop each paragraph
            alt method_name NOT in failed_methods
                SG->>SG: use frozen body from cache
            else method_name IN failed_methods
                SG->>LLM: generate method body
            end
        end
    else scope == "class_level" or no scope file
        loop each paragraph
            SG->>LLM: generate method body (current behavior)
        end
    end
    SG->>FS: write method_freeze_trace.json
```

### Key Design Decisions

1. **Bulk extraction over per-method reads**: The snapshot Java file is read once via `read_all_methods_from_snapshot()` and cached in a dict. This avoids re-reading and re-parsing the file for each frozen paragraph (10+ methods per program is common).

2. **Brace-depth counting over AST parsing**: Java AST parsers (like `javalang`) cannot parse incomplete or broken Java. Since snapshot files may contain LLM-generated code with minor issues, a simple brace-depth scanner is more robust. It handles nested braces, string literals containing braces, and single-line/block comments.

3. **Graceful degradation**: Every failure path falls back to LLM generation — never to a hard error. Missing scope file → generate all. Malformed JSON → generate all. Missing snapshot → generate all. Single method extraction failure → LLM for that method only.

4. **Name mapping via NamingUtils**: The `failed_methods` list in `retry_method_scope.json` uses Java method names (e.g., `checkInventory`). IR paragraphs use COBOL names (e.g., `2000-CHECK-INVENTORY`). The mapping is done via `NamingUtils.paragraph_to_method_name()` which is already used throughout the codebase.

## Components and Interfaces

### 1. ServiceGenerator — Freeze Logic (generators/service_generator.py)

New private methods added to `ServiceGenerator`:

```python
def _load_retry_method_scope(self, output_dir: Path, program_name: str) -> Optional[Dict]:
    """Load and validate retry_method_scope.json.
    
    Returns parsed dict with keys {scope, failed_methods, program_name}
    or None if file is missing, malformed, or program_name mismatches.
    """

def _build_frozen_method_cache(
    self, program_name: str, snapshot_manager: SnapshotManager
) -> Dict[str, str]:
    """Call read_all_methods_from_snapshot() and return the method cache.
    
    Returns empty dict on failure (triggers full LLM fallback).
    """

def _write_freeze_trace(
    self, output_dir: Path, program_name: str, scope: str,
    frozen: List[str], regenerated: List[str], fallback: List[str]
) -> None:
    """Write method_freeze_trace.json to output_dir."""
```

**Integration point in `generate_service()`**: Before the paragraph loop, call `_load_retry_method_scope()`. If active and scope is `"method_local"`, call `_build_frozen_method_cache()`. Inside the paragraph loop, check the cache before calling `_generate_method_from_paragraph()`.

```python
# In generate_service(), before paragraph loop:
scope_data = self._load_retry_method_scope(output_dir, program_name)
frozen_cache = {}
freeze_active = False

if scope_data and scope_data["scope"] == "method_local":
    frozen_cache = self._build_frozen_method_cache(program_name, snapshot_manager)
    freeze_active = bool(frozen_cache)
    if not frozen_cache:
        logger.warning("[Freeze] Empty method cache — falling back to full LLM generation")

# Inside paragraph loop:
method_name = NamingUtils.paragraph_to_method_name(paragraph_name)
if freeze_active and method_name not in scope_data["failed_methods"]:
    if method_name in frozen_cache:
        generated_methods.append(frozen_cache[method_name])
        frozen_list.append(method_name)
        logger.info("[Freeze] %s — frozen from snapshot", method_name)
        continue
    else:
        fallback_list.append(method_name)
        logger.warning("[Freeze] %s — not found in snapshot, falling back to LLM", method_name)
# ... existing LLM generation path ...
regenerated_list.append(method_name)
logger.info("[Freeze] %s — regenerated via LLM", method_name)
```

### 2. SnapshotManager — Method Extraction (core/snapshot_manager.py)

New public methods added to `SnapshotManager`:

```python
def read_method_from_snapshot(
    self,
    program_name: str,
    method_name: str,
    snapshot_id: Optional[str] = None,
) -> Optional[str]:
    """Extract a single method body from the snapshot Java file.
    
    Locates the service Java file in the snapshot's module/ directory,
    then uses brace-depth counting to extract the complete method body
    including annotations, Javadoc, signature, and closing brace.
    
    Returns None if snapshot/file/method not found.
    """

def read_all_methods_from_snapshot(
    self,
    program_name: str,
    snapshot_id: Optional[str] = None,
) -> Dict[str, str]:
    """Extract all method bodies from the snapshot Java file in one pass.
    
    Returns {method_name: method_body_str} for every method found.
    Returns empty dict if snapshot/file not found.
    """
```

New private helpers:

```python
def _find_service_java_in_snapshot(
    self, program_name: str, snapshot_id: str
) -> Optional[Path]:
    """Locate the *Service.java file inside .snapshots/{program}/{snapshot_id}/module/.
    
    Walks the module directory tree looking for a file matching
    {PascalCase(program_name)}Service.java.
    """

def _extract_methods_from_java(self, java_content: str) -> Dict[str, str]:
    """Parse Java source using brace-depth counting.
    
    For each method found, captures everything from the first preceding
    annotation/Javadoc line through the matching closing brace.
    Returns {method_name: full_method_text}.
    """
```

### 3. Brace-Depth Method Extraction Algorithm

The extraction algorithm scans the Java file line-by-line:

```
State machine:
  SCANNING  — looking for a method signature
  IN_METHOD — inside a method body, tracking brace depth

For each line:
  1. If SCANNING:
     - Track annotation lines (@Override, @Transactional, etc.)
     - Track Javadoc comment blocks (/** ... */)
     - When a method signature is detected (regex: access_modifier? return_type method_name(...) {):
       → Extract method_name
       → Record start position (including preceding annotations/Javadoc)
       → Set brace_depth = 1 (for the opening brace)
       → Transition to IN_METHOD
  
  2. If IN_METHOD:
     - For each character: increment depth on '{', decrement on '}'
     - Skip braces inside string literals ("...") and char literals ('...')
     - Skip braces inside single-line comments (// ...) and block comments (/* ... */)
     - When depth reaches 0:
       → Record end position
       → Store method_name → captured text
       → Transition to SCANNING
```

The method signature regex pattern:
```python
_METHOD_SIG_RE = re.compile(
    r'^\s*'
    r'(?:(?:public|protected|private)\s+)?'   # access modifier (optional)
    r'(?:(?:static|final|synchronized|abstract)\s+)*'  # other modifiers
    r'(?:[\w<>\[\],\s]+)\s+'                  # return type
    r'(\w+)'                                   # method name (capture group 1)
    r'\s*\([^)]*\)'                            # parameters
    r'(?:\s*throws\s+[\w,\s]+)?'              # throws clause (optional)
    r'\s*\{'                                   # opening brace
)
```

### 4. Observability — method_freeze_trace.json

Written to `{output_dir}/method_freeze_trace.json` after the paragraph loop completes during a method-local retry:

```json
{
  "program_name": "ORDINV",
  "scope": "method_local",
  "snapshot_id": "2026-04-10T14-30-00Z",
  "frozen_methods": ["initialize", "processOrder", "validateCustomer", ...],
  "regenerated_methods": ["checkInventory"],
  "fallback_methods": [],
  "total_methods": 10,
  "frozen_count": 9,
  "regenerated_count": 1,
  "fallback_count": 0,
  "timestamp": "2026-04-10T14:35:22+00:00"
}
```

This file is NOT written when scope is `"class_level"` (Req 5.5).

## Data Models

### retry_method_scope.json (existing, read-only)

Written by `RetryOrchestrator._write_method_scope_file()`. The ServiceGenerator reads but never writes this file.

```python
@dataclass
class RetryMethodScope:
    program_name: str          # e.g. "ORDINV"
    scope: str                 # "method_local" | "class_level"
    failed_methods: List[str]  # Java method names, e.g. ["checkInventory"]
    strategy: str = "method_level"
    note: str = ""
```

### method_freeze_trace.json (new, write-only)

```python
@dataclass
class MethodFreezeTrace:
    program_name: str
    scope: str
    snapshot_id: Optional[str]
    frozen_methods: List[str]
    regenerated_methods: List[str]
    fallback_methods: List[str]
    total_methods: int
    frozen_count: int
    regenerated_count: int
    fallback_count: int
    timestamp: str  # ISO-8601
```

### Frozen method cache (in-memory)

```python
# Type: Dict[str, str]
# Key: Java method name (e.g. "checkInventory")
# Value: Complete method body text including annotations, Javadoc, signature, and closing brace
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Scope file round-trip

*For any* valid `retry_method_scope.json` payload (with arbitrary `program_name`, `scope` in `{"method_local", "class_level"}`, and `failed_methods` list of strings), writing the payload to disk and loading it via `_load_retry_method_scope()` with a matching `program_name` SHALL return a dict with identical `scope`, `failed_methods`, and `program_name` values.

**Validates: Requirements 1.1**

### Property 2: Program name mismatch rejects scope file

*For any* two distinct program names `A` and `B`, when `retry_method_scope.json` contains `program_name = A` and `_load_retry_method_scope()` is called with `program_name = B`, the result SHALL be `None` (freeze logic not activated).

**Validates: Requirements 1.4**

### Property 3: Freeze/regenerate decision correctness

*For any* list of paragraph names and any subset designated as `failed_methods`, when scope is `"method_local"` and the frozen method cache contains all non-failed methods, the ServiceGenerator SHALL call LLM only for paragraphs whose `NamingUtils.paragraph_to_method_name()` output appears in `failed_methods`, and SHALL use the cached body for all others.

**Validates: Requirements 2.1, 2.2, 2.6**

### Property 4: Class-level scope bypasses freeze

*For any* list of paragraph names and any `failed_methods` list, when scope is `"class_level"`, the ServiceGenerator SHALL call LLM for every paragraph regardless of `failed_methods` content.

**Validates: Requirements 2.3**

### Property 5: Method extraction round-trip

*For any* syntactically valid Java service class containing N methods (with varying nesting depths, string literals containing braces, and comments), extracting all methods via `read_all_methods_from_snapshot()` SHALL return exactly N entries, and each extracted method body SHALL be character-for-character identical to the corresponding method text in the original file.

**Validates: Requirements 3.2, 3.5, 3.7, 4.1**

### Property 6: Trace file partitions methods correctly

*For any* method-local freeze scenario with F frozen methods, R regenerated methods, and B fallback methods, the written `method_freeze_trace.json` SHALL satisfy: `frozen_count == len(frozen_methods)`, `regenerated_count == len(regenerated_methods)`, `fallback_count == len(fallback_methods)`, and `frozen_count + regenerated_count + fallback_count == total_methods`. The three method lists SHALL be mutually disjoint and their union SHALL equal the full set of generated method names.

**Validates: Requirements 5.3, 5.4**

## Error Handling

| Scenario | Behavior | Log Level |
|---|---|---|
| `retry_method_scope.json` missing | No freeze logic; generate all via LLM | DEBUG |
| `retry_method_scope.json` malformed JSON | Fall back to full LLM generation | WARNING |
| `program_name` mismatch in scope file | Ignore scope file; generate all via LLM | WARNING |
| Scope is `"method_local"` but snapshot dir missing | Fall back to full LLM generation | WARNING |
| Snapshot Java file not found in snapshot module tree | Fall back to full LLM generation | WARNING |
| `read_all_methods_from_snapshot()` returns empty dict | Fall back to full LLM generation | WARNING |
| Single method not found in frozen cache | LLM fallback for that method only; record in `fallback_methods` | WARNING |
| `method_freeze_trace.json` write fails | Log and continue (non-fatal) | WARNING |
| Brace-depth counting fails to find closing brace | Skip that method (return None for it); other methods unaffected | WARNING |

All fallback paths converge to the existing LLM generation pipeline. No new exception types are introduced. The feature is fully backward-compatible: when `retry_method_scope.json` does not exist, behavior is identical to the current codebase.

## Testing Strategy

### Property-Based Tests (Hypothesis)

The project uses **Hypothesis** for property-based testing. Each property test runs a minimum of **100 iterations**.

| Property | Test File | Tag |
|---|---|---|
| Property 1: Scope file round-trip | `tests/test_method_freeze_props.py` | `Feature: method-level-freeze, Property 1: Scope file round-trip` |
| Property 2: Program name mismatch | `tests/test_method_freeze_props.py` | `Feature: method-level-freeze, Property 2: Program name mismatch rejects scope file` |
| Property 3: Freeze/regenerate decision | `tests/test_method_freeze_props.py` | `Feature: method-level-freeze, Property 3: Freeze/regenerate decision correctness` |
| Property 4: Class-level bypass | `tests/test_method_freeze_props.py` | `Feature: method-level-freeze, Property 4: Class-level scope bypasses freeze` |
| Property 5: Extraction round-trip | `tests/test_method_freeze_props.py` | `Feature: method-level-freeze, Property 5: Method extraction round-trip` |
| Property 6: Trace file partitions | `tests/test_method_freeze_props.py` | `Feature: method-level-freeze, Property 6: Trace file partitions methods correctly` |

### Hypothesis Strategies

Key generators needed:

- **Java method body generator**: Produces syntactically valid Java method text with random nesting depth (0–5 levels of `if`/`for`/`try`), string literals containing `{` and `}`, single-line and block comments, annotations, and Javadoc blocks.
- **Paragraph name generator**: Produces COBOL-style paragraph names like `1000-INITIALIZE`, `2000-CHECK-INVENTORY`, `3000-FINALIZE`.
- **Retry method scope generator**: Produces valid `retry_method_scope.json` payloads with random program names, scope values, and failed_methods subsets.
- **Java service file generator**: Composes a full Java class from a random list of generated method bodies, with class header, field declarations, and imports.

### Unit Tests (Example-Based)

| Scenario | Validates |
|---|---|
| Scope file missing → all methods via LLM | Req 1.2 |
| Scope file malformed → fallback | Req 1.3 |
| Snapshot file missing → fallback | Req 2.4 |
| Single method missing from cache → LLM for that method only | Req 2.5 |
| `read_method_from_snapshot()` with explicit `snapshot_id` | Req 3.6 |
| `read_all_methods_from_snapshot()` caching (called once) | Req 4.2 |
| Empty extraction result → fallback | Req 4.3 |
| Frozen method log message contains "frozen from snapshot" | Req 5.1 |
| Regenerated method log message contains "regenerated via LLM" | Req 5.2 |
| Class-level scope → no trace file written | Req 5.5 |
