"""
Java Syntax Validator

Validates Java source code syntax using basic pattern matching.
For full validation, use JavaParser or javac, but this provides basic checks.
"""

from __future__ import annotations

import re
from typing import Dict, Any, List, Tuple, Optional


class JavaSyntaxValidator:
    """Basic Java syntax validator"""
    
    def __init__(self):
        self.errors: List[str] = []
        self.warnings: List[str] = []
    
    def validate(self, java_code: str, file_path: str = "") -> Tuple[bool, List[str], List[str]]:
        """
        Validate Java source code syntax.
        
        Args:
            java_code: Java source code to validate
            file_path: Optional file path for error reporting
            
        Returns:
            Tuple of (is_valid, errors, warnings)
        """
        self.errors = []
        self.warnings = []
        
        if not java_code or not java_code.strip():
            self.errors.append("Java code is empty")
            return False, self.errors, self.warnings
        
        # Check for balanced braces
        if not self._check_balanced_braces(java_code):
            self.errors.append("Unbalanced braces { }")
        
        # Check for balanced parentheses
        if not self._check_balanced_parentheses(java_code):
            self.errors.append("Unbalanced parentheses ( )")
        
        # Check for balanced brackets
        if not self._check_balanced_brackets(java_code):
            self.errors.append("Unbalanced brackets [ ]")
        
        # Check for package declaration
        if not re.search(r'^\s*package\s+\S+\s*;', java_code, re.MULTILINE):
            self.warnings.append("No package declaration found")
        
        # Check for class, enum, or interface declaration
        if not re.search(r'(public\s+)?(abstract\s+)?(final\s+)?(class|enum|interface)\s+\w+', java_code):
            self.errors.append("No class, enum, or interface declaration found")
        
        # Check for semicolons in method declarations (basic check)
        method_decls = re.findall(r'public\s+\w+\s+\w+\s*\([^)]*\)\s*\{', java_code)
        for method in method_decls:
            if not method.strip().endswith('{'):
                self.warnings.append(f"Method declaration may be malformed: {method[:50]}")
        
        # Check for unmatched string literals
        if not self._check_string_literals(java_code):
            self.errors.append("Unmatched string literals (quotes)")
        
        # Check for basic import syntax
        imports = re.findall(r'^\s*import\s+', java_code, re.MULTILINE)
        for imp in imports:
            if not re.search(r'import\s+[\w.]+(\.[*])?\s*;', java_code):
                self.warnings.append("Malformed import statement")
        
        return len(self.errors) == 0, self.errors, self.warnings
    
    def _check_balanced_braces(self, code: str) -> bool:
        """Check if braces are balanced"""
        count = 0
        in_string = False
        string_char = None
        
        for char in code:
            if char in ['"', "'"] and (not in_string or char == string_char):
                in_string = not in_string
                string_char = char if in_string else None
                continue
            
            if not in_string:
                if char == '{':
                    count += 1
                elif char == '}':
                    count -= 1
                    if count < 0:
                        return False
        
        return count == 0
    
    def _check_balanced_parentheses(self, code: str) -> bool:
        """Check if parentheses are balanced"""
        count = 0
        in_string = False
        string_char = None
        
        for char in code:
            if char in ['"', "'"] and (not in_string or char == string_char):
                in_string = not in_string
                string_char = char if in_string else None
                continue
            
            if not in_string:
                if char == '(':
                    count += 1
                elif char == ')':
                    count -= 1
                    if count < 0:
                        return False
        
        return count == 0
    
    def _check_balanced_brackets(self, code: str) -> bool:
        """Check if brackets are balanced"""
        count = 0
        in_string = False
        string_char = None
        
        for char in code:
            if char in ['"', "'"] and (not in_string or char == string_char):
                in_string = not in_string
                string_char = char if in_string else None
                continue
            
            if not in_string:
                if char == '[':
                    count += 1
                elif char == ']':
                    count -= 1
                    if count < 0:
                        return False
        
        return count == 0
    
    def _check_string_literals(self, code: str) -> bool:
        """Check if string literals are properly closed"""
        in_string = False
        string_char = None
        escape_next = False
        
        for char in code:
            if escape_next:
                escape_next = False
                continue
            
            if char == '\\':
                escape_next = True
                continue
            
            if char in ['"', "'"]:
                if not in_string:
                    in_string = True
                    string_char = char
                elif char == string_char:
                    in_string = False
                    string_char = None
        
        return not in_string


def validate_java_file(java_code: str, file_path: str = "") -> Tuple[bool, List[str], List[str]]:
    """
    Validate Java source code.
    
    Args:
        java_code: Java source code
        file_path: Optional file path
        
    Returns:
        Tuple of (is_valid, errors, warnings)
    """
    validator = JavaSyntaxValidator()
    return validator.validate(java_code, file_path)

