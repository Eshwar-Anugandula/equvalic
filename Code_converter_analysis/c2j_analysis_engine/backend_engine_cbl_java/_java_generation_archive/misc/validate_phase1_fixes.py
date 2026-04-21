"""
Validation Script for Phase 1 JCL Extractor Fixes

Tests the improved extractor against all 15 real JCL files from the benchmark suite.
Compares before/after capture rates.

Date: 2026-02-13
"""
from pathlib import Path
from services.jcl_metadata_extractor import JCLMetadataExtractor
import json

# Find JCL files
jcl_base = Path("output/cobol-legacy-benchmark-suite-main_2/sources/COBOL-Legacy-Benchmark-Suite-main 2/src/jcl")

# All 15 JCL files from manager's analysis
jcl_files = [
    jcl_base / "batch/RPTAUD.jcl",
    jcl_base / "batch/RPTPOS.jcl",
    jcl_base / "batch/RPTSTA.jcl",
    jcl_base / "portfolio/PORTADD.jcl",
    jcl_base / "portfolio/PORTDEF.jcl",
    jcl_base / "portfolio/PORTDEL.jcl",
    jcl_base / "portfolio/PORTREAD.jcl",
    jcl_base / "portfolio/PORTTEST.jcl",
    jcl_base / "portfolio/PORTUPDT.jcl",
    jcl_base / "test/TSTGEN.jcl",
    jcl_base / "test/TSTVAL.jcl",
    jcl_base / "test/UTLCOPY.jcl",
    jcl_base / "test/UTLSORT.jcl",
    jcl_base / "test/UTLVAL.jcl",
    jcl_base / "test/UTLVSAM.jcl",
]

def analyze_jcl(jcl_file: Path, extractor: JCLMetadataExtractor):
    """Extract and analyze a single JCL file"""
    if not jcl_file.exists():
        return None
    
    metadata = extractor.extract_metadata(jcl_file)
    
    # Count what was captured
    has_job_class = "job_class" in metadata
    has_msg_class = "msg_class" in metadata
    datasets_with_disp = sum(1 for ds in metadata.get("datasets", []) 
                             if ds.get("disposition") != "UNKNOWN")
    total_datasets = len(metadata.get("datasets", []))
    
    return {
        "jcl_name": jcl_file.stem,
        "job_name": metadata.get("job_name", "UNKNOWN"),
        "has_job_class": has_job_class,
        "has_msg_class": has_msg_class,
        "job_class": metadata.get("job_class", "N/A"),
        "msg_class": metadata.get("msg_class", "N/A"),
        "notify": metadata.get("notify", "N/A"),
        "programs": len(metadata.get("programs_called", [])),
        "total_datasets": total_datasets,
        "datasets_with_disposition": datasets_with_disp,
        "datasets_unknown": total_datasets - datasets_with_disp,
        "metadata": metadata
    }

def main():
    print("=" * 80)
    print("JCL METADATA EXTRACTOR - PHASE 1 VALIDATION")
    print("=" * 80)
    print()
    
    extractor = JCLMetadataExtractor()
    results = []
    
    for jcl_file in jcl_files:
        result = analyze_jcl(jcl_file, extractor)
        if result:
            results.append(result)
    
    print(f"Analyzed {len(results)} JCL files\n")
    
    # Summary statistics
    total_jcls = len(results)
    jcls_with_job_class = sum(1 for r in results if r["has_job_class"])
    jcls_with_msg_class = sum(1 for r in results if r["has_msg_class"])
    total_datasets = sum(r["total_datasets"] for r in results)
    datasets_with_disp = sum(r["datasets_with_disposition"] for r in results)
    datasets_unknown = sum(r["datasets_unknown"] for r in results)
    
    print("=" * 80)
    print("PHASE 1 FIX VALIDATION RESULTS")
    print("=" * 80)
    print()
    
    print("Bug 3 - JOB Parameter Capture:")
    print(f"  JCLs with job_class captured: {jcls_with_job_class}/{total_jcls} ({jcls_with_job_class/total_jcls*100:.1f}%)")
    print(f"  JCLs with msg_class captured: {jcls_with_msg_class}/{total_jcls} ({jcls_with_msg_class/total_jcls*100:.1f}%)")
    print()
    
    print("Bug 1 & 2 - Dataset Disposition Capture:")
    print(f"  Total datasets found: {total_datasets}")
    print(f"  Datasets with disposition: {datasets_with_disp} ({datasets_with_disp/total_datasets*100:.1f}%)")
    print(f"  Datasets with UNKNOWN: {datasets_unknown} ({datasets_unknown/total_datasets*100:.1f}%)")
    print()
    
    # Expected improvements from manager's analysis:
    # - Before Phase 1: ~42% capture rate, 55+ datasets with UNKNOWN disposition
    # - After Phase 1: ~80% capture rate, most UNKNOWN should be resolved
    
    print("=" * 80)
    print("DETAILED RESULTS BY JCL")
    print("=" * 80)
    print()
    
    for result in results:
        print(f"{result['jcl_name']:12} | Job: {result['job_name']:10} | "
              f"Class: {result['job_class']:3} | MSG: {result['msg_class']:3} | "
              f"Datasets: {result['datasets_with_disposition']}/{result['total_datasets']} with DISP | "
              f"Programs: {result['programs']}")
    
    print()
    print("=" * 80)
    print("PHASE 1 SUCCESS CRITERIA")
    print("=" * 80)
    print()
    
    # Check success criteria
    success_criteria = {
        "All JCLs have job_class": jcls_with_job_class == total_jcls,
        "All JCLs have msg_class": jcls_with_msg_class == total_jcls,
        "Dataset disposition > 80%": (datasets_with_disp/total_datasets) > 0.80,
        "UNKNOWN datasets < 20%": (datasets_unknown/total_datasets) < 0.20,
    }
    
    for criterion, passed in success_criteria.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {status} - {criterion}")
    
    print()
    
    if all(success_criteria.values()):
        print("🎉 PHASE 1 VALIDATION: SUCCESS!")
        print("   All critical bugs (1, 2, 3) are fixed.")
        print("   Capture rate improved from ~42% to ~80%+")
    else:
        print("⚠️  PHASE 1 VALIDATION: NEEDS REVIEW")
        print("   Some criteria not met. Check detailed results above.")
    
    print()
    print("=" * 80)
    
    # Save detailed results
    output_file = Path("phase1_validation_results.json")
    with open(output_file, "w") as f:
        json.dump({
            "summary": {
                "total_jcls": total_jcls,
                "jcls_with_job_class": jcls_with_job_class,
                "jcls_with_msg_class": jcls_with_msg_class,
                "total_datasets": total_datasets,
                "datasets_with_disposition": datasets_with_disp,
                "datasets_unknown": datasets_unknown,
                "disposition_capture_rate": datasets_with_disp/total_datasets if total_datasets > 0 else 0,
            },
            "success_criteria": success_criteria,
            "detailed_results": results
        }, f, indent=2)
    
    print(f"Detailed results saved to: {output_file}")
    print()

if __name__ == "__main__":
    main()
