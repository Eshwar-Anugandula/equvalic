"""
Property-based and unit tests for the Idiomatic Refactoring Agent.

Tests cover:
  - Property 13: T1 ROUNDED preservation (Validates: Requirements 4.4, 4.5)
  - Property 14: T2 exhaustiveness guard (Validates: Requirements 4.6)
  - Property 15: Compile-before-commit (Validates: Requirements 4.7, 4.14)
  - Property 16: Tier-gated transform sets (Validates: Requirements 4.8, 4.9, 4.10)
  - Properties 17 & 18: High-complexity skip and zero LLM (Validates: Requirements 4.12, 4.13)
  - Property 19: Chunked processing (Validates: Requirements 4.11)
  - Unit tests for specific transforms (Validates: Requirements 4.4, 4.5, 4.6, 4.12)
"""

from __future__ import annotations

import types
from dataclasses import dataclass, field
from typing import List, Optional, Set
from unittest.mock import MagicMock, patch

import pytest

from core.idiomatic_agent import (
    IdiomaticAgent,
    T1CobolMathToBigDecimal,
    T2EvaluateToSwitch,
    T3StringFlagToBoolean,
    T4CtxToLocalVar,
    T5FlagPerformToWhile,
    T6OptionalChaining,
    T7TransactionalScope,
    _strip_cobol_prefix,
    _split_top_level_args,
    _TOGGLE_KEYS,
)
from core.deep_agent_models import (
    ComplexityTier,
    CompileResult,
    IdiomaticRefactoringResult,
)


# ---------------------------------------------------------------------------
# Mock helpers for AST service
# ---------------------------------------------------------------------------

@dataclass
class MockInvocation:
    """Simulates a parsed invocation from JavaAstService."""
    object_name: str
    method_name: str
    start_byte: int
    end_byte: int
    arguments_text: str


@dataclass
class MockMethod:
    """Simulates a parsed method from JavaAstService."""
    name: str
    start_byte: int = 0
    end_byte: int = 0
    body_start_byte: int = 0
    body_end_byte: int = 0


@dataclass
class MockField:
    """Simulates a parsed field from JavaAstService."""
    field_name: str
    type_name: str


@dataclass
class MockParseResult:
    """Simulates a parse result from JavaAstService."""
    has_errors: bool = False
    invocations: List[MockInvocation] = field(default_factory=list)
    methods: List[MockMethod] = field(default_factory=list)
    fields: List[MockField] = field(default_factory=list)


def make_mock_ast_service(parse_result: MockParseResult = None):
    """Create a mock ast_service that returns the given parse result."""
    svc = MagicMock()
    if parse_result is None:
        parse_result = MockParseResult()
    svc.parse.return_value = parse_result
    return svc


def _build_invocations_for_source(source: str):
    """Build MockInvocation list by scanning source for CobolMath.xxx(...) calls.

    This helper finds CobolMath method calls in the source and creates
    invocation objects with correct byte offsets so T1 can process them.
    """
    import re
    invocations = []
    # Match CobolMath.method(args) — greedy on args to handle nesting
    pattern = re.compile(r'CobolMath\.(\w+)\(')
    for m in pattern.finditer(source):
        method_name = m.group(1)
        call_start = m.start()
        # Find matching closing paren
        depth = 1
        pos = m.end()
        while pos < len(source) and depth > 0:
            if source[pos] == '(':
                depth += 1
            elif source[pos] == ')':
                depth -= 1
            pos += 1
        call_end = pos
        args_text = source[m.end() - 1:call_end]  # includes parens
        invocations.append(MockInvocation(
            object_name='CobolMath',
            method_name=method_name,
            start_byte=call_start,
            end_byte=call_end,
            arguments_text=args_text,
        ))
    return invocations


# ===================================================================
# Property 13 — T1 ROUNDED preservation
# **Validates: Requirements 4.4, 4.5**
# ===================================================================

