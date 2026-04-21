"""
Utility class generator
Generates CobolMath and other utility classes
"""


class UtilGenerator:
    """Generates utility classes"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize utility generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
    
    def generate_cobol_math_utility(self, ir_files: dict, package: str) -> str:
        """
        Generate CobolMath.java utility class for COBOL-compliant math
        
        Args:
            ir_files: All IR.json files
            package: Java package
        
        Returns:
            Java class content
        """
        # Extract COMPUTE statements from all IR files
        compute_stmts = []
        for program_name, ir_data in ir_files.items():
            compute_stmts.extend(self._extract_compute_statements(ir_data))
        
        # Determine features needed
        has_rounded = any(stmt.get('rounded', False) for stmt in compute_stmts)
        has_size_error = any(stmt.get('on_size_error', False) for stmt in compute_stmts)
        
        context = {
            'package': package,
            'has_rounded': has_rounded,
            'has_size_error': has_size_error
        }
        
        return self.template.render('util/cobol_math.java.j2', context)
    
    def _extract_compute_statements(self, ir_data: dict) -> list:
        """Extract COMPUTE statements from IR"""
        compute_stmts = []
        
        procedure_div = ir_data.get('procedure_division', {})
        for paragraph in procedure_div.get('paragraphs', []):
            for stmt in paragraph.get('statements', []):
                if stmt.get('type') == 'COMPUTE':
                    compute_stmts.append(stmt)
        
        return compute_stmts
