#!/usr/bin/env python3
"""
Test script for async job flow
Tests the complete flow: create job -> poll status -> get result
"""
import requests
import time
import sys

# Configuration
BASE_URL = "http://localhost:8000/api/v1"
PROJECT_ID = None  # Will be set from command line or discovered

def test_async_job_flow(project_id: str):
    """Test the complete async job flow"""
    
    print(f"\n{'='*60}")
    print(f"Testing Async Job Flow for Project: {project_id}")
    print(f"{'='*60}\n")
    
    # Step 1: Start analysis job
    print("Step 1: Starting analysis job...")
    try:
        response = requests.post(
            f"{BASE_URL}/analysis",
            params={"project_id": project_id},
            timeout=10
        )
        response.raise_for_status()
        job_data = response.json()
        job_id = job_data["job_id"]
        print(f"✅ Job created: {job_id}")
        print(f"   Status: {job_data['status']}")
        print(f"   Message: {job_data['message']}")
    except Exception as e:
        print(f"❌ Failed to start job: {e}")
        return False
    
    # Step 2: Poll job status
    print(f"\nStep 2: Polling job status (every 3 seconds)...")
    poll_count = 0
    max_polls = 200  # 10 minutes max (200 * 3 seconds)
    
    while poll_count < max_polls:
        try:
            response = requests.get(
                f"{BASE_URL}/analysis/status/{job_id}",
                timeout=10
            )
            response.raise_for_status()
            status_data = response.json()
            
            status = status_data["status"]
            poll_count += 1
            
            # Show status update
            elapsed = poll_count * 3
            print(f"[{elapsed}s] Status: {status}", end="")
            
            if status_data.get("started_at"):
                print(f" (started at {status_data['started_at']})", end="")
            
            if status_data.get("error"):
                print(f" - Error: {status_data['error']}", end="")
            
            print()  # New line
            
            # Check if completed or failed
            if status == "COMPLETED":
                print(f"\n✅ Job completed successfully!")
                break
            elif status == "FAILED":
                print(f"\n❌ Job failed: {status_data.get('error', 'Unknown error')}")
                return False
            
            # Wait before next poll
            time.sleep(3)
            
        except Exception as e:
            print(f"⚠️ Error polling status: {e}")
            time.sleep(3)
            continue
    
    if poll_count >= max_polls:
        print(f"\n⏱️ Timeout: Job did not complete within {max_polls * 3} seconds")
        return False
    
    # Step 3: Get job result
    print(f"\nStep 3: Fetching job result...")
    try:
        response = requests.get(
            f"{BASE_URL}/analysis/result/{job_id}",
            timeout=10
        )
        response.raise_for_status()
        result_data = response.json()
        
        print(f"✅ Job result retrieved:")
        print(f"   Files processed: {result_data['result'].get('files_processed', 0)}")
        print(f"   Modules generated: {result_data['result'].get('modules_generated', 0)}")
        print(f"   Processing time: {result_data['result'].get('processing_time', 0):.1f}s")
        print(f"   Output path: {result_data['result'].get('output_path', 'N/A')}")
        
        return True
        
    except Exception as e:
        print(f"❌ Failed to get result: {e}")
        return False


def list_projects():
    """List available projects"""
    try:
        response = requests.get(f"{BASE_URL}/projects", timeout=10)
        response.raise_for_status()
        projects = response.json()
        
        if not projects:
            print("No projects found. Please upload a project first.")
            return None
        
        print("\nAvailable projects:")
        for i, project in enumerate(projects, 1):
            print(f"{i}. {project['name']} (ID: {project['id']})")
        
        return projects
        
    except Exception as e:
        print(f"❌ Failed to list projects: {e}")
        return None


if __name__ == "__main__":
    if len(sys.argv) > 1:
        project_id = sys.argv[1]
    else:
        # List projects and let user choose
        projects = list_projects()
        if not projects:
            sys.exit(1)
        
        if len(projects) == 1:
            project_id = projects[0]["id"]
            print(f"\nUsing project: {projects[0]['name']}")
        else:
            choice = input("\nEnter project number: ")
            try:
                idx = int(choice) - 1
                project_id = projects[idx]["id"]
            except (ValueError, IndexError):
                print("Invalid choice")
                sys.exit(1)
    
    # Run the test
    success = test_async_job_flow(project_id)
    
    if success:
        print(f"\n{'='*60}")
        print("✅ Async job flow test PASSED")
        print(f"{'='*60}\n")
        sys.exit(0)
    else:
        print(f"\n{'='*60}")
        print("❌ Async job flow test FAILED")
        print(f"{'='*60}\n")
        sys.exit(1)
