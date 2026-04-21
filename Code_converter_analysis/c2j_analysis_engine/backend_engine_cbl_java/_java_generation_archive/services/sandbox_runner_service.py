"""
Sandbox Runner Service
Executes COBOL and Java code in isolated Docker containers and compares results.
"""
from __future__ import annotations
import logging

import json
import subprocess
import time
import re
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass

from utils.system_logging import log_system_event
from utils.project_logging import log_project_event
from utils.system_logging import SystemLogger

logger = SystemLogger("services.sandbox_runner_service")

# Docker image names
JAVA_RUNNER_IMAGE = "cobol-java-test-runner"
COBOL_RUNNER_IMAGE = "cobol-cobol-test-runner"


@dataclass
class RunnerOutput:
    """Output from a test runner container"""
    status: str  # "ok" or "error"
    exit_code: int
    grade: Optional[str] = None
    display_lines: List[str] = None
    raw_output: List[str] = None
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.display_lines is None:
            self.display_lines = []
        if self.raw_output is None:
            self.raw_output = []
        if self.metadata is None:
            self.metadata = {}


@dataclass
class TestCaseComparison:
    """Comparison result for a single test case"""
    name: str
    status: str  # "passed", "failed", "error"
    input_data: Dict[str, Any]
    cobol_result: RunnerOutput
    java_result: RunnerOutput
    differences: List[Dict[str, Any]]
    duration_ms: float


@dataclass
class ProjectSandboxAssets:
    """Project assets needed for sandbox execution"""
    cobol_source: Path
    java_source: Path
    project_dir: Path
    synthetic_data_dir: Path


