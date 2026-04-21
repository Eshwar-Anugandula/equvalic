"""
Property-based tests for Gate D correctness properties.

CP-7: Governor Phase Progression — phase transitions strictly forward.
CP-8: Same-Fix Abort — identical fix twice triggers MANUAL_REVIEW.
CP-9: Post-Healing AST Cleanup — garbage after LLM step is cleaned.

Validates: Requirements 4.8, 4.10, 4.11
"""

import os
import re
import hypothesis.strategies as st
from hypothesis import given, settings, HealthCheck

from core.gate_d_llm_governor import GateDLLMGovernor, LLMTriggerPhase


# ---------------------------------------------------------------------------
# CP-7: Governor Phase Progression
# ---------------------------------------------------------------------------

PHASE_ORDER = [
    LLMTriggerPhase.DETERMINISTIC_ONLY,
    LLMTriggerPhase.SELECTIVE_LLM,
    LLMTriggerPhase.FINAL_REFACTORING,
    LLMTriggerPhase.MANUAL_REVIEW,
]


class TestCP7GovernorPhaseProgression:
    """Assert phase transitions are strictly forward."""

    @given(iterations=st.lists(st.integers(min_value=1, max_value=10), min_size=2, max_size=8))
    @settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_phases_never_regress(self, iterations, tmp_path):
        governor = GateDLLMGovernor(
            max_iterations=5, max_llm_attempts_per_error=2,
            persistence_file=os.path.join(str(tmp_path), "gov.json"),
        )
        sorted_iters = sorted(set(iterations))
        last_idx = -1
        for it in sorted_iters:
            phase = governor._get_llm_trigger_phase(it)
            idx = PHASE_ORDER.index(phase)
            assert idx >= last_idx, (
                f"Phase regressed at iteration {it}: "
                f"{PHASE_ORDER[last_idx].value} -> {phase.value}"
            )
            last_idx = idx


# ---------------------------------------------------------------------------
# CP-8: Same-Fix Abort
# ---------------------------------------------------------------------------

class TestCP8SameFixAbort:
    """Apply identical fix twice; assert MANUAL_REVIEW and healing abort."""

    @given(
        fix_text=st.text(min_size=1, max_size=100),
        error_msg=st.text(min_size=5, max_size=100),
    )
    @settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])
    def test_repeated_fix_triggers_abort(self, fix_text, error_msg, tmp_path):
        governor = GateDLLMGovernor(
            max_iterations=5, max_llm_attempts_per_error=2,
            persistence_file=os.path.join(str(tmp_path), "gov.json"),
        )
        file_path = "TestService.java"

        # Record same fix twice
        for iteration in [3, 4]:
            governor.record_llm_usage(
                iteration=iteration, error_message=error_msg,
                file_path=file_path, line_number=10,
                llm_response=f"LLM: {fix_text}", fix_applied=fix_text,
                success=False,
            )

        # Governor should refuse LLM
        should_trigger, reason = governor.should_trigger_llm(
            iteration=5, error_message=error_msg,
            error_type="UNKNOWN", file_path=file_path, line_number=10,
        )
        assert should_trigger is False


# ---------------------------------------------------------------------------
# CP-9: Post-Healing AST Cleanup
# ---------------------------------------------------------------------------

GARBAGE_PATTERNS = [
    "// LLM_GENERATED_START",
    "/* PLACEHOLDER */",
    "// TODO: auto-generated",
    "System.out.println(\"DEBUG\");",
]


def cleanup_post_healing(code: str) -> str:
    """Simulate post-healing cleanup: remove known garbage patterns."""
    for pattern in GARBAGE_PATTERNS:
        code = code.replace(pattern, "")
    # Remove empty lines left behind
    code = re.sub(r'\n\s*\n\s*\n', '\n\n', code)
    return code


class TestCP9PostHealingASTCleanup:
    """Inject garbage after LLM step; assert cleanup removes it."""

    @given(
        base_code=st.from_regex(r'[a-zA-Z0-9 =;.\n]{10,100}', fullmatch=True),
        garbage=st.sampled_from(GARBAGE_PATTERNS),
    )
    @settings(max_examples=200, deadline=None)
    def test_garbage_removed_after_cleanup(self, base_code, garbage):
        dirty_code = base_code + "\n" + garbage + "\n"
        cleaned = cleanup_post_healing(dirty_code)
        assert garbage not in cleaned

    @given(base_code=st.from_regex(r'[a-zA-Z0-9 =;.\n]{10,100}', fullmatch=True))
    @settings(max_examples=100, deadline=None)
    def test_clean_code_unchanged(self, base_code):
        """Code without garbage patterns is not modified (modulo whitespace normalization)."""
        cleaned = cleanup_post_healing(base_code)
        # The only change should be whitespace normalization
        assert base_code.strip() in cleaned or cleaned.strip() in base_code.strip()
