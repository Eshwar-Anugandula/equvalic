"""
API Signature Validator - Validation Safeguard 3
Week 3 Day 11-13: Prevents wrong method names and type mismatches (22% of production errors)

This safeguard validates and auto-fixes method calls against actual API signatures:
- Validates method calls against API registry
- Detects wrong method names (typos, incorrect names)
- Auto-fixes method names using similarity matching
- Validates return types
- Auto-fixes type mismatches
- Handles enum types correctly

Production Errors Prevented:
6. Wrong method: getStatusMsg() instead of getStatusMessage()
7. Type mismatch: String statusCode vs MathStatusCode enum
"""

import re
import logging
from typing import List, Dict, Set, Optional, Tuple
from dataclasses import dataclass
from difflib import SequenceMatcher
from .project_structure_analyzer import ProjectStructureAnalyzer, ProjectContext, MethodInfo
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.api_signature_validator")


@dataclass
class MethodCall:
    """Represents a method call in code"""
    object_name: str  # Variable name: "response"
    object_type: Optional[str]  # Type: "SampleResponse"
    method_name: str  # Method name: "getStatusMsg"
    line_number: int
    full_expression: str  # Full expression: "response.getStatusMsg()"
    is_valid: bool = True
    suggested_method: Optional[str] = None
    actual_return_type: Optional[str] = None


@dataclass
class VariableDeclaration:
    """Represents a variable declaration"""
    variable_name: str
    declared_type: str
    assigned_expression: Optional[str]
    line_number: int
    is_valid: bool = True
    suggested_type: Optional[str] = None


@dataclass
class APIValidationResult:
    """Result of API validation"""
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


