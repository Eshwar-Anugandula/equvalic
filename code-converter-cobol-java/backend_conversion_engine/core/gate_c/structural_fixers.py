"""
Gate C — Structural Compilation Error Fixes.

Handles:
  - Missing imports and package declarations
  - Missing class definitions and DAO/Utils stub generation
  - Domain class generation from blueprint
  - Package structure issues
  - Structural visibility issues (Phase 1-2)
  - Final cleanup issues (Phase 5)
  - Duplicate variable fixes
  - Unused import removal
  - Logger class name mismatch fixes
  - Malformed Java structure fixes
  - Missing variable declarations

Methods are extracted from the original AutomaticTypeConsistencyEngine and
called by the engine via delegation.
"""

import re
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Set, TYPE_CHECKING

if TYPE_CHECKING:
    from .engine import AutomaticTypeConsistencyEngine

logger = logging.getLogger(__name__)

# ── Tree-sitter availability check (lazy, one-time) ─────────────────────────
_TS_AVAILABLE: Optional[bool] = None
_JAVA_LANGUAGE = None

def _ensure_treesitter():
    """Lazy-load tree-sitter-java.  Returns True if available."""
    global _TS_AVAILABLE, _JAVA_LANGUAGE
    if _TS_AVAILABLE is not None:
        return _TS_AVAILABLE
    try:
        import tree_sitter_java as _tsjava
        from tree_sitter import Language as _Lang
        _JAVA_LANGUAGE = _Lang(_tsjava.language(), "java")
        _TS_AVAILABLE = True
    except Exception:
        _TS_AVAILABLE = False
    return _TS_AVAILABLE


def _find_truncated_block_end(lines: List[str], start: int) -> Optional[int]:
    """Find the end of a multi-line truncated block starting at ``start``.

    A truncated block is 1-3 lines of code that represent the LLM's first
    (incomplete) attempt, followed by the complete version.  The block is
    identified by finding a "retry" line within the next 1-4 lines that
    starts with the same method call or statement but is longer/complete.

    Returns the index of the last line of the truncated block (inclusive),
    or None if no truncated block is detected.
    """
    cur = lines[start].strip().rstrip(';').strip()
    if not cur or len(cur) < 5:
        return None

    # Never treat import/package/annotation/class/field declarations as truncated blocks
    _SKIP_KEYWORDS = {
        'import', 'package', 'class', 'interface', 'enum', 'public',
        'private', 'protected', 'static', 'final', 'abstract', 'return',
        'throw', 'try', 'catch', 'finally', 'for', 'while', 'do',
        'switch', 'case', 'break', 'continue', 'new', 'this', 'super',
    }

    # Extract the "signature" of this line: the method call or assignment target
    cur_sig = re.split(r'[\s(]', cur, maxsplit=1)[0]
    if not cur_sig:
        return None

    # Skip lines whose leading token is a Java keyword or annotation
    if cur_sig in _SKIP_KEYWORDS or cur_sig.startswith('@'):
        return None

    # Also extract method-after-dot for renamed-prefix matching
    cur_dot_method = ''
    if '.' in cur_sig:
        cur_dot_method = cur_sig.split('.', 1)[1]

    # Scan ahead 1-4 lines for a retry
    for gap in range(1, 5):
        retry_idx = start + gap
        if retry_idx >= len(lines):
            break
        retry = lines[retry_idx].strip().rstrip(';').strip()
        if not retry:
            continue  # skip blank lines in the gap

        retry_sig = re.split(r'[\s(]', retry, maxsplit=1)[0]
        retry_dot_method = ''
        if '.' in retry_sig:
            retry_dot_method = retry_sig.split('.', 1)[1]

        # Match: same leading token, or same method-after-dot
        same_lead = (cur_sig and cur_sig == retry_sig)
        same_method = (cur_dot_method and cur_dot_method == retry_dot_method
                       and cur_dot_method not in ('', 'get', 'set', 'is'))

        if (same_lead or same_method) and len(retry) > len(cur):
            # Found a retry — the truncated block is lines[start..retry_idx-1]
            # But only if the intermediate lines are also truncated/blank
            all_intermediate_ok = True
            for mid in range(start + 1, retry_idx):
                mid_s = lines[mid].strip()
                if mid_s and not mid_s.startswith('//'):
                    # Check it's also short/truncated or a blank
                    if len(mid_s) > 100:
                        all_intermediate_ok = False
                        break
            if all_intermediate_ok:
                return retry_idx - 1

    return None


