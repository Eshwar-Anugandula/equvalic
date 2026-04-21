"""
Hidden Dependency Detector

Detects and eliminates hidden dependencies in Java code to ensure:
1. No Lombok usage
2. No Reflection usage
3. No Runtime code generation
4. All getters, setters, and methods are explicitly defined

These rules ensure transparent, maintainable Java code without magic.
"""

import re
from typing import Dict, List, Tuple, Any, Optional, Set
from pathlib import Path
import ast


class HiddenDependencyDetector:
    """
    Detects hidden dependencies in Java code that violate transparency rules.
    
    FORBIDDEN DEPENDENCIES:
    1. Lombok annotations (@Data, @Getter, @Setter, etc.)
    2. Reflection usage (Class.forName, getDeclaredMethod, etc.)
    3. Runtime code generation (Proxy, CGLIB, etc.)
    4. Missing explicit getters/setters
    """
    
    def __init__(self):
        self.logger = SystemLogger("core.hidden_dependency_detector")
        
        # Lombok annotations to detect
        self.lombok_annotations = {
            '@Data', '@Getter', '@Setter', '@NoArgsConstructor', '@AllArgsConstructor',
            '@RequiredArgsConstructor', '@ToString', '@EqualsAndHashCode', '@Builder',
            '@Value', '@With', '@Accessors', '@FieldDefaults', '@Synchronized',
            '@SneakyThrows', '@Cleanup', '@NonNull', '@Nullable'
        }
        
        # Reflection patterns to detect
        self.reflection_patterns = {
            r'Class\.forName\s*\(',
            r'\.getClass\s*\(\)\s*\.',
            r'\.getDeclaredMethod\s*\(',
            r'\.getMethod\s*\(',
            r'\.getDeclaredField\s*\(',
            r'\.getField\s*\(',
            r'\.getDeclaredConstructor\s*\(',
            r'\.getConstructor\s*\(',
            r'\.newInstance\s*\(',
            r'Method\.invoke\s*\(',
            r'Field\.set\s*\(',
            r'Field\.get\s*\(',
            r'Constructor\.newInstance\s*\(',
            r'Modifier\.',
            r'\.isAnnotationPresent\s*\(',
            r'\.getAnnotation\s*\(',
            r'\.getAnnotations\s*\(',
        }
        
        # Runtime code generation patterns
        self.codegen_patterns = {
            r'Proxy\.newProxyInstance\s*\(',
            r'InvocationHandler',
            r'CGLIB',
            r'ByteBuddy',
            r'Javassist',
            r'ASM\.',
            r'ClassWriter',
            r'MethodVisitor',
            r'FieldVisitor',
            r'AnnotationVisitor',
            r'\.defineClass\s*\(',
            r'DynamicType',
            r'ClassLoader\.defineClass',
        }
        
        # Common imports that indicate hidden dependencies
        self.forbidden_imports = {
            'lombok.*',
            'java.lang.reflect.*',
            'net.sf.cglib.*',
            'org.springframework.cglib.*',
            'net.bytebuddy.*',
            'javassist.*',
            'org.objectweb.asm.*',
            'java.lang.reflect.Proxy',
            'java.lang.reflect.InvocationHandler',
        }
    
    def detect_hidden_dependencies(self, java_code: str, class_name: str) -> Dict[str, Any]:
        """
        Detect hidden dependencies in Java code.
        
        Args:
            java_code: Java source code
            class_name: Name of the Java class
            
        Returns:
            Detection result with violations and suggestions
        """
        violations = []
        
        # Check for Lombok usage
        lombok_violations = self._detect_lombok_usage(java_code)
        violations.extend(lombok_violations)
        
        # Check for Reflection usage
        reflection_violations = self._detect_reflection_usage(java_code)
        violations.extend(reflection_violations)
        
        # Check for Runtime code generation
        codegen_violations = self._detect_codegen_usage(java_code)
        violations.extend(codegen_violations)
        
        # Check for forbidden imports
        import_violations = self._detect_forbidden_imports(java_code)
        violations.extend(import_violations)
        
        # Check for missing explicit getters/setters
        missing_methods = self._detect_missing_explicit_methods(java_code)
        violations.extend(missing_methods)
        
        return {
            "class_name": class_name,
            "violations": violations,
            "compliant": len(violations) == 0,
            "hidden_dependencies_found": len(violations) > 0
        }
    
    def _detect_lombok_usage(self, java_code: str) -> List[Dict[str, Any]]:
        """Detect Lombok annotation usage"""
        violations = []
        lines = java_code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            for lombok_annotation in self.lombok_annotations:
                if lombok_annotation in stripped_line:
                    violations.append({
                        "rule": "LOMBOK_USAGE_FORBIDDEN",
                        "severity": "error",
                        "message": f"Lombok annotation '{lombok_annotation}' is forbidden - use explicit methods",
                        "line": line_num,
                        "annotation": lombok_annotation,
                        "code_snippet": stripped_line,
                        "fix_type": "remove_lombok_add_explicit_methods"
                    })
        
        return violations
    
    def _detect_reflection_usage(self, java_code: str) -> List[Dict[str, Any]]:
        """Detect Reflection API usage"""
        violations = []
        lines = java_code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            # Skip comments
            if stripped_line.startswith('//') or stripped_line.startswith('/*'):
                continue
            
            for pattern in self.reflection_patterns:
                if re.search(pattern, line, re.IGNORECASE):
                    violations.append({
                        "rule": "REFLECTION_USAGE_FORBIDDEN",
                        "severity": "error",
                        "message": f"Reflection usage is forbidden - use explicit method calls",
                        "line": line_num,
                        "pattern": pattern,
                        "code_snippet": stripped_line,
                        "fix_type": "replace_reflection_with_explicit_calls"
                    })
                    break  # Only report one violation per line
        
        return violations
    
    def _detect_codegen_usage(self, java_code: str) -> List[Dict[str, Any]]:
        """Detect runtime code generation usage"""
        violations = []
        lines = java_code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            # Skip comments
            if stripped_line.startswith('//') or stripped_line.startswith('/*'):
                continue
            
            for pattern in self.codegen_patterns:
                if re.search(pattern, line, re.IGNORECASE):
                    violations.append({
                        "rule": "RUNTIME_CODEGEN_FORBIDDEN",
                        "severity": "error",
                        "message": f"Runtime code generation is forbidden - use explicit classes",
                        "line": line_num,
                        "pattern": pattern,
                        "code_snippet": stripped_line,
                        "fix_type": "replace_codegen_with_explicit_classes"
                    })
                    break  # Only report one violation per line
        
        return violations
    
    def _detect_forbidden_imports(self, java_code: str) -> List[Dict[str, Any]]:
        """Detect forbidden import statements"""
        violations = []
        lines = java_code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            if stripped_line.startswith('import '):
                import_statement = stripped_line[7:].rstrip(';').strip()
                
                for forbidden_import in self.forbidden_imports:
                    # Handle wildcard imports
                    if forbidden_import.endswith('*'):
                        base_package = forbidden_import[:-1]
                        if import_statement.startswith(base_package):
                            violations.append({
                                "rule": "FORBIDDEN_IMPORT",
                                "severity": "error",
                                "message": f"Import '{import_statement}' introduces hidden dependencies",
                                "line": line_num,
                                "import_statement": import_statement,
                                "code_snippet": stripped_line,
                                "fix_type": "remove_forbidden_import"
                            })
                            break
                    else:
                        if import_statement == forbidden_import:
                            violations.append({
                                "rule": "FORBIDDEN_IMPORT",
                                "severity": "error",
                                "message": f"Import '{import_statement}' introduces hidden dependencies",
                                "line": line_num,
                                "import_statement": import_statement,
                                "code_snippet": stripped_line,
                                "fix_type": "remove_forbidden_import"
                            })
                            break
        
        return violations
    
    def _detect_missing_explicit_methods(self, java_code: str) -> List[Dict[str, Any]]:
        """Detect missing explicit getters/setters for fields"""
        violations = []
        
        # Extract fields and methods
        fields = self._extract_fields(java_code)
        methods = self._extract_method_names(java_code)
        
        for field in fields:
            field_name = field["name"]
            field_type = field["type"]
            
            # Check for getter
            expected_getter = f"get{field_name[0].upper()}{field_name[1:]}"
            expected_boolean_getter = f"is{field_name[0].upper()}{field_name[1:]}"
            
            has_getter = (expected_getter in methods or 
                         (field_type.lower() == 'boolean' and expected_boolean_getter in methods))
            
            if not has_getter:
                violations.append({
                    "rule": "MISSING_EXPLICIT_GETTER",
                    "severity": "warning",
                    "message": f"Field '{field_name}' missing explicit getter method",
                    "field_name": field_name,
                    "field_type": field_type,
                    "expected_getter": expected_boolean_getter if field_type.lower() == 'boolean' else expected_getter,
                    "line": field["line"],
                    "fix_type": "add_explicit_getter"
                })
            
            # Check for setter (only for non-final fields)
            if not field["is_final"]:
                expected_setter = f"set{field_name[0].upper()}{field_name[1:]}"
                
                if expected_setter not in methods:
                    violations.append({
                        "rule": "MISSING_EXPLICIT_SETTER",
                        "severity": "warning",
                        "message": f"Field '{field_name}' missing explicit setter method",
                        "field_name": field_name,
                        "field_type": field_type,
                        "expected_setter": expected_setter,
                        "line": field["line"],
                        "fix_type": "add_explicit_setter"
                    })
        
        return violations
    
    def _extract_fields(self, java_code: str) -> List[Dict[str, Any]]:
        """Extract field information from Java code"""
        fields = []
        lines = java_code.split('\n')
        
        # Pattern to match field declarations (class-level fields only)
        field_pattern = r'^\s*(private|protected|public)\s+(static\s+)?(final\s+)?(\w+(?:<[^>]+>)?)\s+(\w+)\s*[=;]'
        
        in_method = False
        brace_count = 0
        
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            # Skip comments
            if stripped_line.startswith('//') or stripped_line.startswith('/*'):
                continue
            
            # Track if we're inside a method (skip local variables)
            if '(' in line and ')' in line and '{' in line:
                in_method = True
                brace_count = 1
                continue
            
            if in_method:
                brace_count += line.count('{') - line.count('}')
                if brace_count <= 0:
                    in_method = False
                continue
            
            match = re.search(field_pattern, line)
            if match:
                visibility = match.group(1)
                is_static = bool(match.group(2))
                is_final = bool(match.group(3))
                field_type = match.group(4)
                field_name = match.group(5)
                
                # Skip constants (static final fields typically don't need getters/setters)
                if is_static and is_final:
                    continue
                
                # Skip serialVersionUID (special case)
                if field_name == 'serialVersionUID':
                    continue
                
                fields.append({
                    "name": field_name,
                    "type": field_type,
                    "visibility": visibility,
                    "is_static": is_static,
                    "is_final": is_final,
                    "line": line_num
                })
        
        return fields
    
    def _extract_method_names(self, java_code: str) -> Set[str]:
        """Extract method names from Java code"""
        method_names = set()
        
        # Pattern to match method declarations
        method_pattern = r'(public|private|protected)?\s*(static)?\s*\w+\s+(\w+)\s*\([^)]*\)\s*\{'
        
        for match in re.finditer(method_pattern, java_code):
            method_name = match.group(3)
            # Skip constructors (start with uppercase)
            if not method_name[0].isupper():
                method_names.add(method_name)
        
        return method_names
    
    def eliminate_hidden_dependencies(self, java_code: str, class_name: str) -> str:
        """
        Eliminate hidden dependencies by replacing them with explicit code.
        
        Args:
            java_code: Java source code
            class_name: Java class name
            
        Returns:
            Java code with hidden dependencies eliminated
        """
        detection_result = self.detect_hidden_dependencies(java_code, class_name)
        
        if detection_result["compliant"]:
            return java_code
        
        fixed_code = java_code
        
        for violation in detection_result["violations"]:
            if violation["fix_type"] == "remove_lombok_add_explicit_methods":
                fixed_code = self._remove_lombok_annotation(fixed_code, violation)
            elif violation["fix_type"] == "remove_forbidden_import":
                fixed_code = self._remove_forbidden_import(fixed_code, violation)
            elif violation["fix_type"] == "replace_reflection_with_explicit_calls":
                fixed_code = self._replace_reflection_usage(fixed_code, violation)
            elif violation["fix_type"] == "replace_codegen_with_explicit_classes":
                fixed_code = self._replace_codegen_usage(fixed_code, violation)
            elif violation["fix_type"] == "add_explicit_getter":
                fixed_code = self._add_explicit_getter(fixed_code, violation)
            elif violation["fix_type"] == "add_explicit_setter":
                fixed_code = self._add_explicit_setter(fixed_code, violation)
        
        self.logger.info(f"Eliminated hidden dependencies for class: {class_name}")
        return fixed_code
    
    def _remove_lombok_annotation(self, java_code: str, violation: Dict[str, Any]) -> str:
        """Remove Lombok annotation from code"""
        annotation = violation["annotation"]
        lines = java_code.split('\n')
        
        for i, line in enumerate(lines):
            if annotation in line:
                # Remove the entire line if it only contains the annotation
                if line.strip() == annotation:
                    lines[i] = ""
                else:
                    # Remove just the annotation from the line
                    lines[i] = line.replace(annotation, "").strip()
        
        return '\n'.join(lines)
    
    def _remove_forbidden_import(self, java_code: str, violation: Dict[str, Any]) -> str:
        """Remove forbidden import statement"""
        import_statement = violation["import_statement"]
        lines = java_code.split('\n')
        
        for i, line in enumerate(lines):
            if f"import {import_statement}" in line:
                lines[i] = ""
                break
        
        return '\n'.join(lines)
    
    def _add_explicit_getter(self, java_code: str, violation: Dict[str, Any]) -> str:
        """Add explicit getter method"""
        field_name = violation["field_name"]
        field_type = violation["field_type"]
        expected_getter = violation["expected_getter"]
        
        getter_method = f'''
    /**
     * Explicit getter for {field_name} field.
     * No hidden dependencies - explicitly defined.
     */
    public {field_type} {expected_getter}() {{
        return {field_name};
    }}'''
        
        # Find the end of the class and insert the getter
        class_end_pattern = r'}\s*$'
        if re.search(class_end_pattern, java_code):
            # Insert before the last closing brace
            insertion_point = java_code.rfind('}')
            return java_code[:insertion_point] + getter_method + '\n' + java_code[insertion_point:]
        
        return java_code + getter_method
    
    def _add_explicit_setter(self, java_code: str, violation: Dict[str, Any]) -> str:
        """Add explicit setter method"""
        field_name = violation["field_name"]
        field_type = violation["field_type"]
        expected_setter = violation["expected_setter"]
        
        setter_method = f'''
    /**
     * Explicit setter for {field_name} field.
     * No hidden dependencies - explicitly defined.
     */
    public void {expected_setter}({field_type} {field_name}) {{
        this.{field_name} = {field_name};
    }}'''
        
        # Find the end of the class and insert the setter
        class_end_pattern = r'}\s*$'
        if re.search(class_end_pattern, java_code):
            # Insert before the last closing brace
            insertion_point = java_code.rfind('}')
            return java_code[:insertion_point] + setter_method + '\n' + java_code[insertion_point:]
        
        return java_code + setter_method
    
    def _replace_reflection_usage(self, java_code: str, violation: Dict[str, Any]) -> str:
        """Replace reflection usage with explicit code or comments"""
        line_num = violation.get("line", 0)
        lines = java_code.split('\n')
        
        if 0 < line_num <= len(lines):
            original_line = lines[line_num - 1]
            # Comment out the reflection line and add explanation
            lines[line_num - 1] = f"        // REMOVED: {original_line.strip()} - Reflection usage forbidden"
            lines.insert(line_num, "        // TODO: Replace with explicit method calls - no reflection allowed")
        
        return '\n'.join(lines)
    
    def _replace_codegen_usage(self, java_code: str, violation: Dict[str, Any]) -> str:
        """Replace runtime code generation with explicit code or comments"""
        line_num = violation.get("line", 0)
        lines = java_code.split('\n')
        
        if 0 < line_num <= len(lines):
            original_line = lines[line_num - 1]
            # Comment out the codegen line and add explanation
            lines[line_num - 1] = f"        // REMOVED: {original_line.strip()} - Runtime code generation forbidden"
            lines.insert(line_num, "        // TODO: Replace with explicit classes - no runtime code generation allowed")
        
        return '\n'.join(lines)
    
    def validate_all_java_files(self, java_directory: str) -> Dict[str, Any]:
        """
        Validate all Java files in a directory for hidden dependencies.
        
        Args:
            java_directory: Directory containing Java files
            
        Returns:
            Validation results for all Java files
        """
        java_dir = Path(java_directory)
        results = {
            "total_files": 0,
            "java_files": 0,
            "compliant_files": 0,
            "files_with_violations": 0,
            "total_violations": 0,
            "results": []
        }
        
        if not java_dir.exists():
            self.logger.warning(f"Java directory does not exist: {java_directory}")
            return results
        
        for java_file in java_dir.glob("**/*.java"):
            results["total_files"] += 1
            
            try:
                content = java_file.read_text(encoding="utf-8")
                class_name = java_file.stem
                
                detection_result = self.detect_hidden_dependencies(content, class_name)
                detection_result["file_path"] = str(java_file)
                
                results["results"].append(detection_result)
                results["java_files"] += 1
                
                if detection_result["compliant"]:
                    results["compliant_files"] += 1
                else:
                    results["files_with_violations"] += 1
                    results["total_violations"] += len(detection_result["violations"])
                    
            except Exception as e:
                self.logger.error(f"Error validating Java file {java_file}: {e}")
                results["results"].append({
                    "file_path": str(java_file),
                    "error": str(e),
                    "compliant": False
                })
        
        return results
    
    def eliminate_all_hidden_dependencies(self, java_directory: str, backup: bool = True) -> Dict[str, Any]:
        """
        Eliminate hidden dependencies for all Java files in a directory.
        
        Args:
            java_directory: Directory containing Java files
            backup: Whether to create backups before modifying files
            
        Returns:
            Elimination results
        """
        validation_results = self.validate_all_java_files(java_directory)
        
        elimination_results = {
            "files_processed": 0,
            "files_fixed": 0,
            "files_already_compliant": 0,
            "files_with_errors": 0,
            "total_violations_fixed": 0,
            "results": []
        }
        
        for result in validation_results["results"]:
            if result.get("error"):
                elimination_results["files_with_errors"] += 1
                continue
            
            elimination_results["files_processed"] += 1
            
            if result["compliant"]:
                elimination_results["files_already_compliant"] += 1
                continue
            
            # Fix the file
            try:
                file_path = Path(result["file_path"])
                original_content = file_path.read_text(encoding="utf-8")
                
                # Create backup if requested
                if backup:
                    backup_path = file_path.with_suffix(".java.backup")
                    backup_path.write_text(original_content, encoding="utf-8")
                    self.logger.info(f"Created backup: {backup_path}")
                
                # Eliminate hidden dependencies
                fixed_content = self.eliminate_hidden_dependencies(
                    original_content, 
                    result["class_name"]
                )
                
                # Write fixed content
                file_path.write_text(fixed_content, encoding="utf-8")
                
                elimination_results["files_fixed"] += 1
                elimination_results["total_violations_fixed"] += len(result["violations"])
                
                self.logger.info(f"Eliminated hidden dependencies for: {file_path}")
                
                elimination_results["results"].append({
                    "file_path": str(file_path),
                    "fixed": True,
                    "violations_fixed": len(result["violations"]),
                    "violations": result["violations"]
                })
                
            except Exception as e:
                self.logger.error(f"Error eliminating dependencies for {result['file_path']}: {e}")
                elimination_results["files_with_errors"] += 1
                elimination_results["results"].append({
                    "file_path": result["file_path"],
                    "error": str(e),
                    "fixed": False
                })
        
        return elimination_results