class APISignatureValidator:
    """
    Validation Safeguard 3: API Signature Validator
    
    Prevents wrong method names and type mismatches by:
    1. Extracting all method calls from code
    2. Validating against API registry
    3. Auto-fixing wrong method names (typo correction)
    4. Validating return types
    5. Auto-fixing type mismatches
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
        self.method_call_pattern = re.compile(
            r'(\w+)\.(\w+)\s*\(',
            re.MULTILINE
        )
        
        self.variable_declaration_pattern = re.compile(
            r'^\s*([\w<>,\[\]]+)\s+(\w+)\s*=\s*([^;]+);',
            re.MULTILINE
        )
        
        self.parameter_pattern = re.compile(
            r'\(([\w<>,\[\]]+)\s+(\w+)\)',
            re.MULTILINE
        )
        
        # Similarity threshold for method name matching
        self.similarity_threshold = 0.6
    
    def validate_and_fix(self, code: str, auto_fix: bool = True) -> APIValidationResult:
        """
        Validate and optionally fix API calls in code
        
        Args:
            code: Java source code to validate
            auto_fix: Whether to automatically fix errors
            
        Returns:
            APIValidationResult with errors, warnings, and fixed code
        """
        logger.info("🔍 Validating API signatures...")
        
        errors = []
        warnings = []
        fixes_applied = []
        fixed_code = code
        
        # Build type context (map variables to their types)
        type_context = self._build_type_context(code)
        logger.info(f"   Type context: {len(type_context)} variables")
        
        # Extract and validate method calls
        method_calls = self._extract_method_calls(code, type_context)
        logger.info(f"   Found {len(method_calls)} method calls")
        
        invalid_method_calls = []
        for call in method_calls:
            if not self._validate_method_call(call):
                invalid_method_calls.append(call)
        
        logger.info(f"   Invalid method calls: {len(invalid_method_calls)}")
        
        # Extract and validate variable declarations
        var_declarations = self._extract_variable_declarations(code, type_context)
        logger.info(f"   Found {len(var_declarations)} variable declarations")
        
        invalid_declarations = []
        for decl in var_declarations:
            if not self._validate_variable_type(decl, type_context):
                invalid_declarations.append(decl)
        
        logger.info(f"   Invalid type declarations: {len(invalid_declarations)}")
        
        # Auto-fix if requested
        if auto_fix:
            if invalid_method_calls:
                logger.info("   🔧 Fixing method calls...")
                fixed_code, method_fixes = self._fix_method_calls(fixed_code, invalid_method_calls)
                fixes_applied.extend(method_fixes)
            
            if invalid_declarations:
                logger.info("   🔧 Fixing type declarations...")
                fixed_code, type_fixes = self._fix_type_declarations(fixed_code, invalid_declarations)
                fixes_applied.extend(type_fixes)
            
            if fixes_applied:
                logger.info(f"   ✅ Applied {len(fixes_applied)} fixes")
        else:
            # No auto-fix - report all errors
            for call in invalid_method_calls:
                errors.append(
                    f"Line {call.line_number}: Method '{call.method_name}' not found in {call.object_type}"
                )
            for decl in invalid_declarations:
                errors.append(
                    f"Line {decl.line_number}: Type mismatch for '{decl.variable_name}'"
                )
        
        is_valid = len(errors) == 0
        
        return APIValidationResult(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            fixes_applied=fixes_applied,
            original_code=code,
            fixed_code=fixed_code
        )
    
    def _build_type_context(self, code: str) -> Dict[str, str]:
        """
        Build mapping of variable names to their types
        
        Returns:
            Dict {variable_name: type}
        """
        type_context = {}
        
        # Extract from variable declarations (including local variables)
        # Pattern: Type varName = ... or Type varName;
        var_pattern = re.compile(
            r'^\s*([\w<>,\[\]]+)\s+(\w+)\s*[=;]',
            re.MULTILINE
        )
        
        for match in var_pattern.finditer(code):
            var_type = match.group(1).strip()
            var_name = match.group(2).strip()
            # Skip Java keywords
            if var_name not in ['if', 'for', 'while', 'return', 'throw', 'new', 'class', 'interface', 'enum']:
                type_context[var_name] = var_type
        
        # Extract from method parameters
        param_pattern = re.compile(
            r'\(([\w<>,\[\]]+)\s+(\w+)(?:,|\))',
            re.MULTILINE
        )
        
        for match in param_pattern.finditer(code):
            param_type = match.group(1).strip()
            param_name = match.group(2).strip()
            type_context[param_name] = param_type
        
        # Extract from assignments with 'new' keyword
        # Pattern: varName = new Type(...)
        new_pattern = re.compile(
            r'(\w+)\s*=\s*new\s+([\w<>,\[\]]+)\s*\(',
            re.MULTILINE
        )
        
        for match in new_pattern.finditer(code):
            var_name = match.group(1).strip()
            var_type = match.group(2).strip()
            # Only add if not already in context (declaration takes precedence)
            if var_name not in type_context:
                type_context[var_name] = var_type
        
        return type_context
    
    def _extract_method_calls(self, code: str, type_context: Dict[str, str]) -> List[MethodCall]:
        """Extract all method calls from code"""
        method_calls = []
        lines = code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            for match in self.method_call_pattern.finditer(line):
                object_name = match.group(1)
                method_name = match.group(2)
                
                # Get object type from context
                object_type = type_context.get(object_name)
                
                method_calls.append(MethodCall(
                    object_name=object_name,
                    object_type=object_type,
                    method_name=method_name,
                    line_number=line_num,
                    full_expression=match.group(0)
                ))
        
        return method_calls
    
    def _extract_variable_declarations(self, code: str, type_context: Dict[str, str]) -> List[VariableDeclaration]:
        """Extract variable declarations with assignments"""
        declarations = []
        lines = code.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            match = self.variable_declaration_pattern.search(line)
            if match:
                var_type = match.group(1).strip()
                var_name = match.group(2).strip()
                assigned_expr = match.group(3).strip()
                
                declarations.append(VariableDeclaration(
                    variable_name=var_name,
                    declared_type=var_type,
                    assigned_expression=assigned_expr,
                    line_number=line_num
                ))
        
        return declarations
    
    def _validate_method_call(self, call: MethodCall) -> bool:
        """
        Validate a method call against API registry
        
        Returns:
            True if method call is valid
        """
        if not call.object_type:
            # Can't validate without type information
            call.is_valid = True
            return True
        
        # Get class info
        class_info = self.context.get_class(call.object_type)
        if not class_info:
            # Class not found in project - might be external
            call.is_valid = True
            return True
        
        # Check if method exists
        if not class_info.has_method(call.method_name):
            # Method doesn't exist - try to find similar method
            similar_method = self._find_similar_method(
                call.method_name,
                list(class_info.methods.keys())
            )
            
            if similar_method:
                call.is_valid = False
                call.suggested_method = similar_method
                method_info = class_info.get_method(similar_method)
                if method_info:
                    call.actual_return_type = method_info.return_type
                logger.debug(f"      ❌ {call.object_type}.{call.method_name}() → "
                           f"Should be {similar_method}()")
                return False
            else:
                # No similar method found
                call.is_valid = False
                call.suggested_method = None
                logger.debug(f"      ❌ {call.object_type}.{call.method_name}() → "
                           f"Method not found")
                return False
        
        # Method exists - get return type
        method_info = class_info.get_method(call.method_name)
        if method_info:
            call.actual_return_type = method_info.return_type
        
        call.is_valid = True
        return True
    
    def _validate_variable_type(self, decl: VariableDeclaration, type_context: Dict[str, str]) -> bool:
        """
        Validate variable type matches assigned expression
        
        Returns:
            True if type is correct
        """
        if not decl.assigned_expression:
            decl.is_valid = True
            return True
        
        # Check if assignment is a method call
        method_call_match = self.method_call_pattern.search(decl.assigned_expression)
        if method_call_match:
            object_name = method_call_match.group(1)
            method_name = method_call_match.group(2)
            
            # Get object type
            object_type = type_context.get(object_name)
            if not object_type:
                decl.is_valid = True
                return True
            
            # Get method return type
            class_info = self.context.get_class(object_type)
            if not class_info:
                decl.is_valid = True
                return True
            
            method_info = class_info.get_method(method_name)
            if not method_info:
                decl.is_valid = True
                return True
            
            actual_return_type = method_info.return_type
            
            # Check if declared type matches return type
            if decl.declared_type != actual_return_type:
                decl.is_valid = False
                decl.suggested_type = actual_return_type
                logger.debug(f"      ❌ {decl.variable_name}: {decl.declared_type} → "
                           f"Should be {actual_return_type}")
                return False
        
        decl.is_valid = True
        return True
    
    def _find_similar_method(self, method_name: str, available_methods: List[str]) -> Optional[str]:
        """
        Find similar method name using string similarity
        
        Args:
            method_name: Wrong method name
            available_methods: List of available method names
            
        Returns:
            Most similar method name if similarity > threshold
        """
        best_match = None
        best_score = 0.0
        
        for available_method in available_methods:
            # Calculate similarity
            similarity = SequenceMatcher(None, method_name.lower(), available_method.lower()).ratio()
            
            if similarity > best_score:
                best_score = similarity
                best_match = available_method
        
        if best_score >= self.similarity_threshold:
            return best_match
        
        return None
    
    def _fix_method_calls(self, code: str, invalid_calls: List[MethodCall]) -> Tuple[str, List[str]]:
        """
        Auto-fix invalid method calls
        
        Args:
            code: Original code
            invalid_calls: List of invalid method calls
            
        Returns:
            Tuple of (fixed_code, list_of_fixes_applied)
        """
        fixed_code = code
        fixes_applied = []
        
        for call in invalid_calls:
            if call.suggested_method:
                # Replace wrong method name with correct one
                old_call = f"{call.object_name}.{call.method_name}("
                new_call = f"{call.object_name}.{call.suggested_method}("
                
                # Use regex to replace exact match
                pattern = re.escape(old_call)
                fixed_code = re.sub(pattern, new_call, fixed_code)
                
                fix_msg = f"Fixed method call: '{old_call}' → '{new_call}'"
                fixes_applied.append(fix_msg)
                logger.info(f"      ✅ {fix_msg}")
            else:
                # No fix available
                warning_msg = f"Cannot fix: '{call.full_expression}' - method not found"
                fixes_applied.append(warning_msg)
                logger.warning(f"      ⚠️  {warning_msg}")
        
        return fixed_code, fixes_applied
    
    def _fix_type_declarations(self, code: str, invalid_declarations: List[VariableDeclaration]) -> Tuple[str, List[str]]:
        """
        Auto-fix invalid type declarations
        
        Args:
            code: Original code
            invalid_declarations: List of invalid declarations
            
        Returns:
            Tuple of (fixed_code, list_of_fixes_applied)
        """
        fixed_code = code
        fixes_applied = []
        
        for decl in invalid_declarations:
            if decl.suggested_type:
                # Replace wrong type with correct one
                # Pattern: Type varName = expression;
                old_pattern = f"{decl.declared_type}\\s+{decl.variable_name}\\s*="
                new_replacement = f"{decl.suggested_type} {decl.variable_name} ="
                
                fixed_code = re.sub(old_pattern, new_replacement, fixed_code)
                
                fix_msg = f"Fixed type: '{decl.variable_name}: {decl.declared_type}' → '{decl.suggested_type}'"
                fixes_applied.append(fix_msg)
                logger.info(f"      ✅ {fix_msg}")
            else:
                # No fix available
                warning_msg = f"Cannot fix: '{decl.variable_name}' - type mismatch"
                fixes_applied.append(warning_msg)
                logger.warning(f"      ⚠️  {warning_msg}")
        
        return fixed_code, fixes_applied
    
    def get_method_signature(self, class_name: str, method_name: str) -> Optional[MethodInfo]:
        """
        Get method signature from API registry
        
        Args:
            class_name: Class name
            method_name: Method name
            
        Returns:
            MethodInfo if found
        """
        class_info = self.context.get_class(class_name)
        if class_info:
            return class_info.get_method(method_name)
        return None
    
    def validate_method_exists(self, class_name: str, method_name: str) -> bool:
        """Check if method exists in class"""
        return self.analyzer.validate_method_exists(class_name, method_name)
    
    def get_method_return_type(self, class_name: str, method_name: str) -> Optional[str]:
        """Get return type of method"""
        return self.analyzer.get_method_return_type(class_name, method_name)


# Example usage
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    from project_structure_analyzer import ProjectStructureAnalyzer
    
    # Create analyzer and register classes
    analyzer = ProjectStructureAnalyzer()
    
    # Register SampleResponse class with correct methods
    analyzer.analyze_generated_code("""
