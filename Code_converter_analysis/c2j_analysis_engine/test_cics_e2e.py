"""
End-to-End Test for CICS Integration

Tests the complete pipeline from COBOL source to IR.json with CICS metadata
"""
import json
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from modules.analysis.core.ir_builder import IRBuilder
from parsers.tree_sitter_parser_wrapper import TreeSitterParserWrapper


def test_cics_integration_e2e():
    """Test CICS integration on a real COBOL program"""
    
    print("=" * 80)
    print("CICS Integration End-to-End Test")
    print("=" * 80)
    
    # Create a sample CICS COBOL program
    sample_cobol = """
       IDENTIFICATION DIVISION.
       PROGRAM-ID. TESTCICS.
       
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-MAP-AREA.
           05  WS-ACCOUNT      PIC X(10).
           05  WS-BALANCE      PIC 9(10)V99.
       01  WS-COMM-AREA.
           05  WS-COMM-DATA    PIC X(100).
       01  WS-RESP             PIC S9(8) COMP.
       
       PROCEDURE DIVISION.
       MAIN-LOGIC.
           EXEC CICS HANDLE CONDITION
               ERROR(ERROR-ROUTINE)
               MAPFAIL(MAP-FAIL-ROUTINE)
           END-EXEC.
           
           EXEC CICS RECEIVE
               MAP('ACCTMAP')
               MAPSET('ACCTSET')
               INTO(WS-MAP-AREA)
           END-EXEC.
           
           PERFORM VALIDATE-INPUT.
           
           EXEC CICS LINK
               PROGRAM('ACCTPROC')
               COMMAREA(WS-COMM-AREA)
               LENGTH(100)
           END-EXEC.
           
           EXEC CICS SEND
               MAP('ACCTMAP')
               MAPSET('ACCTSET')
               FROM(WS-MAP-AREA)
               ERASE
           END-EXEC.
           
           EXEC CICS RETURN END-EXEC.
           
       VALIDATE-INPUT.
           IF WS-ACCOUNT = SPACES
               GO TO MAP-FAIL-ROUTINE
           END-IF.
           
       ERROR-ROUTINE.
           DISPLAY 'ERROR OCCURRED'.
           EXEC CICS RETURN END-EXEC.
           
       MAP-FAIL-ROUTINE.
           DISPLAY 'MAP FAILURE'.
           EXEC CICS RETURN END-EXEC.
    """
    
    # Step 1: Parse COBOL to AST
    print("\n1. Parsing COBOL source...")
    from config.config_loader import get_config
    config = get_config()
    parser = TreeSitterParserWrapper(config)
    
    # Write sample to temp file
    temp_cobol = Path("/tmp/TESTCICS.cbl")
    temp_cobol.write_text(sample_cobol)
    
    try:
        ast_result = parser.parse_file(str(temp_cobol))
        
        if not ast_result.get('success'):
            print(f"❌ Parse failed: {ast_result.get('error')}")
            return False
        
        print("✅ Parse successful")
        
        # Step 2: Save AST
        print("\n2. Saving AST...")
        ast_path = Path("/tmp/TESTCICS_ast.json")
        with open(ast_path, 'w') as f:
            json.dump(ast_result, f, indent=2)
        print(f"✅ AST saved to {ast_path}")
        
        # Step 3: Build IR with CICS integration
        print("\n3. Building IR with CICS integration...")
        ir_builder = IRBuilder()
        
        output_dir = Path("/tmp/testcics_output")
        output_dir.mkdir(exist_ok=True)
        
        result = ir_builder.build_from_ast(
            ast_path=ast_path,
            conversion_id="test_cics",
            output_dir=output_dir,
            project_name="TESTCICS"
        )
        
        if not result.get('success'):
            print(f"❌ IR build failed: {result.get('error')}")
            return False
        
        print("✅ IR build successful")
        
        # Step 4: Verify CICS metadata in IR
        print("\n4. Verifying CICS metadata in IR.json...")
        ir_path = Path(result['output_files']['ir_path'])
        
        with open(ir_path, 'r') as f:
            ir_data = json.load(f)
        
        # Check for CICS metadata
        checks = {
            "program_type": False,
            "cics_metadata": False,
            "uses_cics": False,
            "cics_commands": False,
            "handle_conditions": False,
            "programs_called": False,
            "maps_used": False
        }
        
        # Check program_type
        if ir_data.get('program_type') == 'CICS_ONLINE':
            checks["program_type"] = True
            print("  ✅ program_type = CICS_ONLINE")
        else:
            print(f"  ❌ program_type = {ir_data.get('program_type')}")
        
        # Check cics_metadata exists
        cics_meta = ir_data.get('cics_metadata')
        if cics_meta:
            checks["cics_metadata"] = True
            print("  ✅ cics_metadata present")
            
            # Check commands
            commands = cics_meta.get('commands', [])
            if commands:
                checks["cics_commands"] = True
                print(f"  ✅ {len(commands)} CICS commands extracted")
                
                # List command types
                cmd_types = [cmd.get('command_type') for cmd in commands]
                print(f"     Command types: {', '.join(cmd_types)}")
                
                # Check for HANDLE CONDITION
                handle_cmd = next((cmd for cmd in commands if cmd.get('command_type') == 'HANDLE_CONDITION'), None)
                if handle_cmd and handle_cmd.get('handle_conditions'):
                    checks["handle_conditions"] = True
                    print(f"  ✅ HANDLE CONDITION extracted: {handle_cmd['handle_conditions']}")
                else:
                    print("  ❌ HANDLE CONDITION not found")
            else:
                print("  ❌ No CICS commands found")
            
            # Check programs_called
            programs = cics_meta.get('programs_called', [])
            if 'ACCTPROC' in programs:
                checks["programs_called"] = True
                print(f"  ✅ programs_called: {programs}")
            else:
                print(f"  ❌ programs_called: {programs} (expected ACCTPROC)")
            
            # Check maps_used
            maps = cics_meta.get('maps_used', [])
            if 'ACCTMAP' in maps:
                checks["maps_used"] = True
                print(f"  ✅ maps_used: {maps}")
            else:
                print(f"  ❌ maps_used: {maps} (expected ACCTMAP)")
        else:
            print("  ❌ cics_metadata not found")
        
        # Check uses_cics flag
        if ir_data.get('uses_cics'):
            checks["uses_cics"] = True
            print("  ✅ uses_cics = true")
        else:
            print("  ❌ uses_cics not set")
        
        # Summary
        print("\n" + "=" * 80)
        print("Test Results Summary")
        print("=" * 80)
        
        passed = sum(checks.values())
        total = len(checks)
        
        for check, result in checks.items():
            status = "✅" if result else "❌"
            print(f"{status} {check}")
        
        print(f"\nPassed: {passed}/{total} ({passed/total*100:.0f}%)")
        
        if passed == total:
            print("\n🎉 ALL CHECKS PASSED! CICS integration is working correctly.")
            return True
        else:
            print(f"\n⚠️  {total - passed} checks failed. Review the output above.")
            return False
        
    except Exception as e:
        print(f"\n❌ Test failed with exception: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        # Cleanup
        if temp_cobol.exists():
            temp_cobol.unlink()


if __name__ == "__main__":
    success = test_cics_integration_e2e()
    sys.exit(0 if success else 1)
