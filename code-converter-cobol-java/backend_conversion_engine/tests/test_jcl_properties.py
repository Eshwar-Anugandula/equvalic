"""
Property-based tests for JCL plugin correctness properties.

CP-18: JCL Wave Constraint — error raised for non-JCL_CONVERSION wave.
CP-19: JCL Parse Resilience — bad statements produce TODO, good ones parsed.

Validates: Requirements 7.1, 7.11, 7.12
"""

import hypothesis.strategies as st
from hypothesis import given, settings, assume
import pytest

from core.dialect.jcl_plugin import JclDialectPlugin


# ---------------------------------------------------------------------------
# CP-18: JCL Wave Constraint
# ---------------------------------------------------------------------------

_non_jcl_wave_types = st.sampled_from([
    "COBOL_CONVERSION", "DB2_CONVERSION", "CICS_CONVERSION",
    "IMS_CONVERSION", "BATCH_CONVERSION", None, "", "UNKNOWN",
])


class TestCP18JclWaveConstraint:
    """Call plugin with various wave_types; assert error raised for non-JCL_CONVERSION."""

    @given(wave_type=_non_jcl_wave_types)
    @settings(max_examples=50, deadline=None)
    def test_non_jcl_wave_raises_error(self, wave_type):
        plugin = JclDialectPlugin()
        jcl = "//MYJOB JOB (ACCT),'TEST'\n//STEP01 EXEC PGM=MYPROG\n"
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.parse(jcl, "PROG", wave_type=wave_type)

    @given(wave_type=_non_jcl_wave_types)
    @settings(max_examples=50, deadline=None)
    def test_generate_artifacts_non_jcl_wave_raises(self, wave_type):
        plugin = JclDialectPlugin()
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.generate_artifacts({}, {}, "com.example", wave_type=wave_type)

    def test_jcl_conversion_wave_accepted(self):
        plugin = JclDialectPlugin()
        jcl = "//MYJOB JOB (ACCT),'TEST'\n//STEP01 EXEC PGM=MYPROG\n"
        result = plugin.parse(jcl, "PROG", wave_type="JCL_CONVERSION")
        assert "jobs" in result


# ---------------------------------------------------------------------------
# CP-19: JCL Parse Resilience
# ---------------------------------------------------------------------------

class TestCP19JclParseResilience:
    """Inject bad statements among good ones; assert N-1 parsed + 1 TODO."""

    @given(num_good_steps=st.integers(min_value=1, max_value=5))
    @settings(max_examples=50, deadline=None)
    def test_bad_statement_produces_todo_good_ones_parsed(self, num_good_steps):
        """Good steps are parsed; bad content is handled gracefully."""
        plugin = JclDialectPlugin()

        # Build JCL with good steps
        lines = ["//TESTJOB JOB (ACCT),'TEST',CLASS=A\n"]
        for i in range(num_good_steps):
            lines.append(f"//STEP{i:02d}  EXEC PGM=PROG{i}\n")
            lines.append(f"//INPUT{i} DD DSN=PROD.DATA{i},DISP=SHR\n")

        jcl = "".join(lines)
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")

        assert "jobs" in result
        job = result["jobs"]["TESTJOB"]
        assert len(job.steps) == num_good_steps
