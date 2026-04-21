"""
FeedbackGenerator with Senior Java Architect persona.

This module implements the FeedbackGenerator that aggregates validation results
into structured JSON feedback with actionable fix suggestions and contextual snippets.
"""

import re
from typing import List, Dict, Any, Optional, Tuple
from loguru import logger

from ..models import (
    FeedbackJSON,
    MethodIssue,
    ValidationSummary,
    ValidationResult,
    IntentValidationResult,
    CompilationValidationResult,
    RegistryValidationResult,
    ImportAnalysisResult,
    MissingImplementation,
    FieldMismatch,
    TypeInconsistency,
    SyntaxError,
    ConstructorIssue,
    VariableShadowingIssue,
    MethodVisibilityIssue,
    ImportIssue,
    FrameworkMethodUsage,
)


class FeedbackGenerator:
    """
    Generates structured feedback in JSON format with Senior Java Spring Boot Architect persona.
    
    Key responsibilities:
    - Aggregate validation results into structured feedback
    - Generate actionable fix suggestions with Senior Java Architect expertise
    - Format feedback as JSON for JavaCodeGenerator consumption
    - Include contextual snippets for in-place patching
    - Group issues by line number for efficient processing
    """
    
    def __init__(self):
        """Initialize the FeedbackGenerator with Senior Java Architect persona."""
        self.persona = "Senior Java Spring Boot Architect"
        
        # Patterns for extracting context snippets
        self.line_extraction_pattern = re.compile(r'^.*$', re.MULTILINE)
        
        # Senior architect knowledge base for enhanced feedback
        self.architect_knowledge = {
            'naming_conventions': {
                'fields': 'Use PascalCase for field names (e.g., CustomerName, not customer_name)',
                'methods': 'Use camelCase for method names (e.g., calculateTotal, not calculate_total)',
                'classes': 'Use PascalCase for class names (e.g., CustomerService, not customer_service)'
            },
            'spring_boot_patterns': {
                'dependency_injection': 'Use constructor injection over field injection for better testability',
                'service_layer': 'Keep business logic in @Service classes, not in controllers',
                'data_access': 'Use proper DAO patterns with this.properties for configuration'
            },
            'cobol_migration_best_practices': {
                'rounding': 'Always use RoundingMode.HALF_UP for COBOL ROUNDED operations',
                'precision': 'Use BigDecimal for financial calculations to maintain COBOL precision',
                'error_handling': 'Implement proper exception handling for COBOL error conditions'
            }
        }
    
    def generate_feedback(
        self,
        method_signature: str,
        method_body: str,
        intent_result: Optional[IntentValidationResult] = None,
        compilation_result: Optional[CompilationValidationResult] = None,
        registry_result: Optional[RegistryValidationResult] = None,
        import_result: Optional[ImportAnalysisResult] = None,
        iteration_count: int = 1
    ) -> FeedbackJSON:
        """
        Generate structured feedback JSON from validation results.
        
        Args:
            method_signature: The Java method signature
            method_body: The Java method body content
            intent_result: Result from IntentValidator
            compilation_result: Result from CompilationValidator
            registry_result: Result from RegistryValidator
            import_result: Result from ImportManager
            iteration_count: Current iteration count for multi-pass correction
            
        Returns:
            FeedbackJSON with structured issues and actionable suggestions
        """
        logger.info(f"Generating feedback for method: {method_signature}")
        
        try:
            # Collect all issues from different validators
            all_issues = []
            
            # Process intent validation issues
            if intent_result:
                all_issues.extend(self._process_intent_issues(intent_result, method_body))
            
            # Process compilation validation issues
            if compilation_result:
                all_issues.extend(self._process_compilation_issues(compilation_result, method_body))
            
            # Process registry validation issues
            if registry_result:
                all_issues.extend(self._process_registry_issues(registry_result, method_body))
            
            # Process import analysis issues
            if import_result:
                all_issues.extend(self._process_import_issues(import_result, method_body))
            
            # Group issues by line number for efficient processing
            grouped_issues = self._group_issues_by_line(all_issues)
            
            # Generate final method issues with context snippets
            method_issues = []
            for line_number, line_issues in grouped_issues.items():
                method_issues.extend(self._create_method_issues_with_context(
                    line_issues, method_body, line_number
                ))
            
            # Sort issues by line number for logical ordering
            method_issues.sort(key=lambda x: x.line_number)
            
            # Create validation summary
            summary = self._create_validation_summary(method_issues, iteration_count)
            
            # Determine overall validity
            is_valid = len([issue for issue in method_issues if issue.severity == "error"]) == 0
            
            feedback = FeedbackJSON(
                method_signature=method_signature,
                is_valid=is_valid,
                issues=method_issues,
                summary=summary
            )
            
            logger.info(f"Generated feedback with {len(method_issues)} issues, valid: {is_valid}")
            return feedback
            
        except Exception as e:
            logger.error(f"Error generating feedback: {str(e)}")
            # Return minimal feedback on error
            return FeedbackJSON(
                method_signature=method_signature,
                is_valid=False,
                issues=[MethodIssue(
                    line_number=1,
                    issue_type="system_error",
                    severity="error",
                    description=f"Internal error during feedback generation: {str(e)}",
                    suggested_fix="Please review the method manually or contact support",
                    context_snippet="// Error occurred during validation",
                    cobol_reference="N/A"
                )],
                summary=ValidationSummary(
                    total_issues=1,
                    error_count=1,
                    warning_count=0,
                    suggestion_count=0,
                    validation_time_ms=0,
                    iteration_count=iteration_count
                )
            )
    
    def _process_intent_issues(self, result: IntentValidationResult, method_body: str) -> List[Dict[str, Any]]:
        """Process intent validation results into issue dictionaries."""
        issues = []
        
        # Process missing implementations
        for missing in result.missing_implementations:
            issues.append({
                'line_number': self._find_relevant_line(method_body, missing.cobol_statement),
                'issue_type': 'missing_implementation',
                'severity': missing.severity,
                'description': f"Missing Java implementation for COBOL statement: {missing.cobol_statement}",
                'suggested_fix': f"Implement: {missing.expected_java_pattern}",
                'cobol_reference': missing.cobol_statement,
                'source': 'intent_validator'
            })
        
        # Process logic discrepancies
        for discrepancy in result.logic_discrepancies:
            issues.append({
                'line_number': self._find_relevant_line(method_body, discrepancy),
                'issue_type': 'logic_discrepancy',
                'severity': 'error',
                'description': f"Logic discrepancy detected: {discrepancy}",
                'suggested_fix': self._get_architect_suggestion('logic_discrepancy', discrepancy),
                'cobol_reference': discrepancy,
                'source': 'intent_validator'
            })
        
        # Process ROUNDED flag issues
        for rounded_issue in result.rounded_flag_issues:
            issues.append({
                'line_number': self._find_relevant_line(method_body, 'RoundingMode'),
                'issue_type': 'rounded_flag_mismatch',
                'severity': 'error',
                'description': f"ROUNDED flag implementation issue: {rounded_issue}",
                'suggested_fix': "Ensure CobolMath.compute() calls include RoundingMode.HALF_UP parameter",
                'cobol_reference': "COBOL ROUNDED operation",
                'source': 'intent_validator'
            })
        
        return issues
    
    def _process_compilation_issues(self, result: CompilationValidationResult, method_body: str) -> List[Dict[str, Any]]:
        """Process compilation validation results into issue dictionaries."""
        issues = []
        
        # Process syntax errors
        for syntax_error in result.syntax_errors:
            issues.append({
                'line_number': syntax_error.line_number,
                'issue_type': 'syntax_error',
                'severity': 'error',
                'description': f"Syntax error: {syntax_error.description}",
                'suggested_fix': syntax_error.suggested_fix,
                'cobol_reference': "N/A",
                'source': 'compilation_validator'
            })
        
        # Process constructor issues
        for constructor_issue in result.constructor_issues:
            issues.append({
                'line_number': constructor_issue.line_number,
                'issue_type': 'constructor_pattern_violation',
                'severity': 'error',
                'description': f"Constructor pattern violation in {constructor_issue.class_name}: {constructor_issue.description}",
                'suggested_fix': constructor_issue.suggested_fix,
                'cobol_reference': "Framework pattern requirement",
                'source': 'compilation_validator'
            })
        
        # Process variable shadowing issues
        for shadowing_issue in result.shadowing_issues:
            issues.append({
                'line_number': shadowing_issue.line_number,
                'issue_type': 'variable_shadowing',
                'severity': 'warning',
                'description': f"Variable '{shadowing_issue.local_variable_name}' shadows {shadowing_issue.shadowed_type} '{shadowing_issue.shadowed_name}'",
                'suggested_fix': f"Rename local variable to '{shadowing_issue.suggested_rename}' to avoid shadowing",
                'cobol_reference': "Code clarity best practice",
                'source': 'compilation_validator'
            })
        
        # Process method visibility issues
        for visibility_issue in result.visibility_issues:
            issues.append({
                'line_number': visibility_issue.line_number,
                'issue_type': 'method_visibility',
                'severity': 'error',
                'description': f"Cannot access {visibility_issue.visibility_level} method '{visibility_issue.method_call}' in class '{visibility_issue.called_class}'",
                'suggested_fix': visibility_issue.suggested_fix,
                'cobol_reference': "Class Registry validation",
                'source': 'compilation_validator'
            })
        
        return issues
    
    def _process_registry_issues(self, result: RegistryValidationResult, method_body: str) -> List[Dict[str, Any]]:
        """Process registry validation results into issue dictionaries."""
        issues = []
        
        # Process field mismatches
        for field_mismatch in result.field_mismatches:
            issues.append({
                'line_number': field_mismatch.line_number,
                'issue_type': 'field_name_mismatch',
                'severity': 'error',
                'description': f"Field name mismatch: using '{field_mismatch.java_field}' but registry expects '{field_mismatch.expected_java_field}'",
                'suggested_fix': f"Change '{field_mismatch.java_field}' to '{field_mismatch.expected_java_field}' (from COBOL '{field_mismatch.cobol_field}')",
                'cobol_reference': field_mismatch.cobol_field,
                'source': 'registry_validator'
            })
        
        # Process type inconsistencies
        for type_inconsistency in result.type_inconsistencies:
            issues.append({
                'line_number': type_inconsistency.line_number,
                'issue_type': 'type_inconsistency',
                'severity': 'error',
                'description': f"Type inconsistency for field '{type_inconsistency.field_name}': using '{type_inconsistency.usage_type}' but registry defines '{type_inconsistency.registry_type}'",
                'suggested_fix': f"Use type '{type_inconsistency.registry_type}' as defined in Variable Registry",
                'cobol_reference': f"Registry definition for {type_inconsistency.field_name}",
                'source': 'registry_validator'
            })
        
        # Process missing fields
        for missing_field in result.missing_fields:
            issues.append({
                'line_number': self._find_relevant_line(method_body, missing_field),
                'issue_type': 'missing_field',
                'severity': 'error',
                'description': f"Field '{missing_field}' not found in Variable Registry",
                'suggested_fix': "Verify field name against Variable Registry or add field definition",
                'cobol_reference': f"Unknown field: {missing_field}",
                'source': 'registry_validator'
            })
        
        # Process naming violations
        for naming_violation in result.naming_violations:
            issues.append({
                'line_number': self._find_relevant_line(method_body, naming_violation),
                'issue_type': 'naming_violation',
                'severity': 'error',
                'description': f"Naming convention violation: {naming_violation}",
                'suggested_fix': self._get_architect_suggestion('naming_convention', naming_violation),
                'cobol_reference': "PascalCase naming standard",
                'source': 'registry_validator'
            })
        
        return issues
    
    def _process_import_issues(self, result: ImportAnalysisResult, method_body: str) -> List[Dict[str, Any]]:
        """Process import analysis results into issue dictionaries."""
        issues = []
        
        # Process import issues
        for import_issue in result.import_issues:
            issues.append({
                'line_number': import_issue.line_number,
                'issue_type': f'import_{import_issue.issue_type}',
                'severity': import_issue.severity,
                'description': import_issue.description,
                'suggested_fix': f"Add import: {import_issue.suggested_import}",
                'cobol_reference': "Framework requirement",
                'source': 'import_manager'
            })
        
        # Process missing imports (only those not already in class-level imports)
        for missing_import in result.missing_imports:
            issues.append({
                'line_number': 1,  # Imports go at the top
                'issue_type': 'missing_import',
                'severity': 'error',
                'description': f"Missing required import: {missing_import}",
                'suggested_fix': f"Add import statement: import {missing_import};",
                'cobol_reference': "Framework dependency",
                'source': 'import_manager'
            })
        
        # Process framework method usage for informational purposes
        for framework_usage in result.framework_usages:
            if framework_usage.required_imports:  # Only if there are missing imports
                issues.append({
                    'line_number': framework_usage.line_number,
                    'issue_type': 'framework_method_usage',
                    'severity': 'suggestion',
                    'description': f"Framework method '{framework_usage.method_call}' detected, ensure proper imports",
                    'suggested_fix': f"Verify imports: {', '.join(framework_usage.required_imports)}",
                    'cobol_reference': "Framework method call",
                    'source': 'import_manager'
                })
        
        return issues
    
    def _group_issues_by_line(self, issues: List[Dict[str, Any]]) -> Dict[int, List[Dict[str, Any]]]:
        """Group issues by line number for efficient processing."""
        grouped = {}
        for issue in issues:
            line_num = issue['line_number']
            if line_num not in grouped:
                grouped[line_num] = []
            grouped[line_num].append(issue)
        return grouped
    
    def _create_method_issues_with_context(
        self, 
        line_issues: List[Dict[str, Any]], 
        method_body: str, 
        line_number: int
    ) -> List[MethodIssue]:
        """Create MethodIssue objects with context snippets for a specific line."""
        method_issues = []
        
        # Get context snippet for this line
        context_snippet = self._extract_context_snippet(method_body, line_number)
        
        for issue in line_issues:
            method_issue = MethodIssue(
                line_number=line_number,
                issue_type=issue['issue_type'],
                severity=issue['severity'],
                description=self._enhance_description_with_persona(issue['description'], issue['issue_type']),
                suggested_fix=self._enhance_suggestion_with_persona(issue['suggested_fix'], issue['issue_type']),
                context_snippet=context_snippet,
                cobol_reference=issue['cobol_reference']
            )
            method_issues.append(method_issue)
        
        return method_issues
    
    def _extract_context_snippet(self, method_body: str, line_number: int) -> str:
        """Extract context snippet showing at least one line above and below the error."""
        lines = method_body.split('\n')
        
        # Ensure line_number is within bounds (1-indexed)
        if line_number < 1:
            line_number = 1
        if line_number > len(lines):
            line_number = len(lines)
        
        # Convert to 0-indexed for array access
        line_index = line_number - 1
        
        # Determine context range - try to get at least 3 lines total
        # Expand range if we're at the edges
        start_line = max(0, line_index - 1)
        end_line = min(len(lines), line_index + 2)
        
        # If we're at the beginning, try to get more lines after
        if start_line == 0 and end_line < len(lines):
            end_line = min(len(lines), start_line + 3)
        
        # If we're at the end, try to get more lines before
        if end_line == len(lines) and start_line > 0:
            start_line = max(0, end_line - 3)
        
        # Ensure we have at least 3 lines if possible
        while (end_line - start_line) < 3 and (start_line > 0 or end_line < len(lines)):
            if start_line > 0:
                start_line -= 1
            if end_line < len(lines) and (end_line - start_line) < 3:
                end_line += 1
        
        # Extract context lines
        context_lines = []
        for i in range(start_line, end_line):
            prefix = ">>> " if i == line_index else "    "
            context_lines.append(f"{prefix}{i + 1:3d}: {lines[i]}")
        
        return '\n'.join(context_lines)
    
    def _enhance_description_with_persona(self, description: str, issue_type: str) -> str:
        """Enhance issue description with Senior Java Architect persona insights."""
        persona_prefix = f"[{self.persona}] "
        
        # Add architectural context based on issue type
        if issue_type in ['missing_implementation', 'logic_discrepancy']:
            return f"{persona_prefix}{description}. This violates the principle of faithful COBOL-to-Java translation."
        elif issue_type in ['constructor_pattern_violation']:
            return f"{persona_prefix}{description}. This breaks Spring Boot dependency injection patterns."
        elif issue_type in ['field_name_mismatch', 'naming_violation']:
            return f"{persona_prefix}{description}. Consistent naming is crucial for maintainable enterprise code."
        elif issue_type in ['variable_shadowing']:
            return f"{persona_prefix}{description}. Variable shadowing reduces code clarity and can lead to subtle bugs."
        elif issue_type.startswith('import_'):
            return f"{persona_prefix}{description}. Proper import management is essential for clean architecture."
        else:
            return f"{persona_prefix}{description}"
    
    def _enhance_suggestion_with_persona(self, suggestion: str, issue_type: str) -> str:
        """Enhance fix suggestion with Senior Java Architect persona expertise."""
        # Add architectural reasoning to suggestions
        if issue_type == 'rounded_flag_mismatch':
            return f"{suggestion}. In enterprise financial systems, rounding consistency between COBOL and Java is critical for audit compliance."
        elif issue_type == 'constructor_pattern_violation':
            return f"{suggestion}. This follows Spring Boot best practices for dependency injection and configuration management."
        elif issue_type in ['field_name_mismatch', 'naming_violation']:
            return f"{suggestion}. This ensures consistency with the established Variable Registry and improves code readability."
        elif issue_type == 'variable_shadowing':
            return f"{suggestion}. This eliminates potential confusion and follows clean code principles."
        elif issue_type.startswith('import_'):
            return f"{suggestion}. This ensures all dependencies are properly declared and available at compile time."
        else:
            return suggestion
    
    def _get_architect_suggestion(self, category: str, context: str) -> str:
        """Get architect-level suggestion based on category and context."""
        if category == 'logic_discrepancy':
            return "Review the COBOL IR paragraph and ensure all logic constructs are properly translated to Java equivalents."
        elif category == 'naming_convention':
            if 'hyphen' in context.lower() or '-' in context:
                return "Convert hyphenated COBOL names to PascalCase Java names (e.g., ws-customer-name -> WsCustomerName)."
            else:
                return "Ensure field names follow PascalCase convention as defined in the Variable Registry."
        else:
            return "Please review and correct according to enterprise Java standards."
    
    def _find_relevant_line(self, method_body: str, search_term: str) -> int:
        """Find the most relevant line number for a given search term."""
        lines = method_body.split('\n')
        
        # Search for the term in method body
        for i, line in enumerate(lines):
            if search_term.lower() in line.lower():
                return i + 1  # Return 1-indexed line number
        
        # If not found, return line 1 as default
        return 1
    
    def _create_validation_summary(self, method_issues: List[MethodIssue], iteration_count: int) -> ValidationSummary:
        """Create validation summary from method issues."""
        error_count = len([issue for issue in method_issues if issue.severity == "error"])
        warning_count = len([issue for issue in method_issues if issue.severity == "warning"])
        suggestion_count = len([issue for issue in method_issues if issue.severity == "suggestion"])
        
        return ValidationSummary(
            total_issues=len(method_issues),
            error_count=error_count,
            warning_count=warning_count,
            suggestion_count=suggestion_count,
            validation_time_ms=0,  # Will be set by caller if needed
            iteration_count=iteration_count
        )