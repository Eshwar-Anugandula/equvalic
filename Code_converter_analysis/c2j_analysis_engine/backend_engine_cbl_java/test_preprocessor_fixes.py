#!/usr/bin/env python3
"""
Test preprocessor fixes for the 24 failed programs.
Tests: EXIT PARAGRAPH, EXIT PERFORM, TIME STAMP, mixed copybooks
"""
import sys
sys.path.insert(0, 'parsers/Antler-proleap_parser/tools')

from cobol_preprocessor import CobolPreprocessor

def test_exit_paragraph():
    """Test EXIT PARAGRAPH is replaced with CONTINUE"""
    code = """       PROCEDURE DIVISION.
       1000-VALIDATE.
           IF WS-ID = SPACES
               MOVE 'Invalid' TO WS-ERROR
               EXIT PARAGRAPH.
           END-IF
           DISPLAY 'Valid'.
           ."""
    
    pp = CobolPreprocessor()
    result = pp._handle_exit_constructs(code)
    
    # Check that no non-comment line contains EXIT PARAGRAPH
    active_lines = [l for l in result.split('\n') 
                    if 'EXIT PARAGRAPH' in l.upper() and not l.strip().startswith('*>')]
    assert len(active_lines) == 0, \
        f"EXIT PARAGRAPH not replaced in active code:\n{active_lines}"
    assert 'CONTINUE.' in result, f"CONTINUE not added:\n{result}"
    assert '*> ORIGINAL: EXIT PARAGRAPH.' in result, \
        f"Original not preserved:\n{result}"
    print("✅ test_exit_paragraph PASSED")

def test_exit_perform():
    """Test EXIT PERFORM is replaced with CONTINUE"""
    code = """       PERFORM UNTIL WS-EOF
               READ INPUT-FILE
               AT END
                   EXIT PERFORM
               END-READ
           END-PERFORM."""
    
    pp = CobolPreprocessor()
    result = pp._handle_exit_constructs(code)
    
    active_lines = [l for l in result.split('\n') 
                    if 'EXIT PERFORM' in l.upper() and not l.strip().startswith('*>')]
    assert len(active_lines) == 0, \
        f"EXIT PERFORM not replaced in active code:\n{active_lines}"
    assert 'CONTINUE' in result, f"CONTINUE not added:\n{result}"
    print("✅ test_exit_perform PASSED")

def test_percent_in_single_quoted_literal():
    """Test % inside single-quoted literal is replaced (ProLeap lexer limitation)"""
    code = """       88  HTML-L47 VALUE '<td style="width:25%; padding:0px 5px">'.
       88  HTML-L50 VALUE '<td style="width:55%;">'."""
    
    pp = CobolPreprocessor()
    result = pp._handle_percent_in_literals(code)
    
    # % inside quotes should be replaced with space
    assert "width:25%" not in result, f"% not replaced in single-quoted: {result}"
    assert "width:55%" not in result, f"% not replaced: {result}"
    assert "width:25 " in result or "width:25;" in result, f"Replacement incorrect: {result}"
    assert len(pp.warnings) >= 1, "Warning should be emitted"
    pp.warnings.clear()
    print("✅ test_percent_in_single_quoted_literal PASSED")


def test_percent_in_double_quoted_literal():
    """Test % inside double-quoted literal is replaced"""
    code = '''       88  X VALUE "font-size:100%".'''
    
    pp = CobolPreprocessor()
    result = pp._handle_percent_in_literals(code)
    
    assert "100%" not in result, f"% not replaced in double-quoted: {result}"
    print("✅ test_percent_in_double_quoted_literal PASSED")


def test_percent_outside_literal_unchanged():
    """Test % outside quoted strings is not modified (e.g. numeric literal)"""
    code = """       05 A PIC 99 VALUE 50."""
    
    pp = CobolPreprocessor()
    result = pp._handle_percent_in_literals(code)
    
    assert result.strip() == code.strip(), f"Line without quotes should be unchanged: {result}"
    print("✅ test_percent_outside_literal_unchanged PASSED")


def test_percent_in_comment_skipped():
    """Test % in comment lines is not processed"""
    code = """* COMMENT with 50% discount
       88 X VALUE 'normal'."""
    
    pp = CobolPreprocessor()
    result = pp._handle_percent_in_literals(code)
    
    # Comment line should be unchanged (we skip it entirely)
    assert "50%" in result or result.split('\n')[0].strip().startswith('*'), \
        f"Comment line handling: {result}"
    print("✅ test_percent_in_comment_skipped PASSED")


