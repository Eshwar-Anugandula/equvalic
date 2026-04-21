"""
Deterministic Java Template Generator
Refactored for Hybrid Deterministic Architecture.
Forces Context Injection and functional Spring Batch wiring.
"""

from __future__ import annotations

from typing import Dict, Any, List, Optional
from pathlib import Path
import re
from core.java_syntax_validator import validate_java_file
from core.blueprint_models import normalize_blueprint_entities
from utils.system_logging import SystemLogger

logger = SystemLogger("core.java_template_generator")

class JavaTemplateGenerator:
    """Deterministic generator for Java class templates from blueprint"""

    ALLOWED_DEPENDENCIES = [
        "org.springframework.boot",
        "org.springframework",
        "org.springframework.batch",
        "jakarta.persistence",
        "jakarta.validation",
        "java.util",
        "java.time",
        "java.math",
        "java.io",
        "java.nio",
        "java.lang",
        "com.company.cobol.utils.CobolMath",  # COBOL-accurate arithmetic
    ]
    
    @staticmethod
    def _format_imports(imports: set) -> str:
        """
        Format import statements correctly with 'import' keyword and semicolon.
        Groups imports: java.*, jakarta.*, org.*, then custom packages.
        """
        if not imports:
            return ""
        
        java_imports = sorted([i for i in imports if i.startswith("java.")])
        jakarta_imports = sorted([i for i in imports if i.startswith("jakarta.")])
        org_imports = sorted([i for i in imports if i.startswith("org.")])
        other_imports = sorted([i for i in imports if not i.startswith(("java.", "jakarta.", "org."))])
        
        lines = []
        for group in [java_imports, jakarta_imports, org_imports, other_imports]:
            if group:
                for imp in group:
                    lines.append(f"import {imp};")
                lines.append("")  # Blank line between groups
        
        # Remove trailing blank line if present
        while lines and lines[-1] == "":
            lines.pop()
        
        return "\n".join(lines)
    
    PERSISTENCE_MAPPING = {
        "SQL": True,
        "DB": True,
        "FILE_SECTION": False,
        "FD-": False,
        "WORKING-STORAGE": False,
        "LINKAGE": False
    }
    DEFAULT_PERSISTENCE = False

    def __init__(
        self, 
        blueprint: Dict[str, Any],
        ir_program: Optional[Dict[str, Any]] = None,
        program_summary: Optional[Dict[str, Any]] = None,
        dependency_graph: Optional[Dict[str, Any]] = None
    ):
        self.blueprint = blueprint
        
        # Normalize entity fields/boolean_methods to prevent 'str' has no attribute 'get'
        normalize_blueprint_entities(self.blueprint)
        
        self.ir_program = ir_program or {}
        self.program_summary = program_summary or {}
        self.dependency_graph = dependency_graph or {}
        self.base_package = blueprint.get("base_package", "com.company.cobol")
        self.packages = blueprint.get("packages", {})
        self.artifact_type = blueprint.get("artifact_type", "SPRING_BOOT_APP")
        
        # ✅ NEW: Initialize Type Consistency Layer
        from core.type_consistency_layer import TypeConsistencyLayer
        self.type_layer = TypeConsistencyLayer()
        self._load_blueprint_types()
    
    def _load_blueprint_types(self):
        """
        ✅ NEW: Load all types from blueprint into Type Consistency Layer.
        
        This ensures type consistency between blueprint and generated code.
        Loads types from:
        1. shared_entities (for multi-module projects)
        2. entities (for single-module projects)
        """
        # Load from shared_entities (multi-module projects)
        for entity in self.blueprint.get('shared_entities', []):
            entity_name = entity.get('name')
            package = f"{self.base_package}.shared.model"
            
            for field in entity.get('fields', []):
                if not isinstance(field, dict):
                    continue
                field_name = field.get('name')
                java_type = field.get('type', 'String')
                
                # Register in Type Consistency Layer
                self.type_layer.register_class_field(
                    class_name=entity_name,
                    field_name=field_name,
                    java_type=java_type,
                    package=package
                )
        
        # Load from entities (single-module projects or legacy)
        for entity in self.blueprint.get('entities', []):
            entity_name = entity.get('name')
            package = entity.get('package', f"{self.base_package}.model")
            
            for field in entity.get('fields', []):
                if not isinstance(field, dict):
                    continue
                field_name = field.get('name')
                java_type = field.get('type', 'String')
                
                # Register in Type Consistency Layer
                self.type_layer.register_class_field(
                    class_name=entity_name,
                    field_name=field_name,
                    java_type=java_type,
                    package=package
                )
        
        print(f"[TypeConsistencyLayer] Loaded types for {len(self.type_layer.class_types)} classes")
    
    def _analyze_utility_needs(self, templates: Dict[str, str]) -> set:
        """
        🧠 NEED-BASED: Analyze generated code to determine which utilities are referenced.
        
        This is the key method - it looks at what was ACTUALLY generated,
        not what MIGHT be needed based on the source COBOL.
        
        Philosophy: Act like a human translator
        - Generate the business logic first
        - See what utilities were used in the translation
        - Generate only those utilities
        
        Args:
            templates: Dictionary of file paths to generated Java code
            
        Returns:
            Set of utility names that are referenced in generated code
        """
        needed_utilities = set()
        
        # Scan all generated code
        for file_path, code in templates.items():
            # Skip non-Java files
            if not str(file_path).endswith('.java'):
                continue
            
            # Check for CobolMath usage
            if 'CobolMath.' in code:
                needed_utilities.add('CobolMath')
                print(f"[UTILS] CobolMath referenced in {Path(file_path).name}")
            
            # Future: Add more utility detection here
            # if 'DateUtils.' in code:
            #     needed_utilities.add('DateUtils')
            # if 'StringHelper.' in code:
            #     needed_utilities.add('StringHelper')
        
        return needed_utilities
        # Load from shared_entities (multi-module projects)
        for entity in self.blueprint.get('shared_entities', []):
            entity_name = entity.get('name')
            package = f"{self.base_package}.shared.model"
            
            for field in entity.get('fields', []):
                field_name = field.get('name')
                java_type = field.get('type', 'String')
                
                # Register in Type Consistency Layer
                self.type_layer.register_class_field(
                    class_name=entity_name,
                    field_name=field_name,
                    java_type=java_type,
                    package=package
                )
        
        # Load from entities (single-module projects or legacy)
        for entity in self.blueprint.get('entities', []):
            entity_name = entity.get('name')
            package = entity.get('package', f"{self.base_package}.model")
            
            for field in entity.get('fields', []):
                field_name = field.get('name')
                java_type = field.get('type', 'String')
                
                # Register in Type Consistency Layer
                self.type_layer.register_class_field(
                    class_name=entity_name,
                    field_name=field_name,
                    java_type=java_type,
                    package=package
                )
        
        print(f"[TypeConsistencyLayer] Loaded types for {len(self.type_layer.class_types)} classes")
    
    def _get_shared_entity(self, entity_name: str) -> Optional[Dict[str, Any]]:
        """
        ✅ NEW: Get shared entity definition from blueprint.
        
        Args:
            entity_name: Name of the entity
            
        Returns:
            Shared entity definition or None
        """
        for entity in self.blueprint.get('shared_entities', []):
            if entity.get('name') == entity_name:
                return entity
        return None

    def _extract_class_name_from_code(self, code: str) -> str:
        """
        FIX 4.1: Extract class name from generated Java code.
        """
        import re
        match = re.search(r'public\s+class\s+(\w+)', code)
        return match.group(1) if match else None
    
    def _generate_valid_file_name(self, class_name: str) -> str:
        """
        FIX 4.2: Generate valid Java file name from class name.
        Removes duplicate words (e.g., ApplicationApplication -> Application, TestTestService -> TestService).
        """
        if not class_name:
            return "Application.java"
        
        # Find repeated words (e.g., ApplicationApplication, TestTestService)
        parts = re.findall(r'[A-Z][a-z]*', class_name)
        
        # Remove consecutive duplicates
        cleaned_parts = []
        for i, part in enumerate(parts):
            if i == 0 or part != parts[i-1]:
                cleaned_parts.append(part)
        
        class_name = ''.join(cleaned_parts)
        
        return f"{class_name}.java"

    def generate_all_templates(self) -> Dict[str, str]:
        """
        Generate Java templates from blueprint.
        
        NEW: Detects enhanced blueprints and uses explicit class assignments.
        LEGACY: Falls back to old logic for non-enhanced blueprints.
        """
        templates = {}
        
        # ═══════════════════════════════════════════════════════════════
        # PHASE 1: Generate Business Logic (Translation First)
        # ═══════════════════════════════════════════════════════════════
        print("[INFO] Phase 1: Generating business logic...")
        
        is_enhanced = self.blueprint.get('metadata', {}).get('enhanced', False)
        
        if is_enhanced:
            print("[INFO] Using enhanced blueprint with explicit class assignments")
            templates = self._generate_from_enhanced_blueprint()
        else:
            print("[WARN] Using legacy blueprint generation")
            templates = self._generate_from_legacy_blueprint()
        
        print(f"[INFO] Generated {len(templates)} business logic files")
        
        # ═══════════════════════════════════════════════════════════════
        # PHASE 2: Analyze Utility Needs (Post-Generation Analysis)
        # ═══════════════════════════════════════════════════════════════
        print("[INFO] Phase 2: Analyzing utility needs from generated code...")
        
        needed_utilities = self._analyze_utility_needs(templates)
        
        if needed_utilities:
            print(f"[INFO] Utilities referenced: {', '.join(needed_utilities)}")
        else:
            print(f"[INFO] No utilities referenced (clean conversion)")
        
        # ═══════════════════════════════════════════════════════════════
        # PHASE 3: Generate Required Utilities (Need-Based)
        # ═══════════════════════════════════════════════════════════════
        print("[INFO] Phase 3: Generating required utilities...")
        
        utils_package = self.packages.get("utils", f"{self.base_package}.utils")
        
        if 'CobolMath' in needed_utilities:
            utils_template = self._generate_cobol_math_class()
            if utils_template:
                utils_path = self._package_to_path(utils_package) / "CobolMath.java"
                templates[str(utils_path)] = utils_template
                print(f"[UTILS] ✅ Generated CobolMath.java (referenced in generated code)")
        
        # Future: Add more utilities here as needed
        # if 'DateUtils' in needed_utilities:
        #     date_template = self._generate_date_utils_class()
        #     ...
        
        if not needed_utilities:
            print(f"[UTILS] ⊘ No utility classes needed")

        # ═══════════════════════════════════════════════════════════════
        # PHASE 4: Validate All Templates
        # ═══════════════════════════════════════════════════════════════
        print(f"[INFO] Phase 4: Validating {len(templates)} templates...")
        validated_templates = self._validate_and_fix_templates(templates)
        print(f"[INFO] Validation complete: {len(validated_templates)} files ready")
        
        return validated_templates
    
    def _generate_from_enhanced_blueprint(self) -> Dict[str, str]:
        """
        ✅ NEW: Generate templates using enhanced blueprint with explicit assignments.
        
        Uses classes array with explicit module, package, file_path, and dependencies.
        NO GUESSING - all structural decisions come from blueprint.
        """
        templates = {}
        
        # Get classes array from enhanced blueprint
        classes = self.blueprint.get('classes', [])
        
        if not classes:
            print("[WARN] Enhanced blueprint has no classes array - falling back to legacy")
            return self._generate_from_legacy_blueprint()
        
        print(f"[INFO] Processing {len(classes)} classes from enhanced blueprint")
        
        for class_info in classes:
            class_name = class_info.get('name')
            class_type = class_info.get('type')
            file_path = class_info.get('file_path')
            
            if not file_path:
                print(f"[WARN] Class {class_name} has no file_path - skipping")
                continue
            
            # Generate template based on class type
            template = None
            if class_type in ['DOMAIN', 'DTO']:
                template = self._generate_entity_class_from_class_info(class_info)
            elif class_type == 'ENUM':
                template = self._generate_enum_class_from_class_info(class_info)
            elif class_type == 'SERVICE':
                template = self._generate_service_class_from_class_info(class_info)
            elif class_type == 'REPOSITORY':
                template = self._generate_repository_class_from_class_info(class_info)
            elif class_type == 'CONFIG':
                template = self._generate_config_class_from_class_info(class_info)
            elif class_type == 'UTILITY':
                template = self._generate_utility_class_from_class_info(class_info)
            elif class_type == 'CONTROLLER':
                template = self._generate_controller_class_from_class_info(class_info)
            elif class_type == 'CLIENT':
                template = self._generate_client_class_from_class_info(class_info)
            elif class_type == 'BATCH':
                template = self._generate_batch_class_from_class_info(class_info)
            else:
                print(f"[WARN] Unknown class type: {class_type} for {class_name}")
                continue
            
            if template:
                # ✅ Use explicit file_path from class_info (NO GUESSING)
                if not file_path:
                    print(f"[ERROR] No file_path for {class_name}, skipping")
                    continue
                templates[file_path] = template
                print(f"[INFO] Generated {class_name} ({class_type}) → {file_path}")
        
        return templates
    
    def _generate_from_legacy_blueprint(self) -> Dict[str, str]:
        """
        ❌ LEGACY: Generate templates using old blueprint structure.
        
        Uses entities/services arrays and guesses file locations.
        Preserved for backward compatibility.
        """
        templates = {}
        
        # 1. App Class
        # ✅ FIX BUG-001: Skip Application class generation in multi-module projects
        # MainApplicationGenerator handles this in Phase 3C
        # Only generate if this is a single-module legacy project
        is_multi_module = self.blueprint.get('metadata', {}).get('enhanced', False)
        
        if not is_multi_module:
            app_template = self._generate_application_class()
            if app_template:
                # FIX 4: Validate file name matches class name
                class_name = self._extract_class_name_from_code(app_template)
                file_name = self._generate_valid_file_name(class_name or f"{self._get_program_name()}Application")
                app_path = self._package_to_path(self.base_package) / file_name
                templates[str(app_path)] = app_template
        else:
            logger.debug("Skipping Application class generation (multi-module project, handled by MainApplicationGenerator)")
        
        # 2. Entities
        entities = self.blueprint.get("entities", [])
        for entity in entities:
            entity_template = self._generate_entity_class(entity)
            if entity_template:
                # Use "model" package (Java standard) instead of "domain" or "entities"
                entity_package = entity.get("package", self.packages.get("model", f"{self.base_package}.model"))
                entity_path = self._package_to_path(entity_package) / f"{entity['name']}.java"
                templates[str(entity_path)] = entity_template
        
        # 3. Services (With Context Injection)
        services = self.blueprint.get("services", [])
        for service in services:
            service_template = self._generate_service_class(service)
            if service_template:
                service_package = service.get("package", self.packages.get("service", f"{self.base_package}.service"))
                service_path = self._package_to_path(service_package) / f"{service['name']}.java"
                templates[str(service_path)] = service_template
        
        # 4. Batch Config (The Critical Upgrade)
        if self.artifact_type == "SPRING_BATCH_JOB":
            batch_template = self._generate_batch_config_class()
            batch_package = self.packages.get("batch", f"{self.base_package}.batch")
            batch_path = self._package_to_path(batch_package) / "BatchConfiguration.java"
            templates[str(batch_path)] = batch_template
        
        # 5. Enums (CRITICAL - Must be generated before services use them)
        enums = self.blueprint.get("enums", [])
        for enum in enums:
            enum_template = self._generate_enum_class(enum)
            if enum_template:
                enum_package = self.packages.get("enums", f"{self.base_package}.enums")
                enum_path = self._package_to_path(enum_package) / f"{enum['name']}.java"
                templates[str(enum_path)] = enum_template
                print(f"[ENUM] Generated {enum['name']}.java")
        
        return templates

    def _normalize_initial_value(self, field_type: str, initial_val: Any) -> str | None:
        """
        Normalize COBOL initial values (ZERO, SPACES, etc.) to Java-compatible values.
        
        Args:
            field_type: Java field type (String, Integer, BigDecimal, etc.)
            initial_val: COBOL initial value (could be ZERO, SPACES, literal, etc.)
            
        Returns:
            Normalized value as string, or None if no initialization needed
        """
        if initial_val is None:
            return None

        # Normalize COBOL tokens like ZERO, ZEROS, SPACES
        val_str = str(initial_val).strip().upper()
        if val_str in {"ZERO", "ZEROS", "ZEROES"}:
            return "0"
        if val_str in {"SPACE", "SPACES"}:
            return "" if field_type == "String" else None

        return str(initial_val)

    def _generate_entity_class(self, entity: Dict[str, Any]) -> str:
        """
        Generates Entity/POJO or Enum based on classification.
        MAVEN FIX: Routes to appropriate template based on classification_type.
        """
        # MAVEN FIX: Check classification type and route to appropriate template
        classification_type = entity.get('classification_type', 'ENTITY')
        
        if classification_type == 'ENUM':
            return self._generate_enum_template(entity)
        elif classification_type == 'VALUE_OBJECT':
            return self._generate_value_object_template(entity)
        else:  # ENTITY
            return self._optimized_generate_entity(entity)

    def _optimized_generate_entity(self, entity: Dict[str, Any]) -> str:
        # Re-using your logic but ensuring robust imports
        entity_name = entity.get("name", "Entity")
        package = entity.get("package", f"{self.base_package}.model")  # Use "model" package (Java standard)
        
        # ✅ NEW: Check if this is a shared entity with blueprint types
        shared_entity = self._get_shared_entity(entity_name)
        
        if shared_entity:
            # Use fields from shared entity (with correct types from blueprint)
            print(f"[TypeConsistency] Using shared entity types for {entity_name}")
            fields = shared_entity.get('fields', [])
            # Convert blueprint field format to internal format
            fields = [
                {
                    'name': f.get('name'),
                    'type': f.get('type', 'String'),
                    'initial_value': None,
                    'mapped_from_field': f.get('mapped_from_field')
                }
                for f in fields
            ]
        else:
            # Use IR fields (legacy path)
            fields = self._enrich_entity_fields_from_ir(entity)
        
        is_persistent = self._is_persistent_entity(entity)
        
        # Imports
        imports = set(["java.io.Serializable"])
        if is_persistent: imports.add("jakarta.persistence.*")
        
        field_decls = []
        getters_setters = []
        boolean_field_decls = []  # Task 3: Store 88-level boolean field declarations
        boolean_getters_setters = []  # Task 3: Store 88-level boolean getters/setters
        
        has_id = False
        seen_field_names = set()  # FIX 1: Deduplicate field names in getters/setters
        seen_boolean_fields = set()  # Task 3: Track 88-level boolean field names
        
        for f in fields:
            if not isinstance(f, dict):
                continue
            name = f.get("name")
            ftype = f.get("type", "String")
            
            # ✅ NEW: Extract simple type name from fully qualified type
            if '.' in ftype:
                simple_type = ftype.split('.')[-1]
            else:
                simple_type = ftype
            
            if "BigDecimal" in simple_type: 
                imports.add("java.math.BigDecimal")
                imports.add("java.math.RoundingMode")
            
            # NEW: Add import for enum types (fully qualified enum references)
            if "." in ftype and ".enums." in ftype:
                imports.add(ftype)
            
            # FIX 1: Skip duplicate fields
            camel = self._to_camel_case(name)
            if camel in seen_field_names:
                continue
            seen_field_names.add(camel)
            
            # Annotations
            anns = ""
            if is_persistent and (name.lower() == "id" or name.lower().endswith("_id")):
                anns = "    @Id\n    @GeneratedValue(strategy = GenerationType.IDENTITY)\n"
                has_id = True
            
            init_val = self._normalize_initial_value(simple_type, f.get("initial_value"))
            init_str = f' = {self._format_init(simple_type, init_val)}' if init_val else ""
            
            # ✅ Use simple type name for field declaration
            field_decls.append(f"{anns}    private {simple_type} {camel}{init_str};")
            
            # Getter/Setter
            pascal = self._to_pascal_case(name)
            getters_setters.append(f"""    public {simple_type} get{pascal}() {{ return {camel}; }}
    public void set{pascal}({simple_type} {camel}) {{ this.{camel} = {camel}; }}""")

        # FIX #17: Generate parent fields and computed methods for 88-level conditions
        entity_boolean_methods = entity.get("boolean_methods", [])
        
        # Step 1: Collect unique parent fields and generate them
        parent_fields_generated = set()
        if entity_boolean_methods:
            for bool_method in entity_boolean_methods:
                if not bool_method or not isinstance(bool_method, dict):
                    continue
                parent_field = bool_method.get("parent_field", "")
                if parent_field and parent_field not in parent_fields_generated:
                    parent_camel = self._to_camel_case(parent_field)
                    parent_pascal = self._to_pascal_case(parent_field)
                    
                    # CRITICAL FIX: Check if parent field already exists in:
                    # 1. Regular fields (from blueprint or IR)
                    # 2. Already generated field declarations (from this loop)
                    # 3. Already seen field names (from deduplication)
                    field_names_from_blueprint = [self._to_camel_case(f.get("name", "") if isinstance(f, dict) else f) for f in fields]
                    already_declared = parent_camel in seen_field_names
                    
                    if parent_camel not in field_names_from_blueprint and not already_declared:
                        # Generate parent field declaration
                        parent_comment = f"""    /**
     * Parent field for 88-level conditions
     */"""
                        field_decls.append(f"{parent_comment}\n    private String {parent_camel};")
                        
                        # Generate parent field getter/setter
                        getters_setters.append(f"""    public String get{parent_pascal}() {{ return {parent_camel}; }}
    public void set{parent_pascal}(String {parent_camel}) {{ this.{parent_camel} = {parent_camel}; }}""")
                        
                        # Mark as seen to prevent duplicates
                        seen_field_names.add(parent_camel)
                    
                    parent_fields_generated.add(parent_field)
        
        # Step 2: Generate computed methods for 88-level conditions (no fields, no setters)
        seen_boolean_methods = set()  # Track method names to prevent duplicates
        
        for bool_method in entity_boolean_methods:
            if not bool_method or not isinstance(bool_method, dict):
                continue
            method_name = bool_method.get("name", "")
            parent_field = bool_method.get("parent_field", "")
            condition_values = bool_method.get("condition_values", [])
            condition_name = bool_method.get("condition_name", "")
            
            # CRITICAL FIX: Skip duplicate method names
            if method_name in seen_boolean_methods:
                continue
            
            if method_name and parent_field:
                parent_camel = self._to_camel_case(parent_field)
                
                # Generate value check logic
                if condition_values:
                    if len(condition_values) == 1:
                        # Single value: simple equality check
                        check_logic = f'"{condition_values[0]}".equals({parent_camel})'
                    else:
                        # Multiple values: check if parent equals any of them
                        checks = [f'"{val}".equals({parent_camel})' for val in condition_values]
                        check_logic = " || ".join(checks)
                else:
                    # No values specified: default to checking for non-null/non-empty
                    check_logic = f'{parent_camel} != null && !{parent_camel}.isEmpty()'
                
                # Generate computed method (no field, no setter)
                computed_method = f"""    /**
     * 88-level condition: {condition_name}
     * Tests if {parent_field} has value(s): {condition_values}
     */
    public boolean {method_name}() {{
        return {check_logic};
    }}"""
                
                boolean_getters_setters.append(computed_method)
                seen_boolean_methods.add(method_name)  # Mark as generated

        if is_persistent and not has_id:
             field_decls.insert(0, "    @Id\n    @GeneratedValue(strategy = GenerationType.IDENTITY)\n    private Long id;")
             getters_setters.insert(0, "    public Long getId() { return id; }\n    public void setId(Long id) { this.id = id; }")

        # Build entity annotations (avoid backslash in f-string expression)
        entity_annotations = ''
        if is_persistent:
            entity_annotations = f'@Entity{chr(10)}@Table(name="{entity_name.upper()}")'
        
        # Format imports correctly with 'import' keyword
        formatted_imports = self._format_imports(imports)
        
        # FIX #17: Only use regular field declarations (no boolean fields)
        all_field_decls = field_decls
        
        # FIX #17: Combine regular getters/setters with computed 88-level methods
        all_methods = getters_setters + boolean_getters_setters
        
        return f"""package {package};

{formatted_imports}

{entity_annotations}
public class {entity_name} implements Serializable {{
    private static final long serialVersionUID = 1L;

{chr(10).join(all_field_decls)}

{chr(10).join(all_methods)}
}}
"""

    def _format_init(self, ftype, val):
        if val is None: return "null"
        if ftype == "String": return f'"{val}"'
        if ftype == "BigDecimal": return f'new BigDecimal("{val}")'
        return val

    def _generate_service_class(self, service: Dict[str, Any]) -> str:
        """
        Generates Service class. 
        CRITICAL FIX: Injects Context POJO into methods so LLM has data to work with.
        FIX 2: Verify Types - Ensure class names match file names exactly.
        FIX 4: Strict Strictness - Only generate methods for paragraphs found in COBOL.
        NAMING FIX: Use blueprint method names directly without transformation.
        """
        name = service.get("name")
        package = service.get("package", f"{self.base_package}.service")
        methods = service.get("methods", [])
        
        # FIX 2: Sanitize service name to ensure it matches file naming conventions
        name = self._sanitize_class_name(name)
        
        # Find the "Working Storage" POJO
        context_pojo = self._find_context_pojo()
        
        imports = {"org.springframework.stereotype.Service"}
        
        # ✅ FIX 1: Generate imports with shared-module awareness
        service_imports = self._generate_service_imports_with_shared_awareness(service, context_pojo)
        imports.update(service_imports)

        dao_record = self._find_primary_record(service)
        dao_class_name = None
        needs_dao = self._needs_data_access_layer()  # Check if DAO is needed
        
        if dao_record and needs_dao:
            # FIX 2: Ensure DAO class name matches file naming conventions
            dao_class_name = f"{self._sanitize_class_name(dao_record)}Repository"  # Use "Repository" suffix (Java standard)
            domain_class_name = self._sanitize_class_name(dao_record)
            imports.add(f"{self.base_package}.repository.{dao_class_name}")  # Use "repository" package
            # DAO DOMAIN SEPARATION FIX: Import Domain class for return types
            imports.add(f"{self.base_package}.model.{domain_class_name}")  # Use "model" package
        
        method_sigs = []
        seen_method_names = set()  # CRITICAL FIX: Track generated method names to prevent duplicates
        
        # ✅ FIXED: Removed overly strict paragraph verification
        # The blueprint is the source of truth - if it says generate a method, generate it!
        # The LLM design agent has already validated these methods against the COBOL
        
        for m in methods:
            # NAMING FIX: Use blueprint method name directly - NO TRANSFORMATION
            # This ensures 100% consistency between blueprint and template
            m_name = m.get("name")  # REMOVED: self._to_camel_case(m.get("name"))
            
            # Get mapped paragraph for documentation
            mapped_paragraph = m.get("mapped_from_paragraph", "COBOL paragraph")
            
            # CRITICAL FIX: Check for duplicate method names
            if m_name in seen_method_names:
                logger.warning(f"Duplicate method name detected: {m_name} (mapped from {mapped_paragraph}). Skipping duplicate.")
                continue
            
            seen_method_names.add(m_name)
            
            # CRITICAL FIX: Use blueprint method signature instead of forcing context injection
            params = m.get("params", [])
            return_type = m.get("return_type", "void")
            
            if params:
                # Build parameter list from blueprint
                # Extract simple class name from fully qualified type
                param_list = []
                for p in params:
                    param_type = p['type']
                    # Extract simple class name (e.g., "com.company.MathRequest" -> "MathRequest")
                    simple_type = param_type.split('.')[-1] if '.' in param_type else param_type
                    param_list.append(f"{simple_type} {p['name']}")
                
                param_str = ", ".join(param_list)
                
                sig = f"""    /**
     * Logic mapped from: {mapped_paragraph or 'COBOL paragraph'}
     */
    public {return_type} {m_name}({param_str}) {{
        // TODO: Implement method body
        throw new UnsupportedOperationException("Method not yet implemented");
    }}"""
            elif context_pojo:
                # Fallback: Force Context Injection if no params in blueprint
                sig = f"""    /**
     * Logic mapped from: {mapped_paragraph or 'COBOL paragraph'}
     */
    public {context_pojo} {m_name}({context_pojo} context) {{
        // TODO: Implement method body
        throw new UnsupportedOperationException("Method not yet implemented");
    }}"""
            else:
                # Fallback for generic services
                sig = f"""    public void {m_name}() {{
        // TODO: Implement method body
        throw new UnsupportedOperationException("Method not yet implemented");
    }}"""
            method_sigs.append(sig)

        dao_field = ""
        constructor_block = ""
        loader_block = ""
        if dao_class_name and needs_dao:
            dao_field = f"    private final {dao_class_name} dataRepository;"
            constructor_block = f"""    public {name}({dao_class_name} dataRepository) {{
        this.dataRepository = dataRepository;
    }}"""
            # DAO DOMAIN SEPARATION FIX: Return Domain object, not DAO
            loader_block = f"""    public {context_pojo} loadRecord(byte[] cobolBytes) {{
        this.dataRepository.loadFromBytes(cobolBytes);
        return this.dataRepository.getContext();  // Return Domain object, not DAO
    }}
"""

        # Format imports correctly with 'import' keyword
        formatted_imports = self._format_imports(imports)

        return f"""package {package};

{formatted_imports}

@Service
public class {name} {{

{dao_field}

{constructor_block}

{loader_block}

{chr(10).join(method_sigs)}
}}
"""

    def _generate_cobol_math_class(self) -> str:
        """
        Generate CobolMath utility class for COBOL-accurate arithmetic.
        Provides static methods for division, multiplication, addition, subtraction
        with COBOL-style rounding and precision.
        """
        package = self.packages.get("utils", f"{self.base_package}.utils")
        
        return f'''package {package};

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * COBOL-accurate arithmetic operations
 * Handles rounding and precision like COBOL COMPUTE statements
 * Auto-generated utility class
 */
public class CobolMath {{
    
    /**
     * COBOL-style division with rounding
     * Matches COBOL DIVIDE behavior with 2 decimal places
     */
    public static BigDecimal divide(BigDecimal dividend, BigDecimal divisor) {{
        if (divisor.compareTo(BigDecimal.ZERO) == 0) {{
            throw new ArithmeticException("Division by zero");
        }}
        return dividend.divide(divisor, 2, RoundingMode.HALF_UP);
    }}
    
    /**
     * COBOL-style multiplication with rounding
     * Matches COBOL MULTIPLY behavior with 2 decimal places
     */
    public static BigDecimal multiply(BigDecimal a, BigDecimal b) {{
        return a.multiply(b).setScale(2, RoundingMode.HALF_UP);
    }}
    
    /**
     * COBOL-style addition
     * Matches COBOL ADD behavior with 2 decimal places
     */
    public static BigDecimal add(BigDecimal a, BigDecimal b) {{
        return a.add(b).setScale(2, RoundingMode.HALF_UP);
    }}
    
    /**
     * COBOL-style subtraction
     * Matches COBOL SUBTRACT behavior with 2 decimal places
     */
    public static BigDecimal subtract(BigDecimal a, BigDecimal b) {{
        return a.subtract(b).setScale(2, RoundingMode.HALF_UP);
    }}
}}
'''

    def _generate_enum_class(self, enum: Dict[str, Any]) -> str:
        """
        Generate Java enum class following Java developer best practices.
        
        Features:
        - Enum constants in UPPER_CASE
        - Private fields for code and description
        - Constructor
        - Getter methods
        - Static fromCode() method for lookup
        - Static isValid() method for validation
        """
        enum_name = enum.get("name")
        package = self.packages.get("enums", f"{self.base_package}.enums")
        values = enum.get("values", [])
        mapped_from = enum.get("mapped_from", "")
        
        if not values:
            print(f"[WARN] Enum {enum_name} has no values, skipping")
            return None
        
        # Build enum constants
        enum_constants = []
        for i, val in enumerate(values):
            name = val.get("name", "UNKNOWN")
            # Support both 'code'/'message' and 'value'/'description' field names
            code = val.get("code", val.get("value", ""))
            desc = val.get("message", val.get("description", ""))
            
            # Escape quotes in code and description for Java string literals
            code_escaped = code.replace('\\', '\\\\').replace('"', '\\"')
            desc_escaped = desc.replace('\\', '\\\\').replace('"', '\\"')
            
            # Add comma except for last value
            comma = "," if i < len(values) - 1 else ";"
            
            # Format: CONSTANT_NAME("code", "description"),
            enum_constants.append(f'    {name}("{code_escaped}", "{desc_escaped}"){comma}')
        
        return f'''package {package};

/**
 * Status codes for {enum_name}
 * Mapped from COBOL field: {mapped_from}
 * Auto-generated from COBOL source
 */
public enum {enum_name} {{
    
{chr(10).join(enum_constants)}
    
    private final String code;
    private final String description;
    
    {enum_name}(String code, String description) {{
        this.code = code;
        this.description = description;
    }}
    
    public String getCode() {{
        return code;
    }}
    
    public String getDescription() {{
        return description;
    }}
    
    /**
     * Find enum by code value
     * @param code The code to look up
     * @return The matching enum constant
     * @throws IllegalArgumentException if code not found
     */
    public static {enum_name} fromCode(String code) {{
        if (code == null) {{
            throw new IllegalArgumentException("Code cannot be null");
        }}
        
        for ({enum_name} value : values()) {{
            if (value.code.equals(code)) {{
                return value;
            }}
        }}
        
        throw new IllegalArgumentException("Unknown {enum_name} code: " + code);
    }}
    
    /**
     * Check if code is valid
     * @param code The code to check
     * @return true if code exists
     */
    public static boolean isValid(String code) {{
        if (code == null) {{
            return false;
        }}
        
        for ({enum_name} value : values()) {{
            if (value.code.equals(code)) {{
                return true;
            }}
        }}
        
        return false;
    }}
}}
'''

    def _generate_batch_config_class(self) -> str:
        """
        Generates a REAL Spring Batch config.
        Wires Reader -> Processor -> Writer.
        Handles both Delimited (Data) and Formatted (Report) output files.
        """
        context_pojo = self._find_context_pojo() or "Object"
        package = f"{self.base_package}.batch"
        
        # ---------------------------------------------------------
        # 1. READER CONFIGURATION (Dynamic Field Mapping)
        # ---------------------------------------------------------
        reader_field_names = '"field1", "field2"' # Fallback
        input_record_name = self._find_input_record_name()
        
        if input_record_name:
            dummy_entity = {"name": input_record_name, "mapped_from_record": input_record_name}
            # Uses the patched _enrich_entity_fields_from_ir logic
            fields = self._enrich_entity_fields_from_ir(dummy_entity)
            if fields:
                quoted_names = [f'"{self._to_camel_case(f["name"])}"' for f in fields]
                reader_field_names = ", ".join(quoted_names)

        # ---------------------------------------------------------
        # 2. WRITER CONFIGURATION (Report vs. Data File)
        # ---------------------------------------------------------
        output_record_name = self._find_output_record_name()
        is_report = False
        writer_field_names = "new String[] {}"
        format_string = ""
        
        # Check if output is a report (heuristic)
        if output_record_name:
            if "REPORT" in output_record_name.upper() or "RPT" in output_record_name.upper():
                is_report = True
            
            # Get fields for the writer
            dummy_out = {"name": output_record_name, "mapped_from_record": output_record_name}
            out_fields = self._enrich_entity_fields_from_ir(dummy_out)
            
            if out_fields:
                # Generate field name array: new String[] { "col1", "col2" }
                names = [f'"{self._to_camel_case(f["name"])}"' for f in out_fields]
                writer_field_names = f"new String[] {{ {', '.join(names)} }}"
                
                # Generate format string: "%-10s%10.2f" based on types
                fmts = [self._get_format_specifier(f) for f in out_fields]
                format_string = "".join(fmts)

        # Build the Writer Bean Code based on mode
        if is_report:
            # FIXED WIDTH / REPORT MODE
            writer_bean = f"""    @Bean
    public FlatFileItemWriter<{context_pojo}> writer() {{
        return new FlatFileItemWriterBuilder<{context_pojo}>()
                .name("writer")
                .resource(new FileSystemResource("output.txt"))
                .formatted()
                .format("{format_string}") // Dynamically generated from COBOL types
                .names({writer_field_names})
                .build();
    }}"""
        else:
            # DELIMITED / DATA MODE
            writer_bean = f"""    @Bean
    public FlatFileItemWriter<{context_pojo}> writer() {{
        return new FlatFileItemWriterBuilder<{context_pojo}>()
                .name("writer")
                .resource(new FileSystemResource("output.txt"))
                .delimited()
                .names({writer_field_names})
                .build();
    }}"""

        # ---------------------------------------------------------
        # 3. ASSEMBLE CLASS
        # ---------------------------------------------------------
        return f"""package {package};

import org.springframework.batch.core.Job;
import org.springframework.batch.core.Step;
import org.springframework.batch.core.configuration.annotation.EnableBatchProcessing;
import org.springframework.batch.core.configuration.annotation.JobBuilderFactory;
import org.springframework.batch.core.configuration.annotation.StepBuilderFactory;
import org.springframework.batch.item.ItemProcessor;
import org.springframework.batch.item.file.FlatFileItemReader;
import org.springframework.batch.item.file.FlatFileItemWriter;
import org.springframework.batch.item.file.builder.FlatFileItemReaderBuilder;
import org.springframework.batch.item.file.builder.FlatFileItemWriterBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.FileSystemResource;
import {self.base_package}.model.{context_pojo};

@Configuration
@EnableBatchProcessing
public class BatchConfiguration {{

    @Bean
    public Job job(JobBuilderFactory jobs, Step step1) {{
        return jobs.get("migrationJob")
                .flow(step1)
                .end()
                .build();
    }}

    @Bean
    public Step step1(StepBuilderFactory steps, 
                      FlatFileItemReader<{context_pojo}> reader,
                      ItemProcessor<{context_pojo}, {context_pojo}> processor,
                      FlatFileItemWriter<{context_pojo}> writer) {{
        return steps.get("step1")
                .<{context_pojo}, {context_pojo}>chunk(10)
                .reader(reader)
                .processor(processor)
                .writer(writer)
                .build();
    }}
    
    @Bean
    public FlatFileItemReader<{context_pojo}> reader() {{
        return new FlatFileItemReaderBuilder<{context_pojo}>()
                .name("reader")
                .resource(new FileSystemResource("input.txt"))
                .delimited()
                .names({reader_field_names})
                .targetType({context_pojo}.class)
                .build();
    }}
    
{writer_bean}
}}
"""

    def _find_output_record_name(self) -> Optional[str]:
        """Helper: Finds the COBOL Record Name associated with the OUTPUT File."""
        io_files = self.ir_program.get("io", {}).get("files", [])
        output_file_name = None
        
        for file in io_files:
            if file.get("role", "").upper() == "OUTPUT":
                output_file_name = file.get("name")
                break
        
        if not output_file_name: return None

        # Look in Data Model for record mapping to this file
        records = self.ir_program.get("data_model", {}).get("records", [])
        for record in records:
            if record.get("parent_file") == output_file_name:
                return record.get("name")
            # Fuzzy match
            if output_file_name in record.get("name", ""):
                return record.get("name")
        
        return None

    def _get_format_specifier(self, field: Dict[str, str]) -> str:
        """Helper: Maps Java Types to String.format specifiers."""
        ftype = field.get("type", "String")
        
        if "BigDecimal" in ftype:
            return "%10.2f" # Default currency width
        elif "Integer" in ftype or "Long" in ftype:
            return "%10d"   # Default number width
        else:
            return "%-10s"  # Default string width (left align)

    def _find_input_record_name(self) -> Optional[str]:
        """
        Helper: Finds the COBOL Record Name associated with the Input File.
        Scans IO section for 'INPUT' role, then finds matching 01 Level in Data Model.
        """
        # 1. Find the file name marked as INPUT in IO section
        io_files = self.ir_program.get("io", {}).get("files", [])
        input_file_name = None
        
        for file in io_files:
            if file.get("role", "").upper() == "INPUT":
                input_file_name = file.get("name")
                break
        
        if not input_file_name:
            # Fallback: Just take the first file if role is missing
            if io_files: input_file_name = io_files[0].get("name")
            else: return None

        # 2. Find the Record (01 Level) associated with this file
        # We look in the Data Model for a record that maps to this FD
        records = self.ir_program.get("data_model", {}).get("records", [])
        
        for record in records:
            # Strict check: Does the record have a 'parent_file' attribute matching our file?
            if record.get("parent_file") == input_file_name:
                return record.get("name")
            
            # Fuzzy check: If the record name looks like the file name (common in COBOL)
            # e.g. File: SALES-FILE, Record: SALES-RECORD
            rec_name = record.get("name", "")
            if input_file_name in rec_name or rec_name in input_file_name:
                return rec_name

        # 3. Last Resort: Return the first 01 level record found in the IR
        if records:
            return records[0].get("name")
            
        return None

    def _find_context_pojo(self) -> str | None:
        """Finds the main domain object to use as context (heuristic)."""
        entities = self.blueprint.get("entities", [])
        # Prefer "Record" or "Storage"
        for e in entities:
            if "RECORD" in e["name"].upper() or "STORAGE" in e["name"].upper():
                return e["name"]
        # Fallback to first entity
        return entities[0]["name"] if entities else None

    def _find_primary_record(self, service: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """
        Determine which record/DAO should be injected for a service.
        Preference order:
        1. service['mapped_record'] (if provided)
        2. blueprint metadata: first entity flagged as persistent/record-like
        3. fallback to _find_context_pojo
        """
        if service:
            mapped = service.get("mapped_record") or service.get("mapped_from_record")
            if mapped:
                return mapped
        entities = self.blueprint.get("entities", [])
        for entity in entities:
            name = entity.get("name", "")
            if "RECORD" in name.upper() or entity.get("is_persistent"):
                return name
        return self._find_context_pojo()
    
    def _needs_data_access_layer(self) -> bool:
        """
        Determine if DAOs/Repositories are needed.
        Java Developer Logic:
        - If there's a database → Yes (JPA repositories)
        - If there's file I/O → Yes (for COBOL byte parsing)
        - If it's just business logic → No (CLI apps don't need DAOs)
        """
        # Check for FILE SECTION in COBOL
        io_files = self.ir_program.get("io", {}).get("files", [])
        if io_files:
            return True
        
        # Check for database entities (have @Entity annotation)
        entities = self.blueprint.get("entities", [])
        for entity in entities:
            if entity.get("is_persistent", False):
                return True
        
        # Check artifact type
        if self.artifact_type in ["SPRING_BATCH_JOB", "FILE_PROCESSOR"]:
            return True
        
        # CLI apps without file I/O don't need DAOs
        return False
    
    def _generate_service_imports_with_shared_awareness(
        self, 
        service: Dict[str, Any], 
        context_pojo: Optional[str]
    ) -> set:
        """
        ✅ FIX 3: Generate imports for service class with architecture-based domain resolution.
        
        HARD RULE: Resolve DOMAIN class packages ONLY from unified_architecture.json
        Never infer domain packages from blueprint, IR, or call context.
        
        Args:
            service: Service definition from blueprint
            context_pojo: Name of the context POJO class
            
        Returns:
            Set of import statements
        """
        imports = set()
        
        # ✅ FIX 3: Load architecture for domain package resolution
        architecture = self._load_architecture_for_domain_resolution()
        
        # Add context POJO import
        if context_pojo:
            context_pojo = self._sanitize_class_name(context_pojo)
            # ✅ Resolve from architecture
            domain_package = self._resolve_domain_package_from_architecture(context_pojo, architecture)
            if domain_package:
                imports.add(f"{domain_package}.{context_pojo}")
            else:
                # Fallback to current module (for non-domain classes)
                imports.add(f"{self.base_package}.model.{context_pojo}")
        
        # Check method signatures for entity references
        for method in service.get('methods', []):
            return_type = method.get('return_type')
            params = method.get('params', [])
            
            # Add return type import
            if return_type and return_type not in ['void', 'String', 'int', 'boolean', 'Integer', 'Long', 'BigDecimal']:
                # Extract simple class name
                simple_type = return_type.split('.')[-1] if '.' in return_type else return_type
                
                # ✅ Resolve from architecture
                domain_package = self._resolve_domain_package_from_architecture(simple_type, architecture)
                if domain_package:
                    imports.add(f"{domain_package}.{simple_type}")
                elif not '.' in return_type:  # Only add if not already fully qualified
                    # Fallback to current module (for non-domain classes)
                    imports.add(f"{self.base_package}.model.{simple_type}")
            
            # Add parameter type imports
            for param in params:
                param_type = param.get('type', '')
                # Extract simple class name
                simple_type = param_type.split('.')[-1] if '.' in param_type else param_type
                
                # ✅ Resolve from architecture
                domain_package = self._resolve_domain_package_from_architecture(simple_type, architecture)
                if domain_package:
                    imports.add(f"{domain_package}.{simple_type}")
                elif simple_type not in ['String', 'int', 'boolean', 'Integer', 'Long', 'BigDecimal'] and not '.' in param_type:
                    # Fallback to current module (for non-domain classes)
                    imports.add(f"{self.base_package}.model.{simple_type}")
        
        # Always add CobolMath from shared-module (if it exists)
        if self._has_arithmetic_operations(service):
            imports.add("com.company.cobol.shared.utils.CobolMath")
        
        # Add standard Java imports
        imports.add("java.math.BigDecimal")
        imports.add("java.math.RoundingMode")
        
        return imports
    
    def _load_architecture_for_domain_resolution(self) -> Dict[str, Any]:
        """
        Load unified_architecture.json for domain package resolution.
        
        Returns:
            Architecture dict or empty dict if not found
        """
        import json
        from pathlib import Path
        
        # Try to find unified_architecture.json
        # It should be in the same directory as unified_blueprint.json
        # or in a known location
        
        # Strategy 1: Check if blueprint has a path hint
        if hasattr(self, 'blueprint_path') and self.blueprint_path:
            arch_path = Path(self.blueprint_path).parent / "unified_architecture.json"
            if arch_path.exists():
                with open(arch_path, 'r') as f:
                    return json.load(f)
        
        # Strategy 2: Check common locations
        common_paths = [
            Path("output") / "generation" / "unified" / "unified_architecture.json",
            Path("generation") / "unified" / "unified_architecture.json",
            Path("unified_architecture.json")
        ]
        
        for path in common_paths:
            if path.exists():
                with open(path, 'r') as f:
                    return json.load(f)
        
        # Strategy 3: Check if architecture is embedded in blueprint (backward compatibility)
        if 'entity_ownership' in self.blueprint:
            return self.blueprint
        
        # No architecture found - return empty dict
        return {}
    
    def _resolve_domain_package_from_architecture(
        self, 
        class_name: str, 
        architecture: Dict[str, Any]
    ) -> Optional[str]:
        """
        ✅ GOLDEN RESOLUTION RULE (Architect's final feedback):
        - DOMAIN classes (copybook entities) → resolve from contracts.canonical_package
        - SERVICE classes → resolve from module_assignments (owning module)
        - UTILITY classes → resolve from owning module
        
        ❌ FORBID: Resolving services from contract package
        
        Args:
            class_name: Name of the class to resolve
            architecture: Unified architecture dict
            
        Returns:
            Canonical package for the class, or None if not found
        """
        if not architecture:
            return None
        
        # ✅ Check if it's a SERVICE class (ends with "Service")
        if class_name.endswith('Service'):
            # ❌ FORBID resolving services from contract package
            # Services must be resolved from module_assignments
            
            # Try to load generation_manifest for module_assignments
            manifest = self._load_generation_manifest()
            if manifest:
                module_assignments = manifest.get('module_assignments', {})
                if class_name in module_assignments:
                    module_name = module_assignments[class_name]
                    
                    # Find the class in generated_classes to get its package
                    for cls in manifest.get('generated_classes', []):
                        if cls.get('name') == class_name and cls.get('type') == 'SERVICE':
                            return cls.get('package')
            
            # Fallback: construct package from module name
            # Services typically live in: com.company.<module>.service
            # But we can't reliably construct this without knowing the module
            return None
        
        # ✅ DOMAIN class - resolve from architecture
        
        # Check entity_ownership in architecture
        entity_ownership = architecture.get('entity_ownership', {})
        
        if class_name in entity_ownership:
            canonical_package = entity_ownership[class_name].get('canonical_package')
            if canonical_package:
                return canonical_package
        
        # Check contracts
        contracts = architecture.get('contracts', {})
        for contract_name, contract_info in contracts.items():
            entities = contract_info.get('entities', [])
            if class_name in entities:
                # Found in contract - use canonical package
                return 'com.company.cobol.sharedmodule.model'
        
        # Not found in architecture
        return None
    
    def _load_generation_manifest(self) -> Dict[str, Any]:
        """
        Load generation_manifest.json for module_assignments.
        
        Returns:
            Manifest dict or empty dict if not found
        """
        import json
        from pathlib import Path
        
        # Try to find generation_manifest.json
        # It should be in the same directory as unified_architecture.json
        
        # Strategy 1: Check if blueprint has a path hint
        if hasattr(self, 'blueprint_path') and self.blueprint_path:
            manifest_path = Path(self.blueprint_path).parent / "generation_manifest.json"
            if manifest_path.exists():
                with open(manifest_path, 'r') as f:
                    return json.load(f)
        
        # Strategy 2: Check common locations
        common_paths = [
            Path("output") / "generation" / "unified" / "generation_manifest.json",
            Path("generation") / "unified" / "generation_manifest.json",
            Path("generation_manifest.json")
        ]
        
        for path in common_paths:
            if path.exists():
                with open(path, 'r') as f:
                    return json.load(f)
        
        # No manifest found
        return {}
    
    def _has_arithmetic_operations(self, service: Dict[str, Any]) -> bool:
        """Check if service has arithmetic operations that need CobolMath."""
        # Check if any method name suggests arithmetic
        for method in service.get('methods', []):
            method_name = method.get('name', '').lower()
            if any(op in method_name for op in ['add', 'subtract', 'multiply', 'divide', 'sum', 'total', 'calculate']):
                return True
        
        # Check if service name suggests arithmetic
        service_name = service.get('name', '').lower()
        if any(op in service_name for op in ['math', 'calculation', 'arithmetic', 'sum', 'division', 'multiplication']):
            return True
        
        # Default to True for safety (CobolMath is lightweight)
        return True

    # ... [Keep other helpers like _package_to_path, _to_camel_case, etc.] ...
    def _package_to_path(self, package_name: str) -> Path:
        parts = package_name.split(".")
        return Path("src/main/java") / Path(*parts)
        
    def _to_camel_case(self, name: str) -> str:
        """
        Convert name to camelCase following Java method naming conventions.
        
        NAMING RULES ENFORCED:
        1. COBOL paragraphs → camelCase Java methods
        2. Method names must be descriptive and consistent
        3. Avoid ambiguous names
        """
        if not name: 
            return ""
        
        # Import method naming enforcer for consistent conversion
        try:
            from .method_naming_enforcer import MethodNamingEnforcer
            enforcer = MethodNamingEnforcer()
            camel = enforcer.convert_cobol_paragraph_to_java_method(name)
        except ImportError:
            # Fallback to basic conversion
            parts = re.split(r'[-_\s]+', name)
            camel = parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])
        
        # Handle special cases
        if camel == "main":
            return "processMain"
        elif len(camel) < 3:
            return camel + "Process"
        
        return camel

    def _to_pascal_case(self, name: str) -> str:
        camel = self._to_camel_case(name)
        return camel[0].upper() + camel[1:] if camel else camel

    def _get_program_name(self) -> str:
        return self.blueprint.get("metadata", {}).get("program_name", "Application")
    
    def _sanitize_class_name(self, name: str) -> str:
        if not name:
            return "CobolRecord"
        tokens = re.split(r'[-_\s]+', name)
        return "".join(token.capitalize() for token in tokens if token) or "CobolRecord"
    
    def _generate_application_class(self) -> str:
        """Generate Spring Boot Application class with duplicate prevention"""
        program_name = self._get_program_name()
        
        # PREVENT DUPLICATION: If program name already ends with "Application", don't add it again
        if program_name.endswith("Application"):
            class_name = program_name
        else:
            class_name = f"{program_name}Application"
        
        # PREVENT DUPLICATE WORDS: Remove consecutive duplicates (e.g., TestTestService → TestService)
        class_name = self._remove_duplicate_words(class_name)
        
        return f"""package {self.base_package};

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class {class_name} {{
    public static void main(String[] args) {{
        SpringApplication.run({class_name}.class, args);
    }}
}}"""
    
    def _remove_duplicate_words(self, class_name: str) -> str:
        """
        Remove consecutive duplicate words from class name.
        Examples:
        - ApplicationApplication → Application
        - TestTestService → TestService
        - DataDataProcessor → DataProcessor
        """
        # Split camelCase into words
        parts = re.findall(r'[A-Z][a-z]*', class_name)
        
        # Remove consecutive duplicates
        cleaned = []
        for i, part in enumerate(parts):
            if i == 0 or part != parts[i-1]:
                cleaned.append(part)
        
        return ''.join(cleaned) if cleaned else class_name
    
    def _validate_and_fix_templates(self, templates: Dict[str, str]) -> Dict[str, str]:
        """
        Validate and fix all generated templates before LLM processing.
        This prevents errors from propagating to the LLM stage.
        """
        validated = {}
        
        for file_path, code in templates.items():
            # Fix 1: Remove duplicate class name words
            code = self._fix_duplicate_class_names_in_code(code)
            
            # Fix 2: Ensure class name matches file name
            class_name = self._extract_class_name_from_code(code)
            if class_name:
                expected_file_name = f"{class_name}.java"
                actual_file_name = Path(file_path).name
                
                if actual_file_name != expected_file_name:
                    print(f"[WARN] File name mismatch: {actual_file_name} → {expected_file_name}")
                    # Update file path to match class name
                    file_path = str(Path(file_path).parent / expected_file_name)
            
            # Fix 3: Validate imports are properly formatted
            code = self._ensure_proper_import_format(code)
            
            # Fix 4: Basic syntax validation
            is_valid, errors, warnings = validate_java_file(code, file_path)
            if not is_valid:
                print(f"[ERROR] Template syntax error in {file_path}: {errors}")
                # Log but don't fail - LLM might fix it
            
            if warnings:
                for warning in warnings:
                    print(f"[WARN] Template warning in {file_path}: {warning}")
            
            validated[file_path] = code
        
        return validated
    
    def _fix_duplicate_class_names_in_code(self, code: str) -> str:
        """Fix duplicate words in class declarations"""
        # Pattern: public class SomeSomeClass
        def fix_class_name(match):
            class_name = match.group(1)
            fixed_name = self._remove_duplicate_words(class_name)
            return f"public class {fixed_name}"
        
        code = re.sub(r'public\s+class\s+(\w+)', fix_class_name, code)
        return code
    
    def _ensure_proper_import_format(self, code: str) -> str:
        """Ensure all imports have 'import' keyword and semicolon"""
        lines = code.split('\n')
        fixed_lines = []
        
        for line in lines:
            stripped = line.strip()
            
            # Check if this looks like a malformed import
            if stripped and not stripped.startswith(('import ', 'package ', 'public ', 'private ', '@', '//', '/*', '*', '}')):
                # Check if it's a package-like name (e.g., "java.util.List")
                if '.' in stripped and re.match(r'^[a-zA-Z][\w.]*$', stripped.rstrip(';')):
                    # Add 'import' keyword if missing
                    if not stripped.startswith('import '):
                        stripped = f"import {stripped}"
                    # Add semicolon if missing
                    if not stripped.endswith(';'):
                        stripped = f"{stripped};"
                    fixed_lines.append(stripped)
                    continue
            
            fixed_lines.append(line)
        
        return '\n'.join(fixed_lines)
    
    def _enrich_entity_fields_from_ir(self, entity: Dict[str, Any]) -> List[Dict[str, str]]:
        """
        CRITICAL FIX: Hydrate entity fields directly from COBOL IR Data Model.
        Do not rely on the Blueprint for field definitions.
        
        FIXES APPLIED:
        1. Deduplicate Fields: Use Set to prevent duplicate field generation
        2. Link 88-Levels: Generate boolean methods for 88-level conditions
        3. Strict Strictness: Only process fields found in COBOL DATA DIVISION
        """
        blueprint_name = entity.get("mapped_from_record") or entity.get("name")
        
        # 1. Find the matching Record in the IR
        ir_records = self.ir_program.get("data_model", {}).get("records", [])
        matched_record = None
        
        # Try exact match first, then fuzzy match (ignoring hyphens/case)
        for record in ir_records:
            if record["name"] == blueprint_name:
                matched_record = record
                break
        
        if not matched_record:
            # Fuzzy match: "SALES-RECORD" vs "SalesRecord"
            normalized_bp = blueprint_name.replace("-", "").lower()
            for record in ir_records:
                if record["name"].replace("-", "").lower() == normalized_bp:
                    matched_record = record
                    break
        
        if not matched_record:
            return entity.get("fields", []) # Fallback (likely empty)

        # 2. Convert COBOL Fields to Java Fields with deduplication
        java_fields = []
        seen_field_names = set()  # FIX 1: Deduplicate Fields using Set
        boolean_methods = []  # FIX 3: Store 88-level boolean methods
        
        # Process all fields including nested ones
        def process_field_recursive(field, parent_name=None):
            field_name = field.get("name", "")
            if not field_name:
                return
                
            # FIX 1: Skip if we've already seen this field name (deduplication)
            if field_name in seen_field_names:
                return
            
            # Handle 88-level conditions (FIX 3: Link 88-Levels)
            if field.get("level") == 88:
                # This is an 88-level condition - generate boolean method
                condition_name = field_name
                parent_field_name = parent_name
                condition_values = field.get("value", [])
                if not isinstance(condition_values, list):
                    condition_values = [condition_values] if condition_values else []
                
                boolean_method = {
                    "name": f"is{self._to_pascal_case(condition_name)}",
                    "condition_name": condition_name,
                    "parent_field": parent_field_name,
                    "condition_values": condition_values
                }
                boolean_methods.append(boolean_method)
                return  # Don't add 88-level as a field, only as boolean method
            
            # Skip group levels (only process elementary items)
            if field.get("fields"): 
                # Process children recursively
                for child_field in field.get("fields", []):
                    process_field_recursive(child_field, field_name)
                return
            
            # Elementary item processing
            seen_field_names.add(field_name)  # FIX 1: Mark as seen
            
            # Check if this field has 88-level conditions
            has_88_levels = False
            if parent_name:
                # Look for 88-level siblings in parent
                parent_field = self._find_field_by_name(matched_record, parent_name)
                if parent_field and parent_field.get("fields"):
                    has_88_levels = any(child.get("level") == 88 for child in parent_field.get("fields", []))
            
            # Determine Java type
            if has_88_levels:
                java_type = "String"  # COBOL flag with 88-levels
            else:
                java_type = self._map_cobol_type_to_java(field)
            
            # FIX 1: ENFORCE String type for all COBOL flags (never boolean)
            field_name_upper = field_name.upper()
            is_cobol_flag = (
                has_88_levels or
                "FLAG" in field_name_upper or
                "EOF" in field_name_upper or
                "ERROR" in field_name_upper or
                "VALID" in field_name_upper or
                "STATUS" in field_name_upper
            )
            
            if is_cobol_flag and java_type != "String":
                java_type = "String"  # Force String type
            
            field_def = {
                "name": field_name, # Keep COBOL name, _generate_entity converts to camelCase
                "type": java_type,
                "initial_value": field.get("value")
            }
            
            # Mark COBOL flags to prevent LLM from changing to boolean
            if is_cobol_flag:
                field_def["cobol_flag"] = True
                field_def["never_boolean"] = True
            
            java_fields.append(field_def)
        
        # Process all fields recursively
        for field in matched_record.get("fields", []):
            process_field_recursive(field)
        
        # FIX 3: Add boolean methods to entity for 88-level conditions
        if boolean_methods:
            # Store boolean methods in entity for template generation
            entity["boolean_methods"] = boolean_methods
            
        return java_fields
    
    def _find_field_by_name(self, record: Dict[str, Any], field_name: str) -> Optional[Dict[str, Any]]:
        """Helper method to find a field by name in a record structure"""
        def search_recursive(fields, name):
            for field in fields:
                if field.get("name") == name:
                    return field
                if field.get("fields"):
                    result = search_recursive(field.get("fields", []), name)
                    if result:
                        return result
            return None
        
        return search_recursive(record.get("fields", []), field_name)
    
    def _map_cobol_type_to_java(self, field: Dict[str, Any], for_dao: bool = False) -> str:
        """
        Map COBOL PIC to Java Type using TypeMapper configuration.
        
        Args:
            field: COBOL field dictionary with 'pic', 'usage', etc.
            for_dao: If True, return DAO type (for parsing), else Domain type
            
        Returns:
            Java type as string (Integer, Long, BigDecimal, String, etc.)
        """
        try:
            from .type_mapper import TypeMapper, CobolField
            
            # Extract field information
            pic = (field.get("pic") or "").upper()
            usage = (field.get("usage") or "").upper()
            name = field.get("name", "UNKNOWN")
            
            # Calculate length and decimals
            length = 0
            decimals = 0
            
            if "9" in pic:
                # Count digits
                length = sum(int(c) for c in re.findall(r'9\((\d+)\)', pic)) + pic.count('9')
                
                # Check for decimals (V or .)
                if "V" in pic or "." in pic:
                    # Count decimal places
                    if "V" in pic:
                        after_v = pic.split("V")[1] if "V" in pic else ""
                        decimals = sum(int(c) for c in re.findall(r'9\((\d+)\)', after_v)) + after_v.count('9')
                    elif "." in pic:
                        after_dot = pic.split(".")[1] if "." in pic else ""
                        decimals = sum(int(c) for c in re.findall(r'9\((\d+)\)', after_dot)) + after_dot.count('9')
            elif "X" in pic or "A" in pic:
                # Alphanumeric length
                length = sum(int(c) for c in re.findall(r'[XA]\((\d+)\)', pic)) + pic.count('X') + pic.count('A')
            
            # Create CobolField
            cobol_field = CobolField(
                name=name,
                pic_clause=pic,
                length=length,
                decimals=decimals,
                is_signed="S" in pic,
                usage=usage if usage else None
            )
            
            # Get type mapping
            mapper = TypeMapper()
            mapping = mapper.get_type_mapping(cobol_field)
            
            # Return appropriate type
            result_type = mapping.dao_type if for_dao else mapping.domain_type
            logger.debug(f"TypeMapper: {name} ({pic}) → {result_type} (rule: {mapping.rule_id})")
            return result_type
            
        except Exception as e:
            # Fallback to original logic if TypeMapper fails
            logger.warning(f"TypeMapper failed for field {field.get('name')}: {e}. Using fallback logic.")
            
            # Original fallback logic
            pic = (field.get("pic") or "").upper()
            usage = (field.get("usage") or "").upper()
            
            if "COMP-3" in usage or "PACKED-DECIMAL" in usage:
                return "BigDecimal"
                
            if "V" in pic:
                return "BigDecimal"
                
            if "9" in pic:
                length = sum(int(c) for c in re.findall(r'9\((\d+)\)', pic)) + pic.count('9')
                if length > 18: return "BigDecimal"
                if length > 9: return "Long"
                return "Integer"
                
            return "String"

    def _is_persistent_entity(self, entity: Dict[str, Any]) -> bool:
        """
        Determine if entity maps to a Database Table or File.
        """
        # 1. Check Blueprint hint
        if entity.get("is_persistent"): return True
        
        # 2. Check IR Source Section
        record_name = entity.get("mapped_from_record")
        ir_records = self.ir_program.get("data_model", {}).get("records", [])
        
        for record in ir_records:
            # Fuzzy match
            if record["name"].replace("-","").lower() == str(record_name).replace("-","").lower():
                # If it's in FILE SECTION, it's NOT a DB Entity (it's a FlatFile POJO)
                # If it's in WORKING-STORAGE, it's NOT a DB Entity
                # Only if explicitly marked as DB/SQL in IR (custom logic)
                return False 
        
        return False

    # ========================================================================
    # NEW METHODS FOR ENHANCED BLUEPRINT SUPPORT
    # ========================================================================
    
    def _generate_entity_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate entity class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # Extract source_info (original entity definition)
        source_info = class_info.get('source_info', {})
        
        # Use explicit package from class_info (NO GUESSING)
        package = class_info.get('package')
        
        # Use explicit dependencies from class_info (NO GUESSING)
        dependencies = class_info.get('dependencies', [])
        
        # Enrich fields from IR if needed
        entity_with_package = dict(source_info)
        entity_with_package['package'] = package
        
        # Use existing _generate_entity_class but with explicit package
        return self._generate_entity_class(entity_with_package)
    
    def _generate_service_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate service class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # Extract source_info (original service definition)
        source_info = class_info.get('source_info', {})
        
        # Use explicit package from class_info (NO GUESSING)
        package = class_info.get('package')
        
        # Use existing _generate_service_class but with explicit package
        service_with_package = dict(source_info)
        service_with_package['package'] = package
        
        return self._generate_service_class(service_with_package)
    
    def _generate_enum_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate enum class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # Extract source_info (original enum definition)
        source_info = class_info.get('source_info', {})
        
        # Use explicit package from class_info (NO GUESSING)
        package = class_info.get('package')
        
        # Use existing _generate_enum_class but with explicit package
        enum_with_package = dict(source_info)
        enum_with_package['package'] = package
        
        return self._generate_enum_class(enum_with_package)
    
    def _generate_repository_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate repository class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # TODO: Implement repository generation when needed
        print(f"[WARN] Repository generation not yet implemented for {class_info.get('name')}")
        return ""
    
    def _generate_config_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate config class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # Check if this is a batch config
        source_info = class_info.get('source_info', {})
        if 'batch' in class_info.get('name', '').lower():
            # Use existing batch config generation
            return self._generate_batch_config_class()
        
        # TODO: Implement generic config generation when needed
        print(f"[WARN] Config generation not yet implemented for {class_info.get('name')}")
        return ""
    
    def _generate_utility_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate utility class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # Check if this is CobolMath
        if 'cobolmath' in class_info.get('name', '').lower():
            return self._generate_cobol_math_class()
        
        # TODO: Implement generic utility generation when needed
        print(f"[WARN] Utility generation not yet implemented for {class_info.get('name')}")
        return ""
    
    def _generate_controller_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate controller class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # TODO: Implement controller generation when needed
        print(f"[WARN] Controller generation not yet implemented for {class_info.get('name')}")
        return ""
    
    def _generate_client_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate client class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # TODO: Implement client generation when needed
        print(f"[WARN] Client generation not yet implemented for {class_info.get('name')}")
        return ""
    
    def _generate_batch_class_from_class_info(self, class_info: Dict[str, Any]) -> str:
        """
        ✅ NEW: Generate batch class using explicit class_info from enhanced blueprint.
        
        Args:
            class_info: Class info with explicit module, package, file_path, dependencies
            
        Returns:
            Generated Java code
        """
        # Use existing batch config generation
        return self._generate_batch_config_class()
    
    # MAVEN FIX: Enum and Value Object Template Methods
    def _generate_enum_template(self, entity: Dict[str, Any]) -> str:
        """
        Generate proper Java enum instead of @Entity class.
        MAVEN FIX: Creates actual enum with constants, not entity class.
        """
        class_name = entity.get('name', 'UnknownEnum')
        package = entity.get('package', 'com.company.shared.enums')
        cobol_name = entity.get('mapped_from', '')
        
        # Extract possible enum values from COBOL analysis
        enum_values = self._extract_enum_values(entity)
        
        template = f'''/*
 * @generated
 * generator: EnumGenerator
 * deterministic: true
 * 
 * Java enum generated from COBOL field.
 */

package {package};

/**
 * Enum for {class_name}.
 * Mapped from COBOL field: {cobol_name}
 */
public enum {class_name} {{
{self._generate_enum_constants(enum_values)}

    private final String value;
    
    {class_name}(String value) {{
        this.value = value;
    }}
    
    public String getValue() {{
        return value;
    }}
    
    public static {class_name} fromValue(String value) {{
        for ({class_name} type : values()) {{
            if (type.value.equals(value)) {{
                return type;
            }}
        }}
        throw new IllegalArgumentException("Unknown value: " + value);
    }}
}}'''
        return template

    def _generate_value_object_template(self, entity: Dict[str, Any]) -> str:
        """
        Generate value object (simple class without @Entity annotation).
        MAVEN FIX: Creates simple POJO for value objects.
        """
        # Use existing entity generation but without @Entity annotation
        code = self._optimized_generate_entity(entity)
        
        # Remove @Entity and related JPA annotations
        code = re.sub(r'@Entity\s*\n', '', code)
        code = re.sub(r'@Table\([^)]+\)\s*\n', '', code)
        code = re.sub(r'@Id\s*\n', '', code)
        code = re.sub(r'@Column\([^)]+\)\s*\n', '', code)
        
        # Remove JPA imports
        lines = code.split('\n')
        filtered_lines = []
        for line in lines:
            if 'import jakarta.persistence' not in line:
                filtered_lines.append(line)
        
        return '\n'.join(filtered_lines)

    def _extract_enum_values(self, entity: Dict[str, Any]) -> List[tuple]:
        """
        Extract possible enum values from COBOL field analysis.
        MAVEN FIX: Provides sensible defaults based on field name patterns.
        """
        field_name = entity.get('mapped_from', '').upper()
        
        if 'ERROR-TYPE' in field_name or 'ERROR_TYPE' in field_name:
            return [('VALIDATION_ERROR', '"V"'), ('SYSTEM_ERROR', '"S"'), ('USER_ERROR', '"U"')]
        elif 'STATUS' in field_name:
            return [('ACTIVE', '"A"'), ('INACTIVE', '"I"'), ('PENDING', '"P"')]
        elif 'FLAG' in field_name:
            return [('YES', '"Y"'), ('NO', '"N"')]
        elif 'CHOICE' in field_name:
            return [('OPTION_1', '"1"'), ('OPTION_2', '"2"'), ('OPTION_3', '"3"'), ('OPTION_4', '"4"'), ('OPTION_5', '"5"'), ('OPTION_6', '"6"')]
        elif 'TYPE' in field_name:
            return [('TYPE_A', '"A"'), ('TYPE_B', '"B"'), ('TYPE_C', '"C"')]
        else:
            return [('UNKNOWN', '"?"'), ('DEFAULT', '"D"')]

    def _generate_enum_constants(self, enum_values: List[tuple]) -> str:
        """
        Generate enum constant declarations.
        MAVEN FIX: Formats enum constants properly.
        """
        if not enum_values:
            return '    UNKNOWN("?");'
        
        constants = []
        for i, (name, value) in enumerate(enum_values):
            if i == len(enum_values) - 1:
                constants.append(f'    {name}({value});')  # Last one gets semicolon
            else:
                constants.append(f'    {name}({value}),')  # Others get comma
        
        return '\n'.join(constants)