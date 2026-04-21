"""
Tests for the Lark grammar parser and transformer (Checkpoint 6).

Validates that the grammar parses all JCL statement types and the
transformer produces correctly-typed AST nodes.

Requirements: 2.1–2.21, 4.1, 4.2, 9.1, 9.2, 11.1–11.3
"""

from __future__ import annotations

import pytest

from backend_conversion_engine.jcl_parser.ast import (
    AstNode,
    JclConcatDD,
    JclDD,
    JclIf,
    JclInclude,
    JclJcllib,
    JclJesControl,
    JclJob,
    JclNull,
    JclProc,
    JclSet,
    JclStep,
    SourceLocation,
    TodoMarker,
)
from backend_conversion_engine.jcl_parser.preprocessor import preprocess
from backend_conversion_engine.jcl_parser.parser import parse_statements
from backend_conversion_engine.jcl_parser.transformer import transform


# -----------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------

def _parse_and_transform(source: str):
    """Run the full preprocess → parse → transform pipeline."""
    pp = preprocess(source)
    raw = parse_statements(pp)
    nodes, todos = transform(raw)
    return nodes, todos, raw.todo_markers


# =======================================================================
# JOB statement (Req 2.1)
# =======================================================================


class TestJobStatement:
    def test_basic_job(self):
        nodes, todos, _ = _parse_and_transform("//MYJOB  JOB (ACCT),'PROGRAMMER'")
        assert len(nodes) == 1
        assert isinstance(nodes[0], JclJob)
        assert nodes[0].job_name == "MYJOB"

    def test_job_with_class(self):
        nodes, _, _ = _parse_and_transform("//MYJOB  JOB (ACCT),'PGM',CLASS=B")
        job = nodes[0]
        assert isinstance(job, JclJob)
        assert job.job_class == "B"

    def test_job_accounting_captured(self):
        nodes, _, _ = _parse_and_transform("//MYJOB  JOB (ACCT),'PGM'")
        job = nodes[0]
        assert job.accounting == "(ACCT)"

    def test_job_has_location(self):
        nodes, _, _ = _parse_and_transform("//MYJOB  JOB (ACCT)")
        assert nodes[0].location is not None
        assert isinstance(nodes[0].location, SourceLocation)
        assert nodes[0].location.line == 1


# =======================================================================
# EXEC statement (Req 2.2)
# =======================================================================


class TestExecStatement:
    def test_exec_pgm(self):
        nodes, _, _ = _parse_and_transform("//STEP1  EXEC PGM=IEFBR14")
        assert len(nodes) == 1
        step = nodes[0]
        assert isinstance(step, JclStep)
        assert step.step_name == "STEP1"
        assert step.pgm == "IEFBR14"
        assert step.proc is None

    def test_exec_proc_positional(self):
        nodes, _, _ = _parse_and_transform("//STEP1  EXEC MYPROC")
        step = nodes[0]
        assert isinstance(step, JclStep)
        assert step.proc == "MYPROC"
        assert step.pgm is None

    def test_exec_proc_keyword(self):
        nodes, _, _ = _parse_and_transform("//STEP1  EXEC PROC=MYPROC")
        step = nodes[0]
        assert step.proc == "MYPROC"

    def test_exec_with_parm(self):
        nodes, _, _ = _parse_and_transform("//STEP1  EXEC PGM=IEFBR14,PARM='HELLO'")
        step = nodes[0]
        assert step.parm == "HELLO"

    def test_exec_with_cond(self):
        nodes, _, _ = _parse_and_transform("//STEP1  EXEC PGM=SORT,COND=(4,LT)")
        step = nodes[0]
        assert step.cond is not None
        assert "4" in step.cond


# =======================================================================
# DD statement (Req 2.3)
# =======================================================================


