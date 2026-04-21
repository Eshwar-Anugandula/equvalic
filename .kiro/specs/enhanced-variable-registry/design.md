# Design Document: Enhanced Variable Registry Adoption

## Overview

This design describes how to adopt the sandbox's mature `EnhancedVariableRegistry` pattern into the main Conversion Engine pipeline. The scope is Phase 1: wire the registry into Phase 0 initialization and Gate B.1 service generation, while keeping `GroundTruthRegistry` untouched for existing consumers (Gate C, Gate D, reviewer agent).

**Phase 2 (future spec):** Migrate Gate C, Gate D, and reviewer agent to consume `EnhancedVariableRegistry`. Delete `GroundTruthRegistry`. Phase 1 implementations SHALL NOT introduce new dependencies on `GroundTruthRegistry` beyond those that already exist.

---

## Architecture

### Component Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                    ConversionEngine.__init__                     │
│                         (Phase 0)                                │
│                                                                  │
│  ┌──────────────┐    ┌──────────────────────────┐               │
│  │ IR Files     │───▶│ EnhancedVariableRegistry  │               │
│  │ (per program)│    │  .register_from_ir_program │               │
│  └──────────────┘    │  .finalize_registry()      │               │
│                      │  .to_dict() ──▶ ir_data    │               │
│                      │    [EVR_KEY]                │               │
│                      └──────────────────────────┘               │
│                                                                  │
│  ┌──────────────────────────────┐  (UNCHANGED)                  │
│  │ GroundTruthRegistry          │                                │
│  │  .build_from_ir()            │                                │
│  │  Used by Gate C, D, Reviewer │                                │
│  └──────────────────────────────┘                                │
└─────────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────────┐
│                  generate_services() — Gate B.1                  │
│                                                                  │
│  for each program:                                               │
│    1. Deserialize: EnhancedVariableRegistry.from_dict(           │
│         ir_data[EVR_KEY])                                        │
│    2. Validate: registry.validate_immutability()                 │
│    3. Enrich LLM prompt:                                         │
│         registry.get_enhanced_constraints_for_llm(method_name)  │
│    4. Pass enriched context to ServiceGenerator                  │
│                                                                  │
│  Graceful degradation: if key missing or deser fails,           │
│  log warning + stack trace, fall back to GroundTruthRegistry    │
└─────────────────────────────────────────────────────────────────┘
```

### Data Flow

```
IR Load ──▶ Phase 0 Build ──▶ Finalize ──▶ Serialize to ir_data[EVR_KEY]
                                                    │
                                                    ▼
Gate B.1 ◀── Deserialize ◀── ir_data[EVR_KEY]
    │
    ├── validate_immutability()
    ├── get_enhanced_constraints_for_llm(paragraph)
    └── Pass FieldTypeMapping attrs to LLM prompt
         (inserted after FIELD_TYPES block, before paragraph instruction)
```

### Shared Constant

`EVR_KEY` is defined once in `core/constants.py` and imported by every file that reads from or writes to `ir_data`:

```python
# core/constants.py
EVR_KEY = "enhanced_variable_registry"
```

Both `core/generator.py` (write path) and `core/service_generator.py` (read path) import `EVR_KEY` from `core/constants.py`. Neither file uses the string literal `"enhanced_variable_registry"` directly. This ensures the key cannot silently diverge between the writer and reader.

---

## High-Level Design

### HLD-1: EnhancedVariableRegistry Improvements (Port from Sandbox)

Five targeted improvements are ported from the sandbox into the main engine's `core/enhanced_variable_registry.py`:

#### 1. State Reset in `_build_registry_from_current_ir()`

Add 5 lines at the top of the method to reset all internal state before building from a new IR program. `field_type_mappings` must be reset first — it is the primary output and omitting it causes fields from previous programs to accumulate into subsequent programs' registries.

```python
def _build_registry_from_current_ir(self):
    # Reset ALL internal state before processing a new program.
    # field_type_mappings MUST be reset first — it is the primary output.
    # Omitting any field here causes cross-program data pollution.
    self.field_type_mappings = {}
    self.variable_ownership = {}
    self.java_classes = {}
    self.method_signatures = {}
    self.enhanced_method_constraints = {}
    # ... rest of existing build logic
