"""
Test script to verify dynamic file breakdown scanning
Tests that ONLY source files are scanned (not analysis artifacts)
"""
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.project_dna_service import ProjectDnaService

def test_file_scanning():
    """Test the dynamic file scanning functionality"""
    service = ProjectDnaService()
    
    # Test with a real project directory that has both sources and analysis
    test_dir = Path("backend_engine_cbl_java/output/cobol-legacy-benchmark-suite_40f602f3")
    
    if not test_dir.exists():
        print(f"❌ Test directory not found: {test_dir}")
        # Try another directory
        test_dir = Path("samples_for_testing/bank-main")
        if not test_dir.exists():
            print(f"❌ Alternative test directory not found: {test_dir}")
            return
    
    print(f"🔍 Scanning ONLY source files in: {test_dir}/sources/")
    print("=" * 60)
    
    # Check if sources directory exists
    sources_dir = test_dir / "sources"
    if sources_dir.exists():
        print(f"✅ Sources directory found: {sources_dir}")
        # Count files manually for verification
        all_files = list(sources_dir.rglob("*"))
        source_files = [f for f in all_files if f.is_file()]
        print(f"📁 Total files in sources/: {len(source_files)}")
    else:
        print(f"⚠️  Sources directory not found: {sources_dir}")
    
    print("-" * 60)
    
    # Scan files using the service
    file_breakdown = service._scan_project_files(test_dir)
    
    if not file_breakdown:
        print("⚠️  No files found")
        return
    
    # Display results
    print(f"\n📊 File Breakdown (Total: {sum(file_breakdown.values())} files):")
    print("-" * 60)
    
    # Sort by count (descending)
    sorted_files = sorted(file_breakdown.items(), key=lambda x: x[1], reverse=True)
    
    for ext, count in sorted_files:
        bar = "█" * min(count, 50)  # Visual bar
        print(f"  {ext.upper():15s} : {count:3d} {bar}")
    
    print("\n" + "=" * 60)
    
    # Verify no analysis artifacts
    analysis_extensions = ['json', 'log', 'jsonl']
    found_artifacts = [ext for ext in file_breakdown.keys() if ext in analysis_extensions]
    
    if found_artifacts:
        print(f"⚠️  WARNING: Found analysis artifacts: {found_artifacts}")
        print("   These should NOT be included in file breakdown!")
    else:
        print("✅ GOOD: No analysis artifacts (JSON, LOG) found")
        print("   Only source files are being counted!")
    
    print("=" * 60)
    print("✅ File scanning test complete!")
    
    # Show what would be displayed in the UI
    print("\n🎨 UI Display Preview:")
    print("-" * 60)
    labels = [ext.upper() for ext, _ in sorted_files]
    counts = [count for _, count in sorted_files]
    print(f"Labels: {labels[:10]}")  # Show first 10
    print(f"Counts: {counts[:10]}")

if __name__ == "__main__":
    test_file_scanning()
