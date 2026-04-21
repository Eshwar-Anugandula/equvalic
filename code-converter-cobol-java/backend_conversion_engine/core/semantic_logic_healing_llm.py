#!/usr/bin/env python3
"""
Semantic Logic Healing (Math & Logic) - LLM-Based Semantic Guardian

This module implements an advanced LLM-based system that acts as a semantic guardian
to resolve complex semantic mismatches while preserving COBOL business logic.
The system specializes in handling COMPUTE statements, ROUNDED attributes, and
complex type conversion issues that standard rules cannot safely resolve.

Key Features:
1. Complex Semantic Mismatch Resolution
2. COBOL COMPUTE Logic Cross-referencing
3. ROUNDED Attribute Implementation via CobolMath.compute()
4. Precision-Preserving Type Conversions
5. Business Logic Preservation

The LLM acts as the semantic guardian to ensure that fixes don't break business logic
while resolving complex compilation errors involving mathematical expressions.
"""

import re
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class SemanticComplexity(Enum):
    """Levels of semantic complexity for different error types"""
    SIMPLE = "simple"              # Basic type mismatch
    MODERATE = "moderate"          # Multiple type conversions
    COMPLEX = "complex"            # Nested expressions with ROUNDED
    CRITICAL = "critical"          # Business logic preservation required


@dataclass
class SemanticContext:
    """Semantic context for complex logic healing"""
    cobol_compute_statement: str
    java_expression: str
    rounded_attribute: bool
    variable_types: Dict[str, str]
    precision_requirements: Dict[str, int]
    business_logic_constraints: List[str]
    ir_metadata: Dict[str, Any]


@dataclass
class SemanticHealingResult:
    """Result of semantic logic healing"""
    success: bool
    healed_expression: str
    cobol_math_usage: bool
    rounding_mode_applied: bool
    type_conversions_applied: List[str]
    precision_preserved: bool
    business_logic_validated: bool
    confidence_score: float
    reasoning: str
    error_message: str = ""


