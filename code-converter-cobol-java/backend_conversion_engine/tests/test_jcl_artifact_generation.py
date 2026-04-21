"""
Unit tests for JCL->Spring Batch artifact generation — Task 4.3 scope.

Validates: Requirements 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.12
"""

import pytest

from core.dialect.jcl_plugin import (
    JclDD,
    JclDialectPlugin,
    JclJob,
    JclStep,
    _generate_job_configuration,
    _job_config_class_name,
    _to_camel_case,
    _dsn_to_property_key,
    _generate_dd_bean,
    _generate_step_bean,
    _generate_job_bean,
)
from core.dialect.plugin import GeneratedArtifact


@pytest.fixture
def plugin():
    return JclDialectPlugin()


# ---------------------------------------------------------------------------
# Helper function tests
# ---------------------------------------------------------------------------


class TestJobConfigClassName:
    def test_simple_name(self):
        assert _job_config_class_name("PAYROLL") == "PayrollJobConfiguration"

    def test_hyphenated_name(self):
        assert _job_config_class_name("ACCT-RPT") == "AcctRptJobConfiguration"

    def test_underscored_name(self):
        assert _job_config_class_name("MY_JOB") == "MyJobJobConfiguration"


class TestToCamelCase:
    def test_simple(self):
        assert _to_camel_case("STEP01") == "step01"

    def test_hyphenated(self):
        assert _to_camel_case("ACCT-RPT") == "acctRpt"


class TestDsnToPropertyKey:
    def test_simple_dsn(self):
        assert _dsn_to_property_key("MY.DATA.INPUT") == "jcl.my.data.input.path"

    def test_quoted_dsn(self):
        assert _dsn_to_property_key("'MY.DATA.SET'") == "jcl.my.data.set.path"


# ---------------------------------------------------------------------------
# JOB -> {Job}JobConfiguration.java (Req 7.4)
# ---------------------------------------------------------------------------


class TestJobToConfiguration:
    """Map JOB cards -> {Job}JobConfiguration.java with @Configuration + @EnableBatchProcessing."""

    def test_generates_configuration_annotation(self, plugin):
        job = JclJob(job_name="PAYROLL", steps=[
            JclStep(step_name="STEP01", pgm="PayrollService"),
        ])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"PAYROLL": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        assert len(artifacts) >= 1
        java = artifacts[0].content
        assert "@Configuration" in java
        assert "@EnableBatchProcessing" in java

    def test_class_name_matches_job(self, plugin):
        job = JclJob(job_name="PAYROLL", steps=[
            JclStep(step_name="STEP01", pgm="PayrollService"),
        ])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"PAYROLL": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "public class PayrollJobConfiguration" in java

    def test_relative_path_correct(self, plugin):
        job = JclJob(job_name="PAYROLL", steps=[
            JclStep(step_name="STEP01", pgm="PayrollService"),
        ])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"PAYROLL": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        assert artifacts[0].relative_path == (
            "main-module/src/main/java/com/example/main/batch/"
            "PayrollJobConfiguration.java"
        )


# ---------------------------------------------------------------------------
# EXEC PGM= -> Spring Batch Step beans (Req 7.5)
# ---------------------------------------------------------------------------


class TestExecToStepBean:
    """Map EXEC PGM= -> Spring Batch Step beans calling converted service classes."""

    def test_step_bean_generated(self, plugin):
        job = JclJob(job_name="MYJOB", steps=[
            JclStep(step_name="STEP01", pgm="PayrollService"),
        ])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "step01Step" in java
        assert "PayrollService" in java
        assert "StepBuilder" in java

    def test_step_bean_references_service(self):
        step = JclStep(step_name="STEP01", pgm="AcctRptService")
        result = _generate_step_bean(step, "MYJOB", [])
        assert "AcctRptService" in result
        assert "EXEC PGM=AcctRptService" in result


# ---------------------------------------------------------------------------
# DD DSN= DISP=SHR -> FlatFileItemReader (Req 7.6)
# ---------------------------------------------------------------------------


class TestDdShrToReader:
    """Map DD DSN= DISP=SHR -> FlatFileItemReader with @Value paths."""

    def test_reader_bean_generated(self, plugin):
        dd = JclDD(dd_name="INPUT", dsn="MY.DATA.INPUT", disp="SHR")
        step = JclStep(step_name="STEP01", pgm="SomeService", dd_statements=[dd])
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "FlatFileItemReader" in java
        assert "inputReader" in java
        assert "DISP=SHR" in java

    def test_reader_has_value_annotation(self, plugin):
        dd = JclDD(dd_name="INPUT", dsn="MY.DATA.INPUT", disp="SHR")
        step = JclStep(step_name="STEP01", pgm="SomeService", dd_statements=[dd])
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "@Value" in java
        assert "jcl.my.data.input.path" in java


# ---------------------------------------------------------------------------
# DD DSN= DISP=(NEW,CATLG) -> FlatFileItemWriter (Req 7.7)
# ---------------------------------------------------------------------------


class TestDdNewCatlgToWriter:
    """Map DD DSN= DISP=(NEW,CATLG) -> FlatFileItemWriter with @Value paths."""

    def test_writer_bean_generated(self, plugin):
        dd = JclDD(dd_name="OUTPUT", dsn="MY.DATA.OUTPUT", disp="(NEW,CATLG)")
        step = JclStep(step_name="STEP01", pgm="SomeService", dd_statements=[dd])
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "FlatFileItemWriter" in java
        assert "outputWriter" in java

    def test_writer_has_value_annotation(self, plugin):
        dd = JclDD(dd_name="OUTPUT", dsn="MY.DATA.OUTPUT", disp="(NEW,CATLG)")
        step = JclStep(step_name="STEP01", pgm="SomeService", dd_statements=[dd])
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "@Value" in java
        assert "jcl.my.data.output.path" in java


