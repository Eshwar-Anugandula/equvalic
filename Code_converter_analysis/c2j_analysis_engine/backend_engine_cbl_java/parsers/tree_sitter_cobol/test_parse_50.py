#!/usr/bin/env python3
"""
Test script to parse test_50.cbl using tree-sitter parser
"""
import json
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from services.tree_sitter_cobol_parser_service import TreeSitterCobolParserService

def main():
    # Path to test file
    test_file = Path(__file__).parent / "test_50.cbl"
    
    if not test_file.exists():
        print(f"ERROR: Test file not found: {test_file}")
        return 1
    
    print(f"Testing tree-sitter parser with: {test_file.name}")
    print("=" * 60)
    
    # Initialize parser service
    parser_service = TreeSitterCobolParserService()
    
    # Check Docker availability
    docker_check = parser_service._check_docker_available()
    if not docker_check.get('available'):
        print(f"ERROR: Docker not available: {docker_check.get('error')}")
        return 1
    
    if not docker_check.get('image_exists'):
        print(f"ERROR: Docker image not found: {docker_check.get('error')}")
        return 1
    
    print(f"[OK] Docker available")
    print(f"[OK] Image exists")
    print()
    
    # Parse the file
    print("Parsing COBOL file...")
    result = parser_service.parse_cobol_file(
        str(test_file),
        source_format="VARIABLE",
        preprocess=True
    )
    
    if result.get('success'):
        print("[OK] Parsing successful!")
        
        ast = result.get('ast', {})
        metadata = result.get('metadata', {})
        
        print(f"\nAST Metadata:")
        print(f"  - Parser: {metadata.get('parser', 'unknown')}")
        print(f"  - Lines parsed: {metadata.get('lines_parsed', 'unknown')}")
        print(f"  - Has errors: {metadata.get('has_errors', 'unknown')}")
        
        # Check for divisions
        divisions_found = []
        if ast.get('identificationDivision'):
            divisions_found.append('IDENTIFICATION')
        if ast.get('environmentDivision'):
            divisions_found.append('ENVIRONMENT')
        if ast.get('dataDivision'):
            divisions_found.append('DATA')
        if ast.get('procedureDivision'):
            divisions_found.append('PROCEDURE')
        
        print(f"\nDivisions found: {', '.join(divisions_found) if divisions_found else 'None'}")
        
        # Save AST to file
        output_file = test_file.parent / f"{test_file.stem}_ast.json"
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2)
        
        print(f"\n[OK] AST saved to: {output_file}")
        
        return 0
    else:
        print("[ERROR] Parsing failed!")
        print(f"\nError: {result.get('metadata', {}).get('error', 'Unknown error')}")
        return 1

if __name__ == '__main__':
    sys.exit(main())