class StructuralFixers:
    """Structural compilation error fixes for Gate C."""

    def __init__(self, engine: "AutomaticTypeConsistencyEngine"):
        self.engine = engine

    # ------------------------------------------------------------------
    # Phase 1-2: Structural Visibility
    # ------------------------------------------------------------------
    def fix_structural_visibility_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Phase 1-2: Fix structural visibility issues (imports, packages, missing classes, CICS repos)."""
        fixes: List[Dict[str, Any]] = []
        # PRIORITY: Repair broken method boundaries FIRST — missing method closing
        # braces cause cascading "illegal start of expression" / "not a statement"
        # errors that masquerade as other error families.  Fixing boundaries first
        # gives all subsequent fixers a structurally valid file to work with.
        fixes.extend(self._repair_method_boundaries(project_path, errors))
        fixes.extend(self.engine._fix_missing_imports_and_packages(project_path, errors))
        fixes.extend(self.engine._fix_package_structure_issues(project_path, errors))
        fixes.extend(self.engine._generate_missing_classes_from_registry(project_path, errors))
        fixes.extend(self.engine._fix_type_mismatches(project_path, errors))
        # CICS repository errors are structural (static calls, missing types, wrong class names)
        fixes.extend(self.engine._cics.fix_cics_repository_errors(project_path, errors))
        # Unreachable statement errors (code after return/throw)
        fixes.extend(self._fix_unreachable_statements(project_path, errors))
        # Fix 88-level method calls on wrong entity (workingStorage.isXxx -> subEntity.isXxx)
        fixes.extend(self._fix_88_level_method_on_wrong_entity(project_path, errors))
        # Run self-import removal and parameter shadowing removal every iteration
        # (LLM code generation can re-introduce these patterns after Gate A prevents them)
        fixes.extend(self._run_per_iteration_structural_cleanup(project_path))
        return fixes

    # ------------------------------------------------------------------
    # Phase 5: Final Cleanup
    # ------------------------------------------------------------------
    def fix_final_cleanup_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Phase 5: Fix final cleanup issues (duplicate variables, unused imports)."""
        fixes: List[Dict[str, Any]] = []
        fixes.extend(self.engine._fix_duplicate_variables(project_path, errors))
        fixes.extend(self.engine._remove_unused_imports(project_path, errors))
        fixes.extend(self.engine._fix_type_mismatches_with_enhanced_patterns(project_path, errors))
        # Run self-import removal and parameter shadowing removal every iteration
        fixes.extend(self._run_per_iteration_structural_cleanup(project_path))
        return fixes

    # ------------------------------------------------------------------
    # Unreachable statement fixes
    # ------------------------------------------------------------------
    def _fix_unreachable_statements(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove unreachable code after return/throw/break/continue statements.

        The javac error ``unreachable statement`` means there is code after a
        control-flow terminator (return, throw, break, continue) inside the
        same block.  The fix removes the unreachable line(s) up to the next
        closing brace at the same or lower nesting depth.
        """
        try:
            from ...utils.path_utils import safe_read_text, safe_write_text
        except (ImportError, ValueError):
            from utils.path_utils import safe_read_text, safe_write_text

        # Collect unreachable-statement errors grouped by file
        unreachable_errors: Dict[str, List[int]] = {}
        for error in errors:
            msg = error.get("message", "")
            if "unreachable statement" not in msg:
                continue
            file_path = error.get("file", "")
            line_num = error.get("line", 0)
            if file_path and line_num > 0:
                unreachable_errors.setdefault(file_path, []).append(line_num)

        if not unreachable_errors:
            return []

        fixes: List[Dict[str, Any]] = []

        for file_path, error_lines in unreachable_errors.items():
            # Resolve to actual file on disk
            resolved = self._resolve_file(project_path, file_path)
            if not resolved or not resolved.exists():
                continue

            try:
                content = safe_read_text(resolved)
                lines = content.split('\n')
                lines_to_remove: set = set()

                for err_line in sorted(error_lines):
                    idx = err_line - 1  # 0-based
                    if idx < 0 or idx >= len(lines):
                        continue

                    # Walk backwards to find the terminator (return/throw/break/continue)
                    # that makes this line unreachable — just for logging.
                    # Then walk forward from the unreachable line, removing lines
                    # until we hit a closing brace at the same or lower depth.
                    depth = 0
                    for rm_idx in range(idx, len(lines)):
                        stripped = lines[rm_idx].strip()
                        # Track brace depth changes on this line
                        depth += stripped.count('{') - stripped.count('}')
                        if depth < 0:
                            # We've hit the closing brace of the enclosing block — stop
                            break
                        lines_to_remove.add(rm_idx)

                if not lines_to_remove:
                    continue

                # Remove lines in reverse order to preserve indices
                new_lines = [l for i, l in enumerate(lines) if i not in lines_to_remove]
                safe_write_text(resolved, '\n'.join(new_lines))

                fixes.append({
                    "file": str(resolved),
                    "fix_type": "unreachable_statement_removal",
                    "description": f"Removed {len(lines_to_remove)} unreachable line(s) at line(s) {sorted(error_lines)}",
                })
                logger.info(f"✅ Fixed unreachable statement in {resolved.name}: removed {len(lines_to_remove)} line(s)")

            except Exception as e:
                logger.debug(f"Failed to fix unreachable statement in {file_path}: {e}")

        return fixes

    def _resolve_file(self, project_path: Path, file_path: str) -> Optional[Path]:
        """Resolve a file path from a compilation error to an actual Path on disk."""
        import os
        # Normalize Maven's /C:/path format on Windows
        if file_path.startswith('/') and len(file_path) > 2 and file_path[2] == ':':
            file_path = file_path[1:]
        p = Path(file_path)
        if p.is_absolute() and p.exists():
            return p
        # Try relative to project
        candidate = project_path / file_path
        if candidate.exists():
            return candidate
        # Try searching by filename
        name = Path(file_path).name
        matches = list(project_path.rglob(name))
        if len(matches) == 1:
            return matches[0]
        return None

    # ------------------------------------------------------------------
    # Per-iteration structural cleanup (runs in every Gate C iteration)
    # ------------------------------------------------------------------
    def _run_per_iteration_structural_cleanup(self, project_path: Path) -> List[Dict[str, Any]]:
        """Remove self-imports and parameter-shadowing declarations from all Java files.
        
        These patterns can be re-introduced by the LLM code generator (Gate B.1)
        after Gate A's template correctly prevents them.  Running this cleanup
        in every Gate C iteration ensures they are always removed.
        """
        try:
            from ...utils.path_utils import safe_read_text, safe_write_text
        except (ImportError, ValueError):
            from utils.path_utils import safe_read_text, safe_write_text

        fixes: List[Dict[str, Any]] = []
        java_files = list(project_path.rglob("*.java"))

        for java_file in java_files:
            try:
                content = safe_read_text(java_file)
                lines = content.split('\n')
                file_fixes: List[Dict[str, Any]] = []

                # Remove self-imports
                self_import_fixes = self.engine._remove_self_imports(lines, java_file)
                file_fixes.extend(self_import_fixes)

                # Remove parameter-shadowing declarations
                shadow_fixes = self.engine._remove_parameter_shadowing_declarations(lines, java_file)
                file_fixes.extend(shadow_fixes)

                if file_fixes:
                    safe_write_text(java_file, '\n'.join(lines))
                    for fix in file_fixes:
                        fix["file"] = str(java_file)
                    fixes.extend(file_fixes)
            except Exception as e:
                logger.debug(f"Per-iteration cleanup failed for {java_file.name}: {e}")

        if fixes:
            logger.info(f"✅ Per-iteration cleanup: {len(fixes)} fix(es) across {len(java_files)} files")
        return fixes

    # ------------------------------------------------------------------
    # Structural issues (pre-compilation)
    # ------------------------------------------------------------------
    def fix_structural_issues(self, project_path: Path) -> List[Dict[str, Any]]:
        """Fix structural issues in generated Java code (pre-compilation)."""
        return self.engine._fix_structural_issues(project_path)

    # ------------------------------------------------------------------
    # Logger class name mismatches
    # ------------------------------------------------------------------
    def fix_logger_class_name_mismatches(self, project_path: Path) -> int:
        """Fix logger class name mismatches across the project."""
        return self.engine._fix_logger_class_name_mismatches(project_path)

    # ------------------------------------------------------------------
    # 88-level method on wrong entity
    # ------------------------------------------------------------------
    def _fix_88_level_method_on_wrong_entity(
        self, project_path: Path, errors: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Fix 'cannot find symbol: method isXxx()' when the 88-level boolean
        method is called on the wrong entity (e.g., workingStorage.isActionInquiry()
        but isActionInquiry() lives on inventoryMapDataRecord).

        Strategy:
        1. Filter errors for 'cannot find symbol: method isXxx'
        2. Scan other .java files in the project for that method
        3. Find the class that HAS the method
        4. In the error file, find the field of that class type
        5. Rewrite the call to use the correct field
        """
        try:
            from ...utils.path_utils import safe_read_text, safe_write_text, safe_exists
        except (ImportError, ValueError):
            try:
                from utils.path_utils import safe_read_text, safe_write_text, safe_exists
            except ImportError:
                return []

        # Filter for 'cannot find symbol: method isXxx' errors
        method_errors = [
            e for e in errors
            if "cannot find symbol" in e.get("message", "")
            and "method" in e.get("message", "")
            and re.search(r'method\s+is[A-Z]\w+\(', e.get("message", ""))
        ]
        if not method_errors:
            return []

        fixes = []

        # Build a map: method_name -> class_name by scanning domain .java files
        method_to_class: Dict[str, str] = {}
        src_dir = project_path / "src"
        search_root = src_dir if src_dir.is_dir() else project_path
        for java_file in search_root.rglob("*.java"):
            if "domain" not in str(java_file) and "dto" not in str(java_file):
                continue
            try:
                content = safe_read_text(java_file)
                # Extract class name
                cls_match = re.search(r'public\s+class\s+(\w+)', content)
                if not cls_match:
                    continue
                cls_name = cls_match.group(1)
                # Find all boolean isXxx() methods
                for m in re.finditer(r'public\s+boolean\s+(is[A-Z]\w+)\s*\(\)', content):
                    method_to_class[m.group(1)] = cls_name
            except Exception:
                continue

        if not method_to_class:
            return fixes

        # Group errors by file
        errors_by_file: Dict[str, List[Dict[str, Any]]] = {}
        for err in method_errors:
            fpath = err.get("file", "")
            if fpath:
                errors_by_file.setdefault(fpath, []).append(err)

        for fpath, file_errors in errors_by_file.items():
            fp = Path(fpath)
            if not safe_exists(fp):
                continue
            content = safe_read_text(fp)
            original = content

            # Build a map: class_name -> field_name from this file's field declarations
            field_map: Dict[str, str] = {}
            for fm in re.finditer(
                r'private\s+(?:final\s+)?(\w+)\s+(\w+)\s*;', content
            ):
                field_map[fm.group(1)] = fm.group(2)

            for err in file_errors:
                msg = err.get("message", "")
                mm = re.search(r'method\s+(is[A-Z]\w+)\(', msg)
                if not mm:
                    continue
                method_name = mm.group(1)

                # Find which class owns this method
                owner_class = method_to_class.get(method_name)
                if not owner_class:
                    continue

                # Find the field of that class type in this file
                owner_field = field_map.get(owner_class)
                if not owner_field:
                    continue

                # Rewrite all calls: anyVar.isXxx() -> ownerField.isXxx()
                # where anyVar is NOT the owner field
                pattern = r'(\w+)\.' + re.escape(method_name) + r'\(\)'
                def _rewrite(m):
                    caller = m.group(1)
                    if caller == owner_field:
                        return m.group(0)  # Already correct
                    return f'{owner_field}.{method_name}()'

                content = re.sub(pattern, _rewrite, content)

            if content != original:
                safe_write_text(fp, content)
                fixes.append({
                    "type": "88_level_method_routing",
                    "file": fpath,
                    "description": "Rerouted 88-level isXxx() calls to correct entity",
                })
                logger.info(f"[STRUCTURAL] Fixed 88-level method routing in {fp.name}")

        return fixes

    # ------------------------------------------------------------------
    # Method boundary repair
    # ------------------------------------------------------------------
    def _repair_method_boundaries(
        self, project_path: Path, errors: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Repair broken method boundaries caused by missing closing braces.

        The LLM sometimes generates method bodies that don't close properly,
        so the next method's Javadoc/signature appears *inside* the previous
        method's body.  The compiler reports "illegal start of expression"
        on the orphaned method signature line.

        This fixer:
        1. Scans for SYNTAX-family errors in service files.
        2. For each affected file, walks the code tracking brace depth.
        3. Detects method signatures that appear at brace depth > 1
           (i.e. inside another method).
        4. Inserts closing brace(s) before the orphaned method to restore
           proper boundaries.
        5. Unwraps ``// FIXME:`` comment wrappers around Javadoc/annotation
           lines that precede the orphaned method.
        6. Removes truncated duplicate lines (partial LLM output followed
           by the complete version).

        Returns list of fixes applied.
        """
        try:
            from ...utils.path_utils import safe_read_text, safe_write_text, safe_exists
        except (ImportError, ValueError):
            from utils.path_utils import safe_read_text, safe_write_text, safe_exists

        # Only trigger if we have SYNTAX-family errors
        syntax_files: set = set()
        for err in errors:
            msg = err.get("message", "")
            if any(tok in msg for tok in [
                "illegal start of expression", "not a statement",
                "';' expected", "')' or ',' expected",
                "reached end of file",
                "unclosed comment",
                "implicitly declared classes",
                "compact source file",
            ]):
                fpath = err.get("file", "")
                if fpath:
                    syntax_files.add(fpath)

        if not syntax_files:
            return []

        fixes: List[Dict[str, Any]] = []

        for fpath in syntax_files:
            resolved = self._resolve_file(project_path, fpath)
            if not resolved or not resolved.exists():
                continue

            try:
                content = safe_read_text(resolved)
                original = content
                content = self._repair_file_method_boundaries(content)
                if content != original:
                    safe_write_text(resolved, content)
                    fixes.append({
                        "type": "method_boundary_repair",
                        "file": str(resolved),
                        "description": "Repaired broken method boundaries (missing closing braces)",
                    })
                    logger.info(f"[STRUCTURAL] Repaired method boundaries in {resolved.name}")
            except Exception as e:
                logger.warning(f"[STRUCTURAL] Method boundary repair failed for {resolved.name}: {e}")

        return fixes

    def _repair_file_method_boundaries(self, code: str) -> str:
        """Core algorithm: repair method boundaries in a single Java file.

        Walks the file tracking brace depth from the class opening brace.
        When a method signature is found at depth > 1 (inside another method),
        inserts enough closing braces to return to depth 1, then lets the
        new method start cleanly.

        Also:
        - Uses tree-sitter AST to precisely identify and remove garbage
          lines (ERROR nodes that are truncated LLM fragments).
        - Removes orphaned Javadoc fragments (bare `*` lines, truncated
          paragraph names) that appear inside method bodies.
        - Removes bare semicolons and orphaned annotations between braces.
        - Unwraps // FIXME: comment wrappers around Javadoc and annotations
          that precede orphaned methods.
        - Removes truncated duplicate lines and multi-line truncated blocks.
        """
        lines = code.split('\n')

        # ── Pass 0 (AST): Remove garbage lines identified by tree-sitter ─
        lines = self._remove_garbage_via_ast(lines)

        # ── Pass 0a: Close unclosed block comments ────────────────────
        lines = self._close_unclosed_block_comments(lines)

        # ── Pass 0b: Remove bare semicolons and orphaned annotations ──
        lines = self._remove_bare_semicolons_and_orphaned_annotations(lines)

        # ── Pass 0c: Remove truncated duplicate lines ─────────────────
        lines = self._remove_truncated_duplicates(lines)

        # ── Pass 0d: Remove multi-line truncated blocks ───────────────
        lines = self._remove_multiline_truncated_blocks(lines)

        # ── Pass 1: Unwrap FIXME-commented Javadoc/annotations ────────
        lines = self._unwrap_fixme_javadoc(lines)

        # ── Pass 2: Repair method boundaries via brace tracking ───────
        lines = self._insert_missing_method_braces(lines)

        # ── Pass 3: Fix excess/deficit closing braces at end of file ──
        lines = self._fix_excess_closing_braces(lines)

        return '\n'.join(lines)

    @staticmethod
    def _remove_truncated_duplicates(lines: List[str]) -> List[str]:
        """Remove lines that are truncated prefixes of the next line.

        The LLM sometimes emits a truncated first attempt followed by the
        complete version on the next line.  Examples:
            Optional<ProductRecord> re;
            Optional<ProductRecord> result = Optional.empty();
        or:
            c2100ReadProduct(wo);
            c2100ReadProduct(workingStorage, inventoryMapDataRecord);
        or with different variable prefixes (LLM renamed mid-stream):
            invcicsWorkingStorage.setWsQueueItem((CobolMath.add(BigDecimal.
            workingStorage.setWsQueueItem((CobolMath.add(BigDecimal.valueOf(...

        Detection: strip whitespace and trailing semicolons from both lines.
        Extract the leading token (first whitespace-delimited word, or up to
        the first open-paren for method calls).  If the leading tokens match
        and the current line is significantly shorter, remove the current line.
        Also handles the case where the truncated line uses a different
        variable prefix (e.g., ``invcicsWorkingStorage.setFoo`` vs
        ``workingStorage.setFoo``) — we normalize by extracting the method
        call after the dot.

        SAFETY: When the leading token is a Java keyword (``public``,
        ``private``, etc.), the second token must also match.  This prevents
        stripping getter methods that precede longer setter methods in domain
        classes (``public String getX()`` vs ``public void setX(...)``), or
        field declarations whose name is a prefix of the next field
        (``private String wsResp;`` vs ``private String wsResp2;``).
        """
        if len(lines) < 2:
            return lines

        _AMBIGUOUS = {
            'public', 'private', 'protected', 'static', 'final', 'abstract',
            'synchronized', 'volatile', 'transient', 'native', 'strictfp',
        }

        result: List[str] = []
        i = 0
        while i < len(lines):
            if i + 1 < len(lines):
                cur = lines[i].strip().rstrip(';').strip()
                nxt = lines[i + 1].strip().rstrip(';').strip()

                # Skip empty/comment/import/package lines
                if (cur and nxt
                        and not cur.startswith('//')
                        and not nxt.startswith('//')
                        and not cur.startswith('import ')
                        and not cur.startswith('package ')
                        and len(cur) >= 3
                        and len(cur) < len(nxt)):
                    # Extract leading token: first word or up to first '('
                    cur_lead = re.split(r'[\s(]', cur, maxsplit=1)[0]
                    nxt_lead = re.split(r'[\s(]', nxt, maxsplit=1)[0]

                    # When leading token is a Java keyword, require second
                    # token to also match (prevents getter/setter confusion
                    # and field-name-prefix false positives); when second
                    # tokens also match, require third token to match too
                    if cur_lead in _AMBIGUOUS:
                        cur_parts = cur.split(None, 4)
                        nxt_parts = nxt.split(None, 4)
                        if len(cur_parts) >= 2 and len(nxt_parts) >= 2:
                            if cur_parts[1] != nxt_parts[1]:
                                result.append(lines[i])
                                i += 1
                                continue
                            if (len(cur_parts) >= 3 and len(nxt_parts) >= 3
                                    and cur_parts[2] != nxt_parts[2]):
                                result.append(lines[i])
                                i += 1
                                continue
                            # Token 4: field/method name.  Prevents
                            # "private final int resp" from being removed
                            # as a truncated duplicate of "private final int resp2".
                            if (len(cur_parts) >= 4 and len(nxt_parts) >= 4
                                    and cur_parts[3] != nxt_parts[3]):
                                result.append(lines[i])
                                i += 1
                                continue

                    # Same leading token + current is a prefix of next,
                    # OR same leading token + current is much shorter (truncated args)
                    is_prefix = nxt.startswith(cur[:len(cur)])
                    is_truncated_call = (
                        cur_lead and cur_lead == nxt_lead
                        and '(' in cur and '(' in nxt
                        and len(cur) < len(nxt) * 0.8
                    )

                    # Check for different variable prefix but same method call
                    # e.g., "invcicsWorkingStorage.setFoo(..." vs "workingStorage.setFoo(..."
                    is_renamed_prefix = False
                    if '.' in cur_lead and '.' in nxt_lead:
                        cur_method = cur_lead.split('.', 1)[1] if '.' in cur_lead else ''
                        nxt_method = nxt_lead.split('.', 1)[1] if '.' in nxt_lead else ''
                        if (cur_method and cur_method == nxt_method
                                and len(cur) < len(nxt)):
                            is_renamed_prefix = True

                    if cur_lead and cur_lead == nxt_lead and (is_prefix or is_truncated_call):
                        logger.info(
                            f"[STRUCTURAL] Removing truncated duplicate: '{cur}'"
                        )
                        i += 1  # skip the truncated line
                        continue
                    if is_renamed_prefix:
                        logger.info(
                            f"[STRUCTURAL] Removing truncated duplicate (renamed prefix): '{cur}'"
                        )
                        i += 1
                        continue
            result.append(lines[i])
            i += 1
        return result

    @staticmethod
    def _unwrap_fixme_javadoc(lines: List[str]) -> List[str]:
        """Unwrap // FIXME: wrappers around Javadoc, annotations, and method signatures.

        Gate C's previous iterations may have commented out Javadoc and
        annotation lines with ``// FIXME: Syntax error - ...`` or
        ``// FIXME: Illegal expression - ...``.  When these appear
        immediately before a method signature, they need to be restored
        so the method boundary is clean.

        Also handles:
        - FIXME-wrapped method signatures (with or without access modifier)
        - FIXME-wrapped valid code statements (variable.method(...))
        - FIXME-wrapped truncated duplicates (same statement with wrong
          variable prefix, followed by the correct version)
        - Truncated Javadoc/method-signature fragments — removed entirely

        This pass restores valid lines and removes garbage — the subsequent
        brace repair pass will ensure the structure is valid.
        """
        fixme_pattern = re.compile(
            r'^(\s*)// FIXME: (?:Syntax error|Illegal expression) - (.+)'
        )
        result: List[str] = []
        for idx, line in enumerate(lines):
            m = fixme_pattern.match(line)
            if m:
                indent = m.group(1)
                payload = m.group(2).rstrip()
                payload_stripped = payload.rstrip(';').rstrip()

                # Javadoc content: starts with * or */
                if payload_stripped.startswith('*') or payload_stripped.startswith('/**'):
                    result.append(f"{indent}{payload_stripped}")
                    continue
                # Annotation: starts with @
                if payload_stripped.startswith('@'):
                    result.append(f"{indent}{payload_stripped}")
                    continue
                # Method declaration: starts with public/private/protected
                if re.match(r'(public|private|protected)\s+', payload_stripped):
                    result.append(f"{indent}{payload_stripped}")
                    continue

                # Bare method signature without access modifier:
                # e.g., "c4100CalculatePricing(InvcicsWorkingStorage workingStorage, ...)"
                # Detected by: identifier followed by ( with typed parameters
                bare_method_match = re.match(
                    r'(\w+)\s*\(\s*\w+\s+\w+', payload_stripped
                )
                if bare_method_match:
                    method_name = bare_method_match.group(1)
                    # Looks like a method signature — restore with public void
                    # Ensure it has the opening brace
                    sig = payload_stripped
                    if not sig.endswith('{'):
                        sig = sig.rstrip(';').rstrip() + ' {'
                    result.append(f"{indent}public void {sig}")
                    logger.info(f"[STRUCTURAL] Restored bare method signature: '{method_name}'")
                    continue

                # FIXME-wrapped code that is a truncated duplicate of the next line
                # e.g., "if (invcicsWorkingStorage.getWsItemsFound() > 0) {"
                # followed by "if (workingStorage.getWsItemsFound() > 0) {"
                # Check if the next non-blank line is a "retry" of this statement
                is_truncated_fixme = False
                if idx + 1 < len(lines):
                    for lookahead in range(1, 4):
                        if idx + lookahead >= len(lines):
                            break
                        nxt = lines[idx + lookahead].strip()
                        if not nxt or nxt.startswith('//'):
                            continue
                        # Compare: same structure but different variable prefix?
                        # Normalize by removing common COBOL-to-Java prefixes
                        cur_norm = re.sub(r'\b\w*[Ww]orking\w*\.', 'WS.', payload_stripped)
                        nxt_norm = re.sub(r'\b\w*[Ww]orking\w*\.', 'WS.', nxt.rstrip(';').rstrip())
                        if cur_norm == nxt_norm or nxt.startswith(payload_stripped[:20]):
                            is_truncated_fixme = True
                        break

                if is_truncated_fixme:
                    logger.info(f"[STRUCTURAL] Removing FIXME truncated duplicate: '{payload_stripped[:60]}'")
                    continue

                # Valid code statement: variable.method(...) or variable = ...
                if re.match(r'\w+[\.\[]', payload_stripped) or re.match(r'\w+\s*=\s*', payload_stripped):
                    restored = payload_stripped
                    if not restored.endswith('{') and not restored.endswith('}'):
                        restored = restored.rstrip(';') + ';'
                    result.append(f"{indent}{restored}")
                    logger.info(f"[STRUCTURAL] Restored FIXME-wrapped code: '{payload_stripped[:60]}'")
                    continue

                # Truncated Javadoc fragments or truncated method-signature fragments
                # that are clearly not valid code — remove entirely
                if not payload_stripped.startswith('//'):
                    logger.info(f"[STRUCTURAL] Removing FIXME garbage: '{payload_stripped[:60]}'")
                    continue

            result.append(line)
        return result

    # ------------------------------------------------------------------
    # AST-based garbage line removal (tree-sitter)
    # ------------------------------------------------------------------
    @staticmethod
    def _remove_garbage_via_ast(lines: List[str]) -> List[str]:
        """Use tree-sitter to identify and remove garbage lines.

        Parses the Java source with tree-sitter's error-tolerant parser,
        finds ERROR nodes in the AST, and removes lines that are clearly
        garbage fragments from truncated LLM output.

        A line is considered garbage if:
        1. It falls entirely within an ERROR node, AND
        2. It does NOT look like a valid Java construct that was merely
           misplaced (e.g., a method call at wrong brace depth).

        Lines that are valid code at wrong depth are left for the brace
        repair pass to handle.  Only truly unrecoverable fragments are
        removed here.

        Falls back to a no-op if tree-sitter is not available.
        """
        if not _ensure_treesitter():
            return lines

        from tree_sitter import Parser as _Parser

        source = '\n'.join(lines)
        src_bytes = source.encode('utf-8')
        parser = _Parser()
        parser.set_language(_JAVA_LANGUAGE)
        tree = parser.parse(src_bytes)
        root = tree.root_node

        if not root.has_error:
            return lines  # No errors — nothing to do

        # Collect ERROR node ranges: (start_line, end_line, error_text)
        # where lines are 0-indexed
        error_ranges: List[tuple] = []

        def _collect_errors(node):
            if node.type == 'ERROR':
                error_ranges.append((
                    node.start_point[0],
                    node.end_point[0],
                    source[node.start_byte:node.end_byte],
                ))
                return  # Don't recurse into ERROR children
            for child in node.children:
                _collect_errors(child)

        _collect_errors(root)

        if not error_ranges:
            return lines

        # Build set of lines to remove.
        # For each ERROR node, check if the lines it spans are garbage.
        garbage_lines: Set[int] = set()

        # Java keywords that indicate valid (but misplaced) code — don't remove
        _VALID_STARTS = re.compile(
            r'^\s*(?:public|private|protected|static|final|abstract|'
            r'if|else|for|while|do|switch|case|default|break|continue|'
            r'try|catch|finally|throw|return|new|this|super|'
            r'int|long|boolean|double|float|short|byte|char|void|String|'
            r'import|package|class|interface|enum|@)\b'
        )
        # Valid statement: identifier.method(...) or identifier = ...
        _VALID_STMT = re.compile(
            r'^\s*(?:'
            r'[a-zA-Z_]\w*\s*\.\s*[a-zA-Z_]\w*\s*\('  # obj.method(
            r'|[a-zA-Z_]\w*\s*\('                       # method(
            r'|[a-zA-Z_]\w*\s*='                         # var =
            r'|[a-zA-Z_]\w*\s+[a-zA-Z_]\w*\s*='         # Type var =
            r'|[A-Z]\w*<'                                # Generic type: Optional<, List<
            r'|logger\.'                                  # logger.info(
            r'|//\s'                                      # comment
            r'|/\*'                                       # block comment
            r'|\}'                                        # closing brace
            r'|\{'                                        # opening brace
            r')'
        )

        for start_ln, end_ln, error_text in error_ranges:
            # Single-line ERROR nodes
            if start_ln == end_ln:
                line_text = lines[start_ln].strip()
                if not line_text:
                    continue  # blank line — keep

                # Skip if the line looks like valid but misplaced code
                if _VALID_STARTS.match(line_text):
                    continue
                if _VALID_STMT.match(line_text):
                    continue

                # This is a garbage fragment — mark for removal
                garbage_lines.add(start_ln)

            else:
                # Multi-line ERROR: check each line individually
                for ln in range(start_ln, end_ln + 1):
                    if ln >= len(lines):
                        break
                    line_text = lines[ln].strip()
                    if not line_text:
                        continue
                    if _VALID_STARTS.match(line_text):
                        continue
                    if _VALID_STMT.match(line_text):
                        continue
                    garbage_lines.add(ln)

        if not garbage_lines:
            return lines

        result = [line for i, line in enumerate(lines) if i not in garbage_lines]
        logger.info(
            f"[STRUCTURAL/AST] Removed {len(garbage_lines)} garbage line(s) "
            f"identified by tree-sitter ERROR nodes"
        )
        for ln in sorted(garbage_lines):
            logger.debug(f"  Removed L{ln+1}: '{lines[ln].strip()[:60]}'")

        return result

    @staticmethod
    def _close_unclosed_block_comments(lines: List[str]) -> List[str]:
        """Close unclosed block comments (``/*`` or ``/**`` without ``*/``).

        The LLM sometimes truncates output mid-Javadoc, leaving an unclosed
        ``/**`` that causes javac to report "unclosed comment".  Everything
        after the unclosed ``/*`` is swallowed as comment text, which then
        causes cascading "reached end of file" and other errors.

        Strategy: scan for ``/*`` opens and ``*/`` closes.  If we find an
        open without a matching close, insert ``*/`` right after the last
        line of the unclosed comment block (the line before the next code
        line, or at EOF).

        Also handles the degenerate case where a truncated Javadoc block
        has no useful content — removes it entirely.
        """
        if not lines:
            return lines

        result: List[str] = []
        in_block_comment = False
        comment_start_idx = -1
        total_closed = 0

        for i, line in enumerate(lines):
            stripped = line.strip()

            if in_block_comment:
                if '*/' in stripped:
                    # Comment properly closed
                    in_block_comment = False
                    result.append(line)
                    continue

                # Still inside unclosed comment — check if this line looks
                # like code that shouldn't be inside a comment
                # (the LLM forgot to close the comment before code resumed)
                looks_like_code = (
                    stripped.startswith('public ')
                    or stripped.startswith('private ')
                    or stripped.startswith('protected ')
                    or stripped.startswith('@')
                    or stripped.startswith('import ')
                    or stripped.startswith('package ')
                    or (stripped.startswith('return ') and not stripped.startswith('return *'))
                    or stripped.startswith('if (')
                    or stripped.startswith('for (')
                    or stripped.startswith('try {')
                    or stripped.startswith('} catch')
                )

                if looks_like_code:
                    # Close the comment before this code line
                    indent = '    '
                    if result:
                        # Match indent of the comment start
                        prev = lines[comment_start_idx] if comment_start_idx >= 0 else ''
                        indent = prev[:len(prev) - len(prev.lstrip())]
                    result.append(f"{indent} */")
                    in_block_comment = False
                    total_closed += 1
                    logger.info(
                        f"[STRUCTURAL] Closed unclosed block comment "
                        f"(started line {comment_start_idx + 1}) before code at line {i + 1}"
                    )
                    # Fall through to add the current code line normally

                else:
                    result.append(line)
                    continue

            # Not in a block comment — check for comment opens
            if '/*' in stripped and '*/' not in stripped:
                # Opening a block comment that doesn't close on this line
                in_block_comment = True
                comment_start_idx = i

            result.append(line)

        # If we reached EOF still inside a block comment, close it
        if in_block_comment:
            result.append(' */')
            total_closed += 1
            logger.info(
                f"[STRUCTURAL] Closed unclosed block comment at EOF "
                f"(started line {comment_start_idx + 1})"
            )

        if total_closed:
            logger.info(f"[STRUCTURAL] Closed {total_closed} unclosed block comment(s)")

        return result

    @staticmethod
    def _remove_bare_semicolons_and_orphaned_annotations(lines: List[str]) -> List[str]:
        """Remove bare semicolons and orphaned annotations between closing braces.

        The LLM sometimes emits:
          - Bare ``;`` on its own line (from truncated statements)
          - ``@Transactional`` or other annotations orphaned between ``}``
            lines (annotation without a following method signature)

        These cause "illegal start of expression" and "not a statement" errors.
        """
        if not lines:
            return lines

        result: List[str] = []
        i = 0
        while i < len(lines):
            stripped = lines[i].strip()

            # Pattern 1: Bare semicolon on its own line
            if stripped == ';':
                logger.info("[STRUCTURAL] Removing bare semicolon line")
                i += 1
                continue

            # Pattern 2: Orphaned annotation between closing braces
            # e.g., @Transactional sitting between } and } with no method after it
            if re.match(r'^@\w+$', stripped):
                # Look ahead: skip blank lines, check if next non-blank is } or another annotation
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines) and lines[j].strip() == '}':
                    # Annotation followed by closing brace — orphaned, remove it
                    logger.info(f"[STRUCTURAL] Removing orphaned annotation: '{stripped}'")
                    i += 1
                    continue

            result.append(lines[i])
            i += 1

        return result

    @staticmethod
    def _remove_multiline_truncated_blocks(lines: List[str]) -> List[str]:
        """Remove multi-line truncated blocks where the LLM emitted a first
        attempt with a different variable prefix, followed by the complete version.

        Example (2-3 line truncated block):
            c2100ReadProduct(inventoryMapDataRecord, workingStorage);
            if ("N".equals(invcicsWorking));
            <blank>
            c2100ReadProduct(inventoryMapDataRecord, workingStorage);
            if ("N".equals(workingStorage.getWsErrorFlag())) {

        Detection: find a line that looks like a truncated statement (ends
        abruptly, uses a different variable prefix), followed within 1-2
        lines by a complete version of the same logical statement.

        Also handles the pattern where a ``sb = new StringBuilder();``
        or similar short assignment is followed by a blank line and then
        the complete block with the correct variable names.
        """
        if len(lines) < 3:
            return lines

        result: List[str] = []
        i = 0
        while i < len(lines):
            # Look for truncated block pattern: current line is code,
            # next 1-3 lines contain a retry of the same logic
            if i + 2 < len(lines):
                cur = lines[i].strip()
                # Skip comments, blank lines, braces-only, imports, packages
                if (cur and not cur.startswith('//')
                        and not cur.startswith('*')
                        and not cur.startswith('import ')
                        and not cur.startswith('package ')
                        and cur not in ('{', '}', '')):
                    # Check if this line ends abruptly (no closing paren/brace/semicolon
                    # for what should be a complete statement, or ends with just `;`
                    # after a truncated expression)
                    # Look ahead 1-4 lines for a "retry" that starts the same way
                    # but is longer/complete
                    block_end = _find_truncated_block_end(lines, i)
                    if block_end is not None:
                        # Remove lines[i..block_end] (the truncated block)
                        removed_text = ' | '.join(
                            l.strip() for l in lines[i:block_end + 1] if l.strip()
                        )
                        logger.info(
                            f"[STRUCTURAL] Removing multi-line truncated block "
                            f"({block_end - i + 1} lines): '{removed_text[:80]}'"
                        )
                        i = block_end + 1
                        continue

            result.append(lines[i])
            i += 1

        return result

    @staticmethod
    def _fix_excess_closing_braces(lines: List[str]) -> List[str]:
        """Fix excess closing braces at the end of the file.

        The LLM sometimes emits too many ``}`` at the end, or Gate C's
        brace insertion adds extras.  A valid Java file with one public
        class should end with exactly 2 closing braces: one for the last
        method and one for the class.

        This pass counts total braces in the file and removes excess
        closing braces from the end.
        """
        # Count total open and close braces (outside strings/comments)
        total_open = 0
        total_close = 0
        for line in lines:
            s = line.strip()
            if s.startswith('//'):
                continue
            in_string = False
            for j, ch in enumerate(s):
                if in_string:
                    if ch == '\\':
                        continue
                    if ch == '"':
                        in_string = False
                    continue
                if ch == '"':
                    in_string = True
                elif ch == '/' and j + 1 < len(s) and s[j + 1] == '/':
                    break
                elif ch == '{':
                    total_open += 1
                elif ch == '}':
                    total_close += 1

        excess = total_close - total_open
        if excess == 0:
            return lines

        result = list(lines)

        if excess > 0:
            # Too many closing braces — remove from the end
            removed = 0
            while removed < excess and result:
                last = result[-1].strip()
                if last == '}':
                    result.pop()
                    removed += 1
                    logger.info(f"[STRUCTURAL] Removed excess closing brace at end of file ({removed}/{excess})")
                elif last == '':
                    result.pop()  # skip trailing blank lines
                else:
                    break  # stop if we hit non-brace content
        else:
            # Brace deficit: more '{' than '}' — "reached end of file while parsing"
            # Append the missing closing braces at EOF.
            deficit = -excess  # positive number of missing '}'
            # Strip trailing blank lines first so braces land right after code
            while result and result[-1].strip() == '':
                result.pop()
            for i in range(deficit):
                result.append('}')
                logger.info(f"[STRUCTURAL] Appended missing closing brace at EOF ({i+1}/{deficit})")

        return result

    @staticmethod
    def _insert_missing_method_braces(lines: List[str]) -> List[str]:
        """Insert closing braces before method signatures found at wrong depth.

        Walks the file tracking brace depth (depth 0 = outside class,
        depth 1 = class body / between methods, depth 2+ = inside a method).

        When a method signature is found at depth >= 2, it means the
        previous method didn't close properly.  We insert enough ``}``
        lines to bring depth back to 1 before the method signature.

        Method signature patterns detected:
            public <type> <name>(...) {          — standard
            void <name>(...) {                   — missing access modifier
            <name>(Type param, ...) {            — bare signature (no return type)
        optionally preceded by annotations like @Transactional.
        """
        # Regex for method signature with access modifier
        method_sig_re = re.compile(
            r'^\s*(?:@\w+\s+)*(public|private|protected)\s+'
            r'(?:static\s+)?(?:final\s+)?'
            r'\w+(?:<[^>]+>)?\s+\w+\s*\('
        )
        # Regex for bare method signature without access modifier but with
        # return type: e.g., "void c2000ProcessInquiry(...)"
        bare_method_re = re.compile(
            r'^\s*(?:void|int|long|boolean|String|Optional(?:<[^>]+>)?|BigDecimal|List(?:<[^>]+>)?)\s+'
            r'(c\d{4}\w+|[a-z]\w+)\s*\('
        )
        # Regex for bare method signature: just methodName(TypedParam, ...)
        # Must have at least one typed parameter to distinguish from a method call
        bare_name_re = re.compile(
            r'^\s*(c\d{4}\w+)\s*\(\s*[A-Z]\w+\s+\w+'
        )
        # Regex for class declaration
        class_re = re.compile(r'^\s*(?:public\s+)?(?:abstract\s+)?class\s+\w+')

        depth = 0
        class_found = False
        result: List[str] = []
        total_inserted = 0

        for i, line in enumerate(lines):
            stripped = line.strip()

            # Skip empty lines and pure comments for depth tracking purposes
            # but still add them to result
            if not stripped or stripped.startswith('//'):
                result.append(line)
                continue

            # Detect class start
            if not class_found and class_re.match(stripped):
                class_found = True
                # Count braces on this line
                depth += stripped.count('{') - stripped.count('}')
                result.append(line)
                continue

            if not class_found:
                result.append(line)
                continue

            # Check if this line is a method signature at wrong depth
            is_method_sig = (
                method_sig_re.match(stripped)
                or bare_method_re.match(stripped)
                or bare_name_re.match(stripped)
            )
            if depth >= 2 and is_method_sig:
                # We need to close (depth - 1) levels to get back to depth 1
                braces_needed = depth - 1
                indent = "    "  # standard 4-space indent for method closing
                for _ in range(braces_needed):
                    result.append(f"{indent}}}")
                    total_inserted += 1
                depth = 1
                logger.info(
                    f"[STRUCTURAL] Inserted {braces_needed} closing brace(s) "
                    f"before method at line {i + 1}: {stripped[:60]}"
                )

            # Also check for Javadoc start (/**) at wrong depth — this
            # precedes a method and signals the same boundary issue
            if depth >= 2 and stripped.startswith('/**'):
                braces_needed = depth - 1
                indent = "    "
                for _ in range(braces_needed):
                    result.append(f"{indent}}}")
                    total_inserted += 1
                depth = 1
                logger.info(
                    f"[STRUCTURAL] Inserted {braces_needed} closing brace(s) "
                    f"before Javadoc at line {i + 1}"
                )

            # Track brace depth (skip braces inside strings/comments)
            line_depth_delta = 0
            in_string = False
            in_char = False
            j = 0
            while j < len(stripped):
                ch = stripped[j]
                if in_string:
                    if ch == '\\':
                        j += 2
                        continue
                    if ch == '"':
                        in_string = False
                elif in_char:
                    if ch == '\\':
                        j += 2
                        continue
                    if ch == "'":
                        in_char = False
                else:
                    if ch == '"':
                        in_string = True
                    elif ch == "'":
                        in_char = True
                    elif ch == '/' and j + 1 < len(stripped) and stripped[j + 1] == '/':
                        break  # rest is line comment
                    elif ch == '{':
                        line_depth_delta += 1
                    elif ch == '}':
                        line_depth_delta -= 1
                j += 1

            depth += line_depth_delta
            # Safety: depth should never go below 0
            if depth < 0:
                depth = 0

            result.append(line)

        if total_inserted > 0:
            logger.info(
                f"[STRUCTURAL] Method boundary repair: inserted {total_inserted} "
                f"closing brace(s) total"
            )

        return result
