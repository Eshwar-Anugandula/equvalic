"""
Property-based tests for Gate B Deep Agent error classification (Property 3).

Property 3: Gate B error classification is exhaustive with ordered evaluation.

For any javac error message string, GateBDeepAgent._classify_error() SHALL
return exactly one GateBErrorType. Specific patterns (SCOPE_ERROR,
WRONG_ENTITY_GETTER, WRONG_CTX_GETTER, MISSING_IMPORT, TYPE_MISMATCH,
WRONG_SIGNATURE) SHALL be matched before the SYNTAX_ERROR catch-all.

Validates: Requirements 2.2
"""

import sys
import os
import pytest
import hypothesis.strategies as st
from hypothesis import given, settings, assume

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_b_deep_agent import GateBDeepAgent
from core.deep_agent_models import GateBErrorType, ComplexityTier, CompileResult, CompileError, MethodCompileCache

ALL_ERROR_TYPES = set(GateBErrorType)


def _make_agent():
    blueprint = {
        "entities": [
            {"class_name": "AccountEntity"},
            {"class_name": "CustomerEntity"},
        ],
        "context_class": "ProgramContext",
    }
    ir_data = {"procedure_division": {"paragraphs": []}}
    return GateBDeepAgent(
        config={},
        llm_client=None,
        enhanced_registry=None,
        blueprint=blueprint,
        ir_data=ir_data,
        classpath="",
        compile_fn=lambda *a, **kw: CompileResult(success=True),
        tier=ComplexityTier.STANDARD,
    )


def _err(message, context_line=""):
    return {"message": message, "context_line": context_line}


