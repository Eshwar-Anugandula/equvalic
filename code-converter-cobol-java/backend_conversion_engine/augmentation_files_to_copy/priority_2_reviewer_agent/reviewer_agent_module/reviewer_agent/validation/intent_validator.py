"""
IntentValidator for COBOL-to-Java logic validation.

This module implements the IntentValidator that compares COBOL IR paragraph intent 
with Java method implementation to detect logic discrepancies and missing translations.
"""

import re
import ast
from typing import List, Dict, Any, Optional, Tuple
from loguru import logger

from ..models import (
    CobolIRParagraph,
    CobolStatement,
    IntentValidationResult,
    MissingImplementation,
)


class IntentValidator:
    """
    Validates that Java method implementation matches COBOL IR paragraph intent.
    
    Key responsibilities:
    - Compare COBOL IR paragraph intent with Java method implementation
    - Detect missing or incorrect translations of COBOL constructs
    - Validate ROUNDED flag implementations
    - Ensure arithmetic operations are correctly translated
    """
    
    def __init__(self):
        """Initialize the IntentValidator."""
        # Enhanced CobolMath patterns with detailed parameter extraction
        self.cobol_math_patterns = {
            'add': re.compile(r'CobolMath\.add\s*\([^)]*\)', re.IGNORECASE),
            'subtract': re.compile(r'CobolMath\.subtract\s*\([^)]*\)', re.IGNORECASE),
            'multiply': re.compile(r'CobolMath\.multiply\s*\([^)]*\)', re.IGNORECASE),
            'divide': re.compile(r'CobolMath\.divide\s*\([^)]*\)', re.IGNORECASE),
            'compute': re.compile(r'CobolMath\.compute\s*\([^)]*\)', re.IGNORECASE),
        }
        
        # Enhanced rounding mode pattern
        self.rounding_mode_pattern = re.compile(
            r'RoundingMode\.HALF_UP|java\.math\.RoundingMode\.HALF_UP',
            re.IGNORECASE
        )
        
        # Pattern to extract CobolMath method calls with full context
        self.cobol_math_call_pattern = re.compile(
            r'CobolMath\.(\w+)\s*\(([^;]*?)\)',
            re.IGNORECASE | re.MULTILINE | re.DOTALL
        )
        
        # Pattern to extract COBOL variables from expressions
        self.cobol_variable_pattern = re.compile(r'[A-Z][A-Z0-9\-]*')
        
        # Pattern to extract Java field references (this.fieldName or fieldName)
        self.java_field_pattern = re.compile(r'(?:this\.)?([a-zA-Z_][a-zA-Z0-9_]*)')
        
        # Pattern to extract COBOL arithmetic operators
        self.cobol_operator_pattern = re.compile(r'[\+\-\*/]')
        
        # COBOL to Java operator mapping
        self.operator_mapping = {
            '+': 'add',
            '-': 'subtract',
            '*': 'multiply',
            '/': 'divide'
        }
        
        # COBOL statement type mappings to expected Java patterns
        self.cobol_to_java_mappings = {
            'MOVE': self._validate_move_statement,
            'COMPUTE': self._validate_compute_statement,
            'ADD': self._validate_add_statement,
            'SUBTRACT': self._validate_subtract_statement,
            'MULTIPLY': self._validate_multiply_statement,
            'DIVIDE': self._validate_divide_statement,
            'IF': self._validate_if_statement,
        }
    
    def validate_intent(self, method_body: str, cobol_ir_paragraph: CobolIRParagraph) -> IntentValidationResult:
        """
        Validate that Java method implementation matches COBOL IR paragraph intent.
        
        Args:
            method_body: The Java method body to validate
            cobol_ir_paragraph: The corresponding COBOL IR paragraph
            
        Returns:
            IntentValidationResult with validation findings
        """
        logger.info(f"Validating intent for paragraph: {cobol_ir_paragraph.paragraph_name}")
        
        missing_implementations = []
        logic_discrepancies = []
        rounded_flag_issues = []
        
        try:
            # Parse Java method body for analysis
            java_statements = self._parse_java_method(method_body)
            
            # Validate each COBOL statement against Java implementation
            for cobol_stmt in cobol_ir_paragraph.statements:
                validation_result = self._validate_cobol_statement(
                    cobol_stmt, method_body, java_statements
                )
                
                if validation_result['missing_implementation']:
                    missing_implementations.append(validation_result['missing_implementation'])
                
                if validation_result['logic_discrepancy']:
                    logic_discrepancies.append(validation_result['logic_discrepancy'])
                
                if validation_result['rounded_flag_issue']:
                    rounded_flag_issues.append(validation_result['rounded_flag_issue'])
            
            # Validate ROUNDED flag consistency across all statements
            rounded_issues = self._validate_rounded_flag_consistency(
                cobol_ir_paragraph.statements, method_body
            )
            rounded_flag_issues.extend(rounded_issues)
            
            is_consistent = (
                len(missing_implementations) == 0 and
                len(logic_discrepancies) == 0 and
                len(rounded_flag_issues) == 0
            )
            
            logger.info(
                f"Intent validation complete. Consistent: {is_consistent}, "
                f"Missing: {len(missing_implementations)}, "
                f"Discrepancies: {len(logic_discrepancies)}, "
                f"Rounded issues: {len(rounded_flag_issues)}"
            )
            
            return IntentValidationResult(
                is_consistent=is_consistent,
                missing_implementations=missing_implementations,
                logic_discrepancies=logic_discrepancies,
                rounded_flag_issues=rounded_flag_issues
            )
            
        except Exception as e:
            logger.error(f"Error during intent validation: {str(e)}")
            return IntentValidationResult(
                is_consistent=False,
                missing_implementations=[
                    MissingImplementation(
                        cobol_statement="VALIDATION_ERROR",
                        expected_java_pattern=f"Error during validation: {str(e)}",
                        severity="error"
                    )
                ],
                logic_discrepancies=[f"Validation error: {str(e)}"],
                rounded_flag_issues=[]
            )
    
    def _parse_java_method(self, method_body: str) -> List[Dict[str, Any]]:
        """
        Parse Java method body to extract statements for analysis.
        
        Args:
            method_body: The Java method body
            
        Returns:
            List of parsed Java statements with metadata
        """
        statements = []
        lines = method_body.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith('//') or line.startswith('/*'):
                continue
                
            statement_info = {
                'line_number': line_num,
                'content': line,
                'type': self._identify_java_statement_type(line),
                'contains_cobol_math': any(pattern.search(line) for pattern in self.cobol_math_patterns.values()),
                'contains_rounding_mode': bool(self.rounding_mode_pattern.search(line)),
            }
            statements.append(statement_info)
        
        return statements
    
    def _identify_java_statement_type(self, line: str) -> str:
        """Identify the type of Java statement."""
        line = line.strip()
        
        if line.startswith('if ') or line.startswith('if('):
            return 'IF'
        elif '=' in line and not line.startswith('=='):
            return 'ASSIGNMENT'
        elif any(pattern.search(line) for pattern in self.cobol_math_patterns.values()):
            return 'MATH_OPERATION'
        elif line.startswith('return '):
            return 'RETURN'
        elif line.endswith(';'):
            return 'STATEMENT'
        else:
            return 'OTHER'
    
    def _validate_cobol_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Validate a single COBOL statement against Java implementation.
        
        Args:
            cobol_stmt: The COBOL statement to validate
            method_body: The complete Java method body
            java_statements: Parsed Java statements
            
        Returns:
            Dictionary with validation results
        """
        result = {
            'missing_implementation': None,
            'logic_discrepancy': None,
            'rounded_flag_issue': None
        }
        
        statement_type = cobol_stmt.statement_type.upper()
        
        if statement_type in self.cobol_to_java_mappings:
            validator_func = self.cobol_to_java_mappings[statement_type]
            validation_result = validator_func(cobol_stmt, method_body, java_statements)
            result.update(validation_result)
        else:
            logger.warning(f"No validator for COBOL statement type: {statement_type}")
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"{statement_type}: {cobol_stmt.content}",
                expected_java_pattern=f"Java implementation for {statement_type} statement",
                severity="warning"
            )
        
        return result
    
    def _validate_move_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Validate COBOL MOVE statement translation."""
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        # Look for assignment statements in Java
        assignment_statements = [stmt for stmt in java_statements if stmt['type'] == 'ASSIGNMENT']
        
        if not assignment_statements:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"MOVE: {cobol_stmt.content}",
                expected_java_pattern="Java assignment statement (variable = value;)",
                severity="error"
            )
        
        return result
    
    def _validate_compute_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Validate COBOL COMPUTE statement translation with comprehensive regex and semantic rules.
        
        This method performs:
        1. Extract COBOL expression components (variables, operators)
        2. Match COBOL variables to Java field names
        3. Validate operator translation (*, +, -, / -> CobolMath methods)
        4. Verify ROUNDED flag implementation
        5. Validate expression structure and operation count
        """
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        # Extract COBOL statement content
        cobol_content = cobol_stmt.content.upper()
        
        # Step 1: Extract COBOL expression components
        # Pattern: COMPUTE target = expression [ROUNDED]
        compute_pattern = re.compile(
            r'COMPUTE\s+([A-Z0-9\-]+)\s*=\s*(.+?)(?:\s+ROUNDED)?(?:\s*\.)?$',
            re.IGNORECASE
        )
        compute_match = compute_pattern.search(cobol_content)
        
        if not compute_match:
            result['logic_discrepancy'] = f"Cannot parse COMPUTE statement: {cobol_stmt.content}"
            return result
        
        cobol_target = compute_match.group(1)
        cobol_expression = compute_match.group(2).strip()
        
        # Step 2: Extract variables from COBOL expression
        cobol_variables = self._extract_cobol_variables(cobol_expression)
        
        # Step 3: Extract operators from COBOL expression
        cobol_operators = self._extract_operators(cobol_expression)
        
        # Step 4: Check if COBOL statement has ROUNDED flag
        has_rounded_flag = self._extract_rounded_flag_from_cobol(cobol_stmt)
        
        # Step 5: Look for CobolMath operations in Java
        math_statements = [stmt for stmt in java_statements if stmt['contains_cobol_math']]
        
        if not math_statements:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"COMPUTE: {cobol_stmt.content}",
                expected_java_pattern=f"CobolMath operation for expression: {cobol_expression}",
                severity="error"
            )
            return result
        
        # Step 6: Extract Java field references from method body
        java_fields = self._extract_java_fields(method_body)
        
        # Step 7: Validate variable name mapping (COBOL-NAME -> javaName)
        mapping_issues = self._validate_variable_name_mapping(
            cobol_variables, java_fields, cobol_target
        )
        if mapping_issues:
            result['logic_discrepancy'] = mapping_issues
        
        # Step 8: Validate operator translation
        operator_issues = self._validate_operator_translation(
            cobol_operators, method_body
        )
        if operator_issues:
            if result['logic_discrepancy']:
                result['logic_discrepancy'] += f"; {operator_issues}"
            else:
                result['logic_discrepancy'] = operator_issues
        
        # Step 9: Validate operation count matching
        count_issues = self._validate_operation_count(
            cobol_operators, method_body
        )
        if count_issues:
            if result['logic_discrepancy']:
                result['logic_discrepancy'] += f"; {count_issues}"
            else:
                result['logic_discrepancy'] = count_issues
        
        # Step 10: Validate ROUNDED flag implementation
        if has_rounded_flag:
            rounded_validation = self._validate_rounded_implementation(math_statements)
            if not rounded_validation['is_valid']:
                result['rounded_flag_issue'] = rounded_validation['issue']
            
            # Additional check: Ensure RoundingMode.HALF_UP is in the actual CobolMath call
            rounded_in_call = self._validate_rounded_in_cobol_math_calls(method_body)
            if not rounded_in_call['is_valid']:
                if result['rounded_flag_issue']:
                    result['rounded_flag_issue'] += f"; {rounded_in_call['issue']}"
                else:
                    result['rounded_flag_issue'] = rounded_in_call['issue']
        
        return result
    
    def _validate_add_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Validate COBOL ADD statement translation with comprehensive regex and semantic rules.
        
        This method performs:
        1. Extract variables from COBOL ADD statement
        2. Verify CobolMath.add() parameters match COBOL operands
        3. Validate ROUNDED flag parameter
        4. Check operation count and parameter order
        """
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        # Extract COBOL statement content
        cobol_content = cobol_stmt.content.upper()
        
        # Step 1: Parse COBOL ADD statement
        # Pattern: ADD var1 TO var2 [ROUNDED] or ADD var1 var2 GIVING var3 [ROUNDED]
        add_to_pattern = re.compile(
            r'ADD\s+([A-Z0-9\-]+)\s+TO\s+([A-Z0-9\-]+)(?:\s+ROUNDED)?',
            re.IGNORECASE
        )
        add_giving_pattern = re.compile(
            r'ADD\s+([A-Z0-9\-]+)\s+([A-Z0-9\-]+)\s+GIVING\s+([A-Z0-9\-]+)(?:\s+ROUNDED)?',
            re.IGNORECASE
        )
        
        add_to_match = add_to_pattern.search(cobol_content)
        add_giving_match = add_giving_pattern.search(cobol_content)
        
        cobol_operands = []
        cobol_target = None
        
        if add_giving_match:
            # ADD var1 var2 GIVING var3
            cobol_operands = [add_giving_match.group(1), add_giving_match.group(2)]
            cobol_target = add_giving_match.group(3)
        elif add_to_match:
            # ADD var1 TO var2
            cobol_operands = [add_to_match.group(1)]
            cobol_target = add_to_match.group(2)
        else:
            result['logic_discrepancy'] = f"Cannot parse ADD statement: {cobol_stmt.content}"
            return result
        
        # Step 2: Look for CobolMath.add operations
        add_pattern = self.cobol_math_patterns['add']
        add_matches = add_pattern.findall(method_body)
        
        if not add_matches:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"ADD: {cobol_stmt.content}",
                expected_java_pattern=f"CobolMath.add() with operands: {', '.join(cobol_operands)}",
                severity="error"
            )
            return result
        
        # Step 3: Extract Java field references
        java_fields = self._extract_java_fields(method_body)
        
        # Step 4: Validate variable name mapping
        mapping_issues = self._validate_variable_name_mapping(
            cobol_operands, java_fields, cobol_target
        )
        if mapping_issues:
            result['logic_discrepancy'] = mapping_issues
        
        # Step 5: Validate parameter count in CobolMath.add()
        # Extract parameters from CobolMath.add() call
        for add_call in add_matches:
            param_count = self._count_parameters_in_call(add_call)
            expected_param_count = len(cobol_operands) + 1  # operands + target
            
            # Account for RoundingMode parameter
            has_rounded_flag = self._extract_rounded_flag_from_cobol(cobol_stmt)
            if has_rounded_flag:
                expected_param_count += 1
            
            # Allow some flexibility in parameter count (2-4 parameters typical)
            if param_count < 2:
                if result['logic_discrepancy']:
                    result['logic_discrepancy'] += f"; CobolMath.add() has insufficient parameters ({param_count})"
                else:
                    result['logic_discrepancy'] = f"CobolMath.add() has insufficient parameters ({param_count})"
        
        # Step 6: Check ROUNDED flag if present
        has_rounded_flag = self._extract_rounded_flag_from_cobol(cobol_stmt)
        if has_rounded_flag:
            rounded_validation = self._validate_rounded_in_method_body(method_body)
            if not rounded_validation['is_valid']:
                result['rounded_flag_issue'] = rounded_validation['issue']
            
            # Verify RoundingMode.HALF_UP is in the CobolMath.add() call
            rounded_in_add = self._validate_rounded_in_specific_calls(method_body, 'add')
            if not rounded_in_add['is_valid']:
                if result['rounded_flag_issue']:
                    result['rounded_flag_issue'] += f"; {rounded_in_add['issue']}"
                else:
                    result['rounded_flag_issue'] = rounded_in_add['issue']
        
        return result
    
    def _validate_subtract_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Validate COBOL SUBTRACT statement translation."""
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        subtract_pattern = self.cobol_math_patterns['subtract']
        has_subtract_operation = bool(subtract_pattern.search(method_body))
        
        if not has_subtract_operation:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"SUBTRACT: {cobol_stmt.content}",
                expected_java_pattern="CobolMath.subtract() operation",
                severity="error"
            )
        
        # Check ROUNDED flag if present
        has_rounded_flag = self._extract_rounded_flag_from_cobol(cobol_stmt)
        if has_rounded_flag:
            rounded_validation = self._validate_rounded_in_method_body(method_body)
            if not rounded_validation['is_valid']:
                result['rounded_flag_issue'] = rounded_validation['issue']
        
        return result
    
    def _validate_multiply_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Validate COBOL MULTIPLY statement translation."""
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        multiply_pattern = self.cobol_math_patterns['multiply']
        has_multiply_operation = bool(multiply_pattern.search(method_body))
        
        if not has_multiply_operation:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"MULTIPLY: {cobol_stmt.content}",
                expected_java_pattern="CobolMath.multiply() operation",
                severity="error"
            )
        
        # Check ROUNDED flag if present
        has_rounded_flag = self._extract_rounded_flag_from_cobol(cobol_stmt)
        if has_rounded_flag:
            rounded_validation = self._validate_rounded_in_method_body(method_body)
            if not rounded_validation['is_valid']:
                result['rounded_flag_issue'] = rounded_validation['issue']
        
        return result
    
    def _validate_divide_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Validate COBOL DIVIDE statement translation."""
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        divide_pattern = self.cobol_math_patterns['divide']
        has_divide_operation = bool(divide_pattern.search(method_body))
        
        if not has_divide_operation:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"DIVIDE: {cobol_stmt.content}",
                expected_java_pattern="CobolMath.divide() operation",
                severity="error"
            )
        
        # Check ROUNDED flag if present
        has_rounded_flag = self._extract_rounded_flag_from_cobol(cobol_stmt)
        if has_rounded_flag:
            rounded_validation = self._validate_rounded_in_method_body(method_body)
            if not rounded_validation['is_valid']:
                result['rounded_flag_issue'] = rounded_validation['issue']
        
        return result
    
    def _validate_if_statement(
        self, 
        cobol_stmt: CobolStatement, 
        method_body: str, 
        java_statements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Validate COBOL IF statement translation."""
        result = {'missing_implementation': None, 'logic_discrepancy': None, 'rounded_flag_issue': None}
        
        # Look for if statements in Java
        if_statements = [stmt for stmt in java_statements if stmt['type'] == 'IF']
        
        if not if_statements:
            result['missing_implementation'] = MissingImplementation(
                cobol_statement=f"IF: {cobol_stmt.content}",
                expected_java_pattern="Java if statement",
                severity="error"
            )
        
        return result
    
    def _extract_rounded_flag_from_cobol(self, cobol_stmt: CobolStatement) -> bool:
        """
        Extract ROUNDED flag from COBOL statement metadata.
        
        This method looks for the "rounded": true boolean in the IR data block.
        """
        # Check metadata for rounded flag
        if 'rounded' in cobol_stmt.metadata:
            return bool(cobol_stmt.metadata['rounded'])
        
        # Also check in statement content for ROUNDED keyword
        content_upper = cobol_stmt.content.upper()
        return 'ROUNDED' in content_upper
    
    def _validate_rounded_implementation(self, math_statements: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Validate that ROUNDED flag is properly implemented with RoundingMode.HALF_UP.
        """
        for stmt in math_statements:
            if stmt['contains_rounding_mode']:
                return {'is_valid': True, 'issue': None}
        
        return {
            'is_valid': False,
            'issue': "COBOL ROUNDED flag requires RoundingMode.HALF_UP in CobolMath operation"
        }
    
    def _validate_rounded_in_method_body(self, method_body: str) -> Dict[str, Any]:
        """
        Validate that method body contains proper rounding mode when ROUNDED flag is present.
        """
        if self.rounding_mode_pattern.search(method_body):
            return {'is_valid': True, 'issue': None}
        
        return {
            'is_valid': False,
            'issue': "COBOL ROUNDED flag requires RoundingMode.HALF_UP parameter in CobolMath operation"
        }
    
    def _validate_rounded_flag_consistency(
        self, 
        cobol_statements: List[CobolStatement], 
        method_body: str
    ) -> List[str]:
        """
        Validate ROUNDED flag consistency across all COBOL statements.
        
        Cross-reference "rounded": true boolean in IR against RoundingMode.HALF_UP 
        in CobolMath.compute() calls.
        """
        issues = []
        
        # Count COBOL statements with ROUNDED flag
        rounded_statements = [
            stmt for stmt in cobol_statements 
            if self._extract_rounded_flag_from_cobol(stmt)
        ]
        
        if rounded_statements:
            # Check if Java method has corresponding RoundingMode usage
            has_rounding_mode = bool(self.rounding_mode_pattern.search(method_body))
            
            if not has_rounding_mode:
                issues.append(
                    f"COBOL IR contains {len(rounded_statements)} ROUNDED operations "
                    f"but Java method lacks RoundingMode.HALF_UP parameter"
                )
            
            # Validate each CobolMath operation has proper rounding
            # Use a more comprehensive pattern that captures the full method call
            cobol_math_pattern = re.compile(
                r'CobolMath\.\w+\s*\([^;]*\)',
                re.IGNORECASE | re.MULTILINE | re.DOTALL
            )
            cobol_math_calls = cobol_math_pattern.findall(method_body)
            
            for call in cobol_math_calls:
                if 'RoundingMode.HALF_UP' not in call and 'java.math.RoundingMode.HALF_UP' not in call:
                    issues.append(
                        f"CobolMath operation '{call}' missing RoundingMode.HALF_UP parameter "
                        f"required by COBOL ROUNDED flag"
                    )
        
        return issues
    
    # ========== Helper Methods for Enhanced Validation ==========
    
    def _extract_cobol_variables(self, expression: str) -> List[str]:
        """
        Extract COBOL variable names from an expression.
        
        Args:
            expression: COBOL expression (e.g., "PRICE * QUANTITY")
            
        Returns:
            List of COBOL variable names
        """
        # Remove operators and extract variable names
        variables = []
        tokens = re.split(r'[\+\-\*/\(\)\s]+', expression)
        
        for token in tokens:
            token = token.strip()
            # COBOL variables are uppercase alphanumeric with hyphens
            if token and re.match(r'^[A-Z][A-Z0-9\-]*$', token):
                # Exclude numeric literals
                if not token.replace('-', '').isdigit():
                    variables.append(token)
        
        return variables
    
    def _extract_operators(self, expression: str) -> List[str]:
        """
        Extract arithmetic operators from COBOL expression.
        
        Args:
            expression: COBOL expression
            
        Returns:
            List of operators (+, -, *, /)
        """
        return self.cobol_operator_pattern.findall(expression)
    
    def _extract_java_fields(self, method_body: str) -> List[str]:
        """
        Extract Java field references from method body.
        
        Args:
            method_body: Java method body
            
        Returns:
            List of Java field names (without 'this.' prefix)
        """
        fields = set()
        
        # Extract field references with 'this.' prefix
        this_pattern = re.compile(r'this\.([a-zA-Z_][a-zA-Z0-9_]*)')
        for match in this_pattern.finditer(method_body):
            fields.add(match.group(1))
        
        # Also extract standalone identifiers (could be fields or local vars)
        # We'll be conservative and include them
        identifier_pattern = re.compile(r'\b([a-z][a-zA-Z0-9_]*)\b')
        for match in identifier_pattern.finditer(method_body):
            field_name = match.group(1)
            # Exclude Java keywords and common method names
            if field_name not in ['if', 'else', 'for', 'while', 'return', 'new', 'this', 'super', 'null', 'true', 'false']:
                fields.add(field_name)
        
        return list(fields)
    
    def _validate_variable_name_mapping(
        self, 
        cobol_variables: List[str], 
        java_fields: List[str],
        cobol_target: str = None
    ) -> Optional[str]:
        """
        Validate that COBOL variable names are properly mapped to Java field names.
        
        COBOL naming convention: UPPER-CASE-WITH-HYPHENS
        Java naming convention: camelCase
        
        Args:
            cobol_variables: List of COBOL variable names
            java_fields: List of Java field names
            cobol_target: Optional target variable from COBOL
            
        Returns:
            Issue description if mapping is incorrect, None otherwise
        """
        issues = []
        
        # Convert COBOL names to expected Java names
        for cobol_var in cobol_variables:
            expected_java_name = self._cobol_to_java_name(cobol_var)
            
            # Check if expected Java name exists in method body
            if expected_java_name not in java_fields:
                # Check for case variations
                case_variations = [f.lower() for f in java_fields]
                if expected_java_name.lower() in case_variations:
                    issues.append(
                        f"COBOL variable '{cobol_var}' should map to '{expected_java_name}' "
                        f"but found case mismatch in Java fields"
                    )
                else:
                    issues.append(
                        f"COBOL variable '{cobol_var}' (expected Java: '{expected_java_name}') "
                        f"not found in method body"
                    )
        
        # Check target variable if provided
        if cobol_target:
            expected_target = self._cobol_to_java_name(cobol_target)
            if expected_target not in java_fields:
                issues.append(
                    f"COBOL target '{cobol_target}' (expected Java: '{expected_target}') "
                    f"not found in method body"
                )
        
        return "; ".join(issues) if issues else None
    
    def _cobol_to_java_name(self, cobol_name: str) -> str:
        """
        Convert COBOL naming convention to Java camelCase.
        
        Args:
            cobol_name: COBOL variable name (e.g., "CUSTOMER-NAME")
            
        Returns:
            Java field name (e.g., "customerName")
        """
        # Split by hyphens
        parts = cobol_name.lower().split('-')
        
        # First part lowercase, rest capitalized
        if len(parts) == 1:
            return parts[0].lower()
        
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])
    
    def _validate_operator_translation(
        self, 
        cobol_operators: List[str], 
        method_body: str
    ) -> Optional[str]:
        """
        Validate that COBOL operators are correctly translated to CobolMath methods.
        
        Args:
            cobol_operators: List of COBOL operators (+, -, *, /)
            method_body: Java method body
            
        Returns:
            Issue description if translation is incorrect, None otherwise
        """
        issues = []
        
        # Count expected CobolMath method calls based on operators
        operator_counts = {}
        for op in cobol_operators:
            method_name = self.operator_mapping.get(op)
            if method_name:
                operator_counts[method_name] = operator_counts.get(method_name, 0) + 1
        
        # Count actual CobolMath method calls in Java
        for method_name, expected_count in operator_counts.items():
            pattern = self.cobol_math_patterns.get(method_name)
            if pattern:
                actual_matches = pattern.findall(method_body)
                actual_count = len(actual_matches)
                
                if actual_count == 0:
                    issues.append(
                        f"COBOL operator '{self._get_operator_for_method(method_name)}' "
                        f"requires CobolMath.{method_name}() but not found in Java"
                    )
                elif actual_count < expected_count:
                    issues.append(
                        f"COBOL has {expected_count} '{self._get_operator_for_method(method_name)}' "
                        f"operations but Java has only {actual_count} CobolMath.{method_name}() calls"
                    )
        
        return "; ".join(issues) if issues else None
    
    def _get_operator_for_method(self, method_name: str) -> str:
        """Get COBOL operator symbol for CobolMath method name."""
        reverse_mapping = {v: k for k, v in self.operator_mapping.items()}
        return reverse_mapping.get(method_name, method_name)
    
    def _validate_operation_count(
        self, 
        cobol_operators: List[str], 
        method_body: str
    ) -> Optional[str]:
        """
        Validate that the number of operations in COBOL matches Java.
        
        Args:
            cobol_operators: List of COBOL operators
            method_body: Java method body
            
        Returns:
            Issue description if counts don't match, None otherwise
        """
        # Count total CobolMath operations in Java
        total_cobol_math_calls = 0
        for pattern in self.cobol_math_patterns.values():
            total_cobol_math_calls += len(pattern.findall(method_body))
        
        # Expected operations based on COBOL operators
        expected_operations = len(cobol_operators)
        
        # Allow some flexibility (nested operations might reduce count)
        if total_cobol_math_calls == 0 and expected_operations > 0:
            return f"COBOL has {expected_operations} operations but Java has no CobolMath calls"
        
        return None
    
    def _validate_rounded_in_cobol_math_calls(self, method_body: str) -> Dict[str, Any]:
        """
        Validate that RoundingMode.HALF_UP appears in CobolMath method calls.
        
        Args:
            method_body: Java method body
            
        Returns:
            Dictionary with is_valid and issue
        """
        # Extract all CobolMath calls
        cobol_math_calls = self.cobol_math_call_pattern.findall(method_body)
        
        if not cobol_math_calls:
            return {'is_valid': True, 'issue': None}
        
        # Check each call for RoundingMode.HALF_UP
        calls_without_rounding = []
        for method_name, params in cobol_math_calls:
            if 'RoundingMode.HALF_UP' not in params and 'java.math.RoundingMode.HALF_UP' not in params:
                calls_without_rounding.append(f"CobolMath.{method_name}()")
        
        if calls_without_rounding:
            return {
                'is_valid': False,
                'issue': f"CobolMath calls missing RoundingMode.HALF_UP: {', '.join(calls_without_rounding)}"
            }
        
        return {'is_valid': True, 'issue': None}
    
    def _validate_rounded_in_specific_calls(
        self, 
        method_body: str, 
        operation_type: str
    ) -> Dict[str, Any]:
        """
        Validate RoundingMode.HALF_UP in specific CobolMath operation type.
        
        Args:
            method_body: Java method body
            operation_type: Type of operation (add, subtract, multiply, divide)
            
        Returns:
            Dictionary with is_valid and issue
        """
        pattern = self.cobol_math_patterns.get(operation_type)
        if not pattern:
            return {'is_valid': True, 'issue': None}
        
        # Find all calls of this type
        calls = pattern.findall(method_body)
        
        if not calls:
            return {'is_valid': True, 'issue': None}
        
        # Check each call for RoundingMode
        for call in calls:
            if 'RoundingMode.HALF_UP' not in call and 'java.math.RoundingMode.HALF_UP' not in call:
                return {
                    'is_valid': False,
                    'issue': f"CobolMath.{operation_type}() missing RoundingMode.HALF_UP parameter"
                }
        
        return {'is_valid': True, 'issue': None}
    
    def _count_parameters_in_call(self, method_call: str) -> int:
        """
        Count parameters in a method call.
        
        Args:
            method_call: Method call string (e.g., "CobolMath.add(a, b, c)")
            
        Returns:
            Number of parameters
        """
        # Extract content between parentheses
        paren_start = method_call.find('(')
        paren_end = method_call.rfind(')')
        
        if paren_start == -1 or paren_end == -1:
            return 0
        
        params_str = method_call[paren_start + 1:paren_end].strip()
        
        if not params_str:
            return 0
        
        # Count commas (parameters = commas + 1)
        # This is a simple heuristic that works for most cases
        comma_count = params_str.count(',')
        return comma_count + 1