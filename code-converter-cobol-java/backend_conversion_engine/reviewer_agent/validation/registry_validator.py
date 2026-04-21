"""Registry validator for Variable Registry cross-reference validation."""

import re
from typing import List, Dict, Set, Optional, Tuple, Any
from dataclasses import dataclass
from dataclasses_json import dataclass_json

from ..models.registry_models import VariableRegistry, FieldDefinition
from ..models.validation_models import ValidationIssue


@dataclass_json
@dataclass
class FieldMismatch:
    """Represents a field mismatch found during validation."""
    
    used_field_name: str
    expected_field_name: str
    mismatch_type: str  # "case", "spelling", "type", "hyphenated", "non_standard"
    line_number: int
    cobol_reference: Optional[str] = None


@dataclass_json
@dataclass
class TypeInconsistency:
    """Represents a type inconsistency between method usage and registry."""
    
    field_name: str
    expected_type: str
    actual_type: str
    line_number: int
    description: str


@dataclass_json
@dataclass
class ArchitecturalConflict:
    """Represents a collision where multiple COBOL variables map to same PascalCase name."""
    
    pascal_case_name: str
    conflicting_cobol_names: List[str]
    description: str


@dataclass_json
@dataclass
class RegistryValidationResult:
    """Result of registry validation."""
    
    registry_consistent: bool
    field_mismatches: List[FieldMismatch]
    type_inconsistencies: List[TypeInconsistency]
    architectural_conflicts: List[ArchitecturalConflict]
    validation_issues: List[ValidationIssue]


