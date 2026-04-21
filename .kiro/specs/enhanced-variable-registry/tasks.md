# Implementation Tasks

## Task 0: Create Shared Constants File
<!-- Implements: Design: Shared Constant (HLD-2) -->

- [x] 0. Create `core/constants.py` with the shared `EVR_KEY` constant
  - [x] 0.1 Create `core/constants.py` and define `EVR_KEY = "enhanced_variable_registry"` — this is the single source of truth for the IR metadata key used by both the Phase 0 write path and the Gate B.1 read path. Neither `generator.py` nor `service_generator.py` may use the string literal `"enhanced_variable_registry"` directly — both must import `EVR_KEY` from this module.

---

## Task 1: Port Sandbox Improvements to EnhancedVariableRegistry
<!-- Implements: Req 1 (AC 2,3,4), Req 7, Req 8 | Design: HLD-1 -->

- [x] 1. Port sandbox improvements into `core/enhanced_variable_registry.py`

  - [x] 1.1 Add state reset at the top of `_build_registry_from_current_ir()` — clear ALL internal state before building from a new IR program. `field_type_mappings` MUST be reset first as it is the primary output; omitting it causes cross-program field accumulation. Reset order:
    1. `self.field_type_mappings = {}`
    2. `self.variable_ownership = {}`
    3. `self.java_classes = {}`
    4. `self.method_signatures = {}`
    5. `self.enhanced_method_constraints = {}`

    *(Req 1 AC 2)*

  - [x] 1.2 Add `data_model.classes` fallback in `_build_registry_from_current_ir()` — when `records` list is empty, try `data_model.get("classes", [])` as alternative source before returning early *(Req 1 AC 4)*

  - [x] 1.3 Replace ALL purpose substring checks in `_determine_field_purpose_from_dict()` with negative-lookbehind regex patterns that account for COBOL hyphenation. Standard `\b` is explicitly rejected — it treats hyphens as word boundaries and causes false positives on substrings within hyphenated segments (e.g., `ACCOUNT-DISCOUNT` matching `COUNT`). Apply to every purpose classification: *(Req 7 AC 1-3)*

    | Purpose | Old Pattern (rejected) | New Pattern |
    |---------|----------------------|-------------|
    | COUNTER | `"COUNT" in name_upper` | `re.search(r'(?<![A-Z])(COUNT\|COUNTER\|INDEX\|IDX\|CTR\|CNTR)(?![A-Z])', name_upper)` |
    | AMOUNT | `"AMT" in name_upper` | `re.search(r'(?<![A-Z])(AMT\|BAL\|BALANCE\|AMOUNT)(?![A-Z])', name_upper)` |
    | DATE | `"DATE" in name_upper` | `re.search(r'(?<![A-Z])(DATE\|DT)(?![A-Z])', name_upper)` |
    | FLAG | `"FLAG" in name_upper` | `re.search(r'(?<![A-Z])(FLAG\|IND\|INDICATOR\|SW\|SWITCH)(?![A-Z])', name_upper)` |
    | IDENTIFIER | `"ID" in name_upper` | `re.search(r'(?<![A-Z])(ID\|CODE\|KEY\|NBR\|NUM\|NO)(?![A-Z])', name_upper)` |

    All remaining purpose classifications not listed above must also be audited and updated to use the same negative-lookbehind pattern structure.

    > **Note:** `\|` in the table above is Markdown escaping for the pipe character. In Python source, use unescaped `|` — e.g., `r'(?<![A-Z])(COUNT|COUNTER|INDEX|IDX|CTR|CNTR)(?![A-Z])'`.

  - [x] 1.4 Add `build_from_ast_fallback(cls, ast_json)` classmethod — creates registry from raw AST via `_extract_fields_from_ast()`, creates `FieldTypeMapping` entries marked immutable with the following explicit safe defaults for AST-unrecoverable attributes: `domain_type="String"`, `dao_parsing_type="String"`, `getter_return_type="String"`, `setter_parameter_type="String"`, `conversion_rule=None`, `is_type_override_intentional=False`, all semantic flags (`is_key_field`, `is_nullable`, `is_derived`) set to `False`. Sets `_is_finalized = True` and returns an empty finalized registry on failure. *(Req 8 AC 1-3)*

  - [x] 1.5 Add `_extract_db2_host_variables(self, ir_data)` method — extract DB2 host variables using chained `.get()` calls at every level of `ir_data["metadata"]["dialects"]["db2"]["all_host_variables"]`. Silently skip when any key is absent. Log a warning with `exc_info=True` only when the path exists but extraction raises unexpectedly. *(Req 1 AC 6-7)*

---

## Task 2: Wire Enhanced Variable Registry into Phase 0
<!-- Implements: Req 1 (AC 1), Req 2 (AC 1-4) | Design: HLD-2 -->

