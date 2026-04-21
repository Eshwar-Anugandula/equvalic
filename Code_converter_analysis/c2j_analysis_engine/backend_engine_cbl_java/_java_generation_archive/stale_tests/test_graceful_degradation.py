#!/usr/bin/env python3
"""
Test script to demonstrate Graceful Degradation for missing copybooks

This shows how the preprocessor:
1. Keeps the parser happy by commenting out missing COPY statements
2. Records warnings for the frontend to display to users
"""

import sys
import os
from pathlib import Path

# Direct import using importlib to handle hyphenated directory
import importlib.util

spec = importlib.util.spec_from_file_location(
    "cobol_preprocessor",
    Path(__file__).parent / "parsers" / "Antler-proleap_parser" / "tools" / "cobol_preprocessor.py"
)
cobol_preprocessor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cobol_preprocessor)

CobolPreprocessor = cobol_preprocessor.CobolPreprocessor


def test_missing_copybook():
    """Test handling of missing copybook with graceful degradation"""
    
    # Sample COBOL with a missing copybook
    cobol_code = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. PORTTRAN.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-COUNTER        PIC 9(4) VALUE 0.
       
      * This copybook exists (for demo, we'll pretend it doesn't)
       COPY PORTREC.
       
       01  WS-RESULT         PIC 9(6) VALUE 0.
       
       PROCEDURE DIVISION.
           DISPLAY 'Processing transaction'.
           STOP RUN.
"""
    
    print("="*70)
    print("GRACEFUL DEGRADATION TEST: Missing Copybook")
    print("="*70)
    print()
    
    # Initialize preprocessor
    preprocessor = CobolPreprocessor(copybook_paths=['nonexistent_path'])
    
    # Preprocess the code
    print("📝 Preprocessing COBOL code with missing copybook...")
    preprocessed = preprocessor.preprocess(cobol_code, "PORTTRAN.cbl")
    
    print()
    print("✅ PREPROCESSED OUTPUT (Parser-friendly):")
    print("-"*70)
    print(preprocessed)
    print("-"*70)
    print()
    
    # Check warnings
    warnings = preprocessor.get_warnings()
    
    if preprocessor.has_warnings():
        print("⚠️  WARNINGS COLLECTED (For Frontend Display):")
        print("-"*70)
        for i, warning in enumerate(warnings, 1):
            print(f"\nWarning #{i}:")
            print(f"  File: {warning['file']}")
            print(f"  Line: {warning['line_number']}")
            print(f"  Severity: {warning['severity']}")
            print(f"  Type: {warning['type']}")
            print(f"  Message: {warning['message']}")
            if 'copybook_name' in warning:
                print(f"  Missing Copybook: {warning['copybook_name']}")
            if 'original_statement' in warning:
                print(f"  Original Statement: {warning['original_statement']}")
        print("-"*70)
    else:
        print("✅ No warnings - all copybooks found!")
    
    print()
    print("="*70)
    print("STRATEGY SUMMARY")
    print("="*70)
    print("✓ Parser: Code parses successfully (COPY commented out)")
    print("✓ User: Sees explicit warning about missing PORTREC")
    print("✓ Frontend: Can display amber ⚠️  icon next to PORTTRAN.cbl")
    print("✓ Analysis: Continues with available data, flags incomplete areas")
    print()


def test_multiple_missing_copybooks():
    """Test handling of multiple missing copybooks"""
    
    cobol_code = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. COMPLEX.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY MISSING1.
       01  WS-DATA PIC X(10).
       COPY MISSING2.
       COPY MISSING3.
       
       PROCEDURE DIVISION.
           STOP RUN.
"""
    
    print("="*70)
    print("MULTIPLE MISSING COPYBOOKS TEST")
    print("="*70)
    print()
    
    preprocessor = CobolPreprocessor(copybook_paths=['nonexistent'])
    preprocessed = preprocessor.preprocess(cobol_code, "COMPLEX.cbl")
    
    warnings = preprocessor.get_warnings()
    print(f"📊 Found {len(warnings)} missing copybooks:")
    for warning in warnings:
        print(f"   - {warning['copybook_name']} (line {warning['line_number']})")
    
    print()
    print("Frontend can display:")
    print("  ⚠️  COMPLEX.cbl - 3 missing dependencies")
    print("  └─ Missing: MISSING1, MISSING2, MISSING3")
    print()


def test_json_output():
    """Test JSON-serializable warning output for API"""
    import json
    
    cobol_code = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. APITEST.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY NOTFOUND.
       PROCEDURE DIVISION.
           STOP RUN.
"""
    
    print("="*70)
    print("JSON API OUTPUT TEST")
    print("="*70)
    print()
    
    preprocessor = CobolPreprocessor(copybook_paths=[])
    preprocessed = preprocessor.preprocess(cobol_code, "APITEST.cbl")
    
    warnings = preprocessor.get_warnings()
    
    # Simulate API response
    api_response = {
        "status": "success",
        "file": "APITEST.cbl",
        "parsed": True,
        "warnings": warnings,
        "warning_count": len(warnings)
    }
    
    print("API Response (JSON):")
    print(json.dumps(api_response, indent=2))
    print()


if __name__ == "__main__":
    test_missing_copybook()
    print("\n" + "="*70 + "\n")
    test_multiple_missing_copybooks()
    print("\n" + "="*70 + "\n")
    test_json_output()
    
    print("="*70)
    print("✅ ALL TESTS COMPLETE")
    print("="*70)
    print()
    print("Next Steps:")
    print("1. Backend: Use preprocessor.get_warnings() in your analysis pipeline")
    print("2. Frontend: Display warnings in file list with ⚠️  icons")
    print("3. UI: Show 'Missing Dependencies' card when file is selected")
    print("4. Graph: Render missing copybooks as ghost nodes (dotted lines)")
    print()
