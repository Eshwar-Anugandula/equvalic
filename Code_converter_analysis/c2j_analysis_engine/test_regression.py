#!/usr/bin/env python3
"""
Regression test: verify ALL 42 programs parse successfully with the new preprocessor fixes.
"""
import sys, os, glob
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'backend_engine_cbl_java'))

from parsers.antlr_proleap_parser_wrapper import AntlrProleapParserWrapper
from config.config_loader import get_config_loader
import importlib.util

INPUT_DIR = "/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2"

def find_all_programs():
    """Find all .cbl files in the input directory."""
    programs = {}
    for cbl_file in glob.glob(f"{INPUT_DIR}/src/programs/**/*.cbl", recursive=True):
        name = Path(cbl_file).stem
        programs[name] = cbl_file
    return programs

def run_program_test(name, src_path):
    antlr_tools = Path('backend_engine_cbl_java/parsers/Antler-proleap_parser/tools')
    pp_path = antlr_tools / 'cobol_preprocessor.py'
    spec = importlib.util.spec_from_file_location('pp', pp_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pp = mod.CobolPreprocessor()

    with open(src_path) as f:
        code = f.read()

    expanded = pp.preprocess(code, src_path)

    config = get_config_loader().load_config()
    parser = AntlrProleapParserWrapper(config)

    tmp = f'/tmp/test_{name}_preprocessed.cbl'
    with open(tmp, 'w') as f:
        f.write(expanded)

    result = parser.parse_cobol_file(tmp)
    return result.get('success', False), result.get('metadata', {}).get('errors', [])

def main():
    programs = find_all_programs()
    print(f"Found {len(programs)} programs")
    print("=" * 60)

    passed = 0
    failed = 0
    failures = []

    for name in sorted(programs.keys()):
        success, errors = run_program_test(name, programs[name])
        if success:
            passed += 1
            print(f"  ✅ {name}")
        else:
            failed += 1
            err_msg = errors[0].get('message', '?')[:60] if errors else '?'
            print(f"  ❌ {name}: {err_msg}")
            failures.append(name)

    print(f"\n{'=' * 60}")
    print(f"RESULTS: {passed}/{passed + failed} passed")
    if failures:
        print(f"FAILURES: {', '.join(failures)}")
    print(f"{'=' * 60}")

if __name__ == "__main__":
    main()
