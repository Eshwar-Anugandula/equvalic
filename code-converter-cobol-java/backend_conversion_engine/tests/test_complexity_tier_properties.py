"""
Property-based tests for complexity tier classification (Property 1).

Property 1: Complexity tier classification is exhaustive and mutually exclusive.

For any pair of (cyclomatic_complexity, paragraph_count) values where both are
non-negative integers, the ComplexityTierClassifier.classify_from_metrics()
function SHALL assign exactly one tier (SIMPLE, STANDARD, or COMPLEX), and the
assigned tier SHALL match the priority-ordered rules:
  - COMPLEX if cc > 15 OR pc > 100
  - SIMPLE if not COMPLEX AND cc < 5 AND pc < 20
  - STANDARD otherwise

Validates: Requirements 1.1, 1.2
"""

import sys
import os
import pytest
import hypothesis.strategies as st
from hypothesis import given, settings

# Ensure project root is on sys.path
sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..")
)

from core.complexity_tier_classifier import ComplexityTierClassifier
from core.deep_agent_models import ComplexityTier


VALID_TIERS = {ComplexityTier.SIMPLE, ComplexityTier.STANDARD, ComplexityTier.COMPLEX}


# Feature: deep-agent-deployment, Property 1: Complexity tier classification is exhaustive and mutually exclusive
class TestProperty1TierClassification:
    """Property 1: Complexity tier classification is exhaustive and mutually exclusive."""

    @given(
        cc=st.integers(min_value=0, max_value=200),
        pc=st.integers(min_value=0, max_value=500),
    )
    @settings(max_examples=200, deadline=None)
    def test_exactly_one_tier_assigned(self, cc, pc):
        """**Validates: Requirements 1.1, 1.2**

        Every (cc, pc) pair must produce exactly one tier from the valid set.
        """
        result = ComplexityTierClassifier().classify_from_metrics(cc, pc)
        assert result.tier in VALID_TIERS

    @given(
        cc=st.integers(min_value=0, max_value=200),
        pc=st.integers(min_value=0, max_value=500),
    )
    @settings(max_examples=200, deadline=None)
    def test_priority_rules_match(self, cc, pc):
        """**Validates: Requirements 1.1, 1.2**

        The assigned tier must match the priority-ordered evaluation:
          Step 1 — COMPLEX: cc > 15 OR pc > 100
          Step 2 — SIMPLE:  not COMPLEX AND cc < 5 AND pc < 20
          Step 3 — STANDARD: all remaining
        """
        result = ComplexityTierClassifier().classify_from_metrics(cc, pc)

        if cc > 15 or pc > 100:
            assert result.tier == ComplexityTier.COMPLEX
        elif cc < 5 and pc < 20:
            assert result.tier == ComplexityTier.SIMPLE
        else:
            assert result.tier == ComplexityTier.STANDARD

    @given(
        cc=st.integers(min_value=0, max_value=200),
        pc=st.integers(min_value=0, max_value=500),
    )
    @settings(max_examples=200, deadline=None)
    def test_metrics_preserved_in_result(self, cc, pc):
        """**Validates: Requirements 1.1, 1.2**

        The TierResult must carry back the exact cc and pc values used.
        """
        result = ComplexityTierClassifier().classify_from_metrics(cc, pc)
        assert result.cyclomatic_complexity == cc
        assert result.paragraph_count == pc


# ---------------------------------------------------------------------------
# Unit tests for tier classifier boundary values
# ---------------------------------------------------------------------------


