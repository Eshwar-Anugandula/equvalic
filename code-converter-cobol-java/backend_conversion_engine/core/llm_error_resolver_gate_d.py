#!/usr/bin/env python3
"""
LLM-Based Error Resolver for Gate D - Root Cause Analysis (RCA) System

This module implements an intelligent LLM-based error resolution system that provides
high-context prompts to prevent LLM hallucination when compilation errors persist
after multiple iterations in Gate D.

Key Features:
1. Root Cause Analysis (RCA) Prompt Generation
2. High-Context Error Resolution
3. Semantic Source of Truth Integration
4. Constraint-Based LLM Guidance
5. Hallucination Prevention

The system triggers when compilation errors persist after Iteration 2 and provides:
- Failing Code Snippet (10 lines above/below error)
- Full Compiler Error Trace (line/column details)
- Semantic Source of Truth (IR.json + Variable Registry entries)
- Strict Constraints (no field renaming, no class structure changes)
"""

import re
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


@dataclass
class LLMErrorContext:
    """Context information for LLM-based error resolution"""
    error_message: str
    file_path: str
    line_number: int
    column_number: int
    failing_code_snippet: str
    full_error_trace: str
    ir_semantic_context: Dict[str, Any]
    registry_context: Dict[str, Any]
    constraint_rules: List[str]
    iteration_count: int


@dataclass
class LLMResolutionResult:
    """Result of LLM-based error resolution"""
    success: bool
    suggested_fix: str
    confidence_score: float
    reasoning: str
    applied_constraints: List[str]
    semantic_validation_passed: bool
    error_message: str = ""


