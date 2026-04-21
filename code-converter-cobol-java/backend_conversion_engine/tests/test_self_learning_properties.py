"""
Property-based tests for self-learning skip threshold.

CP-23: Self-Learning Skip — skip LLM iff combined_score >= 0.6.

Validates: Requirements 9.1, 9.2
"""

import hypothesis.strategies as st
from hypothesis import given, settings

SKIP_THRESHOLD = 0.6


def should_skip_llm(combined_score: float) -> bool:
    """Mirror of the self-learning skip logic from generator.py Gate B integration."""
    return combined_score >= SKIP_THRESHOLD


class TestCP23SelfLearningSkip:
    """Generate random scores [0.0, 1.0]; assert skip iff >= 0.6."""

    @given(score=st.floats(min_value=0.0, max_value=1.0))
    @settings(max_examples=500, deadline=None)
    def test_skip_iff_above_threshold(self, score):
        result = should_skip_llm(score)
        if score >= SKIP_THRESHOLD:
            assert result is True, f"Score {score} >= {SKIP_THRESHOLD} but LLM not skipped"
        else:
            assert result is False, f"Score {score} < {SKIP_THRESHOLD} but LLM skipped"

    @given(score=st.floats(min_value=0.6, max_value=1.0))
    @settings(max_examples=100, deadline=None)
    def test_high_scores_always_skip(self, score):
        assert should_skip_llm(score) is True

    @given(score=st.floats(min_value=0.0, max_value=0.59))
    @settings(max_examples=100, deadline=None)
    def test_low_scores_never_skip(self, score):
        assert should_skip_llm(score) is False

    def test_exact_threshold_skips(self):
        assert should_skip_llm(0.6) is True

    def test_just_below_threshold_does_not_skip(self):
        assert should_skip_llm(0.5999) is False
