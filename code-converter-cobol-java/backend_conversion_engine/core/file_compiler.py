"""
File-level javac wrapper for targeted compilation/healing.

Compiles a selected set of Java files into ``target/classes`` while reusing the
Maven-resolved dependency classpath from Gate C's fast javac path.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.gate_c.fast_javac_compiler import FastJavacCompiler
from utils.path_utils import safe_mkdir, safe_write_text

logger = logging.getLogger(__name__)


class FileCompiler:
    """Compile a specific group of Java source files with ``javac``."""

    def __init__(
        self,
        *,
        maven_preference: Optional[str] = None,
        javac_options: Optional[List[str]] = None,
        log_per_file: bool = True,
    ) -> None:
        self._helper = FastJavacCompiler(maven_preference=maven_preference)
        self._javac_options = list(javac_options or [])
        self._log_per_file = log_per_file

    def compile_files(
        self,
        project_path: Path,
        java_files: List[Path],
        *,
        log_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compile the provided Java files as a unit."""
        project_path = Path(project_path)
        files = [Path(p) for p in java_files if Path(p).suffix == ".java" and Path(p).exists()]
        if not files:
            return {
                "success": True,
                "errors": [],
                "warnings": [],
                "classpath_entries": self.get_classpath_entries(project_path),
                "log_path": None,
                "compiled_files": [],
            }

        argfile = project_path / ".file_level_javac_args.txt"
        start = time.time()
        log_path = project_path / log_name if (log_name and self._log_per_file) else None

        classpath = self._helper._resolve_classpath(project_path)
        source_root = self._helper._find_source_root(project_path)
        java_version = self._helper._detect_java_version(project_path)

        lines: List[str] = [
            "-encoding",
            "UTF-8",
            "-source",
            java_version,
            "-target",
            java_version,
        ]
        if classpath:
            lines.extend(["-classpath", classpath])
        lines.extend(["-sourcepath", source_root])

        classes_dir = project_path / "target" / "classes"
        safe_mkdir(classes_dir)
        lines.extend(["-d", str(classes_dir), "-proc:none"])
        lines.extend(self._javac_options)
        lines.extend(str(path) for path in files)
        safe_write_text(argfile, "\n".join(lines))

        try:
            result = subprocess.run(
                ["javac", f"@{argfile}"],
                cwd=str(project_path),
                capture_output=True,
                text=True,
                timeout=max(30, 5 * len(files)),
                check=False,
                shell=True,
            )
            output = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
            if log_path is not None:
                safe_write_text(log_path, output)
            if result.returncode == 0:
                return {
                    "success": True,
                    "errors": [],
                    "warnings": [],
                    "classpath_entries": self.get_classpath_entries(project_path),
                    "log_path": str(log_path) if log_path else None,
                    "compiled_files": [str(path) for path in files],
                    "elapsed_seconds": round(time.time() - start, 3),
                }
            errors = self._helper._parse_javac_errors(output)
            return {
                "success": False,
                "errors": errors,
                "warnings": [],
                "classpath_entries": self.get_classpath_entries(project_path),
                "log_path": str(log_path) if log_path else None,
                "compiled_files": [str(path) for path in files],
                "elapsed_seconds": round(time.time() - start, 3),
            }
        except FileNotFoundError:
            logger.warning("javac not found on PATH; skipping file-level compilation")
            return {
                "success": None,
                "errors": [],
                "warnings": [],
                "classpath_entries": self.get_classpath_entries(project_path),
                "log_path": str(log_path) if log_path else None,
                "compiled_files": [str(path) for path in files],
                "elapsed_seconds": round(time.time() - start, 3),
            }
        except subprocess.TimeoutExpired:
            message = "javac compilation timed out"
            if log_path is not None:
                safe_write_text(log_path, message)
            return {
                "success": False,
                "errors": [
                    {
                        "file": str(files[0]),
                        "line": 0,
                        "column": 0,
                        "message": message,
                        "type": "timeout",
                    }
                ],
                "warnings": [],
                "classpath_entries": self.get_classpath_entries(project_path),
                "log_path": str(log_path) if log_path else None,
                "compiled_files": [str(path) for path in files],
                "elapsed_seconds": round(time.time() - start, 3),
            }
        finally:
            try:
                argfile.unlink(missing_ok=True)
            except OSError:
                pass

    def get_classpath_entries(self, project_path: Path) -> List[Path]:
        """Return resolved classpath entries for targeted healing context."""
        classpath = self._helper._resolve_classpath(Path(project_path))
        if not classpath:
            return []
        return [Path(entry) for entry in classpath.split(os.pathsep) if entry.strip()]
