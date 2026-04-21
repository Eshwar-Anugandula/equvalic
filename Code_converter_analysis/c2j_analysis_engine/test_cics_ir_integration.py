"""
Test CICS IR Integration - Verify IR fields are set correctly
"""
import sys
import json
sys.path.insert(0, '/Users/raghav/Desktop/shiftscripts/c2j_analysis_engine/backend_engine_cbl_java')

from pathlib import Path
from core.antlr_ir_builder import AntlrIrBuilder

def test_cics_ir_fields():
    """Test that CICS fields are properly set in IR"""
    
    print("="*70)
    print("CICS IR INTEGRATION TEST")
    print("="*70)
    
    # Load AST
    ast_file = Path("/Users/raghav/Downloads/code_wiki_artifacts_2e27f115-cb07-44a6-b147-93736aa3f993/analysis/batch_INQONLN/ast/INQONLN_ast.json")
    
    with open(ast_file) as f:
        ast_data = json.load(f)
    
    ast = ast_data.get('ast', ast_data)
    
    # Find preprocessed file
    preprocessed_file = ast_file.parent.parent / "preprocessed" / "INQONLN_preprocessed.cbl"
    
    print(f"\n📁 AST File: {ast_file}")
    print(f"📁 Preprocessed File: {preprocessed_file}")
    print(f"   Exists: {preprocessed_file.exists()}")
    
    # Build IR with CICS extraction
    builder = AntlrIrBuilder()
    ir, dep_graph = builder.build(ast, preprocessed_source_path=str(preprocessed_file))
    
    print(f"\n✅ IR Built for: {ir.program_name}")
    print(f"\n🔍 CICS Fields:")
    print(f"   uses_cics: {ir.uses_cics}")
    print(f"   program_type: {ir.program_type}")
    print(f"   has cics_metadata: {'cics_metadata' in ir.metadata}")
    
    if 'cics_metadata' in ir.metadata:
        cics = ir.metadata['cics_metadata']
        print(f"\n📊 CICS Metadata:")
        print(f"   commands: {len(cics.get('commands', []))}")
        print(f"   programs_called: {cics.get('programs_called', [])}")
        print(f"   maps_used: {cics.get('maps_used', [])}")
    
    # Verify
    assert ir.uses_cics == True, "uses_cics should be True"
    assert ir.program_type == "CICS_ONLINE", f"program_type should be CICS_ONLINE, got {ir.program_type}"
    assert 'cics_metadata' in ir.metadata, "cics_metadata should be in metadata"
    
    print("\n" + "="*70)
    print("✅ ALL TESTS PASSED!")
    print("="*70)
    
    return True

if __name__ == "__main__":
    try:
        test_cics_ir_fields()
    except AssertionError as e:
        print(f"\n❌ TEST FAILED: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
