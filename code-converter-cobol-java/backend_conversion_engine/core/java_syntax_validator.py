"""
Java Syntax Validator

Validates Java source code syntax using basic pattern matching.
For full validation, use JavaParser or javac, but this provides basic checks.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple


def _strip_java_comments(code: str) -> str:
    """
    Replace // line and /* */ block comments with spaces so brace/paren/bracket
    and naive quote scans are not confused by apostrophes or braces in comments.

    Respects string literals: // and /* inside "..." or '...' are not comments.
    """
    out: List[str] = []
    i = 0
    n = len(code)
    in_line_comment = False
    in_block_comment = False
    in_string = False
    string_char: Optional[str] = None
    escape_next = False

    while i < n:
        c = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if c == "\n":
                in_line_comment = False
                out.append(c)
            else:
                out.append(" ")
            i += 1
            continue

        if in_block_comment:
            if c == "*" and nxt == "/":
                out.append("  ")
                i += 2
                in_block_comment = False
            else:
                out.append(" ")
                i += 1
            continue

        if escape_next:
            out.append(c)
            escape_next = False
            i += 1
            continue

        if in_string:
            out.append(c)
            if c == "\\":
                escape_next = True
                i += 1
                continue
            if c == string_char:
                in_string = False
                string_char = None
            i += 1
            continue

        # Not in string or comment
        if c == "/" and nxt == "/":
            in_line_comment = True
            out.append("  ")
            i += 2
            continue
        if c == "/" and nxt == "*":
            in_block_comment = True
            out.append("  ")
            i += 2
            continue
        if c in ('"', "'"):
            in_string = True
            string_char = c
            out.append(c)
            i += 1
            continue

        out.append(c)
        i += 1

    return "".join(out)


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

        code_for_structure = _strip_java_comments(java_code)
        
        # Check for balanced braces
        if not self._check_balanced_braces(code_for_structure):
            self.errors.append("Unbalanced braces { }")
        
        # Check for balanced parentheses
        if not self._check_balanced_parentheses(code_for_structure):
            self.errors.append("Unbalanced parentheses ( )")
        
        # Check for balanced brackets
        if not self._check_balanced_brackets(code_for_structure):
            self.errors.append("Unbalanced brackets [ ]")
        
        # Check for package declaration
        if not re.search(r'^\s*package\s+\S+\s*;', java_code, re.MULTILINE):
            self.warnings.append("No package declaration found")
        
        # Check for top-level type declaration (class, interface, enum, record)
        has_type = bool(
            re.search(r'(public\s+)?(abstract\s+)?(final\s+)?class\s+\w+', java_code)
            or re.search(r'\b(public\s+)?interface\s+\w+', java_code)
            or re.search(r'\b(public\s+)?enum\s+\w+', java_code)
            or re.search(r'\b(public\s+)?record\s+\w+', java_code)
        )
        if not has_type:
            self.errors.append("No class, interface, enum, or record declaration found")
        
        # Check for semicolons in method declarations (basic check)
        method_decls = re.findall(r'public\s+\w+\s+\w+\s*\([^)]*\)\s*\{', java_code)
        for method in method_decls:
            if not method.strip().endswith('{'):
                self.warnings.append(f"Method declaration may be malformed: {method[:50]}")
        
        # Check for unmatched string literals
        if not self._check_string_literals(code_for_structure):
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

