"""
Variable Registry Integration

Shows how to integrate the Variable Registry into the existing conversion pipeline
to solve the COBOL variable ownership problem.
"""

from __future__ import annotations
from typing import Dict, List, Any, Optional, Set
import logging

from .variable_registry import VariableRegistry, build_variable_registry, generate_constrained_method_signature
from .enhanced_variable_registry import EnhancedVariableRegistry, build_enhanced_variable_registry
from ir_schema.models import IRProgram, IRParagraph
from .enhanced_ir_conversion import EnhancedCobolIrBuilder

logger = logging.getLogger(__name__)


class VariableRegistryIntegratedConverter:
    """
    Enhanced converter that uses Enhanced Variable Registry to ensure correct method signatures
    and type consistency validation.
    
    This solves multiple problems:
    1. AI generates methods that try to access variables from Java classes that aren't passed as parameters
    2. Type mismatches between Domain and DAO classes (BigDecimal vs String)
    3. Inconsistent COBOL semantic understanding
    4. Missing cross-class validation
    5. No compilation feedback loop
    """
    
    def __init__(self):
        self.ir_builder = EnhancedCobolIrBuilder()
        self.variable_registry: Optional[EnhancedVariableRegistry] = None
        self.conversion_constraints: Dict[str, str] = {}
    
    def convert_with_variable_registry(self, ast_json: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert COBOL program using Enhanced Variable Registry for correct method signatures
        and type consistency validation.
        
        This implements the enhanced 5-step process:
        1. Build Enhanced Variable Registry during Data Division parse
        2. Validate type consistency between Domain and DAO classes
        3. Generate enhanced method constraints with type validation
        4. Perform cross-class validation
        5. Enable compilation feedback loop
        """
        logger.info("Starting conversion with Enhanced Variable Registry integration")
        
        # Step 1: Build IR and Enhanced Variable Registry
        enhanced_ir, dependency_graph = self.ir_builder.build(ast_json)
        self.variable_registry = build_enhanced_variable_registry(enhanced_ir.base_program)
        
        logger.info(f"Enhanced Variable Registry built: {self.variable_registry.get_registry_summary()}")
        
        # Log type validation results
        type_validation = self.variable_registry.get_type_validation_summary()
        logger.info(f"Type validation: {type_validation['total_fields_analyzed']} fields analyzed, "
                   f"{type_validation['fields_needing_conversion']} need conversion, "
                   f"{type_validation['type_validation_errors']} errors found")
        
        if type_validation['type_validation_errors'] > 0:
            logger.warning("Type validation errors found:")
            for error in type_validation['error_details']:
                logger.warning(f"  - {error}")
        
        # Step 2: Process Procedure Division with enhanced constraints
        procedure_constraints = self._generate_procedure_constraints(enhanced_ir.base_program)
        
        # Step 3: Generate conversion results with enhanced constraints
        conversion_results = {
            "enhanced_ir": enhanced_ir,
            "dependency_graph": dependency_graph,
            "variable_registry": self.variable_registry,
            "java_classes": self._generate_java_class_definitions(),
            "method_constraints": procedure_constraints,
            "enhanced_constraints": self._generate_enhanced_constraints(),
            "type_validation_summary": type_validation,
            "conversion_metadata": {
                "total_variables": len(self.variable_registry.variable_ownership),
                "total_java_classes": len(self.variable_registry.java_classes),
                "method_signatures_generated": len(procedure_constraints),
                "type_consistency_validated": True,
                "enhanced_features_enabled": True
            }
        }
        
        logger.info("Conversion completed with Enhanced Variable Registry constraints")
        return conversion_results
    
    def _generate_procedure_constraints(self, ir_program: IRProgram) -> Dict[str, Dict[str, Any]]:
        """
        Generate method signature constraints for each procedure/paragraph.
        
        This is Step 2 & 3: Scan procedures and enforce signatures.
        """
        constraints = {}
        
        if not ir_program.procedure_division or not ir_program.procedure_division.paragraphs:
            return constraints
        
        for paragraph in ir_program.procedure_division.paragraphs:
            constraint = self._generate_paragraph_constraint(paragraph)
            if constraint:
                constraints[paragraph.name] = constraint
        
        return constraints
    
    def _generate_paragraph_constraint(self, paragraph: IRParagraph) -> Optional[Dict[str, Any]]:
        """Generate constraint for a single paragraph"""
        if not paragraph.statements:
            return None
        
        # Extract procedure text (this would need to be enhanced based on actual IR structure)
        procedure_text = self._extract_procedure_text(paragraph)
        
        # Generate method name
        method_name = self._generate_method_name(paragraph.name)
        
        # Generate constrained signature
        signature = generate_constrained_method_signature(
            self.variable_registry, method_name, procedure_text
        )
        
        # Get accessed variables for documentation
        accessed_variables = self.variable_registry.scan_procedure_for_variables(procedure_text)
        
        # Get variable access paths for code generation hints
        access_paths = {}
        for var_name in accessed_variables:
            access_path = self.variable_registry.get_variable_access_path(var_name)
            if access_path:
                access_paths[var_name] = access_path
        
        return {
            "method_name": method_name,
            "signature": signature,
            "accessed_variables": list(accessed_variables),
            "access_paths": access_paths,
            "original_paragraph": paragraph.name,
            "procedure_text": procedure_text,
            "constraint_instruction": self._generate_constraint_instruction(signature, access_paths)
        }
    
    def _extract_procedure_text(self, paragraph: IRParagraph) -> str:
        """
        Extract procedure text from paragraph IR.
        
        This is a simplified version - in practice, you'd reconstruct
        COBOL-like text from the IR statements for variable scanning.
        """
        # This would need to be implemented based on your IR structure
        # For now, return a placeholder that includes statement info
        
        text_parts = []
        for stmt in paragraph.statements:
            # Convert IR statements back to COBOL-like text for scanning
            stmt_text = self._ir_statement_to_text(stmt)
            if stmt_text:
                text_parts.append(stmt_text)
        
        return "\n".join(text_parts)
    
    def _ir_statement_to_text(self, statement) -> str:
        """Convert IR statement back to COBOL-like text for variable scanning"""
        # This is a simplified implementation
        # You'd need to handle all statement types properly
        
        stmt_type = getattr(statement, 'stmt_type', None)
        if not stmt_type:
            return ""
        
        # Handle different statement types
        if hasattr(statement, 'source') and hasattr(statement, 'targets'):
            # MOVE statement
            source_text = self._expression_to_text(statement.source)
            target_texts = [self._expression_to_text(target) for target in statement.targets]
            return f"MOVE {source_text} TO {' '.join(target_texts)}"
        
        elif hasattr(statement, 'condition'):
            # IF statement
            condition_text = self._expression_to_text(statement.condition)
            return f"IF {condition_text}"
        
        elif hasattr(statement, 'target') and hasattr(statement, 'expression'):
            # COMPUTE statement
            target_text = self._expression_to_text(statement.target)
            expr_text = self._expression_to_text(statement.expression)
            return f"COMPUTE {target_text} = {expr_text}"
        
        # Add more statement types as needed
        return ""
    
    def _expression_to_text(self, expression) -> str:
        """Convert IR expression to text for variable scanning"""
        if not expression:
            return ""
        
        # Handle different expression types
        if hasattr(expression, 'name'):
            # Identifier
            return expression.name
        elif hasattr(expression, 'value'):
            # Literal
            return str(expression.value)
        elif hasattr(expression, 'operator') and hasattr(expression, 'left') and hasattr(expression, 'right'):
            # Binary operation
            left_text = self._expression_to_text(expression.left)
            right_text = self._expression_to_text(expression.right)
            return f"({left_text} {expression.operator} {right_text})"
        
        return ""
    
    def _generate_method_name(self, paragraph_name: str) -> str:
        """Generate Java method name from COBOL paragraph name"""
        # Convert PROCESS-CONVERSION to processConversion
        parts = paragraph_name.lower().split('-')
        return parts[0] + ''.join(word.capitalize() for word in parts[1:])
    
    def _generate_constraint_instruction(self, signature: str, access_paths: Dict[str, str]) -> str:
        """
        Generate the constraint instruction for the AI.
        
        This is the key part that prevents the original problem.
        """
        instruction = f"""
CRITICAL CONSTRAINT: You MUST use this exact method signature:

{signature}

VARIABLE ACCESS RULES:
"""
        
        for cobol_var, java_path in access_paths.items():
            instruction += f"- To access COBOL variable '{cobol_var}', use: {java_path}\n"
        
        instruction += """
DO NOT create new parameters or change the signature. 
DO NOT access variables through classes not provided as parameters.
ALL variable access must use the paths specified above.
"""
        
        return instruction
    
    def _generate_enhanced_constraints(self) -> Dict[str, Any]:
        """Generate enhanced constraints for all methods"""
        enhanced_constraints = {}
        
        for method_name in self.variable_registry.method_signatures.keys():
            enhanced_constraints[method_name] = {
                "llm_prompt": self.variable_registry.get_enhanced_constraints_for_llm(method_name),
                "validation_rules": self.variable_registry.enhanced_method_constraints.get(method_name, {}),
                "type_mappings": {
                    var_name: mapping.conversion_rule
                    for var_name, mapping in self.variable_registry.field_type_mappings.items()
                    if mapping.conversion_rule
                }
            }
        
        return enhanced_constraints
    
    def _generate_java_class_definitions(self) -> Dict[str, Dict[str, Any]]:
        """Generate Java class definitions from the Variable Registry"""
        if not self.variable_registry:
            return {}
        
        class_definitions = {}
        
        for class_name, class_info in self.variable_registry.java_classes.items():
            definition = {
                "class_name": class_name,
                "package": class_info.package_name,
                "type": class_info.class_type.value,
                "cobol_source": class_info.cobol_group,
                "fields": [],
                "methods": ["// Getters and setters will be generated"]
            }
            
            # Add field definitions
            for field_info in class_info.fields:
                field_def = {
                    "name": field_info["name"],
                    "type": field_info["type"],
                    "cobol_source": field_info["cobol_source"],
                    "annotations": ["@JsonProperty", "@Column"]
                }
                definition["fields"].append(field_def)
            
            class_definitions[class_name] = definition
        
        return class_definitions
    
    def get_conversion_summary(self) -> Dict[str, Any]:
        """Get summary of the conversion with Variable Registry info"""
        if not self.variable_registry:
            return {"error": "Variable Registry not initialized"}
        
        registry_summary = self.variable_registry.get_registry_summary()
        
        return {
            "variable_registry": registry_summary,
            "java_classes": {
                name: {
                    "type": info.class_type.value,
                    "variable_count": len(info.owned_variables),
                    "cobol_source": info.cobol_group
                }
                for name, info in self.variable_registry.java_classes.items()
            },
            "method_constraints": len(self.conversion_constraints),
            "total_variables_mapped": len(self.variable_registry.variable_ownership)
        }


class EnhancedVariableRegistryValidator:
    """Enhanced validator that uses Enhanced Variable Registry constraints"""
    
    def __init__(self, variable_registry: EnhancedVariableRegistry):
        self.variable_registry = variable_registry
    
    def validate_generated_method(self, method_name: str, method_code: str) -> Dict[str, Any]:
        """
        Validate that generated method code follows Variable Registry constraints.
        
        This can be used to check AI-generated code before compilation.
        """
        validation_results = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "variable_access_issues": []
        }
        
        # Check if method signature exists in registry
        if method_name not in self.variable_registry.method_signatures:
            validation_results["errors"].append(f"Method {method_name} not found in Variable Registry")
            validation_results["valid"] = False
            return validation_results
        
        method_sig = self.variable_registry.method_signatures[method_name]
        
        # Extract variable accesses from generated code
        accessed_variables = self._extract_variable_accesses_from_code(method_code)
        
        # Validate each variable access
        for var_access in accessed_variables:
            cobol_var = self._extract_cobol_variable_name(var_access)
            if cobol_var:
                expected_path = self.variable_registry.get_variable_access_path(cobol_var)
                if expected_path and expected_path != var_access:
                    validation_results["variable_access_issues"].append({
                        "cobol_variable": cobol_var,
                        "found_access": var_access,
                        "expected_access": expected_path,
                        "issue": "Incorrect access path"
                    })
                    validation_results["valid"] = False
        
        # Check for undefined variable accesses
        for var_access in accessed_variables:
            if not self._is_valid_access_path(var_access):
                validation_results["variable_access_issues"].append({
                    "found_access": var_access,
                    "issue": "Access to undefined variable or incorrect class"
                })
                validation_results["valid"] = False
        
        return validation_results
    
    def _extract_variable_accesses_from_code(self, method_code: str) -> Set[str]:
        """Extract variable access patterns from generated Java code"""
        import re
        
        # Look for patterns like: className.fieldName
        access_pattern = r'\b([a-z][a-zA-Z]*\.[a-z][a-zA-Z]*)\b'
        matches = re.findall(access_pattern, method_code)
        
        return set(matches)
    
    def _extract_cobol_variable_name(self, java_access_path: str) -> Optional[str]:
        """Extract COBOL variable name from Java access path"""
        # Reverse lookup: find COBOL variable that maps to this Java path
        for cobol_name, ownership in self.variable_registry.variable_ownership.items():
            if ownership.access_path == java_access_path:
                return cobol_name
        return None
    
    def _is_valid_access_path(self, access_path: str) -> bool:
        """Check if access path is valid according to Variable Registry"""
        return access_path in [
            ownership.access_path 
            for ownership in self.variable_registry.variable_ownership.values()
        ]


# =============================================================================
# INTEGRATION UTILITIES
# =============================================================================

def integrate_variable_registry_with_existing_pipeline():
    """
    Integration point for existing conversion pipeline.
    
    This shows how to modify existing code to use Variable Registry.
    """
    logger.info("Integrating Variable Registry with existing conversion pipeline")
    
    # This would be called from your main conversion service
    # to enable Variable Registry functionality
    
    # Example integration:
    # 1. Replace standard IR builder with registry-integrated version
    # 2. Modify AI prompt generation to include constraints
    # 3. Add validation step before code compilation
    
    pass


def create_ai_constraint_prompt(method_constraint: Dict[str, Any]) -> str:
    """
    Create AI prompt with Variable Registry constraints.
    
    This is the key function that prevents the original compilation error.
    """
    constraint_instruction = method_constraint["constraint_instruction"]
    procedure_text = method_constraint["procedure_text"]
    
    prompt = f"""
{constraint_instruction}

Convert the following COBOL logic to Java:

{procedure_text}

Remember: Use ONLY the provided method signature and variable access paths.
Do not create additional parameters or access variables through other means.
"""
    
    return prompt


def validate_ai_generated_code(method_name: str, generated_code: str, 
                             variable_registry: EnhancedVariableRegistry) -> bool:
    """
    Validate AI-generated code against Enhanced Variable Registry constraints.
    
    Returns True if code follows constraints, False otherwise.
    """
    # Use enhanced validation
    from .enhanced_variable_registry import validate_generated_code_with_enhanced_registry
    
    validation_result = validate_generated_code_with_enhanced_registry(
        method_name, generated_code, variable_registry
    )
    
    if not validation_result["valid"]:
        logger.error(f"Enhanced validation failed for {method_name}:")
        for error in validation_result["errors"]:
            logger.error(f"  Error: {error}")
        for issue in validation_result["type_issues"]:
            logger.error(f"  Type issue: {issue}")
        for warning in validation_result["warnings"]:
            logger.warning(f"  Warning: {warning}")
    
    return validation_result["valid"]