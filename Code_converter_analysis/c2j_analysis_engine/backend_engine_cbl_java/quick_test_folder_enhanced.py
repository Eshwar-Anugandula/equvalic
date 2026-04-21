#!/usr/bin/env python3
"""
Enhanced Quick Test Folder Script - Complete COBOL Analysis with Latest Improvements

Features:
- Batch COBOL analysis
- Detailed classification results
- SQL extraction with JOIN table detection
- Table extraction improvements
- Comprehensive reporting

Usage:
    python quick_test_folder_enhanced.py <cobol_folder> [project_name]
    
Example:
    python quick_test_folder_enhanced.py ../samples_for_testing/Discount
    python quick_test_folder_enhanced.py ../samples_for_testing/bank-main mybank
"""

import sys
import os
import time
import requests
import json
from pathlib import Path
from datetime import datetime
from collections import defaultdict


API_BASE_URL = "http://localhost:8000"
OUTPUT_DIR = Path(__file__).parent / "output"


def print_header(text, char="=", width=80):
    """Print formatted header"""
    print(f"\n{char * width}")
    print(f"  {text}")
    print(f"{char * width}\n")


def print_section(text, char="-", width=80):
    """Print section divider"""
    print(f"\n{char * width}")
    print(f"{text}")
    print(f"{char * width}")


def check_server():
    """Check if backend server is running"""
    try:
        response = requests.get(f"{API_BASE_URL}/", timeout=5)
        return response.status_code == 200
    except:
        return False


def count_cobol_files(folder_path):
    """Count COBOL files in folder"""
    cobol_extensions = {'.cob', '.cbl', '.cobol', '.cpy', '.copy'}
    count = 0
    for root, dirs, files in os.walk(folder_path):
        for file in files:
            if Path(file).suffix.lower() in cobol_extensions:
                count += 1
    return count


def create_project(project_name):
    """Create a new project"""
    try:
        payload = {"name": project_name, "description": f"Enhanced test - {project_name}"}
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
        print(f"⏳ Processing: Discovery → Parse → IR → SQL → Classification...")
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


