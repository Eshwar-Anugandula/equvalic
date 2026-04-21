"""
CompilationValidator for method-level compilation checks.

This module implements the CompilationValidator that performs targeted compilation 
validation on Java method signatures and bodies without full class compilation.
"""

import re
import ast
from typing import List, Dict, Any, Optional, Set, Tuple
from loguru import logger

from ..models import (
    CompilationValidationResult,
    SyntaxError,
    ConstructorIssue,
    VariableShadowingIssue,
    MethodVisibilityIssue,
    VariableRegistry,
    LoggerClassNameIssue,
)


class CompilationValidator:
    """
    Validates Java method compilation readiness at the method level.
    
    Key responsibilities:
    - Perform syntax validation on method body
    - Check method signature correctness
    - Validate constructor patterns for Domain/DAO classes
    - Ensure framework compliance
    - Detect variable shadowing (local variables shadowing class fields or method parameters)
    - Verify method call visibility against Class Registry
    """
    
    def __init__(self):
        """Initialize the CompilationValidator."""
        # Java syntax patterns
        self.method_signature_pattern = re.compile(
            r'(public|private|protected)?\s*(static)?\s*(\w+)\s+(\w+)\s*\([^)]*\)',
            re.IGNORECASE
        )
        
        # Constructor patterns for Domain/DAO classes
        self.domain_constructor_pattern = re.compile(
            r'new\s+(\w*Domain\w*)\s*\([^)]*\)',
            re.IGNORECASE
        )
        
        self.dao_constructor_pattern = re.compile(
            r'new\s+(\w*DAO\w*|\w*Dao\w*)\s*\([^)]*\)',
            re.IGNORECASE
        )
        
        # Variable declaration patterns
        self.variable_declaration_pattern = re.compile(
            r'(\w+)\s+(\w+)\s*[=;]',
            re.IGNORECASE
        )
        
        # Method call patterns
        self.method_call_pattern = re.compile(
            r'(\w+)\.(\w+)\s*\([^)]*\)',
            re.IGNORECASE
        )
        
        # Logger initialization pattern
        self.logger_pattern = re.compile(
            r'LoggerFactory\.getLogger\((\w+)\.class\)',
            re.IGNORECASE
        )
        
        # Class declaration pattern
        self.class_declaration_pattern = re.compile(
            r'public\s+class\s+(\w+)',
            re.IGNORECASE
        )
        
        # Framework classes that require specific constructor patterns
        self.framework_classes = {
            'domain': ['Domain', 'DomainObject', 'Entity'],
            'dao': ['DAO', 'Dao', 'Repository', 'DataAccess']
        }
        
        # Common Java syntax elements for validation
        self.java_keywords = {
            'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch',
            'char', 'class', 'const', 'continue', 'default', 'do', 'double',
            'else', 'enum', 'extends', 'final', 'finally', 'float', 'for',
            'goto', 'if', 'implements', 'import', 'instanceof', 'int',
            'interface', 'long', 'native', 'new', 'package', 'private',
            'protected', 'public', 'return', 'short', 'static', 'strictfp',
            'super', 'switch', 'synchronized', 'this', 'throw', 'throws',
            'transient', 'try', 'void', 'volatile', 'while'
        }
        
        # Error categories for classification
        self.error_categories = {
            'import': 'Missing or incorrect import statements',
            'registry': 'Variable registry related issues',
            'constructor': 'Constructor pattern violations',
            'syntax': 'Java syntax errors',
            'logic': 'Logic implementation issues',
            'shadowing': 'Variable shadowing issues'
        }
    
    def validate_compilation(
        self, 
        method_signature: str, 
        method_body: str, 
        class_fields: List[str] = None,
        method_parameters: List[str] = None,
        class_registry: Dict[str, Dict[str, Any]] = None,
        full_class_code: str = None
    ) -> CompilationValidationResult:
        """
        Validate method compilation readiness.
        
        Args:
            method_signature: The Java method signature
            method_body: The Java method body
            class_fields: List of class-level field names
            method_parameters: List of method parameter names
            class_registry: Registry of class information for visibility checks
            full_class_code: Full Java class code for class-level validations (optional)
            
        Returns:
            CompilationValidationResult with validation findings
        """
        logger.info(f"Validating compilation for method: {method_signature}")
        
        class_fields = class_fields or []
        method_parameters = method_parameters or []
        class_registry = class_registry or {}
        
        syntax_errors = []
        constructor_issues = []
        shadowing_issues = []
        visibility_issues = []
        logger_issues = []
        error_categories = []
        
        try:
            # 1. Validate method signature syntax
            signature_errors = self._validate_method_signature(method_signature)
            syntax_errors.extend(signature_errors)
            if signature_errors:
                error_categories.append('syntax')
            
            # 2. Validate method body syntax
            body_syntax_errors = self._validate_method_body_syntax(method_body)
            syntax_errors.extend(body_syntax_errors)
            if body_syntax_errors:
                error_categories.append('syntax')
            
            # 3. Validate constructor patterns
            constructor_validation = self._validate_constructor_patterns(method_body)
            constructor_issues.extend(constructor_validation)
            if constructor_validation:
                error_categories.append('constructor')
            
            # 4. Detect variable shadowing
            shadowing_validation = self._detect_variable_shadowing(
                method_body, class_fields, method_parameters
            )
            shadowing_issues.extend(shadowing_validation)
            if shadowing_validation:
                error_categories.append('shadowing')
            
            # 5. Validate method call visibility
            visibility_validation = self._validate_method_visibility(method_body, class_registry)
            visibility_issues.extend(visibility_validation)
            if visibility_validation:
                error_categories.append('logic')
            
            # 6. Validate logger class name (if full class code provided)
            if full_class_code:
                logger_validation = self._validate_logger_class_name(full_class_code)
                logger_issues.extend(logger_validation)
                if logger_validation:
                    error_categories.append('logger')
            
            # Remove duplicate categories
            error_categories = list(set(error_categories))
            
            is_compilation_ready = (
                len(syntax_errors) == 0 and
                len(constructor_issues) == 0 and
                len(shadowing_issues) == 0 and
                len(visibility_issues) == 0 and
                len(logger_issues) == 0
            )
            
            logger.info(
                f"Compilation validation complete. Ready: {is_compilation_ready}, "
                f"Syntax errors: {len(syntax_errors)}, "
                f"Constructor issues: {len(constructor_issues)}, "
                f"Shadowing issues: {len(shadowing_issues)}, "
                f"Visibility issues: {len(visibility_issues)}, "
                f"Logger issues: {len(logger_issues)}"
            )
            
            return CompilationValidationResult(
                is_compilation_ready=is_compilation_ready,
                syntax_errors=syntax_errors,
                constructor_issues=constructor_issues,
                shadowing_issues=shadowing_issues,
                visibility_issues=visibility_issues,
                logger_issues=logger_issues,
                error_categories=error_categories
            )
            
        except Exception as e:
            logger.error(f"Error during compilation validation: {str(e)}")
            return CompilationValidationResult(
                is_compilation_ready=False,
                syntax_errors=[
                    SyntaxError(
                        line_number=0,
                        error_type="validation_error",
                        description=f"Compilation validation failed: {str(e)}",
                        suggested_fix="Review method syntax and structure"
                    )
                ],
                constructor_issues=[],
                shadowing_issues=[],
                visibility_issues=[],
                logger_issues=[],
                error_categories=['syntax']
            )
    
    def _validate_method_signature(self, method_signature: str) -> List[SyntaxError]:
        """
        Validate Java method signature syntax.
        
        Args:
            method_signature: The method signature to validate
            
        Returns:
            List of syntax errors found
        """
        errors = []
        
        # Check if signature matches Java method pattern
        if not self.method_signature_pattern.match(method_signature.strip()):
            errors.append(
                SyntaxError(
                    line_number=1,
                    error_type="invalid_signature",
                    description=f"Invalid method signature format: {method_signature}",
                    suggested_fix="Use format: [visibility] [static] returnType methodName(parameters)"
                )
            )
        
        # Check for balanced parentheses
        if method_signature.count('(') != method_signature.count(')'):
            errors.append(
                SyntaxError(
                    line_number=1,
                    error_type="unbalanced_parentheses",
                    description="Unbalanced parentheses in method signature",
                    suggested_fix="Ensure equal number of opening and closing parentheses"
                )
            )
        
        # Check for invalid characters
        invalid_chars = ['@', '#', '$', '%', '^', '&', '*']
        for char in invalid_chars:
            if char in method_signature:
                errors.append(
                    SyntaxError(
                        line_number=1,
                        error_type="invalid_character",
                        description=f"Invalid character '{char}' in method signature",
                        suggested_fix=f"Remove or replace invalid character '{char}'"
                    )
                )
        
        return errors
    
    def _validate_method_body_syntax(self, method_body: str) -> List[SyntaxError]:
        """
        Validate Java method body syntax.
        
        Args:
            method_body: The method body to validate
            
        Returns:
            List of syntax errors found
        """
        errors = []
        lines = method_body.split('\n')
        
        brace_count = 0
        paren_count = 0
        bracket_count = 0
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            
            # Skip empty lines and comments
            if not line or line.startswith('//') or line.startswith('/*'):
                continue
            
            # Check for balanced braces, parentheses, and brackets
            brace_count += line.count('{') - line.count('}')
            paren_count += line.count('(') - line.count(')')
            bracket_count += line.count('[') - line.count(']')
            
            # Check for missing semicolons (basic heuristic)
            if (line.endswith('=') or 
                (not line.endswith(';') and not line.endswith('{') and 
                 not line.endswith('}') and not line.startswith('if') and
                 not line.startswith('for') and not line.startswith('while') and
                 not line.startswith('try') and not line.startswith('catch') and
                 not line.startswith('else') and '=' in line)):
                
                errors.append(
                    SyntaxError(
                        line_number=line_num,
                        error_type="missing_semicolon",
                        description=f"Possible missing semicolon: {line}",
                        suggested_fix="Add semicolon at end of statement"
                    )
                )
            
            # Check for invalid variable names (starting with numbers)
            var_matches = self.variable_declaration_pattern.findall(line)
            for var_type, var_name in var_matches:
                if var_name[0].isdigit():
                    errors.append(
                        SyntaxError(
                            line_number=line_num,
                            error_type="invalid_variable_name",
                            description=f"Variable name cannot start with digit: {var_name}",
                            suggested_fix=f"Rename variable to start with letter or underscore"
                        )
                    )
                
                # Check if variable name is a Java keyword
                if var_name.lower() in self.java_keywords:
                    errors.append(
                        SyntaxError(
                            line_number=line_num,
                            error_type="reserved_keyword",
                            description=f"Variable name is a Java keyword: {var_name}",
                            suggested_fix=f"Choose a different variable name"
                        )
                    )
        
        # Check final balance of braces, parentheses, and brackets
        if brace_count != 0:
            errors.append(
                SyntaxError(
                    line_number=len(lines),
                    error_type="unbalanced_braces",
                    description=f"Unbalanced braces in method body (count: {brace_count})",
                    suggested_fix="Ensure equal number of opening and closing braces"
                )
            )
        
        if paren_count != 0:
            errors.append(
                SyntaxError(
                    line_number=len(lines),
                    error_type="unbalanced_parentheses",
                    description=f"Unbalanced parentheses in method body (count: {paren_count})",
                    suggested_fix="Ensure equal number of opening and closing parentheses"
                )
            )
        
        if bracket_count != 0:
            errors.append(
                SyntaxError(
                    line_number=len(lines),
                    error_type="unbalanced_brackets",
                    description=f"Unbalanced brackets in method body (count: {bracket_count})",
                    suggested_fix="Ensure equal number of opening and closing brackets"
                )
            )
        
        return errors
    
    def _validate_constructor_patterns(self, method_body: str) -> List[ConstructorIssue]:
        """
        Validate constructor patterns for Domain/DAO classes.
        
        Args:
            method_body: The method body to validate
            
        Returns:
            List of constructor issues found
        """
        issues = []
        lines = method_body.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            
            # Check Domain class constructors
            domain_matches = self.domain_constructor_pattern.findall(line)
            for class_name in domain_matches:
                # Extract the constructor parameters to check for this.properties
                constructor_match = re.search(rf'new\s+{re.escape(class_name)}\s*\(([^)]*)\)', line, re.IGNORECASE)
                if constructor_match:
                    constructor_params = constructor_match.group(1).strip()
                    if 'this.properties' not in constructor_params:
                        issues.append(
                            ConstructorIssue(
                                class_name=class_name,
                                line_number=line_num,
                                issue_type="missing_properties",
                                description=f"Domain class constructor missing this.properties parameter: {class_name}",
                                suggested_fix=f"Add this.properties parameter to {class_name} constructor"
                            )
                        )
            
            # Check DAO class constructors
            dao_matches = self.dao_constructor_pattern.findall(line)
            for class_name in dao_matches:
                # Extract the constructor parameters to check for this.properties
                constructor_match = re.search(rf'new\s+{re.escape(class_name)}\s*\(([^)]*)\)', line, re.IGNORECASE)
                if constructor_match:
                    constructor_params = constructor_match.group(1).strip()
                    if 'this.properties' not in constructor_params:
                        issues.append(
                            ConstructorIssue(
                                class_name=class_name,
                                line_number=line_num,
                                issue_type="missing_properties",
                                description=f"DAO class constructor missing this.properties parameter: {class_name}",
                                suggested_fix=f"Add this.properties parameter to {class_name} constructor"
                            )
                        )
            
            # Check for generic constructor pattern violations
            new_pattern = re.compile(r'new\s+(\w+)\s*\(([^)]*)\)', re.IGNORECASE)
            new_matches = new_pattern.findall(line)
            
            for class_name, params in new_matches:
                # Check if it's a framework class that requires specific patterns
                is_framework_class = any(
                    framework_type in class_name.lower() 
                    for framework_types in self.framework_classes.values()
                    for framework_type in framework_types
                )
                
                if is_framework_class and 'properties' not in params.lower():
                    issues.append(
                        ConstructorIssue(
                            class_name=class_name,
                            line_number=line_num,
                            issue_type="pattern_violation",
                            description=f"Framework class constructor should include properties parameter: {class_name}",
                            suggested_fix=f"Add properties parameter to {class_name} constructor"
                        )
                    )
        
        return issues
    
    def _detect_variable_shadowing(
        self, 
        method_body: str, 
        class_fields: List[str], 
        method_parameters: List[str]
    ) -> List[VariableShadowingIssue]:
        """
        Detect variable shadowing between local variables and class fields/method parameters.
        
        Args:
            method_body: The method body to analyze
            class_fields: List of class-level field names
            method_parameters: List of method parameter names
            
        Returns:
            List of variable shadowing issues found
        """
        issues = []
        lines = method_body.split('\n')
        
        # Extract local variable declarations
        local_variables = set()
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            
            # Skip empty lines and comments
            if not line or line.startswith('//') or line.startswith('/*'):
                continue
            
            # Find variable declarations
            var_matches = self.variable_declaration_pattern.findall(line)
            
            for var_type, var_name in var_matches:
                # Check if local variable shadows a class field
                if var_name in class_fields:
                    issues.append(
                        VariableShadowingIssue(
                            local_variable_name=var_name,
                            shadowed_type="class_field",
                            shadowed_name=var_name,
                            suggested_rename=f"{var_name}Local",
                            line_number=line_num
                        )
                    )
                
                # Check if local variable shadows a method parameter
                elif var_name in method_parameters:
                    issues.append(
                        VariableShadowingIssue(
                            local_variable_name=var_name,
                            shadowed_type="method_parameter",
                            shadowed_name=var_name,
                            suggested_rename=f"{var_name}Temp",
                            line_number=line_num
                        )
                    )
                
                local_variables.add(var_name)
        
        return issues
    
    def _validate_method_visibility(
        self, 
        method_body: str, 
        class_registry: Dict[str, Dict[str, Any]]
    ) -> List[MethodVisibilityIssue]:
        """
        Validate method call visibility against Class Registry.
        
        Args:
            method_body: The method body to analyze
            class_registry: Registry of class information with method visibility
            
        Returns:
            List of method visibility issues found
        """
        issues = []
        lines = method_body.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            
            # Skip empty lines and comments
            if not line or line.startswith('//') or line.startswith('/*'):
                continue
            
            # Find method calls
            method_calls = self.method_call_pattern.findall(line)
            
            for object_name, method_name in method_calls:
                # Check if we have registry information for this class
                class_info = class_registry.get(object_name)
                
                if class_info and 'methods' in class_info:
                    method_info = class_info['methods'].get(method_name)
                    
                    if method_info:
                        visibility = method_info.get('visibility', 'public')
                        
                        # Check for private method access (which would cause compilation error)
                        if visibility == 'private':
                            issues.append(
                                MethodVisibilityIssue(
                                    method_call=f"{object_name}.{method_name}()",
                                    called_class=object_name,
                                    visibility_level=visibility,
                                    line_number=line_num,
                                    suggested_fix=f"Use public method or access through public interface"
                                )
                            )
                        
                        # Check for protected method access from different package
                        elif visibility == 'protected':
                            # This is a simplified check - in real implementation,
                            # you'd need package information
                            issues.append(
                                MethodVisibilityIssue(
                                    method_call=f"{object_name}.{method_name}()",
                                    called_class=object_name,
                                    visibility_level=visibility,
                                    line_number=line_num,
                                    suggested_fix=f"Ensure classes are in same package or use public method"
                                )
                            )
        
        return issues
    
    def _extract_method_parameters(self, method_signature: str) -> List[str]:
        """
        Extract parameter names from method signature.
        
        Args:
            method_signature: The method signature
            
        Returns:
            List of parameter names
        """
        parameters = []
        
        # Extract parameter list from signature
        paren_start = method_signature.find('(')
        paren_end = method_signature.rfind(')')
        
        if paren_start != -1 and paren_end != -1:
            param_str = method_signature[paren_start + 1:paren_end].strip()
            
            if param_str:
                # Split by comma and extract parameter names
                param_parts = param_str.split(',')
                
                for param in param_parts:
                    param = param.strip()
                    # Parameter format: "Type paramName" or "final Type paramName"
                    parts = param.split()
                    if len(parts) >= 2:
                        # Last part is the parameter name
                        parameters.append(parts[-1])
        
        return parameters
    
    def _validate_logger_class_name(self, full_class_code: str) -> List['LoggerClassNameIssue']:
        """
        Validate that logger initialization uses the correct class name.
        
        This catches errors where LoggerFactory.getLogger(WrongClass.class) is used
        instead of LoggerFactory.getLogger(ActualClass.class).
        
        Args:
            full_class_code: Full Java class source code
            
        Returns:
            List of logger class name issues found
        """
        issues = []
        
        # Extract actual class name from class declaration
        class_match = self.class_declaration_pattern.search(full_class_code)
        if not class_match:
            # No class declaration found - skip validation
            return issues
        
        actual_class_name = class_match.group(1)
        lines = full_class_code.split('\n')
        
        # Find all logger initializations
        for line_num, line in enumerate(lines, 1):
            line_stripped = line.strip()
            
            # Skip comments
            if line_stripped.startswith('//') or line_stripped.startswith('/*'):
                continue
            
            # Find logger initialization pattern
            logger_matches = self.logger_pattern.finditer(line)
            
            for match in logger_matches:
                logger_class_name = match.group(1)
                
                # Check if logger class name matches actual class name
                if logger_class_name != actual_class_name:
                    issues.append(
                        LoggerClassNameIssue(
                            actual_class_name=actual_class_name,
                            logger_class_name=logger_class_name,
                            line_number=line_num,
                            suggested_fix=f"Change LoggerFactory.getLogger({logger_class_name}.class) to LoggerFactory.getLogger({actual_class_name}.class)"
                        )
                    )
        
        return issues
    
    def categorize_errors(
        self, 
        syntax_errors: List[SyntaxError],
        constructor_issues: List[ConstructorIssue],
        shadowing_issues: List[VariableShadowingIssue],
        visibility_issues: List[MethodVisibilityIssue],
        logger_issues: List['LoggerClassNameIssue'] = None
    ) -> List[str]:
        """
        Categorize validation errors by type.
        
        Args:
            syntax_errors: List of syntax errors
            constructor_issues: List of constructor issues
            shadowing_issues: List of shadowing issues
            visibility_issues: List of visibility issues
            logger_issues: List of logger class name issues
            
        Returns:
            List of error category names
        """
        categories = []
        
        if syntax_errors:
            categories.append('syntax')
        
        if constructor_issues:
            categories.append('constructor')
        
        if shadowing_issues:
            categories.append('shadowing')
        
        if visibility_issues:
            categories.append('logic')
        
        if logger_issues:
            categories.append('logger')
        
        return categories