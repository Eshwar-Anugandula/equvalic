"""
Gate C -- Self-contained Java Compatibility, EBCDIC, toString, and Spring Fixes.

Handles:
  - Spring Boot service annotation fixes
  - Standalone annotation usage in domain classes
  - Spring exception handling patterns
  - Framework import cleanup
  - EBCDIC encoding and defensive programming for DAOs
  - Missing toString() method generation for domain objects
  - COBOL layout analysis from DAO comments

These are pre-compilation fixes applied before the iterative convergence loop.
"""

import re
import logging
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any

try:
    from ...utils.path_utils import safe_read_text, safe_write_text, safe_exists
except (ImportError, ValueError):
    from utils.path_utils import safe_read_text, safe_write_text, safe_exists

logger = logging.getLogger(__name__)


class CompatibilityFixers:
    """Self-contained Java compatibility and defensive programming fixes."""

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------
    def apply_self_contained_compatibility_fixes(self, project_path: Path) -> List[Dict[str, Any]]:
        """Apply self-contained Java compatibility fixes to all Java files.
        
        Domain/entity files are processed first so that 88-level boolean methods
        are added before service files are scanned for hallucinated getters.
        """
        fixes: List[Dict[str, Any]] = []
        try:
            all_files = list(project_path.rglob("*.java"))
            # Process domain/entity files first, then service files, then others
            domain_files = [f for f in all_files if "/domain/" in str(f).lower() or "/entity/" in str(f).lower()]
            service_files = [f for f in all_files if "/service/" in str(f).lower() or "service" in f.stem.lower()]
            other_files = [f for f in all_files if f not in domain_files and f not in service_files]
            for java_file in domain_files + other_files + service_files:
                fixes.extend(self._apply_to_file(java_file))
            logger.info(f"Applied {len(fixes)} self-contained compatibility fixes")
        except Exception as e:
            logger.error(f"Error applying compatibility fixes: {e}", exc_info=True)
        return fixes

    def apply_ebcdic_and_defensive_fixes(self, project_path: Path) -> List[Dict[str, Any]]:
        """Apply EBCDIC encoding and defensive programming fixes to DAO files."""
        fixes: List[Dict[str, Any]] = []
        dao_files = list(project_path.rglob("*Dao.java"))
        if not dao_files:
            return fixes

        for dao_file in dao_files:
            try:
                content = safe_read_text(dao_file)
                enhanced = self._add_basic_defensive_programming_to_dao(content)
                if enhanced != content:
                    safe_write_text(dao_file, enhanced)
                    fixes.append({
                        "file": str(dao_file),
                        "type": "ebcdic_defensive_programming",
                        "description": "Added basic EBCDIC encoding and defensive programming",
                    })
            except Exception as e:
                logger.error(f"Failed to enhance {dao_file.name}: {e}")

        logger.info(f"Applied {len(fixes)} EBCDIC/defensive programming fixes")
        return fixes

    def add_missing_tostring_methods(self, project_path: Path) -> List[Dict[str, Any]]:
        """Add missing toString() methods to domain objects."""
        fixes: List[Dict[str, Any]] = []
        domain_files = list(project_path.rglob("**/domain/*.java"))
        if not domain_files:
            all_java = list(project_path.rglob("*.java"))
            domain_files = [f for f in all_java if self._looks_like_domain_class(f)]
        if not domain_files:
            return fixes

        for df in domain_files:
            try:
                content = safe_read_text(df)
                if self._has_tostring_method(content):
                    continue
                class_info = self._extract_class_info(content)
                if not class_info:
                    continue
                tostring = self._generate_tostring_method(class_info)
                enhanced = self._add_tostring_to_class(content, tostring)
                if enhanced != content:
                    safe_write_text(df, enhanced)
                    fixes.append({
                        "file": str(df),
                        "type": "tostring_method",
                        "description": f"Added toString() to {class_info['class_name']}",
                    })
            except Exception as e:
                logger.error(f"Failed to enhance {df.name}: {e}")

        return fixes

    # ------------------------------------------------------------------
    # Per-file compatibility
    # ------------------------------------------------------------------
    def _apply_to_file(self, java_file: Path) -> List[Dict[str, Any]]:
        fixes: List[Dict[str, Any]] = []
        try:
            content = safe_read_text(java_file)
            original = content

            if "/service/" in str(java_file).lower() or "service" in java_file.stem.lower():
                content, f = self._fix_spring_service_annotations(content, java_file)
                fixes.extend(f)

            if "/domain/" in str(java_file).lower() or "/entity/" in str(java_file).lower():
                content, f = self._fix_standalone_annotations(content, java_file)
                fixes.extend(f)
                content, f = self._fix_missing_88_level_methods(content, java_file)
                fixes.extend(f)
                content, f = self._fix_duplicate_method_declarations(content, java_file)
                fixes.extend(f)

            content, f = self._fix_spring_exception_handling(content, java_file)
            fixes.extend(f)
            content, f = self._fix_standalone_imports(content, java_file)
            fixes.extend(f)
            content, f = self._fix_cobolmath_invalid_methods(content, java_file)
            fixes.extend(f)
            content, f = self._fix_current_date_hallucination(content, java_file)
            fixes.extend(f)
            content, f = self._fix_integer_of_date_hallucination(content, java_file)
            fixes.extend(f)
            content, f = self._fix_hallucinated_getters(content, java_file)
            fixes.extend(f)
            content, f = self._fix_unnecessary_tostring_conversion(content, java_file)
            fixes.extend(f)
            content, f = self._fix_boolean_string_comparison(content, java_file)
            fixes.extend(f)
            content, f = self._fix_integer_bigdecimal_mismatch(content, java_file)
            fixes.extend(f)
            content, f = self._fix_static_domain_calls(content, java_file)
            fixes.extend(f)
            content, f = self._fix_domain_classname_as_variable(content, java_file)
            fixes.extend(f)
            content, f = self._fix_string_to_optional(content, java_file)
            fixes.extend(f)
            content, f = self._fix_string_equals_numeric_getter(content, java_file)
            fixes.extend(f)
            content, f = self._fix_duplicate_variable_declarations(content, java_file)
            fixes.extend(f)
            content, f = self._fix_final_field_reassignment(content, java_file)
            fixes.extend(f)

            if content != original:
                safe_write_text(java_file, content)
        except Exception as e:
            logger.error(f"Error applying compatibility to {java_file}: {e}")
        return fixes

    # ------------------------------------------------------------------
    # Spring annotations
    # ------------------------------------------------------------------
    def _fix_spring_service_annotations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        fixes: List[Dict[str, Any]] = []
        if "@Service" not in content and "class" in content and "Service" in java_file.stem:
            if "import org.springframework.stereotype.Service;" not in content:
                content = self._add_import(content, "org.springframework.stereotype.Service")
                fixes.append({"type": "import_added", "description": "Added Spring @Service import", "file": str(java_file)})
            content = re.sub(r"(public class \w+)", r"@Service\n\1", content)
            fixes.append({"type": "annotation_added", "description": "Added @Service annotation", "file": str(java_file)})
        return content, fixes

    def _fix_standalone_annotations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        fixes: List[Dict[str, Any]] = []
        if "CobolRuntimeException" in content:
            content = content.replace("CobolRuntimeException", "RuntimeException")
            fixes.append({"type": "exception_replaced", "description": "Replaced CobolRuntimeException with RuntimeException", "file": str(java_file)})
        return content, fixes

    # ------------------------------------------------------------------
    # Exception handling
    # ------------------------------------------------------------------
    def _fix_spring_exception_handling(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        fixes: List[Dict[str, Any]] = []
        replacements = {
            "CobolRuntimeException": "RuntimeException",
            "CobolException": "Exception",
            "CobolDataException": "IllegalArgumentException",
            "CobolIOException": "IOException",
        }
        for cobol_exc, java_exc in replacements.items():
            if cobol_exc in content:
                content = content.replace(cobol_exc, java_exc)
                fixes.append({"type": "exception_replaced", "description": f"Replaced {cobol_exc} with {java_exc}", "file": str(java_file)})

        for imp in ["import com.cobol.runtime.exception.", "import com.cobol.framework.exception."]:
            if imp in content:
                lines = content.split("\n")
                lines = [l for l in lines if not l.strip().startswith(imp)]
                content = "\n".join(lines)
                fixes.append({"type": "import_removed", "description": f"Removed COBOL exception import: {imp}", "file": str(java_file)})

        if "IOException" in content and "import java.io.IOException;" not in content:
            content = self._add_import(content, "java.io.IOException")
            fixes.append({"type": "import_added", "description": "Added java.io.IOException import", "file": str(java_file)})

        return content, fixes

    def _fix_standalone_imports(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        fixes: List[Dict[str, Any]] = []
        for fw_import in ["import com.cobol.runtime.", "import com.cobol.framework."]:
            if fw_import in content:
                lines = content.split("\n")
                lines = [l for l in lines if not l.strip().startswith(fw_import)]
                content = "\n".join(lines)
                fixes.append({"type": "import_removed", "description": f"Removed framework import: {fw_import}", "file": str(java_file)})
        return content, fixes

    def _fix_cobolmath_invalid_methods(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix LLM-hallucinated CobolMath method calls.

        CobolMath only exposes: round, truncate, add, subtract, multiply, divide.
        The LLM sometimes generates calls like:
          CobolMath.compute(value, scale, true)   -> CobolMath.round(value, scale)
          CobolMath.compute(value, scale, false)   -> CobolMath.truncate(value, scale)
          CobolMath.compute(value, scale)          -> CobolMath.round(value, scale)
        """
        fixes: List[Dict[str, Any]] = []
        if "CobolMath" not in content:
            return content, fixes

        # Pattern 1: CobolMath.compute(expr, scale, true/false)
        # The 3rd arg is the "rounded" flag
        def _replace_compute_3arg(m):
            expr = m.group(1)
            scale = m.group(2)
            flag = m.group(3).strip()
            method = "round" if flag == "true" else "truncate"
            return f"CobolMath.{method}({expr}, {scale})"

        pattern_3arg = re.compile(
            r'CobolMath\.compute\((.+?),\s*(\d+)\s*,\s*(true|false)\s*\)'
        )
        new_content = pattern_3arg.sub(_replace_compute_3arg, content)

        # Pattern 2: CobolMath.compute(expr, scale) -- no flag, default to round
        pattern_2arg = re.compile(
            r'CobolMath\.compute\((.+?),\s*(\d+)\s*\)'
        )
        new_content = pattern_2arg.sub(r'CobolMath.round(\1, \2)', new_content)

        # Pattern 3: CobolMath.compute(expr) -- single arg, wrap with round(..., 2)
        pattern_1arg = re.compile(
            r'CobolMath\.compute\(([^,)]+)\)'
        )
        new_content = pattern_1arg.sub(r'CobolMath.round(\1, 2)', new_content)

        if new_content != content:
            count = content.count("CobolMath.compute(") - new_content.count("CobolMath.compute(")
            fixes.append({
                "type": "cobolmath_compute_fix",
                "description": f"Replaced {count} CobolMath.compute() call(s) with round/truncate",
                "file": str(java_file),
            })
            logger.info(f"[COMPAT] Fixed {count} CobolMath.compute() calls in {java_file.name}")

        return new_content, fixes

    def _fix_current_date_hallucination(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix LLM-hallucinated getCurrentDate() and date-variant calls.

        COBOL's FUNCTION CURRENT-DATE returns a 21-char string (YYYYMMDDHHMMSSmmpppp).
        The LLM hallucinates this as a getter on the working-storage entity, e.g.:
          this.bankcicsWorkingStorage.getCurrentDate()
          this.invcicsWorkingStorage.getWsCurrentDateYyyyMmDd()
        These methods don't exist. Replace with the correct Java equivalent:
          java.time.LocalDateTime.now().format(...)
        """
        fixes: List[Dict[str, Any]] = []
        replacement = 'java.time.LocalDateTime.now().format(java.time.format.DateTimeFormatter.ofPattern("yyyyMMddHHmmss"))'

        fix_count = 0

        # Pattern 1: obj.getCurrentDate()
        if "getCurrentDate()" in content:
            pattern = re.compile(r'(?:this\.)?[a-zA-Z_]\w*\.getCurrentDate\(\)')
            new_content = pattern.sub(replacement, content)
            if new_content != content:
                fix_count += content.count("getCurrentDate()") - new_content.count("getCurrentDate()")
                content = new_content

        # Pattern 2: obj.getWsCurrentDateXxx() -- any variant with "CurrentDate" in name
        # e.g. getWsCurrentDateYyyyMmDd(), getWsCurrentDateFormatted(), etc.
        date_variant_pattern = re.compile(
            r'(?:this\.)?[a-zA-Z_]\w*\.get\w*CurrentDate\w*\(\)'
        )
        new_content = date_variant_pattern.sub(replacement, content)
        if new_content != content:
            fix_count += len(date_variant_pattern.findall(content))
            content = new_content

        if fix_count > 0:
            fixes.append({
                "type": "current_date_hallucination_fix",
                "description": f"Replaced {fix_count} hallucinated date getter call(s) with LocalDateTime.now().format(...)",
                "file": str(java_file),
            })
            logger.info(f"[COMPAT] Fixed {fix_count} date getter hallucination(s) in {java_file.name}")

        return content, fixes

    @staticmethod
    def _find_matching_paren_in_text(text: str, open_idx: int) -> int:
        depth = 0
        i = open_idx
        in_str = False
        while i < len(text):
            c = text[i]
            if in_str:
                if c == '\\':
                    i += 2
                    continue
                if c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return -1

    @staticmethod
    def _build_integer_of_date_expression(date_expr: str) -> str:
        expr = (date_expr or "").strip() or "0"
        normalized = (
            'String.format("%08d", '
            f'Long.parseLong(String.valueOf({expr}).trim()))'
        )
        return (
            "((int) (java.time.LocalDate.parse("
            f"{normalized}, "
            "java.time.format.DateTimeFormatter.BASIC_ISO_DATE"
            ").toEpochDay() + 134775L))"
        )

    def _fix_integer_of_date_hallucination(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix hallucinated ``CobolFunction.integerOfDate(...)`` helper calls."""
        fixes: List[Dict[str, Any]] = []
        needle = "CobolFunction.integerOfDate("
        if needle not in content:
            return content, fixes

        fixed_parts: List[str] = []
        cursor = 0
        replacements = 0

        while True:
            start = content.find(needle, cursor)
            if start < 0:
                fixed_parts.append(content[cursor:])
                break

            fixed_parts.append(content[cursor:start])
            open_paren = start + len("CobolFunction.integerOfDate")
            close_paren = self._find_matching_paren_in_text(content, open_paren)
            if close_paren < 0:
                fixed_parts.append(content[start:])
                break

            date_expr = content[open_paren + 1:close_paren]
            fixed_parts.append(self._build_integer_of_date_expression(date_expr))
            cursor = close_paren + 1
            replacements += 1

        fixed = "".join(fixed_parts)
        if replacements:
            fixes.append({
                "type": "integer_of_date_fix",
                "description": (
                    f"Replaced {replacements} hallucinated "
                    "CobolFunction.integerOfDate() call(s)"
                ),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {replacements} integerOfDate helper hallucination(s) in {java_file.name}"
            )
        return fixed, fixes


    def _fix_static_domain_calls(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix ClassName.method() -> fieldName.method() for domain classes.

        The LLM sometimes writes CustomerRecord.setCustId(...) instead of
        customerRecord.setCustId(...). This scans the file for all field/param
        declarations, builds a ClassName->fieldName map, and replaces all
        occurrences in one pass.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Build ClassName -> fieldName map from field declarations
        class_to_field: Dict[str, str] = {}

        # Match: private [final] ClassName fieldName;
        for m in re.finditer(
            r'(?:private|protected)\s+(?:final\s+)?([A-Z][a-zA-Z0-9]+)\s+(\w+)\s*;',
            content
        ):
            class_to_field[m.group(1)] = m.group(2)

        # Also match constructor/method parameters: ClassName paramName
        for m in re.finditer(
            r'(?:,\s*|\(\s*)([A-Z][a-zA-Z0-9]+)\s+(\w+)\s*(?=[,)])',
            content
        ):
            cls_name, param_name = m.group(1), m.group(2)
            # Don't override field declarations (fields take priority)
            if cls_name not in class_to_field:
                class_to_field[cls_name] = param_name

        if not class_to_field:
            return content, fixes

        # Exclude known static utility classes and Java built-ins
        static_classes = {
            'CobolMath', 'Math', 'Integer', 'Long', 'Double', 'Float',
            'Boolean', 'String', 'BigDecimal', 'Optional', 'Collections',
            'Arrays', 'Objects', 'System', 'Logger', 'LoggerFactory',
        }

        new_content = content
        total_replacements = 0

        for cls_name, field_name in class_to_field.items():
            if cls_name in static_classes:
                continue
            # Replace ClassName.anyMethod( -- not just set/get/is.
            # The LLM may write ClassName.someMethod() for any instance method.
            # We match any method call that starts with a lowercase letter after the dot.
            pattern = re.compile(
                r'(?<![a-zA-Z.])' + re.escape(cls_name) + r'\.([a-z]\w*)\('
            )
            count_before = len(pattern.findall(new_content))
            if count_before > 0:
                new_content = pattern.sub(
                    field_name + r'.\1(', new_content
                )
                total_replacements += count_before

        if total_replacements > 0 and new_content != content:
            fixes.append({
                "type": "static_domain_call_fix",
                "description": f"Replaced {total_replacements} static domain class call(s) with instance field calls",
                "file": str(java_file),
            })
            logger.info(f"[COMPAT] Fixed {total_replacements} static domain calls in {java_file.name}")

        return new_content, fixes

    def _fix_domain_classname_as_variable(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix LLM pattern: String ClassName = null; used as variable instead of param.

        The LLM sometimes declares local variables using the domain CLASS name
        (PascalCase) instead of using the method parameter (camelCase):

            public void process(CustomerRecord customerRecord, CustomerMapDataRecord customerMapData) {
                String CustomerMapDataRecord = null;   // <-- BUG: shadows class name
                String CustomerRecord = null;           // <-- BUG: shadows class name
                doSomething(workingStorage, CustomerMapDataRecord);  // passes String, not domain obj

        Fix: remove the String declaration and replace bare ClassName usages
        (as method arguments) with the correct camelCase parameter name.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        lines = content.split('\n')
        # Step 1: Build a map of ClassName -> paramName from method signatures
        method_sig_pattern = re.compile(
            r'(?:public|private|protected)\s+(?:static\s+)?[\w<>\[\]]+\s+\w+\s*\(([^)]*)\)\s*\{'
        )

        # Java standard library classes that should NEVER be treated as domain classes
        _JAVA_STDLIB_CLASSES = {
            "BigDecimal", "BigInteger", "String", "Integer", "Long", "Double",
            "Float", "Boolean", "Byte", "Short", "Character", "Object",
            "Optional", "List", "Map", "Set", "Collection", "HashMap",
            "ArrayList", "HashSet", "TreeMap", "TreeSet", "LinkedList",
            "Logger", "Exception", "RuntimeException", "StringBuilder",
            "LocalDate", "LocalDateTime", "LocalTime", "Instant",
            "Path", "File", "Date", "Timestamp", "UUID",
        }

        # Also build from class-level field declarations: private final ClassName fieldName;
        field_class_to_name: Dict[str, str] = {}
        for line in lines:
            fm = re.match(
                r'\s*(?:private|protected)\s+(?:final\s+)?([A-Z]\w+)\s+(\w+)\s*;',
                line
            )
            if fm and fm.group(1) not in _JAVA_STDLIB_CLASSES:
                field_class_to_name[fm.group(1)] = fm.group(2)

        total_removals = 0
        total_replacements = 0
        i = 0
        while i < len(lines):
            sig_match = method_sig_pattern.search(lines[i])
            if not sig_match:
                i += 1
                continue

            # Parse parameter types and names: "CustomerRecord customerRecord, ..."
            params_str = sig_match.group(1).strip()
            # Map: ClassName -> paramName
            class_to_param: Dict[str, str] = {}
            if params_str:
                for param in params_str.split(','):
                    parts = param.strip().split()
                    if len(parts) >= 2:
                        ptype = parts[-2]
                        pname = parts[-1]
                        if ptype[0].isupper() and ptype not in _JAVA_STDLIB_CLASSES:
                            class_to_param[ptype] = pname

            # Merge with class-level fields (fields are fallback)
            merged = dict(field_class_to_name)
            merged.update(class_to_param)  # params take priority

            if not merged:
                i += 1
                continue

            # Find method body extent
            depth = 0
            method_start = i
            method_end = i
            for j in range(i, len(lines)):
                depth += lines[j].count('{') - lines[j].count('}')
                if j > i and depth <= 0:
                    method_end = j
                    break
            else:
                method_end = len(lines) - 1

            # Step 2: Within this method body, find and remove "String ClassName = null;"
            # and "ClassName = null;" lines, and also "String paramName = null;" where
            # paramName matches a method parameter that is a domain type.
            # Build reverse map: paramName -> ClassName for detecting camelCase shadows
            param_to_class: Dict[str, str] = {v: k for k, v in merged.items()}
            indices_to_remove = []
            shadowed_params: Dict[str, str] = {}  # varName -> className it shadows
            for j in range(method_start + 1, method_end):
                stripped = lines[j].strip()
                # Pattern: String ClassName = null;  (PascalCase class name as variable)
                m = re.match(r'(\w+)\s+([A-Z]\w+)\s*=\s*null\s*;', stripped)
                if m and m.group(2) in merged:
                    indices_to_remove.append(j)
                    total_removals += 1
                    continue
                # Pattern: String paramName = null;  (camelCase param name shadowed as String)
                m_camel = re.match(r'String\s+(\w+)\s*=\s*null\s*;', stripped)
                if m_camel and m_camel.group(1) in param_to_class:
                    indices_to_remove.append(j)
                    shadowed_params[m_camel.group(1)] = param_to_class[m_camel.group(1)]
                    total_removals += 1
                    continue
                # Pattern: ClassName = null; (bare reassignment)
                m2 = re.match(r'([A-Z]\w+)\s*=\s*null\s*;$', stripped)
                if m2 and m2.group(1) in merged and not re.match(r'\w+\s+\w+', stripped):
                    indices_to_remove.append(j)
                    total_removals += 1

            # Remove flagged lines (reverse order)
            for idx in sorted(indices_to_remove, reverse=True):
                lines.pop(idx)
                # Adjust method_end
                method_end -= 1

            # Step 3: Replace bare ClassName usages (as method arguments) with paramName
            # Only within this method body
            for j in range(method_start + 1, min(method_end + 1, len(lines))):
                original_line = lines[j]
                new_line = original_line
                for cls_name, param_name in merged.items():
                    # Replace ClassName when used as a method argument or assignment RHS
                    # Match: (ClassName) or , ClassName) or , ClassName, or (ClassName,
                    # But NOT ClassName.method() (that's handled by _fix_static_domain_calls)
                    # And NOT "new ClassName(" or "ClassName " as a type declaration
                    # And NOT <ClassName> (generic type parameter)
                    new_line = re.sub(
                        r'(?<![.\w<])' + re.escape(cls_name) + r'(?!\s*\w)(?!\s*\()(?![.>])',
                        param_name,
                        new_line
                    )
                # Also replace shadowed camelCase param names with the class field
                # e.g. mapData -> this.inventoryMapDataRecord (when mapData was String)
                for shadow_name, shadow_class in shadowed_params.items():
                    field_name = field_class_to_name.get(shadow_class)
                    if field_name and shadow_name in new_line:
                        # Replace shadow_name used as method argument with the class field
                        # But not in declarations or as part of longer identifiers
                        new_line = re.sub(
                            r'(?<![.\w])' + re.escape(shadow_name) + r'(?!\w)',
                            field_name,
                            new_line
                        )
                if new_line != original_line:
                    lines[j] = new_line
                    total_replacements += 1

            i = method_end + 1

        new_content = '\n'.join(lines)
        if total_removals > 0 or total_replacements > 0:
            fixes.append({
                "type": "domain_classname_as_variable_fix",
                "description": (
                    f"Removed {total_removals} 'String ClassName = null' declaration(s) "
                    f"and replaced {total_replacements} ClassName->paramName usage(s)"
                ),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {total_removals} class-name-as-variable declarations "
                f"and {total_replacements} usages in {java_file.name}"
            )

        return new_content, fixes

    # ------------------------------------------------------------------
    # String-to-Optional fixer
    # ------------------------------------------------------------------
    def _fix_string_to_optional(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix String variables that should be Optional<DomainClass>.

        The LLM RCA step sometimes introduces:
            String result = null;
            result = repository.findByXxx(...);
            if (result.isPresent()) {
                record = result.get();
        where the repository returns Optional<DomainClass>.

        This fixer detects String variables used with .isPresent()/.get()
        and fixes the declaration to the correct Optional<> type.
        It also scans repository files to determine the correct return type.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Step 1: Find String variables used with .isPresent() or .get()
        # These are clear signals the variable should be Optional<>
        lines = content.split('\n')

        # Find variables used with .isPresent() or .get()
        optional_vars = set()
        for line in lines:
            m = re.search(r'\b(\w+)\.isPresent\(\)', line)
            if m:
                optional_vars.add(m.group(1))
            m = re.search(r'\b(\w+)\.get\(\)', line)
            if m:
                optional_vars.add(m.group(1))

        if not optional_vars:
            return content, fixes

        # Step 2: Scan repository files to find return types of findBy methods
        # Pattern: Optional<ClassName> findByXxx(...)
        repo_return_types: Dict[str, str] = {}  # methodName -> ClassName
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent
        repo_dirs = list(project_root.rglob("repository"))
        for repo_dir in repo_dirs:
            if not repo_dir.is_dir():
                continue
            for rf in repo_dir.glob("*.java"):
                try:
                    repo_content = safe_read_text(rf)
                    for rm in re.finditer(
                        r'Optional<(\w+)>\s+(findBy\w+)\s*\(',
                        repo_content
                    ):
                        repo_return_types[rm.group(2)] = rm.group(1)
                except Exception as e:
                    logger.debug(f"Could not read domain file for type extraction: {e}")

        # Step 3: For each optional_var, find what repo method assigns to it
        # and determine the correct Optional<ClassName> type
        var_to_type: Dict[str, str] = {}
        for line in lines:
            for var in optional_vars:
                # Pattern: var = repository.findByXxx(...)
                m = re.search(
                    r'\b' + re.escape(var) + r'\s*=\s*\w+\.(findBy\w+)\(',
                    line
                )
                if m:
                    method = m.group(1)
                    if method in repo_return_types:
                        var_to_type[var] = repo_return_types[method]

        if not var_to_type:
            return content, fixes

        # Step 4: Fix declarations and assignments
        fix_count = 0
        new_lines = []
        for line in lines:
            new_line = line
            for var, cls_name in var_to_type.items():
                opt_type = "Optional<" + cls_name + ">"
                # Fix: String var = null; -> Optional<ClassName> var = null;
                decl_pattern = re.compile(
                    r'\bString\s+' + re.escape(var) + r'\s*=\s*null\s*;'
                )
                if decl_pattern.search(new_line):
                    new_line = decl_pattern.sub(
                        opt_type + " " + var + " = Optional.empty();",
                        new_line
                    )
                    fix_count += 1

                # Also fix: ClassName var = null; where ClassName != Optional
                # (sometimes LLM RCA uses the entity class directly)
                entity_decl = re.compile(
                    r'\b' + re.escape(cls_name) + r'\s+' + re.escape(var)
                    + r'\s*=\s*null\s*;'
                )
                if entity_decl.search(new_line):
                    new_line = entity_decl.sub(
                        opt_type + " " + var + " = Optional.empty();",
                        new_line
                    )
                    fix_count += 1

                # Fix: record = var.get(); where record is String
                # -> ClassName record = var.get();
                get_pattern = re.compile(
                    r'^(\s*)(\w+)\s*=\s*' + re.escape(var) + r'\.get\(\)\s*;'
                )
                gm = get_pattern.match(new_line)
                if gm:
                    record_var = gm.group(2)
                    # Check if record_var was declared as String earlier
                    for prev_line in new_lines:
                        if re.search(
                            r'\bString\s+' + re.escape(record_var) + r'\s*=',
                            prev_line
                        ):
                            # Fix the previous declaration
                            for idx, pl in enumerate(new_lines):
                                fixed = re.sub(
                                    r'\bString\s+' + re.escape(record_var)
                                    + r'\s*=\s*null\s*;',
                                    cls_name + " " + record_var + " = null;",
                                    pl
                                )
                                if fixed != pl:
                                    new_lines[idx] = fixed
                                    fix_count += 1
                                    break
                            break

            new_lines.append(new_line)

        content = '\n'.join(new_lines)

        if fix_count > 0:
            fixes.append({
                "type": "string_to_optional_fix",
                "description": (
                    f"Fixed {fix_count} String variable(s) that should be "
                    f"Optional<DomainClass>"),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {fix_count} String->Optional type(s) "
                f"in {java_file.name}")

        return content, fixes

    def _fix_string_equals_numeric_getter(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix String.equals() comparisons against getters that return numeric types.

        The LLM sometimes generates:
            "0".equals(commarea.getCommResultCode())
        where getCommResultCode() returns Integer. String.equals(Integer) is
        always false -- a silent runtime bug the compiler cannot catch.

        This fixer scans domain entity files in the same project to build a
        map of getter names that return Integer/Long/int/long, then rewrites
        the comparison to use proper numeric equality.

        Also handles the reverse form:
            commarea.getCommResultCode().equals("0")
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Step 1: Build set of getter names that return numeric types
        # by scanning domain files in the same project
        numeric_getters = set()
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent
        domain_dirs = list(project_root.rglob("domain")) + list(project_root.rglob("entity"))
        for domain_dir in domain_dirs:
            if not domain_dir.is_dir():
                continue
            for df in domain_dir.glob("*.java"):
                try:
                    domain_content = safe_read_text(df)
                    # Match: public Integer getXxx() or public int getXxx()
                    for gm in re.finditer(
                        r'public\s+(Integer|Long|int|long)\s+(get\w+)\s*\(',
                        domain_content
                    ):
                        numeric_getters.add(gm.group(2))
                except Exception as e:
                    logger.debug(f"Could not read domain file for type extraction: {e}")

        if not numeric_getters:
            return content, fixes

        fix_count = 0

        # Step 2a: Fix "number".equals(obj.getXxx())
        # Pattern: "digits".equals( <expr>.getXxx() )
        # Also handles: !"digits".equals(...)
        def _replace_str_equals_getter(m):
            nonlocal fix_count
            negate = m.group(1) or ""
            num_str = m.group(2)
            obj_expr = m.group(3)
            getter = m.group(4)
            if getter not in numeric_getters:
                return m.group(0)
            fix_count += 1
            op = "!=" if negate == "!" else "=="
            try:
                num_val = int(num_str)
            except ValueError:
                num_val = num_str
            return f"{obj_expr}.{getter}() {op} {num_val}"

        pattern_a = re.compile(
            r'(!?)"(\d+)"\.equals\(\s*(\w+(?:\.\w+)*)\.(get\w+)\(\)\s*\)'
        )
        content = pattern_a.sub(_replace_str_equals_getter, content)

        # Step 2b: Fix obj.getXxx().equals("number") and !obj.getXxx().equals("number")
        def _replace_getter_equals_str(m):
            nonlocal fix_count
            negate = m.group(1) or ""
            obj_expr = m.group(2)
            getter = m.group(3)
            num_str = m.group(4)
            if getter not in numeric_getters:
                return m.group(0)
            fix_count += 1
            op = "!=" if negate == "!" else "=="
            try:
                num_val = int(num_str)
            except ValueError:
                num_val = num_str
            return f"{obj_expr}.{getter}() {op} {num_val}"

        pattern_b = re.compile(
            r'(!?)(\w+(?:\.\w+)*)\.(get\w+)\(\)\.equals\(\s*"(\d+)"\s*\)'
        )
        content = pattern_b.sub(_replace_getter_equals_str, content)

        if fix_count > 0:
            fixes.append({
                "type": "string_equals_numeric_getter_fix",
                "description": (
                    f"Fixed {fix_count} String.equals(Integer/Long) comparison(s) "
                    f"to use numeric equality"
                ),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {fix_count} String-vs-numeric getter comparison(s) "
                f"in {java_file.name}"
            )

        return content, fixes

    # ------------------------------------------------------------------
    # Hallucinated getter fixer (data-driven)
    # ------------------------------------------------------------------
    def _fix_hallucinated_getters(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix LLM-hallucinated getter/setter calls that don't exist on domain classes.

        Scans domain files to build a set of actual getter/setter names, then
        finds calls in service files to getters/setters that don't exist.
        For missing setters: comments out the line.
        For missing getters: attempts fuzzy match to a real getter and replaces.
        Only operates on service files.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Step 1: Build map of ClassName -> set of actual method names
        # by scanning domain files in the same project
        class_methods: Dict[str, set] = {}
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent
        domain_dirs = list(project_root.rglob("domain")) + list(project_root.rglob("entity"))
        for domain_dir in domain_dirs:
            if not domain_dir.is_dir():
                continue
            for df in domain_dir.glob("*.java"):
                try:
                    domain_content = safe_read_text(df)
                    class_name = df.stem
                    methods = set()
                    for gm in re.finditer(
                        r'public\s+\S+\s+((?:get|set|is)\w+)\s*\(',
                        domain_content
                    ):
                        methods.add(gm.group(1))
                    class_methods[class_name] = methods
                except Exception as e:
                    logger.debug(f"Could not read domain file for type extraction: {e}")

        if not class_methods:
            return content, fixes

        # Step 2: Build field->ClassName map from field declarations in this file
        field_to_class: Dict[str, str] = {}
        for fm in re.finditer(
            r'(?:private|protected)\s+(?:final\s+)?([A-Z]\w+)\s+(\w+)\s*;',
            content
        ):
            field_to_class[fm.group(2)] = fm.group(1)

        if not field_to_class:
            return content, fixes

        # Helper: find closest matching method by common substring
        def _find_closest_method(bad_name, actual_methods):
            """Find the actual method whose name is closest to bad_name."""
            prefix = bad_name[:3]  # get/set/is
            suffix = bad_name[3:]  # the field part
            suffix_lower = suffix.lower()
            best = None
            best_score = 0
            for m in actual_methods:
                if not m.startswith(prefix):
                    continue
                m_suffix = m[3:] if m.startswith(("get", "set")) else m[2:]
                m_lower = m_suffix.lower()
                # Score: length of longest common substring
                score = 0
                for i in range(len(suffix_lower)):
                    for j in range(i + 1, len(suffix_lower) + 1):
                        sub = suffix_lower[i:j]
                        if sub in m_lower and len(sub) > score:
                            score = len(sub)
                if score > best_score and score >= 3:
                    best_score = score
                    best = m
            return best

        # Step 3: Find calls to non-existent getters/setters
        fix_count = 0
        lines = content.split('\n')
        new_lines = []
        for line in lines:
            # Match: this.fieldName.getXxx() or this.fieldName.setXxx(...)
            # or fieldName.getXxx() or fieldName.setXxx(...)
            call_match = re.search(
                r'(?:this\.)?(\w+)\.((?:get|set|is)\w+)\s*\(',
                line
            )
            if call_match:
                field_name = call_match.group(1)
                method_name = call_match.group(2)
                if field_name in field_to_class:
                    cls = field_to_class[field_name]
                    if cls in class_methods:
                        actual_methods = class_methods[cls]
                        if method_name not in actual_methods:
                            stripped = line.strip()
                            if method_name.startswith('set'):
                                # Setter on its own line: comment out
                                if stripped.startswith(('this.' + field_name, field_name)):
                                    new_lines.append(
                                        line[:len(line) - len(line.lstrip())]
                                        + '// REMOVED: ' + stripped
                                    )
                                    fix_count += 1
                                    continue
                            elif method_name.startswith(('get', 'is')):
                                # Getter: try fuzzy match to real method
                                closest = _find_closest_method(
                                    method_name, actual_methods)
                                if closest:
                                    new_line = line.replace(
                                        method_name + '(', closest + '(', 1)
                                    new_lines.append(new_line)
                                    fix_count += 1
                                    continue
            new_lines.append(line)

        content = '\n'.join(new_lines)

        if fix_count > 0:
            fixes.append({
                "type": "hallucinated_getter_fix",
                "description": (
                    f"Fixed {fix_count} call(s) to non-existent "
                    f"getters/setters on domain classes"),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {fix_count} hallucinated getter/setter(s) "
                f"in {java_file.name}")

        return content, fixes


    # ------------------------------------------------------------------
    # Unnecessary toString/toPlainString conversion fixer
    # ------------------------------------------------------------------
    def _fix_unnecessary_tostring_conversion(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix setter(value.toString()) where setter expects the original type.

        The LLM sometimes converts a value to String before passing it to a
        setter that expects the original type:
          mapData.setMapProdPrice(unitPrice.toPlainString())  -- setter wants BigDecimal
          mapData.setMapProdQty(qtyOnHand.toString())         -- setter wants Integer

        This fixer scans domain files for setter parameter types, then removes
        the unnecessary .toString()/.toPlainString() conversion.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Build setter type map from domain files
        setter_types: Dict[str, str] = {}
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent
        domain_dirs = list(project_root.rglob("domain")) + list(project_root.rglob("entity"))
        for domain_dir in domain_dirs:
            if not domain_dir.is_dir():
                continue
            for df in domain_dir.glob("*.java"):
                try:
                    domain_content = safe_read_text(df)
                    for sm in re.finditer(
                        r'public\s+void\s+(set\w+)\s*\(\s*(\w+)\s+\w+\s*\)',
                        domain_content
                    ):
                        setter_types[sm.group(1)] = sm.group(2)
                except Exception as e:
                    logger.debug(f"Could not read domain file for type extraction: {e}")

        if not setter_types:
            return content, fixes

        fix_count = 0

        # Pattern: .setXxx(expr.toString()) or .setXxx(expr.toPlainString())
        # where setXxx expects a non-String type
        def _fix_tostring(m):
            nonlocal fix_count
            prefix = m.group(1)
            setter = m.group(2)
            expr = m.group(3)
            conversion = m.group(4)
            if setter not in setter_types:
                return m.group(0)
            expected_type = setter_types[setter]
            if expected_type == "String":
                return m.group(0)  # setter wants String, conversion is correct
            # Setter wants non-String type -- remove the conversion
            fix_count += 1
            return prefix + setter + "(" + expr + ")"

        # Match: .setXxx(something.toString()) or .setXxx(something.toPlainString())
        # Also handles ternary: expr == null ? null : expr.toPlainString()
        pattern = re.compile(
            r'(\.\s*)(set\w+)\('
            r'(\w+(?:\.\w+\(\))?)'  # the expression (var or var.getXxx())
            r'\.(toString|toPlainString)\(\)'
            r'\)'
        )
        content = pattern.sub(_fix_tostring, content)

        # Also handle ternary pattern:
        # .setXxx(expr == null ? null : expr.toPlainString())
        def _fix_ternary_tostring(m):
            nonlocal fix_count
            prefix = m.group(1)
            setter = m.group(2)
            expr1 = m.group(3)
            expr2 = m.group(4)
            if setter not in setter_types:
                return m.group(0)
            expected_type = setter_types[setter]
            if expected_type == "String":
                return m.group(0)
            fix_count += 1
            return prefix + setter + "(" + expr1 + ")"

        ternary_pattern = re.compile(
            r'(\.\s*)(set\w+)\('
            r'(\w+(?:\.\w+\(\))?)\s*==\s*null\s*\?\s*null\s*:\s*'
            r'(\w+(?:\.\w+\(\))?)\.(toString|toPlainString)\(\)'
            r'\)'
        )
        content = ternary_pattern.sub(_fix_ternary_tostring, content)

        if fix_count > 0:
            fixes.append({
                "type": "unnecessary_tostring_fix",
                "description": (
                    f"Removed {fix_count} unnecessary toString/toPlainString "
                    f"conversion(s) where setter expects original type"),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Removed {fix_count} unnecessary toString conversion(s) "
                f"in {java_file.name}")

        return content, fixes

    # ------------------------------------------------------------------
    # Boolean-String comparison fixer
    # ------------------------------------------------------------------
    def _fix_boolean_string_comparison(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix String comparison against boolean getters.

        The LLM generates patterns like:
            "Y".equals(this.productRecord.getProdDiscontinued())
            !"Y".equals(this.productRecord.getProdAvailable())
        where getProdDiscontinued()/getProdAvailable() return boolean.

        For 88-level conditions, the domain class has isXxx() methods that
        return the correct boolean test. This fixer:
        1. Scans domain files to find boolean getters
        2. Replaces "Y".equals(obj.getBoolGetter()) with obj.getBoolGetter()
        3. Replaces !"Y".equals(obj.getBoolGetter()) with !obj.getBoolGetter()
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Step 1: Build set of getter names that return boolean
        boolean_getters: Dict[str, str] = {}  # getterName -> return type
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent
        domain_dirs = list(project_root.rglob("domain")) + list(project_root.rglob("entity"))
        for domain_dir in domain_dirs:
            if not domain_dir.is_dir():
                continue
            for df in domain_dir.glob("*.java"):
                try:
                    domain_content = safe_read_text(df)
                    for gm in re.finditer(
                        r'public\s+(boolean)\s+(get\w+|is\w+)\s*\(',
                        domain_content
                    ):
                        boolean_getters[gm.group(2)] = gm.group(1)
                except Exception as e:
                    logger.debug(f"Could not read domain file for type extraction: {e}")

        if not boolean_getters:
            return content, fixes

        fix_count = 0

        # Pattern A: "Y".equals(obj.getBoolGetter()) -> obj.getBoolGetter()
        # Also handles: !"Y".equals(obj.getBoolGetter()) -> !obj.getBoolGetter()
        def _replace_str_equals_bool(m):
            nonlocal fix_count
            negate = m.group(1) or ""
            obj_expr = m.group(3)
            getter = m.group(4)
            if getter not in boolean_getters:
                return m.group(0)
            fix_count += 1
            if negate == "!":
                return "!" + obj_expr + "." + getter + "()"
            return obj_expr + "." + getter + "()"

        pattern_a = re.compile(
            r'(!?)"[YyTt1]"\.equals\(\s*((?:this\.)?(\w+(?:\.\w+)*))\.(get\w+|is\w+)\(\)\s*\)'
        )
        content = pattern_a.sub(_replace_str_equals_bool, content)

        # Pattern B: obj.getBoolGetter().equals("Y") -> obj.getBoolGetter()
        def _replace_bool_equals_str(m):
            nonlocal fix_count
            negate = m.group(1) or ""
            obj_expr = m.group(2)
            getter = m.group(3)
            if getter not in boolean_getters:
                return m.group(0)
            fix_count += 1
            if negate == "!":
                return "!" + obj_expr + "." + getter + "()"
            return obj_expr + "." + getter + "()"

        pattern_b = re.compile(
            r'(!?)(\w+(?:\.\w+)*)\.(get\w+|is\w+)\(\)\.equals\(\s*"[YyTt1]"\s*\)'
        )
        content = pattern_b.sub(_replace_bool_equals_str, content)

        if fix_count > 0:
            fixes.append({
                "type": "boolean_string_comparison_fix",
                "description": (
                    f"Fixed {fix_count} String comparison(s) against boolean "
                    f"getter(s) to use direct boolean value"),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {fix_count} boolean-vs-String comparison(s) "
                f"in {java_file.name}")

        return content, fixes

    # ------------------------------------------------------------------
    # Integer/BigDecimal mismatch fixer
    # ------------------------------------------------------------------
    def _fix_integer_bigdecimal_mismatch(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix Integer/BigDecimal type mismatches in service files.

        The LLM generates code that mixes Integer and BigDecimal types:
        1. setPriceDiscountPct(0) where setter expects BigDecimal
           -> setPriceDiscountPct(BigDecimal.ZERO)
        2. Integer.compareTo(BigDecimal.ZERO) -- Integer has no compareTo(BigDecimal)
           -> Integer.compareTo(0)
        3. CobolMath.add/subtract(Integer, BigDecimal) -- returns BigDecimal
           but assigned to Integer setter
        4. setProdQtyOnHand(BigDecimal) where setter expects Integer
           -> setProdQtyOnHand(bigDecimalVal.intValue())

        This fixer scans domain files to build a type map, then fixes mismatches.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        # Step 1: Build getter/setter type maps from domain files
        # getter_name -> return_type, setter_name -> param_type
        getter_types: Dict[str, str] = {}
        setter_types: Dict[str, str] = {}
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent
        domain_dirs = list(project_root.rglob("domain")) + list(project_root.rglob("entity"))
        for domain_dir in domain_dirs:
            if not domain_dir.is_dir():
                continue
            for df in domain_dir.glob("*.java"):
                try:
                    domain_content = safe_read_text(df)
                    for gm in re.finditer(
                        r'public\s+(\w+)\s+(get\w+)\s*\(\)',
                        domain_content
                    ):
                        getter_types[gm.group(2)] = gm.group(1)
                    for sm in re.finditer(
                        r'public\s+void\s+(set\w+)\s*\(\s*(\w+)\s+\w+\s*\)',
                        domain_content
                    ):
                        setter_types[sm.group(1)] = sm.group(2)
                except Exception as e:
                    logger.debug(f"Could not read domain file for type extraction: {e}")

        if not getter_types and not setter_types:
            return content, fixes

        fix_count = 0

        # Fix A: setter(0) or setter(intLiteral) where setter expects BigDecimal
        # Pattern: .setXxx(0) or .setXxx(123)
        def _fix_int_literal_to_bigdecimal(m):
            nonlocal fix_count
            prefix = m.group(1)
            setter = m.group(2)
            literal = m.group(3)
            if setter not in setter_types:
                return m.group(0)
            if setter_types[setter] != "BigDecimal":
                return m.group(0)
            fix_count += 1
            if literal == "0":
                return prefix + setter + "(BigDecimal.ZERO)"
            return prefix + setter + '(new BigDecimal("' + literal + '"))'

        pattern_a = re.compile(
            r'(\.\s*)(set\w+)\(\s*(\d+)\s*\)'
        )
        content = pattern_a.sub(_fix_int_literal_to_bigdecimal, content)

        # Fix B: Integer.compareTo(BigDecimal.ZERO) -> Integer.compareTo(0)
        # or Integer.compareTo(new BigDecimal(...))
        # Pattern: getXxx().compareTo(BigDecimal.ZERO)
        # where getXxx() returns Integer
        def _fix_integer_compareto_bigdecimal(m):
            nonlocal fix_count
            prefix = m.group(1)
            getter = m.group(2)
            bd_expr = m.group(3)
            if getter not in getter_types:
                return m.group(0)
            if getter_types[getter] not in ("Integer", "int"):
                return m.group(0)
            fix_count += 1
            # Convert BigDecimal expression to int
            if "ZERO" in bd_expr:
                return prefix + getter + "().compareTo(0)"
            if "ONE" in bd_expr:
                return prefix + getter + "().compareTo(1)"
            # new BigDecimal("N") -> N
            num_match = re.search(r'"(\d+)"', bd_expr)
            if num_match:
                return prefix + getter + "().compareTo(" + num_match.group(1) + ")"
            return m.group(0)

        pattern_b = re.compile(
            r'(\.\s*)(get\w+)\(\)\.compareTo\(\s*(BigDecimal\.\w+|new\s+BigDecimal\([^)]+\))\s*\)'
        )
        content = pattern_b.sub(_fix_integer_compareto_bigdecimal, content)

        # Fix C: setXxx(bigDecimalExpr) where setter expects Integer
        # Pattern: .setXxx(CobolMath.subtract(...)) or .setXxx(someVar) where
        # someVar is BigDecimal but setter expects Integer
        # We handle the CobolMath case: wrap with .intValue()
        #
        # IMPORTANT: Use balanced-paren matching instead of regex to handle
        # deeply nested expressions like CobolMath.add(CobolMath.subtract(...), ...).
        # Also skip if .intValue() is already present (template generator may have added it).
        def _apply_fix_c(text: str) -> str:
            nonlocal fix_count
            # Find setter calls that contain CobolMath
            # Pattern: .setXxx( ... CobolMath ... )
            setter_pattern = re.compile(r'\.\s*(set\w+)\(')
            result_parts = []
            last_end = 0
            for sm in setter_pattern.finditer(text):
                setter_name = sm.group(1)
                open_paren_pos = sm.end() - 1  # position of '('
                # Find the matching closing paren using balanced counting
                depth = 1
                i = open_paren_pos + 1
                while i < len(text) and depth > 0:
                    if text[i] == '(':
                        depth += 1
                    elif text[i] == ')':
                        depth -= 1
                    i += 1
                if depth != 0:
                    continue  # unbalanced, skip
                close_paren_pos = i - 1
                inner_expr = text[open_paren_pos + 1:close_paren_pos].strip()
                # Check if this setter expects Integer and has a CobolMath expression
                if setter_name not in setter_types:
                    continue
                if setter_types[setter_name] not in ("Integer", "int"):
                    continue
                if "CobolMath." not in inner_expr and "BigDecimal" not in inner_expr:
                    continue
                # Skip if .intValue() is already present in the expression
                if ".intValue()" in inner_expr:
                    continue
                # Apply the fix: wrap with (..).intValue()
                fix_count += 1
                result_parts.append(text[last_end:open_paren_pos + 1])
                result_parts.append("(" + inner_expr + ").intValue()")
                result_parts.append(")")
                last_end = close_paren_pos + 1
            if result_parts:
                result_parts.append(text[last_end:])
                return "".join(result_parts)
            return text

        content = _apply_fix_c(content)

        # Fix D: BigDecimal localVar = obj.getIntegerGetter()
        # where getter returns Integer -> wrap with BigDecimal.valueOf()
        def _fix_integer_getter_to_bigdecimal_var(m):
            nonlocal fix_count
            indent = m.group(1)
            var_name = m.group(2)
            obj_expr = m.group(3)
            getter = m.group(4)
            if getter not in getter_types:
                return m.group(0)
            if getter_types[getter] not in ("Integer", "int"):
                return m.group(0)
            fix_count += 1
            return (indent + "BigDecimal " + var_name + " = "
                    + obj_expr + "." + getter
                    + "() != null ? new BigDecimal("
                    + obj_expr + "." + getter + "()) : null;")

        pattern_d = re.compile(
            r'^(\s*)BigDecimal\s+(\w+)\s*=\s*(?:this\.)?(\w+(?:\.\w+)*)\.(get\w+)\(\)\s*;',
            re.MULTILINE
        )
        content = pattern_d.sub(_fix_integer_getter_to_bigdecimal_var, content)

        # Fix E: CobolMath.xxx(obj.getIntegerGetter(), ...) where getter returns Integer
        # Wrap Integer getters inside CobolMath calls with BigDecimal.valueOf()
        def _fix_cobolmath_integer_args(m):
            nonlocal fix_count
            full_match = m.group(0)
            method_prefix = m.group(1)  # CobolMath.xxx(
            args_rest = m.group(2)      # everything after opening paren

            def _wrap_if_integer(gm):
                nonlocal fix_count
                obj = gm.group(1)
                getter = gm.group(2)
                if getter in getter_types and getter_types[getter] in ("Integer", "int"):
                    full_expr = f"{obj}.{getter}()"
                    # Check if this getter call is already wrapped in BigDecimal.valueOf()
                    # by looking at the text BEFORE the match in args_rest
                    start_pos = gm.start()
                    prefix_text = args_rest[:start_pos]
                    if prefix_text.rstrip().endswith("BigDecimal.valueOf("):
                        return gm.group(0)  # Already wrapped, skip
                    fix_count += 1
                    return f"BigDecimal.valueOf({full_expr})"
                return gm.group(0)

            new_args = re.sub(
                r'((?:this\.)?(?:\b\w+(?:\.\w+)*))\.(get\w+)\(\)',
                _wrap_if_integer,
                args_rest
            )
            if new_args != args_rest:
                return method_prefix + new_args
            return full_match

        pattern_e = re.compile(r'(CobolMath\.\w+\()([^;]+)')
        content = pattern_e.sub(_fix_cobolmath_integer_args, content)

        if fix_count > 0:
            fixes.append({
                "type": "integer_bigdecimal_mismatch_fix",
                "description": (
                    f"Fixed {fix_count} Integer/BigDecimal type mismatch(es)"),
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Fixed {fix_count} Integer/BigDecimal mismatch(es) "
                f"in {java_file.name}")

        return content, fixes

    # ------------------------------------------------------------------
    # 88-level boolean method injection for domain classes
    # ------------------------------------------------------------------
    def _fix_missing_88_level_methods(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Add missing isXxx() boolean methods for 88-level conditions to domain classes.

        When the LLM calls productRecord.isProdAvailable() but the domain class
        only has getProdStatus(), this fixer reads the blueprint to find 88-level
        conditions and adds the computed isXxx() methods to the domain class.
        """
        fixes: List[Dict[str, Any]] = []
        if "/domain/" not in str(java_file).lower() and "/entity/" not in str(java_file).lower():
            return content, fixes

        # Find the blueprint.json
        project_root = java_file.parent
        while project_root.name and project_root.name not in ("src", "java_code"):
            project_root = project_root.parent

        blueprint_path = None
        # Check standard locations relative to java_code directory
        for candidate in [
            project_root / "blueprint.json",
            project_root.parent / "blueprint.json",
            project_root.parent / "blueprint" / "blueprint.json",  # <conversion>/blueprint/blueprint.json
        ]:
            if candidate.exists():
                blueprint_path = candidate
                break

        # Also check _debug_snapshots
        if not blueprint_path:
            debug_dir = project_root
            while debug_dir.parent != debug_dir:
                snap = debug_dir / "_debug_snapshots" / "blueprint.json"
                if snap.exists():
                    blueprint_path = snap
                    break
                debug_dir = debug_dir.parent

        if not blueprint_path:
            return content, fixes

        try:
            import json
            blueprint = json.loads(safe_read_text(blueprint_path))
        except Exception:
            return content, fixes

        # Determine which entity this file represents
        class_match = re.search(r'public\s+class\s+(\w+)', content)
        if not class_match:
            return content, fixes
        class_name = class_match.group(1)

        # Find all 88-level conditions in the blueprint that should be on this class
        # Check: OrphanedConditions entity for conditions with parent_record matching this class
        # Also check: this entity's own boolean_methods
        methods_to_add = []

        for entity in blueprint.get("entities", []):
            entity_name = entity.get("name", "")

            # Case 1: This IS the entity — check its boolean_methods
            if entity_name == class_name:
                for bm in entity.get("boolean_methods", []):
                    method_name = bm.get("name", "")
                    if not method_name:
                        continue
                    # Check if method already exists (handle whitespace variations)
                    if f"public boolean {method_name}()" in content:
                        continue
                    if re.search(rf'boolean\s+{re.escape(method_name)}\s*\(', content):
                        continue
                    methods_to_add.append(bm)
                continue

            # Case 2: OrphanedConditions has conditions with parent_record
            # matching this class's mapped_from_record
            if entity_name == "OrphanedConditions":
                for field in entity.get("fields", []):
                    if not field.get("is_88_level"):
                        continue
                    parent_record = field.get("parent_record", "")
                    getter_name = field.get("getter_name", "")
                    # Check if this condition's parent_record maps to our class
                    # e.g., parent_record="PRODUCT-RECORD" -> class_name="ProductRecord"
                    for ent in blueprint.get("entities", []):
                        if ent.get("name") == class_name:
                            mapped = ent.get("mapped_from_record", "")
                            if mapped and mapped == parent_record:
                                if not getter_name:
                                    continue
                                if f"public boolean {getter_name}()" in content:
                                    continue
                                if re.search(rf'boolean\s+{re.escape(getter_name)}\s*\(', content):
                                    continue
                                methods_to_add.append({
                                    "name": getter_name,
                                    "condition_name": field.get("condition_name", ""),
                                    "parent_field": field.get("parent_field", ""),
                                    "condition_values": field.get("condition_values", []),
                                })

        if not methods_to_add:
            return content, fixes

        # Generate the methods and insert before the closing brace of the class
        generated_methods = []
        seen_names = set()
        for bm in methods_to_add:
            method_name = bm.get("name", "")
            if not method_name or method_name in seen_names:
                continue
            seen_names.add(method_name)

            parent_field = bm.get("parent_field", "")
            condition_values = bm.get("condition_values", [])
            condition_name = bm.get("condition_name", "")

            # Determine parent field camelCase name
            parent_camel = self._to_camel_case(parent_field) if parent_field else ""

            # Check if parent field exists in this class
            parent_exists = parent_camel and re.search(
                r'private\s+\w+\s+' + re.escape(parent_camel) + r'\s*;', content
            )

            if parent_exists and condition_values:
                if len(condition_values) == 1:
                    check_logic = f'"{condition_values[0]}".equals({parent_camel})'
                else:
                    checks = [f'"{v}".equals({parent_camel})' for v in condition_values]
                    check_logic = " || ".join(checks)
            else:
                # Parent field doesn't exist — add it and generate the method
                # First add the parent field if not present
                if parent_camel and not parent_exists:
                    # Add parent field declaration
                    field_decl = f"    private String {parent_camel};"
                    getter_pascal = parent_camel[0].upper() + parent_camel[1:]
                    getter_setter = (
                        f"    public String get{getter_pascal}() {{ return {parent_camel}; }}\n"
                        f"    public void set{getter_pascal}(String {parent_camel}) {{ this.{parent_camel} = {parent_camel}; }}"
                    )
                    # Insert field after last field declaration
                    last_field_pos = -1
                    lines = content.split('\n')
                    for idx, line in enumerate(lines):
                        if re.match(r'\s+private\s+\w+', line):
                            last_field_pos = idx
                    if last_field_pos >= 0:
                        lines.insert(last_field_pos + 1, field_decl)
                        # Find insertion point for getter/setter (before closing brace)
                        content = '\n'.join(lines)
                    # Add getter/setter before class closing brace
                    content = content.rstrip()
                    if content.endswith('}'):
                        content = content[:-1] + '\n' + getter_setter + '\n}'

                    parent_exists = True

                if parent_exists and condition_values:
                    if len(condition_values) == 1:
                        check_logic = f'"{condition_values[0]}".equals({parent_camel})'
                    else:
                        checks = [f'"{v}".equals({parent_camel})' for v in condition_values]
                        check_logic = " || ".join(checks)
                else:
                    check_logic = f"{parent_camel} != null"

            method_code = (
                f"\n    /**\n"
                f"     * 88-level condition: {condition_name}\n"
                f"     * Tests if {parent_field} has value(s): {condition_values}\n"
                f"     */\n"
                f"    public boolean {method_name}() {{\n"
                f"        return {check_logic};\n"
                f"    }}"
            )
            generated_methods.append(method_code)

        if generated_methods:
            # Insert before the last closing brace
            content = content.rstrip()
            if content.endswith('}'):
                content = content[:-1] + '\n'.join(generated_methods) + '\n}'

            fixes.append({
                "type": "missing_88_level_method_fix",
                "description": f"Added {len(generated_methods)} missing 88-level boolean method(s)",
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Added {len(generated_methods)} missing 88-level method(s) "
                f"in {java_file.name}")

        return content, fixes

    # ------------------------------------------------------------------
    # Final field reassignment fix
    # ------------------------------------------------------------------
    def _fix_final_field_reassignment(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix 'cannot assign a value to final variable' errors.

        The LLM sometimes generates ``private final Type field = init;`` with
        an inline initializer AND a constructor that reassigns the field.
        Java forbids reassigning a ``final`` field after inline initialization.

        Strategy: find ``private final Type field = ...;`` declarations where
        the same field is assigned in a constructor (``this.field = ...``).
        Remove the ``final`` keyword from the declaration, keeping the inline
        initializer so the no-arg constructors still work.
        """
        fixes: List[Dict[str, Any]] = []
        lines = content.split('\n')

        # Step 1: Find all ``private final Type field = value;`` declarations
        final_field_re = re.compile(
            r'^(\s*)(private\s+)final(\s+\w+(?:<[^>]+>)?\s+)(\w+)(\s*=\s*.+;)$'
        )
        # Step 2: Find all constructor assignments ``this.field = ...``
        constructor_assign_re = re.compile(r'\bthis\.(\w+)\s*=\s*')

        # Collect fields assigned in constructors
        assigned_in_constructor: set = set()
        in_constructor = False
        brace_depth = 0
        for line in lines:
            stripped = line.strip()
            # Detect constructor: public/protected ClassName(
            if re.match(r'^\s*(?:public|protected|private)\s+\w+\s*\(', stripped) and '{' in stripped:
                in_constructor = True
                brace_depth = stripped.count('{') - stripped.count('}')
                for m in constructor_assign_re.finditer(stripped):
                    assigned_in_constructor.add(m.group(1))
                continue
            if in_constructor:
                brace_depth += stripped.count('{') - stripped.count('}')
                for m in constructor_assign_re.finditer(stripped):
                    assigned_in_constructor.add(m.group(1))
                if brace_depth <= 0:
                    in_constructor = False

        if not assigned_in_constructor:
            return content, fixes

        # Step 3: Remove ``final`` from declarations of fields assigned in constructors
        changed = False
        for i, line in enumerate(lines):
            m = final_field_re.match(line)
            if m:
                field_name = m.group(4)
                if field_name in assigned_in_constructor:
                    # Remove 'final' keyword: private final Type field = val; -> private Type field = val;
                    lines[i] = f"{m.group(1)}{m.group(2)}{m.group(3)}{field_name}{m.group(5)}"
                    changed = True
                    fixes.append({
                        "type": "final_field_reassignment_fix",
                        "line": i + 1,
                        "field": field_name,
                        "description": f"Removed 'final' from '{field_name}' (reassigned in constructor)",
                    })

        if changed:
            content = '\n'.join(lines)
            logger.info(
                f"[COMPAT] Fixed {len(fixes)} final field reassignment(s) in {java_file.name}")

        return content, fixes

    @staticmethod
    def _to_camel_case(name: str) -> str:
        """Convert COBOL-STYLE-NAME or PascalCase to camelCase."""
        if not name:
            return name
        if '-' in name or '_' in name:
            parts = re.split(r'[-_]', name)
            return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])
        # Already camelCase or PascalCase
        return name[0].lower() + name[1:]

    # ------------------------------------------------------------------
    # Duplicate variable declaration removal
    # ------------------------------------------------------------------
    def _fix_duplicate_variable_declarations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Remove duplicate local variable declarations within method bodies.

        Gate C fixers and LLM RCA can introduce duplicate declarations like:
            Optional<ProductRecord> existing = Optional.empty();
            ProductRecord record = null;
            Optional<ProductRecord> existing = Optional.empty();  // duplicate
            ProductRecord record = null;                          // duplicate

        This fixer scans each method body and removes duplicate declarations,
        keeping only the first occurrence.
        """
        fixes: List[Dict[str, Any]] = []
        if "/service/" not in str(java_file).lower() and "service" not in java_file.stem.lower():
            return content, fixes

        lines = content.split('\n')
        method_sig_pattern = re.compile(
            r'(?:public|private|protected)\s+(?:static\s+)?[\w<>\[\]]+\s+\w+\s*\(([^)]*)\)\s*\{'
        )

        total_removals = 0
        i = 0
        while i < len(lines):
            if not method_sig_pattern.search(lines[i]):
                i += 1
                continue

            # Find method body extent
            depth = 0
            method_start = i
            method_end = i
            for j in range(i, len(lines)):
                depth += lines[j].count('{') - lines[j].count('}')
                if j > i and depth <= 0:
                    method_end = j
                    break
            else:
                method_end = len(lines) - 1

            # Track variable declarations within this method
            seen_decls: set = set()
            indices_to_remove = []
            for j in range(method_start + 1, method_end):
                stripped = lines[j].strip()
                # Match variable declarations: Type varName = ...;
                # Also match: Optional<Type> varName = ...;
                dm = re.match(
                    r'((?:\w+(?:<[\w<>,\s]+>)?)\s+(\w+))\s*=\s*[^;]+;$',
                    stripped
                )
                if dm:
                    decl_key = dm.group(1).strip()  # "Type varName"
                    var_name = dm.group(2)
                    # Normalize: "Optional<ProductRecord> existing"
                    if decl_key in seen_decls:
                        indices_to_remove.append(j)
                        total_removals += 1
                    else:
                        seen_decls.add(decl_key)
                # Also match bare reassignment that duplicates: varName = ...;
                # Only remove if it's a simple "varName = null;" or "varName = Optional.empty();"
                # and the variable was already declared
                am = re.match(r'(\w+)\s*=\s*(null|Optional\.empty\(\))\s*;$', stripped)
                if am:
                    var_name = am.group(1)
                    # Check if this var was already declared
                    for dk in seen_decls:
                        if dk.endswith(' ' + var_name):
                            indices_to_remove.append(j)
                            total_removals += 1
                            break

            # Remove flagged lines (reverse order)
            for idx in sorted(indices_to_remove, reverse=True):
                lines.pop(idx)
                method_end -= 1

            i = method_end + 1

        new_content = '\n'.join(lines)
        if total_removals > 0:
            fixes.append({
                "type": "duplicate_variable_declaration_fix",
                "description": f"Removed {total_removals} duplicate variable declaration(s)",
                "file": str(java_file),
            })
            logger.info(
                f"[COMPAT] Removed {total_removals} duplicate variable declaration(s) "
                f"in {java_file.name}")

        return new_content, fixes

    def _fix_duplicate_method_declarations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Remove duplicate method declarations in domain/entity classes.

        The template generator and LLM can both produce isXxx() methods for
        88-level conditions, resulting in duplicate method definitions.
        This fixer keeps the LAST occurrence (the 88-level computed version)
        and removes earlier simple getters.
        """
        fixes: List[Dict[str, Any]] = []
        if "/domain/" not in str(java_file).lower() and "/entity/" not in str(java_file).lower():
            return content, fixes

        lines = content.split('\n')
        # Find all method declarations: public <type> <name>(<params>) {
        method_pattern = re.compile(
            r'^(\s*)public\s+(\w+)\s+(\w+)\s*\(([^)]*)\)\s*\{'
        )

        # Collect all method signatures and their line ranges
        method_occurrences: Dict[str, List[Tuple[int, int]]] = {}  # sig -> [(start, end), ...]
        i = 0
        while i < len(lines):
            m = method_pattern.match(lines[i])
            if m:
                method_sig = f"{m.group(3)}({m.group(4).strip()})"  # e.g. "isActionInquiry()"
                start = i
                # Find the end of this method (matching closing brace)
                depth = 0
                for j in range(i, len(lines)):
                    depth += lines[j].count('{') - lines[j].count('}')
                    if depth <= 0:
                        end = j
                        break
                else:
                    end = len(lines) - 1
                if method_sig not in method_occurrences:
                    method_occurrences[method_sig] = []
                method_occurrences[method_sig].append((start, end))
                i = end + 1
            else:
                i += 1

        # Find duplicates and mark earlier occurrences for removal
        # Also remove any Javadoc comment block immediately before the method
        lines_to_remove = set()
        total_removals = 0
        for sig, occurrences in method_occurrences.items():
            if len(occurrences) <= 1:
                continue
            # Keep the last occurrence (the 88-level computed version), remove earlier ones
            for start, end in occurrences[:-1]:
                # Also remove preceding Javadoc/comment block
                comment_start = start
                for k in range(start - 1, -1, -1):
                    stripped = lines[k].strip()
                    if stripped.startswith('*') or stripped.startswith('/**') or stripped == '*/':
                        comment_start = k
                    elif stripped == '':
                        comment_start = k
                    else:
                        break
                for k in range(comment_start, end + 1):
                    lines_to_remove.add(k)
                total_removals += 1

        if not lines_to_remove:
            return content, fixes

        new_lines = [line for idx, line in enumerate(lines) if idx not in lines_to_remove]
        new_content = '\n'.join(new_lines)

        fixes.append({
            "type": "duplicate_method_declaration_fix",
            "description": f"Removed {total_removals} duplicate method declaration(s)",
            "file": str(java_file),
        })
        logger.info(
            f"[COMPAT] Removed {total_removals} duplicate method declaration(s) "
            f"in {java_file.name}")

        return new_content, fixes

    # ------------------------------------------------------------------
    # Import helper
    # ------------------------------------------------------------------
    def _add_import(self, content: str, import_statement: str) -> str:
        full_import = f"import {import_statement};"
        if full_import in content:
            return content
        lines = content.split("\n")
        import_index = -1
        for i, line in enumerate(lines):
            if line.strip().startswith("import "):
                import_index = i
        if import_index >= 0:
            lines.insert(import_index + 1, full_import)
        else:
            for i, line in enumerate(lines):
                if line.strip().startswith("package "):
                    lines.insert(i + 2, full_import)
                    break
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # EBCDIC / defensive programming
    # ------------------------------------------------------------------
    def _add_basic_defensive_programming_to_dao(self, dao_content: str) -> str:
        method_pattern = r'(public void loadFromBytes\(byte\[\] cobolBytes\) \{[^}]*)(Objects\.requireNonNull[^;]+;)'

        def _add_defensive(match):
            method_start = match.group(1)
            null_check = match.group(2)
            return method_start + f"""        {null_check}
        
        // Basic defensive programming: Ensure minimum required size
        if (cobolBytes.length < 10) {{
            byte[] paddedBytes = new byte[Math.max(cobolBytes.length, 10)];
            System.arraycopy(cobolBytes, 0, paddedBytes, 0, cobolBytes.length);
            for (int i = cobolBytes.length; i < paddedBytes.length; i++) {{
                paddedBytes[i] = (byte) 0x40; // EBCDIC space
            }}
            cobolBytes = paddedBytes;
        }}"""

        return re.sub(method_pattern, _add_defensive, dao_content, flags=re.DOTALL)

    def analyze_cobol_layout_from_dao(self, dao_content: str) -> Dict[str, Any]:
        """Analyze COBOL layout from DAO comments to determine required byte array size."""
        layout_info: Dict[str, Any] = {"fields": [], "total_size": 0, "comments": []}
        layout_pattern = r'// - (\w+(?:-\w+)*) @ offset (\d+) len (\d+) usage=(\w+)'
        for field_name, offset, length, usage in re.findall(layout_pattern, dao_content):
            layout_info["fields"].append({
                "name": field_name, "offset": int(offset),
                "length": int(length), "usage": usage,
                "is_numeric": usage in ["DISPLAY", "COMP", "COMP-3", "BINARY"],
            })
        if layout_info["fields"]:
            mx = max(layout_info["fields"], key=lambda f: f["offset"] + f["length"])
            layout_info["total_size"] = mx["offset"] + mx["length"]
        return layout_info

    def generate_ebcdic_padding_logic(self, layout_info: Dict[str, Any]) -> str:
        """Generate EBCDIC padding logic based on field layout."""
        fields = layout_info["fields"]
        if not fields:
            return '                paddedBytes[i] = (byte) 0x40; // EBCDIC space'
        conditions = []
        for field in fields:
            s, e = field["offset"], field["offset"] + field["length"]
            pad_byte = "0xF0" if field["is_numeric"] else "0x40"
            label = "EBCDIC '0' for numeric" if field["is_numeric"] else "EBCDIC space for text"
            conditions.append(f"if (i >= {s} && i < {e}) {{")
            conditions.append(f"                    paddedBytes[i] = (byte) {pad_byte}; // {label} field {field['name']}")
            conditions.append("                }")
        conditions.extend(["else {", "                    paddedBytes[i] = (byte) 0x40; // EBCDIC space (default)", "                }"])
        return "\n                ".join(conditions)

    # ------------------------------------------------------------------
    # toString helpers
    # ------------------------------------------------------------------
    def _looks_like_domain_class(self, java_file: Path) -> bool:
        try:
            content = safe_read_text(java_file)
            indicators = [
                "implements Serializable" in content,
                "private static final long serialVersionUID" in content,
                bool(re.search(r'private\s+\w+\s+\w+;', content)),
                bool(re.search(r'public\s+\w+\s+get\w+\(\)', content)),
                bool(re.search(r'public\s+void\s+set\w+\(', content)),
            ]
            return sum(indicators) >= 3
        except Exception:
            return False

    def _has_tostring_method(self, content: str) -> bool:
        return bool(re.search(r'public\s+String\s+toString\s*\(\)', content))

    def _extract_class_info(self, content: str) -> Optional[Dict[str, Any]]:
        class_match = re.search(r'public\s+class\s+(\w+)', content)
        if not class_match:
            return None
        fields = []
        for m in re.finditer(r'private\s+(\w+(?:<[^>]+>)?)\s+(\w+);', content):
            fields.append({"name": m.group(2), "type": m.group(1)})
        return {"class_name": class_match.group(1), "fields": fields}

    def _generate_tostring_method(self, class_info: Dict[str, Any]) -> str:
        cn = class_info["class_name"]
        fields = class_info["fields"]
        if not fields:
            return f'\n    @Override\n    public String toString() {{\n        return "{cn}{{}}";\n    }}'
        parts = [f'"{f["name"]}=" + {f["name"]}' for f in fields]
        field_str = " + \", \" + ".join(parts)
        return f'\n    @Override\n    public String toString() {{\n        return "{cn}{{" +\n                {field_str} +\n                \'}}\';\n    }}'

    def _add_tostring_to_class(self, content: str, tostring_method: str) -> str:
        lines = content.split("\n")
        insert_idx = len(lines) - 1
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].strip() == "}":
                insert_idx = i
                break
        lines.insert(insert_idx, tostring_method)
        return "\n".join(lines)