```

#### 2. Word-Boundary Matching in `_determine_field_purpose_from_dict()`

Replace all substring checks across ALL purpose classifications (COUNTER, AMOUNT, DATE, FLAG, IDENTIFIER, and any others) with negative-lookbehind regex patterns that account for COBOL hyphenation. Standard `\b` word boundaries are insufficient because `\b` treats hyphens as word boundaries, causing false positives when a keyword appears as a substring within a hyphenated segment (e.g., `ACCOUNT-DISCOUNT` matching `COUNT`).

The pattern structure for each purpose keyword is:
```python
# ❌ WRONG — \b treats hyphen as word boundary; misses substring-in-segment
re.search(r'\bCOUNT\b', name_upper)

# ✅ CORRECT — negative lookbehind prevents alphabetical prefix match
re.search(r'(?<![A-Z])COUNT(?![A-Z])', name_upper)
```

Apply this pattern to every purpose keyword. Examples:

| Purpose | Old Pattern | New Pattern |
|---------|------------|-------------|
| COUNTER | `"COUNT" in name_upper` | `re.search(r'(?<![A-Z])(COUNT\|COUNTER\|INDEX\|IDX\|CTR\|CNTR)(?![A-Z])', name_upper)` |
| AMOUNT | `"AMT" in name_upper` | `re.search(r'(?<![A-Z])(AMT\|BAL\|BALANCE\|AMOUNT)(?![A-Z])', name_upper)` |
| DATE | `"DATE" in name_upper` | `re.search(r'(?<![A-Z])(DATE\|DT)(?![A-Z])', name_upper)` |
| FLAG | `"FLAG" in name_upper` | `re.search(r'(?<![A-Z])(FLAG\|IND\|INDICATOR\|SW\|SWITCH)(?![A-Z])', name_upper)` |
| IDENTIFIER | `"ID" in name_upper` | `re.search(r'(?<![A-Z])(ID\|CODE\|KEY\|NBR\|NUM\|NO)(?![A-Z])', name_upper)` |

Test cases that must pass after this change:

| Field Name | Expected Purpose | Failure Mode if Not Fixed |
|-----------|-----------------|--------------------------|
| `ACCOUNT-DISCOUNT` | NOT COUNTER | "COUNT" substring in "DISCOUNT" |
| `ACCOUNT-BALANCE` | NOT COUNTER, NOT AMOUNT | "COUNT" in name; "BALANCE" in name |
| `RECORD-COUNT` | COUNTER | Must still match correctly |
| `FLAGSHIP-CODE` | NOT FLAG | "FLAG" substring in "FLAGSHIP" |
| `UPDATE-DATE` | DATE | Must still match correctly |

#### 3. `build_from_ast_fallback()` Class Method

Add a new `@classmethod` for emergency recovery when IR extraction produces no records. Extracted fields are populated with the minimum recoverable attributes plus explicit safe defaults for all others:

```python
@classmethod
def build_from_ast_fallback(cls, ast_json: dict) -> "EnhancedVariableRegistry":
    registry = cls()
    try:
        fields = registry._extract_fields_from_ast(ast_json)
        for field in fields:
            mapping = FieldTypeMapping(
                cobol_name=field["cobol_name"],
                java_type=field.get("java_type", "String"),
                pic_clause=field.get("pic_clause", ""),
                # Safe defaults for AST-unrecoverable attributes:
                domain_type="String",
                dao_parsing_type="String",
                getter_return_type="String",
                setter_parameter_type="String",
                conversion_rule=None,
                is_immutable=True,
                is_type_override_intentional=False,
                # All semantic flags default to most conservative value:
                is_key_field=False,
                is_nullable=False,
                is_derived=False,
            )
            registry.field_type_mappings[field["cobol_name"]] = mapping
        if not fields:
            logger.warning("AST fallback produced no fields — operating in Degraded_Mode")
    except Exception as e:
        logger.warning(f"AST fallback extraction failed: {e} — returning empty registry",
                       exc_info=True)
    registry._is_finalized = True
    return registry
```

#### 4. `data_model.classes` Fallback in `_build_registry_from_current_ir()`

When `data_model.records` is empty, fall back to `data_model.classes` as an alternative source. Some IR builders populate `classes` instead of `records`, particularly for CICS programs:

```python
records = ir_data.get("data_model", {}).get("records") or \
          ir_data.get("data_model", {}).get("classes") or []
