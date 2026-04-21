#!/usr/bin/env python3
"""
Quick Classification Test Script

Tests the classification integration by analyzing a COBOL folder and checking
that programs are correctly classified with SQL/DB2 detection.

Usage:
    python quick_test_classification.py <cobol_folder> [project_name]
    
Example:
    python quick_test_classification.py ../samples_for_testing/Discount
    python quick_test_classification.py ../samples_for_testing/bank-main mybank
"""

import sys
import os
import time
import requests
import json
from pathlib import Path
from datetime import datetime


API_BASE_URL = "http://localhost:8000"
OUTPUT_DIR = Path(__file__).parent / "output"


def print_header(text, char="="):
    """Print formatted header"""
    print(f"\n{char * 80}")
    print(f"  {text}")
    print(f"{char * 80}\n")


def check_server():
    """Check if backend server is running"""
    try:
        response = requests.get(f"{API_BASE_URL}/", timeout=5)
        return response.status_code == 200
    except:
        return False


def create_project(project_name):
    """Create a new project"""
    try:
        payload = {"name": project_name, "description": f"Classification test - {project_name}"}
        response = requests.post(f"{API_BASE_URL}/api/v1/projects", json=payload, timeout=30)
        
        if response.status_code == 200:
            return response.json().get('project_id')
        return None
    except Exception as e:
        print(f"❌ Error creating project: {e}")
        return None


def upload_directory(project_id, project_name, folder_path):
    """Upload all COBOL files from directory"""
    try:
        cobol_extensions = {'.cob', '.cbl', '.cobol', '.cpy', '.copy'}
        folder_path = Path(folder_path)
        
        # Collect files
        files_to_upload = []
        for root, dirs, files in os.walk(folder_path):
            for file in files:
                if Path(file).suffix.lower() in cobol_extensions:
                    file_path = Path(root) / file
                    relative_path = file_path.relative_to(folder_path)
                    files_to_upload.append((file_path, relative_path))
        
        if not files_to_upload:
            print(f"❌ No COBOL files found in {folder_path}")
            return False
        
        print(f"📤 Uploading {len(files_to_upload)} COBOL files...")
        
        # Determine project directory
        project_id_short = project_id.split('-')[0]
        project_dir = OUTPUT_DIR / f"{project_name}_{project_id_short}"
        if not project_dir.exists():
            project_dir = OUTPUT_DIR / project_name
        
        sources_dir = project_dir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        
        # Upload files
        for file_path, relative_path in files_to_upload:
            with open(file_path, 'rb') as f:
                content = f.read()
            dest_file = sources_dir / relative_path
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            dest_file.write_bytes(content)
            print(f"  ✓ {relative_path}")
        
        return True
    except Exception as e:
        print(f"❌ Error uploading: {e}")
        return False


def run_batch_analysis(project_id):
    """Run batch analysis"""
    try:
        print(f"\n🔄 Starting batch analysis...")
        print(f"⏳ This may take a minute...")
        
        payload = {
            "parallel_processing": True,
            "max_workers": 4,
            "analysis_only": True
        }
        
        response = requests.post(
            f"{API_BASE_URL}/api/v1/cobol/{project_id}/convert-batch",
            json=payload,
            timeout=None
        )
        
        if response.status_code == 200:
            result = response.json()
            print(f"✅ Analysis complete")
            print(f"   Files processed: {result.get('files_processed', 0)}")
            print(f"   Processing time: {result.get('processing_time', 0):.1f}s")
            return result
        else:
            print(f"❌ Analysis failed: {response.status_code}")
            print(f"   {response.text}")
            return None
    except Exception as e:
        print(f"❌ Error: {e}")
        return None


