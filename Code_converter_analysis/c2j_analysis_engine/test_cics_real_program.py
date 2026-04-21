"""
Test CICS Integration on Real COBOL Program from Benchmark Suite
"""
import json
import sys
from pathlib import Path

def test_cics_on_real_program():
    """Test CICS integration on a real program from the benchmark suite"""
    
    print("=" * 80)
    print("CICS Integration Test - Real COBOL Program")
    print("=" * 80)
    
    # Path to benchmark suite
    benchmark_path = Path("/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2/src")
    
    if not benchmark_path.exists():
        print(f"❌ Benchmark suite not found at {benchmark_path}")
        return False
    
    # Look for a COBOL program with CICS commands
    # Based on previous analysis, we know these programs have CICS:
    # INQONLN.cbl, INQPORT.cbl, DB2ONLN.cbl, etc.
    
    test_programs = [
        "INQONLN.cbl",  # Should have CICS SEND/RECEIVE
        "DB2ONLN.cbl",  # Should have CICS + SQL
    ]
    
    for prog_name in test_programs:
        prog_path = benchmark_path / prog_name
        
        if not prog_path.exists():
            print(f"\n⚠️  {prog_name} not found, skipping...")
            continue
        
        print(f"\n{'=' * 80}")
        print(f"Testing: {prog_name}")
        print(f"{'=' * 80}")
        
        # Read the source to check for CICS commands
        source = prog_path.read_text()
        
        # Count EXEC CICS occurrences
        cics_count = source.upper().count("EXEC CICS")
        print(f"\nSource file analysis:")
        print(f"  EXEC CICS statements found: {cics_count}")
        
        if cics_count == 0:
            print(f"  ⚠️  No CICS commands in source, skipping...")
            continue
        
        # Check if IR.json exists from previous analysis
        # Look in output directory
        output_base = Path("output")
        
        # Find the batch directory for this program
        prog_base = prog_name.replace(".cbl", "")
        batch_dir = output_base / f"batch_{prog_base}"
        
        if not batch_dir.exists():
            print(f"  ⚠️  No analysis output found at {batch_dir}")
            print(f"  💡 Run analysis first: python backend_engine_cbl_java/main.py analyze ...")
            continue
        
        # Check IR.json
        ir_path = batch_dir / "ir" / "IR.json"
        
        if not ir_path.exists():
            print(f"  ❌ IR.json not found at {ir_path}")
            continue
        
        print(f"\n  ✅ Found IR.json at {ir_path}")
        
        # Load and analyze IR
        with open(ir_path, 'r') as f:
            ir_data = json.load(f)
        
        print(f"\nAnalyzing IR.json for CICS metadata...")
        
        # Check for CICS metadata
        checks = {
            "program_type": ir_data.get('program_type'),
            "uses_cics": ir_data.get('uses_cics'),
            "cics_metadata_present": 'cics_metadata' in ir_data,
            "cics_commands_count": 0,
            "handle_conditions_found": False,
            "programs_called": [],
            "maps_used": []
        }
        
        # Analyze CICS metadata
        cics_meta = ir_data.get('cics_metadata')
        if cics_meta:
            commands = cics_meta.get('commands', [])
            checks["cics_commands_count"] = len(commands)
            
            # Check for HANDLE CONDITION
            for cmd in commands:
                if cmd.get('command_type') == 'HANDLE_CONDITION':
                    if cmd.get('handle_conditions'):
                        checks["handle_conditions_found"] = True
                        break
            
            checks["programs_called"] = cics_meta.get('programs_called', [])
            checks["maps_used"] = cics_meta.get('maps_used', [])
        
        # Display results
        print(f"\n  Results:")
        print(f"    Program Type: {checks['program_type']}")
        print(f"    Uses CICS: {checks['uses_cics']}")
        print(f"    CICS Metadata Present: {checks['cics_metadata_present']}")
        print(f"    CICS Commands Extracted: {checks['cics_commands_count']}")
        print(f"    HANDLE CONDITION Found: {checks['handle_conditions_found']}")
        print(f"    Programs Called: {checks['programs_called']}")
        print(f"    Maps Used: {checks['maps_used']}")
        
        # Validation
        print(f"\n  Validation:")
        
        if checks['program_type'] == 'CICS_ONLINE':
            print(f"    ✅ Program correctly identified as CICS_ONLINE")
        else:
            print(f"    ❌ Program type should be CICS_ONLINE, got: {checks['program_type']}")
        
        if checks['uses_cics']:
            print(f"    ✅ uses_cics flag set correctly")
        else:
            print(f"    ❌ uses_cics flag not set")
        
        if checks['cics_metadata_present']:
            print(f"    ✅ cics_metadata present in IR")
        else:
            print(f"    ❌ cics_metadata missing from IR")
        
        if checks['cics_commands_count'] > 0:
            print(f"    ✅ {checks['cics_commands_count']} CICS commands extracted")
            
            # Compare with source count
            if checks['cics_commands_count'] == cics_count:
                print(f"    ✅ Command count matches source ({cics_count})")
            else:
                print(f"    ⚠️  Command count mismatch: IR has {checks['cics_commands_count']}, source has {cics_count}")
        else:
            print(f"    ❌ No CICS commands extracted (expected {cics_count})")
        
        # Show sample commands
        if cics_meta and commands:
            print(f"\n  Sample CICS Commands:")
            for i, cmd in enumerate(commands[:5], 1):
                cmd_type = cmd.get('command_type', 'UNKNOWN')
                line = cmd.get('line_number', '?')
                params = cmd.get('parameters', {})
                print(f"    {i}. {cmd_type} (line {line})")
                if params:
                    for key, value in list(params.items())[:3]:
                        print(f"       - {key}: {value}")
    
    print(f"\n{'=' * 80}")
    print("Test Complete")
    print(f"{'=' * 80}")
    
    return True


if __name__ == "__main__":
    test_cics_on_real_program()
