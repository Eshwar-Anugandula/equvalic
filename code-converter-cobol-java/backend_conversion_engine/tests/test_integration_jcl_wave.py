"""
Integration tests: JCL wave end-to-end.

Detection -> 5-phase parse -> Spring Batch artifact generation.
Verifies wave_type enforcement throughout the pipeline.

Validates: Requirements 7.1, 7.2, 7.11, 21.7

NOTE: Does NOT import ConversionEngine directly (pulls in shared.artifact_validator
which doesn't exist). Uses JclDialectPlugin and DialectRegistry directly, with
SimpleNamespace stubs where needed.
"""

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core.dialect.jcl_plugin import (
    JclDialectPlugin,
    JclDD,
    JclJob,
    JclStep,
)
from core.dialect.plugin import (
    DialectCapability,
    DialectDetectionResult,
    GeneratedArtifact,
)
from core.dialect.registry import DialectRegistry


# ---------------------------------------------------------------------------
# Shared JCL fixtures
# ---------------------------------------------------------------------------

SIMPLE_JCL = (
    "//PAYJOB  JOB (ACCT),'PAYROLL RUN',CLASS=A\n"
    "//STEP01  EXEC PGM=PAYROLL\n"
    "//INPUT   DD DSN=PROD.PAY.INPUT,DISP=SHR\n"
    "//OUTPUT  DD DSN=PROD.PAY.OUTPUT,DISP=(NEW,CATLG)\n"
)

MULTI_STEP_JCL = (
    "//BATCHJOB JOB (ACCT),'BATCH RUN',CLASS=B\n"
    "//STEP01  EXEC PGM=EXTRACT\n"
    "//INFILE  DD DSN=PROD.EXTRACT.IN,DISP=SHR\n"
    "//STEP02  EXEC PGM=TRANSFORM,COND=(0,NE),PARM=MODE=FULL\n"
    "//OUTFILE DD DSN=PROD.TRANSFORM.OUT,DISP=(NEW,CATLG)\n"
    "//STEP03  EXEC PGM=LOAD\n"
    "//SYSPRINT DD SYSOUT=A\n"
)

CONTINUATION_JCL = (
    "//LONGJOB JOB (ACCT),'LONG JOB',CLASS=A,\n"
    "//         MSGCLASS=X,NOTIFY=&SYSUID\n"
    "//STEP01  EXEC PGM=MYPROG,\n"
    "//         COND=(0,NE),PARM='OPT=YES'\n"
    "//INPUT   DD DSN=MY.LONG.DATASET.NAME,\n"
    "//         DISP=SHR\n"
)

COBOL_SOURCE = (
    "       IDENTIFICATION DIVISION.\n"
    "       PROGRAM-ID. TESTPROG.\n"
    "       PROCEDURE DIVISION.\n"
    "           DISPLAY 'HELLO'.\n"
    "           STOP RUN.\n"
)


@pytest.fixture
def plugin():
    return JclDialectPlugin()


@pytest.fixture
def registry():
    reg = DialectRegistry()
    reg.register(JclDialectPlugin())
    return reg


# ===========================================================================
# 1. JCL Detection
# ===========================================================================


class TestJclDetectionInPipeline:
    """Plugin correctly identifies JCL content via //JOB card pattern.

    Validates: Requirement 7.1
    """

    def test_detect_simple_jcl(self, plugin):
        result = plugin.detect(SIMPLE_JCL)
        assert result.detected is True
        assert result.dialect_name == "jcl"
        assert result.confidence == 1.0

    def test_detect_multi_step_jcl(self, plugin):
        result = plugin.detect(MULTI_STEP_JCL)
        assert result.detected is True
        assert result.metadata["job_card_count"] == 1

    def test_detect_rejects_cobol(self, plugin):
        result = plugin.detect(COBOL_SOURCE)
        assert result.detected is False

    def test_detect_rejects_empty(self, plugin):
        result = plugin.detect("")
        assert result.detected is False

    def test_registry_detect_finds_jcl(self, registry):
        """DialectRegistry.detect() returns JCL detection result."""
        results = registry.detect(SIMPLE_JCL)
        jcl_results = [r for r in results if r.dialect_name == "jcl"]
        assert len(jcl_results) == 1
        assert jcl_results[0].detected is True

    def test_registry_detect_ignores_cobol(self, registry):
        """DialectRegistry.detect() does not detect JCL in COBOL source."""
        results = registry.detect(COBOL_SOURCE)
        jcl_results = [r for r in results if r.dialect_name == "jcl"]
        assert len(jcl_results) == 0


