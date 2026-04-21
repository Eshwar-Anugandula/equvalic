"""
Centralized naming service for COBOL -> Java identifier conversion
Handles kebab-case to camelCase/PascalCase conversion with reserved word handling
"""

import re

JAVA_RESERVED_WORDS = {
    'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch', 'char',
    'class', 'const', 'continue', 'default', 'do', 'double', 'else', 'enum',
    'extends', 'final', 'finally', 'float', 'for', 'goto', 'if', 'implements',
    'import', 'instanceof', 'int', 'interface', 'long', 'native', 'new', 'package',
    'private', 'protected', 'public', 'return', 'short', 'static', 'strictfp',
    'super', 'switch', 'synchronized', 'this', 'throw', 'throws', 'transient',
    'try', 'void', 'volatile', 'while', 'true', 'false', 'null'
}

# Object methods to avoid overriding (would shadow/override Object methods)
# COBOL paragraphs like 3000-FINALIZE must map to doFinalize, not finalize
OBJECT_METHOD_ALTERNATIVES = {
    'finalize': 'doFinalize',
    'clone': 'doClone',  # Optional: COBOL clone paragraph
}


class NamingUtils:
    """Centralized naming service for COBOL -> Java identifier conversion"""
    
    @staticmethod
    def to_pascal_case(cobol_name: str) -> str:
        """
        Converts COBOL-CASE to PascalCase (Classes, Enums)
        
        Examples:
            BANKING-SYSTEM -> BankingSystem
            CUSTOMER-RECORD -> CustomerRecord
            01-MASTER-FILE -> MasterFile
            MAINPROG -> Mainprog
            CALCUTIL -> Calcutil
            CalcutilService -> CalcutilService (already PascalCase, preserved)
        """
        # If already in PascalCase (no hyphens/underscores, starts with uppercase, 
        # has mixed case but NOT all uppercase)
        if '-' not in cobol_name and '_' not in cobol_name:
            has_lower = any(c.islower() for c in cobol_name)
            has_upper = any(c.isupper() for c in cobol_name)
            # Only preserve if it's TRUE mixed case (like "CalcutilService")
            # NOT all uppercase (like "MAINPROG") or all lowercase
            if cobol_name and cobol_name[0].isupper() and has_lower and has_upper:
                return cobol_name  # Already PascalCase, preserve as-is
        
        # Remove leading numbers/hyphens
        clean = re.sub(r'^[0-9-]+', '', cobol_name)
        
        # Split on hyphens and underscores
        parts = re.split(r'[-_]', clean)
        
        # Capitalize each word (first letter uppercase, rest lowercase)
        # Special handling for mixed case words that aren't all-uppercase
        result_parts = []
        for word in parts:
            if word:
                # Check if word is ALL UPPERCASE (COBOL style) or ALL LOWERCASE
                is_all_upper = word.isupper()
                is_all_lower = word.islower()
                
                if is_all_upper or is_all_lower:
                    # Convert to Title Case: MAINPROG -> Mainprog, mainprog -> Mainprog
                    result_parts.append(word.capitalize())
                else:
                    # Mixed case (like "CalcutilService") - preserve, just ensure first is upper
                    result_parts.append(word[0].upper() + word[1:])
        
        return ''.join(result_parts)
    
    @staticmethod
    def to_camel_case(cobol_name: str, for_method: bool = False) -> str:
        """
        Converts COBOL-CASE to camelCase (Methods, Variables)
        
        Examples:
            CALCULATE-INTEREST -> calculateInterest
            ACCOUNT-BALANCE -> accountBalance
            WS-CUSTOMER-ID -> wsCustomerId
            3000-FINALIZE -> doFinalize (when for_method=True, avoids Object.finalize override)
        """
        pascal = NamingUtils.to_pascal_case(cobol_name)
        
        if not pascal:
            return "field"
        
        # Handle acronyms
        if len(pascal) <= 2:
            result = pascal.lower()
        else:
            result = pascal[0].lower() + pascal[1:]
        
        # Bug 7 fix: For method names, avoid overriding Object.finalize(), clone(), etc.
        if for_method and result in OBJECT_METHOD_ALTERNATIVES:
            return OBJECT_METHOD_ALTERNATIVES[result]
        return result

    @staticmethod
    def paragraph_to_method_name(paragraph_name: str) -> str:
        """
        Convert COBOL paragraph name to Java method name.
        Strips numeric prefix (e.g. 3000-), applies camelCase, and avoids
        Object method overrides (finalize -> doFinalize).
        """
        # Strip leading numeric prefix like 1000-, 3000-
        name_without_prefix = re.sub(r'^[0-9]+-', '', paragraph_name)
        if not name_without_prefix:
            return "perform"
        method_name = NamingUtils.to_camel_case(name_without_prefix, for_method=True)
        return method_name
    
    @staticmethod
    def to_snake_case(java_name: str) -> str:
        """
        Converts PascalCase or camelCase to SNAKE_CASE
        
        Examples:
            DailyDiscounts -> DAILY_DISCOUNTS
            CustomerMaster -> CUSTOMER_MASTER
            accountBalance -> ACCOUNT_BALANCE
        """
        # Insert underscore before uppercase letters
        snake = re.sub(r'(?<!^)(?=[A-Z])', '_', java_name)
        return snake.upper()
    
    @staticmethod
    def sanitize(java_name: str) -> str:
        """
        Fixes reserved words and illegal characters
        
        Examples:
            new -> new_
            class -> class_
            123invalid -> invalid123
        """
        # Check if it's a reserved word
        if java_name.lower() in JAVA_RESERVED_WORDS:
            return f"{java_name}_"
        
        # Check if it starts with a number
        if java_name and java_name[0].isdigit():
            numbers = re.match(r'^(\d+)', java_name).group(1)
            rest = java_name[len(numbers):]
            return f"{rest}{numbers}" if rest else f"field{numbers}"
        
        # Remove any remaining illegal characters
        sanitized = re.sub(r'[^a-zA-Z0-9_]', '', java_name)
        
        return sanitized if sanitized else "field"
    
    @staticmethod
    def convert_identifier(cobol_name: str, target_type: str) -> dict:
        """
        Complete conversion with metadata
        
        Args:
            cobol_name: Original COBOL identifier
            target_type: 'class' | 'method' | 'field' | 'constant'
        
        Returns:
            {
                'original': str,
                'java_name': str,
                'strategy': str,
                'is_sanitized': bool
            }
        """
        if target_type == 'class':
            java_name = NamingUtils.to_pascal_case(cobol_name)
        elif target_type == 'constant':
            java_name = cobol_name.replace('-', '_')
        elif target_type == 'method':
            java_name = NamingUtils.paragraph_to_method_name(cobol_name)
        else:  # field
            java_name = NamingUtils.to_camel_case(cobol_name)
        
        original_java_name = java_name
        java_name = NamingUtils.sanitize(java_name)
        is_sanitized = (original_java_name != java_name)
        
        return {
            'original': cobol_name,
            'java_name': java_name,
            'strategy': target_type,
            'is_sanitized': is_sanitized
        }
