"""
Gate C — Error Classification, Maven Compilation, and Error Parsing.

Handles:
  - Maven compilation execution with performance optimizations
  - Compilation error parsing from Maven output
  - Error type classification (basic and enhanced)
  - Error grouping by file
  - Multi-module project detection
  - Foundation level validation
  - Governor-specific error parsing

All compilation and error analysis logic lives here.
"""

import re
import logging
import subprocess
import os
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

try:
    from ...utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists
except (ImportError, ValueError):
    from utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists

logger = logging.getLogger(__name__)


class ErrorClassifier:
    """Maven compilation, error parsing, and error classification for Gate C.

    Supports a tiered compilation strategy:
      - FAST mode (javac):  ~100-500ms per invocation, used during convergence iterations
      - FULL mode (Maven):  ~10-30s per invocation, used for final authoritative validation

    The tier is selected automatically:
      - Iterations 1..N-1 use javac (fast feedback for the fix loop)
      - Final iteration + post-convergence validation use Maven (authoritative)
      - If javac is unavailable, falls back to Maven transparently
    """

    def __init__(
        self,
        error_patterns: Dict[str, str],
        maven_preference: Optional[str] = None,
    ):
        """
        Args:
            error_patterns: dict mapping pattern names to regex strings
                            (from the engine's self.error_patterns).
            maven_preference: Same semantics as ``generation.compilation.maven_preference``
                (``auto`` | ``local`` | ``docker`` | ``docker_first``).  Passed to
                ``check_maven_available`` and ``FastJavacCompiler`` so classpath
                resolution matches Gate D.  ``None`` uses env/default.
        """
        self.error_patterns = error_patterns
        self._maven_preference = maven_preference
        self.compilation_attempts = 0
        self._javac_available: Optional[bool] = None  # lazy-detected
        self._fast_compiler = None  # lazy-initialized FastJavacCompiler

    @staticmethod
    def _normalize_maven_path(file_path: str) -> str:
        """Normalize Maven's /C:/path format on Windows to a native OS path.
        
        Maven on Windows emits paths like /C:/Users/... which Python cannot
        open directly.  This strips the leading slash so the path becomes
        C:/Users/... which is valid on Windows.  On non-Windows systems the
        path is returned unchanged.
        """
        if file_path and file_path.startswith('/') and len(file_path) > 2 and file_path[2] == ':':
            return file_path[1:]
        return file_path

    # ------------------------------------------------------------------
    # Fast compiler accessor
    # ------------------------------------------------------------------
    def _get_fast_compiler(self):
        """Lazy-initialize the FastJavacCompiler."""
        if self._fast_compiler is None:
            try:
                from .fast_javac_compiler import FastJavacCompiler
                self._fast_compiler = FastJavacCompiler(
                    maven_preference=self._maven_preference,
                )
            except ImportError:
                self._fast_compiler = False  # Mark as unavailable
        return self._fast_compiler if self._fast_compiler is not False else None

    def _is_javac_available(self) -> bool:
        """Check if javac is available on the system PATH."""
        if self._javac_available is not None:
            return self._javac_available
        try:
            result = subprocess.run(
                ["javac", "-version"],
                capture_output=True, text=True,
                timeout=10, shell=True,
            )
            self._javac_available = result.returncode == 0
            if self._javac_available:
                version = (result.stdout or result.stderr).strip()
                logger.info(f"✅ javac detected: {version}")
            else:
                logger.info("javac not available — using Maven for all compilations")
        except Exception:
            self._javac_available = False
            logger.info("javac not available — using Maven for all compilations")
        return self._javac_available

    # ------------------------------------------------------------------
    # Tiered compilation: fast (javac) vs full (Maven)
    # ------------------------------------------------------------------
    def compile_fast(self, project_path: Path) -> Dict[str, Any]:
        """Fast compilation using javac — for convergence iterations.

        Returns the same format as compile_and_analyze().
        Falls back to Maven if javac is unavailable.
        """
        if not self._is_javac_available():
            return self.compile_and_analyze(project_path)

        fast = self._get_fast_compiler()
        if not fast:
            return self.compile_and_analyze(project_path)

        self.compilation_attempts += 1
        result = fast.compile_and_analyze(project_path)

        # If javac returned None for success, it means javac wasn't found at runtime
        if result.get("success") is None:
            self._javac_available = False
            logger.info("javac unavailable at runtime — falling back to Maven")
            self.compilation_attempts -= 1  # Undo — Maven will count its own
            return self.compile_and_analyze(project_path)

        return result

    def compile_full(self, project_path: Path) -> Dict[str, Any]:
        """Full Maven compilation — authoritative final validation.

        Always uses Maven regardless of javac availability.
        """
        return self.compile_and_analyze(project_path)

    def get_compilation_stats(self) -> Dict[str, Any]:
        """Return compilation performance statistics."""
        stats = {
            "maven_attempts": self.compilation_attempts,
            "javac_available": self._javac_available,
        }
        fast = self._get_fast_compiler()
        if fast:
            stats["javac_stats"] = fast.get_performance_stats()
        return stats

    # ------------------------------------------------------------------
    # Maven compilation
    # ------------------------------------------------------------------
    def compile_and_analyze(self, project_path: Path) -> Dict[str, Any]:
        """
        Compile the project and analyze any errors with performance optimizations.
        Uses threaded builds and optimized Maven settings.
        Falls back to Docker-based Maven if local Maven is not on PATH.
        """
        self.compilation_attempts += 1

        try:
            from core.docker_maven import check_maven_available, compile_with_docker

            maven_mode, maven_avail = check_maven_available(
                preference=self._maven_preference,
            )
            if not maven_avail:
                logger.error("❌ Neither local Maven nor Docker Maven available")
                return {"success": False, "errors": [{"type": "exception",
                        "message": "Maven not available (local or Docker)",
                        "file": "unknown", "line": 0, "column": 0}]}

            if maven_mode == "docker":
                logger.info(f"🐳 Docker Maven compilation (attempt {self.compilation_attempts})")
                java_files_count = len(list(project_path.rglob("*.java")))
                base_timeout = 60 if self.compilation_attempts <= 2 else 120
                timeout_seconds = min(300, base_timeout + (java_files_count // 100) * 10)

                docker_result = compile_with_docker(project_path, timeout_seconds=timeout_seconds)
                if docker_result["success"]:
                    logger.info(f"✅ Docker compilation successful (attempt {self.compilation_attempts})")
                    return {"success": True, "errors": []}
                else:
                    raw_log = docker_result.get("raw_log", "")
                    errors = self.parse_compilation_errors(raw_log) if raw_log else docker_result.get("errors", [])
                    logger.info(f"⚠️ Docker Maven found {len(errors)} compilation errors (attempt {self.compilation_attempts})")
                    return {"success": False, "errors": errors}

            # --- Local Maven path ---
            import platform
            maven_cmd = "mvn.cmd" if platform.system() == "Windows" else "mvn"

            is_multi_module = self.is_multi_module_project(project_path)

            maven_args = [maven_cmd, "compile", "-T", "1C"]
            maven_args.extend([
                "-DskipTests=true",
                "-Dmaven.javadoc.skip=true",
                "-Dcheckstyle.skip=true",
                "-Dpmd.skip=true",
                "-Dspotbugs.skip=true",
                "-Dmaven.source.skip=true",
                "-q", "-fae",
            ])

            base_timeout = 60 if self.compilation_attempts <= 2 else 120
            java_files_count = len(list(project_path.rglob("*.java")))
            timeout_seconds = min(300, base_timeout + (java_files_count // 100) * 10)

            logger.debug(f"🚀 PERFORMANCE: Maven compilation (attempt {self.compilation_attempts})")
            logger.debug(f"   Timeout: {timeout_seconds}s for {java_files_count} Java files")

            result = subprocess.run(
                maven_args, cwd=project_path,
                capture_output=True, text=True,
                timeout=timeout_seconds, shell=True,
            )

            full_log = (result.stdout or "") + "\n" + (result.stderr or "")
            log_file = project_path / "compilation.log"
            try:
                safe_write_text(log_file, full_log)
            except Exception as e:
                logger.error(f"Failed to write compilation log: {e}")

            if result.returncode == 0:
                logger.info(f"✅ Compilation successful (attempt {self.compilation_attempts})")
                return {"success": True, "errors": []}
            else:
                errors = self.parse_compilation_errors(full_log)
                logger.info(f"⚠️ Found {len(errors)} compilation errors (attempt {self.compilation_attempts})")
                return {"success": False, "errors": errors}

        except subprocess.TimeoutExpired:
            logger.error(f"⏰ Maven compilation timed out (attempt {self.compilation_attempts})")
            return {"success": False, "errors": [{"type": "timeout", "message": "Compilation timed out", "file": "unknown", "line": 0, "column": 0}]}
        except Exception as e:
            logger.error(f"❌ Compilation failed (attempt {self.compilation_attempts}): {e}")
            return {"success": False, "errors": [{"type": "exception", "message": str(e), "file": "unknown", "line": 0, "column": 0}]}

    # ------------------------------------------------------------------
    # Multi-module detection
    # ------------------------------------------------------------------
    def is_multi_module_project(self, project_path: Path) -> bool:
        """Check if this is a multi-module Maven project."""
        try:
            parent_pom = project_path / "pom.xml"
            if parent_pom.exists():
                pom_content = safe_read_text(parent_pom)
                if "<modules>" in pom_content and "<module>" in pom_content:
                    return True
            return len(list(project_path.rglob("pom.xml"))) > 1
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Error parsing
    # ------------------------------------------------------------------
    def parse_compilation_errors(self, maven_output: str) -> List[Dict[str, Any]]:
        """Parse Maven compilation errors into structured format.
        
        Handles multi-line Maven errors where ``symbol:`` and ``location:``
        continuation lines follow the primary error line.
        """
        errors = []
        error_pattern = r'\[ERROR\] (.+?):\[(\d+),(\d+)\] (.+)'
        # Continuation patterns for multi-line errors (e.g. "cannot find symbol")
        symbol_pattern = r'\[ERROR\]\s+symbol:\s+(.+)'
        location_pattern = r'\[ERROR\]\s+location:\s+(.+)'

        lines = maven_output.split('\n')
        i = 0
        while i < len(lines):
            line = lines[i]
            match = re.search(error_pattern, line)
            if match:
                file_path, line_num, col_num, error_msg = match.groups()

                # Look ahead for symbol: and location: continuation lines
                symbol_info = ""
                location_info = ""
                for j in range(i + 1, min(i + 4, len(lines))):
                    sm = re.search(symbol_pattern, lines[j])
                    if sm:
                        symbol_info = sm.group(1).strip()
                        continue
                    lm = re.search(location_pattern, lines[j])
                    if lm:
                        location_info = lm.group(1).strip()
                        continue
                    # Stop if we hit another primary error or non-continuation line
                    if re.search(error_pattern, lines[j]):
                        break

                # Merge continuation info into the message for downstream pattern matching
                full_message = error_msg
                if symbol_info:
                    full_message += f" (symbol: {symbol_info})"
                if location_info:
                    full_message += f" (location: {location_info})"

                errors.append({
                    "file": self._normalize_maven_path(file_path),
                    "line": int(line_num),
                    "column": int(col_num),
                    "message": full_message,
                    "type": self.classify_error_type(full_message),
                    "raw_line": line,
                })
            i += 1

        logger.info(f"⚠️ Found {len(errors)} compilation errors")
        return errors

    def parse_maven_error_string(self, error_str: str) -> Optional[Dict[str, Any]]:
        """Parse Maven error string into structured format."""
        maven_pattern = r'\[ERROR\]\s+([^:]+):?\[(\d+),(\d+)\]\s+(.+)'
        match = re.search(maven_pattern, error_str)
        if match:
            file_path, line_num, col_num, error_msg = match.groups()
            return {
                "file": self._normalize_maven_path(file_path.strip()),
                "line": int(line_num),
                "column": int(col_num),
                "message": error_msg.strip(),
                "type": self.classify_error_type_enhanced(error_msg.strip()),
                "raw_line": error_str,
            }

        simple_pattern = r'([^:]+):(\d+):\s*(.+)'
        match = re.search(simple_pattern, error_str)
        if match:
            file_path, line_num, error_msg = match.groups()
            return {
                "file": self._normalize_maven_path(file_path.strip()),
                "line": int(line_num),
                "column": 0,
                "message": error_msg.strip(),
                "type": self.classify_error_type_enhanced(error_msg.strip()),
                "raw_line": error_str,
            }
        return None

    # ------------------------------------------------------------------
    # Error classification
    # ------------------------------------------------------------------
    def classify_error_type(self, error_message: str) -> str:
        """Classify the type of compilation error."""
        if "<identifier> expected" in error_message or "identifier expected" in error_message:
            return "missing_identifier"

        if "constructor" in error_message:
            if "cannot be applied to given types" in error_message:
                return "missing_constructor_args"
            elif "cannot be applied" in error_message:
                return "constructor_mismatch"

        if "incompatible types" in error_message:
            if "BigDecimal cannot be converted to" in error_message:
                return "bigdecimal_to_primitive"
            elif "cannot be converted to java.math.BigDecimal" in error_message:
                return "primitive_to_bigdecimal"
            elif "String cannot be converted to" in error_message:
                if "Integer" in error_message:
                    return "string_to_integer"
                elif "Long" in error_message:
                    return "string_to_long"
                else:
                    return "string_to_primitive"
            elif "cannot be converted to java.lang.String" in error_message:
                if "Integer" in error_message:
                    return "integer_to_string"
                elif "Long" in error_message:
                    return "long_to_string"
                else:
                    return "primitive_to_string"
            elif "unexpected return value" in error_message:
                return "unexpected_return_value"
            else:
                return "type_mismatch"
        elif "cannot find symbol" in error_message:
            if "class" in error_message:
                return "missing_class"
            elif "variable" in error_message:
                return "missing_variable_symbol"
            elif "method" in error_message:
                return "missing_method"
            else:
                return "missing_symbol"
        elif "variable" in error_message and "is already defined" in error_message:
            return "duplicate_variable"
        elif "method" in error_message and "is already defined" in error_message:
            return "duplicate_method"
        elif "method" in error_message and "cannot be applied" in error_message:
            return "method_signature"
        elif "';' expected" in error_message:
            return "syntax_error_semicolon"
        elif "')' expected" in error_message:
            return "syntax_error_paren"
        elif "illegal start of expression" in error_message:
            return "syntax_error_expression"
        elif "not a statement" in error_message:
            return "syntax_error_statement"
        elif "unreachable statement" in error_message:
            return "unreachable_statement"
        elif "unclosed comment" in error_message:
            return "unclosed_comment"
        elif "reached end of file" in error_message:
            return "reached_end_of_file"
        elif "implicitly declared classes" in error_message:
            return "implicitly_declared_classes"
        elif "compact source file" in error_message:
            return "compact_source_file"
        elif "cannot assign a value to final variable" in error_message:
            return "final_field_reassignment"
        else:
            return "other"

    def classify_error_type_enhanced(self, error_message: str) -> str:
        """Enhanced error type classification using pattern dict."""
        for pattern_name, pattern_regex in self.error_patterns.items():
            if re.search(pattern_regex, error_message, re.IGNORECASE):
                return pattern_name
        return self.classify_error_type(error_message)

    def classify_error_type_for_governor(self, error_message: str) -> str:
        """Classify error type for LLM Governor decision making."""
        error_lower = error_message.lower()

        if "cannot find symbol" in error_lower:
            if "variable" in error_lower:
                return "CANNOT_FIND_SYMBOL_VARIABLE"
            elif "method" in error_lower:
                return "CANNOT_FIND_SYMBOL_METHOD"
            elif "class" in error_lower:
                return "CANNOT_FIND_SYMBOL_CLASS"
            else:
                return "CANNOT_FIND_SYMBOL"
        elif "incompatible types" in error_lower:
            return "INCOMPATIBLE_TYPES"
        elif "method" in error_lower and ("cannot be applied" in error_lower or "not found" in error_lower):
            return "METHOD_NOT_APPLICABLE"
        elif "constructor" in error_lower:
            return "CONSTRUCTOR_ERROR"
        elif "package" in error_lower and "does not exist" in error_lower:
            return "MISSING_PACKAGE"
        elif "duplicate" in error_lower:
            return "DUPLICATE_DECLARATION"
        else:
            return "UNKNOWN_ERROR"

    # ------------------------------------------------------------------
    # Error grouping & file resolution
    # ------------------------------------------------------------------
    def group_errors_by_file(self, errors: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """Group errors by file for efficient processing."""
        errors_by_file: Dict[str, List[Dict[str, Any]]] = {}

        for error in errors:
            if not isinstance(error, dict) or "file" not in error:
                error_info = self.parse_maven_error_string(str(error))
                if error_info:
                    errors_by_file.setdefault(error_info["file"], []).append(error_info)
                continue
            errors_by_file.setdefault(error["file"], []).append(error)

        return errors_by_file

    def find_file_in_project(self, project_path: Path, file_path: str) -> Optional[Path]:
        """Find the actual file path within the project."""
        if safe_exists(Path(file_path)):
            return Path(file_path)
        filename = Path(file_path).name
        for java_file in project_path.rglob("*.java"):
            if java_file.name == filename:
                return java_file
        return None

    # ------------------------------------------------------------------
    # Foundation level validation
    # ------------------------------------------------------------------
    def validate_foundation_levels_success(
        self, project_path: Path, files_by_level: Dict[int, List[str]]
    ) -> bool:
        """Validate that foundation levels (1 & 2) have achieved 100% compilation success."""
        logger.info("🔍 GATE C VALIDATION: Checking foundation levels success...")
        foundation_files = files_by_level.get(1, []) + files_by_level.get(2, [])
        if not foundation_files:
            return True

        try:
            result = self.compile_specific_files(project_path, foundation_files)
            if result["success"]:
                logger.info("✅ GATE C VALIDATION PASSED: Foundation levels are 100% successful")
                return True
            else:
                foundation_errors = len(result.get("errors", []))
                logger.warning(f"❌ GATE C VALIDATION FAILED: {foundation_errors} errors remain")
                return False
        except Exception as e:
            logger.error(f"Failed to validate foundation levels: {e}")
            return False

    def compile_specific_files(self, project_path: Path, file_paths: List[str]) -> Dict[str, Any]:
        """Compile specific files to check their compilation status.

        Falls back to Docker-based Maven if local Maven is not on PATH.
        """
        try:
            from core.docker_maven import check_maven_available, compile_with_docker

            maven_mode, maven_avail = check_maven_available(
                preference=self._maven_preference,
            )
            if not maven_avail:
                return {"success": False, "errors": [{"type": "exception",
                        "message": "Maven not available (local or Docker)"}]}

            packages = set()
            modules = set()

            for file_path in file_paths:
                if "src/main/java/" in file_path:
                    package_path = file_path.split("src/main/java/")[1]
                    package_parts = package_path.split("/")[:-1]
                    if package_parts:
                        packages.add(".".join(package_parts))

                file_path_obj = Path(file_path)
                for parent in file_path_obj.parents:
                    if (parent / "pom.xml").exists() and parent != project_path:
                        modules.add(parent.name)
                        break

            timeout_seconds = min(120, max(30, len(file_paths) * 2))

            if maven_mode == "docker":
                extra_args = []
                if modules:
                    extra_args.extend(["-pl", ",".join(modules)])
                extra_args.extend(["-q"])
                docker_result = compile_with_docker(project_path, timeout_seconds=timeout_seconds,
                                                     extra_maven_args=extra_args)
                if docker_result["success"]:
                    return {"success": True, "errors": []}
                else:
                    raw_log = docker_result.get("raw_log", "")
                    all_errors = self.parse_compilation_errors(raw_log) if raw_log else docker_result.get("errors", [])
                    foundation_errors = []
                    for error in all_errors:
                        if isinstance(error, dict) and "file" in error:
                            for fp in file_paths:
                                if Path(fp).name in error["file"] or error["file"] in fp:
                                    foundation_errors.append(error)
                                    break
                    return {"success": False, "errors": foundation_errors}

            # --- Local Maven path ---
            import platform
            maven_cmd = "mvn.cmd" if platform.system() == "Windows" else "mvn"

            maven_args = [maven_cmd, "compile", "-T", "1C"]
            if modules:
                maven_args.extend(["-pl", ",".join(modules)])

            maven_args.extend([
                "-DskipTests=true", "-Dmaven.javadoc.skip=true",
                "-Dcheckstyle.skip=true", "-Dpmd.skip=true",
                "-Dspotbugs.skip=true", "-q",
            ])

            result = subprocess.run(
                maven_args, cwd=project_path,
                capture_output=True, text=True,
                timeout=timeout_seconds, shell=True,
            )

            if result.returncode == 0:
                return {"success": True, "errors": []}
            else:
                all_errors = self.parse_compilation_errors(result.stderr + result.stdout)
                foundation_errors = []
                for error in all_errors:
                    if isinstance(error, dict) and "file" in error:
                        for fp in file_paths:
                            if Path(fp).name in error["file"] or error["file"] in fp:
                                foundation_errors.append(error)
                                break
                return {"success": False, "errors": foundation_errors}

        except subprocess.TimeoutExpired:
            return {"success": False, "errors": [{"type": "timeout", "message": "Validation timed out"}]}
        except Exception as e:
            return {"success": False, "errors": [{"type": "exception", "message": str(e)}]}

    # ------------------------------------------------------------------
    # Governor error parsing
    # ------------------------------------------------------------------
    def parse_error_for_governor(self, error_line: str) -> Optional[Dict[str, Any]]:
        """Parse Maven error line for LLM Governor analysis."""
        try:
            maven_pattern = r'\[ERROR\]\s+([^:]+\.java):\[(\d+),(\d+)\]\s+(.+)'
            match = re.search(maven_pattern, error_line)

            if not match:
                alt_pattern = r'\[ERROR\]\s+([^:]+\.java):(\d+):\s+(.+)'
                alt_match = re.search(alt_pattern, error_line)
                if alt_match:
                    file_path, line_num, error_msg = alt_match.groups()
                    column_num = 1
                else:
                    return None
            else:
                file_path, line_num, column_num, error_msg = match.groups()

            return {
                "file_path": self._normalize_maven_path(file_path),
                "line_number": int(line_num),
                "column_number": int(column_num),
                "message": error_msg,
                "type": self.classify_error_type_for_governor(error_msg),
            }
        except Exception:
            return None
