"""
Complete Dependency Tracker - Validation Safeguard 2
Week 2 Day 8-9: Prevents missing imports (11% of production errors)

This safeguard ensures all used classes are properly imported:
- Extracts all class usages from code
- Detects missing imports
- Auto-adds missing import statements
- Organizes imports properly

Production Error Prevented:
5. Missing import: SampleResponse not imported but used in method signature
"""

import re
import logging
from typing import List, Dict, Set, Optional, Tuple
from dataclasses import dataclass
from .project_structure_analyzer import ProjectStructureAnalyzer, ProjectContext
from utils.system_logging import SystemLogger

logger = SystemLogger("core.validators.dependency_tracker")


@dataclass
class ClassUsage:
    """Represents usage of a class in code"""
    class_name: str
    line_number: int
    context: str  # Where it's used: "variable", "parameter", "return_type", "instantiation"
    is_imported: bool = False


@dataclass
class DependencyResult:
    """Result of dependency tracking"""
    is_complete: bool
    missing_imports: List[str]
    added_imports: List[str]
    warnings: List[str]
    original_code: str
    fixed_code: str
    
    # Standardized interface properties
    @property
    def errors_found(self) -> List[str]:
        """Errors found (all imports that were missing, including those fixed)"""
        # Return both missing and added (added were originally missing)
        return self.missing_imports + self.added_imports
    
    @property
    def fixes_applied(self) -> List[str]:
        """Fixes applied (added imports)"""
        return self.added_imports


