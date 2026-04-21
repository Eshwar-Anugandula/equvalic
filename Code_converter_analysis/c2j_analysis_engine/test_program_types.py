"""
Test script to check program types in IR files
"""
import json
from pathlib import Path

# Find the project directory
project_dirs = list(Path("backend_engine_cbl_java/output").glob("cobol-legacy-benchmark-suite-main_*"))
if not project_dirs:
    print("No project found")
    exit(1)

project_dir = project_dirs[0]
print(f"Checking project: {project_dir.name}")

analysis_dir = project_dir / "analysis" / "analysis"
if not analysis_dir.exists():
    print(f"Analysis directory not found: {analysis_dir}")
    exit(1)

# Count programs by type
batch_count = 0
cics_count = 0
unknown_count = 0

print("\nProgram Analysis:")
print("=" * 80)

for prog_dir in sorted(analysis_dir.glob("batch_*")):
    program_name = prog_dir.name.replace("batch_", "")
    
    # Load IR file
    ir_file = prog_dir / "ir" / "IR.json"
    if ir_file.exists():
        try:
            with open(ir_file) as f:
                ir_data = json.load(f)
            
            # Check all possible CICS indicators
            uses_cics = ir_data.get('uses_cics', False)
            program_type = ir_data.get('program_type', '')
            cics_commands = ir_data.get('cics_commands', [])
            metadata = ir_data.get('metadata', {})
            metadata_uses_cics = metadata.get('uses_cics', False)
            metadata_is_cics = metadata.get('is_cics', False)
            
            # Determine type
            is_cics = (
                uses_cics or 
                program_type == 'CICS_ONLINE' or 
                (cics_commands and len(cics_commands) > 0) or
                metadata_uses_cics or
                metadata_is_cics
            )
            
            if is_cics:
                cics_count += 1
                prog_type = "CICS"
            else:
                batch_count += 1
                prog_type = "BATCH"
            
            # Print details for first few programs
            if batch_count + cics_count <= 10:
                print(f"\n{program_name}:")
                print(f"  Type: {prog_type}")
                print(f"  uses_cics: {uses_cics}")
                print(f"  program_type: {program_type}")
                print(f"  cics_commands: {len(cics_commands)} commands")
                print(f"  metadata.uses_cics: {metadata_uses_cics}")
                print(f"  metadata.is_cics: {metadata_is_cics}")
                
        except Exception as e:
            print(f"Error loading {program_name}: {e}")
            unknown_count += 1

print("\n" + "=" * 80)
print(f"\nSummary:")
print(f"  Batch programs: {batch_count}")
print(f"  CICS programs: {cics_count}")
print(f"  Unknown: {unknown_count}")
print(f"  Total: {batch_count + cics_count + unknown_count}")

# Also check classification report
classification_file = project_dir / "analysis" / "classification_report.json"
if classification_file.exists():
    print(f"\nClassification Report:")
    with open(classification_file) as f:
        classification = json.load(f)
    
    programs_by_env = classification.get('programs_by_environment', {})
    print(f"  Programs by environment: {programs_by_env}")