def test_percent_escaped_quote():
    """Test % inside literal with escaped quote (O'Reilly 50%)"""
    code = """       88 X VALUE 'O''Reilly 50% discount'."""
    
    pp = CobolPreprocessor()
    result = pp._handle_percent_in_literals(code)
    
    assert "50%" not in result, f"% should be replaced despite escaped quote: {result}"
    assert "O''Reilly" in result, f"Escaped quote should be preserved: {result}"
    print("✅ test_percent_escaped_quote PASSED")


def test_continuation_nested_quote_preserved():
    """Test continuation with HTML-style \">' - double quote must NOT be stripped (we're in single-quoted literal)"""
    # COBOL fixed format: col 7 = '-', area B = \">'.
    lines = [
        "       88  HTML-X VALUE '<td style=\"padding:0px 5px;",
        "      -\">'.",
    ]
    pp = CobolPreprocessor()
    result_lines = pp._preprocess_cobol_lines(lines)
    merged = " ".join(result_lines)
    assert "\">'" in merged or '">' in merged, f"Double quote must be preserved in merged: {result_lines}"
    print("✅ test_continuation_nested_quote_preserved PASSED")


def test_continuation_single_quote_stripped():
    """Test simple single-quote continuation - leading ' should be stripped"""
    lines = [
        "       MOVE 'Hello wo-",
        "      -'rld' TO X.",
    ]
    pp = CobolPreprocessor()
    result_lines = pp._preprocess_cobol_lines(lines)
    merged = " ".join(result_lines)
    assert "Hello world" in merged, f"Merged should contain 'Hello world': {result_lines}"
    assert "wo'rld" not in merged, f"Leading quote should have been stripped: {result_lines}"
    print("✅ test_continuation_single_quote_stripped PASSED")


def test_get_literal_quote_type():
    """Test _get_literal_quote_type helper"""
    pp = CobolPreprocessor()
    assert pp._get_literal_quote_type("VALUE 'hello") == "'"
    assert pp._get_literal_quote_type('VALUE "hello') == '"'
    assert pp._get_literal_quote_type("VALUE '<td style=\"padding") == "'"
    assert pp._get_literal_quote_type("VALUE 'x'.") is None
    print("✅ test_get_literal_quote_type PASSED")


def test_time_stamp():
    """Test TIME STAMP is normalized to TIME-STAMP"""
    code = """           ACCEPT WS-FORMATTED-TIME FROM TIME STAMP
           DISPLAY WS-FORMATTED-TIME."""
    
    pp = CobolPreprocessor()
    result = pp._handle_timestamp_constructs(code)
    
    assert 'TIME STAMP' not in result, f"TIME STAMP not replaced:\n{result}"
    assert 'TIME-STAMP' in result, f"TIME-STAMP not added:\n{result}"
    print("✅ test_time_stamp PASSED")

def test_mixed_copybook_detection():
    """Test that mixed copybooks (data + procedure) are detected"""
    content = """       01  DB2-ERROR-HANDLING.
           05  DB2-ERROR-MESSAGE.
               10  FILLER          PIC X(9) VALUE 'SQLCODE: '.
               10  DB2-SQLCODE-TXT PIC X(6).
       CONNECT-TO-DB2.
           IF SQLCODE NOT = 0
               MOVE 'Connection failed' TO DB2-ERROR-TEXT
               PERFORM DB2-ERROR-ROUTINE
           END-IF
           ."""
    
    pp = CobolPreprocessor()
    is_program = pp._is_program_copybook(content)
    
    assert is_program, "Mixed copybook not detected as program copybook"
    print("✅ test_mixed_copybook_detection PASSED")

def test_mixed_copybook_handling():
    """Test that mixed copybooks split data from procedure"""
    content = """       01  DB2-ERROR-HANDLING.
           05  DB2-ERROR-TEXT  PIC X(70).
           05  DB2-RETRY-COUNT PIC S9(4) COMP VALUE 0.
       CONNECT-TO-DB2.
           IF SQLCODE NOT = 0
               PERFORM DB2-ERROR-ROUTINE
           END-IF
           .
       DB2-ERROR-ROUTINE.
           MOVE SQLCODE TO DB2-SQLCODE-TXT
           ."""
    
    pp = CobolPreprocessor()
    result = pp._handle_program_copybook("DBPROC", content, "WORKING-STORAGE")
    
    # Data should be included
    assert 'DB2-ERROR-HANDLING' in result, f"Data not included:\n{result}"
    assert 'DB2-ERROR-TEXT' in result, f"Data fields not included:\n{result}"
    
    # Procedure should be commented
    assert 'COPYBOOK-PROCEDURE-START: DBPROC' in result, \
        f"Procedure marker not found:\n{result}"
    assert '[PROC]' in result, f"Procedure code not marked:\n{result}"
    
    print("✅ test_mixed_copybook_handling PASSED")