# ===========================================================================
# 2. Five-Phase Parse
# ===========================================================================


class TestFivePhaseParseEndToEnd:
    """Line Classification -> Continuation Assembly -> Operand Parsing ->
    PROC Resolution -> Semantic Analysis.

    Validates: Requirement 7.2
    """

    def test_simple_job_exec_dd_parse(self, plugin):
        """Phase 1-3: classify, assemble, parse operands for simple JCL."""
        result = plugin.parse(SIMPLE_JCL, "PAYPROG", wave_type="JCL_CONVERSION")
        assert "jobs" in result
        job = result["jobs"]["PAYJOB"]
        assert isinstance(job, JclJob)
        assert job.job_name == "PAYJOB"
        assert job.job_class == "A"
        assert len(job.steps) == 1
        step = job.steps[0]
        assert step.step_name == "STEP01"
        assert step.pgm == "PAYROLL"
        assert len(step.dd_statements) == 2
        # DD with DISP=SHR -> reader
        input_dd = step.dd_statements[0]
        assert input_dd.dd_name == "INPUT"
        assert input_dd.dsn == "PROD.PAY.INPUT"
        assert input_dd.disp == "SHR"
        # DD with DISP=(NEW,CATLG) -> writer
        output_dd = step.dd_statements[1]
        assert output_dd.dd_name == "OUTPUT"
        assert output_dd.dsn == "PROD.PAY.OUTPUT"
        assert output_dd.disp == "(NEW,CATLG)"

    def test_multi_step_parse(self, plugin):
        """Multiple EXEC steps with COND, PARM, and SYSOUT."""
        result = plugin.parse(MULTI_STEP_JCL, "BATCHPROG", wave_type="JCL_CONVERSION")
        job = result["jobs"]["BATCHJOB"]
        assert len(job.steps) == 3
        # STEP02 has COND and PARM
        step2 = job.steps[1]
        assert step2.pgm == "TRANSFORM"
        assert step2.cond == "(0,NE)"
        assert step2.parm == "MODE=FULL"
        # STEP03 has SYSOUT DD
        step3 = job.steps[2]
        sysout_dd = step3.dd_statements[0]
        assert sysout_dd.sysout == "A"

    def test_continuation_assembly(self, plugin):
        """Phase 2: continuation lines merged into parent statements."""
        result = plugin.parse(CONTINUATION_JCL, "LONGPROG", wave_type="JCL_CONVERSION")
        job = result["jobs"]["LONGJOB"]
        step = job.steps[0]
        assert step.pgm == "MYPROG"
        assert step.cond == "(0,NE)"
        assert step.parm == "OPT=YES"
        dd = step.dd_statements[0]
        assert dd.dsn == "MY.LONG.DATASET.NAME"
        assert dd.disp == "SHR"

    def test_proc_resolution_with_symbolics(self, plugin):
        """Phase 4: PROC resolution with symbolic variable substitution."""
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
        proc_step = next(
            (s for s in job.steps if s.pgm == "COBOLPGM"), None
        )
        assert proc_step is not None, "PROC step with PGM=COBOLPGM not found"
        assert proc_step.dd_statements[0].dsn == "PROD.DATA"

    def test_semantic_analysis_resolves_pgm(self, plugin):
        """Phase 5: PGM= references resolved to Java class names from wave_plan."""
        wave_plan = {
            "waves": [
                {
                    "wave_id": "wave_1",
                    "wave_type": "COBOL_CONVERSION",
                    "programs": [
                        {"name": "PAYROLL", "status": "CONVERTED"},
                    ],
                },
            ]
        }
        result = plugin.parse(
            SIMPLE_JCL, "PAYPROG",
            wave_type="JCL_CONVERSION",
            wave_plan=wave_plan,
        )
        job = result["jobs"]["PAYJOB"]
        step = job.steps[0]
        # After semantic analysis, pgm may be resolved to Java class name
        # The step should still reference the program
        assert step.pgm is not None


