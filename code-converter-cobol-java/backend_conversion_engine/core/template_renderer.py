"""
Jinja2 template rendering for code generation
Renders Java code from templates with context data
"""

import re
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pathlib import Path


class TemplateRenderer:
    """Renders Jinja2 templates for code generation"""
    
    def __init__(self, templates_dir: str):
        """
        Initialize renderer
        
        Args:
            templates_dir: Directory containing Jinja2 templates
        """
        self.templates_dir = Path(templates_dir)
        self.env = Environment(
            loader=FileSystemLoader(str(self.templates_dir)),
            autoescape=select_autoescape(['html', 'xml']),
            trim_blocks=True,
            lstrip_blocks=True
        )
        
        # Add custom filters
        self.env.filters['to_camel_case'] = self._to_camel_case_filter
        self.env.filters['to_pascal_case'] = self._to_pascal_case_filter
        self.env.filters['capitalize'] = self._capitalize_filter
        self.env.filters['kebab_case'] = self._to_kebab_case_filter
        
        # Add shorter aliases for convenience
        self.env.filters['camel_case'] = self._to_camel_case_filter
        self.env.filters['pascal_case'] = self._to_pascal_case_filter
    
    def render(self, template_name: str, context: dict) -> str:
        """
        Render template with context
        
        Args:
            template_name: Template file name (e.g., 'entity/entity.java.j2')
            context: Template context variables
        
        Returns:
            Rendered template as string
        """
        template = self.env.get_template(template_name)
        return template.render(**context)
    
    def _to_camel_case_filter(self, value: str) -> str:
        """Jinja2 filter for camelCase conversion"""
        from utils.naming_utils import NamingUtils
        return NamingUtils.to_camel_case(value)
    
    def _to_pascal_case_filter(self, value: str) -> str:
        """Jinja2 filter for PascalCase conversion"""
        from utils.naming_utils import NamingUtils
        return NamingUtils.to_pascal_case(value)
    
    def _capitalize_filter(self, value: str) -> str:
        """Jinja2 filter for capitalizing first letter"""
        return value[0].upper() + value[1:] if value else value

    def _to_kebab_case_filter(self, value: str) -> str:
        """Jinja2 filter for kebab-case (e.g. REST paths: INQONLN -> inqonln, SomeName -> some-name)"""
        if not value:
            return ""
        s = value.strip()
        # Normalize existing separators to hyphen
        s = re.sub(r"[-_\s]+", "-", s)
        # Insert hyphen only before uppercase that follows lowercase (word boundary in PascalCase/camelCase)
        s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", s)
        return s.lower().strip("-")
