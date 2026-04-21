"""
Project Structure Awareness - Validation Safeguard 1
Week 2 Day 6-7: Prevents wrong package references (44% of production errors)

This safeguard validates and auto-fixes package references in generated Java code:
- Detects non-existent packages
- Finds correct package for each class
- Auto-fixes wrong import statements
- Validates package structure

Production Errors Prevented:
1. Wrong package: com.company.maindriver.model.SampleRequest
2. Wrong package: com.company.multiplicationservice.dto.SampleResponse
3. Wrong package: com.company.sumservice.dto.SampleResponse
4. Wrong package: Multiple wrong imports
"""

import re
import logging
from typing import List, Dict, Set, Optional, Tuple
from dataclasses import dataclass
from .project_structure_analyzer import ProjectStructureAnalyzer, ProjectContext
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.project_structure_awareness")


@dataclass
class ImportStatement:
    """Represents an import statement"""
    full_import: str  # Full import line: "import com.company.model.SampleRequest;"
    package: str  # Package part: "com.company.model"
    class_name: str  # Class name: "SampleRequest"
    line_number: int  # Line number in code
    is_valid: bool = True  # Whether import is valid
    suggested_fix: Optional[str] = None  # Suggested correct import


@dataclass
class ValidationResult:
    """Result of validation"""
    is_valid: bool
    errors: List[str]
    warnings: List[str]
    fixes_applied: List[str]
    original_code: str
    fixed_code: str
    
    # Standardized interface properties
    @property
    def errors_found(self) -> List[str]:
        """Errors found (includes both fixed and unfixed errors)"""
        # Return both errors (unfixed) and fixes_applied (were errors, now fixed)
        return self.errors + self.fixes_applied


