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
from utils.cobol_java_naming import cobol_to_java_field_name
from utils.pic_java_type_mapping import pic_to_java_type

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
        ir_cache=None,
        project_dep_graph: Optional[Dict[str, Any]] = None,
        field_equivalence_map: Optional[Dict[str, str]] = None,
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
            entity_lookup = self._create_entity_lookup(
                ir_files, ir_cache=ir_cache, project_dep_graph=project_dep_graph,
                field_equivalence_map=field_equivalence_map,
            )
            
            self.logger.info(f"[FieldEnrichmentService] Created entity lookup with {len(entity_lookup)} entities")
            
            # Step 3: Build copybook name -> record names for mapped_from resolution (Issue 6)
            copybook_to_records = self._build_copybook_to_records(project_dep_graph) if project_dep_graph else {}

            # Step 4: Enrich DOMAIN classes with field data
            self.logger.info(f"[FieldEnrichmentService] Enriching classes...")
            enriched_count = self._enrich_classes_with_fields(
                manifest['classes'], entity_lookup, copybook_to_records
            )
            
            self.logger.info(f"[FieldEnrichmentService] Enriched {enriched_count} DOMAIN classes")
            
            # Step 3.5: RCA Bug 2 fix — populate service dependencies from IR called_programs
            self._enrich_service_dependencies(manifest['classes'], ir_files, ir_cache=ir_cache)
            
            # Step 5: Add enrichment metadata
            manifest['enrichment_metadata'] = {
                'enriched_at': datetime.now().isoformat(),
                'enriched_classes': enriched_count,
                'ir_files_used': len(ir_files),
                'enrichment_version': '3.0'
            }
            
            # Step 6: Save enriched manifest
            enriched_path = manifest_path.parent / "enriched_manifest.json"
            self._save_json(enriched_path, manifest)
            
            self.logger.info(f"[FieldEnrichmentService] ✅ Field enrichment complete: {enriched_path}")
            return enriched_path
            
        except Exception as e:
            self.logger.error(f"[FieldEnrichmentService] Field enrichment failed: {e}", exc_info=True)
            raise
            
    def _fields_semantically_equal(
        self,
        f1: Dict,
        f2: Dict,
        require_pic_match: bool = True,
        field_equivalence_map: Optional[Dict[str, str]] = None,
    ) -> bool:
        """Check if two fields represent the same logical field. RCA: schema alias detection.
        Issue 12: field_equivalence_map supports ACCT-KEY <-> ACCT-NUMBER etc."""
        level1 = f1.get('level', 0)
        level2 = f2.get('level', 0)
        if level1 != level2:
            return False
        name1 = (f1.get('mapped_from_field') or f1.get('name') or '').upper()
        name2 = (f2.get('mapped_from_field') or f2.get('name') or '').upper()
        if name1 == name2:
            pass
        elif field_equivalence_map:
            eq_map_upper = {k.upper(): v.upper() for k, v in field_equivalence_map.items()}
            canon1 = eq_map_upper.get(name1, name1)
            canon2 = eq_map_upper.get(name2, name2)
            if canon1 != canon2 and name1 != name2:
                return False
        else:
            return False
        if require_pic_match:
            pic1 = self._normalize_pic(f1.get('pic') or '')
            pic2 = self._normalize_pic(f2.get('pic') or '')
            if not pic1 and not pic2:
                return False
            if pic1 and pic2 and pic1 != pic2:
                return False
        return True

    def _compare_pic_precision(self, pic1: str, pic2: str) -> int:
        """Compare PIC precision. Returns 1 if pic1 > pic2, -1 if pic1 < pic2, 0 if equal."""
        import re
        def _digits(pic: str) -> int:
            if not pic:
                return 0
            n = self._normalize_pic(pic)
            m = re.search(r'9\s*\(\s*(\d+)\s*\)', n)
            if m:
                return int(m.group(1))
            if '9' in n:
                return 1
            return 0
        d1, d2 = _digits(pic1), _digits(pic2)
        if d1 > d2:
            return 1
        if d1 < d2:
            return -1
        return 0

    def _pick_canonical_field(self, f1: Dict, f2: Dict) -> Dict:
        """Pick canonical field when same name+level but different PIC. Prefer higher precision."""
        pic1 = f1.get('pic') or ''
        pic2 = f2.get('pic') or ''
        cmp_val = self._compare_pic_precision(pic1, pic2)
        canonical = f1 if cmp_val >= 0 else f2
        other = f2 if cmp_val >= 0 else f1
        result = dict(canonical)
        pic_variants = list(set([pic1, pic2])) if pic1 != pic2 else []
        if pic_variants:
            result['pic_variants'] = [p for p in pic_variants if p]
        return result

    def _normalize_pic(self, pic: str) -> str:
        """Normalize PIC for comparison (e.g. 9(10) vs 9 ( 10 ))."""
        if not pic:
            return ''
        return ''.join(c for c in pic.upper() if c.isalnum() or c in '().')

    def _record_layout_signature(self, record: Dict, record_name: str = '') -> str:
        """
        Build a canonical fingerprint from record field layout for comparison.
        Issue 1 fix: Used to detect when same record name has different layouts across programs.
        """
        fields = record.get('fields', [])
        parts = []
        for f in fields:
            if f.get('level') == 88:
                continue
            name = (f.get('name') or record_name or '').upper()
            level = f.get('level', 0)
            parts.append(f"{name}:{level}")
        return "|".join(sorted(parts)) if parts else ""

    def _records_have_same_layout(self, rec1: Dict, rec2: Dict, rec_name: str = '') -> bool:
        """
        Compare record layouts. Returns True only if field sets (name+level) match.
        Issue 1 fix: Prevents merging WORK-FIELDS from DATECALC and DATEDAYS when layouts differ.
        """
        sig1 = self._record_layout_signature(rec1, rec_name)
        sig2 = self._record_layout_signature(rec2, rec_name)
        return bool(sig1 and sig2 and sig1 == sig2)

    def _extract_program_name_from_ir_path(self, ir_path: Path) -> str:
        """Extract program name from IR path (e.g. batch_DATECALC/ir/IR.json -> DATECALC)."""
        parent_dir = ir_path.parent.parent.name
        if parent_dir.startswith('batch_'):
            return parent_dir[6:].upper()  # Remove batch_ prefix
        return (ir_path.stem or parent_dir).upper()

    def _merge_fields_into_entity(
        self,
        existing_fields: List[Dict],
        new_fields: List[Dict],
        field_equivalence_map: Optional[Dict[str, str]] = None,
    ) -> List[Dict]:
        """
        Merge new fields into existing; treat semantically equal fields as aliases. RCA: schema variance fix.
        Issue 12: field_equivalence_map for ACCT-KEY<->ACCT-NUMBER etc.
        """
        result = list(existing_fields)
        for nf in new_fields:
            mapped_name = (nf.get('mapped_from_field') or nf.get('name') or '').strip()
            if not mapped_name:
                result.append(nf)
                continue
            matched = False
            for i, ef in enumerate(result):
                if self._fields_semantically_equal(
                    ef, nf, require_pic_match=True, field_equivalence_map=field_equivalence_map
                ):
                    aliases = ef.get('cobol_aliases') or []
                    other_name = ef.get('mapped_from_field') or ef.get('name') or ''
                    if mapped_name.upper() != (other_name or '').upper() and mapped_name not in aliases:
                        aliases.append(mapped_name)
                        result[i] = {**ef, 'cobol_aliases': aliases}
                    matched = True
                    break
            if not matched:
                for i, ef in enumerate(result):
                    if self._fields_semantically_equal(
                        ef, nf, require_pic_match=False, field_equivalence_map=field_equivalence_map
                    ):
                        result[i] = self._pick_canonical_field(ef, nf)
                        matched = True
                        break
            if not matched:
                result.append(nf)
        return result

    def _build_copybook_to_records(self, project_dep_graph: Dict[str, Any]) -> Dict[str, List[str]]:
        """
        Issue 6: Build copybook_name -> [record_names] from project copybook_registry signatures.
        Used to resolve mapped_from='ACCOUNT' -> 'ACCOUNT-RECORD' when entity lookup uses record names.
        """
        result: Dict[str, List[str]] = {}
        registry = project_dep_graph.get("copybook_registry") or {}
        for copybook_name, copybook_data in registry.items():
            if not isinstance(copybook_data, dict):
                continue
            sig = copybook_data.get("signature") or ""
            if not sig:
                continue
            records = set()
            for field_part in sig.split("|"):
                if "." in field_part:
                    record_name = field_part.split(".")[0].strip()
                    if record_name:
                        records.add(record_name)
            if records:
                result[copybook_name.upper()] = sorted(records)
        return result

    def _create_entity_lookup(
        self,
        ir_files: List[Path],
        ir_cache=None,
        project_dep_graph: Optional[Dict[str, Any]] = None,
        field_equivalence_map: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Dict]:
        """
        Creates entity lookup map from IR files.
        Issue 1 fix: Uses program-qualified keys for program-local records (no copybook_source) when
        same record name appears with different layouts across programs. Copybook records use global
        key and are merged (same layout by definition).

        Returns:
            Dict mapping lookup key to field definitions.
            Key is record_name for copybooks, or "program_name|record_name" for program-local.
            Format: {key: {fields: [...], boolean_methods: [...], source_program: ..., ...}}
        """
        entity_lookup: Dict[str, Dict] = {}
        # Track record_name -> [(layout_sig, program, lookup_key)] for program-local records
        program_local_tracking: Dict[str, List[tuple]] = {}
        
        for ir_file in ir_files:
            if not ir_file.exists():
                self.logger.warning(f"[FieldEnrichmentService] IR file not found: {ir_file}")
                continue
                
            program_name = self._extract_program_name_from_ir_path(ir_file)
                
            try:
                self.logger.debug(f"[FieldEnrichmentService] Processing IR file: {ir_file} (program={program_name})")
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
                    
                    # Extract field definitions (pass record_name for 01-level fallback)
                    fields = self._extract_field_definitions(record.get('fields', []), record_name)
                    
                    # Extract boolean methods (Level-88 conditions)
                    boolean_methods = self._extract_boolean_methods(record.get('fields', []))
                    
                    # Issue 1: Check if this is a copybook record (shared, same layout) or program-local
                    copybook_source = record.get('copybook_source') or any(
                        f.get('copybook_source') for f in record.get('fields', [])
                    )
                    
                    if copybook_source:
                        # Copybook: use global key, merge (copybooks have same layout across consumers)
                        lookup_key = record_name
                        if lookup_key not in entity_lookup:
                            entity_lookup[lookup_key] = {
                                'fields': fields,
                                'boolean_methods': boolean_methods,
                                'source_ir': str(ir_file),
                                'source_program': None,
                                'record_metadata': {
                                    'ownership': record.get('ownership', 'LOCAL'),
                                    'origin': record.get('origin', 'UNKNOWN')
                                }
                            }
                        else:
                            existing = entity_lookup[lookup_key]
                            existing['fields'] = self._merge_fields_into_entity(
                                existing['fields'], fields
                            )
                            seen_bm = {b.get('condition_name') for b in existing.get('boolean_methods', [])}
                            for bm in boolean_methods:
                                if bm.get('condition_name') not in seen_bm:
                                    existing.setdefault('boolean_methods', []).append(bm)
                                    seen_bm.add(bm.get('condition_name'))
                        self.logger.debug(f"[FieldEnrichmentService] Added/merged copybook entity: {record_name} ({len(fields)} fields)")
                    else:
                        # Program-local (WORKING-STORAGE): use program-qualified key if layout differs
                        layout_sig = self._record_layout_signature(record, record_name)
                        lookup_key = f"{program_name}|{record_name}"
                        
                        if record_name not in program_local_tracking:
                            # First occurrence of this record name
                            entity_lookup[lookup_key] = {
                                'fields': fields,
                                'boolean_methods': boolean_methods,
                                'source_ir': str(ir_file),
                                'source_program': program_name,
                                'record_metadata': {
                                    'ownership': record.get('ownership', 'LOCAL'),
                                    'origin': record.get('origin', 'UNKNOWN')
                                }
                            }
                            program_local_tracking[record_name] = [(layout_sig, program_name, lookup_key)]
                            self.logger.debug(f"[FieldEnrichmentService] Added program-local entity: {lookup_key} ({len(fields)} fields)")
                        else:
                            # Seen before: check layout
                            entries = program_local_tracking[record_name]
                            same_layout = any(sig == layout_sig for sig, _, _ in entries)
                            
                            if same_layout:
                                # Same layout (e.g. shared structure) - merge into first
                                _, _, first_key = entries[0]
                                existing = entity_lookup[first_key]
                                existing['fields'] = self._merge_fields_into_entity(
                                    existing['fields'], fields,
                                    field_equivalence_map=field_equivalence_map,
                                )
                                seen_bm = {b.get('condition_name') for b in existing.get('boolean_methods', [])}
                                for bm in boolean_methods:
                                    if bm.get('condition_name') not in seen_bm:
                                        existing.setdefault('boolean_methods', []).append(bm)
                                        seen_bm.add(bm.get('condition_name'))
                                self.logger.debug(f"[FieldEnrichmentService] Merged same-layout program-local: {record_name}")
                            else:
                                # Different layout - keep separate (Issue 1 fix)
                                entity_lookup[lookup_key] = {
                                    'fields': fields,
                                    'boolean_methods': boolean_methods,
                                    'source_ir': str(ir_file),
                                    'source_program': program_name,
                                    'record_metadata': {
                                        'ownership': record.get('ownership', 'LOCAL'),
                                        'origin': record.get('origin', 'UNKNOWN')
                                    }
                                }
                                program_local_tracking[record_name].append((layout_sig, program_name, lookup_key))
                                self.logger.debug(f"[FieldEnrichmentService] Added program-qualified entity (different layout): {lookup_key} ({len(fields)} fields)")
                    
            except Exception as e:
                self.logger.error(f"[FieldEnrichmentService] Failed to process IR file {ir_file}: {e}")
                continue
                
        return entity_lookup
        
    def _extract_field_definitions(self, ir_fields: List[Dict], record_name: str = '') -> List[Dict]:
        """
        Extracts and transforms field definitions from IR format to enriched manifest format
        
        Args:
            ir_fields: List of field definitions from IR.json
            record_name: Parent record name (fallback for 01-level elementary with name=null)
            
        Returns:
            List of field definitions in enriched manifest format
        """
        fields = []
        
        for ir_field in ir_fields:
            # Skip Level-88 conditions (they become boolean methods)
            if ir_field.get('level') == 88:
                continue
            
            # RCA fix: 01-level elementary may have name=null; use record name as fallback
            ir_field_name = ir_field.get('name') or record_name
            java_name = ir_field.get('java_name') or self._to_java_name(ir_field_name)
            field = {
                'name': java_name,
                'mapped_from_field': ir_field_name,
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
        
    def _resolve_entity_lookup_key(
        self,
        class_def: Dict,
        mapped_from: str,
        entity_lookup: Dict[str, Dict],
        copybook_to_records: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[str]:
        """
        Resolve the entity lookup key for a DOMAIN class.
        Issue 1: Tries (source_program|mapped_from) for program-qualified, else mapped_from for copybooks.
        Issue 6: When mapped_from is copybook name (e.g. ACCOUNT), resolve to record name (ACCOUNT-RECORD)
        via copybook_to_records from project_dep_graph.copybook_registry.
        """
        source_program = class_def.get('source_program')
        if source_program:
            composite_key = f"{source_program.upper()}|{mapped_from}"
            if composite_key in entity_lookup:
                return composite_key
            # RCA Gap 2: Case-insensitive fallback for program-qualified keys
            for key in entity_lookup:
                if "|" in key and key.upper() == composite_key:
                    return key
        # Direct key (record name or legacy)
        if mapped_from in entity_lookup:
            return mapped_from
        # Issue 6: mapped_from may be copybook name; resolve to record name(s)
        if copybook_to_records:
            record_names = copybook_to_records.get((mapped_from or "").upper(), [])
            for rec in record_names:
                if rec in entity_lookup:
                    return rec
        # RCA Gap 2: Fallback when source_program missing - try program-qualified keys for record
        mapped_upper = (mapped_from or "").upper()
        candidates = [k for k in entity_lookup if k == mapped_upper or k.endswith(f"|{mapped_upper}")]
        if len(candidates) == 1:
            return candidates[0]
        # RCA: When multiple candidates (e.g. same-record merged into first program), prefer the one
        # whose program part matches source_program; else use first candidate (merged layout applies).
        if len(candidates) > 1 and source_program:
            src_upper = (source_program or "").upper()
            for k in candidates:
                if "|" in k and k.upper().startswith(src_upper + "|"):
                    return k
        if len(candidates) > 1:
            return candidates[0]
        return None

    def _enrich_classes_with_fields(
        self,
        classes: List[Dict],
        entity_lookup: Dict[str, Dict],
        copybook_to_records: Optional[Dict[str, List[str]]] = None,
    ) -> int:
        """
        Enriches DOMAIN classes with field data from entity lookup.
        Issue 1: Resolves program-qualified keys (source_program|mapped_from) for same-name records.
        Issue 6: Resolves copybook name (mapped_from=ACCOUNT) to record name (ACCOUNT-RECORD).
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
            
            lookup_key = self._resolve_entity_lookup_key(
                class_def, mapped_from, entity_lookup, copybook_to_records
            )
                
            if lookup_key is not None:
                entity_data = entity_lookup[lookup_key]
                
                # Add field definitions
                class_def['fields'] = entity_data['fields']
                
                # Add boolean methods
                if entity_data.get('boolean_methods'):
                    class_def['boolean_methods'] = entity_data['boolean_methods']
                    
                # Add enrichment metadata
                class_def['field_enrichment'] = {
                    'enriched': True,
                    'source_ir': entity_data.get('source_ir', ''),
                    'field_count': len(entity_data['fields']),
                    'boolean_method_count': len(entity_data.get('boolean_methods', []))
                }
                
                enriched_count += 1
                self.logger.debug(f"[FieldEnrichmentService] Enriched class: {class_def.get('name')} ({len(entity_data['fields'])} fields)")
                
            else:
                self.logger.warning(f"[FieldEnrichmentService] No entity data found for: {mapped_from} (source_program={class_def.get('source_program')})")
                # Mark as not enriched for debugging
                class_def['field_enrichment'] = {
                    'enriched': False,
                    'reason': 'entity_not_found_in_ir',
                    'mapped_from': mapped_from
                }
                
        return enriched_count

    def _enrich_service_dependencies(
        self,
        classes: List[Dict],
        ir_files: List[Path],
        ir_cache=None,
    ) -> None:
        """
        RCA Bug 2 fix: Populate service dependencies from IR called_programs.

        For each class with source_type=='program', reads the corresponding IR
        and sets dependencies = [mapped service names] from called_programs.
        E.g. DATEDAYS calls DATECALC -> DatedaysService.dependencies = ["DatecalcService"].
        """
        # Build program_name -> called_programs lookup from IRs
        ir_by_program: Dict[str, List[str]] = {}
        for ir_path in ir_files:
            if not ir_path.exists():
                continue
            try:
                if ir_cache is not None:
                    ir_data = ir_cache.get(ir_path)
                else:
                    ir_data = self._load_json(ir_path)
                program_name = ir_data.get("program_name") or ir_path.stem
                # called_programs can be in metadata or top-level
                metadata = ir_data.get("metadata") or {}
                called = (
                    metadata.get("called_programs")
                    or ir_data.get("called_programs")
                    or []
                )
                ir_by_program[program_name.upper()] = called
            except Exception as e:
                self.logger.debug(f"[FieldEnrichmentService] Skip IR {ir_path}: {e}")
                continue

        def _cobol_to_service_name(cobol_name: str) -> str:
            """Map COBOL program name to Java service name. E.g. DATECALC -> DatecalcService."""
            s = (cobol_name or "").replace("-", "_").replace(" ", "_").strip()
            if not s:
                return ""
            # PascalCase: DATECALC -> Datecalc, BALQUERY -> Balquery
            pascal = s.lower().title()
            return f"{pascal}Service"

        for class_def in classes:
            if class_def.get("source_type") != "program":
                continue
            mapped_from = class_def.get("mapped_from")
            if not mapped_from:
                continue
            prog_key = str(mapped_from).upper()
            called = ir_by_program.get(prog_key, [])
            if not called:
                class_def["dependencies"] = []
                continue
            deps = [
                _cobol_to_service_name(c)
                for c in called
                if c
            ]
            class_def["dependencies"] = deps
            self.logger.debug(
                f"[FieldEnrichmentService] Service {class_def.get('name')} dependencies: {deps}"
            )

    def _to_java_name(self, cobol_name: str) -> str:
        """Convert COBOL name to Java camelCase. Phase 3: delegate to central naming."""
        return cobol_to_java_field_name(cobol_name or "")

    def _map_field_type(self, ir_field: Dict) -> str:
        """
        Maps IR field type to Java type.
        RCA Gap 5: Use shared pic_to_java_type for consistency with variable_registry.
        """
        metadata = ir_field.get('metadata', {})
        if 'domain_type' in metadata:
            return metadata['domain_type']
        
        pic = ir_field.get('pic', '')
        usage = ir_field.get('usage', '')
        java_type = pic_to_java_type(pic, usage, prefer_bigdecimal_for_numeric=True)
        if java_type != 'Object':
            return java_type
        
        ir_type = ir_field.get('type', 'STRING')
        if ir_type == 'BOOLEAN':
            return 'Boolean'
        if ir_type in ('INTEGER', 'DECIMAL', 'STRING'):
            return 'Integer' if ir_type == 'INTEGER' else ('java.math.BigDecimal' if ir_type == 'DECIMAL' else 'String')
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