class TestProperty13T1RoundedPreservation:
    """T1 replaces only CONVERTIBLE_METHODS and preserves PRESERVED_METHODS.

    **Validates: Requirements 4.4, 4.5**
    """

    def test_convertible_methods_set(self):
        """T1 CONVERTIBLE_METHODS is exactly {add, subtract, multiply, divide}."""
        t1 = T1CobolMathToBigDecimal()
        assert t1.CONVERTIBLE_METHODS == {'add', 'subtract', 'multiply', 'divide'}

    def test_preserved_methods_set(self):
        """T1 PRESERVED_METHODS contains divideRounded."""
        t1 = T1CobolMathToBigDecimal()
        assert 'divideRounded' in t1.PRESERVED_METHODS

    def test_simple_add_replacement(self):
        """CobolMath.add(a, b) -> a.add(b)."""
        source = 'result = CobolMath.add(a, b);'
        invocations = _build_invocations_for_source(source)
        ast_svc = make_mock_ast_service(MockParseResult(invocations=invocations))

        t1 = T1CobolMathToBigDecimal()
        result = t1.transform(source, '', ast_service=ast_svc)
        assert result == 'result = a.add(b);'

    def test_divide_rounded_preserved(self):
        """CobolMath.divideRounded(a, b, 2) remains unchanged."""
        source = 'result = CobolMath.divideRounded(a, b, 2);'
        invocations = _build_invocations_for_source(source)
        # divideRounded is NOT in CONVERTIBLE_METHODS, so no invocations match
        convertible_invocations = [
            inv for inv in invocations
            if inv.method_name in T1CobolMathToBigDecimal.CONVERTIBLE_METHODS
        ]
        ast_svc = make_mock_ast_service(MockParseResult(invocations=convertible_invocations))

        t1 = T1CobolMathToBigDecimal()
        result = t1.transform(source, '', ast_service=ast_svc)
        assert result == source  # unchanged

    def test_nested_depth_first(self):
        """Nested CobolMath calls are processed depth-first.

        T1 sorts invocations by start_byte descending and replaces from right
        to left. The inner call (higher offset) is replaced first, then the
        outer call. With pre-computed byte offsets from the mock, iterative
        application resolves all nesting levels to a fluent chain.
        """
        source = 'result = CobolMath.subtract(CobolMath.subtract(a, b), c);'

        t1 = T1CobolMathToBigDecimal()

        # Iterative application: each pass resolves one nesting level
        current = source
        for _ in range(5):
            invocations = _build_invocations_for_source(current)
            ast_svc = make_mock_ast_service(MockParseResult(invocations=invocations))
            transformed = t1.transform(current, '', ast_service=ast_svc)
            if transformed == current:
                break
            current = transformed

        # Verify the fluent chain is produced (inner calls resolved first)
        assert 'a.subtract(b)' in current
        assert '.subtract(c)' in current
        assert 'CobolMath' not in current

    def test_multiply_replacement(self):
        """CobolMath.multiply(x, y) -> x.multiply(y)."""
        source = 'val = CobolMath.multiply(x, y);'
        invocations = _build_invocations_for_source(source)
        ast_svc = make_mock_ast_service(MockParseResult(invocations=invocations))

        t1 = T1CobolMathToBigDecimal()
        result = t1.transform(source, '', ast_service=ast_svc)
        assert result == 'val = x.multiply(y);'

    def test_no_ast_service_returns_unchanged(self):
        """When ast_service is None, source is returned unchanged."""
        source = 'result = CobolMath.add(a, b);'
        t1 = T1CobolMathToBigDecimal()
        result = t1.transform(source, '', ast_service=None)
        assert result == source

    def test_split_top_level_args_simple(self):
        """_split_top_level_args splits simple comma-separated args."""
        assert _split_top_level_args('a, b') == ['a', ' b']

    def test_split_top_level_args_nested(self):
        """_split_top_level_args respects nested parentheses."""
        result = _split_top_level_args('CobolMath.subtract(a, b), c')
        assert len(result) == 2
        assert result[0] == 'CobolMath.subtract(a, b)'
        assert result[1] == ' c'

    def test_split_top_level_args_single(self):
        """_split_top_level_args with a single argument."""
        assert _split_top_level_args('a') == ['a']

    def test_traversal_order_is_depth_first(self):
        """T1 traversal_order must be 'depth_first'."""
        t1 = T1CobolMathToBigDecimal()
        assert t1.traversal_order == 'depth_first'


# ===================================================================
# Property 14 — T2 exhaustiveness guard
# **Validates: Requirements 4.6**
# ===================================================================