class SemanticLogicHealer:
    """
    LLM-Based Semantic Guardian for Complex Logic Healing
    
    Acts as a semantic guardian that resolves complex semantic mismatches while
    preserving COBOL business logic. Specializes in COMPUTE statements, ROUNDED
    attributes, and precision-preserving type conversions.
    
    Key Responsibilities:
    1. Cross-reference Java expressions against COBOL COMPUTE logic in IR
    2. Ensure ROUNDED attribute is correctly implemented via CobolMath.compute()
    3. Inject necessary type conversions without losing precision
    4. Preserve business logic semantics from original COBOL
    """
    
    def __init__(self, enhanced_registry=None, ir_program=None, llm_client=None):
        self.enhanced_registry = enhanced_registry
        self.ir_program = ir_program
        self.llm_client = llm_client
        
        # Semantic healing tracking
        self.healing_attempts = []
        self.successful_healings = []
        self.failed_healings = []
        
        # CobolMath integration patterns
        self.cobol_math_patterns = {
            "compute_with_rounded": "CobolMath.compute({expression}, RoundingMode.HALF_UP)",
            "add_with_rounded": "CobolMath.add({operand1}, {operand2}, RoundingMode.HALF_UP)",
            "subtract_with_rounded": "CobolMath.subtract({operand1}, {operand2}, RoundingMode.HALF_UP)",
            "multiply_with_rounded": "CobolMath.multiply({operand1}, {operand2}, RoundingMode.HALF_UP)",
            "divide_with_rounded": "CobolMath.divide({operand1}, {operand2}, RoundingMode.HALF_UP)"
        }
        
        # Type conversion patterns for precision preservation
        self.precision_conversion_patterns = {
            "string_to_bigdecimal": "new BigDecimal({value})",
            "bigdecimal_to_string": "{value}.toPlainString()",
            "integer_to_bigdecimal": "new BigDecimal({value})",
            "bigdecimal_to_integer": "{value}.intValue()",
            "double_to_bigdecimal": "BigDecimal.valueOf({value})",
            "bigdecimal_with_scale": "{value}.setScale({scale}, RoundingMode.HALF_UP)"
        }
    
    def should_trigger_semantic_healing(self, error_message: str, code_snippet: str) -> bool:
        """
        Determine if semantic logic healing should be triggered.
        
        Triggers for:
        1. Complex COMPUTE statement compilation errors
        2. Nested type conversion issues in mathematical expressions
        3. ROUNDED attribute implementation problems
        4. Business logic preservation requirements
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet containing the error
            
        Returns:
            True if semantic healing should be triggered
        """
        # Check for COMPUTE-related errors
        compute_indicators = [
            "compute", "calculation", "arithmetic", "mathematical",
            "bigdecimal", "rounding", "precision", "scale"
        ]
        
        error_lower = error_message.lower()
        code_lower = code_snippet.lower()
        
        # Trigger for COMPUTE statement errors
        if any(indicator in error_lower or indicator in code_lower for indicator in compute_indicators):
            return True
        
        # Trigger for complex type conversion chains
        if self._has_complex_type_conversions(code_snippet):
            return True
        
        # Trigger for ROUNDED attribute issues
        if "rounded" in error_lower or "roundingmode" in code_lower:
            return True
        
        # Trigger for nested mathematical expressions
        if self._has_nested_mathematical_expressions(code_snippet):
            return True
        
        return False
    
    def _has_complex_type_conversions(self, code_snippet: str) -> bool:
        """Check if code has complex type conversion chains"""
        # Look for multiple type conversions in single expression
        conversion_patterns = [
            r'new BigDecimal\([^)]+\)\..*\(',
            r'\.toPlainString\(\)\..*\(',
            r'BigDecimal\.valueOf\([^)]+\)\..*\(',
            r'\.setScale\([^)]+\)\..*\('
        ]
        
        conversion_count = sum(1 for pattern in conversion_patterns 
                             if re.search(pattern, code_snippet))
        
        return conversion_count >= 2
    
    def _has_nested_mathematical_expressions(self, code_snippet: str) -> bool:
        """Check if code has nested mathematical expressions"""
        # Look for nested parentheses in mathematical context
        math_operators = ['+', '-', '*', '/']
        
        if any(op in code_snippet for op in math_operators):
            # Count nested parentheses levels
            max_depth = 0
            current_depth = 0
            
            for char in code_snippet:
                if char == '(':
                    current_depth += 1
                    max_depth = max(max_depth, current_depth)
                elif char == ')':
                    current_depth -= 1
            
            return max_depth >= 2
        
        return False
    
    def assess_semantic_complexity(self, error_message: str, code_snippet: str, 
                                 ir_context: Dict[str, Any]) -> SemanticComplexity:
        """
        Assess the semantic complexity level of the error.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet with error
            ir_context: IR context information
            
        Returns:
            Semantic complexity level
        """
        complexity_score = 0
        
        # Check for COMPUTE statement
        if "compute" in ir_context.get("statement_type", "").lower():
            complexity_score += 2
        
        # Check for ROUNDED attribute
        if ir_context.get("has_rounded", False):
            complexity_score += 2
        
        # Check for multiple variables
        variable_count = len(self._extract_variables_from_expression(code_snippet))
        if variable_count >= 3:
            complexity_score += 1
        
        # Check for nested expressions
        if self._has_nested_mathematical_expressions(code_snippet):
            complexity_score += 2
        
        # Check for complex type conversions
        if self._has_complex_type_conversions(code_snippet):
            complexity_score += 1
        
        # Determine complexity level
        if complexity_score >= 6:
            return SemanticComplexity.CRITICAL
        elif complexity_score >= 4:
            return SemanticComplexity.COMPLEX
        elif complexity_score >= 2:
            return SemanticComplexity.MODERATE
        else:
            return SemanticComplexity.SIMPLE
    
    def extract_semantic_context(self, error_message: str, code_snippet: str, 
                               variable_names: List[str]) -> SemanticContext:
        """
        Extract comprehensive semantic context for complex logic healing.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet with error
            variable_names: Variables involved in the error
            
        Returns:
            Comprehensive semantic context
        """
        # Extract COBOL COMPUTE statement from IR
        cobol_compute = self._find_cobol_compute_statement(variable_names)
        
        # Extract Java expression from code snippet
        java_expression = self._extract_java_expression(code_snippet)
        
        # Check for ROUNDED attribute
        rounded_attribute = self._has_rounded_attribute(variable_names)
        
        # Get variable types from registry
        variable_types = self._get_variable_types(variable_names)
        
        # Get precision requirements
        precision_requirements = self._get_precision_requirements(variable_names)
        
        # Extract business logic constraints
        business_logic_constraints = self._extract_business_logic_constraints(variable_names)
        
        # Get IR metadata
        ir_metadata = self._get_ir_metadata(variable_names)
        
        return SemanticContext(
            cobol_compute_statement=cobol_compute,
            java_expression=java_expression,
            rounded_attribute=rounded_attribute,
            variable_types=variable_types,
            precision_requirements=precision_requirements,
            business_logic_constraints=business_logic_constraints,
            ir_metadata=ir_metadata
        )
    
    def _find_cobol_compute_statement(self, variable_names: List[str]) -> str:
        """Find the original COBOL COMPUTE statement from IR"""
        if not self.ir_program:
            return "COMPUTE statement not available"
        
        try:
            if hasattr(self.ir_program, 'statements'):
                for statement in self.ir_program.statements:
                    if (hasattr(statement, 'type') and 
                        statement.type.upper() == 'COMPUTE'):
                        
                        statement_str = str(statement)
                        # Check if any variable is referenced
                        for var_name in variable_names:
                            if self._variable_in_statement(var_name, statement_str):
                                return statement_str
            
            return "COMPUTE statement not found"
            
        except Exception as e:
            logger.error(f"Failed to find COBOL COMPUTE statement: {e}")
            return f"Error finding COMPUTE: {str(e)}"
    
    def _extract_java_expression(self, code_snippet: str) -> str:
        """Extract the Java mathematical expression from code snippet"""
        # Look for assignment with mathematical expression
        assignment_pattern = r'(\w+\s*=\s*)([^;]+)(;)'
        match = re.search(assignment_pattern, code_snippet)
        
        if match:
            return match.group(2).strip()
        
        # Look for method call with mathematical expression
        method_pattern = r'(\w+\([^)]*?)([^)]+)(\))'
        match = re.search(method_pattern, code_snippet)
        
        if match:
            return match.group(2).strip()
        
        return code_snippet.strip()
    
    def _has_rounded_attribute(self, variable_names: List[str]) -> bool:
        """Check if any variable is involved in ROUNDED operations"""
        if not self.ir_program:
            return False
        
        try:
            if hasattr(self.ir_program, 'statements'):
                for statement in self.ir_program.statements:
                    if getattr(statement, 'rounded', False):
                        statement_str = str(statement)
                        for var_name in variable_names:
                            if self._variable_in_statement(var_name, statement_str):
                                return True
            return False
            
        except Exception:
            return False
    
    def _get_variable_types(self, variable_names: List[str]) -> Dict[str, str]:
        """Get variable types from Enhanced Variable Registry"""
        variable_types = {}
        
        if not self.enhanced_registry:
            return variable_types
        
        for var_name in variable_names:
            field_mapping = self.enhanced_registry.get_field_mapping_flexible(var_name)
            if field_mapping:
                variable_types[var_name] = field_mapping.domain_type
            else:
                variable_types[var_name] = "unknown"
        
        return variable_types
    
    def _get_precision_requirements(self, variable_names: List[str]) -> Dict[str, int]:
        """Get precision requirements for variables from COBOL metadata"""
        precision_requirements = {}
        
        if not self.enhanced_registry:
            return precision_requirements
        
        for var_name in variable_names:
            field_mapping = self.enhanced_registry.get_field_mapping_flexible(var_name)
            if field_mapping and hasattr(field_mapping, 'cobol_type_info'):
                cobol_info = field_mapping.cobol_type_info
                decimal_places = getattr(cobol_info, 'decimal_places', 2)
                precision_requirements[var_name] = decimal_places
            else:
                precision_requirements[var_name] = 2  # Default precision
        
        return precision_requirements
    
    def _extract_business_logic_constraints(self, variable_names: List[str]) -> List[str]:
        """Extract business logic constraints from IR and Registry"""
        constraints = []
        
        # Add ROUNDED constraints
        if self._has_rounded_attribute(variable_names):
            constraints.append("Must preserve ROUNDED semantics using RoundingMode.HALF_UP")
        
        # Add precision constraints
        precision_reqs = self._get_precision_requirements(variable_names)
        for var_name, precision in precision_reqs.items():
            if precision > 0:
                constraints.append(f"Variable {var_name} requires {precision} decimal places precision")
        
        # Add type constraints
        variable_types = self._get_variable_types(variable_names)
        for var_name, var_type in variable_types.items():
            if var_type == "String":
                constraints.append(f"Variable {var_name} must be String type (PIC X mapping)")
            elif var_type == "BigDecimal":
                constraints.append(f"Variable {var_name} must be BigDecimal type (PIC 9 mapping)")
        
        return constraints
    
    def _get_ir_metadata(self, variable_names: List[str]) -> Dict[str, Any]:
        """Get IR metadata for the variables"""
        metadata = {
            "statements": [],
            "operations": [],
            "rounded_operations": []
        }
        
        if not self.ir_program:
            return metadata
        
        try:
            if hasattr(self.ir_program, 'statements'):
                for statement in self.ir_program.statements:
                    statement_str = str(statement)
                    
                    # Check if any variable is referenced
                    for var_name in variable_names:
                        if self._variable_in_statement(var_name, statement_str):
                            metadata["statements"].append({
                                "type": getattr(statement, 'type', 'unknown'),
                                "content": statement_str,
                                "rounded": getattr(statement, 'rounded', False)
                            })
                            
                            if getattr(statement, 'rounded', False):
                                metadata["rounded_operations"].append(statement_str)
            
            return metadata
            
        except Exception as e:
            logger.error(f"Failed to get IR metadata: {e}")
            return metadata
    
    def _variable_in_statement(self, var_name: str, statement_str: str) -> bool:
        """Check if variable is referenced in statement"""
        var_lower = var_name.lower()
        statement_lower = statement_str.lower()
        
        # Check various naming conventions
        naming_variants = [
            var_lower,
            var_lower.replace('_', '-'),
            var_lower.replace('-', '_'),
            self._camel_to_cobol(var_name).lower()
        ]
        
        return any(variant in statement_lower for variant in naming_variants)
    
    def _camel_to_cobol(self, camel_name: str) -> str:
        """Convert camelCase to COBOL naming convention"""
        cobol_name = re.sub(r'([a-z])([A-Z])', r'\1-\2', camel_name)
        return cobol_name.upper()
    
    def _extract_variables_from_expression(self, expression: str) -> List[str]:
        """Extract variable names from mathematical expression"""
        # Pattern to match variable names (not method calls or literals)
        variable_pattern = r'\b([a-zA-Z_][a-zA-Z0-9_]*)\b'
        matches = re.findall(variable_pattern, expression)
        
        # Filter out Java keywords and method names
        java_keywords = {
            'new', 'BigDecimal', 'String', 'Integer', 'Double', 'Math',
            'valueOf', 'toPlainString', 'setScale', 'RoundingMode', 'HALF_UP'
        }
        
        variables = [match for match in matches if match not in java_keywords]
        return list(set(variables))  # Remove duplicates
    
    def generate_semantic_healing_prompt(self, semantic_context: SemanticContext, 
                                       error_message: str, complexity: SemanticComplexity) -> str:
        """
        Generate comprehensive semantic healing prompt for LLM.
        
        Args:
            semantic_context: Complete semantic context
            error_message: Compilation error message
            complexity: Assessed semantic complexity level
            
        Returns:
            Comprehensive semantic healing prompt
        """
        prompt = f"""# SEMANTIC LOGIC HEALING - Complex Mathematical Expression Resolution

## CONTEXT
You are a specialized semantic guardian for COBOL-to-Java mathematical expression conversion.
Your task is to resolve complex semantic mismatches while preserving COBOL business logic.
This is a {complexity.value.upper()} complexity semantic healing case.

## COMPILATION ERROR
**Error Message**: {error_message}

## COBOL BUSINESS LOGIC (Source of Truth)
**Original COBOL COMPUTE Statement**:
```cobol
{semantic_context.cobol_compute_statement}
```

**ROUNDED Attribute Present**: {semantic_context.rounded_attribute}

## CURRENT JAVA EXPRESSION (Failing)
```java
{semantic_context.java_expression}
```

## SEMANTIC CONTEXT

### Variable Type Mappings (Registry)
```json
{json.dumps(semantic_context.variable_types, indent=2)}
```

### Precision Requirements (COBOL Metadata)
```json
{json.dumps(semantic_context.precision_requirements, indent=2)}
```

### Business Logic Constraints
{self._format_constraints_list(semantic_context.business_logic_constraints)}

### IR Metadata
```json
{json.dumps(semantic_context.ir_metadata, indent=2)}
```

## SEMANTIC HEALING REQUIREMENTS

### 1. COBOL COMPUTE Logic Cross-referencing
- The Java expression MUST produce the same mathematical result as the COBOL COMPUTE
- Preserve the exact order of operations from the original COBOL logic
- Maintain variable relationships and dependencies

### 2. ROUNDED Attribute Implementation
{self._generate_rounded_requirements(semantic_context.rounded_attribute)}

### 3. Precision-Preserving Type Conversions
- Use BigDecimal for all mathematical operations to preserve precision
- Apply .toPlainString() only for final String assignments
- Use new BigDecimal() for String-to-BigDecimal conversions
- Maintain scale and precision as specified in COBOL metadata

### 4. CobolMath Integration Patterns
Available CobolMath methods for ROUNDED operations:
```java
// For COMPUTE with ROUNDED
CobolMath.compute(expression, RoundingMode.HALF_UP)

// For individual operations with ROUNDED
CobolMath.add(operand1, operand2, RoundingMode.HALF_UP)
CobolMath.subtract(operand1, operand2, RoundingMode.HALF_UP)
CobolMath.multiply(operand1, operand2, RoundingMode.HALF_UP)
CobolMath.divide(operand1, operand2, RoundingMode.HALF_UP)
```

## REQUIRED OUTPUT FORMAT
Provide your response in this exact JSON format:

```json
{{
    "analysis": "Detailed analysis of the semantic mismatch and COBOL business logic requirements",
    "healed_expression": "Complete healed Java expression that preserves COBOL semantics",
    "cobol_math_usage": true/false,
    "rounding_mode_applied": true/false,
    "type_conversions": ["List of type conversions applied with reasoning"],
    "precision_preserved": true/false,
    "business_logic_validation": "How the solution preserves COBOL business logic",
    "confidence": 0.95,
    "reasoning": "Step-by-step explanation of the semantic healing approach"
}}
```

## CRITICAL SEMANTIC REQUIREMENTS
1. **MATHEMATICAL EQUIVALENCE**: The healed expression must produce identical results to COBOL COMPUTE
2. **ROUNDED PRESERVATION**: If ROUNDED is present, use CobolMath.compute() with RoundingMode.HALF_UP
3. **PRECISION INTEGRITY**: Maintain exact decimal precision as specified in COBOL metadata
4. **TYPE SAFETY**: Ensure all type conversions preserve semantic meaning and precision
5. **BUSINESS LOGIC FIDELITY**: The solution must maintain the original COBOL business intent

## EXAMPLE HEALING PATTERNS

### Simple COMPUTE with ROUNDED
```cobol
COMPUTE WS-RESULT = WS-A + WS-B ROUNDED
```
```java
// Healed Java
wsResult = CobolMath.compute(() -> wsA.add(wsB), RoundingMode.HALF_UP);
```

### Complex nested expression with type conversions
```cobol
COMPUTE WS-TOTAL = (WS-PRICE * WS-QUANTITY) + WS-TAX ROUNDED
```
```java
// Healed Java
wsTotal = CobolMath.compute(() -> 
    wsPrice.multiply(wsQuantity).add(wsTax), 
    RoundingMode.HALF_UP
);
```

Analyze the semantic mismatch and provide the precise healing that preserves COBOL business logic."""

        return prompt
    
    def _format_constraints_list(self, constraints: List[str]) -> str:
        """Format constraints list for prompt"""
        if not constraints:
            return "- No specific constraints identified"
        
        formatted = ""
        for i, constraint in enumerate(constraints, 1):
            formatted += f"{i}. {constraint}\n"
        return formatted
    
    def _generate_rounded_requirements(self, has_rounded: bool) -> str:
        """Generate ROUNDED attribute requirements"""
        if has_rounded:
            return """- CRITICAL: ROUNDED attribute is present in the COBOL COMPUTE
- MUST use CobolMath.compute() with RoundingMode.HALF_UP
- Apply rounding to the final result of the entire expression
- Preserve COBOL ROUNDED semantics exactly"""
        else:
            return """- No ROUNDED attribute present
- Use standard BigDecimal operations
- Maintain natural precision without forced rounding"""
    
    def heal_semantic_logic(self, error_message: str, code_snippet: str, 
                          variable_names: List[str]) -> SemanticHealingResult:
        """
        Perform comprehensive semantic logic healing.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet with semantic error
            variable_names: Variables involved in the error
            
        Returns:
            Semantic healing result with healed expression
        """
        try:
            logger.info(f"🧠 Semantic Logic Healing: Processing complex semantic mismatch")
            
            # Assess semantic complexity
            ir_context = self._get_ir_metadata(variable_names)
            complexity = self.assess_semantic_complexity(error_message, code_snippet, ir_context)
            
            logger.info(f"📊 Semantic Complexity: {complexity.value}")
            
            # Extract comprehensive semantic context
            semantic_context = self.extract_semantic_context(error_message, code_snippet, variable_names)
            
            # Generate semantic healing prompt
            healing_prompt = self.generate_semantic_healing_prompt(semantic_context, error_message, complexity)
            
            # Call LLM for semantic healing
            llm_response = self._call_semantic_healing_llm(healing_prompt)
            
            # Parse and validate LLM response
            healing_result = self._parse_semantic_healing_response(llm_response, semantic_context)
            
            # Track healing attempt
            self.healing_attempts.append({
                "error_message": error_message,
                "code_snippet": code_snippet,
                "semantic_context": semantic_context,
                "complexity": complexity,
                "prompt": healing_prompt,
                "response": llm_response,
                "result": healing_result,
                "timestamp": "2025-12-31"
            })
            
            if healing_result.success:
                self.successful_healings.append(healing_result)
                logger.info(f"✅ Semantic healing successful: {healing_result.reasoning}")
            else:
                self.failed_healings.append(healing_result)
                logger.warning(f"⚠️ Semantic healing failed: {healing_result.error_message}")
            
            return healing_result
            
        except Exception as e:
            logger.error(f"Semantic logic healing failed: {e}")
            return SemanticHealingResult(
                success=False,
                healed_expression="",
                cobol_math_usage=False,
                rounding_mode_applied=False,
                type_conversions_applied=[],
                precision_preserved=False,
                business_logic_validated=False,
                confidence_score=0.0,
                reasoning="Semantic healing system error",
                error_message=str(e)
            )
    
    def _call_semantic_healing_llm(self, prompt: str) -> Dict[str, Any]:
        """
        Call LLM for semantic healing analysis.
        
        Args:
            prompt: Semantic healing prompt
            
        Returns:
            LLM response (mock implementation)
        """
        # Mock LLM response for semantic healing
        mock_response = {
            "analysis": "The error occurs in a COMPUTE statement with ROUNDED attribute. The Java expression needs to use CobolMath.compute() to preserve COBOL ROUNDED semantics while ensuring proper BigDecimal type conversions.",
            "healed_expression": "wsResult = CobolMath.compute(() -> wsPrice.multiply(new BigDecimal(wsQuantity)).add(wsTax), RoundingMode.HALF_UP)",
            "cobol_math_usage": True,
            "rounding_mode_applied": True,
            "type_conversions": [
                "wsQuantity converted to BigDecimal for precision",
                "Result wrapped in CobolMath.compute() for ROUNDED semantics"
            ],
            "precision_preserved": True,
            "business_logic_validation": "The healed expression maintains the exact COBOL COMPUTE semantics with ROUNDED attribute, preserving business logic while ensuring type safety.",
            "confidence": 0.94,
            "reasoning": "Applied CobolMath.compute() with RoundingMode.HALF_UP to preserve COBOL ROUNDED semantics. Used BigDecimal operations throughout to maintain precision. Type conversions ensure compatibility while preserving mathematical accuracy."
        }
        
        # In production, this would call actual LLM API
        return mock_response
    
    def _parse_semantic_healing_response(self, llm_response: Dict[str, Any], 
                                       semantic_context: SemanticContext) -> SemanticHealingResult:
        """
        Parse LLM semantic healing response.
        
        Args:
            llm_response: Raw LLM response
            semantic_context: Original semantic context
            
        Returns:
            Structured semantic healing result
        """
        try:
            return SemanticHealingResult(
                success=True,
                healed_expression=llm_response.get("healed_expression", ""),
                cobol_math_usage=llm_response.get("cobol_math_usage", False),
                rounding_mode_applied=llm_response.get("rounding_mode_applied", False),
                type_conversions_applied=llm_response.get("type_conversions", []),
                precision_preserved=llm_response.get("precision_preserved", False),
                business_logic_validated=llm_response.get("business_logic_validation", "") != "",
                confidence_score=llm_response.get("confidence", 0.0),
                reasoning=llm_response.get("reasoning", ""),
                error_message=""
            )
        except Exception as e:
            return SemanticHealingResult(
                success=False,
                healed_expression="",
                cobol_math_usage=False,
                rounding_mode_applied=False,
                type_conversions_applied=[],
                precision_preserved=False,
                business_logic_validated=False,
                confidence_score=0.0,
                reasoning="Failed to parse LLM response",
                error_message=str(e)
            )
    
    def get_semantic_healing_statistics(self) -> Dict[str, Any]:
        """Get semantic healing statistics"""
        return {
            "total_attempts": len(self.healing_attempts),
            "successful_healings": len(self.successful_healings),
            "failed_healings": len(self.failed_healings),
            "success_rate": len(self.successful_healings) / max(1, len(self.healing_attempts)),
            "average_confidence": sum(h.confidence_score for h in self.successful_healings) / max(1, len(self.successful_healings)),
            "cobol_math_usage_rate": sum(1 for h in self.successful_healings if h.cobol_math_usage) / max(1, len(self.successful_healings)),
            "rounding_preservation_rate": sum(1 for h in self.successful_healings if h.rounding_mode_applied) / max(1, len(self.successful_healings))
        }