class ProjectStructureAwareness:
    """
    Validation Safeguard 1: Project Structure Awareness
    
    Prevents wrong package references by:
    1. Extracting all imports from generated code
    2. Validating each package exists in project
    3. Finding correct package if wrong
    4. Auto-fixing wrong imports
    """
    
    def __init__(self, analyzer: ProjectStructureAnalyzer):
        """
        Initialize with ProjectStructureAnalyzer
        
        Args:
            analyzer: ProjectStructureAnalyzer with project context
        """
        self.analyzer = analyzer
        self.context = analyzer.get_context()
        
        # Compile regex patterns
        self.import_pattern = re.compile(
            r'^import\s+([\w.]+)\s*;',
            re.MULTILINE
        )
        self.package_pattern = re.compile(
            r'^package\s+([\w.]+)\s*;',
            re.MULTILINE
        )
        
        # Whitelist of standard Java packages (don't validate these)
        self.java_standard_packages = {
            'java.lang', 'java.util', 'java.io', 'java.nio',
            'java.math', 'java.time', 'java.sql', 'java.net',
            'javax.', 'jakarta.', 'org.springframework', 'org.hibernate'
        }
    
    def validate_and_fix(self, code: str, auto_fix: bool = True) -> ValidationResult:
        """
        Validate and optionally fix package references in code
        
        Args:
            code: Java source code to validate
            auto_fix: Whether to automatically fix errors
            
        Returns:
            ValidationResult with errors, warnings, and fixed code
        """
        logger.info("🔍 Validating package references...")
        
        errors = []
        warnings = []
        fixes_applied = []
        fixed_code = code
        
        # Extract imports
        imports = self._extract_imports(code)
        logger.info(f"   Found {len(imports)} import statements")
        
        # Validate each import
        invalid_imports = []
        for imp in imports:
            if not self._validate_import(imp):
                invalid_imports.append(imp)
        
        logger.info(f"   Invalid imports: {len(invalid_imports)}")
        
        # Auto-fix if requested
        if auto_fix and invalid_imports:
            logger.info("   🔧 Applying auto-fixes...")
            fixed_code, fixes = self._auto_fix_imports(code, invalid_imports)
            fixes_applied.extend(fixes)
            
            # Re-validate after fixes to check for remaining errors
            remaining_errors = self._validate_fixed_code(fixed_code)
            if remaining_errors:
                errors.extend(remaining_errors)
            else:
                logger.info("   ✅ All imports fixed successfully")
        else:
            # No auto-fix - report all errors
            for imp in invalid_imports:
                errors.append(
                    f"Line {imp.line_number}: Package '{imp.package}' does not exist "
                    f"(import {imp.class_name})"
                )
        
        is_valid = len(errors) == 0
        
        return ValidationResult(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            fixes_applied=fixes_applied,
            original_code=code,
            fixed_code=fixed_code
        )
    
    def _extract_imports(self, code: str) -> List[ImportStatement]:
        """Extract all import statements from code"""
        imports = []
        lines = code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            match = self.import_pattern.match(line.strip())
            if match:
                full_import_path = match.group(1)
                
                # Split into package and class name
                parts = full_import_path.rsplit('.', 1)
                if len(parts) == 2:
                    package, class_name = parts
                else:
                    # No package (shouldn't happen in real code)
                    package = ""
                    class_name = parts[0]
                
                imports.append(ImportStatement(
                    full_import=line.strip(),
                    package=package,
                    class_name=class_name,
                    line_number=line_num
                ))
        
        return imports
    
    def _validate_import(self, imp: ImportStatement) -> bool:
        """
        Validate an import statement
        
        Returns:
            True if import is valid, False otherwise
        """
        # Skip validation for standard Java packages
        if self._is_standard_java_package(imp.package):
            imp.is_valid = True
            return True
        
        # Check if package exists
        if not self.context.package_exists(imp.package):
            # Package doesn't exist - check if class exists in another package
            correct_package = self.analyzer.find_correct_package(imp.class_name)
            
            if correct_package:
                # Class exists but in different package
                imp.is_valid = False
                imp.suggested_fix = f"import {correct_package}.{imp.class_name};"
                logger.debug(f"      ❌ {imp.package}.{imp.class_name} → "
                           f"Should be {correct_package}.{imp.class_name}")
                return False
            else:
                # Class doesn't exist at all
                imp.is_valid = False
                imp.suggested_fix = None
                logger.debug(f"      ❌ {imp.package}.{imp.class_name} → "
                           f"Class not found in project")
                return False
        
        # Package exists - check if class exists in that package
        package_info = self.context.get_package(imp.package)
        if package_info and imp.class_name not in package_info.classes:
            # Package exists but class is not in it
            correct_package = self.analyzer.find_correct_package(imp.class_name)
            
            if correct_package:
                imp.is_valid = False
                imp.suggested_fix = f"import {correct_package}.{imp.class_name};"
                logger.debug(f"      ❌ {imp.package}.{imp.class_name} → "
                           f"Should be {correct_package}.{imp.class_name}")
                return False
            else:
                # Class doesn't exist
                imp.is_valid = False
                imp.suggested_fix = None
                return False
        
        # Import is valid
        imp.is_valid = True
        return True
    
    def _is_standard_java_package(self, package: str) -> bool:
        """Check if package is a standard Java package"""
        for std_pkg in self.java_standard_packages:
            if package.startswith(std_pkg):
                return True
        return False
    
    def _auto_fix_imports(self, code: str, invalid_imports: List[ImportStatement]) -> Tuple[str, List[str]]:
        """
        Auto-fix invalid imports
        
        Args:
            code: Original code
            invalid_imports: List of invalid imports
            
        Returns:
            Tuple of (fixed_code, list_of_fixes_applied)
        """
        fixed_code = code
        fixes_applied = []
        
        for imp in invalid_imports:
            if imp.suggested_fix:
                # Replace wrong import with correct one
                old_import = imp.full_import
                new_import = imp.suggested_fix
                
                # Use regex to replace the exact import line
                pattern = re.escape(old_import)
                fixed_code = re.sub(pattern, new_import, fixed_code)
                
                fix_msg = f"Fixed: '{old_import}' → '{new_import}'"
                fixes_applied.append(fix_msg)
                logger.info(f"      ✅ {fix_msg}")
            else:
                # No fix available - class doesn't exist
                warning_msg = f"Cannot fix: '{imp.full_import}' - class '{imp.class_name}' not found in project"
                fixes_applied.append(warning_msg)
                logger.warning(f"      ⚠️  {warning_msg}")
        
        return fixed_code, fixes_applied
    
    def _validate_fixed_code(self, code: str) -> List[str]:
        """Validate code after fixes to check for remaining errors"""
        errors = []
        imports = self._extract_imports(code)
        
        for imp in imports:
            if not self._validate_import(imp):
                if imp.suggested_fix is None:
                    errors.append(
                        f"Line {imp.line_number}: Class '{imp.class_name}' not found in project"
                    )
        
        return errors
    
    def validate_package_declaration(self, code: str, expected_package: str) -> bool:
        """
        Validate package declaration matches expected package
        
        Args:
            code: Java source code
            expected_package: Expected package name
            
        Returns:
            True if package declaration is correct
        """
        match = self.package_pattern.search(code)
        if match:
            actual_package = match.group(1)
            return actual_package == expected_package
        return False
    
    def get_import_suggestions(self, class_name: str) -> List[str]:
        """
        Get import suggestions for a class name
        
        Args:
            class_name: Simple class name
            
        Returns:
            List of possible import paths
        """
        classes = self.context.find_class_by_simple_name(class_name)
        return [cls.full_name for cls in classes]
    
    def validate_class_usage(self, code: str) -> List[str]:
        """
        Validate that all used classes are imported
        
        Args:
            code: Java source code
            
        Returns:
            List of classes used but not imported
        """
        # Extract imports
        imports = self._extract_imports(code)
        imported_classes = {imp.class_name for imp in imports}
        
        # Extract class usages (simplified - looks for class names in code)
        # This is a basic implementation - could be enhanced
        used_classes = set()
        
        # Look for common patterns: ClassName variable, new ClassName(), etc.
        class_usage_pattern = re.compile(r'\b([A-Z][a-zA-Z0-9]*)\b')
        for match in class_usage_pattern.finditer(code):
            class_name = match.group(1)
            # Check if this is a known class in project
            if self.context.class_exists(class_name):
                used_classes.add(class_name)
        
        # Find classes used but not imported
        missing_imports = used_classes - imported_classes
        
        # Filter out Java built-in types
        java_builtins = {'String', 'Integer', 'Long', 'Double', 'Float', 'Boolean', 
                        'Object', 'List', 'Map', 'Set', 'ArrayList', 'HashMap'}
        missing_imports = missing_imports - java_builtins
        
        return list(missing_imports)


