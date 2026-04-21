#!/usr/bin/env python3
"""
Generate IR from Docker-generated AST
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from core.ir_conversion import CobolIrBuilder, dataclass_to_dict

def generate_ir_from_docker_ast():
    """Generate IR from the Docker-generated AST"""
    
    ast_file = Path(__file__).parent / "test_arithmetic_ast_docker.json"
    
    print("=" * 80)
    print("Generating IR from Docker-generated AST")
    print("=" * 80)
    print(f"\nLoading AST from: {ast_file}")
    
    with open(ast_file, 'r', encoding='utf-8') as f:
        ast_data = json.load(f)
    
    # Extract the AST from the result structure
    ast_json = ast_data.get('ast', ast_data)
    
    print(f"AST root type: {ast_json.get('type', 'unknown')}")
    print(f"Has errors: {ast_data.get('metadata', {}).get('has_errors', False)}")
    
    # Generate IR
    print("\n" + "=" * 80)
    print("Generating IR...")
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
            print(f"\nParagraph: {para.name}")
            for stmt in para.statements:
                statements.append({
                    'stype': stmt.stype,
                    'data': stmt.data
                })
        
        print(f"\nTotal statements: {len(statements)}")
        
        # Display statements
        print("\n" + "-" * 80)
        print("Extracted Statements:")
        print("-" * 80)
        for i, stmt in enumerate(statements, 1):
            print(f"\nStatement {i}: {stmt['stype']}")
            data = stmt['data']
            for key, value in data.items():
                if key == 'raw':
                    continue
                if isinstance(value, (dict, list)):
                    print(f"  {key}: {json.dumps(value, indent=4)}")
                else:
                    print(f"  {key}: {value}")
        
        # Save IR
        ir_dict = dataclass_to_dict(ir_program)
        ir_output = Path(__file__).parent / "test_arithmetic_ir_docker.json"
        with open(ir_output, 'w', encoding='utf-8') as f:
            json.dump(ir_dict, f, indent=2, ensure_ascii=False)
        print(f"\n✓ IR saved to: {ir_output}")
        
        # Save dependency graph
        dep_dict = dataclass_to_dict(dep_graph)
        dep_output = Path(__file__).parent / "test_arithmetic_dep_docker.json"
        with open(dep_output, 'w', encoding='utf-8') as f:
            json.dump(dep_dict, f, indent=2, ensure_ascii=False)
        print(f"✓ Dependency graph saved to: {dep_output}")
        
        print("\n" + "=" * 80)
        print("✓ Test completed successfully!")
        print("=" * 80)
        
        return True
        
    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == '__main__':
    success = generate_ir_from_docker_ast()
    sys.exit(0 if success else 1)

