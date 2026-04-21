#!/usr/bin/env python3
"""
Quick script to list all project IDs in the backend
"""
import json
from pathlib import Path

# Path to output directory
output_dir = Path("backend_engine_cbl_java/output")

print("=" * 80)
print("PROJECT IDS IN BACKEND")
print("=" * 80)

# List all directories in output
if output_dir.exists():
    projects = []
    for project_dir in output_dir.iterdir():
        if project_dir.is_dir() and not project_dir.name.startswith('.'):
            # Check if it has analysis directory
            analysis_dir = project_dir / "analysis"
            has_analysis = analysis_dir.exists()
            
            # Check for classification report
            classification_report = analysis_dir / "classification_report.json" if has_analysis else None
            has_classification = classification_report and classification_report.exists()
            
            projects.append({
                "name": project_dir.name,
                "path": str(project_dir),
                "has_analysis": has_analysis,
                "has_classification": has_classification
            })
    
    print(f"\nFound {len(projects)} projects:\n")
    for i, proj in enumerate(projects, 1):
        print(f"{i}. {proj['name']}")
        print(f"   Path: {proj['path']}")
        print(f"   Has Analysis: {'✅' if proj['has_analysis'] else '❌'}")
        print(f"   Has Classification: {'✅' if proj['has_classification'] else '❌'}")
        print()
    
    # Show the most recent project (discount)
    discount_proj = [p for p in projects if 'discount' in p['name'].lower()]
    if discount_proj:
        print("=" * 80)
        print("DISCOUNT PROJECT DETAILS")
        print("=" * 80)
        for proj in discount_proj:
            print(f"Name: {proj['name']}")
            print(f"Path: {proj['path']}")
            
            # Try to read classification report
            if proj['has_classification']:
                report_path = Path(proj['path']) / "analysis" / "classification_report.json"
                with open(report_path) as f:
                    report = json.load(f)
                    print(f"Programs: {report.get('total_programs', 0)}")
                    print(f"Classified: {report.get('classified_count', 0)}")
else:
    print("Output directory not found!")

print("=" * 80)
print("\nNOTE: The project ID used in the API should match the directory name")
print("      or be stored in the backend's projects_db dictionary.")
print("=" * 80)
