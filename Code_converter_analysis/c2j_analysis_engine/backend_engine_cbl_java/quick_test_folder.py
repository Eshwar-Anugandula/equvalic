#!/usr/bin/env python3
"""
Quick Test Folder Script - Automated Batch COBOL Analysis Testing

This script automates the COBOL analysis workflow:
1. Discovers COBOL files in repository
2. Parses COBOL files
3. Analyzes dependencies and relationships
4. Shows analysis results

Usage:
    python quick_test_folder.py <cobol_folder> [project_name]
    
Example:
    python quick_test_folder.py samples_for_testing mybatch
    python quick_test_folder.py /path/to/cobol_repo myproject

Note: This script performs analysis only (no Java generation or compilation).
"""

import sys
import os
import time
import subprocess
import requests
import json
from pathlib import Path
from datetime import datetime

# Configuration
API_BASE_URL = "http://localhost:8000"
OUTPUT_DIR = Path(__file__).parent / "output"


def print_box(title: str, status: str = "", color: str = "blue"):
    """Print a styled box in terminal"""
    colors = {
        "blue": "\033[94m",
        "green": "\033[92m",
        "yellow": "\033[93m",
        "red": "\033[91m",
        "reset": "\033[0m",
        "bold": "\033[1m",
        "cyan": "\033[96m"
    }
    
    width = 80
    c = colors.get(color, colors["blue"])
    reset = colors["reset"]
    bold = colors["bold"]
    
    print(f"\n{c}{'═' * width}{reset}")
    print(f"{c}║{reset} {bold}{title.center(width-2)}{reset} {c}║{reset}")
    if status:
        print(f"{c}║{reset} {status.center(width-2)} {c}║{reset}")
    print(f"{c}{'═' * width}{reset}\n")


