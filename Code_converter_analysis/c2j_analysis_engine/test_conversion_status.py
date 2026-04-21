#!/usr/bin/env python3
"""
Test script for Conversion Status Service
Tests the service with real conversion output
"""
from pathlib import Path
import sys

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.conversion_status_service import ConversionStatusService

def test_conversion_status():
    """Test conversion status service with real data"""
    
    # Use the latest conversion output
    output_path = Path("/Users/raghav/Downloads/code_wiki_artifacts_25eef16e-e83c-4031-8c74-709bc27b6bc0")
    
    if not output_path.exists():
        print(f"❌ Output path not found: {output_path}")
        return
    
    print("🔍 Testing Conversion Status Service")
    print(f"📁 Output path: {output_path}")
    print()
    
    # Create service
    service = ConversionStatusService()
    
    # Get status (use parent directory as output_base)
    project_id = output_path.name
    output_base = output_path.parent
    
    status = service.get_conversion_status(project_id, output_base)
    
    if not status.get("success"):
        print(f"❌ Failed to get status: {status.get('error')}")
        return
    
    # Display results
    print("=" * 60)
    print("CONVERSION STATUS REPORT")
    print("=" * 60)
    print()
    
    # Input counts
    input_counts = status["input_counts"]
    print("📥 INPUT FILES:")
    print(f"  COBOL Programs: {input_counts['cobol']}")
    print(f"  Copybooks: {input_counts['copybooks']}")
    print(f"  JCL Scripts: {input_counts['jcl']}")
    print(f"  Total: {input_counts['total']}")
    print()
    
    # Output counts
    output_counts = status["output_counts"]
    total = output_counts['successful'] + output_counts['partial'] + output_counts['failed']
    success_rate = (output_counts['successful'] / total * 100) if total > 0 else 0
    
    print("📤 OUTPUT RESULTS:")
    print(f"  ✅ Successful: {output_counts['successful']}")
    print(f"  ⚠️  Partial: {output_counts['partial']}")
    print(f"  ❌ Failed: {output_counts['failed']}")
    print(f"  Total Processed: {total}")
    print(f"  Success Rate: {success_rate:.1f}%")
    print()
    
    # File status
    files = status["files"]
    print(f"📋 FILE STATUS ({len(files)} files):")
    print()
    
    # Show files with issues
    issues = [f for f in files if f['status'] != 'success']
    if issues:
        print(f"⚠️  FILES WITH ISSUES ({len(issues)}):")
        for file in issues:
            print(f"  • {file['name']}: {file['status']}")
            if file.get('issue'):
                print(f"    Issue: {file['issue']}")
            # Show failed stages
            failed_stages = [s for s in file.get('stages', []) if s['status'] == 'failed']
            if failed_stages:
                print(f"    Failed at: {', '.join(s['name'] for s in failed_stages)}")
        print()
    else:
        print("✅ All files processed successfully!")
        print()
    
    # Show sample successful file
    successful = [f for f in files if f['status'] == 'success']
    if successful:
        sample = successful[0]
        print(f"✅ SAMPLE SUCCESSFUL FILE: {sample['name']}")
        print(f"   Stages completed:")
        for stage in sample.get('stages', []):
            status_icon = '✅' if stage['status'] == 'success' else '❌'
            print(f"     {status_icon} {stage['name']}: {stage['status']}")
        print()
    
    print("=" * 60)
    print("✅ Test completed successfully!")
    print()
    
    # Return status for further inspection
    return status

if __name__ == "__main__":
    test_conversion_status()
