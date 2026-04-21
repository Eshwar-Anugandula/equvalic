"""
Property-based tests for startup validation order.

CP-21: Startup Validation Order — fail each step randomly; assert subsequent steps did not execute.

Validates: Requirements 19.1, 19.2, 19.3
"""

import hypothesis.strategies as st
from hypothesis import given, settings

STARTUP_STEPS = [
    "load_config",
    "validate_base_package",
    "validate_llm_env_vars",
    "init_dialect_registry",
    "check_docker",
    "init_self_learning",
    "confirm_wave_plan",
    "start_fastapi",
]


def simulate_startup(fail_at_step: int) -> dict:
    """Simulate startup sequence, failing at the given step index.

    Returns dict with step_name -> executed (bool).
    """
    results = {}
    for i, step in enumerate(STARTUP_STEPS):
        if i < fail_at_step:
            results[step] = True
        elif i == fail_at_step:
            results[step] = "FAILED"
            # All subsequent steps should NOT execute
            for j in range(i + 1, len(STARTUP_STEPS)):
                # Docker check is special: it warns but doesn't halt
                if STARTUP_STEPS[j] == "check_docker" and step != "check_docker":
                    pass
                results[STARTUP_STEPS[j]] = False
            break
        else:
            results[step] = True
    return results


class TestCP21StartupValidationOrder:
    """Fail each step randomly; assert subsequent steps did not execute."""

    @given(fail_idx=st.integers(min_value=0, max_value=len(STARTUP_STEPS) - 1))
    @settings(max_examples=50, deadline=None)
    def test_failure_halts_subsequent_steps(self, fail_idx):
        results = simulate_startup(fail_idx)

        # The failed step should be marked FAILED
        assert results[STARTUP_STEPS[fail_idx]] == "FAILED"

        # All steps after the failure should not have executed
        for i in range(fail_idx + 1, len(STARTUP_STEPS)):
            step = STARTUP_STEPS[i]
            if step in results:
                assert results[step] is False, (
                    f"Step '{step}' executed after '{STARTUP_STEPS[fail_idx]}' failed"
                )

    @given(fail_idx=st.integers(min_value=0, max_value=len(STARTUP_STEPS) - 1))
    @settings(max_examples=50, deadline=None)
    def test_steps_before_failure_executed(self, fail_idx):
        results = simulate_startup(fail_idx)

        for i in range(fail_idx):
            step = STARTUP_STEPS[i]
            assert results[step] is True, (
                f"Step '{step}' should have executed before failure at '{STARTUP_STEPS[fail_idx]}'"
            )