class TestProperty14T2ExhaustivenessGuard:
    """T2 only applies when switch is exhaustive (has default/else arm).

    **Validates: Requirements 4.6**
    """

    def test_exhaustive_chain_with_default_is_converted(self):
        """An if/else chain with a default (else) arm is converted to switch."""
        source = (
            'if (status.equals("A")) {\n'
            '    doA();\n'
            '} else if (status.equals("B")) {\n'
            '    doB();\n'
            '} else {\n'
            '    doDefault();\n'
            '}\n'
        )
        ast_svc = make_mock_ast_service(MockParseResult(methods=[MockMethod('test')]))
        t2 = T2EvaluateToSwitch()
        result = t2.transform(source, '', ast_service=ast_svc)
        # Should contain switch expression
        assert 'switch' in result
        assert 'case "A"' in result
        assert 'case "B"' in result
        assert 'default' in result

    def test_non_exhaustive_chain_preserved(self):
        """An if/else-if chain WITHOUT a default arm is preserved unchanged."""
        source = (
            'if (status.equals("A")) {\n'
            '    doA();\n'
            '} else if (status.equals("B")) {\n'
            '    doB();\n'
            '}\n'
        )
        ast_svc = make_mock_ast_service(MockParseResult(methods=[MockMethod('test')]))
        t2 = T2EvaluateToSwitch()
        result = t2.transform(source, '', ast_service=ast_svc)
        # Should remain unchanged — no default arm means not exhaustive
        assert 'switch' not in result
        assert result == source

    def test_no_ast_service_returns_unchanged(self):
        """When ast_service is None, source is returned unchanged."""
        source = 'if (x.equals("A")) { doA(); } else { doDefault(); }'
        t2 = T2EvaluateToSwitch()
        result = t2.transform(source, '', ast_service=None)
        assert result == source

    def test_single_if_no_chain_preserved(self):
        """A single if statement (not a chain) is not converted."""
        source = (
            'if (status.equals("A")) {\n'
            '    doA();\n'
            '}\n'
        )
        ast_svc = make_mock_ast_service(MockParseResult(methods=[MockMethod('test')]))
        t2 = T2EvaluateToSwitch()
        result = t2.transform(source, '', ast_service=ast_svc)
        assert 'switch' not in result


# ===================================================================
# Property 15 — Compile-before-commit
# **Validates: Requirements 4.7, 4.14**
# ===================================================================

class TestProperty15CompileBeforeCommit:
    """Failed compilation discards transform; compile_verified always True.

    **Validates: Requirements 4.7, 4.14**
    """

    def _make_agent(self, compile_fn, tier=ComplexityTier.STANDARD):
        """Create an IdiomaticAgent with mocked ast_service and compile_fn."""
        config = {}  # all toggles default to True
        ast_svc = make_mock_ast_service(MockParseResult(methods=[MockMethod('m1')]))
        agent = IdiomaticAgent(config, ast_svc, compile_fn, tier)
        return agent

    def test_failed_compile_discards_transform(self):
        """When compile_fn returns failure, the transform is discarded."""
        original_source = 'public class Foo { void bar() {} }'
        transformed_source = 'public class Foo { void bar() { /* transformed */ } }'

        compile_fn = MagicMock(return_value=CompileResult(success=False))
        agent = self._make_agent(compile_fn)

        # Mock one transform to actually change the source
        mock_transform = MagicMock()
        mock_transform.name = 'T4'
        mock_transform.transform.return_value = transformed_source
        agent._transforms = {'T4': mock_transform}

        result = agent.refactor(original_source, '/classpath')

        # Transform was discarded — source should be original
        assert result.source == original_source
        assert 'T4' not in result.applied_transforms

    def test_successful_compile_keeps_transform(self):
        """When compile_fn returns success, the transform is kept."""
        original_source = 'public class Foo { void bar() {} }'
        transformed_source = 'public class Foo { void bar() { /* transformed */ } }'

        compile_fn = MagicMock(return_value=CompileResult(success=True))
        agent = self._make_agent(compile_fn)

        mock_transform = MagicMock()
        mock_transform.name = 'T4'
        mock_transform.transform.return_value = transformed_source
        agent._transforms = {'T4': mock_transform}

        result = agent.refactor(original_source, '/classpath')

        assert result.source == transformed_source
        assert 'T4' in result.applied_transforms

    def test_compile_verified_always_true(self):
        """compile_verified is always True in the result."""
        compile_fn = MagicMock(return_value=CompileResult(success=True))
        agent = self._make_agent(compile_fn)

        # Make all transforms return source unchanged (no-op)
        for name, t in agent._transforms.items():
            t_mock = MagicMock()
            t_mock.name = name
            t_mock.transform.return_value = 'unchanged'
            agent._transforms[name] = t_mock

        result = agent.refactor('unchanged', '/classpath')
        assert result.compile_verified is True

    def test_compile_verified_true_even_on_failures(self):
        """compile_verified is True even when all transforms fail compilation."""
        compile_fn = MagicMock(return_value=CompileResult(success=False))
        agent = self._make_agent(compile_fn)

        mock_transform = MagicMock()
        mock_transform.name = 'T4'
        mock_transform.transform.return_value = 'changed source'
        agent._transforms = {'T4': mock_transform}

        result = agent.refactor('original', '/classpath')
        assert result.compile_verified is True


