"""
Gate C — Fast javac Compiler for Iterative Convergence.

Replaces full Maven builds during the convergence loop with direct javac
invocations.  Maven startup + dependency resolution takes 10-30s per call.
javac on the same files takes ~100-500ms.

For a batch of 500 programs × 5 iterations:
  - Maven: 500 × 5 × 15s = ~10.4 hours
  - javac: 500 × 5 × 0.3s + 500 × 15s (final Maven) = ~2.3 hours
  - ~4.5× speedup on the convergence loop

Strategy:
  1. Resolve classpath ONCE via Maven (mvn dependency:build-classpath)
  2. Use javac for iterations 1..N-1 (fast feedback)
  3. Use Maven for the final validation (authoritative)

javac error output is parsed into the same Dict format as Maven errors
so all downstream fixers work unchanged.
"""

import re
import os
import logging
import platform
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

try:
    from ...utils.path_utils import fix_long_path, safe_exists, safe_mkdir, safe_read_text, safe_write_text
except (ImportError, ValueError):
    from utils.path_utils import fix_long_path, safe_exists, safe_mkdir, safe_read_text, safe_write_text

logger = logging.getLogger(__name__)


class FastJavacCompiler:
    """Direct javac compilation — bypasses Maven for fast iteration."""

    def __init__(self, maven_preference: Optional[str] = None):
        """``maven_preference`` is passed to ``dependency:build-classpath`` (local vs Docker)."""
        self._maven_preference = maven_preference
        self._classpath_cache: Dict[str, str] = {}  # project_path -> classpath
        self._source_root_cache: Dict[str, str] = {}  # project_path -> source root
        self._classpath_resolve_time: float = 0.0
        self._javac_compile_times: List[float] = []

    # ------------------------------------------------------------------
    # Classpath resolution (done once per project)
    # ------------------------------------------------------------------
    def _resolve_classpath(self, project_path: Path) -> str:
        """Resolve the full classpath for a Maven project.

        Runs ``mvn dependency:build-classpath`` once and caches the result.
        This is the only Maven invocation needed — all subsequent compilations
        use javac directly with this classpath.

        Falls back to Docker-based Maven if local Maven is not on PATH.
        """
        from core.maven_reactor_utils import (
            classpath_build_maven_args,
            resolve_maven_reactor_invocation,
        )

        mvn_root, reactor_pl = resolve_maven_reactor_invocation(project_path)
        pl_am = reactor_pl if reactor_pl else classpath_build_maven_args(mvn_root)
        cache_key = f"{mvn_root}|{'|'.join(pl_am)}"
        if cache_key in self._classpath_cache:
            return self._classpath_cache[cache_key]

        start = time.time()

        # Write classpath to a temp file to avoid shell quoting issues
        cp_file = mvn_root / ".gate_c_classpath.txt"

        try:
            from core.docker_maven import check_maven_available, MAVEN_DOCKER_IMAGE, _win_path_to_docker

            maven_mode, maven_avail = check_maven_available(
                preference=self._maven_preference,
            )
            if not maven_avail:
                logger.error("❌ Maven not available (local or Docker) — cannot resolve classpath")
                return ""

            if maven_mode == "docker":
                logger.info("🐳 Resolving classpath via Docker Maven...")
                m2_path = Path.home() / ".m2"
                project_mount = f"{_win_path_to_docker(mvn_root)}:/workspace"
                docker_cmd = ["docker", "run", "--rm", "-v", project_mount]
                if m2_path.exists():
                    docker_cmd.extend(["-v", f"{_win_path_to_docker(m2_path)}:/root/.m2"])
                docker_cmd.extend([
                    "-w", "/workspace", MAVEN_DOCKER_IMAGE,
                    "mvn",
                    *pl_am,
                    "dependency:build-classpath",
                    f"-Dmdep.outputFile=/workspace/.gate_c_classpath.txt",
                    "-q",
                ])
                result = subprocess.run(
                    docker_cmd, capture_output=True, text=True, timeout=120,
                )
            else:
                maven_cmd = "mvn.cmd" if platform.system() == "Windows" else "mvn"
                args = [
                    maven_cmd,
                    *pl_am,
                    "dependency:build-classpath",
                    f"-Dmdep.outputFile={cp_file}",
                    "-q",
                ]
                result = subprocess.run(
                    args, cwd=mvn_root,
                    capture_output=True, text=True,
                    timeout=120, shell=True,
                )

            if result.returncode != 0:
                err_tail = (result.stderr or "")[:300] or (result.stdout or "")[:300]
                logger.warning(f"⚠️ Classpath resolution failed: {err_tail}")
                return ""

            if cp_file.exists():
                classpath = cp_file.read_text(encoding="utf-8").strip()
                # Append the project's own compiled classes directory
                classes_dir = project_path / "target" / "classes"
                if not classes_dir.exists():
                    classes_dir = mvn_root / "target" / "classes"
                if classes_dir.exists():
                    sep = ";" if platform.system() == "Windows" else ":"
                    classpath = f"{classpath}{sep}{classes_dir}"
                self._classpath_cache[cache_key] = classpath
                self._classpath_resolve_time = time.time() - start
                logger.info(
                    f"✅ Classpath resolved in {self._classpath_resolve_time:.1f}s "
                    f"({len(classpath)} chars)"
                )
                return classpath
            else:
                logger.warning("⚠️ Classpath file not created")
                return ""

        except subprocess.TimeoutExpired:
            logger.error("⏰ Classpath resolution timed out")
            return ""
        except Exception as e:
            logger.error(f"❌ Classpath resolution failed: {e}")
            return ""

    def _find_source_root(self, project_path: Path) -> str:
        """Find the Java source root directory."""
        cache_key = str(project_path)
        if cache_key in self._source_root_cache:
            return self._source_root_cache[cache_key]

        # Standard Maven layout
        src_main_java = project_path / "src" / "main" / "java"
        if src_main_java.exists():
            self._source_root_cache[cache_key] = str(src_main_java)
            return str(src_main_java)

        # Multi-module: find first module with src/main/java
        for pom in project_path.rglob("pom.xml"):
            candidate = pom.parent / "src" / "main" / "java"
            if candidate.exists() and candidate != src_main_java:
                self._source_root_cache[cache_key] = str(candidate)
                return str(candidate)

        # Fallback: project root
        self._source_root_cache[cache_key] = str(project_path)
        return str(project_path)

    # ------------------------------------------------------------------
    # javac compilation
    # ------------------------------------------------------------------
    def compile_and_analyze(self, project_path: Path) -> Dict[str, Any]:
        """Compile using javac and return errors in the same format as Maven.

        Returns:
            Dict with "success" (bool) and "errors" (list of error dicts).
            Each error dict has: file, line, column, message, type, raw_line.
        """
        start = time.time()

        classpath = self._resolve_classpath(project_path)
        source_root = self._find_source_root(project_path)

        # Collect all .java files
        java_files = list(Path(source_root).rglob("*.java"))
        if not java_files:
            logger.warning("No .java files found")
            return {"success": True, "errors": []}

        # Build javac command
        # Use an argfile (@file) to avoid command-line length limits on Windows
        argfile = project_path / ".gate_c_javac_args.txt"
        self._write_argfile(argfile, java_files, classpath, source_root, project_path)

        try:
            javac_cmd = "javac"
            args = [javac_cmd, f"@{argfile}"]

            timeout = max(30, len(java_files) // 10)  # ~100 files/sec

            result = subprocess.run(
                args, cwd=project_path,
                capture_output=True, text=True,
                timeout=timeout, shell=True,
            )

            elapsed = time.time() - start
            self._javac_compile_times.append(elapsed)

            if result.returncode == 0:
                logger.info(f"✅ javac compilation successful ({elapsed:.1f}s, {len(java_files)} files)")
                return {"success": True, "errors": []}

            # Parse javac error output
            full_output = (result.stdout or "") + "\n" + (result.stderr or "")
            errors = self._parse_javac_errors(full_output)
            logger.info(
                f"⚠️ javac found {len(errors)} errors ({elapsed:.1f}s, {len(java_files)} files)"
            )
            return {"success": False, "errors": errors}

        except subprocess.TimeoutExpired:
            elapsed = time.time() - start
            logger.error(f"⏰ javac timed out after {elapsed:.1f}s")
            return {
                "success": False,
                "errors": [{"type": "timeout", "message": "javac compilation timed out",
                            "file": "unknown", "line": 0, "column": 0}],
            }
        except FileNotFoundError:
            logger.warning("javac not found on PATH — falling back to Maven")
            return {"success": None, "errors": []}  # Signal: javac unavailable
        except Exception as e:
            logger.error(f"❌ javac compilation failed: {e}")
            return {
                "success": False,
                "errors": [{"type": "exception", "message": str(e),
                            "file": "unknown", "line": 0, "column": 0}],
            }
        finally:
            # Clean up argfile
            try:
                if argfile.exists():
                    argfile.unlink()
            except Exception:
                pass

    def _write_argfile(
        self, argfile: Path, java_files: List[Path],
        classpath: str, source_root: str, project_path: Path,
    ) -> None:
        """Write a javac @argfile with all compilation options and source files."""
        lines = []

        # Encoding
        lines.append("-encoding")
        lines.append("UTF-8")

        # Source/target version — default to 17 (Spring Boot 3.x baseline)
        java_version = self._detect_java_version(project_path)
        lines.append("-source")
        lines.append(java_version)
        lines.append("-target")
        lines.append(java_version)

        # Classpath
        if classpath:
            lines.append("-classpath")
            lines.append(classpath)

        # Source path (for cross-file resolution)
        lines.append("-sourcepath")
        lines.append(source_root)

        # Output directory — compile into target/classes like Maven
        classes_dir = project_path / "target" / "classes"
        safe_mkdir(classes_dir)
        lines.append("-d")
        lines.append(str(classes_dir))

        # Proceed past errors to collect all of them
        lines.append("-proc:none")

        # Source files
        for f in java_files:
            lines.append(str(f))

        safe_write_text(argfile, "\n".join(lines))

    def _detect_java_version(self, project_path: Path) -> str:
        """Detect Java source version from pom.xml. Defaults to 17."""
        try:
            pom = project_path / "pom.xml"
            if not pom.exists():
                return "17"
            content = safe_read_text(pom)

            # Check <maven.compiler.source>
            m = re.search(r"<maven\.compiler\.source>(\d+)</maven\.compiler\.source>", content)
            if m:
                return m.group(1)

            # Check <java.version>
            m = re.search(r"<java\.version>(\d+)</java\.version>", content)
            if m:
                return m.group(1)

            # Check <release>
            m = re.search(r"<release>(\d+)</release>", content)
            if m:
                return m.group(1)

            return "17"
        except Exception:
            return "17"

    # ------------------------------------------------------------------
    # javac error parsing
    # ------------------------------------------------------------------
    def _parse_javac_errors(self, output: str) -> List[Dict[str, Any]]:
        """Parse javac error output into the same format as Maven errors.

        javac format:
            /path/to/File.java:42: error: cannot find symbol
                someCode();
                ^
              symbol:   method someCode()
              location: class MyClass

        We merge continuation lines (symbol/location) into the message,
        exactly like ErrorClassifier does for Maven.
        """
        errors: List[Dict[str, Any]] = []
        lines = output.split("\n")
        i = 0

        # Primary error pattern: file:line: error: message
        primary_pattern = re.compile(
            r'^(.+\.java):(\d+):\s+error:\s+(.+)$'
        )
        # Continuation patterns
        symbol_pattern = re.compile(r'^\s+symbol:\s+(.+)$')
        location_pattern = re.compile(r'^\s+location:\s+(.+)$')

        while i < len(lines):
            m = primary_pattern.match(lines[i])
            if m:
                file_path = m.group(1)
                line_num = int(m.group(2))
                message = m.group(3)

                # Look ahead for symbol/location continuation
                symbol_info = ""
                location_info = ""
                for j in range(i + 1, min(i + 6, len(lines))):
                    sm = symbol_pattern.match(lines[j])
                    if sm:
                        symbol_info = sm.group(1).strip()
                        continue
                    lm = location_pattern.match(lines[j])
                    if lm:
                        location_info = lm.group(1).strip()
                        continue
                    # Stop at next primary error
                    if primary_pattern.match(lines[j]):
                        break

                # Merge into full message (same format as Maven parser)
                full_message = message
                if symbol_info:
                    full_message += f" (symbol: {symbol_info})"
                if location_info:
                    full_message += f" (location: {location_info})"

                # Normalize path
                normalized_path = self._normalize_javac_path(file_path)

                errors.append({
                    "file": normalized_path,
                    "line": line_num,
                    "column": 0,  # javac doesn't give column in the primary line
                    "message": full_message,
                    "type": self._classify_error(full_message),
                    "raw_line": lines[i],
                })
            i += 1

        return errors

    @staticmethod
    def _normalize_javac_path(file_path: str) -> str:
        """Normalize javac file paths to match Maven's format."""
        # On Windows, javac may emit forward-slash paths
        return file_path.replace("\\", "/")

    @staticmethod
    def _classify_error(message: str) -> str:
        """Basic error classification matching ErrorClassifier's output."""
        if "cannot find symbol" in message:
            if "class" in message:
                return "missing_class"
            elif "variable" in message:
                return "missing_variable_symbol"
            elif "method" in message:
                return "missing_method"
            return "missing_symbol"
        elif "incompatible types" in message:
            return "type_mismatch"
        elif "package" in message and "does not exist" in message:
            return "missing_package"
        elif "is already defined" in message:
            return "duplicate_variable"
        elif "cannot be applied" in message:
            return "method_signature"
        elif "';' expected" in message:
            return "syntax_error_semicolon"
        elif "illegal start" in message:
            return "syntax_error_expression"
        return "other"

    # ------------------------------------------------------------------
    # Performance stats
    # ------------------------------------------------------------------
    def get_performance_stats(self) -> Dict[str, Any]:
        """Return compilation performance statistics."""
        times = self._javac_compile_times
        return {
            "classpath_resolve_time_s": round(self._classpath_resolve_time, 2),
            "javac_invocations": len(times),
            "javac_total_time_s": round(sum(times), 2),
            "javac_avg_time_s": round(sum(times) / len(times), 2) if times else 0,
            "javac_max_time_s": round(max(times), 2) if times else 0,
            "cached_classpaths": len(self._classpath_cache),
        }

    def clear_cache(self) -> None:
        """Clear all caches (call between batch programs if needed)."""
        self._classpath_cache.clear()
        self._source_root_cache.clear()
        self._javac_compile_times.clear()
