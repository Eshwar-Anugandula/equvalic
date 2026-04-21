"""
Service Layer Validator

Validates and fixes service layer violations of the DAO/Domain separation pattern.
Ensures all services follow the mandatory architectural rules:

1. Services must inject all required DAOs
2. Services must retrieve domain objects via getContext()
3. Services must NEVER return DAOs
4. Services must NEVER call flag methods on non-flag domain objects
5. Services must NEVER assume implicit global state
"""

import re
from typing import Dict, List, Tuple, Any, Optional
from pathlib import Path
import ast
import inspect
from utils.system_logging import SystemLogger


class ServiceLayerValidator:
    """Validates and fixes service layer violations"""
    
    def __init__(self):
        self.logger = SystemLogger("services.service_layer_validator")
        self.violations = []
        
    def validate_service_file(self, file_path: str, content: str) -> Dict[str, Any]:
        """
        Validate a single service file for DAO/Domain separation violations
        
        Args:
            file_path: Path to the service file
            content: File content
            
        Returns:
            Dictionary with validation results and fixes
        """
        violations = []
        fixes = []
        
        # Check if this is a service file
        if not self._is_service_file(file_path, content):
            return {
                "is_service": False,
                "violations": [],
                "fixes": [],
                "compliant": True
            }
        
        # Rule 1: Services must inject all required DAOs
        dao_injection_violations = self._check_dao_injection(content)
        violations.extend(dao_injection_violations)
        
        # Rule 2: Services must retrieve domain objects via getContext()
        get_context_violations = self._check_get_context_usage(content)
        violations.extend(get_context_violations)
        
        # Rule 3: Services must NEVER return DAOs
        dao_return_violations = self._check_dao_returns(content)
        violations.extend(dao_return_violations)
        
        # Rule 4: Services must NEVER call flag methods on non-flag domain objects
        flag_method_violations = self._check_flag_method_usage(content)
        violations.extend(flag_method_violations)
        
        # Rule 5: Services must NEVER assume implicit global state
        global_state_violations = self._check_global_state_usage(content)
        violations.extend(global_state_violations)
        
        # Generate fixes for violations
        if violations:
            fixes = self._generate_fixes(content, violations)
        
        return {
            "is_service": True,
            "violations": violations,
            "fixes": fixes,
            "compliant": len(violations) == 0,
            "file_path": file_path
        }
    
    def _is_service_file(self, file_path: str, content: str) -> bool:
        """Check if file is a service file"""
        # Check file path - normalize path separators
        normalized_path = file_path.replace("\\", "/")
        if "/services/" not in normalized_path and not normalized_path.startswith("services/"):
            return False
            
        # Skip test files and utility files
        file_name = Path(file_path).name
        if file_name.startswith("__") or file_name.startswith("test_"):
            return False
            
        # Check for service class patterns
        service_patterns = [
            r'class\s+\w*Service\s*[:\(]',
            r'@Service',
            r'class\s+\w*\s*.*Service.*[:\(]',
            r'class\s+\w+.*:\s*\n\s*""".*service.*"""',  # Docstring with "service"
            r'""".*service.*"""',  # Any docstring mentioning service
        ]
        
        for pattern in service_patterns:
            if re.search(pattern, content, re.IGNORECASE | re.DOTALL):
                return True
        
        # If file is in services directory and has a class, consider it a service
        if re.search(r'class\s+\w+', content):
            return True
                
        return False
    
    def _check_dao_injection(self, content: str) -> List[Dict[str, Any]]:
        """Check if services properly inject DAOs"""
        violations = []
        
        # Look for DAO usage without proper injection
        dao_usage_pattern = r'(\w+)\.getContext\(\)'
        dao_usages = re.findall(dao_usage_pattern, content)
        
        # Check if these DAOs are properly injected in constructor
        constructor_pattern = r'def\s+__init__\s*\([^)]*\):'
        constructor_match = re.search(constructor_pattern, content)
        
        if dao_usages and not constructor_match:
            violations.append({
                "rule": "DAO_INJECTION_MISSING",
                "severity": "error",
                "message": "Service uses DAOs but has no constructor for dependency injection",
                "line": 1,
                "fix_type": "add_constructor"
            })
        
        # Check for self.dao assignments without constructor parameters
        dao_field_pattern = r'self\.(\w*[Dd]ao)\s*='
        dao_fields = re.findall(dao_field_pattern, content)
        
        if constructor_match and dao_fields:
            constructor_content = content[constructor_match.start():constructor_match.end() + 200]
            for dao_field in dao_fields:
                if dao_field not in constructor_content:
                    violations.append({
                        "rule": "DAO_NOT_INJECTED",
                        "severity": "error", 
                        "message": f"DAO field '{dao_field}' not properly injected in constructor",
                        "dao_field": dao_field,
                        "fix_type": "add_dao_injection"
                    })
        
        return violations
    
    def _check_get_context_usage(self, content: str) -> List[Dict[str, Any]]:
        """Check if services retrieve domain objects via getContext()"""
        violations = []
        
        # Look for direct DAO field access instead of getContext()
        lines = content.split('\n')
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            # Skip comments and docstrings
            if stripped_line.startswith('#') or stripped_line.startswith('"""') or stripped_line.startswith("'''"):
                continue
            
            # Look for direct DAO access pattern
            direct_dao_access_pattern = r'self\.(\w*[Dd]ao)\.(\w+)(?!\(\))'
            matches = re.finditer(direct_dao_access_pattern, line)
            
            for match in matches:
                dao_field = match.group(1)
                accessed_field = match.group(2)
                
                # Skip if it's getContext() call
                if accessed_field == 'getContext':
                    continue
                    
                # Skip if it's loadFromBytes() call (allowed)
                if accessed_field == 'loadFromBytes':
                    continue
                    
                violations.append({
                    "rule": "DIRECT_DAO_ACCESS",
                    "severity": "error",
                    "message": f"Direct DAO field access '{dao_field}.{accessed_field}' instead of using getContext()",
                    "line": line_num,
                    "dao_field": dao_field,
                    "accessed_field": accessed_field,
                    "fix_type": "use_get_context"
                })
        
        return violations
    
    def _check_dao_returns(self, content: str) -> List[Dict[str, Any]]:
        """Check if services return DAOs instead of domain objects"""
        violations = []
        
        # Look for return statements that return DAOs
        return_dao_pattern = r'return\s+self\.(\w*[Dd]ao)(?!\.getContext\(\))'
        matches = re.finditer(return_dao_pattern, content)
        
        for match in matches:
            dao_field = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            violations.append({
                "rule": "DAO_RETURN_VIOLATION",
                "severity": "error",
                "message": f"Service returns DAO '{dao_field}' instead of domain object via getContext()",
                "line": line_num,
                "dao_field": dao_field,
                "fix_type": "fix_dao_return"
            })
        
        # Look for method return type annotations that specify DAO types
        method_return_dao_pattern = r'def\s+(\w+)\s*\([^)]*\)\s*->\s*(\w*[Dd]ao):'
        matches = re.finditer(method_return_dao_pattern, content)
        
        for match in matches:
            method_name = match.group(1)
            dao_type = match.group(2)
            line_num = content[:match.start()].count('\n') + 1
            violations.append({
                "rule": "DAO_RETURN_TYPE_VIOLATION",
                "severity": "error",
                "message": f"Method '{method_name}' has DAO return type '{dao_type}' instead of domain type",
                "line": line_num,
                "method_name": method_name,
                "dao_type": dao_type,
                "fix_type": "fix_return_type"
            })
        
        return violations
    
    def _check_flag_method_usage(self, content: str) -> List[Dict[str, Any]]:
        """Check for flag method calls on non-flag domain objects"""
        violations = []
        
        # Look for flag method calls (methods that start with 'is' or 'has' and end with 'Flag')
        flag_method_pattern = r'(\w+)\.((is|has)\w*[Ff]lag)\s*\(\)'
        matches = re.finditer(flag_method_pattern, content)
        
        for match in matches:
            object_name = match.group(1)
            method_name = match.group(2)
            line_num = content[:match.start()].count('\n') + 1
            
            # Check if this is being called on a non-flag domain object
            # This is a heuristic - we assume objects with 'flag' in name are flag objects
            if 'flag' not in object_name.lower():
                violations.append({
                    "rule": "FLAG_METHOD_ON_NON_FLAG_OBJECT",
                    "severity": "warning",
                    "message": f"Flag method '{method_name}' called on non-flag object '{object_name}'",
                    "line": line_num,
                    "object_name": object_name,
                    "method_name": method_name,
                    "fix_type": "review_flag_usage"
                })
        
        return violations
    
    def _check_global_state_usage(self, content: str) -> List[Dict[str, Any]]:
        """Check for implicit global state assumptions"""
        violations = []
        
        # Look for actual global variable declarations (not in comments or strings)
        lines = content.split('\n')
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            # Skip comments and docstrings
            if stripped_line.startswith('#') or stripped_line.startswith('"""') or stripped_line.startswith("'''"):
                continue
            
            # Look for global statements
            global_match = re.match(r'^\s*global\s+(\w+)', line)
            if global_match:
                global_var = global_match.group(1)
                violations.append({
                    "rule": "GLOBAL_STATE_USAGE",
                    "severity": "error",
                    "message": f"Service uses global state variable '{global_var}'",
                    "line": line_num,
                    "global_var": global_var,
                    "fix_type": "inject_dependency"
                })
        
        # Look for singleton pattern usage (not in comments)
        singleton_pattern = r'(\w+)\.getInstance\(\)'
        lines = content.split('\n')
        for line_num, line in enumerate(lines, 1):
            stripped_line = line.strip()
            
            # Skip comments
            if stripped_line.startswith('#'):
                continue
                
            match = re.search(singleton_pattern, line)
            if match:
                singleton_class = match.group(1)
                violations.append({
                    "rule": "SINGLETON_USAGE",
                    "severity": "warning",
                    "message": f"Service uses singleton pattern '{singleton_class}.getInstance()'",
                    "line": line_num,
                    "singleton_class": singleton_class,
                    "fix_type": "inject_dependency"
                })
        
        return violations
    
    def _generate_fixes(self, content: str, violations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Generate fixes for violations"""
        fixes = []
        
        for violation in violations:
            fix_type = violation.get("fix_type")
            
            if fix_type == "add_constructor":
                fixes.append(self._generate_constructor_fix(content, violation))
            elif fix_type == "add_dao_injection":
                fixes.append(self._generate_dao_injection_fix(content, violation))
            elif fix_type == "use_get_context":
                fixes.append(self._generate_get_context_fix(content, violation))
            elif fix_type == "fix_dao_return":
                fixes.append(self._generate_dao_return_fix(content, violation))
            elif fix_type == "fix_return_type":
                fixes.append(self._generate_return_type_fix(content, violation))
            elif fix_type == "inject_dependency":
                fixes.append(self._generate_dependency_injection_fix(content, violation))
        
        return fixes
    
    def _generate_constructor_fix(self, content: str, violation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fix for missing constructor"""
        # Find class definition
        class_match = re.search(r'class\s+(\w+)', content)
        if not class_match:
            return {"error": "Could not find class definition"}
        
        class_name = class_match.group(1)
        
        # Find DAO fields
        dao_fields = re.findall(r'self\.(\w*[Dd]ao)', content)
        dao_fields = list(set(dao_fields))  # Remove duplicates
        
        # Generate constructor
        constructor_params = ", ".join([f"{dao}: {dao.title()}" for dao in dao_fields])
        constructor_body = "\n".join([f"        self.{dao} = {dao}" for dao in dao_fields])
        
        constructor_code = f"""    def __init__(self, {constructor_params}):
        \"\"\"Initialize service with required DAOs\"\"\"
{constructor_body}"""
        
        return {
            "type": "add_constructor",
            "description": "Add constructor with DAO injection",
            "code": constructor_code,
            "insert_after_class": True
        }
    
    def _generate_dao_injection_fix(self, content: str, violation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fix for DAO not being injected"""
        dao_field = violation["dao_field"]
        
        return {
            "type": "add_dao_parameter",
            "description": f"Add {dao_field} parameter to constructor",
            "dao_field": dao_field,
            "parameter": f"{dao_field}: {dao_field.title()}",
            "assignment": f"self.{dao_field} = {dao_field}"
        }
    
    def _generate_get_context_fix(self, content: str, violation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fix for direct DAO access"""
        dao_field = violation["dao_field"]
        accessed_field = violation["accessed_field"]
        
        old_pattern = f"self.{dao_field}.{accessed_field}"
        new_pattern = f"self.{dao_field}.getContext().get{accessed_field.title()}()"
        
        return {
            "type": "use_get_context",
            "description": f"Replace direct DAO access with getContext()",
            "old_code": old_pattern,
            "new_code": new_pattern,
            "line": violation["line"]
        }
    
    def _generate_dao_return_fix(self, content: str, violation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fix for DAO return violation"""
        dao_field = violation["dao_field"]
        
        old_pattern = f"return self.{dao_field}"
        new_pattern = f"return self.{dao_field}.getContext()"
        
        return {
            "type": "fix_dao_return",
            "description": "Return domain object via getContext() instead of DAO",
            "old_code": old_pattern,
            "new_code": new_pattern,
            "line": violation["line"]
        }
    
    def _generate_return_type_fix(self, content: str, violation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fix for DAO return type violation"""
        method_name = violation["method_name"]
        dao_type = violation["dao_type"]
        domain_type = dao_type.replace("Dao", "").replace("DAO", "")
        
        old_pattern = f"def {method_name}(.*) -> {dao_type}:"
        new_pattern = f"def {method_name}(.*) -> {domain_type}:"
        
        return {
            "type": "fix_return_type",
            "description": f"Change return type from {dao_type} to {domain_type}",
            "old_pattern": old_pattern,
            "new_pattern": new_pattern,
            "line": violation["line"]
        }
    
    def _generate_dependency_injection_fix(self, content: str, violation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fix for global state usage"""
        if violation["rule"] == "GLOBAL_STATE_USAGE":
            global_var = violation["global_var"]
            return {
                "type": "inject_global_dependency",
                "description": f"Inject {global_var} as constructor dependency instead of using global",
                "global_var": global_var,
                "suggestion": f"Add {global_var} parameter to constructor and store as instance variable"
            }
        elif violation["rule"] == "SINGLETON_USAGE":
            singleton_class = violation["singleton_class"]
            return {
                "type": "inject_singleton_dependency",
                "description": f"Inject {singleton_class} as constructor dependency instead of singleton",
                "singleton_class": singleton_class,
                "suggestion": f"Add {singleton_class} parameter to constructor"
            }
        
        return {"error": "Unknown dependency injection fix type"}
    
    def apply_fixes(self, content: str, fixes: List[Dict[str, Any]]) -> str:
        """Apply fixes to content"""
        fixed_content = content
        
        for fix in fixes:
            if fix["type"] == "use_get_context":
                fixed_content = fixed_content.replace(fix["old_code"], fix["new_code"])
            elif fix["type"] == "fix_dao_return":
                fixed_content = fixed_content.replace(fix["old_code"], fix["new_code"])
            elif fix["type"] == "fix_return_type":
                fixed_content = re.sub(fix["old_pattern"], fix["new_pattern"], fixed_content)
            elif fix["type"] == "add_constructor":
                # Find class definition and add constructor after it
                class_pattern = r'(class\s+\w+[^:]*:)'
                match = re.search(class_pattern, fixed_content)
                if match:
                    insert_pos = match.end()
                    fixed_content = (fixed_content[:insert_pos] + 
                                   "\n" + fix["code"] + "\n" + 
                                   fixed_content[insert_pos:])
        
        return fixed_content
    
    def validate_all_services(self, services_dir: str) -> Dict[str, Any]:
        """Validate all service files in directory"""
        services_path = Path(services_dir)
        results = {
            "total_files": 0,
            "service_files": 0,
            "compliant_files": 0,
            "files_with_violations": 0,
            "total_violations": 0,
            "results": []
        }
        
        for py_file in services_path.glob("**/*.py"):
            if py_file.name.startswith("__"):
                continue
                
            results["total_files"] += 1
            
            try:
                content = py_file.read_text(encoding="utf-8")
                file_result = self.validate_service_file(str(py_file), content)
                
                if file_result["is_service"]:
                    results["service_files"] += 1
                    results["results"].append(file_result)
                    
                    if file_result["compliant"]:
                        results["compliant_files"] += 1
                    else:
                        results["files_with_violations"] += 1
                        results["total_violations"] += len(file_result["violations"])
                        
            except Exception as e:
                self.logger.error(f"Error validating {py_file}: {e}")
                results["results"].append({
                    "file_path": str(py_file),
                    "error": str(e),
                    "is_service": False,
                    "compliant": False
                })
        
        return results


def validate_service_layer_compliance(services_dir: str = "backend_engine_cbl_java/services") -> Dict[str, Any]:
    """
    Validate service layer compliance with DAO/Domain separation rules
    
    Args:
        services_dir: Directory containing service files
        
    Returns:
        Validation results with violations and fixes
    """
    validator = ServiceLayerValidator()
    return validator.validate_all_services(services_dir)


if __name__ == "__main__":
    # Run validation
    results = validate_service_layer_compliance()
    
    print(f"Service Layer Validation Results:")
    print(f"Total files: {results['total_files']}")
    print(f"Service files: {results['service_files']}")
    print(f"Compliant files: {results['compliant_files']}")
    print(f"Files with violations: {results['files_with_violations']}")
    print(f"Total violations: {results['total_violations']}")
    
    if results['files_with_violations'] > 0:
        print("\nViolations found:")
        for result in results['results']:
            if not result['compliant'] and result.get('violations'):
                print(f"\n{result['file_path']}:")
                for violation in result['violations']:
                    print(f"  - {violation['rule']}: {violation['message']}")