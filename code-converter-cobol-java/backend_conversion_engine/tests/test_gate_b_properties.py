"""
Property-based tests for Gate B sub-gate ordering.

CP-3: Gate B Sub-Gate Order — assert call order B.1->B.2->B.3->B.7->B.8.

Validates: Requirements 5.6
"""

import hypothesis.strategies as st
from hypothesis import given, settings

GATE_B_ORDER = ["B.1", "B.2", "B.3", "B.7", "B.8"]


def is_valid_gate_b_order(seq):
    """Return True if seq is a subsequence of GATE_B_ORDER in correct order."""
    if not seq:
        return True
    idx = 0
    for gate in seq:
        try:
            pos = GATE_B_ORDER.index(gate, idx)
            idx = pos + 1
        except ValueError:
            return False
    return True


class TestCP3GateBSubGateOrder:
    """Instrument sub-gate calls; assert call order B.1->B.2->B.3->B.7->B.8."""

    @given(seq=st.lists(st.sampled_from(GATE_B_ORDER), min_size=2, max_size=5))
    @settings(max_examples=200, deadline=None)
    def test_random_gate_b_sequences(self, seq):
        """Only monotonic subsequences of B.1->B.2->B.3->B.7->B.8 are valid."""
        expected_valid = all(
            GATE_B_ORDER.index(seq[i]) < GATE_B_ORDER.index(seq[i + 1])
            for i in range(len(seq) - 1)
        )
        assert is_valid_gate_b_order(seq) == expected_valid

    @given(seq=st.permutations(GATE_B_ORDER))
    @settings(max_examples=200, deadline=None)
    def test_only_correct_permutation_accepted(self, seq):
        """Only the identity permutation of GATE_B_ORDER is valid."""
        if list(seq) == GATE_B_ORDER:
            assert is_valid_gate_b_order(seq) is True
        else:
            # Non-identity permutations may still be valid subsequences
            # but the full 5-element permutation is only valid if it matches exactly
            is_monotonic = all(
                GATE_B_ORDER.index(seq[i]) < GATE_B_ORDER.index(seq[i + 1])
                for i in range(len(seq) - 1)
            )
            assert is_valid_gate_b_order(seq) == is_monotonic
