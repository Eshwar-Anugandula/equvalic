"""
Blueprint Generator Enhancements - Phase 1 Critical Fixes
Implements missing features for complete manifest generation

This module enhances blueprint_generator.py with:
1. Working storage variable extraction (program-specific)
2. Program type classification (MAIN vs SUBPROGRAM)
3. Picture clause formatting details
4. Spring Boot annotations
5. Complete method signatures
"""

from typing import Dict, Any, List, Optional
import re
from pathlib import Path


class BlueprintGeneratorEnhancements:
    """Enhancement methods for Blueprint Generator"""
    
    # =========================================================================
    # FIX 1: Extract All Working Storage Variables (Not Just Copybook)
    # =========================================================================
    
    def _extract_working_storage_variables(self, ir_data: Dict[str, Any], 
                                          program_name: str) -> List[Dict[str, Any]]:
        """
        Extract ALL working storage variables for a program
        Including program-specific variables not in copybooks
        
        Args:
            ir_data: IR data for the program
            program_name: Name of the program
            
        Returns:
            List of working storage variable definitions
        """
        working_storage = []
        
        # Get working storage section from IR
        data_model = ir_data.get("data_model", {})
        records = data_model.get("records", [])
        
        for record in records:
            # Check if this is from working storage
            metadata = record.get("metadata", {})
            section = metadata.get("section", "")
            
            if section != "WORKING-STORAGE":
                continue
            
            # Skip copybook records (they're handled separately)
            if record.get("copybook_source"):
                continue
            
            # Extract variable information
            var_info = self._create_working_storage_variable_info(record, program_name)
            if var_info:
                working_storage.append(var_info)
        
        return working_storage
    
    def _create_working_storage_variable_info(self, record: Dict[str, Any],
                                             program_name: str) -> Optional[Dict[str, Any]]:
        """Create detailed variable information for working storage"""
        
        name = record.get("name")
        if not name:
            return None
        
        # Get field information
        fields = record.get("fields", [])
        level = record.get("level", 1)
        
        # Determine if this is a group or elementary item
        is_group = len(fields) > 0 and not any(f.get("pic") for f in fields[:1])
        
        if is_group:
            # Group item - extract all child fields
            return self._create_group_variable_info(record, program_name)
        else:
            # Elementary item
            return self._create_elementary_variable_info(record, program_name)
    
    def _create_elementary_variable_info(self, record: Dict[str, Any],
                                        program_name: str) -> Dict[str, Any]:
        """Create info for elementary working storage variable"""
        
        name = record.get("name")
        fields = record.get("fields", [])
        
        # Get PIC clause (might be in first field)
        pic = None
        usage = None
        initial_value = None
        
        if fields:
            first_field = fields[0]
            pic = first_field.get("pic")
            usage = first_field.get("usage")
            initial_value = first_field.get("initial_value")
        
        # Map COBOL type to Java type
        java_type = self._map_cobol_type_to_java(pic, usage)
        
        var_info = {
            "name": name,
            "java_name": self._to_java_field_name(name),
            "type": java_type,
            "pic": pic,
            "usage": usage,
            "level": record.get("level", 1),
            "initial_value": initial_value,
            "scope": "service_level",
            "program": program_name
        }
        
        # Add formatting details for edited pictures
        if pic and self._is_edited_picture(pic):
            var_info["formatting_details"] = self._generate_formatting_details(pic)
        
        # Extract condition names (88-level)
        conditions = record.get("conditions", [])
        if conditions:
            var_info["condition_names"] = self._convert_conditions_to_manifest(conditions, name)
        
        return var_info
    
    def _create_group_variable_info(self, record: Dict[str, Any],
                                   program_name: str) -> Dict[str, Any]:
        """Create info for group working storage variable"""
        
        name = record.get("name")
        fields = record.get("fields", [])
        
        var_info = {
            "name": name,
            "java_name": self._to_java_class_name(name),
            "type": "GROUP",
            "level": record.get("level", 1),
            "scope": "service_level",
            "program": program_name,
            "fields": []
        }
        
        # Extract child fields
        for field in fields:
            field_info = {
                "name": field.get("name"),
                "java_name": self._to_java_field_name(field.get("name")),
                "type": self._map_cobol_type_to_java(field.get("pic"), field.get("usage")),
                "pic": field.get("pic"),
                "level": field.get("level"),
                "parent_field": name
            }
            var_info["fields"].append(field_info)
        
        return var_info
    
    def _convert_conditions_to_manifest(self, conditions: List[Dict],
                                       parent_field: str) -> List[Dict[str, Any]]:
        """Convert IR conditions to manifest format with Java implementations"""
        
        condition_list = []
        
        for condition in conditions:
            cond_name = condition.get("name")
            values = condition.get("condition_values", [])
            
            # Generate Java method name
            java_method = self._generate_condition_method_name(cond_name)
            
            # Generate Java implementation
            java_impl = self._generate_condition_implementation(
                cond_name,
                java_method,
                values,
                parent_field
            )
            
            condition_info = {
                "name": cond_name,
                "java_name": java_method,
                "values": values,
                "java_implementation": java_impl,
                "parent_field": parent_field
            }
            
            condition_list.append(condition_info)
        
        return condition_list
    
    def _generate_condition_method_name(self, condition_name: str) -> str:
        """Generate Java method name for condition (e.g., WS-OP-ADD -> isOpAdd, WS-SUCCESS -> isSuccess)"""
        # Remove WS- prefix
        name = condition_name
        if name.startswith("WS-"):
            name = name[3:]
        
        # Convert to camelCase: OP-ADD -> opAdd
        parts = name.split("-")
        if len(parts) == 1:
            # Single word: SUCCESS -> success
            camel = parts[0].lower()
        else:
            # Multiple words: OP-ADD -> opAdd
            camel = parts[0].lower() + "".join(p.capitalize() for p in parts[1:])
        
        # Add 'is' prefix and capitalize first letter: opAdd -> isOpAdd
        return f"is{camel[0].upper()}{camel[1:]}" if camel else "is"
    
    def _generate_condition_implementation(self, condition_name: str,
                                          java_method: str,
                                          values: List[str],
                                          parent_field: str) -> str:
        """Generate Java method implementation for condition check"""
        
        java_field = self._to_java_field_name(parent_field)
        
        if len(values) == 1:
            value = values[0]
            if value.isdigit():
                condition = f'new BigDecimal("{value}").equals({java_field})'
            else:
                condition = f'"{value}".equals({java_field}.trim())'
        else:
            checks = []
            for value in values:
                if value.isdigit():
                    checks.append(f'new BigDecimal("{value}").equals({java_field})')
                else:
                    checks.append(f'"{value}".equals({java_field}.trim())')
            condition = " || ".join(checks)
        
        return f"public boolean {java_method}() {{ return {condition}; }}"
    
    # =========================================================================
    # FIX 2: Program Type Classification
    # =========================================================================
    
    def _classify_program_type(self, ir_data: Dict[str, Any], 
                              program_name: str) -> Dict[str, Any]:
        """
        Classify program as MAIN_PROGRAM or SUBPROGRAM
        
        Criteria:
        - Has LINKAGE SECTION -> SUBPROGRAM
        - PROCEDURE DIVISION USING -> SUBPROGRAM
        - Contains GOBACK -> SUBPROGRAM
        - Contains STOP RUN -> MAIN_PROGRAM
        """
        
        # Check for LINKAGE SECTION
        data_model = ir_data.get("data_model", {})
        has_linkage = any(
            r.get("metadata", {}).get("section") == "LINKAGE"
            for r in data_model.get("records", [])
        )
        
        # Check for USING clause in PROCEDURE DIVISION
        procedure_div = ir_data.get("procedure_division", {})
        using_params = procedure_div.get("using_parameters", [])
        has_using = len(using_params) > 0
        
        # Check for GOBACK vs STOP RUN
        has_goback = self._contains_statement_type(ir_data, "GOBACK")
        has_stop_run = self._contains_statement_type(ir_data, "STOP")
        
        # Determine program type
        if has_linkage or has_using or has_goback:
            program_type = "SUBPROGRAM"
            entry_point = False
            java_main_method = False
            termination = "GOBACK"
        else:
            program_type = "MAIN_PROGRAM"
            entry_point = True
            java_main_method = True
            termination = "STOP_RUN"
        
        return {
            "name": program_name,
            "type": program_type,
            "entry_point": entry_point,
            "has_linkage_section": has_linkage,
            "has_using_clause": has_using,
            "using_parameters": using_params,
            "termination_type": termination,
            "java_class": self._to_java_class_name(program_name) + "Service",
            "java_main_method": java_main_method,
            "spring_boot_application": java_main_method,
            "description": f"{'Main program' if program_type == 'MAIN_PROGRAM' else 'Subprogram'} {program_name}"
        }
    
    def _contains_statement_type(self, ir_data: Dict[str, Any], 
                                 statement_type: str) -> bool:
        """Check if IR contains a specific statement type"""
        
        procedure_div = ir_data.get("procedure_division", {})
        paragraphs = procedure_div.get("paragraphs", [])
        
        for paragraph in paragraphs:
            statements = paragraph.get("statements", [])
            for stmt in statements:
                if stmt.get("stype") == statement_type:
                    return True
        
        return False
    
    # =========================================================================
    # FIX 3: Picture Clause Formatting Details
    # =========================================================================
    
    def _is_edited_picture(self, pic: str) -> bool:
        """Check if picture clause is edited (for formatting)"""
        if not pic:
            return False
        
        edited_chars = ['Z', ',', '.', '+', '-', 'CR', 'DB', '$', '*', 'B', '/', '0']
        return any(char in pic.upper() for char in edited_chars)
    
    def _generate_formatting_details(self, pic: str) -> Dict[str, Any]:
        """Generate formatting details for edited picture clauses"""
        
        details = {
            "type": "NUMERIC_EDITED",
            "original_pic": pic,
            "zero_suppression": 'Z' in pic,
            "decimal_point": '.' in pic,
            "sign_trailing": pic.endswith('-') or pic.endswith('+'),
            "sign_leading": pic.startswith('-') or pic.startswith('+'),
            "currency_symbol": '$' in pic,
            "credit_debit": 'CR' in pic or 'DB' in pic
        }
        
        # Generate Java DecimalFormat pattern
        pattern = self._pic_to_decimal_format_pattern(pic)
        
        details["java_implementation"] = {
            "formatter": "DecimalFormat",
            "pattern": pattern,
            "code": f'new DecimalFormat("{pattern}").format(value)',
            "requires_imports": ["java.text.DecimalFormat"]
        }
        
        return details
    
    def _pic_to_decimal_format_pattern(self, pic: str) -> str:
        """Convert COBOL PIC clause to Java DecimalFormat pattern"""
        
        # Simple conversion - can be enhanced
        if 'Z' in pic and '.' in pic:
            # Zero-suppressed with decimal
            if pic.endswith('-'):
                return "#,##0.00;(#,##0.00)"
            else:
                return "#,##0.00"
        elif 'Z' in pic:
            # Zero-suppressed integer
            return "#,##0"
        elif '9' in pic and '.' in pic:
            # Fixed decimal
            return "0.00"
        else:
            # Default
            return "0"
    
    # =========================================================================
    # FIX 4: Spring Boot Annotations
    # =========================================================================
    
    def _add_spring_annotations(self, service_info: Dict[str, Any],
                               program_classification: Dict[str, Any]) -> Dict[str, Any]:
        """Add Spring Boot annotations to service"""
        
        annotations = {
            "class_level": ["@Service"],
            "field_level": {},
            "method_level": {}
        }
        
        # Add scope annotation
        annotations["class_level"].append('@Scope("prototype")')
        
        # For main program, add @PostConstruct to entry method
        if program_classification["type"] == "MAIN_PROGRAM":
            methods = service_info.get("methods", [])
            if methods:
                entry_method = methods[0]["name"]
                annotations["method_level"][entry_method] = ["@PostConstruct"]
        
        # Add @Autowired for dependencies
        dependencies = service_info.get("dependencies", [])
        if dependencies:
            for dep in dependencies:
                dep_field_name = self._to_java_field_name(dep)
                annotations["field_level"][dep_field_name] = ["@Autowired"]
        
        # Add @Component if needed
        if program_classification["spring_boot_application"]:
            annotations["class_level"].insert(0, "@SpringBootApplication")
        
        service_info["spring_annotations"] = annotations
        return service_info
    
    # =========================================================================
    # FIX 5: Complete Method Signatures with Parameters
    # =========================================================================
    
    def _enhance_method_signatures(self, methods: List[Dict[str, Any]],
                                   linkage_section: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enhance method signatures with complete parameter information"""
        
        for method in methods:
            # Check if this is the entry method (first method)
            if method.get("mapped_from_paragraph") == "0000-MAIN-PROCESS":
                # Add parameters from LINKAGE SECTION
                if linkage_section:
                    method["parameters"] = self._convert_linkage_to_parameters(linkage_section)
                    method["java_signature"] = self._generate_java_signature(
                        method["name"],
                        method["return_type"],
                        method["parameters"]
                    )
        
        return methods
    
    def _convert_linkage_to_parameters(self, linkage_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Convert LINKAGE SECTION records to method parameters"""
        
        parameters = []
        
        for record in linkage_records:
            param = {
                "name": record.get("name"),
                "java_name": self._to_java_field_name(record.get("name")),
                "type": self._determine_parameter_type(record),
                "passing_mode": "BY_REFERENCE",  # COBOL default
                "mutability": "MUTABLE",
                "description": f"Parameter from LINKAGE SECTION"
            }
            parameters.append(param)
        
        return parameters
    
    def _determine_parameter_type(self, record: Dict[str, Any]) -> str:
        """Determine Java type for parameter"""
        
        # Check if this is a copybook record
        copybook_source = record.get("copybook_source")
        if copybook_source:
            # Use copybook class name
            return self._to_java_class_name(copybook_source)
        
        # Check if it's a group
        fields = record.get("fields", [])
        if fields:
            # Group - create class name from record name
            return self._to_java_class_name(record.get("name"))
        
        # Elementary - use field type
        if fields:
            pic = fields[0].get("pic")
            usage = fields[0].get("usage")
            return self._map_cobol_type_to_java(pic, usage)
        
        return "Object"
    
    def _generate_java_signature(self, method_name: str,
                                 return_type: str,
                                 parameters: List[Dict[str, Any]]) -> str:
        """Generate complete Java method signature"""
        
        param_strings = []
        for param in parameters:
            param_strings.append(f"{param['type']} {param['java_name']}")
        
        params = ", ".join(param_strings)
        return f"public {return_type} {method_name}({params})"
    
    # =========================================================================
    # HELPER METHODS
    # =========================================================================
    
    def _to_java_field_name(self, cobol_name: str) -> str:
        """Convert COBOL name to Java field name (camelCase)"""
        if not cobol_name:
            return ""
        
        # Remove WS- prefix if present
        name = cobol_name
        if name.startswith("WS-"):
            name = name[3:]
        
        # Split by hyphen or underscore
        parts = re.split(r'[-_]', name)
        
        # Convert to camelCase
        return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])
    
    def _to_java_class_name(self, cobol_name: str) -> str:
        """Convert COBOL name to Java class name (PascalCase)"""
        if not cobol_name:
            return ""
        
        # Split by hyphen or underscore
        parts = re.split(r'[-_]', cobol_name)
        
        # Convert to PascalCase
        return "".join(p.capitalize() for p in parts)
    
    def _map_cobol_type_to_java(self, pic: Optional[str], 
                               usage: Optional[str]) -> str:
        """Map COBOL PIC clause to Java type"""
        
        if not pic:
            return "Object"
        
        pic_upper = pic.upper()
        
        # Check for COMP-3 (packed decimal)
        if usage and ("COMP-3" in usage.upper() or "COMPUTATIONAL-3" in usage.upper()):
            return "BigDecimal"
        
        # Numeric types
        if '9' in pic_upper:
            if 'V' in pic_upper or '.' in pic_upper:
                # Decimal
                return "BigDecimal"
            else:
                # Integer
                digit_count = pic_upper.count('9')
                if digit_count <= 4:
                    return "Integer"
                elif digit_count <= 9:
                    return "Long"
                else:
                    return "BigDecimal"
        
        # Alphanumeric
        if 'X' in pic_upper or 'A' in pic_upper:
            return "String"
        
        return "String"

    # =========================================================================
    # PHASE 3: CODE GENERATION ARTIFACTS (Repository, Imports, Exceptions)
    # =========================================================================
    
    def generate_repositories(self, ir_data: Dict[str, Any], 
                             manifest: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate repository classes for domain entities
        100% GENERIC - Works for ANY COBOL file
        
        Pattern: For EVERY domain class → Create repository
        """
        repositories = []
        
        # Scan ALL classes (not hardcoded)
        for cls in manifest.get('classes', []):
            
            # Detect DOMAIN type (pattern-based)
            if cls.get('type') == 'DOMAIN':
                
                # Extract name dynamically
                entity_name = cls.get('name')
                if not entity_name:
                    continue
                
                # Build repository definition
                repo = {
                    'name': f"{entity_name}Repository",
                    'type': 'REPOSITORY',
                    'module': cls.get('module'),
                    'package': cls.get('package', '').replace('.model', '.repository'),
                    'file_path': self._generate_file_path(
                        cls.get('module'),
                        cls.get('package', '').replace('.model', '.repository'),
                        f"{entity_name}Repository"
                    ),
                    'entity': entity_name,
                    'extends': 'JpaRepository',
                    'type_parameters': [entity_name, 'Long'],
                    'methods': self._generate_repository_methods(cls, entity_name)
                }
                
                repositories.append(repo)
        
        # Add repositories to manifest
        if repositories:
            manifest['classes'].extend(repositories)
        
        return manifest
    
    def _generate_repository_methods(self, domain_class: Dict[str, Any],
                                     entity_name: str) -> List[Dict[str, Any]]:
        """
        Generate CRUD methods for repository
        100% GENERIC - Based on entity structure
        """
        methods = []
        
        # Standard CRUD methods (always generated)
        methods.extend([
            {
                'name': 'findAll',
                'return_type': f"List<{entity_name}>",
                'parameters': [],
                'description': f'Find all {entity_name} entities'
            },
            {
                'name': 'findById',
                'return_type': f"Optional<{entity_name}>",
                'parameters': [{'type': 'Long', 'name': 'id'}],
                'description': f'Find {entity_name} by ID'
            },
            {
                'name': 'save',
                'return_type': entity_name,
                'parameters': [{'type': entity_name, 'name': 'entity'}],
                'description': f'Save {entity_name} entity'
            },
            {
                'name': 'deleteById',
                'return_type': 'void',
                'parameters': [{'type': 'Long', 'name': 'id'}],
                'description': f'Delete {entity_name} by ID'
            }
        ])
        
        # Generate custom finder methods based on fields
        records = domain_class.get('records', [])
        for record in records:
            fields = record.get('fields', [])
            for field in fields[:3]:  # Generate finders for first 3 fields
                field_name = field.get('name')
                java_name = field.get('java_name')
                field_type = field.get('type')
                
                if field_name and java_name and field_type:
                    method_name = f"findBy{self._to_java_class_name(field_name)}"
                    methods.append({
                        'name': method_name,
                        'return_type': f"List<{entity_name}>",
                        'parameters': [{'type': field_type, 'name': java_name}],
                        'description': f'Find {entity_name} by {field_name}'
                    })
        
        return methods
    
    def generate_required_imports(self, manifest: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate required imports based on manifest content
        100% GENERIC - Scans for type usage
        
        Pattern: Scan ALL fields for types → Add required imports
        """
        from collections import defaultdict
        
        imports = defaultdict(set)
        
        # Scan ALL classes
        for cls in manifest.get('classes', []):
            
            # Detect SERVICE type
            if cls.get('type') == 'SERVICE':
                imports['org.springframework.stereotype'].add('Service')
                
                # Check for scope annotation
                spring_annotations = cls.get('spring_annotations', {})
                if 'prototype' in str(spring_annotations):
                    imports['org.springframework.context.annotation'].add('Scope')
                
                # Check for @Autowired
                if cls.get('dependencies'):
                    imports['org.springframework.beans.factory.annotation'].add('Autowired')
            
            # Detect REPOSITORY type
            if cls.get('type') == 'REPOSITORY':
                imports['org.springframework.data.jpa.repository'].add('JpaRepository')
                imports['org.springframework.stereotype'].add('Repository')
            
            # Detect DOMAIN type
            if cls.get('type') == 'DOMAIN':
                imports['javax.persistence'].update(['Entity', 'Table', 'Id', 'Column'])
            
            # Scan ALL fields for types
            for record in cls.get('records', []):
                for field in record.get('fields', []):
                    
                    # Detect BigDecimal usage
                    if field.get('type') == 'BigDecimal':
                        imports['java.math'].add('BigDecimal')
                    
                    # Detect DecimalFormat usage
                    metadata = field.get('metadata', {})
                    if 'DecimalFormat' in str(metadata):
                        imports['java.text'].add('DecimalFormat')
                    
                    # Detect Scanner usage (for ACCEPT statements)
                    if metadata.get('accept_semantics'):
                        imports['java.util'].add('Scanner')
                    
                    # Detect LocalDate/LocalDateTime usage
                    field_type = field.get('type', '')
                    if 'LocalDate' in field_type:
                        imports['java.time'].add('LocalDate')
                    if 'LocalDateTime' in field_type:
                        imports['java.time'].add('LocalDateTime')
            
            # Scan working storage variables
            for ws_var in cls.get('working_storage_variables', []):
                var_type = ws_var.get('type', '')
                
                if var_type == 'BigDecimal':
                    imports['java.math'].add('BigDecimal')
                
                # Check for formatting details
                formatting = ws_var.get('formatting_details', {})
                if formatting.get('java_implementation', {}).get('requires_imports'):
                    for imp in formatting['java_implementation']['requires_imports']:
                        package = '.'.join(imp.split('.')[:-1])
                        class_name = imp.split('.')[-1]
                        imports[package].add(class_name)
        
        # Convert to manifest format
        imports_dict = {
            package: sorted(list(classes))
            for package, classes in imports.items()
            if classes
        }
        
        manifest['required_imports'] = imports_dict
        return manifest
    
    def generate_exceptions(self, ir_data: Dict[str, Any],
                           manifest: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate exception classes based on error handling patterns
        100% GENERIC - Detects patterns in IR
        
        Pattern: Scan for statement types → Generate exceptions
        """
        exceptions = []
        
        # Base exception (always generated)
        base_exception = {
            'name': 'BusinessException',
            'type': 'EXCEPTION',
            'module': 'shared-module',
            'package': 'com.company.shared.exception',
            'file_path': 'shared-module/src/main/java/com/company/shared/exception/BusinessException.java',
            'extends': 'RuntimeException',
            'fields': [
                {'name': 'errorCode', 'type': 'String', 'java_name': 'errorCode'},
                {'name': 'errorMessage', 'type': 'String', 'java_name': 'errorMessage'}
            ],
            'constructors': [
                {
                    'parameters': [
                        {'type': 'String', 'name': 'errorCode'},
                        {'type': 'String', 'name': 'errorMessage'}
                    ]
                }
            ]
        }
        exceptions.append(base_exception)
        
        # Detect arithmetic operations
        if self._has_arithmetic_operations(ir_data):
            exceptions.append({
                'name': 'CalculationException',
                'type': 'EXCEPTION',
                'module': 'shared-module',
                'package': 'com.company.shared.exception',
                'file_path': 'shared-module/src/main/java/com/company/shared/exception/CalculationException.java',
                'extends': 'BusinessException',
                'description': 'Exception for arithmetic calculation errors'
            })
        
        # Detect division operations
        if self._has_division_operations(ir_data):
            exceptions.append({
                'name': 'DivisionByZeroException',
                'type': 'EXCEPTION',
                'module': 'shared-module',
                'package': 'com.company.shared.exception',
                'file_path': 'shared-module/src/main/java/com/company/shared/exception/DivisionByZeroException.java',
                'extends': 'CalculationException',
                'description': 'Exception for division by zero errors'
            })
        
        # Detect file I/O operations
        if self._has_file_operations(ir_data):
            exceptions.append({
                'name': 'FileAccessException',
                'type': 'EXCEPTION',
                'module': 'shared-module',
                'package': 'com.company.shared.exception',
                'file_path': 'shared-module/src/main/java/com/company/shared/exception/FileAccessException.java',
                'extends': 'BusinessException',
                'description': 'Exception for file I/O errors'
            })
        
        # Detect SQL operations
        if self._has_sql_operations(ir_data):
            exceptions.append({
                'name': 'DatabaseException',
                'type': 'EXCEPTION',
                'module': 'shared-module',
                'package': 'com.company.shared.exception',
                'file_path': 'shared-module/src/main/java/com/company/shared/exception/DatabaseException.java',
                'extends': 'BusinessException',
                'description': 'Exception for database access errors'
            })
        
        # Detect validation patterns
        if self._has_validation_logic(ir_data):
            exceptions.append({
                'name': 'ValidationException',
                'type': 'EXCEPTION',
                'module': 'shared-module',
                'package': 'com.company.shared.exception',
                'file_path': 'shared-module/src/main/java/com/company/shared/exception/ValidationException.java',
                'extends': 'BusinessException',
                'description': 'Exception for validation errors'
            })
        
        # Add exceptions to manifest
        if exceptions:
            manifest['classes'].extend(exceptions)
        
        return manifest
    
    def _has_arithmetic_operations(self, ir_data: Dict[str, Any]) -> bool:
        """Scan IR for ADD/SUBTRACT/MULTIPLY/DIVIDE/COMPUTE statements"""
        return self._scan_for_statement_types(
            ir_data,
            ['ADD', 'SUBTRACT', 'MULTIPLY', 'DIVIDE', 'COMPUTE']
        )
    
    def _has_division_operations(self, ir_data: Dict[str, Any]) -> bool:
        """Scan IR for DIVIDE statements"""
        return self._scan_for_statement_types(ir_data, ['DIVIDE'])
    
    def _has_file_operations(self, ir_data: Dict[str, Any]) -> bool:
        """Scan IR for READ/WRITE/OPEN/CLOSE statements"""
        return self._scan_for_statement_types(
            ir_data,
            ['READ', 'WRITE', 'OPEN', 'CLOSE']
        )
    
    def _has_sql_operations(self, ir_data: Dict[str, Any]) -> bool:
        """Scan IR for SQL statements"""
        return self._scan_for_statement_types(ir_data, ['SQL'])
    
    def _has_validation_logic(self, ir_data: Dict[str, Any]) -> bool:
        """Scan IR for validation patterns (IF with error handling)"""
        # Check for IF statements with error codes
        procedure_div = ir_data.get("procedure_division", {})
        paragraphs = procedure_div.get("paragraphs", [])
        
        for paragraph in paragraphs:
            statements = paragraph.get("statements", [])
            for stmt in statements:
                if stmt.get("stype") == "IF":
                    # Check if IF statement sets error codes
                    then_stmts = stmt.get("data", {}).get("then_statements", [])
                    for then_stmt in then_stmts:
                        if then_stmt.get("stype") == "MOVE":
                            targets = then_stmt.get("data", {}).get("targets", [])
                            if any("ERROR" in str(t).upper() or "RETURN-CODE" in str(t).upper() 
                                   for t in targets):
                                return True
        
        return False
    
    def _scan_for_statement_types(self, ir_data: Dict[str, Any],
                                  statement_types: List[str]) -> bool:
        """
        Generic statement scanner
        Recursively walks IR tree to find statement types
        """
        def walk(obj):
            if isinstance(obj, dict):
                # Check statement type dynamically
                if obj.get('stype') in statement_types:
                    return True
                for v in obj.values():
                    if walk(v):
                        return True
            elif isinstance(obj, list):
                for item in obj:
                    if walk(item):
                        return True
            return False
        
        return walk(ir_data)
    
    def fix_class_naming(self, manifest: Dict[str, Any]) -> Dict[str, Any]:
        """
        Fix class naming consistency
        100% GENERIC - Uses naming convention rules
        
        Pattern: Use COBOL record name → Convert to Java class name
        """
        for cls in manifest.get('classes', []):
            if cls.get('type') == 'DOMAIN':
                
                # Find first record
                records = cls.get('records', [])
                if records:
                    record = records[0]
                    record_name = record.get('name')
                    
                    if record_name:
                        # Convert to Java naming (WS-CALC-RECORD → WsCalcRecord)
                        java_name = self._to_java_class_name(record_name)
                        
                        # Store original copybook name
                        cls['original_copybook_name'] = cls.get('mapped_from')
                        cls['original_class_name'] = cls.get('name')
                        
                        # Update class name
                        cls['name'] = java_name
                        
                        # Update file path
                        if cls.get('file_path'):
                            old_file_path = cls['file_path']
                            old_class_name = cls.get('original_class_name', '')
                            cls['file_path'] = old_file_path.replace(
                                old_class_name,
                                java_name
                            )
        
        return manifest
    
    def generate_utilities(self, ir_data: Dict[str, Any],
                          manifest: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate utility classes based on usage patterns
        100% GENERIC - Detects patterns
        """
        utilities = []
        
        # Check if arithmetic operations exist
        if self._has_arithmetic_operations(ir_data):
            utilities.append({
                'name': 'CobolMathUtils',
                'type': 'UTILITY',
                'module': 'shared-module',
                'package': 'com.company.shared.util',
                'file_path': 'shared-module/src/main/java/com/company/shared/util/CobolMathUtils.java',
                'description': 'Utility methods for COBOL-style arithmetic operations',
                'methods': [
                    {
                        'name': 'add',
                        'return_type': 'BigDecimal',
                        'parameters': [
                            {'type': 'BigDecimal', 'name': 'a'},
                            {'type': 'BigDecimal', 'name': 'b'}
                        ],
                        'static': True
                    },
                    {
                        'name': 'subtract',
                        'return_type': 'BigDecimal',
                        'parameters': [
                            {'type': 'BigDecimal', 'name': 'a'},
                            {'type': 'BigDecimal', 'name': 'b'}
                        ],
                        'static': True
                    },
                    {
                        'name': 'multiply',
                        'return_type': 'BigDecimal',
                        'parameters': [
                            {'type': 'BigDecimal', 'name': 'a'},
                            {'type': 'BigDecimal', 'name': 'b'}
                        ],
                        'static': True
                    },
                    {
                        'name': 'divide',
                        'return_type': 'BigDecimal',
                        'parameters': [
                            {'type': 'BigDecimal', 'name': 'dividend'},
                            {'type': 'BigDecimal', 'name': 'divisor'},
                            {'type': 'int', 'name': 'scale'}
                        ],
                        'static': True
                    }
                ]
            })
        
        # Check if string operations exist
        if self._scan_for_statement_types(ir_data, ['STRING', 'INSPECT', 'UNSTRING']):
            utilities.append({
                'name': 'CobolStringUtils',
                'type': 'UTILITY',
                'module': 'shared-module',
                'package': 'com.company.shared.util',
                'file_path': 'shared-module/src/main/java/com/company/shared/util/CobolStringUtils.java',
                'description': 'Utility methods for COBOL-style string operations',
                'methods': [
                    {
                        'name': 'inspect',
                        'return_type': 'String',
                        'parameters': [
                            {'type': 'String', 'name': 'input'},
                            {'type': 'String', 'name': 'from'},
                            {'type': 'String', 'name': 'to'}
                        ],
                        'static': True
                    },
                    {
                        'name': 'concatenate',
                        'return_type': 'String',
                        'parameters': [
                            {'type': 'String...', 'name': 'parts'}
                        ],
                        'static': True
                    }
                ]
            })
        
        # Add utilities to manifest
        if utilities:
            manifest['classes'].extend(utilities)
        
        return manifest
    
    def _generate_file_path(self, module: str, package: str, class_name: str) -> str:
        """Generate file path for Java class"""
        if not module or not package or not class_name:
            return ""
        
        package_path = package.replace('.', '/')
        return f"{module}/src/main/java/{package_path}/{class_name}.java"
