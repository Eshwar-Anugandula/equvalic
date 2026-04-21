#!/usr/bin/env python3
"""
Test arithmetic statement parsing directly (without Docker)
Tests the normalization and IR generation logic
"""
import json
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from core.ir_conversion import CobolIrBuilder

def create_mock_ast_for_arithmetic():
    """Create a mock AST structure for the arithmetic statements"""
    
    # Create AST structure that mimics what tree-sitter would produce
    # after normalization
    ast = {
        "type": "startRule",
        "children": [
            {
                "type": "compilationUnit",
                "children": [
                    {
                        "type": "programUnit",
                        "name": "TEST-ARITHMETIC",
                        "children": [
                            {
                                "type": "identificationDivision",
                                "children": [
                                    {
                                        "type": "paragraphName",
                                        "children": [
                                            {
                                                "type": "cobolWord",
                                                "text": "PROGRAM-ID"
                                            }
                                        ]
                                    },
                                    {
                                        "type": "cobolWord",
                                        "text": "TEST-ARITHMETIC"
                                    }
                                ]
                            },
                            {
                                "type": "dataDivision",
                                "children": [
                                    {
                                        "type": "workingStorageSection",
                                        "children": [
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "WS-A"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            },
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "WS-X"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            },
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "WS-Y"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            },
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "WS-Z"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            },
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "B"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            },
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "C"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            },
                                            {
                                                "type": "dataDescriptionEntry",
                                                "children": [
                                                    {"type": "levelNumber", "text": "01"},
                                                    {"type": "dataName", "text": "A"},
                                                    {"type": "dataPictureClause", "text": "PIC 9(5)"}
                                                ]
                                            }
                                        ]
                                    }
                                ]
                            },
                            {
                                "type": "procedureDivision",
                                "children": [
                                    {
                                        "type": "paragraph",
                                        "name": "MAIN-PARA",
                                        "children": [
                                            {
                                                "type": "paragraphName",
                                                "children": [
                                                    {"type": "cobolWord", "text": "MAIN-PARA"}
                                                ]
                                            },
                                            {
                                                "type": "computeStatement",
                                                "children": [
                                                    {
                                                        "type": "target",
                                                        "children": [
                                                            {"type": "dataName", "text": "WS-A"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "expression",
                                                        "text": "B + C"
                                                    }
                                                ]
                                            },
                                            {
                                                "type": "addStatement",
                                                "children": [
                                                    {
                                                        "type": "values",
                                                        "children": [
                                                            {"type": "dataName", "text": "WS-X"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "to",
                                                        "children": [
                                                            {"type": "dataName", "text": "WS-Y"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "giving",
                                                        "children": [
                                                            {"type": "dataName", "text": "WS-Z"}
                                                        ]
                                                    }
                                                ]
                                            },
                                            {
                                                "type": "divideStatement",
                                                "children": [
                                                    {
                                                        "type": "dividend",
                                                        "children": [
                                                            {"type": "dataName", "text": "A"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "into",
                                                        "children": [
                                                            {"type": "dataName", "text": "B"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "giving",
                                                        "children": [
                                                            {"type": "dataName", "text": "C"}
                                                        ]
                                                    }
                                                ]
                                            },
                                            {
                                                "type": "divideStatement",
                                                "children": [
                                                    {
                                                        "type": "dividend",
                                                        "children": [
                                                            {"type": "dataName", "text": "A"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "divisor",
                                                        "children": [
                                                            {"type": "dataName", "text": "B"}
                                                        ]
                                                    },
                                                    {
                                                        "type": "giving",
                                                        "children": [
                                                            {"type": "dataName", "text": "C"}
                                                        ]
                                                    }
                                                ]
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }
    
    return ast

def test_ir_generation():
    """Test IR generation from mock AST"""
    
    print("=" * 80)
    print("Testing IR Generation on Arithmetic Statements")
    print("=" * 80)
    
    # Create mock AST
    print("\nCreating mock AST structure...")
    ast_json = create_mock_ast_for_arithmetic()
    
    # Save AST
    ast_output = Path(__file__).parent / "test_arithmetic_ast.json"
    with open(ast_output, 'w', encoding='utf-8') as f:
        json.dump(ast_json, f, indent=2)
    print(f"✓ Mock AST saved to: {ast_output}")
    
    # Generate IR
    print("\n" + "=" * 80)
    print("Generating IR from AST")
    print("=" * 80)
    
    try:
        builder = CobolIrBuilder()
        ir_program, dep_graph = builder.build(ast_json)
        
        print("✓ IR generated successfully")
        print(f"Program name: {ir_program.program_name}")
        print(f"Records: {len(ir_program.data_model.get('records', []))}")
        print(f"Paragraphs: {len(ir_program.control_flow.paragraphs)}")
        
        # Extract and display statements
        statements = []
        for para in ir_program.control_flow.paragraphs:
            print(f"\nParagraph: {para.name}")
            for stmt in para.statements:
                statements.append({
                    'stype': stmt.stype,
                    'data': stmt.data
                })
        
        print(f"\nTotal statements found: {len(statements)}")
        
        # Display statements
        print("\n" + "-" * 80)
        print("Extracted Statements:")
        print("-" * 80)
        for i, stmt in enumerate(statements, 1):
            print(f"\nStatement {i}:")
            print(f"  Type: {stmt['stype']}")
            print(f"  Data:")
            for key, value in stmt['data'].items():
                if isinstance(value, (dict, list)):
                    print(f"    {key}: {json.dumps(value, indent=6)}")
                else:
                    print(f"    {key}: {value}")
        
        # Save IR
        from core.ir_conversion import dataclass_to_dict
        ir_dict = dataclass_to_dict(ir_program)
        ir_output = Path(__file__).parent / "test_arithmetic_ir.json"
        with open(ir_output, 'w', encoding='utf-8') as f:
            json.dump(ir_dict, f, indent=2, ensure_ascii=False)
        print(f"\n✓ IR saved to: {ir_output}")
        
        # Save dependency graph
        dep_dict = dataclass_to_dict(dep_graph)
        dep_output = Path(__file__).parent / "test_arithmetic_dependency_graph.json"
        with open(dep_output, 'w', encoding='utf-8') as f:
            json.dump(dep_dict, f, indent=2, ensure_ascii=False)
        print(f"✓ Dependency graph saved to: {dep_output}")
        
        print("\n" + "=" * 80)
        print("Test completed successfully!")
        print("=" * 80)
        
        return True
        
    except Exception as e:
        print(f"\nERROR: IR generation failed: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == '__main__':
    success = test_ir_generation()
    sys.exit(0 if success else 1)

