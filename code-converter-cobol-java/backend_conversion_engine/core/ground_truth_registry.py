"""
Ground Truth Registry - Single Source of Truth for Valid Code Elements

This registry pre-computes and freezes all valid:
- Getter/setter methods from ProgramContext
- Entity classes and their fields
- Repository interfaces and methods
- Paragraph names and their operations

The registry is IMMUTABLE after construction and serves as a contract
that all generators must respect. Any generated code referencing
non-existent elements will be flagged BEFORE compilation.

Architecture Improvement #1 from IMPROVEMENT_RECOMMENDATIONS.md
"""

import difflib
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Set, Any, Optional, FrozenSet, Tuple
from utils.naming_utils import NamingUtils
from utils.type_mapper import TypeMapper

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Module-level similarity helper — canonical entry point (R6.1, R6.2)
# ---------------------------------------------------------------------------

def find_similar_identifiers(
    name: str,
    candidates: List[str],
    max_results: int = 5,
    min_similarity: float = 0.5,
    length_proportional: bool = True,
) -> List[str]:
    """Find identifiers in *candidates* that are similar to *name*.

    This is the canonical similarity function for the codebase.  The instance
    method ``GroundTruthRegistry._find_similar_methods`` delegates here for
    backward compatibility.

    Args:
        name: The unresolved identifier to match against.
        candidates: Pool of valid identifiers.
        max_results: Upper bound on returned candidates (R6.2).
        min_similarity: Floor for ``SequenceMatcher.ratio()`` (R6.2).
        length_proportional: When *True*, exclude candidates whose length
            differs from *name* by more than 3× (i.e. ``max(len_a, len_b) >
            3 * min(len_a, len_b)``).  This prevents spurious matches such
            as ``"str"`` → ``"set"`` where the short length inflates the
            similarity ratio.

    Returns:
        Up to *max_results* candidates sorted by descending similarity.
    """
    if not name or not candidates:
        return []

    name_lower = name.lower()
    name_len = len(name)

    scored: List[tuple] = []
    for candidate in candidates:
        cand_len = len(candidate)

        # Length-proportional filter: reject when ratio > 3×
        if length_proportional and cand_len > 0 and name_len > 0:
            longer = max(cand_len, name_len)
            shorter = min(cand_len, name_len)
            if longer > 3 * shorter:
                continue

        cand_lower = candidate.lower()

        # Exact (case-insensitive) match trumps everything
        if name_lower == cand_lower:
            return [candidate]

        ratio = difflib.SequenceMatcher(None, name_lower, cand_lower).ratio()
        if ratio >= min_similarity:
            scored.append((ratio, candidate))

    scored.sort(key=lambda x: (-x[0], x[1]))  # score desc, then alpha
    return [c for _, c in scored[:max_results]]


@dataclass(frozen=True)
class FieldInfo:
    """Immutable field information"""
    cobol_name: str
    java_name: str
    java_type: str
    getter: str
    setter: str
    pic: str = ""


@dataclass(frozen=True)
class EntityInfo:
    """Immutable entity information"""
    name: str
    package: str
    fields: Tuple[FieldInfo, ...]
    is_file_section: bool = False


@dataclass(frozen=True)
class RepositoryInfo:
    """Immutable repository information"""
    name: str
    package: str
    entity_name: str
    methods: Tuple[str, ...]