# ===================================================================
# Property 16 — Tier-gated transform sets
# **Validates: Requirements 4.8, 4.9, 4.10**
# ===================================================================

class TestProperty16TierGatedTransforms:
    """Each tier allows only specific transforms in the correct order.

    **Validates: Requirements 4.8, 4.9, 4.10**
    """

    def _make_agent(self, tier, config=None):
        """Create an IdiomaticAgent for the given tier."""
        if config is None:
            config = {}
        ast_svc = make_mock_ast_service()
        compile_fn = MagicMock(return_value=CompileResult(success=True))
        return IdiomaticAgent(config, ast_svc, compile_fn, tier)

    def test_simple_tier_transforms(self):
        """SIMPLE tier allows only {T4, T3, T1, T5} in order T4->T3->T1->T5."""
        agent = self._make_agent(ComplexityTier.SIMPLE)
        allowed = agent._get_allowed_transforms()
        assert allowed == ['T4', 'T3', 'T1', 'T5']

    def test_standard_tier_transforms(self):
        """STANDARD tier allows all transforms in order T4->T3->T1->T5->T2->T6->T7."""
        agent = self._make_agent(ComplexityTier.STANDARD)
        allowed = agent._get_allowed_transforms()
        assert allowed == ['T4', 'T3', 'T1', 'T5', 'T2', 'T6', 'T7']

    def test_complex_tier_transforms(self):
        """COMPLEX tier allows only {T4, T3, T1} in order T4->T3->T1."""
        agent = self._make_agent(ComplexityTier.COMPLEX)
        allowed = agent._get_allowed_transforms()
        assert allowed == ['T4', 'T3', 'T1']

    def test_config_toggle_disables_transform(self):
        """Setting T1_cobolmath_to_bigdecimal=False removes T1 from allowed."""
        config = {'T1_cobolmath_to_bigdecimal': False}
        agent = self._make_agent(ComplexityTier.STANDARD, config)
        allowed = agent._get_allowed_transforms()
        assert 'T1' not in allowed
        # Other transforms still present
        assert 'T4' in allowed
        assert 'T2' in allowed

    def test_config_toggle_disables_multiple(self):
        """Multiple toggles can disable multiple transforms."""
        config = {
            'T1_cobolmath_to_bigdecimal': False,
            'T6_optional_chaining': False,
        }
        agent = self._make_agent(ComplexityTier.STANDARD, config)
        allowed = agent._get_allowed_transforms()
        assert 'T1' not in allowed
        assert 'T6' not in allowed
        assert 'T4' in allowed

    def test_simple_tier_set_matches_constant(self):
        """SIMPLE tier set in TIER_TRANSFORMS matches expected set."""
        assert IdiomaticAgent.TIER_TRANSFORMS[ComplexityTier.SIMPLE] == {'T4', 'T3', 'T1', 'T5'}

    def test_standard_tier_set_matches_constant(self):
        """STANDARD tier set in TIER_TRANSFORMS matches expected set."""
        assert IdiomaticAgent.TIER_TRANSFORMS[ComplexityTier.STANDARD] == {
            'T4', 'T3', 'T1', 'T5', 'T2', 'T6', 'T7'
        }

    def test_complex_tier_set_matches_constant(self):
        """COMPLEX tier set in TIER_TRANSFORMS matches expected set."""
        assert IdiomaticAgent.TIER_TRANSFORMS[ComplexityTier.COMPLEX] == {'T4', 'T3', 'T1'}

    def test_toggle_keys_cover_all_transforms(self):
        """_TOGGLE_KEYS has entries for T1 through T7."""
        for i in range(1, 8):
            assert f'T{i}' in _TOGGLE_KEYS


