"""
Test CICS Extraction Fix - Verify commented CICS commands are extracted
"""
import sys
sys.path.insert(0, '/Users/raghav/Desktop/shiftscripts/c2j_analysis_engine/backend_engine_cbl_java')

from core.sql_extractor import extract_sql_and_cics

def test_cics_extraction():
    """Test CICS extraction from preprocessed file"""
    
    preprocessed_file = "/Users/raghav/Downloads/code_wiki_artifacts_80af3ab4-0c00-4ec5-9c20-79e49927eb0a/analysis/batch_INQONLN/preprocessed/INQONLN_preprocessed.cbl"
    
    print("="*70)
    print("CICS EXTRACTION TEST - Commented CICS Commands")
    print("="*70)
    
    sql, cics = extract_sql_and_cics(preprocessed_file)
    
    print(f"\n✅ Extracted {len(cics)} CICS commands")
    
    # Verify key commands are present
    command_types = [cmd['command_type'] for cmd in cics]
    
    expected_commands = ['HANDLE', 'RECEIVE', 'SEND', 'LINK', 'RETURN']
    found_commands = set(command_types)
    
    print(f"\n📋 Command Types Found: {sorted(found_commands)}")
    
    # Check for specific resources
    programs_called = [cmd['resource_name'] for cmd in cics if cmd['resource_type'] == 'PROGRAM']
    maps_used = [cmd['resource_name'] for cmd in cics if cmd['resource_type'] == 'MAPSET']
    
    print(f"\n🔗 Programs Called: {sorted(set(programs_called))}")
    print(f"🗺️  Maps Used: {sorted(set(maps_used))}")
    
    # Assertions
    assert len(cics) > 0, "Should extract CICS commands"
    assert 'RECEIVE' in command_types, "Should find RECEIVE command"
    assert 'SEND' in command_types, "Should find SEND command"
    assert 'LINK' in command_types, "Should find LINK command"
    assert 'INQPORT' in programs_called, "Should find INQPORT program"
    assert 'INQHIST' in programs_called, "Should find INQHIST program"
    assert 'INQMAP' in maps_used, "Should find INQMAP"
    
    print("\n" + "="*70)
    print("✅ ALL TESTS PASSED!")
    print("="*70)
    
    return True

if __name__ == "__main__":
    try:
        test_cics_extraction()
    except AssertionError as e:
        print(f"\n❌ TEST FAILED: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
