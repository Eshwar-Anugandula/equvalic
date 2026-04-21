#!/usr/bin/env python3
"""Verify CBSTM03A parses successfully after percent-in-literals preprocessor fix."""
import sys
from pathlib import Path

# Add backend root to path
BACKEND_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_ROOT))

# CBSTM03A source path (use existing carddemo output)
CBSTM03A_SOURCE = (
    BACKEND_ROOT
    / "output"
    / "aws-mainframe-modernization-carddemo-main"
    / "sources"
    / "aws-mainframe-modernization-carddemo-main"
    / "app"
    / "cbl"
    / "CBSTM03A.CBL"
)

def main():
    if not CBSTM03A_SOURCE.exists():
        print(f"CBSTM03A source not found at {CBSTM03A_SOURCE}")
        print("Skipping verification (project may not be analyzed yet)")
        return 0

    from modules.analysis.services.parser_service import ParserService

    parser_service = ParserService(parser_id="antlr_proleap")
    parser = parser_service.parser
    result = parser.parse_cobol_file(str(CBSTM03A_SOURCE))

    if result.get("success") and result.get("ast"):
        print("VERIFICATION PASSED: CBSTM03A parses successfully")
        return 0
    else:
        error = result.get("metadata", {}).get("error", "Unknown error")
        print(f"VERIFICATION FAILED: CBSTM03A parse error: {error}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
