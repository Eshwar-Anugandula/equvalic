#!/usr/bin/env python3
"""
Test ANTLR parser with preprocessor
"""
import sys
from pathlib import Path
from cobol_preprocessor import CobolPreprocessor

# Add generated directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / "parsers" / "antlr" / "generated"))

from antlr4 import InputStream, CommonTokenStream
from CobolLexer import CobolLexer
from CobolParser import CobolParser
from antlr4.error.ErrorListener import ErrorListener

class DetailedErrorListener(ErrorListener):
    def __init__(self):
        super().__init__()
        self.errors = []
    
    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        self.errors.append({
            "line": line,
            "column": column,
            "message": msg
        })

def run_file_with_preprocessor(cobol_file: str):
    """Test parsing a COBOL file with preprocessing"""
    print(f"\n{'='*70}")
    print(f"Testing: {Path(cobol_file).name}")
    print(f"{'='*70}")
    
    # Step 1: Read original file
    with open(cobol_file, 'r') as f:
        original_code = f.read()
    
    print(f"\n1. Original file size: {len(original_code)} bytes")
    
    # Step 2: Preprocess
    preprocessor = CobolPreprocessor(
        copybook_paths=[
            'copybooks',
            'cobol-enterprise-math/copybooks',
            '../cobol-enterprise-math/copybooks'
        ]
    )
    
    expanded_code = preprocessor.preprocess(original_code, cobol_file)
    print(f"2. Expanded file size: {len(expanded_code)} bytes")
    print(f"   Expansion: +{len(expanded_code) - len(original_code)} bytes")
    
    # Step 3: Parse with ANTLR
    input_stream = InputStream(expanded_code)
    lexer = CobolLexer(input_stream)
    error_listener = DetailedErrorListener()
    lexer.removeErrorListeners()
    lexer.addErrorListener(error_listener)
    
    token_stream = CommonTokenStream(lexer)
    parser = CobolParser(token_stream)
    parser.removeErrorListeners()
    parser.addErrorListener(error_listener)
    
    tree = parser.startRule()
    
    # Step 4: Report results
    if len(error_listener.errors) == 0:
        print(f"3. ✅ PARSE SUCCESS!")
        print(f"   Parse tree: {tree.__class__.__name__}")
        print(f"   Children: {tree.getChildCount()}")
    else:
        print(f"3. ❌ PARSE FAILED")
        print(f"   Errors: {len(error_listener.errors)}")
        for err in error_listener.errors[:3]:
            print(f"   - Line {err['line']}:{err['column']} - {err['message']}")
    
    return len(error_listener.errors) == 0

if __name__ == "__main__":
    # Test all sample files
    sample_files = [
        "samples/division-service.cbl",
        "samples/multiplication-service.cbl",
        "samples/sum-service.cbl",
        "samples/main-driver.cbl",
        "samples/sample.cbl"
    ]
    
    results = {}
    
    for sample_file in sample_files:
        if Path(sample_file).exists():
            success = run_file_with_preprocessor(sample_file)
            results[sample_file] = success
        else:
            print(f"\n⚠️  File not found: {sample_file}")
    
    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    
    success_count = sum(1 for v in results.values() if v)
    total_count = len(results)
    
    print(f"\nSuccess Rate: {success_count}/{total_count} ({success_count/total_count*100:.1f}%)")
    print("\nResults:")
    for file, success in results.items():
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"  {status} - {Path(file).name}")
    
    print(f"\n{'='*70}")
    if success_count == total_count:
        print("🎉 ALL FILES PARSED SUCCESSFULLY!")
    elif success_count > 0:
        print(f"✓ Improved from 20% to {success_count/total_count*100:.1f}%")
    else:
        print("⚠️  No improvement - check copybook paths")
    print(f"{'='*70}")