class TestProperty3ErrorClassificationExhaustive:
    """Property 3: Gate B error classification is exhaustive with ordered evaluation."""

    @given(msg=st.text(min_size=0, max_size=300))
    @settings(max_examples=200, deadline=None)
    def test_arbitrary_message_returns_exactly_one_error_type(self, msg):
        agent = _make_agent()
        result = agent._classify_error(_err(msg))
        assert isinstance(result, GateBErrorType)
        assert result in ALL_ERROR_TYPES

    @given(msg=st.text(min_size=0, max_size=300))
    @settings(max_examples=200, deadline=None)
    def test_classification_is_deterministic(self, msg):
        agent = _make_agent()
        r1 = agent._classify_error(_err(msg))
        r2 = agent._classify_error(_err(msg))
        assert r1 == r2

    @given(var_name=st.from_regex(r"[a-zA-Z_]\w{0,30}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_uninit_variable_matched_before_catch_all(self, var_name):
        agent = _make_agent()
        msg = f"variable {var_name} might not have been initialized"
        assert agent._classify_error(_err(msg)) == GateBErrorType.UNINIT_VARIABLE

    @given(
        entity=st.sampled_from(["AccountEntity", "CustomerEntity"]),
        method=st.from_regex(r"get[A-Z]\w{0,20}", fullmatch=True),
    )
    @settings(max_examples=50, deadline=None)
    def test_wrong_entity_getter_matched(self, entity, method):
        agent = _make_agent()
        msg = f"cannot find symbol: method {method}"
        ctx = f"        {entity}.{method}();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_ENTITY_GETTER

    @given(method=st.from_regex(r"get[A-Z]\w{0,20}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_wrong_ctx_getter_matched(self, method):
        agent = _make_agent()
        msg = f"cannot find symbol: method {method}"
        ctx = f"        ProgramContext.{method}();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_CTX_GETTER

    @given(class_name=st.from_regex(r"[A-Z][a-zA-Z]{1,20}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_missing_import_for_bare_symbol(self, class_name):
        assume(class_name not in {"AccountEntity", "CustomerEntity", "ProgramContext"})
        agent = _make_agent()
        msg = f"cannot find symbol: class {class_name}"
        ctx = f"        {class_name} obj = new {class_name}();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.MISSING_IMPORT

    @given(
        src=st.from_regex(r"[A-Z][a-zA-Z]{1,15}", fullmatch=True),
        dst=st.from_regex(r"[A-Z][a-zA-Z]{1,15}", fullmatch=True),
    )
    @settings(max_examples=50, deadline=None)
    def test_type_mismatch_for_incompatible_types(self, src, dst):
        agent = _make_agent()
        msg = f"incompatible types: {src} cannot be converted to {dst}"
        assert agent._classify_error(_err(msg)) == GateBErrorType.TYPE_MISMATCH

    def test_cannot_be_applied_without_override_is_type_mismatch(self):
        agent = _make_agent()
        msg = "cannot be applied to given types"
        ctx = "        service.processAccount(accountId);"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.TYPE_MISMATCH

    def test_cannot_be_applied_with_override_is_wrong_signature(self):
        agent = _make_agent()
        msg = "cannot be applied to given types"
        ctx = "    @Override"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_SIGNATURE

    def test_cannot_be_applied_declaring_entity_uses_wrong_entity_getter(self):
        agent = _make_agent()
        msg = "method getBalance in class AccountEntity cannot be applied to given types"
        assert agent._classify_error(_err(msg)) == GateBErrorType.WRONG_ENTITY_GETTER

    def test_cannot_be_applied_declaring_context_uses_wrong_ctx_getter(self):
        agent = _make_agent()
        msg = "method setFoo in class com.pkg.ProgramContext cannot be applied to given types"
        assert agent._classify_error(_err(msg)) == GateBErrorType.WRONG_CTX_GETTER

    def test_cannot_be_applied_declaring_interface_context_uses_wrong_ctx_getter(self):
        agent = _make_agent()
        msg = "method getX in interface ProgramContext cannot be applied to given types"
        assert agent._classify_error(_err(msg)) == GateBErrorType.WRONG_CTX_GETTER

    def test_does_not_override_is_wrong_signature(self):
        agent = _make_agent()
        msg = "method does not override or implement a method from a supertype"
        assert agent._classify_error(_err(msg)) == GateBErrorType.WRONG_SIGNATURE

    @given(msg=st.text(min_size=0, max_size=200))
    @settings(max_examples=100, deadline=None)
    def test_unrecognised_messages_fall_to_syntax_error(self, msg):
        assume("might not have been initialized" not in msg)
        assume("might not have been assigned" not in msg)
        assume("may not have been initialized" not in msg)
        assume("cannot find symbol" not in msg)
        assume("incompatible types" not in msg)
        assume("cannot be converted to" not in msg)
        assume("bad operand types" not in msg)
        assume("cannot be applied to given types" not in msg)
        assume("does not override" not in msg)
        assume("unreported exception" not in msg)
        assume("already defined" not in msg)
        assume("duplicate local variable" not in msg)
        agent = _make_agent()
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR

    def test_uninit_takes_priority_over_cannot_find_symbol_phrase(self):
        agent = _make_agent()
        msg = "cannot find symbol: variable x might not have been initialized"
        assert agent._classify_error(_err(msg)) == GateBErrorType.UNINIT_VARIABLE



# ---------------------------------------------------------------------------
# Property 4: Gate B tier-based iteration and timeout limits
#
# For each tier, the iteration count never exceeds the configured max and
# the compile timeout matches the tier configuration.
#
# Validates: Requirements 2.5, 2.6, 2.7
# ---------------------------------------------------------------------------


def _make_agent_with_tier(tier, config=None):
    """Helper to create an agent with a specific tier and optional config."""
    blueprint = {
        "entities": [{"class_name": "AccountEntity"}],
        "context_class": "ProgramContext",
    }
    ir_data = {"procedure_division": {"paragraphs": []}}
    return GateBDeepAgent(
        config=config or {},
        llm_client=None,
        enhanced_registry=None,
        blueprint=blueprint,
        ir_data=ir_data,
        classpath="",
        compile_fn=lambda *a, **kw: CompileResult(success=True),
        tier=tier,
    )


class TestProperty4TierBasedLimits:
    """Property 4: Gate B tier-based iteration and timeout limits."""

    # --- _get_max_iterations defaults ---

    def test_simple_tier_max_iterations_is_zero(self):
        agent = _make_agent_with_tier(ComplexityTier.SIMPLE)
        assert agent._get_max_iterations() == 0

    def test_standard_tier_max_iterations_default(self):
        agent = _make_agent_with_tier(ComplexityTier.STANDARD)
        assert agent._get_max_iterations() == 3

    def test_complex_tier_max_iterations_default(self):
        agent = _make_agent_with_tier(ComplexityTier.COMPLEX)
        assert agent._get_max_iterations() == 3

    # --- _get_compile_timeout defaults ---

    def test_simple_tier_timeout_default(self):
        agent = _make_agent_with_tier(ComplexityTier.SIMPLE)
        assert agent._get_compile_timeout() == 5000

    def test_standard_tier_timeout_default(self):
        agent = _make_agent_with_tier(ComplexityTier.STANDARD)
        assert agent._get_compile_timeout() == 10000

    def test_complex_tier_timeout_default(self):
        agent = _make_agent_with_tier(ComplexityTier.COMPLEX)
        assert agent._get_compile_timeout() == 20000

    # --- Config overrides (property-based) ---

    @given(
        max_iters=st.integers(min_value=1, max_value=20),
        timeout=st.integers(min_value=1000, max_value=60000),
    )
    @settings(max_examples=50, deadline=None)
    def test_standard_tier_respects_config_overrides(self, max_iters, timeout):
        agent = _make_agent_with_tier(ComplexityTier.STANDARD, {
            "standard_max_iterations": max_iters,
            "standard_compile_timeout_ms": timeout,
        })
        assert agent._get_max_iterations() == max_iters
        assert agent._get_compile_timeout() == timeout

    @given(
        max_iters=st.integers(min_value=1, max_value=20),
        timeout=st.integers(min_value=1000, max_value=60000),
    )
    @settings(max_examples=50, deadline=None)
    def test_complex_tier_respects_config_overrides(self, max_iters, timeout):
        agent = _make_agent_with_tier(ComplexityTier.COMPLEX, {
            "complex_max_iterations": max_iters,
            "complex_compile_timeout_ms": timeout,
        })
        assert agent._get_max_iterations() == max_iters
        assert agent._get_compile_timeout() == timeout

    def test_simple_tier_ignores_iteration_config(self):
        """SIMPLE is hardcoded to 0 iterations."""
        agent = _make_agent_with_tier(ComplexityTier.SIMPLE, {
            "simple_max_iterations": 5,
        })
        assert agent._get_max_iterations() == 0

    @given(timeout=st.integers(min_value=1000, max_value=60000))
    @settings(max_examples=30, deadline=None)
    def test_simple_tier_timeout_respects_config(self, timeout):
        agent = _make_agent_with_tier(ComplexityTier.SIMPLE, {
            "simple_compile_timeout_ms": timeout,
        })
        assert agent._get_compile_timeout() == timeout

    # --- run() never exceeds max iterations ---

    @given(tier=st.sampled_from([ComplexityTier.STANDARD, ComplexityTier.COMPLEX]))
    @settings(max_examples=20, deadline=None)
    def test_run_iterations_never_exceed_max(self, tier):
        """run() iterations_used never exceeds configured max for any tier."""
        max_iters = 3

        def _always_fail(*args, **kwargs):
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=10,
                        error_type="error",
                        message="missing return statement",
                        context_line="",
                    )
                ],
            )

        agent = GateBDeepAgent(
            config={
                "standard_max_iterations": max_iters,
                "complex_max_iterations": max_iters,
                "stub_budget": 100,
            },
            llm_client=None,
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_always_fail,
            tier=tier,
        )
        result = agent.run("public class Service { public void m() {} }")
        assert result.iterations_used <= max_iters

    def test_simple_tier_run_uses_zero_iterations(self):
        """SIMPLE tier: run() returns iterations_used == 0."""
        def _fail(*args, **kwargs):
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=10,
                        error_type="error",
                        message="missing return statement",
                        context_line="",
                    )
                ],
            )

        agent = GateBDeepAgent(
            config={"stub_budget": 100},
            llm_client=None,
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_fail,
            tier=ComplexityTier.SIMPLE,
        )
        result = agent.run("public class Service { public void m() {} }")
        assert result.iterations_used == 0

    # --- Timeout ordering invariant ---

    def test_timeout_ordering_simple_lt_standard_lt_complex(self):
        """Default timeouts: SIMPLE < STANDARD < COMPLEX."""
        t_simple = _make_agent_with_tier(ComplexityTier.SIMPLE)._get_compile_timeout()
        t_standard = _make_agent_with_tier(ComplexityTier.STANDARD)._get_compile_timeout()
        t_complex = _make_agent_with_tier(ComplexityTier.COMPLEX)._get_compile_timeout()
        assert t_simple < t_standard < t_complex

    # --- Every tier returns valid limits ---

    @given(tier=st.sampled_from(list(ComplexityTier)))
    @settings(max_examples=10, deadline=None)
    def test_every_tier_returns_non_negative_iterations(self, tier):
        agent = _make_agent_with_tier(tier)
        assert agent._get_max_iterations() >= 0

    @given(tier=st.sampled_from(list(ComplexityTier)))
    @settings(max_examples=10, deadline=None)
    def test_every_tier_returns_positive_timeout(self, tier):
        agent = _make_agent_with_tier(tier)
        assert agent._get_compile_timeout() > 0



