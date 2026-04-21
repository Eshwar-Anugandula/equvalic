#!/usr/bin/env python3
"""
Direct test of classification with SQL enrichment
"""
import json
import sys
from pathlib import Path

# Add current directory to path
sys.path.insert(0, '.')

from core.ir_enricher import IREnricher
from modules.batch.services.project_classifier import ProjectClassifier

# Test with the latest run
test_dir = Path('output/classification_test_1769919545/analysis/analysis/batch_DISCOUNT-FINAL')
ir_path = test_dir / 'ir' / 'IR.json'
preprocessed_path = test_dir / 'preprocessed' / 'DISCOUNT-FINAL_preprocessed.cbl'

print("=" * 80)
print("DIRECT CLASSIFICATION TEST")
print("=" * 80)

# Step 1: Load original IR
print("\n1. Loading original IR...")
with open(ir_path, 'r') as f:
    original_ir = json.load(f)

sql_meta_before = original_ir.get('metadata', {}).get('sql_statements', {})
print(f"   SQL metadata before enrichment: count={sql_meta_before.get('count', 0)}")

# Step 2: Enrich IR
print("\n2. Enriching IR with SQL...")
enricher = IREnricher()
enriched_ir = enricher.enrich_ir_with_sql(
    ir_path=ir_path,
    preprocessed_file=preprocessed_path,
    output_path=ir_path.parent / 'IR_test.json'  # Save to different file
)

sql_meta_after = enriched_ir.get('metadata', {}).get('sql_statements', {})
print(f"   SQL metadata after enrichment: count={sql_meta_after.get('count', 0)}")
print(f"   SQL types: {sql_meta_after.get('types', [])}")

# Step 3: Classify using enriched data
print("\n3. Classifying using enriched IR data...")
classifier = ProjectClassifier()
classification = classifier.classify_program(enriched_ir, None)

print(f"   Execution Environment: {classification.get('execution_environment', [])}")
print(f"   Data Access: {classification.get('data_access', [])}")
print(f"   Functional Role: {classification.get('functional_role', 'Unknown')}")
print(f"   Hybrid: {classification.get('hybrid', [])}")

# Step 4: Verify
print("\n4. Verification:")
if 'DB2' in classification.get('data_access', []):
    print("   ✅ DB2 detected correctly!")
else:
    print("   ❌ DB2 NOT detected!")
    
if 'Batch-DB2' in classification.get('hybrid', []):
    print("   ✅ Batch-DB2 hybrid detected correctly!")
else:
    print("   ❌ Batch-DB2 hybrid NOT detected!")

print("\n" + "=" * 80)