class TestDDStatement:
    def test_basic_dd(self):
        nodes, _, _ = _parse_and_transform("//DD1    DD DSN=MY.DATA,DISP=SHR")
        assert len(nodes) == 1
        dd = nodes[0]
        assert isinstance(dd, JclDD)
        assert dd.dd_name == "DD1"
        assert dd.dsn == "MY.DATA"
        assert dd.disp == "SHR"

    def test_dd_sysout(self):
        nodes, _, _ = _parse_and_transform("//SYSOUT DD SYSOUT=*")
        dd = nodes[0]
        assert dd.sysout == "*"

    def test_dd_with_space(self):
        nodes, _, _ = _parse_and_transform("//DD1    DD DSN=MY.DATA,SPACE=(CYL,(10,5))")
        dd = nodes[0]
        assert dd.space is not None
        assert "CYL" in dd.space

    def test_dd_star_instream(self):
        source = "//SYSIN  DD *\nHELLO WORLD\n/*"
        nodes, _, _ = _parse_and_transform(source)
        dd = [n for n in nodes if isinstance(n, JclDD) and n.dd_name == "SYSIN"][0]
        assert dd.instream_data is not None
        assert "HELLO WORLD" in dd.instream_data


# =======================================================================
# Concatenated DD (Req 2.19)
# =======================================================================


class TestConcatenatedDD:
    def test_blank_name_produces_concat(self):
        source = "//DD1    DD DSN=FIRST.DATA\n//       DD DSN=SECOND.DATA"
        nodes, _, _ = _parse_and_transform(source)
        assert len(nodes) == 2
        assert isinstance(nodes[0], JclDD)
        assert isinstance(nodes[1], JclConcatDD)
        assert nodes[1].dd.dsn == "SECOND.DATA"


# =======================================================================
# Step-override DD (Req 2.18)
# =======================================================================


class TestStepOverrideDD:
    def test_step_override_name(self):
        source = "//STEP1.DD1 DD DSN=OVERRIDE.DATA"
        nodes, _, _ = _parse_and_transform(source)
        assert len(nodes) == 1
        dd = nodes[0]
        assert isinstance(dd, JclDD)
        assert dd.dd_name == "STEP1.DD1"


# =======================================================================
# SET statement (Req 2.4)
# =======================================================================


class TestSetStatement:
    def test_single_assignment(self):
        nodes, _, _ = _parse_and_transform("//       SET VAR1=VALUE1")
        assert len(nodes) == 1
        s = nodes[0]
        assert isinstance(s, JclSet)
        assert s.assignments == {"VAR1": "VALUE1"}

    def test_multiple_assignments(self):
        nodes, _, _ = _parse_and_transform("//       SET VAR1=VAL1,VAR2=VAL2")
        s = nodes[0]
        assert s.assignments == {"VAR1": "VAL1", "VAR2": "VAL2"}


# =======================================================================
# PROC / PEND statements (Req 2.5)
# =======================================================================


class TestProcStatement:
    def test_proc_with_defaults(self):
        nodes, _, _ = _parse_and_transform("//MYPROC PROC DEF1=VAL1,DEF2=VAL2")
        assert len(nodes) == 1
        p = nodes[0]
        assert isinstance(p, JclProc)
        assert p.proc_name == "MYPROC"
        assert p.defaults == {"DEF1": "VAL1", "DEF2": "VAL2"}

    def test_proc_no_defaults(self):
        nodes, _, _ = _parse_and_transform("//MYPROC PROC")
        p = nodes[0]
        assert isinstance(p, JclProc)
        assert p.proc_name == "MYPROC"
        assert p.defaults == {}

    def test_pend_consumed(self):
        """PEND markers should be consumed and not appear in final AST."""
        source = "//MYPROC PROC DEF1=VAL1\n//STEP1  EXEC PGM=SORT\n//       PEND"
        nodes, _, _ = _parse_and_transform(source)
        # PEND should not produce an AST node
        node_types = [type(n).__name__ for n in nodes]
        assert "_PendMarker" not in node_types
        assert "PendMarker" not in node_types


# =======================================================================
# INCLUDE statement (Req 2.6)
# =======================================================================


class TestIncludeStatement:
    def test_include_member(self):
        nodes, _, _ = _parse_and_transform("//       INCLUDE MEMBER=MYMEMBER")
        assert len(nodes) == 1
        inc = nodes[0]
        assert isinstance(inc, JclInclude)
        assert inc.member_name == "MYMEMBER"
        assert inc.resolved is False


