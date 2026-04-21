#!/usr/bin/env python3
from tree_sitter import Language
from pathlib import Path

lib_path = Path('/app/build/cobol.so')
if not lib_path.exists():
    print(f"ERROR: Library not found: {lib_path}")
    exit(1)

print(f"Library exists: {lib_path}")
print(f"Size: {lib_path.stat().st_size} bytes")
print()

# Try different language names
for lang_name in ['COBOL', 'cobol', 'tree-sitter-cobol']:
    try:
        lang = Language(str(lib_path), lang_name)
        print(f"SUCCESS: Language loaded as '{lang_name}'")
        exit(0)
    except Exception as e:
        print(f"FAILED '{lang_name}': {type(e).__name__}: {e}")

print("ERROR: Could not load language with any name")
exit(1)

