#!/usr/bin/env python3
"""
Maven Compilation Tester - Docker Integration
Provides Python interface for testing Java compilation using Maven in Docker
"""

import os
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import logging
from utils.path_utils import safe_mkdir, safe_open

class MavenCompilationTester:
    """
    Docker-based Maven compilation tester for converted Java code
    """
    
    def __init__(self, 
                 docker_image: str = "java-compilation-test",
                 workspace_path: str = "/workspace",
                 output_path: str = "./output"):
        self.docker_image = docker_image
        self.workspace_path = workspace_path
        self.output_path = Path(output_path)
        self.logger = logging.getLogger(__name__)
        
        # Ensure output directory exists
        safe_mkdir(self.output_path)
    
    def build_docker_image(self) -> bool:
        """Build the Maven compilation test Docker image"""
        try:
            cmd = [
                "docker", "build", 
                "-f", "Dockerfile.compilation-test",
                "-t", self.docker_image,
                "."
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, cwd=".")
            
            if result.returncode == 0:
                self.logger.info("Docker image built successfully")
                return True
            else:
                self.logger.error(f"Docker build failed: {result.stderr}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error building Docker image: {e}")
            return False
    
    def test_compilation(self, 
                        java_project_path: str,
                        project_name: str = None) -> Dict:
        """
        Test Java project compilation using Maven in Docker
        
        Args:
            java_project_path: Path to Java project with pom.xml
            project_name: Optional project name for output organization
            
        Returns:
            Dict with compilation results
        """
        if not project_name:
            project_name = Path(java_project_path).name
            
        # Prepare output directory
        test_output_dir = self.output_path / project_name
        safe_mkdir(test_output_dir)
        
        try:
            # Docker run command
            cmd = [
                "docker", "run", "--rm",
                "-v", f"{os.path.abspath(java_project_path)}:/workspace/project",
                "-v", f"{os.path.abspath(test_output_dir)}:/workspace/output",
                self.docker_image,
                "compile-test", "/workspace/project", "/workspace/output"
            ]
            
            self.logger.info(f"Running compilation test for {project_name}")
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            # Parse results
            compilation_result = self._parse_compilation_results(test_output_dir, result)
            compilation_result['project_name'] = project_name
            compilation_result['project_path'] = java_project_path
            
            return compilation_result
            
        except Exception as e:
            self.logger.error(f"Error running compilation test: {e}")
            return {
                'success': False,
                'error': str(e),
                'project_name': project_name,
                'project_path': java_project_path
            }
    
    def batch_test_compilation(self, 
                              projects: List[str],
                              parallel: bool = False) -> List[Dict]:
        """
        Test multiple Java projects
        
        Args:
            projects: List of paths to Java projects
            parallel: Whether to run tests in parallel (future enhancement)
            
        Returns:
            List of compilation results
        """
        results = []
        
        for project_path in projects:
            if Path(project_path).exists():
                result = self.test_compilation(project_path)
                results.append(result)
            else:
                self.logger.warning(f"Project path not found: {project_path}")
                results.append({
                    'success': False,
                    'error': 'Project path not found',
                    'project_path': project_path
                })
        
        return results
    
    def _parse_compilation_results(self, output_dir: Path, docker_result) -> Dict:
        """Parse compilation test results from output files"""
        result = {
            'success': False,
            'compilation_success': False,
            'test_compilation_success': False,
            'errors': [],
            'warnings': [],
            'docker_exit_code': docker_result.returncode,
            'docker_stdout': docker_result.stdout,
            'docker_stderr': docker_result.stderr
        }
        
        try:
            # Check compilation status
            compile_status_file = output_dir / "compile.status"
            if compile_status_file.exists():
                status = compile_status_file.read_text().strip()
                result['compilation_success'] = (status == "SUCCESS")
            
            # Check test compilation status
            test_compile_status_file = output_dir / "test-compile.status"
            if test_compile_status_file.exists():
                status = test_compile_status_file.read_text().strip()
                result['test_compilation_success'] = (status == "SUCCESS")
            
            # Parse compilation log for errors
            compile_log_file = output_dir / "compile.log"
            if compile_log_file.exists():
                log_content = compile_log_file.read_text()
                result['compilation_log'] = log_content
                result['errors'].extend(self._extract_compilation_errors(log_content))
            
            # Parse test compilation log
            test_compile_log_file = output_dir / "test-compile.log"
            if test_compile_log_file.exists():
                log_content = test_compile_log_file.read_text()
                result['test_compilation_log'] = log_content
                result['errors'].extend(self._extract_compilation_errors(log_content))
            
            # Overall success
            result['success'] = (docker_result.returncode == 0 and 
                               result['compilation_success'])
            
        except Exception as e:
            result['errors'].append(f"Error parsing results: {e}")
        
        return result
    
    def _extract_compilation_errors(self, log_content: str) -> List[str]:
        """Extract compilation errors from Maven log"""
        errors = []
        lines = log_content.split('\n')
        
        for line in lines:
            line = line.strip()
            if '[ERROR]' in line and 'compilation failure' not in line.lower():
                errors.append(line)
            elif 'error:' in line.lower():
                errors.append(line)
        
        return errors
    
    def generate_compilation_report(self, results: List[Dict], 
                                  output_file: str = None) -> str:
        """Generate a comprehensive compilation report"""
        if not output_file:
            output_file = self.output_path / "compilation_report.json"
        
        report = {
            'timestamp': str(Path().cwd()),
            'total_projects': len(results),
            'successful_compilations': sum(1 for r in results if r.get('success', False)),
            'failed_compilations': sum(1 for r in results if not r.get('success', False)),
            'results': results
        }
        
        with safe_open(output_file, 'w') as f:
            json.dump(report, f, indent=2)
        
        self.logger.info(f"Compilation report saved to: {output_file}")
        return str(output_file)


def main():
    """Example usage of MavenCompilationTester"""
    logging.basicConfig(level=logging.INFO)
    
    tester = MavenCompilationTester()
    
    # Build Docker image
    if not tester.build_docker_image():
        print("Failed to build Docker image")
        return
    
    # Example: Test a single project
    # result = tester.test_compilation("./sample_java_project")
    # print(json.dumps(result, indent=2))
    
    print("Maven Compilation Tester ready!")
    print("Use tester.test_compilation(project_path) to test Java projects")


if __name__ == "__main__":
    main()