```

#### 5. DB2 Host Variable Extraction

After the standard record processing, extract DB2 host variables if present. The extraction is guarded at every level of the nested path:

```python
def _extract_db2_host_variables(self, ir_data: dict) -> None:
    """Extract DB2 host variables. Silently skips if path is absent at any level."""
    try:
        host_vars = (
            ir_data
            .get("metadata", {})
            .get("dialects", {})
            .get("db2", {})
            .get("all_host_variables", [])
        )
        for hv in host_vars:
            # Create FieldTypeMapping from host variable definition
            ...
    except Exception as e:
        logger.warning(f"DB2 host variable extraction failed: {e}", exc_info=True)
```

No warning is logged when the path is simply absent — absence means the program has no DB2 usage, which is normal. A warning is only logged when the path exists but extraction fails unexpectedly.

---

### HLD-2: Phase 0 Wiring in `ConversionEngine.__init__`

After the existing Phase 0 steps (IR dedup, shared copybook detection, type consistency) and before the Architecture Orchestrator initialization, add the registry build loop. The exception handler logs the full stack trace to distinguish data issues from programming bugs:

```python
from core.constants import EVR_KEY

# Phase 0: Build Enhanced Variable Registry per program
for program_name, ir_data in self.ir_files.items():
    try:
        evr = EnhancedVariableRegistry()
        evr.register_from_ir_program(ir_data)
        evr.finalize_registry()
        ir_data[EVR_KEY] = evr.to_dict()
        logger.info(
            f"  ✓ Enhanced Variable Registry built for {program_name} "
            f"({len(evr.field_type_mappings)} fields)"
        )
    except Exception as e:
        # Log full stack trace so data errors and code bugs are distinguishable.
        # Gate B.1 will detect the absent key and fall back to GroundTruthRegistry.
        logger.warning(
            f"  ⚠ Enhanced Variable Registry failed for {program_name}: {e}",
            exc_info=True
        )
```

The `exc_info=True` flag ensures the full stack trace is written to the log. Without it, a NullPointerError in the registry build is indistinguishable in the logs from "this program had no IR records."

The `EVR_KEY` constant from `core/constants.py` is used here — never the string literal.

---

### HLD-3: Gate B.1 Deserialization in `generate_services()`

Inside the `for program_name, ir_data` loop in `generate_services()`, before the LLM call, deserialize the registry and fall back to `GroundTruthRegistry` explicitly on failure:

```python
from core.constants import EVR_KEY

# Deserialize Enhanced Variable Registry (graceful degradation to GroundTruthRegistry)
enhanced_registry = None
evr_data = ir_data.get(EVR_KEY)
if evr_data:
    try:
        enhanced_registry = EnhancedVariableRegistry.from_dict(evr_data)
        enhanced_registry.validate_immutability()
    except Exception as e:
        logger.warning(
            f"  ⚠ Enhanced registry deserialization failed for {program_name}: {e}. "
            f"Falling back to GroundTruthRegistry for Gate B.1.",
            exc_info=True
        )
        enhanced_registry = None
else:
    logger.warning(
        f"  ⚠ Enhanced registry absent from ir_data for {program_name}. "
        f"Falling back to GroundTruthRegistry for Gate B.1."
    )