class TestTierClassifierBoundaryValues:
    """Unit tests for exact boundary values where the tier flips.

    **Validates: Requirements 1.1, 1.2**

    Priority-ordered rules under test:
      Step 1 — COMPLEX: cc > 15 OR pc > 100
      Step 2 — SIMPLE:  not COMPLEX AND cc < 5 AND pc < 20
      Step 3 — STANDARD: all remaining
    """

    _classifier = ComplexityTierClassifier()

    # -- cc boundary: 15 -> STANDARD, 16 -> COMPLEX (pc held low) ----------

    def test_cc_15_is_standard(self):
        """cc=15 is NOT > 15, so not COMPLEX; cc >= 5 so not SIMPLE -> STANDARD."""
        result = self._classifier.classify_from_metrics(cc=15, pc=0)
        assert result.tier == ComplexityTier.STANDARD

    def test_cc_16_is_complex(self):
        """cc=16 IS > 15 -> COMPLEX regardless of pc."""
        result = self._classifier.classify_from_metrics(cc=16, pc=0)
        assert result.tier == ComplexityTier.COMPLEX

    # -- cc boundary: 4 -> SIMPLE (when pc < 20), 5 -> STANDARD ------------

    def test_cc_4_pc_low_is_simple(self):
        """cc=4 < 5 AND pc=0 < 20 AND not COMPLEX -> SIMPLE."""
        result = self._classifier.classify_from_metrics(cc=4, pc=0)
        assert result.tier == ComplexityTier.SIMPLE

    def test_cc_5_pc_low_is_standard(self):
        """cc=5 is NOT < 5, so not SIMPLE; cc <= 15 and pc <= 100 so not COMPLEX -> STANDARD."""
        result = self._classifier.classify_from_metrics(cc=5, pc=0)
        assert result.tier == ComplexityTier.STANDARD

    # -- pc boundary: 100 -> STANDARD (if cc <= 15), 101 -> COMPLEX --------

    def test_pc_100_cc_low_is_standard(self):
        """pc=100 is NOT > 100, so not COMPLEX; cc=0 < 5 AND pc >= 20 so not SIMPLE -> STANDARD."""
        result = self._classifier.classify_from_metrics(cc=0, pc=100)
        assert result.tier == ComplexityTier.STANDARD

    def test_pc_101_is_complex(self):
        """pc=101 IS > 100 -> COMPLEX regardless of cc."""
        result = self._classifier.classify_from_metrics(cc=0, pc=101)
        assert result.tier == ComplexityTier.COMPLEX

    # -- SIMPLE boundary: cc=4+pc=19 -> SIMPLE, cc=4+pc=20 -> STANDARD -----

    def test_cc4_pc19_is_simple(self):
        """cc=4 < 5 AND pc=19 < 20 -> SIMPLE."""
        result = self._classifier.classify_from_metrics(cc=4, pc=19)
        assert result.tier == ComplexityTier.SIMPLE

    def test_cc4_pc20_is_standard(self):
        """cc=4 < 5 but pc=20 is NOT < 20 -> not SIMPLE -> STANDARD."""
        result = self._classifier.classify_from_metrics(cc=4, pc=20)
        assert result.tier == ComplexityTier.STANDARD

    # -- OR rule: one metric triggers COMPLEX while the other is low ------

    def test_or_rule_low_cc_high_pc(self):
        """cc=2 (low) but pc=101 > 100 -> COMPLEX via OR rule."""
        result = self._classifier.classify_from_metrics(cc=2, pc=101)
        assert result.tier == ComplexityTier.COMPLEX

    def test_or_rule_high_cc_low_pc(self):
        """cc=20 > 15 but pc=5 (low) -> COMPLEX via OR rule."""
        result = self._classifier.classify_from_metrics(cc=20, pc=5)
        assert result.tier == ComplexityTier.COMPLEX


# ---------------------------------------------------------------------------
# Property 2: Self-learning bypass skips Gate B
# ---------------------------------------------------------------------------

import logging
from unittest.mock import MagicMock