def analyze_results(project_name, project_id):
    """Comprehensive analysis of results"""
    print_header("ANALYSIS RESULTS", "=")
    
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
    
    print(f"Found {len(ir_files)} program(s)\n")
    
    # Statistics
    total_programs = len(ir_files)
    programs_with_sql = 0
    programs_with_db2 = 0
    programs_with_vsam = 0
    programs_with_cics = 0
    total_sql_statements = 0
    all_tables = set()
    all_sql_types = set()
    classification_summary = defaultdict(lambda: defaultdict(int))
    
    # Detailed SQL tracking
    sql_command_counts = defaultdict(int)  # Count of each SQL command type
    table_usage = defaultdict(lambda: {'programs': set(), 'operations': defaultdict(int)})  # Track table usage
    program_sql_details = {}  # Store per-program SQL details
    
    # Analyze each program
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
            
            # Print program details
            print_section(f"📋 {program_name}")
            
            if classification:
                exec_env = classification.get('execution_environment', [])
                data_access = classification.get('data_access', [])
                functional_role = classification.get('functional_role', 'Unknown')
                prog_model = classification.get('programming_model', 'Unknown')
                hybrid = classification.get('hybrid', [])
                
                print(f"Classification:")
                print(f"  • Execution Environment: {', '.join(exec_env) if exec_env else 'None'}")
                print(f"  • Data Access: {', '.join(data_access) if data_access else 'None'}")
                print(f"  • Functional Role: {functional_role}")
                print(f"  • Programming Model: {prog_model}")
                if hybrid:
                    print(f"  • Hybrid: {', '.join(hybrid)}")
                
                # Update statistics
                for env in exec_env:
                    classification_summary['execution_environment'][env] += 1
                for access in data_access:
                    classification_summary['data_access'][access] += 1
                classification_summary['functional_role'][functional_role] += 1
                classification_summary['programming_model'][prog_model] += 1
                for hyb in hybrid:
                    classification_summary['hybrid'][hyb] += 1
                
                # Track specific types
                if 'DB2' in data_access:
                    programs_with_db2 += 1
                if 'VSAM' in data_access:
                    programs_with_vsam += 1
                if 'CICS' in exec_env:
                    programs_with_cics += 1
            else:
                print(f"  ⚠️  No classification found")
            
            # SQL details
            if sql_count > 0:
                programs_with_sql += 1
                total_sql_statements += sql_count
                all_sql_types.update(sql_types)
                all_tables.update(sql_tables)
                
                # Track SQL command counts
                for sql_type in sql_types:
                    sql_command_counts[sql_type] += 1
                
                # Track table usage
                for table in sql_tables:
                    table_usage[table]['programs'].add(program_name)
                    # Try to determine operation type for each table
                    for sql_type in sql_types:
                        if sql_type in ['SELECT', 'INSERT', 'UPDATE', 'DELETE']:
                            table_usage[table]['operations'][sql_type] += 1
                
                # Store program SQL details
                program_sql_details[program_name] = {
                    'count': sql_count,
                    'types': sql_types,
                    'tables': sql_tables
                }
                
                print(f"\nSQL Analysis:")
                print(f"  • SQL Statements: {sql_count}")
                print(f"  • SQL Commands: {', '.join(sql_types[:8])}")
                if len(sql_types) > 8:
                    print(f"    ... and {len(sql_types) - 8} more")
                
                if sql_tables:
                    print(f"  • Tables Accessed ({len(sql_tables)}): {', '.join(sql_tables)}")
                    if 'DB2' in classification.get('data_access', []):
                        print(f"  ✅ DB2 correctly detected")
                    else:
                        print(f"  ⚠️  WARNING: SQL found but DB2 not detected!")
                else:
                    print(f"  • Tables: None extracted")
            
            print()
            
        except Exception as e:
            print(f"❌ {program_name}: Error reading IR - {e}\n")
    
    # Overall Statistics
    print_header("PROJECT STATISTICS", "=")
    
    print(f"Programs:")
    print(f"  • Total Programs: {total_programs}")
    print(f"  • Programs with SQL: {programs_with_sql}")
    print(f"  • Programs with DB2: {programs_with_db2}")
    print(f"  • Programs with VSAM: {programs_with_vsam}")
    print(f"  • Programs with CICS: {programs_with_cics}")
    
    if total_sql_statements > 0:
        print(f"\nSQL Statistics:")
        print(f"  • Total SQL Statements: {total_sql_statements}")
        print(f"  • Unique SQL Command Types: {len(all_sql_types)}")
        print(f"  • Unique Tables Accessed: {len(all_tables)}")
    
    # Detailed SQL Command Breakdown
    if sql_command_counts:
        print_section("SQL COMMAND BREAKDOWN")
        print(f"Detailed breakdown of all SQL commands found:\n")
        
        # Sort by count (most used first)
        sorted_commands = sorted(sql_command_counts.items(), key=lambda x: x[1], reverse=True)
        
        # Categorize commands
        dml_commands = ['SELECT', 'INSERT', 'UPDATE', 'DELETE']
        ddl_commands = ['CREATE', 'DROP', 'ALTER', 'TRUNCATE']
        tcl_commands = ['COMMIT', 'ROLLBACK']
        connection_commands = ['CONNECT', 'DISCONNECT']
        cursor_commands = ['DECLARE', 'OPEN', 'FETCH', 'CLOSE']
        other_commands = ['INCLUDE', 'BEGIN', 'END', 'CALL', 'MERGE']
        
        def print_command_category(title, commands, command_list):
            category_commands = [(cmd, count) for cmd, count in commands if cmd in command_list]
            if category_commands:
                print(f"\n{title}:")
                for cmd, count in category_commands:
                    percentage = (count / total_sql_statements) * 100
                    bar = '█' * min(int(percentage / 2), 50)
                    print(f"  {cmd:15} : {count:3} ({percentage:5.1f}%) {bar}")
        
        print_command_category("Data Manipulation (DML)", sorted_commands, dml_commands)
        print_command_category("Transaction Control", sorted_commands, tcl_commands)
        print_command_category("Cursor Operations", sorted_commands, cursor_commands)
        print_command_category("Connection Management", sorted_commands, connection_commands)
        print_command_category("Data Definition (DDL)", sorted_commands, ddl_commands)
        
        # Other commands
        other_found = [(cmd, count) for cmd, count in sorted_commands 
                       if cmd not in dml_commands + ddl_commands + tcl_commands + 
                          connection_commands + cursor_commands]
        if other_found:
            print_command_category("Other SQL Commands", other_found, [cmd for cmd, _ in other_found])
    
    # Detailed Table Usage Analysis
    if table_usage:
        print_section("TABLE USAGE ANALYSIS")
        print(f"Detailed breakdown of table access patterns:\n")
        print(f"Total Unique Tables: {len(table_usage)}\n")
        
        # Sort tables by number of programs using them
        sorted_tables = sorted(table_usage.items(), 
                              key=lambda x: len(x[1]['programs']), 
                              reverse=True)
        
        for table_name, usage_info in sorted_tables:
            programs = usage_info['programs']
            operations = usage_info['operations']
            
            print(f"📊 {table_name}")
            print(f"   Used by {len(programs)} program(s): {', '.join(sorted(programs))}")
            
            if operations:
                ops_str = []
                for op in ['SELECT', 'INSERT', 'UPDATE', 'DELETE']:
                    if op in operations:
                        ops_str.append(f"{op}({operations[op]})")
                if ops_str:
                    print(f"   Operations: {', '.join(ops_str)}")
            print()
    
    # Per-Program SQL Summary
    if program_sql_details:
        print_section("PER-PROGRAM SQL SUMMARY")
        print(f"SQL usage breakdown by program:\n")
        
        # Sort by SQL statement count
        sorted_programs = sorted(program_sql_details.items(), 
                                key=lambda x: x[1]['count'], 
                                reverse=True)
        
        for prog_name, details in sorted_programs:
            print(f"📋 {prog_name}")
            print(f"   SQL Statements: {details['count']}")
            print(f"   Commands: {', '.join(details['types'][:10])}")
            if len(details['types']) > 10:
                print(f"             ... and {len(details['types']) - 10} more")
            if details['tables']:
                print(f"   Tables: {', '.join(details['tables'])}")
            print()
    
    # Data Flow Insights
    if table_usage and program_sql_details:
        print_section("DATA FLOW INSIGHTS")
        
        # Identify read vs write patterns
        read_tables = set()
        write_tables = set()
        read_write_tables = set()
        
        for table_name, usage_info in table_usage.items():
            operations = usage_info['operations']
            has_read = 'SELECT' in operations
            has_write = any(op in operations for op in ['INSERT', 'UPDATE', 'DELETE'])
            
            if has_read and has_write:
                read_write_tables.add(table_name)
            elif has_read:
                read_tables.add(table_name)
            elif has_write:
                write_tables.add(table_name)
        
        if read_tables:
            print(f"\n📖 Read-Only Tables ({len(read_tables)}):")
            print(f"   {', '.join(sorted(read_tables))}")
            print(f"   → These tables are only queried (SELECT)")
        
        if write_tables:
            print(f"\n✏️  Write-Only Tables ({len(write_tables)}):")
            print(f"   {', '.join(sorted(write_tables))}")
            print(f"   → These tables are only modified (INSERT/UPDATE/DELETE)")
        
        if read_write_tables:
            print(f"\n🔄 Read-Write Tables ({len(read_write_tables)}):")
            print(f"   {', '.join(sorted(read_write_tables))}")
            print(f"   → These tables are both queried and modified")
        
        # Transaction patterns
        has_commit = 'COMMIT' in sql_command_counts
        has_rollback = 'ROLLBACK' in sql_command_counts
        
        if has_commit or has_rollback:
            print(f"\n💾 Transaction Management:")
            if has_commit:
                print(f"   ✅ COMMIT statements found ({sql_command_counts.get('COMMIT', 0)})")
            if has_rollback:
                print(f"   ↩️  ROLLBACK statements found ({sql_command_counts.get('ROLLBACK', 0)})")
            print(f"   → Programs use explicit transaction control")
        
        # Cursor usage
        cursor_ops = {k: v for k, v in sql_command_counts.items() 
                     if k in ['DECLARE', 'OPEN', 'FETCH', 'CLOSE']}
        if cursor_ops:
            print(f"\n🔍 Cursor Usage:")
            for op, count in cursor_ops.items():
                print(f"   {op}: {count}")
            print(f"   → Programs use cursor-based data processing")
        
        print()
    
    # Classification breakdown
    if classification_summary:
        print(f"\nClassification Breakdown:")
        
        if classification_summary['execution_environment']:
            print(f"\n  Execution Environment:")
            for env, count in sorted(classification_summary['execution_environment'].items()):
                print(f"    • {env}: {count}")
        
        if classification_summary['data_access']:
            print(f"\n  Data Access:")
            for access, count in sorted(classification_summary['data_access'].items()):
                print(f"    • {access}: {count}")
        
        if classification_summary['functional_role']:
            print(f"\n  Functional Role:")
            for role, count in sorted(classification_summary['functional_role'].items()):
                print(f"    • {role}: {count}")
        
        if classification_summary['programming_model']:
            print(f"\n  Programming Model:")
            for model, count in sorted(classification_summary['programming_model'].items()):
                print(f"    • {model}: {count}")
        
        if classification_summary['hybrid']:
            print(f"\n  Hybrid Types:")
            for hyb, count in sorted(classification_summary['hybrid'].items()):
                print(f"    • {hyb}: {count}")
    
    # Check classification report
    report_path = project_dir / "analysis" / "classification_report.json"
    if report_path.exists():
        print(f"\n📊 Classification Report: {report_path}")
    
    # Output location
    print(f"\n📁 Full Output: {project_dir}")
    
    # Generate Recommendations
    print_section("RECOMMENDATIONS & INSIGHTS")
    
    recommendations = []
    
    # Database recommendations
    if programs_with_db2 > 0:
        recommendations.append(f"✅ DB2 Database: {programs_with_db2} program(s) use DB2")
        recommendations.append(f"   → Plan for DB2 to modern database migration")
        recommendations.append(f"   → Consider connection pooling for {programs_with_db2} program(s)")
    
    # Table complexity
    if len(all_tables) > 10:
        recommendations.append(f"⚠️  High Table Count: {len(all_tables)} unique tables accessed")
        recommendations.append(f"   → Consider data model documentation")
        recommendations.append(f"   → Review table relationships and dependencies")
    elif len(all_tables) > 0:
        recommendations.append(f"✅ Moderate Complexity: {len(all_tables)} tables accessed")
    
    # SQL complexity
    if total_sql_statements > 50:
        recommendations.append(f"⚠️  High SQL Usage: {total_sql_statements} SQL statements")
        recommendations.append(f"   → Consider ORM framework for Java migration")
        recommendations.append(f"   → Plan for comprehensive database testing")
    elif total_sql_statements > 0:
        recommendations.append(f"✅ Moderate SQL Usage: {total_sql_statements} statements")
    
    # Transaction patterns
    if 'COMMIT' in sql_command_counts and 'ROLLBACK' in sql_command_counts:
        recommendations.append(f"✅ Transaction Control: Explicit COMMIT/ROLLBACK found")
        recommendations.append(f"   → Preserve transaction boundaries in migration")
    
    # Cursor usage
    if 'DECLARE' in sql_command_counts:
        cursor_count = sql_command_counts.get('DECLARE', 0)
        recommendations.append(f"🔍 Cursor Usage: {cursor_count} cursor(s) declared")
        recommendations.append(f"   → Consider converting to result set processing")
        recommendations.append(f"   → May need pagination for large datasets")
    
    # CICS programs
    if programs_with_cics > 0:
        recommendations.append(f"⚠️  CICS Programs: {programs_with_cics} program(s)")
        recommendations.append(f"   → Requires CICS to REST API conversion")
        recommendations.append(f"   → Plan for transaction management migration")
    
    # VSAM files
    if programs_with_vsam > 0:
        recommendations.append(f"📁 VSAM Files: {programs_with_vsam} program(s)")
        recommendations.append(f"   → Consider migrating to relational database")
        recommendations.append(f"   → Or use file-based storage with indexing")
    
    # Legacy code
    if classification_summary['programming_model'].get('Legacy/Unstructured COBOL', 0) > 0:
        legacy_count = classification_summary['programming_model']['Legacy/Unstructured COBOL']
        recommendations.append(f"⚠️  Legacy Code: {legacy_count} program(s) use GO TO")
        recommendations.append(f"   → Higher refactoring effort required")
        recommendations.append(f"   → Consider code modernization before migration")
    
    if recommendations:
        for rec in recommendations:
            print(rec)
    else:
        print("No specific recommendations at this time.")
    
    print()
    
    return True


