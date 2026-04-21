"""
Test Import Validator
Removes invalid JUnit imports and fixes common test issues
"""

import re
from typing import Dict, List
from utils.system_logging import SystemLogger

logger = SystemLogger("core.test_import_validator")


class TestImportValidator:
    """Validate and fix test imports"""
    
    BANNED_IMPORTS = [
        "org.junit.jupiter.api.condition.EnabledIfClass",
        "org.junit.Test",  # JUnit 4
        "org.junit.Assert",  # JUnit 4
        "org.junit.Before",  # JUnit 4
        "org.junit.After",  # JUnit 4
    ]
    
    VALID_REPLACEMENTS = {
        "org.junit.Test": "org.junit.jupiter.api.Test",
        "org.junit.Assert": "org.junit.jupiter.api.Assertions",
        "org.junit.Before": "org.junit.jupiter.api.BeforeEach",
        "org.junit.After": "org.junit.jupiter.api.AfterEach",
    }
    
    def validate_and_fix(self, java_files: Dict[str, str]) -> Dict[str, str]:
        """
        Validate test imports and auto-fix issues
        
        Args:
            java_files: Dict of {file_path: code}
            
        Returns:
            Fixed java_files dict
        """
        fixed_files = {}
        
        for file_path, code in java_files.items():
            # Only process test files
            if '/test/' not in file_path and '\\test\\' not in file_path:
                fixed_files[file_path] = code
                continue
            
            if not file_path.endswith('Test.java'):
                fixed_files[file_path] = code
                continue
            
            fixed_code = self._fix_test_imports(code, file_path)
            fixed_files[file_path] = fixed_code
        
        return fixed_files
    
    def _fix_test_imports(self, code: str, file_path: str) -> str:
        """Fix test imports in a single file"""
        lines = code.split('\n')
        fixed_lines = []
        removed_imports = []
        replaced_imports = []
        
        for line in lines:
            # Check if this is an import line
            if line.strip().startswith('import '):
                # Check for replaceable imports first (before checking banned)
                replaced = False
                for old_import, new_import in self.VALID_REPLACEMENTS.items():
                    if old_import in line:
                        line = line.replace(old_import, new_import)
                        replaced_imports.append(f"{old_import} -> {new_import}")
                        logger.info(f"[AUTO-FIX] Replaced {old_import} with {new_import} in {file_path}")
                        replaced = True
                        break
                
                if replaced:
                    fixed_lines.append(line)
                    continue
                
                # Check for banned imports (that have no replacement)
                is_banned = False
                for banned in self.BANNED_IMPORTS:
                    if banned in line and banned not in self.VALID_REPLACEMENTS:
                        is_banned = True
                        removed_imports.append(banned)
                        logger.info(f"[AUTO-FIX] Removed banned import: {banned} from {file_path}")
                        break
                
                if is_banned:
                    continue  # Skip this line
            
            fixed_lines.append(line)
        
        return '\n'.join(fixed_lines)
