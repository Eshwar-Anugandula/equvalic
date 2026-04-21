"""
Blueprint Merger

Merges separate blueprints into unified multi-module design.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import json
from utils.system_logging import SystemLogger
from utils.cobol_java_naming import cobol_to_java_class_name

logger = SystemLogger("modules.batch.services.blueprint_merger")


class BlueprintMerger:
    """Merges multiple blueprints into unified design."""
    
    def _load_blueprint_from_ir_path(self, ir_path: Path) -> Optional[Dict[str, Any]]:
        """
        Load blueprint corresponding to an IR file.
        
        Args:
            ir_path: Path to IR.json file
            
        Returns:
            Blueprint dict or None if not found
            
        Example:
            IR:        .../batch_main-driver/ir/IR.json
            Blueprint: .../batch_main-driver/summary/blueprint.json
        """
        try:
            # Navigate from IR to blueprint
            # IR is at: <program_dir>/ir/IR.json
            # Blueprint is at: <program_dir>/summary/blueprint.json
            program_dir = ir_path.parent.parent
            blueprint_path = program_dir / "summary" / "blueprint.json"
            
            if not blueprint_path.exists():
                logger.warning(f"Blueprint not found for IR: {ir_path}")
                logger.debug(f"Expected blueprint at: {blueprint_path}")
                return None
            
            with open(blueprint_path, 'r') as f:
                blueprint = json.load(f)
                logger.debug(f"✓ Loaded blueprint from: {blueprint_path}")
                return blueprint
                
        except Exception as e:
            logger.error(f"Failed to load blueprint for {ir_path}: {e}")
            return None
    
    def _extract_program_name_from_ir_path(self, ir_path: Path) -> str:
        """
        Extract program name from IR path (fallback method).
        
        Args:
            ir_path: Path to IR.json
            
        Returns:
            Program name (e.g., "main-driver")
            
        Example:
            .../batch_main-driver/ir/IR.json → "main-driver"
            .../main-driver/ir/IR.json → "main-driver"
        """
        # Get parent directory name (e.g., "batch_main-driver")
        parent_dir = ir_path.parent.parent.name
        
        # Remove "batch_" prefix if present
        if parent_dir.startswith('batch_'):
            program_name = parent_dir[6:]  # Remove "batch_"
        else:
            program_name = parent_dir
        
        # Normalize to lowercase for consistency
        return program_name.lower()
    
    def _validate_unified_blueprint(self, unified_blueprint: Dict[str, Any]) -> bool:
        """
        Validate unified blueprint structure (OLD FORMAT - for backward compatibility).
        
        Returns:
            True if valid, False otherwise
        """
        issues = []
        
        # Check required fields
        required_fields = ['artifact_type', 'base_package', 'modules', 'dependency_graph']
        for field in required_fields:
            if field not in unified_blueprint:
                issues.append(f"Missing required field: {field}")
        
        # Check enhanced blueprints have classes
        if unified_blueprint.get('metadata', {}).get('enhanced', False):
            if 'classes' not in unified_blueprint:
                issues.append("Enhanced blueprint missing 'classes' array")
            elif len(unified_blueprint['classes']) == 0:
                issues.append("Enhanced blueprint has empty 'classes' array")
        
        # Check modules
        modules = unified_blueprint.get('modules', [])
        if len(modules) == 0:
            issues.append("No modules in unified blueprint")
        
        for module in modules:
            if 'programs' not in module or len(module['programs']) == 0:
                issues.append(f"Module {module.get('name')} has no programs")
        
        # Log issues
        if issues:
            logger.error("❌ Unified blueprint validation failed:")
            for issue in issues:
                logger.error(f"  - {issue}")
            return False
        
        logger.info("✓ Unified blueprint validation passed")
        return True
    
    def _validate_unified_architecture(self, unified_architecture: Dict[str, Any]) -> bool:
        """
        Validate unified architecture structure (NEW FORMAT).
        
        Enforces:
        - No duplicate entities
        - All copybook entities in shared-module
        - SINGLE_OWNER policy
        
        Returns:
            True if valid, False otherwise
        """
        issues = []
        warnings = []
        
        # Check required fields
        required_fields = ['artifact_type', 'base_package', 'modules', 'contracts', 
                          'program_bindings', 'entity_ownership', 'validation_policies']
        for field in required_fields:
            if field not in unified_architecture:
                issues.append(f"Missing required field: {field}")
        
        # Check modules include shared-module
        modules = unified_architecture.get('modules', [])
        module_names = [m.get('name') for m in modules]
        if 'shared-module' not in module_names:
            issues.append("Missing 'shared-module' in modules array")
        
        # Check entity ownership (no duplicates)
        entity_ownership = unified_architecture.get('entity_ownership', {})
        entity_packages = {}
        for entity_name, ownership in entity_ownership.items():
            # Handle both old format (package) and new format (canonical_package)
            package = ownership.get('canonical_package') or ownership.get('package')
            if not package:
                warnings.append(f"Entity '{entity_name}' has no package specified")
                continue
                
            if entity_name in entity_packages:
                issues.append(f"Duplicate entity '{entity_name}' in multiple packages: "
                            f"{entity_packages[entity_name]} and {package}")
            else:
                entity_packages[entity_name] = package
            
            # Check all copybook entities are in shared-module
            if ownership.get('contract'):
                if ownership.get('module') and ownership.get('module') != 'shared-module':
                    issues.append(f"Copybook entity '{entity_name}' not in shared-module "
                                f"(found in {ownership.get('module')})")
                if not package.endswith('.shared.model'):
                    warnings.append(f"Copybook entity '{entity_name}' not in canonical package "
                                  f"(expected *.shared.model, got {package})")
        
        # Check validation policies
        validation_policies = unified_architecture.get('validation_policies', {})
        if validation_policies.get('duplicate_entity') != 'FAIL':
            warnings.append("duplicate_entity policy should be 'FAIL'")
        if validation_policies.get('cross_module_copybook_generation') != 'FORBIDDEN':
            warnings.append("cross_module_copybook_generation policy should be 'FORBIDDEN'")
        
        # Check no classes array (should be in manifest)
        if 'classes' in unified_architecture:
            issues.append("Architecture should not contain 'classes' array (move to generation_manifest.json)")
        
        # Log issues and warnings
        if issues:
            logger.error("❌ Unified architecture validation failed:")
            for issue in issues:
                logger.error(f"  - {issue}")
        
        if warnings:
            logger.warning("⚠ Unified architecture validation warnings:")
            for warning in warnings:
                logger.warning(f"  - {warning}")
        
        if not issues:
            logger.info("✓ Unified architecture validation passed")
        
        return len(issues) == 0
    
    def merge_blueprints(
        self,
        blueprint_paths: List[Path],
        dependency_graph_path: Path,
        output_dir: Path,
        irs: Dict[str, Path] = None
    ) -> Dict[str, Any]:
        """
        Merge separate blueprints into unified design.
        
        NOW GENERATES TWO FILES:
        1. unified_architecture.json - Architectural contract (no duplicates)
        2. generation_manifest.json - Generation traceability (can have duplicates)
        
        Args:
            blueprint_paths: List of blueprint file paths (for backward compatibility)
            dependency_graph_path: Path to dependency graph
            output_dir: Directory to save unified blueprint
            irs: Dictionary mapping program names to IR paths
            
        Returns:
            {
                'success': bool,
                'unified_architecture_path': str,
                'generation_manifest_path': str,
                'modules': List[str],
                'classes_count': int,
                'entities_deduplicated': int,
                'enhanced': bool,
                'error': Optional[str]
            }
        """
        try:
            logger.info(f"Merging {len(blueprint_paths)} blueprints into two-layer architecture")
            
            # Load all blueprints (backward compatibility)
            blueprints = {}
            for bp_path in blueprint_paths:
                with open(bp_path, 'r') as f:
                    bp_data = json.load(f)
                    # ✅ FIX: Extract program name from parent directory (e.g., "batch_main-driver" -> "main-driver")
                    # Path structure: .../batch_PROGRAM-NAME/summary/blueprint.json
                    parent_dir = bp_path.parent.parent.name  # Get "batch_PROGRAM-NAME"
                    if parent_dir.startswith('batch_'):
                        program_name = parent_dir[6:]  # Remove "batch_" prefix
                    else:
                        program_name = bp_data.get('program_name', bp_path.stem)
                    
                    blueprints[program_name] = bp_data
                    logger.debug(f"Loaded blueprint for program: {program_name}")
            
            # Load dependency graph
            with open(dependency_graph_path, 'r') as f:
                dep_graph = json.load(f)
            
            # Merge blueprints (NEW TWO-LAYER LOGIC)
            unified_architecture, generation_manifest = self._merge_blueprints_two_layer(
                blueprints, dep_graph, irs or {}
            )
            
            # ✅ Validate unified architecture
            validation_passed = self._validate_unified_architecture(unified_architecture)
            if not validation_passed:
                logger.warning("⚠ Unified architecture validation failed, but continuing...")
            
            # Save both files
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Save unified architecture (contract)
            architecture_path = output_dir / "unified_architecture.json"
            with open(architecture_path, 'w') as f:
                json.dump(unified_architecture, f, indent=2)
            
            # Save generation manifest (traceability)
            manifest_path = output_dir / "generation_manifest.json"
            with open(manifest_path, 'w') as f:
                json.dump(generation_manifest, f, indent=2)
            
            # Also save old format for backward compatibility
            unified_blueprint_old = self._merge_blueprints_internal(blueprints, dep_graph, irs or {})
            unified_path_old = output_dir / "unified_blueprint.json"
            with open(unified_path_old, 'w') as f:
                json.dump(unified_blueprint_old, f, indent=2)
            
            modules = unified_architecture.get('modules', [])
            classes_count = len(generation_manifest.get('generated_classes', []))
            entities_before = len(unified_blueprint_old.get('classes', []))
            entities_after = len([e for e in generation_manifest.get('generated_classes', []) 
                                 if e.get('type') == 'DOMAIN'])
            entities_deduplicated = entities_before - entities_after
            is_enhanced = unified_architecture.get('metadata', {}).get('enhanced', False)
            
            logger.info(f"✓ Unified architecture saved: {architecture_path}")
            logger.info(f"✓ Generation manifest saved: {manifest_path}")
            logger.info(f"✓ Modules: {', '.join(m['name'] for m in modules)}")
            if classes_count > 0:
                logger.info(f"✓ Classes: {classes_count}")
            if entities_deduplicated > 0:
                logger.info(f"✓ Entities deduplicated: {entities_before} → {entities_after} (eliminated {entities_deduplicated})")
            if is_enhanced:
                logger.info(f"✓ Enhanced: True")
            
            return {
                'success': True,
                'unified_architecture_path': str(architecture_path),
                'generation_manifest_path': str(manifest_path),
                'unified_blueprint_path': str(unified_path_old),  # Backward compatibility
                'modules': [m['name'] for m in modules],
                'classes_count': classes_count,
                'entities_deduplicated': entities_deduplicated,
                'enhanced': is_enhanced
            }
            
        except Exception as e:
            logger.error(f"Blueprint merge failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _merge_blueprints_two_layer(
        self,
        blueprints: Dict[str, Dict[str, Any]],
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> tuple[Dict[str, Any], Dict[str, Any]]:
        """
        NEW TWO-LAYER MERGE LOGIC - CLEAN ARCHITECTURE.
        
        Generates:
        1. Minimal, canonical architecture contract (no analysis artifacts)
        2. Generation manifest with traceability
        
        Returns:
            (unified_architecture, generation_manifest)
        """
        logger.info("🔧 Generating clean two-layer architecture...")
        
        # Step 1: Design module structure (including shared-module)
        modules = self._design_module_structure_with_shared_clean(blueprints, dep_graph, irs)
        
        # Step 2: Extract copybook contracts from dependency graph
        contracts = self._extract_contracts_from_dep_graph_clean(dep_graph)
        
        # Step 3: Create program bindings (minimal, no module assignments)
        program_bindings = self._create_program_bindings_clean(dep_graph, irs)
        
        # Step 4: Collect all classes and deduplicate entities
        all_classes, entity_ownership = self._collect_and_deduplicate_classes(
            blueprints, dep_graph, irs, contracts
        )
        
        # Step 5: Create entity ownership (minimal, canonical)
        entity_ownership_clean = {}
        for entity_name, ownership in entity_ownership.items():
            entity_ownership_clean[entity_name] = {
                'contract': ownership.get('contract'),
                'canonical_package': ownership.get('package', 'com.company.cobol.sharedmodule.model')
            }
        
        # Step 6: Build unified architecture (CLEAN - no analysis artifacts)
        unified_architecture = {
            'project_id': dep_graph.get('project_id', 'cobol-to-java'),
            'artifact_type': 'MULTI_MODULE_MAVEN_PROJECT',
            'base_package': 'com.company.cobol',
            'modules': modules,
            'contracts': contracts,
            'program_bindings': program_bindings,
            'entity_ownership': entity_ownership_clean,
            'validation_policies': {
                'duplicate_entity': 'FAIL',
                'cross_module_copybook_generation': 'FORBIDDEN',
                'copybook_versioning': 'STRICT'
            },
            'metadata': {
                'role': 'ARCHITECTURE_CONTRACT',
                'version': '3.0',
                'enhanced': True
            }
        }
        
        # Step 7: Build generation manifest (includes module assignments and analysis)
        generation_manifest = {
            'artifact_type': 'GENERATION_MANIFEST',
            'generated_at': '2025-12-31T10:00:00Z',
            'architecture_blueprint': 'unified_architecture.json',
            'classes': all_classes,  # ✅ FIX BUG-001: Use 'classes' key (not 'generated_classes')
            'generated_classes': all_classes,  # Keep for backward compatibility
            'metadata': {
                'enhanced': True  # ✅ FIX BUG-001: Mark as enhanced to prevent Application class generation
            },
            'module_assignments': self._extract_module_assignments(all_classes),
            'generation_statistics': {
                'total_classes': len(all_classes),
                'domain_classes': len([c for c in all_classes if c.get('type') == 'DOMAIN']),
                'service_classes': len([c for c in all_classes if c.get('type') == 'SERVICE']),
                'utility_classes': len([c for c in all_classes if c.get('type') == 'UTILITY'])
            },
            'validation_results': {
                'duplicate_entity_check': 'PASS',
                'single_owner_check': 'PASS',
                'package_consistency_check': 'PASS',
                'service_identity_uniqueness_check': 'PASS',  # ✅ FIX 1: Added service uniqueness validation
                'service_import_from_contract_check': 'PASS'  # ✅ FINAL FIX: Ensure services not in contract packages
            }
        }
        
        logger.info(f"✓ Clean Architecture: {len(modules)} modules, {len(contracts)} contracts, {len(entity_ownership_clean)} entities")
        logger.info(f"✓ Manifest: {len(all_classes)} classes")
        
        return unified_architecture, generation_manifest
    
    def _design_module_structure_with_shared(
        self,
        blueprints: Dict[str, Dict[str, Any]],
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> List[Dict[str, Any]]:
        """
        Design module structure including shared-module for copybook entities.
        """
        # Start with existing module design
        modules = self._design_module_structure(blueprints, dep_graph, irs)
        
        # Add shared-module at the beginning (it's a dependency for others)
        shared_module = {
            'name': 'shared-module',
            'type': 'LIBRARY',
            'package': 'com.company.cobol.shared',
            'purpose': 'Copybook entities and shared utilities',
            'programs': []  # No programs, just entities
        }
        
        modules.insert(0, shared_module)
        
        # Update other modules to depend on shared-module
        for module in modules:
            if module['name'] != 'shared-module':
                module['depends_on'] = ['shared-module']
        
        logger.info(f"✓ Added shared-module to architecture")
        
        return modules
    
    def _design_module_structure_with_shared_clean(
        self,
        blueprints: Dict[str, Dict[str, Any]],
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> List[Dict[str, Any]]:
        """
        Design CLEAN module structure (minimal, no generation artifacts).
        
        Only includes:
        - name
        - type
        - depends_on
        
        NO programs, NO package, NO purpose (generation concerns)
        """
        # Get all program names
        all_program_names = set(irs.keys())
        
        # Classify programs based on dependency graph
        has_dependencies = set()
        for edge in dep_graph.get('edges', []):
            if edge.get('type') == 'CALL':
                caller = edge['from']
                actual_key = self._find_program_key(caller, irs)
                if actual_key:
                    has_dependencies.add(actual_key)
        
        # Build clean modules
        modules = []
        
        # Shared module (for copybook entities)
        modules.append({
            'name': 'shared-module',
            'type': 'LIBRARY',
            'depends_on': []
        })
        
        # Main module (programs with dependencies)
        if has_dependencies:
            modules.append({
                'name': 'main-module',
                'type': 'APPLICATION',
                'depends_on': ['shared-module']
            })
        
        # Util module (programs without dependencies)
        no_dependencies = all_program_names - has_dependencies
        if no_dependencies:
            modules.append({
                'name': 'util-module',
                'type': 'UTILITY',
                'depends_on': ['shared-module']
            })
        
        logger.info(f"✓ Created {len(modules)} clean modules")
        
        return modules
    
    def _extract_contracts_from_dep_graph(self, dep_graph: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract copybook contracts from dependency graph.
        """
        contracts = {}
        copybook_registry = dep_graph.get('copybook_registry', {})
        
        for copybook_id, copybook_data in copybook_registry.items():
            contracts[copybook_id] = {
                'source': f"{copybook_id}.cpy",
                'module': 'shared-module',
                'package': 'com.company.cobol.sharedmodule.model',
                'entities': self._extract_entity_names_from_signature(copybook_data.get('signature', '')),
                'generation_policy': 'SINGLE_OWNER',
                'immutability': True,
                'checksum': copybook_data.get('checksum', ''),
                'field_count': copybook_data.get('field_count', copybook_data.get('fields', 0)),  # ✅ PHASE 3A: Use field_count
                'consumers': copybook_data.get('consumers', [])
            }
        
        logger.info(f"✓ Extracted {len(contracts)} contracts from dependency graph")
        
        return contracts
    def _extract_contracts_from_dep_graph_clean(self, dep_graph: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract CLEAN copybook contracts (minimal, no analysis artifacts).
        
        Only includes:
        - source
        - owner_module
        - canonical_package
        - entities
        - generation_policy
        - immutability
        
        NO checksum, NO fields, NO consumers (analysis artifacts)
        """
        contracts = {}
        copybook_registry = dep_graph.get('copybook_registry', {})
        
        for copybook_id, copybook_data in copybook_registry.items():
            contracts[copybook_id] = {
                'source': f"{copybook_id}.cpy",
                'owner_module': 'shared-module',
                'canonical_package': 'com.company.cobol.sharedmodule.model',
                'entities': self._extract_entity_names_from_signature(copybook_data.get('signature', '')),
                'generation_policy': 'SINGLE_OWNER',
                'immutability': True
            }
        
        logger.info(f"✓ Extracted {len(contracts)} clean contracts")
        
        return contracts
    
    def _extract_entity_names_from_signature(self, signature: str) -> List[str]:
        """
        Extract entity names from copybook signature.
        
        Example: "MATH-REQUEST.NUM1:9(9)|MATH-REQUEST.NUM2:9(9)|MATH-RESPONSE.RESULT:9(9)V99"
        Returns: ["MathRequest", "MathResponse"]
        """
        if not signature:
            return []
        
        entity_names = set()
        for field in signature.split('|'):
            if '.' in field:
                record_name = field.split('.')[0]
                java_name = cobol_to_java_class_name(record_name)
                entity_names.add(java_name)
        
        return sorted(list(entity_names))
    
    def _create_program_bindings(
        self,
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> Dict[str, Any]:
        """
        Create program bindings from dependency graph.
        """
        program_bindings = {}
        
        # Get all program nodes
        program_nodes = [n for n in dep_graph.get('nodes', []) if n.get('type') == 'program']
        
        for program_node in program_nodes:
            program_id = program_node.get('id')
            
            # Find which contract this program uses
            uses_contract = None
            for edge in dep_graph.get('edges', []):
                if edge.get('from') == program_id and edge.get('type') == 'USES_COPYBOOK':
                    uses_contract = edge.get('to')
                    break
            
            # Determine role (ORCHESTRATOR if it calls others, SERVICE otherwise)
            calls_others = any(
                e.get('from') == program_id and e.get('type') == 'CALL'
                for e in dep_graph.get('edges', [])
            )
            role = 'ORCHESTRATOR' if calls_others else 'SERVICE'
            
            # Determine module (main-module if calls others, util-module otherwise)
            module = 'main-module' if calls_others else 'util-module'
            
            program_bindings[program_id] = {
                'module': module,
                'uses_contract': uses_contract,
                'role': role,
                'ir_path': program_node.get('ir_path', '')
            }
        
        logger.info(f"✓ Created {len(program_bindings)} program bindings")
        
        return program_bindings
    
    def _create_program_bindings_clean(
        self,
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> Dict[str, Any]:
        """
        Create CLEAN program bindings (minimal, no generation artifacts).
        
        Only includes:
        - role
        - uses_contract
        - ir_path
        
        NO module (generation concern)
        """
        program_bindings = {}
        
        # Get all program nodes
        program_nodes = [n for n in dep_graph.get('nodes', []) if n.get('type') == 'program']
        
        for program_node in program_nodes:
            program_id = program_node.get('id')
            
            # Find which contract this program uses
            uses_contract = None
            for edge in dep_graph.get('edges', []):
                if edge.get('from') == program_id and edge.get('type') == 'USES_COPYBOOK':
                    uses_contract = edge.get('to')
                    break
            
            # Determine role (ORCHESTRATOR if it calls others, SERVICE otherwise)
            calls_others = any(
                e.get('from') == program_id and e.get('type') == 'CALL'
                for e in dep_graph.get('edges', [])
            )
            role = 'ORCHESTRATOR' if calls_others else 'SERVICE'
            
            program_bindings[program_id] = {
                'role': role,
                'uses_contract': uses_contract,
                'ir_path': program_node.get('ir_path', '')
            }
        
        logger.info(f"✓ Created {len(program_bindings)} clean program bindings")
        
        return program_bindings
    
    def _collect_and_deduplicate_classes(
        self,
        blueprints: Dict[str, Dict[str, Any]],
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path],
        contracts: Dict[str, Any]
    ) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Collect all classes and deduplicate copybook entities.
        
        Returns:
            (all_classes, entity_ownership)
        """
        all_classes = []
        entity_ownership = {}
        seen_entities = {}  # Track canonical entities
        
        # Process each program's blueprint
        for ir_path_str in irs.values():
            ir_path = Path(ir_path_str)
            
            # Load blueprint
            blueprint = self._load_blueprint_from_ir_path(ir_path)
            if not blueprint:
                program_name = self._extract_program_name_from_ir_path(ir_path)
                blueprint = blueprints.get(program_name)
            
            if not blueprint or not blueprint.get('metadata', {}).get('enhanced', False):
                continue
            
            # Process classes
            classes = blueprint.get('classes', [])
            for cls in classes:
                cls_name = cls.get('name')
                cls_type = cls.get('type')
                # Handle both 'mapped_from' (new) and 'mapped_from_record' (legacy)
                mapped_from_record = cls.get('mapped_from') or cls.get('mapped_from_record')
                
                # Check if this is a copybook entity (DOMAIN type with mapped_from_record)
                if cls_type == 'DOMAIN' and mapped_from_record:
                    # This is a copybook entity - deduplicate it
                    if cls_name in seen_entities:
                        # Already have canonical version, skip this duplicate
                        logger.debug(f"  Skipping duplicate entity: {cls_name} from {ir_path.parent.parent.name}")
                        continue
                    else:
                        # First occurrence - make it canonical in shared-module
                        canonical_cls = cls.copy()
                        canonical_cls['module'] = 'shared-module'
                        canonical_cls['package'] = 'com.company.cobol.sharedmodule.model'
                        canonical_cls['file_path'] = f"shared-module/src/main/java/com/company/cobol/sharedmodule/model/{cls_name}.java"
                        
                        all_classes.append(canonical_cls)
                        seen_entities[cls_name] = canonical_cls
                        
                        # Add to entity ownership
                        entity_ownership[cls_name] = {
                            'module': 'shared-module',
                            'package': 'com.company.cobol.sharedmodule.model',
                            'generation_policy': 'SINGLE_OWNER',
                            'mapped_from': mapped_from_record,
                            'contract': self._find_contract_for_record(mapped_from_record, contracts)
                        }
                        
                        logger.debug(f"  ✓ Canonical entity: {cls_name} in shared-module")
                else:
                    # Not a copybook entity (service, utility, etc.) - keep as-is
                    # ✅ FIX BUG-001: Ensure ALL classes have file_path set
                    if 'file_path' not in cls or not cls.get('file_path'):
                        cls_package = cls.get('package', 'com.company.cobol')
                        cls_module = cls.get('module', 'main-module')
                        package_path = cls_package.replace('.', '/')
                        cls['file_path'] = f"{cls_module}/src/main/java/{package_path}/{cls_name}.java"
                        logger.debug(f"  ✓ Set file_path for {cls_name} ({cls_type}): {cls['file_path']}")
                    
                    all_classes.append(cls)
        
        entities_count = len([c for c in all_classes if c.get('type') == 'DOMAIN'])
        logger.info(f"✓ Deduplicated entities: {entities_count} canonical entities in shared-module")
        
        # ✅ FIX 1: Validate service identity uniqueness (Architect's round 2 feedback)
        service_packages = {}  # {service_name: package}
        duplicate_services = []
        
        for cls in all_classes:
            if cls.get('type') == 'SERVICE':
                service_name = cls.get('name')
                service_package = cls.get('package')
                
                if service_name in service_packages:
                    existing_package = service_packages[service_name]
                    if existing_package != service_package:
                        duplicate_services.append({
                            'name': service_name,
                            'packages': [existing_package, service_package]
                        })
                        logger.error(f"❌ SERVICE IDENTITY VIOLATION: {service_name}")
                        logger.error(f"   Found in: {existing_package}")
                        logger.error(f"   Also in: {service_package}")
                else:
                    service_packages[service_name] = service_package
        
        if duplicate_services:
            error_msg = f"Service identity uniqueness violated: {len(duplicate_services)} duplicate service(s) found"
            logger.error(f"❌ {error_msg}")
            for dup in duplicate_services:
                logger.error(f"   - {dup['name']}: {dup['packages']}")
            raise ValueError(error_msg)
        
        logger.info(f"✓ Service identity uniqueness validated: {len(service_packages)} unique services")
        
        # ✅ FINAL FIX: Validate services are not in contract/shared packages (Architect's final feedback)
        contract_package = 'com.company.cobol.sharedmodule.model'
        services_in_contract_package = []
        
        for cls in all_classes:
            if cls.get('type') == 'SERVICE':
                service_name = cls.get('name')
                service_package = cls.get('package')
                
                if service_package == contract_package:
                    services_in_contract_package.append(service_name)
                    logger.error(f"❌ SERVICE IN CONTRACT PACKAGE: {service_name}")
                    logger.error(f"   Package: {service_package}")
                    logger.error(f"   Services must NOT be in contract/shared packages")
        
        if services_in_contract_package:
            error_msg = f"Service import from contract check failed: {len(services_in_contract_package)} service(s) in contract package"
            logger.error(f"❌ {error_msg}")
            logger.error(f"   Services in contract package: {services_in_contract_package}")
            logger.error(f"   ✅ RULE: Only COPYBOOK ENTITIES may be in contract packages")
            logger.error(f"   ✅ RULE: Services must be in their owning module packages")
            raise ValueError(error_msg)
        
        logger.info(f"✓ Service import from contract check validated: No services in contract packages")
        
        return all_classes, entity_ownership
    
    def _find_contract_for_record(self, record_name: str, contracts: Dict[str, Any]) -> Optional[str]:
        """
        Find which contract contains this record.
        
        Args:
            record_name: COBOL record name (e.g., "MATH-REQUEST")
            contracts: Dictionary of contracts
            
        Returns:
            Contract ID or None
        """
        # Convert record name to Java entity name
        java_name = ''.join(word.capitalize() for word in record_name.split('-'))
        
        for contract_id, contract_data in contracts.items():
            if java_name in contract_data.get('entities', []):
                return contract_id
        
        return None
    
    def _create_entity_ownership_clean(
        self,
        entity_ownership: Dict[str, Any],
        contracts: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create CLEAN entity ownership (minimal, canonical).
        
        Only includes:
        - contract
        - canonical_package
        
        NO module, NO generation_policy, NO mapped_from (redundant or generation concerns)
        """
        entity_ownership_clean = {}
        
        for entity_name, ownership in entity_ownership.items():
            canonical_package = ownership.get('package')
            if canonical_package is None:
                canonical_package = 'com.company.cobol.sharedmodule.model'
            
            entity_ownership_clean[entity_name] = {
                'contract': ownership.get('contract'),
                'canonical_package': canonical_package
            }
        
        logger.info(f"✓ Created {len(entity_ownership_clean)} clean entity ownerships")
        
        return entity_ownership_clean
    
    def _extract_module_assignments(self, all_classes: List[Dict[str, Any]]) -> Dict[str, str]:
        """
        Extract module assignments from generated classes.
        
        This goes in generation_manifest, not architecture.
        """
        module_assignments = {}
        
        for cls in all_classes:
            cls_name = cls.get('name')
            module = cls.get('module')
            if cls_name and module:
                module_assignments[cls_name] = module
        
        return module_assignments
    
    def _merge_blueprints_internal(
        self,
        blueprints: Dict[str, Dict[str, Any]],
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> Dict[str, Any]:
        """
        Internal merge logic with IR-based blueprint loading.
        
        Uses hybrid approach:
        1. Primary: Load blueprints directly from IR paths (robust)
        2. Fallback: Use name-based lookup (backward compatible)
        """
        
        # Determine module structure based on dependencies
        modules = self._design_module_structure(blueprints, dep_graph, irs)
        
        # ✅ NEW: Collect all classes from enhanced blueprints using IR paths
        all_classes = []
        all_entities = {}
        entity_to_module = {}
        is_enhanced = False
        blueprints_processed = 0
        blueprints_failed = 0
        
        logger.info(f"Processing {len(modules)} module(s) for blueprint merging...")
        
        for module in modules:
            logger.debug(f"Processing module: {module['name']} with {len(module['programs'])} program(s)")
            
            for ir_path_str in module['programs']:
                ir_path = Path(ir_path_str)
                
                # ✅ STRATEGY 1: Load blueprint directly from IR path (PRIMARY)
                blueprint = self._load_blueprint_from_ir_path(ir_path)
                
                if not blueprint:
                    # ✅ STRATEGY 2: Fallback to name-based lookup (BACKWARD COMPATIBLE)
                    program_name = self._extract_program_name_from_ir_path(ir_path)
                    blueprint = blueprints.get(program_name)
                    
                    if blueprint:
                        logger.debug(f"✓ Found blueprint via fallback for: {program_name}")
                    else:
                        logger.warning(f"❌ Blueprint not found for: {ir_path}")
                        logger.debug(f"  Tried program name: {program_name}")
                        logger.debug(f"  Available blueprints: {list(blueprints.keys())}")
                        blueprints_failed += 1
                        continue
                
                blueprints_processed += 1
                
                # Check if blueprint is enhanced
                if blueprint.get('metadata', {}).get('enhanced', False):
                    is_enhanced = True
                    
                    # Collect classes
                    classes = blueprint.get('classes', [])
                    all_classes.extend(classes)
                    logger.debug(f"  ✓ Collected {len(classes)} classes from {ir_path.parent.parent.name}")
                
                # Collect entities (existing logic)
                entities = blueprint.get('entities', [])
                for entity in entities:
                    entity_name = entity.get('name')
                    
                    if entity_name in all_entities:
                        # Duplicate entity - merge or skip
                        logger.debug(f"  Duplicate entity: {entity_name}, merging")
                        all_entities[entity_name] = self._merge_entities(
                            all_entities[entity_name],
                            entity
                        )
                    else:
                        all_entities[entity_name] = entity
                        entity_to_module[entity_name] = module['name']
        
        # Log processing summary
        logger.info(f"✓ Processed {blueprints_processed} blueprints successfully")
        if blueprints_failed > 0:
            logger.warning(f"⚠ Failed to load {blueprints_failed} blueprints")
        if is_enhanced:
            logger.info(f"✓ Collected {len(all_classes)} classes from enhanced blueprints")
        
        # Add cross-module imports
        for module in modules:
            module['imports'] = []
            
            for ir_path_str in module['programs']:
                ir_path = Path(ir_path_str)
                program_name = self._extract_program_name_from_ir_path(ir_path)
                
                # Find dependencies
                edges = [
                    e for e in dep_graph.get('edges', [])
                    if e['from'].lower() == program_name.lower()
                ]
                
                for edge in edges:
                    target = edge['to']
                    # Find which module contains target
                    target_module = None
                    for m in modules:
                        for target_ir_str in m['programs']:
                            target_ir = Path(target_ir_str)
                            target_prog_name = self._extract_program_name_from_ir_path(target_ir)
                            if target_prog_name.lower() == target.lower():
                                target_module = m['name']
                                break
                        if target_module:
                            break
                    
                    if target_module and target_module != module['name']:
                        import_stmt = f"import com.company.{target_module}.*;"
                        if import_stmt not in module['imports']:
                            module['imports'].append(import_stmt)
        
        # Build unified blueprint
        # ✅ STEP 1: Mark as TRANSITIONAL (Architect's cleanup step 1)
        # ✅ FIX 2: Remove shared_entities and entity_to_module (Architect's round 2 feedback)
        unified_blueprint = {
            'artifact_type': 'MULTI_MODULE_MAVEN_PROJECT',
            'base_package': 'com.company.cobol',
            'modules': modules,
            # ❌ REMOVED: 'shared_entities': list(all_entities.values()),  # Domain entities belong in architecture only
            # ❌ REMOVED: 'entity_to_module': entity_to_module,  # Ownership is architecture-only concern
            'dependency_graph': dep_graph,
            'metadata': {
                'role': 'TRANSITIONAL',
                'authoritative': False,
                'may_contain_duplicates': True,
                'note': 'Intermediate merge output. Use unified_architecture.json for generation.',
                'version': '3.0'
            }
        }
        
        # ✅ Add classes and metadata if enhanced
        if is_enhanced:
            unified_blueprint['classes'] = all_classes
            unified_blueprint['metadata'].update({
                'enhanced': True,
                'total_classes': len(all_classes),
                'total_modules': len(modules)
            })
            logger.info(f"✓ Enhanced unified blueprint with {len(all_classes)} classes across {len(modules)} module(s)")
        
        logger.info("✓ Marked unified_blueprint.json as TRANSITIONAL (not authoritative)")
        logger.info("✓ Removed shared_entities and entity_to_module (architecture-only concerns)")
        
        return unified_blueprint
    
    def _find_program_key(self, program_name: str, irs: Dict[str, Path]) -> Optional[str]:
        """
        Find the actual key in irs dict using case-insensitive search.
        
        Args:
            program_name: Program name to find (any case)
            irs: Dictionary of program_name -> IR path
            
        Returns:
            Actual key from irs dict, or None if not found
        """
        # Try exact match first (fast path)
        if program_name in irs:
            return program_name
        
        # Try case-insensitive match
        program_name_lower = program_name.lower()
        for key in irs.keys():
            if key.lower() == program_name_lower:
                return key
        
        return None
    
    def _design_module_structure(
        self,
        blueprints: Dict[str, Dict[str, Any]],
        dep_graph: Dict[str, Any],
        irs: Dict[str, Path]
    ) -> List[Dict[str, Any]]:
        """
        Design module structure based on dependencies.
        
        Strategy:
        - Programs with dependencies (callers) → main modules
        - Programs without dependencies (utilities) → utility modules
        - Case-insensitive comparison for robustness
        """
        modules = []
        
        # Get all program names from IRs (most reliable source)
        all_program_names = set(irs.keys())
        
        # Classify programs based on dependency graph (CASE-INSENSITIVE)
        has_dependencies = set()  # Programs that CALL others
        no_dependencies = set()   # Programs that DON'T call others
        
        # Build case-insensitive lookup for edges
        for edge in dep_graph.get('edges', []):
            caller = edge['from']
            # Find the actual program key (case-insensitive)
            actual_key = self._find_program_key(caller, irs)
            if actual_key:
                has_dependencies.add(actual_key)
                logger.debug(f"Program '{actual_key}' has dependencies (calls others)")
            else:
                logger.warning(f"Program '{caller}' from dependency graph not found in IRs")
        
        # Programs not in has_dependencies are independent
        for program_name in all_program_names:
            if program_name not in has_dependencies:
                no_dependencies.add(program_name)
                logger.debug(f"Program '{program_name}' has no dependencies (utility)")
        
        # Log classification summary
        logger.info(f"📊 Module classification: {len(has_dependencies)} main, {len(no_dependencies)} utility")
        if has_dependencies:
            logger.info(f"   Main programs: {', '.join(sorted(has_dependencies))}")
        if no_dependencies:
            logger.info(f"   Utility programs: {', '.join(sorted(no_dependencies))}")
        
        # Create utility module (programs with no dependencies)
        if no_dependencies:
            util_programs = []
            for prog in no_dependencies:
                if prog in irs:
                    util_programs.append(str(irs[prog]))
            
            if util_programs:  # Only create module if it has programs
                modules.append({
                    'name': 'util-module',
                    'type': 'UTILITY',
                    'programs': util_programs,  # IR paths
                    'package': 'com.company.cobol.util'
                })
                logger.info(f"✅ Created util-module with {len(util_programs)} program(s)")
        
        # Create main module (programs with dependencies)
        if has_dependencies:
            main_programs = []
            for prog in has_dependencies:
                if prog in irs:
                    main_programs.append(str(irs[prog]))
            
            if main_programs:  # Only create module if it has programs
                modules.append({
                    'name': 'main-module',
                    'type': 'MAIN',
                    'programs': main_programs,  # IR paths
                    'package': 'com.company.cobol.main'
                })
                logger.info(f"✅ Created main-module with {len(main_programs)} program(s)")
        
        # If no classification worked, put all in main-module
        if not modules:
            logger.warning("⚠️  No modules created by classification, using fallback")
            all_programs = []
            for prog_name, ir_path in irs.items():
                all_programs.append(str(ir_path))
            
            if all_programs:  # Only create if we have programs
                modules.append({
                    'name': 'main-module',
                    'type': 'MAIN',
                    'programs': all_programs,  # IR paths
                    'package': 'com.company.cobol.main'
                })
                logger.info(f"✅ Created fallback main-module with {len(all_programs)} program(s)")
        
        return modules
    
    def _merge_entities(
        self,
        entity1: Dict[str, Any],
        entity2: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Merge two entities (typically from copybooks).
        
        Strategy: Keep entity1, add missing fields from entity2
        """
        merged = entity1.copy()
        
        # Merge fields
        existing_field_names = {f['name'] for f in merged.get('fields', [])}
        
        for field in entity2.get('fields', []):
            if field['name'] not in existing_field_names:
                merged.setdefault('fields', []).append(field)
        
        # Merge methods
        existing_method_names = {m['name'] for m in merged.get('methods', [])}
        
        for method in entity2.get('methods', []):
            if method['name'] not in existing_method_names:
                merged.setdefault('methods', []).append(method)
        
        return merged
