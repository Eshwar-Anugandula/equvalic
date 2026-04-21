"""
Java Parser Service - Wraps Docker Java parser and provides Python interface
"""

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("core.java_parser_service")


class JavaParserService:
    """
    Service for parsing Java files using Docker Java parser container
    """
    
    def __init__(self, docker_image: str = "java-parser"):
        """
        Initialize Java parser service
        
        Args:
            docker_image: Docker image name for Java parser
        """
        self.docker_image = docker_image
    
    def _check_docker_available(self) -> Dict[str, Any]:
        """Check if Docker is available and the image exists"""
        try:
            # Check if docker command exists
            result = subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode != 0:
                return {"available": False, "error": "Docker command failed"}
            
            # Check if the image exists
            result = subprocess.run(
                ["docker", "images", "-q", self.docker_image],
                capture_output=True,
                text=True,
                timeout=5
            )
            image_exists = bool(result.stdout.strip())
            
            return {
                "available": True,
                "image_exists": image_exists,
                "error": None if image_exists else f"Docker image '{self.docker_image}' not found"
            }
        except FileNotFoundError:
            return {"available": False, "error": "Docker command not found in PATH"}
        except subprocess.TimeoutExpired:
            return {"available": False, "error": "Docker command timed out"}
        except Exception as e:
            return {"available": False, "error": f"Error checking Docker: {str(e)}"}

    def parse_java_files(
        self,
        java_files_dir: Path,
        output_dir: Optional[Path] = None
    ) -> Dict[str, Any]:
        """
        Parse Java files using Docker Java parser
        
        Args:
            java_files_dir: Directory containing Java source files
            output_dir: Directory where AST JSON files will be saved
            
        Returns:
            Dictionary with AST files and metadata
        """
        java_files_dir = Path(java_files_dir).resolve()
        
        if not java_files_dir.exists():
            raise FileNotFoundError(f"Java files directory not found: {java_files_dir}")
        
        # Create temporary output directory if not provided
        if output_dir is None:
            output_dir = tempfile.mkdtemp(prefix="java_ast_")
        else:
            output_dir = Path(output_dir).resolve()
            output_dir.mkdir(parents=True, exist_ok=True)
        
        # Get absolute paths for Docker volume mount
        java_abs = java_files_dir.resolve()
        output_abs = Path(output_dir).resolve()
        
        # Build Docker command
        cmd = [
            "docker", "run", "--rm",
            "-v", f"{java_abs}:/input",
            "-v", f"{output_abs}:/output",
            self.docker_image
        ]
        
        try:
            logger.info(f"Running Java parser Docker container: {' '.join(cmd)}")
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,  # 5 minute timeout
                check=False
            )
            
            if result.returncode == 0:
                # Find all generated AST JSON files
                ast_files = list(Path(output_abs).rglob("*_ast.json"))
                
                logger.info(f"Java parsing completed: {len(ast_files)} AST files generated")
                
                return {
                    "success": True,
                    "ast_files": [str(f) for f in ast_files],
                    "output_dir": str(output_abs),
                    "stdout": result.stdout,
                    "stderr": result.stderr
                }
            else:
                error_output = result.stderr or result.stdout
                logger.error(f"Java parser Docker command failed: {error_output}")
                
                return {
                    "success": False,
                    "error": f"Docker command failed: {error_output}",
                    "returncode": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr
                }
                
        except subprocess.TimeoutExpired:
            logger.error("Java parser Docker command timed out")
            return {
                "success": False,
                "error": "Docker command timed out after 5 minutes"
            }
        except FileNotFoundError:
            error_msg = "Docker command not found. Please ensure Docker is installed and available in PATH."
            logger.error(error_msg)
            return {
                "success": False,
                "error": error_msg
            }
        except Exception as e:
            logger.error(f"Error running Java parser Docker: {str(e)}")
            return {
                "success": False,
                "error": f"Error running Docker: {str(e)}"
            }