def show_improvements():
    """Show what improvements are included"""
    print_header("LATEST IMPROVEMENTS INCLUDED", "=")
    print("✅ Classification Integration:")
    print("   • Execution environment detection (Batch, CICS, IMS)")
    print("   • Data access detection (DB2, VSAM, QSAM, MQ)")
    print("   • Functional role classification")
    print("   • Hybrid type identification (Batch-DB2, CICS-DB2, etc.)")
    print()
    print("✅ SQL Extraction Enhancements:")
    print("   • JOIN table extraction (INNER, LEFT, RIGHT, FULL, CROSS)")
    print("   • Comma-separated table detection (FROM T1, T2, T3)")
    print("   • INSERT with SELECT support")
    print("   • Schema-qualified table names (SCHEMA.TABLE)")
    print("   • MERGE statement support")
    print("   • Table alias filtering")
    print()
    print("✅ Comprehensive Reporting:")
    print("   • Per-program classification details")
    print("   • SQL statement analysis")
    print("   • Table extraction with improvements")
    print("   • Project-level statistics")
    print("   • Classification breakdown")


def main():
    """Main test workflow"""
    print_header("ENHANCED COBOL ANALYSIS - QUICK TEST")
    
    # Parse arguments
    if len(sys.argv) < 2:
        print("❌ Error: COBOL folder path required\n")
        print("Usage:")
        print("  python quick_test_folder_enhanced.py <cobol_folder> [project_name]\n")
        print("Example:")
        print("  python quick_test_folder_enhanced.py ../samples_for_testing/Discount")
        print("  python quick_test_folder_enhanced.py ../samples_for_testing/bank-main mybank")
        sys.exit(1)
    
    folder_path = sys.argv[1]
    project_name = sys.argv[2] if len(sys.argv) > 2 else f"enhanced_{int(time.time())}"
    
    # Validate folder
    if not os.path.exists(folder_path):
        print(f"❌ Error: Folder not found: {folder_path}")
        sys.exit(1)
    
    # Count files
    file_count = count_cobol_files(folder_path)
    if file_count == 0:
        print(f"❌ Error: No COBOL files found in {folder_path}")
        sys.exit(1)
    
    print(f"📁 Source folder: {folder_path}")
    print(f"📄 COBOL files found: {file_count}")
    
    # Check server
    print(f"\n🔍 Checking server...")
    if not check_server():
        print("❌ Backend server is not running!\n")
        print("Please start the server first:")
        print("  cd backend_engine_cbl_java")
        print("  python main.py")
        sys.exit(1)
    print("✅ Server is running")
    
    # Show improvements
    show_improvements()
    
    # Start timer
    start_time = time.time()
    
    # Create project
    print_header("STEP 1: PROJECT SETUP", "-")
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
    print("✅ Files uploaded")
    
    # Run analysis
    print_header("STEP 2: BATCH ANALYSIS", "-")
    result = run_batch_analysis(project_id)
    if not result:
        print("❌ Analysis failed")
        sys.exit(1)
    
    # Analyze results
    print_header("STEP 3: DETAILED ANALYSIS", "-")
    success = analyze_results(project_name, project_id)
    
    # Summary
    elapsed_time = time.time() - start_time
    
    print_header("SUMMARY", "=")
    print(f"Project: {project_name}")
    print(f"Files Processed: {result.get('files_processed', 0)}")
    print(f"Total Time: {elapsed_time:.1f}s")
    
    if success:
        print(f"\n✅ ANALYSIS COMPLETE!")
        print(f"\nAll latest improvements applied:")
        print(f"  ✓ Classification integration")
        print(f"  ✓ Enhanced SQL extraction")
        print(f"  ✓ JOIN table detection")
        print(f"  ✓ Comprehensive reporting")
        sys.exit(0)
    else:
        print(f"\n⚠️  ANALYSIS COMPLETED WITH ISSUES")
        sys.exit(1)


if __name__ == "__main__":
    main()
