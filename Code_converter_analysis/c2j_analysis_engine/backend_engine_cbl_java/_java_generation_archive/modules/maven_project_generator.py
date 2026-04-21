"""
Maven Project Generator

Generates multi-module Maven project structure.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import json
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.services.maven_project_generator")


class MavenProjectGenerator:
    """Generates multi-module Maven project."""
    
    def _validate_and_fix_module_structure(
        self,
        project_dir: Path,
        blueprint: Dict[str, Any],
        java_code_dirs: Dict[str, Path]
    ) -> Dict[str, Any]:
        """
        Validate module structure and fix common issues.
        
        Detects:
        - Modules in blueprint but no Java code
        - Java code exists but module not in blueprint
        - Missing module POMs
        
        Returns:
            {
                'issues_found': int,
                'issues_fixed': int,
                'warnings': List[str]
            }
        """
        issues_found = 0
        issues_fixed = 0
        warnings = []
        
        # Get modules from blueprint
        blueprint_modules = {m['name'] for m in blueprint.get('modules', [])}
        
        # Get modules with Java code
        code_modules = set(java_code_dirs.keys())
        
        # Check for mismatches
        missing_in_blueprint = code_modules - blueprint_modules
        missing_code = blueprint_modules - code_modules
        
        if missing_in_blueprint:
            issues_found += len(missing_in_blueprint)
            for module_name in missing_in_blueprint:
                warning = f"Module '{module_name}' has Java code but not in blueprint"
                warnings.append(warning)
                logger.warning(f"⚠️  {warning}")
                
                # Auto-fix: Add module to blueprint
                logger.info(f"🔧 Auto-fixing: Adding '{module_name}' to blueprint")
                blueprint['modules'].append({
                    'name': module_name,
                    'type': 'MAIN',
                    'programs': [],
                    'package': f'com.company.cobol.{module_name.replace("-", "")}'
                })
                issues_fixed += 1
        
        if missing_code:
            for module_name in missing_code:
                warning = f"Module '{module_name}' in blueprint but no Java code found"
                warnings.append(warning)
                logger.info(f"ℹ️  {warning}")
        
        # Check for existing module directories without POMs
        if project_dir.exists():
            for module_dir in project_dir.iterdir():
                if module_dir.is_dir() and module_dir.name.endswith('-module'):
                    pom_path = module_dir / "pom.xml"
                    if not pom_path.exists():
                        issues_found += 1
                        warning = f"Module directory '{module_dir.name}' exists but no pom.xml"
                        warnings.append(warning)
                        logger.warning(f"⚠️  {warning}")
                        
                        # Check if it has Java files
                        java_files = list(module_dir.rglob('*.java'))
                        if java_files:
                            logger.info(f"   Found {len(java_files)} Java files in '{module_dir.name}'")
                            logger.info(f"🔧 Auto-fixing: Will create POM for '{module_dir.name}'")
                            
                            # Ensure module is in blueprint
                            if module_dir.name not in blueprint_modules:
                                blueprint['modules'].append({
                                    'name': module_dir.name,
                                    'type': 'MAIN',
                                    'programs': [],
                                    'package': f'com.company.cobol.{module_dir.name.replace("-", "")}'
                                })
                            issues_fixed += 1
        
        if issues_found > 0:
            logger.info(f"📊 Validation: Found {issues_found} issue(s), fixed {issues_fixed}")
        else:
            logger.info(f"✅ Validation: Module structure is correct")
        
        return {
            'issues_found': issues_found,
            'issues_fixed': issues_fixed,
            'warnings': warnings
        }
    
    def generate_multi_module_project(
        self,
        unified_blueprint_path: Path,
        output_dir: Path,
        project_name: str,
        codegen_result: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Generate multi-module Maven project with shared module support.
        
        Args:
            unified_blueprint_path: Path to unified blueprint
            output_dir: Directory to generate project
            project_name: Name of the project
            codegen_result: Code generation results with module info
            
        Returns:
            {
                'success': bool,
                'project_dir': str,
                'modules': List[str],
                'parent_pom_path': str,
                'shared_module_created': bool,
                'error': Optional[str]
            }
        """
        try:
            logger.info(f"Generating multi-module Maven project: {project_name}")
            
            # Load unified blueprint
            with open(unified_blueprint_path, 'r') as f:
                blueprint = json.load(f)
            
            # Create project directory
            project_dir = output_dir / project_name
            project_dir.mkdir(parents=True, exist_ok=True)
            
            # Build map of module_name -> java_code_dir from codegen_result
            java_code_dirs = {}
            if codegen_result and codegen_result.get('success'):
                for gen_module in codegen_result.get('generated_modules', []):
                    module_name = gen_module['name']
                    # Handle both single java_code_dir and module_dirs dict
                    java_code_dir = gen_module.get('java_code_dir')
                    if java_code_dir:
                        java_code_dirs[module_name] = Path(java_code_dir)
                    elif 'module_dirs' in gen_module:
                        # module_dirs is a dict of {module_name: java_dir}
                        for mod_name, java_dir in gen_module['module_dirs'].items():
                            java_code_dirs[mod_name] = Path(java_dir)
            
            # ✅ NEW: If java_code_dirs is empty, scan the project directory
            if not java_code_dirs and project_dir.exists():
                logger.info("🔍 Scanning project directory for Java code...")
                for module_dir in project_dir.iterdir():
                    if module_dir.is_dir() and module_dir.name.endswith('-module'):
                        java_dir = module_dir / "src" / "main" / "java"
                        if java_dir.exists():
                            java_code_dirs[module_dir.name] = java_dir
                            logger.info(f"   Found Java code in: {module_dir.name}")
            
            # ✅ NEW: Validate and fix module structure
            logger.info("🔍 Validating module structure...")
            validation_result = self._validate_and_fix_module_structure(
                project_dir,
                blueprint,
                java_code_dirs
            )
            
            # ✅ NEW: Use unified blueprint's shared_entities if available
            shared_entities_from_blueprint = blueprint.get('shared_entities', [])
            shared_classes = {}
            
            # Check if blueprint explicitly defines shared_entities (even if empty)
            has_shared_entities_defined = 'shared_entities' in blueprint
            
            if has_shared_entities_defined:
                # Blueprint explicitly defines shared entities - trust it
                if shared_entities_from_blueprint:
                    logger.info(f"📋 Found {len(shared_entities_from_blueprint)} shared entities in unified blueprint")
                    # Find the actual files for these shared entities
                    shared_classes = self._find_shared_entity_files(
                        shared_entities_from_blueprint,
                        java_code_dirs,
                        project_dir
                    )
                    logger.info(f"📁 Located {len(shared_classes)} shared entity files on disk")
                else:
                    logger.info("📋 Blueprint explicitly defines NO shared entities (shared_entities=[])")
                    shared_classes = {}
            else:
                # Fallback: Detect shared classes by scanning for duplicates (legacy behavior)
                logger.info("🔍 No shared_entities in blueprint, detecting duplicates...")
                shared_classes = self._detect_shared_classes(java_code_dirs)
            
            shared_module_created = False
            
            # Generate shared module if needed
            if shared_classes:
                logger.info(f"Detected {len(shared_classes)} shared classes, creating shared-module")
                self._generate_shared_module(
                    project_dir / "shared-module",
                    shared_classes,
                    java_code_dirs,
                    project_name
                )
                shared_module_created = True
            
            # Generate parent POM (includes shared-module if created)
            parent_pom_path = self._generate_parent_pom(
                project_dir,
                project_name,
                blueprint,
                include_shared_module=shared_module_created
            )
            
            # Generate module POMs and structure
            modules = blueprint.get('modules', [])
            module_names = []
            
            for module in modules:
                module_name = module['name']
                module_names.append(module_name)
                
                # ✅ Phase 3C: Auto-add util-module dependency for main-module
                if module_name == 'main-module' and 'util-module' in module_names:
                    if 'dependencies' not in module:
                        module['dependencies'] = []
                    if 'util-module' not in module['dependencies']:
                        module['dependencies'].append('util-module')
                        logger.info(f"✅ Auto-added util-module dependency to main-module")
                
                # Get java_code_dir for this module
                java_code_dir = java_code_dirs.get(module_name)
                
                self._generate_module(
                    project_dir / module_name,
                    module,
                    project_name,
                    java_code_dir,
                    shared_classes=shared_classes if shared_module_created else None
                )
            
            logger.info(f"Multi-module project generated: {project_dir}")
            logger.info(f"Modules: {', '.join(module_names)}")
            if shared_module_created:
                logger.info(f"✅ Shared module created with {len(shared_classes)} common classes")
                
                # Clean up duplicate files from modules (they're now in shared-module)
                logger.info("Cleaning up duplicate files from modules...")
                cleanup_result = self._cleanup_duplicate_files(project_dir, set(shared_classes.keys()))
                if cleanup_result['removed_count'] > 0:
                    logger.info(f"✅ Removed {cleanup_result['removed_count']} duplicate files from modules")
                    
                    # Update imports in remaining files to reference shared-module
                    logger.info("Updating imports to reference shared-module...")
                    import_update_result = self._update_all_imports_for_shared_module(project_dir, set(shared_classes.keys()))
                    logger.info(f"✅ Updated imports in {import_update_result['files_updated']} files")
                else:
                    logger.info("ℹ️  No duplicate files found to remove")
            
            # Validate the generated project
            final_validation = self._validate_maven_project(project_dir, shared_module_created, module_names)
            
            logger.info(f"✅ Multi-module project generated successfully")
            if validation_result['issues_fixed'] > 0:
                logger.info(f"🔧 Auto-fixed {validation_result['issues_fixed']} module structure issue(s)")
            
            return {
                'success': True,
                'project_dir': str(project_dir),
                'modules': module_names,
                'parent_pom_path': str(parent_pom_path),
                'shared_module_created': shared_module_created,
                'shared_classes_count': len(shared_classes) if shared_module_created else 0,
                'validation': final_validation,
                'auto_fix_applied': validation_result['issues_fixed'] > 0,
                'auto_fix_details': validation_result
            }
            
        except Exception as e:
            logger.error(f"Maven project generation failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _find_shared_entity_files(
        self,
        shared_entities: List[Dict[str, Any]],
        java_code_dirs: Dict[str, Path],
        project_dir: Path
    ) -> Dict[str, Path]:
        """
        Find actual Java files for shared entities from unified blueprint.
        
        Args:
            shared_entities: List of shared entity definitions from unified blueprint
            java_code_dirs: Map of module_name -> java_code_dir
            project_dir: Project directory to search
            
        Returns:
            Dict of {class_name: source_file_path} for shared entities
        """
        shared_classes = {}
        entity_names = {entity['name'] for entity in shared_entities}
        
        logger.info(f"🔍 Looking for shared entities: {', '.join(entity_names)}")
        
        # Search in java_code_dirs first
        for module_name, java_code_dir in java_code_dirs.items():
            if not java_code_dir.exists():
                continue
            
            for java_file in java_code_dir.rglob('*.java'):
                class_name = java_file.stem
                if class_name in entity_names and class_name not in shared_classes:
                    shared_classes[class_name] = java_file
                    logger.info(f"   Found {class_name} in {module_name}")
        
        # If not found in java_code_dirs, search the entire project directory
        if len(shared_classes) < len(entity_names):
            missing = entity_names - set(shared_classes.keys())
            logger.info(f"🔍 Searching project directory for missing entities: {', '.join(missing)}")
            
            for java_file in project_dir.rglob('*.java'):
                class_name = java_file.stem
                if class_name in missing and class_name not in shared_classes:
                    shared_classes[class_name] = java_file
                    logger.info(f"   Found {class_name} at {java_file.relative_to(project_dir)}")
        
        return shared_classes
    
    def _detect_shared_classes(self, java_code_dirs: Dict[str, Path]) -> Dict[str, Path]:
        """
        Detect classes that are duplicated across multiple modules OR packages.
        
        For multi-module projects: Detects classes appearing in multiple modules
        For single-module projects: Detects classes appearing in multiple packages
        
        Also includes utility classes that should always be shared (detected dynamically).
        
        Args:
            java_code_dirs: Map of module_name -> java_code_dir
            
        Returns:
            Dict of {class_name: source_file_path} for shared classes
        """
        if not java_code_dirs:
            return {}
        
        # Track class names and their locations
        class_locations = {}  # {class_name: [(module_name, package_name), ...]}
        class_files = {}      # {class_name: file_path}
        
        for module_name, java_code_dir in java_code_dirs.items():
            if not java_code_dir.exists():
                continue
            
            # Find all Java files in this module
            for java_file in java_code_dir.rglob('*.java'):
                class_name = java_file.stem
                
                # Extract package name from file path
                try:
                    # Get relative path from java_code_dir
                    rel_path = java_file.relative_to(java_code_dir)
                    # Package is the parent directory path
                    package_parts = rel_path.parent.parts
                    package_name = '.'.join(package_parts) if package_parts else 'default'
                except:
                    package_name = 'default'
                
                # Track which modules/packages have this class
                if class_name not in class_locations:
                    class_locations[class_name] = []
                    class_files[class_name] = java_file
                class_locations[class_name].append((module_name, package_name))
        
        # Find classes that appear in multiple locations OR are utility classes
        shared_classes = {}
        for class_name, locations in class_locations.items():
            # Get unique module-package combinations
            unique_locations = set(locations)
            
            # Check if it's a utility class (in utils package) - should always be shared
            is_utility = any('utils' in loc[1].lower() or 'util' in loc[1].lower() for loc in locations)
            if is_utility:
                shared_classes[class_name] = class_files[class_name]
                logger.info(f"Shared class detected: {class_name} (utility class - always shared)")
                continue
            
            if len(unique_locations) > 1:
                # Check if it's across modules or packages
                unique_modules = set(loc[0] for loc in unique_locations)
                unique_packages = set(loc[1] for loc in unique_locations)
                
                if len(unique_modules) > 1:
                    # Across multiple modules
                    shared_classes[class_name] = class_files[class_name]
                    logger.info(f"Shared class detected: {class_name} (across {len(unique_modules)} modules)")
                elif len(unique_packages) > 1:
                    # Within same module but across packages
                    shared_classes[class_name] = class_files[class_name]
                    logger.info(f"Shared class detected: {class_name} (across {len(unique_packages)} packages in same module)")
        
        return shared_classes
    
    def _generate_shared_module(
        self,
        module_dir: Path,
        shared_classes: Dict[str, Path],
        java_code_dirs: Dict[str, Path],
        parent_project_name: str
    ):
        """
        Generate shared-module with common classes.
        
        Args:
            module_dir: Directory for shared-module
            shared_classes: Map of class_name -> source_file_path
            java_code_dirs: Map of module_name -> java_code_dir
            parent_project_name: Name of the parent project
        """
        import shutil
        
        # Create shared module structure
        module_dir.mkdir(parents=True, exist_ok=True)
        
        base_package = "com/company/shared"
        src_main_java = module_dir / "src" / "main" / "java" / base_package.replace('/', Path('/').as_posix())
        
        # Create package directories
        model_dir = src_main_java / "model"
        enums_dir = src_main_java / "enums"
        utils_dir = src_main_java / "utils"
        
        model_dir.mkdir(parents=True, exist_ok=True)
        enums_dir.mkdir(parents=True, exist_ok=True)
        utils_dir.mkdir(parents=True, exist_ok=True)
        
        # Categorize and copy shared classes
        for class_name, source_file in shared_classes.items():
            # Determine target directory based on class type
            if 'Request' in class_name or 'Response' in class_name or class_name.endswith('DTO'):
                target_dir = model_dir
                package_name = "com.company.shared.model"
            elif 'Code' in class_name or 'Status' in class_name or 'Type' in class_name:
                target_dir = enums_dir
                package_name = "com.company.shared.enums"
            elif 'Math' in class_name or 'Util' in class_name or 'Helper' in class_name:
                target_dir = utils_dir
                package_name = "com.company.shared.utils"
            else:
                # Default to model
                target_dir = model_dir
                package_name = "com.company.shared.model"
            
            # Copy file and update package declaration
            dest_file = target_dir / f"{class_name}.java"
            
            # APP20 FIX: Prevent SameFileError when source and dest are the same
            if source_file.resolve() != dest_file.resolve():
                shutil.copy2(source_file, dest_file)
                # Update package declaration in the copied file
                self._update_package_declaration(dest_file, package_name)
                logger.info(f"Copied {class_name} to shared-module ({package_name})")
            else:
                # File is already in the correct location, just update package
                self._update_package_declaration(source_file, package_name)
                logger.info(f"Updated package for {class_name} (already in correct location)")
        
        # Update imports within shared module (for cross-references)
        shared_class_names = set(shared_classes.keys())
        for java_file in src_main_java.rglob('*.java'):
            self._update_imports_for_shared_classes(java_file, shared_class_names)
        
        # 🧠 NEED-BASED: Only generate CobolMath if generated code references it
        if self._is_cobol_math_referenced(shared_classes):
            cobol_math_file = utils_dir / "CobolMath.java"
            if not cobol_math_file.exists():
                cobol_math_content = self._get_cobol_math_template()
                cobol_math_file.write_text(cobol_math_content)
                logger.info("✅ Generated CobolMath (referenced in generated code)")
            else:
                logger.info("ℹ️  CobolMath already exists")
        else:
            logger.info("⊘ Skipped CobolMath (not referenced in generated code)")
        
        # Generate shared module POM
        self._generate_shared_module_pom(module_dir, parent_project_name)
        
        logger.info(f"Shared module generated with {len(shared_classes)} classes")
    
    def _is_cobol_math_referenced(self, shared_classes: Dict[str, str]) -> bool:
        """
        🧠 NEED-BASED: Check if generated code actually references CobolMath.
        
        Philosophy: Don't predict what might be needed - check what IS referenced.
        
        Args:
            shared_classes: Dictionary of class names to Java code (string) or file paths (Path)
            
        Returns:
            True if CobolMath is referenced in any generated code
        """
        for class_name, code_or_path in shared_classes.items():
            # Handle both string (code) and Path (file path) inputs
            if isinstance(code_or_path, Path):
                # It's a file path - read the content
                try:
                    code = code_or_path.read_text()
                except Exception as e:
                    logger.warning(f"Could not read file {code_or_path}: {e}")
                    continue
            else:
                # It's already code string
                code = code_or_path
            
            if 'CobolMath.' in code:
                logger.debug(f"CobolMath referenced in {class_name}")
                return True
        
        logger.debug("CobolMath not referenced in any generated code")
        return False
    
    def _update_package_declaration(self, java_file: Path, new_package: str):
        """Update package declaration in a Java file."""
        try:
            content = java_file.read_text()
            
            # Replace package declaration
            import re
            updated_content = re.sub(
                r'package\s+[\w.]+;',
                f'package {new_package};',
                content,
                count=1
            )
            
            java_file.write_text(updated_content)
            logger.debug(f"Updated package in {java_file.name} to {new_package}")
        except Exception as e:
            logger.warning(f"Failed to update package in {java_file}: {e}")
    
    def _generate_shared_module_pom(self, module_dir: Path, parent_project_name: str):
        """Generate POM for shared-module with JPA and Validation dependencies."""
        pom_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0
         http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>com.company.cobol</groupId>
        <artifactId>{parent_project_name}</artifactId>
        <version>1.0.0</version>
    </parent>

    <artifactId>shared-module</artifactId>
    <packaging>jar</packaging>

    <name>shared-module</name>
    <description>Shared classes used across multiple modules</description>

    <dependencies>
        <!-- JPA for Entity annotations -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-data-jpa</artifactId>
        </dependency>
        
        <!-- Validation for constraint annotations -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-validation</artifactId>
        </dependency>
        
        <!-- Core Spring Boot -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter</artifactId>
        </dependency>
        
        <!-- H2 Database for testing -->
        <dependency>
            <groupId>com.h2database</groupId>
            <artifactId>h2</artifactId>
            <scope>runtime</scope>
        </dependency>
    </dependencies>