class SandboxRunnerService:
    """Service for running tests in Docker sandbox containers"""

    def __init__(self, java_image: str = JAVA_RUNNER_IMAGE, cobol_image: str = COBOL_RUNNER_IMAGE):
        self.java_image = java_image
        self.cobol_image = cobol_image

    def run(
        self,
        *,
        project_id: str,
        project_name: str,
        project_dir: Path,
        use_synthetic_data: bool = True,
        compare_results: bool = True,
    ) -> Dict[str, Any]:
        """
        Main orchestration method for sandbox testing.
        
        Args:
            project_id: Project identifier
            project_name: Project name
            project_dir: Project directory path
            use_synthetic_data: Whether to use synthetic test data
            compare_results: Whether to compare COBOL and Java results
            
        Returns:
            Dictionary with test execution summary
        """
        start_time = time.time()
        
        log_system_event(
            component="services.sandbox",
            event_type="SANDBOX_RUN_STARTED",
            message="Sandbox test execution started",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
                "use_synthetic_data": use_synthetic_data,
                "compare_results": compare_results,
            },
        )

        try:
            # Step 1: Resolve project assets
            assets = self._resolve_assets(project_dir, project_name)
            
            # Step 2: Load synthetic data sets
            if use_synthetic_data:
                synthetic_data_file = assets.synthetic_data_dir / f"{project_name}_synthetic_data.json"
                if not synthetic_data_file.exists():
                    raise FileNotFoundError(f"Synthetic data not found: {synthetic_data_file}")
                
                with open(synthetic_data_file, 'r', encoding='utf-8') as f:
                    synthetic_data = json.load(f)
                
                data_sets = synthetic_data.get("data_sets", [])
            else:
                # Create a single default test case
                data_sets = [{"name": "default_test", "input_data": {}, "expected_output": {}}]

            if not data_sets:
                raise ValueError("No test data sets available")

            # Step 3: Create results directory
            results_dir = project_dir / "sandbox_results"
            results_dir.mkdir(exist_ok=True)

            # Step 4: Execute test cases
            test_cases = []
            passed_count = 0
            failed_count = 0
            error_count = 0

            for i, data_set in enumerate(data_sets):
                test_name = data_set.get("name", f"test_case_{i + 1}")
                
                try:
                    # Save individual dataset to file
                    dataset_file = results_dir / f"{test_name}_dataset.json"
                    with open(dataset_file, 'w', encoding='utf-8') as f:
                        json.dump(data_set, f, indent=2)

                    # Execute both containers
                    java_output = self._run_java_container(
                        assets=assets,
                        dataset_file=dataset_file,
                        results_dir=results_dir,
                        test_name=test_name,
                    )

                    cobol_output = self._run_cobol_container(
                        assets=assets,
                        dataset_file=dataset_file,
                        results_dir=results_dir,
                        test_name=test_name,
                    )

                    # Compare results if requested
                    if compare_results:
                        comparison = self._compare_outputs(
                            data_set=data_set,
                            java_output=java_output,
                            cobol_output=cobol_output,
                        )
                        
                        if comparison.status == "passed":
                            passed_count += 1
                        elif comparison.status == "failed":
                            failed_count += 1
                        else:
                            error_count += 1
                        
                        test_cases.append({
                            "name": test_name,
                            "status": comparison.status,
                            "input_data": data_set.get("input_data", {}),
                            "cobol_result": {
                                "status": cobol_output.status,
                                "grade": cobol_output.grade,
                                "display": cobol_output.display_lines,
                            },
                            "java_result": {
                                "status": java_output.status,
                                "grade": java_output.grade,
                                "display": java_output.display_lines,
                            },
                            "differences": comparison.differences,
                            "duration_ms": comparison.duration_ms,
                        })
                    else:
                        # Just record outputs without comparison
                        test_cases.append({
                            "name": test_name,
                            "status": "completed",
                            "cobol_result": {
                                "status": cobol_output.status,
                                "grade": cobol_output.grade,
                                "display": cobol_output.display_lines,
                            },
                            "java_result": {
                                "status": java_output.status,
                                "grade": java_output.grade,
                                "display": java_output.display_lines,
                            },
                        })
                        passed_count += 1

                except Exception as e:
                    logger.error(f"Test case {test_name} failed: {e}", exc_info=True)
                    error_count += 1
                    test_cases.append({
                        "name": test_name,
                        "status": "error",
                        "error": str(e),
                    })

            # Step 5: Generate summary
            total_tests = len(data_sets)
            match_percentage = (passed_count / total_tests * 100) if total_tests > 0 else 0.0
            processing_time = time.time() - start_time

            summary = {
                "total_tests": total_tests,
                "passed_tests": passed_count,
                "failed_tests": failed_count,
                "error_tests": error_count,
                "match_percentage": round(match_percentage, 2),
                "test_cases": test_cases,
                "execution_time": round(processing_time, 4),
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }

            # Save summary to file
            summary_file = results_dir / f"{project_name}_sandbox_summary.json"
            with open(summary_file, 'w', encoding='utf-8') as f:
                json.dump(summary, f, indent=2)

            log_system_event(
                component="services.sandbox",
                event_type="SANDBOX_RUN_COMPLETED",
                message="Sandbox test execution completed",
                metadata={
                    "project_id": project_id,
                    "total_tests": total_tests,
                    "passed_tests": passed_count,
                    "failed_tests": failed_count,
                    "match_percentage": round(match_percentage, 2),
                    "processing_time": round(processing_time, 4),
                },
            )

            return {
                "success": True,
                "summary": summary,
                "summary_file": str(summary_file),
            }

        except Exception as e:
            logger.error(f"Sandbox execution failed: {e}", exc_info=True)
            log_system_event(
                component="services.sandbox",
                event_type="SANDBOX_RUN_FAILED",
                message="Sandbox test execution failed",
                metadata={
                    "project_id": project_id,
                    "error": str(e),
                },
                level=logging.ERROR,
            )
            raise

    def _resolve_assets(self, project_dir: Path, project_name: str) -> ProjectSandboxAssets:
        """Resolve project assets needed for sandbox execution"""
        # Find COBOL source
        cobol_source = project_dir / f"{project_name}_source.cob"
        if not cobol_source.exists():
            # Try alternative locations
            cobol_source = project_dir / "source.cob"
            if not cobol_source.exists():
                # Search recursively for COBOL files (similar to Java file search)
                cobol_files = list(project_dir.glob("**/*.cob"))
                if cobol_files:
                    # Prefer files in sources/ directory, otherwise take first
                    source_files = [f for f in cobol_files if "sources" in str(f)]
                    cobol_source = source_files[0] if source_files else cobol_files[0]
                else:
                    raise FileNotFoundError(f"COBOL source not found in {project_dir}")

        # Find Java source
        java_source = project_dir / f"{project_name}_converted.java"
        if not java_source.exists():
            # Try alternative locations
            java_source = project_dir / "converted.java"
            if not java_source.exists():
                # Try src directory - search for Java files
                java_files = list(project_dir.glob("**/*.java"))
                if java_files:
                    # Prefer files in src/main/java, otherwise take first
                    src_files = [f for f in java_files if "src/main/java" in str(f)]
                    java_source = src_files[0] if src_files else java_files[0]
                else:
                    raise FileNotFoundError(f"Java source not found in {project_dir}")

        synthetic_data_dir = project_dir / "synthetic_data"

        return ProjectSandboxAssets(
            cobol_source=cobol_source,
            java_source=java_source,
            project_dir=project_dir,
            synthetic_data_dir=synthetic_data_dir,
        )

    def _run_java_container(
        self,
        *,
        assets: ProjectSandboxAssets,
        dataset_file: Path,
        results_dir: Path,
        test_name: str,
    ) -> RunnerOutput:
        """Execute Java code in Docker container"""
        output_file = results_dir / f"{test_name}_java_result.json"
        
        # Get relative path from project_dir to java_source
        try:
            java_relative_path = assets.java_source.relative_to(assets.project_dir)
        except ValueError:
            # If not relative, use just the filename
            java_relative_path = Path(assets.java_source.name)
        
        command = [
            "docker", "run", "--rm",
            "-v", f"{assets.project_dir}:/workspace/project:ro",
            "-v", f"{dataset_file.parent}:/workspace/datasets:ro",
            "-v", f"{results_dir}:/workspace/results",
            self.java_image,
            f"--java_file=/workspace/project/{java_relative_path}",
            f"--dataset=/workspace/datasets/{dataset_file.name}",
            f"--output=/workspace/results/{test_name}_java_result.json",
        ]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            
            # Load output JSON
            if output_file.exists():
                with open(output_file, 'r', encoding='utf-8') as f:
                    payload = json.load(f)
                
                return RunnerOutput(
                    status=payload.get("status", "ok"),
                    exit_code=payload.get("exit_code", 0),
                    grade=payload.get("grade"),
                    display_lines=payload.get("display", []),
                    raw_output=payload.get("raw_output", []),
                    metadata={"stdout": result.stdout, "stderr": result.stderr},
                )
            else:
                raise FileNotFoundError(f"Output file not created: {output_file}")

        except subprocess.TimeoutExpired:
            logger.error(f"Java container timeout for {test_name}")
            return RunnerOutput(
                status="error",
                exit_code=-1,
                metadata={"error": "Container timeout"},
            )
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr if e.stderr else (e.stdout if e.stdout else "Unknown error")
            logger.error(f"Java container failed for {test_name}")
            logger.error(f"  Command: {' '.join(command)}")
            logger.error(f"  Exit code: {e.returncode}")
            logger.error(f"  stderr: {e.stderr[:500] if e.stderr else 'None'}")
            logger.error(f"  stdout: {e.stdout[:500] if e.stdout else 'None'}")
            return RunnerOutput(
                status="error",
                exit_code=e.returncode,
                metadata={
                    "error": error_msg,
                    "stdout": e.stdout,
                    "stderr": e.stderr,
                    "command": " ".join(command),
                },
            )

    def _run_cobol_container(
        self,
        *,
        assets: ProjectSandboxAssets,
        dataset_file: Path,
        results_dir: Path,
        test_name: str,
    ) -> RunnerOutput:
        """Execute COBOL code in Docker container"""
        output_file = results_dir / f"{test_name}_cobol_result.json"
        
        # Get relative path from project_dir to cobol_source
        try:
            cobol_relative_path = assets.cobol_source.relative_to(assets.project_dir)
        except ValueError:
            # If not relative, use just the filename
            cobol_relative_path = Path(assets.cobol_source.name)
        
        command = [
            "docker", "run", "--rm",
            "-v", f"{assets.project_dir}:/workspace/project:ro",
            "-v", f"{dataset_file.parent}:/workspace/datasets:ro",
            "-v", f"{results_dir}:/workspace/results",
            self.cobol_image,
            f"--program=/workspace/project/{cobol_relative_path}",
            f"--dataset=/workspace/datasets/{dataset_file.name}",
            f"--output=/workspace/results/{test_name}_cobol_result.json",
        ]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            
            # Load output JSON
            if output_file.exists():
                with open(output_file, 'r', encoding='utf-8') as f:
                    payload = json.load(f)
                
                return RunnerOutput(
                    status=payload.get("status", "ok"),
                    exit_code=payload.get("exit_code", 0),
                    grade=payload.get("grade"),
                    display_lines=payload.get("display", []),
                    raw_output=payload.get("raw_output", []),
                    metadata={"stdout": result.stdout, "stderr": result.stderr},
                )
            else:
                raise FileNotFoundError(f"Output file not created: {output_file}")

        except subprocess.TimeoutExpired:
            logger.error(f"COBOL container timeout for {test_name}")
            return RunnerOutput(
                status="error",
                exit_code=-1,
                metadata={"error": "Container timeout"},
            )
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr if e.stderr else (e.stdout if e.stdout else "Unknown error")
            logger.error(f"COBOL container failed for {test_name}")
            logger.error(f"  Command: {' '.join(command)}")
            logger.error(f"  Exit code: {e.returncode}")
            logger.error(f"  stderr: {e.stderr[:500] if e.stderr else 'None'}")
            logger.error(f"  stdout: {e.stdout[:500] if e.stdout else 'None'}")
            return RunnerOutput(
                status="error",
                exit_code=e.returncode,
                metadata={
                    "error": error_msg,
                    "stdout": e.stdout,
                    "stderr": e.stderr,
                    "command": " ".join(command),
                },
            )

    def _compare_outputs(
        self,
        *,
        data_set: Dict[str, Any],
        java_output: RunnerOutput,
        cobol_output: RunnerOutput,
    ) -> TestCaseComparison:
        """Compare COBOL and Java outputs"""
        start_time = time.time()
        differences = []

        # Compare grades (case-insensitive, extract letter grade only)
        grade_match = True
        if cobol_output.grade or java_output.grade:
            # Extract just the letter grade (A, B, C, D, F) from strings like "A - Excellent" or "A"
            def extract_letter_grade(grade_str):
                if not grade_str:
                    return ""
                # Remove whitespace and convert to uppercase
                grade_str = str(grade_str).upper().strip()
                # Extract first letter (A-F)
                match = re.match(r'^([A-F])', grade_str)
                return match.group(1) if match else grade_str
            
            cobol_grade_letter = extract_letter_grade(cobol_output.grade)
            java_grade_letter = extract_letter_grade(java_output.grade)
            
            if cobol_grade_letter and java_grade_letter and cobol_grade_letter != java_grade_letter:
                grade_match = False
                differences.append({
                    "type": "grade_mismatch",
                    "cobol": cobol_output.grade,
                    "java": java_output.grade,
                    "note": f"Letter grades differ: {cobol_grade_letter} vs {java_grade_letter}",
                })
            elif cobol_grade_letter != java_grade_letter and (cobol_grade_letter or java_grade_letter):
                # One has a grade, the other doesn't - this is still a mismatch
                grade_match = False
                differences.append({
                    "type": "grade_mismatch",
                    "cobol": cobol_output.grade,
                    "java": java_output.grade,
                    "note": "One output missing grade",
                })

        # Compare display lines (normalized)
        display_match = True
        cobol_display = [line.strip() for line in cobol_output.display_lines]
        java_display = [line.strip() for line in java_output.display_lines]

        # Normalize numeric differences (tolerance for formatting)
        max_len = max(len(cobol_display), len(java_display))
        for idx in range(max_len):
            cobol_line = cobol_display[idx] if idx < len(cobol_display) else None
            java_line = java_display[idx] if idx < len(java_display) else None

            if cobol_line != java_line:
                # Try numeric-aware comparison
                if self._normalize_numeric(cobol_line) != self._normalize_numeric(java_line):
                    display_match = False
                    differences.append({
                        "type": "display_mismatch",
                        "index": idx,
                        "cobol": cobol_line,
                        "java": java_line,
                    })

        # Determine overall status
        if cobol_output.status == "error" or java_output.status == "error":
            status = "error"
        elif grade_match and display_match:
            status = "passed"
        else:
            status = "failed"

        duration_ms = (time.time() - start_time) * 1000

        return TestCaseComparison(
            name=data_set.get("name", "unknown"),
            status=status,
            input_data=data_set.get("input_data", {}),
            cobol_result=cobol_output,
            java_result=java_output,
            differences=differences,
            duration_ms=duration_ms,
        )

    def _normalize_numeric(self, line: str) -> str:
        """Normalize numeric values in a line for comparison"""
        if not line:
            return ""
        
        import re
        # Normalize numbers: remove leading zeros and normalize whitespace
        # Handle patterns like "095" -> "95", "Student Score: 095" -> "Student Score: 95"
        def normalize_number(match):
            num_str = match.group(0)
            # Remove leading zeros but keep at least one digit
            normalized = str(int(num_str)) if num_str.isdigit() else num_str
            return normalized
        
        # Replace all numeric sequences (including leading zeros)
        normalized = re.sub(r'\b0*(\d+)\b', lambda m: str(int(m.group(1))), line)
        # Also normalize whitespace
        normalized = ' '.join(normalized.split())
        return normalized.strip()

