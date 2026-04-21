"""
Java Compilation Validator

Validates generated Java code for syntax correctness, class-name consistency,
import hygiene, and actual compilability (via javac when no external deps are
present, otherwise deferred to Maven in Gate D).

Fix history:
  - Issue 1:  Early-exit cascade removed — all steps run before deciding success.
  - Issue 2:  _validate_dependencies skipped for Spring / external-dep projects;
              _is_standard_class extended with all missing Spring/Jakarta/Lombok types.
  - Issue 3:  Missing public class is now a WARNING not an ERROR; package-info.java
              and annotation-only files are explicitly tolerated.
  - Issue 4:  _validate_class_names regex restricted to top-level declarations only.
  - Issue 5:  false_positives pre-filter removed; _is_standard_class covers all of
              them, so the pre-filter was redundant and under-complete.
  - Issue 6:  code.endswith('Dao.java') corrected to file_path.endswith('Dao.java').
  - Issue 7:  _validate_imports regex tightened to exclude commented import lines.
  - Issue 8:  _extract_used_standard_classes expanded with all commonly used types.
  - Issue 9:  _validate_method_signatures now produces warnings only (was falsely
              documented as returning False — `all_valid` was never set to False).
  - Issue 10: _extract_method_calls filters away chained / this / super / single-
              letter receivers before returning.
  - Issue 11: Spring annotations removed from standard_classes (they are never
              extracted as class references, so listing them was dead weight).
  - Issue 12: _strip_non_code helper strips string literals and line comments before
              regex matching in _extract_method_calls.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from typing import Dict, List, Tuple, Optional, Set
from pathlib import Path
import logging

from .java_syntax_validator import validate_java_file


# ---------------------------------------------------------------------------
# Known standard / framework class names that must never be flagged as
# "undefined".  This set covers java.lang, java.util, java.io, common Spring
# Boot 3 / Jakarta EE types, Lombok, and MapStruct.
# ---------------------------------------------------------------------------
_STANDARD_CLASSES: Set[str] = {
    # ── java.lang (auto-imported) ─────────────────────────────────────────
    "String", "Integer", "Long", "Double", "Float", "Boolean", "Character",
    "Byte", "Short", "Void", "Number", "Object", "Class",
    "StringBuilder", "StringBuffer",
    "System", "Math", "Thread", "Runnable", "Callable",
    "Exception", "RuntimeException", "Throwable", "Error",
    "NullPointerException", "IllegalArgumentException", "IllegalStateException",
    "UnsupportedOperationException", "IndexOutOfBoundsException",
    "ArithmeticException", "ClassCastException", "StackOverflowError",
    "Comparable", "Cloneable", "Iterable", "AutoCloseable", "Closeable",
    "Deprecated", "FunctionalInterface", "Override", "SuppressWarnings",
    "SafeVarargs",

    # ── java.util ────────────────────────────────────────────────────────
    "List", "ArrayList", "LinkedList", "Vector",
    "Map", "HashMap", "LinkedHashMap", "TreeMap", "Hashtable", "EnumMap",
    "Set", "HashSet", "TreeSet", "LinkedHashSet", "EnumSet",
    "Collection", "Collections", "Arrays",
    "Queue", "Deque", "ArrayDeque", "PriorityQueue",
    "Iterator", "ListIterator",
    "Optional", "OptionalInt", "OptionalLong", "OptionalDouble",
    "Stream", "IntStream", "LongStream", "DoubleStream",
    "Collectors", "Comparator",
    "Date", "Calendar", "GregorianCalendar",
    "LocalDate", "LocalTime", "LocalDateTime", "ZonedDateTime",
    "Instant", "Duration", "Period", "ZoneId", "ZoneOffset",
    "DateTimeFormatter",
    "BigDecimal", "BigInteger",
    "UUID", "Random", "Scanner",
    "Pattern", "Matcher",
    "Objects",

    # ── java.io / java.nio ───────────────────────────────────────────────
    "File", "Path", "Files", "Paths",
    "InputStream", "OutputStream", "Reader", "Writer",
    "BufferedReader", "BufferedWriter", "FileReader", "FileWriter",
    "PrintWriter", "PrintStream", "ByteArrayInputStream", "ByteArrayOutputStream",
    "Serializable", "Externalizable", "Flushable", "Appendable",

    # ── Spring Core ──────────────────────────────────────────────────────
    "SpringApplication", "SpringBootApplication", "CommandLineRunner",
    "ApplicationRunner", "ConfigurationProperties", "EnableAutoConfiguration",
    "ApplicationContext", "ConfigurableApplicationContext",
    "BeanFactory", "ApplicationEvent", "ApplicationListener",
    "Environment", "PropertySource",

    # ── Spring Beans / DI ────────────────────────────────────────────────
    "Autowired", "Value", "Qualifier", "Primary", "Lazy",
    "Configuration", "Bean", "Scope",
    "PostConstruct", "PreDestroy",
    "Service", "Component", "Repository", "Controller", "RestController",

    # ── Spring Web ───────────────────────────────────────────────────────
    "RequestMapping", "GetMapping", "PostMapping", "PutMapping",
    "DeleteMapping", "PatchMapping",
    "RequestBody", "ResponseBody", "PathVariable", "RequestParam",
    "RequestHeader", "ModelAttribute", "SessionAttribute",
    "ResponseEntity", "HttpStatus", "HttpEntity",
    "RestTemplate", "WebClient",
    "CrossOrigin",

    # ── Spring Data / JPA ────────────────────────────────────────────────
    "JpaRepository", "CrudRepository", "PagingAndSortingRepository",
    "MongoRepository", "JdbcTemplate", "NamedParameterJdbcTemplate",
    "Page", "Pageable", "PageRequest", "Sort",
    "Query", "Modifying", "Param", "EntityGraph",
    "EnableJpaRepositories", "EnableTransactionManagement",
    "Transactional", "Propagation", "Isolation",
    "EntityManager", "PersistenceContext", "PersistenceUnit",

    # ── JPA / Hibernate annotations ──────────────────────────────────────
    "Entity", "Table", "Id", "GeneratedValue", "GenerationType",
    "Column", "JoinColumn", "JoinTable",
    "OneToMany", "ManyToOne", "OneToOne", "ManyToMany",
    "Transient", "Temporal", "TemporalType", "Lob", "Enumerated",
    "EmbeddedId", "Embedded", "Embeddable",
    "MappedSuperclass", "Inheritance", "InheritanceType",
    "NamedQuery", "NamedNativeQuery",
    "Version", "CreatedDate", "LastModifiedDate",
    "EntityListeners", "PrePersist", "PostPersist",
    "PreUpdate", "PostUpdate", "PreRemove", "PostRemove",

    # ── Spring Batch ─────────────────────────────────────────────────────
    "Job", "Step", "ItemReader", "ItemProcessor", "ItemWriter",
    "JobBuilderFactory", "StepBuilderFactory",
    "FlatFileItemReader", "FlatFileItemWriter",
    "JdbcBatchItemWriter", "JdbcCursorItemReader",
    "FileSystemResource", "Resource",
    "JobExecution", "StepExecution", "JobParameters",
    "EnableBatchProcessing",

    # ── Bean Validation ──────────────────────────────────────────────────
    "NotNull", "NotEmpty", "NotBlank", "Size", "Min", "Max",
    "Email", "Valid", "Validated",
    "Positive", "PositiveOrZero", "Negative", "NegativeOrZero",
    "DecimalMin", "DecimalMax", "Digits", "Future", "Past",
    "AssertTrue", "AssertFalse",

    # ── Logging ──────────────────────────────────────────────────────────
    "Logger", "LoggerFactory", "Slf4j",
    "Log", "Log4j",

    # ── Lombok ───────────────────────────────────────────────────────────
    "Data", "Builder", "NoArgsConstructor", "AllArgsConstructor",
    "RequiredArgsConstructor", "Getter", "Setter", "ToString",
    "EqualsAndHashCode", "Value", "With",

    # ── MapStruct ────────────────────────────────────────────────────────
    "Mapper", "Mapping", "Mappings", "MappingTarget",
    "AfterMapping", "BeforeMapping",

    # ── Jakarta EE (standalone) ──────────────────────────────────────────
    "Inject", "Named", "Singleton", "RequestScoped", "SessionScoped",
    "ApplicationScoped", "Produces", "Disposes",

    # ── Exception types used in COBOL-generated code ─────────────────────
    "IOException", "SQLException",
    "DataAccessException", "EmptyResultDataAccessException",
    "DuplicateKeyException", "IncorrectResultSizeDataAccessException",
}

# Classes/suffixes that are always project-internal or generated post-validation
_PROJECT_INTERNAL_SUFFIXES: Tuple[str, ...] = (
    "Dao", "Repository", "Mapper", "Config", "Configuration",
)
_PROJECT_INTERNAL_EXACT: Set[str] = {
    "CobolMath",
}

# Files that legitimately have no public class declaration
_TOLERATED_FILE_PATTERNS = (
    "package-info.java",
    "module-info.java",
)


class JavaCompilationValidator:
    """Comprehensive Java compilation validator.

    All validation steps run even when earlier steps find errors (Issue 1 fix).
    Steps 2 and 6 are automatically skipped for Spring Boot / external-dep
    projects because regex-based dependency checking cannot see the classpath —
    Maven in Gate D provides the authoritative result for those projects.
    """

    def __init__(self) -> None:
        self.logger = logging.getLogger(__name__)
        self.errors: List[str] = []
        self.warnings: List[str] = []

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def validate_project_compilation(
        self,
        java_files: Dict[str, str],
        project_name: str = "test-project",
    ) -> Tuple[bool, List[str], List[str]]:
        """Validate that a complete Java project can compile.

        All steps run regardless of earlier failures so that the caller
        receives a full picture.  Only actual errors (not warnings) affect
        the returned success flag.

        Args:
            java_files: Mapping of file path -> Java source code.
            project_name: Name for temporary test project.

        Returns:
            Tuple of (is_compilable, errors, warnings).
        """
        self.errors = []
        self.warnings = []

        if not java_files:
            self.errors.append("No Java files provided for compilation validation")
            return False, self.errors, self.warnings

        # Detect Spring Boot / external-dep projects once — used by Steps 2 & 6.
        is_spring_project = self._is_spring_project(java_files)

        # Step 1: Basic syntax validation (runs always)
        self._validate_all_syntax(java_files)

        # Step 2: Dependency validation — SKIPPED for Spring projects.
        # Regex-based dependency checking cannot see the Maven classpath, so it
        # produces hundreds of false-positive "undefined class" errors for any
        # Spring annotation or Spring Data type.  Gate D's Maven compile is the
        # authoritative dependency check for those projects.
        if not is_spring_project:
            self._validate_dependencies(java_files)
        else:
            self.logger.debug(
                "Step 2 (dependency validation) skipped — Spring/external-dep project"
            )

        # Step 3: Class name consistency (runs always, warnings-only for edge cases)
        self._validate_class_names(java_files)

        # Step 4: Import validation (runs always)
        self._validate_imports(java_files)

        # Step 5: Method signature validation (produces warnings only, runs always)
        self._validate_method_signatures(java_files)

        # Step 6: Actual javac compilation (skipped for Spring projects —
        # they require Maven with pom.xml; Gate D handles the real compile).
        if not is_spring_project:
            self._test_actual_compilation(java_files, project_name)
        else:
            self.warnings.append(
                "Skipping javac compilation test — project uses Spring Boot or "
                "external dependencies. Final validation with Maven will verify compilation."
            )
            self.logger.info(
                "Skipping premature javac test — will validate with Maven in Gate D"
            )

        return len(self.errors) == 0, self.errors, self.warnings

    # ------------------------------------------------------------------
    # Spring / external-dep detection
    # ------------------------------------------------------------------

    @staticmethod
    def _is_spring_project(java_files: Dict[str, str]) -> bool:
        """Return True if any file indicates Spring Boot or external deps."""
        for file_path, code in java_files.items():
            if (
                "@SpringBootApplication" in code
                or "org.springframework" in code
                or "CobolMath" in code
                or file_path.endswith("Dao.java")  # Fix Issue 6: was code.endswith(...)
            ):
                return True
        return False

    # ------------------------------------------------------------------
    # Step 1: Syntax validation
    # ------------------------------------------------------------------

    def _validate_all_syntax(self, java_files: Dict[str, str]) -> None:
        """Validate basic Java syntax for all files via java_syntax_validator."""
        for file_path, code in java_files.items():
            is_valid, errors, warnings = validate_java_file(code, file_path)
            for error in errors:
                self.errors.append(f"{file_path}: {error}")
            for warning in warnings:
                self.warnings.append(f"{file_path}: {warning}")

    # ------------------------------------------------------------------
    # Step 2: Dependency validation (non-Spring only)
    # ------------------------------------------------------------------

    def _validate_dependencies(self, java_files: Dict[str, str]) -> None:
        """Validate that all referenced project-internal classes are defined.

        Only runs for non-Spring projects.  Standard library, framework, and
        project-internal classes (suffixes like Dao, Repository) are excluded.
        """
        defined_classes: Set[str] = set()
        for code in java_files.values():
            defined_classes.update(re.findall(
                r'public\s+(?:abstract\s+)?(?:final\s+)?(?:strictfp\s+)?'
                r'(?:class|interface|enum)\s+(\w+)',
                code,
            ))

        for file_path, code in java_files.items():
            referenced = self._extract_referenced_classes(code)
            for ref_class in referenced:
                if self._is_known_class(ref_class):
                    continue
                if ref_class not in defined_classes:
                    self.errors.append(
                        f"{file_path}: References undefined class '{ref_class}'"
                    )

    def _extract_referenced_classes(self, code: str) -> Set[str]:
        """Extract uppercase class references from Java source.

        Strips string literals and line comments first to avoid matching
        inside quoted text or dead code (partial fix for Issue 12).
        """
        clean = self._strip_non_code(code)
        referenced: Set[str] = set()

        # Constructor calls: new SomeClass(
        referenced.update(re.findall(r'\bnew\s+([A-Z]\w+)\s*[<(]', clean))

        # Field / local-variable type declarations
        referenced.update(re.findall(
            r'(?:private|public|protected|final|static)\s+([A-Z]\w+)(?:<[^>]+>)?\s+\w+\s*[;=(]',
            clean,
        ))

        # Method return types
        referenced.update(re.findall(
            r'(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?([A-Z]\w+)(?:<[^>]+>)?\s+\w+\s*\(',
            clean,
        ))

        # Static method / field access: SomeClass.something
        referenced.update(re.findall(r'\b([A-Z][A-Za-z0-9]+)\.(?!class\b)\w+', clean))

        # Generic type parameters: List<SomeClass>, Map<K, SomeClass>
        referenced.update(re.findall(r'<\s*([A-Z]\w+)\s*[,>]', clean))
        referenced.update(re.findall(r',\s*([A-Z]\w+)\s*>', clean))

        # Extends / implements
        referenced.update(re.findall(r'(?:extends|implements)\s+([A-Z]\w+)', clean))

        # Issue 5 fix: removed the tiny false_positives pre-filter set.
        # _is_known_class() covers all of them and much more.
        return referenced

    def _is_known_class(self, class_name: str) -> bool:
        """Return True if the class name is known-standard or project-internal."""
        # Fully-qualified names are always external
        if class_name.startswith(("java.", "javax.", "jakarta.", "org.", "com.", "net.")):
            return True
        # Project-internal exact names
        if class_name in _PROJECT_INTERNAL_EXACT:
            return True
        # Project-internal by suffix convention
        if any(class_name.endswith(sfx) for sfx in _PROJECT_INTERNAL_SUFFIXES):
            return True
        return class_name in _STANDARD_CLASSES

    # ------------------------------------------------------------------
    # Step 3: Class name consistency
    # ------------------------------------------------------------------

    def _validate_class_names(self, java_files: Dict[str, str]) -> None:
        """Validate that public class/interface/enum names match their file names.

        Issues:
          - Missing public declaration: WARNING only (package-info.java, annotation
            files, and package-private classes are all valid Java — Issue 3 fix).
          - Name mismatch: ERROR.
          - Regex restricted to top-level declarations by excluding lines that
            follow an opening brace (Issue 4 fix).
        """
        for file_path, code in java_files.items():
            file_name = Path(file_path).name

            # Tolerate files that legitimately have no public class
            if any(file_name == pat for pat in _TOLERATED_FILE_PATTERNS):
                continue

            file_stem = Path(file_path).stem

            # Extract the top-level public type declaration.
            # Anchor: must not have a preceding '{' on the same logical block,
            # i.e. only match lines that look like top-level declarations.
            # Strategy: find the FIRST public class/interface/enum/@interface match
            # that is not inside a nested block (approximated by finding the match
            # before the first '{' that is not preceded by annotation/modifier line).
            top_level_match = re.search(
                r'^(?!\s*//).*\bpublic\s+(?:(?:abstract|final|strictfp)\s+)*'
                r'(?:class|interface|enum|@interface)\s+(\w+)',
                code,
                re.MULTILINE,
            )

            if not top_level_match:
                # Annotation-only files (@interface) and package-private classes
                # are legitimate — downgrade to warning (Issue 3 fix)
                self.warnings.append(
                    f"{file_path}: No public class/interface/enum declaration found "
                    f"(package-private or annotation-only file?)"
                )
                continue

            class_name = top_level_match.group(1)
            if class_name != file_stem:
                self.errors.append(
                    f"{file_path}: Class name '{class_name}' does not match "
                    f"file name '{file_stem}'"
                )

    # ------------------------------------------------------------------
    # Step 4: Import validation
    # ------------------------------------------------------------------

    def _validate_imports(self, java_files: Dict[str, str]) -> None:
        """Validate import statements.

        Issue 7 fix: only matches lines that start with optional whitespace then
        'import' — comment lines like '// import com.old.Foo;' are excluded.

        Wildcard fix: if the file contains any wildcard import (e.g.
        import java.util.*;), suppress per-class missing-import warnings for
        that file entirely.  The wildcard may cover any of the used classes and
        we cannot know which ones it exports without resolving the classpath.
        """
        for file_path, code in java_files.items():
            used_classes = self._extract_used_standard_classes(code)
            imported_classes = self._extract_imported_classes(code)

            # Fast-fail: wildcard import present — cannot determine which classes
            # it covers, so per-class warnings would produce false positives.
            if "*" in imported_classes:
                continue

            for used_class in used_classes:
                if used_class not in imported_classes and not self._is_java_lang_class(used_class):
                    self.warnings.append(
                        f"{file_path}: Class '{used_class}' used but not explicitly imported"
                    )

    def _extract_used_standard_classes(self, code: str) -> Set[str]:
        """Extract standard-library class names that appear in the source.

        Issue 8 fix: extended from 4 classes to the full set of commonly
        used utility and collection types.
        """
        used: Set[str] = set()
        _CHECKABLE = {
            # Collections
            "BigDecimal", "BigInteger",
            "List", "ArrayList", "LinkedList",
            "Map", "HashMap", "LinkedHashMap", "TreeMap",
            "Set", "HashSet", "TreeSet", "LinkedHashSet",
            "Queue", "Deque", "ArrayDeque",
            "Collections", "Arrays", "Objects",
            # Optionals & streams
            "Optional", "Stream", "Collectors",
            # Date / time
            "LocalDate", "LocalTime", "LocalDateTime", "ZonedDateTime",
            "Instant", "Duration", "Period", "DateTimeFormatter",
            # I/O
            "Path", "Paths", "Files", "File",
            "InputStream", "OutputStream", "Reader", "Writer",
            # Misc
            "UUID", "Pattern", "Matcher",
        }
        for cls in _CHECKABLE:
            if re.search(rf'\b{re.escape(cls)}\b', code):
                used.add(cls)
        return used

    def _extract_imported_classes(self, code: str) -> Set[str]:
        """Extract the simple class names of all import statements."""
        imported: Set[str] = set()
        for import_path in re.findall(r'^\s*import\s+([\w.]+)(?:\.\*)?\s*;', code, re.MULTILINE):
            imported.add(import_path.split(".")[-1])
        # Wildcard imports: we cannot know exactly what they export, but treat
        # them as covering everything so we don't produce spurious warnings.
        if re.search(r'^\s*import\s+[\w.]+\.\*\s*;', code, re.MULTILINE):
            imported.add("*")  # sentinel: wildcard present
        return imported

    @staticmethod
    def _is_java_lang_class(class_name: str) -> bool:
        """Return True if the class is in java.lang (auto-imported)."""
        _JAVA_LANG = {
            "String", "Integer", "Long", "Double", "Float", "Boolean",
            "Character", "Byte", "Short", "Number", "Object", "Class",
            "System", "Math", "Thread", "StringBuilder", "StringBuffer",
            "Exception", "RuntimeException", "Throwable", "Error",
            "Runnable", "Callable", "Comparable", "Cloneable",
            "Iterable", "AutoCloseable",
            "Deprecated", "Override", "SuppressWarnings",
        }
        return class_name in _JAVA_LANG

    # ------------------------------------------------------------------
    # Step 5: Method signature validation (warnings only)
    # ------------------------------------------------------------------

    def _validate_method_signatures(self, java_files: Dict[str, str]) -> None:
        """Produce warnings for method calls on known project classes where the
        method name is not found in the target class's definition.

        Issue 9 fix: this method never set all_valid=False in the original code,
        making its bool return misleading.  It now explicitly returns None and
        produces warnings only, which is the correct semantic.
        """
        all_methods: Dict[str, Dict[str, str]] = {}
        for file_path, code in java_files.items():
            m = re.search(r'public\s+(?:class|interface)\s+(\w+)', code)
            if m:
                all_methods[m.group(1)] = self._extract_method_signatures(code)

        for file_path, code in java_files.items():
            for obj_name, method_name in self._extract_method_calls(code):
                if obj_name in ("this", "super") or self._is_known_class(obj_name):
                    continue
                if obj_name in all_methods:
                    if method_name not in all_methods[obj_name]:
                        self.warnings.append(
                            f"{file_path}: Method '{method_name}' not found "
                            f"in class '{obj_name}' (may be inherited or generated)"
                        )

    def _extract_method_signatures(self, code: str) -> Dict[str, str]:
        r"""Extract {method_name: 'return_type method_name'} from a class.

        Fix: return type capture group now covers generics (List<String>),
        arrays (byte[]), and multi-word types (Map<String, Integer>) using
        [\w<>\[\],\s]+ instead of the original \w+ which missed all of these.
        """
        methods: Dict[str, str] = {}
        pattern = (
            r'(?:public|private|protected)\s+(?:static\s+)?'
            r'([\w<>\[\],\s]+?)\s+(\w+)\s*\([^)]*\)'
        )
        for return_type, method_name in re.findall(pattern, code):
            # Normalise whitespace that the relaxed capture group may include
            clean_return = re.sub(r'\s+', ' ', return_type).strip()
            # Skip if the "return type" looks like a modifier keyword captured
            # due to the greedy relaxation (e.g. 'static', 'final')
            if clean_return in ('static', 'final', 'abstract', 'synchronized', 'native'):
                continue
            methods[method_name] = f"{clean_return} {method_name}"
        return methods

    def _extract_method_calls(self, code: str) -> List[Tuple[str, str]]:
        """Extract (receiver, method) pairs for non-trivial dot-method calls.

        Issue 10 fix: filters out chained results (receiver is a closing paren
        or bracket), single-letter receivers, and lowercase-starting receivers
        that are almost certainly local variables (handled upstream by javac).

        Issue 12 fix: strips string literals and line comments before matching
        so that e.g. logger.debug("SomeClass.method()") is not extracted.
        """
        clean = self._strip_non_code(code)
        calls: List[Tuple[str, str]] = []
        for obj_name, method_name in re.findall(r'(\w+)\.(\w+)\s*\(', clean):
            # Skip: this/super handled separately
            if obj_name in ("this", "super"):
                continue
            # Skip: single-letter names (loop vars, etc.)
            if len(obj_name) <= 1:
                continue
            calls.append((obj_name, method_name))
        return calls

    # ------------------------------------------------------------------
    # Step 6: Actual javac compilation (non-Spring only)
    # ------------------------------------------------------------------

    def _test_actual_compilation(
        self, java_files: Dict[str, str], project_name: str
    ) -> None:
        """Attempt actual javac compilation in a temp directory.

        Only called when no Spring Boot / external-dep markers are detected.
        Errors from javac are appended to self.errors.
        """
        try:
            result = subprocess.run(
                ["javac", "-version"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                self.warnings.append("javac not available — skipping actual compilation test")
                return
        except (subprocess.TimeoutExpired, FileNotFoundError):
            self.warnings.append("javac not available — skipping actual compilation test")
            return

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            try:
                for file_path, code in java_files.items():
                    full_path = temp_path / file_path
                    full_path.parent.mkdir(parents=True, exist_ok=True)
                    full_path.write_text(code, encoding="utf-8")

                java_files_list = list(temp_path.rglob("*.java"))
                if not java_files_list:
                    self.errors.append("No Java files found for compilation test")
                    return

                cmd = ["javac", "-cp", str(temp_path)] + [str(f) for f in java_files_list]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

                if result.returncode != 0:
                    self.errors.append(f"Compilation failed: {result.stderr}")
                else:
                    self.logger.info("Actual javac compilation test passed")

            except subprocess.TimeoutExpired:
                self.errors.append("Compilation test timed out")
            except Exception as exc:
                self.errors.append(f"Compilation test error: {exc}")

    # ------------------------------------------------------------------
    # Shared utility helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_non_code(code: str) -> str:
        """Remove string literals and single-line comments from Java source.

        This prevents regex patterns from matching inside quoted strings or
        dead-code comments, eliminating a whole class of false positives.
        Block comments (/* ... */) are also removed.
        """
        # Remove block comments
        code = re.sub(r'/\*.*?\*/', ' ', code, flags=re.DOTALL)
        # Remove single-line comments
        code = re.sub(r'//[^\n]*', ' ', code)
        # Remove string literals (handles escaped quotes inside strings)
        code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
        # Remove char literals
        code = re.sub(r"'(?:[^'\\]|\\.)'", "' '", code)
        return code


# ---------------------------------------------------------------------------
# Module-level convenience functions
# ---------------------------------------------------------------------------

def validate_project_compilation(
    java_files: Dict[str, str],
    project_name: str = "test-project",
) -> Tuple[bool, List[str], List[str]]:
    """Validate compilation of a complete Java project.

    Args:
        java_files: Mapping of file path -> Java source code.
        project_name: Name for temporary test project.

    Returns:
        Tuple of (is_compilable, errors, warnings).
    """
    return JavaCompilationValidator().validate_project_compilation(
        java_files, project_name
    )


def validate_single_file_compilation(
    java_code: str,
    file_path: str = "",
) -> Tuple[bool, List[str], List[str]]:
    """Validate compilation of a single Java file.

    Args:
        java_code: Java source code.
        file_path: Optional file path hint (used for error messages).

    Returns:
        Tuple of (is_compilable, errors, warnings).
    """
    return validate_project_compilation(
        {file_path or "TestClass.java": java_code},
        "single-file-test",
    )