"""
Gate E: Testing Orchestrator

Generates minimal Spring Boot tests for each service class and executes
`mvn test` against the generated project. Logs results and surfaces
coverage statistics for the conversion run.
"""

import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.path_utils import safe_mkdir, safe_write_text
from core.maven_reactor_utils import resolve_maven_reactor_invocation
from core.gate_e_assertion_builder import (
    build_gate_e_alignment_terms,
    extract_behavioral_assertions,
    java_string_literal,
    public_method_names_from_java,
)

logger = logging.getLogger(__name__)


class TestingOrchestrator:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.placeholder_context = self.config.get("context_pojo", "ProgramContext")

    def run_tests(
        self,
        project_dir: Path,
        service_files: List[Path],
        program_summaries: Optional[Dict[str, Any]] = None,
        stem_to_program: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Generate simple tests and execute Maven tests.

        Args:
            program_summaries: COBOL program name -> program_summary artifact (optional).
            stem_to_program: Java service class stem (e.g. ``FooService``) -> COBOL program name.
        """
        generated_tests = self._generate_tests_for_services(
            project_dir,
            service_files,
            program_summaries=program_summaries or {},
            stem_to_program=stem_to_program or {},
        )
        test_result = self._execute_maven_test(project_dir)

        return {
            "generated_tests": generated_tests,
            "test_result": test_result,
        }

    def _generate_tests_for_services(
        self,
        project_dir: Path,
        service_files: List[Path],
        program_summaries: Dict[str, Any],
        stem_to_program: Dict[str, str],
    ) -> List[str]:
        created = []
        seen_identities = set()

        for service_path in service_files:
            service_identity = self._service_identity(project_dir, service_path)
            if service_identity in seen_identities:
                logger.info(
                    "[Gate E] Skipping duplicate service identity during test generation: %s",
                    service_identity,
                )
                continue
            prog = stem_to_program.get(service_path.stem)
            ps = program_summaries.get(prog) if prog else None
            test_path = self._create_test_for_service(project_dir, service_path, ps)
            if test_path:
                seen_identities.add(service_identity)
                created.append(str(test_path))

        if not created:
            logger.info("[Gate E] No service tests were generated (no service files found)")
        return created

    def _service_identity(self, project_dir: Path, service_path: Path) -> str:
        """Return a stable package/class identity for duplicate suppression."""
        try:
            service_code = service_path.read_text(encoding="utf-8")
        except OSError:
            try:
                return str(service_path.relative_to(project_dir)).replace("\\", "/")
            except ValueError:
                return str(service_path)

        package_match = re.search(r"^package\s+([\w\.]+);", service_code, re.MULTILINE)
        package = package_match.group(1) if package_match else ""
        class_match = re.search(r"public\s+class\s+(\w+)", service_code)
        class_name = class_match.group(1) if class_match else service_path.stem
        return f"{package}.{class_name}" if package else class_name

    def _create_test_for_service(
        self,
        project_dir: Path,
        service_path: Path,
        program_summary: Optional[dict] = None,
    ) -> Optional[Path]:
        rel = service_path.relative_to(project_dir)
        parts = rel.parts
        try:
            src_index = parts.index("src")
        except ValueError:
            return None
        module_root = project_dir.joinpath(*parts[:src_index])
        service_code = service_path.read_text(encoding="utf-8")

        package_match = re.search(r'^package\s+([\w\.]+);', service_code, re.MULTILINE)
        package = package_match.group(1) if package_match else ""
        import_lookup = self._extract_import_lookup(service_code)

        class_match = re.search(r'public\s+class\s+(\w+)', service_code)
        class_name = class_match.group(1) if class_match else service_path.stem
        test_class_name = f"{class_name}Test"

        test_base = module_root / "src" / "test" / "java"
        test_dir = test_base / package.replace(".", "/") if package else test_base
        safe_mkdir(test_dir)

        test_path = test_dir / f"{test_class_name}.java"

        main_app = self._find_main_application_fqn(module_root)
        alignment_terms: List[str] = []
        if self.config.get("summary_assertions", True):
            alignment_terms = build_gate_e_alignment_terms(
                program_summary,
                service_code,
                max_terms=int(self.config.get("summary_assertion_max_terms", 8)),
            )
            if alignment_terms:
                logger.info(
                    "[Gate E] Summary alignment terms for %s: %s",
                    class_name,
                    alignment_terms,
                )

        # Extract behavioral assertion hints from program summary
        behavioral_hints: List[dict] = []
        if self.config.get("behavioral_assertions", True) and program_summary:
            method_names = public_method_names_from_java(service_code)
            behavioral_hints = extract_behavioral_assertions(
                program_summary, method_names,
                max_assertions=int(self.config.get("behavioral_assertion_max", 5)),
            )
            if behavioral_hints:
                logger.info(
                    "[Gate E] Behavioral assertion hints for %s: %d hint(s)",
                    class_name, len(behavioral_hints),
                )

        template = self._build_test_template(
            package,
            class_name,
            test_class_name,
            main_app,
            alignment_terms=alignment_terms,
            behavioral_hints=behavioral_hints,
            bean_override_fields=self._resolve_test_double_fields(service_code),
            bean_override_strategy=self._bean_override_strategy(),
            import_lookup=import_lookup,
        )
        safe_write_text(test_path, template)
        logger.info(f"[Gate E] Generated test {test_class_name} for {class_name} ({package or 'default pkg'})")
        return test_path

    def _find_main_application_fqn(self, module_root: Path) -> Optional[str]:
        """Return FQN of @SpringBootApplication MainApplication in this Maven module, if present."""
        java_root = module_root / "src" / "main" / "java"
        if not java_root.is_dir():
            return None
        for path in sorted(java_root.rglob("MainApplication.java")):
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if "@SpringBootApplication" not in text:
                continue
            pkg_match = re.search(r"^package\s+([\w.]+);", text, re.MULTILINE)
            if not pkg_match:
                continue
            return f"{pkg_match.group(1)}.MainApplication"
        return None

    @staticmethod
    def _extract_autowired_dependencies(service_code: str) -> List[tuple]:
        """Extract @Autowired field types and names from a service class.

        Returns a list of (type_name, field_name) tuples for fields that
        can be replaced in the test class via bean override annotations. Skips the service
        class itself (which is @Autowired in the test) and Logger fields.
        """
        # Match patterns like:
        #   @Autowired\n    private InventoryRepository inventoryRepository;
        #   private final OrderStatusRepository orderStatusRepository;  (constructor-injected)
        fields: List[tuple] = []
        seen: set = set()

        # Pattern 1: @Autowired fields
        for m in re.finditer(
            r"@Autowired\s+(?:private|protected)?\s*([\w<>,\s]+?)\s+(\w+)\s*;",
            service_code,
        ):
            ftype, fname = m.group(1).strip(), m.group(2).strip()
            if fname not in seen and fname != "log" and "Logger" not in ftype:
                fields.append((ftype, fname))
                seen.add(fname)

        # Pattern 2: private final fields (likely constructor-injected)
        for m in re.finditer(
            r"private\s+final\s+([\w<>,\s]+?)\s+(\w+)\s*;",
            service_code,
        ):
            ftype, fname = m.group(1).strip(), m.group(2).strip()
            if fname not in seen and fname != "log" and "Logger" not in ftype:
                fields.append((ftype, fname))
                seen.add(fname)

        return fields

    def _bean_override_strategy(self) -> str:
        """Return bean override strategy for generated tests.

        Supported values:
          - ``none``: default smoke-test mode, no bean overrides, no Mockito dependency
          - ``mockito``: opt-in Spring Framework bean overrides via ``@MockitoBean``
        """
        raw = str(self.config.get("bean_override_strategy", "none")).strip().lower()
        return raw if raw in {"none", "mockito"} else "none"

    def _resolve_test_double_fields(self, service_code: str) -> List[tuple]:
        """Return bean overrides only when explicitly enabled."""
        if self._bean_override_strategy() == "none":
            return []
        return self._extract_autowired_dependencies(service_code)

    @staticmethod
    def _extract_import_lookup(service_code: str) -> Dict[str, str]:
        """Map simple imported type names to fully-qualified imports."""
        lookup: Dict[str, str] = {}
        for match in re.finditer(r"^\s*import\s+([\w.]+);", service_code, re.MULTILINE):
            fqn = match.group(1).strip()
            simple = fqn.rsplit(".", 1)[-1]
            lookup[simple] = fqn
        return lookup

    def _build_test_template(
        self,
        package: str,
        class_name: str,
        test_class_name: str,
        main_application_fqn: Optional[str] = None,
        alignment_terms: Optional[List[str]] = None,
        behavioral_hints: Optional[List[dict]] = None,
        bean_override_fields: Optional[List[tuple]] = None,
        bean_override_strategy: str = "none",
        import_lookup: Optional[Dict[str, str]] = None,
    ) -> str:
        pkg_line = f"package {package};\n\n" if package else ""

        boot_test_attr = ""
        main_import = ""
        if main_application_fqn:
            simple_app = main_application_fqn.rsplit(".", 1)[-1]
            main_import = f"import {main_application_fqn};\n"
            boot_test_attr = f'(classes = {simple_app}.class)'

        alignment_terms = alignment_terms or []
        behavioral_hints = behavioral_hints or []
        bean_override_fields = bean_override_fields or []
        import_lookup = import_lookup or {}
        summary_test_block = ""
        behavioral_test_block = ""
        extra_imports = ""
        if alignment_terms or behavioral_hints:
            extra_imports = "import static org.junit.jupiter.api.Assertions.assertTrue;\n"

        # Optional bean override imports and field declarations for dependencies
        bean_override_import = ""
        bean_override_fields_block = ""
        dep_type_imports = ""
        if bean_override_fields and bean_override_strategy == "mockito":
            bean_override_import = (
                "import org.springframework.test.context.bean.override.mockito.MockitoBean;\n"
            )
            override_lines = []
            dep_import_lines = []
            seen_imports: set = set()
            for field_type, field_name in bean_override_fields:
                override_lines.append(
                    f"    @MockitoBean\n    private {field_type} {field_name};\n"
                )
                # Generate import for dependency types (repositories, services, etc.)
                # Skip primitives, java.lang types, and already-imported types
                base_type = field_type.split('<')[0].strip()  # Handle generics
                if (base_type and base_type[0].isupper()
                        and base_type not in seen_imports
                        and base_type not in ('String', 'Integer', 'Long', 'Boolean',
                                              'Double', 'Float', 'Object', 'List',
                                              'Map', 'Set', 'Optional')):
                    exact_import = import_lookup.get(base_type)
                    if exact_import:
                        dep_import_lines.append(f"import {exact_import};\n")
                    # Infer package from type name convention
                    elif base_type.endswith('Repository'):
                        dep_pkg = package.rsplit('.', 2)[0] if '.' in package else package
                        dep_import_lines.append(
                            f"import {dep_pkg}.shared.repository.{base_type};\n"
                        )
                    elif base_type.endswith('Service') and base_type != class_name:
                        # Sibling service — same package or shared
                        dep_import_lines.append(
                            f"import {package}.{base_type};\n"
                        )
                    elif base_type.endswith('ProgramContext'):
                        dep_pkg = package.rsplit('.', 2)[0] if '.' in package else package
                        dep_import_lines.append(
                            f"import {dep_pkg}.shared.dto.{base_type};\n"
                        )
                    seen_imports.add(base_type)
            bean_override_fields_block = "\n" + "\n".join(override_lines)
            if dep_import_lines:
                dep_type_imports = "".join(dep_import_lines)
        if alignment_terms:
            terms_java = ", ".join(java_string_literal(t) for t in alignment_terms)
            summary_test_block = f"""
    @Test
    void servicePublicApiReflectsProgramSummaryTerms() {{
        StringBuilder surface = new StringBuilder();
        surface.append(service.getClass().getSimpleName().toLowerCase());
        for (java.lang.reflect.Method m : service.getClass().getDeclaredMethods()) {{
            surface.append(' ');
            surface.append(m.getName().toLowerCase());
        }}
        String api = surface.toString();
        String[] terms = new String[] {{ {terms_java} }};
        for (String term : terms) {{
            assertTrue(
                api.contains(term.toLowerCase(java.util.Locale.ROOT)),
                "program summary term should appear in service API surface: " + term
            );
        }}
    }}
"""
        # Behavioral assertion hints: generate a test that documents expected behavior
        if behavioral_hints:
            hint_comments = []
            for hint in behavioral_hints:
                desc = hint.get("description", "").replace('"', '\\"')
                hint_type = hint.get("assertion_type", "not_null")
                method = hint.get("method", "execute")
                hint_comments.append(
                    f'        // [{hint_type}] {desc}'
                )
            hints_block = "\n".join(hint_comments)
            behavioral_test_block = f"""
    @Test
    void serviceBehaviorMatchesProgramSummary() {{
        // Behavioral assertions derived from COBOL program summary.
        // These document expected business outcomes — review and refine manually.
{hints_block}
        assertNotNull(service, "Service should be available for behavioral validation");
    }}
"""

        return f"""{pkg_line}import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import static org.junit.jupiter.api.Assertions.assertNotNull;
{bean_override_import}{extra_imports}{dep_type_imports}{main_import}
@SpringBootTest{boot_test_attr}
@ActiveProfiles("test")
class {test_class_name} {{

    @Autowired
    private {class_name} service;
{bean_override_fields_block}
    @Test
    void serviceIsNotNull() {{
        assertNotNull(service, "{class_name} should be autowired and not null");
    }}
{summary_test_block}{behavioral_test_block}
}}
"""

    def _execute_maven_test(self, project_dir: Path) -> Dict[str, Any]:
        """
        Execute Maven tests for the generated project.

        Uses docker_maven helpers for local-vs-Docker Maven fallback.
        """
        from core.docker_maven import check_maven_available

        start_time = time.time()
        maven_mode, maven_avail = check_maven_available()

        if not maven_avail:
            logger.warning("[Gate E] Maven not available (local or Docker); skipping test execution")
            return {"success": False, "reason": "mvn not found"}

        if maven_mode == "docker":
            logger.info("[Gate E] Running mvn test via Docker...")
            timeout_s = self.config.get("timeout_seconds", 300)
            import subprocess as _sp
            from core.docker_maven import MAVEN_DOCKER_IMAGE, _win_path_to_docker
            m2_path = Path.home() / ".m2"
            mvn_root, reactor_args = resolve_maven_reactor_invocation(
                Path(project_dir)
            )
            project_mount = f"{_win_path_to_docker(mvn_root)}:/workspace"
            docker_cmd = ["docker", "run", "--rm", "-v", project_mount]
            if m2_path.exists():
                docker_cmd.extend(["-v", f"{_win_path_to_docker(m2_path)}:/root/.m2"])
            docker_cmd.extend(
                ["-w", "/workspace", MAVEN_DOCKER_IMAGE, "mvn", *reactor_args, "test", "-B"]
            )
            try:
                result = _sp.run(docker_cmd, capture_output=True, text=True, timeout=timeout_s)
            except _sp.TimeoutExpired:
                duration = time.time() - start_time
                logger.error(f"[Gate E] Docker mvn test timed out after {duration:.0f}s")
                return {"success": False, "reason": "timeout", "duration_seconds": duration}
            except Exception as e:
                logger.error(f"[Gate E] Docker mvn test failed: {e}")
                return {"success": False, "reason": str(e)}

            duration = time.time() - start_time
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            tests_summary = self._parse_test_summary(output)
            tests_summary.update({
                "success": result.returncode == 0,
                "duration_seconds": duration,
                "return_code": result.returncode,
                "output": output,
            })
            if tests_summary["success"]:
                logger.info(f"[Gate E] Docker Maven tests passed ({tests_summary['tests_run']} tests in {duration:.0f}s)")
            else:
                logger.warning("[Gate E] Docker Maven tests failed or returned errors")
            return tests_summary

        # Local Maven path
        maven_cmd = "mvn.cmd" if os.name == "nt" else "mvn"

        if shutil.which(maven_cmd) is None:
            logger.warning("[Gate E] Local Maven executable not found; skipping test execution")
            return {
                "success": False,
                "reason": "mvn not found"
            }

        logger.info("[Gate E] Running mvn test...")
        mvn_root, reactor_args = resolve_maven_reactor_invocation(Path(project_dir))
        try:
            result = subprocess.run(
                [maven_cmd, *reactor_args, "test", "-B"],
                cwd=str(mvn_root),
                capture_output=True,
                text=True,
                timeout=self.config.get("timeout_seconds", 300)
            )
        except subprocess.TimeoutExpired:
            duration = time.time() - start_time
            logger.error(f"[Gate E] mvn test timed out after {duration:.0f}s")
            return {
                "success": False,
                "reason": "timeout",
                "duration_seconds": duration
            }
        except FileNotFoundError:
            logger.error("[Gate E] mvn executable not available in PATH")
            return {
                "success": False,
                "reason": "mvn not found"
            }

        duration = time.time() - start_time
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        tests_summary = self._parse_test_summary(output)
        tests_summary.update({
            "success": result.returncode == 0,
            "duration_seconds": duration,
            "return_code": result.returncode,
            "output": output
        })

        if tests_summary["success"]:
            logger.info(f"[Gate E] Maven tests passed ({tests_summary['tests_run']} tests in {duration:.0f}s)")
        else:
            logger.warning("[Gate E] Maven tests failed or returned errors")

        return tests_summary

    def _parse_test_summary(self, output: str) -> Dict[str, Any]:
        """
        Parse Maven surefire summary from test output.
        """
        summary = {
            "tests_run": 0,
            "failures": 0,
            "errors": 0,
            "skipped": 0
        }

        match = re.search(
            r"Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+),\s*Skipped:\s*(\d+)",
            output
        )
        if match:
            summary["tests_run"] = int(match.group(1))
            summary["failures"] = int(match.group(2))
            summary["errors"] = int(match.group(3))
            summary["skipped"] = int(match.group(4))

        return summary