@dataclass
class GroundTruthRegistry:
    """
    Ground Truth Registry - Pre-computed valid code elements
    
    This class serves as the single source of truth for all valid:
    - Context fields and their getter/setter methods
    - Entity classes and their properties
    - Repository interfaces and their methods
    - Paragraph names from IR
    
    The registry is built once during initialization and should be
    treated as immutable during code generation.
    """
    
    # Context fields (from ProgramContext DTO)
    context_fields: Dict[str, FieldInfo] = field(default_factory=dict)
    
    # Valid getter methods (e.g., "getCurrentDate" -> FieldInfo)
    valid_getters: Dict[str, FieldInfo] = field(default_factory=dict)
    
    # Valid setter methods (e.g., "setCurrentDate" -> FieldInfo)
    valid_setters: Dict[str, FieldInfo] = field(default_factory=dict)
    
    # All valid method names (for quick lookup)
    valid_methods: Set[str] = field(default_factory=set)
    
    # Entities (from manifest/IR)
    entities: Dict[str, EntityInfo] = field(default_factory=dict)
    
    # Repositories (from manifest)
    repositories: Dict[str, RepositoryInfo] = field(default_factory=dict)
    
    # Paragraph names (from IR control flow)
    paragraphs: Set[str] = field(default_factory=set)
    
    # Common abbreviation mappings (for LLM error correction)
    abbreviation_map: Dict[str, str] = field(default_factory=dict)
    
    # Type contract (field name -> Java type)
    type_contract: Dict[str, str] = field(default_factory=dict)
    
    # Program name
    program_name: str = ""
    
    # Frozen flag
    _frozen: bool = field(default=False, repr=False)
    
    def __post_init__(self):
        """Initialize utilities"""
        self._naming = NamingUtils()
        self._type_mapper = TypeMapper()
    
    @classmethod
    def build_from_ir(
        cls,
        ir_data: Dict[str, Any],
        manifest: Dict[str, Any],
        program_name: str
    ) -> 'GroundTruthRegistry':
        """
        Build Ground Truth Registry from IR and manifest data
        
        Args:
            ir_data: Intermediate Representation (IR.json)
            manifest: Enriched manifest with classes and entities
            program_name: Name of the COBOL program
            
        Returns:
            Populated GroundTruthRegistry instance
        """
        registry = cls()
        registry.program_name = program_name
        
        logger.info(f"Building Ground Truth Registry for {program_name}")
        
        # 1. Extract context fields from IR data model
        registry._build_context_fields(ir_data)
        
        # 2. Extract entities from manifest
        registry._build_entities(manifest)
        
        # 3. Extract repositories from manifest
        registry._build_repositories(manifest)
        
        # 4. Extract paragraphs from IR control flow
        registry._build_paragraphs(ir_data)
        
        # 5. Build abbreviation map for error correction
        registry._build_abbreviation_map()
        
        # 6. Register framework methods that always exist on ProgramContext
        #    regardless of the COBOL program's data model.
        _FRAMEWORK_METHODS = {
            'getCurrentDate', 'setCurrentDate',
            'getCurrentTime', 'setCurrentTime',
            'getSqlCode', 'setSqlCode',
            'getSqlerrmc', 'setSqlerrmc',
        }
        registry.valid_methods.update(_FRAMEWORK_METHODS)
        
        # 7. Freeze the registry
        registry._frozen = True
        
        logger.info(f"Ground Truth Registry built: "
                   f"{len(registry.context_fields)} fields, "
                   f"{len(registry.valid_methods)} methods, "
                   f"{len(registry.entities)} entities, "
                   f"{len(registry.repositories)} repositories, "
                   f"{len(registry.paragraphs)} paragraphs")
        
        return registry
    
    def _build_context_fields(self, ir_data: Dict[str, Any]):
        """Extract context fields from IR data model"""
        data_model = ir_data.get('data_model', {})
        records = data_model.get('records', [])
        
        for record in records:
            fields = record.get('fields', [])
            for field_def in fields:
                self._add_field(field_def)
    
    def _add_field(self, field_def: Dict[str, Any]):
        """Add a field to the registry"""
        cobol_name = field_def.get('name', '')
        if not cobol_name:
            return
        
        # Convert to Java naming
        java_name = self._naming.to_camel_case(cobol_name)
        
        # Get Java type using TypeMapper
        java_type = self._type_mapper.map_field_type(field_def)
        
        # Generate getter/setter names
        pascal_name = self._naming.to_pascal_case(cobol_name)
        getter = f"get{pascal_name}"
        setter = f"set{pascal_name}"
        
        pic = field_def.get('pic', '') or ''
        
        # Create immutable FieldInfo
        field_info = FieldInfo(
            cobol_name=cobol_name,
            java_name=java_name,
            java_type=java_type,
            getter=getter,
            setter=setter,
            pic=pic
        )
        
        # Add to registry
        self.context_fields[java_name] = field_info
        self.valid_getters[getter] = field_info
        self.valid_setters[setter] = field_info
        self.valid_methods.add(getter)
        self.valid_methods.add(setter)
        self.type_contract[java_name] = java_type
        self.type_contract[cobol_name] = java_type
    
    def _build_entities(self, manifest: Dict[str, Any]):
        """Extract entities from manifest"""
        classes = manifest.get('classes', [])
        
        for cls_def in classes:
            if cls_def.get('type') == 'DOMAIN':
                name = cls_def.get('name', '')
                package = cls_def.get('package', 'com.company.shared.model')
                
                # Extract fields
                entity_fields = []
                for record in cls_def.get('records', []):
                    for field_def in record.get('fields', []):
                        java_name = self._naming.to_camel_case(field_def.get('name', ''))
                        java_type = self._type_mapper.map_field_type(field_def)
                        pascal_name = self._naming.to_pascal_case(field_def.get('name', ''))
                        
                        entity_fields.append(FieldInfo(
                            cobol_name=field_def.get('name', ''),
                            java_name=java_name,
                            java_type=java_type,
                            getter=f"get{pascal_name}",
                            setter=f"set{pascal_name}",
                            pic=field_def.get('pic', '') or ''
                        ))
                
                self.entities[name] = EntityInfo(
                    name=name,
                    package=package,
                    fields=tuple(entity_fields),
                    is_file_section=cls_def.get('source_type') == 'file_section'
                )
    
    def _build_repositories(self, manifest: Dict[str, Any]):
        """Extract repositories from manifest"""
        classes = manifest.get('classes', [])
        
        for cls_def in classes:
            if cls_def.get('type') == 'REPOSITORY':
                name = cls_def.get('name', '')
                package = cls_def.get('package', 'com.company.shared.repository')
                entity_name = cls_def.get('entity', '')
                
                # Extract method names
                methods = []
                for method in cls_def.get('methods', []):
                    methods.append(method.get('name', ''))
                
                # Add standard JPA methods
                methods.extend(['findById', 'findAll', 'save', 'delete', 'count'])
                
                self.repositories[name] = RepositoryInfo(
                    name=name,
                    package=package,
                    entity_name=entity_name,
                    methods=tuple(methods)
                )
    
    def _build_paragraphs(self, ir_data: Dict[str, Any]):
        """Extract paragraph names from IR control flow"""
        control_flow = ir_data.get('control_flow', {})
        paragraphs = control_flow.get('paragraphs', [])
        
        for para in paragraphs:
            name = para.get('name', '')
            if name:
                self.paragraphs.add(name)
    
    def _build_abbreviation_map(self):
        """Build common abbreviation mappings for error correction"""
        # Map common abbreviated forms to full method names
        for getter, field_info in self.valid_getters.items():
            cobol_parts = field_info.cobol_name.upper().split('-')
            
            # If name has WS- or WORK- prefix, map abbreviated version
            if len(cobol_parts) > 1:
                prefix = cobol_parts[0]
                if prefix in ('WS', 'WORK', 'W'):
                    # Build abbreviated getter (without prefix)
                    abbreviated_parts = cobol_parts[1:]
                    abbreviated_name = ''.join(
                        part.capitalize() for part in abbreviated_parts
                    )
                    abbreviated_getter = f"get{abbreviated_name}"
                    abbreviated_setter = f"set{abbreviated_name}"
                    
                    # Only add if abbreviated form is different
                    if abbreviated_getter != getter:
                        self.abbreviation_map[abbreviated_getter] = getter
                        self.abbreviation_map[abbreviated_setter] = field_info.setter
    
    # =========================================================================
    # Validation Methods
    # =========================================================================
    
    def is_valid_getter(self, method_name: str) -> bool:
        """Check if a getter method exists"""
        return method_name in self.valid_getters
    
    def is_valid_setter(self, method_name: str) -> bool:
        """Check if a setter method exists"""
        return method_name in self.valid_setters
    
    def is_valid_method(self, method_name: str) -> bool:
        """Check if any method (getter or setter) exists"""
        return method_name in self.valid_methods
    
    def get_field_type(self, field_name: str) -> Optional[str]:
        """Get Java type for a field name"""
        return self.type_contract.get(field_name)
    
    def get_correct_method(self, abbreviated_method: str) -> Optional[str]:
        """Get correct method name for an abbreviated form"""
        return self.abbreviation_map.get(abbreviated_method)
    
    def validate_method_call(self, method_call: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Validate a method call and provide correction if needed
        
        Args:
            method_call: Method name like "getWsCurrentDate" or "getCurrentDate"
            
        Returns:
            Tuple of (is_valid, correct_method, error_message)
        """
        # Check if it's a valid method
        if self.is_valid_method(method_call):
            return (True, method_call, None)
        
        # Check if it's an abbreviation
        correct = self.get_correct_method(method_call)
        if correct:
            return (False, correct, f"'{method_call}' should be '{correct}'")
        
        # Try to find similar methods
        similar = self._find_similar_methods(method_call)
        if similar:
            return (False, similar[0], f"'{method_call}' not found. Did you mean '{similar[0]}'?")
        
        return (False, None, f"'{method_call}' does not exist in ProgramContext")
    
    def _find_similar_methods(self, method_name: str, threshold: float = 0.6) -> List[str]:
        """Find similar method names — thin wrapper for backward compatibility.

        Delegates to the module-level :func:`find_similar_identifiers` which
        is the canonical entry point (R6.1).

        Callers (as of refactor):
          • self.validate_method_call()  (line ~352, same class)
        """
        return find_similar_identifiers(
            name=method_name,
            candidates=list(self.valid_methods),
            max_results=5,
            min_similarity=threshold,
            length_proportional=True,
        )
    
    def validate_code_snippet(self, code: str) -> List[Dict[str, Any]]:
        """
        Validate a code snippet for invalid method calls
        
        Args:
            code: Java code snippet to validate
            
        Returns:
            List of validation issues with corrections
        """
        issues = []
        
        # Find all ctx.getXxx() and ctx.setXxx() calls
        pattern = r'ctx\.(get|set)([A-Z][a-zA-Z0-9]*)\s*\('
        
        for match in re.finditer(pattern, code):
            prefix = match.group(1)  # get or set
            name = match.group(2)    # Method name suffix
            full_method = f"{prefix}{name}"
            
            is_valid, correct, message = self.validate_method_call(full_method)
            
            if not is_valid:
                issues.append({
                    'method': full_method,
                    'correct': correct,
                    'message': message,
                    'position': match.start()
                })
        
        return issues
    
    def auto_correct_code(self, code: str) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Automatically correct invalid method calls in code
        
        Args:
            code: Java code to correct
            
        Returns:
            Tuple of (corrected_code, list_of_corrections_made)
        """
        corrections = []
        corrected = code
        
        issues = self.validate_code_snippet(code)
        
        # Sort by position descending to replace from end (avoids offset issues)
        issues.sort(key=lambda x: x['position'], reverse=True)
        
        for issue in issues:
            if issue['correct']:
                old_method = f"ctx.{issue['method']}("
                new_method = f"ctx.{issue['correct']}("
                
                if old_method in corrected:
                    corrected = corrected.replace(old_method, new_method)
                    corrections.append({
                        'from': issue['method'],
                        'to': issue['correct'],
                        'reason': issue['message']
                    })
        
        return corrected, corrections
    
    # =========================================================================
    # Reporting Methods
    # =========================================================================
    
    def get_all_getters(self) -> List[str]:
        """Get list of all valid getter methods"""
        return sorted(self.valid_getters.keys())
    
    def get_all_setters(self) -> List[str]:
        """Get list of all valid setter methods"""
        return sorted(self.valid_setters.keys())
    
    def get_method_signature(self, method_name: str) -> Optional[str]:
        """Get full method signature for documentation"""
        if method_name in self.valid_getters:
            field_info = self.valid_getters[method_name]
            return f"{field_info.java_type} {method_name}()"
        elif method_name in self.valid_setters:
            field_info = self.valid_setters[method_name]
            return f"void {method_name}({field_info.java_type} value)"
        return None
    
    def generate_documentation(self) -> str:
        """Generate markdown documentation of the registry"""
        lines = [
            f"# Ground Truth Registry: {self.program_name}",
            "",
            "## Context Fields",
            "",
            "| COBOL Name | Java Name | Type | Getter | Setter |",
            "|------------|-----------|------|--------|--------|"
        ]
        
        for java_name, field_info in sorted(self.context_fields.items()):
            lines.append(
                f"| {field_info.cobol_name} | {field_info.java_name} | "
                f"{field_info.java_type} | {field_info.getter}() | {field_info.setter}() |"
            )
        
        lines.extend([
            "",
            "## Entities",
            ""
        ])
        
        for name, entity in sorted(self.entities.items()):
            lines.append(f"### {name}")
            lines.append(f"- Package: `{entity.package}`")
            lines.append(f"- Fields: {len(entity.fields)}")
            lines.append("")
        
        lines.extend([
            "",
            "## Repositories",
            ""
        ])
        
        for name, repo in sorted(self.repositories.items()):
            lines.append(f"### {name}")
            lines.append(f"- Package: `{repo.package}`")
            lines.append(f"- Entity: `{repo.entity_name}`")
            lines.append(f"- Methods: {', '.join(repo.methods)}")
            lines.append("")
        
        return "\n".join(lines)


# Singleton instance for global access
_registry_cache: Dict[str, GroundTruthRegistry] = {}


def get_registry(program_name: str) -> Optional[GroundTruthRegistry]:
    """Get cached registry for a program"""
    return _registry_cache.get(program_name)


def build_registry(
    ir_data: Dict[str, Any],
    manifest: Dict[str, Any],
    program_name: str
) -> GroundTruthRegistry:
    """Build and cache a new registry"""
    registry = GroundTruthRegistry.build_from_ir(ir_data, manifest, program_name)
    _registry_cache[program_name] = registry
    return registry


def clear_registry_cache():
    """Clear the registry cache"""
    _registry_cache.clear()