# ---------------------------------------------------------------------------
# Property 5: Gate B same-error stubbing
#
# If the same error appears twice on the same method across iterations,
# the method is stubbed with UnsupportedOperationException.
#
# Validates: Requirements 2.4
# ---------------------------------------------------------------------------


class TestProperty5SameErrorStubbing:
    """Property 5: Gate B same-error stubbing."""

    # --- _should_stub_for_repeat unit-level ---

    @given(error_type=st.sampled_from(list(GateBErrorType)))
    @settings(max_examples=30, deadline=None)
    def test_first_occurrence_is_not_stubbed(self, error_type):
        """First time an error type appears on a method, it should NOT trigger stubbing."""
        agent = _make_agent()
        err = {"line_number": 10, "message": "x"}
        assert agent._should_stub_for_repeat("someMethod", error_type, err) is False

    @given(error_type=st.sampled_from(list(GateBErrorType)))
    @settings(max_examples=30, deadline=None)
    def test_second_occurrence_triggers_stub(self, error_type):
        """Same error fingerprint on a method triggers stub after iteration boundary."""
        agent = _make_agent()
        err = {"line_number": 10, "message": "same"}
        agent._record_error("someMethod", error_type, err)
        agent._finalize_iteration_error_tracking()
        assert agent._should_stub_for_repeat("someMethod", error_type, err) is True

    @given(
        error_type_a=st.sampled_from(list(GateBErrorType)),
        error_type_b=st.sampled_from(list(GateBErrorType)),
    )
    @settings(max_examples=50, deadline=None)
    def test_different_error_type_does_not_trigger_stub(self, error_type_a, error_type_b):
        """A different error type on the same method does NOT trigger stubbing."""
        assume(error_type_a != error_type_b)
        agent = _make_agent()
        agent._record_error("someMethod", error_type_a, {"line_number": 1, "message": "a"})
        agent._finalize_iteration_error_tracking()
        assert agent._should_stub_for_repeat(
            "someMethod", error_type_b, {"line_number": 1, "message": "b"},
        ) is False

    @given(error_type=st.sampled_from(list(GateBErrorType)))
    @settings(max_examples=30, deadline=None)
    def test_same_error_on_different_method_does_not_trigger_stub(self, error_type):
        """Same error type on a different method does NOT trigger stubbing."""
        agent = _make_agent()
        err = {"line_number": 5, "message": "m"}
        agent._record_error("methodA", error_type, err)
        agent._finalize_iteration_error_tracking()
        assert agent._should_stub_for_repeat("methodB", error_type, err) is False

    def test_same_type_different_line_not_repeat_stub(self):
        agent = _make_agent()
        et = GateBErrorType.TYPE_MISMATCH
        agent._record_error("m", et, {"line_number": 10, "message": "bad"})
        agent._finalize_iteration_error_tracking()
        assert agent._should_stub_for_repeat(
            "m", et, {"line_number": 25, "message": "bad"},
        ) is False

    # --- run() integration: same error across iterations causes stub ---

    def test_run_stubs_method_on_repeated_error(self):
        """run() stubs a method when the same error appears in two iterations."""
        call_count = {"n": 0}

        def _compile_fn(*args, **kwargs):
            call_count["n"] += 1
            # Always return the same error on the same method
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=10,
                        error_type="error",
                        message="missing return statement",
                        context_line="    public void processAccount() {",
                    )
                ],
            )

        agent = GateBDeepAgent(
            config={
                "standard_max_iterations": 3,
                "stub_budget": 100,
            },
            llm_client=None,
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_compile_fn,
            tier=ComplexityTier.STANDARD,
        )
        source = "public class Service {\n    public void processAccount() {\n        return;\n    }\n}"
        result = agent.run(source)
        # The method should be stubbed because the same SYNTAX_ERROR
        # appears on processAccount across iterations
        assert "processAccount" in result.stubbed_methods

    def test_run_stop_ship_when_stubs_exceed_budget(self):
        """run() sets stop_ship=True when stubbed methods >= stub_budget."""
        def _compile_fn(*args, **kwargs):
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=10,
                        error_type="error",
                        message="missing return statement",
                        context_line="    public void processAccount() {",
                    )
                ],
            )

        agent = GateBDeepAgent(
            config={
                "standard_max_iterations": 3,
                "stub_budget": 1,  # very low budget
            },
            llm_client=None,
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_compile_fn,
            tier=ComplexityTier.STANDARD,
        )
        source = "public class Service {\n    public void processAccount() {\n        return;\n    }\n}"
        result = agent.run(source)
        assert result.stop_ship is True

    def test_stub_method_injects_unsupported_operation_exception(self):
        """_stub_method replaces the method body with UnsupportedOperationException."""
        agent = _make_agent()
        source = """public class Service {
    public void processAccount() {
        int x = 1;
        return;
    }
}"""
        stubbed = agent._stub_method(source, "processAccount")
        assert "UnsupportedOperationException" in stubbed
        assert "int x = 1" not in stubbed



