"""
Java Compilation Validator

Comprehensive validation system to ensure generated Java code is compilable.
Includes syntax validation, dependency checking, and actual compilation testing.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import shutil
from typing import Dict, Any, List, Tuple, Optional, Set
from pathlib import Path

from .java_syntax_validator import validate_java_file
from utils.system_logging import SystemLogger


class JavaCompilationValidator:
    """Comprehensive Java compilation validator"""
    
    def __init__(self):
        self.logger = SystemLogger("core.java_compilation_validator")
        self.errors: List[str] = []
        self.warnings: List[str] = []
        
    def validate_project_compilation(
        self, 
        java_files: Dict[str, str], 
        project_name: str = "test-project"
    ) -> Tuple[bool, List[str], List[str]]:
        """
        Validate that a complete Java project can compile.
        
        Args:
            java_files: Dictionary mapping file paths to Java source code
            project_name: Name for the test project
            
        Returns:
            Tuple of (is_compilable, errors, warnings)
        """
        self.errors = []
        self.warnings = []
        
        if not java_files:
            self.errors.append("No Java files provided for compilation validation")
            return False, self.errors, self.warnings
        
        # Step 1: Basic syntax validation for all files
        syntax_valid = self._validate_all_syntax(java_files)
        if not syntax_valid:
            return False, self.errors, self.warnings
        
        # Step 2: Dependency validation
        deps_valid = self._validate_dependencies(java_files)
        if not deps_valid:
            return False, self.errors, self.warnings
        
        # Step 3: Class name consistency validation
        names_valid = self._validate_class_names(java_files)
        if not names_valid:
            return False, self.errors, self.warnings
        
        # Step 4: Import validation
        imports_valid = self._validate_imports(java_files)
        if not imports_valid:
            return False, self.errors, self.warnings
        
        # Step 5: Method signature validation
        methods_valid = self._validate_method_signatures(java_files)
        if not methods_valid:
            return False, self.errors, self.warnings
        
        # Step 6: Actual compilation test (if javac available)
        compilation_valid = self._test_actual_compilation(java_files, project_name)
        
        return len(self.errors) == 0, self.errors, self.warnings
    
    def _validate_all_syntax(self, java_files: Dict[str, str]) -> bool:
        """Validate basic Java syntax for all files"""
        all_valid = True
        
        for file_path, code in java_files.items():
            is_valid, errors, warnings = validate_java_file(code, file_path)
            
            if not is_valid:
                all_valid = False
                for error in errors:
                    self.errors.append(f"{file_path}: {error}")
            
            for warning in warnings:
                self.warnings.append(f"{file_path}: {warning}")
        
        return all_valid
    
    def _validate_dependencies(self, java_files: Dict[str, str]) -> bool:
        """Validate that all referenced classes exist in the project"""
        # Extract all class names defined in the project
        defined_classes = set()
        for file_path, code in java_files.items():
            class_matches = re.findall(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
            defined_classes.update(class_matches)
        
        # Extract all referenced classes (excluding standard Java classes)
        all_valid = True
        for file_path, code in java_files.items():
            referenced_classes = self._extract_referenced_classes(code)
            
            for ref_class in referenced_classes:
                # Skip standard Java classes and common frameworks
                if self._is_standard_class(ref_class):
                    continue
                
                # Check if referenced class is defined in project
                if ref_class not in defined_classes:
                    self.errors.append(
                        f"{file_path}: References undefined class '{ref_class}'"
                    )
                    all_valid = False
        
        return all_valid
    
    def _extract_referenced_classes(self, code: str) -> Set[str]:
        """Extract ACTUAL class references (not variables or keywords)"""
        referenced = set()
        
        # RULE: Classes start with UPPERCASE, variables start with lowercase
        
        # 1. Constructor calls: new SomeClass()
        constructors = re.findall(r'new\s+([A-Z]\w+)\s*\(', code)
        referenced.update(constructors)
        
        # 2. Type declarations: SomeClass variable (must start with capital)
        type_decls = re.findall(
            r'(?:private|public|protected|final|static)\s+([A-Z]\w+)(?:<[^>]+>)?\s+\w+\s*[;=]', 
            code
        )
        referenced.update(type_decls)
        
        # 3. Method return types (must start with capital)
        method_returns = re.findall(
            r'(?:public|private|protected)\s+(?:static\s+)?([A-Z]\w+)(?:<[^>]+>)?\s+\w+\s*\(', 
            code
        )
        referenced.update(method_returns)
        
        # 4. Static method calls: SomeClass.staticMethod() (not instance.method())
        # Only match if starts with capital letter
        static_calls = re.findall(r'\b([A-Z][A-Za-z0-9]+)\.(?!class)\w+\(', code)
        referenced.update(static_calls)
        
        # 5. Generic types: List<SomeClass>
        generics = re.findall(r'<([A-Z]\w+)>', code)
        referenced.update(generics)
        
        # 6. Extends/implements: class X extends SomeClass
        inheritance = re.findall(r'(?:extends|implements)\s+([A-Z]\w+)', code)
        referenced.update(inheritance)
        
        # FILTER: Remove known false positives
        false_positives = {'System', 'Math', 'String', 'Object', 'Class'}
        referenced = referenced - false_positives
        
        return referenced
    
    def _is_standard_class(self, class_name: str) -> bool:
        """Check if a class name is a standard Java/framework class"""
        
        # Quick check: java.* packages are always standard
        if class_name.startswith(('java.', 'javax.', 'jakarta.')):
            return True
        
        # PROJECT-INTERNAL: Classes generated later in pipeline
        project_internal = {
            'CobolMath',  # Utility class (copied after validation)
        }
        if class_name in project_internal:
            return True
        
        # DAO classes (generated in serialization stage)
        if class_name.endswith('Dao'):
            return True
        
        standard_classes = {
            # Java primitives & wrappers
            'String', 'Integer', 'Long', 'Double', 'Float', 'Boolean', 'Character',
            'Byte', 'Short', 'Void', 'Number', 'Object', 'Class',
            
            # Java collections
            'List', 'ArrayList', 'LinkedList', 'Vector',
            'Map', 'HashMap', 'LinkedHashMap', 'TreeMap', 'Hashtable',
            'Set', 'HashSet', 'TreeSet', 'LinkedHashSet',
            'Collection', 'Collections', 'Arrays', 'Queue', 'Deque',
            
            # Java utilities
            'BigDecimal', 'BigInteger', 'Math', 'System',
            'Date', 'Calendar', 'LocalDate', 'LocalDateTime', 'Instant',
            'Optional', 'Stream', 'Collectors',
            'Iterator', 'Iterable', 'Comparator',
            'Pattern', 'Matcher', 'Scanner',
            
            # Java I/O
            'File', 'Path', 'Files', 'Paths',
            'InputStream', 'OutputStream', 'Reader', 'Writer',
            'BufferedReader', 'BufferedWriter', 'FileReader', 'FileWriter',
            'PrintWriter', 'PrintStream',
            'Serializable', 'Externalizable', 'Closeable', 'AutoCloseable',
            'Flushable', 'Appendable',
            
            # Java Lang
            'Comparable', 'Cloneable', 'Runnable', 'Callable',
            'CharSequence',
            
            # Spring Framework Core
            'Service', 'Component', 'Repository', 'Controller', 'RestController',
            'Autowired', 'Value', 'Qualifier', 'Primary',
            'Configuration', 'Bean', 'Scope', 'Lazy',
            'PostConstruct', 'PreDestroy',
            
            # Spring Boot
            'SpringApplication', 'SpringBootApplication', 'CommandLineRunner',
            'ApplicationRunner', 'ConfigurationProperties', 'EnableAutoConfiguration',
            
            # Spring Web
            'RequestMapping', 'GetMapping', 'PostMapping', 'PutMapping', 'DeleteMapping',
            'RequestBody', 'ResponseBody', 'PathVariable', 'RequestParam',
            'ResponseEntity', 'HttpStatus',
            
            # JPA/Hibernate
            'Entity', 'Table', 'Id', 'GeneratedValue', 'GenerationType',
            'Column', 'JoinColumn', 'OneToMany', 'ManyToOne', 'OneToOne', 'ManyToMany',
            'Transient', 'Temporal', 'Lob', 'Enumerated',
            
            # Spring Batch
            'Job', 'Step', 'ItemReader', 'ItemProcessor', 'ItemWriter',
            'JobBuilderFactory', 'StepBuilderFactory',
            'FlatFileItemReader', 'FlatFileItemWriter',
            'JdbcBatchItemWriter', 'JdbcCursorItemReader',
            'FileSystemResource', 'Resource',
            
            # Validation
            'NotNull', 'NotEmpty', 'NotBlank', 'Size', 'Min', 'Max',
            'Pattern', 'Email', 'Valid',
            
            # Exceptions (java.lang and common exceptions)
            'Exception', 'RuntimeException', 'Throwable', 'Error',
            'IOException', 'SQLException', 'NullPointerException',
            'IllegalArgumentException', 'IllegalStateException',
            'UnsupportedOperationException', 'ArithmeticException',
            'IndexOutOfBoundsException', 'ArrayIndexOutOfBoundsException',
            'ClassCastException', 'NumberFormatException',
            'InterruptedException', 'CloneNotSupportedException',
            
            # Logging (if used)
            'Logger', 'LoggerFactory', 'Slf4j',
        }
        
        return class_name in standard_classes
    
    def _validate_class_names(self, java_files: Dict[str, str]) -> bool:
        """Validate that class names match file names"""
        all_valid = True
        
        for file_path, code in java_files.items():
            # Extract file name without extension
            file_name = Path(file_path).stem
            
            # Extract class name from code
            class_match = re.search(r'public\s+(?:class|interface|enum)\s+(\w+)', code)
            if class_match:
                class_name = class_match.group(1)
                
                if class_name != file_name:
                    self.errors.append(
                        f"{file_path}: Class name '{class_name}' doesn't match file name '{file_name}'"
                    )
                    all_valid = False
            else:
                self.errors.append(f"{file_path}: No public class/interface/enum declaration found")
                all_valid = False
        
        return all_valid
    
    def _validate_imports(self, java_files: Dict[str, str]) -> bool:
        """Validate import statements"""
        all_valid = True
        
        for file_path, code in java_files.items():
            # Check for malformed imports
            import_lines = re.findall(r'^.*import\s+.*$', code, re.MULTILINE)
            
            for import_line in import_lines:
                # Check basic import syntax
                if not re.match(r'\s*import\s+[\w.]+(\.\*)?\s*;', import_line):
                    self.errors.append(f"{file_path}: Malformed import: {import_line.strip()}")
                    all_valid = False
            
            # Check for missing imports for used classes
            used_classes = self._extract_used_standard_classes(code)
            imported_classes = self._extract_imported_classes(code)
            
            for used_class in used_classes:
                if used_class not in imported_classes and not self._is_java_lang_class(used_class):
                    self.warnings.append(
                        f"{file_path}: Class '{used_class}' used but not imported"
                    )
        
        return all_valid
    
    def _extract_used_standard_classes(self, code: str) -> Set[str]:
        """Extract standard classes that are used in the code"""
        used_classes = set()
        
        # BigDecimal usage
        if 'BigDecimal' in code:
            used_classes.add('BigDecimal')
        
        # List usage
        if re.search(r'List<', code):
            used_classes.add('List')
        
        # ArrayList usage
        if 'ArrayList' in code:
            used_classes.add('ArrayList')
        
        # Map usage
        if re.search(r'Map<', code):
            used_classes.add('Map')
        
        return used_classes
    
    def _extract_imported_classes(self, code: str) -> Set[str]:
        """Extract classes that are imported"""
        imported = set()
        
        import_matches = re.findall(r'import\s+([\w.]+)(?:\.\*)?\s*;', code)
        for import_path in import_matches:
            # Extract class name from import path
            class_name = import_path.split('.')[-1]
            imported.add(class_name)
        
        return imported
    
    def _is_java_lang_class(self, class_name: str) -> bool:
        """Check if class is in java.lang package (auto-imported)"""
        java_lang_classes = {
            # Primitives & Wrappers
            'String', 'Integer', 'Long', 'Double', 'Float', 'Boolean', 'Character',
            'Byte', 'Short', 'Void', 'Number',
            
            # Core Classes
            'Object', 'Class', 'System', 'Math', 'Thread', 'ThreadGroup',
            'Process', 'ProcessBuilder', 'Runtime', 'SecurityManager',
            'ClassLoader', 'Package', 'StackTraceElement',
            
            # Exceptions & Errors (all auto-imported from java.lang)
            'Exception', 'RuntimeException', 'Throwable', 'Error',
            'ArithmeticException', 'NullPointerException', 'IllegalArgumentException',
            'IllegalStateException', 'IndexOutOfBoundsException',
            'ArrayIndexOutOfBoundsException', 'ClassCastException',
            'NumberFormatException', 'UnsupportedOperationException',
            'SecurityException', 'IllegalMonitorStateException',
            'InterruptedException', 'CloneNotSupportedException',
            'InstantiationException', 'IllegalAccessException',
            'NoSuchFieldException', 'NoSuchMethodException',
            'ClassNotFoundException', 'ReflectiveOperationException',
            
            # Errors
            'OutOfMemoryError', 'StackOverflowError', 'AssertionError',
            'VirtualMachineError', 'InternalError', 'UnknownError',
            
            # Other java.lang
            'StringBuilder', 'StringBuffer', 'Enum', 'Comparable',
            'Cloneable', 'Runnable', 'CharSequence', 'Appendable',
            'Iterable', 'AutoCloseable', 'Readable',
        }
        return class_name in java_lang_classes
    
    def _validate_method_signatures(self, java_files: Dict[str, str]) -> bool:
        """Validate method signatures and calls"""
        all_valid = True
        
        # Extract all method definitions
        all_methods = {}  # class_name -> {method_name: signature}
        
        for file_path, code in java_files.items():
            class_match = re.search(r'public\s+(?:class|interface)\s+(\w+)', code)
            if not class_match:
                continue
                
            class_name = class_match.group(1)
            methods = self._extract_method_signatures(code)
            all_methods[class_name] = methods
        
        # Validate method calls
        for file_path, code in java_files.items():
            method_calls = self._extract_method_calls(code)
            
            for call in method_calls:
                obj_name, method_name = call
                
                # Skip validation for standard classes and this/super calls
                if obj_name in ['this', 'super'] or self._is_standard_class(obj_name):
                    continue
                
                # Check if method exists in referenced class
                if obj_name in all_methods:
                    if method_name not in all_methods[obj_name]:
                        self.warnings.append(
                            f"{file_path}: Method '{method_name}' not found in class '{obj_name}'"
                        )
        
        return all_valid
    
    def _extract_method_signatures(self, code: str) -> Dict[str, str]:
        """Extract method signatures from class code"""
        methods = {}
        
        method_pattern = r'(?:public|private|protected)\s+(?:static\s+)?(\w+)\s+(\w+)\s*\([^)]*\)'
        matches = re.findall(method_pattern, code)
        
        for return_type, method_name in matches:
            methods[method_name] = f"{return_type} {method_name}"
        
        return methods
    
    def _extract_method_calls(self, code: str) -> List[Tuple[str, str]]:
        """Extract method calls from code"""
        calls = []
        
        # Pattern: object.method()
        call_pattern = r'(\w+)\.(\w+)\s*\('
        matches = re.findall(call_pattern, code)
        
        calls.extend(matches)
        return calls
    
    def _test_actual_compilation(self, java_files: Dict[str, str], project_name: str) -> bool:
        """Test actual compilation using javac if available"""
        
        # SKIP COMPILATION TEST if Spring Boot dependencies detected
        # These require Maven/Gradle with pom.xml/build.gradle for proper compilation
        # The final validation with complete project will handle this correctly
        has_spring_boot = any('@SpringBootApplication' in code or 'org.springframework' in code 
                              for code in java_files.values())
        has_external_deps = any('CobolMath' in code or code.endswith('Dao.java') 
                               for file_path, code in java_files.items())
        
        if has_spring_boot or has_external_deps:
            self.warnings.append(
                "Skipping javac compilation test - project uses Spring Boot or external dependencies. "
                "Final validation with Maven will verify compilation."
            )
            self.logger.info("⏭️  Skipping premature compilation test - will validate with Maven later")
            return True
        
        try:
            # Check if javac is available
            result = subprocess.run(['javac', '-version'], 
                                  capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                self.warnings.append("javac not available - skipping actual compilation test")
                return True
        except (subprocess.TimeoutExpired, FileNotFoundError):
            self.warnings.append("javac not available - skipping actual compilation test")
            return True
        
        # Create temporary directory for compilation test
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            try:
                # Write all Java files to temp directory
                for file_path, code in java_files.items():
                    full_path = temp_path / file_path
                    full_path.parent.mkdir(parents=True, exist_ok=True)
                    full_path.write_text(code, encoding='utf-8')
                
                # Try to compile all Java files
                java_files_list = list(temp_path.rglob("*.java"))
                if not java_files_list:
                    self.errors.append("No Java files found for compilation test")
                    return False
                
                # Run javac
                cmd = ['javac', '-cp', str(temp_path)] + [str(f) for f in java_files_list]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                
                if result.returncode != 0:
                    self.errors.append(f"Compilation failed: {result.stderr}")
                    return False
                else:
                    self.logger.info("✅ Actual compilation test passed")
                    return True
                    
            except subprocess.TimeoutExpired:
                self.errors.append("Compilation test timed out")
                return False
            except Exception as e:
                self.errors.append(f"Compilation test error: {str(e)}")
                return False


def validate_project_compilation(
    java_files: Dict[str, str], 
    project_name: str = "test-project"
) -> Tuple[bool, List[str], List[str]]:
    """
    Convenience function to validate Java project compilation.
    
    Args:
        java_files: Dictionary mapping file paths to Java source code
        project_name: Name for the test project
        
    Returns:
        Tuple of (is_compilable, errors, warnings)
    """
    validator = JavaCompilationValidator()
    return validator.validate_project_compilation(java_files, project_name)


def validate_single_file_compilation(java_code: str, file_path: str = "") -> Tuple[bool, List[str], List[str]]:
    """
    Validate compilation of a single Java file.
    
    Args:
        java_code: Java source code
        file_path: Optional file path
        
    Returns:
        Tuple of (is_compilable, errors, warnings)
    """
    if not file_path:
        file_path = "TestClass.java"
    
    java_files = {file_path: java_code}
    return validate_project_compilation(java_files, "single-file-test")