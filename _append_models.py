"""Script to append missing classes to ir-schema/ir_schema/models.py"""

new_content = '''

# =============================================================================
# CONTROL FLOW MODEL
# =============================================================================

@dataclass
class IRParagraph:
    """COBOL paragraph with statements"""
    name: str
    statements: List[IRStatement] = field(default_factory=list)
    is_section: bool = False
    section_name: Optional[str] = None
    logic_summary: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRSection:
    """COBOL section containing paragraphs"""
    name: str
    paragraphs: List[IRParagraph] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class IRControlFlow:
    """Complete procedure division structure"""
    entry_point: Optional[str] = None
    sections: List[IRSection] = field(default_factory=list)
    paragraphs: List[IRParagraph] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# TOP-LEVEL PROGRAM MODEL
# =============================================================================

@dataclass
class IRProgram:
    """
    Complete IR for a COBOL program with enhanced 88-level condition management.

    Provides methods to manage and query 88-level conditions for Java domain
    class generation with proper linking and serialization support.
    """
    program_name: str

    # Data structures (hierarchical)
    working_storage: List[IRRecord] = field(default_factory=list)
    file_section: List[IRRecord] = field(default_factory=list)
    linkage_section: List[IRRecord] = field(default_factory=list)
    local_storage: List[IRRecord] = field(default_factory=list)

    # All conditions (88-levels) indexed by parent field
    conditions_by_field: Dict[str, List[IRCondition]] = field(default_factory=dict)

    # File descriptors
    files: List[IRFileDescriptor] = field(default_factory=list)

    # Control flow
    control_flow: IRControlFlow = field(default_factory=lambda: IRControlFlow())

    # Metadata
    author: Optional[str] = None
    date_written: Optional[str] = None
    date_compiled: Optional[str] = None
    security: Optional[str] = None

    metadata: Dict[str, Any] = field(default_factory=dict)

    def add_condition(self, condition: IRCondition) -> None:
        """Add an 88-level condition to the program and index it by parent field."""
        parent_field = condition.parent_field
        if parent_field not in self.conditions_by_field:
            self.conditions_by_field[parent_field] = []
        self.conditions_by_field[parent_field].append(condition)

    def get_conditions_for_field(self, field_name: str) -> List[IRCondition]:
        """Get all 88-level conditions for a specific parent field."""
        return self.conditions_by_field.get(field_name, [])

    def get_all_conditions(self) -> List[IRCondition]:
        """Get all 88-level conditions in the program."""
        all_conditions = []
        for conditions in self.conditions_by_field.values():
            all_conditions.extend(conditions)
        return all_conditions

    def get_conditions_by_record(self, record_name: str) -> List[IRCondition]:
        """Get all 88-level conditions that belong to fields in a specific record."""
        return [
            condition for condition in self.get_all_conditions()
            if condition.parent_record_name == record_name
        ]

    def link_condition_to_parent(self, condition_name: str, parent_field_name: str,
                                 parent_record_name: Optional[str] = None,
                                 parent_field_type: Optional[str] = None) -> bool:
        """Link an existing condition to its parent field with metadata."""
        for conditions in self.conditions_by_field.values():
            for condition in conditions:
                if condition.name == condition_name:
                    condition.link_to_parent(parent_field_name, parent_record_name, parent_field_type)
                    return True
        return False

    def validate_condition_links(self) -> List[str]:
        """Validate that all conditions have proper parent field links."""
        errors = []
        for parent_field, conditions in self.conditions_by_field.items():
            for condition in conditions:
                if condition.parent_field != parent_field:
                    errors.append(
                        f"Condition \\'{condition.name}\\' indexed under \\'{parent_field}\\' "
                        f"but references parent field \\'{condition.parent_field}\\'"
                    )
                parent_exists = self._field_exists_in_records(condition.parent_field)
                if not parent_exists:
                    errors.append(
                        f"Condition \\'{condition.name}\\' references non-existent "
                        f"parent field \\'{condition.parent_field}\\'"
                    )
        return errors
'''

