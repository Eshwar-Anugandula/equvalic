"""
Docker Health Check Utilities
Check Docker availability and COBOL parser image status
"""
import subprocess
from typing import Dict, Any, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("utils.docker_check")


def check_docker_installed() -> Dict[str, Any]:
    """
    Check if Docker is installed and accessible
    
    Returns:
        Dictionary with status and details
    """
    try:
        result = subprocess.run(
            ["docker", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return {
                "installed": True,
                "version": result.stdout.strip(),
                "error": None
            }
        else:
            return {
                "installed": False,
                "version": None,
                "error": result.stderr.strip()
            }
    except FileNotFoundError:
        return {
            "installed": False,
            "version": None,
            "error": "Docker command not found. Docker may not be installed."
        }
    except subprocess.TimeoutExpired:
        return {
            "installed": False,
            "version": None,
            "error": "Docker command timed out."
        }
    except Exception as e:
        return {
            "installed": False,
            "version": None,
            "error": f"Error checking Docker: {str(e)}"
        }


def check_docker_daemon() -> Dict[str, Any]:
    """
    Check if Docker daemon is running
    
    Returns:
        Dictionary with status and details
    """
    try:
        result = subprocess.run(
            ["docker", "ps"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return {
                "running": True,
                "error": None
            }
        else:
            return {
                "running": False,
                "error": result.stderr.strip() or "Docker daemon not responding"
            }
    except subprocess.TimeoutExpired:
        return {
            "running": False,
            "error": "Docker daemon check timed out"
        }
    except Exception as e:
        return {
            "running": False,
            "error": f"Error checking Docker daemon: {str(e)}"
        }


def check_docker_image(image_name: str = "tree-sitter-cobol-parser") -> Dict[str, Any]:
    """
    Check if Docker image exists
    
    Args:
        image_name: Name of the Docker image to check
        
    Returns:
        Dictionary with status and details
    """
    try:
        result = subprocess.run(
            ["docker", "images", image_name, "--format", "{{.Repository}}:{{.Tag}}"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            image_info = result.stdout.strip()
            return {
                "exists": True,
                "image": image_info,
                "error": None
            }
        else:
            return {
                "exists": False,
                "image": None,
                "error": f"Docker image '{image_name}' not found. Build it with: docker build -t {image_name} ."
            }
    except subprocess.TimeoutExpired:
        return {
            "exists": False,
            "image": None,
            "error": "Docker image check timed out"
        }
    except Exception as e:
        return {
            "exists": False,
            "image": None,
            "error": f"Error checking Docker image: {str(e)}"
        }


def test_docker_image(image_name: str = "tree-sitter-cobol-parser") -> Dict[str, Any]:
    """
    Test if Docker image can run successfully
    
    Args:
        image_name: Name of the Docker image to test
        
    Returns:
        Dictionary with test results
    """
    try:
        result = subprocess.run(
            ["docker", "run", "--rm", image_name, "--help"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            return {
                "test_passed": True,
                "error": None,
                "output": result.stdout.strip()[:200]  # First 200 chars
            }
        else:
            return {
                "test_passed": False,
                "error": result.stderr.strip() or "Image test failed",
                "output": None
            }
    except subprocess.TimeoutExpired:
        return {
            "test_passed": False,
            "error": "Docker image test timed out",
            "output": None
        }
    except Exception as e:
        return {
            "test_passed": False,
            "error": f"Error testing Docker image: {str(e)}",
            "output": None
        }


def get_docker_health_status(image_name: str = "tree-sitter-cobol-parser") -> Dict[str, Any]:
    """
    Get comprehensive Docker health status
    
    Args:
        image_name: Name of the Docker image to check
        
    Returns:
        Dictionary with complete Docker health status
    """
    docker_installed = check_docker_installed()
    docker_daemon = check_docker_daemon()
    docker_image = check_docker_image(image_name)
    
    # Only test image if it exists
    docker_test = None
    if docker_image.get("exists"):
        docker_test = test_docker_image(image_name)
    
    # Overall health status
    is_healthy = (
        docker_installed.get("installed", False) and
        docker_daemon.get("running", False) and
        docker_image.get("exists", False) and
        (docker_test is None or docker_test.get("test_passed", False))
    )
    
    return {
        "healthy": is_healthy,
        "docker_installed": docker_installed,
        "docker_daemon": docker_daemon,
        "docker_image": docker_image,
        "docker_test": docker_test,
        "ready_for_parsing": is_healthy
    }

