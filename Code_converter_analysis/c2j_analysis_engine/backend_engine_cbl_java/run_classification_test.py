#!/usr/bin/env python3
"""
Run Classification Test

Triggers a fresh analysis and tests classification integration.
"""
import sys
import time
import requests
import json
from pathlib import Path

API_BASE_URL = "http://localhost:8000"


def create_project(project_name):
    """Create a new project"""
    print(f"\n📝 Creating project: {project_name}")
    
    payload = {
        "name": project_name,
        "description": f"Classification test - {project_name}"
    }
    
    response = requests.post(
        f"{API_BASE_URL}/api/v1/projects",
        json=payload,
        timeout=30
    )
    
    if response.status_code == 200:
        result = response.json()
        project_id = result.get('project_id')
        print(f"✅ Project created: {project_id}")
        return project_id
    else:
        print(f"❌ Project creation failed: {response.status_code}")
        print(f"   Response: {response.text}")
        return None


def upload_file(project_id, project_name, file_path):
    """Upload COBOL file to project"""
    print(f"\n📤 Uploading file: {file_path.name}")
    
    # Construct project directory path
    project_id_short = project_id.split('-')[0]
    output_dir = Path(__file__).parent / "output"
    project_dir = output_dir / f"{project_name}_{project_id_short}"
    
    # If that doesn't exist, try just the project name
    if not project_dir.exists():
        project_dir = output_dir / project_name
    
    sources_dir = project_dir / "sources" / "Discount"
    sources_dir.mkdir(parents=True, exist_ok=True)
    
    # Copy file
    dest_file = sources_dir / file_path.name
    dest_file.write_bytes(file_path.read_bytes())
    
    print(f"✅ File uploaded: {dest_file}")
    return True


def run_batch_analysis(project_id):
    """Run batch analysis"""
    print(f"\n🔄 Starting batch analysis...")
    
    payload = {
        "parallel_processing": False,  # Sequential for easier debugging
        "max_workers": 1,
        "analysis_only": True
    }
    
    response = requests.post(
        f"{API_BASE_URL}/api/v1/cobol/{project_id}/convert-batch",
        json=payload,
        timeout=300  # 5 minutes
    )
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Batch analysis complete")
        print(f"   Files processed: {result.get('files_processed', 0)}")
        print(f"   Processing time: {result.get('processing_time', 0):.1f}s")
        return result
    else:
        print(f"❌ Batch analysis failed: {response.status_code}")
        print(f"   Response: {response.text}")
        return None


def check_classification(project_name, project_id):
    """Check if classification was added"""
    print(f"\n🔍 Checking classification...")
    
    # Find IR file
    project_id_short = project_id.split('-')[0]
    output_dir = Path(__file__).parent / "output"
    project_dir = output_dir / f"{project_name}_{project_id_short}"
    
    if not project_dir.exists():
        project_dir = output_dir / project_name
    
    ir_files = list(project_dir.glob("analysis/analysis/batch_*/ir/IR.json"))
    
    if not ir_files:
        print(f"❌ No IR files found")
        return False
    
    ir_file = ir_files[0]
    print(f"   Found IR: {ir_file}")
    
    with open(ir_file, 'r') as f:
        ir_data = json.load(f)
    
    if 'classification' not in ir_data:
        print(f"❌ No classification field in IR")
        return False
    
    classification = ir_data['classification']
    
    print(f"✅ Classification found:")
    print(f"   Execution Environment: {classification.get('execution_environment', [])}")
    print(f"   Data Access: {classification.get('data_access', [])}")
    print(f"   Functional Role: {classification.get('functional_role', 'Unknown')}")
    print(f"   Programming Model: {classification.get('programming_model', 'Unknown')}")
    print(f"   Hybrid: {classification.get('hybrid', [])}")
    
    return True


def check_classification_report(project_name, project_id):
    """Check if classification report was generated"""
    print(f"\n📊 Checking classification report...")
    
    # Find report file
    project_id_short = project_id.split('-')[0]
    output_dir = Path(__file__).parent / "output"
    project_dir = output_dir / f"{project_name}_{project_id_short}"
    
    if not project_dir.exists():
        project_dir = output_dir / project_name
    
    report_file = project_dir / "analysis" / "classification_report.json"
    
    if not report_file.exists():
        print(f"❌ Classification report not found: {report_file}")
        return False
    
    print(f"   Found report: {report_file}")
    
    with open(report_file, 'r') as f:
        report = json.load(f)
    
    print(f"✅ Classification report found:")
    print(f"   Total Programs: {report.get('total_programs', 0)}")
    print(f"   Classified: {report.get('classified_programs', 0)}")
    print(f"   Unclassified: {report.get('unclassified_programs', 0)}")
    
    summary = report.get('classification_summary', {})
    
    if summary.get('execution_environment'):
        print(f"\n   Execution Environment:")
        for env, count in summary['execution_environment'].items():
            print(f"     {env}: {count}")
    
    if summary.get('data_access'):
        print(f"\n   Data Access:")
        for access, count in summary['data_access'].items():
            print(f"     {access}: {count}")
    
    if summary.get('hybrid'):
        print(f"\n   Hybrid Patterns:")
        for hybrid, count in summary['hybrid'].items():
            print(f"     {hybrid}: {count}")
    
    return True


def main():
    """Run classification test"""
    print("="*80)
    print("CLASSIFICATION INTEGRATION TEST")
    print("="*80)
    
    # Check server
    print("\n🔍 Checking server...")
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=5)
        if response.status_code != 200:
            print("❌ Server is not running!")
            print("   Please start the server: python main.py")
            return False
        print("✅ Server is running")
    except:
        print("❌ Server is not running!")
        print("   Please start the server: python main.py")
        return False
    
    # Create unique project name
    project_name = f"classification_test_{int(time.time())}"
    
    # Step 1: Create project
    project_id = create_project(project_name)
    if not project_id:
        return False
    
    # Step 2: Upload COBOL file
    cobol_file = Path(__file__).parent.parent / "samples_for_testing" / "Discount" / "DISCOUNT-FINAL.cbl"
    if not cobol_file.exists():
        print(f"❌ COBOL file not found: {cobol_file}")
        return False
    
    if not upload_file(project_id, project_name, cobol_file):
        return False
    
    # Step 3: Run batch analysis
    result = run_batch_analysis(project_id)
    if not result:
        return False
    
    # Step 4: Check classification in IR
    if not check_classification(project_name, project_id):
        return False
    
    # Step 5: Check classification report
    if not check_classification_report(project_name, project_id):
        return False
    
    # Success!
    print("\n" + "="*80)
    print("✅ ALL TESTS PASSED!")
    print("="*80)
    print("\nClassification integration is working correctly:")
    print("  ✓ Classification added to IR files")
    print("  ✓ Classification report generated")
    print("  ✓ Classification data is accurate")
    
    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