# Pass to ServiceGenerator — None triggers GroundTruthRegistry fallback path
service_gen.generate_service(
    ...,
    enhanced_registry=enhanced_registry,
    ground_truth_registry=self.ground_truth_registry  # always passed
)
```

Both the `GroundTruthRegistry` instance and the optional `EnhancedVariableRegistry` are passed to `ServiceGenerator`. When `enhanced_registry` is None, `ServiceGenerator` uses `ground_truth_registry` as the type authority — making the fallback target explicit in both the call site and the callee.

---

### HLD-4: ServiceGenerator Enhancement

`ServiceGenerator.generate_service()` receives both registries:

```python
def generate_service(
    self,
    ir_data: dict,
    enhanced_registry: Optional[EnhancedVariableRegistry] = None,
    ground_truth_registry: Optional[GroundTruthRegistry] = None,
    **existing_kwargs
) -> str:
```

**Type authority selection:**

```python
# Explicit fallback: enhanced registry when available, GroundTruthRegistry otherwise.
# Never operate with no type authority.
use_enhanced = enhanced_registry is not None
type_authority = enhanced_registry if use_enhanced else ground_truth_registry
```

**LLM prompt construction per paragraph:**

When `use_enhanced` is True, type constraints are inserted into the prompt at a specific position — **after the FIELD_TYPES instruction block and before the paragraph code generation instruction**. This ordering ensures the LLM receives type context before it is asked to generate code that uses those types.

```python
# Prompt construction order (per paragraph):
# 1. PROGRAM CONTEXT block (existing)
# 2. FIELD_TYPES instruction block (existing)
# 3. ENHANCED TYPE CONSTRAINTS block (NEW — inserted here when enhanced_registry present)
# 4. Paragraph code generation instruction (existing)

if use_enhanced:
    constraints = enhanced_registry.get_enhanced_constraints_for_llm(method_name)
    if constraints:
        prompt_parts.append(f"\nENHANCED TYPE CONSTRAINTS:\n{constraints}\n")
```

The `get_enhanced_constraints_for_llm()` return format (four labelled sections: TYPE VALIDATION RULES, REQUIRED IMPORTS, GETTER/SETTER SIGNATURES, CONVERSION RULES) is defined in Requirement 6 AC2. Empty sections are omitted. An empty string return means no constraints exist for this method and nothing is appended.

When `use_enhanced` is False, the existing prompt construction is completely unchanged — `ground_truth_registry` is used through the existing code path with no modifications.

---

### HLD-5: Gate D Independent EnhancedVariableRegistry Instance

Gate D (`gate_d_integration.py`, `__init__` ~line 230) independently instantiates an `EnhancedVariableRegistry`. This instance is created empty and used by Gate D for its own internal type resolution during semantic healing — it is **not** the Phase 0 registry and does not contain the full IR-derived field mappings.

**This is intentional and not a bug for Phase 1**, because Gate D is an existing consumer of `GroundTruthRegistry` for its primary type authority and uses its own `EnhancedVariableRegistry` instance only for supplemental healing hints. However, this creates a documented risk for Phase 2:

> ⚠️ **Phase 2 Risk:** When Gate D is migrated to consume the Phase 0 `EnhancedVariableRegistry` (Phase 2 scope), Gate D's independent instantiation at line ~230 must be removed and replaced with the deserialized Phase 0 registry from `ir_data[EVR_KEY]`. Failing to do this will leave Gate D using a permanently empty registry while appearing to consume `EnhancedVariableRegistry`, which will be a silent correctness failure. A TODO comment SHALL be added at Gate D line ~230 during Phase 1 to mark this for Phase 2.

For Phase 1: Gate D's independent instance is left unchanged. No new code in Phase 1 writes to or reads from Gate D's instance.

---

### HLD-6: Backward Compatibility

- `GroundTruthRegistry` is NOT modified. Gate C, Gate D, and the reviewer agent continue using it through existing code paths unchanged.
- The `EVR_KEY` entry in `ir_data` is additive — no existing keys are removed or renamed.
- If `EVR_KEY` is absent from `ir_data`, Gate B.1 falls back to `GroundTruthRegistry` explicitly (not "existing behavior" — the fallback is named).
- The reviewer agent's `VariableRegistry` in `registry_models.py` is isolated and shares no state with either registry. It is unchanged in Phase 1 and Phase 2.
- Gate D's independent `EnhancedVariableRegistry` instance remains unchanged with a TODO comment for Phase 2.

---

## Correctness Properties

### CP-1: Serialization Round-Trip

For all valid `EnhancedVariableRegistry` instances with at least one `FieldTypeMapping`:
```
from_dict(registry.to_dict()).field_type_mappings == registry.field_type_mappings
```
Every attribute of every `FieldTypeMapping` must survive the round-trip unchanged. `precision` and `scale` are stored as integers — floating-point serialization drift is not possible.

### CP-2: Finalization Immutability

For all finalized registries with at least one field:
```
∀ field ∈ registry.field_type_mappings: field.is_immutable == True
```
`validate_immutability()` must not raise on a properly finalized registry.

### CP-3: Degraded Mode Tolerance

For an empty finalized registry:
```
registry._is_finalized == True ∧ len(registry.field_type_mappings) == 0
  ⟹ validate_immutability() logs warning, does NOT raise