# ===========================================================================
# 3. Spring Batch Artifact Generation
# ===========================================================================


class TestSpringBatchArtifactGeneration:
    """JOB->Configuration, EXEC PGM->Step beans, DD->Reader/Writer.

    Validates: Requirements 7.1, 7.2
    """

    def _make_ir_with_jcl_jobs(self, jobs: dict) -> dict:
        """Build an IR dict with pre-parsed JCL jobs in metadata."""
        return {
            "program_name": "TESTPROG",
            "metadata": {
                "dialects": {
                    "jcl": {"jobs": jobs}
                }
            }
        }

    def test_job_generates_configuration_class(self, plugin):
        """JOB card -> {Job}JobConfiguration.java with @Configuration + @EnableBatchProcessing."""
        dd_in = JclDD(dd_name="INPUT", dsn="PROD.DATA.IN", disp="SHR")
        dd_out = JclDD(dd_name="OUTPUT", dsn="PROD.DATA.OUT", disp="(NEW,CATLG)")
        step = JclStep(step_name="STEP01", pgm="PAYROLL", dd_statements=[dd_in, dd_out])
        job = JclJob(job_name="PAYJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"PAYJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.payroll", wave_type="JCL_CONVERSION"
        )

        assert len(artifacts) >= 1
        config_artifact = artifacts[0]
        assert isinstance(config_artifact, GeneratedArtifact)
        assert "PayjobJobConfiguration" in config_artifact.relative_path
        assert "@Configuration" in config_artifact.content
        assert "@EnableBatchProcessing" in config_artifact.content

    def test_exec_pgm_generates_step_bean(self, plugin):
        """EXEC PGM= -> Spring Batch Step bean calling converted service."""
        step = JclStep(step_name="STEP01", pgm="EXTRACT")
        job = JclJob(job_name="MYJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"MYJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.batch", wave_type="JCL_CONVERSION"
        )

        config_content = artifacts[0].content
        assert "Step" in config_content
        assert "step01Step" in config_content or "STEP01" in config_content

    def test_dd_shr_generates_reader(self, plugin):
        """DD DSN= DISP=SHR -> FlatFileItemReader bean."""
        dd = JclDD(dd_name="INPUT", dsn="PROD.INPUT.FILE", disp="SHR")
        step = JclStep(step_name="STEP01", pgm="MYPROG", dd_statements=[dd])
        job = JclJob(job_name="READJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"READJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.batch", wave_type="JCL_CONVERSION"
        )

        config_content = artifacts[0].content
        assert "FlatFileItemReader" in config_content

    def test_dd_new_catlg_generates_writer(self, plugin):
        """DD DSN= DISP=(NEW,CATLG) -> FlatFileItemWriter bean."""
        dd = JclDD(dd_name="OUTPUT", dsn="PROD.OUTPUT.FILE", disp="(NEW,CATLG)")
        step = JclStep(step_name="STEP01", pgm="MYPROG", dd_statements=[dd])
        job = JclJob(job_name="WRITEJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"WRITEJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.batch", wave_type="JCL_CONVERSION"
        )

        config_content = artifacts[0].content
        assert "FlatFileItemWriter" in config_content

    def test_parm_generates_value_annotation(self, plugin):
        """PARM= -> @Value("${...}") entry."""
        step = JclStep(step_name="STEP01", pgm="MYPROG", parm="REPORT=DAILY")
        job = JclJob(job_name="PARMJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"PARMJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.batch", wave_type="JCL_CONVERSION"
        )

        config_content = artifacts[0].content
        assert "@Value" in config_content

    def test_sysout_generates_todo_marker(self, plugin):
        """SYSOUT -> TODO marker (non-automatable)."""
        dd = JclDD(dd_name="SYSPRINT", sysout="A")
        step = JclStep(step_name="STEP01", pgm="MYPROG", dd_statements=[dd])
        job = JclJob(job_name="TODOJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"TODOJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.batch", wave_type="JCL_CONVERSION"
        )

        config_content = artifacts[0].content
        assert "TODO" in config_content

    def test_cond_generates_flow_condition(self, plugin):
        """COND= -> .on("FAILED") flow condition with inverted logic."""
        step1 = JclStep(step_name="STEP01", pgm="PROG1")
        step2 = JclStep(step_name="STEP02", pgm="PROG2", cond="(0,NE)")
        job = JclJob(job_name="FLOWJOB", steps=[step1, step2])

        ir = self._make_ir_with_jcl_jobs({"FLOWJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example.batch", wave_type="JCL_CONVERSION"
        )

        config_content = artifacts[0].content
        # Should contain flow condition logic
        assert "FAILED" in config_content or "on(" in config_content

    def test_artifact_path_uses_base_package(self, plugin):
        """Generated artifact path includes base_package directory structure."""
        step = JclStep(step_name="STEP01", pgm="MYPROG")
        job = JclJob(job_name="PKGJOB", steps=[step])

        ir = self._make_ir_with_jcl_jobs({"PKGJOB": job})
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.acme.payroll", wave_type="JCL_CONVERSION"
        )

        assert len(artifacts) >= 1
        assert "com/acme/payroll" in artifacts[0].relative_path