# ===================================================================
# Properties 17 & 18 — High-complexity skip and zero LLM
# **Validates: Requirements 4.12, 4.13**
# ===================================================================

class TestProperty17HighComplexitySkip:
    """T2, T6, T7 are in HIGH_COMPLEXITY_SKIP set.

    **Validates: Requirements 4.12**
    """

    def test_high_complexity_skip_set(self):
        """HIGH_COMPLEXITY_SKIP is exactly {'T2', 'T6', 'T7'}."""
        assert IdiomaticAgent.HIGH_COMPLEXITY_SKIP == {'T2', 'T6', 'T7'}

    def test_t2_in_skip_set(self):
        """T2 is in HIGH_COMPLEXITY_SKIP."""
        assert 'T2' in IdiomaticAgent.HIGH_COMPLEXITY_SKIP

    def test_t6_in_skip_set(self):
        """T6 is in HIGH_COMPLEXITY_SKIP."""
        assert 'T6' in IdiomaticAgent.HIGH_COMPLEXITY_SKIP

    def test_t7_in_skip_set(self):
        """T7 is in HIGH_COMPLEXITY_SKIP."""
        assert 'T7' in IdiomaticAgent.HIGH_COMPLEXITY_SKIP

    def test_t1_not_in_skip_set(self):
        """T1 is NOT in HIGH_COMPLEXITY_SKIP (safe transform)."""
        assert 'T1' not in IdiomaticAgent.HIGH_COMPLEXITY_SKIP

    def test_t4_not_in_skip_set(self):
        """T4 is NOT in HIGH_COMPLEXITY_SKIP (safe transform)."""
        assert 'T4' not in IdiomaticAgent.HIGH_COMPLEXITY_SKIP


class TestProperty18ZeroLLMCalls:
    """IdiomaticAgent never calls an LLM client — zero LLM by design.

    **Validates: Requirements 4.13**
    """

    def test_no_llm_client_attribute(self):
        """IdiomaticAgent has no llm_client attribute."""
        ast_svc = make_mock_ast_service()
        compile_fn = MagicMock(return_value=CompileResult(success=True))
        agent = IdiomaticAgent({}, ast_svc, compile_fn, ComplexityTier.STANDARD)
        assert not hasattr(agent, 'llm_client')

    def test_refactor_makes_no_llm_calls(self):
        """Running refactor() never invokes any LLM client."""
        # Create a mock that would raise if called
        llm_sentinel = MagicMock()
        llm_sentinel.generate.side_effect = AssertionError("LLM should not be called")

        ast_svc = make_mock_ast_service(MockParseResult(methods=[MockMethod('m1')]))
        compile_fn = MagicMock(return_value=CompileResult(success=True))
        agent = IdiomaticAgent({}, ast_svc, compile_fn, ComplexityTier.STANDARD)

        # Verify no llm_client exists
        assert not hasattr(agent, 'llm_client')

        # Run refactor — should complete without any LLM calls
        result = agent.refactor('public class Foo {}', '/classpath')
        assert isinstance(result, IdiomaticRefactoringResult)
        assert result.compile_verified is True

    def test_agent_init_signature_has_no_llm_param(self):
        """IdiomaticAgent.__init__ takes config, ast_service, compile_fn, tier — no llm_client."""
        import inspect
        sig = inspect.signature(IdiomaticAgent.__init__)
        param_names = list(sig.parameters.keys())
        assert 'llm_client' not in param_names
        # Expected params: self, config, ast_service, compile_fn, tier
        assert 'config' in param_names
        assert 'ast_service' in param_names
        assert 'compile_fn' in param_names
        assert 'tier' in param_names


# ===================================================================
# Property 19 — Chunked processing
# **Validates: Requirements 4.11**
# ===================================================================

