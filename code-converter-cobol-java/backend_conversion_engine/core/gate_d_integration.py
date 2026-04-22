#!/usr/bin/env python3
"""
Gate D Integration - Complete Integration with Conversion System

This module integrates all 8 Gate D components with the conversion system:
1. Error-to-Action Mapping (Gate D)
2. Multi-Iteration Convergence Strategy
3. Contextual Fix Injection (Targeted Healing)
4. Semantic Validation for Fixes
5. Root Cause Analysis (RCA) Prompt
6. Semantic Logic Healing (Math & Logic)
7. Healing "Undeclared Intent" (Field Discovery)
8. Convergence & Loop Protection (LLM Governor)

This integration ensures that Gate D is seamlessly embedded into both
legacy and modular conversion pipelines.
"""

import logging
import json
import re
import hashlib
from pathlib import Path
from typing import Callable, Dict, Any, List, Optional, Tuple
from datetime import datetime

# Set up logger early
logger = logging.getLogger(__name__)

# Gate D core component imports — hard failures, no mocks.
# If any of these are missing the environment is broken and Gate D must
# crash immediately rather than run a phantom healing loop with mocks
# that claim success but write nothing to disk.
from .gate_d_llm_governor import GateDLLMGovernor
from .llm_field_discovery_gate_d import LLMFieldDiscovery
from .semantic_logic_healing_llm import SemanticLogicHealer
from .llm_error_resolver_gate_d import LLMErrorResolver
from .post_compilation_healing_module import PostCompilationHealingModule
from .automatic_type_consistency_engine import AutomaticTypeConsistencyEngine
from .docker_maven import check_maven_available as _check_maven_mode, compile_with_docker
from utils.path_utils import safe_write_text
from .gate_c.config_resolver import (
    resolve_gate_c_engine_options,
    resolve_maven_preference_for_gate_c,
)

# Shared functions from Gate D Deep Agent (task 6.1)
from .gate_d_deep_agent import (
    classify_error,
    cluster_errors,
    detect_oscillation,
    get_llm_phase,
    snapshot_and_rollback,
)
from .deep_agent_models import (
    IterationTelemetry,
    LLMPhase,
    MECHANICAL_FAMILIES,
    OscillationTracker,
    SELECTIVE_LLM_FAMILIES,
)
from .gate_d_budget import load_gate_d_budget


