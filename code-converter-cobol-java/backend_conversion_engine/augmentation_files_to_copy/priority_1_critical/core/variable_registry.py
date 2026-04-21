"""
Variable Registry System

Solves the critical issue where COBOL variables are split across multiple Java classes
but service methods only receive some classes, leading to compilation errors when trying
to access variables from missing classes.

This registry tracks which Java class owns each COBOL variable and enforces correct
method signatures during code generation.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
import logging
import re

from ir_schema.models import IRField, IRFieldGroup, IRRecord, IRProgram

logger = logging.getLogger(__name__)


class JavaClassType(str, Enum):
    """Types of generated Java classes"""
    DATA_CLASS = "DATA_CLASS"          # WsTempsVars, WsCustomerData
    FLAG_CLASS = "FLAG_CLASS"          # WsConvertFlag, WsStatusFlags
    COUNTER_CLASS = "COUNTER_CLASS"    # WsCounters, WsIndexes
    WORK_CLASS = "WORK_CLASS"          # WsWorkArea, WsTempFields
    CONSTANT_CLASS = "CONSTANT_CLASS"  # WsConstants, WsLiterals
    LINKAGE_CLASS = "LINKAGE_CLASS"    # LinkageSection data
    FILE_CLASS = "FILE_CLASS"          # File section records


@dataclass
class JavaClassInfo:
    """Information about a generated Java class"""
    class_name: str
    class_type: JavaClassType
    cobol_group: str  # Original COBOL group name (e.g., WS-TEMPS-VARS)
    package_name: str = "com.cobol.conversion.data"
    
    # Variables owned by this class
    owned_variables: Set[str] = field(default_factory=set)
    
    # Class generation info
    fields: List[Dict[str, Any]] = field(default_factory=list)
    methods: List[str] = field(default_factory=list)
    
    # Dependencies
    depends_on: Set[str] = field(default_factory=set)  # Other classes this depends on
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class VariableOwnership:
    """Tracks ownership of a COBOL variable"""
    cobol_name: str
    java_class: str
    java_field_name: str
    access_path: str  # How to access: "vars.wsTempsF" or "flags.wsConvertFlag"
    
    # Type information
    cobol_type: str
    java_type: str
    
    # Hierarchy information
    parent_group: Optional[str] = None
    is_group: bool = False
    children: List[str] = field(default_factory=list)
    
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class MethodSignature:
    """Method signature with required Java classes"""
    method_name: str
    return_type: str = "void"
    parameters: List[Tuple[str, str]] = field(default_factory=list)  # (type, name)
    
    # Variables accessed in this method
    accessed_variables: Set[str] = field(default_factory=set)
    
    # Required classes (derived from accessed variables)
    required_classes: Set[str] = field(default_factory=set)
    
    # Generated signature
    signature: str = ""
    
    metadata: Dict[str, Any] = field(default_factory=dict)


class VariableRegistry:
    """
    Central registry that tracks which Java class owns each COBOL variable.
    
    This solves the problem where AI generates method calls to variables in classes
    that aren't passed as parameters to the method.
    """
    
    def __init__(self):
        self.variable_ownership: Dict[str, VariableOwnership] = {}
        self.java_classes: Dict[str, JavaClassInfo] = {}
        self.method_signatures: Dict[str, MethodSignature] = {}
        
        # Classification rules
        self.classification_rules = self._build_classification_rules()
    
    def register_from_ir_program(self, ir_program: IRProgram):
        """
        Build the registry from an IR program.
        
        Step 1: Analyze data division and classify variables into Java classes.
        
        Supports both old IR format (data_division) and new IR format (data_model).
        """
        logger.info(f"Building variable registry for program: {ir_program.program_name}")
        
        # Check if IR has old format (data_division) or new format (data_model)
        if hasattr(ir_program, 'data_division') and ir_program.data_division:
            # Old IR format: data_division.working_storage
            logger.info("Using old IR format (data_division)")
            
            # Process working storage section
            if hasattr(ir_program.data_division, 'working_storage') and ir_program.data_division.working_storage:
                self._process_data_section(
                    ir_program.data_division.working_storage,
                    "WORKING_STORAGE"
                )
            
            # Process linkage section
            if hasattr(ir_program.data_division, 'linkage') and ir_program.data_division.linkage:
                self._process_data_section(
                    ir_program.data_division.linkage,
                    "LINKAGE"
                )
            
            # Process file section
            if hasattr(ir_program.data_division, 'file_section') and ir_program.data_division.file_section:
                self._process_file_section(ir_program.data_division.file_section)
                
        elif hasattr(ir_program, 'data_model') and ir_program.data_model:
            # New IR format: data_model["records"]
            logger.info("Using new IR format (data_model)")
            
            # Process records from data_model
            records = ir_program.data_model.get("records", [])
            if records:
                self._process_data_section(records, "WORKING_STORAGE")
            else:
                logger.warning("IR data_model has no records")
        else:
            # IR is malformed - neither format present
            logger.error("IR is malformed: Missing both 'data_division' and 'data_model' attributes")
            raise ValueError(
                "IR structure error: IRProgram must have either 'data_division' (old format) "
                "or 'data_model' (new format) attribute. "
                "This indicates the IR was not properly constructed in Stage 2."
            )
        
        # Generate Java class information
        self._generate_java_classes()
        
        logger.info(f"Registry built: {len(self.java_classes)} Java classes, {len(self.variable_ownership)} variables")
    
    def _process_data_section(self, records: List[IRRecord], section_type: str):
        """Process a data section (working storage, linkage, etc.)"""
        for record in records:
            self._classify_and_register_record(record, section_type)
    
    def _process_file_section(self, file_descriptors: List[Any]):
        """Process file section records"""
        for fd in file_descriptors:
            # File records get their own classes
            class_name = self._generate_class_name(fd.name, JavaClassType.FILE_CLASS)
            self._register_file_record(fd, class_name)
    
    def _classify_and_register_record(self, record: IRRecord, section_type: str):
        """
        Classify a COBOL record into appropriate Java class type and register variables.
        
        This is where the magic happens - we decide which variables go into which classes.
        """
        record_name = record.name
        
        # Determine Java class type based on naming patterns and content
        java_class_type = self._classify_record_type(record)
        
        # Generate Java class name
        java_class_name = self._generate_class_name(record_name, java_class_type)
        
        # Create or update Java class info
        if java_class_name not in self.java_classes:
            self.java_classes[java_class_name] = JavaClassInfo(
                class_name=java_class_name,
                class_type=java_class_type,
                cobol_group=record_name
            )
        
        java_class = self.java_classes[java_class_name]
        
        # Register all variables in this record
        self._register_variables_in_structure(record.structure, java_class_name, record_name)
        
        logger.debug(f"Classified {record_name} -> {java_class_name} ({java_class_type.value})")
    
    def _classify_record_type(self, record: IRRecord) -> JavaClassType:
        """
        Classify a COBOL record into a Java class type based on naming patterns and content.
        
        This uses heuristics to determine the purpose of the data structure.
        """
        name = record.name.upper()
        
        # Check classification rules
        for rule in self.classification_rules:
            if rule["matcher"](name, record):
                return rule["type"]
        
        # Default to DATA_CLASS
        return JavaClassType.DATA_CLASS
    
    def _build_classification_rules(self) -> List[Dict[str, Any]]:
        """Build rules for classifying COBOL records into Java class types"""
        return [
            {
                "type": JavaClassType.FLAG_CLASS,
                "matcher": lambda name, record: (
                    "FLAG" in name or "STATUS" in name or "SWITCH" in name or
                    name.endswith("-FLAG") or name.endswith("-STATUS") or
                    self._contains_mostly_flags(record)
                )
            },
            {
                "type": JavaClassType.COUNTER_CLASS,
                "matcher": lambda name, record: (
                    "COUNTER" in name or "INDEX" in name or "COUNT" in name or
                    name.endswith("-CTR") or name.endswith("-IDX") or
                    self._contains_mostly_counters(record)
                )
            },
            {
                "type": JavaClassType.WORK_CLASS,
                "matcher": lambda name, record: (
                    "WORK" in name or "TEMP" in name or "SCRATCH" in name or
                    name.startswith("WS-WORK") or name.startswith("WS-TEMP")
                )
            },
            {
                "type": JavaClassType.CONSTANT_CLASS,
                "matcher": lambda name, record: (
                    "CONST" in name or "LITERAL" in name or
                    name.endswith("-CONST") or name.endswith("-LIT") or
                    self._contains_mostly_constants(record)
                )
            },
            {
                "type": JavaClassType.LINKAGE_CLASS,
                "matcher": lambda name, record: (
                    record.section == "LINKAGE"
                )
            }
        ]
    
    def _contains_mostly_flags(self, record: IRRecord) -> bool:
        """Check if record contains mostly flag-like fields"""
        if not hasattr(record.structure, 'children'):
            return False
        
        flag_count = 0
        total_count = 0
        
        def count_flags(structure):
            nonlocal flag_count, total_count
            if hasattr(structure, 'children'):
                for child in structure.children:
                    total_count += 1
                    if isinstance(child, IRField):
                        if (child.pic and ('X(1)' in child.pic or child.pic == 'X') or
                            'FLAG' in child.name.upper() or 'STATUS' in child.name.upper()):
                            flag_count += 1
                    count_flags(child)
        
        count_flags(record.structure)
        return total_count > 0 and (flag_count / total_count) > 0.6
    
    def _contains_mostly_counters(self, record: IRRecord) -> bool:
        """Check if record contains mostly counter-like fields"""
        if not hasattr(record.structure, 'children'):
            return False
        
        counter_count = 0
        total_count = 0
        
        def count_counters(structure):
            nonlocal counter_count, total_count
            if hasattr(structure, 'children'):
                for child in structure.children:
                    total_count += 1
                    if isinstance(child, IRField):
                        name_upper = child.name.upper()
                        if ('COUNT' in name_upper or 'INDEX' in name_upper or 
                            'CTR' in name_upper or 'IDX' in name_upper or
                            (child.pic and re.match(r'9\([1-4]\)', child.pic))):
                            counter_count += 1
                    count_counters(child)
        
        count_counters(record.structure)
        return total_count > 0 and (counter_count / total_count) > 0.5
    
    def _contains_mostly_constants(self, record: IRRecord) -> bool:
        """Check if record contains mostly constant-like fields"""
        if not hasattr(record.structure, 'children'):
            return False
        
        constant_count = 0
        total_count = 0
        
        def count_constants(structure):
            nonlocal constant_count, total_count
            if hasattr(structure, 'children'):
                for child in structure.children:
                    total_count += 1
                    if isinstance(child, IRField):
                        if (child.value is not None or  # Has VALUE clause
                            'CONST' in child.name.upper() or
                            'LITERAL' in child.name.upper()):
                            constant_count += 1
                    count_constants(child)
        
        count_constants(record.structure)
        return total_count > 0 and (constant_count / total_count) > 0.4
    
    def _generate_class_name(self, cobol_name: str, class_type: JavaClassType) -> str:
        """Generate Java class name from COBOL name and type"""
        # Convert WS-TEMPS-VARS to WsTempsVars
        parts = cobol_name.replace('-', '_').split('_')
        # Remove common prefixes
        if parts[0].upper() in ['WS', 'WORK', 'WORKING']:
            parts = parts[1:]
        
        base_name = ''.join(word.capitalize() for word in parts if word)
        
        # Add type-specific suffix if needed
        if class_type == JavaClassType.FLAG_CLASS and not base_name.endswith('Flag'):
            if not any(suffix in base_name for suffix in ['Flag', 'Status', 'Switch']):
                base_name += 'Flags'
        elif class_type == JavaClassType.COUNTER_CLASS and not base_name.endswith('Counter'):
            if not any(suffix in base_name for suffix in ['Counter', 'Index', 'Count']):
                base_name += 'Counters'
        elif class_type == JavaClassType.WORK_CLASS and not base_name.endswith('Work'):
            if not any(suffix in base_name for suffix in ['Work', 'Temp', 'Scratch']):
                base_name += 'Work'
        elif class_type == JavaClassType.CONSTANT_CLASS and not base_name.endswith('Const'):
            if not any(suffix in base_name for suffix in ['Const', 'Literal']):
                base_name += 'Constants'
        
        return base_name
    
    def _register_variables_in_structure(self, structure, java_class_name: str, parent_group: str, prefix: str = ""):
        """Recursively register all variables in a data structure"""
        if isinstance(structure, IRFieldGroup):
            # Register the group itself
            full_name = f"{prefix}{structure.name}" if prefix else structure.name
            self._register_variable(
                cobol_name=full_name,
                java_class=java_class_name,
                parent_group=parent_group,
                is_group=True,
                structure=structure
            )
            
            # Register children
            for child in structure.children:
                self._register_variables_in_structure(
                    child, java_class_name, parent_group, f"{full_name}."
                )
        
        elif isinstance(structure, IRField):
            full_name = f"{prefix}{structure.name}" if prefix else structure.name
            self._register_variable(
                cobol_name=full_name,
                java_class=java_class_name,
                parent_group=parent_group,
                is_group=False,
                structure=structure
            )
    
    def _register_variable(self, cobol_name: str, java_class: str, parent_group: str, 
                          is_group: bool, structure):
        """Register a single variable in the registry"""
        # Generate Java field name
        java_field_name = self._to_camel_case(cobol_name.split('.')[-1])
        
        # Generate access path
        class_instance_name = self._get_class_instance_name(java_class)
        access_path = f"{class_instance_name}.{java_field_name}"
        
        # Determine types
        if is_group:
            cobol_type = "GROUP"
            java_type = "Object"  # Or a nested class
        else:
            cobol_type = structure.type.value if hasattr(structure, 'type') else "UNKNOWN"
            java_type = self._map_cobol_to_java_type(cobol_type)
        
        # Create ownership record
        ownership = VariableOwnership(
            cobol_name=cobol_name,
            java_class=java_class,
            java_field_name=java_field_name,
            access_path=access_path,
            cobol_type=cobol_type,
            java_type=java_type,
            parent_group=parent_group,
            is_group=is_group
        )
        
        self.variable_ownership[cobol_name] = ownership
        
        # Add to Java class
        if java_class in self.java_classes:
            self.java_classes[java_class].owned_variables.add(cobol_name)
        
        logger.debug(f"Registered variable: {cobol_name} -> {access_path}")
    
    def _register_file_record(self, file_descriptor, java_class_name: str):
        """Register file record variables"""
        # Implementation for file records
        pass
    
    def _generate_java_classes(self):
        """Generate Java class information from registered variables"""
        for class_name, class_info in self.java_classes.items():
            # Generate fields for this class
            for var_name in class_info.owned_variables:
                ownership = self.variable_ownership[var_name]
                
                field_info = {
                    "name": ownership.java_field_name,
                    "type": ownership.java_type,
                    "cobol_source": ownership.cobol_name,
                    "is_group": ownership.is_group
                }
                class_info.fields.append(field_info)
    
    def scan_procedure_for_variables(self, procedure_text: str) -> Set[str]:
        """
        Step 2: Scan procedure division text for variable references.
        
        This doesn't need to understand logic, just find COBOL variable names.
        """
        variables_found = set()
        
        # Simple tokenization - look for COBOL variable patterns
        # COBOL variables: alphanumeric with hyphens, can have OF/IN qualifiers
        cobol_var_pattern = r'\b[A-Z][A-Z0-9-]*(?:\s+(?:OF|IN)\s+[A-Z][A-Z0-9-]*)*\b'
        
        matches = re.findall(cobol_var_pattern, procedure_text.upper())
        
        for match in matches:
            # Clean up the match
            var_name = match.strip()
            
            # Skip COBOL keywords
            if var_name not in self._get_cobol_keywords():
                variables_found.add(var_name)
        
        # Filter to only variables we know about
        known_variables = {var for var in variables_found if var in self.variable_ownership}
        
        logger.debug(f"Found {len(known_variables)} known variables in procedure: {known_variables}")
        return known_variables
    
    def generate_method_signature(self, method_name: str, accessed_variables: Set[str]) -> MethodSignature:
        """
        Step 3: Generate method signature with required Java classes.
        
        This ensures the method has access to all Java classes containing
        the variables it needs to access.
        """
        # Determine which Java classes are needed
        required_classes = set()
        for var_name in accessed_variables:
            if var_name in self.variable_ownership:
                ownership = self.variable_ownership[var_name]
                required_classes.add(ownership.java_class)
        
        # Generate parameters
        parameters = []
        for class_name in sorted(required_classes):
            instance_name = self._get_class_instance_name(class_name)
            parameters.append((class_name, instance_name))
        
        # Generate signature string
        param_strings = [f"{class_name} {instance_name}" for class_name, instance_name in parameters]
        signature = f"public void {method_name}({', '.join(param_strings)})"
        
        # Create method signature object
        method_sig = MethodSignature(
            method_name=method_name,
            parameters=parameters,
            accessed_variables=accessed_variables,
            required_classes=required_classes,
            signature=signature
        )
        
        self.method_signatures[method_name] = method_sig
        
        logger.info(f"Generated signature for {method_name}: {signature}")
        return method_sig
    
    def get_variable_access_path(self, cobol_variable: str) -> Optional[str]:
        """Get the Java access path for a COBOL variable"""
        if cobol_variable in self.variable_ownership:
            return self.variable_ownership[cobol_variable].access_path
        return None
    
    def get_owning_class(self, cobol_variable: str) -> Optional[str]:
        """Get the Java class that owns a COBOL variable"""
        if cobol_variable in self.variable_ownership:
            return self.variable_ownership[cobol_variable].java_class
        return None
    
    def validate_method_access(self, method_name: str, accessed_variables: Set[str]) -> Dict[str, Any]:
        """
        Validate that a method has access to all variables it tries to use.
        
        Returns validation results with any missing classes or variables.
        """
        if method_name not in self.method_signatures:
            return {
                "valid": False,
                "error": f"Method {method_name} not found in registry"
            }
        
        method_sig = self.method_signatures[method_name]
        available_classes = method_sig.required_classes
        
        missing_variables = []
        missing_classes = set()
        
        for var_name in accessed_variables:
            if var_name not in self.variable_ownership:
                missing_variables.append(var_name)
            else:
                ownership = self.variable_ownership[var_name]
                if ownership.java_class not in available_classes:
                    missing_classes.add(ownership.java_class)
        
        is_valid = len(missing_variables) == 0 and len(missing_classes) == 0
        
        return {
            "valid": is_valid,
            "missing_variables": missing_variables,
            "missing_classes": list(missing_classes),
            "available_classes": list(available_classes),
            "method_signature": method_sig.signature
        }
    
    def _to_camel_case(self, cobol_name: str) -> str:
        """Convert COBOL name to camelCase"""
        parts = cobol_name.lower().split('-')
        return parts[0] + ''.join(word.capitalize() for word in parts[1:])
    
    def _get_class_instance_name(self, class_name: str) -> str:
        """Get instance name for a Java class"""
        # Convert WsTempsVars to tempsVars, WsConvertFlag to convertFlag
        if class_name.startswith('Ws'):
            base_name = class_name[2:]  # Remove 'Ws' prefix
        else:
            base_name = class_name
        
        return base_name[0].lower() + base_name[1:] if base_name else class_name.lower()
    
    def _map_cobol_to_java_type(self, cobol_type: str) -> str:
        """Map COBOL type to Java type"""
        type_mapping = {
            "STRING": "String",
            "DECIMAL": "BigDecimal",
            "INTEGER": "int",
            "PACKED_DECIMAL": "BigDecimal",
            "BINARY": "long",
            "BOOLEAN": "boolean",
            "DATE": "LocalDate",
            "TIME": "LocalTime",
            "DATETIME": "LocalDateTime"
        }
        return type_mapping.get(cobol_type, "Object")
    
    def _get_cobol_keywords(self) -> Set[str]:
        """Get set of COBOL keywords to exclude from variable detection"""
        return {
            "MOVE", "TO", "FROM", "ADD", "SUBTRACT", "MULTIPLY", "DIVIDE",
            "COMPUTE", "IF", "ELSE", "END-IF", "PERFORM", "UNTIL", "TIMES",
            "VARYING", "CALL", "USING", "RETURNING", "DISPLAY", "ACCEPT",
            "READ", "WRITE", "OPEN", "CLOSE", "STOP", "RUN", "EXIT",
            "EVALUATE", "WHEN", "OTHER", "END-EVALUATE", "GO", "GOTO",
            "CONTINUE", "NEXT", "SENTENCE", "AND", "OR", "NOT",
            "EQUAL", "EQUALS", "GREATER", "LESS", "THAN", "NUMERIC",
            "ALPHABETIC", "SPACE", "SPACES", "ZERO", "ZEROS", "ZEROES",
            "HIGH-VALUE", "HIGH-VALUES", "LOW-VALUE", "LOW-VALUES",
            "QUOTE", "QUOTES", "ALL"
        }
    
    def get_registry_summary(self) -> Dict[str, Any]:
        """Get summary of the registry for debugging/reporting"""
        return {
            "total_variables": len(self.variable_ownership),
            "total_classes": len(self.java_classes),
            "class_breakdown": {
                class_name: {
                    "type": class_info.class_type.value,
                    "variable_count": len(class_info.owned_variables),
                    "cobol_group": class_info.cobol_group
                }
                for class_name, class_info in self.java_classes.items()
            },
            "method_signatures": len(self.method_signatures)
        }
    
    def merge_registry(self, other_registry: 'VariableRegistry'):
        """
        Merge another variable registry into this one.
        
        This is used in hierarchical conversion to accumulate context
        from previous layers.
        
        Args:
            other_registry: Registry to merge from
        """
        if not other_registry:
            return
        
        # Merge variable ownership
        for var_name, ownership in other_registry.variable_ownership.items():
            if var_name not in self.variable_ownership:
                self.variable_ownership[var_name] = ownership
        
        # Merge Java classes
        for class_name, class_info in other_registry.java_classes.items():
            if class_name not in self.java_classes:
                self.java_classes[class_name] = class_info
            else:
                # Merge owned variables
                self.java_classes[class_name].owned_variables.update(class_info.owned_variables)
                # Merge fields and methods
                self.java_classes[class_name].fields.extend(class_info.fields)
                self.java_classes[class_name].methods.extend(class_info.methods)
                # Merge dependencies
                self.java_classes[class_name].depends_on.update(class_info.depends_on)
        
        # Merge method signatures
        for method_name, signature in other_registry.method_signatures.items():
            if method_name not in self.method_signatures:
                self.method_signatures[method_name] = signature
        
        logger.debug(f"Merged registry: {len(other_registry.variable_ownership)} variables, "
                    f"{len(other_registry.java_classes)} classes")


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def build_variable_registry(ir_program: IRProgram) -> VariableRegistry:
    """
    Convenience function to build a variable registry from an IR program.
    
    Args:
        ir_program: IR program to analyze
        
    Returns:
        Populated variable registry
    """
    registry = VariableRegistry()
    registry.register_from_ir_program(ir_program)
    return registry


def generate_constrained_method_signature(registry: VariableRegistry, 
                                        method_name: str, 
                                        procedure_text: str) -> str:
    """
    Convenience function to generate a constrained method signature.
    
    This implements the full workflow:
    1. Scan procedure for variables
    2. Generate method signature with required classes
    3. Return signature for AI constraint
    
    Args:
        registry: Variable registry
        method_name: Name of the method to generate
        procedure_text: COBOL procedure text to analyze
        
    Returns:
        Method signature string for AI constraint
    """
    # Step 2: Scan for variables
    accessed_variables = registry.scan_procedure_for_variables(procedure_text)
    
    # Step 3: Generate signature
    method_sig = registry.generate_method_signature(method_name, accessed_variables)
    
    return method_sig.signature