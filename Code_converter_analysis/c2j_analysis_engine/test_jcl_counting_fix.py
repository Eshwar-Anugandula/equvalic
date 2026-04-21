#!/usr/bin/env python3
"""
Test JCL counting fix in conversion status service
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.conversion_status_service import ConversionStatusService

def test_jcl_counting():
    """Test that JCL files with metadata are counted as successful"""
    
    service = ConversionStatusService()
    # The service expects the parent directory, it will look for analysis/analysis inside
    # But this artifact has analysis directly, so we need to adjust
    project_dir = Path("/Users/raghav/Downloads/code_wiki_artifacts_05f528e9-fc45-4e8b-8193-34bb498a5fc9")
    
    if not project_dir.exists():
        print(f"❌ Project directory not found: {project_dir}")
        return
    
    print("🔍 Testing JCL counting fix...")
    print(f"📁 Project: {project_dir.name}\n")
    
    # Get conversion status (don't save to disk to avoid overwriting)
    status = service.get_conversion_status(
        project_id=project_dir.name,
        project_dir=project_dir,
        save_to_disk=False
    )
    
    if not status.get("success"):
        print(f"❌ Failed to get status: {status.get('error')}")
        return
    
    # Display results
    input_counts = status["input_counts"]
    output_counts = status["output_counts"]
    
    print("📊 INPUT COUNTS:")
    print(f"  COBOL Programs: {input_counts['cobol']} ({input_counts['cobol_batch']} Batch, {input_counts['cobol_cics']} CICS)")
    print(f"  Copybooks: {input_counts['copybooks']}")
    print(f"  JCL Scripts: {input_counts['jcl']}")
    print(f"  Total: {input_counts['total']}\n")
    
    print("📈 OUTPUT COUNTS:")
    print(f"  ✅ Successful: {output_counts['successful']}")
    print(f"  ⚠️  Partial: {output_counts['partial']}")
    print(f"  ❌ Failed: {output_counts['failed']}")
    print(f"  📊 Total: {output_counts['total']}\n")
    
    # Count JCL files in the files list
    jcl_files = [f for f in status["files"] if f["type"] == "jcl"]
    cobol_files = [f for f in status["files"] if f["type"] == "cobol"]
    
    print("📋 FILE BREAKDOWN:")
    print(f"  COBOL files: {len(cobol_files)}")
    print(f"  JCL files: {len(jcl_files)}")
    print(f"  Total files: {len(status['files'])}\n")
    
    # Verify the fix
    print("✅ VERIFICATION:")
    
    # Expected: 42 COBOL files total
    cobol_success = len([f for f in cobol_files if f["status"] == "success"])
    cobol_partial = len([f for f in cobol_files if f["status"] == "partial"])
    cobol_failed = len([f for f in cobol_files if f["status"] == "failed"])
    
    print(f"  COBOL: {cobol_success} success, {cobol_partial} partial, {cobol_failed} failed")
    
    # Expected: 10 JCL files with metadata_extracted (should count as successful)
    jcl_metadata = len([f for f in jcl_files if f["status"] == "metadata_extracted"])
    print(f"  JCL: {jcl_metadata} with metadata extracted")
    
    # Check if JCL files are now counted as successful
    expected_successful = cobol_success + jcl_metadata
    expected_total = len(cobol_files) + len(jcl_files)
    
    print(f"\n  Expected successful: {expected_successful}")
    print(f"  Actual successful: {output_counts['successful']}")
    print(f"  Expected total: {expected_total}")
    print(f"  Actual total: {output_counts['total']}")
    
    if output_counts['successful'] == expected_successful:
        print("\n✅ FIX VERIFIED: JCL files are now counted as successful!")
    else:
        print(f"\n❌ FIX INCOMPLETE: Expected {expected_successful} successful, got {output_counts['successful']}")
    
    if output_counts['failed'] == cobol_failed:
        print("✅ Failed count is correct (only COBOL failures)")
    else:
        print(f"⚠️  Failed count: expected {cobol_failed}, got {output_counts['failed']}")

if __name__ == "__main__":
    test_jcl_counting()
