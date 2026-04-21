"""
ProgramContext DTO generator
Generates ProgramContext classes from WORKING-STORAGE sections
"""

from utils.naming_utils import NamingUtils
from utils.program_field_contract import build_program_context_fields


class ContextGenerator:
    """Generates ProgramContext DTO classes"""

    def __init__(self, template_renderer, config: dict):
        """
        Initialize context generator

        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
        self.naming = NamingUtils()

    def generate_program_context(self, ir_data: dict, program_name: str, package: str) -> str:
        """
        Generate ProgramContext DTO from WORKING-STORAGE

        Args:
            ir_data: IR.json data for program
            program_name: Program name
            package: Java package

        Returns:
            Java class content
        """
        fields = build_program_context_fields(ir_data)

        context = {
            "package": package,
            "program_name": program_name,
            "class_name": f"{self.naming.to_pascal_case(program_name)}ProgramContext",
            "fields": fields,
            "use_lombok": self.config["generation"]["use_lombok"],
        }

        return self.template.render("dto/program_context.java.j2", context)
