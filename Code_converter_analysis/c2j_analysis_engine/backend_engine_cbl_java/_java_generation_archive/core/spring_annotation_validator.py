"""
Spring Annotation Validator
Ensures all Spring components have proper annotations
"""

import re
from pathlib import Path
from typing import Dict, List, Tuple
from utils.system_logging import SystemLogger

logger = SystemLogger("core.spring_annotation_validator")


class SpringAnnotationValidator:
    """Validate and fix Spring annotations in generated code"""
    
    REQUIRED_ANNOTATIONS = {
        "service": {
            "annotation": "@Service",
            "import": "org.springframework.stereotype.Service",
            "pattern": r"public\s+class\s+\w+Service"
        },
        "dao": {
            "annotation": "@Repository",
            "import": "org.springframework.stereotype.Repository",
            "pattern": r"public\s+class\s+\w+Dao"
        },
        "component": {
            "annotation": "@Component",
            "import": "org.springframework.stereotype.Component",
            "pattern": r"public\s+class\s+\w+Utils?"
        }
    }
    
    def validate_and_fix(self, java_files: Dict[str, str]) -> Dict[str, str]:
        """
        Validate Spring annotations and auto-fix if missing
        
        Args:
            java_files: Dict of {file_path: code}
            
        Returns:
            Fixed java_files dict
        """
        fixed_files = {}
        
        for file_path, code in java_files.items():
            fixed_code = self._fix_spring_annotations(code, file_path)
            fixed_files[file_path] = fixed_code
        
        return fixed_files
    
    def _fix_spring_annotations(self, code: str, file_path: str) -> str:
        """Fix missing Spring annotations in a single file"""
        
        # Determine component type from file path
        component_type = None
        if '/service/' in file_path or '\\service\\' in file_path:
            component_type = 'service'
        elif '/dao/' in file_path or '\\dao\\' in file_path:
            component_type = 'dao'
        elif '/utils/' in file_path or '/util/' in file_path or '\\utils\\' in file_path or '\\util\\' in file_path:
            component_type = 'component'
        
        if not component_type:
            return code  # Not a Spring component
        
        config = self.REQUIRED_ANNOTATIONS[component_type]
        
        # Check if annotation already exists
        if config['annotation'] in code:
            return code  # Already has annotation
        
        # Check if this is actually a component class
        if not re.search(config['pattern'], code):
            return code  # Not a component class
        
        # Add import if missing
        if config['import'] not in code:
            code = self._add_import(code, config['import'])
        
        # Add annotation before class declaration
        code = self._add_annotation(code, config['annotation'])
        
        logger.info(f"[AUTO-FIX] Added {config['annotation']} to {file_path}")
        
        return code
    
    def _add_import(self, code: str, import_statement: str) -> str:
        """Add import statement after package declaration"""
        lines = code.split('\n')
        
        # Find package line
        package_idx = -1
        for i, line in enumerate(lines):
            if line.strip().startswith('package '):
                package_idx = i
                break
        
        if package_idx >= 0:
            # Insert import after package (with blank line)
            lines.insert(package_idx + 2, f"import {import_statement};")
        
        return '\n'.join(lines)
    
    def _add_annotation(self, code: str, annotation: str) -> str:
        """Add annotation before class declaration"""
        lines = code.split('\n')
        
        # Find class declaration
        for i, line in enumerate(lines):
            if re.search(r'public\s+class\s+\w+', line):
                # Insert annotation before class
                lines.insert(i, annotation)
                break
        
        return '\n'.join(lines)
