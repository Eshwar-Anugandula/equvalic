"""
Gate D: Post-Compilation Healing Module
---------------------------------------
The "Closer" of the pipeline. It handles errors that slip through earlier gates,
specifically focusing on structural issues (missing packages, imports) and
semantic type mismatches that require global context.

CRITICAL FIX (Jan 2026): Added support for Structural Errors (Missing Packages/Imports)
to resolve 30% of build failures.

Ported from sandbox (v5.0) — Feb 2026:
  - 18+ healers covering all major javac error categories
  - Reviewer Agent integration (Gate B.2 suggested fixes)
  - Blueprint-aware type/method inference
  - Brace imbalance healer
  - Expression error healer (keyword-as-receiver, bare expressions)
  - Truncated LLM output detection
  - Windows long-path support
  - Gradle log format support
"""

import re
import logging
import shutil
import difflib
from enum import Enum, auto
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from utils.path_utils import safe_mkdir, safe_write_text

# Defensive import — DependencyResolver may not exist yet during incremental
# development.  Avoid breaking the module if the file is missing.
try:
    from core.dependency_resolver import DependencyResolver, ImportResolution
except ImportError:
    DependencyResolver = None  # type: ignore[misc,assignment]
    ImportResolution = None  # type: ignore[misc,assignment]

# Configure logging
logger = logging.getLogger(__name__)


class ErrorType(Enum):
    """Classification of Java compilation errors.
    
    Expanded to include Structural Errors (Critical Fix #1).
    """
    # Variable/Method Issues
    DUPLICATE_VARIABLE = "duplicate_variable"
    CANNOT_FIND_SYMBOL_VARIABLE = "cannot_find_symbol_variable"
    CANNOT_FIND_SYMBOL_METHOD = "cannot_find_symbol_method"
    CANNOT_FIND_SYMBOL_CLASS = "cannot_find_symbol_class"
    
    # Type Issues
    INCOMPATIBLE_TYPES = "incompatible_types"
    METHOD_NOT_APPLICABLE = "method_not_applicable"
    CONSTRUCTOR_ERROR = "constructor_error"
    
    # Structural Issues (NEW - Fixes 30% of failures)
    MISSING_PACKAGE = "missing_package"
    MISSING_IMPORT = "missing_import"
    STRUCTURAL_ISSUE = "structural_issue"
    
    # Syntax/Logic
    SYNTAX_ERROR_SEMICOLON = "syntax_error_semicolon"
    EXPRESSION_ERROR = "expression_error"
    UNREACHABLE_STATEMENT = "unreachable_statement"
    MISSING_RETURN_STATEMENT = "missing_return_statement"
    
    # Static context
    NON_STATIC_CONTEXT = "non_static_context"

    # Definite assignment
    UNINITIALIZED_VARIABLE = "uninitialized_variable"

    # Final variable reassignment
    FINAL_VARIABLE_ASSIGNMENT = "final_variable_assignment"

    # Maven dependency resolution failure (inter-module)
    DEPENDENCY_RESOLUTION = "dependency_resolution"
    
    UNKNOWN = "unknown"


@dataclass
class HealingAction:
    """Represents a specific action taken to heal the code."""
    action_type: str
    file_path: str
    line_number: int
    description: str
    success: bool = False
    original_code: str = ""
    fixed_code: str = ""


@dataclass
class HealingResult:
    """Summary of the healing process."""
    success: bool
    message: str
    healing_actions: List[HealingAction]


