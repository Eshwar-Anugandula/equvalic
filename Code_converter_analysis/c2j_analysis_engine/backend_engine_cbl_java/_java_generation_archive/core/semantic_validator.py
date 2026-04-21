"""
Semantic Validator
Validates generated code against blueprint and symbol registry to detect semantic drift.
Implements Guardrail 1 from the strategy.
"""

import re
from typing import Dict, Any, List, Set, Tuple
from dataclasses import dataclass

from core.symbol_registry import SymbolRegistry
from core.sanitization_config import get_config


@dataclass
class SemanticValidationResult:
    """Result of semantic validation"""
    is_valid: bool
    invented_symbols: List[str]
    hallucinated_symbols: List[str]
    unknown_packages: List[str]
    warnings: List[str]
    errors: List[str]
    
    @property
    def invention_count(self) -> int:
        return len(self.invented_symbols)
    
    @property
    def hallucination_count(self) -> int:
        return len(self.hallucinated_symbols)


class SemanticValidator:
    """Validates semantic correctness of generated code"""
    
    def __init__(self, symbol_registry: SymbolRegistry):
        self.registry = symbol_registry
        self.config = get_config()
    
    def validate_code(self, code: str, file_path: str = "") -> SemanticValidationResult:
        """
        Validate generated code for semantic correctness.
        
        Returns:
            SemanticValidationResult with validation details
        """
        invented_symbols = []
        hallucinated_symbols = []
        unknown_packages = []
        warnings = []
        errors = []
        
        # Extract symbols from code
        class_name = self._extract_class_name(code)
        imported_classes = self._extract_imported_classes(code)
        imported_packages = self._extract_imported_packages(code)
        referenced_types = self._extract_referenced_types(code)
        
        # Validate class name
        if class_name and not self.registry.contains_symbol(class_name):
            if self._is_fixable_by_pattern(class_name):
                invented_symbols.append(class_name)
                warnings.append(f"Class name '{class_name}' not in registry but fixable by pattern")
            else:
                hallucinated_symbols.append(class_name)
                errors.append(f"Class name '{class_name}' not in registry and not fixable")
        
        # Validate imported classes
        for imported_class in imported_classes:
            if not self.registry.contains_symbol(imported_class):
                if self._is_fixable_by_pattern(imported_class):
                    invented_symbols.append(imported_class)
                    warnings.append(f"Imported class '{imported_class}' not in registry but fixable")
                else:
                    hallucinated_symbols.append(imported_class)
                    errors.append(f"Imported class '{imported_class}' not in registry and not fixable")
        
        # Validate packages
        for package in imported_packages:
            if not self.registry.contains_package(package):
                unknown_packages.append(package)
                warnings.append(f"Package '{package}' not in registry")
        
        # Check thresholds
        max_invented = self.config.get("max_invented_symbols", 5)
        max_hallucinated = self.config.get("max_hallucinated_symbols", 0)
        
        is_valid = True
        
        if len(invented_symbols) > max_invented:
            is_valid = False
            errors.append(
                f"Too many invented symbols: {len(invented_symbols)} > {max_invented}"
            )
        
        if len(hallucinated_symbols) > max_hallucinated:
            is_valid = False
            errors.append(
                f"Hallucinated symbols detected: {len(hallucinated_symbols)} > {max_hallucinated}"
            )
        
        return SemanticValidationResult(
            is_valid=is_valid,
            invented_symbols=list(set(invented_symbols)),
            hallucinated_symbols=list(set(hallucinated_symbols)),
            unknown_packages=list(set(unknown_packages)),
            warnings=warnings,
            errors=errors
        )
    
    def _extract_class_name(self, code: str) -> str:
        """Extract class name from code"""
        match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
        return match.group(1) if match else ""
    
    def _extract_imported_classes(self, code: str) -> List[str]:
        """Extract imported class names from code"""
        classes = []
        for match in re.finditer(r'import\s+[\w.]+\.(\w+)\s*;', code):
            classes.append(match.group(1))
        return classes
    
    def _extract_imported_packages(self, code: str) -> List[str]:
        """Extract imported package names from code"""
        packages = []
        for match in re.finditer(r'import\s+([\w.]+)\.\w+\s*;', code):
            packages.append(match.group(1))
        return packages
    
    def _extract_referenced_types(self, code: str) -> List[str]:
        """Extract type references from code (method signatures, variables)"""
        types = []
        
        # Method return types: public Type methodName(
        for match in re.finditer(r'public\s+(\w+)\s+\w+\s*\(', code):
            type_name = match.group(1)
            if type_name not in ['void', 'static', 'final', 'abstract']:
                types.append(type_name)
        
        # Variable declarations: Type varName =
        for match in re.finditer(r'\b(\w+)\s+\w+\s*=', code):
            type_name = match.group(1)
            if type_name[0].isupper():  # Likely a type (starts with capital)
                types.append(type_name)
        
        return types
    
    def _is_fixable_by_pattern(self, symbol: str) -> bool:
        """Check if symbol can be fixed by pattern matching"""
        # Common Java class suffixes that can be fixed
        fixable_suffixes = [
            'service', 'record', 'storage', 'repository', 'controller',
            'request', 'response', 'config', 'util', 'helper', 'manager',
            'handler', 'processor', 'validator', 'converter', 'mapper',
            'factory', 'builder', 'provider', 'adapter', 'decorator'
        ]
        
        symbol_lower = symbol.lower()
        return any(symbol_lower.endswith(suffix) for suffix in fixable_suffixes)
    
    def should_fail_fast(self, result: SemanticValidationResult) -> bool:
        """Determine if validation should fail fast based on config"""
        fail_fast_mode = self.config.get("fail_fast_mode", "warn")
        
        if fail_fast_mode == "ignore":
            return False
        elif fail_fast_mode == "warn":
            return False  # Just warn, don't fail
        elif fail_fast_mode == "fail":
            return not result.is_valid
        
        return False