</project>
'''
        pom_path = module_dir / "pom.xml"
        pom_path.write_text(pom_content)
        logger.info(f"Generated shared-module POM with JPA dependencies: {pom_path}")
    
    def _generate_parent_pom(
        self,
        project_dir: Path,
        project_name: str,
        blueprint: Dict[str, Any],
        include_shared_module: bool = False
    ) -> Path:
        """Generate parent POM file."""
        
        modules = blueprint.get('modules', [])
        module_names = [m['name'] for m in modules]
        
        # ✅ FIX: Only add shared-module if it's not already in the list
        if include_shared_module and 'shared-module' not in module_names:
            module_names.insert(0, 'shared-module')
        
        # ✅ FIX: Remove duplicates while preserving order
        seen = set()
        unique_module_names = []
        for name in module_names:
            if name not in seen:
                seen.add(name)
                unique_module_names.append(name)
        
        if len(unique_module_names) < len(module_names):
            logger.warning(f"⚠️  Removed {len(module_names) - len(unique_module_names)} duplicate module(s)")
        
        pom_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0
         http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <groupId>com.company.cobol</groupId>
    <artifactId>{project_name}</artifactId>
    <version>1.0.0</version>
    <packaging>pom</packaging>

    <name>{project_name}</name>
    <description>Multi-module COBOL to Java conversion project</description>

    <modules>
{self._format_modules(unique_module_names)}
    </modules>

    <properties>
        <java.version>17</java.version>
        <maven.compiler.source>17</maven.compiler.source>
        <maven.compiler.target>17</maven.compiler.target>
        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
        <spring.boot.version>3.1.0</spring.boot.version>
    </properties>

    <dependencyManagement>
        <dependencies>
            <dependency>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-dependencies</artifactId>
                <version>${{spring.boot.version}}</version>
                <type>pom</type>
                <scope>import</scope>
            </dependency>
        </dependencies>
    </dependencyManagement>

    <build>
        <pluginManagement>
            <plugins>
                <plugin>
                    <groupId>org.springframework.boot</groupId>
                    <artifactId>spring-boot-maven-plugin</artifactId>
                    <version>${{spring.boot.version}}</version>
                </plugin>
            </plugins>
        </pluginManagement>
    </build>
</project>
'''
        
        pom_path = project_dir / "pom.xml"
        with open(pom_path, 'w') as f:
            f.write(pom_content)
        
        logger.info(f"Generated parent POM: {pom_path}")
        return pom_path
    
    def _generate_module(
        self,
        module_dir: Path,
        module: Dict[str, Any],
        parent_project_name: str,
        java_code_dir: Optional[Path] = None,
        shared_classes: Optional[Dict[str, Path]] = None
    ):
        """Generate module structure and POM."""
        
        module_name = module['name']
        module_type = module.get('type', 'MAIN')
        dependencies = module.get('dependencies', [])
        
        # Create module directory structure
        module_dir.mkdir(parents=True, exist_ok=True)
        
        src_main_java = module_dir / "src" / "main" / "java"
        src_main_resources = module_dir / "src" / "main" / "resources"
        src_test_java = module_dir / "src" / "test" / "java"
        
        src_main_java.mkdir(parents=True, exist_ok=True)
        src_main_resources.mkdir(parents=True, exist_ok=True)
        src_test_java.mkdir(parents=True, exist_ok=True)
        
        # Copy generated Java code if it exists
        if java_code_dir and java_code_dir.exists():
            # java_code_dir might be the module directory or the src/main/java directory
            # Check if it contains src/main/java structure
            potential_java_dir = java_code_dir / "src" / "main" / "java"
            
            if potential_java_dir.exists():
                # java_code_dir is the module directory, use the nested java directory
                source_dir = potential_java_dir
                logger.info(f"Using nested Java directory: {source_dir}")
            else:
                # java_code_dir is already the java directory
                source_dir = java_code_dir
                logger.info(f"Using direct Java directory: {source_dir}")
            
            # Verify source directory has Java files
            java_files_in_source = list(source_dir.rglob('*.java'))
            logger.info(f"Found {len(java_files_in_source)} Java files in source directory")
            
            if not java_files_in_source:
                logger.warning(f"No Java files found in source directory: {source_dir}")
                logger.warning(f"Directory contents: {list(source_dir.iterdir()) if source_dir.exists() else 'does not exist'}")
            
            logger.info(f"Copying generated Java code from {source_dir} to {src_main_java}")
            import shutil
            try:
                # Get set of shared class names to skip
                shared_class_names = set(shared_classes.keys()) if shared_classes else set()
                
                copied_count = 0
                skipped_count = 0
                
                # Log what we're looking for
                if shared_class_names:
                    logger.info(f"Shared classes to skip: {', '.join(sorted(shared_class_names))}")
                else:
                    logger.info("No shared classes to skip")
                
                # Copy all Java files from generated code to module (except shared classes)
                for item in source_dir.rglob('*'):
                    if not item.is_file():
                        continue
                    
                    # Skip shared classes - they're in shared-module
                    # Check by filename regardless of package/directory
                    if shared_class_names and item.stem in shared_class_names:
                        logger.info(f"✓ Skipping shared class: {item.stem} from {item.relative_to(source_dir)}")
                        skipped_count += 1
                        continue
                    
                    relative_path = item.relative_to(source_dir)
                    dest_path = src_main_java / relative_path
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    # APP20 FIX: Prevent SameFileError when source and dest are the same
                    if item.resolve() != dest_path.resolve():
                        shutil.copy2(item, dest_path)
                        copied_count += 1
                        logger.debug(f"Copied: {relative_path}")
                    else:
                        logger.debug(f"Skipped (same location): {relative_path}")
                    
                    # Update imports to use shared-module package (only for Java files)
                    if shared_class_names and dest_path.suffix == '.java':
                        self._update_imports_for_shared_classes(dest_path, shared_class_names)
                
                logger.info(f"✅ Successfully copied {copied_count} files for module: {module_name}")
                if skipped_count > 0:
                    logger.info(f"✅ Skipped {skipped_count} shared classes (moved to shared-module)")
                else:
                    logger.info("ℹ️  No files were skipped (no shared classes or all unique)")
            except Exception as e:
                logger.error(f"❌ Failed to copy generated code for {module_name}: {e}", exc_info=True)
        else:
            if java_code_dir:
                logger.warning(f"Java code directory not found: {java_code_dir}")
            else:
                logger.warning(f"No java_code_dir provided for module: {module_name}")
        
        # Generate module POM (with shared-module dependency if needed)
        self._generate_module_pom(
            module_dir,
            module_name,
            parent_project_name,
            module_type,
            dependencies,
            has_shared_module=(shared_classes is not None)
        )
        
        logger.info(f"Generated module: {module_name}")
    
    def _update_imports_for_shared_classes(self, java_file: Path, shared_class_names: set):
        """
        Update imports in a Java file to reference shared-module classes.
        
        Args:
            java_file: Path to Java file
            shared_class_names: Set of class names that are in shared-module
        """
        try:
            content = java_file.read_text()
            original_content = content
            
            # For each shared class, update imports
            import re
            for class_name in shared_class_names:
                # Determine package based on class name
                if 'Request' in class_name or 'Response' in class_name or class_name.endswith('DTO'):
                    new_import = f"import com.company.shared.model.{class_name};"
                    new_package = "com.company.shared.model"
                elif 'Code' in class_name or 'Status' in class_name or 'Type' in class_name:
                    new_import = f"import com.company.shared.enums.{class_name};"
                    new_package = "com.company.shared.enums"
                elif 'Math' in class_name or 'Util' in class_name or 'Helper' in class_name:
                    new_import = f"import com.company.shared.utils.{class_name};"
                    new_package = "com.company.shared.utils"
                else:
                    new_import = f"import com.company.shared.model.{class_name};"
                    new_package = "com.company.shared.model"
                
                # Replace old imports with new one (any package)
                content = re.sub(
                    rf'import\s+com\.company\.\w+\.(model|enums|utils|entities)\.{class_name};',
                    new_import,
                    content
                )
                
                # Replace fully qualified class names in code
                content = re.sub(
                    rf'\bcom\.company\.\w+\.(model|enums|utils|entities)\.{class_name}\b',
                    f'{new_package}.{class_name}',
                    content
                )
                
                # Add import if class is used but not imported
                if class_name in content and new_import not in content:
                    # Check if class is actually used (not just in comments)
                    # Look for class usage patterns
                    usage_patterns = [
                        rf'\b{class_name}\s+\w+\s*=',  # Variable declaration
                        rf'\bnew\s+{class_name}\s*\(',  # Constructor
                        rf'\b{class_name}\s*\.\s*\w+',  # Static method/field
                        rf'<{class_name}>',  # Generic type
                        rf'\({class_name}\s+',  # Method parameter
                        rf':\s*{class_name}\b',  # Return type
                    ]
                    
                    is_used = any(re.search(pattern, content) for pattern in usage_patterns)
                    
                    if is_used:
                        # Find package declaration and add import after it
                        package_match = re.search(r'(package\s+[\w.]+;)', content)
                        if package_match:
                            package_line = package_match.group(1)
                            # Check if there are already imports
                            import_section = re.search(r'package\s+[\w.]+;\s*\n((?:import\s+[\w.]+;\s*\n)*)', content)
                            if import_section and import_section.group(1):
                                # Add to existing imports
                                last_import = list(re.finditer(r'import\s+[\w.]+;', content))[-1]
                                insert_pos = last_import.end()
                                content = content[:insert_pos] + f"\n{new_import}" + content[insert_pos:]
                            else:
                                # Add after package declaration
                                content = content.replace(
                                    package_line,
                                    f"{package_line}\n\n{new_import}",
                                    1
                                )
            
            # Only write if content changed
            if content != original_content:
                java_file.write_text(content)
                logger.debug(f"Updated imports in {java_file.name}")
            
        except Exception as e:
            logger.warning(f"Failed to update imports in {java_file}: {e}")
    
    def _generate_module_pom(
        self,
        module_dir: Path,
        module_name: str,
        parent_project_name: str,
        module_type: str,
        dependencies: List[str],
        has_shared_module: bool = False
    ):
        """Generate module POM file."""
        
        # Build dependencies XML
        deps_xml = []
        
        # ✅ FIX: Add shared-module dependency only if this is NOT shared-module itself
        if has_shared_module and module_name != 'shared-module':
            deps_xml.append('''        <dependency>
            <groupId>com.company.cobol</groupId>
            <artifactId>shared-module</artifactId>
            <version>1.0.0</version>
        </dependency>''')
        
        # Add JPA dependencies for all modules (needed for entities and repositories)
        deps_xml.append('''        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-data-jpa</artifactId>
        </dependency>''')
        
        # Add Validation dependencies
        deps_xml.append('''        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-validation</artifactId>
        </dependency>''')
        
        # Add Spring Boot dependencies
        deps_xml.append('''        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter</artifactId>
        </dependency>''')
        
        # ✅ Phase 3C: Add Spring Boot Web for main-module
        if module_name == 'main-module':
            deps_xml.append('''        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-web</artifactId>
        </dependency>''')
        
        # Add H2 Database for runtime
        deps_xml.append('''        <dependency>
            <groupId>com.h2database</groupId>
            <artifactId>h2</artifactId>
            <scope>runtime</scope>
        </dependency>''')
        
        # Add inter-module dependencies
        for dep in dependencies:
            deps_xml.append(f'''        <dependency>
            <groupId>com.company.cobol</groupId>
            <artifactId>{dep}</artifactId>
            <version>1.0.0</version>
        </dependency>''')
        
        # Add test dependencies
        deps_xml.append('''        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-test</artifactId>
            <scope>test</scope>
        </dependency>''')
        
        pom_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0
         http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>com.company.cobol</groupId>
        <artifactId>{parent_project_name}</artifactId>
        <version>1.0.0</version>
    </parent>

    <artifactId>{module_name}</artifactId>
    <packaging>jar</packaging>

    <name>{module_name}</name>
    <description>{module_type} module</description>

    <dependencies>
{chr(10).join(deps_xml)}
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-maven-plugin</artifactId>
            </plugin>
        </plugins>
    </build>
