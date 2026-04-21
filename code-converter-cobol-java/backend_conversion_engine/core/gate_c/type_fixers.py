"""
Gate C -- Type Conversion Fixes.

Handles all type mismatch compilation error fixes:
  - BigDecimal <-> String conversions
  - Integer <-> String conversions
  - int <-> String conversions
  - Primitive <-> BigDecimal conversions
  - PIC X to String rule enforcement (registry + fallback)
  - Registry-based type fixes (DAO field mappings)
  - Enhanced pattern-based type mismatch fixing
  - BigDecimal/String enhanced mismatch fixing

Methods are extracted from the original AutomaticTypeConsistencyEngine and
called by the engine via delegation.
"""

import re
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, TYPE_CHECKING

try:
    from ...utils.path_utils import safe_read_text, safe_write_text, safe_exists
except (ImportError, ValueError):
    from utils.path_utils import safe_read_text, safe_write_text, safe_exists

if TYPE_CHECKING:
    from .engine import AutomaticTypeConsistencyEngine

logger = logging.getLogger(__name__)


class TypeFixers:
    """All type-conversion compilation error fixes for Gate C."""

    def __init__(self, engine: "AutomaticTypeConsistencyEngine"):
        self.engine = engine

    # ------------------------------------------------------------------
    # Delegation helpers -- access engine state
    # ------------------------------------------------------------------
    @property
    def enhanced_registry(self):
        return self.engine.enhanced_registry

    # ------------------------------------------------------------------
    # PIC X enforcement
    # ------------------------------------------------------------------
    def enforce_pic_x_to_string_rule_with_registry(self, project_path: Path) -> List[Dict[str, Any]]:
        """Enforce PIC X to String rule using Enhanced Variable Registry."""
        if not self.enhanced_registry:
            logger.warning("No Enhanced Variable Registry -- using fallback PIC X enforcement")
            return self.enforce_pic_x_to_string_rule_fallback(project_path)

        logger.info("Enforcing PIC X to String rule using Enhanced Variable Registry")
        fixes: List[Dict[str, Any]] = []
        type_summary = self.enhanced_registry.get_type_validation_summary()

        for domain_file in project_path.rglob("**/domain/*.java"):
            try:
                content = safe_read_text(domain_file)
                original = content
                for field_name, fm in type_summary["field_mappings"].items():
                    if self._is_pic_x_field_violation(field_name, fm):
                        content = self._fix_pic_x_violation_in_domain(content, field_name, fm)
                if content != original:
                    safe_write_text(domain_file, content)
                    fixes.append({"file": str(domain_file), "type": "pic_x_to_string_enforcement",
                                  "description": f"Enforced PIC X to String rule in {domain_file.name}"})
            except Exception as e:
                logger.error(f"Failed to process {domain_file}: {e}")
        return fixes

    def enforce_pic_x_to_string_rule_fallback(self, project_path: Path) -> List[Dict[str, Any]]:
        """Fallback PIC X enforcement when no registry is available."""
        fixes: List[Dict[str, Any]] = []
        for domain_file in project_path.rglob("**/domain/*.java"):
            try:
                content = safe_read_text(domain_file)
                original = content
                content = self._apply_heuristic_pic_x_fixes(content)
                if content != original:
                    safe_write_text(domain_file, content)
                    fixes.append({"file": str(domain_file), "type": "pic_x_to_string_fallback",
                                  "description": f"Applied heuristic PIC X to String fixes in {domain_file.name}"})
            except Exception as e:
                logger.error(f"Failed to apply fallback PIC X fixes to {domain_file}: {e}")
        return fixes

    # ------------------------------------------------------------------
    # Registry-based type fixes
    # ------------------------------------------------------------------
    def apply_registry_based_type_fixes(self, project_path: Path) -> List[Dict[str, Any]]:
        """Apply type consistency fixes based on Enhanced Variable Registry."""
        if not self.enhanced_registry:
            return []
        logger.info("Applying registry-based type consistency fixes")
        fixes: List[Dict[str, Any]] = []
        field_mappings = self.enhanced_registry.field_type_mappings
        for dao_file in project_path.rglob("**/*Dao.java"):
            fixes.extend(self._apply_registry_fixes_to_dao(dao_file, field_mappings))
        return fixes

    def _apply_registry_fixes_to_dao(self, dao_file: Path, field_mappings) -> List[Dict[str, Any]]:
        try:
            content = safe_read_text(dao_file)
            lines = content.splitlines(keepends=True)
            original = "".join(lines)
            fixes: List[Dict[str, Any]] = []

            for i, line in enumerate(lines):
                orig_line = line
                for field_name, fm in field_mappings.items():
                    if fm.conversion_rule and field_name.lower() in line.lower():
                        line = self.engine._apply_registry_conversion_rule(line, fm)
                if line != orig_line:
                    lines[i] = line
                    fixes.append({"file": str(dao_file), "line": i + 1, "type": "registry_based_conversion",
                                  "original": orig_line.strip(), "fixed": line.strip(),
                                  "description": "Applied registry-based type conversion"})

            new_content = "".join(lines)
            if new_content != original:
                safe_write_text(dao_file, new_content)
            return fixes
        except Exception as e:
            logger.error(f"Failed to apply registry fixes to {dao_file}: {e}")
            return []

    # ------------------------------------------------------------------
    # Type mismatch fixing (error-driven)
    # ------------------------------------------------------------------
    def fix_type_mismatches(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix type mismatch errors in the project."""
        fixes: List[Dict[str, Any]] = []
        errors_by_file: Dict[str, List[Dict[str, Any]]] = {}
        for error in errors:
            if not isinstance(error, dict) or "file" not in error:
                continue
            errors_by_file.setdefault(error["file"], []).append(error)
        for file_path, file_errors in errors_by_file.items():
            fixes.extend(self.engine._fix_file_type_mismatches(project_path, file_path, file_errors))
        return fixes

    def fix_type_mismatches_with_enhanced_patterns(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix type mismatches using enhanced pattern recognition."""
        # Delegate to the engine's existing method
        return self.engine._fix_type_mismatches_with_enhanced_patterns(project_path, errors)

    def fix_bigdecimal_string_mismatches_enhanced(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix BigDecimal/String mismatches with enhanced patterns."""
        return self.engine._fix_bigdecimal_string_mismatches_enhanced(project_path, errors)

    def fix_type_alignment_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Phase 3-4: Fix type alignment issues.

        All fixes are routed through TypeFixers methods or the engine's
        named sub-modules (_cics, _compatibility) for consistent delegation.
        """
        fixes: List[Dict[str, Any]] = []
        fixes.extend(self.fix_string_to_domain_object_errors(project_path, errors))
        fixes.extend(self.fix_cobolmath_invalid_method_errors(project_path, errors))
        fixes.extend(self.fix_current_date_hallucination_errors(project_path, errors))
        fixes.extend(self.fix_integer_bigdecimal_mismatches(project_path, errors))
        fixes.extend(self.fix_bigdecimal_string_mismatches_enhanced(project_path, errors))
        # Constructor mismatches — delegated via engine mixin (__getattr__)
        fixes.extend(self.engine._fix_constructor_mismatches(project_path, errors))
        # CICS repository errors — via engine's named _cics sub-module
        fixes.extend(self.engine._cics.fix_cics_repository_errors(project_path, errors))
        fixes.extend(self.fix_type_mismatches_with_enhanced_patterns(project_path, errors))
        return fixes

    # ------------------------------------------------------------------
    # String -> Domain object fix (error-driven)
    # ------------------------------------------------------------------
    def fix_string_to_domain_object_errors(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix 'String cannot be converted to domain.ClassName' errors.

        Handles two LLM patterns:
        1. PascalCase shadow: `String ClassName = null;` — delegated to compatibility fixer
        2. camelCase shadow: `String varName = null;` where varName is used as an
           argument to a method expecting a domain type — fixed by replacing varName
           with the class field of the expected domain type.
        """
        # Filter for the specific error pattern
        domain_errors = [
            e for e in errors
            if "incompatible types" in e.get("message", "")
            and "java.lang.String cannot be converted to" in e.get("message", "")
            and ".domain." in e.get("message", "")
        ]
        if not domain_errors:
            return []

        # Collect unique files that have this error
        files_with_errors: Dict[str, List[Dict[str, Any]]] = {}
        for err in domain_errors:
            fpath = err.get("file", "")
            if fpath:
                files_with_errors.setdefault(fpath, []).append(err)

        fixes = []
        for fpath, errs in files_with_errors.items():
            fp = Path(fpath)
            if not safe_exists(fp):
                continue
            content = safe_read_text(fp)
            original = content

            # Pass 1: PascalCase shadow fix (existing logic)
            content, file_fixes = self.engine._compatibility._fix_domain_classname_as_variable(
                content, fp
            )
            fixes.extend(file_fixes)

            # Pass 2: camelCase shadow fix using error line info
            # For each error, extract the expected domain class, find the class field,
            # and replace the String variable with the class field on the error line.
            lines = content.split('\n')
            # Build class field map: ClassName -> fieldName from class-level declarations
            field_map: Dict[str, str] = {}
            for line in lines:
                fm = re.match(
                    r'\s*(?:private|protected)\s+(?:final\s+)?([A-Z]\w+)\s+(\w+)\s*;',
                    line
                )
                if fm:
                    field_map[fm.group(1)] = fm.group(2)

            for err in errs:
                line_num = err.get("line", 0)
                msg = err.get("message", "")
                if line_num < 1 or line_num > len(lines):
                    continue

                # Extract expected domain class from error message
                # e.g. "...cannot be converted to com.company.invcics.domain.InventoryMapDataRecord"
                dm = re.search(r'\.domain\.(\w+)', msg)
                if not dm:
                    continue
                expected_class = dm.group(1)
                class_field = field_map.get(expected_class)
                if not class_field:
                    continue

                # On the error line, find the String variable being passed
                # and replace it with the class field
                error_line = lines[line_num - 1]
                # Find method call arguments on this line
                # Look for identifiers that aren't the class field and could be the shadow
                # Strategy: find all simple identifiers used as arguments in method calls
                # and check if any has a "String varName = null;" declaration above
                call_match = re.search(r'(\w+)\s*\(([^)]+)\)', error_line)
                if not call_match:
                    continue
                args_str = call_match.group(2)
                args = [a.strip() for a in args_str.split(',')]

                for idx, arg in enumerate(args):
                    # Skip if it's already the class field or a complex expression
                    if arg == class_field or '.' in arg or '(' in arg:
                        continue
                    # Check if there's a "String <arg> = null;" declaration in the method
                    shadow_pattern = re.compile(
                        r'^\s*String\s+' + re.escape(arg) + r'\s*=\s*null\s*;'
                    )
                    found_shadow = False
                    for k in range(max(0, line_num - 50), line_num - 1):
                        if shadow_pattern.match(lines[k]):
                            # Remove the shadow declaration
                            lines[k] = ''
                            found_shadow = True
                            break
                    if found_shadow:
                        # Replace the arg with the class field on the error line
                        new_args = list(args)
                        new_args[idx] = class_field
                        new_call = call_match.group(1) + '(' + ', '.join(new_args) + ')'
                        lines[line_num - 1] = error_line.replace(
                            call_match.group(0), new_call
                        )
                        logger.info(
                            f"[TYPE] Replaced shadowed '{arg}' with class field "
                            f"'{class_field}' on line {line_num}"
                        )
                        break

            new_content = '\n'.join(lines)
            if new_content != original:
                safe_write_text(fp, new_content)
                if not file_fixes:
                    fixes.append({
                        "type": "string_to_domain_object_fix",
                        "file": fpath,
                        "description": "Fixed String->domain object shadow variable(s)",
                    })
                logger.info(f"[TYPE] Fixed String->domain object errors in {fp.name}")

        return fixes


    # ------------------------------------------------------------------
    # CobolMath invalid method fix (error-driven)
    # ------------------------------------------------------------------
    def fix_cobolmath_invalid_method_errors(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix 'cannot find symbol: method compute' errors on CobolMath.

        CobolMath only has: round, truncate, add, subtract, multiply, divide.
        The LLM sometimes hallucinates compute(), setScale(), etc.
        """
        fixes: List[Dict[str, Any]] = []
        cobolmath_errors = [
            e for e in errors
            if "cannot find symbol" in e.get("message", "")
            and "CobolMath" in e.get("message", "")
            and "method" in e.get("message", "")
        ]
        if not cobolmath_errors:
            return fixes

        # Group by file
        files_to_fix: Dict[str, List[Dict[str, Any]]] = {}
        for err in cobolmath_errors:
            fpath = err.get("file", "")
            files_to_fix.setdefault(fpath, []).append(err)

        for fpath, errs in files_to_fix.items():
            fp = Path(fpath)
            if not safe_exists(fp):
                continue
            content = safe_read_text(fp)
            original = content

            # Replace CobolMath.compute(expr, scale, true/false) -> round/truncate
            def _replace_3arg(m):
                expr, scale, flag = m.group(1), m.group(2), m.group(3).strip()
                method = "round" if flag == "true" else "truncate"
                return f"CobolMath.{method}({expr}, {scale})"

            content = re.sub(
                r'CobolMath\.compute\((.+?),\s*(\d+)\s*,\s*(true|false)\s*\)',
                _replace_3arg, content
            )
            # CobolMath.compute(expr, scale) -> round
            content = re.sub(
                r'CobolMath\.compute\((.+?),\s*(\d+)\s*\)',
                r'CobolMath.round(\1, \2)', content
            )
            # CobolMath.compute(expr) -> round(expr, 2)
            content = re.sub(
                r'CobolMath\.compute\(([^,)]+)\)',
                r'CobolMath.round(\1, 2)', content
            )
            # CobolMath.setScale(expr, scale, ...) -> CobolMath.round(expr, scale)
            content = re.sub(
                r'CobolMath\.setScale\((.+?),\s*(\d+)(?:\s*,[^)]+)?\)',
                r'CobolMath.round(\1, \2)', content
            )

            if content != original:
                safe_write_text(fp, content)
                fixes.append({
                    "type": "cobolmath_method_fix",
                    "file": fpath,
                    "description": "Replaced hallucinated CobolMath method(s) with round/truncate",
                })
                logger.info(f"[TYPE] Fixed CobolMath invalid methods in {fp.name}")

        return fixes

    def fix_current_date_hallucination_errors(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix 'cannot find symbol: method getCurrentDate()' errors.

        COBOL FUNCTION CURRENT-DATE gets hallucinated as a getter on the
        working-storage entity.  Replace with LocalDateTime.now().format(...).
        """
        fixes: List[Dict[str, Any]] = []
        date_errors = [
            e for e in errors
            if "cannot find symbol" in e.get("message", "")
            and "getCurrentDate" in e.get("message", "")
        ]
        if not date_errors:
            return fixes

        files_to_fix: Dict[str, List[Dict[str, Any]]] = {}
        for err in date_errors:
            fpath = err.get("file", "")
            files_to_fix.setdefault(fpath, []).append(err)

        replacement = 'java.time.LocalDateTime.now().format(java.time.format.DateTimeFormatter.ofPattern("yyyyMMddHHmmss"))'
        for fpath, errs in files_to_fix.items():
            fp = Path(fpath)
            if not safe_exists(fp):
                continue
            content = safe_read_text(fp)
            original = content

            content = re.sub(
                r'(?:this\.)?[a-zA-Z_]\w*\.getCurrentDate\(\)',
                replacement, content
            )

            if content != original:
                safe_write_text(fp, content)
                fixes.append({
                    "type": "current_date_hallucination_fix",
                    "file": fpath,
                    "description": "Replaced hallucinated getCurrentDate() with LocalDateTime.now().format(...)",
                })
                logger.info(f"[TYPE] Fixed getCurrentDate() hallucination in {fp.name}")

        return fixes

    # ------------------------------------------------------------------
    # Integer <-> BigDecimal fix (error-driven)
    # ------------------------------------------------------------------
    def fix_integer_bigdecimal_mismatches(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix Integer<->BigDecimal incompatible type errors.

        Handles three patterns from compilation errors:
        1. Integer cannot be converted to BigDecimal
           - CobolMath.xxx(integerExpr, ...) -> wrap with BigDecimal.valueOf()
        2. BigDecimal cannot be converted to Integer
           - setXxx(new BigDecimal("0")) where setter expects Integer -> setXxx(0)
           - setXxx(CobolMath.xxx(...)) where setter expects Integer -> add .intValue()
        3. String cannot be converted to BigDecimal (literal "0" etc.)
           - setter("0") -> setter(BigDecimal.ZERO)
           - setter("numericLiteral") -> setter(new BigDecimal("numericLiteral"))
        """
        fixes: List[Dict[str, Any]] = []

        # Filter relevant errors
        relevant = [
            e for e in errors
            if "incompatible types" in e.get("message", "")
            and (
                ("Integer cannot be converted to java.math.BigDecimal" in e.get("message", ""))
                or ("BigDecimal cannot be converted to java.lang.Integer" in e.get("message", ""))
                or ("java.lang.String cannot be converted to java.math.BigDecimal" in e.get("message", ""))
            )
        ]
        if not relevant:
            return fixes

        # Group by file
        files_to_fix: Dict[str, List[Dict[str, Any]]] = {}
        for err in relevant:
            fpath = err.get("file", "")
            if fpath:
                files_to_fix.setdefault(fpath, []).append(err)

        for fpath, errs in files_to_fix.items():
            fp = Path(fpath)
            if not safe_exists(fp):
                continue
            content = safe_read_text(fp)
            original = content
            lines = content.split('\n')

            for err in errs:
                line_num = err.get("line", 0)
                if line_num < 1 or line_num > len(lines):
                    continue
                line_idx = line_num - 1
                line = lines[line_idx]
                msg = err.get("message", "")

                if "Integer cannot be converted to java.math.BigDecimal" in msg:
                    # Wrap Integer getter args inside CobolMath calls with BigDecimal.valueOf()
                    # e.g. CobolMath.subtract(product.getProdQtyOnHand(), mapData.getMapOrdQuantity())
                    # ->    CobolMath.subtract(BigDecimal.valueOf(product.getProdQtyOnHand()), ...)
                    def _wrap_cobolmath_args(m):
                        prefix = m.group(1)  # CobolMath.xxx(
                        args_and_close = m.group(2)  # everything after
                        # Only wrap getters that aren't already wrapped with BigDecimal.valueOf()
                        # and aren't already BigDecimal expressions (CobolMath calls, new BigDecimal, BigDecimal.*)
                        result = re.sub(
                            r'(?<!BigDecimal\.valueOf\()(?<!new BigDecimal\()(?<!CobolMath\.)(\b\w+\.get\w+\(\))',
                            r'BigDecimal.valueOf(\1)',
                            args_and_close
                        )
                        return prefix + result
                    line = re.sub(
                        r'(CobolMath\.\w+\()([^;]*)',
                        _wrap_cobolmath_args,
                        line
                    )
                    lines[line_idx] = line

                elif "BigDecimal cannot be converted to java.lang.Integer" in msg:
                    # Pattern: setXxx(new BigDecimal("0")) -> setXxx(0)
                    line = re.sub(
                        r'(\.set\w+\()new BigDecimal\("(\d+)"\)(\))',
                        r'\g<1>\2\3',
                        line
                    )
                    # Pattern: setXxx(CobolMath.xxx(...)) -> add .intValue()
                    # Already handled if code has .intValue() — skip if present
                    if 'CobolMath.' in line and '.intValue()' not in line:
                        line = re.sub(
                            r'(CobolMath\.\w+\([^)]+\))(\s*\))',
                            r'\1.intValue()\2',
                            line
                        )
                    lines[line_idx] = line

                elif "String cannot be converted to java.math.BigDecimal" in msg:
                    # Pattern: setter("0") -> setter(BigDecimal.ZERO)
                    line = re.sub(r'\("0"\)', '(BigDecimal.ZERO)', line)
                    # Pattern: setter("numericLiteral") -> setter(new BigDecimal("literal"))
                    line = re.sub(
                        r'\("(\d+(?:\.\d+)?)"\)',
                        lambda m: f'(new BigDecimal("{m.group(1)}"))' if m.group(1) != "0" else '(BigDecimal.ZERO)',
                        line
                    )
                    lines[line_idx] = line

            new_content = '\n'.join(lines)
            if new_content != original:
                safe_write_text(fp, new_content)
                fixes.append({
                    "type": "integer_bigdecimal_mismatch_fix",
                    "file": fpath,
                    "description": f"Fixed Integer/BigDecimal/String type mismatches ({len(errs)} errors)",
                })
                logger.info(f"[TYPE] Fixed Integer<->BigDecimal mismatches in {fp.name}")

        return fixes

    # ------------------------------------------------------------------
    # PIC X helpers
    # ------------------------------------------------------------------
    def _is_pic_x_field_violation(self, field_name: str, field_mapping: Dict[str, Any]) -> bool:
        """Check if a field should be String but isn't, using the registry's PIC clause.

        The registry's cobol_type_info.pic_clause is the authoritative source.
        We only fall back to name-based heuristics when the PIC clause is missing.
        """
        if field_mapping.get("domain_type") == "String":
            return False  # Already String, no violation

        # Primary: check the actual PIC clause from the registry
        cobol_info = field_mapping.get("cobol_type_info", {})
        pic_clause = ""
        if isinstance(cobol_info, dict):
            pic_clause = cobol_info.get("pic_clause", "")
        elif hasattr(cobol_info, "pic_clause"):
            pic_clause = getattr(cobol_info, "pic_clause", "")

        if pic_clause:
            pic_upper = pic_clause.upper().replace(" ", "")
            # PIC X or PIC A fields must be String
            if "X" in pic_upper or "A" in pic_upper:
                return True
            # Numeric PIC — NOT a PIC X violation regardless of field name
            return False

        # Fallback: no PIC clause available — use conservative name heuristic
        # Only flag fields with very strong alphanumeric indicators
        return self._is_pic_x_or_a_field_conservative(field_name)

    def _is_pic_x_or_a_field_conservative(self, field_name: str) -> bool:
        """Conservative name-based heuristic — only used when PIC clause is unavailable.

        Uses a narrow set of indicators that almost always correspond to
        alphanumeric fields, avoiding false positives on fields like
        wsStatusCode (which could be numeric PIC 9).
        """
        # Only match suffixes that are unambiguously alphanumeric
        strong_indicators = ["out", "display", "message", "text", "description"]
        name_lower = field_name.lower()
        return any(name_lower.endswith(ind) for ind in strong_indicators)

    def _is_pic_x_or_a_field(self, field_name: str) -> bool:
        """Legacy name-based heuristic — kept for fallback PIC X enforcement only."""
        indicators = ["out", "display", "message", "text", "name", "description", "status", "flag", "code", "id", "key"]
        return any(ind in field_name.lower() for ind in indicators)

    def _fix_pic_x_violation_in_domain(self, content: str, field_name: str, field_mapping: Dict[str, Any]) -> str:
        current_type = field_mapping.get("domain_type", "Object")
        if current_type == "String":
            return content
        actual_field_name = field_mapping.get("field_name", "field")
        pascal_name = self.engine._to_pascal_case(actual_field_name)
        content = re.sub(rf'private\s+{re.escape(current_type)}\s+{re.escape(actual_field_name)};',
                         f'private String {actual_field_name};', content)
        content = re.sub(rf'public\s+{re.escape(current_type)}\s+get{re.escape(pascal_name)}\(\)',
                         f'public String get{pascal_name}()', content)
        content = re.sub(rf'public\s+void\s+set{re.escape(pascal_name)}\({re.escape(current_type)}\s+{re.escape(actual_field_name)}\)',
                         f'public void set{pascal_name}(String {actual_field_name})', content)
        return content

    def _apply_heuristic_pic_x_fixes(self, content: str) -> str:
        patterns = [
            (r'private\s+BigDecimal\s+(ws\w*Out);', r'private String \1;'),
            (r'private\s+Integer\s+(ws\w*Out);', r'private String \1;'),
            (r'public\s+BigDecimal\s+(getWs\w*Out\(\))', r'public String \1'),
            (r'public\s+Integer\s+(getWs\w*Out\(\))', r'public String \1'),
            (r'public\s+void\s+(setWs\w*Out)\(BigDecimal\s+(\w+)\)', r'public void \1(String \2)'),
            (r'public\s+void\s+(setWs\w*Out)\(Integer\s+(\w+)\)', r'public void \1(String \2)'),
        ]
        for pattern, replacement in patterns:
            content = re.sub(pattern, replacement, content)
        return content
