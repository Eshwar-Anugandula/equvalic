#!/usr/bin/env python3
"""
Test script for COBOL SQL Preprocessing Fixes

Tests the unified preprocessor handling:
1. COBOL Comments (Col 7 = '*') - should be skipped
2. Page breaks (Col 7 = '/') - should be skipped  
3. Line Continuations (Col 7 = '-') - should be stitched
4. SQL Comments ('--') - should be stripped per-line
5. Sequence Numbers (Cols 1-6) - should be stripped
6. EXECUTE IMMEDIATE - should be detected as valid SQL
7. Disabled SQL (*XEC SQL) - should NOT be detected

Run from: backend_engine_cbl_java directory
Usage: python test_preprocessing_fixes.py
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'parsers', 'Antler-proleap_parser', 'tools'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cobol_preprocessor import CobolPreprocessor
from core.sql_extractor import SQLExtractor
from pathlib import Path
import tempfile

class TestColors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    RESET = '\033[0m'
    BOLD = '\033[1m'

def print_result(test_name: str, passed: bool, details: str = ""):
    status = f"{TestColors.GREEN}✓ PASS{TestColors.RESET}" if passed else f"{TestColors.RED}✗ FAIL{TestColors.RESET}"
    print(f"  {status} {test_name}")
    if details and not passed:
        print(f"         {TestColors.YELLOW}{details}{TestColors.RESET}")

def print_sql(sql_text: str, sql_type: str = "", variables: list = None):
    """Print the extracted SQL query in a formatted box"""
    print(f"  {TestColors.YELLOW}📝 SQL Query:{TestColors.RESET}")
    print(f"     Type: {sql_type}")
    print(f"     SQL:  {sql_text}")
    if variables:
        print(f"     Vars: {', '.join(variables)}")

def run_tests():
    print(f"\n{TestColors.BOLD}=== COBOL Preprocessing Test Suite ==={TestColors.RESET}\n")
    
    samples_dir = Path(__file__).parent.parent / "samples_for_testing"
    
    tests_passed = 0
    tests_failed = 0
    
    # Test 1: String Continuation (sql_bad1)
    print(f"{TestColors.BOLD}Test 1: String Continuation (sql_bad1){TestColors.RESET}")
    test_file = samples_dir / "sql_bad1" / "sql1.cbl"
    if test_file.exists():
        try:
            result = preprocess_and_extract(test_file)
            sql_text = result.get('sql_text', '')
            has_artifacts = '- -' in sql_text or "'-'" in sql_text
            passed = not has_artifacts and len(sql_text) > 0
            print_result("Continuation artifacts removed", passed, f"SQL: {sql_text[:100]}...")
            print_sql(sql_text, result.get('sql_type', ''), result.get('variables', []))
            tests_passed += 1 if passed else 0
            tests_failed += 0 if passed else 1
        except Exception as e:
            print_result("Continuation test", False, str(e))
            tests_failed += 1
    else:
        print_result("sql_bad1 file exists", False, f"File not found: {test_file}")
        tests_failed += 1
    
    # Test 2: COBOL + SQL Comments (sql_bad2)
    print(f"\n{TestColors.BOLD}Test 2: COBOL + SQL Comments (sql_bad2){TestColors.RESET}")
    test_file = samples_dir / "sql_bad2" / "sql2.cbl"
    if test_file.exists():
        try:
            result = preprocess_and_extract(test_file)
            sql_text = result.get('sql_text', '')
            has_cobol_comment = "This line is a COBOL comment" in sql_text
            has_sql_comment = "This is a SQL comment" in sql_text
            has_where = "WHERE STATUS" in sql_text.upper()
            
            print_result("COBOL comment removed", not has_cobol_comment, f"Found COBOL comment" if has_cobol_comment else "")
            print_result("SQL -- comment removed", not has_sql_comment, f"Found SQL comment" if has_sql_comment else "")
            print_result("WHERE clause preserved", has_where, f"Missing WHERE" if not has_where else "")
            print_sql(sql_text, result.get('sql_type', ''), result.get('variables', []))
            tests_passed += (1 if not has_cobol_comment else 0) + (1 if not has_sql_comment else 0) + (1 if has_where else 0)
            tests_failed += (0 if not has_cobol_comment else 1) + (0 if not has_sql_comment else 1) + (0 if has_where else 1)
        except Exception as e:
            print_result("Comment removal test", False, str(e))
            tests_failed += 3
    else:
        print_result("sql_bad2 file exists", False, f"File not found: {test_file}")
        tests_failed += 1
    
    # Test 3: Indicator Variables + Sequence Numbers (sql_bad3)
    print(f"\n{TestColors.BOLD}Test 3: Indicator Variables + Sequence Numbers (sql_bad3){TestColors.RESET}")
    test_file = samples_dir / "sql_bad3" / "sql3.cbl"
    if test_file.exists():
        try:
            result = preprocess_and_extract(test_file)
            sql_text = result.get('sql_text', '')
            has_seq_nums = any(f"00{i}00" in sql_text for i in range(1, 12))
            has_fetch = "FETCH" in sql_text.upper()
            has_indicator = "HV-IND-PHONE" in sql_text
            
            print_result("Sequence numbers stripped", not has_seq_nums, f"Found seq nums: {sql_text[:50]}" if has_seq_nums else "")
            print_result("FETCH statement extracted", has_fetch, f"SQL: {sql_text[:80]}" if sql_text else "No SQL")
            print_result("Indicator variable present", has_indicator, "")
            print_sql(sql_text, result.get('sql_type', ''), result.get('variables', []))
            tests_passed += (1 if not has_seq_nums else 0) + (1 if has_fetch else 0) + (1 if has_indicator else 0)
            tests_failed += (0 if not has_seq_nums else 1) + (0 if has_fetch else 1) + (0 if has_indicator else 1)
        except Exception as e:
            print_result("Sequence numbers test", False, str(e))
            tests_failed += 3
    else:
        print_result("sql_bad3 file exists", False, f"File not found: {test_file}")
        tests_failed += 1
    
    # Test 4: EXECUTE IMMEDIATE Dynamic SQL (sql_bad4)
    print(f"\n{TestColors.BOLD}Test 4: EXECUTE IMMEDIATE Dynamic SQL (sql_bad4){TestColors.RESET}")
    test_file = samples_dir / "sql_bad4" / "sql4.cbl"
    if test_file.exists():
        try:
            result = preprocess_and_extract(test_file)
            sql_text = result.get('sql_text', '')
            sql_type = result.get('sql_type', '')
            variables = result.get('variables', [])
            
            has_execute = "EXECUTE IMMEDIATE" in sql_text.upper()
            has_variable = "WS-QUERY-STR" in sql_text or "WS-QUERY-STR" in str(variables)
            
            print_result("EXECUTE IMMEDIATE detected", has_execute, f"SQL: {sql_text}" if sql_text else "No SQL found")
            print_result("Source variable extracted", has_variable, f"Variables: {variables}")
            print_sql(sql_text, sql_type, variables)
            tests_passed += (1 if has_execute else 0) + (1 if has_variable else 0)
            tests_failed += (0 if has_execute else 1) + (0 if has_variable else 1)
        except Exception as e:
            print_result("Dynamic SQL test", False, str(e))
            tests_failed += 2
    else:
        print_result("sql_bad4 file exists", False, f"File not found: {test_file}")
        tests_failed += 1
    
    # Test 5: Disabled SQL - *XEC SQL (sql_bad5)
    print(f"\n{TestColors.BOLD}Test 5: Disabled SQL - *XEC SQL (sql_bad5){TestColors.RESET}")
    test_file = samples_dir / "sql_bad5" / "sql5.cbl"
    if test_file.exists():
        try:
            result = preprocess_and_extract(test_file)
            sql_count = result.get('sql_count', 0)
            sql_text = result.get('sql_text', '')
            
            no_sql = sql_count == 0 or sql_text == ''
            no_drop = "DROP TABLE" not in sql_text.upper() if sql_text else True
            
            print_result("Commented SQL ignored (0 statements)", no_sql, f"Found {sql_count} SQL")
            print_result("DROP TABLE not extracted", no_drop, "Dangerous SQL extracted!" if not no_drop else "")
            if sql_text:
                print_sql(sql_text, result.get('sql_type', ''), result.get('variables', []))
            else:
                print(f"  {TestColors.YELLOW}📝 SQL Query: (none - as expected){TestColors.RESET}")
            tests_passed += (1 if no_sql else 0) + (1 if no_drop else 0)
            tests_failed += (0 if no_sql else 1) + (0 if no_drop else 1)
        except Exception as e:
            print_result("Disabled SQL test", False, str(e))
            tests_failed += 2
    else:
        print_result("sql_bad5 file exists", False, f"File not found: {test_file}")
        tests_failed += 1
    
    # Summary
    print(f"\n{TestColors.BOLD}=== Summary ==={TestColors.RESET}")
    total = tests_passed + tests_failed
    print(f"  Passed: {TestColors.GREEN}{tests_passed}/{total}{TestColors.RESET}")
    print(f"  Failed: {TestColors.RED}{tests_failed}/{total}{TestColors.RESET}")
    
    return tests_failed == 0

def preprocess_and_extract(test_file: Path) -> dict:
    """Preprocess a COBOL file and extract SQL statements"""
    
    with tempfile.TemporaryDirectory() as tmpdir:
        output_dir = Path(tmpdir)
        preprocessed_file = output_dir / f"{test_file.stem}_preprocessed.cbl"
        
        # Use the preprocessor directly
        preprocessor = CobolPreprocessor()
        
        # Read and preprocess
        with open(test_file, 'r') as f:
            source_code = f.read()
        
        # Preprocess
        preprocessed = preprocessor.preprocess(source_code, str(test_file))
        
        # Save preprocessed file
        with open(preprocessed_file, 'w') as f:
            f.write(preprocessed)
        
        # Extract SQL
        extractor = SQLExtractor()
        sql_statements = extractor.extract_from_preprocessed(preprocessed_file)
        
        # Return first SQL statement info
        if sql_statements:
            first_stmt = list(sql_statements.values())[0]
            return {
                'sql_count': len(sql_statements),
                'sql_text': first_stmt.original_sql if hasattr(first_stmt, 'original_sql') else str(first_stmt),
                'sql_type': first_stmt.sql_type if hasattr(first_stmt, 'sql_type') else '',
                'variables': first_stmt.host_variables if hasattr(first_stmt, 'host_variables') else []
            }
        else:
            return {
                'sql_count': 0,
                'sql_text': '',
                'sql_type': '',
                'variables': []
            }

if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