- [x] 2. Wire registry build into `ConversionEngine.__init__()` in `core/generator.py`

  - [x] 2.1 Add `from core.constants import EVR_KEY` and `from core.enhanced_variable_registry import EnhancedVariableRegistry` imports at the top of `generator.py`. Consolidate with any existing conditional import of `EnhancedVariableRegistry` in the Gate D block to avoid duplicate imports.

  - [x] 2.2 After the type consistency phase block and before Architecture Orchestrator initialization, add a loop over `self.ir_files.items()` that: creates `EnhancedVariableRegistry()`, calls `register_from_ir_program(ir_data)`, calls `finalize_registry()`, and stores `evr.to_dict()` into `ir_data[EVR_KEY]`. Use `EVR_KEY` from `core/constants` — never the string literal. The loop body must be wrapped in try/except so a single program failure logs a warning with full stack trace (`exc_info=True`) but does not halt the pipeline. *(Req 1 AC 1, Req 2 AC 1-4)*

    ```python
    for program_name, ir_data in self.ir_files.items():
        try:
            evr = EnhancedVariableRegistry()
            evr.register_from_ir_program(ir_data)
            evr.finalize_registry()
            ir_data[EVR_KEY] = evr.to_dict()
            logger.info(f"  ✓ Enhanced Variable Registry built for {program_name} "
                        f"({len(evr.field_type_mappings)} fields)")
        except Exception as e:
            logger.warning(f"  ⚠ Enhanced Variable Registry failed for {program_name}: {e}",
                           exc_info=True)  # exc_info=True is mandatory for debuggability
    ```

  - [x] 2.3 Add a TODO comment to `core/gate_d_integration.py` at ~line 230 marking the independent `EnhancedVariableRegistry` instantiation for Phase 2 migration:
    ```python
    # TODO [Phase 2]: Replace this independent EnhancedVariableRegistry instantiation
    # with the Phase 0 registry deserialized from ir_data[EVR_KEY].
    # See design document HLD-5. Leaving this unchanged in Phase 1.
    ```

---

## Task 3: Wire Enhanced Variable Registry into Gate B.1
<!-- Implements: Req 5 (AC 1-5) | Design: HLD-3 -->

- [x] 3. Wire registry consumption into `generate_services()` in `core/generator.py`

  - [x] 3.1 At the start of the per-program loop, deserialize the registry from `ir_data.get(EVR_KEY)` using `EnhancedVariableRegistry.from_dict()`, call `validate_immutability()`, and store as `enhanced_registry`. Set `enhanced_registry = None` on failure or missing key, logging a warning with `exc_info=True`. When `enhanced_registry` is None, `GroundTruthRegistry` remains the type authority for Gate B.1 — pass `ground_truth_registry=self.ground_truth_registry` alongside `enhanced_registry=None` to `generate_service()` so the fallback is explicit. *(Req 5 AC 1-2, 5)*

    ```python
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
            f"  ⚠ Enhanced registry absent for {program_name}. "
            f"Falling back to GroundTruthRegistry for Gate B.1."
        )
    ```

  - [x] 3.2 Pass both registries to `self.service_gen.generate_service()`:
    - `enhanced_registry=enhanced_registry` (None when unavailable)
    - `ground_truth_registry=self.ground_truth_registry` (always passed)

    *(Req 5 AC 3-4)*

---

## Task 4: Enhance ServiceGenerator to Accept Enhanced Registry
<!-- Implements: Req 5 (AC 3-4), Req 6 (AC 1-3) | Design: HLD-4 -->

- [x] 4. Update `ServiceGenerator` in `generators/service_generator.py` to use the enhanced registry

  - [x] 4.1 Update `generate_service()` method signature to accept both registries:
    ```python
    def generate_service(
        self,
        ir_data: dict,
        enhanced_registry: Optional[EnhancedVariableRegistry] = None,
        ground_truth_registry: Optional[GroundTruthRegistry] = None,
        **existing_kwargs
    ) -> str:
    ```
    Store as `self._enhanced_registry` and `self._ground_truth_registry`. Select type authority explicitly:
    ```python
    use_enhanced = self._enhanced_registry is not None
    type_authority = self._enhanced_registry if use_enhanced else self._ground_truth_registry
    ```

  - [x] 4.2 In `_generate_method_from_paragraph()`, when `self._enhanced_registry` is not None, call `get_enhanced_constraints_for_llm(method_name)` and store the returned string under `enhanced_type_constraints` in the prompt context dict. An empty string return means no constraints exist for this method — do not append anything in that case. *(Req 6 AC 2-3)*

  - [x] 4.3 Update `PromptBuilder.build_prompt()` to insert `enhanced_type_constraints` into the LLM prompt **after the FIELD_TYPES instruction block and before the paragraph code generation instruction** when present. This ordering is mandatory — type constraints must precede the generation instruction so the LLM receives type context before being asked to generate code that uses those types. *(Req 5 AC 3-4)*

  - [x] 4.4 Ensure that when `self._enhanced_registry` is None, existing prompt construction is completely unchanged and `self._ground_truth_registry` is used as the type authority through the existing code path. *(Req 9 AC 3)*

---

## Task 5: Property-Based Tests for Registry Correctness
<!-- Implements: Req 3, 4, 7, 8, 10 | Design: CP-1 through CP-7, CP-10 -->