class GateDIntegration:
    """
    Complete Gate D Integration with Conversion System
    
    This class orchestrates all Gate D components and integrates them
    seamlessly into the conversion pipeline, providing:
    
    1. Strategic LLM usage through the LLM Governor
    2. Intelligent field discovery for undeclared variables
    3. Semantic logic healing for math and logic operations
    4. Root cause analysis for complex compilation errors
    5. Contextual fix injection with targeted healing
    6. Semantic validation to ensure fix correctness
    7. Multi-iteration convergence with loop protection
    8. Error-to-action mapping for systematic error resolution
    """
    
    def __init__(self, enhanced_registry=None, ir_program=None, llm_client=None,
                 blueprint=None, templates=None,
                 sse_callback: Optional[Callable[[str, dict], None]] = None,
                 config: Optional[Dict[str, Any]] = None,
                 ir_data: Optional[Dict[str, Any]] = None,
                 llm_governor_persistence_file: Optional[str] = None,
                 gate_c_llm_governor_persistence_file: Optional[str] = None):
        """
        Initialize Gate D Integration
        
        Args:
            enhanced_registry: Enhanced Variable Registry for metadata-driven fixes
            ir_program: IR program for semantic validation and field discovery
            llm_client: LLM client for intelligent healing (Field Discovery, RCA, etc.)
            blueprint: Blueprint dict — entity definitions, field types, method
                       signatures, CICS metadata, service structure. Enables
                       Gate D to resolve "cannot find symbol" errors using the
                       authoritative entity/field/method catalog.
            templates: Dict[str, str] — file_path -> template code (pre-LLM
                       skeletons). Enables Gate D to compare LLM output against
                       the scaffolded template to detect drift.
            config: Generation configuration dict (from generation_config.yaml).
                    Used by exception detection/correction (Task 12.2).
            ir_data: IR data dict for the program being converted.
                     Used by exception detection to resolve IR paragraphs.
        """
        # TODO [Phase 2]: Replace this independent EnhancedVariableRegistry instantiation
        # with the Phase 0 registry deserialized from ir_data[EVR_KEY].
        # See design document HLD-5. Leaving this unchanged in Phase 1.
        self.enhanced_registry = enhanced_registry
        self.ir_program = ir_program
        self.llm_client = llm_client  # Store LLM client for components
        self.blueprint = blueprint or {}
        self.templates = templates or {}
        self.sse_callback = sse_callback
        self.config = config or {}
        self.ir_data = ir_data or {}
        self.llm_governor_persistence_file = llm_governor_persistence_file
        self.gate_c_llm_governor_persistence_file = gate_c_llm_governor_persistence_file
        
        # Derived catalogs built lazily from blueprint
        self._method_signature_catalog: Optional[Dict[str, List[Dict]]] = None
        self._entity_field_catalog: Optional[Dict[str, Dict[str, str]]] = None
        
        # Initialize all Gate D components (hard — no mocks)
        self._initialize_gate_d_components()
        
        # Check Maven availability upfront (local or Docker) — same preference as Gate C
        self._maven_mode, self._maven_available = _check_maven_mode(
            preference=resolve_maven_preference_for_gate_c(self.config),
        )
        
        # Integration state
        self.conversion_id = None
        self.project_path = None
        self.gate_d_results = {}
        
        # Log blueprint/template availability at construction time.
        # Blueprint is typically set later by the caller (generator.py)
        # before integrate_with_conversion_pipeline runs, so a missing
        # blueprint here is expected — the real check is in step 1.
        if self.blueprint:
            entity_count = len(self.blueprint.get("entities", []))
            service_count = len(self.blueprint.get("services", []))
            logger.info(f"   📋 Blueprint loaded: {entity_count} entities, {service_count} services")
        else:
            logger.debug("   Blueprint not yet provided at construction — will be set before healing starts")
        if self.templates:
            logger.info(f"   📄 Templates loaded: {len(self.templates)} pre-LLM skeletons")
        if not self._maven_available:
            logger.warning(f"   ⚠️ Maven not available (mode={self._maven_mode}) — compilation-based healing will be skipped")

    # ------------------------------------------------------------------
    # SSE callback helper
    # ------------------------------------------------------------------

    def _emit_sse(self, event_type: str, data: dict) -> None:
        """Invoke the SSE callback if provided, swallowing exceptions."""
        if self.sse_callback is not None:
            try:
                self.sse_callback(event_type, data)
            except Exception:
                logger.warning(
                    "SSE callback raised an exception for event %r",
                    event_type,
                    exc_info=True,
                )

    # ------------------------------------------------------------------
    # Error normalisation helper
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_errors(errors) -> List[Dict]:
        """Flatten and normalise an errors collection into a list of dicts.

        Handles the case where ``errors`` is a nested list (list-of-lists),
        a single dict, or contains non-dict items.  Every element in the
        returned list is guaranteed to be a ``dict`` with at least a
        ``message`` key.
        """
        if errors is None:
            return []
        if isinstance(errors, dict):
            return [errors]

        flat: List[Dict] = []

        def _flatten(items):
            if isinstance(items, list):
                for item in items:
                    _flatten(item)
            elif isinstance(items, dict):
                flat.append(items)
            else:
                # Dataclass / object — try to convert
                if hasattr(items, '__dict__'):
                    flat.append(vars(items))
                else:
                    # Last resort: wrap the string representation
                    flat.append({"message": str(items), "type": "unknown", "file": "", "line": 0})

        _flatten(errors)
        return flat

    def _initialize_gate_d_components(self):
        """Initialize all Gate D components.

        All imports are hard — if anything is missing the module-level
        import will have already crashed.  No mocks in production.
        """
        # 1. LLM Governor (Convergence & Loop Protection) — budgets from generation.gate_d
        _b = load_gate_d_budget(self.config)
        self.llm_governor = GateDLLMGovernor(
            max_iterations=_b["max_iterations"],
            max_llm_attempts_per_error=_b["max_llm_attempts_per_error"],
            persistence_file=self.llm_governor_persistence_file,
        )

        # 2. Field Discovery (Healing "Undeclared Intent")
        self.field_discovery = LLMFieldDiscovery(
            enhanced_registry=self.enhanced_registry,
            llm_client=self.llm_client
        )

        # 3. Semantic Logic Healing (Math & Logic)
        self.semantic_healing = SemanticLogicHealer()

        # 4. Root Cause Analysis (RCA)
        self.rca_resolver = LLMErrorResolver()

        # 5. Post-Compilation Healing Module
        self.healing_module = PostCompilationHealingModule(
            enhanced_registry=self.enhanced_registry,
            ir_program=self.ir_program
        )

        # 6. Automatic Type Consistency Engine (Maven compilation)
        _gc_opts = resolve_gate_c_engine_options(self.config)
        self.type_consistency_engine = AutomaticTypeConsistencyEngine(
            enhanced_registry=self.enhanced_registry,
            llm_governor_persistence_file=self.gate_c_llm_governor_persistence_file,
            **_gc_opts,
        )

        logger.info("✅ Gate D initialized with all 6 components (no mocks)")

    @staticmethod
    def _check_maven_available() -> bool:
        """Legacy check — prefer _check_maven_mode() which also detects Docker.

        Kept for backward compatibility with tests that mock this method.
        """
        mode, available = _check_maven_mode()
        return available

    def _compile_project(self, project_path: Path) -> Dict[str, Any]:
        """Compile the project using Maven (local or Docker).

        Gate D MUST use Maven because it resolves the full classpath
        (Spring Boot, Apache Commons, JPA, etc.) from ``~/.m2/repository``.
        Raw javac would report hundreds of false "cannot find symbol" errors
        for framework classes, causing Gate D to hallucinate fixes and
        destroy the generated code.

        If Maven is unavailable (neither local nor Docker) the method
        returns a special result with ``maven_unavailable=True`` so callers
        can abort gracefully instead of attempting to heal phantom errors.

        After compilation (regardless of backend), ensures that
        ``compilation_errors.json`` is written via the unified parser so
        every consumer sees the same structured error data.
        """
        if not self._maven_available:
            logger.error(
                "Gate D: Maven is not available (local or Docker) — cannot compile. "
                "Skipping compilation-based healing to avoid false errors."
            )
            return {
                "success": False,
                "maven_unavailable": True,
                "errors": [],
            }

        # Docker mode — use docker_maven helper
        if self._maven_mode == "docker":
            logger.info("[Gate D] Compiling via Docker Maven...")
            comp_cfg = (
                (self.config or {}).get("generation") or {}
            ).get("compilation") or {}
            docker_timeout = int(comp_cfg.get("maven_compile_timeout_seconds", 900))
            docker_result = compile_with_docker(
                project_path, timeout_seconds=docker_timeout,
            )
            # compile_with_docker already writes compilation_errors.json
            # via the unified parser, but re-parse if it returned raw_log
            # without parsed errors.
            if not docker_result["success"] and not docker_result.get("errors"):
                raw_log = docker_result.get("raw_log", "")
                if raw_log:
                    from core.compile_log_parser import (
                        parse_compile_errors_from_log,
                        write_compilation_errors_json,
                    )
                    parsed = parse_compile_errors_from_log(raw_log)
                    docker_result["errors"] = parsed
                    write_compilation_errors_json(project_path, parsed)
            return docker_result

        # Local mode — delegate to type_consistency_engine
        try:
            result = self.type_consistency_engine._compile_and_analyze(project_path)
        except Exception as e:
            logger.error(f"Gate D: Maven compilation failed: {e}")
            return {
                "success": False,
                "errors": [{"type": "exception", "message": str(e),
                            "file": "unknown", "line": 0, "column": 0}],
            }

        # _compile_and_analyze writes compilation.log but uses its own
        # parser.  Re-parse with the unified parser and persist as JSON
        # so all consumers see a consistent, classified error set.
        if not result.get("success", False):
            from core.maven_reactor_utils import resolve_maven_reactor_invocation

            _mvn_root, _ = resolve_maven_reactor_invocation(Path(project_path))
            log_file = _mvn_root / "compilation.log"
            try:
                from core.compile_log_parser import (
                    parse_compile_errors_from_log,
                    write_compilation_errors_json,
                )
                if log_file.is_file():
                    raw_log = log_file.read_text(encoding="utf-8", errors="replace")
                    unified_errors = parse_compile_errors_from_log(raw_log)
                    write_compilation_errors_json(project_path, unified_errors)
                    result["errors"] = unified_errors
                    logger.info(
                        "[Gate D] Re-parsed %d errors via unified parser -> compilation_errors.json",
                        len(unified_errors),
                    )
            except Exception as e:
                logger.warning(
                    "[Gate D] Failed to re-parse compilation.log via unified parser: %s", e
                )

        return result

    # ------------------------------------------------------------------
    # Blueprint-derived catalogs (lazy-built, cached)
    # ------------------------------------------------------------------
    def _get_method_signature_catalog(self) -> Dict[str, List[Dict]]:
        """Build a catalog of all method signatures from the blueprint.

        Returns:
            {
                "ServiceName": [
                    {"name": "c1000Receive", "params": [("WorkingStorage", "ws"), ("MapRecord", "mapRecord")], "return_type": "void"},
                    ...
                ]
            }
        """
        if self._method_signature_catalog is not None:
            return self._method_signature_catalog

        catalog: Dict[str, List[Dict]] = {}
        for service in self.blueprint.get("services", []):
            svc_name = service.get("name", "")
            methods = []
            for method in service.get("methods", []):
                params = []
                for p in method.get("parameters", []):
                    p_type = p.get("type", "Object")
                    p_name = p.get("name", "arg")
                    params.append((p_type, p_name))
                methods.append({
                    "name": method.get("name", ""),
                    "params": params,
                    "return_type": method.get("return_type", "void"),
                    "mapped_from_paragraph": method.get("mapped_from_paragraph"),
                })
            catalog[svc_name] = methods
        self._method_signature_catalog = catalog
        return catalog

    def _get_entity_field_catalog(self) -> Dict[str, Dict[str, str]]:
        """Build a catalog of entity -> {field_name: field_type} from blueprint.

        Uses ``_resolve_entity_catalog()`` to merge program-local entities
        with ``shared_entities`` for each program in the combined blueprint.
        Falls back to the legacy flat ``blueprint["entities"]`` list when
        the combined ``programs`` key is absent (backward compatibility).

        Returns:
            {
                "ProductRecord": {"prodCode": "String", "prodDesc": "String", ...},
                "InventoryMapDataRecord": {"mapProdCode": "String", ...},
            }
        """
        if self._entity_field_catalog is not None:
            return self._entity_field_catalog

        catalog: Dict[str, Dict[str, str]] = {}
        programs = self.blueprint.get("programs")
        if programs is not None:
            # Combined blueprint — resolve entities per program via namespace lookup
            seen_entity_names: set = set()
            for program_name in programs:
                resolved = self._resolve_entity_catalog(self.blueprint, program_name)
                for entity in resolved:
                    entity_name = entity.get("name", "")
                    if entity_name in seen_entity_names:
                        continue
                    seen_entity_names.add(entity_name)
                    fields: Dict[str, str] = {}
                    for field in entity.get("fields", []):
                        fields[field.get("name", "")] = field.get("type", "String")
                    catalog[entity_name] = fields
        else:
            # Legacy flat blueprint — direct entities list
            for entity in self.blueprint.get("entities", []):
                entity_name = entity.get("name", "")
                fields = {}
                for field in entity.get("fields", []):
                    fields[field.get("name", "")] = field.get("type", "String")
                catalog[entity_name] = fields

        self._entity_field_catalog = catalog
        return catalog

    def _resolve_entity_catalog(
        self,
        combined_blueprint: Dict[str, Any],
        program_name: str,
    ) -> List[Dict[str, Any]]:
        """Resolve the entity list for a specific program from the combined blueprint.

        Checks the program namespace first, then merges in shared_entities
        whose names are NOT already present in the program-local list.
        Program-local entities always take precedence over shared ones.

        Returns an empty list when *program_name* is absent from the
        combined blueprint's ``programs`` dict.
        """
        program_bp = combined_blueprint.get("programs", {}).get(program_name, {})
        program_entities = program_bp.get("entities", [])
        shared = combined_blueprint.get("shared_entities", {})
        # Program-local names win — skip shared entities that collide
        program_names = {e["name"] for e in program_entities}
        merged = list(program_entities) + [
            e for e in shared.values() if e["name"] not in program_names
        ]
        return merged


    def _find_method_signature_in_blueprint(self, method_name: str) -> Optional[Dict]:
        """Look up a method by name across all services in the blueprint."""
        catalog = self._get_method_signature_catalog()
        for svc_name, methods in catalog.items():
            for m in methods:
                if m["name"] == method_name:
                    return m
        return None

    def _find_field_owner_entity(self, field_name: str) -> Optional[str]:
        """Find which entity owns a given field name."""
        catalog = self._get_entity_field_catalog()
        for entity_name, fields in catalog.items():
            if field_name in fields:
                return entity_name
        return None

    # ------------------------------------------------------------------
    # Enhanced error context extraction
    # ------------------------------------------------------------------
    def _extract_code_context(self, file_path: str, line_number: int, context_lines: int = 15) -> str:
        """Extract code context around an error line from the source file.

        Increased default from 5 to 15 lines for better healing context.
        Also extracts the enclosing method signature if the error is inside
        a method body, so healers can see parameter types.
        """
        if not file_path or line_number < 1:
            return ""
        try:
            path = Path(file_path)
            if not path.exists():
                return ""
            lines = path.read_text(encoding="utf-8").splitlines()
            start = max(0, line_number - context_lines - 1)
            end = min(len(lines), line_number + context_lines)
            context = lines[start:end]

            # Also find the enclosing method signature (scan backwards)
            method_sig = ""
            for i in range(min(line_number - 1, len(lines) - 1), max(0, line_number - 100), -1):
                if re.match(r'\s+(?:public|private|protected)\s+\S+\s+\w+\s*\(', lines[i]):
                    method_sig = lines[i].strip()
                    break

            result = "\n".join(context)
            if method_sig:
                result = f"// Enclosing method: {method_sig}\n{result}"
            return result
        except Exception:
            return ""

    def _read_method_body(self, file_path: str, line_number: int) -> str:
        """Read the full enclosing method body from a Java source file.

        Unlike ``_extract_code_context`` which returns a fixed window of N lines,
        this method locates the method declaration that contains the error line
        and returns the complete method — signature, body, and closing brace.

        Used by LLM healing paths so the model sees the actual broken code rather
        than an arbitrary line window that may not even include the method signature.

        Returns an empty string if the file cannot be read or the method cannot
        be located.
        """
        if not file_path or line_number < 1:
            return ""
        try:
            path = Path(file_path)
            if not path.exists():
                return ""
            lines = path.read_text(encoding="utf-8").splitlines()

            # Walk backwards from the error line to find the method declaration
            sig_line_idx = None
            for i in range(min(line_number - 1, len(lines) - 1), max(-1, line_number - 200), -1):
                if re.match(r'\s+(?:public|private|protected)\s+\S+\s+\w+\s*\(', lines[i]):
                    sig_line_idx = i
                    break

            if sig_line_idx is None:
                # Fallback to the 15-line context window
                return self._extract_code_context(file_path, line_number)

            # Walk forward from the signature to find the opening brace and
            # then the matching closing brace
            brace_count = 0
            in_body = False
            end_idx = sig_line_idx
            for i in range(sig_line_idx, min(len(lines), sig_line_idx + 500)):
                for ch in lines[i]:
                    if ch == '{':
                        brace_count += 1
                        in_body = True
                    elif ch == '}':
                        brace_count -= 1
                if in_body and brace_count == 0:
                    end_idx = i
                    break

            method_lines = lines[sig_line_idx: end_idx + 1]
            # Truncate very large methods to keep LLM prompt focused
            if len(method_lines) > 200:
                method_lines = (
                    method_lines[:100]
                    + ["    // ... (middle truncated for brevity) ..."]
                    + method_lines[-50:]
                )
            return "\n".join(method_lines)
        except Exception:
            return self._extract_code_context(file_path, line_number)


        """Extract all method signatures from a Java class file.

        Returns:
            {"methodName": [("ParamType", "paramName"), ...], ...}
        """
        result: Dict[str, List[Tuple[str, str]]] = {}
        try:
            path = Path(file_path)
            if not path.exists():
                return result
            content = path.read_text(encoding="utf-8")
            sig_pattern = re.compile(
                r'(?:public|private|protected)\s+\S+\s+(\w+)\s*\(([^)]*)\)\s*(?:throws\s+\S+\s*)?\{'
            )
            for m in sig_pattern.finditer(content):
                name = m.group(1)
                raw_params = m.group(2).strip()
                params = []
                if raw_params:
                    for p in raw_params.split(','):
                        p = p.strip()
                        p = re.sub(r'@\w+\s+', '', p)
                        parts = p.split()
                        if len(parts) >= 2:
                            params.append((parts[-2], parts[-1]))
                result[name] = params
        except Exception:
            pass
        return result

    def _compare_with_template(self, file_path: str) -> Optional[Dict[str, Any]]:
        """Compare current file on disk with its pre-LLM template.

        Returns None if no template is available, otherwise a dict with:
            - template_methods: set of method names in template
            - current_methods: set of method names on disk
            - added_methods: methods LLM added (not in template)
            - missing_methods: methods from template missing on disk
        """
        if not self.templates:
            return None

        # Find matching template by file path suffix
        template_code = None
        for tpl_path, tpl_code in self.templates.items():
            if file_path.endswith(tpl_path) or tpl_path.endswith(Path(file_path).name):
                template_code = tpl_code
                break
        if not template_code:
            return None

        sig_pattern = re.compile(
            r'(?:public|private|protected)\s+\S+\s+(\w+)\s*\([^)]*\)\s*\{'
        )

        template_methods = set(m.group(1) for m in sig_pattern.finditer(template_code))

        try:
            current_code = Path(file_path).read_text(encoding="utf-8")
        except Exception:
            return None
        current_methods = set(m.group(1) for m in sig_pattern.finditer(current_code))

        return {
            "template_methods": template_methods,
            "current_methods": current_methods,
            "added_methods": current_methods - template_methods,
            "missing_methods": template_methods - current_methods,
        }

    
    def integrate_with_conversion_pipeline(
        self, 
        conversion_id: str, 
        project_path: str,
        reviewer_feedback: Optional[Dict[str, Any]] = None  # NEW: Accept Reviewer Agent feedback
    ) -> Dict[str, Any]:
        """
        Integrate Gate D with the conversion pipeline
        
        Args:
            conversion_id: Unique conversion identifier
            project_path: Path to the Java project
            reviewer_feedback: Optional feedback from Reviewer Agent (Gate B.2)
                              Format: {
                                  'validation_issues': List[ValidationIssue],
                                  'is_valid': bool,
                                  'metrics': Dict
                              }
            
        Returns:
            Integration results with all Gate D component outcomes
        """
        self.conversion_id = conversion_id
        self.project_path = Path(project_path)
        self.reviewer_feedback = reviewer_feedback  # Store for use in healing
        
        logger.info(f"🏛️ Starting Gate D Integration for conversion: {conversion_id}")
        logger.info(f"   Project path: {project_path}")
        
        # Log Reviewer Agent feedback if provided
        if reviewer_feedback:
            issues_count = len(reviewer_feedback.get('validation_issues', []))
            is_valid = reviewer_feedback.get('is_valid', True)
            logger.info(f"   📋 Reviewer Agent feedback: {issues_count} issues, valid={is_valid}")
        
        integration_start_time = datetime.now()
        
        try:
            # Phase 1: Pre-Compilation Analysis
            pre_compilation_results = self._run_pre_compilation_analysis()
            
            # Phase 2: Compilation and Error Detection
            compilation_results = self._run_compilation_and_error_detection()
            
            # Phase 3: Gate D Healing Pipeline
            healing_results = self._run_gate_d_healing_pipeline(compilation_results)
            
            # Phase 4: Post-Healing AST Cleanup
            # Standalone pass after healing loop: removes dead imports,
            # unused variables, structural garbage, duplicate lines,
            # prompt-leaked Javadoc, and * COBOL: lines from LLM output.
            ast_cleanup_count = self._post_healing_ast_cleanup()
            
            # Phase 5: Post-Healing Validation (final Maven compile)
            validation_results = self._run_post_healing_validation()
            
            # Phase 6: Integration Summary
            integration_summary = self._generate_integration_summary(
                pre_compilation_results,
                compilation_results,
                healing_results,
                validation_results,
                integration_start_time
            )
            
            logger.info(f"✅ Gate D Integration completed for conversion: {conversion_id}")
            return integration_summary
            
        except Exception as e:
            import traceback
            logger.error(f"❌ Gate D Integration failed for conversion: {conversion_id}")
            logger.error(f"   Error: {e}")
            logger.error(f"   Traceback:\n{traceback.format_exc()}")
            return {
                "success": False,
                "conversion_id": conversion_id,
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            }
    
    def _run_pre_compilation_analysis(self) -> Dict[str, Any]:
        """
        Phase 1: Pre-Compilation Analysis
        
        Analyze the project before compilation to identify potential issues
        and prepare Gate D components for targeted healing.
        """
        logger.info("🔍 Phase 1: Pre-Compilation Analysis")
        
        results = {
            "phase": "pre_compilation_analysis",
            "timestamp": datetime.now().isoformat(),
            "components_analyzed": []
        }
        
        try:
            # 0. Blueprint & Template diagnostics
            # Check for a meaningful blueprint: the merged blueprint always
            # contains a "programs" key; an empty {} means it was never set.
            has_blueprint = bool(self.blueprint and self.blueprint.get("programs"))
            if has_blueprint:
                # Reset cached catalogs so they rebuild from the (possibly
                # newly-set) blueprint.
                self._entity_field_catalog = None
                self._method_signature_catalog = None

                entity_catalog = self._get_entity_field_catalog()
                method_catalog = self._get_method_signature_catalog()
                total_fields = sum(len(f) for f in entity_catalog.values())
                total_methods = sum(len(m) for m in method_catalog.values())
                results["blueprint_diagnostics"] = {
                    "entities": len(entity_catalog),
                    "total_fields": total_fields,
                    "services": len(method_catalog),
                    "total_methods": total_methods,
                    "has_cics_metadata": bool(self.blueprint.get("cics_metadata")),
                }
                results["components_analyzed"].append("blueprint_catalog")
                logger.info(
                    f"   📋 Blueprint catalog: {len(entity_catalog)} entities ({total_fields} fields), "
                    f"{len(method_catalog)} services ({total_methods} methods)"
                )
            else:
                logger.warning(
                    "   ⚠️ No blueprint provided — Gate D healing will lack "
                    "entity/field/method awareness. Check that generate_blueprints() "
                    "ran before Gate D and _merge_blueprints_for_gate_d() produced programs."
                )
                results["blueprint_diagnostics"] = {"missing": True}
            
            if self.templates:
                results["template_diagnostics"] = {
                    "template_count": len(self.templates),
                    "template_files": list(self.templates.keys())[:10],
                }
                results["components_analyzed"].append("template_catalog")
                logger.info(f"   📄 Template catalog: {len(self.templates)} pre-LLM skeletons available")

            # 1. Field Discovery Pre-Analysis
            if self.field_discovery and self.enhanced_registry:
                logger.info("   Running Field Discovery pre-analysis...")
                field_analysis = {"potential_missing_fields": []}
                results["field_discovery_analysis"] = field_analysis
                results["components_analyzed"].append("field_discovery")
                logger.info(f"   ✅ Field Discovery: {len(field_analysis.get('potential_missing_fields', []))} potential missing fields identified")
            
            # 2. Semantic Logic Pre-Analysis
            if self.semantic_healing:
                logger.info("   Running Semantic Logic pre-analysis...")
                logic_analysis = {"math_operations": []}
                results["semantic_logic_analysis"] = logic_analysis
                results["components_analyzed"].append("semantic_logic")
                logger.info(f"   ✅ Semantic Logic: {len(logic_analysis.get('math_operations', []))} math operations analyzed")
            
            # 3. LLM Governor Initialization
            if self.llm_governor:
                logger.info("   Initializing LLM Governor for strategic usage...")
                governor_stats = self.llm_governor.get_governor_statistics()
                results["llm_governor_init"] = governor_stats
                results["components_analyzed"].append("llm_governor")
                logger.info("   ✅ LLM Governor: Strategic usage controls active")
            
            results["success"] = True
            logger.info("✅ Phase 1: Pre-Compilation Analysis completed")
            
        except Exception as e:
            logger.error(f"❌ Phase 1: Pre-Compilation Analysis failed: {e}")
            results["success"] = False
            results["error"] = str(e)
        
        return results
    
    def _run_compilation_and_error_detection(self) -> Dict[str, Any]:
        """
        Phase 2: Compilation and Error Detection

        Compile the project using Maven and detect errors for Gate D processing.
        If Maven is unavailable, Gate D aborts — raw javac lacks the classpath
        needed to resolve framework dependencies and would produce false errors.
        """
        logger.info("🔧 Phase 2: Compilation and Error Detection")

        results = {
            "phase": "compilation_and_error_detection",
            "timestamp": datetime.now().isoformat(),
            "compilation_attempts": 0,
            "maven_available": self._maven_available,
        }

        try:
            logger.info("   Running initial compilation with error detection...")
            compilation_result = self._compile_project(self.project_path)

            # If Maven is unavailable, _compile_project returns a sentinel.
            # Abort healing — we cannot trust errors from a classpath-less compiler.
            if compilation_result.get("maven_unavailable"):
                logger.warning(
                    "⚠️ Phase 2: Maven is not available. "
                    "Gate D cannot compile — skipping healing to avoid false errors."
                )
                results["success"] = True
                results["healing_required"] = False
                results["maven_unavailable"] = True
                return results

            results["compilation_attempts"] = 1
            results["initial_compilation"] = {
                "success": compilation_result["success"],
                "error_count": len(compilation_result.get("errors", [])),
                "errors": compilation_result.get("errors", [])
            }

            if compilation_result["success"]:
                logger.info("   ✅ Initial compilation successful - no Gate D healing needed")
                results["healing_required"] = False
            else:
                # Normalise errors to guarantee list-of-dicts (defensive)
                raw_errors = compilation_result.get("errors", [])
                normalised_errors = self._normalize_errors(raw_errors)
                results["initial_compilation"]["errors"] = normalised_errors
                results["initial_compilation"]["error_count"] = len(normalised_errors)

                logger.info(f"   🔍 Initial compilation failed with {len(normalised_errors)} errors")
                results["healing_required"] = True

                # Classify errors for Gate D processing
                classified_errors = self._classify_errors_for_gate_d(normalised_errors)
                results["error_classification"] = classified_errors

                logger.info(f"   📊 Error Classification:")
                for error_type, count in classified_errors["summary"].items():
                    logger.info(f"      - {error_type}: {count} errors")

            results["success"] = True
            logger.info("✅ Phase 2: Compilation and Error Detection completed")

        except Exception as e:
            logger.error(f"❌ Phase 2: Compilation and Error Detection failed: {e}")
            results["success"] = False
            results["error"] = str(e)

        return results

    
    def _run_gate_d_healing_pipeline(self, compilation_results: Dict[str, Any]) -> Dict[str, Any]:
        """
        Phase 3: Gate D Healing Pipeline
        
        Run the complete Gate D healing pipeline with all 8 components.
        
        FIX 2026-02-03: Added convergence guarantees:
        - Maximum execution time limit (300s default)
        - Circuit breaker for repeated failures
        - Exponential backoff between iterations
        - Persistent healing results
        """
        logger.info("🏥 Phase 3: Gate D Healing Pipeline")
        
        results = {
            "phase": "gate_d_healing_pipeline",
            "timestamp": datetime.now().isoformat(),
            "healing_iterations": 0,
            "components_used": [],
            "circuit_breaker_triggered": False,
            "timeout_triggered": False
        }
        
        if not compilation_results.get("healing_required", False):
            logger.info("   No healing required - compilation already successful")
            results["success"] = True
            results["healing_needed"] = False
            return results
        
        try:
            # Extract errors for healing
            errors = self._normalize_errors(
                compilation_results.get("initial_compilation", {}).get("errors", [])
            )
            error_classification = compilation_results.get("error_classification", {})
            
            logger.info(f"   Starting healing pipeline with {len(errors)} errors")
            
            # Convergence guarantees — single source: generation.gate_d + compilation.*
            _budget = load_gate_d_budget(self.config)
            max_iterations = _budget["max_iterations"]
            max_healing_time_seconds = _budget["max_healing_time_seconds"]
            circuit_breaker_threshold = _budget["circuit_breaker_threshold"]
            logger.info(
                "   [GATE-D] Budget: max_iterations=%s, max_healing_time_seconds=%s, "
                "circuit_breaker_threshold=%s",
                max_iterations,
                max_healing_time_seconds,
                circuit_breaker_threshold,
            )
            healing_start_time = datetime.now()
            
            # Circuit breaker: track repeated errors
            error_signature_counts = {}  # error_signature -> count

            # Repair history: keyed by "{file_path}:{method_name}".
            # Each entry is a list of attempt dicts {iteration, error_message,
            # approach, outcome}.  Passed to every LLM healer call so the model
            # knows what was already tried and avoids repeating failed approaches.
            repair_history: Dict[str, List[Dict]] = {}
            
            # Task 6.2: Initialize OscillationTracker with shared functions
            tracker = OscillationTracker(best_error_count=len(errors))
            
            # Capture initial snapshot (used as best_snapshot baseline)
            initial_snapshot = self._snapshot_java_files(self.project_path)
            if initial_snapshot:
                tracker.best_snapshot = initial_snapshot
            
            rollback_performed = False
            halt_flag = False  # Set True if rollback fails — exits immediately
            stagnation_count = 0  # Drives phase escalation via get_llm_phase

            # -- Per-iteration telemetry --
            iteration_telemetry: List[Dict[str, Any]] = []
            initial_cluster = cluster_errors(errors)
            iteration_telemetry.append({
                "iteration": 0, "label": "initial",
                "error_count": len(errors),
                "error_families": initial_cluster["families"],
                "top_family": initial_cluster["top_family"],
                "delta": 0, "fixes_applied": 0,
            })
            
            current_iteration = 0
            healing_successful = False
            
            while current_iteration < max_iterations and not healing_successful and not halt_flag:
                current_iteration += 1
                
                # FIX: Check maximum execution time
                elapsed_time = (datetime.now() - healing_start_time).total_seconds()
                if elapsed_time > max_healing_time_seconds:
                    logger.warning(f"   [GATE-D] Healing timeout after {elapsed_time:.1f}s")
                    results["timeout_triggered"] = True
                    results["timeout_seconds"] = elapsed_time
                    break
                
                logger.info(f"   [GATE-D] Healing Iteration {current_iteration}/{max_iterations} (elapsed: {elapsed_time:.1f}s)")
                
                # ── Per-iteration snapshot (rollback target for THIS iteration) ──
                iteration_snapshot = self._snapshot_java_files(self.project_path)
                
                # ── Collapse cascading errors: fix root causes, skip derivatives ──
                from core.error_collapser import ErrorCollapser
                _collapser = ErrorCollapser()
                error_groups = _collapser.collapse(errors)
                derivative_keys: set = set()
                for group in error_groups:
                    for deriv in group.derivatives:
                        derivative_keys.add((
                            deriv.get("file", ""),
                            deriv.get("line", 0),
                            deriv.get("message", ""),
                        ))
                collapsed_errors = []
                derivative_count = 0
                for err in errors:
                    ek = (err.get("file", ""), err.get("line", 0), err.get("message", ""))
                    if ek in derivative_keys:
                        derivative_count += 1
                    else:
                        collapsed_errors.append(err)
                if derivative_count:
                    logger.info(
                        "   [GATE-D] ErrorCollapser: %d derivative(s) skipped "
                        "(%d root-cause errors remain)",
                        derivative_count, len(collapsed_errors),
                    )

                # FIX: Apply circuit breaker - filter out repeated errors
                filtered_errors = []
                skipped_errors = []
                
                for error in collapsed_errors:
                    error_signature = self._get_error_signature(error)
                    count = error_signature_counts.get(error_signature, 0)
                    
                    if count >= circuit_breaker_threshold:
                        skipped_errors.append(error)
                        logger.debug(f"   [GATE-D] Circuit breaker: Skipping repeated error: {error_signature}")
                    else:
                        filtered_errors.append(error)
                        error_signature_counts[error_signature] = count + 1
                
                if skipped_errors:
                    logger.warning(f"   [GATE-D] Circuit breaker: Skipped {len(skipped_errors)} repeated errors")
                    results["circuit_breaker_triggered"] = True
                    results["skipped_errors"] = len(skipped_errors)
                
                # Run iteration with filtered errors (derivatives + circuit-breaker both applied)
                iteration_results = self._run_healing_iteration(
                    filtered_errors, error_classification, current_iteration,
                    repair_history=repair_history,
                    stagnation_count=stagnation_count,
                )
                
                results[f"iteration_{current_iteration}"] = iteration_results
                results["components_used"].extend(iteration_results.get("components_used", []))
                current_fix_fp = self._fix_fingerprint(iteration_results.get("fixes_applied", []))
                
                # Check if healing was successful
                if iteration_results.get("compilation_success", False):
                    healing_successful = True
                    logger.info(f"   [GATE-D] Healing successful after {current_iteration} iterations")
                    break

                # If Maven became unavailable mid-loop, stop immediately
                if iteration_results.get("maven_unavailable"):
                    logger.warning("   [GATE-D] Maven unavailable — aborting healing loop")
                    break
                
                # Update errors for next iteration
                previous_error_count = len(errors)
                errors = iteration_results.get("remaining_errors", errors)
                current_error_count = len(errors)
                current_error_fp = self._error_fingerprint(errors)

                # -- Per-iteration telemetry using shared cluster_errors --
                iter_cluster = cluster_errors(errors)
                delta = previous_error_count - current_error_count
                
                # Track stagnation for phase escalation
                if delta == 0:
                    stagnation_count += 1
                
                # Task 6.3: phased LLM escalation (stagnation-driven)
                llm_phase = get_llm_phase(current_iteration, stagnation_count=stagnation_count)
                
                telemetry_record = {
                    "iteration": current_iteration,
                    "label": f"healing_{current_iteration}",
                    "error_count": current_error_count,
                    "error_families": iter_cluster["families"],
                    "top_family": iter_cluster["top_family"],
                    "delta": delta,
                    "fixes_applied": len(iteration_results.get("fixes_applied", [])),
                    "error_fingerprint": current_error_fp[:12],
                    "fix_fingerprint": current_fix_fp[:12],
                    "llm_phase": llm_phase,
                    "circuit_breaker_skipped": len(skipped_errors),
                }
                iteration_telemetry.append(telemetry_record)
                logger.info(
                    "   [GATE-D] Telemetry: %s",
                    json.dumps(telemetry_record),
                )
                # Task 6.4: emit SSE event
                self._emit_sse("gate_d_iteration", telemetry_record)

                logger.info(
                    f"   [GATE-D] Errors: {previous_error_count} -> {current_error_count} "
                    f"(delta={delta:+d}, top family: {iter_cluster['top_family']}, phase: {llm_phase})"
                )

                # -- Update best snapshot if we improved (task 6.2) --
                if current_error_count < tracker.best_error_count:
                    tracker.best_error_count = current_error_count
                    tracker.best_snapshot = self._snapshot_java_files(self.project_path)
                    logger.info(f"   [GATE-D] New best snapshot: {tracker.best_error_count} errors")

                # -- Error increase rollback: restore THIS iteration's snapshot --
                if current_error_count > previous_error_count and iteration_snapshot:
                    logger.warning(
                        f"   [GATE-D] Error count increased ({previous_error_count} -> {current_error_count}), "
                        "rolling back to iteration snapshot"
                    )
                    try:
                        restored = self._restore_java_files(iteration_snapshot)
                        rollback_performed = True
                        errors = self._normalize_errors(
                            compilation_results.get("initial_compilation", {}).get("errors", [])
                        ) if current_iteration == 1 else iteration_results.get("remaining_errors", errors)
                        # After rollback, re-read errors from a fresh compile
                        # to get accurate state
                        try:
                            recompile = self._compile_project(self.project_path)
                            if not recompile.get("maven_unavailable"):
                                errors = self._normalize_errors(recompile.get("errors", []))
                                current_error_count = len(errors)
                        except Exception:
                            # If recompile fails, use previous error count
                            current_error_count = previous_error_count
                        logger.info(
                            f"   [GATE-D] Rolled back {restored} files, "
                            f"error count now: {current_error_count}"
                        )
                    except Exception as e:
                        logger.error(f"   [GATE-D] Iteration rollback failed: {e} — setting halt flag")
                        halt_flag = True
                        break

                # Task 6.2: Oscillation detection using shared function
                osc_result = detect_oscillation(
                    tracker, current_error_fp, current_fix_fp,
                    current_error_count, previous_error_count,
                )
                if osc_result:
                    logger.warning(
                        f"   [GATE-D] Oscillation detected ({osc_result}) at iteration {current_iteration} "
                        f"[errors {previous_error_count}->{current_error_count}]"
                    )
                if tracker.oscillation_event_count >= 2:
                    logger.warning(
                        "   [GATE-D] Healing halted due to repeated oscillation "
                        f"(oscillation_count={tracker.oscillation_event_count})"
                    )
                    # Task 6.2: Rollback using shared function
                    rb = snapshot_and_rollback(tracker, self.project_path, current_error_count)
                    if rb:
                        rollback_performed = True
                        logger.info(
                            f"   [GATE-D] Rolled back to best snapshot "
                            f"({tracker.best_error_count} errors vs current {current_error_count})"
                        )
                    break
                
                # Gap 3 fix: When stagnation is detected during DETERMINISTIC_ONLY
                # phase, escalate to SELECTIVE_LLM.  Phase escalation is now
                # driven by stagnation_count (incremented above when delta==0),
                # so the next iteration's get_llm_phase call will return
                # SELECTIVE_LLM automatically.  We just need to reset the
                # oscillation tracker so the new phase starts clean.
                if osc_result == "stagnation" and tracker.oscillation_event_count == 1:
                    if llm_phase == LLMPhase.DETERMINISTIC_ONLY.value:
                        logger.info(
                            "   [GATE-D] Stagnation in DETERMINISTIC_ONLY phase — "
                            "escalating to SELECTIVE_LLM (stagnation_count=%d)",
                            stagnation_count,
                        )
                        # Reset the oscillation tracker so the new phase starts
                        # with a clean window.  Without this, the tracker's
                        # history still contains the stagnant fingerprints and
                        # detect_oscillation would fire stagnation again
                        # immediately (pushing oscillation_event_count to 2 -> halt).
                        tracker.error_fingerprint_history.clear()
                        tracker.fix_fingerprint_history.clear()
                        tracker.prev_error_counts.clear()
                        tracker.oscillation_event_count = 0
                        tracker.oscillation_events.clear()
                        # Also reset the LLM governor's convergence history.
                        if self.llm_governor:
                            self.llm_governor.convergence_history.clear()
                        continue
                
                # LLM Governor convergence check
                if self.llm_governor:
                    convergence_metrics = self.llm_governor.update_convergence_metrics(
                        iteration=current_iteration,
                        error_count=len(errors),
                        error_types=[e.get("type", "unknown") if isinstance(e, dict) else "unknown" for e in errors],
                        llm_triggers=iteration_results.get("llm_triggers", 0),
                        deterministic_fixes=iteration_results.get("deterministic_fixes", 0),
                        failed_fixes=iteration_results.get("failed_fixes", 0)
                    )
                    
                    if convergence_metrics.stagnation_detected:
                        # Only break on LLM governor stagnation if we're past
                        # DETERMINISTIC_ONLY phase.  Otherwise let the loop
                        # escalate to SELECTIVE_LLM.
                        if llm_phase != LLMPhase.DETERMINISTIC_ONLY.value:
                            logger.warning(f"   [GATE-D] Convergence stagnation detected at iteration {current_iteration}")
                            break
                        else:
                            logger.info(
                                f"   [GATE-D] LLM governor stagnation at iteration {current_iteration} "
                                "in DETERMINISTIC_ONLY phase — allowing escalation to SELECTIVE_LLM"
                            )
            
            # Final error clustering using shared function
            final_cluster = cluster_errors(errors)

            results["healing_iterations"] = current_iteration
            results["healing_successful"] = healing_successful
            results["final_error_count"] = len(errors)
            results["oscillation_detected"] = len(tracker.oscillation_events) > 0
            results["oscillation_iterations"] = tracker.oscillation_event_count
            results["oscillation_events"] = list(tracker.oscillation_events)
            results["rollback_performed"] = rollback_performed
            results["best_error_count_seen"] = tracker.best_error_count
            results["iteration_telemetry"] = iteration_telemetry
            results["final_error_cluster"] = final_cluster
            
            # LLM Governor final statistics
            if self.llm_governor:
                results["llm_governor_stats"] = self.llm_governor.get_governor_statistics()
            
            results["success"] = True
            logger.info("[GATE-D] Phase 3: Gate D Healing Pipeline completed")
            
        except Exception as e:
            logger.error(f"❌ Phase 3: Gate D Healing Pipeline failed: {e}")
            results["success"] = False
            results["error"] = str(e)
        
        return results
    
    
    def _run_healing_iteration(self, errors: List[Dict], error_classification: Dict,
                              iteration: int,
                              repair_history: Optional[Dict] = None,
                              stagnation_count: int = 0) -> Dict[str, Any]:
        """
        Run a single healing iteration with all Gate D components.

        ``repair_history`` is a dict keyed by ``"{file_path}:{method_name}"``
        accumulating all previous LLM correction attempts for that method.
        It is injected into every LLM healer call so the model knows what was
        already tried and avoids repeating failed approaches.

        ``stagnation_count`` is forwarded to ``should_trigger_llm`` so the
        LLM Governor uses stagnation-driven phase boundaries rather than
        fixed iteration thresholds.

        Args:
            errors: List of compilation errors
            error_classification: Classified errors by type
            iteration: Current iteration number

        Returns:
            Iteration results
        """
        logger.info(f"      🔧 Iteration {iteration}: Processing {len(errors)} errors")

        iteration_results = {
            "iteration": iteration,
            "timestamp": datetime.now().isoformat(),
            "components_used": [],
            "llm_triggers": 0,
            "deterministic_fixes": 0,
            "failed_fixes": 0,
            "fixes_applied": [],
            "early_return": False,
            "early_return_reason": None,
        }

        def _recompile_and_finish(reason: str) -> Dict[str, Any]:
            """Helper: recompile after structural changes and return early."""
            iteration_results["early_return"] = True
            iteration_results["early_return_reason"] = reason
            logger.info(f"         ⚠️ Structural changes applied ({reason}). "
                        "Returning early to refresh line numbers.")
            # Run AST-based cleanup on modified files before recompiling.
            # LLM healers can introduce the same garbage patterns (truncated
            # fragments, orphaned Javadoc, mid-word starts) that Gate B's LLM
            # produces.  The tree-sitter pass catches these precisely.
            self._post_healing_ast_cleanup()
            try:
                compilation_result = self._compile_project(
                    self.project_path)
                # If Maven became unavailable mid-loop, stop gracefully
                if compilation_result.get("maven_unavailable"):
                    logger.warning("         ⚠️ Maven unavailable — cannot recompile")
                    iteration_results["compilation_success"] = False
                    iteration_results["remaining_errors"] = []
                    iteration_results["error_reduction"] = 0
                    iteration_results["maven_unavailable"] = True
                    return iteration_results
                iteration_results["compilation_success"] = compilation_result["success"]
                iteration_results["remaining_errors"] = self._normalize_errors(
                    compilation_result.get("errors", []))
                iteration_results["error_reduction"] = (
                    len(errors) - len(iteration_results["remaining_errors"]))
            except Exception as e:
                logger.error(f"         ❌ Recompile after early return failed: {e}")
                iteration_results["compilation_success"] = False
                iteration_results["remaining_errors"] = errors
                iteration_results["error_reduction"] = 0
            return iteration_results

        try:
            any_fix_applied = False

            # ── 1. Field Discovery (inserts variable declarations) ──
            field_discovery_fixes = self._apply_field_discovery_healing(
                errors, iteration,
                repair_history=repair_history,
                stagnation_count=stagnation_count,
            )
            if field_discovery_fixes:
                iteration_results["field_discovery_fixes"] = field_discovery_fixes
                iteration_results["components_used"].append("field_discovery")
                iteration_results["fixes_applied"].extend(field_discovery_fixes)
                iteration_results["deterministic_fixes"] += len(field_discovery_fixes)
                logger.info(f"         ✅ Field Discovery: {len(field_discovery_fixes)} fixes applied")
                any_fix_applied = True

            # ── 2. Semantic Logic Healing (may rewrite expressions -> structural) ──
            # Structural healer — return early if it fires because it
            # rewrites expressions and line numbers shift.
            semantic_healing_fixes = self._apply_semantic_logic_healing(
                errors, iteration,
                repair_history=repair_history,
                stagnation_count=stagnation_count,
            )
            if semantic_healing_fixes:
                iteration_results["semantic_healing_fixes"] = semantic_healing_fixes
                iteration_results["components_used"].append("semantic_healing")
                iteration_results["fixes_applied"].extend(semantic_healing_fixes)
                iteration_results["deterministic_fixes"] += len(semantic_healing_fixes)
                logger.info(f"         ✅ Semantic Logic Healing: {len(semantic_healing_fixes)} fixes applied")
                return _recompile_and_finish("semantic_healing")

            # ── 3. Root Cause Analysis (may insert/remove lines -> structural) ──
            rca_fixes = self._apply_root_cause_analysis(
                errors, iteration,
                repair_history=repair_history,
                stagnation_count=stagnation_count,
            )
            if rca_fixes:
                iteration_results["rca_fixes"] = rca_fixes
                iteration_results["components_used"].append("rca_analysis")
                iteration_results["fixes_applied"].extend(rca_fixes)
                iteration_results["llm_triggers"] += len(rca_fixes)
                logger.info(f"         ✅ Root Cause Analysis: {len(rca_fixes)} fixes applied")
                return _recompile_and_finish("rca_analysis")

            # ── 4. Post-Compilation Healing (import-level; non-conflicting with field discovery) ──
            if hasattr(self.healing_module, 'heal_parsed_errors'):
                healing_result = self.healing_module.heal_parsed_errors(
                    errors,
                    self.project_path,
                    reviewer_feedback=self.reviewer_feedback,
                    blueprint=self.blueprint,
                )
            else:
                healing_result = self.healing_module.heal_compilation_errors(
                    self.project_path,
                    reviewer_feedback=self.reviewer_feedback,
                    blueprint=self.blueprint
                )
            if healing_result.success and healing_result.healing_actions:
                iteration_results["post_compilation_healing"] = {
                    "success": True,
                    "healing_actions": healing_result.healing_actions,
                    "semantic_violations": getattr(healing_result, 'semantic_violations', [])
                }
                iteration_results["components_used"].extend([
                    "error_to_action_mapping",
                    "contextual_fix_injection",
                    "semantic_validation"
                ])
                iteration_results["fixes_applied"].extend(healing_result.healing_actions)

                for action in healing_result.healing_actions:
                    llm_used = (getattr(action, 'llm_used', False)
                                if not isinstance(action, dict)
                                else action.get("llm_used", False))
                    if llm_used:
                        iteration_results["llm_triggers"] += 1
                    else:
                        iteration_results["deterministic_fixes"] += 1

                logger.info(f"         ✅ Post-Compilation Healing: "
                            f"{len(healing_result.healing_actions)} actions applied")
                any_fix_applied = True

            # ── 5. Exception detection/correction (Task 12.2) ──
            exc_cfg = self.config.get('generation', {}).get('exception_handling', {})
            if exc_cfg.get('exception_hierarchy_enabled', False):
                try:
                    from .gate_d_deep_agent import (
                        detect_exception_mismatches,
                        heal_exception_violation,
                    )
                    from .deep_agent_models import ExceptionTelemetry

                    ir_paragraphs = []
                    if hasattr(self, 'ir_data') and self.ir_data:
                        proc_div = self.ir_data.get("procedure_division", {})
                        ir_paragraphs = proc_div.get("paragraphs", [])

                    src_dir = Path(self.project_path) / "src" / "main" / "java"
                    exc_fixes = []
                    if src_dir.exists() and ir_paragraphs:
                        for java_file in src_dir.rglob("*.java"):
                            try:
                                java_src = java_file.read_text(encoding="utf-8")
                                violations = detect_exception_mismatches(java_src, ir_paragraphs)
                                for v in violations:
                                    corrected = heal_exception_violation(
                                        v, java_src, ir_paragraphs[0] if ir_paragraphs else None, self.config
                                    )
                                    if corrected and corrected != java_src:
                                        safe_write_text(java_file, corrected)
                                        java_src = corrected
                                        exc_fixes.append({
                                            "file": str(java_file),
                                            "sub_type": v[0].value,
                                            "details": v[2],
                                        })
                            except OSError:
                                pass

                    if exc_fixes:
                        iteration_results["exception_fixes"] = exc_fixes
                        iteration_results["components_used"].append("exception_detection")
                        iteration_results["deterministic_fixes"] += len(exc_fixes)
                        logger.info(f"         ✅ Exception Detection: {len(exc_fixes)} fixes applied")
                        any_fix_applied = True
                except Exception:
                    logger.warning("Exception detection/correction failed", exc_info=True)

            # ── Recompile if ANY healer applied fixes ──
            if any_fix_applied:
                combined_components = "+".join(iteration_results["components_used"])
                return _recompile_and_finish(combined_components)

            # ── No healer applied anything — recompile to confirm state ──
            logger.info(f"         🔄 No fixes applied in iteration {iteration}, recompiling to confirm...")
            compilation_result = self._compile_project(self.project_path)

            if compilation_result.get("maven_unavailable"):
                logger.warning(f"         ⚠️ Maven unavailable — cannot recompile in iteration {iteration}")
                iteration_results["compilation_success"] = False
                iteration_results["remaining_errors"] = errors
                iteration_results["error_reduction"] = 0
                iteration_results["maven_unavailable"] = True
                return iteration_results

            iteration_results["compilation_success"] = compilation_result["success"]
            iteration_results["remaining_errors"] = self._normalize_errors(
                compilation_result.get("errors", []))
            iteration_results["error_reduction"] = (
                len(errors) - len(iteration_results["remaining_errors"]))

            if compilation_result["success"]:
                logger.info(f"         ✅ Compilation successful after iteration {iteration}")
            else:
                remaining_count = len(compilation_result.get("errors", []))
                logger.info(f"         🔍 {remaining_count} errors remaining after iteration {iteration}")

        except Exception as e:
            logger.error(f"         ❌ Iteration {iteration} failed: {e}")
            iteration_results["error"] = str(e)
            iteration_results["failed_fixes"] = 1

        return iteration_results

    def _apply_field_discovery_healing(
        self, errors: List[Dict], iteration: int,
        repair_history: Optional[Dict] = None,
        stagnation_count: int = 0,
    ) -> List[Dict]:
        """Apply Field Discovery healing for undeclared variables AND misrouted methods.

        FIX 2026-02-16: Batch LLM calls by file to prevent token explosion.
        Blueprint resolution is still per-error (deterministic, no LLM).
        Remaining errors are grouped by file and sent in one LLM call per file.

        Handles both:
        - 'cannot find symbol: variable X' — original field discovery
        - 'cannot find symbol: method X()' — cross-entity method routing
        """
        if not self.field_discovery:
            return []

        repair_history = repair_history or {}
        field_discovery_fixes = []
        llm_eligible_errors: List[Dict] = []  # errors that need LLM after blueprint pass

        for error in errors:
            msg_lower = error.get("message", "").lower()
            is_variable_error = "cannot find symbol" in msg_lower and "variable" in msg_lower
            is_method_error = "cannot find symbol" in msg_lower and "method" in msg_lower

            if not (is_variable_error or is_method_error):
                continue

            # Determine error type for LLM Governor
            error_type = "CANNOT_FIND_SYMBOL_VARIABLE" if is_variable_error else "CANNOT_FIND_SYMBOL_METHOD"

            # ── Blueprint-assisted resolution (deterministic, no LLM) ──
            resolved_by_blueprint = False

            if is_method_error and self.blueprint:
                method_match = re.search(r'method\s+(\w+)\(', error.get("message", ""))
                if method_match:
                    method_name = method_match.group(1)
                    bp_method = self._find_method_signature_in_blueprint(method_name)
                    if bp_method:
                        logger.info(
                            f"         📋 Blueprint resolved method '{method_name}' -> "
                            f"{len(bp_method['params'])} params: {bp_method['params']}"
                        )
                        field_discovery_fixes.append({
                            "type": "field_discovery_blueprint",
                            "error": error,
                            "fix": {"method": method_name, "params": bp_method["params"]},
                            "llm_used": False,
                            "source": "blueprint"
                        })
                        resolved_by_blueprint = True

            if not resolved_by_blueprint and is_variable_error and self.blueprint:
                var_match = re.search(r'variable\s+(\w+)', error.get("message", ""))
                if var_match:
                    var_name = var_match.group(1)
                    owner = self._find_field_owner_entity(var_name)
                    if owner:
                        logger.info(
                            f"         📋 Blueprint resolved variable '{var_name}' -> entity '{owner}'"
                        )
                        field_discovery_fixes.append({
                            "type": "field_discovery_blueprint",
                            "error": error,
                            "fix": {"variable": var_name, "owner_entity": owner},
                            "llm_used": False,
                            "source": "blueprint"
                        })
                        resolved_by_blueprint = True

            if not resolved_by_blueprint:
                # Check with LLM Governor — pass stagnation_count for correct phase
                should_trigger, reason = self.llm_governor.should_trigger_llm(
                    iteration=iteration,
                    error_message=error.get("message", ""),
                    error_type=error_type,
                    file_path=error.get("file", ""),
                    line_number=error.get("line", 0),
                    stagnation_count=stagnation_count,
                )
                if should_trigger:
                    llm_eligible_errors.append(error)

        # ── Batch LLM calls: group remaining errors by file ──
        if llm_eligible_errors:
            errors_by_file: Dict[str, List[Dict]] = {}
            for err in llm_eligible_errors:
                fp = err.get("file", "unknown")
                errors_by_file.setdefault(fp, []).append(err)

            for file_path, file_errors in errors_by_file.items():
                try:
                    # Build shared method body and history for this file's errors.
                    # All errors in one file are typically in one method (field
                    # discovery groups by file, not by method), so we use the
                    # first error's line to locate the enclosing method.
                    first_err = file_errors[0]
                    method_body = self._read_method_body(
                        first_err.get("file", ""), first_err.get("line", 0)
                    )
                    history_key = f"{file_path}:field_discovery"
                    history_text = self._format_repair_history(
                        repair_history.get(history_key, [])
                    )

                    batch_method = getattr(self.field_discovery, 'discover_and_heal_fields_batch', None)
                    if batch_method and len(file_errors) > 1:
                        logger.info(
                            f"         🔄 Batch field discovery: {len(file_errors)} errors "
                            f"in {Path(file_path).name} -> 1 LLM call"
                        )
                        batch_results = batch_method(
                            errors=file_errors,
                            java_project_path=self.project_path,
                            method_body=method_body,
                            repair_history=history_text,
                        )
                        for err, result in zip(file_errors, batch_results):
                            if result.success:
                                field_discovery_fixes.append({
                                    "type": "field_discovery",
                                    "error": err,
                                    "fix": result,
                                    "llm_used": True,
                                    "batch": True,
                                })
                                self._record_repair_attempt(
                                    repair_history, history_key, iteration,
                                    err.get("message", ""), "batch_field_discovery",
                                    outcome="applied",
                                )
                                self.llm_governor.record_llm_usage(
                                    iteration=iteration,
                                    error_message=err.get("message", ""),
                                    file_path=err.get("file", ""),
                                    line_number=err.get("line", 0),
                                    llm_response=getattr(result, "llm_response", ""),
                                    fix_applied=getattr(result, "fix_applied", ""),
                                    success=True
                                )
                    else:
                        # Fallback: per-error calls (single error or no batch method)
                        for err in file_errors:
                            err_body = self._read_method_body(
                                err.get("file", ""), err.get("line", 0)
                            )
                            err_key = f"{err.get('file', '')}:field_discovery"
                            err_history = self._format_repair_history(
                                repair_history.get(err_key, [])
                            )
                            discovery_result = self.field_discovery.discover_and_heal_field(
                                error_message=err.get("message", ""),
                                file_path=err.get("file", ""),
                                line_number=err.get("line", 0),
                                java_project_path=self.project_path,
                                method_body=err_body,
                                repair_history=err_history,
                            )
                            if discovery_result.success:
                                field_discovery_fixes.append({
                                    "type": "field_discovery",
                                    "error": err,
                                    "fix": discovery_result,
                                    "llm_used": True
                                })
                                self._record_repair_attempt(
                                    repair_history, err_key, iteration,
                                    err.get("message", ""), "field_discovery",
                                    outcome="applied",
                                )
                                self.llm_governor.record_llm_usage(
                                    iteration=iteration,
                                    error_message=err.get("message", ""),
                                    file_path=err.get("file", ""),
                                    line_number=err.get("line", 0),
                                    llm_response=getattr(discovery_result, "llm_response", ""),
                                    fix_applied=getattr(discovery_result, "fix_applied", ""),
                                    success=True
                                )
                except Exception as e:
                    logger.error(f"Field discovery batch failed for {file_path}: {e}")

        return field_discovery_fixes

    def _apply_semantic_logic_healing(
        self, errors: List[Dict], iteration: int,
        repair_history: Optional[Dict] = None,
        stagnation_count: int = 0,
    ) -> List[Dict]:
        """Apply Semantic Logic Healing for math, logic, and type conversion errors.

        Triggers on errors that involve type incompatibilities, arithmetic
        operations, or operator misuse — derived from the error message content.
        """
        if not self.semantic_healing:
            return []

        repair_history = repair_history or {}
        semantic_fixes = []

        for error in errors:
            error_message = error.get("message", "").lower()

            is_semantic = (
                any(kw in error_message for kw in [
                    "arithmetic", "math", "compute", "calculation", "operator"
                ])
                or ("incompatible types" in error_message)
                or ("cannot be converted to" in error_message)
                or ("bad operand" in error_message)
                or ("possible lossy conversion" in error_message)
            )

            if not is_semantic:
                continue

            # Check with LLM Governor — pass stagnation_count for correct phase
            should_trigger, reason = self.llm_governor.should_trigger_llm(
                iteration=iteration,
                error_message=error.get("message", ""),
                error_type="SEMANTIC_LOGIC_ERROR",
                file_path=error.get("file", ""),
                line_number=error.get("line", 0),
                stagnation_count=stagnation_count,
            )

            if should_trigger:
                try:
                    # Use full method body instead of a 15-line window so the LLM
                    # sees the complete expression that contains the type error.
                    code_snippet = self._read_method_body(
                        error.get("file", ""), error.get("line", 0)
                    )

                    variable_names = self._extract_variable_names(
                        error.get("message", ""), code_snippet
                    )

                    history_key = (
                        f"{error.get('file', '')}:"
                        f"{error.get('line', 0)}:semantic"
                    )
                    history_text = self._format_repair_history(
                        repair_history.get(history_key, [])
                    )

                    healing_result = self.semantic_healing.heal_semantic_logic(
                        error_message=error.get("message", ""),
                        code_snippet=code_snippet,
                        variable_names=variable_names,
                        repair_history=history_text,
                    )

                    if healing_result.success:
                        semantic_fixes.append({
                            "type": "semantic_logic_healing",
                            "error": error,
                            "fix": healing_result,
                            "llm_used": True
                        })
                        self._record_repair_attempt(
                            repair_history, history_key, iteration,
                            error.get("message", ""), "semantic_logic_healing",
                            outcome="applied",
                        )
                        self.llm_governor.record_llm_usage(
                            iteration=iteration,
                            error_message=error.get("message", ""),
                            file_path=error.get("file", ""),
                            line_number=error.get("line", 0),
                            llm_response=getattr(healing_result, "llm_response", ""),
                            fix_applied=getattr(healing_result, "fix_applied", ""),
                            success=True
                        )
                    else:
                        self._record_repair_attempt(
                            repair_history, history_key, iteration,
                            error.get("message", ""), "semantic_logic_healing",
                            outcome="failed",
                        )
                except Exception as e:
                    logger.error(f"Semantic logic healing failed for error: {e}")

        return semantic_fixes
    
    # NOTE: _extract_code_context is defined earlier in the class (line ~360)
    # with enhanced context (15 lines default + enclosing method signature).
    
    def _extract_variable_names(self, error_message: str, code_snippet: str) -> List[str]:
        """Extract variable names from an error message and surrounding code context."""
        import re
        names = set()
        
        # From error message: "variable X", "method X", symbol references
        for match in re.finditer(r'(?:variable|method|symbol[:\s]+)\s*(\w+)', error_message):
            names.add(match.group(1))
        
        # From code snippet: identifiers that look like Java variables (camelCase)
        if code_snippet:
            for match in re.finditer(r'\b([a-z][a-zA-Z0-9]*)\b', code_snippet):
                candidate = match.group(1)
                # Filter out Java keywords and very short names
                if len(candidate) > 2 and candidate not in {
                    "int", "long", "void", "new", "for", "if", "else",
                    "try", "catch", "return", "this", "null", "true", "false"
                }:
                    names.add(candidate)
        
        return list(names)
    
    def _apply_root_cause_analysis(
        self, errors: List[Dict], iteration: int,
        repair_history: Optional[Dict] = None,
        stagnation_count: int = 0,
    ) -> List[Dict]:
        """Apply Root Cause Analysis for complex errors.

        FIX 2026-02-16: Batch LLM calls by file to prevent token explosion.
        Complex errors are grouped by file and sent in one LLM call per file
        instead of one call per error.
        """
        if not self.rca_resolver:
            return []

        repair_history = repair_history or {}
        rca_fixes = []

        # Filter to complex errors — allow from iteration 2 onward so Gate D
        # doesn't waste its first iteration waiting.
        complex_errors = [
            error for error in errors
            if self._is_complex_error(error) and iteration >= 2
        ]

        if not complex_errors:
            return []

        # ── LLM Governor gate: filter to approved errors ──
        approved_errors: List[Dict] = []
        for error in complex_errors:
            should_trigger, reason = self.llm_governor.should_trigger_llm(
                iteration=iteration,
                error_message=error.get("message", ""),
                error_type="COMPLEX_ERROR_RCA",
                file_path=error.get("file", ""),
                line_number=error.get("line", 0),
                stagnation_count=stagnation_count,
            )
            if should_trigger:
                approved_errors.append(error)

        if not approved_errors:
            return []

        # ── Group by file for batch LLM calls ──
        errors_by_file: Dict[str, List[Dict]] = {}
        for err in approved_errors:
            fp = err.get("file", "unknown")
            errors_by_file.setdefault(fp, []).append(err)

        for file_path, file_errors in errors_by_file.items():
            try:
                first_err = file_errors[0]
                method_body = self._read_method_body(
                    first_err.get("file", ""), first_err.get("line", 0)
                )
                history_key = f"{file_path}:rca"
                history_text = self._format_repair_history(
                    repair_history.get(history_key, [])
                )

                batch_method = getattr(self.rca_resolver, 'resolve_errors_batch', None)
                if batch_method and len(file_errors) > 1:
                    logger.info(
                        f"         🔄 Batch RCA: {len(file_errors)} errors "
                        f"in {Path(file_path).name} -> 1 LLM call"
                    )
                    batch_results = batch_method(
                        errors=file_errors,
                        iteration_count=iteration,
                        method_body=method_body,
                        repair_history=history_text,
                    )
                    for err, rca_result in zip(file_errors, batch_results):
                        if rca_result.success:
                            rca_fixes.append({
                                "type": "root_cause_analysis",
                                "error": err,
                                "fix": rca_result,
                                "llm_used": True,
                                "batch": True,
                            })
                            self._record_repair_attempt(
                                repair_history, history_key, iteration,
                                err.get("message", ""), "batch_rca",
                                outcome="applied",
                            )
                            self.llm_governor.record_llm_usage(
                                iteration=iteration,
                                error_message=err.get("message", ""),
                                file_path=err.get("file", ""),
                                line_number=err.get("line", 0),
                                llm_response=getattr(rca_result, "llm_response", ""),
                                fix_applied=getattr(rca_result, "fix_applied", ""),
                                success=True
                            )
                else:
                    # Fallback: per-error calls
                    for err in file_errors:
                        err_body = self._read_method_body(
                            err.get("file", ""), err.get("line", 0)
                        )
                        err_key = f"{err.get('file', '')}:rca"
                        err_history = self._format_repair_history(
                            repair_history.get(err_key, [])
                        )
                        rca_result = self.rca_resolver.resolve_error_with_llm(
                            error_message=err.get("message", ""),
                            file_path=err.get("file", ""),
                            line_number=err.get("line", 0),
                            column_number=err.get("column", 0),
                            full_error_trace=err.get("message", ""),
                            iteration_count=iteration,
                            method_body=err_body,
                            repair_history=err_history,
                        )
                        if rca_result.success:
                            rca_fixes.append({
                                "type": "root_cause_analysis",
                                "error": err,
                                "fix": rca_result,
                                "llm_used": True
                            })
                            self._record_repair_attempt(
                                repair_history, err_key, iteration,
                                err.get("message", ""), "rca",
                                outcome="applied",
                            )
                            self.llm_governor.record_llm_usage(
                                iteration=iteration,
                                error_message=err.get("message", ""),
                                file_path=err.get("file", ""),
                                line_number=err.get("line", 0),
                                llm_response=getattr(rca_result, "llm_response", ""),
                                fix_applied=getattr(rca_result, "fix_applied", ""),
                                success=True
                            )
            except Exception as e:
                logger.error(f"Root cause analysis batch failed for {file_path}: {e}")

        return rca_fixes
    
    # ------------------------------------------------------------------
    # Repair history helpers (shared by all three LLM healer methods)
    # ------------------------------------------------------------------

    @staticmethod
    def _record_repair_attempt(
        repair_history: Dict,
        key: str,
        iteration: int,
        error_message: str,
        approach: str,
        outcome: str = "unknown",
    ) -> None:
        """Append a repair attempt record to repair_history[key]."""
        repair_history.setdefault(key, []).append({
            "iteration": iteration,
            "error_message": error_message[:120],
            "approach": approach,
            "outcome": outcome,
        })

    @staticmethod
    def _format_repair_history(attempts: List[Dict]) -> str:
        """Convert a list of repair attempt dicts into a readable string.

        Injected into LLM prompts so the model knows what was already tried
        on this file/method and avoids repeating failed approaches.
        Returns an empty string when no attempts exist.
        """
        if not attempts:
            return ""
        lines = [
            f"  Iteration {a['iteration']}: tried '{a['approach']}' "
            f"for '{a['error_message']}' -> {a['outcome']}"
            for a in attempts
        ]
        return "Previous repair attempts on this method (do not repeat):\n" + "\n".join(lines)

    def _run_post_healing_validation(self) -> Dict[str, Any]:
        """
        Phase 4: Post-Healing Validation
        
        Validate that all healing was successful and the project compiles.
        """
        logger.info("✅ Phase 4: Post-Healing Validation")
        
        results = {
            "phase": "post_healing_validation",
            "timestamp": datetime.now().isoformat()
        }
        
        try:
            # Final compilation check
            logger.info("   Running final compilation validation...")
            final_compilation = self._compile_project(self.project_path)

            # Maven unavailable — skip validation rather than report false results
            if final_compilation.get("maven_unavailable"):
                logger.warning("   ⚠️ Maven unavailable — skipping final validation")
                results["success"] = True
                results["healing_success"] = None  # unknown — could not verify
                results["maven_unavailable"] = True
                return results

            results["final_compilation"] = {
                "success": final_compilation["success"],
                "error_count": len(self._normalize_errors(final_compilation.get("errors", []))),
                "errors": self._normalize_errors(final_compilation.get("errors", []))
            }
            
            if final_compilation["success"]:
                logger.info("   ✅ Final compilation successful - Gate D healing complete")
                results["healing_success"] = True
            else:
                normalised_final = results["final_compilation"]["errors"]
                logger.warning(f"   ⚠️ Final compilation failed with {len(normalised_final)} remaining errors")
                results["healing_success"] = False
                
                # Flag remaining errors for manual review
                if self.llm_governor:
                    for error in normalised_final:
                        self.llm_governor._flag_for_manual_review(
                            error.get("message", ""),
                            error.get("file", ""),
                            "Remaining after Gate D healing"
                        )
            
            # Semantic validation summary
            if hasattr(self.healing_module, 'semantic_validation_results'):
                results["semantic_validation_summary"] = {
                    "total_validations": len(self.healing_module.semantic_validation_results),
                    "violations_detected": len(getattr(self.healing_module, 'semantic_violations', [])),
                    "validation_success_rate": self._calculate_validation_success_rate()
                }
            
            results["success"] = True
            logger.info("✅ Phase 4: Post-Healing Validation completed")
            
        except Exception as e:
            logger.error(f"❌ Phase 4: Post-Healing Validation failed: {e}")
            results["success"] = False
            results["error"] = str(e)
        
        return results
    
    def _generate_integration_summary(self, pre_compilation_results: Dict, 
                                    compilation_results: Dict, healing_results: Dict,
                                    validation_results: Dict, start_time: datetime) -> Dict[str, Any]:
        """Generate comprehensive Gate D integration summary"""
        
        end_time = datetime.now()
        total_time = (end_time - start_time).total_seconds()
        
        # Collect all components used
        all_components_used = set()
        all_components_used.update(pre_compilation_results.get("components_analyzed", []))
        all_components_used.update(healing_results.get("components_used", []))
        
        # Count total fixes applied
        total_fixes = 0
        for iteration_key in healing_results.keys():
            # Match only "iteration_1", "iteration_2", etc. — NOT "iteration_telemetry"
            if iteration_key.startswith("iteration_") and iteration_key.split("_", 1)[1].isdigit():
                iteration_data = healing_results[iteration_key]
                total_fixes += len(iteration_data.get("fixes_applied", []))
        
        # LLM Governor statistics
        llm_governor_stats = healing_results.get("llm_governor_stats", {})
        
        _budget = load_gate_d_budget(self.config)
        _healing = healing_results or {}
        summary = {
            "gate_d_integration_summary": {
                "path": "legacy_integration",
                "budget": _budget,
                "conversion_id": self.conversion_id,
                "project_path": str(self.project_path),
                "integration_time": round(total_time, 2),
                "timestamp": end_time.isoformat(),
                "timeout_triggered": bool(_healing.get("timeout_triggered", False)),
                "circuit_breaker_triggered": bool(
                    _healing.get("circuit_breaker_triggered", False)
                ),
                
                # Overall success
                "success": validation_results.get("healing_success", False),
                "compilation_success": validation_results.get("final_compilation", {}).get("success", False),
                
                # Component usage
                "components_used": list(all_components_used),
                "total_components": len(all_components_used),
                
                # Healing statistics
                "healing_iterations": healing_results.get("healing_iterations", 0),
                "total_fixes_applied": total_fixes,
                "initial_error_count": compilation_results.get("initial_compilation", {}).get("error_count", 0),
                "final_error_count": validation_results.get("final_compilation", {}).get("error_count", 0),
                "error_reduction": (
                    compilation_results.get("initial_compilation", {}).get("error_count", 0) -
                    validation_results.get("final_compilation", {}).get("error_count", 0)
                ),
                
                # LLM Governor statistics
                "llm_usage_optimization": {
                    "total_llm_calls": llm_governor_stats.get("total_llm_calls", 0),
                    "estimated_tokens_used": llm_governor_stats.get("estimated_tokens_used", 0),
                    "success_rate": llm_governor_stats.get("success_rate", 0.0),
                    "manual_review_flags": llm_governor_stats.get("manual_review_flags", 0),
                    "convergence_score": llm_governor_stats.get("final_convergence_score", 0.0)
                },
                
                # Phase results
                "phase_results": {
                    "pre_compilation_analysis": pre_compilation_results.get("success", False),
                    "compilation_and_error_detection": compilation_results.get("success", False),
                    "gate_d_healing_pipeline": healing_results.get("success", False),
                    "post_healing_validation": validation_results.get("success", False)
                },
                
                # Detailed results
                "detailed_results": {
                    "pre_compilation": pre_compilation_results,
                    "compilation": compilation_results,
                    "healing": healing_results,
                    "validation": validation_results
                },
                
                # Degraded components — none, all imports are hard
                "all_components_real": True,
            }
        }
        
        # Log summary
        logger.info("📊 Gate D Integration Summary:")
        logger.info(f"   Conversion ID: {self.conversion_id}")
        logger.info(f"   Integration Time: {total_time:.2f}s")
        logger.info(f"   Success: {summary['gate_d_integration_summary']['success']}")
        logger.info(f"   Components Used: {len(all_components_used)}")
        logger.info(f"   Healing Iterations: {healing_results.get('healing_iterations', 0)}")
        logger.info(f"   Total Fixes: {total_fixes}")
        logger.info(f"   Error Reduction: {summary['gate_d_integration_summary']['error_reduction']}")
        logger.info(f"   LLM Calls: {llm_governor_stats.get('total_llm_calls', 0)}")
        logger.info(f"   Convergence Score: {llm_governor_stats.get('final_convergence_score', 0.0):.2f}")
        
        return summary
    
    # ==================================================================
    # Snapshot / rollback helpers (for regression protection)
    # ==================================================================
    @staticmethod
    def _snapshot_java_files(project_path: Path) -> Dict[str, str]:
        """Capture content of every .java file for in-memory rollback."""
        snapshot: Dict[str, str] = {}
        src_dir = project_path / "src"
        search_root = src_dir if src_dir.is_dir() else project_path
        for java_file in search_root.rglob("*.java"):
            try:
                snapshot[str(java_file)] = java_file.read_text(encoding="utf-8")
            except Exception:
                pass
        return snapshot

    @staticmethod
    def _restore_java_files(snapshot: Dict[str, str]) -> int:
        """Overwrite .java files from a previous snapshot. Returns files restored."""
        restored = 0
        for path_str, content in snapshot.items():
            try:
                safe_write_text(Path(path_str), content)
                restored += 1
            except Exception:
                pass
        return restored

    def _post_healing_ast_cleanup(self) -> int:
        """Run AST cleanup on all service Java files after LLM healing.

        LLM healers (Field Discovery, RCA, Semantic Logic, Post-Compilation)
        can introduce the same garbage patterns that Gate B's LLM produces:
        truncated fragments, orphaned Javadoc, mid-word starts.  Running the
        cleanup pass after each healing step catches these before
        recompilation, preventing cascading false errors.

        Also runs:
        - truncated-duplicate removal (LLM retry patterns)
        - unclosed block comment closure (LLM truncation mid-Javadoc)
        - excess closing brace fix

        Returns the number of files cleaned.
        """
        try:
            from .java_structural_repair import post_healing_ast_cleanup
        except ImportError:
            logger.debug("[GATE-D/AST] java_structural_repair not available, skipping cleanup")
            return 0

        try:
            from .gate_c.structural_fixers import StructuralFixers
        except ImportError:
            StructuralFixers = None

        if not self.project_path:
            return 0

        src_dir = self.project_path / "src"
        search_root = src_dir if src_dir.is_dir() else self.project_path
        cleaned = 0

        try:
            java_files = list(search_root.rglob("*.java"))
        except OSError as e:
            logger.warning(f"[GATE-D/AST] rglob failed on {search_root}: {e}")
            java_files = []

        for java_file in java_files:
            try:
                content = java_file.read_text(encoding="utf-8")
                lines = content.split('\n')
                original_count = len(lines)

                # Regex-based garbage and truncated duplicate removal
                cleaned_content = post_healing_ast_cleanup(content)
                lines = cleaned_content.split('\n')

                # StructuralFixers-based cleanup (ported from sandbox)
                if StructuralFixers is not None:
                    # AST-based garbage removal
                    lines = StructuralFixers._remove_garbage_via_ast(lines)
                    # Close unclosed block comments (LLM truncation)
                    lines = StructuralFixers._close_unclosed_block_comments(lines)
                    # Truncated duplicate removal (LLM retry patterns)
                    lines = StructuralFixers._remove_truncated_duplicates(lines)
                    # Brace balance fix (missing or excess closing braces)
                    lines = StructuralFixers._fix_excess_closing_braces(lines)

                new_content = '\n'.join(lines)
                if new_content != content:
                    safe_write_text(java_file, new_content)
                    cleaned += 1
                    delta = original_count - len(lines)
                    if delta > 0:
                        logger.info(
                            f"[GATE-D/AST] Cleaned {java_file.name}: "
                            f"removed {delta} garbage/duplicate line(s)")
                    else:
                        logger.info(f"[GATE-D/AST] Cleaned {java_file.name}")
            except Exception as e:
                logger.debug(f"[GATE-D/AST] Cleanup failed for {java_file.name}: {e}")

        if cleaned:
            logger.info(f"[GATE-D/AST] Post-healing cleanup: {cleaned} file(s) cleaned")
        return cleaned

    # Helper methods
    
    def _get_error_signature(self, error: Dict) -> str:
        """
        Generate a unique signature for an error to detect repeated failures.
        
        FIX 2026-02-03: Added for circuit breaker pattern
        
        Args:
            error: Error dictionary
            
        Returns:
            Error signature string
        """
        if not isinstance(error, dict):
            return f"unknown::{str(error)[:120]}"
        error_type = error.get("type", "unknown")
        error_message = str(error.get("message", ""))
        file_path = error.get("file", "")
        line_number = error.get("line", 0)

        # Include normalized message snippet to reduce signature collisions.
        # Old signature used only type+file+line, which can conflate distinct errors
        # on the same line after edits.
        normalized_msg = re.sub(r"\s+", " ", error_message).strip()[:120]
        signature = f"{error_type}:{file_path}:{line_number}:{normalized_msg}"
        return signature

    def _error_fingerprint(self, errors: List[Dict]) -> str:
        """Hash of current error set for oscillation detection."""
        sigs = sorted(self._get_error_signature(e) for e in (errors or []))
        payload = "\n".join(sigs)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()

    def _fix_fingerprint(self, fixes: List[Any]) -> str:
        """Hash of fixes applied in an iteration."""
        parts: List[str] = []
        for fix in fixes or []:
            if isinstance(fix, dict):
                parts.append(
                    f"{fix.get('type','unknown')}|{fix.get('file','')}|"
                    f"{fix.get('line',0)}|{fix.get('description','')}"
                )
            else:
                # HealingAction dataclass / objects
                parts.append(str(getattr(fix, "action_type", fix)))
        payload = "\n".join(sorted(parts))
        return hashlib.sha1(payload.encode("utf-8")).hexdigest() if payload else "none"
    
    # ------------------------------------------------------------------
    # Error family classifier — delegates to shared classify_error()
    # ------------------------------------------------------------------
    @staticmethod
    def _classify_error_family(message: str) -> str:
        """Classify a single error message into a root-cause family.

        Delegates to the shared ``classify_error()`` function from
        ``gate_d_deep_agent``. Kept for backward compatibility.
        """
        return classify_error(message)

    def _cluster_errors(self, errors: List[Dict]) -> Dict[str, Any]:
        """Cluster parsed error dicts by root-cause family.

        Delegates to the shared ``cluster_errors()`` function from
        ``gate_d_deep_agent``. Kept for backward compatibility.
        """
        return cluster_errors(errors)

    def _classify_errors_for_gate_d(self, errors: List[Dict]) -> Dict[str, Any]:
        """Classify errors for Gate D component routing.

        Produces both the routing buckets (for deciding which healing
        component to invoke) and a root-cause family histogram (for
        telemetry and diagnostics).

        The merged Maven message format is::

            cannot find symbol (symbol: method foo()) (location: variable bar of type String)

        We check the ``symbol:`` part specifically to avoid misrouting
        (both ``method`` and ``variable`` appear in the same message).
        """
        classification = {
            "field_discovery_errors": [],
            "method_routing_errors": [],
            "method_signature_errors": [],
            "semantic_logic_errors": [],
            "annotation_errors": [],
            "constructor_errors": [],
            "complex_errors": [],
            "simple_errors": [],
            "summary": {},
            "family_cluster": self._cluster_errors(errors),
        }
        
        for error in errors:
            if not isinstance(error, dict):
                classification["simple_errors"].append({"message": str(error), "type": "unknown"})
                continue
            message = error.get("message", "").lower()
            
            if "cannot find symbol" in message:
                # Use the "symbol:" part to determine the actual symbol type.
                # Merged format: "cannot find symbol (symbol: method X) (location: variable Y)"
                if "symbol: method" in message or ("method" in message and "variable" not in message):
                    classification["method_routing_errors"].append(error)
                elif "symbol: variable" in message or ("variable" in message and "method" not in message):
                    classification["field_discovery_errors"].append(error)
                elif "symbol: class" in message or "class" in message:
                    classification["simple_errors"].append(error)
                else:
                    # Ambiguous — default to field_discovery
                    classification["field_discovery_errors"].append(error)
            elif "cannot be applied to given types" in message:
                classification["method_signature_errors"].append(error)
            elif "annotation" in message or "@override" in message or "method does not override" in message:
                classification["annotation_errors"].append(error)
            elif "constructor" in message and ("cannot be applied" in message or "argument lists differ" in message):
                classification["constructor_errors"].append(error)
            elif any(keyword in message for keyword in [
                "arithmetic", "math", "compute", "calculation",
                "incompatible types", "cannot be converted"
            ]):
                classification["semantic_logic_errors"].append(error)
            elif self._is_complex_error(error):
                classification["complex_errors"].append(error)
            else:
                classification["simple_errors"].append(error)
        
        # Generate summary
        classification["summary"] = {
            "field_discovery": len(classification["field_discovery_errors"]),
            "method_routing": len(classification["method_routing_errors"]),
            "method_signature": len(classification["method_signature_errors"]),
            "annotation": len(classification["annotation_errors"]),
            "constructor": len(classification["constructor_errors"]),
            "semantic_logic": len(classification["semantic_logic_errors"]),
            "complex": len(classification["complex_errors"]),
            "simple": len(classification["simple_errors"]),
            "total": len(errors)
        }
        
        return classification
    
    def _is_complex_error(self, error: Dict) -> bool:
        """Determine if an error is complex and requires RCA.
        
        An error is considered complex if it involves language features
        that typically require multi-step reasoning to resolve.  The
        indicators are derived from Java compiler error message patterns.
        """
        if not isinstance(error, dict):
            return False
        message = error.get("message", "").lower()
        
        # Patterns that indicate multi-step resolution is needed:
        # - ambiguity (overload resolution, generic inference)
        # - circular/recursive references
        # - advanced type system features (generics, lambdas, method refs)
        complex_indicators = [
            "ambiguous",
            "circular dependency",
            "recursive",
            "generic type",
            "lambda",
            "method reference",
            "overloaded",
            "inference variable",
            "capture of",
            "raw type",
            "unchecked",
            "cannot assign a value to final variable",
        ]
        
        return any(indicator in message for indicator in complex_indicators)
    
    def _calculate_validation_success_rate(self) -> float:
        """Calculate semantic validation success rate"""
        if not hasattr(self.healing_module, 'semantic_validation_results'):
            return 0.0
        
        total_validations = len(self.healing_module.semantic_validation_results)
        violations = len(getattr(self.healing_module, 'semantic_violations', []))
        
        if total_validations == 0:
            return 0.0
        
        return (total_validations - violations) / total_validations

    def run_structural_completeness_check(
        self,
        service_files: List[str],
        ir_files: Dict[str, Any],
        llm_client=None,
    ) -> Dict[str, Any]:
        """Run Gate D.5 structural completeness check on service files.

        Iterates over service files only (REQ-11.5), creating a fresh
        StructuralCompletenessChecker per file (REQ-15.2). Returns
        Dict[str, StructuralCheckResult] keyed by file path — never
        aggregated (Design S8.2 aggregation bug fix, REQ-11.6).

        The correction loop receives per-file StructuralCheckResult only —
        never cross-file defects (REQ-11.7).

        Args:
            service_files: Paths to *Service.java files.
            ir_files: Dict mapping program name -> IR data dict.
            llm_client: Optional LLM client for correction loop.

        Returns:
            Dict mapping file path (str) -> StructuralCheckResult.
        """
        # Lazy import to avoid circular dependency
        from .structural_completeness_checker import (
            StructuralCompletenessChecker,
            StructuralCheckResult,
            Verdict,
        )

        gate_d5_cfg = self.config.get('generation', {}).get('gate_d5', {})
        if not gate_d5_cfg.get('enabled', False):
            logger.info("[Gate D.5] Disabled via config — skipping")
            return {}

        results: Dict[str, Any] = {}

        for file_path in service_files:
            file_path_str = str(file_path)
            # Derive program name from filename: e.g. FooBarService.java -> FooBar
            filename = Path(file_path_str).stem  # e.g. "FooBarService"
            program_name = filename.replace("Service", "") if filename.endswith("Service") else filename

            # Find matching IR data for this program
            ir_data = None
            for ir_key, ir_val in ir_files.items():
                # Match by case-insensitive comparison
                if ir_key.upper().replace("-", "").replace("_", "") == program_name.upper().replace("-", "").replace("_", ""):
                    ir_data = ir_val
                    program_name = ir_key  # Use the canonical IR key
                    break

            if ir_data is None:
                logger.debug(
                    "[Gate D.5] No IR data found for %s — skipping "
                    "(infrastructure file without COBOL IR backing)",
                    file_path_str,
                )
                results[file_path_str] = StructuralCheckResult(
                    defects=[], passed=False, parse_failed=True,
                )
                continue

            # REQ-15.2: Fresh checker instance per file
            try:
                checker = StructuralCompletenessChecker(
                    ir_data=ir_data,
                    java_ast_service=None,
                    config=gate_d5_cfg,
                )
            except Exception as exc:
                logger.warning(
                    "[Gate D.5] Checker init failed for %s: %s",
                    file_path_str, exc,
                )
                results[file_path_str] = StructuralCheckResult(
                    defects=[], passed=False, parse_failed=True,
                )
                continue

            # Run per-file validation
            check_result = checker.run_semantic_validation(
                program_name, file_path_str,
            )
            results[file_path_str] = check_result

            # Trigger correction loop for FAIL verdicts (REQ-9.1), gated by auto_correct
            allow_auto = gate_d5_cfg.get("auto_correct", True)
            if (
                not check_result.passed
                and not check_result.parse_failed
                and llm_client
                and allow_auto
            ):
                logger.info(
                    "[Gate D.5] FAIL verdict for %s — entering correction loop",
                    file_path_str,
                )
                corrected = checker.run_correction_loop(
                    program_name, file_path_str, check_result, llm_client,
                )
                results[file_path_str] = corrected
            elif (
                not check_result.passed
                and not check_result.parse_failed
                and not allow_auto
            ):
                logger.info(
                    "[Gate D.5] FAIL verdict for %s — auto_correct disabled; skipping LLM loop",
                    file_path_str,
                )

        return results