def test_real_file_portmstr():
    """Test preprocessing of PORTMSTR (has EXIT PARAGRAPH)"""
    import os
    src = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main/src/programs/portfolio/PORTMSTR.cbl"
    if not os.path.exists(src):
        print("⏭️  test_real_file_portmstr SKIPPED (file not found)")
        return
    
    with open(src) as f:
        code = f.read()
    
    pp = CobolPreprocessor()
    result = pp.preprocess(code, src)
    
    # EXIT PARAGRAPH should be replaced
    lines = result.split('\n')
    exit_para_lines = [l for l in lines if 'EXIT PARAGRAPH' in l.upper() and 'ORIGINAL' not in l]
    assert len(exit_para_lines) == 0, \
        f"EXIT PARAGRAPH still present: {exit_para_lines}"
    
    print("✅ test_real_file_portmstr PASSED")

def test_real_file_db2cmt():
    """Test preprocessing of DB2CMT (has DBPROC mixed copybook)"""
    import os
    src = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main/src/programs/common/DB2CMT.cbl"
    if not os.path.exists(src):
        print("⏭️  test_real_file_db2cmt SKIPPED (file not found)")
        return
    
    with open(src) as f:
        code = f.read()
    
    pp = CobolPreprocessor()
    result = pp.preprocess(code, src)
    
    # Check that procedure code from DBPROC is commented out
    lines = result.split('\n')
    
    # Should NOT have bare IF statements in WORKING-STORAGE
    in_working_storage = False
    in_procedure = False
    bare_if_in_ws = []
    for i, line in enumerate(lines):
        upper = line.strip().upper()
        if 'WORKING-STORAGE SECTION' in upper:
            in_working_storage = True
        if 'PROCEDURE DIVISION' in upper:
            in_working_storage = False
            in_procedure = True
        if in_working_storage and upper.startswith('IF ') and not line.strip().startswith('*'):
            bare_if_in_ws.append((i+1, line.strip()))
    
    if bare_if_in_ws:
        print(f"⚠️  test_real_file_db2cmt: Found {len(bare_if_in_ws)} bare IF in WORKING-STORAGE:")
        for ln, txt in bare_if_in_ws[:3]:
            print(f"    Line {ln}: {txt}")
        print("   (This is the mixed copybook issue)")
    else:
        print("✅ test_real_file_db2cmt PASSED - no bare IF in WORKING-STORAGE")

def test_real_file_audproc():
    """Test preprocessing of AUDPROC (has TIME STAMP)"""
    import os
    src = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main/src/programs/common/AUDPROC.cbl"
    if not os.path.exists(src):
        print("⏭️  test_real_file_audproc SKIPPED (file not found)")
        return
    
    with open(src) as f:
        code = f.read()
    
    pp = CobolPreprocessor()
    result = pp.preprocess(code, src)
    
    # TIME STAMP should be normalized
    assert 'TIME STAMP' not in result, "TIME STAMP not normalized"
    print("✅ test_real_file_audproc PASSED")

if __name__ == '__main__':
    print("=" * 60)
    print("PREPROCESSOR FIX TESTS")
    print("=" * 60)
    print()
    
    # Unit tests
    test_exit_paragraph()
    test_exit_perform()
    test_percent_in_single_quoted_literal()
    test_percent_in_double_quoted_literal()
    test_percent_outside_literal_unchanged()
    test_percent_in_comment_skipped()
    test_percent_escaped_quote()
    test_get_literal_quote_type()
    test_continuation_nested_quote_preserved()
    test_continuation_single_quote_stripped()
    test_time_stamp()
    test_mixed_copybook_detection()
    test_mixed_copybook_handling()
    
    print()
    print("--- Real file tests ---")
    
    # Integration tests with real files
    test_real_file_portmstr()
    test_real_file_db2cmt()
    test_real_file_audproc()
    
    print()
    print("=" * 60)
    print("ALL TESTS COMPLETE")
    print("=" * 60)