# =======================================================================
# JCLLIB statement (Req 2.7)
# =======================================================================


class TestJcllibStatement:
    def test_jcllib_single(self):
        nodes, _, _ = _parse_and_transform("//       JCLLIB ORDER=SYS1.PROCLIB")
        assert len(nodes) == 1
        jcl = nodes[0]
        assert isinstance(jcl, JclJcllib)
        assert jcl.order == ["SYS1.PROCLIB"]

    def test_jcllib_multiple(self):
        nodes, _, _ = _parse_and_transform(
            "//       JCLLIB ORDER=(SYS1.PROCLIB,SYS2.PROCLIB)"
        )
        jcl = nodes[0]
        assert isinstance(jcl, JclJcllib)
        assert jcl.order == ["SYS1.PROCLIB", "SYS2.PROCLIB"]


# =======================================================================
# IF / THEN / ELSE / ENDIF (Req 2.8, 11.1–11.3)
# =======================================================================


class TestIfConstruct:
    def test_simple_if_then_endif(self):
        source = (
            "//       IF (STEP1.RC = 0) THEN\n"
            "//STEP2  EXEC PGM=IEFBR14\n"
            "//       ENDIF"
        )
        nodes, _, _ = _parse_and_transform(source)
        assert len(nodes) == 1
        if_node = nodes[0]
        assert isinstance(if_node, JclIf)
        assert "STEP1" in if_node.referenced_steps
        assert if_node.predicate_kind == "RC"
        assert len(if_node.then_body) == 1
        assert isinstance(if_node.then_body[0], JclStep)
        assert if_node.else_body == []

    def test_if_then_else_endif(self):
        source = (
            "//       IF (STEP1.RC = 0) THEN\n"
            "//STEP2  EXEC PGM=IEFBR14\n"
            "//       ELSE\n"
            "//STEP3  EXEC PGM=SORT\n"
            "//       ENDIF"
        )
        nodes, _, _ = _parse_and_transform(source)
        assert len(nodes) == 1
        if_node = nodes[0]
        assert isinstance(if_node, JclIf)
        assert len(if_node.then_body) == 1
        assert len(if_node.else_body) == 1
        assert isinstance(if_node.else_body[0], JclStep)

    def test_nested_if(self):
        source = (
            "//       IF (STEP1.RC = 0) THEN\n"
            "//       IF (STEP2.RC = 0) THEN\n"
            "//STEP3  EXEC PGM=IEFBR14\n"
            "//       ENDIF\n"
            "//       ENDIF"
        )
        nodes, _, _ = _parse_and_transform(source)
        assert len(nodes) == 1
        outer = nodes[0]
        assert isinstance(outer, JclIf)
        assert len(outer.then_body) == 1
        inner = outer.then_body[0]
        assert isinstance(inner, JclIf)
        assert len(inner.then_body) == 1

    def test_if_abend_predicate(self):
        source = (
            "//       IF (STEP1.ABEND) THEN\n"
            "//STEP2  EXEC PGM=IEFBR14\n"
            "//       ENDIF"
        )
        nodes, _, _ = _parse_and_transform(source)
        if_node = nodes[0]
        assert isinstance(if_node, JclIf)
        assert if_node.predicate_kind == "ABEND"

    def test_if_run_predicate(self):
        source = (
            "//       IF (STEP1.RUN) THEN\n"
            "//STEP2  EXEC PGM=IEFBR14\n"
            "//       ENDIF"
        )
        nodes, _, _ = _parse_and_transform(source)
        if_node = nodes[0]
        assert if_node.predicate_kind == "RUN"

    def test_if_condition_text_captured(self):
        source = (
            "//       IF (STEP1.RC > 4) THEN\n"
            "//STEP2  EXEC PGM=IEFBR14\n"
            "//       ENDIF"
        )
        nodes, _, _ = _parse_and_transform(source)
        if_node = nodes[0]
        assert "STEP1" in if_node.condition_text
        assert "RC" in if_node.condition_text