# ---------------------------------------------------------------------------
# Property 6: Gate B incremental compilation from iteration 2
#
# Assert iteration >= 2 uses incremental compilation.
#
# Validates: Requirements 2.8
# ---------------------------------------------------------------------------


class TestProperty6IncrementalCompilation:
    """Property 6: Gate B incremental compilation from iteration 2."""

    @given(iteration=st.integers(min_value=0, max_value=100))
    @settings(max_examples=50, deadline=None)
    def test_incremental_flag_matches_iteration_threshold(self, iteration):
        """_should_use_incremental returns True iff iteration >= 2."""
        agent = _make_agent()
        result = agent._should_use_incremental(iteration)
        assert result == (iteration >= 2)

    def test_iteration_1_is_not_incremental(self):
        agent = _make_agent()
        assert agent._should_use_incremental(1) is False

    def test_iteration_2_is_incremental(self):
        agent = _make_agent()
        assert agent._should_use_incremental(2) is True

    def test_iteration_0_is_not_incremental(self):
        agent = _make_agent()
        assert agent._should_use_incremental(0) is False

    def test_run_passes_incremental_flag_correctly(self):
        """run() passes incremental=False for iteration 1, True for iteration 2+."""
        compile_calls = []

        def _tracking_compile(*args, **kwargs):
            compile_calls.append(kwargs.get("incremental", "NOT_SET"))
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=3,
                        error_type="error",
                        message="missing return statement",
                        context_line="        int x = 1;",
                    )
                ],
            )

        class _StubLLM:
            def generate(self, prompt, max_tokens=None):
                return """    public void m() {
        int x = 1;
        return;
    }"""

        agent = GateBDeepAgent(
            config={
                "standard_max_iterations": 3,
                "stub_budget": 100,
            },
            llm_client=_StubLLM(),
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_tracking_compile,
            tier=ComplexityTier.STANDARD,
        )
        src = """public class Service {
    public void m() {
        int x = 1;
    }
}"""
        agent.run(src)

        # compile_calls[0] = initial compile (incremental=False)
        # compile_calls[1] = after iteration 1 corrections (incremental=False, iteration 1 < 2)
        # compile_calls[2] = after iteration 2 corrections (incremental=True, iteration 2 >= 2)
        # compile_calls[3] = after iteration 3 corrections (incremental=True, iteration 3 >= 2)
        assert len(compile_calls) >= 2, f"Expected at least 2 compile calls, got {len(compile_calls)}"
        # Initial compile is always non-incremental
        assert compile_calls[0] is False, "Initial compile should be non-incremental"
        # Iteration 1 recompile is non-incremental
        if len(compile_calls) >= 2:
            assert compile_calls[1] is False, "Iteration 1 recompile should be non-incremental"
        # Iteration 2+ recompiles are incremental
        for i in range(2, len(compile_calls)):
            assert compile_calls[i] is True, f"Compile call {i} (iteration {i}) should be incremental"



