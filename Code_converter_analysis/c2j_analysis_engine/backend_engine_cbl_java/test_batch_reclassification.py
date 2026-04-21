#!/usr/bin/env python3
"""
Test the batch orchestrator re-classification stage directly
"""
import sys
from pathlib import Path

sys.path.insert(0, '.')

from modules.batch.services.batch_orchestrator import BatchOrchestrator

# Use existing test output
test_project = 'classification_test_1769920083'
output_dir = Path(f'output/{test_project}')
analysis_dir = output_dir / 'analysis' / 'analysis'

# Find all IR files
ir_files = {}
for ir_path in analysis_dir.glob('*/ir/IR.json'):
    program_name = ir_path.parent.parent.name
    ir_files[program_name] = ir_path

print(f"Found {len(ir_files)} IR files")
print(f"Programs: {list(ir_files.keys())}")

# Create orchestrator and run re-classification
orchestrator = BatchOrchestrator()

print("\nRunning re-classification stage...")
result = orchestrator._stage65_reclassify_programs(ir_files, output_dir)

print(f"\nResults:")
print(f"  Success: {result['success']}")
print(f"  Programs updated: {result['programs_updated']}")
print(f"  Programs with SQL: {result['programs_with_sql']}")
print(f"  Programs with DB2: {result['programs_with_db2']}")
print(f"  Errors: {len(result['errors'])}")

# Verify the IR was updated
import json
for program_name, ir_path in ir_files.items():
    with open(ir_path) as f:
        ir = json.load(f)
    
    classification = ir.get('classification', {})
    print(f"\n{program_name}:")
    print(f"  Data Access: {classification.get('data_access', [])}")
    print(f"  Hybrid: {classification.get('hybrid', [])}")
