"""Unit tests for the JCL preprocessor.

Validates: Requirements 1.1–1.12
"""

from __future__ import annotations

import textwrap

import pytest

from backend_conversion_engine.jcl_parser.preprocessor import (
    InstreamBlock,
    LogicalStatement,
    PreprocessResult,
    preprocess,
)


# -----------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------

def _pad_to(text: str, width: int) -> str:
    """Left-justify *text* to *width* characters."""
    return text.ljust(width)


# -----------------------------------------------------------------------
# Full-line comment detection (Req 1.7)
# -----------------------------------------------------------------------


class TestFullLineComments:
    def test_comment_excluded_from_statements(self):
        source = "//* This is a comment\n//MYJOB JOB (ACCT),'NAME'"
        result = preprocess(source)
        # Comment should not appear in statements
        assert len(result.statements) == 1
        assert result.statements[0].text.startswith("//MYJOB")
        # Comment should be in full_line_comments
        assert len(result.full_line_comments) == 1
        assert result.full_line_comments[0] == (1, "//* This is a comment")

    def test_slash_space_star_is_not_comment(self):
        """// * (space before asterisk) is a statement, not a comment."""
        source = "// * NOT A COMMENT"
        result = preprocess(source)
        # Should be treated as a null statement (// followed by content
        # starting with space — actually this is a statement with name=' ')
        assert len(result.full_line_comments) == 0
        assert len(result.statements) >= 1

    def test_bare_slashes_not_comment(self):
        """// alone is a null statement, not a comment."""
        source = "//"
        result = preprocess(source)
        assert len(result.full_line_comments) == 0
        assert len(result.statements) == 1
        assert result.statements[0].statement_type == "null"


# -----------------------------------------------------------------------
# Null statement detection (Req 1.7)
# -----------------------------------------------------------------------


class TestNullStatements:
    def test_bare_slashes(self):
        result = preprocess("//")
        assert result.statements[0].statement_type == "null"

    def test_slashes_with_trailing_spaces(self):
        result = preprocess("//   ")
        assert result.statements[0].statement_type == "null"


# -----------------------------------------------------------------------
# JES control statement detection
# -----------------------------------------------------------------------


class TestJesControl:
    def test_jes_control_detected(self):
        source = "/*JOBPARM SYSAFF=*"
        result = preprocess(source)
        assert len(result.statements) == 1
        assert result.statements[0].statement_type == "jes_control"
        assert result.statements[0].text == "/*JOBPARM SYSAFF=*"

    def test_jes_delimiter_not_confused_with_comment(self):
        """/* is JES control, //* is a comment."""
        source = "/*\n//* comment"
        result = preprocess(source)
        assert len(result.statements) == 1
        assert result.statements[0].statement_type == "jes_control"
        assert len(result.full_line_comments) == 1


# -----------------------------------------------------------------------
# Sequence number stripping (Req 1.6)
# -----------------------------------------------------------------------


class TestSequenceNumberStripping:
    def test_columns_73_80_stripped(self):
        # Build a line with content in cols 1-72 and seq numbers in 73-80
        content = "//MYJOB  JOB (ACCT),'NAME'" + " " * (72 - 26)
        seq = "00000100"
        line = content + seq
        assert len(line) == 80

        result = preprocess(line)
        assert len(result.statements) == 1
        # The statement text should not contain the sequence number
        assert "00000100" not in result.statements[0].text
        assert result.statements[0].text.rstrip() == content.rstrip()

    def test_short_line_unchanged(self):
        source = "//MYJOB JOB (ACCT)"
        result = preprocess(source)
        assert result.statements[0].text == source


# -----------------------------------------------------------------------
# Continuation assembly (Req 1.2, 1.3, 1.4)
# -----------------------------------------------------------------------


class TestContinuationAssembly:
    def test_trailing_comma_continuation(self):
        source = (
            "//MYJOB JOB (ACCT),\n"
            "//        'PROGRAMMER NAME'"
        )
        result = preprocess(source)
        assert len(result.statements) == 1
        stmt = result.statements[0]
        assert "ACCT" in stmt.text
        assert "PROGRAMMER NAME" in stmt.text
        assert stmt.source_lines == [1, 2]

    def test_column_72_continuation(self):
        # Build a line where column 72 (index 71) has a non-blank char
        base = "//STEP1  EXEC PGM=IEFBR14"
        # Pad to 71 chars, then put 'X' in column 72
        padded = base.ljust(71) + "X"
        cont = "//             PARM='VALUE'"
        source = padded + "\n" + cont
        result = preprocess(source)
        assert len(result.statements) == 1
        assert result.statements[0].source_lines == [1, 2]

    def test_continuation_line_format(self):
        """Continuation must have // in cols 1-2 and blank in col 3."""
        source = (
            "//DD1  DD DSN=MY.DATA,\n"
            "//        DISP=SHR"
        )
        result = preprocess(source)
        assert len(result.statements) == 1
        assert "DISP=SHR" in result.statements[0].text

    def test_multi_line_continuation(self):
        source = (
            "//DD1  DD DSN=MY.DATA,\n"
            "//        DISP=(NEW,CATLG,DELETE),\n"
            "//        SPACE=(CYL,(10,5)),\n"
            "//        DCB=(RECFM=FB,LRECL=80)"
        )
        result = preprocess(source)
        assert len(result.statements) == 1
        stmt = result.statements[0]
        assert stmt.source_lines == [1, 2, 3, 4]
        assert "SPACE" in stmt.text
        assert "DCB" in stmt.text


