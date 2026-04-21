"""
Test CICS Integration by Analyzing a Single Program
"""
import subprocess
import json
import sys
from pathlib import Path

def test_single_program_analysis():
    """Analyze a single COBOL program and check for CICS metadata"""
    
    print("=" * 80)
    print("CICS Integration Test - Single Program Analysis")
    print("=" * 80)
    
    # Find a COBOL program with CICS commands
    benchmark_base = Path("/Users/raghav/Downloads")
    
    # Try to find the benchmark suite
    possible_paths = [
        benchmark_base / "COBOL-Legacy-Benchmark-Suite-main 2" / "src",
        benchmark_base / "COBOL-Legacy-Benchmark-Suite-main" / "src",
        Path("test_data") / "cobol",
    ]
    
    source_dir = None
    for path in possible_paths:
        if path.exists():
            source_dir = path
            break
    
    if not source_dir:
        print("❌ Could not find COBOL source directory")
        print("Tried:")
        for path in possible_paths:
            print(f"  - {path}")
        return False
    
    print(f"\n✅ Found source directory: {source_dir}")
    
    # Create a simple test COBOL program with CICS
    test_program = """
       IDENTIFICATION DIVISION.
       PROGRAM-ID. CICSTST1.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-MAP-AREA         PIC X(100).
       01  WS-COMM-AREA        PIC X(50).
       
       PROCEDURE DIVISION.
       MAIN-PARA.
           EXEC CICS HANDLE CONDITION
               ERROR(ERR-PARA)
               MAPFAIL(MAP-FAIL-PARA)
           END-EXEC.
           
           EXEC CICS RECEIVE
               MAP('TESTMAP')
               MAPSET('TESTSET')
               INTO(WS-MAP-AREA)
           END-EXEC.
           
           EXEC CICS LINK
               PROGRAM('SUBPROG')
               COMMAREA(WS-COMM-AREA)
           END-EXEC.
           
           EXEC CICS SEND
               MAP('TESTMAP')
               MAPSET('TESTSET')
               FROM(WS-MAP-AREA)
           END-EXEC.
           
           EXEC CICS RETURN END-EXEC.
           
       ERR-PARA.
           DISPLAY 'ERROR'.
           EXEC CICS RETURN END-EXEC.
           
       MAP-FAIL-PARA.
           DISPLAY 'MAP FAIL'.
           EXEC CICS RETURN END-EXEC.
    """
    
    # Write test program
    test_file = Path("/tmp/CICSTST1.cbl")
    test_file.write_text(test_program)
    
    print(f"\n✅ Created test program: {test_file}")
    
    # Count CICS commands in source
    cics_count = test_program.upper().count("EXEC CICS")
    print(f"   EXEC CICS statements in source: {cics_count}")
    
    # Run analysis using the backend engine
    print(f"\n📊 Running analysis...")
    
    output_dir = Path("/tmp/cics_test_output")
    output_dir.mkdir(exist_ok=True)
    
    # Use the analysis module directly
    sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))
    
    try:
        from parsers.tree_sitter_parser_wrapper import TreeSitterParserWrapper
        from modules.analysis.core.ir_builder import IRBuilder
        from config.config_loader import load_config
        
        # Load config
        config_path = Path("backend_engine_cbl_java/config/config.yaml")
        if config_path.exists():
            config = load_config(str(config_path))
        else:
            config = {}
        
        # Parse
        print("  1. Parsing COBOL...")
        parser = TreeSitterParserWrapper(config)
        ast_result = parser.parse_file(str(test_file))
        
        if not ast_result.get('success'):
            print(f"     ❌ Parse failed: {ast_result.get('error')}")
            return False
        
        print("     ✅ Parse successful")
        
        # Save AST
        ast_path = output_dir / "ast.json"
        with open(ast_path, 'w') as f:
            json.dump(ast_result, f, indent=2)
        
        # Build IR
        print("  2. Building IR with CICS integration...")
        ir_builder = IRBuilder()
        
        ir_output_dir = output_dir / "ir"
        ir_output_dir.mkdir(exist_ok=True)
        
        result = ir_builder.build_from_ast(
            ast_path=ast_path,
            conversion_id="test_cics",
            output_dir=ir_output_dir,
            project_name="CICSTST1"
        )
        
        if not result.get('success'):
            print(f"     ❌ IR build failed: {result.get('error')}")
            return False
        
        print("     ✅ IR build successful")
        
        # Load and analyze IR
        print("\n📋 Analyzing IR.json...")
        ir_path = Path(result['output_files']['ir_path'])
        
        with open(ir_path, 'r') as f:
            ir_data = json.load(f)
        
        # Check CICS metadata
        print("\n  CICS Metadata Check:")
        
        program_type = ir_data.get('program_type')
        uses_cics = ir_data.get('uses_cics')
        cics_meta = ir_data.get('cics_metadata')
        
        print(f"    program_type: {program_type}")
        print(f"    uses_cics: {uses_cics}")
        print(f"    cics_metadata present: {cics_meta is not None}")
        
        if cics_meta:
            commands = cics_meta.get('commands', [])
            print(f"    CICS commands extracted: {len(commands)}")
            
            if commands:
                print(f"\n  Command Details:")
                for i, cmd in enumerate(commands, 1):
                    cmd_type = cmd.get('command_type', 'UNKNOWN')
                    line = cmd.get('line_number', '?')
                    print(f"    {i}. {cmd_type} (line {line})")
                    
                    # Show handle_conditions if present
                    if cmd.get('handle_conditions'):
                        print(f"       handle_conditions: {cmd['handle_conditions']}")
                    
                    # Show parameters
                    params = cmd.get('parameters', {})
                    if params:
                        for key, value in list(params.items())[:2]:
                            print(f"       {key}: {value}")
            
            programs_called = cics_meta.get('programs_called', [])
            maps_used = cics_meta.get('maps_used', [])
            
            print(f"\n  Summary:")
            print(f"    Programs called: {programs_called}")
            print(f"    Maps used: {maps_used}")
        
        # Validation
        print(f"\n{'=' * 80}")
        print("Validation Results")
        print(f"{'=' * 80}")
        
        checks = []
        
        if program_type == 'CICS_ONLINE':
            print("✅ Program correctly identified as CICS_ONLINE")
            checks.append(True)
        else:
            print(f"❌ Expected program_type='CICS_ONLINE', got '{program_type}'")
            checks.append(False)
        
        if uses_cics:
            print("✅ uses_cics flag set correctly")
            checks.append(True)
        else:
            print("❌ uses_cics flag not set")
            checks.append(False)
        
        if cics_meta:
            print("✅ cics_metadata present in IR")
            checks.append(True)
            
            commands = cics_meta.get('commands', [])
            if len(commands) >= cics_count:
                print(f"✅ All {cics_count} CICS commands extracted")
                checks.append(True)
            else:
                print(f"❌ Expected {cics_count} commands, got {len(commands)}")
                checks.append(False)
            
            # Check for HANDLE CONDITION
            handle_found = any(
                cmd.get('command_type') == 'HANDLE_CONDITION' and cmd.get('handle_conditions')
                for cmd in commands
            )
            if handle_found:
                print("✅ HANDLE CONDITION extracted with mappings")
                checks.append(True)
            else:
                print("❌ HANDLE CONDITION not found or missing mappings")
                checks.append(False)
            
            if 'SUBPROG' in cics_meta.get('programs_called', []):
                print("✅ Linked program 'SUBPROG' detected")
                checks.append(True)
            else:
                print("❌ Linked program 'SUBPROG' not detected")
                checks.append(False)
            
            if 'TESTMAP' in cics_meta.get('maps_used', []):
                print("✅ Map 'TESTMAP' detected")
                checks.append(True)
            else:
                print("❌ Map 'TESTMAP' not detected")
                checks.append(False)
        else:
            print("❌ cics_metadata missing from IR")
            checks.extend([False] * 5)
        
        # Summary
        passed = sum(checks)
        total = len(checks)
        
        print(f"\n{'=' * 80}")
        print(f"Final Score: {passed}/{total} checks passed ({passed/total*100:.0f}%)")
        print(f"{'=' * 80}")
        
        if passed == total:
            print("\n🎉 SUCCESS! CICS integration is working perfectly!")
            return True
        else:
            print(f"\n⚠️  {total - passed} checks failed. Review output above.")
            return False
        
    except Exception as e:
        print(f"\n❌ Test failed with exception: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_single_program_analysis()
    sys.exit(0 if success else 1)
