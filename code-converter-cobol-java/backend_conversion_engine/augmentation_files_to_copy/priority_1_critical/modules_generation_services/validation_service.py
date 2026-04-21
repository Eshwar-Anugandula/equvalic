"""
Validation Service for Generation Module

Wraps the existing validation functionality including semantic math validation
and automatic type consistency engine for compilation error fixing.
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional
import logging

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from core.java_structural_validation import validate_java_structure
from core.java_ir_conversion import parse_java_to_ir
from core.ir_comparison_validation import validate_ir_equivalence
from core.automatic_type_consistency_engine import AutomaticTypeConsistencyEngine
from .math_validation_service import MathValidationService

logger = logging.getLogger(__name__)


class ValidationService:
    """Validation service for Generation Module"""
    
    def __init__(self):
        """Initialize validation service"""
        self.logger = logger
        self.math_validation_service = MathValidationService()
        self.type_consistency_engine = AutomaticTypeConsistencyEngine()
    
    def validate_java_structure(
        self,
        java_code_dir: Path,
        blueprint_path: Optional[Path],
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Validate Java code structure.
        
        Args:
            java_code_dir: Directory containing Java source files
            blueprint_path: Optional path to blueprint.json
            conversion_id: Conversion ID
            output_dir: Output directory for validation reports
            
        Returns:
            {
                'success': bool,
                'report_path': str,
                'passed': bool,
                'error_count': int,
                'warning_count': int,
                'error': Optional[str]
            }
        """
        try:
            # VALIDATION SERVICE RESILIENCE: Ensure output directory exists
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            
            result = validate_java_structure(
                java_files_dir=java_code_dir,
                conversion_id=conversion_id,
                blueprint_path=blueprint_path,
                output_dir=output_dir
            )
            
            return {
                'success': result.get('success', False),
                'report_path': result.get('report_path', str(output_dir / 'structural_filter_report.json')),
                'passed': result.get('passed', False),
                'error_count': result.get('error_count', 0),
                'warning_count': result.get('warning_count', 0),
                'error': result.get('error')
            }
            
        except Exception as e:
            self.logger.error(f"Validation service error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'passed': False,
                'error_count': 0,
                'warning_count': 0
            }
    
    def parse_java_to_ir(
        self,
        java_code_dir: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Parse Java code to IR.
        
        Args:
            java_code_dir: Directory containing Java source files
            conversion_id: Conversion ID
            output_dir: Output directory for Java IR files
            
        Returns:
            {
                'success': bool,
                'java_ir_path': str,
                'java_dependency_graph_path': str,
                'error': Optional[str]
            }
        """
        try:
            # VALIDATION SERVICE RESILIENCE: Ensure output directory exists
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            
            result = parse_java_to_ir(
                java_files_dir=java_code_dir,
                conversion_id=conversion_id,
                output_dir=output_dir
            )
            
            if result.get('success'):
                return {
                    'success': True,
                    'java_ir_path': result.get('ir_path', str(output_dir / 'java_ir.json')),
                    'java_dependency_graph_path': result.get('dependency_graph_path', str(output_dir / 'java_dependency_graph.json'))
                }
            else:
                return {
                    'success': False,
                    'error': result.get('error', 'Java IR parsing failed'),
                    'java_ir_path': None,
                    'java_dependency_graph_path': None
                }
                
        except Exception as e:
            self.logger.error(f"Java IR parsing error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'java_ir_path': None,
                'java_dependency_graph_path': None
            }
    
    def compare_irs(
        self,
        cobol_ir_path: Path,
        java_ir_path: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Compare COBOL IR and Java IR.
        
        Args:
            cobol_ir_path: Path to COBOL IR.json
            java_ir_path: Path to Java IR.json
            conversion_id: Conversion ID
            output_dir: Output directory for comparison report
            
        Returns:
            {
                'success': bool,
                'report_path': str,
                'is_ok': bool,
                'critical_count': int,
                'major_count': int,
                'error': Optional[str]
            }
        """
        try:
            # VALIDATION SERVICE RESILIENCE: Ensure output directory exists
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            
            result = validate_ir_equivalence(
                cobol_ir_path=cobol_ir_path,
                java_ir_path=java_ir_path,
                conversion_id=conversion_id,
                output_dir=output_dir
            )
            
            return {
                'success': result.get('success', False),
                'report_path': result.get('report_path', str(output_dir / 'ir_comparison_diff.json')),
                'is_ok': result.get('is_ok', False),
                'critical_count': result.get('critical_count', 0),
                'major_count': result.get('major_count', 0),
                'error': result.get('error')
            }
            
        except Exception as e:
            self.logger.error(f"IR comparison error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'is_ok': False,
                'critical_count': 0,
                'major_count': 0
            }
    
    def generate_math_validation_tests(
        self,
        ir_path: Path,
        java_code_dir: Path,
    ) -> Dict[str, Any]:
        """
        Generate semantic math validation tests (Python Oracle strategy).
        
        Args:
            ir_path: Path to IR.json
            java_code_dir: Directory where test files should be saved
            
        Returns:
            {
                'success': bool,
                'test_file': str,
                'math_operations_count': int,
                'error': Optional[str]
            }
        """
        try:
            result = self.math_validation_service.generate_math_tests(
                ir_path=ir_path,
                java_code_dir=java_code_dir
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Math validation test generation failed: {e}", exc_info=True)
            return {
                'success': False,
                'test_file': None,
                'math_operations_count': 0,
                'error': str(e)
            }
    
    def deterministic_validation_lint(
        self,
        java_code_dir: Path,
        conversion_id: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Phase 3 Deterministic Validation - Linting step that runs before Stage 7 Compilation.
        
        Scans generated code for common issues and applies automatic fixes:
        - Rule 1: Hyphens - Convert hyphenated words to camelCase
        - Rule 2: Duplicate Buffers - Remove duplicate byte[] cobolBytes declarations
        - Rule 3: BigDecimal Moves - Ensure proper BigDecimal to String conversions
        
        Args:
            java_code_dir: Directory containing Java source files
            conversion_id: Conversion ID
            output_dir: Output directory for validation reports
            
        Returns:
            {
                'success': bool,
                'fixes_applied': List[Dict[str, Any]],
                'files_processed': int,
                'total_fixes': int,
                'error': Optional[str]
            }
        """
        try:
            self.logger.info(f"Running deterministic validation linting for conversion: {conversion_id}")
            
            fixes_applied = []
            files_processed = 0
            
            # Find all Java files in the project
            java_files = list(java_code_dir.rglob("*.java"))
            
            for java_file in java_files:
                try:
                    # VALIDATION SERVICE RESILIENCE: Ensure file is readable and writable
                    if not java_file.exists() or not java_file.is_file():
                        self.logger.warning(f"Skipping non-existent or non-file: {java_file}")
                        continue
                    
                    with open(java_file, 'r', encoding='utf-8') as f:
                        original_content = f.read()
                    
                    modified_content = original_content
                    file_fixes = []
                    
                    # Rule 1: Hyphens - Convert to camelCase
                    modified_content, hyphen_fixes = self._fix_hyphens_to_camel_case(modified_content, java_file)
                    file_fixes.extend(hyphen_fixes)
                    
                    # Rule 2: Duplicate Buffers - Remove duplicate byte[] cobolBytes
                    modified_content, buffer_fixes = self._remove_duplicate_buffers(modified_content, java_file)
                    file_fixes.extend(buffer_fixes)
                    
                    # Rule 3: BigDecimal Moves - Ensure proper conversions
                    modified_content, bigdecimal_fixes = self._fix_bigdecimal_assignments(modified_content, java_file)
                    file_fixes.extend(bigdecimal_fixes)
                    
                    # Write back if changes were made
                    if modified_content != original_content:
                        # VALIDATION SERVICE RESILIENCE: Ensure parent directory exists before writing
                        java_file.parent.mkdir(parents=True, exist_ok=True)
                        
                        with open(java_file, 'w', encoding='utf-8') as f:
                            f.write(modified_content)
                        
                        self.logger.info(f"Applied {len(file_fixes)} fixes to {java_file.name}")
                    
                    fixes_applied.extend(file_fixes)
                    files_processed += 1
                    
                except Exception as e:
                    self.logger.error(f"Error processing file {java_file}: {e}")
                    continue
            
            total_fixes = len(fixes_applied)
            
            # Generate validation report
            validation_report = {
                'conversion_id': conversion_id,
                'files_processed': files_processed,
                'total_fixes': total_fixes,
                'fixes_by_rule': {
                    'hyphen_fixes': len([f for f in fixes_applied if f['rule'] == 'hyphen_to_camel_case']),
                    'buffer_fixes': len([f for f in fixes_applied if f['rule'] == 'duplicate_buffer_removal']),
                    'bigdecimal_fixes': len([f for f in fixes_applied if f['rule'] == 'bigdecimal_assignment_fix'])
                },
                'fixes_applied': fixes_applied
            }
            
            # VALIDATION SERVICE RESILIENCE: Defensive directory check before writing report
            # Prevent pipeline crashes due to I/O path issues
            # Note: output_dir is already the validation directory from the caller
            try:
                output_dir.mkdir(parents=True, exist_ok=True)
                report_path = output_dir / f"deterministic_validation_report_{conversion_id}.json"
                
                import json
                with open(report_path, 'w', encoding='utf-8') as f:
                    json.dump(validation_report, f, indent=2)
                
                self.logger.info(f"Deterministic validation complete: {total_fixes} fixes applied to {files_processed} files")
            except Exception as e:
                self.logger.warning(f"Could not write validation report to {report_path}: {e}")
                # Continue execution - report writing is not critical
            
            return {
                'success': True,
                'fixes_applied': fixes_applied,
                'files_processed': files_processed,
                'total_fixes': total_fixes,
                'report_path': str(report_path)
            }
            
        except Exception as e:
            self.logger.error(f"Deterministic validation error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'fixes_applied': [],
                'files_processed': 0,
                'total_fixes': 0
            }
    
    def _fix_hyphens_to_camel_case(self, content: str, file_path: Path) -> tuple[str, list]:
        """
        Rule 1: Convert hyphenated words to camelCase inside method bodies.
        """
        import re
        
        fixes = []
        lines = content.split('\n')
        modified_lines = []
        
        in_method_body = False
        brace_count = 0
        
        for line_num, line in enumerate(lines, 1):
            original_line = line
            
            # Track if we're inside a method body
            if re.search(r'^\s*(public|private|protected).*\{', line):
                in_method_body = True
                brace_count = 1
            elif in_method_body:
                brace_count += line.count('{') - line.count('}')
                if brace_count <= 0:
                    in_method_body = False
            
            # Apply hyphen fixes only inside method bodies
            if in_method_body and brace_count > 0:
                # Find words with hyphens (but not in strings or comments)
                # Pattern: word-word (not in quotes, not in comments)
                hyphen_pattern = r'\b([a-zA-Z]+(?:-[a-zA-Z]+)+)\b'
                
                def replace_hyphen(match):
                    hyphenated_word = match.group(1)
                    # Convert to camelCase
                    parts = hyphenated_word.split('-')
                    camel_case = parts[0].lower() + ''.join(word.capitalize() for word in parts[1:])
                    return camel_case
                
                # Check if line contains hyphens (excluding comments and strings)
                if '-' in line and not line.strip().startswith('//') and not line.strip().startswith('*'):
                    # Simple check to avoid strings - more sophisticated parsing could be added
                    if line.count('"') % 2 == 0:  # Even number of quotes (closed strings)
                        modified_line = re.sub(hyphen_pattern, replace_hyphen, line)
                        
                        if modified_line != line:
                            fixes.append({
                                'rule': 'hyphen_to_camel_case',
                                'file': str(file_path),
                                'line': line_num,
                                'original': line.strip(),
                                'fixed': modified_line.strip(),
                                'description': 'Converted hyphenated words to camelCase'
                            })
                            line = modified_line
            
            modified_lines.append(line)
        
        return '\n'.join(modified_lines), fixes
    
    def _remove_duplicate_buffers(self, content: str, file_path: Path) -> tuple[str, list]:
        """
        Rule 2: Remove duplicate byte[] cobolBytes declarations if template already has buffer.
        """
        import re
        
        fixes = []
        lines = content.split('\n')
        
        # Check if template already has a buffer field
        has_buffer_field = any(
            re.search(r'private\s+ByteBuffer\s+\w*[Bb]uffer', line) or
            re.search(r'private\s+byte\[\]\s+\w*[Bb]ytes', line)
            for line in lines
        )
        
        if not has_buffer_field:
            return content, fixes
        
        modified_lines = []
        
        for line_num, line in enumerate(lines, 1):
            # Check for duplicate byte[] cobolBytes declarations
            if re.match(r'\s*byte\[\]\s+cobolBytes\s*=', line.strip()):
                fixes.append({
                    'rule': 'duplicate_buffer_removal',
                    'file': str(file_path),
                    'line': line_num,
                    'original': line.strip(),
                    'fixed': '// Removed duplicate buffer declaration',
                    'description': 'Removed duplicate byte[] cobolBytes declaration (template already has buffer)'
                })
                # Skip this line (remove it)
                continue
            
            modified_lines.append(line)
        
        return '\n'.join(modified_lines), fixes
    
    def _fix_bigdecimal_assignments(self, content: str, file_path: Path) -> tuple[str, list]:
        """
        Rule 3: Ensure BigDecimal variables are not directly assigned to String variables without conversion.
        """
        import re
        
        fixes = []
        lines = content.split('\n')
        modified_lines = []
        
        for line_num, line in enumerate(lines, 1):
            original_line = line
            
            # Pattern 1: context.setXxxOut(bigDecimalVar) or context.setXxxMsg(bigDecimalVar)
            context_setter_pattern = r'(context\.set\w*(?:Out|Msg|Display|Screen)\s*\(\s*)([^)]+)(\s*\);?)'
            match = re.search(context_setter_pattern, line)
            
            if match:
                prefix, expression, suffix = match.groups()
                expression = expression.strip()
                
                # Check if expression is a BigDecimal variable or contains BigDecimal without conversion
                if (expression in ['amount', 'value', 'price', 'total', 'sum', 'rate'] or
                    'BigDecimal' in expression or 
                    re.search(r'\w+(?:Amount|Value|Price|Total|Sum|Rate)$', expression)) and \
                   not re.search(r'\.toString\(\)|\.toPlainString\(\)|String\.valueOf\(', expression):
                    
                    # Apply .toPlainString() conversion
                    fixed_expression = f"{expression}.toPlainString()"
                    fixed_line = line.replace(f'{prefix}{expression}{suffix}', f'{prefix}{fixed_expression}{suffix}')
                    
                    fixes.append({
                        'rule': 'bigdecimal_assignment_fix',
                        'file': str(file_path),
                        'line': line_num,
                        'original': line.strip(),
                        'fixed': fixed_line.strip(),
                        'description': 'Added .toPlainString() conversion for BigDecimal to String assignment'
                    })
                    
                    line = fixed_line
            
            # Pattern 2: Direct assignment to String variables
            else:
                # Pattern: String variable = BigDecimal expression (without conversion)
                bigdecimal_to_string_pattern = r'(\w+)\s*=\s*([^;]+(?:BigDecimal|amount|value|price|total|sum)[^;]*);'
                
                match = re.search(bigdecimal_to_string_pattern, line, re.IGNORECASE)
                if match:
                    var_name = match.group(1)
                    expression = match.group(2).strip()
                    
                    # Check if this looks like a String assignment (heuristic)
                    # Look for variables ending in Out/Msg/Display/Screen
                    if (re.search(r'\w*(?:Out|Msg|Display|Screen|Message)$', var_name, re.IGNORECASE)):
                        
                        # Check if conversion is already applied
                        if not re.search(r'\.toString\(\)|\.toPlainString\(\)|String\.valueOf\(', expression):
                            # Apply .toPlainString() conversion
                            fixed_expression = f"({expression}).toPlainString()"
                            fixed_line = line.replace(expression, fixed_expression)
                            
                            fixes.append({
                                'rule': 'bigdecimal_assignment_fix',
                                'file': str(file_path),
                                'line': line_num,
                                'original': line.strip(),
                                'fixed': fixed_line.strip(),
                                'description': 'Added .toPlainString() conversion for BigDecimal to String assignment'
                            })
                            
                            line = fixed_line
            
            modified_lines.append(line)
        
        return '\n'.join(modified_lines), fixes

    def ensure_compilation_success(
        self,
        java_project_path: Path,
        ir_path: Optional[Path] = None,
        conversion_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Run the Automatic Type Consistency Engine to fix compilation errors.
        
        This is Gate C of the 3-gate validation architecture:
        - Gate A: Pre-LLM validation (framework & boilerplate)
        - Gate B: Post-LLM validation (syntax & naming)
        - Gate C: Semantic validation (compilation & type consistency)
        
        Args:
            java_project_path: Path to the Maven project root
            ir_path: Optional path to IR.json for enhanced registry integration
            conversion_id: Optional conversion ID for logging
            
        Returns:
            {
                'success': bool,
                'fixes_applied': List[Dict[str, Any]],
                'compilation_errors': List[str],
                'iterations': int,
                'message': str,
                'pic_x_fixes': int,
                'registry_fixes': int,
                'runtime_fixes': int,
                'ebcdic_fixes': int,
                'tostring_fixes': int,
                'structural_fixes': int,
                'type_consistency_fixes': int,
                'error': Optional[str]
            }
        """
        try:
            self.logger.info(f"Running Automatic Type Consistency Engine (Gate C) for conversion: {conversion_id or 'unknown'}")
            
            # Load IR program if path provided
            ir_program = None
            if ir_path and ir_path.exists():
                import json
                with open(ir_path, 'r', encoding='utf-8') as f:
                    ir_program = json.load(f)
                self.logger.info(f"Loaded IR program from {ir_path}")
            
            # Run the type consistency engine
            result = self.type_consistency_engine.ensure_compilation_success(
                java_project_path=str(java_project_path),
                ir_program=ir_program
            )
            
            # Log results
            if result.get('success'):
                total_fixes = len(result.get('fixes_applied', []))
                iterations = result.get('iterations', 0)
                self.logger.info(
                    f"✅ Compilation success achieved with {total_fixes} fixes in {iterations} iterations"
                )
            else:
                error_count = len(result.get('compilation_errors', []))
                self.logger.error(
                    f"❌ Compilation failed after {result.get('iterations', 0)} iterations with {error_count} errors"
                )
            
            return {
                'success': result.get('success', False),
                'fixes_applied': result.get('fixes_applied', []),
                'compilation_errors': result.get('compilation_errors', []),
                'iterations': result.get('iterations', 0),
                'message': result.get('message', ''),
                'pic_x_fixes': result.get('pic_x_fixes', 0),
                'registry_fixes': result.get('registry_fixes', 0),
                'runtime_fixes': result.get('runtime_fixes', 0),
                'ebcdic_fixes': result.get('ebcdic_fixes', 0),
                'tostring_fixes': result.get('tostring_fixes', 0),
                'structural_fixes': result.get('structural_fixes', 0),
                'type_consistency_fixes': result.get('type_consistency_fixes', 0)
            }
            
        except Exception as e:
            self.logger.error(f"Automatic Type Consistency Engine error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'fixes_applied': [],
                'compilation_errors': [],
                'iterations': 0,
                'message': f'Engine error: {str(e)}'
            }
