"""
Dependency-ordered file-level compilation manager.

Phase 1 compiles program-local Java units in wave order and sends only
file-scoped errors to ``PostCompilationHealingModule``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from core.file_compiler import FileCompiler

logger = logging.getLogger(__name__)

WAVE_SKIP_EXECUTION_ENVS = frozenset({"UTILITY", "JCL", "COPYBOOK", "SQL_REFERENCE"})


class DependencyOrderedCompilationManager:
    """Compile program-local Java files bottom-up using wave-plan order."""

    def __init__(
        self,
        *,
        wave_plan_path: Optional[Path],
        output_dir: Path,
        healing_module: Any,
        config: Dict[str, Any],
        program_file_map: Dict[str, List[Path]],
        reviewer_feedback: Optional[Dict[str, Any]] = None,
        post_healing_cleanup: Optional[Callable[[], None]] = None,
    ) -> None:
        self.wave_plan_path = Path(wave_plan_path) if wave_plan_path else None
        self.output_dir = Path(output_dir)
        self.healing_module = healing_module
        self.config = config
        self.program_file_map = {
            name: [Path(p) for p in paths if Path(p).exists()]
            for name, paths in program_file_map.items()
        }
        self.reviewer_feedback = reviewer_feedback
        self.post_healing_cleanup = post_healing_cleanup
        self.file_compiler = FileCompiler(
            maven_preference=config.get("maven_preference"),
            javac_options=config.get("javac_options") or [],
            log_per_file=bool(config.get("log_per_file", True)),
        )

    def compile_all_files(self) -> Dict[str, Any]:
        """Compile all targeted program units in dependency order."""
        program_reports: Dict[str, Dict[str, Any]] = {}
        ordered_programs = self._ordered_programs()
        javac_unavailable = False

        for program_name in ordered_programs:
            java_files = self.program_file_map.get(program_name) or []
            if not java_files:
                continue
            report = self._compile_program(program_name, java_files)
            program_reports[program_name] = report
            if report.get("phase1_pass") is None:
                javac_unavailable = True
            if report.get("phase1_pass") is False:
                return {
                    "enabled": True,
                    "all_passed": False,
                    "javac_unavailable": javac_unavailable,
                    "programs": program_reports,
                }

        all_passed = all(
            report.get("phase1_pass") is not False for report in program_reports.values()
        )
        return {
            "enabled": True,
            "all_passed": all_passed,
            "javac_unavailable": javac_unavailable,
            "programs": program_reports,
        }

    def _ordered_programs(self) -> List[str]:
        available = list(self.program_file_map.keys())
        if not self.wave_plan_path or not self.wave_plan_path.exists():
            return available
        try:
            payload = json.loads(self.wave_plan_path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Could not read wave plan for file-level compilation: %s", exc)
            return available

        ordered: List[str] = []
        for wave in payload.get("waves", []):
            for prog in wave.get("programs", []):
                env = (prog.get("execution_env") or "").upper()
                if env in WAVE_SKIP_EXECUTION_ENVS:
                    continue
                name = prog.get("program_name", prog.get("name", ""))
                if name in self.program_file_map and name not in ordered:
                    ordered.append(name)
        for name in available:
            if name not in ordered:
                ordered.append(name)
        return ordered

    def _compile_program(self, program_name: str, java_files: List[Path]) -> Dict[str, Any]:
        max_attempts = max(1, int(self.config.get("max_healing_attempts_per_file", 5)))
        circuit_breaker = max(1, int(self.config.get("circuit_breaker_failures", 3)))
        no_improvement = 0
        prev_error_count: Optional[int] = None
        last_errors: List[Dict[str, Any]] = []

        report: Dict[str, Any] = {
            "status": "PENDING",
            "compilation_status": "PENDING",
            "compilation_errors": 0,
            "healing_attempts": 0,
            "phase1_pass": None,
            "phase2_pass": None,
            "status_reason": "pending",
            "errors": [],
            "java_files": [str(path) for path in java_files],
            "logs": [],
        }

        for attempt in range(1, max_attempts + 1):
            log_name = f"{program_name}_compilation.log"
            result = self.file_compiler.compile_files(
                self.output_dir,
                java_files,
                log_name=log_name,
            )
            if result.get("log_path"):
                report["logs"].append(result["log_path"])

            success = result.get("success")
            if success is None:
                report.update(
                    {
                        "status": "SKIPPED",
                        "compilation_status": "SKIPPED",
                        "phase1_pass": None,
                        "status_reason": "javac_unavailable",
                    }
                )
                return report

            if success:
                report.update(
                    {
                        "status": "PASS",
                        "compilation_status": "PASS",
                        "compilation_errors": 0,
                        "phase1_pass": True,
                        "status_reason": "compile_passed",
                        "errors": [],
                    }
                )
                return report

            errors = list(result.get("errors") or [])
            last_errors = errors
            report["compilation_errors"] = len(errors)
            report["errors"] = errors

            if prev_error_count is not None and len(errors) >= prev_error_count:
                no_improvement += 1
                if no_improvement >= circuit_breaker:
                    report["status_reason"] = "circuit_breaker_no_improvement"
                    break
            else:
                no_improvement = 0
            prev_error_count = len(errors)

            grouped = self._group_errors_by_file(errors)
            healed_any = False
            for file_path, file_errors in grouped.items():
                healed = self.healing_module.heal_file_errors(
                    file_path=file_path,
                    errors=file_errors,
                    classpath=self.file_compiler.get_classpath_entries(self.output_dir),
                    reviewer_feedback=self.reviewer_feedback,
                )
                if healed.success:
                    healed_any = True
            if healed_any and self.post_healing_cleanup is not None:
                self.post_healing_cleanup()
            report["healing_attempts"] = attempt
            if not healed_any:
                report["status_reason"] = "no_healing_progress"
                break

        if report.get("status_reason") == "pending":
            report["status_reason"] = "max_attempts_exhausted"
        report.update(
            {
                "status": "FAIL",
                "compilation_status": "FAIL",
                "phase1_pass": False,
                "compilation_errors": len(last_errors),
                "errors": last_errors,
            }
        )
        return report

    @staticmethod
    def _group_errors_by_file(errors: Iterable[Dict[str, Any]]) -> Dict[Path, List[Dict[str, Any]]]:
        grouped: Dict[Path, List[Dict[str, Any]]] = {}
        for error in errors:
            file_name = error.get("file")
            if not file_name:
                continue
            path = Path(file_name)
            grouped.setdefault(path, []).append(error)
        return grouped