# ---------------------------------------------------------------------------
# Property 7: MethodCompileCache exclusion invariant
#
# Generate sequences of mark_clean/is_clean calls; assert set is
# monotonically non-decreasing and clean methods are always excluded.
#
# Validates: Requirements 2.9, 2.10
# ---------------------------------------------------------------------------


class TestProperty7MethodCompileCache:
    """Property 7: MethodCompileCache exclusion invariant."""

    def test_new_cache_has_no_clean_methods(self):
        cache = MethodCompileCache()
        assert cache.is_clean("anyMethod") is False

    @given(method=st.from_regex(r"[a-zA-Z_]\w{0,30}", fullmatch=True))
    @settings(max_examples=50, deadline=None)
    def test_mark_then_is_clean(self, method):
        """After mark_clean, is_clean returns True for that method."""
        cache = MethodCompileCache()
        cache.mark_clean(method)
        assert cache.is_clean(method) is True

    @given(
        method_a=st.from_regex(r"[a-z]\w{0,15}", fullmatch=True),
        method_b=st.from_regex(r"[a-z]\w{0,15}", fullmatch=True),
    )
    @settings(max_examples=50, deadline=None)
    def test_marking_one_does_not_affect_another(self, method_a, method_b):
        """Marking method_a clean does not make method_b clean (unless same name)."""
        assume(method_a != method_b)
        cache = MethodCompileCache()
        cache.mark_clean(method_a)
        assert cache.is_clean(method_a) is True
        assert cache.is_clean(method_b) is False

    @given(methods=st.lists(st.from_regex(r"[a-z]\w{0,10}", fullmatch=True), min_size=1, max_size=20))
    @settings(max_examples=50, deadline=None)
    def test_monotonically_non_decreasing(self, methods):
        """The set of clean methods only grows â€” never shrinks."""
        cache = MethodCompileCache()
        seen_clean = set()
        for method in methods:
            cache.mark_clean(method)
            seen_clean.add(method)
            # Every previously marked method must still be clean
            for m in seen_clean:
                assert cache.is_clean(m) is True

    @given(methods=st.lists(st.from_regex(r"[a-z]\w{0,10}", fullmatch=True), min_size=1, max_size=20))
    @settings(max_examples=50, deadline=None)
    def test_clean_set_size_never_decreases(self, methods):
        """The size of the clean set never decreases after any operation."""
        cache = MethodCompileCache()
        prev_size = 0
        for method in methods:
            cache.mark_clean(method)
            current_size = len(cache.clean_methods)
            assert current_size >= prev_size
            prev_size = current_size

    @given(method=st.from_regex(r"[a-z]\w{0,15}", fullmatch=True))
    @settings(max_examples=30, deadline=None)
    def test_double_mark_is_idempotent(self, method):
        """Marking the same method clean twice does not change the set."""
        cache = MethodCompileCache()
        cache.mark_clean(method)
        size_after_first = len(cache.clean_methods)
        cache.mark_clean(method)
        assert len(cache.clean_methods) == size_after_first
        assert cache.is_clean(method) is True

    def test_should_use_cache_threshold(self):
        """_should_use_cache returns True only for >200 method files."""
        agent = _make_agent()
        # Small file â€” no cache
        small = "public class S { public void m1() {} public void m2() {} }"
        assert agent._should_use_cache(small) is False



