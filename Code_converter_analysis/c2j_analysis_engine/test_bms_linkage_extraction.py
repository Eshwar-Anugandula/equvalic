"""
Test BMS linkage extraction with actual output data
"""
from pathlib import Path
import json
import sys

# Add backend_engine_cbl_java to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.bms_program_linker import extract_bms_program_linkage, save_linkage_to_file

def test_bms_linkage():
    """Test BMS linkage extraction with real data"""
    
    # Path to actual output
    output_dir = Path("/Users/raghav/Downloads/code_wiki_artifacts_73232fb6-745c-40b2-9b40-7a99cb6e449c")
    analysis_dir = output_dir / "analysis"
    
    # Find all IR files
    ir_files = list(analysis_dir.glob("batch_*/ir/IR.json"))
    
    print(f"Found {len(ir_files)} IR files")
    
    # Extract linkage
    print("\nExtracting BMS-program linkage...")
    linkage = extract_bms_program_linkage(ir_files)
    
    # Display results
    print(f"\n{'='*60}")
    print("BMS-PROGRAM LINKAGE RESULTS")
    print(f"{'='*60}")
    
    if not linkage:
        print("❌ No linkage data extracted!")
        print("\nChecking INQONLN IR for CICS commands...")
        
        inqonln_ir = analysis_dir / "batch_INQONLN" / "ir" / "IR.json"
        if inqonln_ir.exists():
            with open(inqonln_ir) as f:
                ir_data = json.load(f)
            
            print(f"  Program: {ir_data.get('program_name')}")
            print(f"  Uses CICS: {ir_data.get('uses_cics')}")
            print(f"  Has cics_ir: {'cics_ir' in ir_data}")
            print(f"  Has metadata.cics_commands: {'cics_commands' in ir_data.get('metadata', {})}")
            
            if 'cics_commands' in ir_data.get('metadata', {}):
                cics_cmds = ir_data['metadata']['cics_commands']
                send_receive = [c for c in cics_cmds if c.get('command_type') in ['SEND', 'RECEIVE']]
                print(f"  SEND/RECEIVE commands: {len(send_receive)}")
                for cmd in send_receive[:3]:
                    print(f"    - {cmd.get('command_type')}: {cmd.get('resource_name')}")
        
        return False
    
    print(f"\n✅ Extracted linkage for {len(linkage)} mapsets\n")
    
    for mapset_name, maps in linkage.items():
        print(f"Mapset: {mapset_name}")
        for map_name, info in maps.items():
            print(f"  Map: {map_name}")
            print(f"    Programs: {', '.join(info['programs'])}")
            print(f"    Commarea fields: {', '.join(info['commarea_fields'])}")
            print(f"    Operations: {len(info['operations'])}")
            for op in info['operations'][:2]:
                print(f"      - {op['operation']} at line {op.get('line_number')}")
                if op.get('from_field'):
                    print(f"        FROM: {op['from_field']}")
                if op.get('into_field'):
                    print(f"        INTO: {op['into_field']}")
        print()
    
    # Save to file
    output_path = output_dir / "unified" / "bms_program_linkage_test.json"
    result = save_linkage_to_file(linkage, output_path)
    
    if result['success']:
        print(f"✅ Saved linkage to: {output_path}")
    else:
        print(f"❌ Failed to save: {result.get('error')}")
    
    return True


if __name__ == "__main__":
    success = test_bms_linkage()
    sys.exit(0 if success else 1)