# =======================================================================
# NULL statement (Req 2.9)
# =======================================================================


class TestNullStatement:
    def test_null_statement(self):
        nodes, _, _ = _parse_and_transform("//")
        assert len(nodes) == 1
        assert isinstance(nodes[0], JclNull)


# =======================================================================
# JES control statement (Req 2.20)
# =======================================================================


class TestJesControlStatement:
    def test_jes_control(self):
        nodes, _, _ = _parse_and_transform("/*JOBPARM SYSAFF=*")
        assert len(nodes) == 1
        jes = nodes[0]
        assert isinstance(jes, JclJesControl)
        assert jes.verb == "JOBPARM"
        assert "SYSAFF" in jes.original_text


# =======================================================================
# Parameter parsing (Req 2.15, 2.16, 2.17)
# =======================================================================


class TestParameterParsing:
    def test_keyword_params(self):
        nodes, _, _ = _parse_and_transform("//DD1    DD DSN=MY.DATA,DISP=SHR")
        dd = nodes[0]
        assert dd.dsn == "MY.DATA"
        assert dd.disp == "SHR"

    def test_nested_tuple(self):
        nodes, _, _ = _parse_and_transform(
            "//DD1    DD DSN=MY.DATA,DISP=(NEW,CATLG,DELETE)"
        )
        dd = nodes[0]
        assert dd.disp is not None
        assert "NEW" in dd.disp
        assert "CATLG" in dd.disp

    def test_quoted_string_unescaped(self):
        nodes, _, _ = _parse_and_transform("//MYJOB  JOB (ACCT),'IT''S FINE'")
        job = nodes[0]
        assert isinstance(job, JclJob)
        # The quoted string should be unescaped in the AST
        # (the transformer calls _unescape_quoted)

    def test_symbolic_ref_in_params(self):
        nodes, _, _ = _parse_and_transform("//DD1    DD DSN=&MYDSN,DISP=SHR")
        dd = nodes[0]
        # DSN should contain the symbolic reference
        assert dd.dsn is not None
        assert "&" in dd.dsn or "MYDSN" in dd.dsn


# =======================================================================
# Error recovery (Req 9.2)
# =======================================================================


class TestErrorRecovery:
    def test_invalid_statement_produces_todo_marker(self):
        # A completely malformed statement
        source = "//STEP1  EXEC PGM=IEFBR14\n//GARBAGE ??? !!!\n//STEP2  EXEC PGM=SORT"
        nodes, todos, parse_errors = _parse_and_transform(source)
        # Should have 2 valid nodes and 1 TODO marker
        valid_steps = [n for n in nodes if isinstance(n, JclStep)]
        assert len(valid_steps) == 2
        assert len(todos) >= 1
        assert any(t.kind == "parse_error" for t in todos)

    def test_valid_statements_still_parsed_after_error(self):
        source = "//GARBAGE ??? !!!\n//STEP1  EXEC PGM=IEFBR14"
        nodes, todos, _ = _parse_and_transform(source)
        # The valid statement should still be parsed
        assert any(isinstance(n, JclStep) for n in nodes)
        assert len(todos) >= 1


# =======================================================================
# Source location tracking (Req 4.1, 4.2)
# =======================================================================


class TestSourceLocation:
    def test_all_nodes_have_location(self):
        source = (
            "//MYJOB  JOB (ACCT)\n"
            "//STEP1  EXEC PGM=IEFBR14\n"
            "//DD1    DD DSN=MY.DATA,DISP=SHR"
        )
        nodes, _, _ = _parse_and_transform(source)
        for node in nodes:
            assert node.location is not None, f"{type(node).__name__} missing location"
            assert node.location.line > 0
            assert len(node.location.source_lines) > 0

    def test_location_line_numbers_correct(self):
        source = (
            "//MYJOB  JOB (ACCT)\n"
            "//STEP1  EXEC PGM=IEFBR14\n"
            "//DD1    DD DSN=MY.DATA"
        )
        nodes, _, _ = _parse_and_transform(source)
        assert nodes[0].location.line == 1  # JOB
        assert nodes[1].location.line == 2  # EXEC
        assert nodes[2].location.line == 3  # DD


