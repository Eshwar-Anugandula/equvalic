"""
Field Enrichment Service

Enriches generation manifest with complete field definitions from IR files.
This bridges the gap between lightweight manifests and field-rich code generation.

Part of Architecture V3.0: Field-Rich Generation
"""

import json
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime

from utils.system_logging import SystemLogger

logger = SystemLogger("modules.generation.services.field_enrichment_service")


class FieldEnrichmentService:
    """
    Service to enrich generation manifest with complete field definitions from IR files
    
    Purpose: Solve empty domain classes by providing field data to code generation
    
    Process:
    1. Load generation_manifest.json (class structure, no fields)
    2. Load all IR.json files (complete field definitions)
    3. Create entity lookup map (COBOL record → field definitions)
    4. Enrich DOMAIN classes with field data from IR
    5. Save enriched_manifest.json (complete data for code generation)
    """
    
    def __init__(self):
        self.logger = logger
        
    def enrich_manifest_with_fields(
        self, 
        manifest_path: Path, 
        ir_files: List[Path],
        ir_cache=None
    ) -> Path:
        """
        Creates enriched_manifest.json with complete field data
        
        Args:
            manifest_path: Path to generation_manifest.json
            ir_files: List of paths to IR.json files
            
        Returns:
            Path to enriched_manifest.json
            
        Raises:
            FileNotFoundError: If manifest file doesn't exist
            ValueError: If no IR files provided or manifest is invalid
        """
        self.logger.info(f"[FieldEnrichmentService] Starting field enrichment")
        self.logger.info(f"[FieldEnrichmentService]   Manifest: {manifest_path}")
        self.logger.info(f"[FieldEnrichmentService]   IR files: {len(ir_files)}")
        
        # Validate inputs
        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest file not found: {manifest_path}")
            
        if not ir_files:
            raise ValueError("No IR files provided for field enrichment")
            
        try:
            # Step 1: Load generation manifest
            self.logger.info(f"[FieldEnrichmentService] Loading manifest...")
            manifest = self._load_json(manifest_path)
            
            if 'classes' not in manifest:
                raise ValueError("Invalid manifest: missing 'classes' key")
                
            # Step 2: Load all IR files and create entity lookup
            self.logger.info(f"[FieldEnrichmentService] Loading IR files...")
            entity_lookup = self._create_entity_lookup(ir_files, ir_cache=ir_cache)
            
            self.logger.info(f"[FieldEnrichmentService] Created entity lookup with {len(entity_lookup)} entities")
            
            # Step 3: Enrich DOMAIN classes with field data
            self.logger.info(f"[FieldEnrichmentService] Enriching classes...")
            enriched_count = self._enrich_classes_with_fields(manifest['classes'], entity_lookup)
            
            self.logger.info(f"[FieldEnrichmentService] Enriched {enriched_count} DOMAIN classes")
            
            # Step 4: Add enrichment metadata
            manifest['enrichment_metadata'] = {
                'enriched_at': datetime.now().isoformat(),
                'enriched_classes': enriched_count,
                'ir_files_used': len(ir_files),
                'enrichment_version': '3.0'
            }
            
            # Step 5: Save enriched manifest
            enriched_path = manifest_path.parent / "enriched_manifest.json"
            self._save_json(enriched_path, manifest)
            
            self.logger.info(f"[FieldEnrichmentService] ✅ Field enrichment complete: {enriched_path}")
            return enriched_path
            
        except Exception as e:
            self.logger.error(f"[FieldEnrichmentService] Field enrichment failed: {e}", exc_info=True)
            raise
            
    def _create_entity_lookup(self, ir_files: List[Path], ir_cache=None) -> Dict[str, Dict]:
        """
        Creates entity lookup map from IR files
        
        Args:
            ir_files: List of IR.json file paths
            
        Returns:
            Dict mapping COBOL record names to field definitions
            Format: {record_name: {fields: [...], boolean_methods: [...]}}
        """
        entity_lookup = {}
        
        for ir_file in ir_files:
            if not ir_file.exists():
                self.logger.warning(f"[FieldEnrichmentService] IR file not found: {ir_file}")
                continue
                
            try:
                self.logger.debug(f"[FieldEnrichmentService] Processing IR file: {ir_file}")
                if ir_cache is not None:
                    ir_data = ir_cache.get(ir_file)
                else:
                    ir_data = self._load_json(ir_file)
                
                # Extract entities from IR data model
                data_model = ir_data.get('data_model', {})
                records = data_model.get('records', [])
                
                for record in records:
                    record_name = record.get('name')
                    if not record_name:
                        continue
                        
                    # Extract field definitions
                    fields = self._extract_field_definitions(record.get('fields', []))
                    
                    # Extract boolean methods (Level-88 conditions)
                    boolean_methods = self._extract_boolean_methods(record.get('fields', []))
                    
                    entity_lookup[record_name] = {
                        'fields': fields,
                        'boolean_methods': boolean_methods,
                        'source_ir': str(ir_file),
                        'record_metadata': {
                            'ownership': record.get('ownership', 'LOCAL'),
                            'origin': record.get('origin', 'UNKNOWN')
                        }
                    }
                    
                    self.logger.debug(f"[FieldEnrichmentService] Added entity: {record_name} ({len(fields)} fields)")
                    
            except Exception as e:
                self.logger.error(f"[FieldEnrichmentService] Failed to process IR file {ir_file}: {e}")
                continue
                
        return entity_lookup
        
    def _extract_field_definitions(self, ir_fields: List[Dict]) -> List[Dict]:
        """
        Extracts and transforms field definitions from IR format to enriched manifest format
        
        Args:
            ir_fields: List of field definitions from IR.json
            
        Returns:
            List of field definitions in enriched manifest format
        """
        fields = []
        
        for ir_field in ir_fields:
            # Skip Level-88 conditions (they become boolean methods)
            if ir_field.get('level') == 88:
                continue
                
            field = {
                'name': ir_field.get('java_name', ir_field.get('name', '')),
                'mapped_from_field': ir_field.get('name', ''),
                'type': self._map_field_type(ir_field),
                'required': ir_field.get('required', True),
                'level': ir_field.get('level', 5)
            }
            
            # Add constraints
            if 'max_length' in ir_field:
                field['max_length'] = ir_field['max_length']
            if 'min_length' in ir_field:
                field['min_length'] = ir_field['min_length']
                
            # Add COBOL-specific metadata
            if 'pic' in ir_field:
                field['pic'] = ir_field['pic']
            if 'usage' in ir_field:
                field['usage'] = ir_field['usage']
                
            # Add traceability
            field['traceability'] = {
                'copybook_source': ir_field.get('copybook_source'),
                'copybook_line': ir_field.get('copybook_line'),
                'ownership': ir_field.get('ownership', 'LOCAL')
            }
            
            fields.append(field)
            
        return fields
        
    def _extract_boolean_methods(self, ir_fields: List[Dict]) -> List[Dict]:
        """
        Extracts Level-88 conditions as boolean methods
        
        Args:
            ir_fields: List of field definitions from IR.json
            
        Returns:
            List of boolean method definitions
        """
        boolean_methods = []
        
        # Find parent fields for Level-88 conditions
        parent_fields = {f.get('name'): f for f in ir_fields if f.get('level', 0) < 88}
        
        for ir_field in ir_fields:
            if ir_field.get('level') != 88:
                continue
                
            # Find parent field
            parent_name = self._find_parent_field(ir_field, parent_fields)
            
            boolean_method = {
                'name': self._generate_boolean_method_name(ir_field.get('name', '')),
                'condition_name': ir_field.get('name', ''),
                'condition_values': ir_field.get('values', []),
                'parent_field': parent_name,
                'mapped_from_condition': ir_field.get('name', '')
            }
            
            boolean_methods.append(boolean_method)
            
        return boolean_methods
        
    def _enrich_classes_with_fields(self, classes: List[Dict], entity_lookup: Dict[str, Dict]) -> int:
        """
        Enriches DOMAIN classes with field data from entity lookup
        
        Args:
            classes: List of class definitions from manifest
            entity_lookup: Entity lookup map from IR files
            
        Returns:
            Number of classes enriched
        """
        enriched_count = 0
        
        for class_def in classes:
            # Only enrich DOMAIN classes
            if class_def.get('type') != 'DOMAIN':
                continue
                
            mapped_from = class_def.get('mapped_from')
            if not mapped_from:
                self.logger.warning(f"[FieldEnrichmentService] DOMAIN class missing 'mapped_from': {class_def.get('name')}")
                continue
                
            if mapped_from in entity_lookup:
                entity_data = entity_lookup[mapped_from]
                
                # Add field definitions
                class_def['fields'] = entity_data['fields']
                
                # Add boolean methods
                if entity_data['boolean_methods']:
                    class_def['boolean_methods'] = entity_data['boolean_methods']
                    
                # Add enrichment metadata
                class_def['field_enrichment'] = {
                    'enriched': True,
                    'source_ir': entity_data['source_ir'],
                    'field_count': len(entity_data['fields']),
                    'boolean_method_count': len(entity_data['boolean_methods'])
                }
                
                enriched_count += 1
                self.logger.debug(f"[FieldEnrichmentService] Enriched class: {class_def.get('name')} ({len(entity_data['fields'])} fields)")
                
            else:
                self.logger.warning(f"[FieldEnrichmentService] No entity data found for: {mapped_from}")
                # Mark as not enriched for debugging
                class_def['field_enrichment'] = {
                    'enriched': False,
                    'reason': 'entity_not_found_in_ir',
                    'mapped_from': mapped_from
                }
                
        return enriched_count
        
    def _map_field_type(self, ir_field: Dict) -> str:
        """
        Maps IR field type to Java type
        
        Args:
            ir_field: Field definition from IR
            
        Returns:
            Java type string
        """
        # Use existing type mapping from IR if available
        metadata = ir_field.get('metadata', {})
        if 'domain_type' in metadata:
            return metadata['domain_type']
            
        # Fallback to basic type mapping
        ir_type = ir_field.get('type', 'STRING')
        pic = ir_field.get('pic', '')
        
        if ir_type == 'INTEGER':
            return 'Integer'
        elif ir_type == 'DECIMAL':
            return 'java.math.BigDecimal'
        elif ir_type == 'BOOLEAN':
            return 'Boolean'
        elif pic and ('COMP' in pic or '9' in pic):
            if pic and ('V' in pic or '.' in pic):
                return 'java.math.BigDecimal'
            else:
                return 'Integer'
        else:
            return 'String'
            
    def _find_parent_field(self, level88_field: Dict, parent_fields: Dict) -> Optional[str]:
        """
        Finds parent field for Level-88 condition
        
        Args:
            level88_field: Level-88 field definition
            parent_fields: Map of potential parent fields
            
        Returns:
            Parent field name or None
        """
        # Simple heuristic: find field with similar name or same group
        field_name = level88_field.get('name', '')
        
        # Look for exact parent reference
        if 'parent' in level88_field:
            return level88_field['parent']
            
        # Look for field with similar prefix
        for parent_name in parent_fields:
            if field_name.startswith(parent_name.replace('-', '').replace('_', '')):
                return parent_name
                
        return None
        
    def _generate_boolean_method_name(self, condition_name: str) -> str:
        """
        Generates Java boolean method name from COBOL condition name
        
        Args:
            condition_name: COBOL condition name
            
        Returns:
            Java boolean method name (isXxx format)
        """
        # Convert COBOL-STYLE-NAME to camelCase
        parts = condition_name.lower().replace('-', '_').split('_')
        camel_case = parts[0] + ''.join(word.capitalize() for word in parts[1:])
        
        # Ensure it starts with 'is'
        if not camel_case.startswith('is'):
            camel_case = 'is' + camel_case.capitalize()
            
        return camel_case
        
    def _load_json(self, file_path: Path) -> Dict:
        """Load JSON file with error handling"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            self.logger.error(f"[FieldEnrichmentService] Failed to load JSON file {file_path}: {e}")
            raise
            
    def _save_json(self, file_path: Path, data: Dict) -> None:
        """Save JSON file with error handling"""
        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            self.logger.error(f"[FieldEnrichmentService] Failed to save JSON file {file_path}: {e}")
            raise