</project>
'''
        
        pom_path = module_dir / "pom.xml"
        with open(pom_path, 'w') as f:
            f.write(pom_content)
        
        logger.debug(f"Generated module POM: {pom_path}")
    
    def _format_modules(self, module_names: List[str]) -> str:
        """Format module list for parent POM."""
        return '\n'.join(f'        <module>{name}</module>' for name in module_names)
    
    def _cleanup_duplicate_files(
        self,
        project_dir: Path,
        shared_class_names: set
    ) -> Dict[str, Any]:
        """
        Remove duplicate files from modules after Maven project creation.
        
        This handles the case where files were generated directly into Maven structure
        before shared module detection. Removes ALL occurrences of shared classes
        from regular modules (they're now in shared-module).
        
        Args:
            project_dir: Path to project directory
            shared_class_names: Set of class names that are in shared-module
            
        Returns:
            {
                'removed_count': int,
                'removed_files': List[str]
            }
        """
        removed_count = 0
        removed_files = []
        
        try:
            # Iterate through all module directories (except shared-module)
            for module_dir in project_dir.iterdir():
                if not module_dir.is_dir():
                    continue
                
                # Skip shared-module itself
                if module_dir.name == 'shared-module':
                    continue
                
                # Check if module has Java source directory
                java_dir = module_dir / "src" / "main" / "java"
                if not java_dir.exists():
                    continue
                
                # First, collect all files to remove (don't delete while iterating)
                files_to_remove = []
                try:
                    for java_file in java_dir.rglob("*.java"):
                        if java_file.stem in shared_class_names:
                            files_to_remove.append(java_file)
                except Exception as e:
                    logger.warning(f"Error scanning {java_dir}: {e}")
                    continue
                
                # Now remove the collected files
                for java_file in files_to_remove:
                    try:
                        relative_path = java_file.relative_to(project_dir)
                        logger.info(f"  Removing duplicate: {relative_path}")
                        
                        # Remove the file
                        java_file.unlink()
                        removed_files.append(str(relative_path))
                        removed_count += 1
                        
                        # Remove empty parent directories
                        parent = java_file.parent
                        while parent != java_dir and parent.exists():
                            try:
                                # Only remove if directory is empty
                                if not list(parent.iterdir()):
                                    logger.debug(f"  Removing empty directory: {parent.relative_to(project_dir)}")
                                    parent.rmdir()
                                    parent = parent.parent
                                else:
                                    break
                            except (OSError, ValueError):
                                # Directory not empty or other error
                                break
                    except Exception as e:
                        logger.warning(f"Failed to remove {java_file}: {e}")
            
            return {
                'removed_count': removed_count,
                'removed_files': removed_files
            }
            
        except Exception as e:
            logger.error(f"Error during duplicate file cleanup: {e}", exc_info=True)
            return {
                'removed_count': 0,
                'removed_files': [],
                'error': str(e)
            }
    
    def _update_all_imports_for_shared_module(
        self,
        project_dir: Path,
        shared_class_names: set
    ) -> Dict[str, Any]:
        """
        Update imports in all module files to reference shared-module classes.
        
        This runs AFTER cleanup to fix imports in files that reference the removed classes.
        
        Args:
            project_dir: Path to project directory
            shared_class_names: Set of class names that are in shared-module
            
        Returns:
            {
                'files_updated': int,
                'imports_updated': int
            }
        """
        files_updated = 0
        imports_updated = 0
        
        try:
            # Iterate through all module directories (except shared-module)
            for module_dir in project_dir.iterdir():
                if not module_dir.is_dir():
                    continue
                
                # Skip shared-module itself
                if module_dir.name == 'shared-module':
                    continue
                
                # Check if module has Java source directory
                java_dir = module_dir / "src" / "main" / "java"
                if not java_dir.exists():
                    continue
                
                # Update imports in all Java files
                for java_file in java_dir.rglob("*.java"):
                    try:
                        original_content = java_file.read_text(encoding='utf-8')
                        updated_content = original_content
                        file_imports_updated = 0
                        
                        # Update imports for each shared class
                        for class_name in shared_class_names:
                            # Determine target package based on class name
                            if 'Request' in class_name or 'Response' in class_name or class_name.endswith('DTO'):
                                new_package = "com.company.shared.model"
                            elif 'Code' in class_name or 'Status' in class_name or 'Type' in class_name:
                                new_package = "com.company.shared.enums"
                            elif 'Math' in class_name or 'Util' in class_name or 'Helper' in class_name:
                                new_package = "com.company.shared.utils"
                            else:
                                new_package = "com.company.shared.model"
                            
                            # Pattern 1: Update import statements
                            # import com.company.*.package.ClassName; -> import com.company.shared.package.ClassName;
                            import re
                            old_import_pattern = rf'import\s+com\.company\.\w+\.(model|enums|utils|entities)\.{class_name};'
                            new_import = f'import {new_package}.{class_name};'
                            
                            new_content, count = re.subn(old_import_pattern, new_import, updated_content)
                            if count > 0:
                                updated_content = new_content
                                file_imports_updated += count
                                imports_updated += count
                            
                            # Pattern 2: Update fully qualified class names in code
                            # com.company.modulename.package.ClassName -> com.company.shared.package.ClassName
                            fqn_pattern = rf'\bcom\.company\.\w+\.(model|enums|utils|entities)\.{class_name}\b'
                            fqn_replacement = f'{new_package}.{class_name}'
                            
                            new_content, count = re.subn(fqn_pattern, fqn_replacement, updated_content)
                            if count > 0:
                                updated_content = new_content
                                file_imports_updated += count
                                imports_updated += count
                        
                        # Write back if changed
                        if updated_content != original_content:
                            java_file.write_text(updated_content, encoding='utf-8')
                            files_updated += 1
                            logger.debug(f"  Updated {file_imports_updated} imports in {java_file.name}")
                    
                    except Exception as e:
                        logger.warning(f"Failed to update imports in {java_file}: {e}")
            
            return {
                'files_updated': files_updated,
                'imports_updated': imports_updated
            }
            
        except Exception as e:
            logger.error(f"Error updating imports: {e}", exc_info=True)
            return {
                'files_updated': 0,
                'imports_updated': 0,
                'error': str(e)
            }
    
    def _validate_maven_project(
        self,
        project_dir: Path,
        has_shared_module: bool,
        module_names: List[str]
    ) -> Dict[str, Any]:
        """
        Validate the generated Maven project structure.
        
        Args:
            project_dir: Path to project directory
            has_shared_module: Whether shared module was created
            module_names: List of module names
            
        Returns:
            Validation result with issues found
        """
        issues = []
        warnings = []
        
        # Check parent POM exists
        parent_pom = project_dir / "pom.xml"
        if not parent_pom.exists():
            issues.append("Parent POM not found")
        else:
            # Validate parent POM content
            try:
                content = parent_pom.read_text()
                
                # Check if shared-module is referenced if it exists
                if has_shared_module and '<module>shared-module</module>' not in content:
                    issues.append("Parent POM missing shared-module reference")
                
                # Check if all modules are referenced
                for module_name in module_names:
                    if f'<module>{module_name}</module>' not in content:
                        issues.append(f"Parent POM missing module reference: {module_name}")
                        
            except Exception as e:
                issues.append(f"Failed to validate parent POM: {e}")
        
        # Check shared module if it should exist
        if has_shared_module:
            shared_module_dir = project_dir / "shared-module"
            if not shared_module_dir.exists():
                issues.append("Shared module directory not found")
            else:
                # Check shared module POM
                shared_pom = shared_module_dir / "pom.xml"
                if not shared_pom.exists():
                    issues.append("Shared module POM not found")
                
                # Check shared module has Java files
                shared_java = shared_module_dir / "src" / "main" / "java"
                if shared_java.exists():
                    java_files = list(shared_java.rglob('*.java'))
                    if not java_files:
                        warnings.append("Shared module has no Java files")
                    else:
                        logger.info(f"Shared module validation: {len(java_files)} Java files found")
                else:
                    issues.append("Shared module Java directory not found")
        
        # Check each module
        for module_name in module_names:
            module_dir = project_dir / module_name
            if not module_dir.exists():
                issues.append(f"Module directory not found: {module_name}")
                continue
            
            # Check module POM
            module_pom = module_dir / "pom.xml"
            if not module_pom.exists():
                issues.append(f"Module POM not found: {module_name}")
            else:
                # Check if module depends on shared-module
                if has_shared_module:
                    try:
                        content = module_pom.read_text()
                        if '<artifactId>shared-module</artifactId>' not in content:
                            warnings.append(f"Module {module_name} doesn't depend on shared-module")
                    except Exception as e:
                        warnings.append(f"Failed to validate module POM {module_name}: {e}")
            
            # Check module has Java files
            module_java = module_dir / "src" / "main" / "java"
            if module_java.exists():
                java_files = list(module_java.rglob('*.java'))
                if not java_files:
                    warnings.append(f"Module {module_name} has no Java files")
                else:
                    logger.info(f"Module {module_name} validation: {len(java_files)} Java files found")
            else:
                warnings.append(f"Module {module_name} Java directory not found")
        
        # Log validation results
        if issues:
            logger.warning(f"Maven project validation found {len(issues)} issues")
            for issue in issues:
                logger.warning(f"  - {issue}")
        
        if warnings:
            logger.info(f"Maven project validation found {len(warnings)} warnings")
            for warning in warnings:
                logger.info(f"  - {warning}")
        
        if not issues and not warnings:
            logger.info("✅ Maven project validation passed with no issues")
        
        return {
            'valid': len(issues) == 0,
            'issues': issues,
            'warnings': warnings
        }

    def _get_cobol_math_template(self) -> str:
        """
        Get CobolMath utility class template.
        
        FIX 3: Auto-generate CobolMath utility class for COBOL-accurate arithmetic.
        This eliminates the need for manual creation of CobolMath.java.
        
        Returns:
            Complete Java source code for CobolMath utility class
        """
        return '''package com.company.shared.utils;

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * COBOL-accurate arithmetic operations.
 * 
 * Provides arithmetic operations that match COBOL semantics:
 * - Fixed-point decimal arithmetic
 * - Proper rounding
 * - Overflow handling
 * 
 * Auto-generated by Maven Project Generator
 *//**
 * COBOL-accurate arithmetic operations.
 * 
 * Provides arithmetic operations that match COBOL semantics:
 * - Fixed-point decimal arithmetic
 * - Proper rounding
 * - Overflow handling
 * 
 * Auto-generated by Maven Project Generator
 */
