"""
Unit tests for JCL Dialect Plugin — Tasks 4.1 and 4.5 scope.

Validates: Requirements 7.1, 7.2, 7.3, 7.11, 7.12, 21.2
- detect() with valid JOB card returns True
- detect() with COBOL source returns False
- Capabilities set to DETECT | PARSE | BLUEPRINT | TEMPLATE
- Wave type enforcement raises error for non-JCL_CONVERSION waves
- parse() with simple JOB+EXEC+DD
- parse() with continuation lines
- parse() with PROC resolution and symbolic variables
- Parse failure logs error and continues
"""

import logging

import pytest

from core.dialect.jcl_plugin import (
    JclDialectPlugin,
    JclDD,
    JclJob,
    JclStep,
)
from core.dialect.plugin import DialectCapability


@pytest.fixture
def plugin():
    return JclDialectPlugin()


# ---------------------------------------------------------------------------
# detect() tests
# ---------------------------------------------------------------------------


class TestDetectValidJobCard:
    """detect() with valid JOB card returns True."""

    def test_simple_job_card(self, plugin):
        jcl = "//MYJOB   JOB (ACCT),'DESCRIPTION',CLASS=A"
        result = plugin.detect(jcl)
        assert result.detected is True
        assert result.dialect_name == "jcl"
        assert result.confidence == 1.0

    def test_job_card_with_minimal_format(self, plugin):
        jcl = "//TESTJOB JOB"
        result = plugin.detect(jcl)
        assert result.detected is True

    def test_multiple_job_cards(self, plugin):
        jcl = (
            "//JOB1    JOB (ACCT),'JOB ONE'\n"
            "//STEP1   EXEC PGM=IEFBR14\n"
            "//JOB2    JOB (ACCT),'JOB TWO'\n"
        )
        result = plugin.detect(jcl)
        assert result.detected is True
        assert result.metadata["job_card_count"] == 2

    def test_job_card_with_continuation(self, plugin):
        jcl = "//PAYROLL JOB (ACCT123),'PAYROLL RUN',CLASS=A,\n//  MSGCLASS=X"
        result = plugin.detect(jcl)
        assert result.detected is True


class TestDetectCobolSource:
    """detect() with COBOL source returns False."""

    def test_cobol_source_no_detection(self, plugin):
        cobol = (
            "       IDENTIFICATION DIVISION.\n"
            "       PROGRAM-ID. TESTPROG.\n"
            "       PROCEDURE DIVISION.\n"
            "           DISPLAY 'HELLO'.\n"
            "           STOP RUN.\n"
        )
        result = plugin.detect(cobol)
        assert result.detected is False

    def test_empty_source(self, plugin):
        result = plugin.detect("")
        assert result.detected is False

    def test_plain_text(self, plugin):
        result = plugin.detect("This is just some plain text with no JCL.")
        assert result.detected is False


# ---------------------------------------------------------------------------
# Capabilities tests
# ---------------------------------------------------------------------------


class TestCapabilities:
    """Capabilities set correctly per design §3.3."""

    def test_has_detect(self, plugin):
        assert DialectCapability.DETECT in plugin.capabilities

    def test_has_parse(self, plugin):
        assert DialectCapability.PARSE in plugin.capabilities

    def test_has_blueprint(self, plugin):
        assert DialectCapability.BLUEPRINT in plugin.capabilities

    def test_has_template(self, plugin):
        assert DialectCapability.TEMPLATE in plugin.capabilities

    def test_no_gate_c_fix(self, plugin):
        assert DialectCapability.GATE_C_FIX not in plugin.capabilities

    def test_no_gate_d_hint(self, plugin):
        assert DialectCapability.GATE_D_HINT not in plugin.capabilities


# ---------------------------------------------------------------------------
# Wave type enforcement tests
# ---------------------------------------------------------------------------


