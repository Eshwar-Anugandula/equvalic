"""
IR Deduplication Service

Cleans up duplicate entities, fields, methods, and imports in the IR before passing to Blueprint Service.
This prevents issues like duplicate field declarations that cause compilation errors.
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Any, Set


class IRDeduplicationService:
    """Service to deduplicate IR entities, fields, methods, and imports."""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.stats = {
            'duplicate_fields': 0,
            'duplicate_methods': 0,
            'duplicate_imports': 0,
            'duplicate_classes': 0
        }
    
    def deduplicate_ir(self, ir_path: Path) -> Dict[str, Any]:
        """
        Load IR, deduplicate entities, and return cleaned IR.
        
        Args:
            ir_path: Path to IR JSON file
            
        Returns:
            Deduplicated IR dictionary
        """
        self.logger.info(f"🧹 Starting IR deduplication: {ir_path}")
        
        # Load IR
        with open(ir_path, 'r', encoding='utf-8') as f:
            ir_data = json.load(f)
        
        return self.deduplicate_ir_data(ir_data, source=ir_path)

    def deduplicate_ir_data(
        self,
        ir_data: Dict[str, Any],
        source: Path | str = None
    ) -> Dict[str, Any]:
        """
        Deduplicate an IR data dictionary.
        
        Args:
            ir_data: IR data dictionary to deduplicate
            source: Optional source identifier for logging
        """
        # Reset stats
        self.stats = {
            'duplicate_fields': 0,
            'duplicate_methods': 0,
            'duplicate_imports': 0,
            'duplicate_classes': 0
        }
        
        # Deduplicate data model classes
        if 'data_model' in ir_data and 'classes' in ir_data['data_model']:
            ir_data['data_model']['classes'] = self._deduplicate_classes(
                ir_data['data_model']['classes']
            )
        
        # Log results
        total_duplicates = sum(self.stats.values())
        if total_duplicates > 0:
            context = f" ({source})" if source else ""
            self.logger.warning(f"⚠️ Removed {total_duplicates} duplicates from IR{context}:")
            self.logger.warning(f"   - Fields: {self.stats['duplicate_fields']}")
            self.logger.warning(f"   - Methods: {self.stats['duplicate_methods']}")
            self.logger.warning(f"   - Imports: {self.stats['duplicate_imports']}")
            self.logger.warning(f"   - Classes: {self.stats['duplicate_classes']}")
        else:
            self.logger.info("✅ No duplicates found in IR" + (f" ({source})" if source else ""))
        
        return ir_data
    
    def _deduplicate_classes(self, classes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Deduplicate classes by name (case-insensitive)."""
        seen_names: Set[str] = set()
        deduplicated = []
        
        for cls in classes:
            class_name = cls.get('name', '').lower()
            
            if class_name in seen_names:
                self.stats['duplicate_classes'] += 1
                self.logger.warning(f"   Removing duplicate class: {cls.get('name')}")
                continue
            
            seen_names.add(class_name)
            
            # Deduplicate fields within class
            if 'fields' in cls:
                cls['fields'] = self._deduplicate_fields(cls['fields'], cls.get('name'))
            
            # Deduplicate methods within class
            if 'methods' in cls:
                cls['methods'] = self._deduplicate_methods(cls['methods'], cls.get('name'))
            
            # Deduplicate imports within class metadata
            if 'metadata' in cls and 'imports' in cls['metadata']:
                cls['metadata']['imports'] = self._deduplicate_imports(
                    cls['metadata']['imports'], 
                    cls.get('name')
                )
            
            deduplicated.append(cls)
        
        return deduplicated
    
    def _deduplicate_fields(self, fields: List[Dict[str, Any]], class_name: str = None) -> List[Dict[str, Any]]:
        """
        Deduplicate fields by name (case-insensitive).
        Keep first occurrence, remove subsequent duplicates.
        """
        seen_names: Set[str] = set()
        deduplicated = []
        
        for field in fields:
            field_name = field.get('name', '').lower()
            
            if field_name in seen_names:
                self.stats['duplicate_fields'] += 1
                context = f" in {class_name}" if class_name else ""
                self.logger.warning(f"   Removing duplicate field: {field.get('name')}{context}")
                continue
            
            seen_names.add(field_name)
            deduplicated.append(field)
        
        return deduplicated
    
    def _deduplicate_methods(self, methods: List[Dict[str, Any]], class_name: str = None) -> List[Dict[str, Any]]:
        """
        Deduplicate methods by name and signature (case-insensitive).
        Keep first occurrence, remove subsequent duplicates.
        """
        seen_signatures: Set[str] = set()
        deduplicated = []
        
        for method in methods:
            method_name = method.get('name', '').lower()
            
            # Create signature: name + parameter types
            param_types = []
            for param in method.get('parameters', []):
                param_types.append(param.get('type', '').lower())
            signature = f"{method_name}({','.join(param_types)})"
            
            if signature in seen_signatures:
                self.stats['duplicate_methods'] += 1
                context = f" in {class_name}" if class_name else ""
                self.logger.warning(f"   Removing duplicate method: {method.get('name')}{context}")
                continue
            
            seen_signatures.add(signature)
            deduplicated.append(method)
        
        return deduplicated
    
    def _deduplicate_imports(self, imports: List[Dict[str, Any]], class_name: str = None) -> List[Dict[str, Any]]:
        """
        Deduplicate imports by name.
        Keep first occurrence, remove subsequent duplicates.
        """
        seen_names: Set[str] = set()
        deduplicated = []
        
        for imp in imports:
            import_name = imp.get('name', '')
            
            if import_name in seen_names:
                self.stats['duplicate_imports'] += 1
                context = f" in {class_name}" if class_name else ""
                self.logger.warning(f"   Removing duplicate import: {import_name}{context}")
                continue
            
            seen_names.add(import_name)
            deduplicated.append(imp)
        
        return deduplicated
    
    def save_deduplicated_ir(self, ir_data: Dict[str, Any], output_path: Path) -> None:
        """Save deduplicated IR to file."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(ir_data, f, indent=2, ensure_ascii=False)
        
        self.logger.info(f"✅ Saved deduplicated IR to: {output_path}")