package com.company.shared.model;

public class SampleResponse {
    private String statusMessage;
    private SampleStatusCode statusCode;
    
    public String getStatusMessage() {
        return statusMessage;
    }
    
    public MathStatusCode getStatusCode() {
        return statusCode;
    }
}
""", "com.company.shared.model", "SampleResponse")
    
    # Register SampleStatusCode enum
    analyzer.analyze_generated_code("""
package com.company.shared.model;

public enum MathStatusCode {
    SUCCESS("00"), ERROR("99");
    
    private String code;
    
    MathStatusCode(String code) {
        this.code = code;
    }
    
    public String getCode() {
        return code;
    }
}
""", "com.company.shared.model", "MathStatusCode")
    
    # Create validator
    validator = APISignatureValidator(analyzer)
    
    # Test with wrong method name and type mismatch (production errors 6 & 7)
    wrong_code = """
package com.company.maindriver.service;

import com.company.shared.model.SampleResponse;
import com.company.shared.model.SampleStatusCode;
from utils.system_logging import SystemLogger

public class MainDriverService {
    
    public void displayResult(SampleResponse response) {
        // Error 6: Wrong method name
        String msg = response.getStatusMsg();  // ❌ Should be getStatusMessage()
        
        // Error 7: Type mismatch
        String code = response.getStatusCode();  // ❌ Returns MathStatusCode, not String
        
        System.out.println(msg + " - " + code);
    }
}
"""
    
    print("\n" + "=" * 80)
    print("Testing API Signature Validator")
    print("=" * 80)
    
    # Validate and fix
    result = validator.validate_and_fix(wrong_code, auto_fix=True)
    
    print(f"\nValidation Result:")
    print(f"  Valid: {result.is_valid}")
    print(f"  Errors: {len(result.errors)}")
    print(f"  Fixes Applied: {len(result.fixes_applied)}")
    
    if result.fixes_applied:
        print(f"\nFixes Applied:")
        for fix in result.fixes_applied:
            print(f"  - {fix}")
    
    print(f"\nFixed Code:")
    print(result.fixed_code)