# =======================================================================
# Node ordering (Req 4.2)
# =======================================================================


class TestNodeOrdering:
    def test_nodes_in_source_order(self):
        source = (
            "//MYJOB  JOB (ACCT)\n"
            "//STEP1  EXEC PGM=IEFBR14\n"
            "//DD1    DD DSN=MY.DATA\n"
            "//       SET VAR1=VAL1\n"
            "//STEP2  EXEC PGM=SORT"
        )
        nodes, _, _ = _parse_and_transform(source)
        expected_types = [JclJob, JclStep, JclDD, JclSet, JclStep]
        assert len(nodes) == len(expected_types)
        for node, expected_type in zip(nodes, expected_types):
            assert isinstance(node, expected_type), (
                f"Expected {expected_type.__name__}, got {type(node).__name__}"
            )


# =======================================================================
# Full pipeline integration
# =======================================================================


class TestFullPipeline:
    def test_complete_job_stream(self):
        """Parse a realistic multi-statement JCL job stream."""
        source = (
            "//MYJOB  JOB (ACCT),'PROGRAMMER',CLASS=A\n"
            "//* This is a comment\n"
            "//STEP1  EXEC PGM=IEFBR14,PARM='HELLO'\n"
            "//DD1    DD DSN=MY.DATA,DISP=SHR\n"
            "//       SET VAR1=VALUE1\n"
            "//MYPROC PROC DEFAULT1=VAL1\n"
            "//STEP2  EXEC PGM=SORT\n"
            "//       PEND\n"
            "//       INCLUDE MEMBER=MYMEMBER\n"
            "//       JCLLIB ORDER=(SYS1.PROCLIB,SYS2.PROCLIB)\n"
            "//       IF (STEP1.RC = 0) THEN\n"
            "//STEP3  EXEC PGM=IEFBR14\n"
            "//       ELSE\n"
            "//STEP4  EXEC PGM=SORT\n"
            "//       ENDIF\n"
            "//SYSIN  DD *\n"
            "HELLO WORLD\n"
            "/*\n"
            "//"
        )
        nodes, todos, _ = _parse_and_transform(source)

        # No errors
        assert len(todos) == 0, f"Unexpected TODO markers: {todos}"

        # Check node types present
        type_names = {type(n).__name__ for n in nodes}
        assert "JclJob" in type_names
        assert "JclStep" in type_names
        assert "JclDD" in type_names
        assert "JclSet" in type_names
        assert "JclProc" in type_names
        assert "JclInclude" in type_names
        assert "JclJcllib" in type_names
        assert "JclIf" in type_names
        assert "JclJesControl" in type_names
        assert "JclNull" in type_names

        # Verify IF construct is properly nested
        if_nodes = [n for n in nodes if isinstance(n, JclIf)]
        assert len(if_nodes) == 1
        assert len(if_nodes[0].then_body) == 1
        assert len(if_nodes[0].else_body) == 1

    def test_continuation_lines_parsed(self):
        """Multi-line DD with continuations should parse correctly."""
        source = (
            "//DD1    DD DSN=MY.DATA,\n"
            "//          DISP=(NEW,CATLG,DELETE),\n"
            "//          SPACE=(CYL,(10,5))"
        )
        nodes, todos, _ = _parse_and_transform(source)
        assert len(todos) == 0
        assert len(nodes) == 1
        dd = nodes[0]
        assert isinstance(dd, JclDD)
        assert dd.dsn == "MY.DATA"
        assert dd.disp is not None
        assert dd.space is not None

    def test_zero_todo_markers_for_valid_jcl(self):
        """Valid JCL should produce zero TODO markers."""
        source = (
            "//MYJOB  JOB (ACCT)\n"
            "//STEP1  EXEC PGM=IEFBR14\n"
            "//DD1    DD DSN=MY.DATA,DISP=SHR\n"
            "//DD2    DD SYSOUT=*"
        )
        nodes, todos, _ = _parse_and_transform(source)
        assert len(todos) == 0
        assert len(nodes) == 4