def check_classification(project_name, project_id):
    """Check classification results"""
    print_header("CLASSIFICATION RESULTS", "=")
    
    # Find project directory
    project_id_short = project_id.split('-')[0]
    project_dir = OUTPUT_DIR / f"{project_name}_{project_id_short}"
    if not project_dir.exists():
        project_dir = OUTPUT_DIR / project_name
    
    if not project_dir.exists():
        print(f"❌ Project directory not found: {project_dir}")
        return False
    
    # Find all IR files
    analysis_dir = project_dir / "analysis" / "analysis"
    if not analysis_dir.exists():
        print(f"❌ Analysis directory not found: {analysis_dir}")
        return False
    
    ir_files = list(analysis_dir.glob("*/ir/IR.json"))
    
    if not ir_files:
        print(f"❌ No IR files found in {analysis_dir}")
        return False
    
    print(f"Found {len(ir_files)} program(s) to check:\n")
    
    all_classified = True
    programs_with_sql = 0
    programs_with_db2 = 0
    programs_with_vsam = 0
    programs_with_cics = 0
    
    for ir_path in ir_files:
        program_name = ir_path.parent.parent.name.replace('batch_', '')
        
        try:
            with open(ir_path, 'r') as f:
                ir_data = json.load(f)
            
            # Get SQL metadata
            sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
            sql_count = sql_meta.get('count', 0)
            sql_types = sql_meta.get('types', [])
            sql_tables = sql_meta.get('tables', [])
            
            # Get classification
            classification = ir_data.get('classification', {})
            
            if not classification:
                print(f"❌ {program_name}: NO CLASSIFICATION FOUND")
                all_classified = False
                continue
            
            exec_env = classification.get('execution_environment', [])
            data_access = classification.get('data_access', [])
            functional_role = classification.get('functional_role', 'Unknown')
            prog_model = classification.get('programming_model', 'Unknown')
            hybrid = classification.get('hybrid', [])
            
            # Print program details
            print(f"📋 {program_name}")
            print(f"   Execution Environment: {exec_env}")
            print(f"   Data Access: {data_access}")
            print(f"   Functional Role: {functional_role}")
            print(f"   Programming Model: {prog_model}")
            print(f"   Hybrid: {hybrid}")
            
            # SQL details
            if sql_count > 0:
                programs_with_sql += 1
                print(f"   SQL Statements: {sql_count}")
                print(f"   SQL Types: {', '.join(sql_types[:5])}")
                if sql_tables:
                    print(f"   Tables: {', '.join(sql_tables)}")
                
                # Check if DB2 was detected
                if 'DB2' in data_access:
                    programs_with_db2 += 1
                    print(f"   ✅ DB2 correctly detected")
                else:
                    print(f"   ⚠️  WARNING: SQL found but DB2 not in data_access!")
                    all_classified = False
            
            # Track other classifications
            if 'VSAM' in data_access:
                programs_with_vsam += 1
            if 'CICS' in exec_env:
                programs_with_cics += 1
            
            print()
            
        except Exception as e:
            print(f"❌ {program_name}: Error reading IR - {e}\n")
            all_classified = False
    
    # Check classification report
    report_path = project_dir / "analysis" / "classification_report.json"
    if report_path.exists():
        print(f"📊 Classification Report:")
        try:
            with open(report_path, 'r') as f:
                report = json.load(f)
            
            print(f"   Total Programs: {report.get('total_programs', 0)}")
            print(f"   Classified: {report.get('classified_programs', 0)}")
            
            exec_env_summary = report.get('execution_environment', {})
            if exec_env_summary:
                print(f"\n   Execution Environment:")
                for env, count in exec_env_summary.items():
                    print(f"     • {env}: {count}")
            
            data_access_summary = report.get('data_access', {})
            if data_access_summary:
                print(f"\n   Data Access:")
                for access, count in data_access_summary.items():
                    print(f"     • {access}: {count}")
            
            hybrid_summary = report.get('hybrid', {})
            if hybrid_summary:
                print(f"\n   Hybrid:")
                for hyb, count in hybrid_summary.items():
                    print(f"     • {hyb}: {count}")
            
            print()
        except Exception as e:
            print(f"   ⚠️  Error reading report: {e}\n")
    else:
        print(f"⚠️  Classification report not found: {report_path}\n")
    
    # Summary
    print_header("SUMMARY", "-")
    print(f"Total Programs: {len(ir_files)}")
    print(f"Programs with SQL: {programs_with_sql}")
    print(f"Programs with DB2 detected: {programs_with_db2}")
    print(f"Programs with VSAM: {programs_with_vsam}")
    print(f"Programs with CICS: {programs_with_cics}")
    
    if all_classified and programs_with_sql == programs_with_db2:
        print(f"\n✅ ALL TESTS PASSED!")
        print(f"   Classification is working correctly")
        return True
    else:
        print(f"\n⚠️  ISSUES DETECTED")
        if programs_with_sql > programs_with_db2:
            print(f"   {programs_with_sql - programs_with_db2} program(s) have SQL but DB2 not detected")
            print(f"   This indicates the classification fix may not be active")
            print(f"\n💡 Solution: Restart the FastAPI server to load the updated code:")
            print(f"   1. Stop the server (Ctrl+C)")
            print(f"   2. Restart: python main.py")
            print(f"   3. Run this test again")
        return False


def main():
    """Main test workflow"""
    print_header("CLASSIFICATION INTEGRATION TEST")
    
    # Parse arguments
    if len(sys.argv) < 2:
        print("❌ Error: COBOL folder path required\n")
        print("Usage:")
        print("  python quick_test_classification.py <cobol_folder> [project_name]\n")
        print("Example:")
        print("  python quick_test_classification.py ../samples_for_testing/Discount")
        print("  python quick_test_classification.py ../samples_for_testing/bank-main mybank")
        sys.exit(1)
    
    folder_path = sys.argv[1]
    project_name = sys.argv[2] if len(sys.argv) > 2 else f"classtest_{int(time.time())}"
    
    # Validate folder
    if not os.path.exists(folder_path):
        print(f"❌ Error: Folder not found: {folder_path}")
        sys.exit(1)
    
    # Check server
    print("🔍 Checking server...")
    if not check_server():
        print("❌ Backend server is not running!\n")
        print("Please start the server first:")
        print("  cd backend_engine_cbl_java")
        print("  python main.py")
        sys.exit(1)
    print("✅ Server is running\n")
    
    # Create project
    print(f"📝 Creating project: {project_name}")
    project_id = create_project(project_name)
    if not project_id:
        print("❌ Failed to create project")
        sys.exit(1)
    print(f"✅ Project created: {project_id}\n")
    
    # Upload files
    if not upload_directory(project_id, project_name, folder_path):
        print("❌ Failed to upload files")
        sys.exit(1)
    print("✅ Files uploaded\n")
    
    # Run analysis
    result = run_batch_analysis(project_id)
    if not result:
        print("❌ Analysis failed")
        sys.exit(1)
    
    # Check classification
    success = check_classification(project_name, project_id)
    
    # Exit
    if success:
        print("\n" + "=" * 80)
        print("  ✅ CLASSIFICATION TEST PASSED")
        print("=" * 80 + "\n")
        sys.exit(0)
    else:
        print("\n" + "=" * 80)
        print("  ⚠️  CLASSIFICATION TEST FAILED")
        print("=" * 80 + "\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