# ---------------------------------------------------------------------------
# Unit tests for Gate B error classification with known javac messages
#
# Test each of the seven error types with a concrete javac message string.
# Test MISSING_IMPORT triggers B.8 delegation with zero LLM calls.
# Test stub_budget enforcement.
#
# Validates: Requirements 2.2, 2.3, 2.4
# ---------------------------------------------------------------------------


class TestGateBErrorClassificationKnownMessages:
    """Unit tests for Gate B error classification with known javac messages."""

    def test_uninit_variable_not_initialized_message(self):
        agent = _make_agent()
        msg = "variable accountBalance might not have been initialized"
        assert agent._classify_error(_err(msg)) == GateBErrorType.UNINIT_VARIABLE

    def test_wrong_entity_getter_cannot_find_symbol(self):
        agent = _make_agent()
        msg = "cannot find symbol: method getAccountNumber"
        ctx = "        AccountEntity.getAccountNumber();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_ENTITY_GETTER

    def test_wrong_ctx_getter_cannot_find_symbol(self):
        agent = _make_agent()
        msg = "cannot find symbol: method getCustomerId"
        ctx = "        ProgramContext.getCustomerId();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.WRONG_CTX_GETTER

    def test_missing_import_bare_class_name(self):
        agent = _make_agent()
        msg = "cannot find symbol: class BigDecimal"
        ctx = "        BigDecimal amount = new BigDecimal();"
        assert agent._classify_error(_err(msg, ctx)) == GateBErrorType.MISSING_IMPORT

    def test_type_mismatch_incompatible_types(self):
        agent = _make_agent()
        msg = "incompatible types: String cannot be converted to BigDecimal"
        assert agent._classify_error(_err(msg)) == GateBErrorType.TYPE_MISMATCH

    def test_wrong_signature_does_not_override(self):
        agent = _make_agent()
        msg = "method does not override or implement a method from a supertype"
        assert agent._classify_error(_err(msg)) == GateBErrorType.WRONG_SIGNATURE

    def test_syntax_error_missing_return_statement(self):
        agent = _make_agent()
        msg = "missing return statement"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR

    def test_syntax_error_unreachable_statement(self):
        agent = _make_agent()
        msg = "unreachable statement"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR

    def test_syntax_error_semicolon_expected(self):
        agent = _make_agent()
        msg = "';' expected"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR

    def test_syntax_error_illegal_start_of_expression(self):
        agent = _make_agent()
        msg = "illegal start of expression"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR

    def test_syntax_error_reached_end_of_file(self):
        agent = _make_agent()
        msg = "reached end of file while parsing"
        assert agent._classify_error(_err(msg)) == GateBErrorType.SYNTAX_ERROR