# Example usage
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    from project_structure_analyzer import ProjectStructureAnalyzer
    
    # Create analyzer and register classes
    analyzer = ProjectStructureAnalyzer()
    
    # Register correct classes
    correct_code = """
package com.company.shared.model;

import java.math.BigDecimal;

public class SampleRequest {
    private BigDecimal value1;
    private BigDecimal value2;
    
    public BigDecimal getValue1() { return value1; }
    public void setValue1(BigDecimal value1) { this.value1 = value1; }
}
"""
    
    analyzer.analyze_generated_code(correct_code, "com.company.shared.model", "SampleRequest")
    
    # Create safeguard
    safeguard = ProjectStructureAwareness(analyzer)
    
    # Test with wrong package reference (production error scenario)
    wrong_code = """
package com.company.maindriver.service;

import com.company.maindriver.model.SampleRequest;  // ❌ Wrong package!
import java.math.BigDecimal;
from utils.system_logging import SystemLogger

public class SampleService {
    public void process(SampleRequest request) {
        BigDecimal result = request.getValue1();
    }
}
"""
    
    print("\n" + "=" * 80)
    print("Testing Project Structure Awareness Safeguard")
    print("=" * 80)
    
    # Validate and fix
    result = safeguard.validate_and_fix(wrong_code, auto_fix=True)
    
    print(f"\nValidation Result:")
    print(f"  Valid: {result.is_valid}")
    print(f"  Errors: {len(result.errors)}")
    print(f"  Fixes Applied: {len(result.fixes_applied)}")
    
    if result.fixes_applied:
        print(f"\nFixes Applied:")
        for fix in result.fixes_applied:
            print(f"  - {fix}")
    
    if result.errors:
        print(f"\nRemaining Errors:")
        for error in result.errors:
            print(f"  - {error}")
    
    print(f"\nFixed Code:")
    print(result.fixed_code)
