"""
ImportManager for import requirement analysis with framework knowledge.

This module implements import detection that cross-references existing class-level imports,
prevents import shadowing, and maintains static knowledge of framework methods.
"""

import re
from typing import List, Dict, Set, Optional
from loguru import logger

from ..models import (
    ImportAnalysisResult,
    ImportIssue,
    FrameworkMethodUsage,
    MethodSignature,
    StaticKnowledgeBase,
)


class ImportManager:
    """
    Manages import requirement analysis with framework knowledge and shadowing prevention.
    
    This class analyzes Java method bodies to identify required imports, cross-references
    against existing class-level imports to prevent redundancy, and maintains static
    knowledge of framework methods and their return types.
    """
    
    def __init__(self):
        """Initialize ImportManager with static knowledge base."""
        self.knowledge_base = self._build_static_knowledge_base()
        logger.debug("ImportManager initialized with framework knowledge base")
    
    def analyze_imports(self, method_body: str, existing_class_imports: List[str]) -> ImportAnalysisResult:
        """
        Analyze method body for import requirements with framework knowledge.
        
        Args:
            method_body: The Java method body to analyze
            existing_class_imports: List of imports already present at class level
            
        Returns:
            ImportAnalysisResult containing required imports, missing imports, and framework usages
        """
        logger.debug(f"Analyzing imports for method body with {len(existing_class_imports)} existing imports")
        
        # Convert existing imports to set for faster lookup
        existing_imports_set = set(existing_class_imports)
        
        # Detect all required imports
        required_imports = self._detect_required_imports(method_body)
        
        # Detect framework method usages
        framework_usages = self._detect_framework_usages(method_body)
        
        # Add framework-specific imports
        for usage in framework_usages:
            required_imports.update(usage.required_imports)
        
        # Identify missing imports (not in existing class imports)
        missing_imports = [imp for imp in required_imports if imp not in existing_imports_set]
        
        # Detect import issues
        import_issues = self._detect_import_issues(method_body, existing_class_imports, framework_usages)
        
        result = ImportAnalysisResult(
            required_imports=list(required_imports),
            missing_imports=missing_imports,
            import_issues=import_issues,
            framework_usages=framework_usages
        )
        
        logger.debug(f"Import analysis complete: {len(missing_imports)} missing imports, {len(import_issues)} issues")
        return result
    
    def get_framework_knowledge(self) -> StaticKnowledgeBase:
        """Get the static knowledge base for framework methods."""
        return self.knowledge_base
    
    def _build_static_knowledge_base(self) -> StaticKnowledgeBase:
        """Build the static knowledge base for framework methods and classes."""
        
        # CobolMath methods with their signatures and return types
        cobol_math_methods = {
            "add": MethodSignature(
                method_name="add",
                return_type="BigDecimal",
                parameters=["BigDecimal", "BigDecimal"],
                required_imports=["java.math.BigDecimal"]
            ),
            "subtract": MethodSignature(
                method_name="subtract", 
                return_type="BigDecimal",
                parameters=["BigDecimal", "BigDecimal"],
                required_imports=["java.math.BigDecimal"]
            ),
            "multiply": MethodSignature(
                method_name="multiply",
                return_type="BigDecimal", 
                parameters=["BigDecimal", "BigDecimal"],
                required_imports=["java.math.BigDecimal"]
            ),
            "divide": MethodSignature(
                method_name="divide",
                return_type="BigDecimal",
                parameters=["BigDecimal", "BigDecimal", "RoundingMode"],
                required_imports=["java.math.BigDecimal", "java.math.RoundingMode"]
            ),
            "compute": MethodSignature(
                method_name="compute",
                return_type="BigDecimal",
                parameters=["String", "BigDecimal[]", "RoundingMode"],
                required_imports=["java.math.BigDecimal", "java.math.RoundingMode"]
            )
        }
        
        # DataSerializationUtils methods
        data_serialization_methods = {
            "serialize": MethodSignature(
                method_name="serialize",
                return_type="String",
                parameters=["Object"],
                required_imports=[]
            ),
            "deserialize": MethodSignature(
                method_name="deserialize",
                return_type="Object",
                parameters=["String", "Class"],
                required_imports=[]
            )
        }
        
        # Framework class imports
        framework_class_imports = {
            "ICobolProgram": ["com.cobol.framework.ICobolProgram"],
            "CobolMath": ["com.cobol.framework.CobolMath"],
            "DataSerializationUtils": ["com.cobol.framework.DataSerializationUtils"],
            "BigDecimal": ["java.math.BigDecimal"],
            "RoundingMode": ["java.math.RoundingMode"],
            "Properties": ["java.util.Properties"],
            "List": ["java.util.List"],
            "Map": ["java.util.Map"],
            "Set": ["java.util.Set"],
            "ArrayList": ["java.util.ArrayList"],
            "HashMap": ["java.util.HashMap"],
            "HashSet": ["java.util.HashSet"]
        }
        
        return StaticKnowledgeBase(
            cobol_math_methods=cobol_math_methods,
            data_serialization_methods=data_serialization_methods,
            framework_class_imports=framework_class_imports
        )
    
    def _detect_required_imports(self, method_body: str) -> Set[str]:
        """Detect all required imports based on method body content."""
        required_imports = set()
        
        # BigDecimal usage patterns
        if re.search(r'\bBigDecimal\b', method_body):
            required_imports.add("java.math.BigDecimal")
        
        # RoundingMode usage patterns
        if re.search(r'\bRoundingMode\b', method_body):
            required_imports.add("java.math.RoundingMode")
        
        # Collection types
        if re.search(r'\bList\b', method_body):
            required_imports.add("java.util.List")
        if re.search(r'\bMap\b', method_body):
            required_imports.add("java.util.Map")
        if re.search(r'\bSet\b', method_body):
            required_imports.add("java.util.Set")
        if re.search(r'\bArrayList\b', method_body):
            required_imports.add("java.util.ArrayList")
        if re.search(r'\bHashMap\b', method_body):
            required_imports.add("java.util.HashMap")
        if re.search(r'\bHashSet\b', method_body):
            required_imports.add("java.util.HashSet")
        
        # Properties usage
        if re.search(r'\bProperties\b', method_body):
            required_imports.add("java.util.Properties")
        
        # Framework classes
        if re.search(r'\bICobolProgram\b', method_body):
            required_imports.add("com.cobol.framework.ICobolProgram")
        if re.search(r'\bCobolMath\b', method_body):
            required_imports.add("com.cobol.framework.CobolMath")
        if re.search(r'\bDataSerializationUtils\b', method_body):
            required_imports.add("com.cobol.framework.DataSerializationUtils")
        
        return required_imports
    
    def _detect_framework_usages(self, method_body: str) -> List[FrameworkMethodUsage]:
        """Detect framework method usages and their return types."""
        framework_usages = []
        
        # CobolMath method calls
        cobol_math_pattern = r'CobolMath\.(\w+)\s*\('
        for match in re.finditer(cobol_math_pattern, method_body):
            method_name = match.group(1)
            line_number = method_body[:match.start()].count('\n') + 1
            
            if method_name in self.knowledge_base.cobol_math_methods:
                method_sig = self.knowledge_base.cobol_math_methods[method_name]
                usage = FrameworkMethodUsage(
                    method_call=f"CobolMath.{method_name}()",
                    return_type=method_sig.return_type,
                    required_imports=method_sig.required_imports,
                    line_number=line_number
                )
                framework_usages.append(usage)
        
        # DataSerializationUtils method calls
        data_utils_pattern = r'DataSerializationUtils\.(\w+)\s*\('
        for match in re.finditer(data_utils_pattern, method_body):
            method_name = match.group(1)
            line_number = method_body[:match.start()].count('\n') + 1
            
            if method_name in self.knowledge_base.data_serialization_methods:
                method_sig = self.knowledge_base.data_serialization_methods[method_name]
                usage = FrameworkMethodUsage(
                    method_call=f"DataSerializationUtils.{method_name}()",
                    return_type=method_sig.return_type,
                    required_imports=method_sig.required_imports,
                    line_number=line_number
                )
                framework_usages.append(usage)
        
        return framework_usages
    
    def _detect_import_issues(self, method_body: str, existing_imports: List[str], 
                            framework_usages: List[FrameworkMethodUsage]) -> List[ImportIssue]:
        """Detect import-related issues including shadowing and missing imports."""
        issues = []
        
        # Check for missing BigDecimal import when RoundingMode is used
        if re.search(r'\bRoundingMode\.HALF_UP\b', method_body):
            if "java.math.RoundingMode" not in existing_imports:
                issues.append(ImportIssue(
                    issue_type="missing",
                    description="RoundingMode.HALF_UP requires java.math.RoundingMode import",
                    suggested_import="java.math.RoundingMode",
                    line_number=self._find_line_number(method_body, r'\bRoundingMode\.HALF_UP\b'),
                    severity="error"
                ))
        
        # Check for framework method usage without proper imports
        for usage in framework_usages:
            for required_import in usage.required_imports:
                if required_import not in existing_imports:
                    issues.append(ImportIssue(
                        issue_type="framework",
                        description=f"{usage.method_call} requires {required_import} import",
                        suggested_import=required_import,
                        line_number=usage.line_number,
                        severity="error"
                    ))
        
        # Check for potential shadowing issues
        self._check_shadowing_issues(method_body, existing_imports, issues)
        
        return issues
    
    def _check_shadowing_issues(self, method_body: str, existing_imports: List[str], 
                              issues: List[ImportIssue]) -> None:
        """Check for potential import shadowing issues."""
        
        # Check if BigDecimal is used but not imported (could be shadowed)
        if re.search(r'\bBigDecimal\b', method_body):
            if "java.math.BigDecimal" not in existing_imports:
                # Check if there's a potential local BigDecimal class
                if re.search(r'class\s+BigDecimal', method_body):
                    issues.append(ImportIssue(
                        issue_type="shadowing",
                        description="Local BigDecimal class may shadow java.math.BigDecimal",
                        suggested_import="java.math.BigDecimal",
                        line_number=self._find_line_number(method_body, r'\bBigDecimal\b'),
                        severity="warning"
                    ))
        
        # Check for RoundingMode shadowing
        if re.search(r'\bRoundingMode\b', method_body):
            if "java.math.RoundingMode" not in existing_imports:
                if re.search(r'enum\s+RoundingMode', method_body):
                    issues.append(ImportIssue(
                        issue_type="shadowing",
                        description="Local RoundingMode enum may shadow java.math.RoundingMode",
                        suggested_import="java.math.RoundingMode",
                        line_number=self._find_line_number(method_body, r'\bRoundingMode\b'),
                        severity="warning"
                    ))
    
    def _find_line_number(self, text: str, pattern: str) -> int:
        """Find the line number where a pattern first occurs."""
        match = re.search(pattern, text)
        if match:
            return text[:match.start()].count('\n') + 1
        return 1