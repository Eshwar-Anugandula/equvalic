"""
Service generator with LLM assistance
Generates Spring service classes with business logic from COBOL
Uses centralized ConfigLoader for dynamic package configuration.

NEW ARCHITECTURE INTEGRATION:
- Uses GroundTruthRegistry for method validation
- Uses TypeContract for consistent type handling
- Integrates with ArchitectureOrchestrator for two-phase generation

LOGGING:
- All LLM calls are logged to logs/llm_calls_*.log with full prompt/response
- Flow tracking shows which paragraph/method is being generated
"""

from utils.naming_utils import NamingUtils
from utils.prompt_builder import PromptBuilder
from utils.config_loader import get_config
from utils.type_mapper import TypeMapper
from utils.program_field_contract import (
    build_program_context_fields,
    fields_to_variable_mapping,
    ir_has_sql_statements,
)
from utils.logging_config import (
    get_logger,
    FlowTracker,
    log_generation_step,
)
from core.business_logic_detector import BusinessLogicDetector
from core.business_logic_validator import BusinessLogicValidator
from core.architecture_orchestrator import get_orchestrator
from core.pattern_library import get_pattern_library
from core.two_phase_generator import TwoPhaseGenerator, GenerationResult
from core.symbol_resolution_checker import ResolutionContext, SymbolResolutionChecker
from core.enhanced_variable_registry import EnhancedVariableRegistry
from core.ground_truth_registry import get_registry, GroundTruthRegistry
from core.type_contract import get_type_contract
from core.guaranteed_post_llm_validation import get_gate_b8_validation, GateB8Result
from core.deep_agent_models import DocumentationPlan, MethodDocPlan
from core.exception_mapping import TAXONOMY_SPECS, JavaExceptionSpec
from core.deterministic_seed_generator import (
    DeterministicSeedGenerator,
    SeedTelemetry,
)
from core.callee_reference_sanitizer import sanitize_java_for_ir_callees
from core.ir_paragraph_fidelity import (
    build_ir_fidelity_retry_supplement,
    should_retry_for_ir_fidelity,
)
from core.snapshot_manager import SnapshotManager
from pathlib import Path
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass, field as dc_field
import json
import re
from datetime import datetime, timezone

from packaging.version import Version, InvalidVersion

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# ExceptionTemplate dataclass (Task 6.1)
# ---------------------------------------------------------------------------

@dataclass
class ExceptionTemplate:
    """Maps a COBOL error-handling condition to its Java taxonomy class.

    Built by ``ServiceGenerator._select_exception_templates()`` from the
    current paragraph's IR statements before the LLM call.
    """
    cobol_condition: str
    exception_spec: JavaExceptionSpec
    handler_statements: List[str] = dc_field(default_factory=list)
    template_type: str = "PHRASE"
    sql_context: Optional[object] = None
    cics_context: Optional[object] = None
    has_resp2: bool = False