# -----------------------------------------------------------------------
# Quoted string continuation (Req 1.9)
# -----------------------------------------------------------------------


class TestQuotedStringContinuation:
    def test_open_quote_continues(self):
        # A quoted string that opens on line 1 and closes on line 2
        line1 = "//MYJOB JOB (ACCT),'LONG"
        line2 = "//             NAME'"
        source = line1 + "\n" + line2
        result = preprocess(source)
        assert len(result.statements) == 1
        assert "LONG" in result.statements[0].text
        assert "NAME" in result.statements[0].text

    def test_escaped_quotes_dont_close(self):
        """'' inside a string should not close it."""
        line1 = "//MYJOB JOB (ACCT),'IT''S"
        line2 = "//             FINE'"
        source = line1 + "\n" + line2
        result = preprocess(source)
        assert len(result.statements) == 1
        assert "IT''S" in result.statements[0].text
        assert "FINE" in result.statements[0].text


# -----------------------------------------------------------------------
# Line mapping (Req 1.8)
# -----------------------------------------------------------------------


class TestLineMapping:
    def test_single_line_mapping(self):
        source = "//MYJOB JOB (ACCT)"
        result = preprocess(source)
        assert result.line_map[0] == [1]

    def test_continuation_mapping(self):
        source = (
            "//DD1  DD DSN=MY.DATA,\n"
            "//        DISP=SHR"
        )
        result = preprocess(source)
        assert result.line_map[0] == [1, 2]

    def test_all_lines_covered(self):
        source = (
            "//MYJOB JOB (ACCT)\n"
            "//* comment\n"
            "//STEP1 EXEC PGM=IEFBR14"
        )
        result = preprocess(source)
        # Line 1 → statement 0, line 2 → comment, line 3 → statement 1
        all_stmt_lines = set()
        for lines in result.line_map.values():
            all_stmt_lines.update(lines)
        comment_lines = {ln for ln, _ in result.full_line_comments}
        assert 1 in all_stmt_lines
        assert 2 in comment_lines
        assert 3 in all_stmt_lines


# -----------------------------------------------------------------------
# In-statement comment extraction (Req 1.10)
# -----------------------------------------------------------------------


class TestInlineComments:
    def test_simple_inline_comment(self):
        source = "//DD1  DD DSN=MY.DATA,DISP=SHR THIS IS A COMMENT"
        result = preprocess(source)
        assert len(result.statements) == 1
        assert result.statements[0].inline_comment == "THIS IS A COMMENT"
        assert "THIS IS A COMMENT" not in result.statements[0].text

    def test_no_comment_when_no_trailing_text(self):
        source = "//DD1  DD DSN=MY.DATA,DISP=SHR"
        result = preprocess(source)
        assert result.statements[0].inline_comment is None

    def test_comment_not_extracted_from_quoted_string(self):
        """Spaces inside quotes should not trigger comment extraction."""
        source = "//MYJOB JOB (ACCT),'NAME WITH SPACES'"
        result = preprocess(source)
        # The quoted string contains spaces but should not be split
        assert "NAME WITH SPACES" in result.statements[0].text


# -----------------------------------------------------------------------
# Instream data capture (Req 1.5, 1.11)
# -----------------------------------------------------------------------