new_content += '''
    def to_dict(self) -> Dict[str, Any]:
        """Serialize the entire program to dictionary with proper condition serialization."""
        return {
            "program_name": self.program_name,
            "working_storage": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                                for r in self.working_storage],
            "file_section": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                             for r in self.file_section],
            "linkage_section": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                                for r in self.linkage_section],
            "local_storage": [r.to_dict() if hasattr(r, 'to_dict') else r.__dict__
                              for r in self.local_storage],
            "conditions_by_field": {
                fn: [c.to_dict() for c in cs]
                for fn, cs in self.conditions_by_field.items()
            },
            "all_conditions": [c.to_dict() for c in self.get_all_conditions()],
            "files": [fd.__dict__ for fd in self.files],
            "control_flow": self.control_flow.__dict__ if self.control_flow else None,
            "author": self.author,
            "date_written": self.date_written,
            "date_compiled": self.date_compiled,
            "security": self.security,
            "metadata": self.metadata,
        }

    def _field_exists_in_records(self, field_name: str) -> bool:
        """Check if a field exists in any of the program\\'s records."""
        all_records = (self.working_storage + self.file_section +
                       self.linkage_section + self.local_storage)
        for record in all_records:
            if self._field_exists_in_structure(field_name, record.structure):
                return True
        return False

    def _field_exists_in_structure(self, field_name: str,
                                   structure: Union[IRFieldGroup, IRField]) -> bool:
        """Recursively search for a field in a record structure."""
        if isinstance(structure, IRField):
            return structure.name == field_name
        elif isinstance(structure, IRFieldGroup):
            if structure.name == field_name:
                return True
            for child in structure.children:
                if self._field_exists_in_structure(field_name, child):
                    return True
        return False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> \\'IRProgram\\':
        """Create IRProgram instance from dictionary representation."""
        program = cls(
            program_name=data.get("program_name", "UNKNOWN"),
            author=data.get("author"),
            date_written=data.get("date_written"),
            date_compiled=data.get("date_compiled"),
            security=data.get("security"),
            metadata=data.get("metadata", {})
        )
        program.data_division = type(\\'DataDivision\\', (), {})()
        program.data_division.working_storage = []
        program.data_division.file_section = []
        program.data_division.linkage = []
        program.procedure_division = type(\\'ProcedureDivision\\', (), {})()
        program.procedure_division.paragraphs = data.get("control_flow", {}).get("paragraphs", [])
        data_model = data.get("data_model", {})
        records = data_model.get("records", [])
        for record in records:
            record_structure = cls._create_structure_from_fields(record.get("fields", []))
            record_obj = IRRecord(
                name=record.get("name", "UNKNOWN"),
                structure=record_structure,
                section="WORKING_STORAGE",
                level=record.get("level", 1),
                conditions=[],
                metadata=record.get("metadata", {})
            )
            program.data_division.working_storage.append(record_obj)
        return program
'''

new_content += """
    @classmethod
    def _create_structure_from_fields(cls, fields):
        if not fields:
            return IRField(name="UNKNOWN", type=IRFieldType.STRING, level=1)
        if len(fields) == 1:
            fd = fields[0]
            if not fd.get("children") and not cls._is_group_field(fd):
                return cls._create_elementary_field(fd)
        children = []
        for fd in fields:
            if fd.get("children") or cls._is_group_field(fd):
                if fd.get("children"):
                    cs = cls._create_structure_from_fields(fd["children"])
                    cl = [cs] if not isinstance(cs, list) else cs
                else:
                    cl = []
                children.append(IRFieldGroup(
                    name=fd.get("name", "UNKNOWN"), level=fd.get("level", 1),
                    children=cl, metadata=fd.get("metadata", {})))
            else:
                children.append(cls._create_elementary_field(fd))
        if len(children) == 1:
            return children[0]
        return IRFieldGroup(name="ROOT", level=1, children=children)

    @classmethod
    def _is_group_field(cls, fd):
        ft = fd.get("type", "").upper()
        return ft == "GROUP" or fd.get("children") is not None or fd.get("is_group", False)

    @classmethod
    def _create_elementary_field(cls, fd):
        fts = fd.get("type", "STRING").upper()
        if fts == "GROUP":
            fts = "STRING"
        try:
            ft = IRFieldType(fts)
        except ValueError:
            ft = IRFieldType.STRING
        return IRField(
            name=fd.get("name", "UNKNOWN"), type=ft, level=fd.get("level", 1),
            pic=fd.get("pic"), usage=fd.get("usage"), length=fd.get("length"),
            precision=fd.get("precision"), scale=fd.get("scale"),
            value=fd.get("value"), metadata=fd.get("metadata", {}))


# =============================================================================
# DEPENDENCY GRAPH
# =============================================================================

@dataclass
class IRDependencyGraph:
    \"\"\"Program dependencies\"\"\"
    programs: List[str] = field(default_factory=list)
    calls: Dict[str, List[str]] = field(default_factory=dict)
    files: Dict[str, List[str]] = field(default_factory=dict)
    copybooks: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
"""

with open('ir-schema/ir_schema/models.py', 'a') as f:
    f.write(new_content)

print("Done appending")

# Verify
with open('ir-schema/ir_schema/models.py') as f:
    content = f.read()
print("IRProgram in file:", "IRProgram" in content)
print("File size:", len(content))
