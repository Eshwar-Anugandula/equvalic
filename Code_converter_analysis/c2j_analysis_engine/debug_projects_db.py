#!/usr/bin/env python3
"""
Debug script to check what's actually in projects_db on the backend
"""
import requests
import json

print("=" * 80)
print("DEBUGGING PROJECTS_DB")
print("=" * 80)

# Get the discount project
url = "http://localhost:8000/api/v1/projects"
response = requests.get(url)

if response.status_code == 200:
    projects = response.json()
    
    # Find discount projects
    discount_projects = [p for p in projects if p['name'] == 'discount']
    
    print(f"\nFound {len(discount_projects)} discount project(s):\n")
    
    for i, proj in enumerate(discount_projects, 1):
        print(f"{i}. Project ID: {proj['project_id']}")
        print(f"   Name: {proj['name']}")
        print(f"   Status: {proj['status']}")
        print(f"   Has Analysis: {proj.get('has_analysis', False)}")
        print(f"   Created: {proj.get('created_at', 'N/A')}")
        
        # Try to get the project directory from the backend
        # The API response doesn't include project_dir, but the backend should have it
        print(f"   Note: project_dir not in API response (internal field)")
        print()
        
        # Try the conversion status endpoint
        print(f"   Testing conversion status endpoint...")
        status_url = f"http://localhost:8000/api/v1/cobol/{proj['project_id']}/conversion-status"
        status_response = requests.get(status_url)
        print(f"   Status Code: {status_response.status_code}")
        if status_response.status_code != 200:
            print(f"   Error: {status_response.text}")
        else:
            print(f"   ✅ SUCCESS!")
        print()

print("=" * 80)
print("RECOMMENDATION")
print("=" * 80)
print("""
The issue is that projects_db doesn't have project_dir set properly.
This happens when:
1. Backend was restarted and scanned existing projects
2. The scan didn't properly set project_dir for all projects

Solution: Restart the backend server to rescan projects properly.
""")