def create_mock_semantic_logic_healer():
    """Create a mock Semantic Logic Healer for testing"""
    
    class MockRegistry:
        def get_field_mapping_flexible(self, field_name):
            mappings = {
                "wsResult": MockFieldMapping("WS-RESULT", "BigDecimal"),
                "wsPrice": MockFieldMapping("WS-PRICE", "BigDecimal"),
                "wsQuantity": MockFieldMapping("WS-QUANTITY", "Integer"),
                "wsTax": MockFieldMapping("WS-TAX", "BigDecimal")
            }
            return mappings.get(field_name)
    
    class MockFieldMapping:
        def __init__(self, cobol_name, domain_type):
            self.cobol_name = cobol_name
            self.domain_type = domain_type
            self.cobol_type_info = MockCobolTypeInfo()
    
    class MockCobolTypeInfo:
        def __init__(self):
            self.decimal_places = 2
            self.is_numeric = True
    
    class MockIRProgram:
        def __init__(self):
            self.statements = [
                MockIRStatement("COMPUTE", "COMPUTE WS-RESULT = WS-PRICE * WS-QUANTITY + WS-TAX ROUNDED", rounded=True)
            ]
    
    class MockIRStatement:
        def __init__(self, stmt_type, content, rounded=False):
            self.type = stmt_type
            self.content = content
            self.rounded = rounded
        
        def __str__(self):
            return self.content
    
    return SemanticLogicHealer(
        enhanced_registry=MockRegistry(),
        ir_program=MockIRProgram(),
        llm_client=None
    )


if __name__ == "__main__":
    # Test the Semantic Logic Healer
    healer = create_mock_semantic_logic_healer()
    
    # Test semantic healing
    result = healer.heal_semantic_logic(
        error_message="incompatible types: cannot convert Integer to BigDecimal in complex expression",
        code_snippet="wsResult = wsPrice * wsQuantity + wsTax;",
        variable_names=["wsResult", "wsPrice", "wsQuantity", "wsTax"]
    )
    
    print("🧠 Semantic Logic Healer Test Results:")
    print(f"✅ Success: {result.success}")
    print(f"🔧 Healed Expression: {result.healed_expression}")
    print(f"🧮 CobolMath Usage: {result.cobol_math_usage}")
    print(f"🎯 Rounding Applied: {result.rounding_mode_applied}")
    print(f"🔄 Type Conversions: {result.type_conversions_applied}")
    print(f"📊 Confidence: {result.confidence_score}")
    print(f"💭 Reasoning: {result.reasoning}")
    print(f"📈 Statistics: {healer.get_semantic_healing_statistics()}")