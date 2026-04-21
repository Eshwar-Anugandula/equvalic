#!/usr/bin/env python3
"""
Manually re-classify programs to test the fix
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')

from modules.batch.services.project_classifier import ProjectClassifier

# Test with the latest run
test_dir = Path('output/classification_test_1769920083/analysis/analysis')
ir_files = list(test_dir.glob('*/ir/IR.json'))

print(f"Found {len(ir_files)} IR files to re-classify")

classifier = ProjectClassifier()
programs_with_db2 = 0

for ir_path in ir_files:
    program_name = ir_path.parent.parent.name
    print(f"\nProcessing: {program_name}")
    
    # Load IR
    with open(ir_path, 'r') as f:
        ir_data = json.load(f)
    
    # Check SQL metadata
    sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
    sql_count = sql_meta.get('count', 0)
    print(f"  SQL statements: {sql_count}")
    
    # Re-classify
    classification = classifier.classify_program(ir_data, None)
    
    print(f"  Execution Environment: {classification.get('execution_environment', [])}")
    print(f"  Data Access: {classification.get('data_access', [])}")
    print(f"  Hybrid: {classification.get('hybrid', [])}")
    
    if 'DB2' in classification.get('data_access', []):
        programs_with_db2 += 1
    
    # Update IR
    ir_data['classification'] = classification
    
    # Save
    with open(ir_path, 'w') as f:
        json.dump(ir_data, f, indent=2)
    
    print(f"  ✅ Updated")

print(f"\n{'='*60}")
print(f"Summary:")
print(f"  Total programs: {len(ir_files)}")
print(f"  Programs with DB2: {programs_with_db2}")
print(f"{'='*60}")