def validate_hidden_dependencies(java_directory: str = "src/main/java") -> Dict[str, Any]:
    """
    Validate all Java files for hidden dependencies.
    
    Args:
        java_directory: Directory containing Java files
        
    Returns:
        Validation results
    """
    detector = HiddenDependencyDetector()
    return detector.validate_all_java_files(java_directory)


def eliminate_hidden_dependencies(java_directory: str = "src/main/java", backup: bool = True) -> Dict[str, Any]:
    """
    Eliminate hidden dependencies for all Java files.
    
    Args:
        java_directory: Directory containing Java files
        backup: Whether to create backups before modifying files
        
    Returns:
        Elimination results
    """
    detector = HiddenDependencyDetector()
    return detector.eliminate_all_hidden_dependencies(java_directory, backup)


if __name__ == "__main__":
    # Example usage
    detector = HiddenDependencyDetector()
    
    # Test with sample Java code containing hidden dependencies
    sample_java_code = '''
import lombok.Data;
import java.lang.reflect.Method;
from utils.system_logging import SystemLogger

@Data
public class CustomerService {
    private String customerName;
    private boolean active;
    
    public void processCustomer() {
        // Bad: Using reflection
        Class<?> clazz = Class.forName("com.example.Customer");
        Method method = clazz.getDeclaredMethod("process");
        method.invoke(null);
    }
}
'''
    
    print("Testing Hidden Dependency Detection:")
    print("=" * 50)
    
    # Detect
    result = detector.detect_hidden_dependencies(sample_java_code, "CustomerService")
    print(f"Class: {result['class_name']}")
    print(f"Compliant: {result['compliant']}")
    print(f"Violations: {len(result['violations'])}")
    
    for violation in result['violations']:
        print(f"  - {violation['rule']}: {violation['message']}")
    
    # Eliminate
    print("\nEliminating hidden dependencies...")
    fixed_code = detector.eliminate_hidden_dependencies(sample_java_code, "CustomerService")
    
    print("\nFixed Java code:")
    print("-" * 30)
    print(fixed_code)