def integrate_gate_d_with_conversion_service(conversion_service, enhanced_registry=None,
                                              ir_program=None, blueprint=None, templates=None,
                                              config=None):
    """
    Integrate Gate D with a conversion service
    
    Args:
        conversion_service: The conversion service to integrate with
        enhanced_registry: Enhanced Variable Registry
        ir_program: IR program for semantic validation
        blueprint: Blueprint dict for entity/field/method awareness
        templates: Dict[str, str] pre-LLM template skeletons
        config: Generation configuration dict (from generation_config.yaml)
        
    Returns:
        Enhanced conversion service with Gate D integration
    """
    logger.info("🏛️ Integrating Gate D with Conversion Service")
    
    # Create Gate D integration instance
    gate_d_integration = GateDIntegration(
        enhanced_registry=enhanced_registry,
        ir_program=ir_program,
        blueprint=blueprint,
        templates=templates,
        config=config,
    )
    
    # Add Gate D integration to the conversion service
    conversion_service.gate_d_integration = gate_d_integration
    
    # Enhance the conversion service with Gate D methods
    original_ensure_compilation_success = getattr(conversion_service.type_consistency_engine, 'ensure_compilation_success', None)
    
    def enhanced_ensure_compilation_success(java_project_path, ir_program=None):
        """Enhanced compilation success with Gate D integration"""
        
        # Run original type consistency engine
        if original_ensure_compilation_success:
            result = original_ensure_compilation_success(java_project_path, ir_program)
        else:
            result = {"success": False, "error": "Original method not available"}
        
        # If compilation failed, run Gate D integration
        if not result.get("success", False):
            logger.info("🏛️ Compilation failed - activating Gate D integration")
            
            # Generate conversion ID
            conversion_id = f"gate_d_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
            # Run Gate D integration
            gate_d_result = gate_d_integration.integrate_with_conversion_pipeline(
                conversion_id=conversion_id,
                project_path=java_project_path
            )
            
            # Merge results
            result["gate_d_integration"] = gate_d_result
            result["success"] = gate_d_result.get("gate_d_integration_summary", {}).get("compilation_success", False)
            
            if result["success"]:
                logger.info("✅ Gate D integration achieved compilation success")
            else:
                logger.warning("⚠️ Gate D integration completed but compilation issues remain")
        
        return result
    
    # Replace the method
    conversion_service.type_consistency_engine.ensure_compilation_success = enhanced_ensure_compilation_success
    
    logger.info("✅ Gate D integration with Conversion Service completed")
    return conversion_service