- [x] 5. Create `tests/test_enhanced_registry_properties.py` with property-based tests using the Hypothesis framework

  - [x] 5.0 Add `hypothesis` to `requirements-test.txt` (or `setup.py` / `pyproject.toml` test dependencies, whichever the project uses) before writing any property-based tests. Verify the CI/CD pipeline picks up the dependency by confirming the test collection step does not raise `ModuleNotFoundError: No module named 'hypothesis'` on a clean install.

  - [x] 5.1 **CP-1: Serialization round-trip** — generate random `FieldTypeMapping` entries via Hypothesis strategies, verify `from_dict(to_dict())` preserves all attributes including `precision` and `scale` as integers (not floats). *(Req 3 AC 1-3)*

  - [x] 5.2 **CP-2: Finalization immutability** — after `finalize_registry()`, verify all fields have `is_immutable == True` and `validate_immutability()` does not raise. *(Req 4 AC 1)*

  - [x] 5.3 **CP-3: Immutability validation cases** — verify all four cases: *(Req 4 AC 1-4)*
    - Finalized + non-empty → `validate_immutability()` passes without raising
    - Finalized + empty → logs warning, does not raise (Degraded_Mode)
    - Not finalized + empty → raises ValueError indicating registry is empty and not finalized
    - Not finalized + non-empty → raises ValueError indicating `finalize_registry()` must be called before validation

  - [x] 5.4 **CP-4: Word-boundary classification** — verify the following cases, all of which must pass after the negative-lookbehind fix: *(Req 7 AC 1-3)*
    - `"ACCOUNT-BALANCE"` → purpose is neither COUNTER nor AMOUNT
    - `"RECORD-COUNT"` → purpose is COUNTER
    - `"ACCOUNT-DISCOUNT"` → purpose is NOT COUNTER (`COUNT` substring within `DISCOUNT` must not match)
    - `"FLAGSHIP-CODE"` → purpose is NOT FLAG (`FLAG` substring within `FLAGSHIP` must not match)
    - `"UPDATE-DATE"` → purpose IS DATE (must still match correctly after fix)

    The `ACCOUNT-DISCOUNT` and `FLAGSHIP-CODE` cases are the critical ones — they test the substring-within-segment failure mode that motivated the fix and will fail with any `\b`-based or naive substring approach.

  - [x] 5.5 **CP-5: State reset isolation** — register IR program P1, record `fields_after_P1`; register IR program P2, record `fields_after_P2`. Verify that fields exclusive to P1 are absent from `fields_after_P2`. *(Req 1 AC 2)*

  - [x] 5.6 **CP-6: AST fallback finalization** — `build_from_ast_fallback()` always returns a registry with `_is_finalized == True` regardless of whether AST extraction succeeds, fails, or produces no fields. *(Req 8 AC 1-3)*

  - [x] 5.7 **CP-7: Getter/setter type consistency** — for generated `FieldTypeMapping` entries where `is_type_override_intentional` is False, verify `getter_return_type == domain_type` and `setter_parameter_type == domain_type`. For entries where `is_type_override_intentional` is True, verify the overridden types are preserved unchanged. *(Req 10 AC 1-2)*

  - [x] 5.8 **CP-10: DB2 absent-key guard** — for any IR dict where any level of the path `ir_data["metadata"]["dialects"]["db2"]["all_host_variables"]` is absent (test all combinations: missing `metadata`, missing `dialects`, missing `db2`, missing `all_host_variables`), `register_from_ir_program()` completes without raising an exception and logs no warning. *(Req 1 AC 7)*

---

## Task 6: Integration Tests for Pipeline Wiring
<!-- Implements: Req 2, 5, 9 | Design: CP-8, CP-9 -->

- [x] 6. Create `tests/test_enhanced_registry_integration.py` with integration tests

  - [x] 6.1 **CP-8: Phase 0 serialization presence** — mock IR files for 2+ programs, run the Phase 0 registry build loop, verify `ir_data[EVR_KEY]` exists and is a valid deserializable dict for each program. Also verify that when one program's build fails, other programs' entries are still present. *(Req 2 AC 3)*

  - [x] 6.2 **CP-9: Gate B.1 graceful degradation** — test three degradation scenarios: *(Req 5 AC 5)*
    - `EVR_KEY` absent from `ir_data` → warning logged, service generation completes using `GroundTruthRegistry`
    - `EVR_KEY` present but value is corrupt (not a valid dict) → warning with stack trace logged, service generation completes using `GroundTruthRegistry`
    - `EVR_KEY` present and valid but `validate_immutability()` raises → warning with stack trace logged, service generation completes using `GroundTruthRegistry`

    In all three cases: no exception propagates, a warning is logged, and `GroundTruthRegistry` is the type authority used for generation.

---

## Checkpoint: Regression Guard

After all tasks are complete, run the full existing test suite and confirm all 332 tests pass with no regressions. Gate C tests are the most sensitive — any failure there after Task 3/4 changes indicates the enhanced registry was wired into the wrong insertion point in `generate_services()`.