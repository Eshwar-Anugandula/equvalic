"""
Service Layer Fixer

Automatically fixes service layer violations of the DAO/Domain separation pattern.
Applies the mandatory architectural rules:

1. Services must inject all required DAOs
2. Services must retrieve domain objects via getContext()
3. Services must NEVER return DAOs
4. Services must NEVER call flag methods on non-flag domain objects
5. Services must NEVER assume implicit global state
"""

import re
from typing import Dict, List, Any, Optional
from pathlib import Path
from .service_layer_validator import ServiceLayerValidator
from utils.system_logging import SystemLogger


class ServiceLayerFixer:
    """Automatically fixes service layer violations"""
    
    def __init__(self):
        self.logger = SystemLogger("services.service_layer_fixer")
        self.validator = ServiceLayerValidator()
        
    def fix_service_file(self, file_path: str, content: str, backup: bool = True) -> Dict[str, Any]:
        """
        Fix a single service file
        
        Args:
            file_path: Path to the service file
            content: File content
            backup: Whether to create backup before fixing
            
        Returns:
            Dictionary with fix results
        """
        # First validate to find violations
        validation_result = self.validator.validate_service_file(file_path, content)
        
        if not validation_result["is_service"]:
            return {
                "fixed": False,
                "reason": "Not a service file",
                "original_content": content,
                "fixed_content": content
            }
        
        if validation_result["compliant"]:
            return {
                "fixed": False,
                "reason": "Already compliant",
                "original_content": content,
                "fixed_content": content,
                "violations": []
            }
        
        # Create backup if requested
        if backup:
            backup_path = Path(file_path + ".backup")
            backup_path.write_text(content, encoding="utf-8")
            self.logger.info(f"Created backup: {backup_path}")
        
        # Apply fixes
        fixed_content = self._apply_comprehensive_fixes(content, validation_result["violations"])
        
        # Validate fixed content
        fixed_validation = self.validator.validate_service_file(file_path, fixed_content)
        
        return {
            "fixed": True,
            "original_violations": validation_result["violations"],
            "remaining_violations": fixed_validation["violations"],
            "original_content": content,
            "fixed_content": fixed_content,
            "fully_compliant": fixed_validation["compliant"],
            "fixes_applied": len(validation_result["violations"]) - len(fixed_validation["violations"])
        }
    
    def _apply_comprehensive_fixes(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Apply comprehensive fixes to content"""
        fixed_content = content
        
        # Group violations by type for efficient fixing
        violation_groups = {}
        for violation in violations:
            rule = violation["rule"]
            if rule not in violation_groups:
                violation_groups[rule] = []
            violation_groups[rule].append(violation)
        
        # Apply fixes in order of importance
        fix_order = [
            "DAO_RETURN_VIOLATION",
            "DAO_RETURN_TYPE_VIOLATION", 
            "DIRECT_DAO_ACCESS",
            "DAO_INJECTION_MISSING",
            "DAO_NOT_INJECTED",
            "GLOBAL_STATE_USAGE",
            "SINGLETON_USAGE",
            "FLAG_METHOD_ON_NON_FLAG_OBJECT"
        ]
        
        for rule in fix_order:
            if rule in violation_groups:
                fixed_content = self._fix_violations_by_rule(fixed_content, rule, violation_groups[rule])
        
        return fixed_content
    
    def _fix_violations_by_rule(self, content: str, rule: str, violations: List[Dict[str, Any]]) -> str:
        """Fix violations of a specific rule"""
        if rule == "DAO_RETURN_VIOLATION":
            return self._fix_dao_return_violations(content, violations)
        elif rule == "DAO_RETURN_TYPE_VIOLATION":
            return self._fix_dao_return_type_violations(content, violations)
        elif rule == "DIRECT_DAO_ACCESS":
            return self._fix_direct_dao_access_violations(content, violations)
        elif rule == "DAO_INJECTION_MISSING":
            return self._fix_dao_injection_missing(content, violations)
        elif rule == "DAO_NOT_INJECTED":
            return self._fix_dao_not_injected(content, violations)
        elif rule == "GLOBAL_STATE_USAGE":
            return self._fix_global_state_usage(content, violations)
        elif rule == "SINGLETON_USAGE":
            return self._fix_singleton_usage(content, violations)
        elif rule == "FLAG_METHOD_ON_NON_FLAG_OBJECT":
            return self._fix_flag_method_violations(content, violations)
        
        return content
    
    def _fix_dao_return_violations(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix DAO return violations"""
        fixed_content = content
        
        for violation in violations:
            dao_field = violation["dao_field"]
            
            # Fix return statements
            old_pattern = f"return self.{dao_field}"
            new_pattern = f"return self.{dao_field}.getContext()"
            
            fixed_content = fixed_content.replace(old_pattern, new_pattern)
            
            self.logger.info(f"Fixed DAO return violation: {old_pattern} -> {new_pattern}")
        
        return fixed_content
    
    def _fix_dao_return_type_violations(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix DAO return type violations"""
        fixed_content = content
        
        for violation in violations:
            method_name = violation["method_name"]
            dao_type = violation["dao_type"]
            domain_type = dao_type.replace("Dao", "").replace("DAO", "")
            
            # Fix method signature return type
            old_pattern = rf"def\s+{re.escape(method_name)}\s*\([^)]*\)\s*->\s*{re.escape(dao_type)}\s*:"
            new_pattern = lambda m: m.group(0).replace(dao_type, domain_type)
            
            fixed_content = re.sub(old_pattern, new_pattern, fixed_content)
            
            self.logger.info(f"Fixed return type: {dao_type} -> {domain_type} in method {method_name}")
        
        return fixed_content
    
    def _fix_direct_dao_access_violations(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix direct DAO access violations"""
        fixed_content = content
        
        for violation in violations:
            dao_field = violation["dao_field"]
            accessed_field = violation["accessed_field"]
            
            # Convert direct access to getContext() access
            old_pattern = f"self.{dao_field}.{accessed_field}"
            
            # Determine if it's a method call or field access
            if re.search(rf"self\.{re.escape(dao_field)}\.{re.escape(accessed_field)}\s*\(", fixed_content):
                # Method call - use getContext()
                new_pattern = f"self.{dao_field}.getContext().{accessed_field}"
            else:
                # Field access - use getter method
                getter_method = f"get{accessed_field[0].upper()}{accessed_field[1:]}"
                new_pattern = f"self.{dao_field}.getContext().{getter_method}()"
            
            fixed_content = fixed_content.replace(old_pattern, new_pattern)
            
            self.logger.info(f"Fixed direct DAO access: {old_pattern} -> {new_pattern}")
        
        return fixed_content
    
    def _fix_dao_injection_missing(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix missing DAO injection"""
        fixed_content = content
        
        # Find all DAO fields used in the service
        dao_fields = set()
        dao_usage_pattern = r'self\.(\w*[Dd]ao)'
        dao_matches = re.findall(dao_usage_pattern, fixed_content)
        dao_fields.update(dao_matches)
        
        if not dao_fields:
            return fixed_content
        
        # Find class definition
        class_match = re.search(r'class\s+(\w+)', fixed_content)
        if not class_match:
            return fixed_content
        
        class_name = class_match.group(1)
        
        # Check if constructor already exists
        constructor_pattern = r'def\s+__init__\s*\([^)]*\):'
        constructor_match = re.search(constructor_pattern, fixed_content)
        
        if constructor_match:
            # Constructor exists, modify it
            fixed_content = self._modify_existing_constructor(fixed_content, dao_fields)
        else:
            # No constructor, add one
            fixed_content = self._add_constructor(fixed_content, class_name, dao_fields)
        
        return fixed_content
    
    def _fix_dao_not_injected(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix DAO not being injected in existing constructor"""
        fixed_content = content
        
        dao_fields_to_inject = set()
        for violation in violations:
            dao_fields_to_inject.add(violation["dao_field"])
        
        if dao_fields_to_inject:
            fixed_content = self._modify_existing_constructor(fixed_content, dao_fields_to_inject)
        
        return fixed_content
    
    def _modify_existing_constructor(self, content: str, dao_fields: set) -> str:
        """Modify existing constructor to inject DAOs"""
        # Find constructor
        constructor_pattern = r'(def\s+__init__\s*\([^)]*)\)(\s*:.*?)(?=\n\s*def|\n\s*@|\nclass|\Z)'
        constructor_match = re.search(constructor_pattern, content, re.DOTALL)
        
        if not constructor_match:
            return content
        
        params_part = constructor_match.group(1)
        body_part = constructor_match.group(2)
        
        # Add DAO parameters
        existing_params = params_part
        for dao_field in dao_fields:
            dao_param = f"{dao_field}: {dao_field.replace('dao', 'Dao').replace('Dao', 'Dao')}"
            if dao_param not in existing_params:
                if existing_params.endswith("self"):
                    existing_params += f", {dao_param}"
                else:
                    existing_params += f", {dao_param}"
        
        # Add DAO assignments to body
        body_lines = body_part.split('\n')
        assignments_to_add = []
        
        for dao_field in dao_fields:
            assignment = f"        self.{dao_field} = {dao_field}"
            if assignment not in body_part:
                assignments_to_add.append(assignment)
        
        if assignments_to_add:
            # Insert assignments after docstring if present, otherwise at beginning
            insert_index = 1  # After the colon line
            if len(body_lines) > 1 and '"""' in body_lines[1]:
                # Find end of docstring
                for i, line in enumerate(body_lines[2:], 2):
                    if '"""' in line:
                        insert_index = i + 1
                        break
            
            for assignment in assignments_to_add:
                body_lines.insert(insert_index, assignment)
                insert_index += 1
        
        new_constructor = existing_params + ')' + '\n'.join(body_lines)
        
        return content.replace(constructor_match.group(0), new_constructor)
    
    def _add_constructor(self, content: str, class_name: str, dao_fields: set) -> str:
        """Add constructor with DAO injection"""
        # Find class definition
        class_pattern = r'(class\s+' + re.escape(class_name) + r'[^:]*:)'
        class_match = re.search(class_pattern, content)
        
        if not class_match:
            return content
        
        # Generate constructor
        dao_params = ", ".join([f"{dao}: {dao.replace('dao', 'Dao').replace('Dao', 'Dao')}" 
                               for dao in dao_fields])
        dao_assignments = "\n".join([f"        self.{dao} = {dao}" for dao in dao_fields])
        
        constructor_code = f'''
    def __init__(self, {dao_params}):
        """Initialize service with required DAOs"""
{dao_assignments}
'''
        
        # Insert constructor after class definition
        insert_pos = class_match.end()
        return content[:insert_pos] + constructor_code + content[insert_pos:]
    
    def _fix_global_state_usage(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix global state usage"""
        fixed_content = content
        
        for violation in violations:
            global_var = violation["global_var"]
            
            # Add comment suggesting dependency injection
            old_pattern = f"global {global_var}"
            new_pattern = f"# TODO: Inject {global_var} as constructor dependency instead of global\n        # global {global_var}"
            
            fixed_content = fixed_content.replace(old_pattern, new_pattern)
            
            self.logger.warning(f"Added TODO comment for global variable: {global_var}")
        
        return fixed_content
    
    def _fix_singleton_usage(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix singleton usage"""
        fixed_content = content
        
        for violation in violations:
            singleton_class = violation["singleton_class"]
            
            # Add comment suggesting dependency injection
            old_pattern = f"{singleton_class}.getInstance()"
            new_pattern = f"# TODO: Inject {singleton_class} as constructor dependency\n        # {singleton_class}.getInstance()"
            
            fixed_content = fixed_content.replace(old_pattern, new_pattern)
            
            self.logger.warning(f"Added TODO comment for singleton usage: {singleton_class}")
        
        return fixed_content
    
    def _fix_flag_method_violations(self, content: str, violations: List[Dict[str, Any]]) -> str:
        """Fix flag method violations"""
        fixed_content = content
        
        for violation in violations:
            object_name = violation["object_name"]
            method_name = violation["method_name"]
            
            # Add comment for review
            old_pattern = f"{object_name}.{method_name}()"
            new_pattern = f"# TODO: Review flag method usage - ensure {object_name} is a flag object\n        {object_name}.{method_name}()"
            
            fixed_content = fixed_content.replace(old_pattern, new_pattern)
            
            self.logger.warning(f"Added review comment for flag method: {object_name}.{method_name}()")
        
        return fixed_content
    
    def fix_all_services(self, services_dir: str, backup: bool = True) -> Dict[str, Any]:
        """Fix all service files in directory"""
        services_path = Path(services_dir)
        results = {
            "total_files": 0,
            "service_files": 0,
            "files_fixed": 0,
            "files_already_compliant": 0,
            "files_with_errors": 0,
            "total_fixes_applied": 0,
            "results": []
        }
        
        for py_file in services_path.glob("**/*.py"):
            if py_file.name.startswith("__"):
                continue
                
            results["total_files"] += 1
            
            try:
                content = py_file.read_text(encoding="utf-8")
                fix_result = self.fix_service_file(str(py_file), content, backup)
                
                if self.validator.validate_service_file(str(py_file), content)["is_service"]:
                    results["service_files"] += 1
                    results["results"].append({
                        "file_path": str(py_file),
                        **fix_result
                    })
                    
                    if fix_result["fixed"]:
                        results["files_fixed"] += 1
                        results["total_fixes_applied"] += fix_result["fixes_applied"]
                        
                        # Write fixed content back to file
                        py_file.write_text(fix_result["fixed_content"], encoding="utf-8")
                        self.logger.info(f"Fixed and saved: {py_file}")
                        
                    elif fix_result["reason"] == "Already compliant":
                        results["files_already_compliant"] += 1
                        
            except Exception as e:
                results["files_with_errors"] += 1
                self.logger.error(f"Error fixing {py_file}: {e}")
                results["results"].append({
                    "file_path": str(py_file),
                    "error": str(e),
                    "fixed": False
                })
        
        return results


def fix_service_layer_violations(services_dir: str = "backend_engine_cbl_java/services", 
                                backup: bool = True) -> Dict[str, Any]:
    """
    Fix service layer violations automatically
    
    Args:
        services_dir: Directory containing service files
        backup: Whether to create backups before fixing
        
    Returns:
        Fix results
    """
    fixer = ServiceLayerFixer()
    return fixer.fix_all_services(services_dir, backup)


if __name__ == "__main__":
    # Run fixes
    results = fix_service_layer_violations()
    
    print(f"Service Layer Fix Results:")
    print(f"Total files: {results['total_files']}")
    print(f"Service files: {results['service_files']}")
    print(f"Files fixed: {results['files_fixed']}")
    print(f"Files already compliant: {results['files_already_compliant']}")
    print(f"Files with errors: {results['files_with_errors']}")
    print(f"Total fixes applied: {results['total_fixes_applied']}")
    
    if results['files_fixed'] > 0:
        print(f"\nFixed {results['files_fixed']} service files with {results['total_fixes_applied']} total fixes")