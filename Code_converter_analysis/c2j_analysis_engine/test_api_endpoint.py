#!/usr/bin/env python3
"""
Test the conversion status API endpoint directly
"""
import requests
import json

# Test with the discount project
project_id = "discount"  # Try with project name first

print("=" * 80)
print("TESTING CONVERSION STATUS API")
print("=" * 80)

# Try different project IDs
test_ids = [
    "discount",  # Project name
    "3f05aa02-fb20-4516-8bc7-9005ca105fdc",  # UUID from error
]

for pid in test_ids:
    print(f"\nTesting with project_id: {pid}")
    print("-" * 80)
    
    url = f"http://localhost:8000/api/v1/cobol/{pid}/conversion-status"
    print(f"URL: {url}")
    
    try:
        response = requests.get(url)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print("✅ SUCCESS!")
            print(json.dumps(data, indent=2))
            break
        else:
            print(f"❌ FAILED: {response.text}")
    except Exception as e:
        print(f"❌ ERROR: {e}")

print("\n" + "=" * 80)
print("CHECKING PROJECTS_DB")
print("=" * 80)

# Try to list all projects
try:
    response = requests.get("http://localhost:8000/api/v1/projects")
    if response.status_code == 200:
        projects = response.json()
        print(f"\nFound {len(projects)} projects:")
        for proj in projects[:5]:  # Show first 5
            print(f"  - {proj.get('name')} (ID: {proj.get('project_id')})")
            print(f"    Dir: {proj.get('project_dir')}")
except Exception as e:
    print(f"Could not list projects: {e}")