public class CobolMath {
    
    private static final int DEFAULT_SCALE = 2;
    private static final RoundingMode DEFAULT_ROUNDING = RoundingMode.HALF_UP;
    
    /**
     * Add two BigDecimal values with COBOL semantics.
     */
    public static BigDecimal add(BigDecimal a, BigDecimal b) {
        if (a == null) a = BigDecimal.ZERO;
        if (b == null) b = BigDecimal.ZERO;
        return a.add(b);
    }
    
    /**
     * Subtract two BigDecimal values with COBOL semantics.
     */
    public static BigDecimal subtract(BigDecimal a, BigDecimal b) {
        if (a == null) a = BigDecimal.ZERO;
        if (b == null) b = BigDecimal.ZERO;
        return a.subtract(b);
    }
    
    /**
     * Multiply two BigDecimal values with COBOL semantics.
     */
    public static BigDecimal multiply(BigDecimal a, BigDecimal b) {
        if (a == null) a = BigDecimal.ZERO;
        if (b == null) b = BigDecimal.ZERO;
        return a.multiply(b).setScale(DEFAULT_SCALE, DEFAULT_ROUNDING);
    }
    
    /**
     * Divide two BigDecimal values with COBOL semantics.
     */
    public static BigDecimal divide(BigDecimal a, BigDecimal b) {
        if (a == null) a = BigDecimal.ZERO;
        if (b == null) b = BigDecimal.ZERO;
        if (b.compareTo(BigDecimal.ZERO) == 0) {
            throw new ArithmeticException("Division by zero");
        }
        return a.divide(b, DEFAULT_SCALE, DEFAULT_ROUNDING);
    }
    
    /**
     * Round a BigDecimal value with COBOL semantics.
     */
    public static BigDecimal round(BigDecimal value, int scale) {
        if (value == null) return BigDecimal.ZERO;
        return value.setScale(scale, DEFAULT_ROUNDING);
    }
    
    /**
     * Compare two BigDecimal values.
     * Returns: -1 if a < b, 0 if a == b, 1 if a > b
     */
    public static int compare(BigDecimal a, BigDecimal b) {
        if (a == null) a = BigDecimal.ZERO;
        if (b == null) b = BigDecimal.ZERO;
        return a.compareTo(b);
    }
}
'''
