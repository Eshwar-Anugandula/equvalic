#!/usr/bin/env python3
"""
Analyze why the remaining 10 programs are failing.
Check parse errors for each program using the latest artifacts.
"""

import os
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / 'backend_engine_cbl_java'))

from parsers.antlr_proleap_parser_wrapper import AntlrProleapParserWrapper
from config.config_loader import get_config_loader

# Failing programs from latest run (6b1c1999)
FAILING_PROGRAMS = [
    'CKPRST', 'DB2ERR', 'DB2RECV', 'ERRHNDL', 'INQHIST',
    'PRCSEQ00', 'RPTAUD00', 'RPTPOS00', 'RPTSTA00', 'UTLVAL00'
]

ARTIFACTS_DIR = "/Users/raghav/Downloads/code_wiki_artifacts_6b1c1999-8f33-4597-98db-a05994863ff9/analysis"

def analyze_program(program_name):
    """Analyze why a program is failing."""
    print(f"\n{'='*70}")
    print(f"Analyzing: {program_name}")
    print(f"{'='*70}")
    
    preprocessed_dir = Path(ARTIFACTS_DIR) / f"batch_{program_name}" / "preprocessed"
    preprocessed_file = preprocessed_dir / f"{program_name}_preprocessed.cbl"
    
    if not preprocessed_file.exists():
        print(f"  Preprocessed file not found: {preprocessed_file}")
        return
    
    print(f"  Preprocessed file: {preprocessed_file}")
    
    try:
        config = get_config_loader().load_config()
        parser = AntlrProleapParserWrapper(config)
        
        result = parser.parse_cobol_file(str(preprocessed_file))
        
        if result.get('success'):
            print(f"  PARSE SUCCESS (unexpected!)")
            print(f"  AST nodes: {len(result.get('ast', {}).get('children', []))}")
        else:
            errors = result.get('metadata', {}).get('errors', [])
            if errors:
                print(f"  PARSE FAILED - {len(errors)} error(s):")
                for i, error in enumerate(errors[:5], 1):
                    line = error.get('line', '?')
                    msg = error.get('message', 'unknown')
                    print(f"    Error {i}: Line {line}: {msg}")
                if len(errors) > 5:
                    print(f"    ... and {len(errors) - 5} more errors")
            else:
                print(f"  PARSE FAILED - no error details")
    
    except Exception as e:
        print(f"  Exception: {e}")
        import traceback
        traceback.print_exc()

def main():
    print("="*70)
    print(f"ANALYZING 10 REMAINING FAILURES (artifacts: 6b1c1999)")
    print("="*70)
    
    for program in FAILING_PROGRAMS:
        analyze_program(program)
    
    print(f"\n{'='*70}")
    print("ANALYSIS COMPLETE")
    print(f"{'='*70}")

if __name__ == "__main__":
    main()
