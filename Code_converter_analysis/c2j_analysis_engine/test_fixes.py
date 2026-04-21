#!/usr/bin/env python3
"""
Test preprocessor fixes against the 10 failing programs.
Runs preprocessor on ORIGINAL source files, then parses the result.
"""
import sys, os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'backend_engine_cbl_java'))

from parsers.antlr_proleap_parser_wrapper import AntlrProleapParserWrapper
from config.config_loader import get_config_loader
import importlib.util

INPUT_DIR = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2"

# Map program names to their source file paths
FAILING_PROGRAMS = {
    'CKPRST': 'src/programs/batch/CKPRST.cbl',
    'DB2ERR': 'src/programs/common/DB2ERR.cbl',
    'DB2RECV': 'src/programs/online/DB2RECV.cbl',
    'ERRHNDL': 'src/programs/online/ERRHNDL.cbl',
    'INQHIST': 'src/programs/online/INQHIST.cbl',
    'PRCSEQ00': 'src/programs/batch/PRCSEQ00.cbl',
    'RPTAUD00': 'src/programs/batch/RPTAUD00.cbl',
    'RPTPOS00': 'src/programs/batch/RPTPOS00.cbl',
    'RPTSTA00': 'src/programs/batch/RPTSTA00.cbl',
    'UTLVAL00': 'src/programs/utility/UTLVAL00.cbl',
}

def run_program_test(name, rel_path):
    src = os.path.join(INPUT_DIR, rel_path)
    if not os.path.exists(src):
        print(f"  SOURCE NOT FOUND: {src}")
        return False

    # Load preprocessor
    antlr_tools = Path('backend_engine_cbl_java/parsers/Antler-proleap_parser/tools')
    pp_path = antlr_tools / 'cobol_preprocessor.py'
    spec = importlib.util.spec_from_file_location('pp', pp_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pp = mod.CobolPreprocessor()

    with open(src) as f:
        code = f.read()

    expanded = pp.preprocess(code, src)

    # Now parse
    config = get_config_loader().load_config()
    parser = AntlrProleapParserWrapper(config)

    # Write expanded to temp file for parser
    tmp = f'/tmp/test_{name}_preprocessed.cbl'
    with open(tmp, 'w') as f:
        f.write(expanded)

    result = parser.parse_cobol_file(tmp)
    success = result.get('success', False)

    if success:
        print(f"  ✅ PASS")
    else:
        errors = result.get('metadata', {}).get('errors', [])
        if errors:
            err = errors[0]
            print(f"  ❌ FAIL - Line {err.get('line','?')}: {err.get('message','?')[:80]}")
        else:
            print(f"  ❌ FAIL - no details")
    return success

def main():
    print("=" * 60)
    print("TESTING PREPROCESSOR FIXES ON ORIGINAL SOURCE FILES")
    print("=" * 60)

    passed = 0
    failed = 0
    for name, rel_path in sorted(FAILING_PROGRAMS.items()):
        print(f"\n{name}:")
        if run_program_test(name, rel_path):
            passed += 1
        else:
            failed += 1

    print(f"\n{'=' * 60}")
    print(f"RESULTS: {passed} passed, {failed} failed out of {passed + failed}")
    print(f"{'=' * 60}")

if __name__ == "__main__":
    main()
