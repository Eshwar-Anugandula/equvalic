#!/usr/bin/env python3
"""
Test all failed programs to find actual parser errors
This will help us understand WHY programs are failing
"""

import sys
import os
import traceback
from pathlib import Path

# Add backend to path
sys.path.insert(0, 'backend_engine_cbl_java')

from config.config_loader import get_config_loader
from parsers.antlr_proleap_parser_wrapper import AntlrProleapParserWrapper

# Initialize parser
config_loader = get_config_loader()
config = config_loader.load_config()
parser = AntlrProleapParserWrapper(config)

# Base path to artifacts
ARTIFACTS_BASE = "/Users/raghav/Downloads/code_wiki_artifacts_392b0f37-4ea6-4a73-91b6-7f1f16f27217/analysis"

# Programs that failed (only have preprocessed files)
FAILED_PROGRAMS = [
    'AUDPROC',
    'CKPRST',
    'DB2CMT',
    'DB2CONN',
    'DB2ERR',
    'DB2RECV',
    'DB2STAT',
    'ERRHNDL',
    'ERRPROC',
    'HISTLD00',
    'INQHIST',
    'PORTADD',
    'PORTDEL',
    'PORTMSTR',
    'PORTTRAN',
    'PORTVALD',
    'PRCSEQ00',
    'RCVPRC00',
    'RPTAUD00',
    'RPTPOS00',
    'RPTSTA00',
    'UTLMON00',
    'UTLVAL00',
]

# Create errors directory
os.makedirs('parser_errors', exist_ok=True)

print("=" * 80)
print("PARSER ERROR ANALYSIS")
print("=" * 80)
print(f"Testing {len(FAILED_PROGRAMS)} failed programs")
print(f"Artifacts base: {ARTIFACTS_BASE}")
print("=" * 80)
print()

results = {
    'success': [],
    'failed': [],
    'not_found': []
}

error_categories = {}

for program in FAILED_PROGRAMS:
    # Find preprocessed file
    program_dir = f"batch_{program}"
    preprocessed_path = Path(ARTIFACTS_BASE) / program_dir / "preprocessed" / f"{program}_preprocessed.cbl"
    
    if not preprocessed_path.exists():
        print(f"⚠️  {program:15s} - Preprocessed file not found: {preprocessed_path}")
        results['not_found'].append(program)
        continue
    
    try:
        # Try to parse
        result = parser.parse_cobol_file(str(preprocessed_path))
        
        # Check if parsing was successful
        if result.get('success', False) and result.get('ast'):
            print(f"✅ {program:15s} - SUCCESS (unexpected!)")
            results['success'].append(program)
        else:
            # Parsing returned but failed
            error_msg = result.get('metadata', {}).get('error', 'Unknown error')
            print(f"❌ {program:15s} - ParseError: {error_msg[:60]}...")
            results['failed'].append(program)
            
            # Save error
            error_file = Path('parser_errors') / f"{program}_error.txt"
            with open(error_file, 'w') as f:
                f.write(f"Program: {program}\n")
                f.write(f"Preprocessed File: {preprocessed_path}\n")
                f.write(f"Error Type: ParseError\n")
                f.write(f"Error Message:\n{error_msg}\n\n")
                f.write("=" * 80 + "\n")
                f.write("Full Result:\n")
                f.write(str(result))
            
            # Categorize
            if 'ParseError' not in error_categories:
                error_categories['ParseError'] = []
            error_categories['ParseError'].append(program)
        
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e)
        
        # Extract first line of error for categorization
        error_first_line = error_msg.split('\n')[0] if '\n' in error_msg else error_msg
        
        print(f"❌ {program:15s} - {error_type}: {error_first_line[:60]}...")
        results['failed'].append(program)
        
        # Categorize error
        if error_type not in error_categories:
            error_categories[error_type] = []
        error_categories[error_type].append(program)
        
        # Save detailed error
        error_file = Path('parser_errors') / f"{program}_error.txt"
        with open(error_file, 'w') as f:
            f.write(f"Program: {program}\n")
            f.write(f"Preprocessed File: {preprocessed_path}\n")
            f.write(f"Error Type: {error_type}\n")
            f.write(f"Error Message:\n{error_msg}\n\n")
            f.write("=" * 80 + "\n")
            f.write("Full Traceback:\n")
            f.write(traceback.format_exc())

print()
print("=" * 80)
print("SUMMARY")
print("=" * 80)
print(f"✅ Success:   {len(results['success']):2d} programs")
print(f"❌ Failed:    {len(results['failed']):2d} programs")
print(f"⚠️  Not Found: {len(results['not_found']):2d} programs")
print()

if error_categories:
    print("=" * 80)
    print("ERROR CATEGORIES")
    print("=" * 80)
    for error_type, programs in sorted(error_categories.items(), key=lambda x: -len(x[1])):
        print(f"\n{error_type} ({len(programs)} programs):")
        for prog in programs:
            print(f"  - {prog}")

print()
print("=" * 80)
print(f"Detailed errors saved to: parser_errors/")
print("=" * 80)

# Save summary
with open('parser_errors/SUMMARY.txt', 'w') as f:
    f.write("PARSER ERROR ANALYSIS SUMMARY\n")
    f.write("=" * 80 + "\n\n")
    f.write(f"Total Programs Tested: {len(FAILED_PROGRAMS)}\n")
    f.write(f"Success: {len(results['success'])}\n")
    f.write(f"Failed: {len(results['failed'])}\n")
    f.write(f"Not Found: {len(results['not_found'])}\n\n")
    
    f.write("ERROR CATEGORIES:\n")
    f.write("-" * 80 + "\n")
    for error_type, programs in sorted(error_categories.items(), key=lambda x: -len(x[1])):
        f.write(f"\n{error_type} ({len(programs)} programs):\n")
        for prog in programs:
            f.write(f"  - {prog}\n")
    
    if results['success']:
        f.write("\n\nUNEXPECTED SUCCESSES:\n")
        f.write("-" * 80 + "\n")
        for prog in results['success']:
            f.write(f"  - {prog}\n")
    
    if results['not_found']:
        f.write("\n\nNOT FOUND:\n")
        f.write("-" * 80 + "\n")
        for prog in results['not_found']:
            f.write(f"  - {prog}\n")

print("\nDone! Check parser_errors/SUMMARY.txt for overview.")
