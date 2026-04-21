"""
Data Serialization Service
--------------------------

Wraps DataSerializationGenerator with IDEMPOTENT INJECTION pattern.
Instead of overwriting files, the service:
1. Scans existing .java files for methods
2. Appends only missing serialization logic
3. Preserves @TypeConsistency annotations and BigDecimal casting patches

This prevents Gate C/D fixes from being overwritten during Tier 2 generation.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Dict, Any, List, Set, Optional

from core.data_serialization_generator import DataSerializationGenerator

from utils.path_utils import safe_mkdir, safe_write_text

try:
    from core.StaticDataLifter import StaticDataLifter
except ImportError:
    StaticDataLifter = None

logger = logging.getLogger(__name__)


class DataSerializationService:
    """Service facade for generating DAO + serialization helpers with idempotent injection."""

    def __init__(self):
        self.logger = logger
        
        # Patterns to detect existing methods
        self.method_patterns = {
            'loadFromBytes': r'public\s+\w+\s+loadFromBytes\s*\(',
            'saveToBytes': r'public\s+byte\[\]\s+saveToBytes\s*\(',
            'loadFromFile': r'public\s+\w+\s+loadFromFile\s*\(',
            'saveToFile': r'public\s+void\s+saveToFile\s*\(',
        }
        
        # Patterns to detect Gate C/D patches that must be preserved
        self.preservation_patterns = {
            'type_consistency': r'@TypeConsistency',
            'bigdecimal_cast': r'\.toPlainString\(\)|new\s+BigDecimal\(',
            'string_valueof': r'String\.valueOf\(',
            'gate_d_fix': r'//\s*Gate\s+D\s+fix',
            'gate_c_fix': r'//\s*Gate\s+C\s+fix',
        }

    def generate_serialization_layer(
        self,
        ir_path: Path,
        blueprint_path: Path,
        java_code_dir: Path,
    ) -> Dict[str, Any]:
        """
        Generate DAO classes + serialization helpers with IDEMPOTENT INJECTION.
        
        IDEMPOTENT INJECTION STRATEGY:
        1. Check if target file exists
        2. If exists: Scan for existing methods
        3. Generate only missing methods
        4. Preserve all Gate C/D patches (@TypeConsistency, BigDecimal casts)
        5. Append new methods without overwriting existing code
        
        Args:
            ir_path: Path to IR.json
            blueprint_path: path to blueprint.json (for base_package)
            java_code_dir: directory pointing to src/main/java
        """
        if not ir_path.exists():
            self.logger.error(f"IR path does not exist: {ir_path}")
            return {"success": False, "generated_files": []}
        
        # Blueprint may be None in Tier 2 (already loaded in orchestrator)
        if blueprint_path and not blueprint_path.exists():
            self.logger.warning(f"Blueprint path does not exist: {blueprint_path}, using defaults")
            blueprint = {"base_package": "com.company.cobol", "entities": [], "config_classes": []}
        elif blueprint_path:
            with open(blueprint_path, "r", encoding="utf-8") as f:
                blueprint = json.load(f)
        else:
            # Blueprint not provided, use defaults
            blueprint = {"base_package": "com.company.cobol", "entities": [], "config_classes": []}

        with open(ir_path, "r", encoding="utf-8") as f:
            ir_program = json.load(f)

        base_package = blueprint.get("base_package", "com.company.cobol")

        # Detect static data patterns (REDEFINES + VALUE) and lift them before DAO generation
        detected_config = self._detect_static_patterns(ir_program)
        blueprint_config = blueprint.get("config_classes", [])
        merged_config = blueprint_config + detected_config

        if detected_config:
            self.logger.info(
                f"Auto-detected {len(detected_config)} static data pattern(s): {[c.get('name') for c in detected_config]}"
            )

        static_generated = []
        skip_records: Set[str] = set()
        if merged_config:
            self.logger.info(
                f"Lifting static data for {len(merged_config)} config class(es) before DAO generation"
            )
            lifter = StaticDataLifter(java_code_dir)
            static_generated = lifter.lift_static_data(
                ir_data=ir_program,
                config_classes=merged_config,
                package_name=base_package
            )
            self.logger.info(
                f"Generated {len(static_generated)} static data loader class(es): {static_generated}"
            )
            
            # Skip DAO generation for the container + redefining record
            records_by_name = {r["name"]: r for r in ir_program.get("data_model", {}).get("records", [])}
            for cfg in merged_config:
                container = cfg.get("mapped_from_ir_record") or cfg.get("name")
                skip_records.add(container)
                redef = self._find_redefining_record(container, records_by_name)
                if redef:
                    skip_records.add(redef.get("name"))
            
            if skip_records:
                self.logger.info(
                    f"Skipping DAO generation for {len(skip_records)} static record(s): {skip_records}"
                )

        # Filter out static records before DAO generation
        if skip_records:
            records = ir_program.get("data_model", {}).get("records", [])
            original_count = len(records)
            filtered = [r for r in records if r.get("name") not in skip_records]
            ir_program.setdefault("data_model", {})["records"] = filtered
            self.logger.info(
                f"Filtered records: {original_count} -> {len(filtered)} (removed {len(skip_records)} static records)"
            )

        # ═══════════════════════════════════════════════════════════════════════
        # IDEMPOTENT INJECTION: Generate with method scanning
        # ═══════════════════════════════════════════════════════════════════════
        generator = DataSerializationGenerator(base_package)
        
        # Generate new code (in memory, not written yet)
        generated_files_new = generator.generate(ir_program, java_code_dir, blueprint)
        
        # Apply idempotent injection for each generated file
        generated_files_final = {}
        injection_stats = {
            'files_created': 0,
            'files_augmented': 0,
            'methods_added': 0,
            'methods_preserved': 0,
            'patches_preserved': 0
        }
        
        for file_path_str, new_code in generated_files_new.items():
            file_path = Path(file_path_str)
            
            if file_path.exists():
                # File exists - apply idempotent injection
                self.logger.debug(f"Applying idempotent injection to existing file: {file_path.name}")
                
                final_code, stats = self._apply_idempotent_injection(
                    existing_file=file_path,
                    new_code=new_code
                )
                
                # Update statistics
                injection_stats['files_augmented'] += 1
                injection_stats['methods_added'] += stats['methods_added']
                injection_stats['methods_preserved'] += stats['methods_preserved']
                injection_stats['patches_preserved'] += stats['patches_preserved']
                
                # Write augmented code
                safe_write_text(file_path, final_code)
                generated_files_final[file_path_str] = final_code
                
                self.logger.info(
                    f"✓ Augmented {file_path.name}: "
                    f"+{stats['methods_added']} methods, "
                    f"preserved {stats['methods_preserved']} methods, "
                    f"{stats['patches_preserved']} patches"
                )
            else:
                # File doesn't exist - create new
                safe_mkdir(file_path.parent)
                safe_write_text(file_path, new_code)
                generated_files_final[file_path_str] = new_code
                injection_stats['files_created'] += 1
                
                self.logger.debug(f"Created new file: {file_path.name}")
        
        # Log summary
        self.logger.info(
            f"Idempotent injection complete: "
            f"{injection_stats['files_created']} created, "
            f"{injection_stats['files_augmented']} augmented, "
            f"{injection_stats['methods_added']} methods added, "
            f"{injection_stats['patches_preserved']} patches preserved"
        )

        return {
            "success": True,
            "generated_files": list(generated_files_final.keys()) + static_generated,
            "injection_stats": injection_stats
        }

    # ═══════════════════════════════════════════════════════════════════════════
    # IDEMPOTENT INJECTION METHODS
    # ═══════════════════════════════════════════════════════════════════════════
    
    def _apply_idempotent_injection(
        self,
        existing_file: Path,
        new_code: str
    ) -> tuple[str, Dict[str, int]]:
        """
        Apply idempotent injection: scan existing file, add only missing methods.
        
        Strategy:
        1. Parse existing file to extract methods and patches
        2. Parse new code to extract methods
        3. Identify missing methods
        4. Inject missing methods before closing brace
        5. Preserve all existing code and patches
        
        Returns:
            (augmented_code, statistics)
        """
        stats = {
            'methods_added': 0,
            'methods_preserved': 0,
            'patches_preserved': 0
        }
        
        try:
            # Read existing file
            with open(existing_file, 'r', encoding='utf-8') as f:
                existing_code = f.read()
            
            # Scan existing file for methods and patches
            existing_methods = self._extract_methods(existing_code)
            existing_patches = self._detect_patches(existing_code)
            
            stats['methods_preserved'] = len(existing_methods)
            stats['patches_preserved'] = len(existing_patches)
            
            # Extract methods from new code
            new_methods = self._extract_methods(new_code)
            
            # Identify missing methods
            missing_methods = {}
            for method_name, method_code in new_methods.items():
                if method_name not in existing_methods:
                    missing_methods[method_name] = method_code
                    stats['methods_added'] += 1
            
            # If no missing methods, return existing code unchanged
            if not missing_methods:
                self.logger.debug(f"No missing methods in {existing_file.name}, preserving as-is")
                return existing_code, stats
            
            # Inject missing methods before closing brace
            augmented_code = self._inject_methods(existing_code, missing_methods)
            
            return augmented_code, stats
            
        except Exception as e:
            self.logger.error(f"Idempotent injection failed for {existing_file}: {e}")
            # On error, return existing code unchanged (safe fallback)
            return existing_code if 'existing_code' in locals() else new_code, stats
    
    def _extract_methods(self, java_code: str) -> Dict[str, str]:
        """
        Extract method signatures and bodies from Java code.
        
        Returns:
            Dictionary mapping method names to full method code
        """
        methods = {}
        
        # Pattern to match method declarations
        # Matches: public/private/protected [static] ReturnType methodName(params) { ... }
        method_pattern = r'((?:public|private|protected)\s+(?:static\s+)?[\w<>\[\]]+\s+(\w+)\s*\([^)]*\)\s*(?:throws\s+[\w\s,]+)?\s*\{)'
        
        matches = list(re.finditer(method_pattern, java_code))
        
        for i, match in enumerate(matches):
            method_signature = match.group(1)
            method_name = match.group(2)
            start_pos = match.start()
            
            # Find matching closing brace
            brace_count = 1
            pos = match.end()
            while pos < len(java_code) and brace_count > 0:
                if java_code[pos] == '{':
                    brace_count += 1
                elif java_code[pos] == '}':
                    brace_count -= 1
                pos += 1
            
            if brace_count == 0:
                # Extract full method including signature and body
                method_code = java_code[start_pos:pos]
                methods[method_name] = method_code
        
        return methods
    
    def _detect_patches(self, java_code: str) -> List[str]:
        """
        Detect Gate C/D patches that must be preserved.
        
        Returns:
            List of patch types found
        """
        patches_found = []
        
        for patch_type, pattern in self.preservation_patterns.items():
            if re.search(pattern, java_code):
                patches_found.append(patch_type)
        
        return patches_found
    
    def _inject_methods(self, existing_code: str, missing_methods: Dict[str, str]) -> str:
        """
        Inject missing methods into existing code before the closing brace.
        
        Strategy:
        1. Find the last closing brace of the class
        2. Insert missing methods before it
        3. Maintain proper indentation
        """
        # Find the last closing brace (class closing brace)
        last_brace_pos = existing_code.rfind('}')
        
        if last_brace_pos == -1:
            self.logger.error("Could not find closing brace in existing code")
            return existing_code
        
        # Build injection block
        injection_lines = [
            "",
            "    // ═══════════════════════════════════════════════════════════════════════",
            "    // IDEMPOTENT INJECTION: Methods added by DataSerializationService",
            "    // ═══════════════════════════════════════════════════════════════════════",
            ""
        ]
        
        for method_name, method_code in missing_methods.items():
            # Add method with proper indentation
            indented_method = self._indent_method(method_code, 4)
            injection_lines.append(indented_method)
            injection_lines.append("")  # Blank line between methods
        
        injection_block = '\n'.join(injection_lines)
        
        # Insert before closing brace
        augmented_code = (
            existing_code[:last_brace_pos] +
            injection_block +
            '\n' +
            existing_code[last_brace_pos:]
        )
        
        return augmented_code
    
    def _indent_method(self, method_code: str, spaces: int) -> str:
        """
        Ensure method code has consistent indentation.
        
        Args:
            method_code: Raw method code
            spaces: Number of spaces for base indentation
            
        Returns:
            Properly indented method code
        """
        lines = method_code.split('\n')
        indent = ' ' * spaces
        
        # First line should have base indentation
        indented_lines = []
        for i, line in enumerate(lines):
            if i == 0:
                # First line (method signature)
                indented_lines.append(indent + line.lstrip())
            else:
                # Subsequent lines maintain relative indentation
                stripped = line.lstrip()
                if stripped:
                    # Calculate relative indentation
                    original_indent = len(line) - len(stripped)
                    relative_indent = ' ' * (original_indent + spaces)
                    indented_lines.append(relative_indent + stripped)
                else:
                    indented_lines.append('')
        
        return '\n'.join(indented_lines)
    
    # ═══════════════════════════════════════════════════════════════════════════
    # STATIC DATA DETECTION METHODS (Preserved from original)
    # ═══════════════════════════════════════════════════════════════════════════
    
        """
        Detects REDEFINES + VALUE patterns to auto-create config_classes for StaticDataLifter.
        """
        records = ir_program.get("data_model", {}).get("records", [])
        records_by_name = {r["name"]: r for r in records}
        detected: List[Dict[str, Any]] = []

        for rec in records:
            target = rec.get("redefines")
            if not target:
                continue
            container = records_by_name.get(target)
            if not container:
                continue
            if self._has_value(container):
                detected.append({
                    "name": rec.get("name"),
                    "mapped_from_ir_record": target
                })
        return detected

    def _has_value(self, rec: Dict[str, Any]) -> bool:
        if rec.get("value"):
            return True
        for child in rec.get("children", []):
            if child.get("value"):
                return True
        return False

    def _find_redefining_record(self, target_name: str, records: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Find record that redefines the target."""
        for rec in records.values():
            if rec.get("redefines") == target_name:
                return rec
        return None

