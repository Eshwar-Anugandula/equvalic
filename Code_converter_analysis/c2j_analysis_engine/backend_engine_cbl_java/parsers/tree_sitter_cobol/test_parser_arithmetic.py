#!/usr/bin/env python3
"""
Test the tree-sitter COBOL parser on arithmetic statements
"""
import json
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# Try to use the service instead of direct parser
try:
    from services.tree_sitter_cobol_parser_service import TreeSitterCobolParserService
    USE_SERVICE = True
except ImportError:
    try:
        from parsers.tree_sitter_cobol.Cobol_parser_tree_sitter import parse_cobol_file
        USE_SERVICE = False
    except ImportError:
        print("ERROR: Neither parser service nor direct parser available")
        print("Please ensure tree_sitter is installed or Docker is available")
        sys.exit(1)

from core.ir_conversion import CobolIrBuilder

def test_parser_and_ir():
    """Test parser and IR generation on arithmetic COBOL code"""
    
    # Test file
    test_file = Path(__file__).parent / "test_arithmetic.cob"
    
    print("=" * 80)
    print("Testing Tree-sitter COBOL Parser on Arithmetic Statements")
    print("=" * 80)
    print(f"\nTest file: {test_file}")
    
    # Read the COBOL source
    with open(test_file, 'r', encoding='utf-8') as f:
        cobol_source = f.read()
    
    print("\nCOBOL Source Code:")
    print("-" * 80)
    print(cobol_source)
    print("-" * 80)
    
    # Step 1: Parse to AST
    print("\n" + "=" * 80)
    print("STEP 1: Parsing COBOL to AST")
    print("=" * 80)
    
    if USE_SERVICE:
        print("Using TreeSitterCobolParserService...")
        parser_service = TreeSitterCobolParserService()
        ast_result = parser_service.parse_cobol_file(
            str(test_file),
            source_format="FIXED",
            output_path=None,
            preprocess=True
        )
    else:
        print("Using direct parser...")
        ast_result = parse_cobol_file(str(test_file), output_file=None)
    
    if not ast_result.get('success'):
        print(f"ERROR: Parsing failed: {ast_result.get('error')}")
        metadata = ast_result.get('metadata', {})
        if 'error' in metadata:
            print(f"Error details: {metadata['error']}")
        if 'traceback' in ast_result:
            print(f"\nTraceback:\n{ast_result['traceback']}")
        return
    
    ast_json = ast_result.get('ast', {})
    
    print("✓ AST generated successfully")
    print(f"AST root type: {ast_json.get('type', 'unknown')}")
    
    # Save AST to file
    ast_output = test_file.parent / "test_arithmetic_ast.json"
    with open(ast_output, 'w', encoding='utf-8') as f:
        json.dump(ast_json, f, indent=2)
    print(f"✓ AST saved to: {ast_output}")
    
    # Step 2: Generate IR from AST
    print("\n" + "=" * 80)
    print("STEP 2: Generating IR from AST")
    print("=" * 80)
    
    try:
        builder = CobolIrBuilder()
        ir_program, dep_graph = builder.build(ast_json)
        
        print("✓ IR generated successfully")
        print(f"Program name: {ir_program.program_name}")
        print(f"Records: {len(ir_program.data_model.get('records', []))}")
        print(f"Paragraphs: {len(ir_program.control_flow.paragraphs)}")
        
        # Extract statements
        statements = []
        for para in ir_program.control_flow.paragraphs:
            for stmt in para.statements:
                statements.append({
                    'stype': stmt.stype,
                    'data': stmt.data
                })
        
        print(f"\nStatements found: {len(statements)}")
        
        # Display statements
        print("\n" + "-" * 80)
        print("Extracted Statements:")
        print("-" * 80)
        for i, stmt in enumerate(statements, 1):
            print(f"\nStatement {i}:")
            print(f"  Type: {stmt['stype']}")
            print(f"  Data: {json.dumps(stmt['data'], indent=4)}")
        
        # Save IR to file
        from core.ir_conversion import dataclass_to_dict
        ir_dict = dataclass_to_dict(ir_program)
        ir_output = test_file.parent / "test_arithmetic_ir.json"
        with open(ir_output, 'w', encoding='utf-8') as f:
            json.dump(ir_dict, f, indent=2, ensure_ascii=False)
        print(f"\n✓ IR saved to: {ir_output}")
        
        # Save dependency graph
        dep_dict = dataclass_to_dict(dep_graph)
        dep_output = test_file.parent / "test_arithmetic_dependency_graph.json"
        with open(dep_output, 'w', encoding='utf-8') as f:
            json.dump(dep_dict, f, indent=2, ensure_ascii=False)
        print(f"✓ Dependency graph saved to: {dep_output}")
        
        print("\n" + "=" * 80)
        print("Test completed successfully!")
        print("=" * 80)
        
    except Exception as e:
        print(f"\nERROR: IR generation failed: {e}")
        import traceback
        traceback.print_exc()
        return

if __name__ == '__main__':
    test_parser_and_ir()

