"""
Method Naming Convention Enforcer

Enforces proper Java method naming conventions for COBOL-to-Java conversion:
1. COBOL paragraphs -> camelCase Java methods
2. Boolean getters must start with 'is'
3. Method names must be descriptive and consistent
4. Avoid ambiguous names (e.g., processconversion)

These rules ensure idiomatic Java code and maintainability.
"""

import re
import logging
from typing import Dict, List, Tuple, Any, Optional, Set
from pathlib import Path
from utils.path_utils import safe_write_text


class MethodNamingEnforcer:
    """
    Enforces proper Java method naming conventions.
    
    NAMING RULES:
    1. COBOL paragraphs -> camelCase Java methods
    2. Boolean getters must start with 'is'
    3. Method names must be descriptive and consistent
    4. Avoid ambiguous names
    """
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        
        # Common COBOL paragraph patterns and their Java equivalents
        self.cobol_to_java_patterns = {
            # Bug 7: Avoid Object.finalize() override — 3000-FINALIZE -> doFinalize
            r'[0-9]+-FINALIZE': 'doFinalize',
            r'FINALIZE': 'doFinalize',
            # Common COBOL paragraph patterns
            r'PROCESS-CUSTOMER-DATA': 'processCustomerData',
            r'CALCULATE-TOTALS': 'calculateTotals',
            r'VALIDATE-INPUT': 'validateInput',
            r'WRITE-REPORT': 'writeReport',
            r'READ-FILE': 'readFile',
            r'UPDATE-RECORD': 'updateRecord',
            r'DELETE-RECORD': 'deleteRecord',
            r'INITIALIZE-VARIABLES': 'initializeVariables',
            r'CLEANUP-RESOURCES': 'cleanupResources',
            r'HANDLE-ERROR': 'handleError',
        }
        
        # Ambiguous method names to avoid
        self.ambiguous_names = {
            'processconversion': 'processConversion',
            'processdata': 'processData',
            'handlerequest': 'handleRequest',
            'validateinput': 'validateInput',
            'calculatetotal': 'calculateTotal',
            'updaterecord': 'updateRecord',
            'deleterecord': 'deleteRecord',
            'readfile': 'readFile',
            'writefile': 'writeFile',
            'initvars': 'initializeVariables',
            'cleanup': 'cleanupResources',
            'process': 'processData',
            'handle': 'handleRequest',
            'calc': 'calculate',
            'init': 'initialize',
        }
        
        # Boolean method prefixes that should use 'is'
        self.boolean_prefixes = {
            'check', 'verify', 'validate', 'test', 'has', 'can', 'should', 'will'
        }
    
    def validate_java_methods(self, java_code: str, class_name: str) -> Dict[str, Any]:
        """
        Validate Java method names for proper naming conventions.
        
        Args:
            java_code: Java source code
            class_name: Name of the Java class
            
        Returns:
            Validation result with violations and suggestions
        """
        violations = []
        methods = self._extract_methods(java_code)
        
        for method in methods:
            method_violations = self._validate_single_method(method)
            violations.extend(method_violations)
        
        return {
            "class_name": class_name,
            "methods_analyzed": len(methods),
            "violations": violations,
            "compliant": len(violations) == 0,
            "methods": methods
        }
    
    def _extract_methods(self, java_code: str) -> List[Dict[str, Any]]:
        """Extract method information from Java code"""
        methods = []
        
        # Pattern to match method declarations
        method_pattern = r'(public|private|protected)?\s*(static)?\s*(\w+)\s+(\w+)\s*\([^)]*\)\s*\{'
        
        for match in re.finditer(method_pattern, java_code, re.MULTILINE):
            visibility = match.group(1) or 'package'
            is_static = bool(match.group(2))
            return_type = match.group(3)
            method_name = match.group(4)
            
            # Skip constructors
            if method_name[0].isupper():
                continue
            
            methods.append({
                "name": method_name,
                "return_type": return_type,
                "visibility": visibility,
                "is_static": is_static,
                "is_boolean": return_type.lower() in ['boolean', 'bool'],
                "line": java_code[:match.start()].count('\n') + 1
            })
        
        return methods
    
    def _validate_single_method(self, method: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Validate a single method for naming convention violations"""
        violations = []
        method_name = method["name"]
        
        # Rule 1: Check camelCase convention
        if not self._is_camel_case(method_name):
            violations.append({
                "rule": "NOT_CAMEL_CASE",
                "severity": "error",
                "message": f"Method '{method_name}' is not in camelCase",
                "method_name": method_name,
                "suggested_name": self._to_camel_case(method_name),
                "line": method["line"],
                "fix_type": "convert_to_camel_case"
            })
        
        # Rule 2: Boolean getters must start with 'is'
        if method["is_boolean"] and method_name.startswith("get"):
            # Handle getIsXxx -> isXxx (remove redundant 'Is')
            if method_name.startswith("getIs"):
                suggested_name = "is" + method_name[5:]  # Remove 'getIs', add 'is'
            else:
                suggested_name = "is" + method_name[3:]  # Replace 'get' with 'is'
            
            violations.append({
                "rule": "BOOLEAN_GETTER_WRONG_PREFIX",
                "severity": "error",
                "message": f"Boolean getter '{method_name}' should start with 'is', not 'get'",
                "method_name": method_name,
                "suggested_name": suggested_name,
                "line": method["line"],
                "fix_type": "fix_boolean_getter_prefix"
            })
        
        # Rule 3: Check for ambiguous names
        if method_name.lower() in self.ambiguous_names:
            suggested_name = self.ambiguous_names[method_name.lower()]
            violations.append({
                "rule": "AMBIGUOUS_METHOD_NAME",
                "severity": "warning",
                "message": f"Method name '{method_name}' is ambiguous and should be more descriptive",
                "method_name": method_name,
                "suggested_name": suggested_name,
                "line": method["line"],
                "fix_type": "fix_ambiguous_name"
            })
        # Also check for common ambiguous patterns
        elif re.match(r'^process[a-z]+$', method_name.lower()) and len(method_name) > 10:
            # processconversion, processdata, etc.
            camel_version = self._to_camel_case(method_name)
            if camel_version != method_name:
                violations.append({
                    "rule": "AMBIGUOUS_METHOD_NAME",
                    "severity": "warning",
                    "message": f"Method name '{method_name}' should be properly camelCased",
                    "method_name": method_name,
                    "suggested_name": camel_version,
                    "line": method["line"],
                    "fix_type": "fix_ambiguous_name"
                })
        
        # Rule 4: Check for descriptive naming
        if len(method_name) < 3 or method_name in ['do', 'run', 'go', 'exec']:
            violations.append({
                "rule": "NON_DESCRIPTIVE_NAME",
                "severity": "warning",
                "message": f"Method name '{method_name}' is too short or non-descriptive",
                "method_name": method_name,
                "suggested_name": self._suggest_descriptive_name(method_name),
                "line": method["line"],
                "fix_type": "make_descriptive"
            })
        
        # Rule 5: Check for proper boolean method naming
        if method["is_boolean"] and not method_name.startswith(('is', 'has', 'can', 'should', 'will')):
            for prefix in self.boolean_prefixes:
                if method_name.startswith(prefix):
                    suggested_name = "is" + method_name[0].upper() + method_name[1:]
                    violations.append({
                        "rule": "BOOLEAN_METHOD_WRONG_PREFIX",
                        "severity": "warning",
                        "message": f"Boolean method '{method_name}' should start with 'is', 'has', 'can', etc.",
                        "method_name": method_name,
                        "suggested_name": suggested_name,
                        "line": method["line"],
                        "fix_type": "fix_boolean_method_prefix"
                    })
                    break
        
        return violations
    
    def _is_camel_case(self, name: str) -> bool:
        """Check if a name follows camelCase convention"""
        if not name:
            return False
        
        # Must start with lowercase letter
        if not name[0].islower():
            return False
        
        # Must not contain underscores or hyphens
        if '_' in name or '-' in name:
            return False
        
        # Must not be all lowercase (should have some uppercase for compound words)
        if len(name) > 8 and name.islower():
            return False
        
        return True
    
    def _to_camel_case(self, name: str) -> str:
        """Convert a name to camelCase"""
        # Handle COBOL-style names with hyphens
        if '-' in name:
            parts = name.split('-')
            return parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])
        
        # Handle snake_case names
        if '_' in name:
            parts = name.split('_')
            return parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])
        
        # Handle all uppercase names
        if name.isupper():
            return name.lower()
        
        # Handle PascalCase (convert to camelCase)
        if name[0].isupper():
            return name[0].lower() + name[1:]
        
        return name
    
    def _suggest_descriptive_name(self, name: str) -> str:
        """Suggest a more descriptive name"""
        suggestions = {
            'do': 'performAction',
            'run': 'executeProcess',
            'go': 'proceed',
            'exec': 'execute',
            'proc': 'process',
            'calc': 'calculate',
            'init': 'initialize',
            'val': 'validate',
            'chk': 'check',
            'upd': 'update',
            'del': 'delete',
            'ins': 'insert',
            'sel': 'select',
            'get': 'retrieve',
            'set': 'assign',
            'put': 'store',
        }
        
        return suggestions.get(name.lower(), name + "Data")
    
    def enforce_method_naming(self, java_code: str, class_name: str) -> str:
        """
        Enforce proper method naming conventions by fixing violations.
        
        Args:
            java_code: Java source code
            class_name: Java class name
            
        Returns:
            Java code with enforced method naming conventions
        """
        validation_result = self.validate_java_methods(java_code, class_name)
        
        if validation_result["compliant"]:
            return java_code
        
        fixed_code = java_code
        
        # Sort violations by line number (descending) to avoid position shifts
        violations = sorted(validation_result["violations"], key=lambda v: v.get("line", 0), reverse=True)
        
        for violation in violations:
            if violation["fix_type"] in ["convert_to_camel_case", "fix_boolean_getter_prefix", 
                                       "fix_ambiguous_name", "fix_boolean_method_prefix"]:
                old_name = violation["method_name"]
                new_name = violation["suggested_name"]
                
                # Replace method declaration
                fixed_code = self._replace_method_name(fixed_code, old_name, new_name)
                
                self.logger.info(f"Fixed method name: {old_name} -> {new_name}")
        
        return fixed_code
    
    def _replace_method_name(self, java_code: str, old_name: str, new_name: str) -> str:
        """Replace method name in Java code"""
        # Replace method declaration
        method_decl_pattern = rf'(\b(?:public|private|protected)?\s*(?:static)?\s*\w+\s+){re.escape(old_name)}(\s*\([^)]*\)\s*\{{)'
        fixed_code = re.sub(method_decl_pattern, rf'\1{new_name}\2', java_code)
        
        # Replace method calls (be careful not to replace other identifiers)
        method_call_pattern = rf'\b{re.escape(old_name)}(\s*\()'
        fixed_code = re.sub(method_call_pattern, rf'{new_name}\1', fixed_code)
        
        return fixed_code
    
    def convert_cobol_paragraph_to_java_method(self, cobol_paragraph: str, existing_methods: set = None) -> str:
        """
        Convert COBOL paragraph name to proper Java method name with duplicate detection.
        
        Args:
            cobol_paragraph: COBOL paragraph name (e.g., "PROCESS-CUSTOMER-DATA")
            existing_methods: Set of already generated method names (for duplicate detection)
            
        Returns:
            Java method name in camelCase (e.g., "processCustomerData")
        """
        # Check for known patterns first
        for pattern, java_name in self.cobol_to_java_patterns.items():
            if re.match(pattern.replace('-', r'[-_]?'), cobol_paragraph, re.IGNORECASE):
                base_name = java_name
                break
        else:
            # Convert generic COBOL paragraph to camelCase
            base_name = self._to_camel_case(cobol_paragraph)
        
        # CRITICAL: Ensure method name doesn't start with a digit (invalid in Java)
        base_name = self._ensure_valid_java_identifier(base_name, cobol_paragraph)
        
        # If no existing methods tracking, return base name
        if existing_methods is None:
            return base_name
        
        # Check for duplicates and make unique if needed
        if base_name not in existing_methods:
            return base_name
        
        # Duplicate detected - try to use full paragraph name for uniqueness
        # Strategy: Use more of the paragraph name to differentiate
        # Example: "1100-WRITE-HEADERS" -> "writeHeaders1100"
        #          "2400-WRITE-REPORT-DETAIL" -> "writeReportDetail2400"
        
        # Extract paragraph number prefix if exists
        number_match = re.match(r'^(\d+)-(.+)$', cobol_paragraph)
        if number_match:
            number = number_match.group(1)
            rest = number_match.group(2)
            
            # Try: methodName + number (e.g., "writeHeaders1100")
            unique_name = f"{base_name}{number}"
            if unique_name not in existing_methods:
                self.logger.info(f"Resolved duplicate method name: {base_name} -> {unique_name} (from {cobol_paragraph})")
                return unique_name
            
            # Try: full paragraph name in camelCase
            full_name = self._to_camel_case(cobol_paragraph)
            full_name = self._ensure_valid_java_identifier(full_name, cobol_paragraph)
            if full_name not in existing_methods and full_name != base_name:
                self.logger.info(f"Resolved duplicate method name: {base_name} -> {full_name} (from {cobol_paragraph})")
                return full_name
        
        # Last resort: append counter
        counter = 2
        while f"{base_name}{counter}" in existing_methods:
            counter += 1
        
        unique_name = f"{base_name}{counter}"
        self.logger.warning(f"Resolved duplicate method name with counter: {base_name} -> {unique_name} (from {cobol_paragraph})")
        return unique_name
    
    def _ensure_valid_java_identifier(self, method_name: str, original_cobol: str) -> str:
        """
        Ensure method name is a valid Java identifier.
        
        Java identifiers CANNOT start with a digit. This method fixes such cases.
        
        Args:
            method_name: Proposed method name
            original_cobol: Original COBOL paragraph name (for context)
            
        Returns:
            Valid Java identifier
        """
        if not method_name:
            return "perform"
        
        # Check if starts with digit (INVALID in Java)
        if method_name[0].isdigit():
            # Strategy: Extract number prefix and descriptive part
            # Example: "1000Initialize" -> "initialize1000"
            #          "2400WriteReportDetail" -> "writeReportDetail2400"
            
            # Find where the digits end
            digit_end = 0
            for i, char in enumerate(method_name):
                if not char.isdigit():
                    digit_end = i
                    break
            
            if digit_end > 0:
                number_prefix = method_name[:digit_end]
                rest = method_name[digit_end:]
                
                # If rest is empty or starts with uppercase, make it lowercase
                if rest:
                    # Ensure first letter of rest is lowercase for camelCase
                    rest = rest[0].lower() + rest[1:] if len(rest) > 1 else rest.lower()
                    fixed_name = f"{rest}{number_prefix}"
                else:
                    # No descriptive part, use generic prefix
                    fixed_name = f"perform{number_prefix}"
                
                self.logger.info(f"Fixed invalid method name (starts with digit): {method_name} -> {fixed_name} (from {original_cobol})")
                return fixed_name
            else:
                # All digits? Use generic prefix
                fixed_name = f"perform{method_name}"
                self.logger.warning(f"Fixed all-digit method name: {method_name} -> {fixed_name} (from {original_cobol})")
                return fixed_name
        
        # Check if starts with valid character (letter, underscore, or $)
        if not (method_name[0].isalpha() or method_name[0] in ('_', '$')):
            # Invalid start character, prefix with underscore
            fixed_name = f"_{method_name}"
            self.logger.warning(f"Fixed invalid method name start: {method_name} -> {fixed_name} (from {original_cobol})")
            return fixed_name
        
        # Valid identifier
        return method_name
    
    def validate_all_java_files(self, java_directory: str) -> Dict[str, Any]:
        """
        Validate all Java files in a directory for method naming conventions.
        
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
            "total_methods": 0,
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
                
                validation_result = self.validate_java_methods(content, class_name)
                validation_result["file_path"] = str(java_file)
                
                results["results"].append(validation_result)
                results["java_files"] += 1
                results["total_methods"] += validation_result["methods_analyzed"]
                
                if validation_result["compliant"]:
                    results["compliant_files"] += 1
                else:
                    results["files_with_violations"] += 1
                    results["total_violations"] += len(validation_result["violations"])
                    
            except Exception as e:
                self.logger.error(f"Error validating Java file {java_file}: {e}")
                results["results"].append({
                    "file_path": str(java_file),
                    "error": str(e),
                    "compliant": False
                })
        
        return results
    
    def enforce_all_method_naming(self, java_directory: str, backup: bool = True) -> Dict[str, Any]:
        """
        Enforce method naming conventions for all Java files in a directory.
        
        Args:
            java_directory: Directory containing Java files
            backup: Whether to create backups before modifying files
            
        Returns:
            Enforcement results
        """
        validation_results = self.validate_all_java_files(java_directory)
        
        enforcement_results = {
            "files_processed": 0,
            "files_fixed": 0,
            "files_already_compliant": 0,
            "files_with_errors": 0,
            "total_methods_fixed": 0,
            "results": []
        }
        
        for result in validation_results["results"]:
            if result.get("error"):
                enforcement_results["files_with_errors"] += 1
                continue
            
            enforcement_results["files_processed"] += 1
            
            if result["compliant"]:
                enforcement_results["files_already_compliant"] += 1
                continue
            
            # Fix the file
            try:
                file_path = Path(result["file_path"])
                original_content = file_path.read_text(encoding="utf-8")
                
                # Create backup if requested
                if backup:
                    backup_path = file_path.with_suffix(".java.backup")
                    safe_write_text(backup_path, original_content)
                    self.logger.info(f"Created backup: {backup_path}")
                
                # Enforce naming conventions
                fixed_content = self.enforce_method_naming(
                    original_content, 
                    result["class_name"]
                )
                
                # Write fixed content
                safe_write_text(file_path, fixed_content)
                
                enforcement_results["files_fixed"] += 1
                enforcement_results["total_methods_fixed"] += len(result["violations"])
                
                self.logger.info(f"Enforced method naming for: {file_path}")
                
                enforcement_results["results"].append({
                    "file_path": str(file_path),
                    "fixed": True,
                    "methods_fixed": len(result["violations"]),
                    "violations_fixed": result["violations"]
                })
                
            except Exception as e:
                self.logger.error(f"Error enforcing naming for {result['file_path']}: {e}")
                enforcement_results["files_with_errors"] += 1
                enforcement_results["results"].append({
                    "file_path": result["file_path"],
                    "error": str(e),
                    "fixed": False
                })
        
        return enforcement_results


def validate_method_naming(java_directory: str = "src/main/java") -> Dict[str, Any]:
    """
    Validate all Java files for proper method naming conventions.
    
    Args:
        java_directory: Directory containing Java files
        
    Returns:
        Validation results
    """
    enforcer = MethodNamingEnforcer()
    return enforcer.validate_all_java_files(java_directory)


def enforce_method_naming(java_directory: str = "src/main/java", backup: bool = True) -> Dict[str, Any]:
    """
    Enforce proper method naming conventions for all Java files.
    
    Args:
        java_directory: Directory containing Java files
        backup: Whether to create backups before modifying files
        
    Returns:
        Enforcement results
    """
    enforcer = MethodNamingEnforcer()
    return enforcer.enforce_all_method_naming(java_directory, backup)


if __name__ == "__main__":
    # Example usage
    enforcer = MethodNamingEnforcer()
    
    # Test with sample Java code
    sample_java_code = '''
public class CustomerService {
    
    public void PROCESS_CUSTOMER_DATA() {
        // Bad: not camelCase
    }
    
    public boolean getIsActive() {
        // Bad: boolean getter should start with 'is'
        return true;
    }
    
    public void processconversion() {
        // Bad: ambiguous name
    }
    
    public void do() {
        // Bad: non-descriptive name
    }
    
    public void processCustomerData() {
        // Good: proper camelCase
    }
    
    public boolean isActive() {
        // Good: proper boolean getter
        return true;
    }
}
'''
    
    print("Testing Method Naming Convention Enforcement:")
    print("=" * 50)
    
    # Validate
    result = enforcer.validate_java_methods(sample_java_code, "CustomerService")
    print(f"Class: {result['class_name']}")
    print(f"Methods analyzed: {result['methods_analyzed']}")
    print(f"Compliant: {result['compliant']}")
    print(f"Violations: {len(result['violations'])}")
    
    for violation in result['violations']:
        print(f"  - {violation['rule']}: {violation['message']}")
        print(f"    Suggested: {violation.get('suggested_name', 'N/A')}")
    
    # Enforce
    print("\nEnforcing method naming conventions...")
    fixed_code = enforcer.enforce_method_naming(sample_java_code, "CustomerService")
    
    print("\nFixed Java code:")
    print("-" * 30)
    print(fixed_code)