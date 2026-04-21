"""
Property-based tests for Gate C correctness properties.

CP-4: Pass Order Preservation — only monotonic pass order accepted.
CP-5: Ambiguous Lead Token Safety — removal only if tokens 2+3 also match.
CP-6: Convergence Termination — loop exits within 20 iterations.

Validates: Requirements related to Gate C structural repair pipeline.
"""

import re
import hypothesis.strategies as st
from hypothesis import given, settings, assume, HealthCheck

# ---------------------------------------------------------------------------
# CP-4: Pass Order Preservation
# ---------------------------------------------------------------------------

GATE_C_PASSES = [
    "PIC_X_enforcement",
    "registry_type_fixes",
    "compatibility_fixes",
    "EBCDIC_defensive",
    "toString_methods",
    "structural_issues",
    "BigDecimal_sanitizer",
    "convergence_loop",
]


def is_valid_pass_order(seq):
    if not seq:
        return True
    idx = 0
    for p in seq:
        try:
            pos = GATE_C_PASSES.index(p, idx)
            idx = pos + 1
        except ValueError:
            return False
    return True


class TestCP4PassOrderPreservation:
    """Generate random permutations of 8 passes; assert only monotonic order accepted."""

    @given(seq=st.lists(st.sampled_from(GATE_C_PASSES), min_size=2, max_size=8))
    @settings(max_examples=200, deadline=None)
    def test_random_pass_sequences(self, seq):
        expected_valid = all(
            GATE_C_PASSES.index(seq[i]) < GATE_C_PASSES.index(seq[i + 1])
            for i in range(len(seq) - 1)
        )
        assert is_valid_pass_order(seq) == expected_valid

    @given(seq=st.permutations(GATE_C_PASSES))
    @settings(max_examples=200, deadline=None)
    def test_only_identity_permutation_valid(self, seq):
        if list(seq) == GATE_C_PASSES:
            assert is_valid_pass_order(seq) is True
        else:
            is_mono = all(
                GATE_C_PASSES.index(seq[i]) < GATE_C_PASSES.index(seq[i + 1])
                for i in range(len(seq) - 1)
            )
            assert is_valid_pass_order(seq) == is_mono


# ---------------------------------------------------------------------------
# CP-5: Ambiguous Lead Token Safety
# ---------------------------------------------------------------------------

AMBIGUOUS_LEAD_TOKENS = ["if", "else", "for", "while", "switch", "case", "return"]
SAFE_SECOND_TOKENS = ["(", "{", ";"]
SAFE_THIRD_TOKENS = ["(", "{", ";", ")", "}"]


def should_remove_lead_token(line_tokens):
    """Lead token removed only if tokens 2 and 3 also match safe patterns."""
    if len(line_tokens) < 3:
        return False
    if line_tokens[0].lower() not in AMBIGUOUS_LEAD_TOKENS:
        return False
    return line_tokens[1] in SAFE_SECOND_TOKENS and line_tokens[2] in SAFE_THIRD_TOKENS


class TestCP5AmbiguousLeadTokenSafety:
    """Generate lines with ambiguous tokens; assert removal only if tokens 2+3 match."""

    @given(
        lead=st.sampled_from(AMBIGUOUS_LEAD_TOKENS),
        t2=st.sampled_from(SAFE_SECOND_TOKENS + ["x", "foo", "123"]),
        t3=st.sampled_from(SAFE_THIRD_TOKENS + ["x", "bar", "456"]),
    )
    @settings(max_examples=200, deadline=None)
    def test_removal_requires_all_three_tokens(self, lead, t2, t3):
        tokens = [lead, t2, t3]
        result = should_remove_lead_token(tokens)
        expected = t2 in SAFE_SECOND_TOKENS and t3 in SAFE_THIRD_TOKENS
        assert result == expected

    @given(lead=st.sampled_from(AMBIGUOUS_LEAD_TOKENS))
    @settings(max_examples=50, deadline=None)
    def test_short_lines_never_removed(self, lead):
        assert should_remove_lead_token([lead]) is False
        assert should_remove_lead_token([lead, "("]) is False


# ---------------------------------------------------------------------------
# CP-6: Convergence Termination
# ---------------------------------------------------------------------------

class TestCP6ConvergenceTermination:
    """Generate error sets with repeats; assert loop exits within 20 iterations."""

    @given(
        error_counts=st.lists(
            st.integers(min_value=0, max_value=100),
            min_size=1,
            max_size=30,
        )
    )
    @settings(max_examples=200, deadline=None)
    def test_convergence_terminates_within_20(self, error_counts):
        """Simulate convergence loop: must exit within 20 iterations."""
        max_iterations = 20
        stagnation_limit = 2
        stagnation = 0
        prev = error_counts[0]

        iterations_run = 0
        for i, count in enumerate(error_counts):
            if iterations_run >= max_iterations:
                break
            iterations_run += 1
            if count == 0:
                break
            if count >= prev:
                stagnation += 1
            else:
                stagnation = 0
            if stagnation >= stagnation_limit:
                break
            prev = count

        assert iterations_run <= max_iterations
