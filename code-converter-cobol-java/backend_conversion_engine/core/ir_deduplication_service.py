"""
IR Deduplication Service

Cleans up duplicate entities, fields, methods, and imports in the IR before
passing to Blueprint Service.  Prevents duplicate field declarations that
cause compilation errors.

Canonical location: core/ir_deduplication_service.py
(Copied from augmentation_files_to_copy staging area)
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Any, Set
from utils.path_utils import safe_mkdir, safe_open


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
        """Load IR, deduplicate entities, and return cleaned IR."""
        self.logger.info(f"Starting IR deduplication: {ir_path}")
        with open(ir_path, 'r', encoding='utf-8') as f:
            ir_data = json.load(f)
        return self.deduplicate_ir_data(ir_data, source=ir_path)

    def deduplicate_ir_data(self, ir_data: Dict[str, Any],
                            source=None) -> Dict[str, Any]:
        """Deduplicate an IR data dictionary."""
        self.stats = {k: 0 for k in self.stats}

        if 'data_model' in ir_data and 'classes' in ir_data['data_model']:
            ir_data['data_model']['classes'] = self._deduplicate_classes(
                ir_data['data_model']['classes'])

        total = sum(self.stats.values())
        if total > 0:
            ctx = f" ({source})" if source else ""
            self.logger.warning(f"Removed {total} duplicates from IR{ctx}: "
                                f"fields={self.stats['duplicate_fields']}, "
                                f"methods={self.stats['duplicate_methods']}, "
                                f"imports={self.stats['duplicate_imports']}, "
                                f"classes={self.stats['duplicate_classes']}")
        return ir_data

    # ------------------------------------------------------------------
    def _deduplicate_classes(self, classes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen: Set[str] = set()
        out = []
        for cls in classes:
            key = cls.get('name', '').lower()
            if key in seen:
                self.stats['duplicate_classes'] += 1
                continue
            seen.add(key)
            if 'fields' in cls:
                cls['fields'] = self._deduplicate_fields(cls['fields'], cls.get('name'))
            if 'methods' in cls:
                cls['methods'] = self._deduplicate_methods(cls['methods'], cls.get('name'))
            if 'metadata' in cls and 'imports' in cls['metadata']:
                cls['metadata']['imports'] = self._deduplicate_imports(
                    cls['metadata']['imports'], cls.get('name'))
            out.append(cls)
        return out

    def _deduplicate_fields(self, fields: List[Dict[str, Any]], class_name: str = None) -> List[Dict[str, Any]]:
        seen: Set[str] = set()
        out = []
        for f in fields:
            key = f.get('name', '').lower()
            if key in seen:
                self.stats['duplicate_fields'] += 1
                continue
            seen.add(key)
            out.append(f)
        return out

    def _deduplicate_methods(self, methods: List[Dict[str, Any]], class_name: str = None) -> List[Dict[str, Any]]:
        seen: Set[str] = set()
        out = []
        for m in methods:
            name = m.get('name', '').lower()
            ptypes = [p.get('type', '').lower() for p in m.get('parameters', [])]
            sig = f"{name}({','.join(ptypes)})"
            if sig in seen:
                self.stats['duplicate_methods'] += 1
                continue
            seen.add(sig)
            out.append(m)
        return out

    def _deduplicate_imports(self, imports: List[Dict[str, Any]], class_name: str = None) -> List[Dict[str, Any]]:
        seen: Set[str] = set()
        out = []
        for imp in imports:
            key = imp.get('name', '')
            if key in seen:
                self.stats['duplicate_imports'] += 1
                continue
            seen.add(key)
            out.append(imp)
        return out

    def save_deduplicated_ir(self, ir_data: Dict[str, Any], output_path: Path) -> None:
        safe_mkdir(output_path.parent)
        with safe_open(output_path, 'w') as f:
            json.dump(ir_data, f, indent=2, ensure_ascii=False)