class CompleteDependencyTracker:
    """
    Validation Safeguard 2: Complete Dependency Tracker
    
    Ensures all used classes are properly imported by:
    1. Extracting all class usages from code
    2. Extracting existing imports
    3. Finding missing imports
    4. Auto-adding missing imports
    5. Organizing imports
    """
    
    def __init__(self, analyzer: ProjectStructureAnalyzer):
        """
        Initialize with ProjectStructureAnalyzer
        
        Args:
            analyzer: ProjectStructureAnalyzer with project context
        """
        self.analyzer = analyzer
        self.context = analyzer.get_context()
        
        # Java built-in types (don't need imports)
        self.java_builtins = {
            'String', 'Integer', 'Long', 'Double', 'Float', 'Boolean',
            'Object', 'Void', 'Character', 'Byte', 'Short',
            'int', 'long', 'double', 'float', 'boolean', 'char', 'byte', 'short', 'void'
        }
        
        # Common Java collections (need java.util import)
        self.java_collections = {
            'List', 'ArrayList', 'LinkedList',
            'Set', 'HashSet', 'TreeSet',
            'Map', 'HashMap', 'TreeMap', 'LinkedHashMap',
            'Queue', 'Deque', 'Stack', 'Vector',
            'Collection', 'Collections', 'Arrays'
        }
        
        # Compile regex patterns
        self.import_pattern = re.compile(r'^import\s+([\w.]+)\s*;', re.MULTILINE)
        self.package_pattern = re.compile(r'^package\s+([\w.]+)\s*;', re.MULTILINE)
        
        # Class usage patterns
        self.class_usage_patterns = [
            # Variable declarations: Type varName
            re.compile(r'\b([A-Z][a-zA-Z0-9]*)\s+\w+\s*[=;]'),
            # Method parameters: (Type param)
            re.compile(r'\(\s*([A-Z][a-zA-Z0-9]*)\s+\w+'),
            # Return types: public Type methodName
            re.compile(r'(?:public|private|protected)\s+(?:static\s+)?([A-Z][a-zA-Z0-9]*)\s+\w+\s*\('),
            # Instantiation: new Type()
            re.compile(r'new\s+([A-Z][a-zA-Z0-9]*)\s*\('),
            # Generic types: List<Type>
            re.compile(r'<\s*([A-Z][a-zA-Z0-9]*)\s*>'),
            # Casts: (Type)
            re.compile(r'\(\s*([A-Z][a-zA-Z0-9]*)\s*\)'),
        ]
    
    def validate_and_fix(self, code: str, auto_fix: bool = True) -> DependencyResult:
        """
        Validate and optionally fix missing imports (standardized interface)
        
        Args:
            code: Java source code
            auto_fix: Whether to automatically add missing imports
            
        Returns:
            DependencyResult with missing imports and fixed code
        """
        return self.track_and_fix(code, auto_fix)
    
    def track_and_fix(self, code: str, auto_fix: bool = True) -> DependencyResult:
        """
        Track dependencies and optionally fix missing imports
        
        Args:
            code: Java source code
            auto_fix: Whether to automatically add missing imports
            
        Returns:
            DependencyResult with missing imports and fixed code
        """
        logger.info("🔍 Tracking dependencies...")
        
        warnings = []
        missing_imports = []
        added_imports = []
        fixed_code = code
        
        # Extract existing imports
        existing_imports = self._extract_existing_imports(code)
        logger.info(f"   Existing imports: {len(existing_imports)}")
        
        # Extract class usages
        used_classes = self._extract_class_usages(code)
        logger.info(f"   Classes used: {len(used_classes)}")
        
        # Find missing imports
        for class_name in used_classes:
            if not self._is_imported(class_name, existing_imports):
                # Check if it's a built-in type
                if class_name in self.java_builtins:
                    continue
                
                # Check if it's in same package (no import needed)
                if self._is_same_package(code, class_name):
                    continue
                
                # Find import path
                import_path = self._find_import_path(class_name)
                if import_path:
                    missing_imports.append(import_path)
                    logger.debug(f"      Missing: {import_path}")
                else:
                    warnings.append(f"Class '{class_name}' used but not found in project")
        
        logger.info(f"   Missing imports: {len(missing_imports)}")
        
        # Auto-fix if requested
        if auto_fix and missing_imports:
            logger.info("   🔧 Adding missing imports...")
            fixed_code = self._add_imports(code, missing_imports)
            added_imports = missing_imports
            logger.info(f"   ✅ Added {len(added_imports)} imports")
        
        is_complete = len(missing_imports) == 0 or (auto_fix and len(added_imports) > 0)
        
        return DependencyResult(
            is_complete=is_complete,
            missing_imports=missing_imports if not auto_fix else [],
            added_imports=added_imports,
            warnings=warnings,
            original_code=code,
            fixed_code=fixed_code
        )
    
    def _extract_existing_imports(self, code: str) -> Set[str]:
        """Extract all existing import statements"""
        imports = set()
        
        for match in self.import_pattern.finditer(code):
            import_path = match.group(1)
            # Extract class name from import path
            class_name = import_path.split('.')[-1]
            imports.add(class_name)
        
        return imports
    
    def _extract_class_usages(self, code: str) -> Set[str]:
        """Extract all class names used in code"""
        used_classes = set()
        
        # Remove comments and strings to avoid false positives
        code_cleaned = self._remove_comments_and_strings(code)
        
        # Apply all patterns
        for pattern in self.class_usage_patterns:
            for match in pattern.finditer(code_cleaned):
                class_name = match.group(1)
                # Only add if it looks like a class name (starts with uppercase)
                if class_name and class_name[0].isupper():
                    used_classes.add(class_name)
        
        return used_classes
    
    def _remove_comments_and_strings(self, code: str) -> str:
        """Remove comments and string literals to avoid false positives"""
        # Remove single-line comments
        code = re.sub(r'//.*?$', '', code, flags=re.MULTILINE)
        
        # Remove multi-line comments
        code = re.sub(r'/\*.*?\*/', '', code, flags=re.DOTALL)
        
        # Remove string literals
        code = re.sub(r'"[^"]*"', '""', code)
        code = re.sub(r"'[^']*'", "''", code)
        
        return code
    
    def _is_imported(self, class_name: str, existing_imports: Set[str]) -> bool:
        """Check if class is already imported"""
        return class_name in existing_imports
    
    def _is_same_package(self, code: str, class_name: str) -> bool:
        """Check if class is in same package (no import needed)"""
        # Extract package from code
        package_match = self.package_pattern.search(code)
        if not package_match:
            return False
        
        code_package = package_match.group(1)
        
        # Find class in project
        class_info = self.context.get_class(class_name)
        if class_info:
            return class_info.package == code_package
        
        return False
    
    def _find_import_path(self, class_name: str) -> Optional[str]:
        """Find import path for a class"""
        # Check if it's a Java collection
        if class_name in self.java_collections:
            return f"java.util.{class_name}"
        
        # Look up in project context
        import_path = self.context.get_import_path(class_name)
        if import_path:
            return import_path
        
        return None
    
    def _add_imports(self, code: str, imports_to_add: List[str]) -> str:
        """Add missing imports to code"""
        # Find where to insert imports
        lines = code.split('\n')
        
        # Find package declaration
        package_line = -1
        for i, line in enumerate(lines):
            if line.strip().startswith('package '):
                package_line = i
                break
        
        # Find existing imports section
        first_import_line = -1
        last_import_line = -1
        for i, line in enumerate(lines):
            if line.strip().startswith('import '):
                if first_import_line == -1:
                    first_import_line = i
                last_import_line = i
        
        # Determine insertion point
        if last_import_line != -1:
            # Insert after last import
            insert_line = last_import_line + 1
        elif package_line != -1:
            # Insert after package declaration
            insert_line = package_line + 1
            # Add blank line after package
            if insert_line < len(lines) and lines[insert_line].strip():
                lines.insert(insert_line, '')
                insert_line += 1
        else:
            # Insert at beginning
            insert_line = 0
        
        # Sort imports
        imports_to_add = sorted(set(imports_to_add))
        
        # Create import statements
        import_statements = [f"import {imp};" for imp in imports_to_add]
        
        # Insert imports
        for i, import_stmt in enumerate(import_statements):
            lines.insert(insert_line + i, import_stmt)
        
        return '\n'.join(lines)
    
    def get_all_dependencies(self, code: str) -> Dict[str, List[str]]:
        """
        Get all dependencies (imports) for code
        
        Returns:
            Dict with 'existing', 'missing', 'all' lists
        """
        existing_imports = list(self._extract_existing_imports(code))
        used_classes = list(self._extract_class_usages(code))
        
        missing = []
        for class_name in used_classes:
            if not self._is_imported(class_name, set(existing_imports)):
                if class_name not in self.java_builtins:
                    import_path = self._find_import_path(class_name)
                    if import_path:
                        missing.append(import_path)
        
        return {
            'existing': existing_imports,
            'used_classes': used_classes,
            'missing': missing,
            'all': existing_imports + missing
        }