class TestGateBMissingImportNoLLM:
    """Test that MISSING_IMPORT triggers B.8 delegation with zero LLM calls."""

    def test_missing_import_makes_zero_llm_calls(self):
        """MISSING_IMPORT is handled deterministically — no LLM call."""
        llm_call_count = {"n": 0}

        class MockLLMClient:
            def generate(self, *args, **kwargs):
                llm_call_count["n"] += 1
                return "// generated code"

        compile_iteration = {"n": 0}

        def _compile_fn(*args, **kwargs):
            compile_iteration["n"] += 1
            if compile_iteration["n"] == 1:
                # First compile: report a MISSING_IMPORT error
                return CompileResult(
                    success=False,
                    errors=[
                        CompileError(
                            file_path="Service.java",
                            line_number=5,
                            error_type="error",
                            message="cannot find symbol: class BigDecimal",
                            context_line="        BigDecimal amount = BigDecimal.ZERO;",
                        )
                    ],
                )
            # Subsequent compiles: success
            return CompileResult(success=True)

        agent = GateBDeepAgent(
            config={"standard_max_iterations": 3, "stub_budget": 100},
            llm_client=MockLLMClient(),
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_compile_fn,
            tier=ComplexityTier.STANDARD,
        )
        source = "import java.util.List;\npublic class Service {\n    public void process() {\n        BigDecimal amount = BigDecimal.ZERO;\n    }\n}"
        agent.run(source)
        assert llm_call_count["n"] == 0, f"Expected 0 LLM calls, got {llm_call_count['n']}"


class TestGateBStubBudgetEnforcement:
    """Test stub_budget enforcement: stop_ship=True when stubs >= budget."""

    def test_stub_budget_1_triggers_stop_ship(self):
        """With stub_budget=1, a single stubbed method sets stop_ship=True."""
        def _fail(*args, **kwargs):
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=10,
                        error_type="error",
                        message="missing return statement",
                        context_line="    public void processAccount() {",
                    )
                ],
            )

        agent = GateBDeepAgent(
            config={"standard_max_iterations": 3, "stub_budget": 1},
            llm_client=None,
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_fail,
            tier=ComplexityTier.STANDARD,
        )
        source = "public class Service {\n    public void processAccount() {\n        return;\n    }\n}"
        result = agent.run(source)
        assert result.stop_ship is True
        assert len(result.stubbed_methods) >= 1

    def test_stub_budget_high_no_stop_ship(self):
        """With a high stub_budget, stop_ship stays False even with stubs."""
        def _fail(*args, **kwargs):
            return CompileResult(
                success=False,
                errors=[
                    CompileError(
                        file_path="Service.java",
                        line_number=10,
                        error_type="error",
                        message="missing return statement",
                        context_line="    public void processAccount() {",
                    )
                ],
            )

        agent = GateBDeepAgent(
            config={"standard_max_iterations": 3, "stub_budget": 100},
            llm_client=None,
            enhanced_registry=None,
            blueprint={
                "entities": [{"class_name": "AccountEntity"}],
                "context_class": "ProgramContext",
            },
            ir_data={"procedure_division": {"paragraphs": []}},
            classpath="",
            compile_fn=_fail,
            tier=ComplexityTier.STANDARD,
        )
        source = "public class Service {\n    public void processAccount() {\n        return;\n    }\n}"
        result = agent.run(source)
        assert result.stop_ship is False