def print_final_summary(project_name: str, elapsed_time: float,
                       files_processed: int, analysis_success: bool, output_path: str):
    """Print final summary box with all results"""
    colors = {
        "green": "\033[92m",
        "yellow": "\033[93m",
        "red": "\033[91m",
        "reset": "\033[0m",
        "bold": "\033[1m",
        "cyan": "\033[96m"
    }
    
    width = 80
    cyan = colors["cyan"]
    reset = colors["reset"]
    bold = colors["bold"]
    
    # Determine overall status
    if analysis_success:
        overall_color = colors["green"]
        overall_status = "✓ BATCH ANALYSIS SUCCESSFUL"
        emoji = "🎉"
    else:
        overall_color = colors["red"]
        overall_status = "✗ BATCH ANALYSIS FAILED"
        emoji = "❌"
    
    # Truncate path if too long
    if len(output_path) > 55:
        output_path = output_path[:55] + "..."
    
    print(f"\n{cyan}{'═' * width}{reset}")
    print(f"{cyan}║{reset} {bold}{'BATCH COBOL ANALYSIS SUMMARY'.center(width-2)}{reset} {cyan}║{reset}")
    print(f"{cyan}{'═' * width}{reset}")
    
    # Project info
    proj_line = f"Project: {project_name}"
    print(f"{cyan}║{reset} {proj_line:<{width-4}} {cyan}║{reset}")
    
    out_line = f"Output:  {output_path}"
    print(f"{cyan}║{reset} {out_line:<{width-4}} {cyan}║{reset}")
    
    print(f"{cyan}║{reset} {'─' * (width-2)} {cyan}║{reset}")
    
    # Results
    analysis_icon = "✓" if analysis_success else "✗"
    analysis_color = colors["green"] if analysis_success else colors["red"]
    analysis_text = f"Analysis:    {str(analysis_success).upper()}"
    print(f"{cyan}║{reset} {analysis_color}{analysis_icon}{reset} {analysis_text:<{width-6}} {cyan}║{reset}")
    
    files_text = f"Files:       {files_processed} processed"
    print(f"{cyan}║{reset}   {files_text:<{width-6}} {cyan}║{reset}")
    
    print(f"{cyan}║{reset} {'─' * (width-2)} {cyan}║{reset}")
    
    # Time
    minutes = int(elapsed_time // 60)
    seconds = int(elapsed_time % 60)
    time_str = f"{minutes}m {seconds}s" if minutes > 0 else f"{seconds}s"
    time_line = f"Total Time: {time_str}"
    print(f"{cyan}║{reset} {time_line:<{width-4}} {cyan}║{reset}")
    
    print(f"{cyan}{'═' * width}{reset}")
    
    # Overall status centered
    status_line = f"{emoji} {overall_status}"
    print(f"{cyan}║{reset} {overall_color}{bold}{status_line:^{width-2}}{reset} {cyan}║{reset}")
    
    print(f"{cyan}{'═' * width}{reset}\n")


def print_header(text):
    """Print formatted header"""
    print("\n" + "=" * 80)
    print(f"  {text}")
    print("=" * 80)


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
        payload = {
            "name": project_name,
            "description": f"Batch test project - {project_name}"
        }
        
        response = requests.post(
            f"{API_BASE_URL}/api/v1/projects",
            json=payload,
            timeout=30
        )
        
        if response.status_code == 200:
            result = response.json()
            return result.get('project_id')
        else:
            print(f"   ⚠️  Project creation failed: {response.status_code}")
            print(f"   Response: {response.text}")
            return None
            
    except Exception as e:
        print(f"   ⚠️  Error creating project: {e}")
        return None


def upload_directory_to_project(project_id, project_name, folder_path):
    """Upload all COBOL files from directory to project (preserving directory structure)"""
    try:
        cobol_extensions = {'.cob', '.cbl', '.cobol', '.cpy', '.copy'}
        files_to_upload = []
        folder_path = Path(folder_path)
        
        # Collect all COBOL files with relative paths
        for root, dirs, files in os.walk(folder_path):
            for file in files:
                if Path(file).suffix.lower() in cobol_extensions:
                    file_path = Path(root) / file
                    # Calculate relative path from folder_path
                    relative_path = file_path.relative_to(folder_path)
                    files_to_upload.append((file_path, relative_path))
        
        if not files_to_upload:
            print(f"   ⚠️  No COBOL files found in {folder_path}")
            return False
        
        print(f"   📤 Uploading {len(files_to_upload)} COBOL files (preserving structure)...")
        
        # Construct project directory path
        # The backend uses: output/{sanitized_project_name}_{first_8_chars_of_uuid}
        project_id_short = project_id.split('-')[0]
        project_dir = OUTPUT_DIR / f"{project_name}_{project_id_short}"
        
        # If that doesn't exist, try just the project name
        if not project_dir.exists():
            project_dir = OUTPUT_DIR / project_name
        
        sources_dir = project_dir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        
        # Upload each file preserving directory structure
        for file_path, relative_path in files_to_upload:
            # Read file content
            with open(file_path, 'rb') as f:
                content = f.read()
            
            # Save to sources directory preserving relative path
            dest_file = sources_dir / relative_path
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            dest_file.write_bytes(content)
            
            print(f"      ✓ {relative_path}")
        
        return True
                
    except Exception as e:
        print(f"   ⚠️  Error uploading directory: {e}")
        import traceback
        traceback.print_exc()
        return False


def batch_analyze_cobol(folder_path, project_name, parallel_processing=True, max_workers=4):
    """Analyze COBOL repository using batch API (analysis only, no Java generation)"""
    print_box("STEP 1: Batch COBOL Analysis", f"Project: {project_name}", "blue")
    
    if not os.path.exists(folder_path):
        print(f"❌ Error: Folder not found: {folder_path}")
        return None
    
    if not os.path.isdir(folder_path):
        print(f"❌ Error: Not a directory: {folder_path}")
        return None
    
    # Count files
    file_count = count_cobol_files(folder_path)
    if file_count == 0:
        print(f"❌ Error: No COBOL files found in: {folder_path}")
        return None
    
    print(f"   📁 Source folder: {folder_path}")
    print(f"   📄 COBOL files found: {file_count}")
    
    # Step 1a: Create project
    print(f"\n   📝 Creating project...")
    project_id = create_project(project_name)
    if not project_id:
        print(f"   ❌ Failed to create project")
        return None
    print(f"   ✅ Project created: {project_id}")
    
    # Step 1b: Upload all COBOL files to project
    print(f"\n   📤 Uploading COBOL files...")
    if not upload_directory_to_project(project_id, project_name, folder_path):
        print(f"   ❌ Failed to upload files")
        return None
    print(f"   ✅ All files uploaded successfully")
    
    # Step 1c: Trigger batch analysis (analysis only)
    print(f"\n   🔄 Starting batch analysis...")
    print(f"   ⚙️  Parallel processing: {parallel_processing}")
    print(f"   👷 Max workers: {max_workers}")
    print(f"   ⏳ Processing: Discovery → Parse → Dependencies...")
    print(f"   ⏳ This may take a while for large repositories...")
    
    payload = {
        "parallel_processing": parallel_processing,
        "max_workers": max_workers,
        "analysis_only": True  # Only perform analysis, no Java generation
    }
    
    try:
        # Call batch conversion API with analysis_only flag
        response = requests.post(
            f"{API_BASE_URL}/api/v1/cobol/{project_id}/convert-batch",
            json=payload,
            timeout=None  # No timeout for large repositories
        )
        
        if response.status_code == 200:
            result = response.json()
            print_box("✓ Batch Analysis", "SUCCESS", "green")
            
            # Display results
            print(f"   ✅ Files processed: {result.get('files_processed', 0)}")
            print(f"   ⏱️  Processing time: {result.get('processing_time', 0):.1f}s")
            
            # Show analysis order
            conversion_order = result.get('conversion_order', [])
            if conversion_order:
                print(f"\n   📋 Analysis order:")
                for i, file_name in enumerate(conversion_order[:10], 1):
                    print(f"      {i}. {file_name}")
                if len(conversion_order) > 10:
                    print(f"      ... and {len(conversion_order) - 10} more")
            
            # Store project info
            result['project_id'] = project_id
            result['project_name'] = project_name
            
            return result
        else:
            print(f"   ❌ Batch analysis failed: {response.status_code}")
            print(f"   Error: {response.text}")
            print_box("✗ Batch Analysis", "FAILED", "red")
            return None
            
    except Exception as e:
        print(f"   ❌ Error: {e}")
        print_box("✗ Batch Analysis", "ERROR", "red")
        return None


def show_analysis_results(output_path):
    """Show analysis results"""
    print_box("STEP 2: Analysis Results", "", "blue")
    
    output_dir = Path(output_path)
    
    if not output_dir.exists():
        print(f"   ❌ Output directory not found: {output_path}")
        return
    
    # The actual analysis directory is at output_path/analysis/analysis
    # (first 'analysis' is the module output, second is the batch analysis)
    analysis_dir = output_dir / "analysis" / "analysis"
    
    if analysis_dir.exists():
        print(f"   ✅ Analysis directory created")
        
        # List key analysis files
        key_files = [
            "project_dependency_graph.json",
            "unified/unified_architecture.json",
            "unified/generation_manifest.json",
            "unified/enriched_manifest.json"
        ]
        
        print(f"\n   📄 Key analysis artifacts:")
        for file_name in key_files:
            file_path = output_dir / "analysis" / file_name
            if file_path.exists():
                size_kb = file_path.stat().st_size / 1024
                print(f"      ✅ {file_name} ({size_kb:.1f} KB)")
            else:
                print(f"      ⚠️  {file_name} (not found)")
        
        # Count per-program analysis directories
        program_dirs = [d for d in analysis_dir.iterdir() if d.is_dir() and d.name.startswith('batch_')]
        if program_dirs:
            print(f"\n   📊 Per-program analysis: {len(program_dirs)} program(s)")
            for prog_dir in program_dirs[:3]:  # Show first 3
                print(f"      • {prog_dir.name}")
            if len(program_dirs) > 3:
                print(f"      • ... and {len(program_dirs) - 3} more")
    else:
        print(f"   ❌ Analysis directory not found")
        print(f"   Expected: {analysis_dir}")
    
    print(f"\n   📁 Full path: {output_path}\n")


def show_relationships(project_dir):
    """Show program relationships from dependency graph"""
    import json
    
    # Find dependency graph
    graph_path = project_dir / "analysis" / "project_dependency_graph.json"
    
    if not graph_path.exists():
        return
    
    try:
        with open(graph_path, 'r') as f:
            graph = json.load(f)
        
        edges = graph.get('edges', [])
        
        if not edges:
            return  # No relationships to show
        
        print_box("Program Relationships", "", "cyan")
        
        # Group edges by source
        from collections import defaultdict
        edges_by_source = defaultdict(list)
        for edge in edges:
            edges_by_source[edge['from']].append(edge['to'])
        
        # Display relationships
        for source, targets in edges_by_source.items():
            print(f"\n   📦 {source}")
            for i, target in enumerate(targets):
                is_last = (i == len(targets) - 1)
                prefix = "   └─" if is_last else "   ├─"
                print(f"{prefix} CALL → {target}")
        
        print()
        
    except Exception as e:
        # Silently skip if there's an error
        pass








def main():
    """Main test workflow"""
    print_header("COBOL Repository Analysis - Quick Batch Test Script")
    
    # Parse arguments
    if len(sys.argv) < 2:
        print("\n❌ Error: COBOL folder path required")
        print("\nUsage:")
        print("  python quick_test_folder.py <cobol_folder> [project_name]")
        print("\nExample:")
        print("  python quick_test_folder.py samples_for_testing mybatch")
        print("  python quick_test_folder.py /path/to/cobol_repo myproject")
        sys.exit(1)
    
    folder_path = sys.argv[1]
    project_name = sys.argv[2] if len(sys.argv) > 2 else f"batch_{int(time.time())}"
    
    # Check if server is running
    print("\n🔍 Checking backend server...")
    if not check_server():
        print("❌ Backend server is not running!")
        print("\nPlease start the server first:")
        print("  cd backend_engine_cbl_java")
        print("  python main.py")
        sys.exit(1)
    print("✅ Server is running")
    
    # Start timer
    start_time = time.time()
    
    # Step 1: Batch analyze COBOL repository (analysis only)
    result = batch_analyze_cobol(folder_path, project_name, parallel_processing=True, max_workers=4)
    if not result:
        print("\n❌ Batch analysis failed. Exiting.")
        sys.exit(1)
    
    # Extract results
    files_processed = result.get('files_processed', 0)
    output_path = result.get('output_path', '')
    
    # Get project directory for relationships
    project_id = result.get('project_id', '')
    project_id_short = project_id.split('-')[0] if project_id else ''
    project_dir = OUTPUT_DIR / f"{project_name}_{project_id_short}"
    if not project_dir.exists():
        project_dir = OUTPUT_DIR / project_name
    
    # Step 2: Show relationships
    if project_dir.exists():
        show_relationships(project_dir)
    
    # Step 3: Show analysis results
    if output_path:
        show_analysis_results(output_path)
    
    # Summary
    elapsed_time = time.time() - start_time
    
    print_final_summary(
        project_name=project_name,
        elapsed_time=elapsed_time,
        files_processed=files_processed,
        analysis_success=bool(result),
        output_path=output_path
    )
    
    # Exit code
    if result:
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
