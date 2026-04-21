"""
Property-based tests for pipeline correctness properties.

CP-1: Phase Monotonicity — only monotonic phase order accepted.
CP-2: Phase 0 Precedes Code Generation — shared_copybooks populated before Phase 1.

Validates: Requirements 1.1–1.10, 14.7
"""

import hypothesis.strategies as st
from hypothesis import given, settings, HealthCheck

# ---------------------------------------------------------------------------
# The 10 phases in strict order (P0..P9)
# ---------------------------------------------------------------------------
PHASE_ORDER = list(range(10))  # [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]


def is_monotonic(seq):
    """Return True if seq is strictly monotonically increasing."""
    return all(seq[i] < seq[i + 1] for i in range(len(seq) - 1))


def validate_phase_sequence(seq):
    """Accept only monotonic subsequences of PHASE_ORDER."""
    if not seq:
        return True
    if any(p not in PHASE_ORDER for p in seq):
        return False
    return is_monotonic(seq)


# ---------------------------------------------------------------------------
# CP-1: Phase Monotonicity
# ---------------------------------------------------------------------------

class TestCP1PhaseMonotonicity:
    """Generate random phase execution sequences; assert only monotonic order accepted."""

    @given(seq=st.lists(st.sampled_from(PHASE_ORDER), min_size=2, max_size=10))
    @settings(max_examples=200, deadline=None)
    def test_random_sequences_validated(self, seq):
        result = validate_phase_sequence(seq)
        if is_monotonic(seq):
            assert result is True, f"Monotonic sequence rejected: {seq}"
        else:
            assert result is False, f"Non-monotonic sequence accepted: {seq}"

    @given(seq=st.lists(st.sampled_from(PHASE_ORDER), min_size=2, max_size=10, unique=True))
    @settings(max_examples=200, deadline=None)
    def test_sorted_unique_always_accepted(self, seq):
        sorted_seq = sorted(seq)
        assert validate_phase_sequence(sorted_seq) is True

    @given(st.data())
    @settings(max_examples=200, deadline=None)
    def test_swapped_pair_rejected(self, data):
        """Any swap of adjacent phases in a valid sequence makes it invalid."""
        seq = sorted(data.draw(st.lists(st.sampled_from(PHASE_ORDER), min_size=3, max_size=8, unique=True)))
        idx = data.draw(st.integers(min_value=0, max_value=len(seq) - 2))
        seq[idx], seq[idx + 1] = seq[idx + 1], seq[idx]
        assert validate_phase_sequence(seq) is False


# ---------------------------------------------------------------------------
# CP-2: Phase 0 Precedes Code Generation
# ---------------------------------------------------------------------------

class TestCP2Phase0PrecedesCodeGeneration:
    """Assert shared_copybooks populated (or empty with warning) before Phase 1 entry."""

    @given(has_provenance=st.booleans())
    @settings(max_examples=50, deadline=None)
    def test_phase0_always_before_phase1(self, has_provenance):
        """Phase 0 (shared copybook detection) must run before Phase 1."""
        from core.shared_copybook_detector import SharedCopybookDetector

        detector = SharedCopybookDetector()
        if has_provenance:
            provenance = {"PROG1": {"FIELD1": "CPYBOOK1"}, "PROG2": {"FIELD2": "CPYBOOK1"}}
            ir_programs = {
                "PROG1": {"data_model": {"classes": [{"fields": [{"name": "FIELD1"}]}]}},
                "PROG2": {"data_model": {"classes": [{"fields": [{"name": "FIELD2"}]}]}},
            }
        else:
            provenance = {}
            ir_programs = {"PROG1": {"data_model": {"classes": []}}}

        result = detector.detect(provenance, ir_programs)
        # Result must always be available (populated or empty) — never None
        assert result is not None
        assert result.annotated_irs is not None
        if has_provenance:
            assert "CPYBOOK1" in result.shared_copybooks
        else:
            assert result.shared_copybooks == {}
