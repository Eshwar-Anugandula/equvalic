    def _stage7_generate_code(
        self,
        unified_blueprint_path: str,
        project_name: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Stage 7: Cross-module code generation using deduplicated classes.
        
        âœ… NEW: Uses generation_manifest.json with deduplicated classes
        âœ… Eliminates duplicate COPYBOOK entities
        âœ… Enforces SINGLE_OWNER policy
        """
        from ...generation.services.code_generator_service import CodeGeneratorService
        
        try:
            # Load unified architecture (ownership rules)
            architecture_path = Path(unified_blueprint_path).parent / "unified_architecture.json"
            if architecture_path.exists():
                with open(architecture_path, 'r') as f:
                    architecture = json.load(f)
                logger.info("  âœ“ Loaded unified architecture (v3.0)")
            else:
                # Fallback to unified blueprint
                with open(unified_blueprint_path, 'r') as f:
                    architecture = json.load(f)
                logger.warning("  âš  Using unified_blueprint.json (no unified_architecture.json found)")
            
            # Load generation manifest (deduplicated classes)
            # ðŸ†• V3.0: Try enriched manifest first, fallback to regular manifest
            enriched_manifest_path = Path(unified_blueprint_path).parent / "enriched_manifest.json"
            manifest_path = Path(unified_blueprint_path).parent / "generation_manifest.json"
            
            logger.info(f"  ðŸ“‹ Checking for manifests:")
            logger.info(f"     Enriched: {enriched_manifest_path} (exists: {enriched_manifest_path.exists()})")
            logger.info(f"     Regular: {manifest_path} (exists: {manifest_path.exists()})")
            
            if enriched_manifest_path.exists():
                with open(enriched_manifest_path, 'r') as f:
                    manifest = json.load(f)
                all_classes = manifest.get('classes', [])
                logger.info(f"  âœ… Using enriched manifest with {len(all_classes)} field-rich classes")
                logger.info(f"  ðŸ“Š Field enrichment metadata: {manifest.get('enrichment_metadata', {})}")
                
                # Count classes with fields
                domain_classes = [c for c in all_classes if c.get('type') == 'DOMAIN']
                classes_with_fields = [c for c in domain_classes if c.get('fields')]
                logger.info(f"  ï¿½ Domain classes: {len(domain_classes)}, with fields: {len(classes_with_fields)}")
                
            elif manifest_path.exists():
                with open(manifest_path, 'r') as f:
                    manifest = json.load(f)
                # âœ… FIX: Manifest uses 'classes' not 'generated_classes'
                all_classes = manifest.get('classes', manifest.get('generated_classes', []))
                logger.warning(f"  âš ï¸  Using regular manifest (no enriched manifest found)")
                logger.warning(f"  âš ï¸  Domain classes may be empty - consider running field enrichment")
                logger.info(f"  ðŸ“‹ Loaded generation manifest with {len(all_classes)} classes")
                
            else:
                # Fallback to unified blueprint classes
                all_classes = architecture.get('classes', [])
                logger.warning(f"  âš ï¸  Using classes from unified_blueprint.json ({len(all_classes)} classes)")
                logger.warning(f"  âš ï¸  No manifest found - domain classes will likely be empty")
            
            # ðŸ†• V3.0: Skip old field enrichment if using enriched manifest
            if not enriched_manifest_path.exists():
                # âœ… LEGACY: Enrich manifest classes with field data from blueprint.json
                # This fixes the empty domain classes issue (CRITICAL-001)
                logger.info("  ðŸ”§ Enriching manifest classes with field data from blueprints...")
                
                # Find all blueprint files in analysis folder
                analysis_dir = output_dir / "analysis" / "analysis"
                blueprint_files = list(analysis_dir.glob("batch_*/summary/blueprint.json"))
                
                # Also load IR files for fallback (when blueprint has no fields)
                ir_files = list(analysis_dir.glob("batch_*/ir/IR.json"))
                ir_map = {}
                
                if ir_files:
                    logger.info(f"  ðŸ“‹ Loading IR files for field fallback...")
                    for ir_file in ir_files:
                        try:
                            with open(ir_file, 'r') as f:
                                ir_data = json.load(f)
                        
                            # Extract records from IR
                            for record in ir_data.get('data_model', {}).get('records', []):
                                record_name = record.get('name')
                                if record_name:
                                    ir_map[record_name] = record
                            
                            logger.debug(f"    Loaded {len(ir_data.get('data_model', {}).get('records', []))} records from {ir_file.name}")
                        except Exception as e:
                            logger.warning(f"    âš ï¸  Failed to load IR {ir_file}: {e}")
                
                logger.info(f"  âœ“ Loaded {len(ir_map)} records from {len(ir_files)} IR file(s)")
                
                if blueprint_files:
                    # Load all blueprints and create entity map
                    entity_map = {}
                    for blueprint_file in blueprint_files:
                        try:
                            with open(blueprint_file, 'r') as f:
                                blueprint = json.load(f)
                            
                            # Extract entities from blueprint
                            for entity in blueprint.get('entities', []):
                                entity_name = entity.get('name')
                                if entity_name:
                                    entity_map[entity_name] = entity
                            
                            logger.debug(f"    Loaded {len(blueprint.get('entities', []))} entities from {blueprint_file.name}")
                        except Exception as e:
                            logger.warning(f"    âš ï¸  Failed to load blueprint {blueprint_file}: {e}")
                    
                    logger.info(f"  âœ“ Loaded {len(entity_map)} entities from {len(blueprint_files)} blueprint(s)")
                    
                    # Helper function to convert COBOL names to Java camelCase
                    def cobol_to_java_name(cobol_name: str) -> str:
                        """Convert COBOL-FIELD-NAME to camelCase."""
                        if not cobol_name or '-' not in cobol_name:
                            return cobol_name
                        parts = cobol_name.lower().split('-')
                        return parts[0] + ''.join(word.capitalize() for word in parts[1:])
                    
                    # Enrich manifest classes with field data
                    enriched_count = 0
                    sanitized_count = 0
                    deduplicated_count = 0
                    
                    for cls in all_classes:
                        if cls.get('type') == 'DOMAIN':
                            entity_name = cls.get('name')
                            if entity_name in entity_map:
                                entity = entity_map[entity_name]
                                
                                # Get fields from entity
                                fields = entity.get('fields', [])
                                
                                # âœ… IR FALLBACK: If blueprint has no fields, try IR
                                if not fields:
                                    mapped_from = entity.get('mapped_from_record', entity_name)
                                    if mapped_from in ir_map:
                                        ir_record = ir_map[mapped_from]
                                        ir_fields = ir_record.get('fields', [])
                                        
                                        # Convert IR fields to blueprint format
                                        fields = []
                                        for ir_field in ir_fields:
                                            # Use java_name if available, otherwise convert
                                            java_name = ir_field.get('java_name')
                                            if not java_name:
                                                cobol_name = ir_field.get('name', '')
                                                java_name = cobol_to_java_name(cobol_name)
                                            
                                            fields.append({
                                                'name': java_name,
                                                'type': ir_field.get('type', 'String'),
                                                'mapped_from_field': ir_field.get('name'),
                                                'pic': ir_field.get('pic'),
                                                'level': ir_field.get('level')
                                            })
                                        
                                        logger.info(f"    âœ“ Using {len(fields)} fields from IR for {entity_name}")
                                
                                # âœ… NEW FIX: Sanitize field names (CRITICAL-002)
                                # Convert COBOL names with hyphens to camelCase
                                sanitized_fields = []
                                seen_names = set()  # Track to avoid duplicates
                                
                                for field in fields:
                                    field_name = field.get('name', '')
                                    
                                    # Check if field name has hyphens (invalid Java)
                                    if '-' in field_name:
                                        # Convert to camelCase
                                        java_name = cobol_to_java_name(field_name)
                                        field['name'] = java_name
                                        sanitized_count += 1
                                        logger.debug(f"      Sanitized: {field_name} â†’ {java_name}")
                                    
                                    # Deduplicate: skip if we've seen this name
                                    if field['name'] in seen_names:
                                        deduplicated_count += 1
                                        logger.debug(f"      Skipped duplicate: {field['name']}")
                                        continue
                                    
                                    seen_names.add(field['name'])
                                    sanitized_fields.append(field)
                                
                                # Add sanitized field data from blueprint
                                cls['records'] = [{
                                    'name': entity.get('mapped_from_record', entity_name),
                                    'fields': sanitized_fields
                                }]
                                cls['fields'] = sanitized_fields
                                cls['boolean_methods'] = entity.get('boolean_methods', [])
                                
                                field_count = len(sanitized_fields)
                                enriched_count += 1
                                logger.debug(f"    âœ“ Enriched {entity_name} with {field_count} fields")
                    
                    logger.info(f"  âœ… Enriched {enriched_count} DOMAIN classes with field data")
                    if sanitized_count > 0:
                        logger.info(f"  âœ… Sanitized {sanitized_count} field names (removed hyphens)")
                    if deduplicated_count > 0:
                        logger.info(f"  âœ… Removed {deduplicated_count} duplicate fields")
                    
                    if enriched_count == 0:
                        logger.warning("  âš ï¸  No DOMAIN classes were enriched - check entity name mapping")
                
                else:
                    logger.warning(f"  âš ï¸  No blueprint files found in {analysis_dir}, classes may have no fields")
            else:
                # Using enriched manifest - no need for legacy enrichment
                logger.info("  âœ… Using enriched manifest - skipping legacy field enrichment")
            
            modules = architecture.get('modules', [])
            if not modules:
                logger.warning("  No modules found in architecture")
                return {
                    'success': False,
                    'error': 'No modules in architecture'
                }
            
            # Validate no duplicate entities
            logger.info("  Validating entity ownership...")
            entity_ownership = architecture.get('entity_ownership', {})
            seen_entities = {}
            
            for cls in all_classes:
                if cls.get('type') == 'DOMAIN':
                    cls_name = cls.get('name')
                    cls_package = cls.get('package')
                    
                    if cls_name in seen_entities:
                        prev_package = seen_entities[cls_name]
                        if prev_package != cls_package:
                            logger.error(f"  âŒ Duplicate entity: {cls_name} in {cls_package} and {prev_package}")
                            return {
                                'success': False,
                                'error': f"Duplicate entity detected: {cls_name}"
                            }
                    else:
                        seen_entities[cls_name] = cls_package
                    
                    # Check ownership
                    if cls_name in entity_ownership:
                        expected_package = entity_ownership[cls_name].get('canonical_package')
                        if expected_package and cls_package != expected_package:
                            logger.error(f"  âŒ Entity {cls_name} in wrong package: {cls_package} (expected {expected_package})")
                            return {
                                'success': False,
                                'error': f"Entity {cls_name} violates ownership rules"
                            }
            
            logger.info(f"  âœ“ Validated {len(seen_entities)} unique entities (no duplicates)")
            
            # Initialize code generator
            code_generator = CodeGeneratorService()
            
            generated_modules = []
            base_package = architecture.get('base_package', 'com.company.cobol')
            
            # âœ… FIX: Extract ALL entities/services/repositories for LLM context
            # These are needed by ALL modules, not just the module they're defined in
            all_entities_for_llm = []
            all_services_for_llm = []
            all_repositories_for_llm = []
            
            for cls in all_classes:
                cls_type = cls.get('type')
                if cls_type == 'DOMAIN':
                    # Convert class to entity format for LLM
                    entity = {
                        'name': cls.get('name'),
                        'mapped_from_record': cls.get('mapped_from', cls.get('name')),
                        'fields': cls.get('fields', [])
                    }
                    all_entities_for_llm.append(entity)
                elif cls_type == 'SERVICE':
                    all_services_for_llm.append({
                        'name': cls.get('name'),
                        'mapped_from': cls.get('mapped_from')
                    })
                elif cls_type == 'REPOSITORY':
                    all_repositories_for_llm.append({
                        'name': cls.get('name'),
                        'entity': cls.get('name', '').replace('Repository', '')
                    })
            
            logger.info(f"  ðŸ“‹ Extracted for LLM context: {len(all_entities_for_llm)} entities, {len(all_services_for_llm)} services, {len(all_repositories_for_llm)} repositories")
            
            # Generate code for each module using deduplicated classes
            for module in modules:
                module_name = module['name']
                console.info(f"ðŸ“¦ Module: {module_name}")
                logger.info(f"  Generating code for module: {module_name}")
                
                # Filter classes for THIS module
                module_classes = [c for c in all_classes if c.get('module') == module_name]
                
                if not module_classes:
                    console.info(f"   âŠ˜ No classes for {module_name}, skipping")
                    logger.info(f"    No classes for {module_name}, skipping")
                    continue
                    
                # Count classes by type
                class_counts = {}
                for cls in module_classes:
                    cls_type = cls.get('type', 'UNKNOWN')
                    class_counts[cls_type] = class_counts.get(cls_type, 0) + 1
                
                # Show class breakdown
                breakdown = ", ".join([f"{count} {cls_type}" for cls_type, count in class_counts.items()])
                console.info(f"   ðŸ“ Generating {len(module_classes)} classes ({breakdown})")
                logger.info(f"    Generating {len(module_classes)} classes: {breakdown}")
                
                # Create synthetic blueprint with this module's classes
                # âœ… FIX: Include ALL entities/services/repositories for LLM context (not just this module's)
                # Services need to know about entities from other modules!
                synthetic_blueprint = {
                    'artifact_type': 'SPRING_BOOT_APPLICATION',
                    'base_package': base_package,
                    'classes': module_classes,
                    'entities': all_entities_for_llm,  # âœ… ALL entities for LLM context
                    'services': all_services_for_llm,  # âœ… ALL services for LLM context
                    'repositories': all_repositories_for_llm,  # âœ… ALL repositories for LLM context
                    'metadata': {
                        'enhanced': True,
                        'module': module_name
                    }
                }
                
                # Generate code for this module
                module_output_dir = output_dir / "generation" / project_name / module_name
                
                result = code_generator.generate_code_from_blueprint(
                    blueprint=synthetic_blueprint,  # âœ… Use deduplicated classes
                    output_dir=module_output_dir,
                    module_name=module_name
                )
                
                if result.get('success'):
                    generated_modules.append({
                        'name': module_name,
                        'classes_count': len(module_classes),
                        'output_dir': str(module_output_dir)
                    })
                    console.success(f"   âœ“ Generated {len(module_classes)} classes")
                    logger.info(f"    âœ“ Generated {len(module_classes)} classes for {module_name}")
                else:
                    console.error(f"   âœ— Failed: {result.get('error')}")
                    logger.error(f"    âœ— Failed to generate {module_name}: {result.get('error')}")
            
            # âœ… NEW: Force service generation for any missing services
            logger.info("ðŸ”§ Checking for missing service classes...")
            self._ensure_service_generation(output_dir, project_name, all_classes)
            
            # âœ… NEW: Generate Spring Boot application class
            logger.info("ðŸ”§ Generating Spring Boot application class...")
            self._generate_application_class(output_dir, project_name)
            
            return {
                'success': True,
                'modules': generated_modules,
                'total_classes': len(all_classes),
                'unique_entities': len(seen_entities)
            }
            
        except Exception as e:
            logger.error(f"  âœ— Code generation failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _ensure_service_generation(self, output_dir: Path, project_name: str, all_classes: List[Dict]) -> None:
        """
        Ensure all SERVICE classes are generated
        
        Args:
            output_dir: Output directory
            project_name: Project name
            all_classes: All classes from manifest
        """
        try:
            from modules.generation.generators.service_generator import ServiceGenerator
            
            # Find SERVICE classes
            service_classes = [cls for cls in all_classes if cls.get('type') == 'SERVICE']
            
            if not service_classes:
                logger.info("  No SERVICE classes found")
                return
            
            logger.info(f"  Found {len(service_classes)} SERVICE classes to check")
            
            service_generator = ServiceGenerator()
            generated_count = 0
            
            for service_cls in service_classes:
                service_name = service_cls.get('name', 'UnknownService')
                package = service_cls.get('package', 'com.company.util.service')
                mapped_from = service_cls.get('mapped_from', 'UNKNOWN')
                
                # Check if service file already exists
                service_file_path = self._get_service_file_path(output_dir, project_name, package, service_name)
                
                if service_file_path.exists():
                    logger.info(f"    âœ“ {service_name} already exists")
                    continue
                
                logger.info(f"    ðŸ”§ Generating missing service: {service_name}")
                
                # Try to find IR data
                ir_data = self._find_ir_data_for_service(output_dir, mapped_from)
                
                if not ir_data:
                    # Create minimal IR data for template generation
                    ir_data = {
                        'procedure_division': {
                            'paragraphs': [
                                {'name': 'MAIN-PROGRAM', 'statements': []},
                                {'name': 'INITIALIZATION-SECTION', 'statements': []}
                            ]
                        }
                    }
                    logger.info(f"      Using minimal IR data for {service_name}")
                
                # Generate service
                service_def = {
                    'name': service_name,
                    'package': package,
                    'mapped_from': mapped_from
                }
                
                try:
                    service_code = service_generator.generate(service_def, ir_data)
                    
                    if service_code:
                        # Save service file
                        service_file_path.parent.mkdir(parents=True, exist_ok=True)
                        service_file_path.write_text(service_code, encoding='utf-8')
                        generated_count += 1
                        logger.info(f"      âœ… Generated {service_name}")
                    else:
                        logger.info(f"      âŠ˜ Skipped {service_name} (main program)")
                        
                except Exception as e:
                    logger.error(f"      âœ— Failed to generate {service_name}: {e}")
            
            if generated_count > 0:
                logger.info(f"  âœ… Generated {generated_count} missing service classes")
            else:
                logger.info(f"  âŠ˜ No missing service classes to generate")
                
        except Exception as e:
            logger.error(f"Service generation check failed: {e}")
    
    def _generate_application_class(self, output_dir: Path, project_name: str) -> None:
        """
        Generate Spring Boot application class
        
        Args:
            output_dir: Output directory
            project_name: Project name
        """
        try:
            from modules.generation.generators.application_generator import ApplicationGenerator
            
            # Check if application class already exists
            app_dir = output_dir / "generation" / project_name / "main-module" / "src" / "main" / "java" / "com" / "company" / "main"
            app_file = app_dir / f"{project_name.capitalize()}Application.java"
            
            if app_file.exists():
                logger.info("  âœ“ Application class already exists")
                return
            
            logger.info(f"  ðŸ”§ Generating Spring Boot application class...")
            
            app_generator = ApplicationGenerator()
            app_code = app_generator.generate(project_name, "com.company")
            
            # Save application class
            app_dir.mkdir(parents=True, exist_ok=True)
            app_file.write_text(app_code, encoding='utf-8')
            
            logger.info(f"  âœ… Generated application class: {app_file.name}")
            
            # Also generate application.properties
            props_dir = output_dir / "generation" / project_name / "main-module" / "src" / "main" / "resources"
            props_file = props_dir / "application.properties"
            
            if not props_file.exists():
                props_dir.mkdir(parents=True, exist_ok=True)
                props_content = app_generator.generate_application_properties(project_name)
                props_file.write_text(props_content, encoding='utf-8')
                logger.info(f"  âœ… Generated application.properties")
            
        except Exception as e:
            logger.error(f"Application class generation failed: {e}")
    
    def _get_service_file_path(self, output_dir: Path, project_name: str, package: str, service_name: str) -> Path:
        """
        Get the file path for a service class
        
        Args:
            output_dir: Output directory
            project_name: Project name
            package: Java package
            service_name: Service class name
            
        Returns:
            Path to service file
        """
        # Convert package to path
        package_path = package.replace('.', '/')
        
        # Build full path
        return output_dir / "generation" / project_name / "util-module" / "src" / "main" / "java" / package_path / f"{service_name}.java"
    
    def _find_ir_data_for_service(self, output_dir: Path, mapped_from: str) -> Optional[Dict]:
        """
        Find IR data for a service
        
        Args:
            output_dir: Output directory
            mapped_from: COBOL program name
            
        Returns:
            IR data or None
        """
        if not mapped_from or mapped_from == 'UNKNOWN':
            return None
        
        # Look for IR files in analysis directory
        analysis_dir = output_dir / "analysis" / "analysis"
        
        # Try different patterns
        patterns = [
            f"batch_{mapped_from.lower()}/ir/IR.json",
            f"batch_{mapped_from.upper()}/ir/IR.json",
            f"**/batch_*/ir/IR.json"
        ]
        
        for pattern in patterns:
            for ir_path in analysis_dir.glob(pattern):
                try:
                    with open(ir_path) as f:
                        ir_data = json.load(f)
                    logger.debug(f"Found IR data at: {ir_path}")
                    return ir_data
                except Exception as e:
                    logger.warning(f"Failed to load IR from {ir_path}: {e}")
        
        return None
                    
    def _stage8_generate_maven_project(
        self,
        unified_blueprint_path: str,
        output_dir: Path,
        project_name: str,
        codegen_result: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Stage 8: Multi-module Maven project generation.
        
        Args:
            unified_blueprint_path: Path to unified blueprint
            output_dir: Output directory
            project_name: Project name
            codegen_result: Optional code generation result from Stage 7
        """
        from .maven_project_generator import MavenProjectGenerator
        
        generator = MavenProjectGenerator()
        result = generator.generate_multi_module_project(
            Path(unified_blueprint_path),
            output_dir / "generation",
            project_name,
            codegen_result  # Pass codegen_result
        )
        
        return result
    
    def _stage9_maven_build(
        self,
        project_dir: Path
    ) -> Dict[str, Any]:
        """
        Stage 9: Maven Build & Compilation.
        
        Runs:
        1. mvn clean
        2. mvn compile
        3. Captures compilation output
        
        Returns build results with compilation status and output.
        """
        import subprocess
        
        logger.info(f"  Running Maven build in: {project_dir}")
        
        result = {
            'success': False,
            'clean_status': 'not_run',
            'compile_status': 'not_run',
            'clean_output': '',
            'compile_output': '',
            'error': None,
            'spring_boot_note': 'Run manually: mvn spring-boot:run (in project directory)'
        }
        
        try:
            # Check if Maven is available
            try:
                subprocess.run(
                    ['mvn', '--version'],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
            except (FileNotFoundError, subprocess.TimeoutExpired):
                result['error'] = 'Maven not found or not accessible'
                logger.warning("  âš  Maven not found, skipping build")
                return result
            
            # Step 1: mvn clean
            logger.info("  Running: mvn clean...")
            clean_process = subprocess.run(
                ['mvn', 'clean'],
                cwd=project_dir,
                capture_output=True,
                text=True,
                timeout=120  # 2 minutes
            )
            
            result['clean_output'] = clean_process.stdout
            
            if clean_process.returncode == 0:
                result['clean_status'] = 'success'
                logger.info("  âœ“ mvn clean completed")
            else:
                result['clean_status'] = 'failed'
                result['error'] = f"mvn clean failed: {clean_process.stderr[:200]}"
                logger.error(f"  âœ— mvn clean failed: {clean_process.stderr[:200]}")
                return result
            
            # Step 2: mvn compile
            logger.info("  Running: mvn compile...")
            compile_process = subprocess.run(
                ['mvn', 'compile'],
                cwd=project_dir,
                capture_output=True,
                text=True,
                timeout=300  # 5 minutes
            )
            
            result['compile_output'] = compile_process.stdout
            
            if compile_process.returncode == 0:
                result['compile_status'] = 'success'
                result['success'] = True
                logger.info("  âœ“ mvn compile completed successfully")
                
                # Extract compilation summary
                output_lines = compile_process.stdout.split('\n')
                for line in output_lines:
                    if 'BUILD SUCCESS' in line:
                        result['build_success_line'] = line.strip()
                    elif 'Total time' in line:
                        result['build_time_line'] = line.strip()
            else:
                result['compile_status'] = 'failed'
                result['error'] = f"mvn compile failed: {compile_process.stderr[:200]}"
                logger.error(f"  âœ— mvn compile failed")
                logger.error(f"  Error: {compile_process.stderr[:500]}")
                
                # Still mark as partial success if clean worked
                result['success'] = False
            
            return result
            
        except subprocess.TimeoutExpired as e:
            result['error'] = f"Maven command timeout: {str(e)}"
            logger.error(f"  âœ— Maven command timeout: {e}")
            return result
        except Exception as e:
            result['error'] = f"Maven build error: {str(e)}"
            logger.error(f"  âœ— Maven build error: {e}", exc_info=True)
            return result
    
    def _display_maven_results(self, build_result: Dict[str, Any]) -> None:
        """Display Maven build results in a formatted box."""
        
        box_width = 80
        border = "=" * box_width
        
    
    def _generate_phase3c_files(
        self,
        project_name: str,
        output_dir: Path,
        manifest: Dict[str, Any]
    ) -> bool:
        """
        Generate Phase 3C files (main application + controllers + config).
        
        Args:
            project_name: Project name
            output_dir: Output directory
            manifest: Generation manifest with all classes
        
        Returns:
            True if generation successful, False if no SERVICE classes
        """
        from modules.generation.generators.main_application_generator import MainApplicationGenerator
        from modules.generation.generators.controller_generator import ControllerGenerator
        from modules.generation.generators.application_properties_generator import ApplicationPropertiesGenerator
        
        # Find SERVICE classes in util-module (exclude skipped ones)
        all_classes = manifest.get('classes', [])
        service_classes = [
            cls for cls in all_classes
            if cls.get('type') == 'SERVICE' and cls.get('module') == 'util-module'
        ]
        
        if not service_classes:
            logger.info("No SERVICE classes found, skipping Phase 3C generation")
            return False
        
        # Filter out services that were actually generated (check if file exists)
        util_module_dir = output_dir / "generation" / project_name / "util-module"
        generated_services = []
        
        for svc in service_classes:
            service_name = svc.get('name')
            service_file = util_module_dir / "src" / "main" / "java" / "com" / "company" / "cobol" / "utilmodule" / "service" / f"{service_name}.java"
            
            if service_file.exists():
                generated_services.append(svc)
                logger.info(f"  Found generated service: {service_name}")
            else:
                logger.info(f"  Skipping service (not generated): {service_name}")
        
        if not generated_services:
            logger.info("No generated SERVICE classes found, skipping Phase 3C generation")
            return False
        
        logger.info(f"Generating Phase 3C files for {len(generated_services)} services...")
        
        # Paths
        main_module_dir = output_dir / "generation" / project_name / "main-module"
        java_dir = main_module_dir / "src" / "main" / "java" / "com" / "company" / "cobol" / "mainmodule"
        resources_dir = main_module_dir / "src" / "main" / "resources"
        
        # Create directories
        java_dir.mkdir(parents=True, exist_ok=True)
        resources_dir.mkdir(parents=True, exist_ok=True)
        (java_dir / "controller").mkdir(exist_ok=True)
        
        # 1. Generate MainApplication
        main_app_gen = MainApplicationGenerator()
        main_app_code = main_app_gen.generate(
            project_name=project_name,
            base_package="com.company.cobol.mainmodule",
            service_packages=["com.company.cobol.utilmodule", "com.company.cobol.sharedmodule"]
        )
        
        # Write MainApplication.java
        class_name = main_app_gen._to_pascal_case(project_name) + "Application"
        main_app_path = java_dir / f"{class_name}.java"
        with open(main_app_path, 'w') as f:
            f.write(main_app_code)
        logger.info(f"  âœ“ Generated {class_name}.java")
        
        # 2. Generate Controller
        controller_gen = ControllerGenerator()
        
        # âœ… FIX: Get actual entity names from manifest
        # Construct manifest path from output_dir
        manifest_path = output_dir / "generation" / "unified" / "generation_manifest.json"
        entity_names = []
        if manifest_path.exists():
            try:
                with open(manifest_path, 'r') as f:
                    manifest_data = json.load(f)
                entity_names = [
                    cls['name'] for cls in manifest_data.get('classes', [])
                    if cls.get('type') == 'DOMAIN'
                ]
                logger.info(f"  Found {len(entity_names)} entity classes in manifest")
            except Exception as e:
                logger.warning(f"  Could not load manifest: {e}")
        
        # Determine request/response types
        if len(entity_names) >= 2:
            # Use first two entities as request/response
            request_type = entity_names[0]
            response_type = entity_names[1]
            logger.info(f"  Using entities: {request_type} (request), {response_type} (response)")
        elif len(entity_names) == 1:
            # Use same entity for both
            request_type = entity_names[0]
            response_type = entity_names[0]
            logger.info(f"  Using entity: {request_type} (request and response)")
        else:
            # No entities - skip controller generation
            logger.warning("  No entity classes found - skipping controller generation")
            request_type = None
            response_type = None
        
        # âœ… TEMPORARY FIX: Skip controller generation until we have proper method mapping
        # The controller generator creates method calls that don't match actual service methods
        # TODO: Implement proper service-to-controller method mapping
        if request_type and response_type:
            logger.info("  âŠ˜ Skipping controller generation (method mapping not implemented)")
            logger.info("  Note: Controllers can be added manually after reviewing service methods")
            request_type = None  # Force skip
            response_type = None
        
        # Only generate controller if we have entities AND proper mapping
        if request_type and response_type:
            # Build service definitions (only for generated services)
            services = []
            for svc in generated_services:
                service_name = svc.get('name')
                # Derive method name and endpoint from service name
                if 'Sum' in service_name:
                    method = 'add'
                    endpoint = '/add'
                elif 'Multiplication' in service_name:
                    method = 'multiply'
                    endpoint = '/multiply'
                elif 'Division' in service_name:
                    method = 'divide'
                    endpoint = '/divide'
                elif 'Subtraction' in service_name:
                    method = 'subtract'
                    endpoint = '/subtract'
                else:
                    # Generic: lowercase first word
                    method = service_name.replace('Service', '').replace('ServiceService', '').lower()
                    endpoint = f'/{method}'
                
                services.append({
                    'name': service_name,
                    'package': svc.get('package'),
                    'method': method,
                    'input_type': request_type,  # âœ… Use actual entity
                    'output_type': response_type,  # âœ… Use actual entity
                    'endpoint': endpoint
                })
            
            controller_code = controller_gen.generate(
                controller_name="MathController",
                base_package="com.company.cobol.mainmodule.controller",
                services=services,
                base_path="/api/math"
            )
            
            # Write Controller
            controller_path = java_dir / "controller" / "MathController.java"
            with open(controller_path, 'w') as f:
                f.write(controller_code)
            logger.info(f"  âœ“ Generated MathController.java")
        else:
            logger.info("  âŠ˜ Skipped controller generation (no entities available)")
        
        # 3. Generate application.properties
        props_gen = ApplicationPropertiesGenerator()
        props_content = props_gen.generate(
            project_name=project_name,
            server_port=8080,
            database_type="h2",
            enable_h2_console=True
        )
        
        # Write application.properties
        props_path = resources_dir / "application.properties"
        with open(props_path, 'w') as f:
            f.write(props_content)
        logger.info(f"  âœ“ Generated application.properties")
        
        return True
    
        logger.info("\n" + border)
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Title
        title = "MAVEN BUILD & COMPILATION RESULTS"
        padding = (box_width - len(title) - 2) // 2
        logger.info("â•‘" + " " * padding + title + " " * (box_width - len(title) - padding - 2) + "â•‘")
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        logger.info(border)
        
        # Clean status
        clean_status = build_result.get('clean_status', 'not_run')
        clean_icon = "âœ“" if clean_status == 'success' else "âœ—" if clean_status == 'failed' else "âŠ˜"
        logger.info(f"â•‘  {clean_icon} mvn clean:    {clean_status.upper():<{box_width - 20}}â•‘")
        
        # Compile status
        compile_status = build_result.get('compile_status', 'not_run')
        compile_icon = "âœ“" if compile_status == 'success' else "âœ—" if compile_status == 'failed' else "âŠ˜"
        logger.info(f"â•‘  {compile_icon} mvn compile:  {compile_status.upper():<{box_width - 20}}â•‘")
        
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Build details
        if build_result.get('success'):
            if build_result.get('build_success_line'):
                line = build_result['build_success_line']
                logger.info(f"â•‘  {line:<{box_width - 4}}â•‘")
            
            if build_result.get('build_time_line'):
                line = build_result['build_time_line']
                logger.info(f"â•‘  {line:<{box_width - 4}}â•‘")
            
            # Output size
            output_lines = len(build_result.get('compile_output', '').split('\n'))
            logger.info(f"â•‘  Compilation output: {output_lines} lines{' ' * (box_width - 32)}â•‘")
        elif build_result.get('error'):
            error_msg = build_result['error'][:box_width - 10]
            logger.info(f"â•‘  Error: {error_msg:<{box_width - 12}}â•‘")
        
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        logger.info("â•‘" + "â”€" * (box_width - 2) + "â•‘")
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Spring Boot note
        note = "To run the application (from module directory):"
        logger.info(f"â•‘  {note:<{box_width - 4}}â•‘")
        
        # Get project directory and construct module path
        project_dir = build_result.get('project_dir', 'project')
        module_path = f"{project_dir}/main-module"
        
        logger.info(f"â•‘  cd {module_path:<{box_width - 8}}â•‘")
        logger.info(f"â•‘  mvn spring-boot:run{' ' * (box_width - 24)}â•‘")
        
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        logger.info(border)
        logger.info("")

    def _deduplicate_java_files(
        self,
        all_files: List[Path],
        temp_dirs: List[Path]
    ) -> List[Path]:
        """
        Deduplicate Java files from multiple programs.
        
        Rules:
        - Services: Keep all (unique per program)
        - Entities/Domain: Keep first, skip duplicates
        - DAOs: Keep first, skip duplicates
        - Utils: Keep first (CobolMath, Application)
        """
        seen_classes = {}
        unique_files = []
        
        for file_path in all_files:
            # Extract class name from file
            class_name = file_path.stem
            
            # Determine file type by directory
            parts = file_path.parts
            if 'service' in parts:
                # Services: Keep all (each program has unique service)
                unique_files.append(file_path)
            elif 'domain' in parts or 'entity' in parts:
                # Domain/Entity: Deduplicate by class name
                if class_name not in seen_classes:
                    seen_classes[class_name] = file_path
                    unique_files.append(file_path)
                else:
                    logger.debug(f"      Skipping duplicate entity: {class_name}")
            elif 'dao' in parts:
                # DAO: Deduplicate by class name
                if class_name not in seen_classes:
                    seen_classes[class_name] = file_path
                    unique_files.append(file_path)
                else:
                    logger.debug(f"      Skipping duplicate DAO: {class_name}")
            elif 'utils' in parts or class_name in ['Application', 'CobolMath']:
                # Utils: Deduplicate
                if class_name not in seen_classes:
                    seen_classes[class_name] = file_path
                    unique_files.append(file_path)
                else:
                    logger.debug(f"      Skipping duplicate util: {class_name}")
            else:
                # Unknown type: Keep it
                unique_files.append(file_path)
        
        return unique_files
    
    def _copy_merged_files(
        self,
        files: List[Path],
        project_output_dir: Path,
        base_package: str
    ) -> Dict[str, Path]:
        """
        Copy merged Java files to final project directory, preserving module structure.
        
        âœ… NEW: Handles module-based paths from enhanced blueprints.
        Enhanced blueprints generate paths like: "util-module/src/main/java/com/company/..."
        This method preserves the module structure when copying files.
        
        Args:
            files: List of source file paths (may contain module prefixes)
            project_output_dir: Base project directory
            base_package: Base package name (for legacy paths)
            
        Returns:
            Dict of module_name -> java_dir_path
        """
        import shutil
        import re
        
        module_dirs = {}
        files_by_module = {}  # Track files per module for logging
        
        for src_file in files:
            # Convert to string for pattern matching
            src_str = str(src_file).replace("\\", "/")
            
            # âœ… Check if source path contains module prefix (enhanced blueprint)
            # Pattern: "shared-module/src/main/java/" or "util-module/src/main/java/"
            module_pattern = r"([a-z]+-module|maindriver-module)/src/main/java/"
            module_match = re.search(module_pattern, src_str)
            
            if module_match:
                # âœ… Enhanced blueprint path - preserve module structure
                module_name = module_match.group(1)
                
                # Extract package path after module/src/main/java/
                parts_after_java = src_str.split(f"{module_name}/src/main/java/")[1]
                
                # Create module directory structure
                module_dir = project_output_dir / module_name
                java_dir = module_dir / "src" / "main" / "java"
                java_dir.mkdir(parents=True, exist_ok=True)
                
                # Copy file to correct module
                dest_file = java_dir / parts_after_java
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dest_file)
                
                # Track for logging
                if module_name not in files_by_module:
                    files_by_module[module_name] = []
                files_by_module[module_name].append(parts_after_java)
                
                module_dirs[module_name] = java_dir
                logger.debug(f"      Copied to {module_name}: {parts_after_java}")
            else:
                # âŒ Legacy path - copy to main module (fallback)
                module_name = "main-module"
                java_dir = project_output_dir / module_name / "src" / "main" / "java"
                java_dir.mkdir(parents=True, exist_ok=True)
                
                # Find package structure in source path
                parts = src_file.parts
                try:
                    # Find where 'java' directory is
                    java_idx = parts.index('java')
                    # Everything after 'java' is the package structure
                    relative_path = Path(*parts[java_idx + 1:])
                    
                    # Copy to destination
                    dest_file = java_dir / relative_path
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dest_file)
                    
                    # Track for logging
                    if module_name not in files_by_module:
                        files_by_module[module_name] = []
                    files_by_module[module_name].append(str(relative_path))
                    
                    logger.debug(f"      Copied to {module_name}: {relative_path}")
                except (ValueError, IndexError) as e:
                    logger.warning(f"      Could not determine package for {src_file.name}: {e}")
                    # Fallback: copy to root of java dir
                    dest_file = java_dir / src_file.name
                    shutil.copy2(src_file, dest_file)
                    
                    if module_name not in files_by_module:
                        files_by_module[module_name] = []
                    files_by_module[module_name].append(src_file.name)
                
                module_dirs[module_name] = java_dir
        
        # Log summary
        logger.info(f"    âœ“ Files copied to {len(module_dirs)} module(s):")
        for module_name, file_list in files_by_module.items():
            logger.info(f"      - {module_name}: {len(file_list)} files")
        
        return module_dirs
    
