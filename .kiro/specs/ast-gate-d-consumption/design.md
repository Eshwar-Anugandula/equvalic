# Design Document: AST Gate D Consumption

## Overview

This feature adds AST file loading to the existing artifact loading pipeline. The ManifestLoader gets a new `load_ast_files()` method that mirrors the existing `load_ir_files()` pattern, and the ConversionEngine calls it during initialization to populate a new `ast_files` attribute.

The scope is strictly load-and-store. No downstream consumer (Gate D or otherwise) is wired up in this feature — that will be a separate effort.

### Key Design Decisions

1. **Mirror the IR loading pattern exactly** — `load_ir_files()` is well-understood and battle-tested. `load_ast_files()` follows the same directory traversal, key derivation, fallback, and error handling strategy.
2. **No schema validation for AST files** — Unlike IR files which have a formal JSON schema, AST files are opaque JSON blobs produced by tree-sitter. We validate that they parse as JSON but do not validate structure.
3. **Both `batch_` and `online_` prefixes** — The existing `load_ir_files()` only globs `batch_*`. The requirements specify both `batch_` and `online_` prefixes for AST directories. `load_ast_files()` will handle both.
4. **Graceful degradation** — AST loading failures never block ConversionEngine initialization. Missing or corrupt AST files are logged and skipped.

## Architecture

The change touches two existing components with no new modules:

```mermaid
graph LR
    AE[Analysis Engine Output] -->|ast/*.json| ML[ManifestLoader]
    ML -->|load_ast_files| CE[ConversionEngine]
    CE -->|self.ast_files| DS[Downstream consumers - future]
```

### Data Flow

1. Analysis Engine writes `analysis/{batch|online}_{PROGRAM}/ast/{PROGRAM}_ast.json` per program
2. `ManifestLoader.load_ast_files()` traverses the analysis directory, loads each JSON file, derives the program key
3. `ConversionEngine.__init__()` calls `load_ast_files()` and stores the result as `self.ast_files`
4. Future features access `self.ast_files[program_name]` as needed

## Components and Interfaces

### ManifestLoader.load_ast_files()

```python
def load_ast_files(self, ir_keys: set[str] | None = None) -> dict[str, dict]:
    """
    Load all AST JSON files (one per program).

    Args:
        ir_keys: Optional set of program keys from load_ir_files().
                 When provided, logs a warning for any AST file whose
                 derived key does not appear in ir_keys (orphan detection).

    Returns:
        Dict mapping program_name -> parsed AST data.
        Programs with invalid JSON are logged and excluded.
    """
```

**Behavior:**

1. Look in `analysis/` for directories matching `batch_*` and `online_*`
2. For each matching directory, look for `ast/{PROGRAM}_ast.json`
3. Derive program key by stripping `batch_` or `online_` prefix from directory name
4. Parse JSON; on `json.JSONDecodeError`, log error with program name and path, skip
5. If no AST files found via per-program directories, fall back to `ast/*.json` at artifacts root (key = file stem)
6. If still no AST files found, log warning and return `{}`
7. If `ir_keys` provided, log warning for any AST key not in `ir_keys`

### ConversionEngine.__init__() changes

After the existing `self.ir_files = self.loader.load_ir_files()` line:

```python
# Load AST files (optional — never blocks init)
try:
    self.ast_files = self.loader.load_ast_files(
        ir_keys=set(self.ir_files.keys())
    )
    if self.ast_files:
        logger.info(f"🌳 Loaded AST data for {len(self.ast_files)} program(s)")
except Exception:
    logger.warning("⚠ AST loading failed unexpectedly, continuing without AST data",
                   exc_info=True)
    self.ast_files = {}
```

## Data Models

No new data models are introduced. The AST data is stored as raw `dict` (parsed JSON), consistent with how other optional artifacts (CICS resources, BMS maps, etc.) are handled.

**Type:** `dict[str, dict]` — maps program name (string) to parsed AST JSON (dict).

**Key derivation:** Same as IR files — strip `batch_` or `online_` prefix from the analysis directory name. For fallback path, use the JSON file's stem.


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: AST load correctness (key derivation and content)

*For any* set of valid AST JSON files placed in `analysis/{batch|online}_{PROGRAM}/ast/{PROGRAM}_ast.json`, calling `load_ast_files()` should return a dictionary where each key equals the directory name with the `batch_` or `online_` prefix stripped, and each value equals the parsed JSON content of the corresponding file.

**Validates: Requirements 1.1, 1.5, 3.1, 3.2**

### Property 2: Invalid JSON exclusion

*For any* set of AST files where some contain invalid JSON, calling `load_ast_files()` should return a dictionary that contains only the programs whose AST files were valid JSON. The count of returned entries should equal the count of valid JSON files.

**Validates: Requirements 1.2**

### Property 3: Fallback path loading

*For any* set of AST JSON files placed only in the `ast/` directory at the artifacts root (with no per-program analysis directories), calling `load_ast_files()` should return a dictionary with one entry per file, keyed by the file stem.

**Validates: Requirements 1.4**

### Property 4: ConversionEngine AST resilience

*For any* outcome of `load_ast_files()` — whether it returns normally or raises an unexpected exception — the ConversionEngine's `ast_files` attribute should always be a `dict` after initialization completes.

**Validates: Requirements 2.1, 2.3**

### Property 5: Orphan AST detection

*For any* set of AST program keys and IR program keys where the AST keys contain entries not present in the IR keys, calling `load_ast_files(ir_keys=...)` should log a warning for each orphaned AST key.

**Validates: Requirements 3.3**

## Error Handling

| Scenario | Behavior | Severity |
|---|---|---|
| AST file contains invalid JSON | Log error with program name and file path, skip program | ERROR |
| No AST files found anywhere | Return `{}`, log warning | WARNING |
| AST key has no matching IR key | Log warning identifying orphaned AST | WARNING |
| `load_ast_files()` raises unexpected exception | ConversionEngine catches, logs warning with traceback, sets `ast_files = {}` | WARNING |
| Analysis directory does not exist | Skip per-program scan, try fallback path | INFO |

All error paths are non-fatal. AST data is optional — the conversion pipeline must never fail because AST files are missing or corrupt.

## Testing Strategy

### Property-Based Tests

Use `hypothesis` (already used in the project's test suite) with minimum 100 examples per property.

Each property test should be tagged with a comment:
```python
# Feature: ast-gate-d-consumption, Property N: <property text>
```

**Property tests to implement:**

1. **Property 1** — Generate random program names and valid JSON dicts. Create temp directory structures with `batch_` and `online_` prefixed dirs containing AST files. Call `load_ast_files()` and assert keys and values match expectations.
2. **Property 2** — Generate a mix of valid JSON files and files with garbage content. Assert only valid entries appear in the result.
3. **Property 3** — Generate AST files only in the fallback `ast/` directory. Assert all are loaded with file-stem keys.
4. **Property 4** — Mock `ManifestLoader.load_ast_files` to either return a dict or raise an exception. Assert `ConversionEngine.ast_files` is always a dict.
5. **Property 5** — Generate AST key sets and IR key sets with some non-overlapping AST keys. Assert warnings are logged for orphans.

### Unit Tests

Unit tests complement property tests for specific edge cases and examples:

- Empty analysis directory returns `{}`
- Single program with valid AST loads correctly
- `batch_` and `online_` prefix stripping produces expected keys
- Fallback path is only used when per-program directories yield no results
- ConversionEngine `ast_files` attribute is `{}` when loader raises `RuntimeError`
- Orphan warning is logged when AST exists for program not in IR keys