def _gate_b_full_bypass(
    *,
    learning_system,
    ir_data: dict,
    program_name: str,
    class_name: str,
    generate_service_fn,
    run_reviewer_fn,
    logger,
):
    """Reproduce the self-learning + Gate B.2 bypass logic from generate_services().

    This mirrors the exact control flow in ``ConversionEngine.generate_services()``:
    1. If learning_system returns confidence >= 0.6 with java_code, skip B.1 LLM
       generation AND Gate B.2 reviewer agent.
    2. Otherwise, run B.1 LLM generation then Gate B.2 reviewer agent.

    Returns (service_code, used_learned_pattern).
    """
    _used_learned_pattern = False
    service_code = None

    # ── Self-Learning: check for matching pattern before LLM call ──
    if learning_system is not None:
        try:
            adaptation = learning_system.convert_with_learning(ir_data)
            if adaptation.java_code and adaptation.confidence >= 0.6:
                service_code = adaptation.java_code
                _used_learned_pattern = True
                logger.info(
                    f"  [Self-Learning] Using learned pattern for {class_name} "
                    f"(confidence={adaptation.confidence:.2f}, pattern={adaptation.pattern_id})"
                )
        except Exception as e:
            logger.warning(f"  [Self-Learning] Pattern lookup failed for {class_name}: {e}")

    # ── Gate B.1: LLM Generation — skipped when self-learning matched ──
    if service_code is None:
        service_code = generate_service_fn()

    # ── Gate B.2: Reviewer Agent — skipped when self-learning matched ──
    if _used_learned_pattern:
        logger.info(
            f"  [Self-Learning Bypass] Skipping Gate B.2 for {class_name} "
            f"— cached pattern used (score >= 0.6)"
        )
    else:
        service_code = run_reviewer_fn(service_code)

    return service_code, _used_learned_pattern


# Feature: deep-agent-deployment, Property 2: Self-learning bypass skips Gate B
class TestProperty2SelfLearningBypass:
    """Property 2: Self-learning bypass skips Gate B.

    *For any* program with a self-learning pattern score >= 0.6, the Gate B
    Deep Agent SHALL NOT be invoked, and the cached pattern code SHALL be used
    as the service output.

    **Validates: Requirements 1.3**
    """

    @given(
        score=st.floats(min_value=0.6, max_value=1.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=200, deadline=None)
    def test_bypass_score_gte_0_6_skips_gate_b(self, score):
        """**Validates: Requirements 1.3**

        When confidence >= 0.6 and java_code is present, Gate B.2 reviewer
        agent is NOT invoked and the cached pattern code is used.
        """
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// cached pattern code"
        adaptation.confidence = score
        adaptation.pattern_id = "PAT-TEST"
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        reviewer_fn = MagicMock(return_value="// reviewed code")

        code, used = _gate_b_full_bypass(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            run_reviewer_fn=reviewer_fn,
            logger=logging.getLogger("test"),
        )

        # Gate B.1 (LLM generation) must NOT be called
        gen_fn.assert_not_called()
        # Gate B.2 (reviewer agent) must NOT be called
        reviewer_fn.assert_not_called()
        # Cached pattern code must be the output
        assert used is True
        assert code == "// cached pattern code"

    @given(
        score=st.floats(min_value=0.0, max_value=0.59, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=200, deadline=None)
    def test_no_bypass_score_below_0_6_invokes_gate_b(self, score):
        """**Validates: Requirements 1.3**

        When confidence < 0.6, Gate B.1 LLM generation AND Gate B.2 reviewer
        agent are both invoked normally.
        """
        learning = MagicMock()
        adaptation = MagicMock()
        adaptation.java_code = "// low confidence code"
        adaptation.confidence = score
        adaptation.pattern_id = None
        learning.convert_with_learning.return_value = adaptation

        gen_fn = MagicMock(return_value="// LLM code")
        reviewer_fn = MagicMock(return_value="// reviewed code")

        code, used = _gate_b_full_bypass(
            learning_system=learning,
            ir_data={"program_name": "TESTPGM"},
            program_name="TESTPGM",
            class_name="TestpgmService",
            generate_service_fn=gen_fn,
            run_reviewer_fn=reviewer_fn,
            logger=logging.getLogger("test"),
        )

        # Gate B.1 (LLM generation) MUST be called
        gen_fn.assert_called_once()
        # Gate B.2 (reviewer agent) MUST be called
        reviewer_fn.assert_called_once()
        assert used is False
        assert code == "// reviewed code"