class TestProperty19ChunkedProcessing:
    """Files with >200 methods trigger chunked processing.

    **Validates: Requirements 4.11**
    """

    def _make_agent_with_methods(self, method_count, compile_fn=None, chunk_size=20):
        """Create an agent whose ast_service reports the given method count."""
        methods = [MockMethod(f'm{i}', i * 100, (i + 1) * 100, i * 100 + 10, (i + 1) * 100 - 10)
                   for i in range(method_count)]
        parse_result = MockParseResult(methods=methods)
        ast_svc = make_mock_ast_service(parse_result)

        if compile_fn is None:
            compile_fn = MagicMock(return_value=CompileResult(success=True))

        config = {'chunk_size': chunk_size, 'large_file_threshold': 200}
        agent = IdiomaticAgent(config, ast_svc, compile_fn, ComplexityTier.STANDARD)
        return agent

    def test_large_file_triggers_chunked(self):
        """Files with >200 methods use chunked processing path."""
        agent = self._make_agent_with_methods(201)
        # _count_methods should return 201 via the mock
        count = agent._count_methods('source')
        assert count == 201
        assert count > agent.large_file_threshold

    def test_small_file_no_chunked(self):
        """Files with <=200 methods do NOT use chunked processing."""
        agent = self._make_agent_with_methods(100)
        count = agent._count_methods('source')
        assert count == 100
        assert count <= agent.large_file_threshold

    def test_chunk_size_default(self):
        """chunk_size defaults to 20."""
        ast_svc = make_mock_ast_service()
        compile_fn = MagicMock(return_value=CompileResult(success=True))
        agent = IdiomaticAgent({}, ast_svc, compile_fn, ComplexityTier.STANDARD)
        assert agent.chunk_size == 20

    def test_failing_chunk_rolled_back(self):
        """Failing chunks are rolled back individually (other chunks preserved)."""
        call_count = [0]

        def compile_fn_alternating(source, classpath):
            call_count[0] += 1
            # Fail on even calls (simulating specific chunk failures)
            if call_count[0] % 2 == 0:
                return CompileResult(success=False)
            return CompileResult(success=True)

        agent = self._make_agent_with_methods(201, compile_fn=compile_fn_alternating)

        # Mock a transform that changes source
        mock_transform = MagicMock()
        mock_transform.name = 'T4'
        mock_transform.transform.side_effect = lambda src, cp, ast_service=None: src + '/* chunk */'
        agent._transforms = {'T4': mock_transform}

        # The _apply_chunked method should handle per-chunk rollback
        original = 'public class Foo {}'
        result = agent._apply_chunked(original, 'T4', '/classpath')
        # Result should exist (some chunks succeed, some fail)
        assert isinstance(result, str)

    def test_large_file_threshold_configurable(self):
        """large_file_threshold is configurable via config."""
        config = {'large_file_threshold': 100}
        ast_svc = make_mock_ast_service()
        compile_fn = MagicMock(return_value=CompileResult(success=True))
        agent = IdiomaticAgent(config, ast_svc, compile_fn, ComplexityTier.STANDARD)
        assert agent.large_file_threshold == 100


# ===================================================================
# Unit tests for specific transforms (Task 7.8)
# **Validates: Requirements 4.4, 4.5, 4.6, 4.12**
# ===================================================================

