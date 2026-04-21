"""
ValidationManager coordinates all validation engines.

This module implements the ValidationManager that orchestrates validation
across IntentValidator, CompilationValidator, RegistryValidator, and ImportManager.
"""

import asyncio
import re
import time
from typing import List, Dict, Any
from loguru import logger

from ..models import (
    MethodValidationRequest,
    ValidationResult,
    ValidationIssue,
    ValidationMetrics,
    FeedbackJSON,
    ValidationSummary,
    MethodIssue,
)


class ValidationManager:
    """
    Coordinates validation across all validation engines.
    
    This class orchestrates the validation workflow by calling each validation
    engine in the correct order and aggregating their results.
    """
    
    def __init__(self):
        """Initialize the ValidationManager."""
        # Validation engines will be injected when they are implemented
        self.intent_validator = None
        self.compilation_validator = None
        self.registry_validator = None
        self.import_manager = None
        self.feedback_generator = None
        
        logger.info("ValidationManager initialized")
    
    async def validate_method(self, request: MethodValidationRequest) -> ValidationResult:
        """
        Validate a method using all available validation engines.
        
        Args:
            request: Method validation request containing all necessary context
            
        Returns:
            ValidationResult with aggregated validation results
        """
        start_time = time.time()
        all_issues: List[ValidationIssue] = []
        
        logger.debug(f"Starting validation for method: {request.method_signature}")
        
        try:
            # For now, we'll implement a basic validation structure
            # The actual validation engines will be implemented in subsequent tasks
            
            # 1. Intent Validation (compare COBOL IR with Java implementation)
            if self.intent_validator:
                intent_issues = await self._validate_intent(request)
                all_issues.extend(intent_issues)
            else:
                logger.debug("IntentValidator not available, skipping intent validation")
            
            # 2. Compilation Validation (syntax, patterns, shadowing)
            if self.compilation_validator:
                compilation_issues = await self._validate_compilation(request)
                all_issues.extend(compilation_issues)
            else:
                logger.debug("CompilationValidator not available, skipping compilation validation")
            
            # 3. Registry Validation (field usage against Variable Registry)
            if self.registry_validator:
                registry_issues = await self._validate_registry(request)
                all_issues.extend(registry_issues)
            else:
                logger.debug("RegistryValidator not available, skipping registry validation")
            
            # 4. Import Analysis (required imports and framework knowledge)
            if self.import_manager:
                import_issues = await self._analyze_imports(request)
                all_issues.extend(import_issues)
            else:
                logger.debug("ImportManager not available, skipping import analysis")
            
            # 5. Generate structured feedback
            feedback = await self._generate_feedback(request, all_issues)
            
            # Calculate metrics
            validation_time_ms = int((time.time() - start_time) * 1000)
            metrics = ValidationMetrics(
                validation_time_ms=validation_time_ms,
                issues_found=len(all_issues),
                iteration_count=request.iteration_count,
                status="completed"
            )
            
            # Determine if validation passed
            is_valid = not any(issue.severity == "error" for issue in all_issues)
            
            result = ValidationResult(
                is_valid=is_valid,
                issues=all_issues,
                feedback=feedback,
                metrics=metrics
            )
            
            logger.debug(
                f"Validation completed for {request.method_signature}: "
                f"valid={is_valid}, issues={len(all_issues)}, time={validation_time_ms}ms"
            )
            
            return result
            
        except Exception as e:
            logger.error(f"Validation failed for {request.method_signature}: {e}")
            
            # Return error result
            validation_time_ms = int((time.time() - start_time) * 1000)
            metrics = ValidationMetrics(
                validation_time_ms=validation_time_ms,
                issues_found=0,
                iteration_count=request.iteration_count,
                status="error"
            )
            
            error_issue = ValidationIssue(
                issue_type="validation_error",
                severity="error",
                description=f"Validation system error: {str(e)}",
                suggested_fix="Contact system administrator"
            )
            
            return ValidationResult(
                is_valid=False,
                issues=[error_issue],
                feedback=None,
                metrics=metrics
            )
    
    async def _validate_intent(self, request: MethodValidationRequest) -> List[ValidationIssue]:
        """
        Validate COBOL intent vs Java implementation.
        
        Uses IntentValidator to compare COBOL IR paragraph intent with Java method
        implementation, detecting missing translations and logic discrepancies.
        """
        if not self.intent_validator:
            logger.debug("IntentValidator not available, skipping intent validation")
            return []
        
        try:
            # Convert request data to CobolIRParagraph model
            from ..models import CobolIRParagraph, CobolStatement, FieldReference
            
            cobol_statements = []
            if request.cobol_ir_paragraph and 'statements' in request.cobol_ir_paragraph:
                for stmt_data in request.cobol_ir_paragraph['statements']:
                    cobol_stmt = CobolStatement(
                        statement_type=stmt_data.get('type', 'UNKNOWN'),
                        content=stmt_data.get('content', ''),
                        line_number=stmt_data.get('line_number', 0),
                        metadata=stmt_data.get('metadata', {})
                    )
                    cobol_statements.append(cobol_stmt)
            
            # Extract field references if available
            field_references = []
            if request.cobol_ir_paragraph and 'field_references' in request.cobol_ir_paragraph:
                for ref_data in request.cobol_ir_paragraph['field_references']:
                    field_ref = FieldReference(
                        field_name=ref_data.get('field_name', ''),
                        reference_type=ref_data.get('reference_type', 'READ'),
                        position=ref_data.get('position', 0)
                    )
                    field_references.append(field_ref)
            
            cobol_ir = CobolIRParagraph(
                paragraph_name=request.cobol_ir_paragraph.get('name', 'UNKNOWN') if request.cobol_ir_paragraph else 'UNKNOWN',
                statements=cobol_statements,
                metadata=request.cobol_ir_paragraph.get('metadata', {}) if request.cobol_ir_paragraph else {},
                field_references=field_references
            )
            
            # Call IntentValidator
            intent_result = self.intent_validator.validate_intent(
                method_body=request.method_body,
                cobol_ir_paragraph=cobol_ir
            )
            
            # Convert IntentValidationResult to ValidationIssues
            issues = []
            
            # Convert missing implementations
            for missing in intent_result.missing_implementations:
                issues.append(ValidationIssue(
                    issue_type="missing_implementation",
                    severity=missing.severity,
                    description=f"Missing implementation: {missing.cobol_statement}",
                    suggested_fix=f"Expected: {missing.expected_java_pattern}"
                ))
            
            # Convert logic discrepancies
            for discrepancy in intent_result.logic_discrepancies:
                issues.append(ValidationIssue(
                    issue_type="logic_discrepancy",
                    severity="warning",
                    description=f"Logic discrepancy: {discrepancy}",
                    suggested_fix="Review COBOL-to-Java translation for correctness"
                ))
            
            # Convert rounded flag issues
            for rounded_issue in intent_result.rounded_flag_issues:
                issues.append(ValidationIssue(
                    issue_type="rounded_flag_missing",
                    severity="error",
                    description=f"ROUNDED flag issue: {rounded_issue}",
                    suggested_fix="Add RoundingMode.HALF_UP parameter to CobolMath operation"
                ))
            
            logger.debug(f"Intent validation found {len(issues)} issues")
            return issues
            
        except Exception as e:
            logger.error(f"Error during intent validation: {str(e)}")
            return [ValidationIssue(
                issue_type="intent_validation_error",
                severity="error",
                description=f"Intent validation error: {str(e)}",
                suggested_fix="Check COBOL IR paragraph structure"
            )]
    
    async def _validate_compilation(self, request: MethodValidationRequest) -> List[ValidationIssue]:
        """
        Validate method-level compilation readiness.
        
        Uses CompilationValidator to check syntax, constructor patterns, variable shadowing,
        method visibility issues, and logger class name validation.
        """
        if not self.compilation_validator:
            logger.debug("CompilationValidator not available, skipping compilation validation")
            return []
        
        try:
            # Extract class fields and method parameters for shadowing detection
            return []  # Placeholder implementation
        except Exception as e:
            logger.error(f"Error in variable shadowing validation: {e}")
            return []

    def _validate_java_variable_names(self, java_code: str, method_name: str) -> List[ValidationIssue]:
        """
        Validate Java variable names to ensure they comply with Java naming rules.
        
        Catches common issues:
        - Variable names starting with digits
        - Variable names using Java keywords
        - Invalid characters in variable names
        """
        issues = []
        lines = java_code.split('\n')
        
        # Java keywords that cannot be used as variable names
        java_keywords = {
            'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch', 'char',
            'class', 'const', 'continue', 'default', 'do', 'double', 'else', 'enum',
            'extends', 'final', 'finally', 'float', 'for', 'goto', 'if', 'implements',
            'import', 'instanceof', 'int', 'interface', 'long', 'native', 'new', 'null',
            'package', 'private', 'protected', 'public', 'return', 'short', 'static',
            'strictfp', 'super', 'switch', 'synchronized', 'this', 'throw', 'throws',
            'transient', 'try', 'void', 'volatile', 'while', 'true', 'false'
        }
        
        # Patterns to match variable declarations
        var_patterns = [
            r'\b(?:int|long|double|float|boolean|char|byte|short|String|BigDecimal|var)\s+(\w+)\s*[=;]',
            r'\bfinal\s+\w+\s+(\w+)\s*[=;]',
            r'\bprivate\s+\w+\s+(\w+)\s*[=;]',
            r'\bpublic\s+\w+\s+(\w+)\s*[=;]',
        ]
        
        for line_num, line in enumerate(lines, 1):
            for pattern in var_patterns:
                matches = re.finditer(pattern, line.strip())
                for match in matches:
                    var_name = match.group(1)
                    
                    # Check if variable name starts with digit
                    if var_name and var_name[0].isdigit():
                        suggested_fix = f"var_{var_name}"
                        issues.append(ValidationIssue(
                            line_number=line_num,
                            issue_type="syntax_invalid_variable_name",
                            severity="error",
                            description=f"Variable name cannot start with digit: {var_name}",
                            suggested_fix=f"Rename variable to start with letter or underscore: {suggested_fix}",
                            code_snippet=line.strip(),
                            cobol_reference=""
                        ))
                    
                    # Check if variable name is a Java keyword
                    elif var_name.lower() in java_keywords:
                        suggested_fix = f"{var_name}_var"
                        issues.append(ValidationIssue(
                            line_number=line_num,
                            issue_type="syntax_java_keyword",
                            severity="error",
                            description=f"Variable name cannot be Java keyword: {var_name}",
                            suggested_fix=f"Rename variable to avoid keyword conflict: {suggested_fix}",
                            code_snippet=line.strip(),
                            cobol_reference=""
                        ))
                    
                    # Check for invalid characters
                    elif var_name and not re.match(r'^[a-zA-Z_$][a-zA-Z0-9_$]*$', var_name):
                        suggested_fix = re.sub(r'[^a-zA-Z0-9_$]', '_', var_name)
                        if suggested_fix[0].isdigit():
                            suggested_fix = f"var_{suggested_fix}"
                        
                        issues.append(ValidationIssue(
                            line_number=line_num,
                            issue_type="syntax_invalid_variable_chars",
                            severity="error",
                            description=f"Variable name contains invalid characters: {var_name}",
                            suggested_fix=f"Use valid Java identifier: {suggested_fix}",
                            code_snippet=line.strip(),
                            cobol_reference=""
                        ))
        
        return issues

    def _extract_method_parameters_from_signature(self, method_signature: str) -> List[str]:
        """
        Extract parameter names from method signature.
        
        Args:
            method_signature: The method signature
            
        Returns:
            List of parameter names
        """
        parameters = []
        
        try:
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
        except Exception as e:
            logger.warning(f"Failed to extract method parameters: {e}")
        
        return parameters
    
    async def _validate_registry(self, request: MethodValidationRequest) -> List[ValidationIssue]:
        """
        Validate field usage against Variable Registry.
        
        Uses RegistryValidator to check field naming consistency, type correctness,
        and COBOL-to-Java field mapping accuracy.
        """
        if not self.registry_validator:
            logger.debug("RegistryValidator not available, skipping registry validation")
            return []
        
        try:
            # Convert request variable_registry dict to VariableRegistry model
            from ..models.registry_models import VariableRegistry, FieldDefinition, TypeMapping
            
            field_mappings = {}
            cobol_to_java_mappings = {}
            type_mappings = {}
            
            if request.variable_registry:
                for field_name, field_data in request.variable_registry.items():
                    # Create FieldDefinition
                    field_def = FieldDefinition(
                        field_name=field_name,
                        cobol_name=field_data.get('cobol_name', field_name),
                        java_name=field_data.get('javaName', field_name),
                        data_type=field_data.get('type', 'String'),
                        length=field_data.get('length'),
                        precision=field_data.get('precision')
                    )
                    field_mappings[field_def.java_name] = field_def
                    cobol_to_java_mappings[field_def.cobol_name] = field_def.java_name
                    
                    # Create TypeMapping if cobol type is available
                    if 'cobolType' in field_data:
                        type_mapping = TypeMapping(
                            cobol_type=field_data['cobolType'],
                            java_type=field_data.get('type', 'String'),
                            conversion_method=field_data.get('conversion_method')
                        )
                        type_mappings[field_data['cobolType']] = type_mapping
            
            variable_registry = VariableRegistry(
                field_mappings=field_mappings,
                cobol_to_java_name_mappings=cobol_to_java_mappings,
                type_mappings=type_mappings
            )
            
            # Call RegistryValidator
            registry_result = self.registry_validator.validate_field_usage(
                method_body=request.method_body,
                variable_registry=variable_registry
            )
            
            # The RegistryValidator already returns ValidationIssues in the result
            issues = registry_result.validation_issues
            
            logger.debug(f"Registry validation found {len(issues)} issues")
            return issues
            
        except Exception as e:
            logger.error(f"Error during registry validation: {str(e)}")
            return [ValidationIssue(
                issue_type="registry_validation_error",
                severity="error",
                description=f"Registry validation error: {str(e)}",
                suggested_fix="Check Variable Registry structure"
            )]
    
    async def _analyze_imports(self, request: MethodValidationRequest) -> List[ValidationIssue]:
        """
        Analyze import requirements with framework knowledge.
        
        Uses ImportManager to detect required imports, cross-reference against existing
        class-level imports, and identify framework method usages.
        """
        if not self.import_manager:
            logger.debug("ImportManager not available, skipping import analysis")
            return []
        
        try:
            # Analyze imports using ImportManager
            import_result = self.import_manager.analyze_imports(
                method_body=request.method_body,
                existing_class_imports=request.class_level_imports
            )
            
            # Convert ImportManager results to ValidationIssues
            issues = []
            
            # Convert import issues
            for import_issue in import_result.import_issues:
                issues.append(ValidationIssue(
                    issue_type=f"import_{import_issue.issue_type}",
                    severity=import_issue.severity,
                    description=import_issue.description,
                    suggested_fix=f"Add import: {import_issue.suggested_import}"
                ))
            
            # Add issues for missing imports
            for missing_import in import_result.missing_imports:
                issues.append(ValidationIssue(
                    issue_type="import_missing",
                    severity="error",
                    description=f"Missing required import: {missing_import}",
                    suggested_fix=f"Add import: {missing_import}"
                ))
            
            logger.debug(f"Import analysis found {len(issues)} issues, {len(import_result.framework_usages)} framework usages")
            return issues
            
        except Exception as e:
            logger.error(f"Error during import analysis: {e}")
            return [ValidationIssue(
                issue_type="import_analysis_error",
                severity="error",
                description=f"Import analysis failed: {str(e)}",
                suggested_fix="Review method imports and framework usage"
            )]
    
    async def _generate_feedback(
        self,
        request: MethodValidationRequest,
        issues: List[ValidationIssue]
    ) -> FeedbackJSON:
        """
        Generate structured feedback JSON.
        
        This is a placeholder that will be implemented when FeedbackGenerator is created.
        """
        # Convert ValidationIssues to MethodIssues for feedback
        method_issues = []
        for i, issue in enumerate(issues):
            method_issue = MethodIssue(
                line_number=1,  # Placeholder - will be determined by actual validators
                issue_type=issue.issue_type,
                severity=issue.severity,
                description=issue.description,
                suggested_fix=issue.suggested_fix,
                context_snippet="// Context will be provided by actual validators",
                cobol_reference="// COBOL reference will be provided by actual validators"
            )
            method_issues.append(method_issue)
        
        # Create summary
        error_count = sum(1 for issue in issues if issue.severity == "error")
        warning_count = sum(1 for issue in issues if issue.severity == "warning")
        suggestion_count = sum(1 for issue in issues if issue.severity == "suggestion")
        
        summary = ValidationSummary(
            total_issues=len(issues),
            error_count=error_count,
            warning_count=warning_count,
            suggestion_count=suggestion_count,
            validation_time_ms=0,  # Will be set by caller
            iteration_count=request.iteration_count
        )
        
        feedback = FeedbackJSON(
            method_signature=request.method_signature,
            is_valid=error_count == 0,
            issues=method_issues,
            summary=summary
        )
        
        logger.debug(f"Generated feedback for {request.method_signature}: {len(method_issues)} issues")
        return feedback
    
    def set_intent_validator(self, validator) -> None:
        """Set the IntentValidator instance."""
        self.intent_validator = validator
        logger.debug("IntentValidator registered with ValidationManager")
    
    def set_compilation_validator(self, validator) -> None:
        """Set the CompilationValidator instance."""
        self.compilation_validator = validator
        logger.debug("CompilationValidator registered with ValidationManager")
    
    def set_registry_validator(self, validator) -> None:
        """Set the RegistryValidator instance."""
        self.registry_validator = validator
        logger.debug("RegistryValidator registered with ValidationManager")
    
    def set_import_manager(self, manager) -> None:
        """Set the ImportManager instance."""
        self.import_manager = manager
        logger.debug("ImportManager registered with ValidationManager")
    
    async def re_validate_method(self, request: MethodValidationRequest) -> ValidationResult:
        """
        Re-validate a method during correction cycles.
        
        This method is called by the CorrectionCycleManager to re-validate
        a method after corrections have been applied by the JavaCodeGenerator.
        
        Args:
            request: Updated method validation request with corrected method body
            
        Returns:
            ValidationResult with updated validation status
        """
        logger.debug(f"Re-validating method (iteration {request.iteration_count}): {request.method_signature}")
        
        # Use the same validation logic as validate_method
        return await self.validate_method(request)
    
    def set_feedback_generator(self, generator) -> None:
        """Set the FeedbackGenerator instance."""
        self.feedback_generator = generator
        logger.debug("FeedbackGenerator registered with ValidationManager")