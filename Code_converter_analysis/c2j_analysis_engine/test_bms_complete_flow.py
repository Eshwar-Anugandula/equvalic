"""
Test complete BMS field alignment flow with actual data
"""
from pathlib import Path
import json
import sys

# Add backend_engine_cbl_java to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.bms_program_linker import extract_bms_program_linkage
from services.bms_field_resolver import resolve_bms_fields
from services.bms_parser import parse_bms_file

def test_complete_flow():
    """Test complete BMS field alignment flow"""
    
    # Paths
    output_dir = Path("/Users/raghav/Downloads/code_wiki_artifacts_73232fb6-745c-40b2-9b40-7a99cb6e449c")
    input_dir = Path("/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2")
    analysis_dir = output_dir / "analysis"
    
    print("="*70)
    print("BMS FIELD ALIGNMENT - COMPLETE FLOW TEST")
    print("="*70)
    
    # Step 1: Extract BMS-Program Linkage
    print("\n[STEP 1] Extracting BMS-Program Linkage...")
    ir_files = list(analysis_dir.glob("batch_*/ir/IR.json"))
    print(f"  Found {len(ir_files)} IR files")
    
    linkage = extract_bms_program_linkage(ir_files)
    print(f"  ✅ Extracted linkage for {len(linkage)} mapsets")
    
    # Create IR files dict (program_name -> path)
    ir_files_dict = {}
    for ir_path in ir_files:
        with open(ir_path) as f:
            ir_data = json.load(f)
        program_name = ir_data.get('program_name', ir_path.parent.parent.name.replace('batch_', ''))
        ir_files_dict[program_name] = ir_path
    
    # Step 2: Parse BMS File
    print("\n[STEP 2] Parsing BMS File...")
    bms_file = input_dir / "src" / "maps" / "INQSET.bms"
    if not bms_file.exists():
        print(f"  ❌ BMS file not found: {bms_file}")
        return False
    
    bms_data = parse_bms_file(bms_file)
    print(f"  ✅ Parsed BMS: {bms_data['mapset']}")
    print(f"     Maps: {len(bms_data['maps'])}")
    
    # Step 3: Resolve Field Names
    print("\n[STEP 3] Resolving Field Names...")
    
    # Show BEFORE state
    print("\n  BEFORE Resolution:")
    for map_entry in bms_data['maps']:
        print(f"    Map: {map_entry['name']}")
        print(f"      Fields: {map_entry['fields']}")
    
    # Resolve fields
    enhanced_bms = resolve_bms_fields(bms_data, linkage, ir_files_dict)
    
    # Show AFTER state
    print("\n  AFTER Resolution:")
    for map_entry in enhanced_bms['maps']:
        print(f"    Map: {map_entry['name']}")
        if map_entry.get('commarea'):
            print(f"      Commarea: {map_entry['commarea']}")
        if map_entry.get('programs'):
            print(f"      Programs: {', '.join(map_entry['programs'])}")
        
        fields = map_entry['fields']
        if fields and isinstance(fields[0], dict):
            print(f"      Fields (resolved):")
            for field in fields:
                confidence = field.get('match_confidence', 0)
                method = field.get('match_method', 'unknown')
                status = "✅" if confidence > 0.5 else "⚠️" if confidence > 0.3 else "❌"
                print(f"        {status} {field.get('bms_symbol', '?')} → {field.get('name', '?')}")
                print(f"           Confidence: {confidence:.2f}, Method: {method}")
        else:
            print(f"      Fields (unresolved): {fields}")
    
    # Step 4: Analyze Results
    print("\n[STEP 4] Analysis Results")
    print("="*70)
    
    total_fields = 0
    resolved_fields = 0
    high_confidence = 0
    
    for map_entry in enhanced_bms['maps']:
        fields = map_entry['fields']
        if fields and isinstance(fields[0], dict):
            for field in fields:
                total_fields += 1
                confidence = field.get('match_confidence', 0)
                if confidence > 0.3:
                    resolved_fields += 1
                if confidence > 0.5:
                    high_confidence += 1
    
    print(f"\nTotal BMS fields: {total_fields}")
    print(f"Resolved (confidence > 0.3): {resolved_fields} ({resolved_fields/total_fields*100:.1f}%)")
    print(f"High confidence (> 0.5): {high_confidence} ({high_confidence/total_fields*100:.1f}%)")
    
    # Step 5: Check Specific Cases
    print("\n[STEP 5] Specific Test Cases")
    print("="*70)
    
    # Test MENMAP (from requirements document)
    menmap = next((m for m in enhanced_bms['maps'] if m['name'] == 'MENMAP'), None)
    if menmap:
        print("\nMENMAP (from requirements):")
        print("  Expected:")
        print("    OPTION → INQCOM-FUNCTION")
        print("    ERRMSG → INQCOM-ERROR-MSG")
        print("\n  Actual:")
        
        fields = menmap['fields']
        if isinstance(fields[0], dict):
            for field in fields:
                bms_name = field.get('bms_symbol', '?')
                resolved_name = field.get('name', '?')
                confidence = field.get('match_confidence', 0)
                
                # Check if matches expected
                if bms_name == 'OPTION' and 'FUNCTION' in resolved_name:
                    print(f"    ✅ {bms_name} → {resolved_name} (confidence: {confidence:.2f})")
                elif bms_name == 'ERRMSG' and 'ERROR' in resolved_name and 'MSG' in resolved_name:
                    print(f"    ✅ {bms_name} → {resolved_name} (confidence: {confidence:.2f})")
                else:
                    print(f"    ⚠️  {bms_name} → {resolved_name} (confidence: {confidence:.2f})")
        else:
            print("    ❌ Fields not resolved (still strings)")
    
    # Final verdict
    print("\n" + "="*70)
    if resolved_fields / total_fields > 0.7:
        print("✅ SUCCESS: BMS field alignment working!")
        print(f"   {resolved_fields}/{total_fields} fields resolved ({resolved_fields/total_fields*100:.1f}%)")
        return True
    else:
        print("⚠️  PARTIAL: Some fields not resolved")
        print(f"   {resolved_fields}/{total_fields} fields resolved ({resolved_fields/total_fields*100:.1f}%)")
        return False


if __name__ == "__main__":
    success = test_complete_flow()
    sys.exit(0 if success else 1)