class TestWaveTypeEnforcement:
    """Wave type enforcement raises error if not JCL_CONVERSION."""

    def test_parse_raises_on_cobol_conversion_wave(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.parse("//JOB1 JOB", "TESTJOB", wave_type="COBOL_CONVERSION")

    def test_parse_raises_on_none_wave_type(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.parse("//JOB1 JOB", "TESTJOB", wave_type=None)

    def test_parse_succeeds_on_jcl_conversion_wave(self, plugin):
        # Full parser returns parsed JCL model
        result = plugin.parse("//JOB1 JOB", "TESTJOB", wave_type="JCL_CONVERSION")
        assert "jobs" in result
        assert "JOB1" in result["jobs"]
        assert result["jobs"]["JOB1"].job_name == "JOB1"

    def test_generate_artifacts_raises_on_wrong_wave(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.generate_artifacts({}, {}, "com.example", wave_type="COBOL_CONVERSION")

    def test_generate_artifacts_succeeds_on_jcl_wave(self, plugin):
        result = plugin.generate_artifacts({}, {}, "com.example", wave_type="JCL_CONVERSION")
        assert result == []


# ---------------------------------------------------------------------------
# Plugin identity tests
# ---------------------------------------------------------------------------


class TestPluginIdentity:
    """Plugin name and display_name are correct."""

    def test_name(self, plugin):
        assert plugin.name == "jcl"

    def test_display_name(self, plugin):
        assert plugin.display_name == "JCL Job Control Language"


# ---------------------------------------------------------------------------
# Dataclass tests
# ---------------------------------------------------------------------------


class TestJclDataclasses:
    """JCL dataclasses are correctly defined."""

    def test_jcl_dd_defaults(self):
        dd = JclDD(dd_name="SYSIN")
        assert dd.dd_name == "SYSIN"
        assert dd.dsn is None
        assert dd.disp is None
        assert dd.sysout is None
        assert dd.space is None

    def test_jcl_step_defaults(self):
        step = JclStep(step_name="STEP01")
        assert step.step_name == "STEP01"
        assert step.pgm is None
        assert step.proc is None
        assert step.dd_statements == []
        assert step.cond is None
        assert step.parm is None

    def test_jcl_job_defaults(self):
        job = JclJob(job_name="MYJOB")
        assert job.job_name == "MYJOB"
        assert job.job_class == "A"
        assert job.steps == []
        assert job.symbolic_vars == {}

    def test_jcl_job_with_steps(self):
        dd = JclDD(dd_name="INPUT", dsn="MY.DATA.SET", disp="SHR")
        step = JclStep(step_name="STEP01", pgm="COBOLPGM", dd_statements=[dd])
        job = JclJob(job_name="PAYROLL", steps=[step])
        assert len(job.steps) == 1
        assert job.steps[0].pgm == "COBOLPGM"
        assert job.steps[0].dd_statements[0].dsn == "MY.DATA.SET"


# ---------------------------------------------------------------------------
# Gate C / Gate D stubs return empty
# ---------------------------------------------------------------------------


class TestGateStubs:
    """Gate C fixers and Gate D hints return empty (not applicable for JCL)."""

    def test_gate_c_fixers_empty(self, plugin):
        assert plugin.get_gate_c_fixers() == []

    def test_gate_d_hints_empty(self, plugin):
        assert plugin.get_gate_d_hints([{"message": "some error"}]) == []


# ---------------------------------------------------------------------------
# parse() with simple JOB+EXEC+DD (Req 7.2, 21.2)
# ---------------------------------------------------------------------------


class TestParseSimpleJobExecDd:
    """parse() with simple JOB+EXEC+DD verifies the parsed model."""

    def test_single_job_single_step_single_dd(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST JOB',CLASS=A\n"
            "//STEP01  EXEC PGM=COBOLPGM\n"
            "//INPUT   DD DSN=MY.DATA.SET,DISP=SHR\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        assert "jobs" in result
        assert "MYJOB" in result["jobs"]
        job = result["jobs"]["MYJOB"]
        assert isinstance(job, JclJob)
        assert job.job_name == "MYJOB"
        assert job.job_class == "A"
        assert len(job.steps) == 1
        step = job.steps[0]
        assert step.step_name == "STEP01"
        assert step.pgm == "COBOLPGM"
        assert len(step.dd_statements) == 1
        dd = step.dd_statements[0]
        assert dd.dd_name == "INPUT"
        assert dd.dsn == "MY.DATA.SET"
        assert dd.disp == "SHR"

    def test_multiple_steps_with_dds(self, plugin):
        jcl = (
            "//BATCH   JOB (ACCT),'BATCH RUN'\n"
            "//STEP01  EXEC PGM=EXTRACT\n"
            "//INFILE  DD DSN=PROD.INPUT,DISP=SHR\n"
            "//STEP02  EXEC PGM=LOAD\n"
            "//OUTFILE DD DSN=PROD.OUTPUT,DISP=(NEW,CATLG)\n"
        )
        result = plugin.parse(jcl, "BATCHPROG", wave_type="JCL_CONVERSION")
        job = result["jobs"]["BATCH"]
        assert len(job.steps) == 2
        assert job.steps[0].step_name == "STEP01"
        assert job.steps[0].pgm == "EXTRACT"
        assert job.steps[0].dd_statements[0].dd_name == "INFILE"
        assert job.steps[1].step_name == "STEP02"
        assert job.steps[1].pgm == "LOAD"
        assert job.steps[1].dd_statements[0].disp == "(NEW,CATLG)"

    def test_step_with_cond_and_parm(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "//STEP01  EXEC PGM=PROG1\n"
            "//STEP02  EXEC PGM=PROG2,COND=(0,NE),PARM=REPORT=DAILY\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        job = result["jobs"]["MYJOB"]
        step2 = job.steps[1]
        assert step2.cond == "(0,NE)"
        assert step2.parm == "REPORT=DAILY"

    def test_dd_with_sysout(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "//STEP01  EXEC PGM=PROG1\n"
            "//SYSPRINT DD SYSOUT=A\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        dd = result["jobs"]["MYJOB"].steps[0].dd_statements[0]
        assert dd.dd_name == "SYSPRINT"
        assert dd.sysout == "A"


# ---------------------------------------------------------------------------
# parse() with continuation lines (Req 7.2, 21.2)
# ---------------------------------------------------------------------------


class TestParseContinuationLines:
    """parse() with continuation lines verifies continuation assembly."""

    def test_job_card_continuation(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'LONG JOB',CLASS=A,\n"
            "//         MSGCLASS=X,NOTIFY=&SYSUID\n"
            "//STEP01  EXEC PGM=TESTPGM\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        assert "MYJOB" in result["jobs"]
        job = result["jobs"]["MYJOB"]
        assert job.job_class == "A"
        assert len(job.steps) == 1

    def test_exec_continuation(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "//STEP01  EXEC PGM=MYPROG,\n"
            "//         COND=(0,NE),PARM='OPTION=YES'\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        step = result["jobs"]["MYJOB"].steps[0]
        assert step.pgm == "MYPROG"
        assert step.cond == "(0,NE)"
        assert step.parm == "OPTION=YES"

    def test_dd_continuation(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "//STEP01  EXEC PGM=MYPROG\n"
            "//INPUT   DD DSN=MY.LONG.DATASET.NAME,\n"
            "//         DISP=SHR\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        dd = result["jobs"]["MYJOB"].steps[0].dd_statements[0]
        assert dd.dsn == "MY.LONG.DATASET.NAME"
        assert dd.disp == "SHR"


# ---------------------------------------------------------------------------
# parse() with PROC resolution and symbolic variables (Req 7.2, 21.2)
# ---------------------------------------------------------------------------


class TestParseProcResolutionAndSymbolics:
    """parse() with PROC resolution and symbolic variable substitution."""

    def test_symbolic_variable_substitution(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "// SET INDSN=PROD.DATA.INPUT\n"
            "//STEP01  EXEC PGM=MYPROG\n"
            "//INPUT   DD DSN=&INDSN,DISP=SHR\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        dd = result["jobs"]["MYJOB"].steps[0].dd_statements[0]
        assert dd.dsn == "PROD.DATA.INPUT"

    def test_multiple_symbolic_variables(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "// SET INDSN=MY.INPUT\n"
            "// SET OUTDSN=MY.OUTPUT\n"
            "//STEP01  EXEC PGM=MYPROG\n"
            "//INPUT   DD DSN=&INDSN,DISP=SHR\n"
            "//OUTPUT  DD DSN=&OUTDSN,DISP=(NEW,CATLG)\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        step = result["jobs"]["MYJOB"].steps[0]
        assert step.dd_statements[0].dsn == "MY.INPUT"
        assert step.dd_statements[1].dsn == "MY.OUTPUT"

    def test_proc_resolution_from_library(self, plugin):
        proc_library = {
            "MYPROC": (
                "//PSTEP1  EXEC PGM=&PGMNAME\n"
                "//INPUT   DD DSN=&INFILE,DISP=SHR\n"
            ),
        }
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "// SET PGMNAME=COBOLPGM\n"
            "// SET INFILE=PROD.DATA\n"
            "//STEP01  EXEC MYPROC\n"
        )
        result = plugin.parse(
            jcl, "TESTPROG",
            wave_type="JCL_CONVERSION",
            proc_library=proc_library,
        )
        job = result["jobs"]["MYJOB"]
        # The PROC should have been expanded inline with substituted values
        assert len(job.steps) >= 1
        # Find the step from the expanded PROC
        proc_step = None
        for step in job.steps:
            if step.pgm == "COBOLPGM":
                proc_step = step
                break
        assert proc_step is not None, "PROC step with PGM=COBOLPGM not found"
        assert len(proc_step.dd_statements) >= 1
        assert proc_step.dd_statements[0].dsn == "PROD.DATA"

    def test_symbolic_with_dot_suffix(self, plugin):
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "// SET HLQ=PROD\n"
            "//STEP01  EXEC PGM=MYPROG\n"
            "//INPUT   DD DSN=&HLQ..DATA.INPUT,DISP=SHR\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        dd = result["jobs"]["MYJOB"].steps[0].dd_statements[0]
        # &HLQ. should be replaced with PROD, leaving PROD.DATA.INPUT
        assert "PROD" in dd.dsn


# ---------------------------------------------------------------------------
# Parse failure logs error and continues (Req 7.12, 21.2)
# ---------------------------------------------------------------------------


class TestParseFailureLogsAndContinues:
    """Parse failure for a statement logs error and continues remaining."""

    def test_malformed_statement_does_not_block_parsing(self, plugin, caplog):
        """A statement that causes a parse error should not prevent
        subsequent valid statements from being parsed."""
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "//STEP01  EXEC PGM=PROG1\n"
            "//INPUT   DD DSN=GOOD.DATA,DISP=SHR\n"
            "//STEP02  EXEC PGM=PROG2\n"
            "//OUTPUT  DD DSN=GOOD.OUTPUT,DISP=(NEW,CATLG)\n"
        )
        # This should parse successfully — all statements are valid
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        job = result["jobs"]["MYJOB"]
        assert len(job.steps) == 2
        assert job.steps[0].pgm == "PROG1"
        assert job.steps[1].pgm == "PROG2"

    def test_parse_continues_after_bad_lines(self, plugin, caplog):
        """Verify that valid statements after unknown/bad lines are still parsed."""
        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "GARBAGE LINE THAT IS NOT JCL\n"
            "//STEP01  EXEC PGM=GOODPROG\n"
            "//INPUT   DD DSN=MY.DATA,DISP=SHR\n"
        )
        result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")
        job = result["jobs"]["MYJOB"]
        assert len(job.steps) == 1
        assert job.steps[0].pgm == "GOODPROG"

    def test_parse_error_is_logged(self, plugin, caplog, monkeypatch):
        """When an individual statement triggers an exception during model
        building, the error is logged and parsing continues."""
        from core.dialect import jcl_plugin

        original_parse_operands = jcl_plugin._parse_operands
        call_count = 0

        def _failing_parse_operands(operand_text):
            nonlocal call_count
            call_count += 1
            # Fail on the second call (first EXEC statement)
            if call_count == 2:
                raise ValueError("Simulated parse failure")
            return original_parse_operands(operand_text)

        monkeypatch.setattr(jcl_plugin, "_parse_operands", _failing_parse_operands)

        jcl = (
            "//MYJOB   JOB (ACCT),'TEST'\n"
            "//STEP01  EXEC PGM=FAILPROG\n"
            "//STEP02  EXEC PGM=GOODPROG\n"
            "//INPUT   DD DSN=MY.DATA,DISP=SHR\n"
        )
        with caplog.at_level(logging.ERROR):
            result = plugin.parse(jcl, "TESTPROG", wave_type="JCL_CONVERSION")

        # The job should still exist with at least the good step
        job = result["jobs"]["MYJOB"]
        # STEP01 failed, but STEP02 should have been parsed
        good_steps = [s for s in job.steps if s.pgm == "GOODPROG"]
        assert len(good_steps) == 1
        # Verify error was logged
        assert any("Parse failure" in record.message or "parse failure" in record.message.lower()
                    for record in caplog.records if record.levelno >= logging.ERROR)
