"""Tests for Db2SqlExtractor (regex + optional in-process SQLGlot)."""

import pytest

from parsers.db2_sql_extractor import Db2SqlExtractor, _SQLGLOT_AVAILABLE


def test_extract_select_with_sqlglot_tables_and_columns():
    cobol = """
           EXEC SQL
               SELECT NAME FROM CUSTOMER WHERE ID = :SQL-ID
           END-EXEC
    """
    ex = Db2SqlExtractor(use_sqlglot=_SQLGLOT_AVAILABLE)
    blocks = ex.extract_sql_blocks(cobol)
    assert len(blocks) == 1
    b = blocks[0]
    assert b.statement_type == "SELECT"
    assert "CUSTOMER" in b.table_names
    if _SQLGLOT_AVAILABLE:
        assert b.parsed_by == "sqlglot"
        assert any(c.get("name") == "NAME" for c in b.columns)
    else:
        assert b.parsed_by == "regex"


def test_sqlglot_disabled_uses_regex_only():
    cobol = "EXEC SQL SELECT A FROM T END-EXEC"
    ex = Db2SqlExtractor(use_sqlglot=False)
    blocks = ex.extract_sql_blocks(cobol)
    assert len(blocks) == 1
    assert blocks[0].parsed_by == "regex"


@pytest.mark.skipif(not _SQLGLOT_AVAILABLE, reason="sqlglot not installed")
def test_host_variables_still_regex_extracted_with_sqlglot():
    cobol = "EXEC SQL SELECT X FROM Y WHERE Z = :HOST-A END-EXEC"
    ex = Db2SqlExtractor(use_sqlglot=True)
    blocks = ex.extract_sql_blocks(cobol)
    assert blocks[0].host_variables
    assert blocks[0].host_variables[0]["name"] == "HOST-A"