# Example usage
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    from project_structure_analyzer import ProjectStructureAnalyzer
    
    # Create analyzer and register classes
    analyzer = ProjectStructureAnalyzer()
    
    # Register classes
    analyzer.analyze_generated_code("""
package com.company.shared.model;
import java.math.BigDecimal;
public class SampleRequest {
    private BigDecimal value1;
    public BigDecimal getValue1() { return value1; }
}
""", "com.company.shared.model", "SampleRequest")
    
    analyzer.analyze_generated_code("""
package com.company.shared.model;
import java.math.BigDecimal;
public class SampleResponse {
    private BigDecimal result;
    public BigDecimal getResult() { return result; }
}
""", "com.company.shared.model", "SampleResponse")
    
    # Create tracker
    tracker = CompleteDependencyTracker(analyzer)
    
    # Test with missing import (production error scenario)
    code_with_missing_import = """
package com.company.maindriver.service;

import com.company.shared.model.SampleRequest;
from utils.system_logging import SystemLogger
// ❌ Missing: import com.company.shared.model.SampleResponse;

public class MainDriverService {
    
    public void displayOperationOutcome(String operationLabel, SampleResponse response) {
        System.out.println("Result: " + response.getResult());
    }
    
    public SampleResponse processRequest(SampleRequest request) {
        return new SampleResponse();
    }
}
"""
    
    print("\n" + "=" * 80)
    print("Testing Complete Dependency Tracker")
    print("=" * 80)
    
    # Track and fix
    result = tracker.track_and_fix(code_with_missing_import, auto_fix=True)
    
    print(f"\nDependency Tracking Result:")
    print(f"  Complete: {result.is_complete}")
    print(f"  Missing imports: {len(result.missing_imports)}")
    print(f"  Added imports: {len(result.added_imports)}")
    
    if result.added_imports:
        print(f"\nImports Added:")
        for imp in result.added_imports:
            print(f"  + import {imp};")
    
    print(f"\nFixed Code:")
    print(result.fixed_code)
