"""
DAO Method Signature Enforcer

Enforces the mandatory method signatures for all DAO classes:
1. void loadFromBytes(byte[] cobolBytes);
2. DomainType getContext();

This rule is NON-OPTIONAL and MUST be enforced at generation time.
"""

import re
from typing import Dict, List, Tuple, Any, Optional
from pathlib import Path


class DaoMethodSignatureEnforcer:
    """
    Enforces mandatory DAO method signatures.
    
    MANDATORY SIGNATURES:
    - void loadFromBytes(byte[] cobolBytes);
    - DomainType getContext();
    
    This rule is NON-OPTIONAL.
    """
    
    def __init__(self):
        self.logger = SystemLogger("core.dao_method_signature_enforcer")
        
    def validate_dao_class(self, java_code: str, class_name: str) -> Dict[str, Any]:
        """
        Validate that a DAO class implements the mandatory method signatures.
        
        Args:
            java_code: Java source code of the DAO class
            class_name: Name of the DAO class
            
        Returns:
            Validation result with violations and fixes
        """
        violations = []
        
        # Extract domain type from class name (e.g., WorkingStorageDao -> WorkingStorage)
        domain_type = self._extract_domain_type(class_name)
        
        # Check for loadFromBytes method
        load_from_bytes_violation = self._check_load_from_bytes_method(java_code)
        if load_from_bytes_violation:
            violations.append(load_from_bytes_violation)
        
        # Check for getContext method
        get_context_violation = self._check_get_context_method(java_code, domain_type)
        if get_context_violation:
            violations.append(get_context_violation)
        
        return {
            "class_name": class_name,
            "domain_type": domain_type,
            "violations": violations,
            "compliant": len(violations) == 0,
            "required_signatures": [
                f"public void loadFromBytes(byte[] cobolBytes)",
                f"public {domain_type} getContext()"
            ]
        }
    
    def _extract_domain_type(self, dao_class_name: str) -> str:
        """Extract domain type from DAO class name"""
        # Remove Dao/DAO suffix
        domain_type = dao_class_name
        if domain_type.endswith("Dao"):
            domain_type = domain_type[:-3]
        elif domain_type.endswith("DAO"):
            domain_type = domain_type[:-3]
        
        return domain_type
    
    def _check_load_from_bytes_method(self, java_code: str) -> Optional[Dict[str, Any]]:
        """Check for mandatory loadFromBytes method"""
        # Look for the exact signature: public void loadFromBytes(byte[] cobolBytes)
        load_from_bytes_patterns = [
            r'public\s+void\s+loadFromBytes\s*\(\s*byte\[\]\s+cobolBytes\s*\)',
            r'void\s+loadFromBytes\s*\(\s*byte\[\]\s+cobolBytes\s*\)',
        ]
        
        for pattern in load_from_bytes_patterns:
            if re.search(pattern, java_code, re.IGNORECASE):
                return None  # Found - no violation
        
        return {
            "rule": "MISSING_LOAD_FROM_BYTES_METHOD",
            "severity": "error",
            "message": "DAO class MUST implement: public void loadFromBytes(byte[] cobolBytes)",
            "required_signature": "public void loadFromBytes(byte[] cobolBytes)",
            "fix_type": "add_load_from_bytes_method"
        }
    
    def _check_get_context_method(self, java_code: str, domain_type: str) -> Optional[Dict[str, Any]]:
        """Check for mandatory getContext method"""
        # Look for the exact signature: public DomainType getContext()
        get_context_patterns = [
            rf'public\s+{re.escape(domain_type)}\s+getContext\s*\(\s*\)',
            rf'{re.escape(domain_type)}\s+getContext\s*\(\s*\)',
        ]
        
        for pattern in get_context_patterns:
            if re.search(pattern, java_code, re.IGNORECASE):
                return None  # Found - no violation
        
        return {
            "rule": "MISSING_GET_CONTEXT_METHOD",
            "severity": "error",
            "message": f"DAO class MUST implement: public {domain_type} getContext()",
            "required_signature": f"public {domain_type} getContext()",
            "domain_type": domain_type,
            "fix_type": "add_get_context_method"
        }
    
    def enforce_dao_signatures(self, java_code: str, class_name: str) -> str:
        """
        Enforce mandatory DAO method signatures by adding missing methods.
        
        Args:
            java_code: Java source code
            class_name: DAO class name
            
        Returns:
            Java code with enforced method signatures
        """
        validation_result = self.validate_dao_class(java_code, class_name)
        
        if validation_result["compliant"]:
            return java_code  # Already compliant
        
        fixed_code = java_code
        domain_type = validation_result["domain_type"]
        
        for violation in validation_result["violations"]:
            if violation["fix_type"] == "add_load_from_bytes_method":
                fixed_code = self._add_load_from_bytes_method(fixed_code, class_name)
            elif violation["fix_type"] == "add_get_context_method":
                fixed_code = self._add_get_context_method(fixed_code, class_name, domain_type)
        
        self.logger.info(f"Enforced mandatory method signatures for DAO class: {class_name}")
        return fixed_code
    
    def _add_load_from_bytes_method(self, java_code: str, class_name: str) -> str:
        """Add mandatory loadFromBytes method"""
        load_from_bytes_method = '''
    /**
     * MANDATORY DAO METHOD: Load data from COBOL byte array.
     * This method signature is NON-OPTIONAL and MUST be implemented.
     */
    public void loadFromBytes(byte[] cobolBytes) {
        Objects.requireNonNull(cobolBytes, "cobolBytes cannot be null");
        // TODO: Implement COBOL byte parsing logic
        // Parse cobolBytes and populate context fields
        throw new UnsupportedOperationException("loadFromBytes method must be implemented");
    }'''
        
        # Find the end of the class declaration and insert the method
        class_pattern = rf'public\s+class\s+{re.escape(class_name)}\s*\{{'
        match = re.search(class_pattern, java_code)
        
        if match:
            insert_pos = match.end()
            return java_code[:insert_pos] + load_from_bytes_method + java_code[insert_pos:]
        
        # Fallback: add at the end of the class
        return java_code.rstrip() + load_from_bytes_method + '\n}'
    
    def _add_get_context_method(self, java_code: str, class_name: str, domain_type: str) -> str:
        """Add mandatory getContext method"""
        get_context_method = f'''
    /**
     * MANDATORY DAO METHOD: Return the domain object context.
     * This method signature is NON-OPTIONAL and MUST be implemented.
     * 
     * @return Domain object containing the loaded data
     */
    public {domain_type} getContext() {{
        return context;
    }}'''
        
        # Find the end of the class declaration and insert the method
        class_pattern = rf'public\s+class\s+{re.escape(class_name)}\s*\{{'
        match = re.search(class_pattern, java_code)
        
        if match:
            insert_pos = match.end()
            return java_code[:insert_pos] + get_context_method + java_code[insert_pos:]
        
        # Fallback: add at the end of the class
        return java_code.rstrip() + get_context_method + '\n}'
    
    def validate_all_dao_files(self, dao_directory: str) -> Dict[str, Any]:
        """
        Validate all DAO files in a directory for mandatory method signatures.
        
        Args:
            dao_directory: Directory containing DAO Java files
            
        Returns:
            Validation results for all DAO files
        """
        dao_dir = Path(dao_directory)
        results = {
            "total_files": 0,
            "dao_files": 0,
            "compliant_files": 0,
            "files_with_violations": 0,
            "total_violations": 0,
            "results": []
        }
        
        if not dao_dir.exists():
            self.logger.warning(f"DAO directory does not exist: {dao_directory}")
            return results
        
        for java_file in dao_dir.glob("**/*.java"):
            results["total_files"] += 1
            
            try:
                content = java_file.read_text(encoding="utf-8")
                
                # Check if this is a DAO file
                if not self._is_dao_file(java_file.name, content):
                    continue
                
                results["dao_files"] += 1
                class_name = java_file.stem  # e.g., WorkingStorageDao.java -> WorkingStorageDao
                
                validation_result = self.validate_dao_class(content, class_name)
                validation_result["file_path"] = str(java_file)
                
                results["results"].append(validation_result)
                
                if validation_result["compliant"]:
                    results["compliant_files"] += 1
                else:
                    results["files_with_violations"] += 1
                    results["total_violations"] += len(validation_result["violations"])
                    
            except Exception as e:
                self.logger.error(f"Error validating DAO file {java_file}: {e}")
                results["results"].append({
                    "file_path": str(java_file),
                    "error": str(e),
                    "compliant": False
                })
        
        return results
    
    def _is_dao_file(self, file_name: str, content: str) -> bool:
        """Check if a Java file is a DAO class"""
        # Check file name
        if not (file_name.endswith("Dao.java") or file_name.endswith("DAO.java")):
            return False
        
        # Check class declaration
        class_name = file_name.replace(".java", "")
        class_pattern = rf'public\s+class\s+{re.escape(class_name)}'
        
        return bool(re.search(class_pattern, content))
    
    def enforce_all_dao_signatures(self, dao_directory: str, backup: bool = True) -> Dict[str, Any]:
        """
        Enforce mandatory method signatures for all DAO files in a directory.
        
        Args:
            dao_directory: Directory containing DAO Java files
            backup: Whether to create backups before modifying files
            
        Returns:
            Enforcement results
        """
        validation_results = self.validate_all_dao_files(dao_directory)
        
        enforcement_results = {
            "files_processed": 0,
            "files_fixed": 0,
            "files_already_compliant": 0,
            "files_with_errors": 0,
            "total_methods_added": 0,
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
                    backup_path.write_text(original_content, encoding="utf-8")
                    self.logger.info(f"Created backup: {backup_path}")
                
                # Enforce signatures
                fixed_content = self.enforce_dao_signatures(
                    original_content, 
                    result["class_name"]
                )
                
                # Write fixed content
                file_path.write_text(fixed_content, encoding="utf-8")
                
                enforcement_results["files_fixed"] += 1
                enforcement_results["total_methods_added"] += len(result["violations"])
                
                self.logger.info(f"Enforced method signatures for: {file_path}")
                
                enforcement_results["results"].append({
                    "file_path": str(file_path),
                    "fixed": True,
                    "methods_added": len(result["violations"]),
                    "violations_fixed": result["violations"]
                })
                
            except Exception as e:
                self.logger.error(f"Error enforcing signatures for {result['file_path']}: {e}")
                enforcement_results["files_with_errors"] += 1
                enforcement_results["results"].append({
                    "file_path": result["file_path"],
                    "error": str(e),
                    "fixed": False
                })
        
        return enforcement_results


def validate_dao_method_signatures(dao_directory: str = "src/main/java") -> Dict[str, Any]:
    """
    Validate all DAO classes for mandatory method signatures.
    
    Args:
        dao_directory: Directory containing DAO Java files
        
    Returns:
        Validation results
    """
    enforcer = DaoMethodSignatureEnforcer()
    return enforcer.validate_all_dao_files(dao_directory)


def enforce_dao_method_signatures(dao_directory: str = "src/main/java", backup: bool = True) -> Dict[str, Any]:
    """
    Enforce mandatory method signatures for all DAO classes.
    
    Args:
        dao_directory: Directory containing DAO Java files
        backup: Whether to create backups before modifying files
        
    Returns:
        Enforcement results
    """
    enforcer = DaoMethodSignatureEnforcer()
    return enforcer.enforce_all_dao_signatures(dao_directory, backup)


if __name__ == "__main__":
    # Example usage
    enforcer = DaoMethodSignatureEnforcer()
    
    # Test with sample DAO code
    sample_dao_code = '''
package com.company.cobol.dao;

import com.company.cobol.domain.WorkingStorage;
from utils.system_logging import SystemLogger

public class WorkingStorageDao {
    private final WorkingStorage context = new WorkingStorage();
    
    // Missing mandatory methods!
}
'''
    
    print("Testing DAO Method Signature Enforcement:")
    print("=" * 50)
    
    # Validate
    result = enforcer.validate_dao_class(sample_dao_code, "WorkingStorageDao")
    print(f"Class: {result['class_name']}")
    print(f"Domain Type: {result['domain_type']}")
    print(f"Compliant: {result['compliant']}")
    print(f"Violations: {len(result['violations'])}")
    
    for violation in result['violations']:
        print(f"  - {violation['rule']}: {violation['message']}")
    
    # Enforce
    print("\nEnforcing method signatures...")
    fixed_code = enforcer.enforce_dao_signatures(sample_dao_code, "WorkingStorageDao")
    
    print("\nFixed DAO code:")
    print("-" * 30)
    print(fixed_code)