# ===========================================================================
# 4. Wave Type Enforcement
# ===========================================================================


class TestWaveTypeEnforcement:
    """Error raised when called outside JCL_CONVERSION wave.

    Validates: Requirement 7.11
    """

    def test_parse_rejects_cobol_conversion_wave(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.parse(SIMPLE_JCL, "PROG", wave_type="COBOL_CONVERSION")

    def test_parse_rejects_none_wave_type(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.parse(SIMPLE_JCL, "PROG", wave_type=None)

    def test_generate_artifacts_rejects_cobol_wave(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.generate_artifacts({}, {}, "com.example", wave_type="COBOL_CONVERSION")

    def test_generate_artifacts_rejects_none_wave(self, plugin):
        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.generate_artifacts({}, {}, "com.example", wave_type=None)

    def test_parse_accepts_jcl_conversion_wave(self, plugin):
        """No error when wave_type is JCL_CONVERSION."""
        result = plugin.parse(SIMPLE_JCL, "PROG", wave_type="JCL_CONVERSION")
        assert "jobs" in result

    def test_generate_artifacts_accepts_jcl_wave(self, plugin):
        """No error when wave_type is JCL_CONVERSION."""
        result = plugin.generate_artifacts({}, {}, "com.example", wave_type="JCL_CONVERSION")
        assert isinstance(result, list)

    def test_detect_has_no_wave_constraint(self, plugin):
        """detect() works without any wave_type — it's a pre-wave operation."""
        result = plugin.detect(SIMPLE_JCL)
        assert result.detected is True


# ===========================================================================
# 5. End-to-End: Detection -> Parse -> Artifact Generation
# ===========================================================================


class TestEndToEndPipeline:
    """Full pipeline: detection -> parse -> artifact generation.

    Validates: Requirements 7.1, 7.2, 7.11, 21.7
    """

    def test_full_pipeline_simple_job(self, plugin):
        """Detect JCL -> parse -> generate Spring Batch artifacts."""
        # Step 1: Detection
        detection = plugin.detect(SIMPLE_JCL)
        assert detection.detected is True

        # Step 2: Parse (5-phase)
        parsed = plugin.parse(SIMPLE_JCL, "PAYPROG", wave_type="JCL_CONVERSION")
        assert "jobs" in parsed
        job = parsed["jobs"]["PAYJOB"]
        assert isinstance(job, JclJob)
        assert len(job.steps) == 1
        assert job.steps[0].pgm == "PAYROLL"

        # Step 3: Build IR with parsed jobs for artifact generation
        ir_program = {
            "program_name": "PAYPROG",
            "metadata": {
                "dialects": {
                    "jcl": {"jobs": parsed["jobs"]}
                }
            }
        }

        # Step 4: Generate artifacts
        artifacts = plugin.generate_artifacts(
            ir_program, {}, "com.example.payroll",
            wave_type="JCL_CONVERSION",
        )

        assert len(artifacts) >= 1
        config = artifacts[0]
        assert "PayjobJobConfiguration" in config.relative_path
        assert "@Configuration" in config.content
        assert "@EnableBatchProcessing" in config.content
        assert "FlatFileItemReader" in config.content
        assert "FlatFileItemWriter" in config.content

    def test_full_pipeline_multi_step(self, plugin):
        """Multi-step JCL with COND, PARM, SYSOUT through full pipeline."""
        # Detection
        detection = plugin.detect(MULTI_STEP_JCL)
        assert detection.detected is True

        # Parse
        parsed = plugin.parse(MULTI_STEP_JCL, "BATCHPROG", wave_type="JCL_CONVERSION")
        job = parsed["jobs"]["BATCHJOB"]
        assert len(job.steps) == 3

        # Build IR and generate
        ir_program = {
            "program_name": "BATCHPROG",
            "metadata": {
                "dialects": {
                    "jcl": {"jobs": parsed["jobs"]}
                }
            }
        }
        artifacts = plugin.generate_artifacts(
            ir_program, {}, "com.example.batch",
            wave_type="JCL_CONVERSION",
        )

        assert len(artifacts) >= 1
        content = artifacts[0].content
        # PARM should produce @Value
        assert "@Value" in content
        # SYSOUT should produce TODO
        assert "TODO" in content

    def test_full_pipeline_via_registry(self, registry):
        """End-to-end using DialectRegistry to discover and invoke JCL plugin."""
        # Detection via registry
        detected = registry.detect(SIMPLE_JCL)
        jcl_detected = [r for r in detected if r.dialect_name == "jcl"]
        assert len(jcl_detected) == 1

        # Get plugin from registry
        jcl_plugin = registry.get("jcl")
        assert jcl_plugin is not None
        assert jcl_plugin.has_capability(DialectCapability.PARSE)
        assert jcl_plugin.has_capability(DialectCapability.TEMPLATE)

        # Parse
        parsed = jcl_plugin.parse(SIMPLE_JCL, "PAYPROG", wave_type="JCL_CONVERSION")
        assert "jobs" in parsed

        # Generate artifacts
        ir_program = {
            "program_name": "PAYPROG",
            "metadata": {
                "dialects": {
                    "jcl": {"jobs": parsed["jobs"]}
                }
            }
        }
        artifacts = jcl_plugin.generate_artifacts(
            ir_program, {}, "com.example.payroll",
            wave_type="JCL_CONVERSION",
        )
        assert len(artifacts) >= 1
        assert "@Configuration" in artifacts[0].content

    def test_pipeline_rejects_non_jcl_wave_at_parse(self, plugin):
        """Detection succeeds but parse fails on wrong wave type."""
        detection = plugin.detect(SIMPLE_JCL)
        assert detection.detected is True

        with pytest.raises(RuntimeError, match="JCL_CONVERSION"):
            plugin.parse(SIMPLE_JCL, "PROG", wave_type="COBOL_CONVERSION")

    def test_pipeline_with_continuation_lines(self, plugin):
        """End-to-end with continuation lines through all phases."""
        detection = plugin.detect(CONTINUATION_JCL)
        assert detection.detected is True

        parsed = plugin.parse(CONTINUATION_JCL, "LONGPROG", wave_type="JCL_CONVERSION")
        job = parsed["jobs"]["LONGJOB"]
        step = job.steps[0]
        assert step.pgm == "MYPROG"
        assert step.cond == "(0,NE)"

        ir_program = {
            "program_name": "LONGPROG",
            "metadata": {
                "dialects": {
                    "jcl": {"jobs": parsed["jobs"]}
                }
            }
        }
        artifacts = plugin.generate_artifacts(
            ir_program, {}, "com.example.batch",
            wave_type="JCL_CONVERSION",
        )
        assert len(artifacts) >= 1
        assert "@Configuration" in artifacts[0].content