# ---------------------------------------------------------------------------
# COND= -> .on("FAILED") flow conditions (Req 7.8)
# ---------------------------------------------------------------------------


class TestCondToFlowCondition:
    """Map COND= -> .on("FAILED") flow conditions with inverted logic."""

    def test_cond_generates_on_failed(self, plugin):
        step1 = JclStep(step_name="STEP01", pgm="Service1")
        step2 = JclStep(step_name="STEP02", pgm="Service2", cond="(0,NE)")
        job = JclJob(job_name="MYJOB", steps=[step1, step2])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert '.on("FAILED")' in java
        assert "inverted" in java.lower() or "COND=" in java


# ---------------------------------------------------------------------------
# PARM= -> @Value("${...}") entries (Req 7.9)
# ---------------------------------------------------------------------------


class TestParmToValue:
    """Map PARM= -> @Value entries in application.yml."""

    def test_parm_generates_value_field(self, plugin):
        step = JclStep(step_name="STEP01", pgm="SomeService", parm="REPORT=DAILY")
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "@Value" in java
        assert "jcl.myjob.step01.parm" in java

    def test_parm_generates_yml_artifact(self, plugin):
        step = JclStep(step_name="STEP01", pgm="SomeService", parm="REPORT=DAILY")
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        yml_artifacts = [a for a in artifacts if a.category == "config"]
        assert len(yml_artifacts) == 1
        assert "REPORT=DAILY" in yml_artifacts[0].content


# ---------------------------------------------------------------------------
# TODO markers for non-automatable constructs (Req 7.10)
# ---------------------------------------------------------------------------


class TestTodoMarkers:
    """Generate TODO markers for SYSOUT, SPACE, STORCLAS, REGION."""

    def test_sysout_generates_todo(self, plugin):
        dd = JclDD(dd_name="SYSPRINT", sysout="A")
        step = JclStep(step_name="STEP01", pgm="SomeService", dd_statements=[dd])
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "TODO" in java
        assert "SYSOUT" in java

    def test_space_generates_todo(self, plugin):
        dd = JclDD(dd_name="WORK", dsn="MY.WORK", disp="(NEW,CATLG)", space="(CYL,(10,5))")
        step = JclStep(step_name="STEP01", pgm="SomeService", dd_statements=[dd])
        job = JclJob(job_name="MYJOB", steps=[step])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"MYJOB": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        java = artifacts[0].content
        assert "TODO" in java
        assert "SPACE" in java


# ---------------------------------------------------------------------------
# Parse failure -> log error, TODO marker, continue (Req 7.12)
# ---------------------------------------------------------------------------


class TestParseFailureResilience:
    """On parse failure: log error, generate TODO marker, continue."""

    def test_empty_ir_returns_empty(self, plugin):
        artifacts = plugin.generate_artifacts(
            {}, {}, "com.example", wave_type="JCL_CONVERSION")
        assert artifacts == []

    def test_no_jobs_returns_empty(self, plugin):
        ir = {"metadata": {"dialects": {"jcl": {}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        assert artifacts == []


# ---------------------------------------------------------------------------
# End-to-end: full JCL -> artifacts
# ---------------------------------------------------------------------------


class TestEndToEndGeneration:
    """Full JCL job with multiple steps, DDs, COND, PARM -> complete artifacts."""

    def test_multi_step_job(self, plugin):
        dd_in = JclDD(dd_name="INPUT", dsn="PROD.DATA.IN", disp="SHR")
        dd_out = JclDD(dd_name="OUTPUT", dsn="PROD.DATA.OUT", disp="(NEW,CATLG)")
        dd_sysout = JclDD(dd_name="SYSPRINT", sysout="A")
        step1 = JclStep(
            step_name="EXTRACT", pgm="ExtractService",
            dd_statements=[dd_in, dd_sysout], parm="MODE=FULL",
        )
        step2 = JclStep(
            step_name="LOAD", pgm="LoadService",
            dd_statements=[dd_out], cond="(0,NE)",
        )
        job = JclJob(job_name="ETL-JOB", steps=[step1, step2])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"ETL-JOB": job}}}}}

        artifacts = plugin.generate_artifacts(
            ir, {}, "com.acme.etl", wave_type="JCL_CONVERSION")

        # Should have at least the Java config + yml
        source_artifacts = [a for a in artifacts if a.category == "source"]
        config_artifacts = [a for a in artifacts if a.category == "config"]
        assert len(source_artifacts) >= 1
        assert len(config_artifacts) >= 1

        java = source_artifacts[0].content
        # Verify all mappings present
        assert "@Configuration" in java
        assert "@EnableBatchProcessing" in java
        assert "EtlJobJobConfiguration" in java
        assert "extractStep" in java
        assert "loadStep" in java
        assert "FlatFileItemReader" in java
        assert "FlatFileItemWriter" in java
        assert "TODO" in java  # SYSOUT marker
        assert '.on("FAILED")' in java  # COND= mapping
        assert "@Value" in java  # PARM= mapping

    def test_artifact_is_generated_artifact_type(self, plugin):
        job = JclJob(job_name="SIMPLE", steps=[
            JclStep(step_name="STEP01", pgm="SimpleService"),
        ])
        ir = {"metadata": {"dialects": {"jcl": {"jobs": {"SIMPLE": job}}}}}
        artifacts = plugin.generate_artifacts(
            ir, {}, "com.example", wave_type="JCL_CONVERSION")
        assert all(isinstance(a, GeneratedArtifact) for a in artifacts)