class RegistryValidator:
    """Validates field usage against Variable Registry with strict naming enforcement."""
    
    def __init__(self):
        """Initialize the registry validator."""
        # Regex patterns for field extraction - focus on this.fieldName patterns
        self.field_reference_patterns = [
            # Direct field access: this.fieldName (most important for registry validation)
            r'\bthis\.([a-zA-Z_][a-zA-Z0-9_-]*)\b',
            # Standalone field access: fieldName (without this.)
            r'\b([a-zA-Z_][a-zA-Z0-9_-]*)\s*(?=[;,\)\s]|$)',
        ]
        
        # Hyphenated name pattern - matches names with hyphens
        self.hyphenated_pattern = r'[a-zA-Z0-9_]*-[a-zA-Z0-9_-]*'
        
        # PascalCase pattern (starts with uppercase)
        self.pascal_case_pattern = r'^[A-Z][a-zA-Z0-9]*$'
        
        # camelCase pattern (starts with lowercase)
        self.camel_case_pattern = r'^[a-z][a-zA-Z0-9]*$'
    
    
    def validate_enhanced_registry_type_consistency(self, registry_data: Dict[str, Any]) -> List[ValidationIssue]:
        """
        Validate Enhanced Variable Registry type consistency.
        
        Specifically checks for numeric COBOL fields incorrectly mapped to String
        instead of appropriate numeric types (Integer/BigDecimal).
        
        Args:
            registry_data: Enhanced Variable Registry data
            
        Returns:
            List of validation issues found
        """
        issues = []
        
        try:
            field_mappings = registry_data.get("field_type_mappings", {})
            
            for field_name, field_data in field_mappings.items():
                if isinstance(field_data, dict):
                    cobol_type_info = field_data.get("cobol_type_info", {})
                    pic_clause = cobol_type_info.get("pic_clause", "")
                    purpose = cobol_type_info.get("purpose", "")
                    java_type = cobol_type_info.get("java_type", "")
                    dao_parsing_type = cobol_type_info.get("dao_parsing_type", "")
                    
                    # Check for numeric fields incorrectly mapped to String
                    if purpose == "NUMERIC" and pic_clause:
                        if re.match(r'^9\([0-9]+\)$', pic_clause.strip()):
                            # This is a numeric PIC clause like 9(3) - SR-SCORE-1 case
                            if java_type == "String":
                                issues.append(ValidationIssue(
                                    line_number=0,
                                    issue_type="enhanced_registry_type_inconsistency",
                                    severity="error",
                                    description=f"Numeric field {field_name} with PIC {pic_clause} incorrectly mapped to String",
                                    suggested_fix=f"Change java_type from String to BigDecimal for field {field_name}",
                                    code_snippet=f"Field: {field_name}, PIC: {pic_clause}, Current Type: {java_type}",
                                    cobol_reference=f"PIC {pic_clause}"
                                ))
                            
                            if dao_parsing_type == "String":
                                issues.append(ValidationIssue(
                                    line_number=0,
                                    issue_type="enhanced_registry_dao_type_inconsistency",
                                    severity="error",
                                    description=f"Numeric field {field_name} has dao_parsing_type as String",
                                    suggested_fix=f"Change dao_parsing_type from String to BigDecimal for field {field_name}",
                                    code_snippet=f"Field: {field_name}, PIC: {pic_clause}, DAO Type: {dao_parsing_type}",
                                    cobol_reference=f"PIC {pic_clause}"
                                ))
                    
                    # Check for type consistency between cobol_type_info and field-level types
                    field_domain_type = field_data.get("domain_type", "")
                    field_dao_type = field_data.get("dao_parsing_type", "")
                    
                    if java_type != field_domain_type:
                        issues.append(ValidationIssue(
                            line_number=0,
                            issue_type="enhanced_registry_domain_type_mismatch",
                            severity="warning",
                            description=f"Inconsistent domain type for {field_name}",
                            suggested_fix=f"Ensure cobol_type_info.java_type matches field.domain_type",
                            code_snippet=f"cobol_type_info.java_type={java_type}, field.domain_type={field_domain_type}",
                            cobol_reference=""
                        ))
                    
                    if dao_parsing_type != field_dao_type:
                        issues.append(ValidationIssue(
                            line_number=0,
                            issue_type="enhanced_registry_dao_type_mismatch",
                            severity="warning",
                            description=f"Inconsistent DAO parsing type for {field_name}",
                            suggested_fix=f"Ensure cobol_type_info.dao_parsing_type matches field.dao_parsing_type",
                            code_snippet=f"cobol_type_info.dao_parsing_type={dao_parsing_type}, field.dao_parsing_type={field_dao_type}",
                            cobol_reference=""
                        ))
        
        except Exception as e:
            issues.append(ValidationIssue(
                line_number=0,
                issue_type="enhanced_registry_validation_error",
                severity="error",
                description=f"Failed to validate Enhanced Variable Registry: {e}",
                suggested_fix="Check Enhanced Variable Registry format and content",
                code_snippet="",
                cobol_reference=""
            ))
        
        return issues

    def validate_field_usage(self, method_body: str, variable_registry: VariableRegistry) -> RegistryValidationResult:
        """
        Validates field usage in method body against Variable Registry.
        
        Args:
            method_body: The Java method body to validate
            variable_registry: The Variable Registry to validate against
            
        Returns:
            RegistryValidationResult with all validation findings
        """
        field_mismatches = []
        type_inconsistencies = []
        architectural_conflicts = []
        validation_issues = []
        
        # Extract field references from method body
        field_references = self._extract_field_references(method_body)
        
        # Check for architectural conflicts (multiple COBOL names mapping to same PascalCase)
        conflicts = self._detect_architectural_conflicts(variable_registry)
        architectural_conflicts.extend(conflicts)
        
        # Validate each field reference
        for field_ref in field_references:
            field_name = field_ref['name']
            line_number = field_ref['line_number']
            
            # Check for hyphenated COBOL names
            if self._is_hyphenated_name(field_name):
                mismatch = FieldMismatch(
                    used_field_name=field_name,
                    expected_field_name="",
                    mismatch_type="hyphenated",
                    line_number=line_number,
                    cobol_reference=field_name
                )
                field_mismatches.append(mismatch)
                
                issue = ValidationIssue(
                    issue_type="registry_validation",
                    severity="error",
                    description=f"Hyphenated COBOL name '{field_name}' not allowed in Java code",
                    suggested_fix=f"Use PascalCase equivalent from Variable Registry"
                )
                validation_issues.append(issue)
                continue
            
            # Check for non-standard casing
            if not self._is_standard_casing(field_name):
                mismatch = FieldMismatch(
                    used_field_name=field_name,
                    expected_field_name="",
                    mismatch_type="non_standard",
                    line_number=line_number
                )
                field_mismatches.append(mismatch)
                
                issue = ValidationIssue(
                    issue_type="registry_validation",
                    severity="error",
                    description=f"Non-standard casing '{field_name}' not found in deterministic registry",
                    suggested_fix="Use exact field name from Variable Registry with proper PascalCase"
                )
                validation_issues.append(issue)
                continue
            
            # Validate field exists in registry
            field_def = variable_registry.get_field_definition(field_name)
            if not field_def:
                # Try to find similar field names (case mismatch)
                similar_field = self._find_similar_field(field_name, variable_registry)
                if similar_field:
                    mismatch = FieldMismatch(
                        used_field_name=field_name,
                        expected_field_name=similar_field.java_name,
                        mismatch_type="case",
                        line_number=line_number,
                        cobol_reference=similar_field.cobol_name
                    )
                    field_mismatches.append(mismatch)
                    
                    issue = ValidationIssue(
                        issue_type="registry_validation",
                        severity="error",
                        description=f"Case mismatch: '{field_name}' should be '{similar_field.java_name}'",
                        suggested_fix=f"Change '{field_name}' to '{similar_field.java_name}'"
                    )
                    validation_issues.append(issue)
                else:
                    mismatch = FieldMismatch(
                        used_field_name=field_name,
                        expected_field_name="",
                        mismatch_type="spelling",
                        line_number=line_number
                    )
                    field_mismatches.append(mismatch)
                    
                    issue = ValidationIssue(
                        issue_type="registry_validation",
                        severity="error",
                        description=f"Field '{field_name}' not found in Variable Registry",
                        suggested_fix="Use correct field name from Variable Registry"
                    )
                    validation_issues.append(issue)
            else:
                # Validate type consistency if we can infer the expected type
                type_issue = self._validate_type_consistency(field_ref, field_def, method_body)
                if type_issue:
                    type_inconsistencies.append(type_issue)
                    
                    issue = ValidationIssue(
                        issue_type="registry_validation",
                        severity="warning",
                        description=type_issue.description,
                        suggested_fix=f"Ensure '{field_name}' is used as {type_issue.expected_type}"
                    )
                    validation_issues.append(issue)
        
        # Check for COBOL-to-Java field mapping verification
        cobol_mapping_issues = self._validate_cobol_to_java_mapping(method_body, variable_registry)
        validation_issues.extend(cobol_mapping_issues)
        
        registry_consistent = (
            len(field_mismatches) == 0 and 
            len(type_inconsistencies) == 0 and 
            len(architectural_conflicts) == 0
        )
        
        return RegistryValidationResult(
            registry_consistent=registry_consistent,
            field_mismatches=field_mismatches,
            type_inconsistencies=type_inconsistencies,
            architectural_conflicts=architectural_conflicts,
            validation_issues=validation_issues
        )
    
    def _extract_field_references(self, method_body: str) -> List[Dict[str, any]]:
        """Extract field references from method body with line numbers."""
        field_references = []
        lines = method_body.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            # Skip comments and string literals
            if '//' in line:
                line = line[:line.index('//')]
            
            # Only extract this.fieldName patterns for registry validation
            # This is the most reliable way to identify actual field references
            this_pattern = r'\bthis\.([a-zA-Z_][a-zA-Z0-9_-]*)\b'
            matches = re.finditer(this_pattern, line)
            for match in matches:
                field_name = match.group(1)
                if not self._is_java_keyword_or_common_method(field_name):
                    field_references.append({
                        'name': field_name,
                        'line_number': line_num,
                        'context': line.strip()
                    })
        
        # Remove duplicates while preserving order
        seen = set()
        unique_refs = []
        for ref in field_references:
            key = (ref['name'], ref['line_number'])
            if key not in seen:
                seen.add(key)
                unique_refs.append(ref)
        
        return unique_refs
    
    def _is_java_type(self, name: str) -> bool:
        """Check if name is a Java type."""
        java_types = {
            'String', 'int', 'Integer', 'boolean', 'Boolean', 'double', 'Double',
            'float', 'Float', 'long', 'Long', 'short', 'Short', 'byte', 'Byte',
            'char', 'Character', 'BigDecimal', 'BigInteger', 'Object', 'List',
            'Map', 'Set', 'Collection', 'ArrayList', 'HashMap', 'HashSet'
        }
        return name in java_types
    
    def _is_hyphenated_name(self, field_name: str) -> bool:
        """Check if field name contains hyphens."""
        return '-' in field_name
    
    def _is_standard_casing(self, field_name: str) -> bool:
        """Check if field name follows standard PascalCase or camelCase."""
        return (bool(re.match(self.pascal_case_pattern, field_name)) or 
                bool(re.match(self.camel_case_pattern, field_name)))
    
    def _find_similar_field(self, field_name: str, registry: VariableRegistry) -> Optional[FieldDefinition]:
        """Find similar field name in registry (case-insensitive match)."""
        field_name_lower = field_name.lower()
        
        for field_def in registry.field_mappings.values():
            if field_def.java_name.lower() == field_name_lower:
                return field_def
        
        return None
    
    def _validate_type_consistency(self, field_ref: Dict[str, any], field_def: FieldDefinition, method_body: str) -> Optional[TypeInconsistency]:
        """Validate type consistency between usage and registry definition."""
        field_name = field_ref['name']
        line_number = field_ref['line_number']
        context = field_ref['context']
        
        # Infer expected type from usage context
        expected_type = self._infer_type_from_context(context, field_name)
        if not expected_type:
            return None
        
        # Check if registry type matches expected type
        registry_type = field_def.data_type
        if not self._types_compatible(expected_type, registry_type):
            return TypeInconsistency(
                field_name=field_name,
                expected_type=registry_type,
                actual_type=expected_type,
                line_number=line_number,
                description=f"Type mismatch: '{field_name}' used as {expected_type} but registry defines it as {registry_type}"
            )
        
        return None
    
    def _infer_type_from_context(self, context: str, field_name: str) -> Optional[str]:
        """Infer the expected type from usage context."""
        # BigDecimal operations
        if re.search(r'\b' + re.escape(field_name) + r'\s*\.\s*(?:add|subtract|multiply|divide)', context):
            return "BigDecimal"
        
        # String operations
        if re.search(r'\b' + re.escape(field_name) + r'\s*\.\s*(?:toString|equals|substring|length)', context):
            return "String"
        
        # Numeric operations
        if re.search(r'\b' + re.escape(field_name) + r'\s*[+\-*/]', context):
            return "numeric"
        
        # Boolean operations
        if re.search(r'\b' + re.escape(field_name) + r'\s*(?:&&|\|\||!)', context):
            return "boolean"
        
        return None
    
    def _types_compatible(self, expected_type: str, registry_type: str) -> bool:
        """Check if types are compatible."""
        # Exact match
        if expected_type == registry_type:
            return True
        
        # Numeric compatibility
        numeric_types = {"int", "Integer", "BigDecimal", "double", "Double", "numeric"}
        if expected_type in numeric_types and registry_type in numeric_types:
            return True
        
        # String compatibility
        string_types = {"String", "char", "Character"}
        if expected_type in string_types and registry_type in string_types:
            return True
        
        return False
    
    def _detect_architectural_conflicts(self, registry: VariableRegistry) -> List[ArchitecturalConflict]:
        """Detect when multiple COBOL variables map to same PascalCase name."""
        conflicts = []
        pascal_case_mapping = {}
        
        # Group COBOL names by their PascalCase equivalent
        for cobol_name, java_name in registry.cobol_to_java_name_mappings.items():
            pascal_case_name = self._to_pascal_case(java_name)
            if pascal_case_name not in pascal_case_mapping:
                pascal_case_mapping[pascal_case_name] = []
            pascal_case_mapping[pascal_case_name].append(cobol_name)
        
        # Find conflicts (multiple COBOL names mapping to same PascalCase)
        for pascal_case_name, cobol_names in pascal_case_mapping.items():
            if len(cobol_names) > 1:
                conflict = ArchitecturalConflict(
                    pascal_case_name=pascal_case_name,
                    conflicting_cobol_names=cobol_names,
                    description=f"Multiple COBOL variables ({', '.join(cobol_names)}) map to same PascalCase name '{pascal_case_name}'"
                )
                conflicts.append(conflict)
        
        return conflicts
    
    def _to_pascal_case(self, name: str) -> str:
        """Convert name to PascalCase."""
        if not name:
            return name
        
        # If already PascalCase, return as is
        if re.match(self.pascal_case_pattern, name):
            return name
            
        # Remove hyphens and underscores, capitalize each word
        words = re.split(r'[-_]', name.lower())
        return ''.join(word.capitalize() for word in words if word)
    
    def _validate_cobol_to_java_mapping(self, method_body: str, registry: VariableRegistry) -> List[ValidationIssue]:
        """Validate COBOL field references have corresponding Java field usage."""
        issues = []
        
        # Look for COBOL field references in comments or documentation
        cobol_references = self._extract_cobol_references(method_body)
        
        for cobol_ref in cobol_references:
            java_name = registry.get_java_field_name(cobol_ref['name'])
            if java_name:
                # Check if corresponding Java field is used in method
                if not self._field_used_in_method(java_name, method_body):
                    issue = ValidationIssue(
                        issue_type="registry_validation",
                        severity="warning",
                        description=f"COBOL field '{cobol_ref['name']}' referenced but corresponding Java field '{java_name}' not used",
                        suggested_fix=f"Use Java field '{java_name}' in method implementation"
                    )
                    issues.append(issue)
        
        return issues
    
    def _extract_cobol_references(self, method_body: str) -> List[Dict[str, any]]:
        """Extract COBOL field references from comments and documentation."""
        cobol_refs = []
        lines = method_body.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            # Look for COBOL references in comments
            if '//' in line or '/*' in line or '*' in line:
                # Extract potential COBOL field names (typically uppercase with hyphens)
                cobol_pattern = r'\b[A-Z][A-Z0-9-]*[A-Z0-9]\b'
                matches = re.finditer(cobol_pattern, line)
                for match in matches:
                    cobol_name = match.group()
                    if len(cobol_name) > 2:  # Filter out short matches
                        cobol_refs.append({
                            'name': cobol_name,
                            'line_number': line_num,
                            'context': line.strip()
                        })
        
        return cobol_refs
    
    def _field_used_in_method(self, field_name: str, method_body: str) -> bool:
        """Check if a field is used in the method body."""
        # Look for field usage patterns
        patterns = [
            rf'\b{re.escape(field_name)}\b',
            rf'\bthis\.{re.escape(field_name)}\b'
        ]
        
        for pattern in patterns:
            if re.search(pattern, method_body):
                return True
        
        return False
    
    def _is_java_keyword_or_common_method(self, name: str) -> bool:
        """Check if name is a Java keyword or common method name."""
        java_keywords = {
            'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch', 'char',
            'class', 'const', 'continue', 'default', 'do', 'double', 'else', 'enum',
            'extends', 'final', 'finally', 'float', 'for', 'goto', 'if', 'implements',
            'import', 'instanceof', 'int', 'interface', 'long', 'native', 'new', 'null',
            'package', 'private', 'protected', 'public', 'return', 'short', 'static',
            'strictfp', 'super', 'switch', 'synchronized', 'this', 'throw', 'throws',
            'transient', 'try', 'void', 'volatile', 'while', 'true', 'false'
        }
        
        common_methods = {
            'toString', 'equals', 'hashCode', 'compareTo', 'add', 'subtract', 'multiply',
            'divide', 'length', 'size', 'isEmpty', 'contains', 'get', 'set', 'put',
            'remove', 'clear', 'clone', 'valueOf', 'parse', 'format'
        }
        
        # Common constants
        common_constants = {
            'ZERO', 'ONE', 'TEN', 'TRUE', 'FALSE', 'MAX_VALUE', 'MIN_VALUE'
        }
        
        return name.lower() in java_keywords or name in common_methods or name in common_constants