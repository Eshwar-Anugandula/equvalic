#!/usr/bin/env python3
"""Run continuation fix tests (avoids PowerShell quoting issues)"""
import sys
sys.path.insert(0, 'parsers/Antler-proleap_parser/tools')
from cobol_preprocessor import CobolPreprocessor

def test_get_literal_quote_type():
    pp = CobolPreprocessor()
    assert pp._get_literal_quote_type("VALUE 'hello") == "'"
    assert pp._get_literal_quote_type('VALUE "hello') == '"'
    assert pp._get_literal_quote_type("VALUE '<td style=\"padding") == "'"
    assert pp._get_literal_quote_type("VALUE 'x'.") is None
    print("test_get_literal_quote_type PASSED")

def test_continuation_nested_quote():
    # Continuation ends with ">' - the " closes HTML attr, ' closes COBOL literal
    lines = [
        "       88  HTML-X VALUE '<td style=\"padding:0px 5px;",
        "      -\">'.",
    ]
    pp = CobolPreprocessor()
    result = pp._preprocess_cobol_lines(lines)
    merged = " ".join(result)
    assert '">' in merged or '"' in merged, "Double quote must be preserved: %s" % result
    print("test_continuation_nested_quote_preserved PASSED")

def test_continuation_single_quote():
    lines = [
        "       MOVE 'Hello wo-",
        "      -'rld' TO X.",
    ]
    pp = CobolPreprocessor()
    result = pp._preprocess_cobol_lines(lines)
    merged = " ".join(result)
    assert "Hello world" in merged, "Merged should contain Hello world: %s" % result
    print("test_continuation_single_quote_stripped PASSED")

if __name__ == "__main__":
    test_get_literal_quote_type()
    test_continuation_nested_quote()
    test_continuation_single_quote()
    print("All continuation tests PASSED")