class ServiceGenerator:
    """Generates Spring service classes"""

    # FQN → simple name mapping for Java types from entity catalogs.
    # The JPA entity generator sometimes emits fully-qualified names
    # (e.g. ``java.math.BigDecimal``) which break coercion wrapper lookups
    # keyed on the simple name (``BigDecimal``).
    _FQN_TO_SIMPLE = {
        'java.math.BigDecimal': 'BigDecimal',
        'java.lang.String': 'String',
        'java.lang.Integer': 'Integer',
        'java.lang.Long': 'Long',
        'java.lang.Double': 'Double',
        'java.lang.Float': 'Float',
        'java.lang.Boolean': 'Boolean',
        'java.lang.Short': 'Short',
        'java.lang.Byte': 'Byte',
        'java.time.LocalDate': 'LocalDate',
        'java.time.LocalDateTime': 'LocalDateTime',
        'java.time.Instant': 'Instant',
        'java.sql.Timestamp': 'Timestamp',
    }

    @staticmethod
    def _normalize_java_type(raw_type: str) -> str:
        """Normalize a Java type name: strip FQN prefix, trim whitespace.

        ``'java.math.BigDecimal'`` → ``'BigDecimal'``
        ``'String'`` → ``'String'`` (unchanged)
        """
        t = (raw_type or 'String').strip()
        simple = ServiceGenerator._FQN_TO_SIMPLE.get(t)
        if simple:
            return simple
        # Generic fallback: take last segment after '.'
        if '.' in t:
            return t.rsplit('.', 1)[-1]
        return t

    def __init__(self, template_renderer, llm_client, config: dict):
        """
        Initialize service generator
        
        Args:
            template_renderer: Template renderer instance
            llm_client: LLM client for code generation
            config: Generation configuration
        """
        self.template = template_renderer
        self.llm = llm_client
        self.config = config
        self.naming = NamingUtils()
        self.prompt_builder = PromptBuilder()
        # Load centralized configuration
        self.config_loader = get_config()
        # Use TypeMapper for consistent type mapping with context generator
        self.type_mapper = TypeMapper()
        
        # Phase 2: Business logic detection and validation
        self.bl_detector = BusinessLogicDetector()
        self.bl_validator = BusinessLogicValidator()
        
        # Configuration for validation
        self.enable_validation = config.get('generation', {}).get('enable_business_logic_validation', True)
        self.max_retries = config.get('generation', {}).get('max_generation_retries', 2)
        
        # Two-Phase Generation configuration
        self.enable_two_phase = config.get('architecture', {}).get('enable_two_phase_generation', True)
        self.two_phase_generator = None  # Lazily initialized per program

        # Gate B.8: Guaranteed post-LLM validation (always run after post-process)
        gate_b8_cfg = config.get('generation', {}).get('gate_b8', {})
        self.gate_b8 = get_gate_b8_validation(
            enabled=gate_b8_cfg.get('enabled', True),
            sanitizers=gate_b8_cfg.get('sanitizers'),
        )
        self._blueprint = None
        self._consolidation_map = {}
        self._doc_plan = None
        self._program_artifact_context = None
        self._gate_a_signatures = None
        self._entity_field_catalog = []
        self._callee_service_signatures = []
    
    def generate_service(self, program_name: str, program_summary: dict, 
                        ir_data: dict, package: str, entities: List[Dict] = None,
                        repositories: List[str] = None,
                        repository_methods: Dict[str, List[Dict]] = None,
                        cursor_dtos: List[Dict] = None,
                        service_dependencies: List[str] = None,
                        manifest_variables: List[Dict] = None,
                        manifest: Dict[str, Any] = None,
                        enhanced_registry: Optional[EnhancedVariableRegistry] = None,
                        ground_truth_registry: Optional[GroundTruthRegistry] = None,
                        blueprint: Optional[Dict[str, Any]] = None,
                        doc_plan: Optional[DocumentationPlan] = None,
                        program_artifact_context=None,
                        gate_a_signatures=None,
                        entity_field_catalog: Optional[List[Dict]] = None,
                        callee_service_signatures: Optional[List[Dict]] = None,
                        gate_d_feedback: Optional[str] = None,
                        intra_run_hints: Optional[str] = None) -> str:
        """
        Generate service class from COBOL program
        
        Args:
            program_name: Program name
            program_summary: Program summary with business logic
            ir_data: IR.json data
            package: Java package
            entities: Available entity definitions
            repositories: Available repository names
            repository_methods: Custom methods for SQL-derived repositories
            cursor_dtos: DTO definitions for cursor result sets
            service_dependencies: Other services this service depends on
            manifest_variables: Working storage variables from manifest with condition_names
        
        Returns:
            Java service class content
        """
        # Store program name for Ground Truth validation
        self._current_program_name = program_name
        
        # Cache IR schema version from ir_data (top-level key: ir_data['ir_schema_version'])
        # for use in _generate_method_from_paragraph() version gating (task 7.2)
        self._ir_schema_version = ir_data.get('ir_schema_version')
        
        # Store registries and select type authority
        self._enhanced_registry = enhanced_registry
        self._ground_truth_registry = ground_truth_registry
        use_enhanced = self._enhanced_registry is not None
        type_authority = self._enhanced_registry if use_enhanced else self._ground_truth_registry
        
        # Store blueprint context for downstream method generation
        self._blueprint = blueprint
        self._consolidation_map = blueprint.get("consolidation_map", {}) if blueprint else {}
        
        # Store documentation plan for downstream method generation (Phase 4.5 enrichment)
        self._doc_plan = doc_plan

        # Store Gate A Bridge context for downstream method generation
        self._program_artifact_context = program_artifact_context
        self._gate_a_signatures = gate_a_signatures
        self._entity_field_catalog = entity_field_catalog or []
        self._callee_service_signatures = callee_service_signatures or []
        self._gate_d_feedback_supplement = (gate_d_feedback or "").strip()
        self._intra_run_hints_supplement = (intra_run_hints or "").strip()

        # Build 88-level condition lookup from manifest (DYNAMIC, not hardcoded!)
        self._condition_lookup = self._build_condition_lookup(manifest_variables or [])

        # [Deterministic Seed] Clear seed cache at start of each program (Req 9.1)
        self._seed_cache = {}

        # Reset two-phase generator for each program (holds program-specific registry/type_contract)
        self.two_phase_generator = None

        # Reset post-B.8 symbol drift records for this program (Task 6.2 / R12)
        self._post_b8_drift_records: List[Dict[str, Any]] = []

        # [Deterministic Seed] Initialize seed generator if enabled (Req 4.1, 4.2)
        seed_enabled = self.config.get('generation', {}).get(
            'deterministic_seed', {}).get('enabled', False)
        seed_generator = None
        seed_telemetry = None
        if seed_enabled:
            try:
                seed_generator = DeterministicSeedGenerator(ir_data, blueprint or {})
            except Exception as e:
                logger.exception("DeterministicSeedGenerator init failed: {}", e)
                seed_generator = None
            seed_telemetry = SeedTelemetry()

        # Extract business functions from summary
        purpose = program_summary.get('purpose', 'Banking service')
        overview = program_summary.get('overview', '')
        
        # Parse control flow from IR.json
        control_flow = ir_data.get('control_flow', {})
        paragraphs = control_flow.get('paragraphs', [])

        # Cache repository methods and cursor DTOs
        self._repository_methods = repository_methods or {}
        self._cursor_dtos = cursor_dtos or []
        
        # Find main entry point
        main_method = self._find_main_method(paragraphs)
        
        # Format repositories for template and prompt - use ConfigLoader for dynamic defaults
        repo_list = []
        if repositories:
            # Get repository package info from manifest (if available)
            manifest_repos = {}
            if manifest:
                manifest_repos = {
                    r.get('name'): r.get('package', self.config_loader.repository_package)
                    for r in manifest.get('classes', [])
                    if r.get('type') == 'REPOSITORY'
                }
            
            # Default package for repositories - use ConfigLoader (dynamic, configurable)
            default_repo_package = self.config_loader.repository_package
            
            for repo_name in repositories:
                repo_list.append({
                    'name': repo_name,
                    # Use same logic as PromptBuilder for consistency
                    'variable': self.prompt_builder._repository_class_to_variable(repo_name),
                    'methods': (repository_methods or {}).get(repo_name, []),
                    # Include package from manifest (for correct imports)
                    'package': manifest_repos.get(repo_name, default_repo_package)
                })
        
        # Format entities for template - use ConfigLoader for dynamic default package
        entity_list = []
        if entities:
            for entity in entities:
                entity_list.append({
                    'name': entity.get('name'),
                    'package': entity.get('package', self.config_loader.entity_package)
                })
        
        # Generate methods for each paragraph
        generated_methods = []

        # ── Symbol Resolution: build available_repo_variables early and
        #    construct ResolutionContext before TwoPhaseGenerator (Task 6.1) ──
        self._available_repo_variables = {r['variable'] for r in repo_list} if repo_list else set()

        import os as _os_sr
        sr_output_dir = Path(_os_sr.environ.get("CONVERSION_OUTPUT_DIR", "."))
        self._resolution_context = ResolutionContext.from_service_config(
            blueprint=self._blueprint,
            registry=self._ground_truth_registry,
            available_repos=self._available_repo_variables,
            callee_services=self._callee_service_signatures,
            entity_catalog=self._entity_field_catalog,
            imports=getattr(self, '_computed_imports', None),
            program_name=program_name,
            project_path=sr_output_dir,
        )

        if self.llm and paragraphs:
            print(f"  Generating business logic for {len(paragraphs)} paragraphs...")
            
            # Build variable mapping from IR data model
            variable_mapping = self._build_variable_mapping(ir_data)
            
            # Format service dependencies BEFORE method generation so LLM knows what's available
            service_dep_list = []
            if service_dependencies:
                for dep_name in service_dependencies:
                    service_dep_list.append({
                        'name': dep_name,
                        'variable': self.naming.to_camel_case(dep_name)
                    })
            
            # ── Method-Level Freeze: load scope & build cache ──────────
            import os as _os
            output_dir = Path(_os.environ.get("CONVERSION_OUTPUT_DIR", "."))
            scope_data = self._load_retry_method_scope(output_dir, program_name)
            frozen_cache: Dict[str, str] = {}
            freeze_active = False
            frozen_list: List[str] = []
            regenerated_list: List[str] = []
            fallback_list: List[str] = []

            if scope_data and scope_data["scope"] == "method_local":
                snapshot_manager = SnapshotManager(output_dir=output_dir)
                frozen_cache = self._build_frozen_method_cache(program_name, snapshot_manager)
                freeze_active = bool(frozen_cache)
                if not frozen_cache:
                    logger.warning("[Freeze] Empty method cache — falling back to full LLM generation")
            elif scope_data and scope_data["scope"] == "class_level":
                logger.info("[Freeze] scope is class_level — all methods will be regenerated via LLM")

            cmc_cfg = self.config.get("generation", {}).get("cross_method_context", {})
            cmc_enabled = bool(cmc_cfg.get("enabled", True))
            program_ctx_cls = f"{self.naming.to_pascal_case(program_name)}ProgramContext"
            peer_completed_sigs: List[str] = []
            peer_generated_names: Set[str] = set()

            for para_idx, paragraph in enumerate(paragraphs):
                paragraph_name = paragraph.get('name', 'UNKNOWN')
                method_name = NamingUtils.paragraph_to_method_name(paragraph_name)

                peer_contracts = None
                if cmc_enabled:
                    peer_contracts = self._build_peer_method_contracts_for_paragraph(
                        paragraphs=paragraphs,
                        current_index=para_idx,
                        paragraph=paragraph,
                        program_context_class=program_ctx_cls,
                        completed_signatures=peer_completed_sigs,
                        generated_names=peer_generated_names,
                        cmc_config=cmc_cfg,
                    )

                # ── Freeze path: reuse snapshot body if available ──
                if freeze_active and method_name not in scope_data["failed_methods"]:
                    if method_name in frozen_cache:
                        body = frozen_cache[method_name]
                        generated_methods.append(body)
                        frozen_list.append(method_name)
                        logger.info("[Freeze] %s — frozen from snapshot", method_name)
                        if cmc_enabled:
                            sig = self._extract_method_signature_through_brace(body, method_name)
                            if sig:
                                peer_completed_sigs.append(sig)
                            peer_generated_names.add(method_name)
                        continue
                    else:
                        fallback_list.append(method_name)
                        logger.warning("[Freeze] %s — not found in snapshot, falling back to LLM", method_name)

                # ── LLM generation path (failed methods, fallback, or no freeze) ──
                try:
                    method_code = self._generate_method_from_paragraph(
                        paragraph,
                        variable_mapping,
                        entity_list,
                        repo_list,
                        program_name,
                        cursor_dtos or [],
                        service_dep_list,  # Pass service dependencies to prompt
                        paragraphs,  # Pass all paragraphs so LLM knows available methods
                        seed_generator=seed_generator,
                        seed_telemetry=seed_telemetry,
                        peer_method_contracts=peer_contracts,
                    )
                    if method_code:
                        generated_methods.append(method_code)
                        regenerated_list.append(method_name)
                        logger.info("[Freeze] %s — regenerated via LLM", method_name)
                        if cmc_enabled:
                            sig = self._extract_method_signature_through_brace(
                                method_code, method_name,
                            )
                            if sig:
                                peer_completed_sigs.append(sig)
                            peer_generated_names.add(method_name)
                    else:
                        # Method generation returned None (should not happen with stub fallback)
                        print(f"  WARN Method generation returned None for {paragraph_name}")
                except Exception as e:
                    print(f"  WARN Unexpected error generating method for {paragraph_name}: {type(e).__name__}: {e}")
                    logger.error(f"Unexpected error in generate_service for {paragraph_name}", exc_info=True)
                    # Continue with other paragraphs

            # ── Freeze summary logging ──────────────────────────────
            if freeze_active:
                total = len(frozen_list) + len(regenerated_list) + len(fallback_list)
                logger.info(
                    "[Freeze] Summary for %s: %d total, %d frozen, %d regenerated, %d fallback",
                    program_name, total, len(frozen_list), len(regenerated_list), len(fallback_list),
                )
                self._write_freeze_trace(
                    output_dir, program_name, "method_local",
                    frozen_list, regenerated_list, fallback_list,
                )

        if generated_methods and ir_data:
            generated_methods = [
                sanitize_java_for_ir_callees(m, ir_data, self.naming)
                for m in generated_methods
            ]

        # Ensure each method starts on its own line (prevents concatenation
        # onto comment/code lines when the template renders {{ method }})
        generated_methods = [
            ("\n" + m.lstrip("\n")) if m and not m.startswith("\n") else m
            for m in generated_methods
        ]

        # [Deterministic Seed] Emit summary log after paragraph loop (Req 7.4)
        if seed_telemetry and seed_telemetry.total_paragraphs > 0:
            logger.info(
                "Seed coverage for %s: %.1f%% (%d complete, %d partial, %d none of %d total). "
                "Failed: %s",
                program_name,
                seed_telemetry.coverage_ratio * 100,
                seed_telemetry.paragraphs_with_complete_seed,
                seed_telemetry.paragraphs_with_partial_seed,
                seed_telemetry.paragraphs_with_no_seed,
                seed_telemetry.total_paragraphs,
                seed_telemetry.failed_paragraphs or "none",
            )

        # Cache available repository variable names for post-processing sanitizers
        # (already set before the loop for ResolutionContext — kept here as a no-op
        #  comment for traceability; the assignment lives above the loop now)

        # Build context for template
        class_name = f"{self.naming.to_pascal_case(program_name)}Service"
        base_package = self.config_loader.base_package
        dto_package = self.config_loader.dto_package
        exception_package = self.config_loader.exception_package
        context = {
            'package': package,
            'base_package': base_package,
            'dto_package': dto_package,
            'exception_package': exception_package,
            'class_name': class_name,
            'program_name': program_name,
            'purpose': purpose,
            'overview': overview,
            'use_lombok': self.config['generation']['use_lombok'],
            'repositories': repo_list,
            'entities': entity_list,
            'cursor_dtos': self._cursor_dtos,
            'generated_methods': generated_methods,
            'has_business_logic': len(generated_methods) > 0,
            'main_method_name': main_method['name'] if main_method else None,
            'has_sql_statements': self._has_sql_statements(ir_data),
            'service_dependencies': service_dep_list
        }

        # Task 8.1.b: Build symbol resolution metrics after all methods generated
        self._build_symbol_resolution_metrics()
        
        return self.template.render('service/service.java.j2', context)

    def _load_retry_method_scope(self, output_dir: Path, program_name: str) -> Optional[Dict]:
        """Load and validate retry_method_scope.json.

        Returns parsed dict with keys {scope, failed_methods, program_name}
        or None if file is missing, malformed, or program_name mismatches.
        """
        scope_file = output_dir / "retry_method_scope.json"
        if not scope_file.exists():
            logger.debug("[Freeze] retry_method_scope.json not found in %s", output_dir)
            return None

        try:
            raw = scope_file.read_text(encoding="utf-8")
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("[Freeze] Malformed JSON in %s — falling back to full LLM generation", scope_file)
            return None

        file_program = data.get("program_name")
        if file_program != program_name:
            logger.warning(
                "[Freeze] program_name mismatch in retry_method_scope.json: "
                "expected '%s', found '%s' — ignoring scope file",
                program_name,
                file_program,
            )
            return None

        return {
            "scope": data.get("scope"),
            "failed_methods": data.get("failed_methods", []),
            "program_name": file_program,
        }

    def _build_frozen_method_cache(
        self, program_name: str, snapshot_manager: SnapshotManager
    ) -> Dict[str, str]:
        """Call read_all_methods_from_snapshot() and return the method cache.

        Returns empty dict on failure (triggers full LLM fallback).
        """
        try:
            return snapshot_manager.read_all_methods_from_snapshot(program_name)
        except Exception:
            logger.warning(
                "[Freeze] Unexpected error building frozen method cache for %s — falling back to full LLM generation",
                program_name,
                exc_info=True,
            )
            return {}

    def _write_freeze_trace(
        self,
        output_dir: Path,
        program_name: str,
        scope: str,
        frozen: List[str],
        regenerated: List[str],
        fallback: List[str],
        snapshot_id: Optional[str] = None,
    ) -> None:
        """Write method_freeze_trace.json to output_dir.

        Skipped when scope is ``"class_level"``.  Write failures are
        logged as WARNING and never propagated (non-fatal).
        """
        if scope == "class_level":
            return

        trace = {
            "program_name": program_name,
            "scope": scope,
            "snapshot_id": snapshot_id,
            "frozen_methods": frozen,
            "regenerated_methods": regenerated,
            "fallback_methods": fallback,
            "total_methods": len(frozen) + len(regenerated) + len(fallback),
            "frozen_count": len(frozen),
            "regenerated_count": len(regenerated),
            "fallback_count": len(fallback),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        try:
            trace_path = output_dir / "method_freeze_trace.json"
            trace_path.write_text(json.dumps(trace, indent=2), encoding="utf-8")
        except Exception:
            logger.warning(
                "[Freeze] Failed to write method_freeze_trace.json to %s",
                output_dir,
                exc_info=True,
            )

    @staticmethod
    def _extract_method_signature_through_brace(
        java_method_src: str, method_name: str,
    ) -> Optional[str]:
        """Return method signature through opening ``{`` from a method snippet or class."""
        from core.java_method_utils import find_method_span

        span = find_method_span(java_method_src, method_name)
        if not span:
            return None
        sig_start, body_open = span
        return java_method_src[sig_start: body_open + 1].strip()

    def _build_peer_method_contracts_for_paragraph(
        self,
        *,
        paragraphs: List[Dict[str, Any]],
        current_index: int,
        paragraph: Dict[str, Any],
        program_context_class: str,
        completed_signatures: List[str],
        generated_names: Set[str],
        cmc_config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Assemble B.1 peer contract payload for ``PromptBuilder``."""
        pending_scope = (cmc_config.get("pending_scope") or "perform_only").lower()
        max_pend = int(cmc_config.get("max_pending_signatures", 32))
        current_method = NamingUtils.paragraph_to_method_name(paragraph.get("name", "") or "")
        pending_lines: List[str] = []

        if pending_scope == "remaining_paragraphs":
            for j in range(current_index + 1, len(paragraphs)):
                p = paragraphs[j]
                if not (p.get("statements") or []):
                    continue
                mn = NamingUtils.paragraph_to_method_name(p.get("name", ""))
                if not mn or mn in generated_names or mn == current_method:
                    continue
                pending_lines.append(f"public void {mn}({program_context_class} ctx)")
                if len(pending_lines) >= max_pend:
                    break
        else:
            seen: Set[str] = set()
            for call in self._extract_perform_calls(paragraph):
                target = (call.get("target") or "").strip()
                if target:
                    mn = NamingUtils.paragraph_to_method_name(target)
                else:
                    mn = (call.get("method_name") or "").strip()
                if not mn or mn in generated_names or mn == current_method or mn in seen:
                    continue
                seen.add(mn)
                pending_lines.append(f"public void {mn}({program_context_class} ctx)")
                if len(pending_lines) >= max_pend:
                    break

        return {
            "completed_signatures": list(completed_signatures),
            "pending_signatures": pending_lines,
        }

    def _generate_method_from_paragraph(
        self,
        paragraph: Dict[str, Any],
        variable_mapping: Dict[str, Any],
        entities: List[Dict],
        repositories: List[str],
        program_name: str,
        cursor_dtos: List[Dict],
        service_dependencies: List[Dict] = None,
        all_paragraphs: List[Dict] = None,
        seed_generator: Optional[DeterministicSeedGenerator] = None,
        seed_telemetry: Optional[SeedTelemetry] = None,
        peer_method_contracts: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """
        Generate Java method from COBOL paragraph using LLM with validation
        
        Args:
            paragraph: Paragraph from IR.json control_flow
            variable_mapping: COBOL to Java variable mapping
            entities: Available entities
            repositories: Available repositories
            program_name: Program name
            cursor_dtos: DTO definitions for cursors
            service_dependencies: Injected services available for CALL statements
            all_paragraphs: All paragraphs in the program (for PERFORM method calls)
            peer_method_contracts: Optional B.1 cross-method context (completed + pending signatures)

        Returns:
            Generated Java method code or None
        """
        paragraph_name = paragraph.get('name', 'UNKNOWN')
        statements = paragraph.get('statements', [])
        
        # Log the start of method generation
        log_generation_step(
            step=f"Generating method from paragraph",
            program_name=program_name,
            artifact_type="method",
            artifact_name=NamingUtils.paragraph_to_method_name(paragraph_name),
            details={"paragraph": paragraph_name, "statements": len(statements)}
        )
        
        if not statements:
            logger.debug(f"Skipping {paragraph_name} (no statements)")
            print(f"    Skipping {paragraph_name} (no statements)")
            return None

        # Phase 2: Detect business logic patterns
        bl_patterns = self.bl_detector.detect_in_paragraph(paragraph)
        
        if bl_patterns['has_critical_logic']:
            logger.info(f"{paragraph_name} contains CRITICAL business logic")
            print(f"    WARN {paragraph_name} contains CRITICAL business logic:")
            if bl_patterns['evaluate_statements']:
                print(f"       - {len(bl_patterns['evaluate_statements'])} EVALUATE statement(s)")
            if bl_patterns['compute_statements']:
                print(f"       - {len(bl_patterns['compute_statements'])} COMPUTE statement(s)")
        
        # Calculate complexity
        complexity = self._calculate_complexity(statements)
        tier = self._determine_tier(complexity)
        
        logger.info(f"Generating {paragraph_name}: complexity={complexity}, tier={tier}")
        print(f"    Generating {paragraph_name} (complexity: {complexity}, tier: {tier})")
        
        # Build method definition (Bug 7: use paragraph_to_method_name for finalize->doFinalize)
        method_name = NamingUtils.paragraph_to_method_name(paragraph_name)
        program_context_class = f"{self.naming.to_pascal_case(program_name)}ProgramContext"
        
        method_def = {
            'name': method_name,
            'mapped_from_paragraph': paragraph_name,
            'return_type': 'void',
            'parameters': [
                {'type': program_context_class, 'name': 'ctx'}
            ]
        }
        
        # Build context for prompt — apply context pruning (§5.1) to reduce
        # per-paragraph token consumption and improve LLM instruction-following.
        all_para_names = [p.get('name') for p in (all_paragraphs or []) if p.get('name')]
        pruned_entities = self._prune_entities_for_paragraph(paragraph, entities)
        pruned_repos = self._prune_repos_for_paragraph(paragraph, repositories)
        pruned_para_names = self._prune_perform_targets(paragraph, all_para_names)

        context = {
            'ir_statements': statements,
            'variable_mapping': variable_mapping,
            'paragraph_summary': {
                'summary': f"Implements {paragraph_name} business logic",
                'business_rules': []
            },
            'entities': pruned_entities,
            'repositories': pruned_repos,
            'complexity': complexity,
            'service_dependencies': service_dependencies or [],
            'all_paragraphs': pruned_para_names,
            'perform_calls': self._extract_perform_calls(paragraph),
            'cursor_pattern': self._detect_cursor_pattern(paragraph, all_paragraphs)
        }
        if peer_method_contracts:
            context['peer_method_contracts'] = peer_method_contracts
        
        # Retrieve enhanced type constraints from the Enhanced Variable Registry
        # when available. An empty string means no constraints for this method.
        if self._enhanced_registry is not None:
            constraints_str = self._enhanced_registry.get_enhanced_constraints_for_llm(method_name)
            if constraints_str and constraints_str.strip():
                context['enhanced_type_constraints'] = constraints_str
        
        # Enrich context with blueprint data when available (architecture-aware generation)
        if self._blueprint is not None:
            context['blueprint_entities'] = self._blueprint.get('entities', [])
            # Prune blueprint methods to only PERFORM targets for this paragraph (§5.3)
            blueprint_methods = []
            for svc in self._blueprint.get('services', []):
                blueprint_methods.extend(svc.get('methods', []))
            # Filter to only methods this paragraph actually calls via PERFORM
            if pruned_para_names and blueprint_methods:
                pruned_para_set = set(pruned_para_names)
                context['blueprint_methods'] = [
                    m for m in blueprint_methods
                    if m.get('mapped_from_paragraph') in pruned_para_set
                ]
            else:
                context['blueprint_methods'] = blueprint_methods
            context['blueprint_cics_intent'] = self._blueprint.get('cics_metadata', {})
            context['consolidation_map'] = self._consolidation_map
            # Extract per-paragraph CICS detail (§6.3) — scoped to current paragraph only
            context['paragraph_cics_details'] = (
                self._blueprint
                .get('cics_metadata', {})
                .get('paragraph_cics_details', {})
                .get(paragraph_name, {})
            )
        
        # Enrich context with Documentation Agent plan when available (Phase 4.5)
        if self._doc_plan is not None:
            method_doc = self._doc_plan.method_plans.get(method_name)
            if method_doc is not None:
                context['doc_javadoc'] = method_doc.javadoc
                context['doc_param_tags'] = method_doc.param_tags
                context['doc_naming_hints'] = method_doc.naming_hints
                context['doc_has_stop_run'] = method_doc.has_stop_run
                context['doc_has_cics_return'] = method_doc.has_cics_return
            inline = self._doc_plan.inline_comments.get(method_name)
            if inline:
                context['doc_inline_comments'] = inline
        
        # Gate A Bridge: inject per-program artifact slices and Gate A output signatures
        if self._program_artifact_context is not None:
            context['program_artifact_context'] = self._program_artifact_context
        if self._gate_a_signatures is not None:
            context['gate_a_signatures'] = self._gate_a_signatures
        context['entity_field_catalog'] = getattr(self, '_entity_field_catalog', None) or []
        context['callee_service_signatures'] = getattr(self, '_callee_service_signatures', None) or []

        # [Deterministic Seed] Generate seed if generator available (Req 2.1, 2.2, 2.3, 2.4)
        if seed_generator is not None:
            try:
                result = seed_generator.generate_seed(paragraph)
            except Exception as e:
                logger.error("generate_seed() failed for %s: %s", paragraph_name, e, exc_info=True)
                result = None

            if result is not None and seed_telemetry is not None:
                seed_telemetry.total_paragraphs += 1
                if result.status == 'complete':
                    seed_telemetry.paragraphs_with_complete_seed += 1
                elif result.status == 'partial':
                    seed_telemetry.paragraphs_with_partial_seed += 1
                else:
                    seed_telemetry.paragraphs_with_no_seed += 1
                    if result.unresolved_fields:
                        seed_telemetry.failed_paragraphs.append(
                            (result.paragraph_name, result.unresolved_fields)
                        )

            if result is not None and result.snippet:
                # Cache by Java method name from Blueprint (Req 3.5, 9.1)
                java_method_name = method_def.get('name', paragraph_name)
                self._seed_cache[java_method_name] = result.snippet

                logger.info(
                    "Seed for paragraph '%s': status=%s, cics=%s, compute_count=%d",
                    result.paragraph_name, result.status,
                    result.cics_command_types, result.compute_count,
                )

                context['reference_implementation'] = result.snippet
                if result.status == 'partial':
                    context['reference_implementation_partial'] = True

        # Build prompt (user message only — system prompt sent separately via LLM system role)
        # Task 7.1/7.2: Select exception templates when feature flag is enabled
        exception_templates = None
        exc_cfg = self.config.get('generation', {}).get('exception_handling', {})
        if exc_cfg.get('exception_hierarchy_enabled', False):
            # Task 7.2: IR schema version check — reads ir_data['ir_schema_version']
            # cached on self in generate_service(). Uses packaging.version.Version
            # for type-safe semantic comparison (2.10 > 2.2, handles missing/garbage).
            raw_version = self._ir_schema_version  # from ir_data['ir_schema_version']
            ir_version: Optional[Version] = None
            if raw_version is not None:
                try:
                    ir_version = Version(str(raw_version))
                except InvalidVersion:
                    ir_version = None
            if ir_version is None or ir_version < Version("2.2"):
                logger.error(
                    "exception_hierarchy_enabled=true but IR schema version is %s "
                    "(expected >= 2.2) — skipping exception generation for program %s",
                    raw_version, program_name,
                )
            else:
                exception_templates = self._select_exception_templates(statements)

        prompt = self.prompt_builder.build_prompt(
            method_def, context, tier,
            exception_templates=exception_templates,
            entity_catalog=getattr(self, '_entity_field_catalog', None) or [],
            host_var_registry=variable_mapping,
            sql_derived_methods=[
                m for methods in (getattr(self, '_repository_methods', None) or {}).values()
                for m in methods
            ],
        )
        system_prompt = self.prompt_builder.get_system_prompt()
        if getattr(self, "_gate_d_feedback_supplement", ""):
            system_prompt = (
                system_prompt
                + "\n\n## Cross-run Gate D feedback (prior compilation; avoid these patterns)\n"
                + self._gate_d_feedback_supplement
            )
        if getattr(self, "_intra_run_hints_supplement", ""):
            system_prompt = (
                system_prompt
                + "\n\n## Intra-run learning (failures from earlier programs in this batch)\n"
                + self._intra_run_hints_supplement
            )

        # =====================================================================
        # TWO-PHASE GENERATION (NEW ARCHITECTURE)
        # If enabled, use generate -> verify -> fix cycle with Ground Truth
        # =====================================================================
        if self.enable_two_phase:
            two_phase_result = self._generate_with_two_phase(
                paragraph, prompt, context, variable_mapping, program_name
            )
            if two_phase_result:
                ir_fidelity_cfg = self.config.get("generation", {}).get("ir_fidelity_retry", {})
                need_ir_recovery = ir_fidelity_cfg.get("enabled", True) and should_retry_for_ir_fidelity(
                    two_phase_result, statements
                )
                if need_ir_recovery:
                    print(
                        "      Two-phase output failed IR fidelity check; "
                        "running supplemental LLM pass(es)..."
                    )
                    recovered = self._ir_fidelity_supplemental_llm_pass(
                        base_prompt=prompt,
                        paragraph_name=paragraph_name,
                        statements=statements,
                        variable_mapping=variable_mapping,
                        program_name=program_name,
                        method_name=method_name,
                        tier=tier,
                        system_prompt=system_prompt,
                    )
                    if recovered:
                        return recovered
                    print(
                        "      Supplemental IR fidelity pass did not recover; "
                        "falling back to standard generation"
                    )
                else:
                    return two_phase_result
            else:
                print(f"      Two-phase generation failed, falling back to standard generation")
        
        # Phase 2: Generate with retry logic for validation failures
        method_code = None
        validation_result = None
        
        validation_report = None
        defer_validation_report = False
        fidelity_retry_blocks = 0
        for attempt in range(self.max_retries):
            try:
                # Call LLM with flow tracking
                with FlowTracker("Gate B.2", f"LLM:{method_name}", 
                                program=program_name, paragraph=paragraph_name, attempt=attempt+1):
                    logger.info(f"Calling LLM for {method_name} (attempt {attempt + 1}/{self.max_retries})")
                    print(f"      Calling LLM (attempt {attempt + 1}/{self.max_retries})...")
                    
                    response = self.llm.generate(
                        prompt=prompt,
                        temperature=0.2,  # Low temperature for code generation
                        max_tokens=2000,
                        method_name=method_name,
                        paragraph_name=paragraph_name,
                        program_name=program_name,
                        tier=tier,
                        system_prompt=system_prompt,
                    )
                
                # Validate response
                if not response:
                    raise ValueError("LLM returned None response")
                
                if not isinstance(response, str):
                    raise ValueError(f"LLM returned non-string response: {type(response)}")
                
                if len(response.strip()) == 0:
                    raise ValueError("LLM returned empty response")
                
                logger.debug(f"LLM response received for {method_name}: {len(response)} chars")
                print(f"      LLM response received ({len(response)} chars)")
                
                # Clean up response
                method_code = self._clean_llm_response(response, method_name)
                
                if not method_code or len(method_code.strip()) == 0:
                    raise ValueError("Cleaned response is empty")

                ir_fidelity_cfg = self.config.get("generation", {}).get("ir_fidelity_retry", {})
                ir_fidelity_on = ir_fidelity_cfg.get("enabled", True)
                need_ir_retry = (
                    ir_fidelity_on
                    and attempt < self.max_retries - 1
                    and should_retry_for_ir_fidelity(method_code, statements)
                )
                max_fidelity_blocks = int(ir_fidelity_cfg.get("max_supplement_blocks", 2))

                # Phase 2: Validate if enabled and critical logic exists
                if self.enable_validation and bl_patterns['has_critical_logic']:
                    validation_result = self.bl_validator.validate(
                        bl_patterns,
                        method_code,
                        method_name
                    )
                    
                    if validation_result['valid']:
                        print(f"       OK Validation passed (score: {validation_result['score']:.1f}/100)")
                        if need_ir_retry and fidelity_retry_blocks < max_fidelity_blocks:
                            prompt = (
                                f"{prompt}\n\n"
                                + build_ir_fidelity_retry_supplement(paragraph_name, statements)
                            )
                            fidelity_retry_blocks += 1
                            print(
                                f"       RETRY IR fidelity retry ({fidelity_retry_blocks}/{max_fidelity_blocks})..."
                            )
                            continue
                        break
                    else:
                        print(f"       FAIL Validation failed (score: {validation_result['score']:.1f}/100)")
                        
                        if attempt < self.max_retries - 1:
                            print(f"       RETRY Retrying generation (attempt {attempt + 2}/{self.max_retries})...")
                            
                            # Enhance prompt with validation feedback
                            prompt = self._enhance_prompt_with_feedback(
                                prompt,
                                validation_result,
                                bl_patterns
                            )
                            if need_ir_retry and fidelity_retry_blocks < max_fidelity_blocks:
                                prompt = (
                                    f"{prompt}\n\n"
                                    + build_ir_fidelity_retry_supplement(paragraph_name, statements)
                                )
                                fidelity_retry_blocks += 1
                                print(
                                    f"       RETRY IR fidelity supplement added "
                                    f"({fidelity_retry_blocks}/{max_fidelity_blocks})"
                                )
                        else:
                            print(f"       WARN Max retries reached, using best attempt")
                            # Defer logging to avoid noise during retry
                            validation_report = self.bl_validator.generate_report(validation_result)
                            defer_validation_report = True
                else:
                    # No validation needed or not enabled
                    if need_ir_retry and fidelity_retry_blocks < max_fidelity_blocks:
                        prompt = (
                            f"{prompt}\n\n"
                            + build_ir_fidelity_retry_supplement(paragraph_name, statements)
                        )
                        fidelity_retry_blocks += 1
                        print(
                            f"       RETRY IR fidelity retry ({fidelity_retry_blocks}/{max_fidelity_blocks})..."
                        )
                        continue
                    break
            
            except ValueError as e:
                print(f"      FAIL LLM validation error (attempt {attempt + 1}): {e}")
                logger.error(f"LLM validation error for {method_name}: {e}")
                if attempt == self.max_retries - 1:
                    print(f"      WARN Generating stub method as fallback")
                    return self._generate_stub_method(method_def, paragraph_name, statements)
                    
            except Exception as e:
                print(f"      FAIL LLM generation error (attempt {attempt + 1}): {type(e).__name__}: {e}")
                logger.error(f"LLM generation error for {method_name}: {e}", exc_info=True)
                if attempt == self.max_retries - 1:
                    print(f"      WARN Generating stub method as fallback")
                    return self._generate_stub_method(method_def, paragraph_name, statements)
        
        # Try to fix ADD statement errors if present
        if validation_result and validation_result.get('errors'):
            add_errors = any("ADD" in err for err in validation_result.get('errors', []))
            if add_errors:
                fixed = self._fix_add_statements(method_code, paragraph, variable_mapping)
                if fixed:
                    # BUG FIX: Apply post-processing before returning
                    code = self._post_process_llm_code(fixed, variable_mapping)
                    return self._apply_gate_b8(code)
        if defer_validation_report and validation_report:
            logger.warning(f"Validation failed for {method_name}:\n{validation_report}")

        # Log business logic report if critical logic was detected
        if bl_patterns['has_critical_logic']:
            logger.info(f"Business logic report for {method_name}:\n"
                       f"{self.bl_detector.generate_report(bl_patterns)}")
        
        # Post-process LLM-generated code to fix invalid method calls
        method_code = self._post_process_llm_code(method_code, variable_mapping)
        # Gate B.8: Guaranteed post-LLM validation (5 critical sanitizers)
        final_code = self._apply_gate_b8(method_code)

        # Safety net: if the final code has a Java parse failure, replace with
        # a compilable stub to prevent broken syntax from reaching Gate D.
        # This catches cases where the LLM produced unparseable code that
        # post-processing and Gate B.8 couldn't fix.
        try:
            from core.java_ast_service import JavaAstService
            ast_svc = JavaAstService()
            if ast_svc.available:
                wrapper = f"class _Probe {{ {final_code} }}"
                parse_result = ast_svc.parse(wrapper)
                if parse_result and parse_result.get('parse_errors'):
                    logger.warning(
                        "[Gate B] Final code for %s has parse errors after all "
                        "processing — replacing with compilable stub to prevent "
                        "Gate D cascade",
                        method_name,
                    )
                    return self._generate_stub_method(method_def, paragraph_name, statements)
        except Exception:
            pass  # If AST check itself fails, let the code through

        return final_code

    def _ir_fidelity_supplemental_llm_pass(
        self,
        base_prompt: str,
        paragraph_name: str,
        statements: List[Dict[str, Any]],
        variable_mapping: Dict[str, Any],
        program_name: str,
        method_name: str,
        tier: str,
        system_prompt: str,
    ) -> Optional[str]:
        """
        After two-phase (or similar) returns stubby Java, run extra LLM attempt(s)
        with the IR outline supplement — same idea as the main retry loop.
        """
        if not self.llm:
            logger.warning("IR fidelity supplemental pass skipped: no LLM client")
            return None
        cfg = self.config.get("generation", {}).get("ir_fidelity_retry", {})
        max_attempts = int(cfg.get("supplemental_pass_attempts", 3))
        prompt = f"{base_prompt}\n\n{build_ir_fidelity_retry_supplement(paragraph_name, statements)}"
        for attempt in range(max_attempts):
            try:
                with FlowTracker(
                    "Gate B.2",
                    f"LLM:IR-FIDELITY:{method_name}",
                    program=program_name,
                    paragraph=paragraph_name,
                    attempt=attempt + 1,
                ):
                    response = self.llm.generate(
                        prompt=prompt,
                        temperature=0.2,
                        max_tokens=2000,
                        method_name=method_name,
                        paragraph_name=paragraph_name,
                        program_name=program_name,
                        tier=tier,
                        system_prompt=system_prompt,
                    )
                if not response or not str(response).strip():
                    continue
                method_code = self._clean_llm_response(response, method_name)
                if not method_code or not method_code.strip():
                    continue
                if should_retry_for_ir_fidelity(method_code, statements):
                    prompt = (
                        f"{base_prompt}\n\n"
                        + build_ir_fidelity_retry_supplement(paragraph_name, statements)
                    )
                    continue
                return self._apply_gate_b8(
                    self._post_process_llm_code(method_code, variable_mapping)
                )
            except Exception as e:
                logger.warning(
                    "IR fidelity supplemental attempt %s failed: %s",
                    attempt + 1,
                    e,
                )
        return None

    def _generate_with_two_phase(
        self,
        paragraph: Dict[str, Any],
        prompt: str,
        context: Dict[str, Any],
        variable_mapping: Dict[str, Any],
        program_name: str
    ) -> Optional[str]:
        """
        Generate method using Two-Phase Generation (Generate -> Verify -> Fix)
        
        This uses the TwoPhaseGenerator which:
        1. Phase 1: Generates initial code using LLM
        2. Phase 2: Validates against Ground Truth Registry
        3. Requests LLM self-correction if issues found
        
        Args:
            paragraph: COBOL paragraph from IR
            prompt: Built prompt for generation
            context: Generation context
            variable_mapping: Variable mapping for post-processing
            program_name: Program name
            
        Returns:
            Generated and validated method code, or None if generation fails
        """
        paragraph_name = paragraph.get('name', 'UNKNOWN')
        
        try:
            # Get or create TwoPhaseGenerator for this program
            registry = get_registry(program_name)
            type_contract = get_type_contract(program_name)
            
            if not registry or not type_contract:
                logger.warning(f"Ground Truth or Type Contract not available for {program_name}")
                return None
            
            # Create TwoPhaseGenerator if not exists
            if self.two_phase_generator is None:
                self.two_phase_generator = TwoPhaseGenerator(
                    llm_client=self.llm,
                    registry=registry,
                    type_contract=type_contract,
                    max_iterations=3,
                    available_repo_variables=getattr(self, '_available_repo_variables', set()),
                    resolution_context=getattr(self, '_resolution_context', None),
                )
            
            print(f"      RETRY Using Two-Phase Generation for {paragraph_name}...")
            logger.info(f"Two-phase generation starting for {paragraph_name} (program: {program_name})")
            
            # Phase 1 + Phase 2: Generate and self-correct
            result: GenerationResult = self.two_phase_generator.generate_method(
                paragraph=paragraph,
                phase1_prompt=prompt,
                context=context,
                program_name=program_name
            )
            
            if not result.success:
                logger.warning(f"Two-phase generation failed for {paragraph_name}: {result.error_message}")
                return None
            
            # Log the result
            if result.phase2_corrections:
                print(f"      OK Two-phase completed with {len(result.phase2_corrections)} self-corrections")
                for correction in result.phase2_corrections:
                    logger.info(f"  Iteration {correction.get('iteration', '?')}: Fixed {correction.get('corrections_applied', 0)} issues")
            else:
                print(f"      OK Two-phase completed (no corrections needed)")
            
            print(f"      Confidence: {result.confidence_score:.1%}")
            
            # Apply post-processing (pattern library + other fixes)
            logger.info(f"[TwoPhase] Applying post-processing to generated code (length: {len(result.code)})")
            method_code = self._post_process_llm_code(result.code, variable_mapping)
            logger.info(f"[TwoPhase] Post-processing complete (length: {len(method_code)})")
            # Gate B.8: Guaranteed post-LLM validation
            return self._apply_gate_b8(method_code)
            
        except Exception as e:
            logger.error(f"Two-phase generation error for {paragraph_name}: {e}", exc_info=True)
            return None

    def _apply_gate_b8(self, method_code: str) -> str:
        """
        Gate B.8: Guaranteed post-LLM validation. Runs after every path that produces
        final method code. Applies 5 critical sanitizers (BigDecimal, duplicate blocks, etc.).
        Never skipped.

        After sanitizers run, performs an advisory symbol-resolution re-check (R12.2)
        to detect drift introduced by the sanitizers. Results are recorded in
        ``_post_b8_drift_records`` for metrics (R12.3) but do NOT trigger further
        correction iterations.
        """
        if not method_code:
            return method_code
        result: GateB8Result = self.gate_b8.validate_and_fix(method_code)
        final_code = result.code

        # R12.2, R12.3: Post-B.8 advisory symbol-resolution re-check
        resolution_ctx = getattr(self, '_resolution_context', None)
        if resolution_ctx is not None:
            drift = self._post_b8_symbol_check(final_code, resolution_ctx)
            if not hasattr(self, '_post_b8_drift_records'):
                self._post_b8_drift_records: List[Dict[str, Any]] = []
            self._post_b8_drift_records.append(drift)

        return final_code

    def _post_b8_symbol_check(
        self, final_code: str, resolution_ctx: "ResolutionContext",
    ) -> Dict[str, Any]:
        """R12.2: Re-run symbol resolution on post-B.8 code in warn mode.

        Returns a drift record for metrics. Filters out parse_failure sentinels
        (redundant after B.8 ran) so only genuine symbol-resolution drift is
        reported. Does NOT trigger further correction iterations (R12.3).
        """
        checker = SymbolResolutionChecker(resolution_ctx, severity="warn")
        issues = checker.check(final_code)
        # Filter out sentinel parse failures — those are redundant if B.8 ran
        real_issues = [i for i in issues if i.kind != "parse_failure"]
        drift_record: Dict[str, Any] = {
            'newly_introduced': len(real_issues),
            'symbols': [i.symbol for i in real_issues],
        }
        if real_issues:
            logger.warning(
                "[Gate B.8 post-check] %d newly-introduced unresolved symbol(s): %s",
                len(real_issues),
                ", ".join(i.symbol for i in real_issues),
            )

        # Layer 3: Detect bare ProgramContext (no prefix) — known-bad pattern
        bare_ctx_matches = re.findall(r'\bProgramContext\b', final_code)
        if bare_ctx_matches:
            n = len(bare_ctx_matches)
            logger.warning(
                "[Gate B.8 post-check] %d bare ProgramContext reference(s) detected "
                "— should be prefixed (e.g., OrdinvProgramContext). "
                "The coercer will fix this, but the LLM should not emit it.",
                n,
            )
            drift_record['bare_program_context'] = n

        return drift_record

    # --- Task 8.1.b: _build_symbol_resolution_metrics ---

    def _build_symbol_resolution_metrics(self) -> None:
        """Aggregate symbol resolution metrics from TwoPhaseGenerator (R10.1–R10.3).

        Collects per-method metrics, computes duration percentiles, and
        assembles the top-level ``gate_b_symbol_resolution`` dict per the
        Design Section 9 Metrics Schema. Stores result as
        ``self._symbol_resolution_metrics``.
        """
        import math

        tpg = self.two_phase_generator
        if tpg is None:
            self._symbol_resolution_metrics = None
            return

        # Collect metrics from TwoPhaseGenerator
        sr_metrics = tpg.get_symbol_resolution_metrics()
        checker_metrics = sr_metrics.get("checker_metrics") or {}

        # Determine mode and advisory flag
        sr_cfg = self.config.get("generation", {}).get("symbol_resolution", {})
        mode = sr_cfg.get("severity", "warn")
        advisory = mode == "warn"

        # Per-method breakdown: the TwoPhaseGenerator is reused across methods
        # for a single program, so oscillation_state reflects the last method.
        # Build per_method list from oscillation history.
        osc_state = sr_metrics.get("oscillation_state") or {}
        history = osc_state.get("history", [])

        per_method: List[Dict[str, Any]] = []
        # Since TwoPhaseGenerator is shared across methods, we capture the
        # aggregate snapshot. Per-method granularity would require per-method
        # tracking in TwoPhaseGenerator (future enhancement).

        # Aggregate counters
        total_pre = sr_metrics.get("pre_correction_count", 0)
        total_post = sr_metrics.get("post_correction_count", 0)
        parse_failures = checker_metrics.get("parse_failure_count", 0)
        issues_by_kind = checker_metrics.get("issues_by_kind", {})

        # Count hallucinated symbols by kind
        hallucinated_repos = issues_by_kind.get("field_or_variable", 0)
        hallucinated_ctx = issues_by_kind.get("ctx_method", 0)
        hallucinated_repo_methods = issues_by_kind.get("repository_method", 0)

        # Oscillation / runaway events
        exit_reason = osc_state.get("exit_reason")
        oscillation_events = 1 if exit_reason == "set_equality" else 0
        runaway_events = 1 if exit_reason == "runaway_growth" else 0

        # Duration percentiles from checker samples
        samples = checker_metrics.get("check_duration_ms_samples", [])
        duration_stats = self._compute_duration_percentiles(samples)

        # Post-B.8 symbol drift (Task 6.2)
        drift_records = getattr(self, "_post_b8_drift_records", [])
        total_drift = sum(d.get("newly_introduced", 0) for d in drift_records)
        drift_methods = [
            d for d in drift_records if d.get("newly_introduced", 0) > 0
        ]

        self._symbol_resolution_metrics = {
            "mode": mode,
            "advisory": advisory,
            "methods_checked": len(samples),
            "parse_failure_count": parse_failures,
            "total_unresolved_pre_correction": total_pre,
            "total_unresolved_post_correction": total_post,
            "hallucinated_repos_caught": hallucinated_repos,
            "hallucinated_ctx_methods_caught": hallucinated_ctx,
            "hallucinated_repository_methods_caught": hallucinated_repo_methods,
            "oscillation_events": oscillation_events,
            "runaway_growth_events": runaway_events,
            "check_duration_ms": duration_stats,
            "per_method": per_method,
            "post_b8_symbol_drift": {
                "newly_introduced": total_drift,
                "methods": drift_methods,
            },
        }

    @staticmethod
    def _compute_duration_percentiles(
        samples: List[float],
    ) -> Dict[str, float]:
        """Compute p50, p95, p99, max from a list of duration samples."""
        if not samples:
            return {"p50": 0, "p95": 0, "p99": 0, "max": 0}

        import math

        sorted_s = sorted(samples)
        n = len(sorted_s)

        def _percentile(pct: float) -> float:
            idx = (pct / 100.0) * (n - 1)
            lo = int(math.floor(idx))
            hi = min(lo + 1, n - 1)
            frac = idx - lo
            return sorted_s[lo] + frac * (sorted_s[hi] - sorted_s[lo])

        return {
            "p50": round(_percentile(50), 1),
            "p95": round(_percentile(95), 1),
            "p99": round(_percentile(99), 1),
            "max": round(sorted_s[-1], 1),
        }

    def _select_exception_templates(self, statements: List[dict]) -> List[ExceptionTemplate]:
        """Analyse IR statements and return applicable ExceptionTemplates.

        Only returns templates for error-handling conditions actually present
        in the paragraph's IR — a paragraph with only AT END produces only
        ``CobolAtEndException``, not the full taxonomy.

        Task 6.1 — called from ``_generate_method_from_paragraph()`` before
        ``build_prompt()``.
        """
        templates: List[ExceptionTemplate] = []
        seen: set = set()

        for stmt in statements:
            stype = stmt.get("stype", "")
            data = stmt.get("data", {})

            # File I/O phrase handlers
            if data.get("at_end") or data.get("not_at_end"):
                if "AT END" not in seen:
                    seen.add("AT END")
                    templates.append(ExceptionTemplate(
                        cobol_condition="AT END",
                        exception_spec=TAXONOMY_SPECS["CobolAtEndException"],
                    ))

            if data.get("invalid_key") or data.get("not_invalid_key"):
                if "INVALID KEY" not in seen:
                    seen.add("INVALID KEY")
                    templates.append(ExceptionTemplate(
                        cobol_condition="INVALID KEY",
                        exception_spec=TAXONOMY_SPECS["CobolInvalidKeyException"],
                    ))

            # Arithmetic: ON SIZE ERROR
            if data.get("on_size_error") or data.get("size_error_handler"):
                if "ON SIZE ERROR" not in seen:
                    seen.add("ON SIZE ERROR")
                    templates.append(ExceptionTemplate(
                        cobol_condition="ON SIZE ERROR",
                        exception_spec=TAXONOMY_SPECS["CobolSizeOverflowException"],
                    ))

            # EXEC SQL
            if stype in ("EXEC_SQL", "SQL"):
                sql_ctx = data.get("sql_context") or stmt.get("sql_context")
                if sql_ctx and "SQL" not in seen:
                    seen.add("SQL")
                    templates.append(ExceptionTemplate(
                        cobol_condition="EXEC SQL",
                        exception_spec=TAXONOMY_SPECS["CobolSqlGenericException"],
                        template_type="SQL",
                        sql_context=sql_ctx,
                    ))

            # EXEC CICS
            if stype in ("EXEC_CICS", "CICS"):
                cics_ctx = data.get("cics_context") or stmt.get("cics_context")
                if cics_ctx and "CICS" not in seen:
                    seen.add("CICS")
                    has_resp2 = bool(
                        cics_ctx.get("resp2_field") if isinstance(cics_ctx, dict) else
                        getattr(cics_ctx, "resp2_field", None)
                    )
                    templates.append(ExceptionTemplate(
                        cobol_condition="EXEC CICS",
                        exception_spec=TAXONOMY_SPECS["CobolCicsGenericException"],
                        template_type="CICS",
                        cics_context=cics_ctx,
                        has_resp2=has_resp2,
                    ))

        return templates

    def _post_process_llm_code(self, method_code: str, variable_mapping: Dict[str, Any]) -> str:
        """
        Post-process LLM-generated code to fix common invalid method calls.
        
        The LLM sometimes generates code that uses methods that don't exist on the context,
        like ctx.isStop(), ctx.getScanner(), etc. This method fixes these patterns.
        """
        import re
        
        logger.info(f"[PostProcess] Entering _post_process_llm_code (code length: {len(method_code) if method_code else 0})")
        
        if not method_code:
            logger.warning("[PostProcess] Empty method code received")
            return method_code
        
        # Find the flag field dynamically from variable_mapping
        # Look for fields with names like WS-CONTINUE-FLAG, WS-STOP-FLAG, WS-EOF-FLAG, etc.
        flag_field = self._find_flag_field(variable_mapping)
        flag_getter = f"ctx.get{flag_field[0].upper()}{flag_field[1:]}()" if flag_field else "ctx.getWsContinueFlag()"
        
        # Fix ctx.isStop() -> check flag != "Y" (stop when continue flag is not Y)
        # Pattern: ctx.isStop() or !(ctx.isStop())
        stop_replacement = f'"N".equalsIgnoreCase({flag_getter} != null ? {flag_getter}.trim() : "N")'
        method_code = re.sub(
            r'ctx\.isStop\(\)',
            stop_replacement,
            method_code
        )
        
        # Fix ctx.isContinue() -> check flag == "Y"
        continue_replacement = f'"Y".equalsIgnoreCase({flag_getter} != null ? {flag_getter}.trim() : "")'
        method_code = re.sub(
            r'ctx\.isContinue\(\)',
            continue_replacement,
            method_code
        )
        
        # Fix ctx.getScanner() or ctx.getConsoleScanner() -> new Scanner(System.in)
        # Replace with a simple console read pattern
        method_code = re.sub(
            r'ctx\.getScanner\(\)\.nextLine\(\)',
            'new java.util.Scanner(System.in).nextLine()',
            method_code
        )
        method_code = re.sub(
            r'ctx\.getConsoleScanner\(\)\.nextLine\(\)',
            'new java.util.Scanner(System.in).nextLine()',
            method_code
        )
        
        # Fix WsCalcRecord usage - add import hint comment if WsCalcRecord is used
        # but the real fix is to use existing context fields instead
        # For now, replace ctx.getWsCalcRecord() with a pattern that uses individual fields
        if 'ctx.getWsCalcRecord()' in method_code or 'new WsCalcRecord()' in method_code:
            # Add a warning comment
            logger.warning("LLM generated code uses WsCalcRecord which may not exist. Consider using individual context fields.")
        
        # Fix COBOL substring syntax: ctx.getField(start:length)() -> ctx.getField().substring(start-1, start-1+length)
        # COBOL uses 1-based indexing, Java uses 0-based
        # Pattern matches: ctx.getFieldName(5:2)() or similar
        def fix_cobol_substring(match):
            getter = match.group(1)  # e.g., "ctx.getTransDate"
            start = int(match.group(2))  # e.g., 5 (1-based)
            length = int(match.group(3))  # e.g., 2
            # Convert to 0-based Java indexing
            java_start = start - 1
            java_end = java_start + length
            return f"{getter}().substring({java_start}, {java_end})"
        
        # Match patterns like ctx.getFieldName(5:2)() - note the trailing ()
        method_code = re.sub(
            r'(ctx\.get\w+)\((\d+):(\d+)\)\(\)',
            fix_cobol_substring,
            method_code
        )
        
        # Also match patterns without trailing () - ctx.getFieldName(5:2)
        method_code = re.sub(
            r'(ctx\.get\w+)\((\d+):(\d+)\)(?!\()',
            fix_cobol_substring,
            method_code
        )
        
        # PATTERN LIBRARY: Apply comprehensive pattern-based fixes first
        # This catches most LLM hallucinations and common mistakes
        pattern_library = get_pattern_library()
        original_code = method_code  # Keep original for logging
        method_code, pattern_fixes = pattern_library.apply_all_fixes(method_code)
        if pattern_fixes:
            logger.info(f"[PatternLibrary] Applied {len(pattern_fixes)} fixes")
            for fix in pattern_fixes[:5]:  # Log first 5
                logger.info(f"  - {fix.get('name', 'unknown')}: {fix.get('description', '')}")
            if len(pattern_fixes) > 5:
                logger.info(f"  ... and {len(pattern_fixes) - 5} more fixes")
        else:
            # Debug: log a snippet of the code to understand why no patterns matched
            snippet = method_code[:200] if method_code else "(empty)"
            logger.debug(f"[PatternLibrary] No patterns matched. Code snippet: {snippet}...")
        
        # Fix abbreviated method names - LLM often shortens method names
        # Map common abbreviations to full names based on variable mapping
        method_code = self._fix_abbreviated_method_names(method_code, variable_mapping)

        # Fix hallucinated COBOL date helper calls. The LLM sometimes emits
        # CobolFunction.integerOfDate(...) even though no such runtime helper
        # exists in the generated project.
        method_code = self._fix_integer_of_date_hallucination(method_code)
        
        # Fix type mismatches - LLM often uses wrong types (Integer vs Long, etc.)
        method_code = self._fix_type_mismatches(method_code, variable_mapping)
        
        # Fix nested method definitions - LLM sometimes generates helper methods inside method bodies
        # Java doesn't support nested methods, so we need to extract them or remove them
        method_code = self._fix_nested_method_definitions(method_code)
        
        # NEW ARCHITECTURE: Use Ground Truth Registry for validation and auto-correction
        method_code = self._validate_with_ground_truth(method_code)
        
        # Fix Integer.substring() calls - convert Integer/Long to String first
        method_code = self._fix_integer_substring(method_code, variable_mapping)
        
        # Fix entity method name mismatches (LLM often shortens entity getter names)
        method_code = self._fix_entity_method_names(method_code)
        
        # Fix variable name casing inconsistencies
        method_code = self._fix_variable_casing(method_code)
        
        # Fix context method hallucinations (LLM uses wrong method names)
        method_code = self._fix_context_method_hallucinations(method_code, variable_mapping)
        
        # Fix entity setter type coercion (Integer→String, Integer→BigDecimal, etc.)
        method_code = self._fix_entity_setter_type_coercion(method_code, variable_mapping)
        
        # Detect and neutralise hallucinated entity setters (fields that
        # don't exist in the entity catalog). Prevents hard compile failures
        # like `inventory.setLastUpdate(Instant.now())` when there's no
        # lastUpdate field in the Inventory entity.
        method_code = self._fix_hallucinated_entity_setters(method_code, variable_mapping)
        
        # Coerce complex setter arguments (ternaries, nested expressions)
        method_code = self._fix_complex_setter_arg_coercion(method_code, variable_mapping)
        
        # Coerce local variable declarations (int x = bigDecimalExpr, etc.)
        method_code = self._fix_local_var_decl_coercion(method_code, variable_mapping)

        # Coerce ProgramContext setter arguments after local declarations are
        # normalized so setter calls can reuse inferred local-variable types.
        method_code = self._fix_program_context_setter_type_coercion(method_code, variable_mapping)
        
        # Fix wrong-overload repository method calls (findById(String) -> findByXxx)
        method_code = self._fix_repository_method_calls(method_code, variable_mapping)
        
        # Fix substring results going to Integer setters
        method_code = self._fix_substring_to_integer_setter(method_code)
        
        # Fix try-catch variable scoping issues
        method_code = self._fix_try_catch_variable_scoping(method_code)
        
        # Fix PERFORM TODOs - replace "TODO: Missing paragraph implementation" with actual method calls
        method_code = self._fix_perform_todos(method_code)
        
        # Fix CICS RESP type mismatches - LLM sometimes uses String DFHRESP names for Integer fields
        method_code = self._fix_cics_resp_type_mismatch(method_code)
        
        # Fix undefined repository references - LLM sometimes hallucinates repository variables
        method_code = self._fix_undefined_repository_references(method_code)

        self._warn_if_unbalanced_java_delimiters(method_code)
        
        return method_code

    @staticmethod
    def _find_matching_paren_in_text(text: str, open_idx: int) -> int:
        """Return the closing ``)`` index for the ``(`` at ``open_idx``."""
        depth = 0
        i = open_idx
        in_str = False
        while i < len(text):
            c = text[i]
            if in_str:
                if c == '\\':
                    i += 2
                    continue
                if c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return -1

    @staticmethod
    def _build_integer_of_date_expression(date_expr: str) -> str:
        """Build a deterministic Java replacement for COBOL INTEGER-OF-DATE."""
        expr = (date_expr or "").strip() or "0"
        normalized = (
            'String.format("%08d", '
            f'Long.parseLong(String.valueOf({expr}).trim()))'
        )
        return (
            "((int) (java.time.LocalDate.parse("
            f"{normalized}, "
            "java.time.format.DateTimeFormatter.BASIC_ISO_DATE"
            ").toEpochDay() + 134775L))"
        )

    def _fix_integer_of_date_hallucination(self, method_code: str) -> str:
        """Rewrite hallucinated ``CobolFunction.integerOfDate(...)`` calls."""
        if not method_code or "CobolFunction.integerOfDate(" not in method_code:
            return method_code

        needle = "CobolFunction.integerOfDate("
        fixed_parts: List[str] = []
        cursor = 0
        replacements = 0

        while True:
            start = method_code.find(needle, cursor)
            if start < 0:
                fixed_parts.append(method_code[cursor:])
                break

            fixed_parts.append(method_code[cursor:start])
            open_paren = start + len("CobolFunction.integerOfDate")
            close_paren = self._find_matching_paren_in_text(method_code, open_paren)
            if close_paren < 0:
                fixed_parts.append(method_code[start:])
                break

            date_expr = method_code[open_paren + 1:close_paren]
            fixed_parts.append(self._build_integer_of_date_expression(date_expr))
            cursor = close_paren + 1
            replacements += 1

        fixed = "".join(fixed_parts)
        if replacements:
            logger.info(
                "[PostProcess] Replaced %d hallucinated CobolFunction.integerOfDate() call(s)",
                replacements,
            )
        return fixed
    
    # ------------------------------------------------------------------
    # CICS RESP type mismatch fixer
    # ------------------------------------------------------------------
    # Standard CICS DFHRESP integer codes
    _DFHRESP_CODES = {
        'NORMAL': '0', 'NOTFND': '13', 'NOTFOUND': '13',
        'IOERR': '70', 'INVREQ': '16', 'LENGERR': '22',
        'DUPKEY': '15', 'DUPREC': '14', 'NOSPACE': '18',
        'DISABLED': '84', 'PGMIDERR': '27', 'ENDFILE': '80',
        'ITEMERR': '26', 'QIDERR': '44', 'MAPFAIL': '36',
        'SYSIDERR': '53', 'ISCINVREQ': '51', 'ENQBUSY': '55',
        'ENVDEFERR': '56', 'ILLOGIC': '21', 'ERROR': '1',
    }

    def _fix_cics_resp_type_mismatch(self, method_code: str) -> str:
        """
        Fix CICS DFHRESP type mismatches in LLM-generated code.
        
        The LLM sometimes generates code that treats CICS response fields (Integer)
        as Strings, using string DFHRESP names like "NOTFND" instead of integer
        codes like 13.  Covers WsResp, WsResp2, WsEibresp, WsEibresp2 and any
        camelCase variant the LLM might produce (e.g. Resp, Eibresp).
        
        Fixes:
        1. ctx.setXxx("NOTFND") -> ctx.setXxx(Integer.valueOf(13))
        2. ctx.getXxx().trim().toUpperCase() -> String.valueOf(ctx.getXxx())
        3. "NORMAL".equals(variable) -> variable == 0
        4. variable.equals("NORMAL") -> variable == 0
        """
        if not method_code:
            return method_code

        import re
        fixes_applied = []

        # Regex fragment matching any CICS response setter/getter suffix
        _RESP_SUFFIX = r'(?:Ws)?(?:Eibresp2?|Resp2?)'

        # Pattern 1: ctx.setResp("DFHRESP_NAME") -> ctx.setResp(Integer.valueOf(CODE))
        for dfhresp_name, code in self._DFHRESP_CODES.items():
            pattern = rf'ctx\.set({_RESP_SUFFIX})\s*\(\s*"{dfhresp_name}"\s*\)'
            replacement = rf'ctx.set\1(Integer.valueOf({code}))'
            if re.search(pattern, method_code, re.IGNORECASE):
                method_code = re.sub(pattern, replacement, method_code, flags=re.IGNORECASE)
                fixes_applied.append(f'set*("{dfhresp_name}") -> set*({code})')

        # Pattern 2: ctx.getResp().trim().toUpperCase() -> String.valueOf(ctx.getResp())
        # Ternary form: final String x = ctx.getResp() != null ? ctx.getResp().trim()... : ""
        ternary_pattern = (
            rf'final\s+String\s+(\w+)\s*=\s*'
            rf'ctx\.get({_RESP_SUFFIX})\(\)\s*!=\s*null\s*\?\s*'
            rf'ctx\.get\2\(\)(?:\.trim\(\))?(?:\.toUpperCase\(\))?\s*'
            rf':\s*""'
        )
        if re.search(ternary_pattern, method_code, re.IGNORECASE):
            method_code = re.sub(
                ternary_pattern,
                lambda m: f'final int {m.group(1)} = ctx.get{m.group(2)}() != null ? ctx.get{m.group(2)}().intValue() : -1',
                method_code,
                flags=re.IGNORECASE,
            )
            fixes_applied.append('String resp = get*().trim()... -> int resp = get*().intValue()')

        # Standalone: ctx.getResp().trim() or .toUpperCase()
        standalone_pattern = rf'ctx\.get({_RESP_SUFFIX})\(\)\s*\.\s*(?:trim|toUpperCase|toLowerCase)\s*\(\s*\)'
        if re.search(standalone_pattern, method_code, re.IGNORECASE):
            method_code = re.sub(
                standalone_pattern,
                lambda m: f'String.valueOf(ctx.get{m.group(1)}())',
                method_code,
                flags=re.IGNORECASE,
            )
            fixes_applied.append('get*().trim() -> String.valueOf(get*())')

        # Pattern 3: "DFHRESP_NAME".equals(variable) -> variable == CODE
        for dfhresp_name, code in self._DFHRESP_CODES.items():
            eq_pattern = rf'"{dfhresp_name}"\s*\.\s*equals(?:IgnoreCase)?\s*\(\s*(\w+)\s*\)'
            if re.search(eq_pattern, method_code, re.IGNORECASE):
                method_code = re.sub(
                    eq_pattern,
                    rf'\1 == {code}',
                    method_code,
                    flags=re.IGNORECASE
                )
                fixes_applied.append(f'"{dfhresp_name}".equals(var) -> var == {code}')

        # Pattern 4: variable.equals("DFHRESP_NAME") -> variable == CODE
        for dfhresp_name, code in self._DFHRESP_CODES.items():
            eq_pattern = rf'(\w+)\s*\.\s*equals(?:IgnoreCase)?\s*\(\s*"{dfhresp_name}"\s*\)'
            if re.search(eq_pattern, method_code, re.IGNORECASE):
                method_code = re.sub(
                    eq_pattern,
                    rf'\1 == {code}',
                    method_code,
                    flags=re.IGNORECASE
                )
                fixes_applied.append(f'var.equals("{dfhresp_name}") -> var == {code}')

        if fixes_applied:
            logger.info(f"Fixed {len(fixes_applied)} CICS RESP type mismatches: {', '.join(fixes_applied)}")

        return method_code

    # ------------------------------------------------------------------
    # Undefined repository reference fixer
    # ------------------------------------------------------------------
    def _fix_undefined_repository_references(self, method_code: str) -> str:
        """
        Fix references to repository variables that aren't injected as service fields.
        
        The LLM sometimes hallucinates repository references like:
            customerRecordRepository.save(customerRecord);
        when no such repository is available. This causes 'cannot find symbol' errors.
        
        Prefer a throwing stub (ISSUE-06) so missing persistence fails loudly in tests
        instead of silently dropping logic.
        
        When the replaced line is an assignment (e.g.
        ``Optional<Inventory> inventoryOpt = inventoryRepository.findById(id);``),
        all downstream lines that reference the assigned variable — and any
        variables transitively assigned from it — are also commented out so that
        the method remains compilable.
        """
        if not method_code:
            return method_code

        import re
        available = getattr(self, '_available_repo_variables', set())

        fixes_applied = []
        lines = method_code.split('\n')
        # Track variables whose definitions were removed so we can
        # comment out their downstream dependents.
        poisoned_vars: set = set()

        for i, line in enumerate(lines):
            stripped = line.strip()
            # Skip blank lines, comments, and already-commented lines
            if not stripped or stripped.startswith('//') or stripped.startswith('/*'):
                continue

            # ── Phase A: comment out lines that use a poisoned variable ──
            if poisoned_vars:
                refs_poisoned = any(
                    re.search(rf'\b{re.escape(v)}\b', stripped)
                    for v in poisoned_vars
                )
                if refs_poisoned:
                    # If this line assigns to a new variable, poison it too
                    assign_m = re.match(
                        r'(?:final\s+)?(?:[\w<>\[\]]+)\s+(\w+)\s*=', stripped
                    )
                    if assign_m:
                        poisoned_vars.add(assign_m.group(1))
                    indent = line[:len(line) - len(line.lstrip())]
                    lines[i] = f'{indent}// stub-removed (depends on unwired repo): {stripped}'
                    fixes_applied.append(f'dependent line {i+1}')
                    continue

            # ── Phase B: detect undefined repository calls ──
            repo_matches = re.findall(r'\b(\w+Repository)\b', stripped)
            if not repo_matches:
                continue

            for repo_ref in repo_matches:
                # Convert class name to field name (PascalCase -> camelCase)
                field_name = repo_ref[0].lower() + repo_ref[1:]

                # Check if this repo is in the available set
                if field_name not in available and repo_ref not in available:
                    # Check if it's a local variable declaration (not a hallucinated field reference)
                    if re.search(rf'\b(?:final\s+)?{re.escape(repo_ref)}\s+\w+\s*=', stripped):
                        continue  # It's a local variable declaration, skip

                    # Check if the reference is a method call on the repo variable
                    if re.search(rf'\b{re.escape(field_name)}\.\w+\(', stripped):
                        # If this line assigns to a variable, poison it
                        assign_m = re.match(
                            r'(?:final\s+)?(?:[\w<>\[\]]+)\s+(\w+)\s*=', stripped
                        )
                        if assign_m:
                            poisoned_vars.add(assign_m.group(1))

                        indent = line[:len(line) - len(line.lstrip())]
                        esc = stripped.replace('"', '\\"')
                        lines[i] = (
                            f'{indent}throw new UnsupportedOperationException('
                            f'"Generated stub: {field_name} not wired — was: {esc}");'
                        )
                        fixes_applied.append(f'{field_name}.method() on line {i+1}')
                        # Handle fluent-chain continuations on immediately following lines
                        j = i + 1
                        while j < len(lines) and stripped.rstrip().endswith(
                            (')', '.stream()', '.filter(', '.map(')
                        ):
                            next_stripped = lines[j].strip()
                            if not next_stripped or next_stripped.startswith('//'):
                                break
                            if next_stripped.startswith('.'):
                                cont_indent = lines[j][:len(lines[j]) - len(lines[j].lstrip())]
                                lines[j] = f'{cont_indent}// stripped continuation: {next_stripped}'
                                fixes_applied.append(f'line {j+1} continuation')
                            if ';' in next_stripped:
                                break
                            j += 1
                        break

        if fixes_applied:
            logger.info(
                f"Replaced {len(fixes_applied)} undefined repository reference(s) with "
                f"UnsupportedOperationException: "
                f"{', '.join(fixes_applied[:5])}{'...' if len(fixes_applied) > 5 else ''}"
            )
            method_code = '\n'.join(lines)

        return method_code

    def _warn_if_unbalanced_java_delimiters(self, code: str) -> None:
        """ISSUE-03: cheap sanity check after LLM merge — log if delimiters look wrong."""
        if not code or not code.strip():
            return
        op, cp = code.count('('), code.count(')')
        ob, cb = code.count('{'), code.count('}')
        if op != cp or ob != cb:
            logger.warning(
                "[PostProcess] Unbalanced Java delimiters after LLM merge: "
                "(%d vs %d) {%d vs %d}",
                op, cp, ob, cb,
            )

    def _fix_perform_todos(self, method_code: str) -> str:
        """
        Fix TODO comments for missing paragraph implementations.
        
        The LLM sometimes generates:
            // PERFORM 1000-INITIALIZE
            // TODO: Missing paragraph implementation: 1000-INITIALIZE
        
        Instead of:
            // PERFORM 1000-INITIALIZE
            initialize(ctx);
        
        This method converts paragraph names to method calls.
        """
        import re
        
        if not method_code:
            return method_code
        
        # Pattern to match TODO comments for missing paragraphs
        # Matches: // TODO: Missing paragraph implementation: XXXX-PARAGRAPH-NAME
        todo_pattern = r'//\s*TODO:\s*Missing paragraph implementation:\s*([A-Z0-9]+-[A-Z0-9-]+)'
        
        def paragraph_to_method_call(match):
            paragraph_name = match.group(1)  # e.g., "1000-INITIALIZE", "3000-FINALIZE"
            # Bug 7: Use NamingUtils to get doFinalize for 3000-FINALIZE (avoid Object override)
            method_name = NamingUtils.paragraph_to_method_name(paragraph_name)
            return f'{method_name}(ctx);'
        
        # Replace all TODO comments with method calls
        fixed_code = re.sub(todo_pattern, paragraph_to_method_call, method_code)
        
        # Log if any fixes were made
        if fixed_code != method_code:
            import re as regex_module
            count = len(regex_module.findall(todo_pattern, method_code))
            logger.info(f"[PostProcess] Fixed {count} PERFORM TODO(s) with actual method calls")
        
        return fixed_code
    
    def _fix_try_catch_variable_scoping(self, method_code: str) -> str:
        """
        Fix variables declared inside try block but used in catch block.
        
        The LLM sometimes declares a variable inside try {} and then uses it
        in catch {}, which causes a compilation error because the variable is
        out of scope. This method detects this pattern and moves the declaration
        before the try block.
        
        Example:
            try {
                String trimmedId = ctx.getHcustid().trim();  // Declared here
                ...
            } catch (Exception ex) {
                throw new Exception("Failed for " + trimmedId);  // Error! Out of scope
            }
        
        Fixed:
            String trimmedId = ctx.getHcustid() != null ? ctx.getHcustid().trim() : null;  // Moved before try
            try {
                ...
            } catch (Exception ex) {
                throw new Exception("Failed for " + trimmedId);  // Now in scope
            }
        """
        import re
        
        # Find try-catch blocks
        try_catch_pattern = r'(\s*)(try\s*\{)([\s\S]*?)(\}\s*catch\s*\([^)]+\)\s*\{)([\s\S]*?)(\})'
        
        def fix_scoping(match):
            indent = match.group(1)
            try_start = match.group(2)
            try_body = match.group(3)
            catch_start = match.group(4)
            catch_body = match.group(5)
            catch_end = match.group(6)
            
            # Find variable declarations in try body
            var_pattern = r'^\s*((?:String|Integer|Long|BigDecimal|int|long|double|boolean)\s+(\w+)\s*=\s*([^;]+);)'
            
            declarations_to_move = []
            new_try_body = try_body
            
            for var_match in re.finditer(var_pattern, try_body, re.MULTILINE):
                full_decl = var_match.group(1)
                var_name = var_match.group(2)
                var_init = var_match.group(3)
                
                # Check if this variable is used in catch block
                if re.search(r'\b' + re.escape(var_name) + r'\b', catch_body):
                    logger.info(f"[TryCatchScopeFix] Moving variable '{var_name}' before try block")
                    declarations_to_move.append((full_decl, var_name, var_init))
                    # Remove from try body (replace with just the assignment if we keep the var)
                    new_try_body = new_try_body.replace(full_decl, f'// {var_name} moved before try', 1)
            
            if not declarations_to_move:
                return match.group(0)  # No changes needed
            
            # Build the moved declarations
            moved_decls = []
            for full_decl, var_name, var_init in declarations_to_move:
                # Add null safety if it's a method call
                if 'ctx.get' in var_init and '.trim()' in var_init:
                    # Handle trim() on possibly null value
                    getter = re.search(r'(ctx\.get\w+\(\))', var_init).group(1) if re.search(r'(ctx\.get\w+\(\))', var_init) else var_init
                    safe_init = f'{getter} != null ? {var_init} : null'
                    moved_decls.append(f'{indent}    String {var_name} = {safe_init};')
                else:
                    moved_decls.append(f'{indent}    {full_decl}')
            
            # Reconstruct the code
            moved_section = '\n'.join(moved_decls) + '\n'
            result = f'{indent}{moved_section}{indent}{try_start}{new_try_body}{catch_start}{catch_body}{catch_end}'
            return result
        
        # Apply the fix
        fixed_code = re.sub(try_catch_pattern, fix_scoping, method_code)
        
        return fixed_code
    
    def _fix_context_method_hallucinations(self, method_code: str, variable_mapping: Dict[str, Any] = None) -> str:
        """
        Fix common LLM hallucinations where wrong context methods are used.

        IR-driven approach: builds the set of legitimate getter/setter names
        from *variable_mapping* so the logic works for any COBOL program.

        Covers:
        - getter called with arguments  → setter
        - BigDecimal.zero               → BigDecimal.ZERO
        - setter used as a value        → getter
        - ctx.isXxx() boolean helpers   → flag field comparison
        - file gateway / file handle references → TODO comment
        - record-level composite accessors → TODO comment
        - strict contract enforcement: any ctx.getXxx()/setXxx() not in
          the legitimate set is flagged and best-effort replaced
        """
        if not method_code:
            return method_code

        import re

        fixes_applied: List[str] = []

        # ------------------------------------------------------------------
        # 1. Build the set of legitimate ctx method names from variable_mapping
        # ------------------------------------------------------------------
        legitimate_getters: set = set()   # e.g. {'getWorkTransDate', 'getWsContinueFlag'}
        legitimate_setters: set = set()   # e.g. {'setWorkTransDate', 'setWsContinueFlag'}
        java_name_to_type: Dict[str, str] = {} # e.g. {'workTransDate': 'Integer'}
        # Map lowercased field suffix → (pascal getter name, java type)
        _getter_by_lower: Dict[str, str] = {}
        # Map COBOL name fragments → java field for fuzzy matching
        _cobol_to_java: Dict[str, str] = {}

        if variable_mapping:
            for cobol_name, var_info in variable_mapping.items():
                if not isinstance(var_info, dict):
                    continue
                java_name = var_info.get('java_name', '')
                if not java_name:
                    continue
                pascal = java_name[0].upper() + java_name[1:]
                legitimate_getters.add(f'get{pascal}')
                legitimate_setters.add(f'set{pascal}')
                java_name_to_type[java_name] = var_info.get('type', 'String')
                _getter_by_lower[pascal.lower()] = f'get{pascal}'
                # Index COBOL name fragments for fuzzy matching
                # e.g. OS-CUSTOMER-ID → ['os', 'customer', 'id']
                for part in cobol_name.replace('-', ' ').lower().split():
                    if len(part) > 2:
                        _cobol_to_java.setdefault(part, java_name)

        # Well-known framework methods that are always valid regardless of mapping
        _FRAMEWORK_METHODS = {
            'getCurrentDate', 'setCurrentDate',
            'getCurrentTime', 'setCurrentTime',
            'getSqlCode', 'setSqlCode',
            'getSqlerrmc', 'setSqlerrmc',
        }

        all_legitimate = legitimate_getters | legitimate_setters | _FRAMEWORK_METHODS

        # ------------------------------------------------------------------
        # 2. Fix ctx.isXxx() boolean helpers → flag field comparison
        #    LLM loves to invent ctx.isEndOfFile(), ctx.isStop(), etc.
        #    These don't exist on @Data DTOs. Replace with flag comparison.
        # ------------------------------------------------------------------
        def _fix_is_method(m: re.Match) -> str:
            method_name = m.group(1)  # e.g. 'isEndOfFile'
            # Try to find the corresponding flag field
            # isEndOfFile → look for fields containing 'eof' or 'endOfFile'
            suffix_lower = method_name[2:].lower()  # 'endoffile'
            # Search for a matching flag field
            best_flag = None
            for _cobol, info in (variable_mapping or {}).items():
                if not isinstance(info, dict):
                    continue
                jname = info.get('java_name', '').lower()
                jtype = info.get('type', '')
                # Match by suffix containment
                if suffix_lower in jname or jname in suffix_lower:
                    best_flag = info
                    break
                # Match by keyword overlap (eof, stop, continue, flag)
                for kw in ['eof', 'stop', 'continue', 'flag', 'end']:
                    if kw in suffix_lower and kw in jname:
                        best_flag = info
                        break
                if best_flag:
                    break
            if best_flag:
                pascal = best_flag['java_name'][0].upper() + best_flag['java_name'][1:]
                replacement = f'"Y".equals(ctx.get{pascal}())'
                fixes_applied.append(f"ctx.{method_name}() -> {replacement}")
                return replacement
            # No match found — replace with a TODO so it compiles (returns false)
            fixes_applied.append(f"ctx.{method_name}() -> false /* TODO: no matching flag field */")
            return f'false /* TODO: ctx.{method_name}() does not exist — find the flag field */'

        method_code = re.sub(
            r'ctx\.(is[A-Z]\w*)\s*\(\s*\)',
            _fix_is_method,
            method_code,
        )

        # ------------------------------------------------------------------
        # 3. Fix file gateway / file handle references
        #    LLM invents: orderFileGateway, validOrderFileGateway, etc.
        #    Also: ctx.setOrderFileReader(x), ctx.openXxxForInput(), etc.
        # ------------------------------------------------------------------
        # Remove lines that reference *FileGateway variables (they don't exist)
        gateway_pattern = r'^[ \t]*.*\b\w+File(?:Gateway|Reader|Writer)\b.*$'
        gateway_matches = list(re.finditer(gateway_pattern, method_code, re.MULTILINE))
        for gm in reversed(gateway_matches):
            line = gm.group(0).strip()
            # Replace with a TODO comment so the method still compiles
            indent = re.match(r'^(\s*)', gm.group(0)).group(1)
            replacement = f'{indent}// TODO: File I/O converted to repository pattern — {line.strip()[:60]}'
            method_code = method_code[:gm.start()] + replacement + method_code[gm.end():]
            fixes_applied.append(f"Removed file gateway reference: {line.strip()[:40]}...")

        # Fix ctx.openXxxForInput/Output, ctx.setXxxFileReader/Writer
        method_code = re.sub(
            r'ctx\.(open\w+For(?:Input|Output)|set\w+File(?:Reader|Writer))\s*\([^)]*\)\s*;?',
            lambda m: f'// TODO: {m.group(0).strip()} — file I/O is handled by repository',
            method_code,
        )

        # ------------------------------------------------------------------
        # 4. Generic structural fix: getter called WITH arguments → setter
        # ------------------------------------------------------------------
        def _fix_getter_with_arg(m: re.Match) -> str:
            method_name = m.group(1)
            args = m.group(2)
            setter_name = 'set' + method_name[3:]
            fixes_applied.append(f"ctx.{method_name}(arg) -> ctx.{setter_name}(arg)")
            return f'ctx.{setter_name}({args});'

        method_code = re.sub(
            r'ctx\.(get[A-Z]\w*)\s*\(([^)]+)\)\s*;',
            _fix_getter_with_arg,
            method_code,
        )

        # ------------------------------------------------------------------
        # 5. Generic structural fix: setter used as a VALUE → getter
        # ------------------------------------------------------------------
        def _fix_setter_as_value(m: re.Match) -> str:
            prefix = m.group(1)
            method_name = m.group(2)
            getter_name = 'get' + method_name[3:]
            fixes_applied.append(f"ctx.{method_name}() as value -> ctx.{getter_name}()")
            return f'{prefix}ctx.{getter_name}()'

        method_code = re.sub(
            r'([=(,]\s*)ctx\.(set[A-Z]\w*)\s*\(\s*\)',
            _fix_setter_as_value,
            method_code,
        )

        # ------------------------------------------------------------------
        # 6. IR-driven: replace hallucinated ctx method calls with the
        #    closest legitimate name (enhanced fuzzy matching).
        # ------------------------------------------------------------------
        if all_legitimate:
            def _find_closest(hallucinated: str) -> Optional[str]:
                """Find the closest legitimate method name."""
                prefix = hallucinated[:3]  # 'get' or 'set'
                field_part = hallucinated[3:]
                field_lower = field_part.lower()

                # a) Case-insensitive exact match
                for legit in all_legitimate:
                    if legit.lower() == hallucinated.lower():
                        return legit

                # b) Suffix containment: 'getTransAmount' → 'getWorkTransAmount'
                for legit in all_legitimate:
                    if legit.startswith(prefix):
                        legit_suffix = legit[3:].lower()
                        if field_lower and legit_suffix.endswith(field_lower):
                            return legit

                # c) Prefix containment: 'getOrdCustomerId' → 'getOsCustomerId'
                #    Match by longest common subsequence of COBOL name fragments
                best_match = None
                best_score = 0
                for legit in all_legitimate:
                    if not legit.startswith(prefix):
                        continue
                    legit_lower = legit[3:].lower()
                    # Score by shared character bigrams
                    hall_bigrams = {field_lower[i:i+2] for i in range(len(field_lower)-1)}
                    legit_bigrams = {legit_lower[i:i+2] for i in range(len(legit_lower)-1)}
                    if not hall_bigrams or not legit_bigrams:
                        continue
                    overlap = len(hall_bigrams & legit_bigrams)
                    score = overlap / max(len(hall_bigrams), len(legit_bigrams))
                    if score > best_score and score >= 0.4:
                        best_score = score
                        best_match = legit

                return best_match

            def _replace_hallucinated(m: re.Match) -> str:
                method_name = m.group(1)
                rest = m.group(2)
                if method_name in all_legitimate:
                    return m.group(0)  # legitimate — leave alone
                replacement = _find_closest(method_name)
                if replacement:
                    fixes_applied.append(f"ctx.{method_name} -> ctx.{replacement}")
                    return f'ctx.{replacement}{rest}'
                # No match — log but leave for now (will be caught by contract validator)
                return m.group(0)

            method_code = re.sub(
                r'ctx\.((?:get|set)[A-Z]\w*)(\s*\([^()]*\))',
                _replace_hallucinated,
                method_code,
            )

        # ------------------------------------------------------------------
        # 7. Date/Time inference
        # ------------------------------------------------------------------
        date_setter_pattern = r'ctx\.(set[A-Z]\w*)\s*\(([^;]*(?:Year|Month|Day|getYear|getMonth|getDayOfMonth)[^;]*)\)\s*;'
        for m in re.finditer(date_setter_pattern, method_code):
            setter_name = m.group(1)
            if setter_name not in ('setCurrentDate',) and setter_name not in legitimate_setters:
                method_code = method_code.replace(m.group(0), f'ctx.setCurrentDate({m.group(2)});')
                fixes_applied.append(f"ctx.{setter_name}(date_expr) -> ctx.setCurrentDate(...)")

        time_setter_pattern = r'ctx\.(set[A-Z]\w*)\s*\(([^;]*(?:Hour|Minute|Second|getHour|getMinute|getSecond)[^;]*)\)\s*;'
        for m in re.finditer(time_setter_pattern, method_code):
            setter_name = m.group(1)
            if setter_name not in ('setCurrentTime',) and setter_name not in legitimate_setters:
                method_code = method_code.replace(m.group(0), f'ctx.setCurrentTime({m.group(2)});')
                fixes_applied.append(f"ctx.{setter_name}(time_expr) -> ctx.setCurrentTime(...)")

        # ------------------------------------------------------------------
        # 8. BigDecimal.zero -> BigDecimal.ZERO
        # ------------------------------------------------------------------
        if re.search(r'BigDecimal\.zero\b', method_code):
            method_code = re.sub(r'BigDecimal\.zero\b', 'BigDecimal.ZERO', method_code)
            fixes_applied.append("BigDecimal.zero -> BigDecimal.ZERO")

        # ------------------------------------------------------------------
        # 9. STRICT CONTRACT ENFORCEMENT: Flag remaining violations
        #    Any ctx.getXxx()/setXxx() still not in the legitimate set
        #    gets a // FIXME comment appended so Gate D can target it.
        # ------------------------------------------------------------------
        if all_legitimate:
            remaining_violations = []
            for m in re.finditer(r'ctx\.((?:get|set)[A-Z]\w*)\s*\(', method_code):
                method_name = m.group(1)
                if method_name not in all_legitimate:
                    remaining_violations.append(method_name)
            if remaining_violations:
                unique_violations = sorted(set(remaining_violations))
                logger.warning(
                    f"[Contract] {len(unique_violations)} unresolved hallucinated ctx methods: "
                    f"{', '.join(unique_violations)}"
                )
                fixes_applied.append(
                    f"Contract violations logged: {', '.join(unique_violations[:5])}"
                )

        if fixes_applied:
            logger.info(f"Fixed {len(fixes_applied)} context method hallucinations: {', '.join(fixes_applied)}")

        return method_code

    
    def _fix_entity_setter_type_coercion(
        self, method_code: str, variable_mapping: dict = None,
    ) -> str:
        """Fix type mismatches between entity setters and ProgramContext getters.

        When the LLM writes ``entity.setXxx(ctx.getYyy())``, the entity field
        type may differ from the ProgramContext field type. This method detects
        such patterns and wraps with the appropriate Java conversion.
        """
        if not method_code or not variable_mapping:
            return method_code

        import re

        # Build ProgramContext getter → Java type lookup
        ctx_getter_types: dict = {}
        for _cobol_name, var_info in variable_mapping.items():
            if not isinstance(var_info, dict):
                continue
            java_name = var_info.get('java_name', '')
            java_type = self._normalize_java_type(var_info.get('type', 'String'))
            if java_name:
                pascal = java_name[0].upper() + java_name[1:]
                ctx_getter_types[f'get{pascal}'] = java_type

        # Add framework getters
        ctx_getter_types['getSqlCode'] = 'Integer'
        ctx_getter_types['getSqlerrmc'] = 'String'

        # Build entity field type lookup from entity_field_catalog
        entity_setter_types: dict = {}
        catalog = getattr(self, '_entity_field_catalog', None) or []
        for block in catalog:
            if not isinstance(block, dict):
                continue
            for f in (block.get('fields') or []):
                if not isinstance(f, dict):
                    continue
                jn = f.get('java_name') or f.get('name') or ''
                jt = self._normalize_java_type(f.get('java_type') or 'String')
                if jn:
                    pascal = jn[0].upper() + jn[1:]
                    entity_setter_types[f'set{pascal}'] = jt

        if not entity_setter_types:
            return method_code

        fixes_applied = []

        def _fix_setter(m: re.Match) -> str:
            full_match = m.group(0)
            entity_setter = m.group(1)
            ctx_getter = m.group(2)
            inner_expr = m.group(3)

            target_type = entity_setter_types.get(entity_setter)
            source_type = ctx_getter_types.get(ctx_getter)

            if not target_type or not source_type:
                return full_match
            if target_type == source_type:
                return full_match

            key = f'{source_type}->{target_type}'
            wrappers = {
                'Integer->String': f'String.valueOf({inner_expr})',
                'Integer->BigDecimal': f'java.math.BigDecimal.valueOf({inner_expr})',
                'Integer->Long': f'Long.valueOf({inner_expr})',
                'Long->String': f'String.valueOf({inner_expr})',
                'Long->BigDecimal': f'java.math.BigDecimal.valueOf({inner_expr})',
                'Long->Integer': f'{inner_expr}.intValue()',
                'String->Integer': f'Integer.valueOf({inner_expr})',
                'String->Long': f'Long.valueOf({inner_expr})',
                'String->BigDecimal': f'new java.math.BigDecimal({inner_expr})',
                'BigDecimal->Integer': f'{inner_expr}.intValue()',
                'BigDecimal->Long': f'{inner_expr}.longValue()',
                'BigDecimal->String': f'{inner_expr}.toPlainString()',
            }
            wrapper = wrappers.get(key)
            if wrapper:
                fixes_applied.append(f'{entity_setter}({ctx_getter}): {key}')
                return full_match.replace(inner_expr, wrapper)
            return full_match

        method_code = re.sub(
            r'\w+\.(set[A-Z]\w*)\((ctx\.(get[A-Z]\w*)\(\))\)',
            _fix_setter,
            method_code,
        )

        if fixes_applied:
            logger.info(
                "Fixed %d entity setter type coercion(s): %s",
                len(fixes_applied), ', '.join(fixes_applied),
            )

        return method_code

    def _fix_hallucinated_entity_setters(
        self, method_code: str, variable_mapping: dict = None,
    ) -> str:
        """Neutralise entity setter calls for fields that don't exist in the entity catalog.

        Only acts on variables whose type is confirmed to be an entity (from
        the entity catalog). Ignores unknown variables, builders, DTOs, etc.
        Comments out the entire statement (including the variable prefix) to
        avoid orphaned dots producing syntax errors.
        """
        if not method_code:
            return method_code

        import re

        # Build lookup: {entity_class_lower: set(setter_names)}
        entity_setters_by_class: dict = {}
        catalog = getattr(self, '_entity_field_catalog', None) or []
        for block in catalog:
            if not isinstance(block, dict):
                continue
            entity_class = (block.get('entity_class') or '').strip()
            if not entity_class:
                continue
            setters: set = set()
            for f in (block.get('fields') or []):
                if not isinstance(f, dict):
                    continue
                jn = f.get('java_name') or f.get('name') or ''
                if jn:
                    pascal = jn[0].upper() + jn[1:]
                    setters.add(f'set{pascal}')
            entity_setters_by_class[entity_class.lower()] = setters

        if not entity_setters_by_class:
            return method_code

        # Step 1: find variables whose declared type is an entity
        var_to_entity: dict = {}
        decl_pattern = re.compile(r'\b(?:final\s+)?([A-Z]\w*)\s+(\w+)\s*=')
        for m in decl_pattern.finditer(method_code):
            type_name = m.group(1)
            var_name = m.group(2)
            if type_name.lower() in entity_setters_by_class:
                var_to_entity[var_name] = type_name.lower()

        if not var_to_entity:
            return method_code

        fixes_applied: list = []

        # Step 2: for each entity var, scan for setter calls
        for var_name, entity_class in var_to_entity.items():
            known_setters = entity_setters_by_class.get(entity_class, set())
            if not known_setters:
                continue

            pattern = re.compile(
                rf'\b{re.escape(var_name)}\.(set[A-Z]\w*)\s*\([^;]*\)\s*;'
            )

            def _check(m: re.Match, _setters=known_setters, _var=var_name) -> str:
                full_match = m.group(0)
                setter_name = m.group(1)
                if setter_name in _setters:
                    return full_match
                fixes_applied.append(f'{_var}.{setter_name}')
                return f'// TODO: [HALLUCINATED SETTER] {full_match}'

            method_code = pattern.sub(_check, method_code)

        if fixes_applied:
            logger.warning(
                "[HallucinatedSetter] Neutralised %d non-existent entity setter(s): %s",
                len(fixes_applied), '; '.join(fixes_applied),
            )

        return method_code

    def _fix_complex_setter_arg_coercion(
        self, method_code: str, variable_mapping: dict = None,
    ) -> str:
        """Coerce type mismatches in entity-setter arguments when the argument
        is a complex expression (ternary, arithmetic, nested call).

        Handles patterns the simple regex-based coercer misses:
        - ``entity.setXxx(cond ? a : b)`` — coerce both branches
        - ``entity.setXxx(literal_or_unknown_expr)`` — defensive coercion
        """
        if not method_code:
            return method_code

        import re

        # Build (entity_lower, setter_name) -> target_type lookup
        entity_setter_types: dict = {}
        catalog = getattr(self, '_entity_field_catalog', None) or []
        known_entities: set = set()
        for block in catalog:
            if not isinstance(block, dict):
                continue
            ec = (block.get('entity_class') or '').strip()
            if not ec:
                continue
            known_entities.add(ec.lower())
            for f in (block.get('fields') or []):
                if not isinstance(f, dict):
                    continue
                jn = f.get('java_name') or f.get('name') or ''
                jt = self._normalize_java_type((f.get('java_type') or 'String').strip())
                if jn:
                    pascal = jn[0].upper() + jn[1:]
                    entity_setter_types[(ec.lower(), f'set{pascal}')] = jt

        if not entity_setter_types:
            return method_code

        # Find entity variables in scope
        var_to_entity: dict = {}
        decl_re = re.compile(r'\b(?:final\s+)?([A-Z]\w*)\s+(\w+)\s*=')
        for m in decl_re.finditer(method_code):
            if m.group(1).lower() in known_entities:
                var_to_entity[m.group(2)] = m.group(1).lower()

        if not var_to_entity:
            return method_code

        # Build ctx.getXxx() → java_type lookup
        ctx_getter_types: dict = {}
        for _cobol, vi in (variable_mapping or {}).items():
            if isinstance(vi, dict):
                jn = vi.get('java_name', '')
                jt = self._normalize_java_type(vi.get('type', 'String'))
                if jn:
                    pascal = jn[0].upper() + jn[1:]
                    ctx_getter_types[f'get{pascal}'] = jt

        fixes_applied: list = []

        def _infer_expr_type(expr: str):
            expr = expr.strip()
            if re.match(r'^-?\d+$', expr):
                return 'Integer'
            if re.match(r'^-?\d+[lL]$', expr):
                return 'Long'
            if expr.startswith('"'):
                return 'String'
            if expr == 'null':
                return None
            m = re.match(r'^ctx\.(get\w+)\(\)\s*$', expr)
            if m and m.group(1) in ctx_getter_types:
                return ctx_getter_types[m.group(1)]
            if 'BigDecimal' in expr:
                return 'BigDecimal'
            m = re.match(r'^(Integer|Long|String|BigDecimal)\.(?:valueOf|parseInt|parseLong)', expr)
            if m:
                return m.group(1)
            return None

        def _coerce(expr: str, target_type: str) -> str:
            expr_s = expr.strip()
            source = _infer_expr_type(expr_s)
            if source == target_type:
                return expr
            key = f'{source}->{target_type}' if source else None
            wrappers = {
                'Integer->String': f'String.valueOf({expr_s})',
                'Integer->BigDecimal': f'java.math.BigDecimal.valueOf({expr_s})',
                'Integer->Long': f'Long.valueOf({expr_s})',
                'Long->String': f'String.valueOf({expr_s})',
                'Long->BigDecimal': f'java.math.BigDecimal.valueOf({expr_s})',
                'Long->Integer': f'({expr_s}).intValue()',
                'String->Integer': f'Integer.valueOf({expr_s})',
                'String->Long': f'Long.valueOf({expr_s})',
                'String->BigDecimal': f'new java.math.BigDecimal({expr_s})',
                'BigDecimal->Integer': f'({expr_s}).intValue()',
                'BigDecimal->Long': f'({expr_s}).longValue()',
                'BigDecimal->String': f'String.valueOf({expr_s})',
            }
            w = wrappers.get(key) if key else None
            if w:
                return w
            # Unknown source — defensive coercion by target
            if target_type == 'BigDecimal':
                return f'new java.math.BigDecimal(String.valueOf({expr_s}))'
            if target_type == 'Integer':
                return f'Integer.valueOf(String.valueOf({expr_s}))'
            if target_type == 'Long':
                return f'Long.valueOf(String.valueOf({expr_s}))'
            if target_type == 'String':
                return f'String.valueOf({expr_s})'
            return expr

        def _find_matching_paren(text: str, open_idx: int) -> int:
            depth = 0
            i = open_idx
            in_str = False
            while i < len(text):
                c = text[i]
                if in_str:
                    if c == '\\':
                        i += 2
                        continue
                    if c == '"':
                        in_str = False
                elif c == '"':
                    in_str = True
                elif c == '(':
                    depth += 1
                elif c == ')':
                    depth -= 1
                    if depth == 0:
                        return i
                i += 1
            return -1

        def _split_ternary(arg: str):
            depth = 0
            q_pos = -1
            in_str = False
            for i, c in enumerate(arg):
                if in_str:
                    if c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c in ('(', '['):
                    depth += 1
                elif c in (')', ']'):
                    depth -= 1
                elif c == '?' and depth == 0:
                    q_pos = i
                    break
            if q_pos < 0:
                return None
            depth = 0
            q_depth = 0
            c_pos = -1
            in_str = False
            for i in range(q_pos + 1, len(arg)):
                c = arg[i]
                if in_str:
                    if c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c in ('(', '['):
                    depth += 1
                elif c in (')', ']'):
                    depth -= 1
                elif c == '?' and depth == 0:
                    q_depth += 1
                elif c == ':' and depth == 0:
                    if q_depth == 0:
                        c_pos = i
                        break
                    q_depth -= 1
            if c_pos < 0:
                return None
            return (arg[:q_pos].strip(), arg[q_pos+1:c_pos].strip(), arg[c_pos+1:].strip())

        # Scan for entity setter calls and rewrite
        setter_re = re.compile(r'\b(\w+)\.(set[A-Z]\w*)\s*\(')
        parts: list = []
        last_end = 0
        for m in setter_re.finditer(method_code):
            var_name = m.group(1)
            setter_name = m.group(2)
            entity = var_to_entity.get(var_name)
            if not entity:
                continue
            target_type = entity_setter_types.get((entity, setter_name))
            if not target_type:
                continue
            open_paren = m.end() - 1
            close_paren = _find_matching_paren(method_code, open_paren)
            if close_paren < 0:
                continue
            arg_expr = method_code[open_paren + 1:close_paren]

            tern = _split_ternary(arg_expr)
            new_arg = None
            if tern is not None:
                cond, then_b, else_b = tern
                then_c = _coerce(then_b, target_type)
                else_c = _coerce(else_b, target_type)
                if then_c != then_b or else_c != else_b:
                    new_arg = f"{cond} ? {then_c} : {else_c}"
                    fixes_applied.append(f'{var_name}.{setter_name}(ternary→{target_type})')
            else:
                src_type = _infer_expr_type(arg_expr)
                if src_type and src_type != target_type:
                    coerced = _coerce(arg_expr, target_type)
                    if coerced != arg_expr:
                        new_arg = coerced
                        fixes_applied.append(f'{var_name}.{setter_name}({src_type}→{target_type})')

            if new_arg is not None:
                parts.append(method_code[last_end:open_paren + 1])
                parts.append(new_arg)
                last_end = close_paren

        parts.append(method_code[last_end:])
        result = ''.join(parts)

        if fixes_applied:
            logger.info(
                "[ComplexSetterCoercion] Applied %d coercion(s): %s",
                len(fixes_applied),
                '; '.join(fixes_applied[:5]) + (' ...' if len(fixes_applied) > 5 else ''),
            )

        return result

    def _fix_local_var_decl_coercion(
        self, method_code: str, variable_mapping: dict = None,
    ) -> str:
        """Coerce RHS of local variable declarations when type drift."""
        if not method_code:
            return method_code

        import re

        # ctx.getXxx() → type
        ctx_getter_types: dict = {}
        for _cobol, vi in (variable_mapping or {}).items():
            if isinstance(vi, dict):
                jn = vi.get('java_name', '')
                jt = self._normalize_java_type(vi.get('type', 'String'))
                if jn:
                    pascal = jn[0].upper() + jn[1:]
                    ctx_getter_types[f'get{pascal}'] = jt

        def _infer_type(expr: str):
            expr = expr.strip().rstrip(';').strip()
            if re.match(r'^-?\d+$', expr):
                return 'Integer'
            if re.match(r'^-?\d+[lL]$', expr):
                return 'Long'
            if expr.startswith('"'):
                return 'String'
            if expr == 'null':
                return None
            m = re.match(r'^ctx\.(get\w+)\(\)\s*$', expr)
            if m and m.group(1) in ctx_getter_types:
                return ctx_getter_types[m.group(1)]
            if 'BigDecimal' in expr:
                return 'BigDecimal'
            return None

        def _split_top_ternary(arg: str):
            depth = 0
            q = -1
            in_s = False
            for i, c in enumerate(arg):
                if in_s:
                    if c == '"':
                        in_s = False
                    continue
                if c == '"':
                    in_s = True
                elif c in '([':
                    depth += 1
                elif c in ')]':
                    depth -= 1
                elif c == '?' and depth == 0:
                    q = i
                    break
            if q < 0:
                return None
            depth = 0
            qd = 0
            co = -1
            in_s = False
            for i in range(q + 1, len(arg)):
                c = arg[i]
                if in_s:
                    if c == '"':
                        in_s = False
                    continue
                if c == '"':
                    in_s = True
                elif c in '([':
                    depth += 1
                elif c in ')]':
                    depth -= 1
                elif c == '?' and depth == 0:
                    qd += 1
                elif c == ':' and depth == 0:
                    if qd == 0:
                        co = i
                        break
                    qd -= 1
            if co < 0:
                return None
            return (arg[:q].strip(), arg[q+1:co].strip(), arg[co+1:].strip())

        fixes_applied: list = []

        decl_re = re.compile(
            r'(\b(?:final\s+)?((?:java\.math\.)?BigDecimal|Integer|Long|int|long|String)\s+\w+\s*=\s*)'
            r'(.+?)'
            r'(\s*;)',
            re.DOTALL,
        )

        def _coerce_to_primitive(expr: str, target: str) -> str:
            src = _infer_type(expr)
            target_simple = self._normalize_java_type(target)
            target_box = {'int': 'Integer', 'long': 'Long'}.get(target, target_simple)
            if src == target_box:
                return expr
            if target in ('int', 'Integer'):
                if src == 'BigDecimal':
                    return f'({expr} == null ? 0 : ({expr}).intValue())'
                if src == 'Long':
                    return f'({expr} == null ? 0 : ({expr}).intValue())'
                if src == 'String':
                    return f'Integer.parseInt({expr})'
            if target in ('long', 'Long'):
                if src == 'BigDecimal':
                    return f'({expr} == null ? 0L : ({expr}).longValue())'
                if src == 'Integer':
                    return f'({expr} == null ? 0L : ({expr}).longValue())'
                if src == 'String':
                    return f'Long.parseLong({expr})'
            if target_simple == 'BigDecimal':
                if src == 'Integer':
                    return f'java.math.BigDecimal.valueOf(({expr}).longValue())'
                if src == 'Long':
                    return f'java.math.BigDecimal.valueOf(({expr}).longValue())'
                if src == 'String':
                    return f'new java.math.BigDecimal({expr})'
            if target == 'String':
                if src in ('Integer', 'Long', 'BigDecimal'):
                    return f'String.valueOf({expr})'
            return expr

        def _process_match(m: re.Match) -> str:
            prefix = m.group(1)
            target_type = m.group(2)
            rhs = m.group(3).strip()
            end = m.group(4)

            tern = _split_top_ternary(rhs)
            if tern is not None:
                cond, then_b, else_b = tern
                then_c = _coerce_to_primitive(then_b, target_type)
                else_c = _coerce_to_primitive(else_b, target_type)
                if then_c != then_b or else_c != else_b:
                    fixes_applied.append(f'{target_type} ternary coerced')
                    return f'{prefix}{cond} ? {then_c} : {else_c}{end}'

            src = _infer_type(rhs)
            target_box = {'int': 'Integer', 'long': 'Long'}.get(target_type, self._normalize_java_type(target_type))
            if src and src != target_box:
                coerced = _coerce_to_primitive(rhs, target_type)
                if coerced != rhs:
                    fixes_applied.append(f'{target_type}←{src}')
                    return f'{prefix}{coerced}{end}'

            return m.group(0)

        method_code = decl_re.sub(_process_match, method_code)

        if fixes_applied:
            logger.info(
                "[LocalVarCoercion] Applied %d coercion(s): %s",
                len(fixes_applied),
                '; '.join(fixes_applied[:5]),
            )

        return method_code

    def _fix_program_context_setter_type_coercion(
        self, method_code: str, variable_mapping: dict = None,
    ) -> str:
        """Coerce ctx.setXxx(...) arguments to the declared ProgramContext type."""
        if not method_code:
            return method_code

        import re

        setter_types: dict = {}
        getter_types: dict = {}
        for _cobol, vi in (variable_mapping or {}).items():
            if not isinstance(vi, dict):
                continue
            jn = vi.get('java_name', '')
            jt = self._normalize_java_type(vi.get('type', 'String'))
            if not jn:
                continue
            pascal = jn[0].upper() + jn[1:]
            getter_types[f'get{pascal}'] = jt
            setter_types[f'set{pascal}'] = jt

        if not setter_types:
            return method_code

        local_var_types: dict = {}
        for m in re.finditer(
            r'\b(?:final\s+)?((?:java\.math\.)?BigDecimal|Integer|Long|int|long|String)\s+(\w+)\s*=',
            method_code,
        ):
            local_var_types[m.group(2)] = self._normalize_java_type(m.group(1))

        def _infer_expr_type(expr: str):
            expr = expr.strip()
            if re.match(r'^-?\d+$', expr):
                return 'Integer'
            if re.match(r'^-?\d+[lL]$', expr):
                return 'Long'
            if expr.startswith('"'):
                return 'String'
            if expr == 'null':
                return None
            if expr in local_var_types:
                return local_var_types[expr]
            m = re.match(r'^ctx\.(get\w+)\(\)\s*$', expr)
            if m and m.group(1) in getter_types:
                return getter_types[m.group(1)]
            if 'BigDecimal' in expr:
                return 'BigDecimal'
            return None

        def _coerce(expr: str, target_type: str) -> str:
            expr_s = expr.strip()
            source = _infer_expr_type(expr_s)
            if source == target_type:
                return expr
            key = f'{source}->{target_type}' if source else None
            wrappers = {
                'Integer->String': f'String.valueOf({expr_s})',
                'Integer->BigDecimal': f'java.math.BigDecimal.valueOf(({expr_s}).longValue())',
                'Integer->Long': f'Long.valueOf({expr_s})',
                'Long->String': f'String.valueOf({expr_s})',
                'Long->BigDecimal': f'java.math.BigDecimal.valueOf(({expr_s}).longValue())',
                'Long->Integer': f'({expr_s}).intValue()',
                'String->Integer': f'Integer.valueOf({expr_s})',
                'String->Long': f'Long.valueOf({expr_s})',
                'String->BigDecimal': f'new java.math.BigDecimal({expr_s})',
                'BigDecimal->Integer': f'({expr_s}).intValue()',
                'BigDecimal->Long': f'({expr_s}).longValue()',
                'BigDecimal->String': f'String.valueOf({expr_s})',
            }
            wrapper = wrappers.get(key) if key else None
            if wrapper:
                return wrapper
            return expr

        def _find_matching_paren(text: str, open_idx: int) -> int:
            depth = 0
            i = open_idx
            in_str = False
            while i < len(text):
                c = text[i]
                if in_str:
                    if c == '\\':
                        i += 2
                        continue
                    if c == '"':
                        in_str = False
                elif c == '"':
                    in_str = True
                elif c == '(':
                    depth += 1
                elif c == ')':
                    depth -= 1
                    if depth == 0:
                        return i
                i += 1
            return -1

        def _split_top_ternary(arg: str):
            depth = 0
            q_pos = -1
            in_str = False
            for i, c in enumerate(arg):
                if in_str:
                    if c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c in ('(', '['):
                    depth += 1
                elif c in (')', ']'):
                    depth -= 1
                elif c == '?' and depth == 0:
                    q_pos = i
                    break
            if q_pos < 0:
                return None
            depth = 0
            q_depth = 0
            c_pos = -1
            in_str = False
            for i in range(q_pos + 1, len(arg)):
                c = arg[i]
                if in_str:
                    if c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c in ('(', '['):
                    depth += 1
                elif c in (')', ']'):
                    depth -= 1
                elif c == '?' and depth == 0:
                    q_depth += 1
                elif c == ':' and depth == 0:
                    if q_depth == 0:
                        c_pos = i
                        break
                    q_depth -= 1
            if c_pos < 0:
                return None
            return (arg[:q_pos].strip(), arg[q_pos + 1:c_pos].strip(), arg[c_pos + 1:].strip())

        fixes_applied: list = []
        setter_re = re.compile(r'\bctx\.(set[A-Z]\w*)\s*\(')
        parts: list = []
        last_end = 0

        for m in setter_re.finditer(method_code):
            setter_name = m.group(1)
            target_type = setter_types.get(setter_name)
            if not target_type:
                continue
            open_paren = m.end() - 1
            close_paren = _find_matching_paren(method_code, open_paren)
            if close_paren < 0:
                continue
            arg_expr = method_code[open_paren + 1:close_paren]

            new_arg = None
            tern = _split_top_ternary(arg_expr)
            if tern is not None:
                cond, then_b, else_b = tern
                then_c = _coerce(then_b, target_type)
                else_c = _coerce(else_b, target_type)
                if then_c != then_b or else_c != else_b:
                    new_arg = f'{cond} ? {then_c} : {else_c}'
                    fixes_applied.append(f'ctx.{setter_name}(ternary->{target_type})')
            else:
                src_type = _infer_expr_type(arg_expr)
                if src_type and src_type != target_type:
                    coerced = _coerce(arg_expr, target_type)
                    if coerced != arg_expr:
                        new_arg = coerced
                        fixes_applied.append(f'ctx.{setter_name}({src_type}->{target_type})')

            if new_arg is not None:
                parts.append(method_code[last_end:open_paren + 1])
                parts.append(new_arg)
                last_end = close_paren

        parts.append(method_code[last_end:])
        result = ''.join(parts)

        if fixes_applied:
            logger.info(
                "[ProgramContextSetterCoercion] Applied %d coercion(s): %s",
                len(fixes_applied),
                '; '.join(fixes_applied[:5]) + (' ...' if len(fixes_applied) > 5 else ''),
            )

        return result

    def _fix_repository_method_calls(
        self, method_code: str, variable_mapping: dict = None,
    ) -> str:
        """Fix wrong-overload repository method calls.

        When the LLM emits ``xxxRepository.findById(stringArg)`` but the
        repository's @Id type is Long, this causes a compile failure.
        If a ``findByXxx(String)`` method exists, substitute it.
        """
        if not method_code:
            return method_code

        import re

        repo_methods = getattr(self, '_repository_methods', None) or {}
        if not repo_methods:
            return method_code

        # Map variable names to repository classes
        var_to_repo_class: dict = {}
        for m in re.finditer(r'private\s+(\w+Repository)\s+(\w+)\s*;', method_code):
            var_to_repo_class[m.group(2)] = m.group(1)

        if not var_to_repo_class:
            for repo_class in repo_methods.keys():
                if repo_class.endswith('Repository'):
                    var_name = repo_class[0].lower() + repo_class[1:]
                    var_to_repo_class[var_name] = repo_class

        if not var_to_repo_class:
            return method_code

        # Build ctx getter type lookup
        ctx_getter_types: dict = {}
        for _cobol_name, var_info in (variable_mapping or {}).items():
            if isinstance(var_info, dict):
                java_name = var_info.get('java_name', '')
                java_type = self._normalize_java_type(var_info.get('type', 'String'))
                if java_name:
                    pascal = java_name[0].upper() + java_name[1:]
                    ctx_getter_types[f'get{pascal}'] = java_type

        fixes_applied: list = []

        def _infer_arg_type(arg_expr: str) -> str:
            arg_expr = arg_expr.strip()
            m = re.match(r'ctx\.(get\w+)\(\)', arg_expr)
            if m and m.group(1) in ctx_getter_types:
                return ctx_getter_types[m.group(1)]
            if arg_expr.startswith('"'):
                return 'String'
            return 'String'

        def _fix_findbyid(m: re.Match) -> str:
            full_match = m.group(0)
            var_name = m.group(1)
            arg_expr = m.group(2).strip()

            repo_class = var_to_repo_class.get(var_name)
            if not repo_class:
                return full_match

            methods = repo_methods.get(repo_class, [])
            if not methods:
                return full_match

            arg_type = _infer_arg_type(arg_expr)
            if arg_type != 'String':
                return full_match

            candidate = None
            for method in methods:
                if not isinstance(method, dict):
                    continue
                name = method.get('method_name') or method.get('name', '')
                if not name.startswith('findBy') or name == 'findById':
                    continue
                params = method.get('parameters') or []
                if len(params) != 1:
                    continue
                param_type = params[0].get('type', '') if isinstance(params[0], dict) else ''
                if param_type == 'String':
                    candidate = name
                    break

            if candidate:
                fixes_applied.append(f'{var_name}.findById -> {var_name}.{candidate}')
                return full_match.replace('.findById(', f'.{candidate}(')
            return full_match

        method_code = re.sub(
            r'\b(\w+)\.findById\s*\(([^)]+)\)',
            _fix_findbyid,
            method_code,
        )

        if fixes_applied:
            logger.info(
                "[RepoCallFixer] Substituted %d wrong-overload findById call(s): %s",
                len(fixes_applied), '; '.join(fixes_applied),
            )

        return method_code

    
    def _fix_substring_to_integer_setter(self, method_code: str) -> str:
        """
        Fix substring results being passed to Integer setters.
        
        When extracting date/time parts via substring, the result is String but
        setters like setDisplayMonth expect Integer.
        
        Converts: ctx.setDisplayMonth(String.valueOf(ctx.getXxx()).substring(4, 6))
        To:       ctx.setDisplayMonth(Integer.parseInt(String.valueOf(ctx.getXxx()).substring(4, 6)))
        """
        if not method_code:
            return method_code
        
        # Pattern: ctx.setDisplayXxx(String.valueOf(...).substring(...))
        # These setters expect Integer, so we need to wrap with Integer.parseInt()
        integer_setters = [
            'setDisplayMonth', 'setDisplayDay', 'setDisplayYear',
            'setDisplayHour', 'setDisplayMinute', 'setDisplaySecond'
        ]
        
        fixes_applied = []
        
        for setter in integer_setters:
            # More robust pattern that handles nested parentheses
            # Matches: ctx.setDisplayXxx(String.valueOf(ctx.getXxx()).substring(n, m))
            pattern = rf'ctx\.{setter}\s*\(\s*(String\.valueOf\(ctx\.get[A-Za-z]+\(\)\)\.substring\s*\(\s*\d+\s*,\s*\d+\s*\))\s*\)'
            
            def wrap_with_parse_int(match, setter_name=setter):
                substring_expr = match.group(1)
                fixes_applied.append(setter_name)
                return f'ctx.{setter_name}(Integer.parseInt({substring_expr}))'
            
            method_code = re.sub(pattern, wrap_with_parse_int, method_code)
        
        if fixes_applied:
            logger.info(f"Fixed {len(fixes_applied)} substring-to-Integer setter calls: {', '.join(fixes_applied)}")
        
        return method_code

    def _fix_variable_casing(self, method_code: str) -> str:
        """
        Fix variable name casing inconsistencies in LLM-generated code.
        
        The LLM sometimes declares variables in one case and uses them in another:
        - Long inputaccountnumber = ...; 
        - if (inputAccountNumber != null) // Wrong case!
        
        This method detects declared variables and fixes mismatched usages.
        """
        if not method_code:
            return method_code
        
        # Find all variable declarations: Type varName = 
        declaration_pattern = r'\b(?:Long|Integer|String|BigDecimal|Boolean|int|long|double|float|boolean)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*='
        
        declared_vars = {}
        for match in re.finditer(declaration_pattern, method_code):
            var_name = match.group(1)
            declared_vars[var_name.lower()] = var_name
        
        # Find potential mismatches - variables used that differ only in case
        # Pattern: varName followed by . or ) or ; or space and operator
        usage_pattern = r'\b([a-zA-Z_][a-zA-Z0-9_]*)\b(?=\s*[\.\)\;\,\s\+\-\*\/\=\!\<\>\|])'
        
        fixes_applied = []
        
        def fix_case(match):
            used_name = match.group(1)
            # Skip keywords, types, method names (starting with uppercase)
            if used_name in ('Long', 'Integer', 'String', 'BigDecimal', 'Boolean', 
                            'null', 'true', 'false', 'new', 'return', 'if', 'else',
                            'for', 'while', 'try', 'catch', 'throw', 'throws',
                            'ctx', 'this', 'super'):
                return match.group(0)
            
            lower_name = used_name.lower()
            if lower_name in declared_vars and declared_vars[lower_name] != used_name:
                correct_name = declared_vars[lower_name]
                fixes_applied.append(f"{used_name} -> {correct_name}")
                return correct_name + match.group(0)[len(used_name):]
            
            return match.group(0)
        
        method_code = re.sub(usage_pattern, fix_case, method_code)
        
        if fixes_applied:
            logger.info(f"Fixed {len(fixes_applied)} variable casing issues: {', '.join(fixes_applied[:5])}{'...' if len(fixes_applied) > 5 else ''}")
        
        return method_code
    
    def _fix_entity_method_names(self, method_code: str) -> str:
        """
        Fix entity method name mismatches in LLM-generated code.
        
        The LLM often shortens entity getter names like:
        - transaction.getAccountNumber() -> transaction.getTransAccountNumber()
        - transaction.getAmount() -> transaction.getTransAmount()
        - transaction.getDescription() -> transaction.getTransDescription()
        - account.getNumber() -> account.getAccountNumber()
        
        This method uses pattern-based corrections for known entity types.
        """
        if not method_code:
            return method_code
        
        # Define known entity corrections (entity_variable_pattern -> corrections)
        entity_corrections = {
            # TransactionRecord corrections
            r'(\btransaction|trans|txn)\b': {
                'getAccountNumber': 'getTransAccountNumber',
                'getAmount': 'getTransAmount',
                'getDescription': 'getTransDescription',
                'getDate': 'getTransDate',
                'getTime': 'getTransTime',
                'getType': 'getTransType',
                'setAccountNumber': 'setTransAccountNumber',
                'setAmount': 'setTransAmount',
                'setDescription': 'setTransDescription',
                'setDate': 'setTransDate',
                'setTime': 'setTransTime',
                'setType': 'setTransType',
            },
            # AccountRecord corrections
            r'(\baccount|acct|acc)\b': {
                'getNumber': 'getAccountNumber',
                'getBalance': 'getAccountBalance',
                'getStatus': 'getAccountStatus',
                'getName': 'getCustomerName',
                'setNumber': 'setAccountNumber',
                'setBalance': 'setAccountBalance',
                'setStatus': 'setAccountStatus',
                'setName': 'setCustomerName',
            }
        }
        
        fixes_applied = []
        
        for entity_pattern, corrections in entity_corrections.items():
            for wrong_method, correct_method in corrections.items():
                # Pattern: entityVar.wrongMethod(
                pattern = rf'({entity_pattern})\.{wrong_method}\s*\('
                
                def make_replacement(match, correct=correct_method):
                    var_name = match.group(1)
                    fixes_applied.append(f"{var_name}.{wrong_method} -> {var_name}.{correct}")
                    return f'{var_name}.{correct}('
                
                method_code = re.sub(pattern, lambda m: make_replacement(m, correct_method), method_code, flags=re.IGNORECASE)
        
        if fixes_applied:
            logger.info(f"Fixed {len(fixes_applied)} entity method names: {', '.join(fixes_applied[:5])}{'...' if len(fixes_applied) > 5 else ''}")
        
        return method_code
    
    def _validate_with_ground_truth(self, method_code: str) -> str:
        """
        Validate and auto-correct method code using Ground Truth Registry.
        
        Uses the new architecture components to detect and fix invalid method calls.
        """
        orchestrator = get_orchestrator()
        if not orchestrator or not hasattr(self, '_current_program_name'):
            return method_code
        
        program_name = getattr(self, '_current_program_name', None)
        if not program_name:
            return method_code
        
        # Get program context from orchestrator
        context = orchestrator.get_program_context(program_name)
        if not context:
            return method_code
        
        # Use registry to auto-correct invalid method calls
        corrected, corrections = context.registry.auto_correct_code(method_code)
        
        if corrections:
            logger.info(f"Ground Truth Registry auto-corrected {len(corrections)} method calls:")
            for c in corrections:
                logger.info(f"  - {c['from']} -> {c['to']}")
        
        return corrected
    
    def _fix_integer_substring(self, method_code: str, variable_mapping: Dict[str, Any]) -> str:
        """
        Fix substring() calls on Integer/Long types.
        
        Converts: ctx.getWorkTransDate().substring(0, 4)
        To:       String.valueOf(ctx.getWorkTransDate()).substring(0, 4)
        
        Uses both variable_mapping and Type Contract for accurate type detection.
        """
        # Build a map of getter -> type from variable_mapping
        # Note: variable_mapping uses 'type' and 'java_name', not 'java_type' and 'getter'
        getter_types = {}
        for var_name, var_info in variable_mapping.items():
            if isinstance(var_info, dict):
                java_type = var_info.get('type', var_info.get('java_type', 'String'))
                java_name = var_info.get('java_name', '')
                
                # Build getter name from java_name: workTransDate -> getWorkTransDate
                if java_name:
                    getter_name = 'get' + java_name[0].upper() + java_name[1:] if len(java_name) > 0 else ''
                    if getter_name:
                        getter_types[getter_name] = java_type
        
        # Also use Type Contract from orchestrator if available
        orchestrator = get_orchestrator()
        if orchestrator and hasattr(self, '_current_program_name'):
            program_name = getattr(self, '_current_program_name', None)
            if program_name:
                context = orchestrator.get_program_context(program_name)
                if context and context.type_contract:
                    # Merge type contract info (higher priority)
                    for cobol_name, entry in context.type_contract._entries.items():
                        getter_name = 'get' + entry.java_name[0].upper() + entry.java_name[1:] if entry.java_name else ''
                        if getter_name:
                            getter_types[getter_name] = entry.java_type
        
        # Pattern: ctx.getXxx().substring(...)
        pattern = r'(ctx\.(get[A-Z][a-zA-Z0-9]*))\(\)\.substring\s*\('
        
        fixes_applied = []
        
        def fix_substring(match):
            full_call = match.group(1)  # e.g., "ctx.getWorkTransDate"
            getter = match.group(2)     # e.g., "getWorkTransDate"
            
            # Check type from variable mapping
            java_type = getter_types.get(getter, 'String')
            
            if java_type in ('Integer', 'Long', 'int', 'long'):
                # Wrap with String.valueOf()
                fixes_applied.append(f"{getter}() (type: {java_type})")
                return f'String.valueOf({full_call}()).substring('
            
            # Keep original if String
            return match.group(0)
        
        result = re.sub(pattern, fix_substring, method_code)
        
        if fixes_applied:
            logger.info(f"Fixed {len(fixes_applied)} Integer.substring() calls: {', '.join(fixes_applied)}")
        
        return result
    
    def _fix_abbreviated_method_names(self, method_code: str, variable_mapping: Dict[str, Any]) -> str:
        """
        Fix abbreviated method names that the LLM generates.
        
        The LLM often shortens method names like:
        - ctx.getTransDate() -> ctx.getWorkTransDate()
        - ctx.getTransTime() -> ctx.getWorkTransTime()
        - ctx.getBalance() -> ctx.getWorkBalance()
        
        This method uses the variable mapping to find the correct full names.
        """
        import re
        
        if not method_code or not variable_mapping:
            return method_code
        
        # Build a map of abbreviated names to full names
        # e.g., "TransDate" -> "WorkTransDate" if WORK-TRANS-DATE exists in mapping
        abbreviation_fixes = {}
        
        for cobol_name, java_info in variable_mapping.items():
            java_name = java_info.get('java_name', '')
            if not java_name:
                continue
            
            pascal_name = java_name[0].upper() + java_name[1:]
            
            # Check if this field has a prefix that might be abbreviated
            # Common patterns: WORK-TRANS-DATE -> workTransDate, but LLM uses transDate
            # Look for fields with prefixes like WORK-, WS-, INPUT-, etc.
            prefixes = ['work', 'ws', 'input', 'output', 'display', 'current']
            
            lower_name = java_name.lower()
            for prefix in prefixes:
                if lower_name.startswith(prefix):
                    # Extract the abbreviated version (without prefix)
                    abbreviated = java_name[len(prefix):]
                    if abbreviated and abbreviated[0].isupper():
                        # This could be abbreviated by the LLM
                        abbreviated_pascal = abbreviated
                        abbreviation_fixes[abbreviated_pascal] = pascal_name
        
        # Add common known abbreviations from banking context
        common_fixes = {
            'TransDate': 'WorkTransDate',
            'TransTime': 'WorkTransTime',
            'TransAmount': 'WorkTransAmount',
            'TransType': 'WorkTransType',
            'TransAccount': 'WorkTransAccount',
            'TransDesc': 'WorkTransDesc',
            'AccountNumber': 'WorkAccountNumber',
            'CustomerName': 'WorkCustomerName',
            'Balance': 'WorkBalance',
            'Status': 'WorkStatus',
            'DateOpened': 'WorkDateOpened',
            'Withdrawal': 'InputAmount',
            'Deposit': 'InputAmount',
        }
        
        # Merge with dynamic fixes (dynamic takes precedence)
        all_fixes = {**common_fixes, **abbreviation_fixes}
        
        # Apply fixes
        for abbreviated, full_name in all_fixes.items():
            # Fix getter pattern: ctx.getTransDate() -> ctx.getWorkTransDate()
            pattern = rf'ctx\.get{abbreviated}\(\)'
            replacement = f'ctx.get{full_name}()'
            if re.search(pattern, method_code):
                logger.info(f"Fixing abbreviated method: ctx.get{abbreviated}() -> ctx.get{full_name}()")
                method_code = re.sub(pattern, replacement, method_code)
            
            # Fix setter pattern: ctx.setTransDate(x) -> ctx.setWorkTransDate(x)
            pattern = rf'ctx\.set{abbreviated}\('
            replacement = f'ctx.set{full_name}('
            if re.search(pattern, method_code):
                logger.info(f"Fixing abbreviated method: ctx.set{abbreviated}() -> ctx.set{full_name}()")
                method_code = re.sub(pattern, replacement, method_code)
        
        return method_code
    
    def _fix_type_mismatches(self, method_code: str, variable_mapping: Dict[str, Any]) -> str:
        """
        Fix type mismatches in LLM-generated code.
        
        The LLM often uses wrong types for local variables, especially:
        - Integer instead of Long for larger numeric fields
        - Long instead of Integer for smaller fields
        
        This method fixes common patterns like:
        - Integer xxx = ctx.getXxx(); -> Long xxx = ctx.getXxx();
        """
        import re
        
        if not method_code or not variable_mapping:
            return method_code
        
        # Build a map of field names to their correct types
        field_types = {}
        for cobol_name, java_info in variable_mapping.items():
            java_name = java_info.get('java_name', '')
            java_type = java_info.get('type', 'String')
            if java_name:
                pascal_name = java_name[0].upper() + java_name[1:]
                field_types[pascal_name] = java_type
        
        # Fix local variable declarations that use wrong types
        # Pattern: WrongType varName = ctx.getFieldName();
        for field_name, correct_type in field_types.items():
            if correct_type in ['Long', 'Integer', 'BigDecimal']:
                # Find wrong type declarations for this field
                wrong_types = ['Integer', 'Long', 'int', 'long'] if correct_type == 'Long' else \
                              ['Long', 'long', 'int'] if correct_type == 'Integer' else \
                              ['Double', 'double', 'Float', 'float']
                
                for wrong_type in wrong_types:
                    if wrong_type == correct_type:
                        continue
                    
                    # Pattern: WrongType varName = ctx.getFieldName()
                    # Match variable name that resembles the field name (case insensitive start)
                    var_patterns = [
                        field_name[0].lower() + field_name[1:],  # inputAccountNumber
                        field_name.lower(),  # inputaccountnumber
                    ]
                    
                    for var_name in var_patterns:
                        pattern = rf'\b{wrong_type}\s+{var_name}\s*=\s*ctx\.get{field_name}\(\)'
                        replacement = f'{correct_type} {var_name} = ctx.get{field_name}()'
                        
                        if re.search(pattern, method_code, re.IGNORECASE):
                            logger.info(f"Fixing type mismatch: {wrong_type} {var_name} -> {correct_type} {var_name}")
                            method_code = re.sub(pattern, replacement, method_code, flags=re.IGNORECASE)
        
        # Fix Integer to Long conversion in setters
        # Pattern: ctx.setFieldName(integerValue) where field is Long
        for field_name, correct_type in field_types.items():
            if correct_type == 'Long':
                # Look for places where we might be passing an Integer to a Long setter
                # This is harder to fix automatically, but we can add explicit casts
                pass  # This would require more complex analysis
        
        # Fix common banking-specific type issues
        # These are known fields that often have type mismatches
        banking_long_fields = [
            'InputAccountNumber', 'WorkAccountNumber', 'SearchAccountNumber',
            'WorkTransAccount'
        ]
        
        for field_name in banking_long_fields:
            var_name = field_name[0].lower() + field_name[1:]
            # Fix Integer declaration to Long
            pattern = rf'\bInteger\s+{var_name}\b'
            replacement = f'Long {var_name}'
            method_code = re.sub(pattern, replacement, method_code)
            
            # Fix int declaration to Long
            pattern = rf'\bint\s+{var_name}\b'
            replacement = f'Long {var_name}'
            method_code = re.sub(pattern, replacement, method_code)
            
            # Fix Integer.parseInt to Long.parseLong for these fields
            pattern = rf'Integer\.parseInt\(([^)]+)\)(\s*;\s*\n\s*ctx\.set{field_name})'
            replacement = rf'Long.parseLong(\1)\2'
            method_code = re.sub(pattern, replacement, method_code)
        
        # Fix int/long being assigned to String setters
        # Pattern: ctx.setStringField(intVariable) where field expects String
        for field_name, correct_type in field_types.items():
            if correct_type == 'String':
                # Look for setter calls with potential int/long variables
                # Pattern: ctx.setFieldName(varName) where varName looks like a numeric variable
                # We need to wrap with String.valueOf()
                
                # Common patterns where int/long is passed to String setters:
                # 1. Local variable that was declared as int/long
                # 2. Arithmetic expressions
                pattern = rf'ctx\.set{field_name}\s*\(\s*(current(?:Date|Time)|[a-z][a-zA-Z]*(?:Date|Time|Count|Number|Value))\s*\)'
                
                def wrap_with_string_valueof(match):
                    var_name = match.group(1)
                    logger.info(f"Fixing String setter type mismatch: ctx.set{field_name}({var_name}) -> ctx.set{field_name}(String.valueOf({var_name}))")
                    return f'ctx.set{field_name}(String.valueOf({var_name}))'
                
                method_code = re.sub(pattern, wrap_with_string_valueof, method_code)
        
        # Also fix empty setter calls - e.g., ctx.setTransDeposit() when String argument is required
        # Pattern: ctx.setFieldName() with no arguments
        for field_name, correct_type in field_types.items():
            if correct_type == 'String':
                # Find setters called with no arguments
                pattern = rf'ctx\.set{field_name}\s*\(\s*\)'
                replacement = f'ctx.set{field_name}("")'
                
                if re.search(pattern, method_code):
                    logger.info(f"Fixing empty String setter: ctx.set{field_name}() -> ctx.set{field_name}(\"\")")
                    method_code = re.sub(pattern, replacement, method_code)
        
        return method_code
    
    def _fix_nested_method_definitions(self, method_code: str) -> str:
        """
        Fix nested method definitions that the LLM sometimes generates.
        
        The LLM occasionally generates "local helper" methods inside another method body,
        which is invalid Java syntax. This method detects and removes these nested definitions,
        replacing them with inline logic or comments.
        
        Pattern detected:
            // ---- local helpers ----
            int helperMethod(String s) {
                ...
            }
        """
        import re
        
        if not method_code:
            return method_code
        
        # Detect nested method definitions
        # Pattern: return_type methodName(params) { inside a method body
        # These appear after the main method logic and before the closing brace
        
        # First, check if there's a comment indicating local helpers
        if '// ---- local helpers' in method_code.lower() or '// local helper' in method_code.lower():
            logger.warning("Detected nested helper methods in LLM output - removing invalid syntax")
            
            # Find the start of the local helpers section and remove everything from there
            # to just before the next public/private/protected method or end of method
            patterns_to_remove = [
                # Remove entire local helpers section with comments
                r'// ---- local helpers.*?(?=\n\s*}\s*\n\s*(?:public|private|protected|\Z))',
                r'// local helper.*?(?=\n\s*}\s*\n\s*(?:public|private|protected|\Z))',
            ]
            
            for pattern in patterns_to_remove:
                method_code = re.sub(pattern, '', method_code, flags=re.DOTALL | re.IGNORECASE)
        
        # Detect standalone nested method definitions (without comment markers)
        # Pattern: primitive/class return type followed by methodName( inside method body
        # We detect this by finding method-like signatures that appear after normal statements
        nested_method_pattern = r'\n\s+(?:int|long|short|byte|float|double|boolean|char|String|void|Integer|Long|BigDecimal)\s+([a-z][a-zA-Z0-9]*)\s*\([^)]*\)\s*\{'
        
        matches = list(re.finditer(nested_method_pattern, method_code))
        if matches:
            logger.warning(f"Detected {len(matches)} potential nested method definitions - attempting to fix")
            
            # For each match, try to find the complete method body and remove it
            for match in reversed(matches):  # Process in reverse to preserve positions
                method_name = match.group(1)
                start_pos = match.start()
                
                open_brace_offset = method_code.index('{', match.start())
                from core.java_method_utils import scan_balanced_brace

                end_pos = scan_balanced_brace(
                    method_code, open_brace_offset,
                )

                if end_pos >= 0 and end_pos > start_pos:
                    # Remove the nested method
                    logger.info(f"Removing nested method: {method_name}")
                    method_code = method_code[:start_pos] + method_code[end_pos:]
        
        # Clean up any extra blank lines left behind
        method_code = re.sub(r'\n{3,}', '\n\n', method_code)
        
        return method_code

    def _find_flag_field(self, variable_mapping: Dict[str, Any]) -> Optional[str]:
        """
        Find a flag field in the variable mapping for stop/continue control.
        
        Looks for common COBOL flag naming patterns:
        - WS-CONTINUE-FLAG, WS-STOP-FLAG, WS-EOF-FLAG
        - WS-CONTINUE, WS-STOP, WS-EOF
        - Any field ending in -FLAG or -SW (switch)
        
        Returns the Java field name (camelCase) or None if not found.
        """
        # Priority order for flag patterns
        flag_patterns = [
            'WS-CONTINUE-FLAG', 'WS-STOP-FLAG', 'WS-EOF-FLAG',
            'CONTINUE-FLAG', 'STOP-FLAG', 'EOF-FLAG',
            'WS-CONTINUE', 'WS-STOP', 'WS-EOF',
            'CONTINUE', 'STOP', 'EOF'
        ]
        
        # First, try exact matches in priority order
        for pattern in flag_patterns:
            if pattern in variable_mapping:
                return variable_mapping[pattern].get('java_name', self._to_camel_case(pattern))
        
        # Then, look for any field ending in -FLAG or -SW
        for field_name, field_info in variable_mapping.items():
            upper_name = field_name.upper()
            if upper_name.endswith('-FLAG') or upper_name.endswith('-SW') or upper_name.endswith('FLAG'):
                return field_info.get('java_name', self._to_camel_case(field_name))
        
        # Default fallback
        return None

    def _to_camel_case(self, cobol_name: str) -> str:
        """Convert COBOL hyphenated name to Java camelCase."""
        parts = cobol_name.replace('_', '-').split('-')
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])

    def _ctx_getter(self, field_name: str, variable_mapping: Dict[str, Any]) -> str:
        """Return ctx.getFieldName() for a COBOL field name."""
        info = variable_mapping.get(field_name, {})
        java_name = info.get('java_name') or self.naming.to_camel_case(field_name)
        pascal = java_name[0].upper() + java_name[1:]
        return f"ctx.get{pascal}()"

    def _ctx_setter(self, field_name: str, variable_mapping: Dict[str, Any]) -> str:
        """Return ctx.setFieldName( for a COBOL field name (no closing paren)."""
        info = variable_mapping.get(field_name, {})
        java_name = info.get('java_name') or self.naming.to_camel_case(field_name)
        pascal = java_name[0].upper() + java_name[1:]
        return f"ctx.set{pascal}("

    def _fix_add_statements(self, method_code: str, paragraph: Dict[str, Any],
                             variable_mapping: Dict[str, Any]) -> Optional[str]:
        """Remove unexpected counter adds and inject missing ADD targets."""
        add_statements = self._collect_add_statements(paragraph.get('statements', []))
        if not add_statements:
            return None

        expected_targets = []
        for stmt in add_statements:
            expected_targets.extend(stmt.get('targets', []))

        expected_targets = list(dict.fromkeys(expected_targets))
        expected_setters = {
            self._ctx_setter(t, variable_mapping) for t in expected_targets
        }

        lines = method_code.splitlines()

        # Remove existing setter lines and local computations for expected ADD targets to avoid duplicates
        if expected_setters:
            cleaned = []
            for ln in lines:
                if any(setter in ln for setter in expected_setters):
                    continue
                drop = False
                for target in expected_targets:
                    java_name = self.naming.to_camel_case(target)
                    if java_name in ln and "set" not in ln:
                        drop = True
                        break
                if not drop:
                    cleaned.append(ln)
            lines = cleaned

        # NOTE: Counter pattern filtering removed - now handled dynamically via expected_targets
        # The above cleaning logic already filters based on IR ADD targets, making hardcoded
        # counter names (like WS-CUSTOMER-COUNT) unnecessary.

        # Add missing ADD targets before method end
        add_lines = []
        for stmt in add_statements:
            add_lines.extend(self._render_add_statement(stmt, variable_mapping, indent=1))

        if add_lines:
            insert_at = len(lines) - 1 if lines and lines[-1].strip() == '}' else len(lines)
            lines[insert_at:insert_at] = add_lines

        return "\n".join(lines)

    def _collect_add_statements(self, statements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        collected = []
        def walk(obj):
            if isinstance(obj, dict):
                if obj.get('stype') == 'ADD':
                    collected.append(obj.get('data', {}))
                for value in obj.values():
                    walk(value)
            elif isinstance(obj, list):
                for item in obj:
                    walk(item)
        walk(statements)
        return collected

    def _render_add_statement(self, add_data: Dict[str, Any], variable_mapping: Dict[str, Any],
                              indent: int = 1) -> List[str]:
        """
        Render COBOL ADD statement to Java.
        COBOL: ADD WS-OPERAND-1 WS-OPERAND-2 GIVING WS-RESULT
        Java: ctx.setWsResult(ctx.getWsOperand1().add(ctx.getWsOperand2()))
        
        Type-aware: Uses Integer arithmetic for Integer fields, BigDecimal for others.
        """
        indent_str = "    " * indent
        operands = add_data.get('operands', [])
        # COBOL can use 'giving' for the result variable, or 'targets' for in-place add
        targets = add_data.get('giving', []) or add_data.get('targets', [])
        
        if not operands or not targets:
            return []

        target = targets[0]
        target_setter = self._ctx_setter(target, variable_mapping)
        
        # Determine target field type from variable_mapping
        target_type = self._get_field_type(target, variable_mapping)
        use_integer = target_type == 'Integer'

        # Build the sum of all operands
        if len(operands) >= 2:
            # ADD operand1 operand2 GIVING result -> operand1 + operand2
            op1 = operands[0]
            op2 = operands[1]
            
            if use_integer:
                # Integer arithmetic
                op1_expr = self._ctx_getter(op1, variable_mapping) if not str(op1).lstrip('-').isdigit() else str(op1)
                op2_expr = self._ctx_getter(op2, variable_mapping) if not str(op2).lstrip('-').isdigit() else str(op2)
                return [
                    f"{indent_str}{{",
                    f"{indent_str}    Integer addOp1 = {op1_expr};",
                    f"{indent_str}    Integer addOp2 = {op2_expr};",
                    f"{indent_str}    {target_setter}((addOp1 == null ? 0 : addOp1) + (addOp2 == null ? 0 : addOp2));",
                    f"{indent_str}}}"
                ]
            else:
                # BigDecimal arithmetic
                op1_expr = self._ctx_getter(op1, variable_mapping) if not str(op1).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{op1}\")"
                op2_expr = self._ctx_getter(op2, variable_mapping) if not str(op2).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{op2}\")"
                return [
                    f"{indent_str}{{",
                    f"{indent_str}    java.math.BigDecimal addOp1 = {op1_expr};",
                    f"{indent_str}    java.math.BigDecimal addOp2 = {op2_expr};",
                    f"{indent_str}    {target_setter}((addOp1 == null ? java.math.BigDecimal.ZERO : addOp1).add(addOp2 == null ? java.math.BigDecimal.ZERO : addOp2));",
                    f"{indent_str}}}"
                ]
        else:
            # Single operand: ADD operand TO target (in-place)
            operand = operands[0]
            target_getter = self._ctx_getter(target, variable_mapping)
            
            if use_integer:
                # Integer arithmetic
                operand_expr = self._ctx_getter(operand, variable_mapping) if not str(operand).lstrip('-').isdigit() else str(operand)
                return [
                    f"{indent_str}{{",
                    f"{indent_str}    Integer tmp = {target_getter};",
                    f"{indent_str}    Integer addVal = {operand_expr};",
                    f"{indent_str}    {target_setter}((tmp == null ? 0 : tmp) + (addVal == null ? 0 : addVal));",
                    f"{indent_str}}}"
                ]
            else:
                # BigDecimal arithmetic
                operand_expr = self._ctx_getter(operand, variable_mapping) if not str(operand).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{operand}\")"
                return [
                    f"{indent_str}{{",
                    f"{indent_str}    java.math.BigDecimal tmp = {target_getter};",
                    f"{indent_str}    java.math.BigDecimal addVal = {operand_expr};",
                    f"{indent_str}    {target_setter}((tmp == null ? java.math.BigDecimal.ZERO : tmp).add(addVal == null ? java.math.BigDecimal.ZERO : addVal));",
                    f"{indent_str}}}"
                ]
    
    def _get_field_type(self, field_name: str, variable_mapping: Dict[str, Any]) -> str:
        """
        Get the Java type of a field from variable_mapping.
        
        Args:
            field_name: COBOL field name (e.g., 'WS-CUSTOMER-COUNT')
            variable_mapping: Variable mapping from IR
            
        Returns:
            Java type string (e.g., 'Integer', 'BigDecimal', 'String')
        """
        # Normalize name for lookup
        name_upper = field_name.upper().replace('-', '_') if field_name else ''
        
        # Try direct lookup
        if field_name in variable_mapping:
            return variable_mapping[field_name].get('type', 'BigDecimal')
        
        # Try with normalized name
        for cobol_name, info in variable_mapping.items():
            if cobol_name.upper().replace('-', '_') == name_upper:
                return info.get('type', 'BigDecimal')
        
        # Default to BigDecimal for numeric operations
        return 'BigDecimal'

    def _render_subtract_statement(self, sub_data: Dict[str, Any], variable_mapping: Dict[str, Any],
                                   indent: int = 1) -> List[str]:
        """
        Render COBOL SUBTRACT statement to Java.
        COBOL: SUBTRACT WS-OPERAND-2 FROM WS-OPERAND-1 GIVING WS-RESULT
        Java: ctx.setWsResult(ctx.getWsOperand1().subtract(ctx.getWsOperand2()))
        """
        indent_str = "    " * indent
        subtrahends = sub_data.get('subtrahends', [])
        minuend = sub_data.get('minuend')
        targets = sub_data.get('giving', []) or sub_data.get('targets', [])
        
        if not subtrahends or not targets:
            return []

        target = targets[0]
        target_setter = self._ctx_setter(target, variable_mapping)
        
        # Get minuend (what we subtract FROM)
        if minuend:
            minuend_expr = self._ctx_getter(minuend, variable_mapping) if not str(minuend).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{minuend}\")"
        else:
            # If no minuend, subtract from target itself
            minuend_expr = self._ctx_getter(target, variable_mapping)
        
        # Get subtrahend (what we subtract)
        subtrahend = subtrahends[0]
        subtrahend_expr = self._ctx_getter(subtrahend, variable_mapping) if not str(subtrahend).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{subtrahend}\")"
        
        return [
            f"{indent_str}{{",
            f"{indent_str}    java.math.BigDecimal minuend = {minuend_expr};",
            f"{indent_str}    java.math.BigDecimal subtrahend = {subtrahend_expr};",
            f"{indent_str}    {target_setter}((minuend == null ? java.math.BigDecimal.ZERO : minuend).subtract(subtrahend == null ? java.math.BigDecimal.ZERO : subtrahend));",
            f"{indent_str}}}"
        ]

    def _render_multiply_statement(self, mul_data: Dict[str, Any], variable_mapping: Dict[str, Any],
                                   indent: int = 1) -> List[str]:
        """
        Render COBOL MULTIPLY statement to Java.
        COBOL: MULTIPLY WS-OPERAND-1 BY WS-OPERAND-2 GIVING WS-RESULT
        Java: ctx.setWsResult(ctx.getWsOperand1().multiply(ctx.getWsOperand2()))
        """
        indent_str = "    " * indent
        multiplicand = mul_data.get('multiplicand')
        multiplier = mul_data.get('multiplier')
        targets = mul_data.get('giving', []) or mul_data.get('targets', [])
        
        if not multiplicand or not multiplier or not targets:
            return []

        target = targets[0]
        target_setter = self._ctx_setter(target, variable_mapping)
        
        multiplicand_expr = self._ctx_getter(multiplicand, variable_mapping) if not str(multiplicand).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{multiplicand}\")"
        multiplier_expr = self._ctx_getter(multiplier, variable_mapping) if not str(multiplier).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{multiplier}\")"
        
        return [
            f"{indent_str}{{",
            f"{indent_str}    java.math.BigDecimal multiplicand = {multiplicand_expr};",
            f"{indent_str}    java.math.BigDecimal multiplier = {multiplier_expr};",
            f"{indent_str}    {target_setter}((multiplicand == null ? java.math.BigDecimal.ZERO : multiplicand).multiply(multiplier == null ? java.math.BigDecimal.ZERO : multiplier));",
            f"{indent_str}}}"
        ]

    def _render_divide_statement(self, div_data: Dict[str, Any], variable_mapping: Dict[str, Any],
                                 indent: int = 1) -> List[str]:
        """
        Render COBOL DIVIDE statement to Java.
        COBOL: DIVIDE WS-OPERAND-1 BY WS-OPERAND-2 GIVING WS-RESULT
        Java: ctx.setWsResult(ctx.getWsOperand1().divide(ctx.getWsOperand2(), scale, RoundingMode))
        """
        indent_str = "    " * indent
        dividend = div_data.get('dividend')
        divisor = div_data.get('divisor')
        targets = div_data.get('giving', []) or div_data.get('targets', [])
        rounded = div_data.get('rounded', False)
        
        if not dividend or not divisor or not targets:
            return []

        target = targets[0]
        target_setter = self._ctx_setter(target, variable_mapping)
        
        dividend_expr = self._ctx_getter(dividend, variable_mapping) if not str(dividend).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{dividend}\")"
        divisor_expr = self._ctx_getter(divisor, variable_mapping) if not str(divisor).lstrip('-').isdigit() else f"new java.math.BigDecimal(\"{divisor}\")"
        
        # Determine scale from target variable's PIC clause (e.g., S9(9)V99 -> 2 decimal places)
        scale = self._get_decimal_scale_from_pic(target, variable_mapping)
        
        # COBOL ROUNDED keyword uses HALF_UP, otherwise HALF_EVEN (banker's rounding)
        rounding_mode = "java.math.RoundingMode.HALF_UP" if rounded else "java.math.RoundingMode.HALF_EVEN"
        
        return [
            f"{indent_str}{{",
            f"{indent_str}    java.math.BigDecimal dividend = {dividend_expr};",
            f"{indent_str}    java.math.BigDecimal divisor = {divisor_expr};",
            f"{indent_str}    if (divisor != null && divisor.compareTo(java.math.BigDecimal.ZERO) != 0) {{",
            f"{indent_str}        {target_setter}((dividend == null ? java.math.BigDecimal.ZERO : dividend).divide(divisor, {scale}, {rounding_mode}));",
            f"{indent_str}    }}",
            f"{indent_str}}}"
        ]

    def _get_decimal_scale_from_pic(self, field_name: str, variable_mapping: Dict[str, Any]) -> int:
        """
        Extract decimal scale from COBOL PIC clause.
        
        Examples:
        - S9(9)V99 -> 2 (two digits after V)
        - S9(15)V9(4) -> 4 (four digits after V)
        - 9(5) -> 0 (no V means no decimals)
        - S9(7)V9 -> 1
        """
        import re
        
        var_info = variable_mapping.get(field_name, {})
        pic = var_info.get('pic', '')
        
        if not pic:
            # Default to 2 if no PIC information available
            return 2
        
        # Find the V (virtual decimal point) and count digits after it
        pic_upper = pic.upper()
        v_pos = pic_upper.find('V')
        
        if v_pos == -1:
            # No decimal point
            return 0
        
        # Get the part after V
        after_v = pic_upper[v_pos + 1:]
        
        # Count 9s after V, handling both 99 and 9(n) formats
        decimal_count = 0
        
        # Match patterns like 9(4) or 99 or 9
        for match in re.finditer(r'9\((\d+)\)|9', after_v):
            if match.group(1):
                # 9(n) format
                decimal_count += int(match.group(1))
            else:
                # Single 9
                decimal_count += 1
        
        return decimal_count if decimal_count > 0 else 2

    def _extract_delete_columns(self, original_sql: str) -> List[str]:
        """Extract column names from DELETE WHERE clause."""
        if not original_sql:
            return []
        sql_upper = original_sql.upper()
        where_idx = sql_upper.find("WHERE")
        if where_idx == -1:
            return []
        where_clause = original_sql[where_idx + 5:]
        import re
        matches = re.findall(r'(\w+)\s*[=<>!]', where_clause)
        columns = [m.strip() for m in matches if m.strip()]
        if columns:
            return columns
        simple = re.findall(r'WHERE\s+([A-Z0-9_]+)', sql_upper)
        return [m.strip() for m in simple if m.strip()]

    def _extract_insert_columns_values(self, original_sql: str) -> (List[str], List[str]):
        """Extract column and value lists from INSERT statement."""
        if not original_sql:
            return [], []
        sql_upper = original_sql.upper()
        if "VALUES" not in sql_upper:
            return [], []
        before_values, values_part = original_sql.split("VALUES", 1)
        # Columns are inside first (...) after table name
        cols = []
        cols_str = self._extract_parenthesized(before_values)
        if cols_str:
            cols = [c.strip() for c in cols_str.split(",") if c.strip()]
        vals = []
        vals_str = self._extract_parenthesized(values_part)
        if vals_str:
            vals = [v.strip() for v in self._split_sql_args(vals_str)]
        return cols, vals

    def _render_insert_value(self, value_expr: str, variable_mapping: Dict[str, Any]) -> str:
        """Render a value expression for INSERT mapping."""
        upper = value_expr.upper()
        if "CURRENT_DATE" in upper:
            return "java.time.LocalDate.now()"
        if "TRIM" in upper and ":" in value_expr:
            var = value_expr[value_expr.find(":") + 1:].strip(" )")
            getter = self._ctx_getter(var, variable_mapping)
            return f"{getter} == null ? null : {getter}.trim()"
        if value_expr.startswith(":"):
            var = value_expr[1:]
            return self._ctx_getter(var, variable_mapping)
        return value_expr

    def _extract_parenthesized(self, text: str) -> str:
        """Extract the first parenthesized content, respecting nested parentheses."""
        start = text.find("(")
        if start == -1:
            return ""
        depth = 0
        for i in range(start, len(text)):
            ch = text[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[start + 1:i]
        return ""

    def _split_sql_args(self, text: str) -> List[str]:
        """Split a comma-separated SQL argument list, respecting nested parentheses."""
        args = []
        buf = []
        depth = 0
        for ch in text:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if ch == "," and depth == 0:
                arg = "".join(buf).strip()
                if arg:
                    args.append(arg)
                buf = []
            else:
                buf.append(ch)
        tail = "".join(buf).strip()
        if tail:
            args.append(tail)
        return args
    
    def _enhance_prompt_with_feedback(
        self,
        original_prompt: str,
        validation_result: dict,
        bl_patterns: dict
    ) -> str:
        """
        Enhance prompt with validation feedback for retry
        
        Args:
            original_prompt: Original prompt
            validation_result: Validation result with errors/warnings
            bl_patterns: Business logic patterns detected
        
        Returns:
            Enhanced prompt with feedback
        """
        feedback = []
        feedback.append("\n" + "=" * 70)
        feedback.append("⚠️  PREVIOUS ATTEMPT FAILED VALIDATION - PLEASE FIX:")
        feedback.append("=" * 70)
        feedback.append("")
        
        # Add errors
        if validation_result.get('errors'):
            feedback.append("CRITICAL ERRORS:")
            for error in validation_result['errors']:
                feedback.append(f"  ❌ {error}")
            feedback.append("")
        
        # Add missing patterns
        if validation_result.get('missing_patterns'):
            feedback.append("MISSING PATTERNS:")
            for pattern in validation_result['missing_patterns']:
                feedback.append(f"  ❌ {pattern['type']}: {pattern['count']} occurrence(s)")
            feedback.append("")
        
        # Add specific instructions based on missing patterns
        if bl_patterns.get('evaluate_statements'):
            feedback.append("REMINDER: You MUST convert ALL EVALUATE statements to if-else or switch!")
            feedback.append("Do NOT skip EVALUATE statements - they contain critical business logic!")
            feedback.append("")
        
        feedback.append("=" * 70)
        feedback.append("")
        
        # Prepend feedback to original prompt
        return '\n'.join(feedback) + original_prompt
    
    def _build_variable_mapping(self, ir_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Build variable mapping from IR — must match ProgramContext fields exactly.

        Uses ``utils.program_field_contract`` (same list as ContextGenerator / DTO template).
        """
        fields = build_program_context_fields(ir_data)
        mapping = fields_to_variable_mapping(fields)
        logger.info(
            f"Variable mapping from program field contract: {len(mapping)} COBOL symbol(s)"
        )
        return mapping
    
    def _build_condition_lookup(self, manifest_variables: List[Dict]) -> Dict[str, Dict]:
        """
        Build 88-level condition lookup from manifest working_storage_variables.
        
        This creates a DYNAMIC lookup table from the manifest's condition_names arrays,
        eliminating the need for hardcoded condition patterns.
        
        Args:
            manifest_variables: List of working_storage_variables from manifest
            
        Returns:
            Dictionary mapping condition names to their definitions:
            {
                'WS-OP-ADD': {
                    'parent_field': 'WS-OPERATION',
                    'parent_java_name': 'wsOperation',
                    'java_name': 'isWsOpAdd',
                    'values': ['ADD'],
                    'java_implementation': 'public boolean isWsOpAdd() { ... }'
                },
                ...
            }
        """
        lookup = {}
        
        if not manifest_variables:
            return lookup
        
        for var in manifest_variables:
            condition_names = var.get('condition_names', [])
            parent_cobol_name = var.get('name', '')
            # IMPORTANT: Always use to_camel_case() to match what DTO generator creates
            # The manifest's java_name might strip prefixes like "WS-" but the DTO doesn't
            # E.g., manifest says "continueFlag" but DTO has "wsContinueFlag"
            parent_java_name = self.naming.to_camel_case(parent_cobol_name)
            
            for cond in condition_names:
                cond_name = cond.get('name', '').upper()
                if cond_name:
                    lookup[cond_name] = {
                        'parent_field': parent_cobol_name,
                        'parent_java_name': parent_java_name,
                        'java_name': cond.get('java_name', f'is{self.naming.to_pascal_case(cond_name)}'),
                        'values': cond.get('values', []),
                        'java_implementation': cond.get('java_implementation', '')
                    }
                    
                    # Also add without WS- prefix for flexible matching
                    if cond_name.startswith('WS-'):
                        short_name = cond_name[3:]
                        lookup[short_name] = lookup[cond_name]
        
        logger.debug(f"Built condition lookup with {len(lookup)} entries: {list(lookup.keys())}")
        return lookup
    
    def _map_cobol_type_to_java(self, cobol_type: str) -> str:
        """Map COBOL type to Java type"""
        type_map = {
            'STRING': 'String',
            'INTEGER': 'Integer',
            'DECIMAL': 'BigDecimal',
            'BOOLEAN': 'Boolean',
            'DATE': 'LocalDate',
            'TIMESTAMP': 'LocalDateTime'
        }
        return type_map.get(cobol_type.upper(), 'String')
    
    def _to_camel_case(self, name: str) -> str:
        """Convert name to camelCase"""
        if not name:
            return name
        # Handle already camelCase names
        if name[0].islower():
            return name
        # Convert PascalCase to camelCase
        return name[0].lower() + name[1:]
    
    def _find_main_method(self, paragraphs: List[dict]) -> Optional[dict]:
        """Find main entry point (MAIN-RTN or first paragraph)"""
        if not paragraphs:
            return None
        
        # Look for MAIN-RTN or similar
        for para in paragraphs:
            para_name = para.get('name', '').upper()
            if 'MAIN' in para_name:
                return {
                    'name': NamingUtils.paragraph_to_method_name(para['name']),
                    'cobol_name': para['name']
                }
        
        # Fallback to first paragraph (Bug 7: use paragraph_to_method_name for finalize->doFinalize)
        return {
            'name': NamingUtils.paragraph_to_method_name(paragraphs[0]['name']),
            'cobol_name': paragraphs[0]['name']
        }
    
    def _has_sql_statements(self, ir_data: dict) -> bool:
        """Check if IR contains SQL (same scan as ProgramContext SQL field injection)."""
        return ir_has_sql_statements(ir_data)
    
    def _extract_cursor_name_from_sql(self, sql: str) -> str:
        """Extract cursor name from DECLARE CURSOR, FETCH, OPEN, or CLOSE SQL."""
        if not sql:
            return None
        sql_upper = sql.upper()
        import re
        
        # DECLARE cursor_name CURSOR FOR ...
        if 'DECLARE' in sql_upper:
            match = re.search(r'DECLARE\s+(\w+)\s+CURSOR', sql_upper)
            if match:
                return match.group(1)
        
        # FETCH cursor_name INTO ...
        if 'FETCH' in sql_upper:
            match = re.search(r'FETCH\s+(\w+)', sql_upper)
            if match:
                return match.group(1)
        
        # OPEN cursor_name
        if 'OPEN' in sql_upper:
            match = re.search(r'OPEN\s+(\w+)', sql_upper)
            if match:
                return match.group(1)
        
        # CLOSE cursor_name
        if 'CLOSE' in sql_upper:
            match = re.search(r'CLOSE\s+(\w+)', sql_upper)
            if match:
                return match.group(1)
        
        return None
    
    def _generate_stub_method(self, method_def: dict, paragraph_name: str, statements: list) -> str:
        """
        Generate a stub method when LLM generation fails
        
        Args:
            method_def: Method definition
            paragraph_name: COBOL paragraph name
            statements: IR statements for context
        
        Returns:
            Stub method code with TODO comments
        """
        method_name = method_def['name']
        params = ', '.join([f"{p['type']} {p['name']}" for p in method_def.get('parameters', [])])
        
        # Analyze statements to provide helpful TODO comments
        stmt_types = [stmt.get('stype', 'UNKNOWN') for stmt in statements]
        stmt_summary = ', '.join(set(stmt_types))
        
        # Check for SQL operations
        has_sql = any(stmt.get('stype') == 'SQL' for stmt in statements)
        has_evaluate = any(stmt.get('stype') == 'EVALUATE' for stmt in statements)
        has_compute = any(stmt.get('stype') == 'COMPUTE' for stmt in statements)
        
        todos = []
        if has_sql:
            todos.append("// TODO: Implement SQL operations (CONNECT, SELECT, INSERT, etc.)")
        if has_evaluate:
            todos.append("// TODO: Implement EVALUATE statement (tiered logic)")
        if has_compute:
            todos.append("// TODO: Implement COMPUTE statements (calculations)")
        
        if not todos:
            todos.append(f"// TODO: Implement {paragraph_name} logic")
        
        stub = f'''/**
 * {paragraph_name} - LLM generation failed
 * 
 * COBOL Paragraph: {paragraph_name}
 * Statement Types: {stmt_summary}
 * 
 * This is a stub method generated because LLM failed to generate the implementation.
 * Please implement this method manually based on the COBOL source.
 * 
 * @param ctx Program context
 */
public void {method_name}({params}) {{
    log.warn("Stub method {method_name} called - LLM generation failed");
    log.warn("COBOL paragraph: {paragraph_name}");
    log.warn("Statement types: {stmt_summary}");
    
{chr(10).join('    ' + todo for todo in todos)}
    
    // Temporary implementation - remove when actual logic is added
    throw new UnsupportedOperationException(
        "{method_name} not yet implemented - LLM generation failed for {paragraph_name}"
    );
}}'''
        
        return stub
    
    def _clean_llm_response(self, response: str, method_name: str = "") -> str:
        """Clean LLM response to extract just the method code.

        When ``method_name`` is set, uses the same lexer-aware brace scan as
        Gate B (``_extract_java_method_from_response``) so strings/comments do
        not desynchronise brace matching.
        """
        import re

        # Remove any explanatory text before the code
        response = re.sub(r'^.*?(?=\/\*\*|public\s+)', '', response, flags=re.DOTALL)

        # Remove markdown code blocks
        if '```java' in response:
            response = response.split('```java')[1].split('```')[0]
        elif '```' in response:
            response = response.split('```')[1].split('```')[0]

        text = response.strip()
        if method_name:
            from core.java_method_utils import extract_java_method_from_response

            extracted = extract_java_method_from_response(
                text, method_name,
            )
            if extracted and extracted.strip():
                return extracted.strip()

        # Fallback when method name unknown: line filter + naive brace trim
        lines = text.split('\n')
        cleaned_lines = []
        in_method = False
        method_brace_count = 0
        skip_next_brace = False

        for line in lines:
            stripped = line.strip()

            if not in_method and not stripped:
                continue
            if stripped.startswith('import '):
                continue
            if stripped.startswith('package '):
                continue
            if stripped == '@Service':
                continue
            if re.match(r'^(public\s+)?(class|interface|enum)\s+\w+', stripped):
                skip_next_brace = True
                continue
            if skip_next_brace and stripped == '{':
                skip_next_brace = False
                continue
            if 'Logger' in line and ('private' in line or 'static' in line):
                continue
            if stripped.startswith('/**') or (
                re.match(r'^(@\w+\s+)*(public|private|protected)\s+\w+.*\(', stripped)
            ):
                in_method = True

            if in_method:
                method_brace_count += stripped.count('{')
                method_brace_count -= stripped.count('}')
                cleaned_lines.append(line)
                if method_brace_count == 0 and '{' in ''.join(cleaned_lines):
                    break

        result = '\n'.join(cleaned_lines).strip()
        if result:
            from core.java_method_utils import scan_balanced_brace

            brace0 = result.find('{')
            if brace0 >= 0:
                end_pos = scan_balanced_brace(result, brace0)
                if end_pos >= 0:
                    return result[:end_pos].strip()
        return result
    
    def _calculate_complexity(self, statements: list) -> int:
        """Calculate cyclomatic complexity from IR statements"""
        complexity = 1
        
        for stmt in statements:
            complexity += self._calculate_statement_complexity(stmt)
        
        return complexity
    
    def _calculate_statement_complexity(self, stmt: Dict[str, Any]) -> int:
        """Calculate complexity for a single statement"""
        stype = stmt.get('stype', '')
        data = stmt.get('data', {})
        
        complexity = 0
        
        if stype == 'IF':
            complexity += 1
            # Recursively calculate for nested statements
            then_stmts = data.get('then_statements', [])
            else_stmts = data.get('else_statements', [])
            for nested in then_stmts + else_stmts:
                complexity += self._calculate_statement_complexity(nested)
        
        elif stype == 'EVALUATE':
            when_clauses = data.get('when_clauses', [])
            complexity += len(when_clauses)
        
        elif stype == 'PERFORM':
            complexity += 2
        
        elif stype == 'GO_TO':
            complexity += 3
        
        return complexity
    
    def _determine_tier(self, complexity: int) -> str:
        """Determine prompt tier based on complexity"""
        if complexity > 15:
            return 'FULL_WITH_REFACTORING'
        elif complexity > 10:
            return 'FULL'
        elif complexity > 5:
            return 'STANDARD'
        else:
            return 'MINIMAL'

    # ── Context Pruning Functions (§5.1) ──────────────────────────────────
    # These reduce per-paragraph token consumption by injecting only the
    # entities, repositories, and PERFORM targets actually referenced by
    # the current paragraph.

    def _prune_entities_for_paragraph(
        self, paragraph: Dict[str, Any], entity_list: List[Dict]
    ) -> List[Dict]:
        """
        Return only entities referenced by this paragraph's IR statements.
        Falls back to the full entity_list if nothing matches (defensive).
        """
        if not entity_list:
            return entity_list
        referenced = self._collect_referenced_names(paragraph.get('statements', []))
        pruned = [
            e for e in entity_list
            if e.get('name', '').upper() in referenced
            or e.get('mapped_from', '').upper() in referenced
        ]
        return pruned if pruned else entity_list

    def _prune_repos_for_paragraph(
        self, paragraph: Dict[str, Any], repo_list: List[Dict]
    ) -> List[Dict]:
        """
        Return only repositories whose entity appears in this paragraph's
        CICS FILE references, SQL table references, or blueprint cics_intent.
        Falls back to the full repo_list if nothing matches.
        """
        if not repo_list:
            return repo_list
        referenced = self._collect_referenced_names(paragraph.get('statements', []))
        # Also check blueprint CICS intent for this paragraph
        para_name = paragraph.get('name', '')
        cics_repos = set()
        if self._blueprint:
            para_cics = (
                self._blueprint
                .get('cics_metadata', {})
                .get('paragraph_cics_details', {})
                .get(para_name, {})
            )
            repo_field = para_cics.get('repository_field', '')
            if repo_field:
                cics_repos.add(repo_field.upper())
            target_entity = para_cics.get('target_entity', '')
            if target_entity:
                cics_repos.add(target_entity.upper())

        pruned = [
            r for r in repo_list
            if r.get('name', '').upper() in referenced
            or r.get('variable', '').upper() in referenced
            or r.get('name', '').upper() in cics_repos
            or r.get('variable', '').upper() in cics_repos
        ]
        return pruned if pruned else repo_list

    def _prune_perform_targets(
        self, paragraph: Dict[str, Any], all_para_names: List[str]
    ) -> List[str]:
        """
        Return only the paragraph names that this paragraph actually calls
        via PERFORM. The LLM only needs to know about methods it will invoke.
        """
        if not all_para_names:
            return all_para_names
        targets = set()
        self._collect_perform_targets(paragraph.get('statements', []), targets)
        if not targets:
            return all_para_names  # defensive fallback
        return [p for p in all_para_names if p in targets]

    def _collect_perform_targets(
        self, statements: List[Dict[str, Any]], targets: set
    ) -> None:
        """Recursively collect PERFORM target names from IR statements."""
        for stmt in statements:
            if stmt.get('stype') == 'PERFORM':
                target = stmt.get('data', {}).get('target') or stmt.get('data', {}).get('paragraph')
                if target:
                    targets.add(target)
            # Recurse into nested statements (IF branches, EVALUATE clauses, etc.)
            for key in ('then_statements', 'else_statements', 'statements'):
                nested = stmt.get('data', {}).get(key, [])
                if nested:
                    self._collect_perform_targets(nested, targets)
            # EVALUATE when clauses
            for clause in stmt.get('data', {}).get('when_clauses', []):
                nested = clause.get('statements', [])
                if nested:
                    self._collect_perform_targets(nested, targets)

    def _collect_referenced_names(self, statements: List[Dict[str, Any]]) -> set:
        """
        Recursively scan IR statements for entity/table/file name references.
        Returns a set of uppercased names found in SQL tables, CICS FILE params,
        READ/WRITE file references, and MOVE targets.
        """
        names = set()
        for stmt in statements:
            stype = stmt.get('stype', '')
            data = stmt.get('data', {})
            # SQL table references
            if stype == 'SQL':
                parsed = data.get('parsed_sql', {})
                for table in parsed.get('tables', []):
                    names.add(table.upper())
            # CICS FILE references
            if stype in ('EXEC_CICS', 'CICS'):
                file_ref = data.get('file', '') or data.get('dataset', '')
                if file_ref:
                    names.add(file_ref.upper())
            # READ/WRITE file references
            if stype in ('READ', 'WRITE', 'REWRITE', 'DELETE'):
                file_ref = data.get('file', '') or data.get('record', '')
                if file_ref:
                    names.add(file_ref.upper())
            # MOVE targets (may reference entity fields)
            if stype == 'MOVE':
                for target in data.get('targets', []):
                    names.add(target.upper())
                to_field = data.get('to', '')
                if to_field:
                    names.add(to_field.upper())
            # Recurse into nested statements
            for key in ('then_statements', 'else_statements', 'statements'):
                nested = data.get(key, [])
                if nested:
                    names.update(self._collect_referenced_names(nested))
            for clause in data.get('when_clauses', []):
                nested = clause.get('statements', [])
                if nested:
                    names.update(self._collect_referenced_names(nested))
        return names

    def _extract_perform_calls(self, paragraph: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        CRITICAL FIX #2: Extract PERFORM statements to build method call graph
        
        Analyzes COBOL PERFORM statements and converts them to Java method call instructions.
        
        Args:
            paragraph: Paragraph from IR.json control_flow
            
        Returns:
            List of PERFORM call dictionaries with:
            - target: COBOL paragraph name
            - method_name: Java method name (camelCase)
            - perform_type: 'procedure', 'until', 'times', 'varying'
            - condition: Loop condition (for PERFORM UNTIL)
            - loop_type: Type of loop (for PERFORM UNTIL/TIMES/VARYING)
        """
        performs = []
        statements = paragraph.get('statements', [])
        
        for stmt in statements:
            if stmt.get('stype') == 'PERFORM':
                data = stmt.get('data', {})
                target = data.get('target') or data.get('paragraph')
                
                if target:
                    perform_info = {
                        'target': target,
                        'method_name': NamingUtils.paragraph_to_method_name(target),
                        'perform_type': data.get('perform_type', 'procedure'),
                        'condition': data.get('condition'),
                        'loop_type': data.get('loop_type'),
                        'times_count': data.get('times_count') or data.get('count'),
                    }
                    performs.append(perform_info)
        
        return performs
    
    def _detect_cursor_pattern(self, paragraph: Dict[str, Any], all_paragraphs: List[Dict] = None) -> Optional[Dict[str, Any]]:
        """
        CRITICAL FIX #3: Detect if paragraph is part of a cursor pattern
        
        Detects DECLARE CURSOR, FETCH, and CLOSE cursor operations.
        
        Args:
            paragraph: Paragraph from IR.json control_flow
            all_paragraphs: All paragraphs in the program (for context)
            
        Returns:
            Cursor pattern dictionary or None:
            {
                'type': 'DECLARE' | 'FETCH_LOOP' | 'CLOSE',
                'cursor_name': 'C1',
                'dto_class': 'CustomerResult',
                'storage_field': 'c1Rows',
                'row_mappings': [...],
                'process_methods': [...]
            }
        """
        paragraph_name = paragraph.get('name', '').upper()
        statements = paragraph.get('statements', [])
        
        # Pattern 1: DECLARE-CURSOR or DECLARE_CURSOR in paragraph name
        if 'DECLARE' in paragraph_name and 'CURSOR' in paragraph_name:
            cursor_info = self._extract_cursor_info_from_paragraph(paragraph, 'DECLARE')
            if cursor_info:
                return cursor_info
        
        # Pattern 2: FETCH in paragraph name
        if 'FETCH' in paragraph_name:
            cursor_info = self._extract_cursor_info_from_paragraph(paragraph, 'FETCH_LOOP')
            if cursor_info:
                return cursor_info
        
        # Pattern 3: Has SQL DECLARE CURSOR statement
        for stmt in statements:
            if stmt.get('stype') == 'SQL':
                sql_type = stmt.get('data', {}).get('sql_type', '')
                if sql_type == 'DECLARE':
                    cursor_info = self._extract_cursor_info_from_sql(stmt, 'DECLARE')
                    if cursor_info:
                        return cursor_info
        
        # Pattern 4: Has SQL FETCH statement
        for stmt in statements:
            if stmt.get('stype') == 'SQL':
                sql_type = stmt.get('data', {}).get('sql_type', '')
                if sql_type == 'FETCH':
                    cursor_info = self._extract_cursor_info_from_sql(stmt, 'FETCH_LOOP')
                    if cursor_info:
                        return cursor_info
        
        return None
    
    def _extract_cursor_info_from_paragraph(self, paragraph: Dict, pattern_type: str) -> Optional[Dict]:
        """Extract cursor information from paragraph name and statements"""
        paragraph_name = paragraph.get('name', '')
        statements = paragraph.get('statements', [])
        
        # Try to find cursor name from SQL statements
        cursor_name = None
        dto_class = None
        
        for stmt in statements:
            if stmt.get('stype') == 'SQL':
                original_sql = stmt.get('data', {}).get('original_sql', '')
                if original_sql:
                    cursor_name = self._extract_cursor_name_from_sql(original_sql)
                    if cursor_name:
                        dto_class = self._infer_dto_class_from_cursor(cursor_name, stmt)
                        break
        
        # Fallback: extract from paragraph name
        if not cursor_name:
            # Try to extract cursor name from paragraph name
            # e.g., "2200-DECLARE-CURSOR" -> "CURSOR" or "C1"
            import re
            match = re.search(r'(C\d+|CURSOR\d*)', paragraph_name.upper())
            if match:
                cursor_name = match.group(1)
            else:
                cursor_name = 'C1'  # Default
        
        if not dto_class:
            dto_class = 'CursorResult'  # Default
        
        # Generate storage field name
        storage_field = self.naming.to_camel_case(cursor_name) + 'Rows'
        
        cursor_info = {
            'type': pattern_type,
            'cursor_name': cursor_name,
            'dto_class': dto_class,
            'storage_field': storage_field
        }
        
        # For FETCH_LOOP, extract row mappings and process methods
        if pattern_type == 'FETCH_LOOP':
            cursor_info['row_mappings'] = self._extract_row_mappings_from_paragraph(paragraph)
            cursor_info['process_methods'] = self._extract_process_methods_from_paragraph(paragraph)
        
        return cursor_info
    
    def _extract_cursor_info_from_sql(self, sql_stmt: Dict, pattern_type: str) -> Optional[Dict]:
        """Extract cursor information from SQL statement"""
        original_sql = sql_stmt.get('data', {}).get('original_sql', '')
        
        cursor_name = self._extract_cursor_name_from_sql(original_sql)
        if not cursor_name:
            cursor_name = 'C1'
        
        dto_class = self._infer_dto_class_from_cursor(cursor_name, sql_stmt)
        storage_field = self.naming.to_camel_case(cursor_name) + 'Rows'
        
        return {
            'type': pattern_type,
            'cursor_name': cursor_name,
            'dto_class': dto_class,
            'storage_field': storage_field,
            'row_mappings': [],
            'process_methods': []
        }
    
    def _infer_dto_class_from_cursor(self, cursor_name: str, sql_stmt: Dict) -> str:
        """Infer DTO class name from cursor name and SQL statement"""
        # Remove common suffixes
        clean_name = cursor_name.replace('_CURSOR', '').replace('-CURSOR', '').replace('CURSOR', '')
        
        # If cursor name is generic (C1, C2, etc.), use table name
        if len(clean_name) <= 2 and clean_name.startswith('C') and clean_name[1:].isdigit():
            # Try to get table name from SQL
            parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
            tables = parsed_sql.get('tables', [])
            if tables:
                table_name = tables[0]
                table_name = table_name.replace('_MASTER', '').replace('_TABLE', '').replace('_FILE', '')
                return self.naming.to_pascal_case(table_name) + 'Result'
        
        # Use cursor name
        return self.naming.to_pascal_case(clean_name) + 'Result'
    
    def _extract_row_mappings_from_paragraph(self, paragraph: Dict) -> List[Dict]:
        """Extract row-to-context field mappings from paragraph"""
        # This would analyze MOVE statements to infer mappings
        # For now, return empty list - will be enhanced in prompt
        return []
    
    def _extract_process_methods_from_paragraph(self, paragraph: Dict) -> List[str]:
        """Extract which methods should be called for each row"""
        # Extract PERFORM statements from the paragraph
        performs = self._extract_perform_calls(paragraph)
        return [p['method_name'] for p in performs]