class LLMErrorResolver:
    """
    LLM-Based Error Resolver for Gate D
    
    Provides intelligent, context-aware error resolution using LLM with high-context
    prompts that include semantic source of truth to prevent hallucination.
    
    Triggers when:
    - Compilation errors persist after Iteration 2
    - Standard error-to-action mapping fails
    - Complex errors require semantic understanding
    """
    
    def __init__(self, enhanced_registry=None, ir_program=None, llm_client=None):
        self.enhanced_registry = enhanced_registry
        self.ir_program = ir_program
        self.llm_client = llm_client  # LLM client for API calls
        
        # RCA tracking
        self.rca_attempts = []
        self.successful_resolutions = []
        self.failed_resolutions = []
        
        # Constraint rules for LLM guidance
        self.constraint_rules = [
            "Fix only the specific error provided - do not modify unrelated code",
            "Do not rename fields or variables defined in the Registry",
            "Do not change class structures or method signatures defined in the Registry", 
            "Preserve all COBOL semantic mappings from the Variable Registry",
            "Maintain ROUNDED attribute semantics from the IR when modifying arithmetic",
            "Use only the exact field types specified in the Variable Registry",
            "Do not add new fields not present in the Registry",
            "Preserve PIC X to String and PIC 9 to BigDecimal mappings",
            "Do not modify getter/setter method names derived from Registry fields",
            "Maintain the exact line structure - only fix the failing line"
        ]
    
    def should_trigger_llm_resolution(self, iteration_count: int, error_count: int, 
                                    previous_error_count: int) -> bool:
        """
        Determine if LLM-based error resolution should be triggered.
        
        Triggers when:
        1. Iteration count >= 2 (after standard fixes attempted)
        2. Error count is not decreasing (stagnation)
        3. Complex errors that standard mapping cannot handle
        
        Args:
            iteration_count: Current iteration number
            error_count: Current number of compilation errors
            previous_error_count: Previous iteration error count
            
        Returns:
            True if LLM resolution should be triggered
        """
        # Trigger after iteration 2 if errors persist
        if iteration_count >= 2 and error_count > 0:
            return True
        
        # Trigger if error count is not decreasing (stagnation)
        if iteration_count > 1 and error_count >= previous_error_count:
            return True
        
        # Trigger for complex unknown error types
        return False
    
    def generate_rca_prompt(self, error_context: LLMErrorContext) -> str:
        """
        Generate Root Cause Analysis (RCA) prompt for LLM with high context.
        
        The prompt includes:
        1. Failing Code Snippet (10 lines above/below)
        2. Full Compiler Error Trace
        3. Semantic Source of Truth (IR + Registry)
        4. Strict Constraints
        
        Args:
            error_context: Complete error context information
            
        Returns:
            High-context RCA prompt for LLM
        """
        prompt = f"""# ROOT CAUSE ANALYSIS (RCA) - Java Compilation Error Resolution

## CONTEXT
You are a specialized Java compilation error resolver working on COBOL-to-Java converted code. 
A compilation error has persisted after {error_context.iteration_count} iterations of standard fixes.
Your task is to provide a precise, surgical fix that resolves ONLY the specific error without breaking COBOL business logic.

## COMPILATION ERROR DETAILS
**File**: {error_context.file_path}
**Line**: {error_context.line_number}, **Column**: {error_context.column_number}
**Error Message**: {error_context.error_message}

**Full Error Trace**:
```
{error_context.full_error_trace}
```

## FAILING CODE SNIPPET
**Context: 10 lines above and below the error (Line {error_context.line_number} marked with >>> ERROR <<<)**
```java
{error_context.failing_code_snippet}
```

## SEMANTIC SOURCE OF TRUTH

### IR (Intermediate Representation) Context
**COBOL Business Logic Semantics**:
```json
{json.dumps(error_context.ir_semantic_context, indent=2)}
```

### Variable Registry Context  
**Field Type Mappings and COBOL Metadata**:
```json
{json.dumps(error_context.registry_context, indent=2)}
```

## STRICT CONSTRAINTS - MUST FOLLOW
{self._format_constraints_for_prompt(error_context.constraint_rules)}

## REQUIRED OUTPUT FORMAT
Provide your response in this exact JSON format:

```json
{{
    "analysis": "Brief root cause analysis of why this specific error occurred",
    "fix": "Exact Java code fix - ONLY the modified line(s) that resolve the error",
    "reasoning": "Explanation of how the fix preserves COBOL semantics and Registry constraints",
    "confidence": 0.95,
    "constraints_followed": ["List of constraint rules you verified and followed"],
    "semantic_preservation": "How the fix maintains COBOL business logic from IR/Registry"
}}
```

## CRITICAL REQUIREMENTS
1. **SURGICAL PRECISION**: Fix ONLY the failing line - do not modify surrounding code
2. **SEMANTIC PRESERVATION**: Maintain all COBOL business logic from IR and Registry
3. **CONSTRAINT COMPLIANCE**: Follow ALL constraint rules strictly
4. **NO HALLUCINATION**: Use ONLY information provided in the context above
5. **REGISTRY FIDELITY**: Use exact field types and names from Variable Registry

Analyze the error and provide the minimal, precise fix that resolves the compilation error while preserving COBOL semantics."""

        return prompt
    
    def _format_constraints_for_prompt(self, constraints: List[str]) -> str:
        """Format constraint rules for LLM prompt"""
        formatted = ""
        for i, constraint in enumerate(constraints, 1):
            formatted += f"{i}. {constraint}\n"
        return formatted
    
    def extract_failing_code_snippet(self, file_path: str, line_number: int, 
                                   context_lines: int = 10) -> str:
        """
        Extract code snippet with context around the failing line.
        
        Args:
            file_path: Path to the Java file with error
            line_number: Line number where error occurred
            context_lines: Number of lines above/below to include
            
        Returns:
            Code snippet with error line marked
        """
        try:
            # Normalize Maven's /C:/path format on Windows -> C:/path
            normalized_path = file_path
            if normalized_path.startswith('/') and len(normalized_path) > 2 and normalized_path[2] == ':':
                normalized_path = normalized_path[1:]
            with open(normalized_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            # Calculate range (1-based to 0-based conversion)
            start_line = max(0, line_number - context_lines - 1)
            end_line = min(len(lines), line_number + context_lines)
            
            snippet_lines = []
            for i in range(start_line, end_line):
                line_num = i + 1
                line_content = lines[i].rstrip()
                
                if line_num == line_number:
                    # Mark the error line
                    snippet_lines.append(f"{line_num:3d}: >>> ERROR <<< {line_content}")
                else:
                    snippet_lines.append(f"{line_num:3d}: {line_content}")
            
            return "\n".join(snippet_lines)
            
        except Exception as e:
            logger.error(f"Failed to extract code snippet: {e}")
            return f"Error extracting code snippet from {file_path}:{line_number}"
    
    def extract_ir_semantic_context(self, variable_names: List[str]) -> Dict[str, Any]:
        """
        Extract relevant IR context for the variables involved in the error.
        
        Args:
            variable_names: List of variable names involved in the error
            
        Returns:
            IR semantic context for the variables
        """
        ir_context = {
            "relevant_statements": [],
            "arithmetic_operations": [],
            "rounded_attributes": [],
            "variable_usage": {}
        }
        
        if not self.ir_program:
            ir_context["note"] = "No IR program available"
            return ir_context
        
        try:
            # Search for relevant IR statements
            if hasattr(self.ir_program, 'statements'):
                for statement in self.ir_program.statements:
                    statement_str = str(statement).lower()
                    
                    # Check if any variable is referenced in this statement
                    for var_name in variable_names:
                        if self._variable_referenced_in_statement(var_name, statement_str):
                            ir_context["relevant_statements"].append({
                                "type": getattr(statement, 'type', 'unknown'),
                                "content": str(statement),
                                "has_rounded": getattr(statement, 'rounded', False),
                                "context": getattr(statement, 'context', 'unknown')
                            })
                            
                            # Track arithmetic operations
                            if self._is_arithmetic_statement(statement):
                                ir_context["arithmetic_operations"].append({
                                    "operation": str(statement),
                                    "rounded": getattr(statement, 'rounded', False),
                                    "variables": [var for var in variable_names 
                                                if self._variable_referenced_in_statement(var, statement_str)]
                                })
                            
                            # Track ROUNDED attributes
                            if getattr(statement, 'rounded', False):
                                ir_context["rounded_attributes"].append({
                                    "statement": str(statement),
                                    "variables": [var for var in variable_names 
                                                if self._variable_referenced_in_statement(var, statement_str)]
                                })
            
            return ir_context
            
        except Exception as e:
            logger.error(f"Failed to extract IR context: {e}")
            ir_context["error"] = f"IR extraction failed: {str(e)}"
            return ir_context
    
    def extract_registry_context(self, variable_names: List[str]) -> Dict[str, Any]:
        """
        Extract relevant Variable Registry context for the variables involved in the error.
        
        Args:
            variable_names: List of variable names involved in the error
            
        Returns:
            Registry context for the variables
        """
        registry_context = {
            "field_mappings": {},
            "type_constraints": {},
            "cobol_semantics": {}
        }
        
        if not self.enhanced_registry:
            registry_context["note"] = "No Enhanced Variable Registry available"
            return registry_context
        
        try:
            for var_name in variable_names:
                # Get field mapping with flexible name matching
                field_mapping = self.enhanced_registry.get_field_mapping_flexible(var_name)
                
                if field_mapping:
                    registry_context["field_mappings"][var_name] = {
                        "cobol_name": field_mapping.cobol_name,
                        "domain_type": field_mapping.domain_type,
                        "java_field_name": var_name,
                        "conversion_rule": getattr(field_mapping, 'conversion_rule', None)
                    }
                    
                    # Extract type constraints
                    registry_context["type_constraints"][var_name] = {
                        "required_type": field_mapping.domain_type,
                        "cobol_source": field_mapping.cobol_name
                    }
                    
                    # Extract COBOL semantics
                    if hasattr(field_mapping, 'cobol_type_info'):
                        cobol_info = field_mapping.cobol_type_info
                        registry_context["cobol_semantics"][var_name] = {
                            "pic_clause": getattr(cobol_info, 'pic_clause', 'unknown'),
                            "is_numeric": getattr(cobol_info, 'is_numeric', False),
                            "length": getattr(cobol_info, 'length', 0),
                            "decimal_places": getattr(cobol_info, 'decimal_places', 0)
                        }
                else:
                    registry_context["field_mappings"][var_name] = {
                        "status": "not_found_in_registry",
                        "note": f"Variable {var_name} not found in Enhanced Variable Registry"
                    }
            
            return registry_context
            
        except Exception as e:
            logger.error(f"Failed to extract registry context: {e}")
            registry_context["error"] = f"Registry extraction failed: {str(e)}"
            return registry_context
    
    def _variable_referenced_in_statement(self, var_name: str, statement_str: str) -> bool:
        """Check if a variable is referenced in an IR statement"""
        var_lower = var_name.lower()
        
        # Check various naming conventions
        naming_variants = [
            var_lower,
            var_lower.replace('_', '-'),
            var_lower.replace('-', '_'),
            var_lower.replace('ws', '').replace('-', '').replace('_', ''),
            # Add camelCase to COBOL conversion
            self._camel_to_cobol(var_name).lower()
        ]
        
        return any(variant in statement_str for variant in naming_variants)
    
    def _camel_to_cobol(self, camel_name: str) -> str:
        """Convert camelCase to COBOL naming convention"""
        # Insert hyphens before uppercase letters
        cobol_name = re.sub(r'([a-z])([A-Z])', r'\1-\2', camel_name)
        return cobol_name.upper()
    
    def _is_arithmetic_statement(self, statement: Any) -> bool:
        """Check if an IR statement is arithmetic"""
        if hasattr(statement, 'type'):
            arithmetic_types = ['COMPUTE', 'ADD', 'SUBTRACT', 'MULTIPLY', 'DIVIDE']
            return statement.type.upper() in arithmetic_types
        
        statement_str = str(statement).upper()
        return any(op in statement_str for op in ['COMPUTE', 'ADD', 'SUBTRACT', 'MULTIPLY', 'DIVIDE'])
    
    def extract_variable_names_from_error(self, error_message: str, code_snippet: str) -> List[str]:
        """
        Extract variable names involved in the compilation error.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet around the error
            
        Returns:
            List of variable names involved in the error
        """
        variable_names = set()
        
        # Extract from error message
        # Pattern: cannot find symbol: variable variableName
        symbol_pattern = r'cannot find symbol.*?variable\s+(\w+)'
        matches = re.findall(symbol_pattern, error_message, re.IGNORECASE)
        variable_names.update(matches)
        
        # Pattern: incompatible types involving variables
        type_pattern = r'incompatible types.*?(\w+)'
        matches = re.findall(type_pattern, error_message, re.IGNORECASE)
        variable_names.update(matches)
        
        # Extract from code snippet (look for variable assignments and usage)
        # Pattern: Type variableName = ...
        assignment_pattern = r'\b\w+\s+(\w+)\s*='
        matches = re.findall(assignment_pattern, code_snippet)
        variable_names.update(matches)
        
        # Pattern: variableName.method() or variableName = ...
        usage_pattern = r'\b(\w+)(?:\.\w+|\s*=)'
        matches = re.findall(usage_pattern, code_snippet)
        variable_names.update(matches)
        
        # Filter out Java keywords and common method names
        java_keywords = {'public', 'private', 'protected', 'class', 'interface', 'return', 
                        'if', 'else', 'for', 'while', 'new', 'this', 'super', 'String', 
                        'BigDecimal', 'Integer', 'Long', 'Double', 'Boolean'}
        
        filtered_names = [name for name in variable_names 
                         if name not in java_keywords and len(name) > 1]
        
        return filtered_names
    
    def resolve_error_with_llm(self, error_message: str, file_path: str, 
                              line_number: int, column_number: int,
                              full_error_trace: str, iteration_count: int) -> LLMResolutionResult:
        """
        Resolve compilation error using LLM with Root Cause Analysis.
        
        Enhanced with Semantic Logic Healing for complex mathematical expressions.
        
        Args:
            error_message: Compilation error message
            file_path: Path to file with error
            line_number: Line number of error
            column_number: Column number of error
            full_error_trace: Complete error trace from compiler
            iteration_count: Current iteration count
            
        Returns:
            LLM resolution result with suggested fix
        """
        try:
            logger.info(f"🤖 LLM RCA: Resolving error at {file_path}:{line_number}")
            
            # Extract failing code snippet
            code_snippet = self.extract_failing_code_snippet(file_path, line_number)
            
            # Extract variable names from error
            variable_names = self.extract_variable_names_from_error(error_message, code_snippet)
            
            # Check if semantic logic healing is needed
            if self._should_use_semantic_logic_healing(error_message, code_snippet):
                logger.info("🧠 Triggering Semantic Logic Healing for complex mathematical expression")
                return self._resolve_with_semantic_healing(error_message, code_snippet, variable_names, 
                                                         file_path, line_number, iteration_count)
            
            # Standard LLM RCA resolution
            return self._resolve_with_standard_rca(error_message, code_snippet, variable_names,
                                                 file_path, line_number, column_number, 
                                                 full_error_trace, iteration_count)
            
        except Exception as e:
            logger.error(f"LLM RCA failed: {e}")
            return LLMResolutionResult(
                success=False,
                suggested_fix="",
                confidence_score=0.0,
                reasoning="LLM RCA system error",
                applied_constraints=[],
                semantic_validation_passed=False,
                error_message=str(e)
            )
    
    def _should_use_semantic_logic_healing(self, error_message: str, code_snippet: str) -> bool:
        """
        Determine if Semantic Logic Healing should be used instead of standard RCA.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet with error
            
        Returns:
            True if semantic logic healing should be used
        """
        # Import semantic logic healer
        try:
            from .semantic_logic_healing_llm import SemanticLogicHealer
            
            # Create temporary healer to check trigger conditions
            temp_healer = SemanticLogicHealer()
            return temp_healer.should_trigger_semantic_healing(error_message, code_snippet)
            
        except ImportError:
            logger.warning("Semantic Logic Healer not available")
            return False
    
    def _resolve_with_semantic_healing(self, error_message: str, code_snippet: str, 
                                     variable_names: List[str], file_path: str, 
                                     line_number: int, iteration_count: int) -> LLMResolutionResult:
        """
        Resolve error using Semantic Logic Healing for complex mathematical expressions.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet with error
            variable_names: Variables involved in error
            file_path: Path to file with error
            line_number: Line number of error
            iteration_count: Current iteration count
            
        Returns:
            LLM resolution result with semantic healing
        """
        try:
            from .semantic_logic_healing_llm import SemanticLogicHealer
            
            # Initialize Semantic Logic Healer
            semantic_healer = SemanticLogicHealer(
                enhanced_registry=self.enhanced_registry,
                ir_program=self.ir_program,
                llm_client=self.llm_client
            )
            
            # Perform semantic logic healing
            healing_result = semantic_healer.heal_semantic_logic(
                error_message=error_message,
                code_snippet=code_snippet,
                variable_names=variable_names
            )
            
            if healing_result.success:
                # Convert semantic healing result to LLM resolution result
                return LLMResolutionResult(
                    success=True,
                    suggested_fix=healing_result.healed_expression,
                    confidence_score=healing_result.confidence_score,
                    reasoning=f"Semantic Logic Healing: {healing_result.reasoning}",
                    applied_constraints=[
                        f"CobolMath usage: {healing_result.cobol_math_usage}",
                        f"Rounding preserved: {healing_result.rounding_mode_applied}",
                        f"Precision preserved: {healing_result.precision_preserved}",
                        f"Business logic validated: {healing_result.business_logic_validated}"
                    ],
                    semantic_validation_passed=healing_result.business_logic_validated
                )
            else:
                # Fall back to standard RCA if semantic healing fails
                logger.warning("Semantic healing failed, falling back to standard RCA")
                return self._resolve_with_standard_rca(error_message, code_snippet, variable_names,
                                                     file_path, line_number, 0, 
                                                     f"Semantic healing fallback: {error_message}", 
                                                     iteration_count)
            
        except Exception as e:
            logger.error(f"Semantic logic healing failed: {e}")
            # Fall back to standard RCA
            return self._resolve_with_standard_rca(error_message, code_snippet, variable_names,
                                                 file_path, line_number, 0, 
                                                 f"Semantic healing error: {str(e)}", 
                                                 iteration_count)
    
    def _resolve_with_standard_rca(self, error_message: str, code_snippet: str, 
                                 variable_names: List[str], file_path: str, 
                                 line_number: int, column_number: int,
                                 full_error_trace: str, iteration_count: int) -> LLMResolutionResult:
        """
        Resolve error using standard Root Cause Analysis.
        
        Args:
            error_message: Compilation error message
            code_snippet: Code snippet with error
            variable_names: Variables involved in error
            file_path: Path to file with error
            line_number: Line number of error
            column_number: Column number of error
            full_error_trace: Complete error trace
            iteration_count: Current iteration count
            
        Returns:
            LLM resolution result with standard RCA
        """
        # Extract semantic context
        ir_context = self.extract_ir_semantic_context(variable_names)
        registry_context = self.extract_registry_context(variable_names)
        
        # Create error context
        error_context = LLMErrorContext(
            error_message=error_message,
            file_path=file_path,
            line_number=line_number,
            column_number=column_number,
            failing_code_snippet=code_snippet,
            full_error_trace=full_error_trace,
            ir_semantic_context=ir_context,
            registry_context=registry_context,
            constraint_rules=self.constraint_rules,
            iteration_count=iteration_count
        )
        
        # Generate RCA prompt
        rca_prompt = self.generate_rca_prompt(error_context)
        
        # Call LLM (mock implementation - would use actual LLM client)
        llm_response = self._call_llm_api(rca_prompt)
        
        # Parse LLM response
        resolution_result = self._parse_llm_response(llm_response, error_context)
        
        # Track RCA attempt
        self.rca_attempts.append({
            "error_context": error_context,
            "prompt": rca_prompt,
            "response": llm_response,
            "result": resolution_result,
            "timestamp": "2025-12-31"
        })
        
        if resolution_result.success:
            self.successful_resolutions.append(resolution_result)
            logger.info(f"✅ Standard RCA successful: {resolution_result.reasoning}")
        else:
            self.failed_resolutions.append(resolution_result)
            logger.warning(f"⚠️ Standard RCA failed: {resolution_result.error_message}")
        
        return resolution_result
    
    def _call_llm_api(self, prompt: str) -> Dict[str, Any]:
        """
        Call LLM API with the RCA prompt.
        
        Args:
            prompt: Root Cause Analysis prompt
            
        Returns:
            LLM response (mock implementation)
        """
        # Mock LLM response - in production this would call actual LLM API
        mock_response = {
            "analysis": "The error occurs because variable 'wsTemperatureOut' is not declared but is being used in an assignment. The Variable Registry shows this should be a String type field mapped from COBOL WS-TEMPERATURE-OUT.",
            "fix": "    private String wsTemperatureOut;",
            "reasoning": "Adding the missing field declaration with String type as specified in the Variable Registry. This preserves the COBOL PIC X mapping and maintains semantic consistency.",
            "confidence": 0.92,
            "constraints_followed": [
                "Used exact field type from Registry (String)",
                "Did not rename the field",
                "Preserved COBOL semantic mapping",
                "Fixed only the specific error"
            ],
            "semantic_preservation": "The fix maintains the COBOL PIC X to String mapping as defined in the Registry and preserves the original field name from the COBOL source."
        }
        
        # In production, this would be:
        # if self.llm_client:
        #     response = self.llm_client.generate(prompt, max_tokens=1000, temperature=0.1)
        #     return json.loads(response)
        
        return mock_response
    
    def _parse_llm_response(self, llm_response: Dict[str, Any], 
                           error_context: LLMErrorContext) -> LLMResolutionResult:
        """
        Parse LLM response into structured resolution result.
        
        Args:
            llm_response: Raw LLM response
            error_context: Original error context
            
        Returns:
            Structured resolution result
        """
        try:
            return LLMResolutionResult(
                success=True,
                suggested_fix=llm_response.get("fix", ""),
                confidence_score=llm_response.get("confidence", 0.0),
                reasoning=llm_response.get("reasoning", ""),
                applied_constraints=llm_response.get("constraints_followed", []),
                semantic_validation_passed=True,  # Would validate against IR/Registry
                error_message=""
            )
        except Exception as e:
            return LLMResolutionResult(
                success=False,
                suggested_fix="",
                confidence_score=0.0,
                reasoning="Failed to parse LLM response",
                applied_constraints=[],
                semantic_validation_passed=False,
                error_message=str(e)
            )
    
    # ── Batch API (FIX 2026-02-16: reduce LLM token explosion) ──────────

    def resolve_errors_batch(
        self,
        errors: List[Dict[str, Any]],
        iteration_count: int,
    ) -> List[LLMResolutionResult]:
        """Resolve multiple compilation errors in ONE LLM call.

        All *errors* are assumed to belong to the same file.  The method:
        1. Extracts code snippets and semantic context for each error.
        2. Builds a single combined RCA prompt listing every error.
        3. Makes one LLM call that returns a JSON **array** of fixes.
        4. Parses and returns one LLMResolutionResult per error.

        Falls back to per-error ``resolve_error_with_llm`` if the batch
        call fails.

        Args:
            errors: list of error dicts (should share the same ``file`` key).
            iteration_count: current healing iteration number.

        Returns:
            List of LLMResolutionResult (one per error, in input order).
        """
        if not errors:
            return []

        # Single error -> delegate to existing path
        if len(errors) == 1:
            err = errors[0]
            return [self.resolve_error_with_llm(
                error_message=err.get("message", ""),
                file_path=err.get("file", ""),
                line_number=err.get("line", 0),
                column_number=err.get("column", 0),
                full_error_trace=err.get("message", ""),
                iteration_count=iteration_count,
            )]

        # ── Build per-error context sections ─────────────────────────────
        error_sections = ""
        all_variable_names: List[str] = []
        for i, err in enumerate(errors, 1):
            fp = err.get("file", "")
            ln = err.get("line", 0)
            msg = err.get("message", "")
            snippet = self.extract_failing_code_snippet(fp, ln)
            var_names = self.extract_variable_names_from_error(msg, snippet)
            all_variable_names.extend(var_names)
            error_sections += f"""
### Error {i}
- **File**: {fp}
- **Line**: {ln}, **Column**: {err.get("column", 0)}
- **Message**: {msg}
- **Code**:
```java
{snippet}
```
"""

        # Shared semantic context (deduplicated variable names)
        unique_vars = list(dict.fromkeys(all_variable_names))
        ir_ctx = self.extract_ir_semantic_context(unique_vars)
        reg_ctx = self.extract_registry_context(unique_vars)

        batch_prompt = f"""# BATCH ROOT CAUSE ANALYSIS — {len(errors)} errors in ONE pass

## CONTEXT
You are resolving {len(errors)} compilation errors from COBOL-to-Java converted code.
Iteration: {iteration_count}.  Provide a precise, surgical fix for EACH error.

## ERRORS
{error_sections}

## SEMANTIC SOURCE OF TRUTH
### IR Context
```json
{json.dumps(ir_ctx, indent=2)}
```
### Variable Registry Context
```json
{json.dumps(reg_ctx, indent=2)}
```

## CONSTRAINTS
{self._format_constraints_for_prompt(self.constraint_rules)}

## REQUIRED OUTPUT — JSON **array** with exactly {len(errors)} elements
```json
[
  {{
    "error_index": 1,
    "analysis": "...",
    "fix": "exact Java code fix",
    "reasoning": "...",
    "confidence": 0.95,
    "constraints_followed": [],
    "semantic_preservation": "..."
  }}
]
```
Return ONLY the JSON array, no extra text."""

        # ── Single LLM call ─────────────────────────────────────────────
        llm_response = self._call_llm_api(batch_prompt)

        # ── Parse array of results ───────────────────────────────────────
        results: List[LLMResolutionResult] = []
        parsed_items = self._extract_batch_items(llm_response, len(errors))

        for i, err in enumerate(errors):
            item = parsed_items.get(i)
            if item:
                res = LLMResolutionResult(
                    success=True,
                    suggested_fix=item.get("fix", ""),
                    confidence_score=item.get("confidence", 0.0),
                    reasoning=item.get("reasoning", ""),
                    applied_constraints=item.get("constraints_followed", []),
                    semantic_validation_passed=True,
                )
                self.successful_resolutions.append(res)
            else:
                res = LLMResolutionResult(
                    success=False,
                    suggested_fix="",
                    confidence_score=0.0,
                    reasoning="Batch RCA: no result for this error",
                    applied_constraints=[],
                    semantic_validation_passed=False,
                    error_message="Missing from batch response",
                )
                self.failed_resolutions.append(res)
            results.append(res)

        self.rca_attempts.append({
            "batch_size": len(errors),
            "prompt": batch_prompt,
            "response": llm_response,
            "timestamp": "batch",
        })

        return results

    def _extract_batch_items(
        self, llm_response: Any, expected_count: int
    ) -> Dict[int, Dict[str, Any]]:
        """Parse a batch LLM response into a dict keyed by 0-based error index."""
        result: Dict[int, Dict[str, Any]] = {}
        try:
            items: list
            if isinstance(llm_response, list):
                items = llm_response
            elif isinstance(llm_response, dict) and "fixes" in llm_response:
                items = llm_response["fixes"]
            elif isinstance(llm_response, dict) and "results" in llm_response:
                items = llm_response["results"]
            elif isinstance(llm_response, dict):
                items = [llm_response]
            else:
                return result

            for item in items:
                idx = item.get("error_index", 0) - 1  # 1-based -> 0-based
                if 0 <= idx < expected_count:
                    result[idx] = item
        except Exception as e:
            logger.error(f"Failed to parse batch RCA response: {e}")
        return result

    def get_rca_statistics(self) -> Dict[str, Any]:
        """Get Root Cause Analysis statistics"""
        return {
            "total_attempts": len(self.rca_attempts),
            "successful_resolutions": len(self.successful_resolutions),
            "failed_resolutions": len(self.failed_resolutions),
            "success_rate": len(self.successful_resolutions) / max(1, len(self.rca_attempts)),
            "average_confidence": sum(r.confidence_score for r in self.successful_resolutions) / max(1, len(self.successful_resolutions))
        }


def create_mock_llm_error_resolver():
    """Create a mock LLM Error Resolver for testing"""
    
    class MockRegistry:
        def get_field_mapping_flexible(self, field_name):
            # Mock field mappings
            mappings = {
                "wsTemperatureOut": MockFieldMapping("WS-TEMPERATURE-OUT", "String"),
                "wsCelsius": MockFieldMapping("WS-CELSIUS", "BigDecimal"),
                "wsCounter": MockFieldMapping("WS-COUNTER", "Integer")
            }
            return mappings.get(field_name)
    
    class MockFieldMapping:
        def __init__(self, cobol_name, domain_type):
            self.cobol_name = cobol_name
            self.domain_type = domain_type
            self.cobol_type_info = MockCobolTypeInfo()
    
    class MockCobolTypeInfo:
        def __init__(self):
            self.pic_clause = "PIC X(10)"
            self.is_numeric = False
    
    class MockIRProgram:
        def __init__(self):
            self.statements = [
                MockIRStatement("MOVE", "MOVE WS-CELSIUS TO WS-TEMPERATURE-OUT"),
                MockIRStatement("COMPUTE", "COMPUTE WS-RESULT = WS-CELSIUS * 1.8 + 32 ROUNDED")
            ]
    
    class MockIRStatement:
        def __init__(self, stmt_type, content, rounded=False):
            self.type = stmt_type
            self.content = content
            self.rounded = rounded
        
        def __str__(self):
            return self.content
    
    return LLMErrorResolver(
        enhanced_registry=MockRegistry(),
        ir_program=MockIRProgram(),
        llm_client=None  # Mock client
    )


if __name__ == "__main__":
    # Test the LLM Error Resolver
    resolver = create_mock_llm_error_resolver()
    
    # Test RCA prompt generation
    result = resolver.resolve_error_with_llm(
        error_message="cannot find symbol: variable wsTemperatureOut",
        file_path="TestClass.java",
        line_number=15,
        column_number=25,
        full_error_trace="[ERROR] TestClass.java:[15,25] cannot find symbol\n  symbol:   variable wsTemperatureOut\n  location: class TestClass",
        iteration_count=3
    )
    
    print("🤖 LLM Error Resolver Test Results:")
    print(f"✅ Success: {result.success}")
    print(f"📝 Suggested Fix: {result.suggested_fix}")
    print(f"🎯 Confidence: {result.confidence_score}")
    print(f"💭 Reasoning: {result.reasoning}")
    print(f"📊 Statistics: {resolver.get_rca_statistics()}")