class TestInstreamData:
    def test_dd_star_capture(self):
        source = (
            "//SYSIN DD *\n"
            "  SOME DATA LINE 1\n"
            "  SOME DATA LINE 2\n"
            "/*"
        )
        result = preprocess(source)
        # The DD * statement
        assert any("DD *" in s.text or "DD  *" in s.text
                    for s in result.statements
                    if s.statement_type == "statement")
        # Instream block should be captured
        assert len(result.instream_blocks) == 1
        block = list(result.instream_blocks.values())[0]
        assert "SOME DATA LINE 1" in block.content
        assert "SOME DATA LINE 2" in block.content

    def test_dd_star_verbatim_preservation(self):
        """Instream data must be preserved verbatim — no stripping."""
        data_line = "  DATA WITH COLS 73-80 CONTENT" + " " * 42 + "SEQ00001"
        source = (
            "//SYSIN DD *\n"
            f"{data_line}\n"
            "/*"
        )
        result = preprocess(source)
        block = list(result.instream_blocks.values())[0]
        # The data line should be preserved exactly, including cols 73-80
        assert data_line in block.content

    def test_dd_data_terminated_by_slashes(self):
        source = (
            "//SYSIN DD DATA\n"
            "INSTREAM LINE\n"
            "/* NOT A TERMINATOR\n"
            "//NEXT  EXEC PGM=IEFBR14"
        )
        result = preprocess(source)
        block = list(result.instream_blocks.values())[0]
        # DD DATA is terminated by // only, not /*
        assert "INSTREAM LINE" in block.content
        assert "/* NOT A TERMINATOR" in block.content

    def test_dd_data_dlm_custom_delimiter(self):
        source = (
            "//SYSIN DD DATA,DLM=ZZ\n"
            "FIRST LINE\n"
            "/* not end\n"
            "// not end either\n"
            "ZZ\n"
            "//NEXT  EXEC PGM=IEFBR14"
        )
        result = preprocess(source)
        block = list(result.instream_blocks.values())[0]
        assert "FIRST LINE" in block.content
        assert "/* not end" in block.content
        assert "// not end either" in block.content
        assert block.delimiter == "ZZ"

    def test_dd_star_terminated_by_double_slash(self):
        """DD * is also terminated by // (any JCL statement)."""
        source = (
            "//SYSIN DD *\n"
            "DATA LINE\n"
            "//NEXT  EXEC PGM=IEFBR14"
        )
        result = preprocess(source)
        block = list(result.instream_blocks.values())[0]
        assert "DATA LINE" in block.content
        # The //NEXT line should be a separate statement
        assert any("NEXT" in s.text for s in result.statements)

    def test_dd_data_dlm_on_continuation_line(self):
        """DD DATA with DLM= assembled via continuation must trigger instream."""
        source = (
            "//SYSIN DD DATA,\n"
            "//        DLM=ZZ\n"
            "FIRST LINE\n"
            "/* not end\n"
            "ZZ\n"
            "//NEXT  EXEC PGM=IEFBR14"
        )
        result = preprocess(source)
        assert len(result.instream_blocks) == 1
        block = list(result.instream_blocks.values())[0]
        assert "FIRST LINE" in block.content
        assert "/* not end" in block.content
        assert block.delimiter == "ZZ"
        # The ZZ delimiter line should NOT appear as a statement
        assert not any(s.text.strip() == "ZZ" for s in result.statements)
        # The //NEXT line should be a separate statement
        assert any("NEXT" in s.text for s in result.statements)

    def test_custom_delimiter_line_consumed(self):
        """Custom DLM delimiter line should not become a statement."""
        source = (
            "//SYSIN DD DATA,DLM=##\n"
            "DATA HERE\n"
            "##\n"
            "//NEXT  EXEC PGM=IEFBR14"
        )
        result = preprocess(source)
        # ## should not appear as a statement
        assert not any(s.text.strip() == "##" for s in result.statements)
        # Should have DD DATA statement and NEXT statement
        stmt_texts = [s.text for s in result.statements]
        assert any("DD DATA" in t for t in stmt_texts)
        assert any("NEXT" in t for t in stmt_texts)


# -----------------------------------------------------------------------
# Large instream protection (Req 1.11)
# -----------------------------------------------------------------------


class TestLargeInstreamProtection:
    def test_spool_to_temp_file(self):
        # Create instream data that exceeds a small threshold
        data_lines = ["DATA LINE " + str(i) for i in range(100)]
        data = "\n".join(data_lines)
        source = "//SYSIN DD *\n" + data + "\n/*"

        # Use a very small threshold to trigger spooling
        result = preprocess(source, max_instream_bytes=50)
        block = list(result.instream_blocks.values())[0]
        assert block.spooled_path is not None
        assert block.spooled_path.exists()
        # Content field should be empty when spooled
        assert block.content == ""

        # Clean up
        block.spooled_path.unlink(missing_ok=True)


# -----------------------------------------------------------------------
# Mixed scenarios
# -----------------------------------------------------------------------


class TestMixedScenarios:
    def test_full_job_stream(self):
        source = textwrap.dedent("""\
            //MYJOB  JOB (ACCT),'PROGRAMMER'
            //* This is a comment
            //STEP1  EXEC PGM=IEFBR14
            //DD1    DD DSN=MY.DATA,
            //          DISP=SHR
            //SYSIN  DD *
            HELLO WORLD
            /*
            //STEP2  EXEC PGM=SORT
            //""")
        result = preprocess(source)

        # Should have: JOB, EXEC, DD (assembled), DD *, JES /*, EXEC, null //
        stmt_types = [s.statement_type for s in result.statements]
        assert "null" in stmt_types
        assert "jes_control" in stmt_types or any(
            s.text.startswith("/*") for s in result.statements
        )

        # Comment captured
        assert len(result.full_line_comments) == 1

        # Instream block captured
        assert len(result.instream_blocks) >= 1

        # DD continuation assembled
        dd_stmts = [s for s in result.statements if "DD" in s.text and "DSN" in s.text]
        if dd_stmts:
            assert "DISP=SHR" in dd_stmts[0].text
