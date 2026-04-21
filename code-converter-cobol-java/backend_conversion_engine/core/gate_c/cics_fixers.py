"""
Gate C — CICS-specific compilation error fixers (Safety Net).

These are defense-in-depth fixes for CICS repository errors that should have
been prevented by the template generator (Gate A) and reviewer (Gate B).

Handles:
  - String->Long conversion (findById -> findByBusinessKey)
  - Static method calls (ClassName.method -> fieldName.method)
  - Missing type declarations in CICS methods
  - Repository class name errors (PascalCase -> camelCase)
  - Local variable shadowing repository fields (pre-pass)
  - Missing repository finder methods (data-driven from repo interface)
  - Wrong variable type from Optional.get() (entity type inference)

All fixes are data-driven — zero hardcoded entity/field names.
"""

import re
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Set

try:
    from ...utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists
except (ImportError, ValueError):
    # Fallback for when backend_engine_cbl_java is on sys.path directly
    from utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists

logger = logging.getLogger(__name__)


class CicsFixers:
    """CICS-specific compilation error fixers for Gate C."""

    # CICS error patterns — match both legacy single-line and merged multi-line formats
    CICS_ERROR_PATTERNS = {
        "cics_string_to_long": r"incompatible types: java\.lang\.String cannot be converted to java\.lang\.Long",
        "cics_string_to_integer": r"incompatible types:.*String cannot be converted to.*Integer|incompatible types:.*String cannot be converted to int",
        "cics_static_method_call": r"non-static method.*cannot be referenced from a static context",
        "cics_missing_type_declaration": r"cannot find symbol.*symbol:\s+variable\s+(\w+).*location:\s+class\s+.*Service",
        "cics_repository_class_name": r"cannot find symbol.*symbol:\s+variable\s+(\w+Repository)",
        "cics_missing_finder_method": r"cannot find symbol.*symbol:\s+method\s+(find\w+)\(",
        "cics_incompatible_entity_to_string": r"incompatible types:.*(?:domain|model|entity)\.\w+\s+cannot be converted to java\.lang\.String",
        "cics_save_type_mismatch": r"method save in interface.*CrudRepository.*cannot be applied to given types",
        "cics_queue_item_number_type": r"incompatible types:.*String cannot be converted to.*int|Integer",
        "cics_missing_queue_service": r"cannot find symbol.*variable\s+cicsQueueService",
        "cics_missing_queue_exception_import": r"cannot find symbol.*class\s+CicsQueueException",
    }

    def __init__(self, find_file_fn):
        """
        Args:
            find_file_fn: callable(project_path, file_path) -> Optional[Path]
                          used to resolve relative error paths to actual files.
        """
        self._find_file = find_file_fn

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def fix_cics_repository_errors(
        self, project_path: Path, errors: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Fix CICS-specific repository compilation errors.

        Runs a two-pass approach:
          1. Pre-pass: remove local variable declarations that shadow class-level
             repository fields (eliminates multiple downstream errors).
          2. Error-driven pass: dispatch each error to the appropriate fixer.
        """
        fixes: List[Dict[str, Any]] = []

        logger.info("🛡️ CICS SAFETY NET: Checking for CICS repository errors...")

        errors_by_file: Dict[str, List[Dict[str, Any]]] = {}
        for error in errors:
            if not isinstance(error, dict) or "file" not in error:
                continue
            errors_by_file.setdefault(error["file"], []).append(error)

        for file_path, file_errors in errors_by_file.items():
            # Process service files AND any file with CICS-pattern errors
            is_service = "service" in file_path.lower()
            has_cics_errors = any(
                re.search(pattern, e.get("message", ""))
                for e in file_errors
                for pattern in self.CICS_ERROR_PATTERNS.values()
            )
            if not is_service and not has_cics_errors:
                continue
            try:
                actual = self._find_file(project_path, file_path)
                if not actual or not safe_exists(actual):
                    continue

                content = safe_read_text(actual)
                lines = content.split("\n")
                modified = False

                # ── PRE-PASS 1: Remove local variables that shadow repository fields ──
                shadow_fixes = self._remove_repository_field_shadows(lines, file_path)
                if shadow_fixes:
                    fixes.extend(shadow_fixes)
                    modified = True

                # ── PRE-PASS 2: Fix wrong variable types (String ← entity) ──
                type_fixes = self._fix_wrong_variable_types(lines, file_path, project_path)
                if type_fixes:
                    fixes.extend(type_fixes)
                    modified = True

                # ── PRE-PASS 3: Replace missing finder methods with available ones ──
                finder_fixes = self._fix_missing_finder_methods(lines, file_path, project_path)
                if finder_fixes:
                    fixes.extend(finder_fixes)
                    modified = True

                # Track cumulative line offset from injections
                line_offset = 0
                # Count lines before processing to detect insertions
                prev_line_count = len(lines)

                # Process errors bottom-to-top so same-line fixes don't
                # interfere, but track offset for injections at file top
                sorted_errors = sorted(
                    file_errors, key=lambda e: e.get("line", 0), reverse=True
                )

                for error in sorted_errors:
                    msg = error.get("message", "")
                    ln = error.get("line", 0)
                    # Adjust for lines inserted by previous injections
                    adjusted_idx = ln - 1 + line_offset

                    fix = None
                    if re.search(self.CICS_ERROR_PATTERNS["cics_string_to_long"], msg):
                        fix = self._fix_string_to_long(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_string_to_integer"], msg):
                        fix = self._fix_string_to_integer(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_static_method_call"], msg):
                        fix = self._fix_static_method_call(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_repository_class_name"], msg):
                        fix = self._fix_repository_class_name(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_missing_type_declaration"], msg):
                        fix = self._fix_missing_type_declaration(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_missing_finder_method"], msg):
                        fix = self._fix_missing_finder_method_error(lines, adjusted_idx, error, project_path)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_incompatible_entity_to_string"], msg):
                        fix = self._fix_entity_to_string(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_save_type_mismatch"], msg):
                        fix = self._fix_save_type_mismatch(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_queue_item_number_type"], msg):
                        fix = self._fix_queue_item_number_type(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_missing_queue_service"], msg):
                        fix = self._fix_missing_queue_service(lines, adjusted_idx, error)
                    elif re.search(self.CICS_ERROR_PATTERNS["cics_missing_queue_exception_import"], msg):
                        fix = self._fix_missing_queue_exception_import(lines, adjusted_idx, error)

                    if fix:
                        fixes.append(fix)
                        modified = True
                        # Update offset if lines were inserted
                        new_line_count = len(lines)
                        line_offset += new_line_count - prev_line_count
                        prev_line_count = new_line_count

                if modified:
                    safe_write_text(actual, "\n".join(lines))
            except Exception as e:
                logger.error(f"❌ CICS SAFETY NET: Failed to fix {file_path}: {e}")

        if fixes:
            logger.warning(
                f"⚠️ CICS SAFETY NET: Applied {len(fixes)} fixes — "
                "these should have been prevented by template generator!"
            )
        else:
            logger.info("✅ CICS SAFETY NET: No CICS repository errors detected")

        return fixes

    # ------------------------------------------------------------------
    # Pre-pass fixers (run before error-driven dispatch)
    # ------------------------------------------------------------------
    def _remove_repository_field_shadows(
        self, lines: List[str], file_path: str
    ) -> List[Dict[str, Any]]:
        """Pre-pass: remove local variable declarations that shadow class-level repository fields.

        Detects patterns like:
            private final CustomerRecordRepository customerRecordRepository;  // class field
            ...
            String customerRecordRepository = null;  // local shadow — REMOVE

        Data-driven: discovers class-level repository fields by scanning the file,
        then removes any local declarations with the same name.
        """
        fixes: List[Dict[str, Any]] = []

        # Step 1: Discover class-level repository fields
        repo_fields: Dict[str, str] = {}  # field_name -> type
        for line in lines:
            m = re.match(
                r"\s+(?:private|protected)\s+(?:final\s+)?(\w+Repository)\s+(\w+)\s*;",
                line,
            )
            if m:
                repo_fields[m.group(2)] = m.group(1)

        if not repo_fields:
            return fixes

        # Step 2: Scan for local variable declarations that shadow those fields
        # Process bottom-to-top so line indices stay valid after removal
        indices_to_remove: List[int] = []
        for i in range(len(lines) - 1, -1, -1):
            stripped = lines[i].strip()
            for field_name in repo_fields:
                # Match: String fieldName = null;  or  Type fieldName = ...;
                shadow_pattern = rf"^\s*\w+\s+{re.escape(field_name)}\s*=\s*"
                if re.match(shadow_pattern, stripped):
                    # Make sure this is NOT the class-level field declaration itself
                    if "private " in stripped or "protected " in stripped or "public " in stripped:
                        continue
                    indices_to_remove.append(i)
                    fixes.append({
                        "file": file_path,
                        "line": i + 1,
                        "type": "cics_shadow_removal",
                        "original": stripped,
                        "fixed": "(removed)",
                        "description": (
                            f"Removed local variable '{field_name}' that shadows "
                            f"class-level repository field ({repo_fields[field_name]})"
                        ),
                    })

        for idx in indices_to_remove:
            lines.pop(idx)

        if fixes:
            logger.info(f"🛡️ CICS PRE-PASS: Removed {len(fixes)} repository field shadow(s)")

        return fixes

    def _fix_wrong_variable_types(
        self, lines: List[str], file_path: str, project_path: Path
    ) -> List[Dict[str, Any]]:
        """Pre-pass: fix local variables typed as String that receive entity objects.

        Detects patterns like:
            Optional<CustomerRecord> existing = repo.findById(x);
            String record = null;
            ...
            record = existing.get();   // incompatible: CustomerRecord -> String

        Data-driven: infers the correct entity type from:
          1. Optional<EntityType> declarations in the same method scope
          2. Repository field type (e.g., CustomerRecordRepository -> CustomerRecord)
        """
        fixes: List[Dict[str, Any]] = []

        # Discover entity types from repository fields
        repo_entity_types: Dict[str, str] = {}  # repo_field -> entity_type
        for line in lines:
            m = re.match(
                r"\s+(?:private|protected)\s+(?:final\s+)?(\w+)Repository\s+(\w+)\s*;",
                line,
            )
            if m:
                repo_entity_types[m.group(2)] = m.group(1)

        # Scan for String variables that receive .get() from Optional<EntityType>
        for i in range(len(lines)):
            stripped = lines[i].strip()

            # Pattern: String varName = null;  (or any initializer)
            decl_match = re.match(r"(\s+)String\s+(\w+)\s*=\s*(.+);", lines[i])
            if not decl_match:
                continue

            indent = decl_match.group(1)
            var_name = decl_match.group(2)
            # Skip if this is a clearly string-typed variable (e.g., custId, name, etc.)
            # Only fix if we find evidence this var receives an entity object downstream

            # Look ahead for: varName = someOptional.get()
            entity_type = None
            for j in range(i + 1, min(i + 20, len(lines))):
                assign_match = re.search(
                    rf"{re.escape(var_name)}\s*=\s*(\w+)\.get\(\)", lines[j]
                )
                if assign_match:
                    optional_var = assign_match.group(1)
                    # Look back from the assignment for Optional<EntityType> optionalVar
                    for k in range(max(0, i - 5), j):
                        opt_match = re.search(
                            rf"Optional<(\w+)>\s+{re.escape(optional_var)}\b", lines[k]
                        )
                        if opt_match:
                            entity_type = opt_match.group(1)
                            break
                    break

            if not entity_type:
                # Try inferring from repo.save(varName) calls downstream
                for j in range(i + 1, min(i + 30, len(lines))):
                    for repo_field, etype in repo_entity_types.items():
                        save_match = re.search(
                            rf"{re.escape(repo_field)}\.save\(\s*{re.escape(var_name)}\s*\)",
                            lines[j],
                        )
                        if save_match:
                            entity_type = etype
                            break
                    if entity_type:
                        break

            if entity_type and entity_type != "String":
                original = lines[i]
                lines[i] = lines[i].replace(f"String {var_name}", f"{entity_type} {var_name}", 1)
                fixes.append({
                    "file": file_path,
                    "line": i + 1,
                    "type": "cics_wrong_variable_type_fix",
                    "original": original.strip(),
                    "fixed": lines[i].strip(),
                    "description": (
                        f"Changed variable '{var_name}' type from String to {entity_type} "
                        f"(receives entity from Optional.get() or repo.save())"
                    ),
                })

        if fixes:
            logger.info(f"🛡️ CICS PRE-PASS: Fixed {len(fixes)} wrong variable type(s)")

        return fixes

    def _fix_missing_finder_methods(
        self, lines: List[str], file_path: str, project_path: Path
    ) -> List[Dict[str, Any]]:
        """Pre-pass: replace calls to non-existent repository finder methods.

        Detects patterns like:
            customerRecordRepository.findByCustId(custId)

        where findByCustId doesn't exist in the repository interface.

        Data-driven: reads the actual repository .java file to discover
        available methods, then replaces with the closest match (or findById).
        """
        fixes: List[Dict[str, Any]] = []

        # Discover repository fields and their types
        repo_fields: Dict[str, str] = {}  # field_name -> RepositoryType
        for line in lines:
            m = re.match(
                r"\s+(?:private|protected)\s+(?:final\s+)?(\w+Repository)\s+(\w+)\s*;",
                line,
            )
            if m:
                repo_fields[m.group(2)] = m.group(1)

        if not repo_fields:
            return fixes

        for field_name, repo_type in repo_fields.items():
            # Find all finder method calls on this repository field
            finder_calls: List[tuple] = []  # (line_idx, method_name, full_match)
            for i, line in enumerate(lines):
                for m in re.finditer(
                    rf"{re.escape(field_name)}\.(find\w+)\(", line
                ):
                    finder_calls.append((i, m.group(1), m.group(0)))

            if not finder_calls:
                continue

            # Read the actual repository interface file to discover available methods
            available_methods = self._discover_repo_interface_methods(
                project_path, repo_type
            )

            for line_idx, method_name, full_match in finder_calls:
                if method_name in available_methods:
                    continue  # Method exists, no fix needed

                # Find the best replacement
                replacement = self._find_best_finder_replacement(
                    method_name, available_methods
                )

                original = lines[line_idx]
                lines[line_idx] = lines[line_idx].replace(
                    f"{field_name}.{method_name}(",
                    f"{field_name}.{replacement}(",
                )
                fixes.append({
                    "file": file_path,
                    "line": line_idx + 1,
                    "type": "cics_missing_finder_method_fix",
                    "original": original.strip(),
                    "fixed": lines[line_idx].strip(),
                    "description": (
                        f"Replaced non-existent {method_name}() with {replacement}() "
                        f"(discovered from {repo_type} interface)"
                    ),
                })

        if fixes:
            logger.info(f"🛡️ CICS PRE-PASS: Fixed {len(fixes)} missing finder method(s)")

        return fixes

    # ------------------------------------------------------------------
    # Individual fix methods
    # ------------------------------------------------------------------
    def _fix_string_to_long(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Change repositoryField.findById(str) -> repositoryField.findByXxx(str)."""
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]
        m = re.search(r"(\w+Repository)\.findById\(([^)]+)\)", original)
        if not m:
            return None

        repo, arg = m.group(1), m.group(2)
        finder = self._discover_finder(lines, repo)
        fixed = original.replace(f"{repo}.findById({arg})", f"{repo}.{finder}({arg})")
        lines[idx] = fixed

        return {
            "file": error.get("file", "unknown"),
            "line": idx + 1,
            "type": "cics_string_to_long_fix",
            "original": original.strip(),
            "fixed": fixed.strip(),
            "description": f"Changed findById to {finder} for CICS business key lookup",
        }

    def _fix_string_to_integer(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Fix String->Integer conversion errors in CICS code.

        Common patterns:
          1. Method call expects Integer but receives String -> wrap with Integer.parseInt()
          2. Variable assignment: Integer x = stringVar -> wrap with Integer.parseInt()
          3. CICS KEYLENGTH or similar numeric parameter passed as String
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]

        # Pattern 1: method(stringExpr) where Integer is expected
        # Look for assignments like: Integer x = someString;
        assign_match = re.search(
            r"(\s+)(?:Integer|int)\s+(\w+)\s*=\s*([^;]+);", original
        )
        if assign_match:
            indent = assign_match.group(1)
            var_name = assign_match.group(2)
            rhs = assign_match.group(3).strip()
            # Don't wrap if already wrapped
            if "Integer.parseInt(" not in rhs and "Integer.valueOf(" not in rhs:
                fixed = f"{indent}Integer {var_name} = Integer.parseInt({rhs});"
                lines[idx] = fixed
                return {
                    "file": error.get("file", "unknown"),
                    "line": idx + 1,
                    "type": "cics_string_to_integer_fix",
                    "original": original.strip(),
                    "fixed": fixed.strip(),
                    "description": f"Wrapped String with Integer.parseInt() for Integer assignment",
                }

        # Pattern 2: String literal passed to setter that expects Integer
        # e.g., workingStorage.setWsRetryCount("0") -> setWsRetryCount(0)
        # or    obj.setXxx("123") -> obj.setXxx(123)
        literal_match = re.search(r'(\.set\w+)\("(\d+)"\)', original)
        if literal_match:
            setter = literal_match.group(1)
            digits = literal_match.group(2)
            fixed = original.replace(f'{setter}("{digits}")', f'{setter}({digits})')
            lines[idx] = fixed
            return {
                "file": error.get("file", "unknown"),
                "line": idx + 1,
                "type": "cics_string_to_integer_fix",
                "original": original.strip(),
                "fixed": fixed.strip(),
                "description": f"Replaced String literal \"{digits}\" with integer {digits} for Integer setter",
            }

        # Pattern 3: String literal in any method call position
        # e.g., someMethod("0") where Integer expected
        literal_arg_match = re.search(r'(\w+)\(("[^"]*")\)', original)
        if literal_arg_match:
            method_name = literal_arg_match.group(1)
            str_literal = literal_arg_match.group(2)
            inner = str_literal.strip('"')
            # Only convert if the literal looks numeric
            if re.match(r'^-?\d+$', inner):
                fixed = original.replace(f'{method_name}({str_literal})', f'{method_name}({inner})')
                lines[idx] = fixed
                return {
                    "file": error.get("file", "unknown"),
                    "line": idx + 1,
                    "type": "cics_string_to_integer_fix",
                    "original": original.strip(),
                    "fixed": fixed.strip(),
                    "description": f"Replaced String literal {str_literal} with integer {inner} for method expecting Integer",
                }

        # Pattern 4: method call with String variable arg where Integer expected
        # e.g., someMethod(stringVar) — wrap the argument
        method_match = re.search(r"(\w+)\(([^)]*)\)", original)
        if method_match:
            method_name = method_match.group(1)
            args = method_match.group(2)
            # Find String variables in scope that are used as arguments
            for arg in args.split(","):
                arg = arg.strip()
                if not arg or "Integer.parseInt" in arg:
                    continue
                # Check if this arg is a String variable
                for lookback in range(max(0, idx - 15), idx):
                    if re.search(rf"\bString\s+{re.escape(arg)}\b", lines[lookback]):
                        fixed = original.replace(
                            f"({arg})", f"(Integer.parseInt({arg}))"
                        ).replace(
                            f", {arg})", f", Integer.parseInt({arg}))"
                        ).replace(
                            f"({arg},", f"(Integer.parseInt({arg}),"
                        ).replace(
                            f", {arg},", f", Integer.parseInt({arg}),"
                        )
                        if fixed != original:
                            lines[idx] = fixed
                            return {
                                "file": error.get("file", "unknown"),
                                "line": idx + 1,
                                "type": "cics_string_to_integer_fix",
                                "original": original.strip(),
                                "fixed": fixed.strip(),
                                "description": f"Wrapped String '{arg}' with Integer.parseInt() for method call",
                            }

        return None

    def _fix_static_method_call(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Change ClassName.method() -> fieldName.method() for non-static calls.
        
        Handles both Repository classes and domain classes (e.g., CustomerRecord,
        CustomerMapData, WsCommarea) that are injected as instance fields.
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]

        # Try Repository pattern first, then general domain class pattern
        m = re.search(r"(?<![a-z])([A-Z]\w+Repository)\.(\w+)\(", original)
        is_repo = bool(m)
        if not m:
            # General pattern: ClassName.setXxx( or ClassName.getXxx( or ClassName.isXxx(
            m = re.search(r"(?<![a-z.])([A-Z][a-zA-Z0-9]+)\.((?:set|get|is)[A-Z]\w*)\(", original)
        if not m:
            return None

        cls, method = m.group(1), m.group(2)
        field = cls[0].lower() + cls[1:]

        # Verify the field is declared (or a known domain class in the service)
        full_text = "\n".join(lines)
        field_declared = bool(re.search(
            rf"(?:private|protected)\s+(?:final\s+)?{re.escape(cls)}\s+{re.escape(field)}\b", full_text
        ))

        if not field_declared:
            if is_repo:
                self._inject_repository_field(lines, cls, field)
                for k, ln in enumerate(lines):
                    if ln == original:
                        idx = k
                        break
            else:
                # For domain classes, check if ANY field of this type exists
                type_field_match = re.search(
                    rf"(?:private|protected)\s+(?:final\s+)?{re.escape(cls)}\s+(\w+)\b", full_text
                )
                if type_field_match:
                    field = type_field_match.group(1)
                else:
                    # No field of this type — can't fix safely
                    return None

        fixed = original.replace(f"{cls}.{method}(", f"{field}.{method}(")

        if fixed == original:
            return None

        # Also fix Optional<WrongType> if present (repository-specific)
        if is_repo and "Optional<" in fixed and "Record>" in fixed:
            entity = cls.replace("Repository", "")
            tm = re.search(r"Optional<(\w+Record)>", fixed)
            if tm and tm.group(1) != entity:
                fixed = fixed.replace(f"Optional<{tm.group(1)}>", f"Optional<{entity}>")

        lines[idx] = fixed
        return {
            "file": error.get("file", "unknown"),
            "line": idx + 1,
            "type": "cics_static_method_call_fix",
            "original": original.strip(),
            "fixed": fixed.strip(),
            "description": f"Changed static call {cls}.{method}() to {field}.{method}()",
        }

    def _fix_missing_type_declaration(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Add type declaration for undeclared variables.
        
        Handles two patterns:
        1. ``record = repoField.findBy...().get()`` -> derive type from repo name
        2. ``record = optionalVar.get()`` -> derive type from Optional<T> on preceding line
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]
        vm = re.search(r"symbol:\s+variable\s+(\w+)", error.get("message", ""))
        if not vm:
            return None

        var = vm.group(1)

        # Pattern 1: var = repoField.method().get()
        pm = re.search(
            rf"{re.escape(var)}\s*=\s*(\w+[Rr]epository)\.\w+\([^)]*\)\.get\(\)", original
        )
        if pm:
            repo = pm.group(1)
            entity = repo.replace("Repository", "").replace("repository", "")
            entity = entity[0].upper() + entity[1:]
            fixed = original.replace(f"{var} =", f"{entity} {var} =")
            lines[idx] = fixed
            return {
                "file": error.get("file", "unknown"),
                "line": idx + 1,
                "type": "cics_missing_type_declaration_fix",
                "original": original.strip(),
                "fixed": fixed.strip(),
                "description": f"Added type declaration {entity} for variable {var}",
            }

        # Pattern 2: var = someOptional.get() — look at preceding lines for Optional<T>
        gm = re.search(rf"{re.escape(var)}\s*=\s*(\w+)\.get\(\)", original)
        if gm:
            optional_var = gm.group(1)
            # Search preceding lines for Optional<EntityType> optionalVar
            for lookback in range(max(0, idx - 5), idx):
                om = re.search(
                    rf"Optional<(\w+)>\s+{re.escape(optional_var)}\b", lines[lookback]
                )
                if om:
                    entity = om.group(1)
                    fixed = original.replace(f"{var} =", f"{entity} {var} =")
                    lines[idx] = fixed
                    return {
                        "file": error.get("file", "unknown"),
                        "line": idx + 1,
                        "type": "cics_missing_type_declaration_fix",
                        "original": original.strip(),
                        "fixed": fixed.strip(),
                        "description": f"Added type declaration {entity} for variable {var} (from Optional)",
                    }

        return None

    def _fix_repository_class_name(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Change SomeRecordRepository (class) -> someRecordRepository (field).
        
        If the camelCase field is not declared in the class, inject it as an
        @Autowired field + constructor parameter so the code compiles.
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]
        rm = re.search(r"symbol:\s+variable\s+(\w+Repository)", error.get("message", ""))
        if not rm:
            return None

        repo = rm.group(1)
        # Determine the camelCase field name
        field = repo[0].lower() + repo[1:] if repo[0].isupper() else repo

        # Check if the field is already declared somewhere in the file
        full_text = "\n".join(lines)
        field_declared = bool(re.search(
            rf"(?:private|protected)\s+(?:final\s+)?\w+\s+{re.escape(field)}\b", full_text
        ))

        if not field_declared:
            # Inject the repository field declaration and update constructor
            # Save original line content before injection shifts indices
            original_content = original
            inject_fix = self._inject_repository_field(lines, repo, field)
            if inject_fix:
                # Re-find the error line after injection shifted indices
                new_idx = None
                for k, ln in enumerate(lines):
                    if ln == original_content:
                        new_idx = k
                        break
                if new_idx is not None and repo[0].isupper() and repo != field:
                    lines[new_idx] = original_content.replace(repo, field)
                return inject_fix

        # Field exists — just fix PascalCase -> camelCase on this line
        if repo[0].isupper() and repo != field:
            fixed = original.replace(repo, field)
            lines[idx] = fixed
            return {
                "file": error.get("file", "unknown"),
                "line": idx + 1,
                "type": "cics_repository_class_name_fix",
                "original": original.strip(),
                "fixed": fixed.strip(),
                "description": f"Changed repository class name {repo} to field name {field}",
            }

        return None

    def _inject_repository_field(
        self, lines: List[str], repo_class: str, field_name: str
    ) -> Optional[Dict[str, Any]]:
        """Inject a missing repository field declaration and constructor parameter.
        
        Data-driven: derives the repository type from the variable name found
        in the error, and discovers the constructor to augment.
        """
        # Derive the repository interface type (PascalCase)
        repo_type = repo_class[0].upper() + repo_class[1:] if repo_class[0].islower() else repo_class

        # Find the class declaration line
        class_line_idx = None
        for i, line in enumerate(lines):
            if re.search(r"public\s+class\s+\w+", line):
                class_line_idx = i
                break
        if class_line_idx is None:
            return None

        # Find where existing field declarations end (look for first method or constructor)
        # Stop BEFORE annotations that precede methods/constructors
        insert_idx = class_line_idx + 1
        for i in range(class_line_idx + 1, len(lines)):
            stripped = lines[i].strip()
            # Skip blank lines and field declarations
            if (not stripped or
                stripped.startswith("private ") or
                stripped.startswith("protected ") or
                stripped.startswith("//")):
                insert_idx = i + 1
                continue
            # Check if this annotation precedes a constructor or method
            if stripped.startswith("@"):
                # Look ahead to see if next non-blank, non-annotation line is a method/constructor
                is_method_annotation = False
                for k in range(i + 1, min(i + 5, len(lines))):
                    next_stripped = lines[k].strip()
                    if not next_stripped or next_stripped.startswith("@"):
                        continue
                    if re.match(r"public\s+\w+", next_stripped):
                        is_method_annotation = True
                    break
                if is_method_annotation:
                    break  # Don't skip past method/constructor annotations
                insert_idx = i + 1
                continue
            break

        # Insert the field declaration
        field_decl = f"    private final {repo_type} {field_name};"
        lines.insert(insert_idx, field_decl)

        # Find and augment the constructor
        constructor_augmented = False
        for i in range(insert_idx + 1, len(lines)):
            # Match constructor: public ClassName(params) {
            cm = re.match(r"(\s*)public\s+\w+\s*\(([^)]*)\)\s*\{", lines[i])
            if cm:
                indent = cm.group(1)
                params = cm.group(2).strip()
                # Add the new parameter
                new_param = f"{repo_type} {field_name}"
                if params:
                    new_params = f"{params}, {new_param}"
                else:
                    new_params = new_param
                lines[i] = re.sub(r"\([^)]*\)", f"({new_params})", lines[i])

                # Find the closing brace of the constructor and add the assignment before it
                brace_count = 1
                for j in range(i + 1, len(lines)):
                    brace_count += lines[j].count("{") - lines[j].count("}")
                    if brace_count == 0:
                        # Insert assignment before closing brace
                        assignment = f"{indent}    this.{field_name} = {field_name};"
                        lines.insert(j, assignment)
                        constructor_augmented = True
                        break
                break

        # Also add the import for the repository type if not present
        base_package = None
        for line in lines:
            pm = re.match(r"package\s+([\w.]+);", line)
            if pm:
                base_package = pm.group(1)
                break

        if base_package:
            # Derive repository package from existing imports or base package convention
            repo_package = None
            # First: check if there's already an import for this repo type
            existing_import = None
            for line in lines:
                if re.match(rf"\s*import\s+[\w.]+\.{re.escape(repo_type)}\s*;", line):
                    existing_import = line.strip()
                    break
            if not existing_import:
                # Second: look for any existing repository import to infer the package
                for line in lines:
                    rim = re.match(r"\s*import\s+([\w.]+)\.(\w+Repository)\s*;", line)
                    if rim:
                        repo_package = rim.group(1)
                        break
                if not repo_package:
                    # Third: derive from base package convention (.service -> .repository)
                    repo_package = re.sub(r"\.\w+$", ".repository", base_package)
                import_line = f"import {repo_package}.{repo_type};"
                if import_line not in "\n".join(lines):
                    # Insert after last import
                    last_import_idx = 0
                for i, line in enumerate(lines):
                    if line.strip().startswith("import "):
                        last_import_idx = i
                lines.insert(last_import_idx + 1, import_line)

        return {
            "file": "service",
            "line": insert_idx + 1,
            "type": "cics_inject_repository_field",
            "original": f"(missing field {field_name})",
            "fixed": field_decl.strip(),
            "description": (
                f"Injected missing repository field {field_name} ({repo_type}) "
                f"with constructor parameter{' and assignment' if constructor_augmented else ''}"
            ),
        }

    # ------------------------------------------------------------------
    # Error-driven fixers (missing patterns added for full coverage)
    # ------------------------------------------------------------------

    def _fix_missing_finder_method_error(
        self, lines: List[str], idx: int, error: Dict[str, Any], project_path: Path
    ) -> Optional[Dict[str, Any]]:
        """Fix a 'cannot find symbol: method findXxx()' error on a specific line.

        Data-driven: reads the repository interface to discover available
        methods, then replaces the missing finder with the closest match.
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]
        msg = error.get("message", "")

        # Extract the missing method name from the error message
        mm = re.search(r"symbol:\s+method\s+(find\w+)\(", msg)
        if not mm:
            return None
        missing_method = mm.group(1)

        # Find which repository field is on this line
        rm = re.search(r"(\w+)\." + re.escape(missing_method) + r"\(", original)
        if not rm:
            return None
        repo_field = rm.group(1)

        # Discover the repository type from field declarations
        repo_type = None
        for line in lines:
            fm = re.match(
                r"\s+(?:private|protected)\s+(?:final\s+)?(\w+Repository)\s+"
                + re.escape(repo_field) + r"\s*;",
                line,
            )
            if fm:
                repo_type = fm.group(1)
                break

        if repo_type:
            available = self._discover_repo_interface_methods(project_path, repo_type)
        else:
            available = {"findById", "findAll", "save", "deleteById"}

        replacement = self._find_best_finder_replacement(missing_method, available)
        if replacement == missing_method:
            return None  # No better option found

        fixed = original.replace(
            f"{repo_field}.{missing_method}(", f"{repo_field}.{replacement}("
        )
        lines[idx] = fixed
        return {
            "file": error.get("file", "unknown"),
            "line": idx + 1,
            "type": "cics_missing_finder_method_fix",
            "original": original.strip(),
            "fixed": fixed.strip(),
            "description": (
                f"Replaced non-existent {missing_method}() with {replacement}() "
                f"(data-driven from {repo_type or 'JPA defaults'})"
            ),
        }

    def _fix_entity_to_string(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Fix 'incompatible types: Entity cannot be converted to String'.

        Two strategies (data-driven):
          1. If the target variable is used as a String downstream, wrap with .toString()
          2. If the target variable is used as an entity downstream, change its type
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]
        msg = error.get("message", "")

        # Extract entity type from error message
        em = re.search(
            r"incompatible types:\s*(?:[\w.]+\.)?(\w+)\s+cannot be converted to java\.lang\.String",
            msg,
        )
        if not em:
            return None
        entity_type = em.group(1)

        # Strategy 1: assignment like  String x = repo.findBy...().get();
        # -> change String to EntityType
        type_change = re.search(
            r"(\s+)String\s+(\w+)\s*=\s*(.+)", original
        )
        if type_change:
            indent = type_change.group(1)
            var_name = type_change.group(2)
            rest = type_change.group(3)
            fixed = f"{indent}{entity_type} {var_name} = {rest}"
            lines[idx] = fixed
            return {
                "file": error.get("file", "unknown"),
                "line": idx + 1,
                "type": "cics_entity_to_string_fix",
                "original": original.strip(),
                "fixed": fixed.strip(),
                "description": (
                    f"Changed variable type from String to {entity_type} "
                    f"(entity cannot be assigned to String)"
                ),
            }

        # Strategy 2: expression like  someString = entityExpr;
        # -> wrap with .toString()
        assign = re.search(r"(\w+)\s*=\s*([^;]+);", original)
        if assign:
            rhs = assign.group(2).strip()
            # Don't double-wrap
            if not rhs.endswith(".toString()"):
                fixed = original.replace(f"= {rhs};", f"= {rhs}.toString();")
                if fixed != original:
                    lines[idx] = fixed
                    return {
                        "file": error.get("file", "unknown"),
                        "line": idx + 1,
                        "type": "cics_entity_to_string_fix",
                        "original": original.strip(),
                        "fixed": fixed.strip(),
                        "description": (
                            f"Added .toString() to convert {entity_type} to String"
                        ),
                    }

        return None

    def _fix_save_type_mismatch(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Fix 'method save in CrudRepository cannot be applied to given types'.

        Common cause: passing a String or wrong type to repository.save().
        Data-driven: infers the correct entity type from the repository field type.
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]

        # Find the save() call on this line
        sm = re.search(r"(\w+)\.save\(([^)]+)\)", original)
        if not sm:
            return None

        repo_field = sm.group(1)
        save_arg = sm.group(2).strip()

        # Discover the entity type from the repository field declaration
        entity_type = None
        for line in lines:
            fm = re.match(
                r"\s+(?:private|protected)\s+(?:final\s+)?(\w+)Repository\s+"
                + re.escape(repo_field) + r"\s*;",
                line,
            )
            if fm:
                entity_type = fm.group(1)
                break

        if not entity_type:
            return None

        # Check if the argument is a String literal or String variable
        # If so, we need to wrap it in an entity constructor or change the variable type

        # Pattern: repo.save("literal") -> create entity first (unlikely but handle)
        if save_arg.startswith('"'):
            return None  # Can't auto-fix string literal saves

        # Pattern: repo.save(stringVar) where stringVar is declared as String
        # -> change the variable's type upstream (handled by pre-pass _fix_wrong_variable_types)
        # Here we handle the case where the variable is already the right type but
        # the save() call has extra arguments or wrong signature

        # Check if the argument variable is declared as String in scope
        for i in range(max(0, idx - 30), idx):
            decl = re.search(
                rf"\bString\s+{re.escape(save_arg)}\b", lines[i]
            )
            if decl:
                # Change the declaration from String to entity type
                old_line = lines[i]
                lines[i] = lines[i].replace(
                    f"String {save_arg}", f"{entity_type} {save_arg}", 1
                )
                return {
                    "file": error.get("file", "unknown"),
                    "line": i + 1,
                    "type": "cics_save_type_mismatch_fix",
                    "original": old_line.strip(),
                    "fixed": lines[i].strip(),
                    "description": (
                        f"Changed '{save_arg}' type from String to {entity_type} "
                        f"for repository.save() compatibility"
                    ),
                }

        return None

    # ------------------------------------------------------------------
    # Queue-specific fix methods (Gate C queue compilation error fixers)
    # ------------------------------------------------------------------

    def _fix_queue_item_number_type(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Fix String->int/Integer conversion for queue item numbers.

        Wraps the offending String expression with Integer.parseInt().
        Idempotent: does not double-wrap if already wrapped.
        """
        if idx < 0 or idx >= len(lines):
            return None

        original = lines[idx]

        # Already fixed?
        if "Integer.parseInt(" in original:
            return None

        # Pattern 1: assignment like  int x = stringExpr;  or  Integer x = stringExpr;
        assign_match = re.search(
            r"(\s+)(?:int|Integer)\s+(\w+)\s*=\s*([^;]+);", original
        )
        if assign_match:
            indent = assign_match.group(1)
            var_name = assign_match.group(2)
            rhs = assign_match.group(3).strip()
            if "Integer.parseInt(" not in rhs and "Integer.valueOf(" not in rhs:
                fixed = f"{indent}int {var_name} = Integer.parseInt({rhs});"
                lines[idx] = fixed
                return {
                    "file": error.get("file", "unknown"),
                    "line": idx + 1,
                    "type": "cics_queue_item_number_type_fix",
                    "original": original.strip(),
                    "fixed": fixed.strip(),
                    "description": "Wrapped String with Integer.parseInt() for queue item number",
                }

        # Pattern 2: method call argument where int is expected
        # e.g., cicsQueueService.readTsQueue(queueName, stringVar)
        # Find String arguments by looking back for their declarations
        method_match = re.search(r"(\w+)\(([^)]+)\)", original)
        if method_match:
            full_call = method_match.group(0)
            args = method_match.group(2)
            arg_list = [a.strip() for a in args.split(",")]
            modified = False
            new_args = []
            for arg in arg_list:
                if "Integer.parseInt(" in arg or arg.isdigit():
                    new_args.append(arg)
                    continue
                # Check if this arg is a String variable
                is_string_var = False
                for lookback in range(max(0, idx - 20), idx):
                    if re.search(rf"\bString\s+{re.escape(arg)}\b", lines[lookback]):
                        is_string_var = True
                        break
                if is_string_var:
                    new_args.append(f"Integer.parseInt({arg})")
                    modified = True
                else:
                    new_args.append(arg)
            if modified:
                new_call = f"{method_match.group(1)}({', '.join(new_args)})"
                fixed = original.replace(full_call, new_call)
                lines[idx] = fixed
                return {
                    "file": error.get("file", "unknown"),
                    "line": idx + 1,
                    "type": "cics_queue_item_number_type_fix",
                    "original": original.strip(),
                    "fixed": fixed.strip(),
                    "description": "Wrapped String argument with Integer.parseInt() for queue item number",
                }

        return None

    def _fix_missing_queue_service(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Inject @Autowired private CicsQueueService cicsQueueService; field.

        Finds the class body and adds the field after existing @Autowired fields.
        Idempotent: does not inject if already present.
        """
        # Check if already declared
        full_text = "\n".join(lines)
        if "cicsQueueService" in full_text and re.search(
            r"(?:private|protected)\s+.*CicsQueueService\s+cicsQueueService", full_text
        ):
            return None

        # Find the class declaration
        class_line_idx = None
        for i, line in enumerate(lines):
            if re.search(r"public\s+class\s+\w+", line):
                class_line_idx = i
                break
        if class_line_idx is None:
            return None

        # Find the best insertion point: after existing @Autowired fields
        insert_idx = class_line_idx + 1
        last_autowired_field_end = None
        i = class_line_idx + 1
        while i < len(lines):
            stripped = lines[i].strip()
            if stripped.startswith("@Autowired"):
                # Skip the annotation and the field declaration that follows
                last_autowired_field_end = i + 1
                if i + 1 < len(lines) and lines[i + 1].strip().startswith("private"):
                    last_autowired_field_end = i + 2
                i = last_autowired_field_end
                continue
            # Also check for inline @Autowired (on same line as field)
            if re.match(r"\s+@Autowired\s+private\s+", stripped):
                last_autowired_field_end = i + 1
                i += 1
                continue
            # Stop at first method/constructor
            if re.match(r"\s+(?:public|private|protected)\s+\w+\s*\(", stripped):
                break
            i += 1

        if last_autowired_field_end is not None:
            insert_idx = last_autowired_field_end
        else:
            # No existing @Autowired fields — insert after class opening brace
            for i in range(class_line_idx, min(class_line_idx + 5, len(lines))):
                if "{" in lines[i]:
                    insert_idx = i + 1
                    break

        # Insert the field with @Autowired annotation
        lines.insert(insert_idx, "    @Autowired")
        lines.insert(insert_idx + 1, "    private CicsQueueService cicsQueueService;")
        lines.insert(insert_idx + 2, "")

        # Also add import if not present
        if "import" in full_text and "CicsQueueService" not in full_text:
            # Find last import line
            last_import_idx = 0
            for i, line in enumerate(lines):
                if line.strip().startswith("import "):
                    last_import_idx = i
            # Derive package from existing imports
            service_package = None
            for line in lines:
                im = re.match(r"\s*import\s+([\w.]+)\.Cics\w+;", line)
                if im:
                    service_package = im.group(1)
                    break
            if service_package:
                import_line = f"import {service_package}.CicsQueueService;"
                lines.insert(last_import_idx + 1, import_line)

        return {
            "file": error.get("file", "unknown"),
            "line": insert_idx + 1,
            "type": "cics_missing_queue_service_fix",
            "original": "(missing field cicsQueueService)",
            "fixed": "@Autowired private CicsQueueService cicsQueueService;",
            "description": "Injected @Autowired CicsQueueService field into service class",
        }

    def _fix_missing_queue_exception_import(
        self, lines: List[str], idx: int, error: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Add import statement for CicsQueueException.

        Finds the import section and adds the import.
        Idempotent: does not add if already present.
        """
        full_text = "\n".join(lines)

        # Already imported?
        if "import" in full_text and "CicsQueueException" in full_text:
            if re.search(r"import\s+[\w.]+\.CicsQueueException\s*;", full_text):
                return None

        # Find the package to derive the import path
        exception_package = None
        # Try to find from existing CICS exception imports
        for line in lines:
            im = re.match(r"\s*import\s+([\w.]+)\.Cics\w+Exception\s*;", line)
            if im:
                exception_package = im.group(1)
                break
        if not exception_package:
            # Try from any CICS-related import
            for line in lines:
                im = re.match(r"\s*import\s+([\w.]+)\.Cics\w+\s*;", line)
                if im:
                    exception_package = im.group(1)
                    break
        if not exception_package:
            # Derive from package declaration
            for line in lines:
                pm = re.match(r"package\s+([\w.]+);", line)
                if pm:
                    base = pm.group(1)
                    exception_package = re.sub(r"\.\w+$", ".exceptions", base)
                    break

        if not exception_package:
            exception_package = "com.example.exceptions"

        import_statement = f"import {exception_package}.CicsQueueException;"

        # Find last import line and insert after it
        last_import_idx = -1
        for i, line in enumerate(lines):
            if line.strip().startswith("import "):
                last_import_idx = i

        if last_import_idx >= 0:
            lines.insert(last_import_idx + 1, import_statement)
        else:
            # No imports found — insert after package declaration
            for i, line in enumerate(lines):
                if line.strip().startswith("package "):
                    lines.insert(i + 1, "")
                    lines.insert(i + 2, import_statement)
                    break

        return {
            "file": error.get("file", "unknown"),
            "line": last_import_idx + 2 if last_import_idx >= 0 else 1,
            "type": "cics_missing_queue_exception_import_fix",
            "original": "(missing import CicsQueueException)",
            "fixed": import_statement,
            "description": f"Added import for CicsQueueException ({exception_package})",
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _discover_finder(lines: List[str], repo_field: str) -> str:
        """Data-driven discovery of the correct business key finder method.

        Scans the file for any findByXxx calls on the given repo field,
        preferring non-findById methods. Falls back to findById (always
        available on JPA repositories) if no custom finder is found.
        """
        text = "\n".join(lines)

        for m in re.finditer(rf"{re.escape(repo_field)}\.(findBy[A-Z]\w+)\(", text):
            if m.group(1) != "findById":
                return m.group(1)

        for m in re.finditer(r"(findBy[A-Z]\w+)\s*\(", text):
            if m.group(1) != "findById":
                return m.group(1)

        # Fall back to findById — always available on JPA repositories
        return "findById"

    def _discover_repo_interface_methods(
        self, project_path: Path, repo_type: str
    ) -> Set[str]:
        """Read the actual repository interface .java file and discover declared methods.

        Also includes standard JPA/CrudRepository methods that are always available.
        """
        # Standard methods from CrudRepository / JpaRepository
        standard_methods: Set[str] = {
            "findById", "findAll", "findAllById", "save", "saveAll",
            "deleteById", "delete", "deleteAll", "deleteAllById",
            "count", "existsById", "flush", "saveAndFlush",
            "getById", "getReferenceById",
        }

        # Try to find the repository interface file in the project
        repo_filename = f"{repo_type}.java"
        try:
            safe_project = fix_long_path(project_path)
            for repo_file in safe_project.rglob(repo_filename):
                if safe_exists(repo_file):
                    content = safe_read_text(repo_file)
                    # Extract method declarations from the interface
                    for m in re.finditer(
                        r"(?:public\s+)?(?:\w+(?:<[^>]+>)?)\s+(find\w+|save\w+|delete\w+|count\w+|exists\w+|get\w+)\s*\(",
                        content,
                    ):
                        standard_methods.add(m.group(1))
                    # Also extract Spring Data query method declarations
                    for m in re.finditer(r"(findBy\w+)\s*\(", content):
                        standard_methods.add(m.group(1))
                    logger.info(
                        f"🔍 Discovered {len(standard_methods)} methods from {repo_file.name}"
                    )
                    break
        except Exception as e:
            logger.warning(f"Could not read repository interface {repo_type}: {e}")

        return standard_methods

    @staticmethod
    def _find_best_finder_replacement(
        missing_method: str, available_methods: Set[str]
    ) -> str:
        """Find the best replacement for a missing finder method.

        Strategy:
          1. If findById exists (always does for JPA), use it as default
          2. Look for a custom findBy method that's close to the missing one
          3. Fall back to findById
        """
        # Extract the field name from the missing method (e.g., findByCustId -> CustId)
        missing_suffix = missing_method.replace("findBy", "")

        # Look for custom findBy methods (not standard ones)
        custom_finders = [
            m for m in available_methods
            if m.startswith("findBy") and m != "findById" and m != "findAll" and m != "findAllById"
        ]

        # Try to find one with a similar suffix
        for finder in custom_finders:
            finder_suffix = finder.replace("findBy", "")
            # Check if the suffixes share a common substring (fuzzy match)
            if (missing_suffix.lower() in finder_suffix.lower()
                    or finder_suffix.lower() in missing_suffix.lower()):
                return finder

        # If there's exactly one custom finder, use it
        if len(custom_finders) == 1:
            return custom_finders[0]

        # Default: findById is always available in JPA
        return "findById"
