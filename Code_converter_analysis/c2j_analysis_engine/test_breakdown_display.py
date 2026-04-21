#!/usr/bin/env python3
"""
Test the enhanced breakdown display
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.conversion_status_service import ConversionStatusService

def test_breakdown():
    """Test the breakdown counting"""
    
    analysis_dir = Path("/Users/raghav/Downloads/code_wiki_artifacts_05f528e9-fc45-4e8b-8193-34bb498a5fc9/analysis")
    
    if not analysis_dir.exists():
        print(f"❌ Analysis directory not found: {analysis_dir}")
        return
    
    print("🔍 Testing Enhanced Breakdown Display...")
    print(f"📁 Analysis dir: {analysis_dir}\n")
    
    service = ConversionStatusService()
    
    # Count manually with breakdown
    program_dirs = list(analysis_dir.glob("batch_*"))
    print(f"📊 Found {len(program_dirs)} batch directories\n")
    
    # Initialize counters
    breakdown = {
        "cobol_batch": {"successful": 0, "partial": 0, "failed": 0},
        "cobol_cics": {"successful": 0, "partial": 0, "failed": 0},
        "jcl": {"successful": 0, "partial": 0, "failed": 0}
    }
    
    for prog_dir in program_dirs:
        prog_name = prog_dir.name.replace("batch_", "")
        
        # Check if JCL
        if service._has_jcl_metadata(prog_dir):
            breakdown["jcl"]["successful"] += 1
        else:
            # COBOL file
            status = service._check_artifact_status(prog_dir)
            is_cics = service._is_cics_program(prog_dir)
            
            file_category = "cobol_cics" if is_cics else "cobol_batch"
            
            if status == "success":
                breakdown[file_category]["successful"] += 1
            elif status == "partial":
                breakdown[file_category]["partial"] += 1
            else:
                breakdown[file_category]["failed"] += 1
    
    # Display results
    print("=" * 70)
    print("📊 DETAILED BREAKDOWN BY FILE TYPE")
    print("=" * 70)
    
    print("\n📄 COBOL BATCH:")
    print(f"  ✅ Successful: {breakdown['cobol_batch']['successful']}")
    print(f"  ⚠️  Partial:    {breakdown['cobol_batch']['partial']}")
    print(f"  ❌ Failed:     {breakdown['cobol_batch']['failed']}")
    batch_total = sum(breakdown['cobol_batch'].values())
    print(f"  📊 Total:      {batch_total}")
    
    print("\n🌐 COBOL CICS:")
    print(f"  ✅ Successful: {breakdown['cobol_cics']['successful']}")
    print(f"  ⚠️  Partial:    {breakdown['cobol_cics']['partial']}")
    print(f"  ❌ Failed:     {breakdown['cobol_cics']['failed']}")
    cics_total = sum(breakdown['cobol_cics'].values())
    print(f"  📊 Total:      {cics_total}")
    
    print("\n📜 JCL SCRIPTS:")
    print(f"  ✅ Successful: {breakdown['jcl']['successful']}")
    print(f"  ⚠️  Partial:    {breakdown['jcl']['partial']}")
    print(f"  ❌ Failed:     {breakdown['jcl']['failed']}")
    jcl_total = sum(breakdown['jcl'].values())
    print(f"  📊 Total:      {jcl_total}")
    
    # Overall totals
    total_success = breakdown['cobol_batch']['successful'] + breakdown['cobol_cics']['successful'] + breakdown['jcl']['successful']
    total_partial = breakdown['cobol_batch']['partial'] + breakdown['cobol_cics']['partial'] + breakdown['jcl']['partial']
    total_failed = breakdown['cobol_batch']['failed'] + breakdown['cobol_cics']['failed'] + breakdown['jcl']['failed']
    
    print("\n" + "=" * 70)
    print("📈 OVERALL TOTALS:")
    print(f"  ✅ Successful: {total_success}")
    print(f"  ⚠️  Partial:    {total_partial}")
    print(f"  ❌ Failed:     {total_failed}")
    print(f"  📊 Total:      {total_success + total_partial + total_failed}")
    print("=" * 70)
    
    print("\n✅ BREAKDOWN COMPLETE!")
    print("   This breakdown will now be visible in the dashboard UI.")

if __name__ == "__main__":
    test_breakdown()