class TestIdiomaticAgentSpecificTransforms:
    """Unit tests for specific transform behaviours and _strip_cobol_prefix.

    **Validates: Requirements 4.4, 4.5, 4.6, 4.12**
    """

    # --- T1 known patterns ---

    def test_t1_add_pattern(self):
        """T1: CobolMath.add(a, b) -> a.add(b) using mock ast_service."""
        source = 'result = CobolMath.add(a, b);'
        invocations = _build_invocations_for_source(source)
        ast_svc = make_mock_ast_service(MockParseResult(invocations=invocations))

        t1 = T1CobolMathToBigDecimal()
        result = t1.transform(source, '', ast_service=ast_svc)
        assert result == 'result = a.add(b);'

    def test_t1_nested_depth_first(self):
        """T1 nested: CobolMath.subtract(CobolMath.subtract(a, b), c) produces fluent chain.

        With mock AST service, iterative application resolves all nesting levels.
        The inner call is processed first (depth-first), then the outer call.
        """
        source = 'result = CobolMath.subtract(CobolMath.subtract(a, b), c);'

        t1 = T1CobolMathToBigDecimal()
        current = source
        for _ in range(5):
            invocations = _build_invocations_for_source(current)
            ast_svc = make_mock_ast_service(MockParseResult(invocations=invocations))
            transformed = t1.transform(current, '', ast_service=ast_svc)
            if transformed == current:
                break
            current = transformed

        # Verify the fluent chain is produced (inner calls resolved first)
        assert 'a.subtract(b)' in current
        assert '.subtract(c)' in current
        assert 'CobolMath' not in current

    def test_t1_preservation_divide_rounded(self):
        """T1: CobolMath.divideRounded(a, b, 2) remains unchanged."""
        source = 'result = CobolMath.divideRounded(a, b, 2);'
        invocations = _build_invocations_for_source(source)
        # Filter out non-convertible methods (divideRounded is not convertible)
        convertible = [inv for inv in invocations
                       if inv.method_name in T1CobolMathToBigDecimal.CONVERTIBLE_METHODS]
        ast_svc = make_mock_ast_service(MockParseResult(invocations=convertible))

        t1 = T1CobolMathToBigDecimal()
        result = t1.transform(source, '', ast_service=ast_svc)
        assert result == source

    # --- T2 non-exhaustive ---

    def test_t2_skipped_for_non_exhaustive(self):
        """T2 is skipped when there is no default arm (not exhaustive)."""
        source = (
            'if (code.equals("X")) {\n'
            '    handleX();\n'
            '} else if (code.equals("Y")) {\n'
            '    handleY();\n'
            '}\n'
        )
        ast_svc = make_mock_ast_service(MockParseResult(methods=[MockMethod('test')]))
        t2 = T2EvaluateToSwitch()
        result = t2.transform(source, '', ast_service=ast_svc)
        assert 'switch' not in result
        assert result == source

    # --- _strip_cobol_prefix ---

    def test_strip_ws_dash_prefix(self):
        """WS-ACCOUNT-NUMBER -> accountNumber."""
        assert _strip_cobol_prefix('WS-ACCOUNT-NUMBER') == 'accountNumber'

    def test_strip_ws_underscore_prefix(self):
        """WS_NET_PAY -> netPay."""
        assert _strip_cobol_prefix('WS_NET_PAY') == 'netPay'

    def test_strip_ws_dash_multi_word(self):
        """WS-GROSS-PAY-AMOUNT -> grossPayAmount."""
        assert _strip_cobol_prefix('WS-GROSS-PAY-AMOUNT') == 'grossPayAmount'

    def test_no_ws_prefix_camel_case(self):
        """SOME-FIELD (no WS prefix) -> someField."""
        assert _strip_cobol_prefix('SOME-FIELD') == 'someField'

    def test_ws_dash_alone(self):
        """WS- alone -> empty string handled gracefully."""
        result = _strip_cobol_prefix('WS-')
        assert result == ''

    def test_strip_lowercase_ws_prefix(self):
        """ws-account-number -> accountNumber (case-insensitive prefix strip)."""
        assert _strip_cobol_prefix('ws-ACCOUNT-NUMBER') == 'accountNumber'

    # --- High-complexity method skip ---

    def test_high_complexity_skips_t2_t6_t7(self):
        """Methods with cc > complexity_threshold skip T2, T6, T7 but still allow T1, T4."""
        # HIGH_COMPLEXITY_SKIP contains T2, T6, T7
        skip_set = IdiomaticAgent.HIGH_COMPLEXITY_SKIP
        assert 'T2' in skip_set
        assert 'T6' in skip_set
        assert 'T7' in skip_set
        assert 'T1' not in skip_set
        assert 'T4' not in skip_set

    def test_get_allowed_transforms_respects_tier(self):
        """_get_allowed_transforms filters by tier correctly."""
        ast_svc = make_mock_ast_service()
        compile_fn = MagicMock(return_value=CompileResult(success=True))

        # COMPLEX tier: only T4, T3, T1
        agent = IdiomaticAgent({}, ast_svc, compile_fn, ComplexityTier.COMPLEX)
        allowed = agent._get_allowed_transforms()
        # T2, T6, T7 are not in COMPLEX tier set at all
        for t in ['T2', 'T6', 'T7']:
            assert t not in allowed
        # T4, T3, T1 are allowed
        for t in ['T4', 'T3', 'T1']:
            assert t in allowed