```

### CP-4: Word-Boundary Classification

```
_determine_field_purpose_from_dict("ACCOUNT-BALANCE", ...) ∉ {"COUNTER", "AMOUNT"}
_determine_field_purpose_from_dict("ACCOUNT-DISCOUNT", ...) ≠ "COUNTER"
_determine_field_purpose_from_dict("FLAGSHIP-CODE", ...) ≠ "FLAG"
_determine_field_purpose_from_dict("RECORD-COUNT", ...) == "COUNTER"
_determine_field_purpose_from_dict("UPDATE-DATE", ...) == "DATE"
```

The `ACCOUNT-DISCOUNT` and `FLAGSHIP-CODE` cases are the critical ones — they test the substring-within-segment failure mode that motivated the fix.

### CP-5: State Reset Isolation

For two different IR programs P1 and P2:
```
registry.register_from_ir_program(P1)
fields_after_P1 = set(registry.field_type_mappings.keys())
registry.register_from_ir_program(P2)
fields_after_P2 = set(registry.field_type_mappings.keys())

fields_after_P2 ∩ fields_after_P1 == fields_defined_in_both_P1_and_P2
```
Fields exclusive to P1 must NOT appear in `fields_after_P2`.

### CP-6: AST Fallback Finalization

```
registry = EnhancedVariableRegistry.build_from_ast_fallback(any_ast)
  ⟹ registry._is_finalized == True
```
Regardless of whether AST extraction succeeds, fails, or produces no fields.

### CP-7: Getter/Setter Type Consistency

For all `FieldTypeMapping` entries where `is_type_override_intentional` is False:
```
field.getter_return_type == field.domain_type
field.setter_parameter_type == field.domain_type
```
For entries where `is_type_override_intentional` is True, the overridden types are preserved unchanged.

### CP-8: Phase 0 Serialization Presence

After `ConversionEngine.__init__` completes:
```
∀ program_name ∈ ir_files:
  EVR_KEY ∈ ir_files[program_name]
  ∨ (a warning with stack trace was logged for that program)
```

### CP-9: Gate B.1 Graceful Degradation

If `ir_data[EVR_KEY]` is missing or deserialization fails:
```
generate_services() completes without exception
∧ a warning with stack trace is logged
∧ service code is generated using GroundTruthRegistry as type authority
```

### CP-10: DB2 Absent-Key Guard

For any IR program where any level of the path
`ir_data["metadata"]["dialects"]["db2"]["all_host_variables"]` is absent:
```
register_from_ir_program(ir_data) completes without raising an exception
∧ no warning is logged (absent DB2 metadata is normal, not an error)
```

---

## File Changes Summary

| File | Change Type | Description |
|------|-------------|-------------|
| `core/constants.py` | CREATE | Define `EVR_KEY = "enhanced_variable_registry"` — single source of truth for the IR metadata key |
| `core/enhanced_variable_registry.py` | MODIFY | Port 5 improvements: state reset (all 5 fields including `field_type_mappings`), word-boundary matching for all purpose classifications, AST fallback classmethod, `data_model.classes` fallback, DB2 host variable extraction |
| `core/generator.py` | MODIFY | Import `EVR_KEY` from `core/constants`; add Phase 0 registry build loop with `exc_info=True` exception logging; pass both registries to `ServiceGenerator` |
| `core/service_generator.py` | MODIFY | Import `EVR_KEY` from `core/constants`; accept optional `enhanced_registry` + required `ground_truth_registry` params; insert type constraints after FIELD_TYPES block; fall back to `ground_truth_registry` when `enhanced_registry` is None |
| `core/gate_d_integration.py` | MODIFY | Add TODO comment at ~line 230 marking independent EVR instantiation for Phase 2 migration |
| `tests/test_enhanced_variable_registry_properties.py` | CREATE | Property-based tests for CP-1 through CP-7 and CP-10 using Hypothesis |
| `tests/test_enhanced_registry_integration.py` | CREATE | Integration tests for CP-8 and CP-9 (Phase 0 wiring, Gate B.1 degradation path) |