class PostCompilationHealingModule:
    """Gate D: Analyzes compilation errors and applies targeted healing fixes.
    
    Now includes Structural Healing for missing packages and files.
    """
    
    def __init__(self, enhanced_registry=None, ir_program=None, blueprint=None,
                 project_root: Optional[Path] = None, group_id: Optional[str] = None):
        self.enhanced_registry = enhanced_registry
        self.ir_program = ir_program
        self.blueprint = blueprint or {}

        # Dependency-aware healing attributes (Req 4.1, 4.3)
        self._project_root = project_root
        self._group_id = group_id or ""
        self._dependency_resolver = None  # Lazy-initialized DependencyResolver
        self._resolver_init_failed = False  # Prevents repeated init attempts
        
        # Expanded Regex Patterns for Error Classification
        #
        # ⚠️ ORDER MATTERS: Patterns are evaluated top-to-bottom.  More specific
        # patterns (variable, method) MUST come before the catch-all
        # "cannot find symbol" in CANNOT_FIND_SYMBOL_CLASS.  Do NOT reorder
        # without understanding the classification priority.
        self.error_patterns = {
            # Structural - Packages (most specific "cannot find symbol" variant)
            ErrorType.MISSING_PACKAGE: [
                r"package\s+([\w\.]+)\s+does not exist",
                r"package\s+([\w\.]+)\s+is not visible",
                r"cannot find symbol\s+\(?symbol:\s+class\s+([\w\.]+)\s+location:\s+package\s+([\w\.]+)"
            ],
            
            # Structural - Imports/Classes (specific: "symbol: class X")
            ErrorType.MISSING_IMPORT: [
                r"cannot find symbol\s+\(?symbol:\s+class\s+(\w+)",
                r"cannot access\s+([\w\.]+)"
            ],
            
            # Type Mismatches
            ErrorType.INCOMPATIBLE_TYPES: [
                r"incompatible types",
                r"cannot be converted to",
                r"type mismatch"
            ],
            
            # Symbols — specific variants BEFORE the catch-all
            # Definite assignment — MUST come before CANNOT_FIND_SYMBOL_VARIABLE
            # so "might not have been initialized" is not misrouted to the
            # missing-variable healer (which injects declarations).
            ErrorType.UNINITIALIZED_VARIABLE: [
                r"variable\s+(\w+)\s+might not have been initialized",
            ],

            # Final variable reassignment — "cannot assign a value to final variable X"
            ErrorType.FINAL_VARIABLE_ASSIGNMENT: [
                r"cannot assign a value to final variable\s+(\w+)",
            ],

            ErrorType.CANNOT_FIND_SYMBOL_VARIABLE: [
                r"cannot find symbol\s+\(?symbol:\s+variable\s+(\w+)",
                r"cannot find symbol;\s*symbol:\s+variable\s+(\w+)",
            ],
            
            ErrorType.CANNOT_FIND_SYMBOL_METHOD: [
                r"cannot find symbol\s+\(?symbol:\s+method\s+(\w+)",
                r"cannot find symbol;\s*symbol:\s+method\s+(\w+)",
            ],
            
            # Constructor — must come before METHOD_NOT_APPLICABLE since both
            # share "cannot be applied to given types"
            ErrorType.CONSTRUCTOR_ERROR: [
                r"constructor\s+(\w+)\s+in class\s+(\w+)\s+cannot be applied",
                r"no suitable constructor found for\s+(\w+)\(",
            ],
            
            # Method argument mismatch — must come after CONSTRUCTOR_ERROR
            ErrorType.METHOD_NOT_APPLICABLE: [
                r"method\s+\w+\s+in class\s+\w+\s+cannot be applied to given types",
                r"cannot be applied to given types",
                r"actual and formal argument lists differ in length"
            ],
            
            # ⚠️ CATCH-ALL for "cannot find symbol" — MUST be AFTER variable/method/class
            # specific patterns above.  Routes unclassified symbols to the class healer.
            ErrorType.CANNOT_FIND_SYMBOL_CLASS: [
                r"cannot find symbol",
            ],
            
            # Duplicates
            ErrorType.DUPLICATE_VARIABLE: [
                r"variable\s+(\w+)\s+is already defined",
                r"class\s+(\w+)\s+is already defined"
            ],
            
            # Syntax/Logic
            ErrorType.SYNTAX_ERROR_SEMICOLON: [
                r"';'\s*expected",
                r"expected\s*';'",
                r";\s*expected",
                r"'\)'\s+or\s+','\s+expected",  # Malformed method calls/expressions
                r"expected\s*['\(]",  # Missing opening paren
            ],
            
            # Expression errors — "not a statement", "illegal start of expression",
            # "reached end of file while parsing"
            ErrorType.EXPRESSION_ERROR: [
                r"not a statement",
                r"illegal start of expression",
                r"illegal start of type",
                r"reached end of file while parsing",
                r"<identifier>\s*expected",
            ],

            ErrorType.UNREACHABLE_STATEMENT: [
                r"unreachable statement"
            ],
            
            ErrorType.MISSING_RETURN_STATEMENT: [
                r"missing return statement"
            ],
            
            # Static context — ClassName.instanceMethod() instead of field.instanceMethod()
            ErrorType.NON_STATIC_CONTEXT: [
                r"non-static method\s+\w+\(.*?\)\s+cannot be referenced from a static context"
            ],
            
            # FIX 2026-02-16: Brace imbalance — extra } closes class prematurely
            ErrorType.STRUCTURAL_ISSUE: [
                r"implicitly declared classes are not supported",
                r"class, interface, enum, or record expected",
                r"compact source file should not have package declaration",
            ],

            # Maven dependency resolution failures (inter-module)
            ErrorType.DEPENDENCY_RESOLUTION: [
                r"Could not resolve dependencies",
                r"Could not find artifact",
                r"The POM for .+ is missing",
                r"dependency:.*:jar:.*could not be resolved",
            ],
        }

    def _get_resolver(self, project_path: Optional[Path] = None):
        """Lazy-initialize the DependencyResolver on first use.

        Returns the cached resolver if already initialized.  Returns ``None``
        immediately if a previous initialization attempt failed (to avoid
        repeated failures within the same module instance).

        Args:
            project_path: Fallback project root when ``self._project_root``
                was not provided at construction time.

        Returns:
            A :class:`DependencyResolver` instance, or ``None`` when
            dependency-aware healing is unavailable.
        """
        # Already initialized — return cached instance
        if self._dependency_resolver is not None:
            return self._dependency_resolver

        # Previous init failed — don't retry (Req 4.5)
        if self._resolver_init_failed:
            return None

        # DependencyResolver module not available (defensive import failed)
        if DependencyResolver is None:
            return None

        # Determine effective project root
        effective_root = self._project_root if self._project_root is not None else project_path
        if effective_root is None:
            return None

        effective_root = Path(effective_root)

        # Parent pom.xml must exist (Req 4.2, 4.3)
        if not (effective_root / "pom.xml").exists():
            return None

        try:
            self._dependency_resolver = DependencyResolver(
                effective_root, self._group_id
            )
            return self._dependency_resolver
        except Exception:
            self._resolver_init_failed = True
            logger.warning(
                "Gate D: DependencyResolver initialization failed for project_root=%s; "
                "falling back to existing healing behavior for this pass.",
                effective_root,
            )
            return None

    def heal_compilation_errors(
        self, 
        project_path: Path, 
        reviewer_feedback: Optional[Dict[str, Any]] = None,
        blueprint: Optional[Dict[str, Any]] = None
    ) -> HealingResult:
        """Main entry point. Analyzes compilation logs (mocked or real) and fixes errors.
        
        Args:
            project_path: Path to the Java project
            reviewer_feedback: Optional feedback from the Reviewer Agent
            blueprint: Optional blueprint dict for entity/field/method awareness.
                       If provided, overrides the instance-level blueprint.
        """
        if blueprint:
            self.blueprint = blueprint

        # Reset dependency resolver caches for this healing pass (Req 4.6, 4.7)
        resolver = self._get_resolver(project_path)
        if resolver is not None:
            resolver.reset()

        if reviewer_feedback:
            logger.info(f"Gate D received reviewer feedback: {len(reviewer_feedback.get('issues', []))} issues")

        # Prefer structured JSON from unified parser (written by compile_project)
        try:
            from core.compile_log_parser import read_compilation_errors_json
            json_errors = read_compilation_errors_json(project_path)
            if json_errors is not None and len(json_errors) > 0:
                logger.info(
                    "Gate D: Using %d pre-parsed errors from compilation_errors.json",
                    len(json_errors),
                )
                return self.heal_parsed_errors(
                    json_errors, project_path, reviewer_feedback,
                )
        except Exception:
            pass  # Fall through to log-based parsing

        log_file = project_path / "compilation.log"
        if not log_file.exists():
            return HealingResult(False, "No compilation log found to analyze", [])
        
        try:
            log_content = log_file.read_text(encoding="utf-8")
            return self._process_errors(log_content, project_path, reviewer_feedback)
        except Exception as e:
            logger.error(f"Gate D Critical Failure: {e}")
            return HealingResult(False, f"Gate D crashed: {e}", [])

    def heal_parsed_errors(
        self,
        errors: List[Dict[str, Any]],
        project_path: Path,
        reviewer_feedback: Optional[Dict[str, Any]] = None,
        blueprint: Optional[Dict[str, Any]] = None,
    ) -> HealingResult:
        """Heal pre-parsed compilation errors without re-reading the log file.

        This is the preferred entry point when the caller (e.g. Gate D
        integration) has already parsed and classified the errors.
        """
        if blueprint:
            self.blueprint = blueprint

        # Reset dependency resolver caches for this healing pass (Req 4.6, 4.7)
        resolver = self._get_resolver(project_path)
        if resolver is not None:
            resolver.reset()

        actions: List[HealingAction] = []

        classified: List[Dict[str, Any]] = []
        for err in errors:
            e = dict(err)
            if "type" not in e or not isinstance(e.get("type"), ErrorType):
                e["type"] = self._classify_error(e.get("message", ""))
            classified.append(e)

        # Deduplicate by (file, line, message) — callers may pass duplicates
        # from Maven output that was parsed externally.
        seen = set()
        deduped = []
        for err in classified:
            key = (err.get("file", ""), err.get("line", 0), err.get("message", ""))
            if key not in seen:
                seen.add(key)
                deduped.append(err)
        if len(deduped) < len(classified):
            logger.info(
                f"Gate D (heal_parsed_errors): Deduplicated {len(classified)} -> {len(deduped)} errors"
            )
        classified = deduped

        if not classified:
            return HealingResult(True, "No errors to heal", [])

        logger.info(f"Gate D (heal_parsed_errors): Processing {len(classified)} pre-parsed errors")

        # Deterministic: dedupe imports once per affected file before targeted healers.
        _seen_paths: set = set()
        for err in classified:
            raw_path = err.get("file", "")
            if not raw_path:
                continue
            norm = self._normalize_file_path(raw_path)
            candidate = Path(norm)
            if not candidate.is_file():
                alt = project_path / raw_path
                if alt.is_file():
                    candidate = alt.resolve()
            key = str(candidate)
            if key in _seen_paths or not candidate.is_file():
                continue
            _seen_paths.add(key)
            if self._dedupe_import_lines(candidate):
                actions.append(
                    HealingAction(
                        action_type="dedupe_imports",
                        file_path=str(candidate),
                        line_number=1,
                        description="Removed duplicate import statements",
                        success=True,
                    )
                )

        if reviewer_feedback:
            reviewer_actions = self._apply_reviewer_agent_fixes(reviewer_feedback, project_path)
            if reviewer_actions:
                actions.extend(reviewer_actions)
                logger.info(f"Gate D: Applied {len(reviewer_actions)} Reviewer Agent fixes")

        for error in classified:
            action = self._apply_fix(error, project_path)
            if action:
                actions.append(action)

        success = len(actions) > 0
        return HealingResult(
            success=success,
            message=f"Healed {len(actions)}/{len(classified)} errors",
            healing_actions=actions,
        )

    @staticmethod
    def _resolve_maven_project_root(file_path: Path) -> Path:
        """Walk up from *file_path* to find the Maven project root.

        The project root is the directory that contains the parent
        ``pom.xml`` with ``<modules>``.  As a fast heuristic we look for
        the nearest ancestor that:
          1. contains a ``pom.xml``, AND
          2. has at least one child directory whose name ends with
             ``-module`` (multi-module layout).

        If no multi-module root is found we fall back to the nearest
        ancestor that contains a ``pom.xml``.  If nothing matches at all
        we return ``file_path.parent`` (legacy behaviour).
        """
        candidate = file_path if file_path.is_dir() else file_path.parent
        best_pom_ancestor: Optional[Path] = None

        for _ in range(30):  # safety cap
            pom = candidate / "pom.xml"
            if pom.is_file():
                # Check for multi-module marker (child dirs ending in -module)
                has_module_dirs = any(
                    d.is_dir() and d.name.endswith("-module")
                    for d in candidate.iterdir()
                )
                if has_module_dirs:
                    return candidate
                if best_pom_ancestor is None:
                    best_pom_ancestor = candidate
            parent = candidate.parent
            if parent == candidate:
                break
            candidate = parent

        return best_pom_ancestor if best_pom_ancestor is not None else (
            file_path if file_path.is_dir() else file_path.parent
        )

    def heal_file_errors(
        self,
        file_path: Path,
        errors: List[Dict[str, Any]],
        classpath: List[Path],
        reviewer_feedback: Optional[Dict[str, Any]] = None,
    ) -> HealingResult:
        """Heal only the errors that belong to a single Java file.

        ``classpath`` is accepted so file-level compilation can pass the active
        compile context, even though the current deterministic healers do not
        need it yet.
        """
        target = Path(file_path)
        target_norm = self._normalize_file_path(str(target))
        filtered: List[Dict[str, Any]] = []
        for err in errors:
            err_path = err.get("file", "")
            if not err_path:
                continue
            err_norm = self._normalize_file_path(err_path)
            if err_norm == target_norm or Path(err_norm).name == target.name:
                filtered.append(dict(err))

        if not filtered:
            return HealingResult(True, "No file-scoped errors to heal", [])

        # Resolve the Maven project root instead of using the Java package
        # directory (target.parent).  Using target.parent caused doubled
        # ``src/main/java`` segments and Windows MAX_PATH failures.
        project_root = self._resolve_maven_project_root(target)

        logger.info(
            "Gate D (heal_file_errors): %s error(s) for %s with %s classpath entries (project_root=%s)",
            len(filtered),
            target.name,
            len(classpath or []),
            project_root,
        )
        return self.heal_parsed_errors(
            filtered,
            project_path=project_root,
            reviewer_feedback=reviewer_feedback,
        )
    
    def _process_errors(
        self, 
        log_content: str, 
        project_path: Path,
        reviewer_feedback: Optional[Dict[str, Any]] = None
    ) -> HealingResult:
        """Parses the log and dispatches fixes."""
        actions = []
        from core.compile_log_parser import parse_compile_errors_from_log
        parsed_errors = parse_compile_errors_from_log(log_content)
        
        if not parsed_errors:
            return HealingResult(True, "No errors found in log", [])
        
        logger.info(f"Gate D: Found {len(parsed_errors)} errors to heal.")

        # Deterministic duplicate-import removal per affected file (log-driven path)
        _seen_pf: set = set()
        pre_actions: List[HealingAction] = []
        for err in parsed_errors:
            raw_path = err.get("file", "")
            if not raw_path:
                continue
            norm = self._normalize_file_path(raw_path)
            candidate = Path(norm)
            if not candidate.is_file():
                alt = project_path / raw_path
                if alt.is_file():
                    candidate = alt.resolve()
            key = str(candidate)
            if key in _seen_pf or not candidate.is_file():
                continue
            _seen_pf.add(key)
            if self._dedupe_import_lines(candidate):
                pre_actions.append(
                    HealingAction(
                        action_type="dedupe_imports",
                        file_path=str(candidate),
                        line_number=1,
                        description="Removed duplicate import statements",
                        success=True,
                    )
                )
        actions.extend(pre_actions)

        # Apply Reviewer Agent suggested fixes FIRST
        if reviewer_feedback:
            reviewer_actions = self._apply_reviewer_agent_fixes(reviewer_feedback, project_path)
            if reviewer_actions:
                actions.extend(reviewer_actions)
                logger.info(f"Gate D: Applied {len(reviewer_actions)} Reviewer Agent suggested fixes")
        
        for error in parsed_errors:
            action = self._apply_fix(error, project_path)
            if action:
                actions.append(action)
        
        success = len(actions) > 0
        return HealingResult(
            success=success,
            message=f"Healed {len(actions)}/{len(parsed_errors)} errors",
            healing_actions=actions
        )

    
    def _get_db2_hint(self, message: str) -> Optional[str]:
        """Return a DB2/SQL-specific hint when the error suggests SQLCODE, SQLCA, or host variable issues."""
        msg_lower = message.lower()
        if "sqlcode" in msg_lower or "sqlca" in msg_lower:
            return "Use ctx.getSqlCode() / ctx.setSqlCode() for SQLCODE; check for null: (ctx.getSqlCode() == null || ctx.getSqlCode() == 0)"
        if "host" in msg_lower and ("variable" in msg_lower or "indicator" in msg_lower):
            return "DB2 host variable: ensure type matches (e.g. *-AMT->BigDecimal, *-ID->Long); use ctx getters/setters from variable mapping."
        return None

    def _classify_error(self, message: str) -> ErrorType:
        """Matches error message against regex patterns."""
        for error_type, patterns in self.error_patterns.items():
            for pattern in patterns:
                if re.search(pattern, message, re.IGNORECASE):
                    return error_type
        return ErrorType.UNKNOWN
    
    def _normalize_file_path(self, file_path: str) -> str:
        """Normalize file path to handle OS-specific path formats.
        
        Fixes Maven's /C:/path format on Windows by stripping the leading slash.
        Also handles Windows long paths (>260 chars) by adding \\\\?\\ prefix.
        """
        import os
        if file_path.startswith('/') and len(file_path) > 2 and file_path[2] == ':':
            file_path = file_path[1:]
        
        normalized = str(Path(file_path).resolve())
        
        if os.name == 'nt' and len(normalized) >= 250 and not normalized.startswith('\\\\?\\'):
            normalized = '\\\\?\\' + normalized
        
        return normalized

    def _dedupe_import_lines(self, file_path: Path) -> bool:
        """Remove duplicate ``import ...;`` lines (common LLM / merge glitch).

        Returns True if the file was modified.
        """
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError:
            return False
        lines = text.splitlines()
        seen_imports: set = set()
        out: List[str] = []
        changed = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("import ") and stripped.endswith(";"):
                if stripped in seen_imports:
                    changed = True
                    continue
                seen_imports.add(stripped)
            out.append(line)
        if not changed:
            return False
        new_text = "\n".join(out)
        if text.endswith("\n"):
            new_text += "\n"
        try:
            safe_write_text(file_path, new_text)
        except OSError:
            return False
        logger.info(
            "Gate D: removed duplicate import line(s) in %s",
            file_path.name,
        )
        return True

    # =========================================================================
    # Reviewer Agent Integration (Gate B.2)
    # =========================================================================

    def _apply_reviewer_agent_fixes(
        self, 
        reviewer_feedback: Dict[str, Any], 
        project_path: Path
    ) -> List[HealingAction]:
        """Apply fixes suggested by the Reviewer Agent (Gate B.2)."""
        actions = []

        validation_issues = self._extract_reviewer_issues(reviewer_feedback)

        for raw_issue in validation_issues:
            issue = self._normalize_reviewer_issue(raw_issue)
            if not issue.get("suggested_fix"):
                continue

            if issue["severity"] not in {"error", "critical"}:
                continue

            try:
                action = self._apply_reviewer_suggested_fix(issue, project_path)
                if action:
                    actions.append(action)
            except Exception as e:
                logger.error(f"Failed to apply Reviewer Agent fix: {e}")
        
        return actions

    def _extract_reviewer_issues(self, reviewer_feedback: Dict[str, Any]) -> List[Any]:
        """Collect issues from all supported reviewer feedback schema variants."""
        if not isinstance(reviewer_feedback, dict):
            return []

        issues: List[Any] = []

        for key in ("validation_issues", "issues"):
            candidate = reviewer_feedback.get(key, [])
            if isinstance(candidate, list):
                issues.extend(candidate)

        file_results = reviewer_feedback.get("file_results", [])
        if isinstance(file_results, list):
            for file_result in file_results:
                if isinstance(file_result, dict):
                    per_file_issues = file_result.get("issues", [])
                    if isinstance(per_file_issues, list):
                        issues.extend(per_file_issues)

        return issues

    def _normalize_reviewer_issue(self, issue: Any) -> Dict[str, Any]:
        """Normalize reviewer issue objects/dicts into a canonical dict."""
        if isinstance(issue, dict):
            get_value = issue.get
        else:
            get_value = lambda key, default=None: getattr(issue, key, default)

        issue_type = get_value("issue_type") or get_value("type") or "unknown"
        severity = (get_value("severity") or get_value("level") or "warning").lower()
        description = get_value("description") or get_value("message") or ""
        suggested_fix = (
            get_value("suggested_fix")
            or get_value("suggestion")
            or get_value("fix")
            or ""
        )
        file_path = get_value("file_path") or get_value("file") or get_value("path") or ""

        raw_line = get_value("line_number", get_value("line", 0))
        try:
            line_number = int(raw_line) if raw_line is not None else 0
        except (TypeError, ValueError):
            line_number = 0

        return {
            "issue_type": str(issue_type),
            "severity": str(severity),
            "description": str(description),
            "suggested_fix": str(suggested_fix),
            "file_path": str(file_path),
            "line_number": line_number,
        }

    def _resolve_reviewer_file_path(self, raw_path: str, project_path: Path) -> Optional[Path]:
        """Resolve reviewer-provided file path against project path."""
        if not raw_path:
            return None

        normalized = self._normalize_file_path(raw_path)
        if Path(normalized).exists():
            return Path(normalized)

        candidate = self._normalize_file_path(str(project_path / raw_path))
        if Path(candidate).exists():
            return Path(candidate)

        return None

    def _write_reviewer_file_lines(self, file_path: Path, lines: List[str]) -> bool:
        """Persist updated lines safely for reviewer-applied fixes."""
        try:
            safe_write_text(file_path, "\n".join(lines))
            return True
        except Exception as e:
            logger.error(f"Failed to write reviewer fix in {file_path}: {e}")
            return False

    def _apply_reviewer_suggested_fix(
        self,
        issue: Dict[str, Any],
        project_path: Path
    ) -> Optional[HealingAction]:
        """Apply supported reviewer suggestion formats as concrete file edits."""
        issue_type = issue["issue_type"]
        suggested_fix = issue["suggested_fix"].strip()
        line_number = max(1, issue["line_number"])
        raw_file_path = issue["file_path"]
        description = issue["description"]

        file_path = self._resolve_reviewer_file_path(raw_file_path, project_path)
        if not file_path:
            logger.warning(
                f"Gate D: Skipping Reviewer Agent fix, unresolved file path '{raw_file_path}'"
            )
            return None

        logger.info(
            f"Gate D: Applying Reviewer Agent fix for {issue_type} at {file_path}:{line_number}"
        )

        lowered_fix = suggested_fix.lower()
        action_description = f"Applied Reviewer Agent suggestion: {description}".strip()

        if lowered_fix.startswith("add import:"):
            import_stmt = suggested_fix.split(":", 1)[1].strip()
            if not import_stmt.startswith("import "):
                import_stmt = f"import {import_stmt}"
            if not import_stmt.endswith(";"):
                import_stmt = f"{import_stmt};"

            success = self._inject_import(file_path, import_stmt)
            if not success:
                return None
            return HealingAction(
                action_type=f"reviewer_agent_{issue_type}",
                file_path=str(file_path),
                line_number=1,
                description=action_description or f"Added import via reviewer suggestion: {import_stmt}",
                success=True,
            )

        lines = file_path.read_text(encoding="utf-8").splitlines()
        if not lines:
            return None
        target_idx = min(max(line_number - 1, 0), len(lines) - 1)
        target_line = lines[target_idx]
        indent = re.match(r"\s*", target_line).group(0)

        if lowered_fix.startswith("add declaration:"):
            declaration = suggested_fix.split(":", 1)[1].strip()
            if declaration and not declaration.endswith(";"):
                declaration = declaration + ";"
            lines.insert(target_idx, f"{indent}{declaration}")
            if not self._write_reviewer_file_lines(file_path, lines):
                return None
            return HealingAction(
                action_type=f"reviewer_agent_{issue_type}",
                file_path=str(file_path),
                line_number=line_number,
                description=action_description or f"Added declaration: {declaration}",
                success=True,
            )

        if lowered_fix.startswith("add assignment:"):
            assignment = suggested_fix.split(":", 1)[1].strip()
            if assignment and not assignment.endswith(";"):
                assignment = assignment + ";"
            lines.insert(target_idx + 1, f"{indent}{assignment}")
            if not self._write_reviewer_file_lines(file_path, lines):
                return None
            return HealingAction(
                action_type=f"reviewer_agent_{issue_type}",
                file_path=str(file_path),
                line_number=line_number + 1,
                description=action_description or f"Added assignment: {assignment}",
                success=True,
            )

        if "semicolon" in lowered_fix:
            semicolon_action = self._heal_missing_semicolon({"line": line_number}, file_path)
            if semicolon_action:
                semicolon_action.action_type = f"reviewer_agent_{issue_type}"
                semicolon_action.description = action_description or semicolon_action.description
                semicolon_action.success = True
                return semicolon_action
            return None

        change_match = re.search(r"change ['\"](.+?)['\"] to ['\"](.+?)['\"]", suggested_fix, re.IGNORECASE)
        if change_match:
            old_text, new_text = change_match.groups()
            if old_text in target_line:
                lines[target_idx] = target_line.replace(old_text, new_text, 1)
                if not self._write_reviewer_file_lines(file_path, lines):
                    return None
                return HealingAction(
                    action_type=f"reviewer_agent_{issue_type}",
                    file_path=str(file_path),
                    line_number=line_number,
                    description=action_description or f"Replaced '{old_text}' with '{new_text}'",
                    success=True,
                )

        if suggested_fix.startswith("AUTOFIX:static_call:"):
            parts = suggested_fix.split(":")
            if len(parts) >= 5:
                class_name, field_name, method_name = parts[2], parts[3], parts[4]
                from_token = f"{class_name}.{method_name}("
                to_token = f"{field_name}.{method_name}("
                if from_token in target_line:
                    lines[target_idx] = target_line.replace(from_token, to_token, 1)
                    if not self._write_reviewer_file_lines(file_path, lines):
                        return None
                    return HealingAction(
                        action_type=f"reviewer_agent_{issue_type}",
                        file_path=str(file_path),
                        line_number=line_number,
                        description=action_description or f"Replaced static call '{from_token}' with '{to_token}'",
                        success=True,
                    )

        # If the suggestion looks like executable Java code, apply all lines.
        if ("\n" in suggested_fix or ";" in suggested_fix) and not suggested_fix.startswith("AUTOFIX:"):
            fix_lines = [l for l in suggested_fix.splitlines() if l.strip()]
            if fix_lines:
                # Replace target line with first line, insert remaining lines after
                lines[target_idx] = f"{indent}{fix_lines[0].strip()}"
                for offset, extra_line in enumerate(fix_lines[1:], start=1):
                    lines.insert(target_idx + offset, f"{indent}{extra_line.strip()}")
                if not self._write_reviewer_file_lines(file_path, lines):
                    return None
                return HealingAction(
                    action_type=f"reviewer_agent_{issue_type}",
                    file_path=str(file_path),
                    line_number=line_number,
                    description=action_description or f"Applied reviewer-provided code change ({len(fix_lines)} lines)",
                    success=True,
                )

        logger.info(
            f"Gate D: Reviewer suggestion not auto-applicable for issue '{issue_type}': {suggested_fix[:120]}"
        )
        return None

    # =========================================================================
    # Error Dispatcher
    # =========================================================================
    
    def _apply_fix(self, error: Dict[str, Any], project_path: Path) -> Optional[HealingAction]:
        """Dispatches the error to the correct healer."""
        import os
        error_type = error["type"]

        # Dependency resolution errors are Maven-level (no source file)
        if error_type == ErrorType.DEPENDENCY_RESOLUTION:
            return self._heal_dependency_resolution(error, project_path)

        raw_path = error.get('file', '')
        file_path = self._normalize_file_path(raw_path)
        
        if not os.path.exists(file_path):
            file_path = self._normalize_file_path(str(project_path / raw_path))
            if not os.path.exists(file_path):
                logger.error(f"Cannot find file to heal: {file_path} (Raw: {raw_path})")
                return None
        
        # Dispatcher
        if error_type == ErrorType.MISSING_PACKAGE:
            return self._heal_missing_package(error, Path(file_path), project_path)
        elif error_type == ErrorType.MISSING_IMPORT:
            return self._heal_missing_import(error, Path(file_path))
        elif error_type == ErrorType.INCOMPATIBLE_TYPES:
            return self._heal_type_mismatch(error, Path(file_path))
        elif error_type == ErrorType.CANNOT_FIND_SYMBOL_VARIABLE:
            return self._heal_missing_variable(error, Path(file_path))
        elif error_type == ErrorType.CANNOT_FIND_SYMBOL_METHOD:
            return self._heal_missing_method(error, Path(file_path), project_path)
        elif error_type == ErrorType.CANNOT_FIND_SYMBOL_CLASS:
            return self._heal_missing_import(error, Path(file_path))
        elif error_type == ErrorType.METHOD_NOT_APPLICABLE:
            return self._heal_method_not_applicable(error, Path(file_path), project_path)
        elif error_type == ErrorType.MISSING_RETURN_STATEMENT:
            return self._heal_missing_return(error, Path(file_path))
        elif error_type == ErrorType.SYNTAX_ERROR_SEMICOLON:
            return self._heal_missing_semicolon(error, Path(file_path))
        elif error_type == ErrorType.UNREACHABLE_STATEMENT:
            return self._heal_unreachable_statement(error, Path(file_path))
        elif error_type == ErrorType.DUPLICATE_VARIABLE:
            return self._heal_duplicate_variable(error, Path(file_path))
        elif error_type == ErrorType.CONSTRUCTOR_ERROR:
            return self._heal_constructor_error(error, Path(file_path), project_path)
        elif error_type == ErrorType.NON_STATIC_CONTEXT:
            return self._heal_non_static_context(error, Path(file_path))
        elif error_type == ErrorType.UNINITIALIZED_VARIABLE:
            return self._heal_uninitialized_variable(error, Path(file_path))
        elif error_type == ErrorType.FINAL_VARIABLE_ASSIGNMENT:
            return self._heal_final_variable_assignment(error, Path(file_path))
        elif error_type == ErrorType.STRUCTURAL_ISSUE:
            return self._heal_brace_imbalance(error, Path(file_path))
        elif error_type == ErrorType.EXPRESSION_ERROR:
            return self._heal_expression_error(error, Path(file_path))
        elif error_type == ErrorType.UNKNOWN:
            return self._heal_unknown_error(error, Path(file_path), project_path)
        
        logger.info(f"Gate D: No healer for error type {error_type.value} — {error.get('message', '')[:80]}")
        return None

    # =========================================================================
    # HEALER: Missing Variable Declaration
    # =========================================================================
    
    def _heal_missing_variable(self, error: Dict[str, Any], file_path: Path) -> Optional[HealingAction]:
        """Heals 'cannot find symbol: variable X' errors.
        
        Strategy:
        1. Parse the missing variable name from the error message
        2. Check if the error is from a this.field reference (class field, not local var)
        3. Look up the variable in the Enhanced Registry to get its type
        4. Try blueprint entity field catalog for type inference
        5. If found, add a variable declaration at the appropriate location
        6. If not found, try to infer the type from context
        """
        message = error["message"]
        line_num = error["line"]
        
        match = re.search(r"variable\s+(\w+)", message)
        if not match:
            return None
        
        var_name = match.group(1)
        logger.info(f"Gate D: Healing missing variable '{var_name}' at line {line_num}")
        
        # ── Special case: 'log' variable from @Slf4j annotation.
        # When Lombok is not on the compile classpath the annotation
        # processor never generates the field, so javac reports
        # "cannot find symbol: variable log".  Replace @Slf4j with an
        # explicit Logger field declaration.
        if var_name == "log":
            return self._heal_missing_log_field(file_path)

        # ── Detect this.field references — these are missing class fields,
        # not local variables.  javac reports "cannot find symbol: variable X"
        # for both local vars and class fields accessed via this.X.
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            error_line = lines[line_num - 1] if line_num <= len(lines) else ""
            if f"this.{var_name}" in error_line:
                return self._heal_missing_class_field(file_path, var_name, lines)
        except Exception as e:
            logger.debug(f"Field reference check failed for {var_name}: {e}")
        
        var_type = self._get_variable_type_from_registry(var_name)
        
        if not var_type and self.blueprint:
            var_type = self._get_variable_type_from_blueprint(var_name)
        
        if not var_type:
            var_type = self._infer_variable_type_from_context(file_path, var_name, line_num)
        
        if not var_type:
            logger.warning(
                f"Could not determine type for variable '{var_name}' — "
                f"skipping declaration (would produce Object cast errors). "
                f"Escalating to LLM."
            )
            return None
        
        if self._add_variable_declaration(file_path, var_name, var_type, line_num):
            return HealingAction(
                action_type="add_variable_declaration",
                file_path=str(file_path),
                line_number=line_num,
                description=f"Added declaration: {var_type} {var_name}",
                success=True
            )
        
        return None

    def _heal_missing_log_field(self, file_path: Path) -> Optional[HealingAction]:
        """Replace ``@Slf4j`` with an explicit Logger field declaration.

        When Lombok is not on the compile classpath the ``@Slf4j``
        annotation is unresolved and the ``log`` field is never generated.
        This healer:
        1. Removes the ``@Slf4j`` annotation (and its import).
        2. Adds ``import org.slf4j.Logger; import org.slf4j.LoggerFactory;``
        3. Inserts ``private static final Logger log = LoggerFactory.getLogger(ClassName.class);``

        Idempotent: returns ``None`` if the Logger field already exists and
        ``@Slf4j`` is already absent, avoiding redundant file writes.
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.splitlines()

            # ── Idempotency check: nothing to do if already healed ──
            has_slf4j_annotation = any(re.match(r'^\s*@Slf4j\s*$', l) for l in lines)
            has_log_field = any(re.search(r'\bLogger\s+log\s*=', l) for l in lines)
            if not has_slf4j_annotation and has_log_field:
                return None

            # Extract class name from file stem
            class_name = file_path.stem

            # Remove @Slf4j annotation line
            new_lines = [l for l in lines if not re.match(r'^\s*@Slf4j\s*$', l)]

            # Remove lombok Slf4j import
            new_lines = [
                l for l in new_lines
                if not re.match(r'^\s*import\s+lombok\.extern\.slf4j\.Slf4j\s*;\s*$', l)
            ]

            # Check if Logger import already exists
            has_logger_import = any("import org.slf4j.Logger;" in l for l in new_lines)
            has_factory_import = any("import org.slf4j.LoggerFactory;" in l for l in new_lines)

            # Find last import line to insert after
            last_import_idx = -1
            for i, line in enumerate(new_lines):
                if re.match(r'^\s*import\s+', line):
                    last_import_idx = i

            inserts = []
            if not has_logger_import:
                inserts.append("import org.slf4j.Logger;")
            if not has_factory_import:
                inserts.append("import org.slf4j.LoggerFactory;")

            if inserts and last_import_idx >= 0:
                for j, imp in enumerate(inserts):
                    new_lines.insert(last_import_idx + 1 + j, imp)

            # Check if log field already declared
            has_log_field = any(
                re.search(r'\bLogger\s+log\s*=', l) for l in new_lines
            )

            if not has_log_field:
                # Insert after class opening brace
                for i, line in enumerate(new_lines):
                    if '{' in line and ('class ' in line or 'abstract class ' in line):
                        new_lines.insert(
                            i + 1,
                            f"    private static final Logger log = LoggerFactory.getLogger({class_name}.class);"
                        )
                        break

            safe_write_text(file_path, '\n'.join(new_lines))
            logger.info(
                "Replaced @Slf4j with explicit Logger field in %s", file_path.name
            )
            return HealingAction(
                action_type="replace_slf4j_annotation",
                file_path=str(file_path),
                line_number=0,
                description=f"Replaced @Slf4j with explicit Logger field in {file_path.name}",
                success=True,
            )
        except Exception as e:
            logger.warning("Failed to heal missing log field in %s: %s", file_path.name, e)
            return None

    def _heal_missing_class_field(
        self, file_path: Path, var_name: str, lines: List[str]
    ) -> Optional[HealingAction]:
        """Insert a missing class field declaration for a this.field reference."""
        java_type = self._infer_variable_type_from_context(
            file_path, var_name, 0  # line_num=0 triggers CICS early-return for resp
        )
        if not java_type:
            logger.warning(
                "Cannot determine type for missing field '%s' — skipping", var_name
            )
            return None

        # Check if field is already declared (avoid duplicates)
        field_decl_re = re.compile(
            rf'^\s*(?:private|protected|public)\s+(?:final\s+)?{re.escape(java_type)}\s+{re.escape(var_name)}\s*[;=]'
        )
        for line in lines:
            if field_decl_re.match(line):
                logger.info("Field '%s' already declared — skipping", var_name)
                return None

        # Find insertion point: after last existing field declaration,
        # or after class opening brace if no fields exist.
        field_pattern = re.compile(
            r'^\s*(?:private|protected|public)\s+(?:final\s+)?[\w<>\[\]]+\s+\w+\s*[;=]'
        )
        last_field_line: Optional[int] = None
        for i, line in enumerate(lines):
            if field_pattern.match(line):
                last_field_line = i

        if last_field_line is not None:
            indent = re.match(r'^(\s*)', lines[last_field_line]).group(1)
            new_field = f"{indent}private final {java_type} {var_name};"
            lines.insert(last_field_line + 1, new_field)
        else:
            # Find class opening brace
            inserted = False
            for i, line in enumerate(lines):
                if '{' in line and ('class ' in line or 'abstract class ' in line):
                    lines.insert(i + 1, f"    private final {java_type} {var_name};")
                    inserted = True
                    break
            if not inserted:
                return None

        safe_write_text(file_path, '\n'.join(lines))
        logger.info(
            "Inserted missing class field 'private final %s %s;' in %s",
            java_type, var_name, file_path.name,
        )
        return HealingAction(
            action_type="add_class_field_declaration",
            file_path=str(file_path),
            line_number=last_field_line + 1 if last_field_line is not None else 0,
            description=f"Added class field: private final {java_type} {var_name}",
            success=True,
        )
    
    def _get_variable_type_from_registry(self, var_name: str) -> Optional[str]:
        """Look up variable type in Enhanced Registry."""
        if not self.enhanced_registry:
            return None
        
        try:
            field_mapping = self.enhanced_registry.get_field_mapping_flexible(var_name)
            if field_mapping:
                return field_mapping.domain_type
            
            cobol_name = re.sub(r'([a-z])([A-Z])', r'\1-\2', var_name).upper()
            field_mapping = self.enhanced_registry.get_field_mapping_flexible(cobol_name)
            if field_mapping:
                return field_mapping.domain_type
                
        except Exception as e:
            logger.debug(f"Registry lookup failed for {var_name}: {e}")
        
        return None
    
    def _get_variable_type_from_blueprint(self, var_name: str) -> Optional[str]:
        """Look up variable type from blueprint entity field catalog."""
        if not self.blueprint:
            return None

        for entity in self.blueprint.get("entities", []):
            entity_name = entity.get("name", "")
            camel = entity_name[0].lower() + entity_name[1:] if entity_name else ""
            if var_name == camel or var_name == entity_name:
                return entity_name

        for entity in self.blueprint.get("entities", []):
            for field in entity.get("fields", []):
                if field.get("name") == var_name:
                    return field.get("type", "String")

        for service in self.blueprint.get("services", []):
            for method in service.get("methods", []):
                for param in method.get("parameters", []):
                    if param.get("name") == var_name:
                        return param.get("type", "Object")

        return None

    def _get_method_signature_from_blueprint(self, method_name: str) -> Optional[Dict[str, Any]]:
        """Look up a method signature from the blueprint."""
        if not self.blueprint:
            return None

        for service in self.blueprint.get("services", []):
            for method in service.get("methods", []):
                if method.get("name") == method_name:
                    params = []
                    for p in method.get("parameters", []):
                        params.append((p.get("type", "Object"), p.get("name", "arg")))
                    return {
                        "name": method_name,
                        "params": params,
                        "return_type": method.get("return_type", "void"),
                        "service": service.get("name", ""),
                    }
        return None

    def _infer_variable_type_from_context(self, file_path: Path, var_name: str, line_num: int) -> Optional[str]:
        """Infer variable type from how it's used in the code."""
        # ── Known CICS response code variables -- always int ──
        # Generated by CicsCodeGenerator as switch() discriminators;
        # never appear in COBOL IR and are always numeric.
        _CICS_RESP_VARS = {'resp', 'resp2', 'eibresp', 'eibresp2'}
        if var_name.lower() in _CICS_RESP_VARS:
            return 'int'

        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.splitlines()
            
            start = max(0, line_num - 5)
            end = min(len(lines), line_num + 5)
            context = "\n".join(lines[start:end])
            
            if re.search(rf'\b{var_name}\.findById\b', context):
                return None  # receiver type unknown — defer to LLM phase
            if re.search(rf'\b{var_name}\.save\b', context):
                return None  # receiver type unknown — defer to LLM phase
            if re.search(rf'findById\s*\(\s*{var_name}\s*\)', context):
                return "String"
            if re.search(rf'{var_name}\s*\.\s*(?:add|subtract|multiply|divide)', context):
                return "BigDecimal"
            if re.search(rf'{var_name}\s*\.\s*(?:length|substring|trim|equals)', context):
                return "String"
            
            assign_match = re.search(rf'{var_name}\s*=\s*(\w+)\.(\w+)\(', context)
            if assign_match:
                method_name = assign_match.group(2)
                if 'findById' in method_name:
                    return None  # receiver type unknown — defer to LLM field discovery
                if 'get' in method_name:
                    return None  # receiver type unknown — defer to LLM field discovery
            
        except Exception as e:
            logger.debug(f"Context inference failed for {var_name}: {e}")
        
        return None
    
    def _add_variable_declaration(self, file_path: Path, var_name: str, var_type: str, error_line: int) -> bool:
        """Add a variable declaration to the file."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            
            method_start = self._find_method_start(lines, error_line)
            
            if method_start is None:
                logger.warning(f"Could not find method containing line {error_line}")
                return False
            
            insert_line = method_start
            for i in range(method_start, min(method_start + 5, len(lines))):
                if '{' in lines[i]:
                    insert_line = i + 1
                    break
            
            indent = "        "
            declaration = f"{indent}{var_type} {var_name} = null;"
            
            for line in lines[method_start:error_line]:
                if f"{var_type} {var_name}" in line or f"var {var_name}" in line:
                    logger.info(f"Variable {var_name} already declared")
                    return False
            
            lines.insert(insert_line, declaration)
            safe_write_text(file_path, "\n".join(lines))
            
            logger.info(f"Added declaration '{var_type} {var_name}' at line {insert_line + 1}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to add variable declaration: {e}")
            return False

    def _heal_uninitialized_variable(self, error: Dict[str, Any], file_path: Path) -> Optional[HealingAction]:
        """Heals 'variable X might not have been initialized' errors.

        Two-branch strategy:
        1. If the child class redeclares a field that the parent already owns,
           **remove** the child's redundant declaration (and its getter).
           Adding ``= 0`` would silence the compiler but leave a shadowing
           field that hides the parent's value — the root cause of the
           ``resp``/``resp2`` bugs in the CICS exception hierarchy.
        2. If no parent owns the field, add a default initializer at the
           declaration site (``= 0``, ``= ""``, ``= null``).
        """
        message = error["message"]
        line_num = error["line"]

        match = re.search(r"variable\s+(\w+)", message)
        if not match:
            return None

        var_name = match.group(1)
        logger.info(f"Gate D: Healing uninitialized variable '{var_name}' at line {line_num}")

        try:
            source = file_path.read_text(encoding="utf-8")
            lines = source.splitlines()
        except Exception as e:
            logger.error(f"Cannot read file for uninitialized variable healing: {e}")
            return None

        # Locate the declaration line for var_name.
        # NOTE: The access modifier group is optional — this matches private,
        # protected, public, AND package-private (no modifier) fields.
        # In practice, generated Spring services use private fields almost
        # exclusively, but package-private is handled for completeness.
        decl_pattern = re.compile(
            r'^(\s*)'
            r'(?:private\s+|protected\s+|public\s+)?'
            r'(?:final\s+)?'
            r'([\w<>\[\]\.]+)\s+'
            r'(' + re.escape(var_name) + r')'
            r'\s*(?:=[^;]*)?\s*;'
        )

        decl_idx = None
        var_type = None
        for idx, line in enumerate(lines):
            m = decl_pattern.match(line)
            if m:
                decl_idx = idx
                var_type = m.group(2)
                break

        if decl_idx is None:
            logger.warning(f"Could not find declaration for uninitialized variable '{var_name}'")
            return None

        # ── Branch 1: Check if a parent class already owns this field ──
        # Parse "extends ParentClass" from the source
        extends_match = re.search(r'class\s+\w+\s+extends\s+(\w+)', source)
        if extends_match:
            parent_class_name = extends_match.group(1)
            parent_owns_field = self._parent_declares_field(
                file_path, parent_class_name, var_name
            )
            if parent_owns_field:
                # Remove the redundant child declaration line
                removed_lines = [decl_idx]
                # Also remove the getter for this field if present
                getter_name = f"get{var_name[0].upper()}{var_name[1:]}"
                getter_pattern = re.compile(
                    r'^\s*public\s+\w+\s+' + re.escape(getter_name) + r'\s*\('
                )
                i = decl_idx + 1
                while i < len(lines):
                    if getter_pattern.match(lines[i]):
                        # Remove getter method (opening line through closing brace)
                        brace_depth = 0
                        for j in range(i, len(lines)):
                            brace_depth += lines[j].count('{') - lines[j].count('}')
                            removed_lines.append(j)
                            if brace_depth == 0 and j > i:
                                break
                        break
                    i += 1

                # Remove lines in reverse order to preserve indices
                for ri in sorted(removed_lines, reverse=True):
                    if ri < len(lines):
                        lines.pop(ri)

                safe_write_text(file_path, "\n".join(lines))
                logger.info(
                    f"Gate D: Removed redundant child field '{var_name}' "
                    f"(already declared in parent {parent_class_name})"
                )
                return HealingAction(
                    action_type="remove_duplicate_parent_field",
                    file_path=str(file_path),
                    line_number=decl_idx + 1,
                    description=(
                        f"Removed redundant field '{var_name}' from child class "
                        f"(already owned by parent {parent_class_name})"
                    ),
                    success=True,
                )

        # ── Branch 2: No parent owns the field ──
        decl_line = lines[decl_idx]

        if re.search(r'\bfinal\b', decl_line):
            # If the final field already has an initializer, it shouldn't be
            # triggering "might not have been initialized" — skip.
            if '=' in decl_line.split(var_name, 1)[-1]:
                logger.info(
                    f"Gate D: Final variable '{var_name}' already has an initializer — skipping"
                )
                return None
            # final field without initializer = designed for constructor assignment.
            # Adding "= default" would break the constructor. Remove 'final' instead.
            new_line = re.sub(r'\bfinal\s+', '', decl_line, count=1)
            lines[decl_idx] = new_line
            safe_write_text(file_path, "\n".join(lines))
            logger.info(
                f"Gate D: Removed 'final' from uninitialized field '{var_name}' "
                f"at line {decl_idx + 1} — constructor will initialize it"
            )
            return HealingAction(
                action_type="remove_final_for_constructor",
                file_path=str(file_path),
                line_number=decl_idx + 1,
                description=f"Removed 'final' from '{var_name}' — constructor will initialize it",
                success=True,
            )

        # Non-final field — add default initializer
        # If the declaration already has an initializer, skip (it's already initialized)
        if '=' in decl_line.split(var_name, 1)[-1]:
            logger.info(
                f"Gate D: Variable '{var_name}' already has an initializer — skipping"
            )
            return None
        default_val = self._get_java_default_for_type(var_type)
        new_line = decl_line.rstrip().rstrip(';') + f" = {default_val};"
        lines[decl_idx] = new_line
        safe_write_text(file_path, "\n".join(lines))
        return HealingAction(
            action_type="initialize_variable",
            file_path=str(file_path),
            line_number=decl_idx + 1,
            description=f"Initialized '{var_name}' with default value: {default_val}",
            success=True,
        )

    def _heal_final_variable_assignment(self, error: Dict[str, Any], file_path: Path) -> Optional[HealingAction]:
        """Heals 'cannot assign a value to final variable X' errors.

        This typically happens when _heal_uninitialized_variable adds a default
        initializer (``= ""``) to a ``final`` field that is also assigned in a
        constructor.  The fix is to remove the ``final`` keyword from the field
        declaration so the constructor assignment is legal.
        """
        message = error["message"]
        match = re.search(r"variable\s+(\w+)", message)
        if not match:
            return None

        var_name = match.group(1)
        logger.info(f"Gate D: Healing final variable assignment for '{var_name}'")

        try:
            source = file_path.read_text(encoding="utf-8")
            lines = source.splitlines()
        except Exception as e:
            logger.error(f"Cannot read file for final variable healing: {e}")
            return None

        # Find the declaration line with 'final' keyword
        decl_pattern = re.compile(
            r'^(\s*)'
            r'((?:private|protected|public)\s+)?'
            r'(final\s+)'
            r'([\w<>\[\]\.]+\s+' + re.escape(var_name) + r')'
        )

        for idx, line in enumerate(lines):
            m = decl_pattern.match(line)
            if m:
                # Remove the 'final ' keyword
                lines[idx] = line[:m.start(3)] + line[m.end(3):]
                safe_write_text(file_path, "\n".join(lines))
                logger.info(f"Gate D: Removed 'final' from field '{var_name}' at line {idx + 1}")
                return HealingAction(
                    action_type="remove_final_keyword",
                    file_path=str(file_path),
                    line_number=idx + 1,
                    description=f"Removed 'final' from field '{var_name}' to allow constructor assignment",
                    success=True,
                )

        logger.warning(f"Could not find 'final' declaration for variable '{var_name}'")
        return None

    def _parent_declares_field(self, child_file: Path, parent_class_name: str, field_name: str) -> bool:
        """Check whether a parent class declares the given field.

        Walks up the ``extends`` chain (max depth 5) looking for a
        ``private/protected/public ... <field_name>;`` declaration.
        Uses ``_find_class_file_in_project`` to locate parent source files
        within the same project tree.
        """
        project_path = child_file
        # Walk up to find the project root (directory containing pom.xml).
        # Prefer pom.xml over bare src/ to correctly identify multi-module roots.
        for _ in range(10):
            project_path = project_path.parent
            if (project_path / "pom.xml").exists():
                break
        # If no pom.xml found, fall back to directory containing src/
        if not (project_path / "pom.xml").exists():
            project_path = child_file
            for _ in range(10):
                project_path = project_path.parent
                if (project_path / "src").exists():
                    break

        current_parent = parent_class_name
        field_re = re.compile(
            r'^\s*(?:private|protected|public)\s+(?:final\s+)?[\w<>\[\]\.]+\s+'
            + re.escape(field_name) + r'\s*[;=]'
        )

        for _ in range(5):  # max inheritance depth
            parent_file = self._find_class_file_in_project(project_path, current_parent)
            if not parent_file:
                return False
            try:
                parent_source = parent_file.read_text(encoding="utf-8")
            except OSError:
                return False

            for line in parent_source.splitlines():
                if field_re.match(line):
                    return True

            # Check grandparent
            extends_match = re.search(r'class\s+\w+\s+extends\s+(\w+)', parent_source)
            if not extends_match:
                return False
            current_parent = extends_match.group(1)

        return False

    def _heal_throwable_to_string_mismatch(self, file_path: Path, line_num: int) -> Optional[HealingAction]:
        """Heals 'Throwable cannot be converted to String' in super() calls.

        When a child exception class passes a Throwable argument to a parent
        constructor that expects String, wrap the argument with ``.getMessage()``.
        For example::

            super(message, cause);  // parent expects (String, String)
            ->  super(message, cause.getMessage());
        """
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            original_line = lines[line_num - 1]

            # Match super(...) calls and replace Throwable args with .getMessage()
            # Pattern: a variable name that is a Throwable being passed where String is expected
            # We look for super(..., <var>) or super(<var>, ...) patterns
            super_match = re.search(r'super\s*\((.+)\)', original_line)
            if not super_match:
                return None

            args_str = super_match.group(1)
            args = [a.strip() for a in args_str.split(',')]

            modified = False
            new_args = []
            for arg in args:
                # If arg is a simple identifier (likely a Throwable variable) and
                # doesn't already have .getMessage(), wrap it.
                # We check the error context: the compiler told us Throwable->String
                # so at least one arg needs .getMessage()
                if (re.match(r'^[a-zA-Z_]\w*$', arg)
                        and arg not in ('null', 'this', 'super')
                        and not arg.endswith('.getMessage()')
                        and arg != 'message' and arg != 'msg'):
                    # This is likely the Throwable argument — wrap it
                    new_args.append(f"{arg}.getMessage()")
                    modified = True
                else:
                    new_args.append(arg)

            if modified:
                new_args_str = ", ".join(new_args)
                new_line = original_line[:super_match.start()] + f"super({new_args_str})" + original_line[super_match.end():]
                lines[line_num - 1] = new_line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_throwable_to_string",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Wrapped Throwable argument with .getMessage() in super() call",
                    success=True,
                )
        except Exception as e:
            logger.error(f"Failed Throwable->String healing at line {line_num}: {e}")
        return None

    def _heal_optional_unwrap(self, error: Dict[str, Any], file_path: Path, line_num: int) -> Optional[HealingAction]:
        """Heal 'Optional<X> cannot be converted to X' by appending .orElse(null).

        When the LLM returns an Optional<T> where a plain T is expected,
        unwrap it with ``.orElse(null)`` which is null-safe and always compiles.
        """
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            original_line = lines[line_num - 1]
            line = original_line

            # Guard: if the line already has .orElse(, don't double-wrap
            if '.orElse(' in original_line:
                return None

            # Pattern 1: assignment — Type x = optionalExpr;
            # Append .orElse(null) before the semicolon
            line = re.sub(
                r'(=\s*)(\w[\w.]*\(.*?\))\s*;',
                r'\1\2.orElse(null);',
                line
            )

            # Pattern 2: return statement — return optionalExpr;
            if line == original_line:
                line = re.sub(
                    r'(return\s+)(\w[\w.]*\(.*?\))\s*;',
                    r'\1\2.orElse(null);',
                    line
                )

            # Pattern 3: method argument — method(optionalExpr)
            # This is harder to target precisely; skip for now and let the
            # simpler patterns handle the common cases.

            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_optional_unwrap",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Unwrapped Optional with .orElse(null)",
                    success=True,
                )
        except Exception as e:
            logger.error(f"Failed Optional unwrap healing at line {line_num}: {e}")
        return None

    def _heal_long_to_integer(self, file_path: Path, line_num: int) -> Optional[HealingAction]:
        """Heal 'Long cannot be converted to Integer' by appending .intValue().

        When a Long expression is assigned to or passed as an Integer,
        insert ``.intValue()`` to perform the narrowing conversion safely.
        """
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            original_line = lines[line_num - 1]
            line = original_line

            # Pattern 1: Integer x = longExpr;
            line = re.sub(
                r'(\bInteger\s+\w+\s*=\s*)([^;]+);',
                r'\1(\2 == null ? null : \2.intValue());',
                line
            )

            # Pattern 2: method arg — someMethod(longExpr) where Integer expected
            # Wrap simple variable references with .intValue()
            if line == original_line:
                line = re.sub(
                    r'(\.\w+\()\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*\(\))?)\s*(\)\s*;)',
                    r'\1\2 == null ? null : \2.intValue()\3',
                    line
                )

            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_long_to_integer",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Converted Long to Integer with .intValue()",
                    success=True,
                )
        except Exception as e:
            logger.error(f"Failed Long->Integer healing at line {line_num}: {e}")
        return None

    def _heal_primitive_long_to_integer(self, file_path: Path, line_num: int) -> Optional[HealingAction]:
        """Heal primitive long -> Integer mismatches by narrowing and boxing."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            original_line = lines[line_num - 1]
            line = original_line

            if "Integer.valueOf((int)" in line:
                return None

            # Pattern 1: Integer x = longExpr;
            line = re.sub(
                r'(\bInteger\s+\w+\s*=\s*)([^;]+);',
                r'\1Integer.valueOf((int) (\2));',
                line,
            )

            # Pattern 2: setter / single-arg method call where Integer is expected.
            if line == original_line:
                line = re.sub(
                    r'((?:\w+\.)*set\w+\()\s*([^;]+?)\s*(\)\s*;)',
                    r'\1Integer.valueOf((int) (\2))\3',
                    line,
                    count=1,
                )

            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_primitive_long_to_integer",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Converted primitive long expression to Integer-compatible form",
                    success=True,
                )
        except Exception as e:
            logger.error(f"Failed primitive long->Integer healing at line {line_num}: {e}")
        return None

    @staticmethod
    def _is_long_to_integer_mismatch(message: str) -> bool:
        return bool(
            re.search(
                r'(?:\blong\b|\bLong\b|java\.lang\.Long)\s+cannot\s+be\s+converted\s+to\s+(?:java\.lang\.)?Integer\b',
                message,
                re.IGNORECASE,
            )
        )

    def _find_method_start(self, lines: List[str], target_line: int) -> Optional[int]:
        """Find the start of the method containing the target line."""
        method_pattern = r'^\s*(public|private|protected)\s+\w+\s+\w+\s*\('
        
        for i in range(target_line - 1, -1, -1):
            if re.match(method_pattern, lines[i]):
                return i
        
        return None

    # =========================================================================
    # HEALER: Structural (Missing Package) — with multi-module Maven awareness
    # =========================================================================
    
    def _heal_missing_package(self, error: Dict[str, Any], file_path: Path, 
                              project_path: Path) -> HealingAction:
        """Heals 'package does not exist' errors.
        
        Strategy:
        1. Parse the missing package name.
        2. Detect the module from the error's file path (multi-module Maven).
        3. Generate the directory structure and a stub class in the correct module.
        """
        message = error["message"]
        match = re.search(r"package\s+([\w\.]+)\s+does not exist", message)
        if not match:
            return None
        
        missing_pkg = match.group(1)
        logger.info(f"Healing missing package: {missing_pkg}")
        
        # Detect module from the file path (e.g., shared-module, util-module, main-module)
        module_name = self._detect_module_from_path(file_path, project_path)
        
        if module_name:
            src_root = project_path / module_name / "src" / "main" / "java"
            logger.info(f"Healing in module: {module_name}")
        else:
            src_root = project_path / "src" / "main" / "java"
        
        pkg_path = src_root / missing_pkg.replace(".", "/")
        
        try:
            safe_mkdir(pkg_path)
            
            missing_class = self._guess_missing_class_from_imports(file_path, missing_pkg)
            
            stub_success = True
            if missing_class:
                self._create_stub_class(pkg_path, missing_pkg, missing_class)
                # Verify the stub was actually written
                expected_file = pkg_path / f"{missing_class}.java"
                if expected_file.exists():
                    desc = f"Created package {missing_pkg} and stub class {missing_class}"
                else:
                    desc = f"Created directory for package {missing_pkg} (stub class {missing_class} was not written)"
                    stub_success = False
            else:
                desc = f"Created directory for package {missing_pkg}"
            
            return HealingAction(
                action_type="create_package",
                file_path=str(pkg_path),
                line_number=0,
                description=desc,
                success=stub_success
            )
        except Exception as e:
            logger.error(f"Failed to create package {missing_pkg}: {e}")
            return None
    
    def _detect_module_from_path(self, file_path: Path, project_path: Path) -> Optional[str]:
        """Detect the Maven module name from a file path.
        
        Multi-module Maven projects have structure like:
          project/
            shared-module/src/main/java/...
            util-module/src/main/java/...
            main-module/src/main/java/...
        """
        try:
            rel_path = file_path.relative_to(project_path)
            parts = rel_path.parts
            
            module_patterns = ['-module', '_module']
            
            for i, part in enumerate(parts):
                for pattern in module_patterns:
                    if pattern in part:
                        return part
                
                if part in ('shared-module', 'util-module', 'main-module', 'core-module',
                           'shared', 'util', 'main', 'core', 'common', 'api'):
                    potential_module = project_path / part
                    if (potential_module / "src" / "main" / "java").exists():
                        return part
            
            path_str = str(rel_path)
            if "src/main/java" in path_str or "src\\main\\java" in path_str:
                for i, part in enumerate(parts):
                    if part == "src" and i > 0:
                        candidate = parts[i - 1]
                        if candidate not in ('java', 'main', 'src', 'resources', 'test'):
                            return candidate
            
            return None
        except (ValueError, IndexError):
            return None
    
    def _guess_missing_class_from_imports(self, file_path: Path, 
                                         package_name: str) -> Optional[str]:
        """Scans the failing file to see what class it was trying to import from the missing package."""
        try:
            content = file_path.read_text(encoding="utf-8")
            pattern = rf"import\s+{re.escape(package_name)}\.(\w+);"
            match = re.search(pattern, content)
            if match:
                return match.group(1)
        except (OSError, UnicodeDecodeError):
            pass
        return None

    # JDK / framework class names that must NEVER be stubbed.
    _STUB_BLOCKLIST = {
        "String", "Integer", "Long", "Double", "Float", "Boolean", "Byte",
        "Short", "Character", "Object", "Number", "Math", "System",
        "Exception", "RuntimeException", "Throwable", "Error",
        "StringBuilder", "StringBuffer", "Class", "Enum", "Void",
        "BigDecimal", "BigInteger", "RoundingMode", "MathContext",
        "List", "ArrayList", "Map", "HashMap", "Set", "HashSet",
        "Optional", "Collections", "Arrays", "Date", "Objects",
        "LinkedList", "TreeMap", "TreeSet", "Queue", "Deque", "Stack",
        "Iterator", "Collection", "Properties", "LinkedHashMap",
        "File", "Path", "InputStream", "OutputStream",
        "LocalDate", "LocalDateTime", "LocalTime", "DateTimeFormatter",
        "Instant", "Duration", "ZonedDateTime",
        "Logger", "LoggerFactory", "Repository", "Service", "Component",
        "Entity", "Table", "Id", "Column", "Autowired", "Transactional",
        "JpaRepository", "CrudRepository", "ResponseEntity", "HttpStatus",
    }

    @staticmethod
    def _maven_module_from_stub_dir(dir_path: Path) -> Optional[str]:
        """Return the Maven module directory name (e.g. DATECALC-module) for a stub path."""
        for part in dir_path.parts:
            if part.endswith("-module"):
                return part
        return None

    def _create_stub_class(self, dir_path: Path, package_name: str, class_name: str):
        """Generates a minimal valid Java class with guardrails."""
        if class_name in self._STUB_BLOCKLIST:
            logger.warning(f"[GATE D STUB GUARD] Refusing to stub JDK/framework class: {class_name}")
            return

        # ProgramContext DTOs are generated in shared-module (Lombok @Data). A stub in a
        # program module shadows the dependency on the compile classpath and breaks every
        # ctx.getX() / ctx.setX() call (see DATECALC-module vs shared-module).
        if class_name.endswith("ProgramContext"):
            logger.warning(
                "[GATE D STUB GUARD] Refusing to stub ProgramContext %s — "
                "must come from shared-module, not a local placeholder",
                class_name,
            )
            return

        pkg_norm = f".{(package_name or '').strip()}."
        target_mod = self._maven_module_from_stub_dir(dir_path)
        if target_mod and target_mod != "shared-module" and ".shared." in pkg_norm:
            logger.warning(
                "[GATE D STUB GUARD] Refusing to stub %s.%s under %s — "
                "types under *.shared.* belong in shared-module (avoids shadowing the real JAR)",
                package_name,
                class_name,
                target_mod,
            )
            return

        # Never write stubs under vendor/framework packages — they shadow real JAR types
        # and break compilation (e.g. @SpringBootApplication resolves to a stub class).
        _forbidden_pkg_prefixes = (
            "org.springframework.",
            "jakarta.",
            "javax.annotation.",
            "javax.persistence.",
            "javax.validation.",
            "java.",
            "lombok.",
            "com.sun.",
            "org.slf4j.",
            "org.apache.logging.",
            "org.hibernate.",
            "org.junit.",
            "org.mockito.",
        )
        pkg = (package_name or "").strip()
        if any(pkg.startswith(p) for p in _forbidden_pkg_prefixes):
            logger.warning(
                "[GATE D STUB GUARD] Refusing to stub framework package %s (%s)",
                package_name,
                class_name,
            )
            return

        is_domain_like = (class_name.endswith("Record") or 
                          class_name.endswith("Entity") or
                          class_name.endswith("Model"))
        is_service_pkg = ".service" in package_name

        if is_domain_like and is_service_pkg:
            domain_package = package_name.replace(".service", ".domain")
            dir_str = str(dir_path).replace("\\", "/")
            dir_str = dir_str.replace("/service", "/domain", 1) if "/service" in dir_str else dir_str
            dir_path = Path(dir_str)
            safe_mkdir(dir_path)
            package_name = domain_package
            logger.info(f"[GATE D STUB GUARD] Redirecting {class_name} from .service to .domain")

        file_path = dir_path / f"{class_name}.java"
        if file_path.exists():
            return
        
        if class_name.endswith("Repository"):
            entity_name = class_name.replace("Repository", "")
            domain_package = package_name.replace(".repository", ".domain")
            
            content = f"""package {package_name};

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import {domain_package}.{entity_name};

/**
 * Auto-generated JPA Repository by Gate D Healing.
 * Provides CRUD operations for {entity_name} entity.
 */
@Repository
public interface {class_name} extends JpaRepository<{entity_name}, String> {{
    // Standard JPA methods: findById(), save(), deleteById(), findAll()
}}
"""
            safe_write_text(file_path, content)
            logger.info(f"[GATE D] Generated JPA Repository: {class_name}")
        else:
            content = f"""package {package_name};

/**
 * Auto-generated stub by Gate D Healing.
 * Prevents 'package does not exist' compilation errors.
 *
 * WARNING: This is a placeholder.  All methods throw
 * UnsupportedOperationException until real logic is provided.
 */
public class {class_name} {{
    public {class_name}() {{
        // Stub constructor — safe to call
    }}

    @Override
    public String toString() {{
        return "[STUB] {class_name} — not yet implemented";
    }}
}}
"""
            safe_write_text(file_path, content)
            logger.warning(
                f"[GATE D] Generated STUB class: {class_name} — "
                "runtime calls will fail until real implementation is provided"
            )

    # =========================================================================
    # HEALER: Structural (Missing Import) — data-driven project scan
    # =========================================================================
    
    def _heal_missing_import(self, error: Dict[str, Any], file_path: Path) -> HealingAction:
        """Heals 'cannot find symbol: class X' by scanning the project for the class.

        Enhanced with dependency-aware resolution (Req 1.1–1.5, 2.1–2.3, 2.6):
        1. Try DependencyResolver map-based resolution first.
        2. If resolver unavailable or resolution returns None, fall back to
           existing ``_discover_import_for_class`` file-system scan.
        """
        message = error["message"]
        match = re.search(r"class\s+(\w+)", message)
        if not match:
            return None

        class_name = match.group(1)
        import_fqn = None

        # --- Dependency-aware resolution path ---
        resolver = self._get_resolver()
        if resolver is not None:
            failing_module = resolver.get_module_for_file(file_path)
            if failing_module is not None:
                resolution = resolver.resolve_import(class_name, failing_module, file_path)
                if resolution is not None and resolution.fqn is not None:
                    source_module = resolution.source_module
                    # Ensure POM dependency exists before injecting import
                    pom_ok = resolver.ensure_pom_dependency(failing_module, source_module)
                    if pom_ok:
                        import_fqn = resolution.fqn
                        logger.debug(
                            "Gate D: map-based resolution for class '%s' → %s "
                            "(resolution_path=%s, source_module=%s, failing_module=%s)",
                            class_name,
                            import_fqn,
                            resolution.resolution_path,
                            source_module,
                            failing_module,
                        )
                    else:
                        logger.warning(
                            "Gate D: skipping import injection for class '%s' — "
                            "failed to ensure POM dependency from module '%s' to module '%s'",
                            class_name,
                            failing_module,
                            source_module,
                        )
                        return None

        # --- Fallback: existing file-system scan ---
        if import_fqn is None:
            if resolver is None:
                fallback_reason = "resolver unavailable"
            else:
                fallback_reason = "map-based resolution returned no candidates"
            logger.debug(
                "Gate D: fallback scan for class '%s' — %s",
                class_name,
                fallback_reason,
            )
            import_fqn = self._discover_import_for_class(class_name, file_path)

        # --- Inject import if resolved ---
        if import_fqn:
            import_stmt = f"import {import_fqn};"
            if self._inject_import(file_path, import_stmt):
                return HealingAction(
                    action_type="add_import",
                    file_path=str(file_path),
                    line_number=1,
                    description=f"Added missing import for {class_name} ({import_fqn})",
                    success=True
                )

        # --- Last resort: generate missing ProgramContext DTO on-the-fly ---
        # When a *ProgramContext class is referenced but doesn't exist anywhere
        # in the project, generate it in shared-module using the same template
        # that Phase 3 / Phase A uses.  This handles edge cases where Phase A
        # ran without this program in scope, or the DTO was accidentally deleted.
        if class_name.endswith("ProgramContext") and import_fqn is None:
            generated = self._generate_missing_program_context(class_name, file_path)
            if generated:
                return generated

        return None

    def _generate_missing_program_context(
        self, class_name: str, failing_file: Path
    ) -> Optional[HealingAction]:
        """Generate a missing ProgramContext DTO in shared-module and inject the import.

        Derives the program name from the class name (e.g. ``BankcicsProgramContext``
        → ``BANKCICS``), locates the IR data on disk, and uses the same
        ``ContextGenerator`` + Jinja2 template that Phase 3 / Phase A uses.

        This is a last-resort fallback for Gate D healing when the DTO was never
        generated (Phase A missed the program, or the file was deleted).
        """
        # Derive program name: strip "ProgramContext" suffix, convert PascalCase to upper
        program_pascal = class_name[: -len("ProgramContext")]
        if not program_pascal:
            return None

        # Find project root (Maven reactor root with parent pom.xml)
        project_root = self._find_project_root(failing_file)
        if project_root is None:
            logger.warning(
                "[GATE D ProgramContext Gen] Cannot locate project root from %s",
                failing_file,
            )
            return None

        # Determine the DTO package from the error's import or from config convention
        dto_package = self._infer_dto_package(failing_file, class_name)
        if not dto_package:
            dto_package = "com.company.cobolconversion.shared.dto"

        package_path = dto_package.replace(".", "/")
        target_dir = project_root / "shared-module" / "src" / "main" / "java" / package_path
        target_file = target_dir / f"{class_name}.java"

        if target_file.exists():
            # File exists but import was missing — just inject the import
            import_stmt = f"import {dto_package}.{class_name};"
            if self._inject_import(failing_file, import_stmt):
                return HealingAction(
                    action_type="add_import",
                    file_path=str(failing_file),
                    line_number=1,
                    description=f"Added missing import for existing {class_name}",
                    success=True,
                )
            return None

        # Try to locate IR data for this program to generate a proper ProgramContext
        ir_data = self._locate_ir_for_program(project_root, program_pascal)

        try:
            if ir_data is not None:
                # Full generation using ContextGenerator (same as Phase 3)
                from generators.context_generator import ContextGenerator
                from core.template_renderer import TemplateRenderer

                templates_dir = Path(__file__).parent.parent / "templates"
                renderer = TemplateRenderer(str(templates_dir))
                # Build a minimal config dict for ContextGenerator
                gen_config = {"generation": {"use_lombok": True}}
                ctx_gen = ContextGenerator(renderer, gen_config)
                context_code = ctx_gen.generate_program_context(
                    ir_data, program_pascal, dto_package
                )
            else:
                # No IR available — generate a minimal Lombok @Data DTO so the
                # project compiles.  Fields can be added later by the healing
                # module's _heal_program_context_missing_field path.
                logger.warning(
                    "[GATE D ProgramContext Gen] No IR found for %s — "
                    "generating minimal ProgramContext stub",
                    program_pascal,
                )
                context_code = (
                    f"package {dto_package};\n\n"
                    f"import lombok.Data;\n\n"
                    f"/**\n"
                    f" * Program context DTO for {program_pascal}.\n"
                    f" * Auto-generated by Gate D healing (IR not available at generation time).\n"
                    f" */\n"
                    f"@Data\n"
                    f"public class {class_name} {{\n"
                    f"    // Fields will be populated by compilation healing as needed.\n"
                    f"}}\n"
                )

            # Write the file
            safe_mkdir(target_dir)
            safe_write_text(target_file, context_code)
            logger.info(
                "[GATE D ProgramContext Gen] Generated %s in shared-module for %s",
                class_name,
                program_pascal,
            )

            # Inject the import into the failing file
            import_stmt = f"import {dto_package}.{class_name};"
            self._inject_import(failing_file, import_stmt)

            return HealingAction(
                action_type="generate_program_context",
                file_path=str(target_file),
                line_number=0,
                description=(
                    f"Generated missing {class_name} in shared-module and "
                    f"added import in {failing_file.name}"
                ),
                success=True,
            )
        except Exception as e:
            logger.error(
                "[GATE D ProgramContext Gen] Failed to generate %s: %s",
                class_name,
                e,
                exc_info=True,
            )
            return None

    @staticmethod
    def _find_project_root(starting_file: Path) -> Optional[Path]:
        """Walk up from *starting_file* to find the Maven reactor root (parent pom.xml)."""
        current = starting_file.parent
        for _ in range(20):
            if (current / "pom.xml").exists():
                # Check if this is the reactor root (has shared-module child)
                if (current / "shared-module").exists():
                    return current
                # Might be a module pom — keep walking up
                parent = current.parent
                if parent == current:
                    break
                # But if parent also has pom.xml and shared-module, prefer that
                if (parent / "pom.xml").exists() and (parent / "shared-module").exists():
                    return parent
                # Otherwise this is the best we have
                return current
            parent = current.parent
            if parent == current:
                break
            current = parent
        return None

    @staticmethod
    def _infer_dto_package(failing_file: Path, class_name: str) -> Optional[str]:
        """Infer the DTO package from the import statement in the failing file."""
        try:
            content = failing_file.read_text(encoding="utf-8")
            # Look for an import of this class to extract the package
            pattern = rf"import\s+([\w.]+)\.{re.escape(class_name)}\s*;"
            m = re.search(pattern, content)
            if m:
                return m.group(1)
        except Exception:
            pass
        return None

    @staticmethod
    def _locate_ir_for_program(
        project_root: Path, program_pascal: str
    ) -> Optional[Dict[str, Any]]:
        """Try to find IR.json for a program by searching common artifact locations."""
        import json

        # The program name in IR files is typically uppercase
        program_upper = program_pascal.upper()
        # Also try the pascal-case form and lowercase
        candidates = [program_upper, program_pascal, program_pascal.lower()]

        # Search patterns relative to project root and common artifact locations
        # 1. Check if there's an artifacts dir alongside the output
        parent = project_root.parent
        for artifacts_name in ["artifacts", "analysis", "unified"]:
            artifacts_dir = parent / artifacts_name
            if not artifacts_dir.exists():
                continue
            for name in candidates:
                for ir_path in [
                    artifacts_dir / name / "IR.json",
                    artifacts_dir / name / "ir.json",
                    artifacts_dir / "analysis" / name / "IR.json",
                    artifacts_dir / "unified" / name / "IR.json",
                ]:
                    if ir_path.exists():
                        try:
                            return json.loads(ir_path.read_text(encoding="utf-8"))
                        except Exception:
                            continue

        # 2. Walk up further looking for a standard analysis output structure
        for depth_dir in [parent, parent.parent]:
            for name in candidates:
                for sub in ["", "analysis", "unified"]:
                    base = depth_dir / sub if sub else depth_dir
                    ir_path = base / name / "IR.json"
                    if ir_path.exists():
                        try:
                            return json.loads(ir_path.read_text(encoding="utf-8"))
                        except Exception:
                            continue
        return None

    _JDK_IMPORT_MAP: Dict[str, str] = {
        "String": "java.lang.String",
        "Integer": "java.lang.Integer",
        "Long": "java.lang.Long",
        "Double": "java.lang.Double",
        "Float": "java.lang.Float",
        "Boolean": "java.lang.Boolean",
        "Object": "java.lang.Object",
        "Exception": "java.lang.Exception",
        "RuntimeException": "java.lang.RuntimeException",
        "StringBuilder": "java.lang.StringBuilder",
        "Math": "java.lang.Math",
        "BigDecimal": "java.math.BigDecimal",
        "BigInteger": "java.math.BigInteger",
        "RoundingMode": "java.math.RoundingMode",
        "MathContext": "java.math.MathContext",
        "List": "java.util.List",
        "ArrayList": "java.util.ArrayList",
        "Map": "java.util.Map",
        "HashMap": "java.util.HashMap",
        "LinkedHashMap": "java.util.LinkedHashMap",
        "Set": "java.util.Set",
        "HashSet": "java.util.HashSet",
        "LinkedHashSet": "java.util.LinkedHashSet",
        "TreeSet": "java.util.TreeSet",
        "TreeMap": "java.util.TreeMap",
        "Collections": "java.util.Collections",
        "Arrays": "java.util.Arrays",
        "Optional": "java.util.Optional",
        "Date": "java.util.Date",
        "Objects": "java.util.Objects",
        "Iterator": "java.util.Iterator",
        "Collection": "java.util.Collection",
        "Queue": "java.util.Queue",
        "Deque": "java.util.Deque",
        "LinkedList": "java.util.LinkedList",
        "Stack": "java.util.Stack",
        "Properties": "java.util.Properties",
        "Collectors": "java.util.stream.Collectors",
        "Stream": "java.util.stream.Stream",
        "LocalDate": "java.time.LocalDate",
        "LocalDateTime": "java.time.LocalDateTime",
        "LocalTime": "java.time.LocalTime",
        "Instant": "java.time.Instant",
        "ZonedDateTime": "java.time.ZonedDateTime",
        "Duration": "java.time.Duration",
        "Period": "java.time.Period",
        "DateTimeFormatter": "java.time.format.DateTimeFormatter",
        "File": "java.io.File",
        "IOException": "java.io.IOException",
        "Serializable": "java.io.Serializable",
        "InputStream": "java.io.InputStream",
        "OutputStream": "java.io.OutputStream",
        "BufferedReader": "java.io.BufferedReader",
        "FileReader": "java.io.FileReader",
        "Path": "java.nio.file.Path",
        "Paths": "java.nio.file.Paths",
        "Files": "java.nio.file.Files",
        "PostConstruct": "javax.annotation.PostConstruct",
        "PreDestroy": "javax.annotation.PreDestroy",
        "Autowired": "org.springframework.beans.factory.annotation.Autowired",
        "Service": "org.springframework.stereotype.Service",
        "Component": "org.springframework.stereotype.Component",
        "Repository": "org.springframework.stereotype.Repository",
        "Controller": "org.springframework.stereotype.Controller",
        "RestController": "org.springframework.web.bind.annotation.RestController",
        "RequestMapping": "org.springframework.web.bind.annotation.RequestMapping",
        "GetMapping": "org.springframework.web.bind.annotation.GetMapping",
        "PostMapping": "org.springframework.web.bind.annotation.PostMapping",
        "PutMapping": "org.springframework.web.bind.annotation.PutMapping",
        "DeleteMapping": "org.springframework.web.bind.annotation.DeleteMapping",
        "PathVariable": "org.springframework.web.bind.annotation.PathVariable",
        "RequestBody": "org.springframework.web.bind.annotation.RequestBody",
        "ResponseEntity": "org.springframework.http.ResponseEntity",
        "HttpStatus": "org.springframework.http.HttpStatus",
        "Value": "org.springframework.beans.factory.annotation.Value",
        "Configuration": "org.springframework.context.annotation.Configuration",
        "Bean": "org.springframework.context.annotation.Bean",
        "ConfigurationProperties": "org.springframework.boot.context.properties.ConfigurationProperties",
        "Transactional": "org.springframework.transaction.annotation.Transactional",
        "DataAccessException": "org.springframework.dao.DataAccessException",
        "DataAccessResourceFailureException": "org.springframework.dao.DataAccessResourceFailureException",
        "DataIntegrityViolationException": "org.springframework.dao.DataIntegrityViolationException",
        "DuplicateKeyException": "org.springframework.dao.DuplicateKeyException",
        "EmptyResultDataAccessException": "org.springframework.dao.EmptyResultDataAccessException",
        "IncorrectResultSizeDataAccessException": "org.springframework.dao.IncorrectResultSizeDataAccessException",
        "JpaRepository": "org.springframework.data.jpa.repository.JpaRepository",
        "CrudRepository": "org.springframework.data.repository.CrudRepository",
        "Query": "org.springframework.data.jpa.repository.Query",
        "Param": "org.springframework.data.repository.query.Param",
        "Entity": "jakarta.persistence.Entity",
        "Table": "jakarta.persistence.Table",
        "Id": "jakarta.persistence.Id",
        "GeneratedValue": "jakarta.persistence.GeneratedValue",
        "GenerationType": "jakarta.persistence.GenerationType",
        "Column": "jakarta.persistence.Column",
        "ManyToOne": "jakarta.persistence.ManyToOne",
        "OneToMany": "jakarta.persistence.OneToMany",
        "ManyToMany": "jakarta.persistence.ManyToMany",
        "JoinColumn": "jakarta.persistence.JoinColumn",
        "Embeddable": "jakarta.persistence.Embeddable",
        "Embedded": "jakarta.persistence.Embedded",
        "Logger": "org.slf4j.Logger",
        "LoggerFactory": "org.slf4j.LoggerFactory",
        "Slf4j": "lombok.extern.slf4j.Slf4j",
        # §1.4 — Extended import map: Spring Web
        "RestTemplate": "org.springframework.web.client.RestTemplate",
        "WebClient": "org.springframework.web.reactive.function.client.WebClient",
        "HttpEntity": "org.springframework.http.HttpEntity",
        "MediaType": "org.springframework.http.MediaType",
        # §1.4 — Spring Data
        "Page": "org.springframework.data.domain.Page",
        "Pageable": "org.springframework.data.domain.Pageable",
        "Sort": "org.springframework.data.domain.Sort",
        "PageRequest": "org.springframework.data.domain.PageRequest",
        # §1.4 — Spring Security
        "SecurityContext": "org.springframework.security.core.context.SecurityContext",
        "Authentication": "org.springframework.security.core.Authentication",
        # §1.4 — Jakarta Validation
        "Valid": "jakarta.validation.Valid",
        "NotNull": "jakarta.validation.constraints.NotNull",
        "NotBlank": "jakarta.validation.constraints.NotBlank",
        "Size": "jakarta.validation.constraints.Size",
        "Min": "jakarta.validation.constraints.Min",
        "Max": "jakarta.validation.constraints.Max",
        # §1.4 — Jakarta Transaction (distinct from Spring @Transactional)
        "JakartaTransactional": "jakarta.transaction.Transactional",
        # §1.4 — Apache Commons
        "StringUtils": "org.apache.commons.lang3.StringUtils",
        "CollectionUtils": "org.apache.commons.collections4.CollectionUtils",
        # §1.4 — Java Util extras
        "UUID": "java.util.UUID",
        "Pattern": "java.util.regex.Pattern",
        "Matcher": "java.util.regex.Matcher",
        "AtomicInteger": "java.util.concurrent.atomic.AtomicInteger",
        "AtomicLong": "java.util.concurrent.atomic.AtomicLong",
        "ConcurrentHashMap": "java.util.concurrent.ConcurrentHashMap",
    }

    def _discover_import_for_class(self, class_name: str, failing_file: Path) -> Optional[str]:
        """Find the fully-qualified name for a class by scanning the project,
        with a fallback to standard JDK / Spring Framework imports."""
        fqn = self._discover_import_in_project(class_name, failing_file)
        if fqn:
            return fqn
        return self._JDK_IMPORT_MAP.get(class_name)

    @staticmethod
    def _find_all_src_roots(starting_file: Path) -> List[Path]:
        """Collect all ``src/main/java`` directories under the project root.

        Walks up from *starting_file* to find the Maven project root
        (directory containing ``pom.xml``), then discovers every
        ``<module>/src/main/java`` underneath it.  This handles
        multi-module Maven layouts (main-module, shared-module, util-module)
        where classes may live in any module.
        """
        project_root = None
        current = starting_file.parent
        for _ in range(20):
            if (current / "pom.xml").exists():
                project_root = current
                break
            parent = current.parent
            if parent == current:
                break
            current = parent

        if not project_root:
            # Fallback: walk up looking for any src/main/java
            current = starting_file.parent
            for _ in range(20):
                candidate = current / "src" / "main" / "java"
                if candidate.exists():
                    return [candidate]
                parent = current.parent
                if parent == current:
                    break
                current = parent
            return []

        roots: List[Path] = []
        # Direct src/main/java under project root (single-module layout)
        direct = project_root / "src" / "main" / "java"
        if direct.exists():
            roots.append(direct)
        # Multi-module: <module>/src/main/java
        try:
            for child in project_root.iterdir():
                if child.is_dir() and child.name not in ('.git', 'target', 'build', 'node_modules'):
                    candidate = child / "src" / "main" / "java"
                    if candidate.exists() and candidate not in roots:
                        roots.append(candidate)
        except OSError:
            pass
        return roots

    def _discover_import_in_project(self, class_name: str, failing_file: Path) -> Optional[str]:
        """Scan the project tree for a .java file that declares the given class.

        Multi-module aware: scans all ``src/main/java`` roots across every
        Maven module (main-module, shared-module, util-module, etc.).
        """
        if class_name in self._STUB_BLOCKLIST:
            return None

        src_roots = self._find_all_src_roots(failing_file)
        if not src_roots:
            return None

        target_filename = f"{class_name}.java"
        candidates = []
        for src_root in src_roots:
            for java_file in src_root.rglob(target_filename):
                if java_file == failing_file:
                    continue
                try:
                    content = java_file.read_text(encoding="utf-8")
                    pkg_match = re.search(r'^package\s+([\w.]+)\s*;', content, re.MULTILINE)
                    if pkg_match:
                        fqn = f"{pkg_match.group(1)}.{class_name}"
                        pkg = pkg_match.group(1)
                        if ".domain" in pkg:
                            priority = 0
                        elif ".repository" in pkg:
                            priority = 1
                        elif ".model" in pkg:
                            priority = 2
                        elif ".service" in pkg:
                            priority = 9
                        else:
                            priority = 5
                        candidates.append((fqn, priority))
                except Exception:
                    continue

        if not candidates:
            return None

        candidates.sort(key=lambda c: c[1])
        chosen = candidates[0][0]
        if len(candidates) > 1:
            logger.info(f"[GATE D IMPORT] Multiple matches for {class_name}: "
                        f"{[c[0] for c in candidates]} -> chose {chosen}")
        return chosen
    
    def _inject_import(self, file_path: Path, import_stmt: str) -> bool:
        """Injects an import statement into the file."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if import_stmt in lines:
                return False
            
            insert_idx = 0
            for i, line in enumerate(lines):
                stripped = line.lstrip()
                if stripped.startswith("package ") and not self._is_inside_block_comment(lines, i):
                    insert_idx = i + 1
                elif stripped.startswith("import ") and not self._is_inside_block_comment(lines, i):
                    insert_idx = i + 1
            
            lines.insert(insert_idx, import_stmt)
            safe_write_text(file_path, "\n".join(lines))
            return True
        except Exception as e:
            logger.error(f"Failed to inject import: {e}")
            return False
    
    @staticmethod
    def _is_inside_block_comment(lines: List[str], target_idx: int) -> bool:
        """Check if a line is inside a /* ... */ block comment."""
        in_block = False
        for i in range(target_idx + 1):
            line = lines[i]
            j = 0
            while j < len(line):
                if in_block:
                    end = line.find("*/", j)
                    if end == -1:
                        break
                    in_block = False
                    j = end + 2
                else:
                    start = line.find("/*", j)
                    if start == -1:
                        break
                    in_block = True
                    j = start + 2
        return in_block

    # =========================================================================
    # HEALER: Type Mismatch
    # =========================================================================
    
    def _heal_type_mismatch(self, error: Dict[str, Any], file_path: Path) -> HealingAction:
        """Heals type mismatch errors, particularly int->String conversions."""
        message = error["message"]
        line_num = error["line"]

        # --- Dependency-aware type inference (Req 3.1, 3.2, 3.3) ---
        resolver = self._get_resolver()
        dep_type_hint = None
        if resolver is not None:
            failing_module = resolver.get_module_for_file(file_path)
            if failing_module is not None:
                # Try to extract class.member from the error context
                # Look for patterns like "ClassName.memberName(" or "variable ClassName.memberName"
                class_member_match = (
                    re.search(r'(\w+)\.(\w+)\(', message)
                    or re.search(r'variable\s+(\w+)\.(\w+)', message)
                )
                if class_member_match:
                    ref_class = class_member_match.group(1)
                    ref_member = class_member_match.group(2)
                    type_sig = resolver.extract_type_signature(
                        ref_class, ref_member, failing_module
                    )
                    if type_sig is not None:
                        dep_type_hint = type_sig.type_str
                        logger.debug(
                            "Gate D: dependency-aware type hint for '%s.%s' → '%s' (module=%s)",
                            ref_class,
                            ref_member,
                            dep_type_hint,
                            type_sig.module_name,
                        )

        if "int cannot be converted to" in message and "String" in message:
            return self._heal_int_to_string_mismatch(error, file_path, line_num)

        if "cannot be converted to java.lang.Integer" in message and "BigDecimal" in message:
            return self._heal_bigdecimal_to_integer_mismatch(file_path, line_num)

        if ("cannot be converted to java.math.BigDecimal" in message and
                ("Integer" in message or "String" in message)):
            return self._heal_to_bigdecimal_mismatch(file_path, line_num)

        if "bad type in conditional expression" in message:
            return self._heal_conditional_type_mismatch(file_path, line_num, message)

        # Throwable -> String in super() constructor calls
        if "Throwable cannot be converted to" in message and "String" in message:
            return self._heal_throwable_to_string_mismatch(file_path, line_num)

        # Optional<X> cannot be converted to X — needs .orElse(null) or .get()
        if "Optional" in message and "cannot be converted to" in message:
            return self._heal_optional_unwrap(error, file_path, line_num)

        # long/Long cannot be converted to Integer — narrow and box as needed
        if self._is_long_to_integer_mismatch(message):
            if re.search(r'\blong\b', message) and not re.search(r'\bLong\b|java\.lang\.Long', message):
                return self._heal_primitive_long_to_integer(file_path, line_num)
            return self._heal_long_to_integer(file_path, line_num)

        return None

    def _heal_bigdecimal_to_integer_mismatch(self, file_path: Path, line_num: int) -> Optional[HealingAction]:
        """Convert BigDecimal expressions to Integer where compiler expects Integer."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            original_line = lines[line_num - 1]
            line = original_line

            line = re.sub(
                r'(\bInteger\s+\w+\s*=\s*)([^;]+);',
                r'\1(\2 == null ? null : \2.intValue());',
                line
            )
            line = re.sub(
                r'(\.\w+\()\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*\(\))?)\s*(\)\s*;)',
                r'\1\2 == null ? null : \2.intValue()\3',
                line
            )

            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_bigdecimal_to_integer",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Converted BigDecimal expression to Integer-compatible form",
                    success=True
                )
        except Exception as e:
            logger.error(f"Failed BigDecimal->Integer healing at line {line_num}: {e}")
        return None

    def _heal_to_bigdecimal_mismatch(self, file_path: Path, line_num: int) -> Optional[HealingAction]:
        """Wrap Integer/String-like expressions into BigDecimal safely."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            original_line = lines[line_num - 1]
            line = original_line

            line = re.sub(
                r'new\s+BigDecimal\(\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*\(\))?)\s*\)',
                r'BigDecimal.valueOf(\1)',
                line
            )
            line = re.sub(
                r'(\bBigDecimal\s+\w+\s*=\s*)([A-Za-z_]\w*(?:\.[A-Za-z_]\w*\(\))?)\s*;',
                r'\1\2 == null ? null : BigDecimal.valueOf(\2);',
                line
            )

            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_to_bigdecimal",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Converted expression to BigDecimal-compatible form",
                    success=True
                )
        except Exception as e:
            logger.error(f"Failed to-BigDecimal healing at line {line_num}: {e}")
        return None

    def _heal_conditional_type_mismatch(self, file_path: Path, line_num: int, message: str) -> Optional[HealingAction]:
        """Fix common ternary branch type conflicts using safe conversions."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            original_line = lines[line_num - 1]
            line = original_line

            if "BigDecimal cannot be converted to java.lang.String" in message:
                line = re.sub(
                    r'(\?\s*)([A-Za-z_]\w*(?:\.[A-Za-z_]\w*\(\))?)(\s*:\s*[^;]+;)',
                    r'\1String.valueOf(\2)\3',
                    line
                )
            elif "String cannot be converted to java.math.BigDecimal" in message:
                line = re.sub(
                    r'(\?\s*)"([^"]+)"(\s*:\s*[^;]+;)',
                    r'\1new BigDecimal("\2")\3',
                    line
                )

            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_conditional_type_mismatch",
                    file_path=str(file_path),
                    line_number=line_num,
                    description="Normalized ternary branch types",
                    success=True
                )
        except Exception as e:
            logger.error(f"Failed conditional type healing at line {line_num}: {e}")
        return None
    
    def _heal_int_to_string_mismatch(self, error: Dict[str, Any], 
                                     file_path: Path, line_num: int) -> HealingAction:
        """Heals int->String type mismatches by wrapping with String.valueOf()."""
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            
            line = lines[line_num - 1]
            original_line = line
            
            pattern1 = r'(\.\w+\()(\d+)(\))'
            if re.search(pattern1, line):
                line = re.sub(pattern1, r'\1String.valueOf(\2)\3', line)
            
            pattern2 = r'(\.\w+\()(?!String\.valueOf|Integer\.toString)([a-zA-Z_][a-zA-Z0-9_]*|\w+\s*[\+\-\*\/]\s*\w+)(\))'
            if re.search(pattern2, line) and line == original_line:
                line = re.sub(pattern2, r'\1Integer.toString(\2)\3', line)
            
            if line != original_line:
                lines[line_num - 1] = line
                safe_write_text(file_path, "\n".join(lines))
                
                return HealingAction(
                    action_type="fix_type_mismatch",
                    file_path=str(file_path),
                    line_number=line_num,
                    description=f"Fixed int->String type mismatch: wrapped with String conversion",
                    success=True
                )
            
        except Exception as e:
            logger.error(f"Failed to heal int->String mismatch at line {line_num}: {e}")
        
        return None

    # =========================================================================
    # HEALER: Cannot Find Symbol — Method (cross-entity routing)
    # =========================================================================

    def _heal_missing_method(self, error: Dict[str, Any], file_path: Path,
                             project_path: Path) -> Optional[HealingAction]:
        """Heals 'cannot find symbol: method X()' errors.

        Root cause: method is called on the wrong entity variable.
        Scans sibling entity/domain classes to find which one actually owns
        the method, then rewrites the call site.
        """
        message = error["message"]
        line_num = error["line"]

        match = re.search(r"method\s+(\w+)\s*\(", message)
        if not match:
            return None
        method_name = match.group(1)

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            error_line = lines[line_num - 1]
        except Exception:
            return None

        receiver_match = re.search(rf'(\w+)\s*\.\s*{re.escape(method_name)}\s*\(', error_line)
        if not receiver_match:
            return None
        wrong_receiver = receiver_match.group(1)

        if self.blueprint:
            bp_method = self._get_method_signature_from_blueprint(method_name)
            if bp_method:
                logger.info(
                    f"Gate D: Blueprint resolved method '{method_name}' -> "
                    f"service '{bp_method['service']}'"
                )

        correct_receiver = self._find_method_owner_in_project(
            method_name, wrong_receiver, file_path, project_path
        )

        if correct_receiver and correct_receiver != wrong_receiver:
            new_line = error_line.replace(
                f"{wrong_receiver}.{method_name}(",
                f"{correct_receiver}.{method_name}("
            )
            if new_line != error_line:
                lines[line_num - 1] = new_line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_method_receiver",
                    file_path=str(file_path),
                    line_number=line_num,
                    description=f"Rerouted {wrong_receiver}.{method_name}() -> {correct_receiver}.{method_name}()",
                    success=True
                )

        # Fallback: same-receiver method name drift
        alias_method = self._find_method_alias_on_receiver(
            file_path=file_path,
            project_path=project_path,
            receiver_name=wrong_receiver,
            missing_method=method_name,
            line_num=line_num
        )
        if alias_method and alias_method != method_name:
            new_line = re.sub(
                rf'(\b{re.escape(wrong_receiver)}\s*\.\s*){re.escape(method_name)}(\s*\()',
                rf'\1{alias_method}\2',
                error_line,
                count=1
            )
            if new_line != error_line:
                lines[line_num - 1] = new_line
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_method_alias",
                    file_path=str(file_path),
                    line_number=line_num,
                    description=f"Replaced {method_name}() with nearby API {alias_method}() on {wrong_receiver}",
                    success=True
                )

        # Priority 4: ProgramContext missing field — inject field into DTO
        # When the receiver is a ProgramContext class and the missing method is
        # a getter/setter, add the missing field so Lombok @Data generates it.
        ctx_inject_action = self._heal_program_context_missing_field(
            error, file_path, lines, wrong_receiver, method_name, line_num, project_path
        )
        if ctx_inject_action:
            return ctx_inject_action

        # Priority 5: Local variable shadows a class field with wrong type
        shadow_action = self._heal_field_shadow(
            file_path, lines, wrong_receiver, method_name, line_num
        )
        if shadow_action:
            return shadow_action

        return None

    def _heal_program_context_missing_field(
        self,
        error: Dict[str, Any],
        service_file: Path,
        service_lines: List[str],
        receiver_name: str,
        method_name: str,
        line_num: int,
        project_path: Path,
    ) -> Optional[HealingAction]:
        """Inject a missing field into a ProgramContext class when the LLM
        generated a getter/setter call for a field that was not in the IR.

        Detects ProgramContext receivers via:
        1. The error message ``location: variable <x> of type <Y>ProgramContext``
        2. Inferred receiver type ending with ``ProgramContext``

        With Lombok ``@Data`` the field declaration alone is enough — Lombok
        generates the getter and setter automatically.
        """
        message = error.get("message", "")

        # --- Determine receiver type ---
        receiver_type: Optional[str] = None

        # Try extracting from error message (most reliable)
        loc_match = re.search(
            r"location:\s*variable\s+\w+\s+of\s+type\s+(\w+)", message
        )
        if loc_match:
            receiver_type = loc_match.group(1)

        # Fallback: infer from source
        if not receiver_type:
            receiver_type = self._infer_receiver_type(
                service_lines, receiver_name, line_num
            )

        if not receiver_type or "ProgramContext" not in receiver_type:
            return None

        # --- Derive field name and type from method name ---
        getter_match = re.match(r"^get([A-Z]\w*)$", method_name)
        setter_match = re.match(r"^set([A-Z]\w*)$", method_name)
        if not getter_match and not setter_match:
            return None

        pascal_field = (getter_match or setter_match).group(1)
        # camelCase: first char lowercase
        field_name = pascal_field[0].lower() + pascal_field[1:]

        # ── GUARD: Only inject if the field corresponds to a real COBOL ──
        # symbol in the variable registry. Prevents healing LLM hallucinations
        # into permanent ProgramContext pollution.
        registry_type = self._get_variable_type_from_registry(field_name)
        if registry_type is None:
            # Try COBOL-style name: camelCase → UPPER-HYPHEN
            cobol_name = re.sub(r'([a-z])([A-Z])', r'\1-\2', field_name).upper()
            registry_type = self._get_variable_type_from_registry(cobol_name)

        if registry_type is None:
            logger.warning(
                "Gate D: REFUSING to inject field '%s' into %s — no "
                "corresponding COBOL symbol in registry. This is likely an "
                "LLM hallucination; the calling method should be regenerated "
                "with stricter constraints instead of mutating ProgramContext.",
                field_name, receiver_type,
            )
            return None

        # Infer Java type — prefer registry's authoritative type
        java_type = self._infer_ctx_field_type(
            method_name, field_name, message, service_lines, line_num
        )
        if registry_type and registry_type != java_type:
            logger.warning(
                "Gate D: Type mismatch on injection: caller wanted '%s %s' "
                "but registry says '%s'. Using registry type.",
                java_type, field_name, registry_type,
            )
            java_type = registry_type

        # --- Locate the ProgramContext source file ---
        ctx_file = self._find_class_file_in_project(project_path, receiver_type)
        if not ctx_file:
            logger.warning(
                "Gate D: Cannot locate %s.java to inject field '%s'",
                receiver_type, field_name,
            )
            return None

        # --- Check if field already exists (avoid duplicates) ---
        try:
            ctx_content = ctx_file.read_text(encoding="utf-8")
        except Exception:
            return None

        field_decl_re = re.compile(
            rf"\bprivate\s+\S+\s+{re.escape(field_name)}\s*[;=]"
        )
        if field_decl_re.search(ctx_content):
            logger.info(
                "Gate D: Field '%s' already exists in %s — skipping injection",
                field_name, receiver_type,
            )
            return None

        # --- Inject the field ---
        ctx_lines = ctx_content.splitlines()
        insert_idx = self._find_ctx_field_insertion_point(ctx_lines)
        if insert_idx is None:
            return None

        # Build field declaration + constructor initializer
        new_field_block = (
            f"\n"
            f"    /**\n"
            f"     * Auto-injected by Gate D healer (missing getter/setter: {method_name})\n"
            f"     */\n"
            f"    private {java_type} {field_name};"
        )
        ctx_lines.insert(insert_idx, new_field_block)

        # Inject initializer into constructor if present
        self._inject_ctx_constructor_init(ctx_lines, field_name, java_type)

        safe_write_text(ctx_file, "\n".join(ctx_lines))

        desc = (
            f"Injected field '{java_type} {field_name}' into {receiver_type} "
            f"for missing method {method_name}()"
        )
        logger.info("Gate D: %s", desc)
        return HealingAction(
            action_type="inject_program_context_field",
            file_path=str(ctx_file),
            line_number=insert_idx + 1,
            description=desc,
            success=True,
        )

    def _infer_ctx_field_type(
        self,
        method_name: str,
        field_name: str,
        error_message: str,
        service_lines: List[str],
        line_num: int,
    ) -> str:
        """Best-effort type inference for a missing ProgramContext field.

        Priority:
        1. Setter argument type from error message (e.g. ``setFoo(int)``)
        2. Setter call-site argument in source (literal / variable type)
        3. Field-name heuristics (date, amount, flag patterns)
        4. Default to ``String``
        """
        # 1. Setter arg type from error message
        setter_arg_match = re.search(
            r"method\s+\w+\s*\(\s*(\w[\w.]*)\s*\)", error_message
        )
        if setter_arg_match:
            raw = setter_arg_match.group(1)
            type_map = {
                "int": "Integer",
                "long": "Long",
                "double": "Double",
                "float": "Float",
                "boolean": "Boolean",
                "String": "String",
                "BigDecimal": "BigDecimal",
                "java.math.BigDecimal": "BigDecimal",
                "LocalDate": "LocalDate",
                "java.time.LocalDate": "LocalDate",
            }
            if raw in type_map:
                return type_map[raw]

        # 2. Call-site analysis for setter
        if method_name.startswith("set") and 0 < line_num <= len(service_lines):
            call_line = service_lines[line_num - 1]
            # Integer literal
            if re.search(rf'{re.escape(method_name)}\s*\(\s*-?\d+\s*\)', call_line):
                return "Integer"
            # BigDecimal usage
            if "BigDecimal" in call_line:
                return "BigDecimal"

        # 3. Name-based heuristics
        lower = field_name.lower()
        if any(kw in lower for kw in ("amount", "balance", "total", "price", "rate", "cost")):
            return "BigDecimal"
        if any(kw in lower for kw in ("date", "dt")):
            # If the name also contains "int" it's likely a numeric date representation
            if "int" in lower:
                return "Integer"
            return "String"
        if any(kw in lower for kw in ("year", "month", "day", "count", "num", "nbr",
                                       "code", "diff", "int", "idx", "index", "seq")):
            return "Integer"
        if any(kw in lower for kw in ("flag", "ind", "sw", "eof")):
            return "String"

        return "String"

    @staticmethod
    def _find_ctx_field_insertion_point(lines: List[str]) -> Optional[int]:
        """Find the line index where a new field should be inserted in a
        ProgramContext class — after the last existing ``private`` field
        declaration and before the constructor or methods."""
        last_field_idx = None
        constructor_idx = None
        class_open_idx = None

        for i, line in enumerate(lines):
            stripped = line.strip()
            if re.match(r"public\s+class\s+\w+", stripped):
                class_open_idx = i
            if re.match(r"private\s+\S+\s+\w+\s*[;=]", stripped):
                last_field_idx = i
            if re.match(r"public\s+\w+ProgramContext\s*\(", stripped):
                constructor_idx = i

        if last_field_idx is not None:
            return last_field_idx + 1
        if constructor_idx is not None:
            return constructor_idx
        if class_open_idx is not None:
            return class_open_idx + 1
        return None

    @staticmethod
    def _inject_ctx_constructor_init(
        lines: List[str], field_name: str, java_type: str
    ) -> None:
        """Insert a field initializer into the ProgramContext constructor."""
        ctor_start = None
        for i, line in enumerate(lines):
            if re.match(r"\s*public\s+\w+ProgramContext\s*\(", line.strip()):
                ctor_start = i
                break
        if ctor_start is None:
            return

        # Find closing brace of constructor
        brace_depth = 0
        ctor_body_start = None
        for i in range(ctor_start, len(lines)):
            if "{" in lines[i]:
                brace_depth += lines[i].count("{")
                if ctor_body_start is None:
                    ctor_body_start = i
            if "}" in lines[i]:
                brace_depth -= lines[i].count("}")
                if brace_depth == 0:
                    # Insert before closing brace
                    init_val = {
                        "Integer": "0",
                        "Long": "0L",
                        "BigDecimal": "BigDecimal.ZERO",
                        "String": '""',
                        "Boolean": "false",
                        "Double": "0.0",
                        "Float": "0.0f",
                    }.get(java_type, "null")
                    init_line = f"        this.{field_name} = {init_val};"
                    lines.insert(i, init_line)
                    return

    def _find_method_alias_on_receiver(
        self, file_path: Path, project_path: Path,
        receiver_name: str, missing_method: str, line_num: int
    ) -> Optional[str]:
        """Find a likely intended method name on the same receiver type."""
        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.splitlines()
            receiver_type = self._infer_receiver_type(lines, receiver_name, line_num)
            if not receiver_type:
                return None

            class_file = self._find_class_file_in_project(project_path, receiver_type)
            if not class_file:
                return None

            method_names = self._extract_public_method_names(class_file)
            if not method_names:
                return None

            prefix_match = re.match(r'^(get|set|is)', missing_method)
            prefix = prefix_match.group(1) if prefix_match else ""

            candidates = [m for m in method_names if not prefix or m.startswith(prefix)]
            if not candidates:
                candidates = method_names

            missing_stem = self._normalize_method_stem(missing_method)

            exact = [m for m in candidates if self._normalize_method_stem(m) == missing_stem]
            if exact:
                return sorted(exact, key=len)[0]

            best = None
            best_score = 0.0
            for method in candidates:
                score = difflib.SequenceMatcher(
                    None,
                    self._normalize_method_stem(method),
                    missing_stem
                ).ratio()
                if score > best_score:
                    best = method
                    best_score = score

            return best if best and best_score >= 0.70 else None
        except Exception:
            return None

    def _infer_receiver_type(self, lines: List[str], receiver_name: str, line_num: int) -> Optional[str]:
        """Infer receiver variable type from local declaration, params, or fields."""
        start = max(0, line_num - 40)
        local_re = re.compile(rf'\b([A-Z]\w*(?:<[^>]+>)?)\s+{re.escape(receiver_name)}\s*(?:=|;|,)')
        for i in range(line_num - 1, start - 1, -1):
            m = local_re.search(lines[i])
            if m:
                return m.group(1).split("<", 1)[0]

        method_start = self._find_method_start(lines, line_num)
        if method_start is not None:
            sig_blob = " ".join(lines[method_start: min(method_start + 8, len(lines))])
            param_re = re.compile(rf'\b([A-Z]\w*(?:<[^>]+>)?)\s+{re.escape(receiver_name)}\b')
            pm = param_re.search(sig_blob)
            if pm:
                return pm.group(1).split("<", 1)[0]

        field_re = re.compile(rf'\b(?:private|protected|public)\s+([A-Z]\w*(?:<[^>]+>)?)\s+{re.escape(receiver_name)}\s*;')
        for line in lines[: max(0, method_start or 0)]:
            fm = field_re.search(line)
            if fm:
                return fm.group(1).split("<", 1)[0]

        return None

    def _find_class_file_in_project(self, project_path: Path, class_name: str) -> Optional[Path]:
        """Find a Java source file by class name across all Maven modules."""
        # Try direct single-module layout first
        src_root = project_path / "src" / "main" / "java"
        if src_root.exists():
            for java_file in src_root.rglob(f"{class_name}.java"):
                return java_file

        # Multi-module: scan <module>/src/main/java under project_path
        try:
            for child in project_path.iterdir():
                if child.is_dir() and child.name not in ('.git', 'target', 'build', 'node_modules'):
                    candidate_root = child / "src" / "main" / "java"
                    if candidate_root.exists():
                        for java_file in candidate_root.rglob(f"{class_name}.java"):
                            return java_file
        except OSError:
            pass
        return None

    def _extract_public_method_names(self, class_file: Path) -> List[str]:
        """Extract public method names from a Java class file.

        Excludes constructors (where the method name matches the class name).
        """
        try:
            content = class_file.read_text(encoding="utf-8")
            # Extract class name to filter out constructors
            class_match = re.search(r'(?:class|interface)\s+(\w+)', content)
            class_name = class_match.group(1) if class_match else None
            methods = re.findall(r'\bpublic\s+(?:[\w<>\[\],\s]+)\s+(\w+)\s*\(', content)
            # Filter out constructors (method name == class name)
            if class_name:
                methods = [m for m in methods if m != class_name]
            return list(set(methods))
        except Exception:
            return []

    def _normalize_method_stem(self, method_name: str) -> str:
        stem = re.sub(r'^(get|set|is)', '', method_name)
        for suffix in ("Code", "Quantity", "Qty", "Number", "Value", "Name", "Item"):
            if stem.endswith(suffix) and len(stem) > len(suffix) + 1:
                stem = stem[:-len(suffix)]
        return stem.lower()

    def _heal_field_shadow(
        self, file_path: Path, lines: List[str],
        receiver_name: str, method_name: str, error_line_num: int,
    ) -> Optional[HealingAction]:
        """Remove a local variable declaration that shadows a class field.

        When the LLM writes ``String customerRecordRepository = null;``
        inside a method body, it shadows the class-level field.
        The compiler then sees the local ``String`` type and reports
        "cannot find symbol: method findByX()" because String has no such method.
        """
        field_re = re.compile(
            rf'^\s*(?:private|protected|public)\s+(?:final\s+)?'
            rf'([A-Z]\w*(?:<[^>]+>)?)\s+{re.escape(receiver_name)}\s*;'
        )
        field_type = None
        for line in lines:
            m = field_re.match(line)
            if m:
                field_type = m.group(1).split("<", 1)[0]
                break

        if not field_type:
            return None

        method_start = self._find_method_start(lines, error_line_num)
        if method_start is None:
            method_start = 0

        local_decl_re = re.compile(
            rf'^\s*([A-Z]\w*(?:<[^>]+>)?)\s+{re.escape(receiver_name)}\s*(?:=|;)'
        )
        shadow_line_idx = None
        shadow_type = None
        for i in range(method_start, min(error_line_num, len(lines))):
            m = local_decl_re.match(lines[i])
            if m:
                local_type = m.group(1).split("<", 1)[0]
                if local_type != field_type:
                    shadow_line_idx = i
                    shadow_type = local_type
                    break

        if shadow_line_idx is None:
            return None

        lines[shadow_line_idx] = ""
        safe_write_text(file_path, "\n".join(lines))

        logger.info(
            f"Gate D: Removed field shadow '{shadow_type} {receiver_name}' "
            f"(field type: {field_type}) at {file_path.name}:{shadow_line_idx + 1}"
        )
        return HealingAction(
            action_type="remove_field_shadow",
            file_path=str(file_path),
            line_number=shadow_line_idx + 1,
            description=(
                f"Removed local '{shadow_type} {receiver_name}' that shadows "
                f"class field '{field_type} {receiver_name}'"
            ),
            success=True,
        )

    def _find_method_owner_in_project(self, method_name: str, wrong_receiver: str,
                                      service_file: Path, project_path: Path) -> Optional[str]:
        """Scan all Java files in the project to find which class owns a method.

        Multi-module aware: scans all ``src/main/java`` roots.
        """
        src_roots = self._find_all_src_roots(service_file)
        if not src_roots:
            # Fallback to single-module layout from project_path
            single = project_path / "src" / "main" / "java"
            if single.exists():
                src_roots = [single]
            else:
                return None

        candidates = []
        for src_root in src_roots:
            candidates.extend(
                f for f in src_root.rglob("*.java")
                if f != service_file
            )

        service_content = None

        for java_file in candidates:
            try:
                content = java_file.read_text(encoding="utf-8")
                if not re.search(rf'\b{re.escape(method_name)}\s*\(', content):
                    continue

                class_match = re.search(r'(?:class|interface)\s+(\w+)', content)
                if not class_match:
                    continue
                class_name = class_match.group(1)

                field_name = class_name[0].lower() + class_name[1:] if class_name else ""
                if field_name == wrong_receiver:
                    continue

                if service_content is None:
                    service_content = service_file.read_text(encoding="utf-8")
                if field_name in service_content or class_name in service_content:
                    return field_name
            except Exception:
                continue

        return None

    # =========================================================================
    # HEALER: Method Not Applicable (argument mismatch)
    # =========================================================================

    def _heal_method_not_applicable(self, error: Dict[str, Any], file_path: Path,
                                    project_path: Path) -> Optional[HealingAction]:
        """Heals 'method X cannot be applied to given types' errors."""
        message = error["message"]
        line_num = error["line"]

        match = re.search(r"method\s+(\w+)\b", message)
        if not match:
            return None
        method_name = match.group(1)

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            error_line = lines[line_num - 1]
            content = "\n".join(lines)
        except Exception:
            return None

        decl_match = re.search(
            rf'(?:public|private|protected)\s+\w+\s+{re.escape(method_name)}\s*\(([^)]*)\)',
            content
        )
        if not decl_match:
            return None

        declared_params = decl_match.group(1).strip()

        call_match = re.search(rf'{re.escape(method_name)}\s*\(([^)]*)\)', error_line)
        if not call_match:
            return None
        call_args = call_match.group(1).strip()

        fixed = False
        new_line = error_line

        if not declared_params and call_args:
            new_line = error_line.replace(
                f"{method_name}({call_args})",
                f"{method_name}()"
            )
            fixed = True
        elif declared_params and not call_args:
            if self.blueprint:
                bp_method = self._get_method_signature_from_blueprint(method_name)
                if bp_method and bp_method["params"]:
                    args = [p_name for _, p_name in bp_method["params"]]
                    arg_str = ", ".join(args)
                    new_line = error_line.replace(
                        f"{method_name}()",
                        f"{method_name}({arg_str})"
                    )
                    fixed = True
        elif declared_params and call_args:
            if self.blueprint:
                bp_method = self._get_method_signature_from_blueprint(method_name)
                if bp_method and bp_method["params"]:
                    expected_count = len(bp_method["params"])
                    actual_args = [a.strip() for a in call_args.split(",") if a.strip()]
                    actual_count = len(actual_args)
                    if actual_count < expected_count:
                        missing_params = bp_method["params"][actual_count:]
                        extra_args = [p_name for _, p_name in missing_params]
                        all_args = actual_args + extra_args
                        new_call = f"{method_name}({', '.join(all_args)})"
                        old_call = call_match.group(0)
                        new_line = error_line.replace(old_call, new_call, 1)
                        fixed = True

        if fixed and new_line != error_line:
            lines[line_num - 1] = new_line
            safe_write_text(file_path, "\n".join(lines))
            return HealingAction(
                action_type="fix_method_arguments",
                file_path=str(file_path),
                line_number=line_num,
                description=f"Fixed {method_name}() call arguments",
                success=True
            )

        return None

    # =========================================================================
    # HEALER: Missing Return Statement
    # =========================================================================

    def _heal_missing_return(self, error: Dict[str, Any],
                             file_path: Path) -> Optional[HealingAction]:
        """Heals 'missing return statement' errors by adding a default return."""
        line_num = error["line"]

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            return_type = None
            for i in range(line_num - 1, max(line_num - 30, -1), -1):
                sig_match = re.search(
                    r'(?:public|private|protected)\s+([\w<>\[\],\s]+)\s+\w+\s*\(',
                    lines[i]
                )
                if sig_match:
                    raw_type = sig_match.group(1).strip()
                    # Validate balanced angle brackets for generic types
                    if raw_type.count('<') == raw_type.count('>'):
                        return_type = raw_type
                    else:
                        # Unbalanced generics — try to extract up to the method name
                        # by finding the last complete type token
                        full_line = lines[i]
                        # Use a greedy match that requires balanced <>
                        full_match = re.search(
                            r'(?:public|private|protected)\s+'
                            r'((?:[A-Za-z_]\w*(?:<[^>]*>)?(?:\[\])?'
                            r'(?:\s*,\s*[A-Za-z_]\w*(?:<[^>]*>)?(?:\[\])?)*)'
                            r')\s+\w+\s*\(',
                            full_line
                        )
                        if full_match:
                            return_type = full_match.group(1).strip()
                        else:
                            return_type = raw_type
                    break

            if not return_type or return_type == "void":
                return None

            default_val = self._get_java_default_for_type(return_type)

            error_line = lines[line_num - 1]
            indent = re.match(r'^(\s*)', error_line).group(1)
            return_stmt = f"{indent}    return {default_val};"

            if error_line.strip() == "}":
                lines.insert(line_num - 1, return_stmt)
            else:
                lines.insert(line_num, return_stmt)

            safe_write_text(file_path, "\n".join(lines))
            return HealingAction(
                action_type="add_return_statement",
                file_path=str(file_path),
                line_number=line_num,
                description=f"Added default return {default_val} for {return_type}",
                success=True
            )
        except Exception as e:
            logger.error(f"Failed to heal missing return: {e}")
        return None

    def _get_java_default_for_type(self, java_type: str) -> str:
        """Return the Java-language default/zero value for a given type."""
        stripped = java_type.strip()
        
        if stripped in ("int", "short", "byte"):
            return "0"
        if stripped == "long":
            return "0L"
        if stripped in ("float",):
            return "0.0f"
        if stripped in ("double",):
            return "0.0"
        if stripped == "boolean":
            return "false"
        if stripped == "char":
            return "'\\0'"
        if stripped == "String":
            return '""'
        if "BigDecimal" in stripped:
            return "BigDecimal.ZERO"
        if "List" in stripped or "Collection" in stripped:
            return "java.util.Collections.emptyList()"
        if "Map" in stripped:
            return "java.util.Collections.emptyMap()"
        if "Set" in stripped:
            return "java.util.Collections.emptySet()"
        if "Optional" in stripped:
            return "Optional.empty()"
        if stripped.endswith("[]"):
            element_type = stripped[:-2].strip()
            return f"new {element_type}[0]"
        
        return "null"

    # =========================================================================
    # HEALER: Missing Semicolon Syntax Error
    # =========================================================================

    def _heal_missing_semicolon(self, error: Dict[str, Any],
                                file_path: Path) -> Optional[HealingAction]:
        """Heals ';' expected, ')' or ',' expected syntax errors.
        
        Handles: missing semicolons, malformed method calls, truncated LLM output.
        """
        line_num = error["line"]
        message = error.get("message", "")

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if not lines:
                return None

            line_idx = line_num - 1
            
            if "')' or ',' expected" in message or "',' expected" in message:
                return self._heal_malformed_expression(error, file_path, lines, line_idx)

            # Guard: Skip if line contains a Java keyword used as receiver
            if 0 <= line_idx < len(lines):
                kw_check = lines[line_idx].strip()
                _kw_set = {
                    'for', 'if', 'while', 'do', 'switch', 'case', 'return',
                    'new', 'class', 'int', 'void', 'try', 'catch', 'finally',
                    'else', 'break', 'continue', 'throw', 'import', 'package',
                }
                if re.search(
                    r'\b(' + '|'.join(_kw_set) + r')\.\w+\s*\(',
                    kw_check,
                ):
                    logger.info(
                        f"Gate D: Skipping semicolon fix — line contains Java keyword "
                        f"receiver at {file_path.name}:{line_num}"
                    )
                    return None
            
            # Detect truncated LLM output
            if 0 <= line_idx < len(lines):
                candidate = lines[line_idx].strip()
                if re.match(r'^[\w.]+\.(set|get|is)[A-Z]\w*$', candidate):
                    indent = re.match(r'(\s*)', lines[line_idx]).group(1)
                    lines[line_idx] = f"{indent}// GATE-D: removed truncated LLM output: {candidate}"
                    safe_write_text(file_path, "\n".join(lines))
                    logger.info(
                        f"Gate D: Commented out truncated setter/getter at "
                        f"{file_path.name}:{line_num}: {candidate[:60]}"
                    )
                    return HealingAction(
                        action_type="fix_truncated_statement",
                        file_path=str(file_path),
                        line_number=line_num,
                        description=f"Commented out truncated LLM output: {candidate[:60]}",
                        success=True,
                    )
                if (re.match(r'^[\w.]+\.\w+$', candidate)
                        and not candidate.endswith(';')
                        and '(' not in candidate
                        and '{' not in candidate
                        and '}' not in candidate):
                    indent = re.match(r'(\s*)', lines[line_idx]).group(1)
                    lines[line_idx] = f"{indent}// GATE-D: removed truncated LLM output: {candidate}"
                    safe_write_text(file_path, "\n".join(lines))
                    logger.info(
                        f"Gate D: Commented out truncated expression at "
                        f"{file_path.name}:{line_num}: {candidate[:60]}"
                    )
                    return HealingAction(
                        action_type="fix_truncated_statement",
                        file_path=str(file_path),
                        line_number=line_num,
                        description=f"Commented out truncated LLM output: {candidate[:60]}",
                        success=True,
                    )

            # Otherwise, handle as missing semicolon
            candidate_indices = []
            if 0 <= line_idx < len(lines):
                candidate_indices.append(line_idx)
            if line_idx - 1 >= 0:
                candidate_indices.append(line_idx - 1)

            for idx in candidate_indices:
                original_line = lines[idx]
                if not self._is_semicolon_fix_candidate(original_line):
                    continue

                fixed_line = original_line.rstrip() + ";"
                if fixed_line == original_line:
                    continue

                lines[idx] = fixed_line
                safe_write_text(file_path, "\n".join(lines))
                fixed_line_num = idx + 1

                return HealingAction(
                    action_type="fix_missing_semicolon",
                    file_path=str(file_path),
                    line_number=fixed_line_num,
                    description=f"Added missing semicolon at line {fixed_line_num}",
                    success=True
                )
        except Exception as e:
            logger.error(f"Failed to heal missing semicolon in {file_path}: {e}")

        return None
    
    def _heal_malformed_expression(self, error: Dict[str, Any], file_path: Path, 
                                   lines: List[str], line_idx: int) -> Optional[HealingAction]:
        """Heals malformed expressions like incomplete CobolMath calls."""
        if line_idx < 0 or line_idx >= len(lines):
            return None
        
        error_line = lines[line_idx]
        
        cobol_math_match = re.search(
            r'^\s*(\w+)\s*=\s*new\s+BigDecimal\s*\(\s*CobolMath\.(subtract|add|multiply|divide)\s*\(([^)]+)\)\s*,\s*$',
            error_line
        )
        
        if cobol_math_match:
            var_name = cobol_math_match.group(1)
            operation = cobol_math_match.group(2)
            first_arg = cobol_math_match.group(3).strip()
            
            # Instead of guessing the second argument (which is fragile for
            # accounting logic with many BigDecimal variables), comment out
            # the malformed line with a TODO for the LLM to fix properly.
            indent = re.match(r'(\s*)', error_line).group(1)
            fixed_line = (
                f"{indent}// GATE-D TODO: truncated CobolMath.{operation}() call — "
                f"second argument unknown. Original: {error_line.strip()}"
            )
            lines[line_idx] = fixed_line
            
            safe_write_text(file_path, "\n".join(lines))
            
            return HealingAction(
                action_type="fix_malformed_expression",
                file_path=str(file_path),
                line_number=line_idx + 1,
                description=f"Commented out truncated CobolMath.{operation} call at line {line_idx + 1} (second arg unknown)",
                success=True
            )
        
        if error_line.count('(') > error_line.count(')'):
            missing_parens = error_line.count('(') - error_line.count(')')
            fixed_line = error_line.rstrip() + ')' * missing_parens + ';'
            lines[line_idx] = fixed_line
            safe_write_text(file_path, "\n".join(lines))
            
            return HealingAction(
                action_type="fix_missing_closing_paren",
                file_path=str(file_path),
                line_number=line_idx + 1,
                description=f"Added {missing_parens} missing closing parenthesis at line {line_idx + 1}",
                success=True
            )
        
        return None

    def _is_semicolon_fix_candidate(self, line: str) -> bool:
        """Return True when appending ';' is low-risk for Java syntax healing."""
        stripped = line.strip()
        if not stripped:
            return False

        if (stripped.startswith("//") or stripped.startswith("/*") or
                stripped.startswith("*") or stripped.startswith("@")):
            return False
        if stripped.endswith(";") or stripped.endswith("{") or stripped.endswith("}") or stripped.endswith(":"):
            return False

        if re.match(r"^(if|for|while|switch|catch|try|else|do|finally)\b", stripped):
            return False
        if re.match(r"^(public|private|protected|class|interface|enum|record)\b", stripped):
            return False

        return True

    # =========================================================================
    # HEALER: Unreachable Statement
    # =========================================================================

    def _heal_unreachable_statement(self, error: Dict[str, Any],
                                    file_path: Path) -> Optional[HealingAction]:
        """Heals 'unreachable statement' by commenting out the dead code."""
        line_num = error["line"]

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            original = lines[line_num - 1]
            indent = re.match(r'^(\s*)', original).group(1)
            lines[line_num - 1] = f"{indent}// Gate D: removed unreachable statement: {original.strip()}"
            self._comment_orphan_closing_brace(lines, line_num - 1, indent)

            safe_write_text(file_path, "\n".join(lines))
            return HealingAction(
                action_type="remove_unreachable",
                file_path=str(file_path),
                line_number=line_num,
                description=f"Commented out unreachable statement",
                success=True
            )
        except Exception as e:
            logger.error(f"Failed to heal unreachable statement: {e}")
        return None

    @staticmethod
    def _comment_orphan_closing_brace(
        lines: List[str], commented_index: int, indent: str,
    ) -> None:
        """Comment a now-orphaned closing brace after removing a block opener.

        This handles cases like an unreachable ``if (...) {`` that is
        commented out, leaving only comments followed by the original closing
        brace. Without this cleanup, later methods can escape the class body.
        """
        opener_text = lines[commented_index]
        if "{" not in opener_text:
            return

        scan_index = commented_index + 1
        while scan_index < len(lines):
            stripped = lines[scan_index].strip()
            if not stripped:
                scan_index += 1
                continue
            if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
                scan_index += 1
                continue
            if stripped == "}":
                brace_indent = re.match(r'^(\s*)', lines[scan_index]).group(1)
                lines[scan_index] = (
                    f"{brace_indent}// Gate D: removed orphan closing brace after unreachable block"
                )
            return

    # =========================================================================
    # HEALER: Duplicate Variable
    # =========================================================================

    def _heal_duplicate_variable(self, error: Dict[str, Any],
                                 file_path: Path) -> Optional[HealingAction]:
        """Heals 'variable X is already defined' by converting to assignment."""
        message = error["message"]
        line_num = error["line"]

        match = re.search(r"variable\s+(\w+)\s+is already defined", message)
        if not match:
            return None
        var_name = match.group(1)

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None

            error_line = lines[line_num - 1]

            decl_match = re.match(
                rf'^(\s*)[\w<>\[\],\s]+\s+({re.escape(var_name)})\s*=\s*(.+)',
                error_line
            )
            if decl_match:
                indent = decl_match.group(1)
                value_part = decl_match.group(3)
                lines[line_num - 1] = f"{indent}{var_name} = {value_part}"
                safe_write_text(file_path, "\n".join(lines))
                return HealingAction(
                    action_type="fix_duplicate_variable",
                    file_path=str(file_path),
                    line_number=line_num,
                    description=f"Converted duplicate declaration of '{var_name}' to assignment",
                    success=True
                )
        except Exception as e:
            logger.error(f"Failed to heal duplicate variable: {e}")
        return None

    # =========================================================================
    # HEALER: Constructor Error (wrong arguments)
    # =========================================================================

    def _heal_constructor_error(self, error: Dict[str, Any], file_path: Path,
                                project_path: Path) -> Optional[HealingAction]:
        """Heals constructor errors including BigDecimal double-wrapping."""
        message = error["message"]
        line_num = error["line"]

        # BigDecimal double-wrapping
        bd_match = re.search(r"no suitable constructor found for\s+BigDecimal\(", message)
        if bd_match:
            try:
                lines = file_path.read_text(encoding="utf-8").splitlines()
                if line_num < 1 or line_num > len(lines):
                    return None
                error_line = lines[line_num - 1]
                original_line = error_line

                error_line = re.sub(
                    r'new\s+BigDecimal\(\s*(\w+\.get\w+\(\))\s*\)',
                    r'\1', error_line)
                error_line = re.sub(
                    r'new\s+BigDecimal\(\s*(new\s+BigDecimal\([^)]*\))\s*\)',
                    r'\1', error_line)
                error_line = re.sub(
                    r'new\s+BigDecimal\(\s*(BigDecimal\.valueOf\([^)]*\))\s*\)',
                    r'\1', error_line)
                error_line = re.sub(
                    r'new\s+BigDecimal\(\s*(BigDecimal\.(?:ZERO|ONE|TEN))\s*\)',
                    r'\1', error_line)
                error_line = re.sub(
                    r'new\s+BigDecimal\(\s*(CobolMath\.\w+\([^)]*\))\s*\)',
                    r'\1', error_line)
                if "BigDecimal(BigDecimal)" in message or "BigDecimal(java.math.BigDecimal)" in message:
                    error_line = re.sub(
                        r'new\s+BigDecimal\(\s*(\w+)\s*\)',
                        r'\1', error_line)

                if error_line != original_line:
                    lines[line_num - 1] = error_line
                    safe_write_text(file_path, "\n".join(lines))
                    return HealingAction(
                        action_type="fix_bigdecimal_double_wrap",
                        file_path=str(file_path),
                        line_number=line_num,
                        description="Unwrapped redundant new BigDecimal() wrapping a BigDecimal expression",
                        success=True
                    )
            except Exception as e:
                logger.warning(f"Gate D: BigDecimal unwrap failed: {e}")
            return None

        # Generic constructor mismatch
        match = re.search(r"constructor\s+(\w+)\s+in class\s+(\w+)", message)
        if not match:
            return None
        constructor_name = match.group(1)

        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
            if line_num < 1 or line_num > len(lines):
                return None
            error_line = lines[line_num - 1]
        except Exception:
            return None

        call_match = re.search(
            rf'new\s+{re.escape(constructor_name)}\s*\(([^)]*)\)',
            error_line
        )
        if not call_match:
            return None
        current_args = call_match.group(1).strip()
        current_arg_list = [a.strip() for a in current_args.split(",") if a.strip()] if current_args else []
        current_arg_count = len(current_arg_list)

        target_constructors = self._find_constructors_in_project(
            constructor_name, file_path, project_path
        )

        if not target_constructors:
            return None

        constructor_info = []
        for params in target_constructors:
            if params.strip() == "":
                constructor_info.append((0, params))
            else:
                param_list = [p.strip() for p in params.split(",") if p.strip()]
                constructor_info.append((len(param_list), params))

        has_no_arg = any(count == 0 for count, _ in constructor_info)

        fixed = False
        new_line = error_line
        description = ""

        if has_no_arg and current_arg_count > 0:
            new_line = error_line.replace(
                f"new {constructor_name}({current_args})",
                f"new {constructor_name}()"
            )
            fixed = True
            description = f"removed extra arguments (class has no-arg constructor)"

        if not fixed and current_arg_count > 0:
            candidates_sorted = sorted(constructor_info, key=lambda x: abs(x[0] - current_arg_count))
            best_count, best_params = candidates_sorted[0]

            if best_count < current_arg_count and best_count > 0:
                trimmed_args = ", ".join(current_arg_list[:best_count])
                new_line = error_line.replace(
                    f"new {constructor_name}({current_args})",
                    f"new {constructor_name}({trimmed_args})"
                )
                fixed = True
                description = f"Trimmed arguments from {current_arg_count} to {best_count} to match constructor"

        if fixed and new_line != error_line:
            lines[line_num - 1] = new_line
            safe_write_text(file_path, "\n".join(lines))
            return HealingAction(
                action_type="fix_constructor_args",
                file_path=str(file_path),
                line_number=line_num,
                description=f"Fixed new {constructor_name}() call: {description}",
                success=True
            )

        return None

    def _find_constructors_in_project(self, class_name: str, calling_file: Path,
                                      project_path: Path) -> List[str]:
        """Find all constructor parameter lists for a class in the project.

        Multi-module aware: scans all ``src/main/java`` roots.
        """
        src_roots = self._find_all_src_roots(calling_file)
        if not src_roots:
            single = project_path / "src" / "main" / "java"
            if single.exists():
                src_roots = [single]
            else:
                return []

        target_filename = f"{class_name}.java"
        constructors = []

        for src_root in src_roots:
            for java_file in src_root.rglob(target_filename):
                if java_file == calling_file:
                    continue
                try:
                    content = java_file.read_text(encoding="utf-8")
                    for m in re.finditer(
                        rf'(?:public|protected|private)?\s*{re.escape(class_name)}\s*\(([^)]*)\)\s*(?:throws\s+[\w,\s]+)?\s*\{{',
                        content
                    ):
                        constructors.append(m.group(1).strip())
                except Exception:
                    continue

        if not constructors:
            constructors.append("")

        return constructors

    # =========================================================================
    # HEALER: Non-static context — ClassName.method() -> field.method()
    # =========================================================================

    def _heal_non_static_context(self, error: Dict[str, Any],
                                  file_path: Path) -> Optional[HealingAction]:
        """Fix non-static method referenced from a static context."""
        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.split("\n")
            line_num = error.get("line", 0) - 1
            if line_num < 0 or line_num >= len(lines):
                return None

            original_line = lines[line_num]
            message = error.get("message", "")

            method_match = re.search(r"non-static method\s+(\w+)\(", message)
            if not method_match:
                return None
            method_name = method_match.group(1)

            call_match = re.search(
                r"(?<![a-z.])([A-Z][a-zA-Z0-9]+)\." + re.escape(method_name) + r"\(",
                original_line
            )
            if not call_match:
                return None

            class_name = call_match.group(1)
            field_name = class_name[0].lower() + class_name[1:]

            field_match = re.search(
                rf"(?:private|protected)\s+(?:final\s+)?{re.escape(class_name)}\s+(\w+)\b",
                content
            )
            if field_match:
                field_name = field_match.group(1)

            fixed_line = original_line.replace(
                f"{class_name}.{method_name}(", f"{field_name}.{method_name}("
            )
            if fixed_line == original_line:
                return None

            lines[line_num] = fixed_line
            safe_write_text(file_path, "\n".join(lines))

            logger.info(
                f"Gate D: Fixed non-static call {class_name}.{method_name}() -> "
                f"{field_name}.{method_name}() in {file_path.name}:{line_num + 1}"
            )
            return HealingAction(
                action_type="non_static_context_fix",
                file_path=str(file_path),
                line_number=line_num + 1,
                original_code=original_line.strip(),
                fixed_code=fixed_line.strip(),
                description=f"Changed static call {class_name}.{method_name}() to {field_name}.{method_name}()",
                success=True,
            )
        except Exception as e:
            logger.warning(f"Gate D: Failed to heal non-static context: {e}")
            return None

    # =========================================================================
    # HEALER: Expression Error (keyword-as-receiver, bare expressions, etc.)
    # =========================================================================

    def _heal_expression_error(self, error: Dict[str, Any], file_path: Path) -> Optional[HealingAction]:
        """Heal expression-level syntax errors.

        Handles:
        - "not a statement" — bare expression without assignment or call
        - "illegal start of expression/type" — stray keyword, keyword-as-receiver
        - "<identifier> expected" — missing variable name after a type
        - "reached end of file while parsing" — delegates to brace healer
        """
        message = error.get("message", "")
        line_num = error.get("line", 0)

        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.split("\n")

            if "reached end of file while parsing" in message:
                return self._heal_brace_imbalance(error, file_path)

            if line_num < 1 or line_num > len(lines):
                return None

            line_idx = line_num - 1
            original_line = lines[line_idx]
            stripped = original_line.strip()

            # "not a statement"
            if "not a statement" in message:
                if re.match(r'^\s*(\*|/\*\*|@\w+)', stripped):
                    logger.info(
                        f"Gate D: Skipping 'not a statement' fix on Javadoc/annotation "
                        f"at {file_path.name}:{line_num}: {stripped[:60]}"
                    )
                    return None

                if re.match(r'^[\w.]+\s*;?\s*$', stripped):
                    if line_idx > 0:
                        prev_idx = line_idx - 1
                        while prev_idx >= 0 and lines[prev_idx].strip().startswith('//'):
                            prev_idx -= 1
                        if prev_idx >= 0:
                            prev_stripped = lines[prev_idx].strip()
                            if (prev_stripped
                                    and not prev_stripped.endswith(';')
                                    and not prev_stripped.endswith('{')
                                    and not prev_stripped.endswith('}')
                                    and not prev_stripped.endswith('*/')
                                    and not prev_stripped.startswith('//')
                                    and not prev_stripped.startswith('*')
                                    and not re.match(r'^(if|for|while|else|try|catch|finally)\b', prev_stripped)):
                                prev_indent = re.match(r'(\s*)', lines[prev_idx]).group(1)
                                lines[prev_idx] = f"{prev_indent}// GATE-D: removed truncated LLM output: {prev_stripped}"
                                logger.info(
                                    f"Gate D: Also commenting truncated predecessor at "
                                    f"{file_path.name}:{prev_idx + 1}: {prev_stripped[:60]}"
                                )

                    lines[line_idx] = original_line.replace(
                        stripped, f"// GATE-D: removed bare expression: {stripped}"
                    )
                    safe_write_text(file_path, "\n".join(lines))
                    return HealingAction(
                        action_type="fix_expression_error",
                        file_path=str(file_path),
                        line_number=line_num,
                        description=f"Commented out bare expression: {stripped[:60]}",
                        success=True,
                    )

            # "illegal start of expression" / "illegal start of type"
            if "illegal start of" in message:
                # Java keyword used as receiver
                java_keywords = {
                    'abstract', 'assert', 'boolean', 'break', 'byte', 'case',
                    'catch', 'char', 'class', 'const', 'continue', 'default',
                    'do', 'double', 'else', 'enum', 'extends', 'final',
                    'finally', 'float', 'for', 'goto', 'if', 'implements',
                    'import', 'instanceof', 'int', 'interface', 'long',
                    'native', 'new', 'package', 'private', 'protected',
                    'public', 'return', 'short', 'static', 'strictfp',
                    'super', 'switch', 'synchronized', 'this', 'throw',
                    'throws', 'transient', 'try', 'void', 'volatile', 'while',
                }
                kw_receiver_match = re.search(
                    r'\b(' + '|'.join(re.escape(k) for k in java_keywords) + r')\.(\w+)\s*\(',
                    stripped,
                )
                if kw_receiver_match:
                    bad_keyword = kw_receiver_match.group(1)
                    called_method = kw_receiver_match.group(2)
                    correct_field = self._find_field_owning_method(
                        file_path, called_method, line_idx
                    )
                    if correct_field:
                        new_line = original_line.replace(
                            f"{bad_keyword}.{called_method}(",
                            f"{correct_field}.{called_method}(",
                        )
                        if new_line != original_line:
                            lines[line_idx] = new_line
                            safe_write_text(file_path, "\n".join(lines))
                            logger.info(
                                f"Gate D: Replaced Java keyword receiver "
                                f"'{bad_keyword}.{called_method}()' -> "
                                f"'{correct_field}.{called_method}()' "
                                f"at {file_path.name}:{line_num}"
                            )
                            return HealingAction(
                                action_type="fix_keyword_receiver",
                                file_path=str(file_path),
                                line_number=line_num,
                                description=(
                                    f"Replaced Java keyword '{bad_keyword}' with "
                                    f"field '{correct_field}' as method receiver"
                                ),
                            )

                # Guard: NEVER strip modifiers from method declarations
                if re.match(
                    r'^\s*(public|private|protected)\s+\w+\s+\w+\s*\(',
                    original_line,
                ):
                    logger.info(
                        f"Gate D: Skipping modifier strip on method declaration "
                        f"at {file_path.name}:{line_num}"
                    )
                    return None

                # Guard: NEVER comment out annotations or Javadoc
                if re.match(r'^\s*@\w+', stripped):
                    logger.info(
                        f"Gate D: Skipping expression fix on annotation "
                        f"at {file_path.name}:{line_num}: {stripped[:60]}"
                    )
                    return None
                if re.match(r'^\s*(/\*\*|\*\s|^\s*\*/)', stripped):
                    logger.info(
                        f"Gate D: Skipping expression fix on Javadoc "
                        f"at {file_path.name}:{line_num}"
                    )
                    return None

                # Stray access modifier inside a method body
                stray_match = re.match(
                    r'^(\s*)(public|private|protected)\s+(public|private|protected|static|final)\s+',
                    original_line,
                )
                if stray_match:
                    indent = stray_match.group(1)
                    rest = original_line[stray_match.end():]
                    lines[line_idx] = f"{indent}{rest}"
                    safe_write_text(file_path, "\n".join(lines))
                    return HealingAction(
                        action_type="fix_expression_error",
                        file_path=str(file_path),
                        line_number=line_num,
                        description=f"Removed stray modifier: {stray_match.group(0).strip()}",
                        success=True,
                    )

            # "<identifier> expected"
            if "identifier" in message.lower() and "expected" in message.lower():
                id_match = re.match(r'^(\s*)([\w<>\[\]]+)\s*;', original_line)
                if id_match:
                    indent = id_match.group(1)
                    type_name = id_match.group(2)
                    var_name = type_name[0].lower() + type_name[1:] if type_name else "value"

                    # Guard: check if this variable name is already declared in scope
                    method_start = self._find_method_start(lines, line_num)
                    scope_start = method_start if method_start is not None else 0
                    already_declared = False
                    for check_idx in range(scope_start, min(line_idx, len(lines))):
                        if re.search(rf'\b{re.escape(type_name)}\s+{re.escape(var_name)}\b', lines[check_idx]):
                            already_declared = True
                            break

                    if already_declared:
                        # Comment out the bare type instead of creating a duplicate
                        lines[line_idx] = f"{indent}// GATE-D: removed bare type (variable '{var_name}' already in scope): {original_line.strip()}"
                        safe_write_text(file_path, "\n".join(lines))
                        return HealingAction(
                            action_type="fix_expression_error",
                            file_path=str(file_path),
                            line_number=line_num,
                            description=f"Commented out bare type '{type_name}' ('{var_name}' already declared)",
                            success=True,
                        )

                    lines[line_idx] = f"{indent}{type_name} {var_name};"
                    safe_write_text(file_path, "\n".join(lines))
                    return HealingAction(
                        action_type="fix_expression_error",
                        file_path=str(file_path),
                        line_number=line_num,
                        description=f"Added missing identifier: {type_name} {var_name}",
                        success=True,
                    )

            logger.info(
                f"Gate D: Expression error not auto-fixable — "
                f"{file_path.name}:{line_num}: {message[:80]}"
            )
        except Exception as e:
            logger.error(f"Gate D: Failed to heal expression error: {e}")

        return None

    def _find_field_owning_method(
        self, file_path: Path, method_name: str, error_line_idx: int
    ) -> Optional[str]:
        """Find the class field whose type likely owns the given method.

        Used when the LLM emits a Java keyword as a receiver
        (e.g. ``for.findByX()``) and we need to figure out which field
        should have been the receiver.
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.splitlines()

            field_re = re.compile(
                r'^\s*(?:private|protected|public)\s+(?:final\s+)?'
                r'([A-Z]\w*(?:<[^>]+>)?)\s+(\w+)\s*;'
            )
            fields: List[Tuple[str, str]] = []
            for line in lines:
                m = field_re.match(line)
                if m:
                    fields.append((m.group(1).split("<", 1)[0], m.group(2)))

            if not fields:
                return None

            src_roots = self._find_all_src_roots(file_path)
            if not src_roots:
                # Fallback: extract from file path directly
                src_marker = "src" + "/" + "main" + "/" + "java"
                path_str = str(file_path).replace("\\", "/")
                src_idx = path_str.find(src_marker)
                if src_idx < 0:
                    return None
                src_roots = [Path(path_str[:src_idx + len(src_marker)])]

            for type_name, field_name in fields:
                for src_root in src_roots:
                    for java_file in src_root.rglob(f"{type_name}.java"):
                        try:
                            cls_content = java_file.read_text(encoding="utf-8")
                            if re.search(rf'\b{re.escape(method_name)}\s*\(', cls_content):
                                logger.info(
                                    f"Gate D: Field '{field_name}' (type {type_name}) "
                                    f"owns method '{method_name}'"
                                )
                                return field_name
                        except Exception:
                            continue

            if method_name.startswith("findBy") or method_name.startswith("save"):
                for type_name, field_name in fields:
                    if type_name.endswith("Repository"):
                        return field_name

        except Exception as e:
            logger.warning(f"Gate D: _find_field_owning_method failed: {e}")

        return None

    # =========================================================================
    # HEALER: Brace Imbalance
    # =========================================================================

    def _heal_brace_imbalance(self, error: Dict[str, Any], file_path: Path) -> Optional[HealingAction]:
        """Fix brace imbalance that causes 'implicitly declared classes' errors.
        
        Walks the file tracking brace depth and removes extra closing braces
        (or appends missing ones).
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            lines = content.split('\n')
            
            def _strip_for_counting(line: str) -> str:
                out = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line)
                out = re.sub(r"'(?:[^'\\]|\\.)*'", "''", out)
                out = re.sub(r'//.*$', '', out)
                return out
            
            stripped_lines = []
            in_block = False
            for line in lines:
                stripped = ''
                j = 0
                while j < len(line):
                    if in_block:
                        end = line.find('*/', j)
                        if end == -1:
                            break
                        in_block = False
                        j = end + 2
                    else:
                        start = line.find('/*', j)
                        if start == -1:
                            stripped += line[j:]
                            break
                        stripped += line[j:start]
                        in_block = True
                        j = start + 2
                stripped_lines.append(_strip_for_counting(stripped))
            
            depth = 0
            bad_close_lines = []
            for i, stripped in enumerate(stripped_lines):
                for ch in stripped:
                    if ch == '{':
                        depth += 1
                    elif ch == '}':
                        depth -= 1
                        if depth < 0:
                            bad_close_lines.append(i)
                            depth = 0
            
            fixes_applied = 0
            
            if bad_close_lines:
                for line_idx in reversed(bad_close_lines):
                    original = lines[line_idx]
                    last_brace = original.rfind('}')
                    if last_brace >= 0:
                        fixed = original[:last_brace] + original[last_brace + 1:]
                        if not fixed.strip():
                            lines.pop(line_idx)
                        else:
                            lines[line_idx] = fixed
                        fixes_applied += 1
            
            # Recount after removals
            in_block = False
            depth = 0
            for line in lines:
                stripped = ''
                j = 0
                while j < len(line):
                    if in_block:
                        end = line.find('*/', j)
                        if end == -1:
                            break
                        in_block = False
                        j = end + 2
                    else:
                        start = line.find('/*', j)
                        if start == -1:
                            stripped += line[j:]
                            break
                        stripped += line[j:start]
                        in_block = True
                        j = start + 2
                stripped = _strip_for_counting(stripped)
                for ch in stripped:
                    if ch == '{':
                        depth += 1
                    elif ch == '}':
                        depth -= 1
            
            if depth > 0:
                lines.extend(['}'] * depth)
                fixes_applied += depth
            
            if fixes_applied > 0:
                safe_write_text(file_path, '\n'.join(lines))
                logger.info(f"Gate D: Fixed brace imbalance in {file_path.name} ({fixes_applied} corrections)")
                return HealingAction(
                    action_type="fix_brace_imbalance",
                    file_path=str(file_path),
                    line_number=error.get("line", 0),
                    description=f"Fixed brace imbalance: {fixes_applied} correction(s)",
                    success=True
                )
            
        except Exception as e:
            logger.error(f"Failed to heal brace imbalance: {e}")
        
        return None

    # =========================================================================
    # HEALER: Unknown / Unclassified Errors
    # =========================================================================

    def _heal_unknown_error(self, error: Dict[str, Any], file_path: Path,
                            project_path: Path) -> Optional[HealingAction]:
        """Attempts generic healing for errors that didn't match any known pattern."""
        message = error.get("message", "")
        logger.info(f"Gate D: Attempting generic healing for UNKNOWN error: {message[:120]}")

        if re.search(r"cannot find symbol.*class\s+\w+", message, re.IGNORECASE):
            return self._heal_missing_import(error, file_path)

        if re.search(r"cannot find symbol.*variable\s+\w+", message, re.IGNORECASE):
            return self._heal_missing_variable(error, file_path)

        if re.search(r"cannot find symbol.*method\s+\w+", message, re.IGNORECASE):
            return self._heal_missing_method(error, file_path, project_path)

        # ── Specific type-mismatch sub-patterns ──
        # Check these BEFORE the generic "incompatible types" re-dispatch,
        # because _heal_type_mismatch may have already returned None for
        # these patterns when called from the main dispatcher.
        if "Optional" in message and "cannot be converted to" in message:
            return self._heal_optional_unwrap(error, file_path, error.get("line", 0))

        if self._is_long_to_integer_mismatch(message):
            if re.search(r'\blong\b', message) and not re.search(r'\bLong\b|java\.lang\.Long', message):
                return self._heal_primitive_long_to_integer(file_path, error.get("line", 0))
            return self._heal_long_to_integer(file_path, error.get("line", 0))

        if re.search(r"void cannot be converted to", message, re.IGNORECASE):
            # void->X is not fixable deterministically — the method call itself
            # is wrong.  Return None so it escalates to LLM.
            logger.info(
                f"Gate D: void->X type mismatch not deterministically fixable — "
                f"escalating. file={file_path.name}, line={error.get('line', '?')}"
            )
            return None

        if re.search(r"incompatible types", message, re.IGNORECASE):
            return self._heal_type_mismatch(error, file_path)

        if re.search(r"constructor\s+\w+.*cannot be applied", message, re.IGNORECASE):
            return self._heal_constructor_error(error, file_path, project_path)

        if re.search(r"(?:';'\s*expected|expected\s*';'|;\s*expected)", message, re.IGNORECASE):
            return self._heal_missing_semicolon(error, file_path)

        if re.search(r"cannot assign a value to final variable", message, re.IGNORECASE):
            return self._heal_final_variable_assignment(error, file_path)

        if re.search(r"(?:not a statement|illegal start of (?:expression|type)|reached end of file|identifier.*expected)", message, re.IGNORECASE):
            return self._heal_expression_error(error, file_path)

        logger.warning(
            f"Gate D: UNKNOWN error could not be healed generically — "
            f"file={file_path.name}, line={error.get('line', '?')}, "
            f"message={message[:100]}"
        )
        return None

    # =========================================================================
    # HEALER: Maven Dependency Resolution Failure
    # =========================================================================

    def _heal_dependency_resolution(
        self, error: Dict[str, Any], project_path: Path
    ) -> Optional[HealingAction]:
        """Heal Maven dependency resolution failures between sibling modules.

        When module A depends on module B but B hasn't been compiled yet (or
        its POM dependency is missing), Maven reports "Could not find artifact".

        Strategy:
        1. Extract the missing artifact and failing module from the error.
        2. Validate and fix missing POM ``<dependency>`` entries via
           ``validate_maven_module_dependencies``.
        3. Reorder ``<modules>`` in the parent POM using topological sort
           so dependencies are built before dependents.
        4. Use Java AST (tree-sitter) to detect cross-module imports for
           accurate dependency graph construction.
        """
        message = error.get("message", "")

        # Extract missing artifact ID
        missing_artifact = self._extract_missing_artifact(message)
        # Extract failing module
        failing_module = self._extract_failing_module(message)

        logger.info(
            "Gate D: Dependency resolution failure — missing=%s, failing=%s",
            missing_artifact, failing_module,
        )

        parent_pom = project_path / "pom.xml"
        if not parent_pom.is_file():
            logger.warning("Gate D: No parent pom.xml found at %s", project_path)
            return None

        actions_taken = []

        # Step 1: Fix missing POM dependencies via the validator
        try:
            from core.maven_module_dependency_validator import (
                validate_maven_module_dependencies,
                _add_dependency_to_pom,
                _parse_pom_modules,
                _parse_pom_dependencies,
                _build_package_to_module_map,
            )

            group_id = self._group_id
            if not group_id:
                from core.maven_module_dependency_validator import _read_pom_group_id
                group_id = _read_pom_group_id(parent_pom) or ""

            report = validate_maven_module_dependencies(
                project_path, group_id, fix_missing_deps=True,
            )
            if report.get("fixes_applied"):
                for fix in report["fixes_applied"]:
                    actions_taken.append(fix)
                    logger.info("Gate D: %s", fix)

        except Exception as exc:
            logger.warning("Gate D: Maven module validation failed: %s", exc)

        # Step 2: Reorder parent POM modules via topological sort
        try:
            reordered = self._reorder_parent_pom_modules(project_path, group_id)
            if reordered:
                actions_taken.append("Reordered parent POM <modules> by dependency graph")
        except Exception as exc:
            logger.warning("Gate D: Parent POM reorder failed: %s", exc)

        if not actions_taken:
            # Check if the missing module has no source code (not yet converted)
            # or is not in the reactor at all.  In either case, REMOVE the
            # dependency from the failing module's POM rather than trying to
            # add it — Maven cannot resolve it and the error will persist.
            if missing_artifact and failing_module:
                missing_mod_dir = project_path / missing_artifact
                missing_has_source = (
                    (missing_mod_dir / "src" / "main" / "java").exists()
                    and any((missing_mod_dir / "src" / "main" / "java").rglob("*.java"))
                )

                # Also check if the module is in the reactor (parent POM
                # <modules>).  Even with source, a module outside the reactor
                # cannot be resolved by Maven when using -pl/-am.
                in_reactor = True
                try:
                    from core.maven_module_dependency_validator import _parse_pom_modules
                    reactor_modules = _parse_pom_modules(parent_pom)
                    in_reactor = missing_artifact in reactor_modules
                except Exception:
                    pass

                should_remove = not missing_has_source or not in_reactor

                if should_remove:
                    reason = (
                        "not in reactor" if not in_reactor
                        else "callee has no source code"
                    )
                    removed = self._remove_dependency_from_pom(
                        project_path / failing_module / "pom.xml",
                        missing_artifact,
                    )
                    if removed:
                        actions_taken.append(
                            f"Removed dependency on unresolvable module '{missing_artifact}' "
                            f"from '{failing_module}/pom.xml' ({reason})"
                        )
                        logger.info(
                            "Gate D: Removed dependency on unresolvable module '%s' "
                            "from '%s' (%s)",
                            missing_artifact,
                            failing_module,
                            reason,
                        )
                else:
                    # Module has source and is in the reactor — try adding
                    # the dependency (may have been removed accidentally).
                    try:
                        from core.maven_module_dependency_validator import _add_dependency_to_pom
                        pom_path = project_path / failing_module / "pom.xml"
                        if pom_path.is_file():
                            group_id = self._group_id or ""
                            added = _add_dependency_to_pom(pom_path, group_id, missing_artifact)
                            if added:
                                actions_taken.append(
                                    f"Added <dependency> on '{missing_artifact}' to '{failing_module}/pom.xml'"
                                )
                    except Exception as exc:
                        logger.warning("Gate D: Direct POM dep addition failed: %s", exc)

        if actions_taken:
            desc = "; ".join(actions_taken)
            return HealingAction(
                action_type="fix_dependency_resolution",
                file_path=str(parent_pom),
                line_number=0,
                description=desc,
                success=True,
            )

        logger.warning(
            "Gate D: Could not heal dependency resolution error: %s",
            message[:120],
        )
        return None

    @staticmethod
    def _extract_missing_artifact(message: str) -> Optional[str]:
        """Extract the missing artifact ID from a Maven dependency error."""
        # "Could not find artifact com.company.cobolconversion:DATECALC-module:jar:1.0.0-SNAPSHOT"
        m = re.search(r"Could not find artifact\s+[\w.]+:([\w-]+):", message)
        if m:
            return m.group(1)
        # "dependency: com.company.cobolconversion:DATECALC-module:jar:1.0.0-SNAPSHOT"
        m = re.search(r"dependency:\s*[\w.]+:([\w-]+):", message)
        if m:
            return m.group(1)
        # "The POM for com.company.cobolconversion:DATECALC-module:jar:1.0.0-SNAPSHOT is missing"
        m = re.search(r"POM for\s+[\w.]+:([\w-]+):", message)
        if m:
            return m.group(1)
        return None

    @staticmethod
    def _extract_failing_module(message: str) -> Optional[str]:
        """Extract the failing module name from a Maven dependency error."""
        # "Failed to execute goal on project DATEDAYS-module:"
        m = re.search(r"on project\s+([\w-]+)", message)
        if m:
            return m.group(1)
        # "Could not resolve dependencies for project ...:(MODULE):jar:"
        m = re.search(r"dependencies for project\s+[\w.]+:([\w-]+):", message)
        if m:
            return m.group(1)
        return None

    @staticmethod
    def _remove_dependency_from_pom(pom_path: Path, artifact_id: str) -> bool:
        """Remove a ``<dependency>`` with the given artifactId from a POM file.

        Used when a callee module hasn't been converted yet — keeping the
        dependency causes Maven "Could not find artifact" failures that block
        the entire compilation pipeline.
        """
        if not pom_path.is_file():
            return False
        try:
            import xml.etree.ElementTree as ET

            ns = {"m": "http://maven.apache.org/POM/4.0.0"}
            tree = ET.parse(pom_path)
            root = tree.getroot()

            deps_el = root.find("m:dependencies", ns) or root.find("dependencies")
            if deps_el is None:
                return False

            removed = False
            for dep in list(deps_el):
                aid_el = dep.find("m:artifactId", ns) or dep.find("artifactId")
                if aid_el is not None and (aid_el.text or "").strip() == artifact_id:
                    deps_el.remove(dep)
                    removed = True

            if removed:
                # Preserve XML declaration and namespace
                ET.indent(tree, space="    ")
                tree.write(str(pom_path), xml_declaration=True, encoding="UTF-8")
                logger.info(
                    "Gate D: Removed <dependency> on '%s' from %s",
                    artifact_id,
                    pom_path,
                )
            return removed
        except Exception as exc:
            logger.warning(
                "Gate D: Failed to remove dependency '%s' from %s: %s",
                artifact_id,
                pom_path,
                exc,
            )
            return False

    def _reorder_parent_pom_modules(
        self, project_path: Path, group_id: str
    ) -> bool:
        """Topologically sort ``<modules>`` in the parent POM based on
        actual inter-module dependencies (POM deps + Java import analysis).

        Uses tree-sitter Java AST when available for accurate import detection.

        Returns True if the parent POM was modified.
        """
        parent_pom = project_path / "pom.xml"
        if not parent_pom.is_file():
            return False

        try:
            from core.maven_module_dependency_validator import (
                _parse_pom_modules,
                _parse_pom_dependencies,
                _build_package_to_module_map,
                _extract_java_imports,
            )
        except ImportError:
            return False

        declared_modules = _parse_pom_modules(parent_pom)
        if len(declared_modules) < 2:
            return False

        # Build dependency graph: module -> set of modules it depends on
        dep_graph: Dict[str, set] = {m: set() for m in declared_modules}

        # From POM <dependency> declarations
        for mod in declared_modules:
            child_pom = project_path / mod / "pom.xml"
            if child_pom.is_file():
                deps = _parse_pom_dependencies(child_pom, group_id)
                for dep in deps:
                    if dep in dep_graph:
                        dep_graph[mod].add(dep)

        # From Java imports (AST-based cross-module detection)
        pkg_to_mod = _build_package_to_module_map(project_path, declared_modules)
        for mod in declared_modules:
            java_root = project_path / mod / "src" / "main" / "java"
            if not java_root.is_dir():
                continue
            for java_file in java_root.rglob("*.java"):
                try:
                    imports = _extract_java_imports(java_file)
                    for imp in imports:
                        pkg = imp.rsplit(".", 1)[0] if "." in imp else imp
                        owner = pkg_to_mod.get(pkg)
                        if owner and owner != mod and owner in dep_graph:
                            dep_graph[mod].add(owner)
                except Exception:
                    continue

        # Topological sort (Kahn's algorithm)
        sorted_modules = self._topological_sort(declared_modules, dep_graph)
        if sorted_modules is None:
            logger.warning("Gate D: Circular dependency detected — cannot reorder modules")
            return False

        if sorted_modules == declared_modules:
            return False  # Already in correct order

        # Rewrite parent POM with new module order
        pom_text = parent_pom.read_text(encoding="utf-8")
        new_pom = self._rewrite_pom_module_order(pom_text, sorted_modules)
        if new_pom and new_pom != pom_text:
            safe_write_text(parent_pom, new_pom)
            logger.info(
                "Gate D: Reordered parent POM modules: %s",
                " → ".join(sorted_modules),
            )
            return True

        return False

    @staticmethod
    def _topological_sort(
        modules: List[str], dep_graph: Dict[str, set]
    ) -> Optional[List[str]]:
        """Kahn's algorithm for topological sort. Returns None on cycle."""
        in_degree = {m: 0 for m in modules}
        for mod, deps in dep_graph.items():
            for dep in deps:
                if dep in in_degree:
                    in_degree[mod] = in_degree.get(mod, 0)  # ensure key exists

        # Recompute in-degree from reverse perspective
        in_degree = {m: 0 for m in modules}
        for mod, deps in dep_graph.items():
            for dep in deps:
                if dep in in_degree:
                    pass  # dep must come before mod
        # Build adjacency: dep -> [modules that depend on dep]
        adj: Dict[str, List[str]] = {m: [] for m in modules}
        in_deg: Dict[str, int] = {m: 0 for m in modules}
        for mod, deps in dep_graph.items():
            for dep in deps:
                if dep in adj:
                    adj[dep].append(mod)
                    in_deg[mod] += 1

        queue = [m for m in modules if in_deg[m] == 0]
        # Stable sort: process in original order among zero-in-degree nodes
        queue.sort(key=lambda m: modules.index(m))
        result = []

        while queue:
            node = queue.pop(0)
            result.append(node)
            for neighbor in sorted(adj[node], key=lambda m: modules.index(m)):
                in_deg[neighbor] -= 1
                if in_deg[neighbor] == 0:
                    queue.append(neighbor)
            queue.sort(key=lambda m: modules.index(m))

        if len(result) != len(modules):
            return None  # Cycle detected
        return result

    @staticmethod
    def _rewrite_pom_module_order(pom_text: str, ordered_modules: List[str]) -> Optional[str]:
        """Replace the ``<modules>`` block in a parent POM with the given order."""
        modules_re = re.compile(
            r"(<modules>\s*\n)(.*?)([ \t]*</modules>)",
            re.DOTALL,
        )
        match = modules_re.search(pom_text)
        if not match:
            return None

        # Detect indentation from existing module lines
        existing_block = match.group(2)
        indent = "        "
        for line in existing_block.splitlines():
            stripped = line.strip()
            if stripped.startswith("<module>"):
                indent = line[: len(line) - len(line.lstrip())]
                break

        new_block = "\n".join(
            f"{indent}<module>{mod}</module>" for mod in ordered_modules
        ) + "\n"

        return pom_text[: match.start(2)] + new_block + pom_text[match.end(2):]
