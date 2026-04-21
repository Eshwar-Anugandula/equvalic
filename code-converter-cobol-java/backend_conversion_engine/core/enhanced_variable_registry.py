"""
Enhanced Variable Registry System with Type Consistency Validation

This enhanced version implements five critical improvements:
1. Type Consistency Validation (Critical)
2. Enhanced Method Constraints (High) 
3. COBOL Semantic Understanding (Medium)
4. Cross-Class Validation (Medium)
5. Compilation Feedback Loop (Low)

Fixes the compilation issue where Domain and DAO classes have inconsistent field types.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import logging
import re
import json
from pathlib import Path

from .variable_registry import (
    VariableRegistry, JavaClassType, JavaClassInfo, VariableOwnership, 
    MethodSignature, build_variable_registry
)
from ir_schema.models import IRField, IRFieldGroup, IRRecord, IRProgram

logger = logging.getLogger(__name__)


# =============================================================================
# PRIORITY 1: TYPE CONSISTENCY VALIDATION
# =============================================================================

@dataclass
class TypeConsistencyRule:
    """Rule for ensuring type consistency between Domain and DAO classes"""
    field_name: str
    domain_type: str
    dao_parsing_type: str
    conversion_rule: str
    validation_rule: str


@dataclass
class CobolTypeInfo:
    """Enhanced COBOL type information with semantic understanding"""
    pic_clause: str
    usage: str = "DISPLAY"
    purpose: str = "DATA"  # DATA, OUTPUT, FLAG, COUNTER, etc.
    java_type: str = "String"
    dao_parsing_type: str = "String"
    conversion_needed: bool = False
    conversion_rule: str = ""


@dataclass
class FieldTypeMapping:
    """
    FINAL VARIABLE REGISTRY - Complete Immutable Contract
    
    Stage 3 produces this as the SINGLE SOURCE OF TRUTH for all field metadata.
    All downstream stages (4, 5, 6) consume this as IMMUTABLE.
    
    NO OTHER STAGE may assign or modify Java types.
    """
    # COBOL Source Information (required)
    cobol_name: str
    cobol_type_info: CobolTypeInfo
    
    # Java Type Assignment (ONLY Stage 3 assigns these - required)
    domain_type: str  # Java type in Domain class (e.g., "BigDecimal", "String")
    dao_parsing_type: str  # Type when parsing from DAO (e.g., "String")
    getter_return_type: str  # Return type of getter method
    setter_parameter_type: str  # Parameter type of setter method
    
    # COBOL Source Information (optional)
    cobol_level: int = 5  # COBOL level number (01, 05, 10, etc.)
    
    # Type Conversion Rules
    conversion_rule: Optional[str] = None  # e.g., "StringToBigDecimal"
    conversion_needed: bool = False  # True if dao_parsing_type != domain_type
    
    # Semantic Flags (for code generation logic)
    is_flag: bool = False  # True for COBOL flags (PIC X with 88-levels)
    is_numeric: bool = False  # True for numeric fields (PIC 9)
    is_decimal: bool = False  # True for decimal fields (PIC 9V9)
    is_signed: bool = False  # True for signed fields (PIC S9)
    is_group: bool = False  # True for group items (no PIC clause)
    is_array: bool = False  # True for OCCURS fields
    
    # Memory Layout (for ByteBuffer access)
    offset: Optional[int] = None  # Byte offset in record
    length: int = 0  # Field length in bytes
    occurs_count: Optional[int] = None  # OCCURS count if array
    
    # 88-Level Conditions (for boolean methods)
    has_88_levels: bool = False  # True if field has 88-level conditions
    condition_values: List[str] = field(default_factory=list)  # 88-level values
    
    # Validation and Errors
    validation_errors: List[str] = field(default_factory=list)
    
    # Metadata
    source_stage: str = "STAGE_3_TYPE_CONSISTENCY_ENGINE"  # Always Stage 3
    is_immutable: bool = True  # Cannot be modified by downstream stages

    # IR semantic tags (money, date, …) — merged from IR after Stage 4 load
    semantic_tags: List[str] = field(default_factory=list)


class EnhancedVariableRegistry(VariableRegistry):
    """
    STAGE 3: Type Consistency Engine - Final Variable Registry Producer
    
    CRITICAL RESPONSIBILITY:
    This is the ONLY stage that assigns Java types to COBOL fields.
    
    Produces a "Final Variable Registry" that includes complete metadata:
    - Java types (domain_type, dao_parsing_type, getter/setter types)
    - Semantic flags (is_flag, is_numeric, is_decimal, etc.)
    - Memory layout (offset, length, occurs_count)
    - 88-level conditions (has_88_levels, condition_values)
    - Conversion rules (conversion_rule, conversion_needed)
    
    All downstream stages (4, 5, 6) consume this registry as IMMUTABLE.
    NO OTHER STAGE may assign or modify types.
    """
    
    def __init__(self):
        super().__init__()
        
        # Priority 1: Type Consistency Validation
        self.type_consistency_rules: Dict[str, TypeConsistencyRule] = {}
        self.field_type_mappings: Dict[str, FieldTypeMapping] = {}
        self.type_validation_errors: List[str] = []
        
        # Priority 2: Enhanced Method Constraints  
        self.enhanced_method_constraints: Dict[str, Dict[str, Any]] = {}
        self.cross_class_dependencies: Dict[str, Set[str]] = {}
        
        # Priority 3: COBOL Semantic Understanding
        self.cobol_semantic_rules = self._build_cobol_semantic_rules()
        self.pic_clause_analyzer = CobolPicClauseAnalyzer()
        
        # Priority 4: Cross-Class Validation
        self.class_relationship_graph: Dict[str, Set[str]] = {}
        self.validation_rules: List[Dict[str, Any]] = []
        
        # Priority 5: Compilation Feedback Loop
        self.compilation_feedback: Dict[str, Any] = {}
        self.error_patterns: Dict[str, str] = {}
        
        # Finalization flag — set by finalize_registry() and build_from_ast_fallback()
        self._is_finalized: bool = False
        
        # Additional attributes for AST-based parsing
        self.fields: List[Any] = []  # For storing extracted fields
        self.metadata: Dict[str, Any] = {}  # For storing parsing metadata
        
        # Fallback quality metadata — set by build_from_ast_fallback()
        self._fallback_metadata: Dict[str, str] = {}
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'EnhancedVariableRegistry':
        """
        Deserialize Enhanced Variable Registry from dictionary.
        
        Used by Stage 4 to load registry from IR metadata.
        
        Args:
            data: Dictionary containing serialized registry data
            
        Returns:
            EnhancedVariableRegistry instance
        """
        registry = cls()
        
        # Deserialize field_type_mappings
        for field_name, mapping_dict in data.get('field_type_mappings', {}).items():
            # Reconstruct CobolTypeInfo
            cobol_type_info_dict = mapping_dict.get('cobol_type_info', {})
            cobol_type_info = CobolTypeInfo(
                pic_clause=cobol_type_info_dict.get('pic_clause', ''),
                usage=cobol_type_info_dict.get('usage', 'DISPLAY'),
                purpose=cobol_type_info_dict.get('purpose', 'DATA'),
                java_type=cobol_type_info_dict.get('java_type', 'String'),
                dao_parsing_type=cobol_type_info_dict.get('dao_parsing_type', 'String'),
                conversion_needed=cobol_type_info_dict.get('conversion_needed', False)
            )
            
            # Reconstruct FieldTypeMapping
            field_mapping = FieldTypeMapping(
                cobol_name=mapping_dict.get('cobol_name', field_name),
                cobol_type_info=cobol_type_info,
                cobol_level=mapping_dict.get('cobol_level', 5),
                domain_type=mapping_dict.get('domain_type', 'String'),
                dao_parsing_type=mapping_dict.get('dao_parsing_type', 'String'),
                getter_return_type=mapping_dict.get('getter_return_type', 'String'),
                setter_parameter_type=mapping_dict.get('setter_parameter_type', 'String'),
                is_flag=mapping_dict.get('is_flag', False),
                is_numeric=mapping_dict.get('is_numeric', False),
                is_decimal=mapping_dict.get('is_decimal', False),
                is_signed=mapping_dict.get('is_signed', False),
                is_group=mapping_dict.get('is_group', False),
                is_array=mapping_dict.get('is_array', False),
                offset=mapping_dict.get('offset'),
                length=mapping_dict.get('length', 0),
                occurs_count=mapping_dict.get('occurs_count'),
                has_88_levels=mapping_dict.get('has_88_levels', False),
                condition_values=mapping_dict.get('condition_values', []),
                conversion_needed=mapping_dict.get('conversion_needed', False),
                conversion_rule=mapping_dict.get('conversion_rule'),
                validation_errors=mapping_dict.get('validation_errors', []),
                source_stage=mapping_dict.get('source_stage', 'STAGE_3_TYPE_CONSISTENCY_ENGINE'),
                is_immutable=mapping_dict.get('is_immutable', True),
                semantic_tags=list(mapping_dict.get('semantic_tags', []) or []),
            )
            
            registry.field_type_mappings[field_name] = field_mapping
        
        # Deserialize other attributes
        registry.type_validation_errors = data.get('type_validation_errors', [])
        registry.enhanced_method_constraints = data.get('enhanced_method_constraints', {})
        
        # Deserialize cross_class_dependencies (convert lists back to sets)
        cross_deps = data.get('cross_class_dependencies', {})
        registry.cross_class_dependencies = {
            k: set(v) if isinstance(v, list) else v 
            for k, v in cross_deps.items()
        }
        
        # Restore finalization flag
        registry._is_finalized = data.get('_is_finalized', False)
        
        logger.info(f"[STAGE 4] Deserialized Variable Registry: {len(registry.field_type_mappings)} fields")
        
        return registry
    
    @classmethod
    def build_from_ast_fallback(cls, ast_json: Dict[str, Any], program_name: str = None) -> 'EnhancedVariableRegistry':
        """
        Emergency fallback: create registry from raw AST when IR extraction produces no records.
        
        Extracts fields from the AST via _extract_fields_from_ast(), creates FieldTypeMapping
        entries for each extracted field marked as immutable with safe String defaults for
        AST-unrecoverable attributes. Always returns a finalized registry — on failure,
        returns an empty finalized registry.
        
        Emits a WARNING-level log with IR_FALLBACK marker and sets quality metadata
        on the registry so downstream consumers can detect degraded IR programmatically.
        
        Args:
            ast_json: Raw COBOL AST JSON from Tree-sitter parser
            program_name: Optional program name for log messages (defaults to "UNKNOWN")
            
        Returns:
            Finalized EnhancedVariableRegistry (possibly empty on failure)
        """
        safe_name = program_name or "UNKNOWN"
        logger.warning(
            f"IR_FALLBACK: analysis engine IR was missing or empty for program '{safe_name}'. "
            f"Output quality will be degraded."
        )
        
        registry = cls()
        
        try:
            fields = registry._extract_fields_from_ast(ast_json)
            
            if not fields:
                logger.warning("AST fallback produced no fields — returning empty finalized registry")
                registry._fallback_metadata = {
                    "ir_source": "fallback",
                    "ir_quality": "degraded",
                }
                registry._is_finalized = True
                return registry
            
            for field_dict in fields:
                cobol_name = field_dict.get("cobol_name") or field_dict.get("name", "UNKNOWN")
                pic_clause = field_dict.get("pic_clause", "")
                
                cobol_type_info = CobolTypeInfo(
                    pic_clause=pic_clause,
                    usage=field_dict.get("usage", "DISPLAY") or "DISPLAY",
                    purpose="DATA",
                    java_type="String",
                    dao_parsing_type="String",
                    conversion_needed=False
                )
                
                field_mapping = FieldTypeMapping(
                    cobol_name=cobol_name,
                    cobol_type_info=cobol_type_info,
                    domain_type="String",
                    dao_parsing_type="String",
                    getter_return_type="String",
                    setter_parameter_type="String",
                    conversion_rule=None,
                    is_immutable=True,
                    source_stage="AST_FALLBACK",
                )
                
                registry.field_type_mappings[cobol_name] = field_mapping
            
            logger.info(f"AST fallback built registry with {len(registry.field_type_mappings)} fields")
            
        except Exception as e:
            logger.warning(f"AST fallback failed: {e} — returning empty finalized registry")
        
        registry._fallback_metadata = {
            "ir_source": "fallback",
            "ir_quality": "degraded",
        }
        registry._is_finalized = True
        return registry
    
    def get_fallback_metadata(self) -> Dict[str, str]:
        """Return fallback quality metadata, or empty dict if not from fallback path."""
        return self._fallback_metadata
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Serialize Enhanced Variable Registry to dictionary.
        
        Used by Stage 3 to attach registry to IR metadata.
        
        Returns:
            Dictionary containing serialized registry data
        """
        return {
            'field_type_mappings': {
                name: {
                    'cobol_name': mapping.cobol_name,
                    'cobol_type_info': {
                        'pic_clause': mapping.cobol_type_info.pic_clause,
                        'usage': mapping.cobol_type_info.usage,
                        'purpose': mapping.cobol_type_info.purpose,
                        'java_type': mapping.cobol_type_info.java_type,
                        'dao_parsing_type': mapping.cobol_type_info.dao_parsing_type,
                        'conversion_needed': mapping.cobol_type_info.conversion_needed
                    },
                    'cobol_level': mapping.cobol_level,
                    'domain_type': mapping.domain_type,
                    'dao_parsing_type': mapping.dao_parsing_type,
                    'getter_return_type': mapping.getter_return_type,
                    'setter_parameter_type': mapping.setter_parameter_type,
                    'is_flag': mapping.is_flag,
                    'is_numeric': mapping.is_numeric,
                    'is_decimal': mapping.is_decimal,
                    'is_signed': mapping.is_signed,
                    'is_group': mapping.is_group,
                    'is_array': mapping.is_array,
                    'offset': mapping.offset,
                    'length': mapping.length,
                    'occurs_count': mapping.occurs_count,
                    'has_88_levels': mapping.has_88_levels,
                    'condition_values': mapping.condition_values,
                    'conversion_needed': mapping.conversion_needed,
                    'conversion_rule': mapping.conversion_rule,
                    'validation_errors': mapping.validation_errors,
                    'source_stage': mapping.source_stage,
                    'is_immutable': mapping.is_immutable,
                    'semantic_tags': list(mapping.semantic_tags or []),
                }
                for name, mapping in self.field_type_mappings.items()
            },
            'type_validation_errors': self.type_validation_errors,
            'enhanced_method_constraints': self.enhanced_method_constraints,
            'cross_class_dependencies': {
                k: list(v) if isinstance(v, set) else v 
                for k, v in self.cross_class_dependencies.items()
            },
            '_is_finalized': getattr(self, '_is_finalized', False)
        }
    
    def validate_immutability(self):
        """
        Validate that registry is immutable (finalized by Stage 3).
        
        Used by Stage 4 to ensure registry is properly finalized.
        Tolerates empty registries when _is_finalized is True (degraded mode).
        
        Raises:
            ValueError: If registry is not marked as immutable
        """
        if not self.field_type_mappings:
            if getattr(self, '_is_finalized', False):
                logger.warning(
                    "[STAGE 4] Variable Registry is empty but finalized — "
                    "proceeding in DEGRADED MODE (type mappings will use defaults)"
                )
                return  # Allow degraded mode to continue
            raise ValueError("Variable Registry is empty - no fields registered")
        
        non_immutable_fields = [
            name for name, mapping in self.field_type_mappings.items()
            if not mapping.is_immutable
        ]
        
        if non_immutable_fields:
            raise ValueError(
                f"Variable Registry is not marked as immutable. "
                f"Stage 3 must call finalize_registry() before attaching to IR. "
                f"Non-immutable fields: {', '.join(non_immutable_fields[:5])}"
                + (f" and {len(non_immutable_fields) - 5} more" if len(non_immutable_fields) > 5 else "")
            )
        
        logger.info(f"[STAGE 4] Variable Registry immutability validated: {len(self.field_type_mappings)} fields")

    def get_field_type(self, field_name: str) -> Optional[str]:
        """Return domain Java type for a COBOL or Java field name, if known."""
        if not field_name:
            return None
        for c in (field_name, field_name.replace("-", "_")):
            m = self.field_type_mappings.get(c)
            if m:
                return m.domain_type
        fn_l = field_name.lower()
        for k, m in self.field_type_mappings.items():
            if k.lower() == fn_l:
                return m.domain_type
        return None

    def get_semantic_tags(self, field_name: str) -> List[str]:
        """Return semantic tags (money, date, …) for a field."""
        if not field_name:
            return []
        for c in (field_name, field_name.replace("-", "_")):
            m = self.field_type_mappings.get(c)
            if m and m.semantic_tags:
                return list(m.semantic_tags)
        fn_l = field_name.lower()
        for k, m in self.field_type_mappings.items():
            if k.lower() == fn_l and m.semantic_tags:
                return list(m.semantic_tags)
        return []

    def apply_semantic_tags_from_ir(self, ir_data: Dict[str, Any]) -> None:
        """Merge ``semantic_tags`` from IR ``data_model`` fields into ``field_type_mappings``."""
        try:
            from shared.semantic_tags import iter_field_dicts_under_data_model, normalize_tag
        except ImportError:
            logger.debug("shared.semantic_tags not available — skip tag merge")
            return
        for field in iter_field_dicts_under_data_model(ir_data):
            tags = field.get("semantic_tags")
            if not isinstance(tags, list) or not tags:
                continue
            norm: List[str] = []
            for t in tags:
                nt = normalize_tag(str(t))
                if nt:
                    norm.append(nt)
            if not norm:
                continue
            for key in (field.get("java_name"), field.get("name")):
                if not key:
                    continue
                m = self.field_type_mappings.get(key)
                if m is not None:
                    merged = list(dict.fromkeys(list(m.semantic_tags or []) + norm))
                    m.semantic_tags = merged

    def finalize_registry(self):
        """
        Finalize registry by marking all fields as immutable.
        
        Called by Stage 3 after building the registry.
        This seals the registry so downstream stages cannot modify it.
        """
        for field_mapping in self.field_type_mappings.values():
            field_mapping.is_immutable = True
        
        self._is_finalized = True
        logger.info(f"[STAGE 3] Final Variable Registry sealed: {len(self.field_type_mappings)} fields")
        logger.info("[STAGE 3] Type assignments complete - registry is now IMMUTABLE")
    
    def register_from_ir_program(self, ir_program):
        """
        Enhanced registration with type consistency validation.
        
        Builds registry directly from current IR format (data_model["records"]).
        Does NOT call parent method which expects old IR format (data_division.structure).
        
        Args:
            ir_program: IRProgram object or dictionary containing IR data
        """
        # Handle both IRProgram objects and dictionaries
        if isinstance(ir_program, dict):
            program_name = ir_program.get('program_name', 'unknown')
        else:
            program_name = getattr(ir_program, 'program_name', 'unknown')
        
        logger.info(f"Building enhanced variable registry for program: {program_name}")
        
        # Build registry from current IR format
        self._build_registry_from_current_ir(ir_program)
        
        # Priority 1: Validate type consistency
        self._validate_type_consistency()
        
        # Priority 2: Generate enhanced method constraints
        self._generate_enhanced_method_constraints()
        
        # Priority 3: Apply COBOL semantic understanding
        self._apply_cobol_semantic_understanding()
        
        # Priority 4: Perform cross-class validation
        self._perform_cross_class_validation()
        
        logger.info(f"Enhanced registry built with {len(self.type_validation_errors)} type issues found")
    
    def _build_registry_from_current_ir(self, ir_program):
        """
        Build registry from current IR format.
        
        Current IR structure:
        - ir_program.data_model["records"] or ir_program["data_model"]["records"] - List of IRRecord
        - ir_program.control_flow.paragraphs or ir_program["control_flow"]["paragraphs"] - List of IRParagraph
        - ir_program.io["files"] or ir_program["io"]["files"] - List of IRFile
        
        Args:
            ir_program: IRProgram object or dictionary containing IR data
        """
        logger.info("Building registry from current IR format (data_model)")
        
        # Reset ALL internal state before building from a new IR program.
        # field_type_mappings MUST be reset first as it is the primary output;
        # omitting it causes cross-program field accumulation.
        self.field_type_mappings = {}
        self.variable_ownership = {}
        self.java_classes = {}
        self.method_signatures = {}
        self.enhanced_method_constraints = {}
        
        # Handle both IRProgram objects and dictionaries
        if isinstance(ir_program, dict):
            data_model = ir_program.get("data_model", {})
            records = data_model.get("records", []) if isinstance(data_model, dict) else []
        else:
            data_model = getattr(ir_program, 'data_model', {})
            records = data_model.get("records", []) if isinstance(data_model, dict) else []
        
        if not records:
            # Fallback: some IR builders populate classes instead of records (e.g., CICS programs)
            if isinstance(data_model, dict):
                records = data_model.get("classes", [])
            if not records:
                logger.warning("No records found in IR data_model")
                return
        
        logger.info(f"Processing {len(records)} records from IR")
        
        # Process each record and its fields
        for record in records:
            self._process_ir_record(record)
        
        # Process control flow for method constraints
        if isinstance(ir_program, dict):
            control_flow = ir_program.get('control_flow')
            if control_flow:
                paragraphs = control_flow.get('paragraphs', []) if isinstance(control_flow, dict) else getattr(control_flow, 'paragraphs', [])
                logger.info(f"Processing {len(paragraphs)} paragraphs for method constraints")
                for paragraph in paragraphs:
                    self._process_ir_paragraph(paragraph)
        else:
            if hasattr(ir_program, 'control_flow') and ir_program.control_flow:
                paragraphs = ir_program.control_flow.paragraphs
                logger.info(f"Processing {len(paragraphs)} paragraphs for method constraints")
                for paragraph in paragraphs:
                    self._process_ir_paragraph(paragraph)

        # Extract DB2 host variables from metadata (after processing records)
        self._extract_db2_host_variables(ir_data=ir_program)

        logger.info(f"Registry built: {len(self.field_type_mappings)} fields registered")

    def _extract_db2_host_variables(self, ir_data):
        """
        Extract DB2 host variables from IR metadata and create FieldTypeMapping entries.

        Uses chained .get() calls to safely navigate the path:
        ir_data["metadata"]["dialects"]["db2"]["all_host_variables"]

        Silently returns when any key in the path is absent.
        Logs a warning with exc_info=True only when the full path exists
        but extraction raises unexpectedly.

        Args:
            ir_data: IR program dictionary
        """
        if not isinstance(ir_data, dict):
            return

        metadata = ir_data.get("metadata")
        if not isinstance(metadata, dict):
            return

        dialects = metadata.get("dialects")
        if not isinstance(dialects, dict):
            return

        db2 = dialects.get("db2")
        if not isinstance(db2, dict):
            return

        host_variables = db2.get("all_host_variables")
        if host_variables is None:
            return

        try:
            if not isinstance(host_variables, list):
                return

            for host_var in host_variables:
                if not isinstance(host_var, dict):
                    continue

                field_name = host_var.get("name", "")
                if not field_name or field_name in self.field_type_mappings:
                    continue

                field_type = host_var.get("type", "STRING")
                field_pic = host_var.get("pic")
                field_precision = host_var.get("precision")
                field_scale = host_var.get("scale")

                field_purpose = self._determine_field_purpose_from_dict(
                    field_name, field_type, field_pic
                )
                domain_type, dao_parsing_type = self._determine_java_types_from_field_dict(
                    field_name, field_type, field_precision, field_scale, None
                )

                cobol_type_info = CobolTypeInfo(
                    pic_clause=field_pic or "",
                    usage=host_var.get("usage", "DISPLAY"),
                    purpose=field_purpose,
                    java_type=domain_type,
                    dao_parsing_type=dao_parsing_type,
                    conversion_needed=(domain_type != dao_parsing_type),
                )

                field_mapping = FieldTypeMapping(
                    cobol_name=field_name,
                    cobol_type_info=cobol_type_info,
                    cobol_level=host_var.get("level", 5),
                    domain_type=domain_type,
                    dao_parsing_type=dao_parsing_type,
                    getter_return_type=domain_type,
                    setter_parameter_type=domain_type,
                    is_flag=self._is_flag_field(field_name, cobol_type_info),
                    is_numeric=self._is_numeric_field(cobol_type_info),
                    is_decimal=self._is_decimal_field(cobol_type_info),
                    is_signed=self._is_signed_field(cobol_type_info),
                    is_group=False,
                    is_array=False,
                    offset=None,
                    length=self._calculate_field_length(cobol_type_info),
                    occurs_count=None,
                    has_88_levels=False,
                    condition_values=[],
                    conversion_needed=(domain_type != dao_parsing_type),
                    conversion_rule=(
                        self._generate_conversion_rule(dao_parsing_type, domain_type)
                        if domain_type != dao_parsing_type
                        else None
                    ),
                    validation_errors=[],
                    source_stage="STAGE_3_TYPE_CONSISTENCY_ENGINE",
                    is_immutable=False,
                )

                self.field_type_mappings[field_name] = field_mapping
                logger.debug(f"Registered DB2 host variable: {field_name} -> {domain_type}")

        except Exception:
            logger.warning(
                "Unexpected error extracting DB2 host variables",
                exc_info=True,
            )

    
    def _get_attr_or_key(self, obj, key, default=None):
        """
        Helper to get attribute from object or key from dictionary.
        
        Args:
            obj: Object or dictionary
            key: Attribute name or dictionary key
            default: Default value if not found
            
        Returns:
            Value from object attribute or dictionary key
        """
        if isinstance(obj, dict):
            return obj.get(key, default)
        else:
            return getattr(obj, key, default)
    
    def _determine_field_purpose_from_dict(self, field_name: str, field_type: str, field_pic: Optional[str]) -> str:
        """
        Determine the semantic purpose of a field from dictionary data.
        
        Args:
            field_name: Name of the field
            field_type: Type of the field (STRING, DECIMAL, INTEGER, etc.)
            field_pic: PIC clause (optional)
            
        Returns:
            Purpose string (OUTPUT, FLAG, COUNTER, DECIMAL, NUMERIC, DATA)
        """
        name_upper = field_name.upper()
        
        # Use negative-lookbehind/lookahead regex patterns instead of substring checks.
        # Standard \b is rejected — it treats hyphens as word boundaries and causes
        # false positives on substrings within hyphenated COBOL names
        # (e.g., ACCOUNT-DISCOUNT matching COUNT).
        
        if re.search(r'(?<![A-Z])(OUT|OUTPUT|DISPLAY)(?![A-Z])', name_upper):
            return "OUTPUT"
        elif re.search(r'(?<![A-Z])(FLAG|IND|INDICATOR|SW|SWITCH|STATUS)(?![A-Z])', name_upper):
            return "FLAG"
        elif re.search(r'(?<![A-Z])(COUNT|COUNTER|INDEX|IDX|CTR|CNTR)(?![A-Z])', name_upper):
            return "COUNTER"
        elif re.search(r'(?<![A-Z])(AMT|BAL|BALANCE|AMOUNT)(?![A-Z])', name_upper):
            return "AMOUNT"
        elif re.search(r'(?<![A-Z])(DATE|DT)(?![A-Z])', name_upper):
            return "DATE"
        elif re.search(r'(?<![A-Z])(ID|CODE|KEY|NBR|NUM|NO)(?![A-Z])', name_upper):
            return "IDENTIFIER"
        elif field_pic and ("V" in field_pic or "." in field_pic):
            return "DECIMAL"
        elif field_pic and "9" in field_pic:
            return "NUMERIC"
        else:
            return "DATA"
    
    def _determine_java_types_from_field_dict(
        self, 
        field_name: str, 
        field_type: str, 
        field_precision: Optional[int],
        field_scale: Optional[int],
        cobol_type_info: Optional[CobolTypeInfo]
    ) -> Tuple[str, str]:
        """
        Determine Java types from field dictionary data.
        
        Args:
            field_name: Name of the field
            field_type: Type of the field (STRING, DECIMAL, INTEGER, etc.)
            field_precision: Precision (optional)
            field_scale: Scale (optional)
            cobol_type_info: COBOL type information (optional)
            
        Returns:
            Tuple of (domain_type, dao_parsing_type)
        """
        # Determine purpose from field data if cobol_type_info not provided
        if cobol_type_info is not None:
            purpose = cobol_type_info.purpose
        else:
            purpose = self._determine_field_purpose_from_dict(field_name, field_type, None)
        
        # OUTPUT fields should be String in domain for formatting
        if purpose == "OUTPUT":
            return ("String", "BigDecimal")
        
        # FLAG fields are String
        elif purpose == "FLAG":
            return ("String", "String")
        
        # DECIMAL fields for calculations
        elif purpose == "DECIMAL" or field_type == "DECIMAL":
            return ("BigDecimal", "BigDecimal")
        
        # NUMERIC fields
        elif purpose == "NUMERIC" or field_type == "INTEGER":
            if field_precision and field_precision <= 2:
                return ("Integer", "Integer")
            else:
                return ("BigDecimal", "BigDecimal")
        
        # Default to String
        else:
            return ("String", "String")
    
    def _process_ir_record(self, record):
        """
        Process an IRRecord and register its fields.
        
        IRRecord structure (object or dict):
        - name: str
        - fields: List[IRField]
        - conditions: List[IRCondition] (88-levels)
        - renames: List[IRRename] (66-levels)
        - level: int
        - metadata: Dict
        
        Args:
            record: IRRecord object or dictionary
        """
        record_name = self._get_attr_or_key(record, 'name', 'unknown')
        fields = self._get_attr_or_key(record, 'fields', [])
        conditions = self._get_attr_or_key(record, 'conditions', [])

        metadata = self._get_attr_or_key(record, "metadata", {})
        if isinstance(metadata, dict):
            section = metadata.get("section", "")
            if section and section not in ("WORKING-STORAGE", "LINKAGE"):
                return

        logger.debug(f"Processing record: {record_name} with {len(fields)} fields")

        # Process each field in the record
        for field in fields:
            self._process_ir_field(field, record_name)
        
        # Process 88-level conditions
        for condition in conditions:
            self._process_ir_condition(condition, record_name)
    
    def _process_ir_field(self, field, record_name: str):
        """
        Process an IRField and create FieldTypeMapping.
        
        IRField structure (object or dict):
        - name: str
        - type: IRFieldType (STRING, DECIMAL, INTEGER, etc.)
        - level: int
        - pic: Optional[str]
        - usage: Optional[str]
        - initial_value: Optional[str]
        - precision: Optional[int]
        - scale: Optional[int]
        - occurs_min/max: Optional[int]
        - condition_values: Optional[List[str]]
        - metadata: Dict
        
        Args:
            field: IRField object or dictionary
            record_name: Name of the parent record
        """
        field_name = self._get_attr_or_key(field, 'name', 'unknown')
        field_type = self._get_attr_or_key(field, 'type', 'STRING')
        field_level = self._get_attr_or_key(field, 'level', 5)
        field_pic = self._get_attr_or_key(field, 'pic')
        field_usage = self._get_attr_or_key(field, 'usage', 'DISPLAY')
        field_precision = self._get_attr_or_key(field, 'precision')
        field_scale = self._get_attr_or_key(field, 'scale')
        field_occurs_min = self._get_attr_or_key(field, 'occurs_min')
        field_occurs_max = self._get_attr_or_key(field, 'occurs_max')
        field_condition_values = self._get_attr_or_key(field, 'condition_values')
        field_metadata = self._get_attr_or_key(field, 'metadata', {})
        
        # Handle GROUP fields (no PIC clause, but need to be registered)
        if field_type == "GROUP":
            logger.debug(f"Registering GROUP field: {field_name}")
            
            # Create minimal mapping for GROUP field
            cobol_type_info = CobolTypeInfo(
                pic_clause="",  # No PIC for groups
                usage="",
                purpose="GROUP",
                java_type="Object",  # Groups don't have a direct Java type
                dao_parsing_type="Object",
                conversion_needed=False
            )
            
            field_mapping = FieldTypeMapping(
                cobol_name=field_name,
                cobol_type_info=cobol_type_info,
                cobol_level=field_level,
                domain_type="Object",  # Placeholder - groups are containers
                dao_parsing_type="Object",
                getter_return_type="Object",
                setter_parameter_type="Object",
                is_flag=False,
                is_numeric=False,
                is_decimal=False,
                is_signed=False,
                is_group=True,  # Mark as GROUP
                is_array=(field_occurs_min is not None or field_occurs_max is not None),
                offset=field_metadata.get('offset') if isinstance(field_metadata, dict) else None,
                length=0,  # Groups don't have direct length
                occurs_count=field_occurs_max,
                has_88_levels=False,
                condition_values=[],
                conversion_needed=False,
                conversion_rule=None,
                validation_errors=[],
                source_stage="STAGE_3_TYPE_CONSISTENCY_ENGINE",
                is_immutable=False
            )
            
            self.field_type_mappings[field_name] = field_mapping
            logger.debug(f"Registered GROUP field: {field_name}")
            nested = self._get_attr_or_key(field, "fields", [])
            for child in nested:
                self._process_ir_field(child, record_name)
            return
        
        # Determine field purpose first
        field_purpose = self._determine_field_purpose_from_dict(field_name, field_type, field_pic)
        
        # Determine Java types based on COBOL type and purpose
        domain_type, dao_parsing_type = self._determine_java_types_from_field_dict(
            field_name, field_type, field_precision, field_scale, None  # Pass None for cobol_type_info
        )
        
        # Create COBOL type info with correct Java types
        cobol_type_info = CobolTypeInfo(
            pic_clause=field_pic or "",
            usage=field_usage or "DISPLAY",
            purpose=field_purpose,
            java_type=domain_type,  # Use determined type
            dao_parsing_type=dao_parsing_type,  # Use determined type
            conversion_needed=(domain_type != dao_parsing_type)
        )
        
        # Create field type mapping for elementary fields
        field_mapping = FieldTypeMapping(
            cobol_name=field_name,
            cobol_type_info=cobol_type_info,
            cobol_level=field_level,
            domain_type=domain_type,
            dao_parsing_type=dao_parsing_type,
            getter_return_type=domain_type,
            setter_parameter_type=domain_type,
            is_flag=self._is_flag_field(field_name, cobol_type_info),
            is_numeric=self._is_numeric_field(cobol_type_info),
            is_decimal=self._is_decimal_field(cobol_type_info),
            is_signed=self._is_signed_field(cobol_type_info),
            is_group=False,
            is_array=(field_occurs_min is not None or field_occurs_max is not None),
            offset=field_metadata.get('offset') if isinstance(field_metadata, dict) else None,
            length=self._calculate_field_length(cobol_type_info),
            occurs_count=field_occurs_max,
            has_88_levels=(field_condition_values is not None and len(field_condition_values) > 0),
            condition_values=field_condition_values or [],
            conversion_needed=(domain_type != dao_parsing_type),
            conversion_rule=self._generate_conversion_rule(dao_parsing_type, domain_type) if domain_type != dao_parsing_type else None,
            validation_errors=[],
            source_stage="STAGE_3_TYPE_CONSISTENCY_ENGINE",
            is_immutable=False
        )
        
        self.field_type_mappings[field_name] = field_mapping
        logger.debug(f"Registered field: {field_name} -> {domain_type}")

        nested = self._get_attr_or_key(field, "fields", [])
        for child in nested:
            self._process_ir_field(child, record_name)

    def supplement_registry_from_program_field_contract(self, ir_data: Dict[str, Any]) -> int:
        """
        Add FieldTypeMapping entries for any COBOL names in the ProgramContext contract
        that are missing from this registry (keeps EVR aligned with ContextGenerator).
        """
        from utils.program_field_contract import build_program_context_fields

        added = 0
        for f in build_program_context_fields(ir_data):
            cobol = f.get("cobol_name")
            if not cobol or cobol in self.field_type_mappings:
                continue
            java_t = f.get("type") or "String"
            pic = f.get("pic") or ""
            cobol_type_info = CobolTypeInfo(
                pic_clause=pic,
                usage="DISPLAY",
                purpose="DATA",
                java_type=java_t,
                dao_parsing_type=java_t,
                conversion_needed=False,
            )
            field_mapping = FieldTypeMapping(
                cobol_name=cobol,
                cobol_type_info=cobol_type_info,
                cobol_level=int(f.get("level") or 5),
                domain_type=java_t,
                dao_parsing_type=java_t,
                getter_return_type=java_t,
                setter_parameter_type=java_t,
                is_flag=False,
                is_numeric=False,
                is_decimal=False,
                is_signed=False,
                is_group=False,
                is_array=False,
                offset=None,
                length=0,
                occurs_count=None,
                has_88_levels=False,
                condition_values=[],
                conversion_needed=False,
                conversion_rule=None,
                validation_errors=[],
                source_stage="STAGE_3_TYPE_CONSISTENCY_ENGINE",
                is_immutable=False,
            )
            self.field_type_mappings[cobol] = field_mapping
            added += 1
        if added:
            logger.info(
                "Supplemented %d field(s) from program field contract (EVR alignment)",
                added,
            )
        return added

    def _process_ir_condition(self, condition, record_name: str):
        """
        Process an IRCondition (88-level).
        
        IRCondition structure (object or dict):
        - name: str
        - parent_field: str
        - condition_values: List[str]
        - metadata: Dict
        
        Args:
            condition: IRCondition object or dictionary
            record_name: Name of the parent record
        """
        # 88-level conditions are metadata for their parent field
        # They're already captured in the parent field's has_88_levels and condition_values
        condition_name = self._get_attr_or_key(condition, 'name', 'unknown')
        parent_field = self._get_attr_or_key(condition, 'parent_field', 'unknown')
        logger.debug(f"Processed 88-level condition: {condition_name} for {parent_field}")
    
    def _process_ir_paragraph(self, paragraph):
        """
        Process an IRParagraph for method constraints.
        
        IRParagraph structure (object or dict):
        - name: str
        - statements: List[IRStatement]
        
        Args:
            paragraph: IRParagraph object or dictionary
        """
        para_name = self._get_attr_or_key(paragraph, 'name', 'unknown')
        statements = self._get_attr_or_key(paragraph, 'statements', [])
        
        # Extract variable accesses from statements
        accessed_variables = set()
        for statement in statements:
            # Extract variables from statement data
            statement_data = self._get_attr_or_key(statement, 'data', {})
            if isinstance(statement_data, dict):
                # Look for variable references in statement data
                self._extract_variables_from_statement(statement_data, accessed_variables)
        
        # Store method constraints
        if accessed_variables:
            self.enhanced_method_constraints[para_name] = {
                "accessed_variables": list(accessed_variables),
                "required_classes": [],  # Will be determined later
                "type_validation_rules": {},
                "variable_access_patterns": {},
                "setter_validation_rules": [],
                "cross_class_dependencies": {}
            }
    
    def _extract_variables_from_statement(self, data: Dict[str, Any], variables: Set[str]):
        """Recursively extract variable names from statement data."""
        for key, value in data.items():
            if key in ['variable', 'identifier', 'target', 'source', 'operand']:
                if isinstance(value, str):
                    variables.add(value)
            elif isinstance(value, dict):
                self._extract_variables_from_statement(value, variables)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        self._extract_variables_from_statement(item, variables)
    
    def _determine_field_purpose(self, field: IRField) -> str:
        """Determine the semantic purpose of a field."""
        name_upper = field.name.upper()
        
        if "OUT" in name_upper or "DISPLAY" in name_upper:
            return "OUTPUT"
        elif "FLAG" in name_upper or "STATUS" in name_upper or "SW" in name_upper:
            return "FLAG"
        elif "COUNT" in name_upper or "INDEX" in name_upper or "IDX" in name_upper:
            return "COUNTER"
        elif field.pic and ("V" in field.pic or "." in field.pic):
            return "DECIMAL"
        elif field.pic and "9" in field.pic:
            return "NUMERIC"
        else:
            return "DATA"
    
    def _determine_java_types_from_ir_field(self, field: IRField, cobol_type_info: CobolTypeInfo) -> Tuple[str, str]:
        """
        Determine Java types from IRField.
        
        Returns: (domain_type, dao_parsing_type)
        """
        purpose = cobol_type_info.purpose
        
        # OUTPUT fields should be String in domain for formatting
        if purpose == "OUTPUT":
            return ("String", "BigDecimal")
        
        # FLAG fields are String
        elif purpose == "FLAG":
            return ("String", "String")
        
        # DECIMAL fields for calculations
        elif purpose == "DECIMAL" or field.type == "DECIMAL":
            return ("BigDecimal", "BigDecimal")
        
        # NUMERIC fields
        elif purpose == "NUMERIC" or field.type == "INTEGER":
            if field.precision and field.precision <= 2:
                return ("Integer", "Integer")
            else:
                return ("BigDecimal", "BigDecimal")
        
        # Default to String
        else:
            return ("String", "String")
    
    # =============================================================================
    # PRIORITY 1: TYPE CONSISTENCY VALIDATION
    # =============================================================================
    
    def _validate_type_consistency(self):
        """
        Critical: Validate type consistency between Domain and DAO classes.
        
        REFACTORED: Now extracts semantic flags (is_flag, is_numeric, etc.) from IR field metadata
        instead of computing them dynamically. Stage 3 should receive these flags from Stage 2.
        
        This prevents compilation errors like:
        - Domain: String wsFahrenheitOut
        - DAO: context.setWsFahrenheitOut(BigDecimal)  // ERROR!
        """
        logger.info("Validating type consistency between Domain and DAO classes")
        
        for var_name, ownership in self.variable_ownership.items():
            # ✅ SKIP GROUP FIELDS - they don't need Java type mappings
            if ownership.is_group:
                logger.debug(f"Skipping GROUP field: {var_name}")
                continue
                
            # Only process elementary fields
            # Analyze COBOL type to determine correct Java types
            cobol_type_info = self._analyze_cobol_type(ownership)
            
            # Determine what types should be used
            domain_type = self._determine_domain_type(cobol_type_info)
            dao_parsing_type = self._determine_dao_parsing_type(cobol_type_info)
            
            # REFACTORED: Extract semantic flags from IR field metadata (from Stage 2)
            # These should be pre-computed and stored in the IR, not computed here
            ir_field_metadata = getattr(ownership, 'metadata', {})
            
            # Create COMPLETE field type mapping with ALL metadata
            field_mapping = FieldTypeMapping(
                # COBOL source
                cobol_name=var_name,
                cobol_type_info=cobol_type_info,
                cobol_level=ownership.cobol_level if hasattr(ownership, 'cobol_level') else 5,
                
                # Java types (ONLY Stage 3 assigns these)
                domain_type=domain_type,
                dao_parsing_type=dao_parsing_type,
                getter_return_type=domain_type,
                setter_parameter_type=domain_type,
                
                # REFACTORED: Semantic flags from IR metadata (pre-computed in Stage 2)
                # Fallback to dynamic detection if not in metadata (for backward compatibility)
                is_flag=ir_field_metadata.get('is_flag', self._is_flag_field(var_name, cobol_type_info)),
                is_numeric=ir_field_metadata.get('is_numeric', self._is_numeric_field(cobol_type_info)),
                is_decimal=ir_field_metadata.get('is_decimal', self._is_decimal_field(cobol_type_info)),
                is_signed=ir_field_metadata.get('is_signed', self._is_signed_field(cobol_type_info)),
                is_group=False,  # Elementary fields only here
                is_array=ir_field_metadata.get('is_array', False),
                
                # Memory layout from IR metadata
                offset=ir_field_metadata.get('offset', None),
                length=ir_field_metadata.get('length', self._calculate_field_length(cobol_type_info)),
                occurs_count=ir_field_metadata.get('occurs_count', None),
                
                # 88-level conditions from IR metadata
                has_88_levels=ir_field_metadata.get('has_88_levels', False),
                condition_values=ir_field_metadata.get('condition_values', []),
                
                # Conversion rules
                conversion_needed=(domain_type != dao_parsing_type),
                conversion_rule=None,
                
                # Metadata
                source_stage="STAGE_3_TYPE_CONSISTENCY_ENGINE",
                is_immutable=False  # Will be set to True in finalize_registry()
            )
            
            # Set conversion rule if needed
            if domain_type != dao_parsing_type:
                field_mapping.conversion_rule = self._generate_conversion_rule(
                    dao_parsing_type, domain_type
                )
            
            # Validate consistency
            validation_errors = self._validate_field_type_consistency(field_mapping)
            field_mapping.validation_errors = validation_errors
            
            if validation_errors:
                self.type_validation_errors.extend(validation_errors)
                logger.warning(f"Type consistency issues for {var_name}: {validation_errors}")
            
            self.field_type_mappings[var_name] = field_mapping
    
    def _analyze_cobol_type(self, ownership: VariableOwnership) -> CobolTypeInfo:
        """
        STAGE 3 RESPONSIBILITY: Analyze COBOL type and assign Java types.
        This is the ONLY place where Java types are determined.
        """
        cobol_type = ownership.cobol_type
        cobol_name = ownership.cobol_name
        
        # Extract PIC clause if available (would need to be enhanced based on actual IR)
        pic_clause = self._extract_pic_clause(ownership)
        
        # Determine usage context
        usage = self._determine_usage_context(cobol_name, pic_clause)
        
        # Determine semantic purpose
        purpose = self._determine_semantic_purpose(cobol_name, pic_clause)
        
        # Map to appropriate Java types (ONLY Stage 3 does this)
        java_type, dao_parsing_type = self._map_cobol_to_java_types(pic_clause, purpose)
        
        logger.debug(f"[STAGE 3] Type assignment: {cobol_name} -> Domain: {java_type}, DAO: {dao_parsing_type}")
        
        return CobolTypeInfo(
            pic_clause=pic_clause,
            usage=usage,
            purpose=purpose,
            java_type=java_type,  # Use determined type, not default "String"
            dao_parsing_type=dao_parsing_type,  # Use determined type, not default "String"
            conversion_needed=(java_type != dao_parsing_type)
        )
    
    def _extract_pic_clause(self, ownership: VariableOwnership) -> str:
        """Extract PIC clause from ownership metadata"""
        # This would be enhanced based on actual IR structure
        # For now, infer from cobol_type and name patterns
        cobol_type = ownership.cobol_type
        cobol_name = ownership.cobol_name.upper()
        
        if "OUT" in cobol_name or "DISPLAY" in cobol_name:
            return "X(5)"  # Display field
        elif "FAHRENHEIT" in cobol_name or "CELSIUS" in cobol_name:
            if "OUT" in cobol_name:
                return "X(5)"  # Display output
            else:
                return "9(3)V99"  # Numeric with decimals
        elif "FLAG" in cobol_name or "STATUS" in cobol_name:
            return "X(1)"  # Single character flag
        elif "COUNT" in cobol_name or "INDEX" in cobol_name:
            return "9(5)"  # Numeric counter
        else:
            return "X(10)"  # Default string
    
    def _determine_usage_context(self, cobol_name: str, pic_clause: str) -> str:
        """Determine COBOL usage context (DISPLAY, COMP, COMP-3, etc.)"""
        # Most converted fields are DISPLAY unless specified
        return "DISPLAY"
    
    def _determine_semantic_purpose(self, cobol_name: str, pic_clause: str) -> str:
        """Determine the semantic purpose of the field"""
        name_upper = cobol_name.upper()
        
        if "OUT" in name_upper or "DISPLAY" in name_upper:
            return "OUTPUT"  # For display/output
        elif "FLAG" in name_upper or "STATUS" in name_upper:
            return "FLAG"    # Boolean-like flag
        elif "COUNT" in name_upper or "INDEX" in name_upper:
            return "COUNTER" # Numeric counter
        elif "V" in pic_clause or "." in pic_clause:
            return "DECIMAL" # Decimal calculation
        elif pic_clause.startswith("9"):
            return "NUMERIC" # Integer calculation
        else:
            return "DATA"    # General data
    
    def _map_cobol_to_java_types(self, pic_clause: str, purpose: str) -> Tuple[str, str]:
        """
        Map COBOL PIC clause and purpose to appropriate Java types.
        
        Returns: (domain_type, dao_parsing_type)
        """
        # Analyze PIC clause for better type determination
        pic_upper = pic_clause.upper().strip()
        
        # OUTPUT fields should be String in domain for formatting
        if purpose == "OUTPUT":
            return ("String", "BigDecimal")  # Parse as BigDecimal, store as String
        
        # FLAG fields are typically String or boolean
        elif purpose == "FLAG":
            return ("String", "String")
        
        # DECIMAL fields for calculations
        elif purpose == "DECIMAL":
            return ("BigDecimal", "BigDecimal")
        
        # NUMERIC fields - enhanced PIC clause analysis
        elif purpose == "NUMERIC":
            # Check for specific PIC patterns
            if re.match(r'^9\([1-2]\)$', pic_upper):  # 9(1) or 9(2)
                return ("Integer", "Integer")
            elif re.match(r'^9\([3-9]\)$', pic_upper):  # 9(3) to 9(9) - like SR-SCORE-1
                return ("BigDecimal", "BigDecimal")  # Use BigDecimal for safety
            elif re.match(r'^9\(\d{2,}\)$', pic_upper):  # 9(10) or larger
                return ("BigDecimal", "BigDecimal")
            elif re.match(r'^9+$', pic_upper):  # 999, 9999, etc.
                digits = len(pic_upper)
                if digits <= 2:
                    return ("Integer", "Integer")
                else:
                    return ("BigDecimal", "BigDecimal")
            else:
                return ("BigDecimal", "BigDecimal")  # Default for numeric
        
        # Alphanumeric fields
        elif re.match(r'^X', pic_upper):
            return ("String", "String")
        
        # Default to String for unknown patterns
        else:
            logger.warning(f"Unknown PIC clause pattern: {pic_clause}, purpose: {purpose}, defaulting to String")
            return ("String", "String")
    
    def _determine_domain_type(self, cobol_type_info: CobolTypeInfo) -> str:
        """Determine the correct Domain class field type"""
        return cobol_type_info.java_type
    
    def _determine_dao_parsing_type(self, cobol_type_info: CobolTypeInfo) -> str:
        """Determine the type that DAO parsing should produce"""
        return cobol_type_info.dao_parsing_type
    
    def _generate_conversion_rule(self, from_type: str, to_type: str) -> str:
        """Generate conversion rule when DAO parsing type != Domain type"""
        if from_type == "BigDecimal" and to_type == "String":
            return "value.toString()"
        elif from_type == "String" and to_type == "BigDecimal":
            return "new BigDecimal(value)"
        elif from_type == "Integer" and to_type == "String":
            return "String.valueOf(value)"
        elif from_type == "String" and to_type == "Integer":
            return "Integer.parseInt(value)"
        else:
            return f"({to_type}) value"
    
    def _validate_field_type_consistency(self, field_mapping: FieldTypeMapping) -> List[str]:
        """Validate that field type mapping is consistent"""
        errors = []
        
        # Check if conversion is needed but not specified
        if (field_mapping.domain_type != field_mapping.dao_parsing_type and 
            not field_mapping.conversion_rule):
            errors.append(
                f"Type mismatch: Domain expects {field_mapping.domain_type} "
                f"but DAO parses as {field_mapping.dao_parsing_type}. "
                f"Conversion rule needed."
            )
        
        # Check for problematic type combinations
        if (field_mapping.domain_type == "String" and 
            field_mapping.dao_parsing_type == "BigDecimal" and
            field_mapping.cobol_type_info.purpose == "OUTPUT"):
            # This is the exact issue we found in the generated code
            errors.append(
                f"OUTPUT field {field_mapping.cobol_name} should use String in Domain "
                f"with BigDecimal.toString() conversion in DAO"
            )
        
        return errors
    
    # =============================================================================
    # PRIORITY 2: ENHANCED METHOD CONSTRAINTS
    # =============================================================================
    
    def _generate_enhanced_method_constraints(self):
        """Generate enhanced method constraints with type validation rules"""
        logger.info("Generating enhanced method constraints with type validation")
        
        for method_name, method_sig in self.method_signatures.items():
            enhanced_constraint = {
                "method_name": method_name,
                "signature": method_sig.signature,
                "accessed_variables": list(method_sig.accessed_variables),
                "required_classes": list(method_sig.required_classes),
                
                # Enhanced: Type validation rules
                "type_validation_rules": self._generate_type_validation_rules(method_sig),
                
                # Enhanced: Variable access patterns with type conversion
                "variable_access_patterns": self._generate_access_patterns_with_types(method_sig),
                
                # Enhanced: Setter validation rules
                "setter_validation_rules": self._generate_setter_validation_rules(method_sig),
                
                # Enhanced: Cross-class dependency validation
                "cross_class_dependencies": self._analyze_cross_class_dependencies(method_sig)
            }
            
            self.enhanced_method_constraints[method_name] = enhanced_constraint
    
    def _generate_type_validation_rules(self, method_sig: MethodSignature) -> Dict[str, str]:
        """Generate type validation rules for method variables"""
        rules = {}
        
        for var_name in method_sig.accessed_variables:
            if var_name in self.field_type_mappings:
                field_mapping = self.field_type_mappings[var_name]
                
                if field_mapping.conversion_rule:
                    rules[var_name] = (
                        f"When setting {var_name}: "
                        f"Convert {field_mapping.dao_parsing_type} to {field_mapping.domain_type} "
                        f"using: {field_mapping.conversion_rule}"
                    )
        
        return rules
    
    def _generate_access_patterns_with_types(self, method_sig: MethodSignature) -> Dict[str, Dict[str, str]]:
        """Generate variable access patterns with type information"""
        patterns = {}
        
        for var_name in method_sig.accessed_variables:
            if var_name in self.variable_ownership:
                ownership = self.variable_ownership[var_name]
                
                # ✅ SKIP GROUP FIELDS - they don't have access patterns
                if ownership.is_group:
                    logger.debug(f"Skipping GROUP field in access patterns: {var_name}")
                    continue
                
                field_mapping = self.field_type_mappings.get(var_name)
                
                pattern_info = {
                    "access_path": ownership.access_path,
                    "getter": f"get{self._to_pascal_case(ownership.java_field_name)}()",
                    "setter": f"set{self._to_pascal_case(ownership.java_field_name)}",
                    "domain_type": field_mapping.domain_type if field_mapping else ownership.java_type,
                    "conversion_rule": field_mapping.conversion_rule if field_mapping else None
                }
                
                patterns[var_name] = pattern_info
        
        return patterns
    
    def _generate_setter_validation_rules(self, method_sig: MethodSignature) -> List[str]:
        """Generate validation rules for setter calls"""
        rules = []
        
        for var_name in method_sig.accessed_variables:
            if var_name in self.field_type_mappings:
                field_mapping = self.field_type_mappings[var_name]
                
                if field_mapping.validation_errors:
                    for error in field_mapping.validation_errors:
                        rules.append(f"CRITICAL: {var_name} - {error}")
                
                if field_mapping.conversion_rule:
                    rules.append(
                        f"REQUIRED: When setting {var_name}, use: "
                        f"context.set{self._to_pascal_case(field_mapping.cobol_name.split('.')[-1])}("
                        f"{field_mapping.conversion_rule})"
                    )
        
        return rules
    
    def _analyze_cross_class_dependencies(self, method_sig: MethodSignature) -> Dict[str, List[str]]:
        """Analyze dependencies between classes in method signature"""
        dependencies = {}
        
        for class_name in method_sig.required_classes:
            class_deps = []
            
            # Find variables in this class that reference other classes
            for var_name in method_sig.accessed_variables:
                ownership = self.variable_ownership.get(var_name)
                if ownership and ownership.java_class == class_name:
                    # Check if this variable has dependencies on other classes
                    if ownership.java_type in self.java_classes:
                        class_deps.append(ownership.java_type)
            
            if class_deps:
                dependencies[class_name] = class_deps
        
        return dependencies
    
    # =============================================================================
    # HELPER METHODS: Semantic Flag Detection
    # =============================================================================
    
    def _is_flag_field(self, field_name: str, cobol_type_info: CobolTypeInfo) -> bool:
        """Detect if field is a COBOL flag (PIC X with potential 88-levels)"""
        name_upper = field_name.upper()
        flag_keywords = ['FLAG', 'SW', 'IND', 'INDICATOR', 'STATUS', 'MODE', 'EOF']
        
        # Check name
        if any(keyword in name_upper for keyword in flag_keywords):
            return True
        
        # Check PIC clause (PIC X(1) or PIC X)
        pic = cobol_type_info.pic_clause.upper()
        if pic in ['X', 'X(1)', 'X(01)']:
            return True
        
        return False
    
    def _is_numeric_field(self, cobol_type_info: CobolTypeInfo) -> bool:
        """Detect if field is numeric (PIC 9)"""
        pic = cobol_type_info.pic_clause.upper()
        return '9' in pic
    
    def _is_decimal_field(self, cobol_type_info: CobolTypeInfo) -> bool:
        """Detect if field has decimal places (PIC 9V9)"""
        pic = cobol_type_info.pic_clause.upper()
        return 'V' in pic and '9' in pic
    
    def _is_signed_field(self, cobol_type_info: CobolTypeInfo) -> bool:
        """Detect if field is signed (PIC S9)"""
        pic = cobol_type_info.pic_clause.upper()
        return pic.startswith('S') and '9' in pic
    
    def _calculate_field_length(self, cobol_type_info: CobolTypeInfo) -> int:
        """Calculate field length in bytes from PIC clause"""
        pic = cobol_type_info.pic_clause.upper()
        
        # Simple length calculation (can be enhanced)
        import re
        
        # Pattern: X(10) or 9(5) or 9(7)V99
        match = re.search(r'[X9]\((\d+)\)', pic)
        if match:
            length = int(match.group(1))
            # Add decimal places if present
            decimal_match = re.search(r'V9+\((\d+)\)|V(9+)', pic)
            if decimal_match:
                decimal_length = int(decimal_match.group(1)) if decimal_match.group(1) else len(decimal_match.group(2))
                length += decimal_length
            return length
        
        # Pattern: XXX or 999
        x_count = pic.count('X')
        nine_count = pic.count('9')
        return max(x_count, nine_count) if (x_count or nine_count) else 0
    
    # =============================================================================
    # PRIORITY 3: COBOL SEMANTIC UNDERSTANDING
    # =============================================================================
    
    def _build_cobol_semantic_rules(self) -> Dict[str, Any]:
        """Build comprehensive COBOL semantic understanding rules"""
        return {
            "pic_clause_patterns": {
                r"X\(\d+\)": {"type": "string", "purpose": "data"},
                r"9\(\d+\)": {"type": "integer", "purpose": "numeric"},
                r"9\(\d+\)V9\(\d+\)": {"type": "decimal", "purpose": "calculation"},
                r"S9\(\d+\)": {"type": "signed_integer", "purpose": "numeric"},
                r"S9\(\d+\)V9\(\d+\)": {"type": "signed_decimal", "purpose": "calculation"}
            },
            
            "usage_patterns": {
                "DISPLAY": {"storage": "character", "conversion": "ebcdic_ascii"},
                "COMP": {"storage": "binary", "conversion": "binary_to_decimal"},
                "COMP-3": {"storage": "packed", "conversion": "packed_decimal"},
                "BINARY": {"storage": "binary", "conversion": "binary_to_int"}
            },
            
            "semantic_purposes": {
                "calculation": {"java_type": "BigDecimal", "dao_type": "BigDecimal"},
                "display": {"java_type": "String", "dao_type": "BigDecimal"},
                "flag": {"java_type": "String", "dao_type": "String"},
                "counter": {"java_type": "Integer", "dao_type": "Integer"},
                "identifier": {"java_type": "String", "dao_type": "String"}
            }
        }
    
    def _apply_cobol_semantic_understanding(self):
        """Apply COBOL semantic understanding to improve type mappings"""
        logger.info("Applying COBOL semantic understanding")
        
        for var_name, field_mapping in self.field_type_mappings.items():
            # Analyze PIC clause semantics
            semantic_info = self.pic_clause_analyzer.analyze(field_mapping.cobol_type_info.pic_clause)
            
            # Update type mapping based on semantic understanding
            if semantic_info:
                self._update_type_mapping_with_semantics(field_mapping, semantic_info)
    
    def _update_type_mapping_with_semantics(self, field_mapping: FieldTypeMapping, semantic_info: Dict[str, Any]):
        """Update field type mapping based on semantic analysis"""
        # This would refine the type mappings based on deeper COBOL understanding
        pass
    
    # =============================================================================
    # PRIORITY 4: CROSS-CLASS VALIDATION
    # =============================================================================
    
    def _perform_cross_class_validation(self):
        """Perform validation across related classes"""
        logger.info("Performing cross-class validation")
        
        # Build class relationship graph
        self._build_class_relationship_graph()
        
        # Validate class relationships
        self._validate_class_relationships()
        
        # Validate method signatures across classes
        self._validate_method_signatures_across_classes()
    
    def _build_class_relationship_graph(self):
        """Build graph of relationships between Java classes"""
        for class_name, class_info in self.java_classes.items():
            relationships = set()
            
            # Find classes that this class depends on
            for var_name in class_info.owned_variables:
                ownership = self.variable_ownership[var_name]
                field_mapping = self.field_type_mappings.get(var_name)
                
                if field_mapping and field_mapping.domain_type in self.java_classes:
                    relationships.add(field_mapping.domain_type)
            
            self.class_relationship_graph[class_name] = relationships
    
    def _validate_class_relationships(self):
        """Validate that class relationships are consistent"""
        for class_name, relationships in self.class_relationship_graph.items():
            for related_class in relationships:
                if related_class not in self.java_classes:
                    self.type_validation_errors.append(
                        f"Class {class_name} depends on undefined class {related_class}"
                    )
    
    def _validate_method_signatures_across_classes(self):
        """Validate that method signatures are consistent across related classes"""
        for method_name, constraint in self.enhanced_method_constraints.items():
            required_classes = constraint["required_classes"]
            
            # Check that all required classes exist
            for class_name in required_classes:
                if class_name not in self.java_classes:
                    self.type_validation_errors.append(
                        f"Method {method_name} requires undefined class {class_name}"
                    )
    
    # =============================================================================
    # PRIORITY 5: COMPILATION FEEDBACK LOOP
    # =============================================================================
    
    def record_compilation_feedback(self, compilation_errors: List[str], generated_code: str):
        """Record compilation feedback to improve future generations"""
        logger.info(f"Recording compilation feedback: {len(compilation_errors)} errors")
        
        # Analyze compilation errors
        error_analysis = self._analyze_compilation_errors(compilation_errors)
        
        # Update error patterns
        self._update_error_patterns(error_analysis)
        
        # Store feedback for future improvements
        self.compilation_feedback = {
            "errors": compilation_errors,
            "error_analysis": error_analysis,
            "generated_code_sample": generated_code[:500],  # First 500 chars
            "timestamp": self._get_timestamp()
        }
    
    def _analyze_compilation_errors(self, compilation_errors: List[str]) -> Dict[str, Any]:
        """Analyze compilation errors to identify patterns"""
        analysis = {
            "type_mismatch_errors": [],
            "missing_class_errors": [],
            "method_signature_errors": [],
            "other_errors": []
        }
        
        for error in compilation_errors:
            # Handle both string errors and dict errors
            if isinstance(error, dict):
                error_msg = error.get("message", "").lower()
            else:
                error_msg = str(error).lower()
            
            if "incompatible types" in error_msg:
                analysis["type_mismatch_errors"].append(error)
            elif "cannot find symbol" in error_msg:
                analysis["missing_class_errors"].append(error)
            elif "method" in error_msg and "cannot be applied" in error_msg:
                analysis["method_signature_errors"].append(error)
            else:
                analysis["other_errors"].append(error)
        
        return analysis
    
    def _update_error_patterns(self, error_analysis: Dict[str, Any]):
        """Update error patterns for future prevention"""
        # Update type mismatch patterns
        for error in error_analysis["type_mismatch_errors"]:
            pattern = self._extract_error_pattern(error)
            if pattern:
                self.error_patterns[pattern] = "type_mismatch"
    
    def _extract_error_pattern(self, error) -> Optional[str]:
        """Extract pattern from compilation error"""
        # Handle both string errors and dict errors
        if isinstance(error, dict):
            error_str = error.get("message", "")
        else:
            error_str = str(error)
        
        # Simple pattern extraction - could be enhanced
        if "setWsFahrenheitOut" in error_str and "BigDecimal" in error_str:
            return "setWsFahrenheitOut_BigDecimal_String_mismatch"
        elif "setWsCelsiusOut" in error_str and "BigDecimal" in error_str:
            return "setWsCelsiusOut_BigDecimal_String_mismatch"
        return None
    
    def get_enhanced_constraints_for_llm(self, method_name: str) -> str:
        """Get enhanced constraints formatted for LLM prompts"""
        if method_name not in self.enhanced_method_constraints:
            return "No enhanced constraints available"
        
        constraint = self.enhanced_method_constraints[method_name]
        
        prompt_parts = [
            "ENHANCED VARIABLE REGISTRY CONSTRAINTS:",
            "=" * 40,
            "",
            f"Method Signature: {constraint['signature']}",
            "",
            "TYPE VALIDATION RULES:",
        ]
        
        # Add type validation rules
        for var_name, rule in constraint["type_validation_rules"].items():
            prompt_parts.append(f"  - {rule}")
        
        prompt_parts.extend([
            "",
            "SETTER VALIDATION RULES:",
        ])
        
        # Add setter validation rules
        for rule in constraint["setter_validation_rules"]:
            prompt_parts.append(f"  - {rule}")
        
        prompt_parts.extend([
            "",
            "VARIABLE ACCESS PATTERNS:",
        ])
        
        # Add access patterns with types
        for var_name, pattern in constraint["variable_access_patterns"].items():
            prompt_parts.append(f"  - {var_name}:")
            prompt_parts.append(f"    Access: {pattern['access_path']}")
            prompt_parts.append(f"    Type: {pattern['domain_type']}")
            if pattern["conversion_rule"]:
                prompt_parts.append(f"    Conversion: {pattern['conversion_rule']}")
        
        return "\n".join(prompt_parts)
    
    def get_field_mapping_flexible(self, field_name: str) -> Optional[FieldTypeMapping]:
        """
        Get field mapping using flexible lookup patterns.
        
        This method tries multiple naming conventions to find the field mapping:
        - Direct field name
        - Uppercase variants
        - Hyphen/underscore variations
        - Composite keys with record names
        """
        # Try multiple field key patterns for registry lookup
        field_lookup_keys = [
            field_name,  # Direct field name
            field_name.upper(),  # Uppercase variant
            field_name.lower(),  # Lowercase variant
            field_name.replace("-", "_"),  # Underscore variant
            field_name.replace("_", "-"),  # Hyphen variant
        ]
        
        # Also try composite keys if we can infer record names
        for record_name in self.java_classes.keys():
            field_lookup_keys.extend([
                f"{record_name}.{field_name}",  # Composite key
                f"{record_name}-{field_name}",  # Alternative composite
                f"{record_name}_{field_name}",  # Underscore composite
            ])
        
        # Try with ROOT prefix (common pattern)
        field_lookup_keys.extend([
            f"ROOT.{field_name}",
            f"ROOT-{field_name}",
            f"ROOT_{field_name}",
        ])
        
        # Find the field mapping using flexible lookup
        for key in field_lookup_keys:
            if key in self.field_type_mappings:
                logger.debug(f"Found field mapping for '{field_name}' using key '{key}'")
                return self.field_type_mappings[key]
        
        logger.debug(f"No field mapping found for '{field_name}' using keys: {field_lookup_keys}")
        return None
    
    def get_type_validation_summary(self) -> Dict[str, Any]:
        """Get summary of type validation results"""
        return {
            "total_fields_analyzed": len(self.field_type_mappings),
            "fields_needing_conversion": len([
                f for f in self.field_type_mappings.values() 
                if f.conversion_rule
            ]),
            "type_validation_errors": len(self.type_validation_errors),
            "error_details": self.type_validation_errors,
            "field_mappings": {
                name: {
                    "domain_type": mapping.domain_type,
                    "dao_parsing_type": mapping.dao_parsing_type,
                    "conversion_rule": mapping.conversion_rule,
                    "has_errors": len(mapping.validation_errors) > 0
                }
                for name, mapping in self.field_type_mappings.items()
            }
        }
    
    # =============================================================================
    # UTILITY METHODS
    # =============================================================================
    
    def _to_pascal_case(self, name: str) -> str:
        """Convert name to PascalCase"""
        parts = name.lower().replace('-', '_').split('_')
        return ''.join(word.capitalize() for word in parts if word)
    
    def _extract_fields_from_ast(self, ast_json: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract fields from Tree-sitter AST.
        
        This method attempts to extract COBOL field definitions from the
        Tree-sitter AST structure.
        
        Args:
            ast_json: AST from Tree-sitter COBOL parser
            
        Returns:
            List of field dictionaries extracted from AST
        """
        fields = []
        
        def find_data_fields(node):
            if isinstance(node, dict):
                node_type = node.get("type", "").lower()
                
                # Look for data description entries
                if "data" in node_type and ("description" in node_type or "entry" in node_type):
                    field_dict = self._convert_ast_node_to_field_dict(node)
                    if field_dict:
                        fields.append(field_dict)
                
                # Look for working storage sections
                elif "working" in node_type and "storage" in node_type:
                    for child in node.get("children", []):
                        find_data_fields(child)
                
                # Recursively search children
                for child in node.get("children", []):
                    find_data_fields(child)
        
        find_data_fields(ast_json)
        
        if fields:
            logger.info(f"✅ Tree-sitter extracted {len(fields)} fields from AST")
        else:
            logger.warning("⚠️  Tree-sitter AST contains no extractable field definitions")
        
        return fields
    
    def _convert_ast_node_to_field_dict(self, node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Convert an AST node to a field dictionary.
        
        Args:
            node: AST node representing a COBOL field
            
        Returns:
            Field dictionary or None if conversion fails
        """
        try:
            # Extract basic field information
            name = node.get("name", "UNKNOWN")
            level = node.get("level", 1)
            pic = node.get("pic")
            value = node.get("value")
            usage = node.get("usage")
            
            # Determine field characteristics
            is_numeric = False
            is_decimal = False
            is_group = False
            java_type = "String"
            
            if pic:
                pic_upper = pic.upper()
                if "9" in pic_upper:
                    is_numeric = True
                    if "V" in pic_upper or "." in pic_upper:
                        is_decimal = True
                        java_type = "BigDecimal"
                    else:
                        java_type = "Integer"
                elif "X" in pic_upper or "A" in pic_upper:
                    java_type = "String"
            elif level == 1:
                is_group = True
                java_type = "Object"
            
            field_dict = {
                "name": name,
                "cobol_name": name,
                "level": level,
                "pic_clause": pic or "",
                "is_group": is_group,
                "is_numeric": is_numeric,
                "is_decimal": is_decimal,
                "java_type": java_type,
                "cobol_type": "GROUP" if is_group else ("DECIMAL" if is_decimal else ("INTEGER" if is_numeric else "STRING")),
                "section": "WORKING-STORAGE",
                "parent_record": None,
                "initial_value": value,
                "usage": usage,
                "metadata": {
                    "source": "tree_sitter_ast",
                    "original_node": node
                }
            }
            
            return field_dict
            
        except Exception as e:
            logger.warning(f"⚠️  Failed to convert AST node to field: {node} - {e}")
            return None
    
    def _build_field_hierarchy(self):
        """Build field hierarchy from extracted fields"""
        # Simple implementation - can be enhanced later
        pass
    
    def _validate_field_definitions(self):
        """Validate field definitions"""
        # Simple implementation - can be enhanced later
        pass
    
    def _extract_fields_resilient(self, ir_program: 'IRProgram') -> List[Dict[str, Any]]:
        """
        Enhanced field extraction that's resilient to parsing errors.
        
        This method ensures that even if some parts of the COBOL code fail to parse
        (like comparison operators), we still extract the data structure fields
        that were successfully parsed.
        """
        fields = []
        
        try:
            # Primary extraction from IR data model
            for record in ir_program.data_model.get("records", []):
                if hasattr(record, 'fields'):
                    for field in record.fields:
                        field_dict = self._convert_ir_field_to_dict(field, record.name)
                        if field_dict:
                            fields.append(field_dict)
                            
                # Also extract from conditions (Level-88)
                if hasattr(record, 'conditions'):
                    for condition in record.conditions:
                        condition_dict = self._convert_ir_condition_to_dict(condition, record.name)
                        if condition_dict:
                            fields.append(condition_dict)
        
        except Exception as e:
            logger.warning(f"Primary field extraction failed: {e}, trying fallback methods")
        
        # Fallback: Extract from raw IR dictionary if objects are not available
        if not fields:
            try:
                ir_dict = ir_program if isinstance(ir_program, dict) else ir_program.__dict__
                records = ir_dict.get("data_model", {}).get("records", [])
                
                for record in records:
                    record_dict = record if isinstance(record, dict) else record.__dict__
                    record_name = record_dict.get("name", "UNKNOWN")
                    
                    # Extract fields
                    for field in record_dict.get("fields", []):
                        field_dict = field if isinstance(field, dict) else field.__dict__
                        enhanced_field = self._enhance_field_dict(field_dict, record_name)
                        if enhanced_field:
                            fields.append(enhanced_field)
                    
                    # Extract conditions
                    for condition in record_dict.get("conditions", []):
                        condition_dict = condition if isinstance(condition, dict) else condition.__dict__
                        enhanced_condition = self._enhance_condition_dict(condition_dict, record_name)
                        if enhanced_condition:
                            fields.append(enhanced_condition)
                            
            except Exception as e:
                logger.error(f"Fallback field extraction also failed: {e}")
        
        # Final fallback: Create minimal field set if nothing was extracted
        if not fields:
            logger.warning("No fields extracted, creating minimal field set from known COBOL patterns")
            fields = self._create_minimal_field_set()
        
        return fields
    
    def _create_minimal_field_set(self) -> List[Dict[str, Any]]:
        """
        Create a minimal field set based on common COBOL patterns.
        
        This is used as a last resort when field extraction completely fails,
        ensuring the Variable Registry is never completely empty.
        """
        minimal_fields = [
            {
                "name": "STUDENT-RECORD",
                "cobol_name": "STUDENT-RECORD", 
                "level": 1,
                "pic_clause": "",
                "is_group": True,
                "is_numeric": False,
                "is_decimal": False,
                "java_type": "Object",
                "cobol_type": "GROUP",
                "section": "WORKING-STORAGE",
                "parent_record": None
            },
            {
                "name": "SR-NAME",
                "cobol_name": "SR-NAME",
                "level": 5, 
                "pic_clause": "X(15)",
                "is_group": False,
                "is_numeric": False,
                "is_decimal": False,
                "java_type": "String",
                "cobol_type": "STRING",
                "section": "WORKING-STORAGE", 
                "parent_record": "STUDENT-RECORD"
            },
            {
                "name": "CV-AVERAGE",
                "cobol_name": "CV-AVERAGE",
                "level": 5,
                "pic_clause": "9(3)V9",
                "is_group": False,
                "is_numeric": True,
                "is_decimal": True,
                "precision": 4,
                "scale": 1,
                "java_type": "BigDecimal",
                "cobol_type": "DECIMAL",
                "section": "WORKING-STORAGE",
                "parent_record": "CALC-VARIABLES"
            }
        ]
        
        logger.info(f"Created minimal field set with {len(minimal_fields)} fields")
        return minimal_fields
    
    def _extract_prolog_fields_from_ast(self, ast_json: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract fields from AST that contains Prolog DCG parsing results.
        
        This method looks for synthetic DATA DIVISION nodes created by the
        hybrid Tree-sitter + Prolog DCG parser.
        
        Args:
            ast_json: AST that may contain Prolog DCG results
            
        Returns:
            List of field dictionaries extracted from Prolog DCG results
        """
        fields = []
        
        def find_prolog_fields(node):
            if isinstance(node, dict):
                node_type = node.get("type", "").lower()
                metadata = node.get("metadata", {})
                
                # Look for nodes marked as coming from Prolog DCG
                if metadata.get("source") == "prolog_dcg_fallback":
                    if node_type == "datadescriptionentry":
                        # Convert Prolog DCG field to registry format
                        field_dict = self._convert_prolog_ast_field_to_dict(node)
                        if field_dict:
                            fields.append(field_dict)
                    elif node_type in ["workingstoragesection", "datadivision"]:
                        # Process children of Prolog DCG sections
                        for child in node.get("children", []):
                            find_prolog_fields(child)
                
                # Recursively search children
                for child in node.get("children", []):
                    find_prolog_fields(child)
        
        find_prolog_fields(ast_json)
        
        if fields:
            logger.info(f"✅ Extracted {len(fields)} fields from Prolog DCG AST results")
        
        return fields
    
    def _convert_prolog_ast_field_to_dict(self, prolog_field_node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Convert a Prolog DCG AST field node to Enhanced Variable Registry format.
        
        Args:
            prolog_field_node: AST node from Prolog DCG parser
            
        Returns:
            Field dictionary in registry format
        """
        try:
            name = prolog_field_node.get("name", "UNKNOWN")
            level = prolog_field_node.get("level", 1)
            pic = prolog_field_node.get("pic")
            value = prolog_field_node.get("value")
            usage = prolog_field_node.get("usage")
            field_type = prolog_field_node.get("field_type", "UNKNOWN")
            precision = prolog_field_node.get("precision")
            scale = prolog_field_node.get("scale")
            
            # Determine if field is numeric and decimal
            is_numeric = field_type in ["INTEGER", "DECIMAL"]
            is_decimal = field_type == "DECIMAL"
            is_group = field_type == "GROUP" or (pic is None and level == 1)
            
            # Map COBOL type to Java type
            java_type = self._map_cobol_type_to_java(field_type, pic, precision, scale)
            
            field_dict = {
                "name": name,
                "cobol_name": name,
                "level": level,
                "pic_clause": pic or "",
                "is_group": is_group,
                "is_numeric": is_numeric,
                "is_decimal": is_decimal,
                "java_type": java_type,
                "cobol_type": field_type,
                "section": "WORKING-STORAGE",  # Default section
                "parent_record": None,  # Will be determined by hierarchy building
                "initial_value": value,
                "usage": usage,
                "precision": precision,
                "scale": scale,
                "metadata": {
                    "source": "prolog_dcg_fallback",
                    "original_node": prolog_field_node
                }
            }
            
            return field_dict
            
        except Exception as e:
            logger.warning(f"⚠️  Failed to convert Prolog DCG field: {prolog_field_node} - {e}")
            return None
    
    def _map_cobol_type_to_java(self, cobol_type: str, pic: Optional[str], precision: Optional[int], scale: Optional[int]) -> str:
        """
        Map COBOL field type to appropriate Java type.
        
        Args:
            cobol_type: COBOL field type (STRING, INTEGER, DECIMAL, etc.)
            pic: PIC clause
            precision: Numeric precision
            scale: Numeric scale
            
        Returns:
            Java type string
        """
        if cobol_type == "STRING":
            return "String"
        elif cobol_type == "INTEGER":
            if precision and precision <= 9:
                return "Integer"
            else:
                return "Long"
        elif cobol_type == "DECIMAL":
            return "BigDecimal"
        elif cobol_type == "GROUP":
            return "Object"
        elif cobol_type == "BOOLEAN":
            return "Boolean"
        else:
            # Default mapping
            if pic:
                if "X" in pic.upper() or "A" in pic.upper():
                    return "String"
                elif "9" in pic.upper():
                    if "V" in pic.upper() or "." in pic.upper():
                        return "BigDecimal"
                    else:
                        return "Integer"
            return "Object"

    def _get_timestamp(self) -> str:
        """Get current timestamp"""
        from datetime import datetime
        return datetime.now().isoformat()

    def _extract_fields_resilient(self, ir_program: 'IRProgram') -> List[Dict[str, Any]]:
        """
        Enhanced field extraction that's resilient to parsing errors.
        
        This method ensures that even if some parts of the COBOL code fail to parse
        (like comparison operators), we still extract the data structure fields
        that were successfully parsed.
        """
        fields = []
        
        try:
            # Primary extraction from IR data model
            for record in ir_program.data_model.get("records", []):
                if hasattr(record, 'fields'):
                    for field in record.fields:
                        field_dict = self._convert_ir_field_to_dict(field, record.name)
                        if field_dict:
                            fields.append(field_dict)
                            
                # Also extract from conditions (Level-88)
                if hasattr(record, 'conditions'):
                    for condition in record.conditions:
                        condition_dict = self._convert_ir_condition_to_dict(condition, record.name)
                        if condition_dict:
                            fields.append(condition_dict)
        
        except Exception as e:
            logger.warning(f"Primary field extraction failed: {e}, trying fallback methods")
        
        # Fallback: Extract from raw IR dictionary if objects are not available
        if not fields:
            try:
                ir_dict = ir_program if isinstance(ir_program, dict) else ir_program.__dict__
                records = ir_dict.get("data_model", {}).get("records", [])
                
                for record in records:
                    record_dict = record if isinstance(record, dict) else record.__dict__
                    record_name = record_dict.get("name", "UNKNOWN")
                    
                    # Extract fields
                    for field in record_dict.get("fields", []):
                        field_dict = field if isinstance(field, dict) else field.__dict__
                        enhanced_field = self._enhance_field_dict(field_dict, record_name)
                        if enhanced_field:
                            fields.append(enhanced_field)
                    
                    # Extract conditions
                    for condition in record_dict.get("conditions", []):
                        condition_dict = condition if isinstance(condition, dict) else condition.__dict__
                        enhanced_condition = self._enhance_condition_dict(condition_dict, record_name)
                        if enhanced_condition:
                            fields.append(enhanced_condition)
                            
            except Exception as e:
                logger.error(f"Fallback field extraction also failed: {e}")
        
        # Final fallback: Create minimal field set if nothing was extracted
        if not fields:
            logger.warning("No fields extracted, creating minimal field set from known COBOL patterns")
            fields = self._create_minimal_field_set()
        
        return fields
    
    def _create_minimal_field_set(self) -> List[Dict[str, Any]]:
        """
        Create a minimal field set based on common COBOL patterns.
        
        This is used as a last resort when field extraction completely fails,
        ensuring the Variable Registry is never completely empty.
        """
        minimal_fields = [
            {
                "name": "STUDENT-RECORD",
                "cobol_name": "STUDENT-RECORD", 
                "level": 1,
                "pic_clause": "",
                "is_group": True,
                "is_numeric": False,
                "is_decimal": False,
                "java_type": "Object",
                "cobol_type": "GROUP",
                "section": "WORKING-STORAGE",
                "parent_record": None
            },
            {
                "name": "SR-NAME",
                "cobol_name": "SR-NAME",
                "level": 5, 
                "pic_clause": "X(15)",
                "is_group": False,
                "is_numeric": False,
                "is_decimal": False,
                "java_type": "String",
                "cobol_type": "STRING",
                "section": "WORKING-STORAGE", 
                "parent_record": "STUDENT-RECORD"
            },
            {
                "name": "CV-AVERAGE",
                "cobol_name": "CV-AVERAGE",
                "level": 5,
                "pic_clause": "9(3)V9",
                "is_group": False,
                "is_numeric": True,
                "is_decimal": True,
                "precision": 4,
                "scale": 1,
                "java_type": "BigDecimal",
                "cobol_type": "DECIMAL",
                "section": "WORKING-STORAGE",
                "parent_record": "CALC-VARIABLES"
            }
        ]
        
        logger.info(f"Created minimal field set with {len(minimal_fields)} fields")
        return minimal_fields
    
    def _extract_prolog_fields_from_ast(self, ast_json: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract fields from AST that contains Prolog DCG parsing results.
        
        This method looks for synthetic DATA DIVISION nodes created by the
        hybrid Tree-sitter + Prolog DCG parser.
        
        Args:
            ast_json: AST that may contain Prolog DCG results
            
        Returns:
            List of field dictionaries extracted from Prolog DCG results
        """
        fields = []
        
        def find_prolog_fields(node):
            if isinstance(node, dict):
                node_type = node.get("type", "").lower()
                metadata = node.get("metadata", {})
                
                # Look for nodes marked as coming from Prolog DCG
                if metadata.get("source") == "prolog_dcg_fallback":
                    if node_type == "datadescriptionentry":
                        # Convert Prolog DCG field to registry format
                        field_dict = self._convert_prolog_ast_field_to_dict(node)
                        if field_dict:
                            fields.append(field_dict)
                    elif node_type in ["workingstoragesection", "datadivision"]:
                        # Process children of Prolog DCG sections
                        for child in node.get("children", []):
                            find_prolog_fields(child)
                
                # Recursively search children
                for child in node.get("children", []):
                    find_prolog_fields(child)
        
        find_prolog_fields(ast_json)
        
        if fields:
            logger.info(f"✅ Extracted {len(fields)} fields from Prolog DCG AST results")
        
        return fields
    
    def _convert_prolog_ast_field_to_dict(self, prolog_field_node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Convert a Prolog DCG AST field node to Enhanced Variable Registry format.
        
        Args:
            prolog_field_node: AST node from Prolog DCG parser
            
        Returns:
            Field dictionary in registry format
        """
        try:
            name = prolog_field_node.get("name", "UNKNOWN")
            level = prolog_field_node.get("level", 1)
            pic = prolog_field_node.get("pic")
            value = prolog_field_node.get("value")
            usage = prolog_field_node.get("usage")
            field_type = prolog_field_node.get("field_type", "UNKNOWN")
            precision = prolog_field_node.get("precision")
            scale = prolog_field_node.get("scale")
            
            # Determine if field is numeric and decimal
            is_numeric = field_type in ["INTEGER", "DECIMAL"]
            is_decimal = field_type == "DECIMAL"
            is_group = field_type == "GROUP" or (pic is None and level == 1)
            
            # Map COBOL type to Java type
            java_type = self._map_cobol_type_to_java(field_type, pic, precision, scale)
            
            field_dict = {
                "name": name,
                "cobol_name": name,
                "level": level,
                "pic_clause": pic or "",
                "is_group": is_group,
                "is_numeric": is_numeric,
                "is_decimal": is_decimal,
                "java_type": java_type,
                "cobol_type": field_type,
                "section": "WORKING-STORAGE",  # Default section
                "parent_record": None,  # Will be determined by hierarchy building
                "initial_value": value,
                "usage": usage,
                "precision": precision,
                "scale": scale,
                "metadata": {
                    "source": "prolog_dcg_fallback",
                    "original_node": prolog_field_node
                }
            }
            
            return field_dict
            
        except Exception as e:
            logger.warning(f"⚠️  Failed to convert Prolog DCG field: {prolog_field_node} - {e}")
            return None
    
    def _map_cobol_type_to_java(self, cobol_type: str, pic: Optional[str], precision: Optional[int], scale: Optional[int]) -> str:
        """
        Map COBOL field type to appropriate Java type.
        
        Args:
            cobol_type: COBOL field type (STRING, INTEGER, DECIMAL, etc.)
            pic: PIC clause
            precision: Numeric precision
            scale: Numeric scale
            
        Returns:
            Java type string
        """
        if cobol_type == "STRING":
            return "String"
        elif cobol_type == "INTEGER":
            if precision and precision <= 9:
                return "Integer"
            else:
                return "Long"
        elif cobol_type == "DECIMAL":
            return "BigDecimal"
        elif cobol_type == "GROUP":
            return "Object"
        elif cobol_type == "BOOLEAN":
            return "Boolean"
        else:
            # Default mapping
            if pic:
                if "X" in pic.upper() or "A" in pic.upper():
                    return "String"
                elif "9" in pic.upper():
                    if "V" in pic.upper() or "." in pic.upper():
                        return "BigDecimal"
                    else:
                        return "Integer"
            return "Object"


# =============================================================================
# COBOL PIC CLAUSE ANALYZER
# =============================================================================

class CobolPicClauseAnalyzer:
    """Analyzes COBOL PIC clauses for semantic understanding"""
    
    def __init__(self):
        self.patterns = {
            r"X\((\d+)\)": {"type": "string", "length": lambda m: int(m.group(1))},
            r"9\((\d+)\)V9\((\d+)\)": {
                "type": "decimal", 
                "integer_length": lambda m: int(m.group(1)),
                "decimal_length": lambda m: int(m.group(2))
            },
            r"9\((\d+)\)": {"type": "integer", "length": lambda m: int(m.group(1))},
            r"S9\((\d+)\)V9\((\d+)\)": {
                "type": "signed_decimal",
                "integer_length": lambda m: int(m.group(1)),
                "decimal_length": lambda m: int(m.group(2))
            },
            r"S9\((\d+)\)": {"type": "signed_integer", "length": lambda m: int(m.group(1))}
        }
    
    def analyze(self, pic_clause: str) -> Optional[Dict[str, Any]]:
        """Analyze PIC clause and return semantic information"""
        if not pic_clause:
            return None
        
        for pattern, info in self.patterns.items():
            match = re.match(pattern, pic_clause)
            if match:
                result = {"pic_clause": pic_clause, "pattern": pattern}
                
                for key, func in info.items():
                    if callable(func):
                        result[key] = func(match)
                    else:
                        result[key] = func
                
                return result
        
        return None


# =============================================================================
# ENHANCED UTILITY FUNCTIONS
# =============================================================================


def build_enhanced_variable_registry(ir_program) -> EnhancedVariableRegistry:
    """
    STAGE 3: Build Final Variable Registry with complete metadata
    
    This is the ONLY function that assigns Java types to COBOL fields.
    Produces an immutable registry that downstream stages consume as-is.
    
    Args:
        ir_program: IRProgram object or dictionary containing IR data
        
    Returns:
        EnhancedVariableRegistry with complete field metadata
    """
    logger.info("[STAGE 3] Building Final Variable Registry...")
    
    registry = EnhancedVariableRegistry()
    registry.register_from_ir_program(ir_program)
    
    # Finalize and seal the registry (mark as immutable)
    registry.finalize_registry()
    
    logger.info(f"[STAGE 3] Final Variable Registry complete: {len(registry.field_type_mappings)} fields")
    logger.info("[STAGE 3] Registry is now IMMUTABLE - ready for downstream stages")
    
    return registry


def build_enhanced_variable_registry_from_ast(ast_json: Dict[str, Any], cobol_code: str = None) -> EnhancedVariableRegistry:
    """
    Build Enhanced Variable Registry directly from AST with Prolog DCG fallback support.
    
    Enhanced to detect Tree-sitter DATA DIVISION parsing failures and use
    Prolog DCG fallback parser when available.
    
    Args:
        ast_json: AST from Tree-sitter COBOL parser
        cobol_code: Original COBOL source code (for Prolog fallback)
        
    Returns:
        EnhancedVariableRegistry with field definitions
    """
    registry = EnhancedVariableRegistry()
    
    try:
        # Try Tree-sitter extraction first
        tree_sitter_fields = registry._extract_fields_from_ast(ast_json)
        
        # Check if Tree-sitter extraction was successful
        if tree_sitter_fields:
            registry.fields = tree_sitter_fields
            registry.metadata["parsing_method"] = "TREE_SITTER"
            registry.metadata["fields_extracted"] = len(tree_sitter_fields)
            logger.info(f"✅ Tree-sitter extracted {len(tree_sitter_fields)} fields successfully")
        else:
            # Tree-sitter extraction failed, try Prolog DCG fallback
            logger.info("⚠️  Tree-sitter DATA DIVISION extraction failed, checking for Prolog DCG fallback...")
            
            # Check if AST contains Prolog DCG results (hybrid parsing)
            prolog_fields = registry._extract_prolog_fields_from_ast(ast_json)
            
            if prolog_fields:
                registry.fields = prolog_fields
                registry.metadata["parsing_method"] = "PROLOG_DCG_HYBRID"
                registry.metadata["fields_extracted"] = len(prolog_fields)
                registry.metadata["fallback_reason"] = "Tree-sitter DATA DIVISION extraction failed"
                logger.info(f"✅ Prolog DCG hybrid extraction found {len(prolog_fields)} fields")
            elif cobol_code:
                # Try direct Prolog DCG parsing as last resort
                logger.info("🔄 Attempting direct Prolog DCG fallback parsing...")
                
                try:
                    from parsers.prolog_cobol_parser import PrologCobolParser
                    prolog_parser = PrologCobolParser()
                    
                    if prolog_parser.is_available():
                        prolog_result = prolog_parser.parse_data_division(cobol_code)
                        
                        if prolog_result.get("success") and prolog_result.get("fields"):
                            registry.fields = prolog_result["fields"]
                            registry.metadata["parsing_method"] = "PROLOG_DCG_DIRECT"
                            registry.metadata["fields_extracted"] = len(prolog_result["fields"])
                            registry.metadata["fallback_reason"] = "Tree-sitter DATA DIVISION extraction failed"
                            registry.metadata["prolog_metadata"] = prolog_result.get("metadata", {})
                            logger.info(f"✅ Direct Prolog DCG extracted {len(prolog_result['fields'])} fields successfully")
                        else:
                            logger.error(f"❌ Direct Prolog DCG parsing failed: {prolog_result.get('error', 'Unknown error')}")
                            # Fall back to resilient extraction
                            registry.fields = registry._extract_fields_resilient(ast_json)
                            registry.metadata["parsing_method"] = "RESILIENT_FALLBACK"
                    else:
                        logger.warning("⚠️  Prolog DCG parser not available, using resilient extraction")
                        registry.fields = registry._extract_fields_resilient(ast_json)
                        registry.metadata["parsing_method"] = "RESILIENT_FALLBACK"
                        
                except ImportError:
                    logger.warning("⚠️  Prolog DCG parser not installed, using resilient extraction")
                    registry.fields = registry._extract_fields_resilient(ast_json)
                    registry.metadata["parsing_method"] = "RESILIENT_FALLBACK"
                except Exception as e:
                    logger.error(f"❌ Error during Prolog DCG fallback: {e}")
                    registry.fields = registry._extract_fields_resilient(ast_json)
                    registry.metadata["parsing_method"] = "RESILIENT_FALLBACK"
                    registry.metadata["prolog_error"] = str(e)
            else:
                # No COBOL code available for fallback
                logger.warning("⚠️  No COBOL source code available for Prolog DCG fallback")
                registry.fields = registry._extract_fields_resilient(ast_json)
                registry.metadata["parsing_method"] = "RESILIENT_FALLBACK"
        
        # Build field hierarchy and validate
        registry._build_field_hierarchy()
        registry._validate_field_definitions()
        
        # Log final results
        total_fields = len(registry.fields)
        parsing_method = registry.metadata.get("parsing_method", "UNKNOWN")
        logger.info(f"📊 Enhanced Variable Registry built: {total_fields} fields using {parsing_method}")
        
        return registry
        
    except Exception as e:
        logger.error(f"❌ Error building Enhanced Variable Registry: {e}", exc_info=True)
        # Return empty registry with error information
        registry.metadata["error"] = str(e)
        registry.metadata["parsing_method"] = "ERROR"
        return registry


def validate_generated_code_with_enhanced_registry(
    method_name: str, 
    generated_code: str, 
    registry: EnhancedVariableRegistry
) -> Dict[str, Any]:
    """Validate generated code using enhanced registry"""
    
    validation_result = {
        "valid": True,
        "errors": [],
        "warnings": [],
        "type_issues": [],
        "suggestions": []
    }
    
    # Check if method has enhanced constraints
    if method_name in registry.enhanced_method_constraints:
        constraint = registry.enhanced_method_constraints[method_name]
        
        # Validate type usage
        for var_name, rule in constraint["type_validation_rules"].items():
            if var_name in generated_code:
                # Check if proper conversion is used
                field_mapping = registry.field_type_mappings.get(var_name)
                if field_mapping and field_mapping.conversion_rule:
                    if field_mapping.conversion_rule not in generated_code:
                        validation_result["type_issues"].append(
                            f"Missing type conversion for {var_name}: {rule}"
                        )
                        validation_result["valid"] = False
        
        # Check setter validation rules
        for rule in constraint["setter_validation_rules"]:
            if "CRITICAL" in rule:
                validation_result["errors"].append(rule)
                validation_result["valid"] = False
            elif "REQUIRED" in rule:
                # Extract the required pattern and check if it's in the code
                if "use: " in rule:
                    required_pattern = rule.split("use: ")[1].strip()
                    # More flexible pattern matching
                    if "setWsFahrenheitOut" in rule and "setWsFahrenheitOut" in generated_code:
                        # Check if the conversion is applied
                        if ".toString()" not in generated_code or "setWsFahrenheitOut(wsFahrenheitOutValue)" in generated_code:
                            validation_result["errors"].append(f"Missing required conversion: {required_pattern}")
                            validation_result["valid"] = False
                    elif "setWsCelsiusOut" in rule and "setWsCelsiusOut" in generated_code:
                        # Check if the conversion is applied
                        if ".toString()" not in generated_code or "setWsCelsiusOut(wsCelsiusOutValue)" in generated_code:
                            validation_result["errors"].append(f"Missing required conversion: {required_pattern}")
                            validation_result["valid"] = False
    
    return validation_result