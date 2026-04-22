"""
Main conversion engine orchestrator
Coordinates all generators to produce complete Java project

Logging: Uses centralized logging with flow tracking for each gate/phase.
See logs/ directory for:
  - conversion_*.log: Main logs
  - llm_calls_*.log: LLM request/response logs
  - flow_*.log: Pipeline flow tracking
"""

import os
import re
import json
import subprocess
import yaml
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Any, Union, Optional
from concurrent.futures import Future

from utils.path_utils import safe_mkdir, safe_open, safe_write_text

# Import logging utilities
from utils.logging_config import (
    get_logger,
    FlowTracker,
    log_flow_event,
    log_generation_step,
)

from core.manifest_loader import ManifestLoader
from core.manifest_topology import (
    derive_jpa_scan_packages,
    derive_scan_base_packages,
    effective_maven_topology,
)
from core.reactor_compile_probe import probe_reactor_compile
from core.architecture_lint import run_architecture_lint
from core.reviewer_agent_integration import get_reviewer_agent_integration
from core.template_renderer import TemplateRenderer
from core.llm_client import LLMClient, ConfigurationError
from core.file_writer import FileWriter
from core.semantic_validator import SemanticValidator
from core.type_consistency_engine import TypeConsistencyEngine
from core.java_compilation_validator import JavaCompilationValidator
from core.maven_dependency_manager import MavenDependencyManager
from core.post_compilation_healing_module import PostCompilationHealingModule
from core.compilation_manager import DependencyOrderedCompilationManager
from core.program_java_selection import program_file_map_for_ir_keys
from core.testing_orchestrator import TestingOrchestrator
from core.quality_gates import QualityGateFailure
from core.ir_deduplication import deduplicate_ir
from core.post_generation_type_consistency import run_post_generation_type_consistency
from core.java_structural_repair import post_healing_ast_cleanup
from core.architecture_orchestrator import (
    ArchitectureOrchestrator,
    initialize_orchestrator,
    get_orchestrator
)
from core.spring_annotation_validator import SpringAnnotationValidator
from core.parent_field_validator import ParentFieldValidator
from core.java_structural_filter import filter_java_structure
from core.exception_mapping import TAXONOMY_SPECS, TAXONOMY_PACKAGE, JavaExceptionSpec
from core.method_naming_enforcer import MethodNamingEnforcer
from core.alter_statement_handler import AlterStatementHandler
from core.cics_code_generator import CicsCodeGenerator
from core.redefines_code_generator import RedefinesCodeGenerator
from core.jpa_spring_data_integration import JpaSpringDataIntegrator
from core.semantic_logic_healing_llm import SemanticLogicHealer, SemanticComplexity
from core.gate_d_integration import GateDIntegration
from core.gate_a_bridge import build_program_artifact_context, build_gate_a_signatures
from core.gate_a_spring_audit import log_component_scan_audit
from core.gate_b_prompt_enrichment import (
    build_entity_field_catalog,
    build_callee_service_signatures,
)
from core.constants import EVR_KEY
from core.enhanced_variable_registry import EnhancedVariableRegistry
from core.blueprint_planner import (
    BlueprintPlanner,
    BLUEPRINT_SCHEMA_VERSION,
    EXCLUDED_PARAGRAPH_TYPES,
)
from core.transactional_code_generator import TransactionalCodeGenerator
from core.failure_taxonomy import FailureKind
from core.gate_d_budget import load_gate_d_budget
from core.gate_d_path import PATH_DEEP_AGENT, resolve_gate_d_routing
from core.gate_d_feedback import (
    build_gate_d_feedback_payload,
    save_gate_d_feedback,
    load_gate_d_feedback_prompt,
)
from core.gate_0_ir_validator import validate_ir_corpus
from core.pre_gate_d_contract_check import analyze_pre_gate_errors
from core.pipeline_context import emit_pipeline_event, new_conversion_run_id
from core.runtime_policy import load_runtime_policy
from core.guaranteed_post_llm_validation import get_gate_b8_validation
from core.shared_copybook_detector import SharedCopybookDetector
from core.gate_b_cobolmath_arity_fix import apply_cobolmath_arity_fixes
from core.complexity_tier_classifier import ComplexityTierClassifier
from core.deep_agent_models import ComplexityTier, DocumentationPlan
from core.gate_b_deep_agent import GateBDeepAgent
from core.gate_b_spec_checker_agent import GateBSpecCheckerAgent
from core.planning_phase_agent import PlanningPhaseAgent, build_planning_context_from_engine
from shared.layout_contract import RESOLVED_LAYOUT_FILENAME, build_resolved_layout_document
from core.documentation_agent import DocumentationAgent
from core.idiomatic_agent import IdiomaticAgent
from core.gate_d_deep_agent import GateDDeepAgent, GateDTools
from core.deep_agent_config import validate_agent_config
from utils.config_loader import get_config

# Dialect plugin system (Gap 1)
try:
    from core.dialect.registry import get_default_registry as _get_dialect_registry
    from core.dialect.plugin import DialectCapability
except ImportError:
    _get_dialect_registry = None
    DialectCapability = None

# Self-learning system (Gap 3)
try:
    from core.self_learning.integration import get_learning_system as _get_learning_system
except ImportError:
    _get_learning_system = None

# AST sanitizer (Gap 4)
try:
    from core.sanitizers.java_ast_sanitizer import JavaAstSanitizer as _JavaAstSanitizer
except ImportError:
    _JavaAstSanitizer = None

logger = get_logger(__name__)

from generators.pom_generator import PomGenerator
from generators.exception_generator import ExceptionGenerator
from generators.context_generator import ContextGenerator
from generators.util_generator import UtilGenerator
from generators.entity_generator import EntityGenerator
from generators.config_generator import ConfigGenerator
from generators.service_generator import ServiceGenerator
from generators.repository_generator import RepositoryGenerator
from generators.sql_analyzer import SQLAnalyzer
from generators.complexity_inventory import ComplexityInventory
from generators.dto_generator import DtoGenerator
from generators.rowmapper_generator import RowMapperGenerator


DEFAULT_PACKAGE = 'com.company.cobol'


# ---------------------------------------------------------------------------
# Taxonomy Java source rendering helpers (Task 1.7)
# ---------------------------------------------------------------------------

def _append_constructor(
    lines: list[str],
    spec: JavaExceptionSpec,
    ctor_params: tuple[str, ...],
) -> None:
    """Append a single constructor to *lines* for a taxonomy exception class."""
    extra_names = [f[1] for f in spec.extra_fields]
    extra_types = [f[0] for f in spec.extra_fields]

    # Determine which extra fields the parent also declares — those must be
    # forwarded via super() rather than only assigned locally.
    parent_spec = TAXONOMY_SPECS.get(spec.parent_class)
    parent_extra_types = [f[0] for f in parent_spec.extra_fields] if parent_spec else []
    parent_extra_names = [f[1] for f in parent_spec.extra_fields] if parent_spec else []

    # Determine how many leading params are extra-field params.
    # Standard base patterns are (), (String), (String, Throwable).
    # If the ctor matches a base pattern exactly, no params are extra fields.
    # Otherwise, leading params that match extra_types are extra fields.
    _BASE_PATTERNS = {(), ("String",), ("String", "Throwable")}
    if ctor_params in _BASE_PATTERNS:
        n_extra = 0
    else:
        n_extra = 0
        for i, ptype in enumerate(ctor_params):
            if i < len(extra_types) and ptype == extra_types[i]:
                n_extra = i + 1
            else:
                break

    # Build parameter list
    params: list[str] = []
    for i, ptype in enumerate(ctor_params):
        if i < n_extra:
            params.append(f"{ptype} {extra_names[i]}")
        elif ptype == "String":
            params.append("String message")
        elif ptype == "Throwable":
            params.append("Throwable cause")
        else:
            params.append(f"{ptype} arg{i}")

    param_str = ", ".join(params)
    lines.append(f"    public {spec.class_name}({param_str}) {{")

    # Super call — pass parent-owned extra fields + standard args to parent.
    super_args: list[str] = []
    for i, ptype in enumerate(ctor_params):
        if i < n_extra:
            # Forward to super if parent also has this extra field
            if i < len(parent_extra_types) and ptype == parent_extra_types[i]:
                super_args.append(extra_names[i])
        elif ptype == "String":
            super_args.append("message")
        elif ptype == "Throwable":
            super_args.append("cause")
        else:
            super_args.append(f"arg{i}")

    lines.append(f"        super({', '.join(super_args)});")

    # Assign extra fields that are NEW to this child (not in parent).
    assigned_child_field_names: set[str] = set()
    for i in range(n_extra):
        fname = extra_names[i]
        if i >= len(parent_extra_names) or fname != parent_extra_names[i]:
            lines.append(f"        this.{fname} = {fname};")
            assigned_child_field_names.add(fname)

    # Definite assignment: every child-only final field must be set in each ctor.
    parent_field_names = {f[1] for f in parent_spec.extra_fields} if parent_spec else set()
    for java_type, fname, _ in spec.extra_fields:
        if fname in parent_field_names or fname in assigned_child_field_names:
            continue
        if java_type == "int":
            lines.append(f"        this.{fname} = 0;")
        elif java_type in ("String", "Object"):
            lines.append(f"        this.{fname} = null;")
        else:
            lines.append(f"        this.{fname} = null;")

    lines.append("    }")
    lines.append("")


class ConversionResult:
    """Per-program conversion result with stop-ship gating."""

    def __init__(self, program_name: str):
        self.program_name = program_name
        self.stop_ship: bool = False
        self.stop_ship_reason: str = ""
        self.needs_review: bool = False
        self.needs_review_reason: str = ""
        self._used_learned_pattern: bool = False
        # Correlates with ConversionEngine.pipeline_run_id and conversion_report.json
        self.conversion_run_id: str = ""
        # Which Gate B substeps ran and key metrics (debugging overlap / CI)
        self.gate_b_trace: Dict[str, Any] = {}
        # failure_taxonomy / quarantine (conversion_report program_outcomes)
        self.failure_kind: str = ""
        self.quarantine_recommended: bool = False
        self.policy_skipped_service_generation: bool = False
        # LLM calls attributed to this program during Gate B.1 / B.2 (Phase 5)
        self.llm_calls: int = 0


# The 6 required input artifacts per HLD v7.0 data contract (Req 16)
REQUIRED_ARTIFACTS = [
    'enriched_manifest',
    'unified_architecture',
    'ir_programs',
    'program_summaries',
    'wave_plan',
    'generation_config',
]


class ConversionEngine:
    """Main conversion engine orchestrator"""
    
    def __init__(
        self,
        artifacts_dir: str,
        output_dir: str,
        config_path: str = None,
        consolidated_architecture: Optional[Dict[str, Any]] = None,
        consolidated_program_name: Optional[str] = None,
    ):
        """
        Initialize conversion engine

        Args:
            artifacts_dir: Directory containing analysis artifacts
            output_dir: Output directory for generated project (repo root when consolidated)
            config_path: Path to generation config (optional)
            consolidated_architecture: For single-repo mode, use this for Maven structure
            consolidated_program_name: When consolidated, maps util/main output to this program's module
        """
        self.consolidated_architecture = consolidated_architecture
        self.consolidated_program_name = consolidated_program_name
        self.artifacts_dir = Path(artifacts_dir)

        # Load configuration
        if config_path:
            with open(config_path, 'r') as f:
                self.config = yaml.safe_load(f)
        else:
            config_file = Path(__file__).parent.parent / 'config' / 'generation_config.yaml'
            with open(config_file, 'r') as f:
                self.config = yaml.safe_load(f)

        _gen = self.config.get('generation', {})
        _pe = _gen.get('pipeline_envelope', {})
        self.pipeline_run_id: str = new_conversion_run_id()
        self._pipeline_envelope_emit: bool = _pe.get('emit_structured_pipeline_logs', True)
        self._runtime_policy = load_runtime_policy(self.config)
        
        # Initialize components
        self.loader = ManifestLoader(artifacts_dir)

        # Validate agent configuration at startup (Req 8.3)
        agent_config = self.config.get('generation', {})
        try:
            validated = validate_agent_config({
                'gate_b_agent': agent_config.get('gate_b_agent', {}),
                'gate_b_spec_checker': agent_config.get('gate_b_spec_checker', {}),
                'gate_d_agent': agent_config.get('gate_d_agent', {}),
                'idiomatic_agent': agent_config.get('idiomatic_agent', {}),
                'documentation_agent': agent_config.get('documentation_agent', {}),
                'consistency_agent': agent_config.get('consistency_agent', {}),
            })
            logger.info("✅ Agent configuration validated")
        except Exception as e:
            logger.warning(f"⚠ Agent configuration validation failed: {e}. Using defaults.")
        self.template = TemplateRenderer(
            str(Path(__file__).parent.parent / 'templates')
        )
        module_mapping = None
        if consolidated_program_name:
            prog_module = f"{consolidated_program_name}-module"
            module_mapping = {'util-module': prog_module, 'main-module': prog_module}
        self.writer = FileWriter(output_dir, module_mapping=module_mapping)
        self._state_dir = Path(self.writer.output_dir) / ".state"
        safe_mkdir(self._state_dir)
        self._gate_d_governor_persistence_file = str(
            self._state_dir / "gate_d_llm_governor_data.json"
        )
        self._gate_d_usage_persistence_file = str(
            self._state_dir / "gate_d_llm_usage_data.json"
        )
        self.validator = SemanticValidator()
        
        type_consistency_cfg = self.config.get('generation', {}).get('type_consistency', {})
        self.type_consistency_engine = TypeConsistencyEngine(
            max_modifications=type_consistency_cfg.get('max_modifications', 100)
        )
        
        
        reviewer_config = self.config.get('generation', {}).get('reviewer_agent', {})
        self.reviewer_agent = get_reviewer_agent_integration(
            enable_validation=reviewer_config.get('enabled', True),
            enable_correction_cycles=reviewer_config.get('enable_correction_cycles', True),
            max_concurrent_validations=reviewer_config.get('max_concurrent_validations', 4),
            validation_timeout_seconds=reviewer_config.get('validation_timeout_seconds', 30),
            max_correction_iterations=reviewer_config.get('max_correction_iterations', 5),
            correction_timeout_seconds=reviewer_config.get('correction_timeout_seconds', 120)
        )

        testing_cfg = {
            **self.config.get("generation", {}).get("testing", {}),
            **self.config.get("generation", {}).get("gate_e", {}),
        }
        self.testing_orchestrator = TestingOrchestrator(testing_cfg)
        self.testing_report = None
        self._semantic_equivalence_report = None
        self._maven_module_validation_report = None

        self.maven_dependency_manager = MavenDependencyManager()
        self.compilation_validator = JavaCompilationValidator()
        self.healing_module = PostCompilationHealingModule()
        # Gate B.2 repair attempts (serializable) — fed to Gate D so it does not repeat them
        self._gate_b_repair_history: Dict[str, List[dict]] = {}
        self.spring_annotation_validator = SpringAnnotationValidator()
        self.parent_field_validator = ParentFieldValidator()
        self.method_naming_enforcer = MethodNamingEnforcer()
        self.alter_handler = AlterStatementHandler()
        self.cics_generator = CicsCodeGenerator(
            base_package=self.config['project'].get('group_id', 'com.company.cobol')
        )
        self.redefines_generator = RedefinesCodeGenerator()
        self.jpa_integrator = JpaSpringDataIntegrator()
        self.semantic_healer = SemanticLogicHealer()
        
        # Initialize naming utility (CRITICAL FIX #4: needed for entry point generation)
        from utils.naming_utils import NamingUtils
        self.naming = NamingUtils()
        
        # Initialize LLM client (optional for Phase 1)
        llm_config = self.config['generation']['llm']
        try:
            self.llm = LLMClient(
                provider=llm_config.get('provider', 'openai'),
                model=llm_config['model'],
                temperature=llm_config['temperature']
            )
        except ValueError as e:
            logger.warning(f"Warning: {e}")
            logger.warning("LLM features disabled (Phase 3+ will require API key)")
            self.llm = None
        _allow_llm, _reason = self._runtime_policy.allows_llm()
        if self.llm is not None and not _allow_llm:
            logger.warning("Runtime policy disables LLM (%s) — clearing client", _reason)
            self.llm = None
        
        # Initialize Gate D pipeline — deferred to after artifact loading (see below)
        self.gate_d = None
        
        # Initialize generators
        self.pom_gen = PomGenerator(self.template, self.config)
        self.exception_gen = ExceptionGenerator(self.template, self.config)
        self.context_gen = ContextGenerator(self.template, self.config)
        self.util_gen = UtilGenerator(self.template, self.config)
        self.entity_gen = EntityGenerator(self.template, self.config)
        self.config_gen = ConfigGenerator(self.template, self.config)
        self.service_gen = ServiceGenerator(self.template, self.llm, self.config)
        self.repository_gen = RepositoryGenerator(
            self.writer,
            Path(__file__).parent.parent / 'templates'
        )
        self.sql_analyzer = SQLAnalyzer()
        self.dto_gen = DtoGenerator(self.template, self.config)
        self.rowmapper_gen = RowMapperGenerator(self.template, self.config)
        
        # Load artifacts
        logger.info("📦 Loading artifacts...")
        self.manifest = self.loader.load_enriched_manifest()
        self.architecture = self.loader.load_unified_architecture()
        self.ir_files = self.loader.load_ir_files()
        self._consolidation_rules: Dict[str, Any] = {}
        try:
            self._consolidation_rules = self.loader.load_consolidation_rules()
            if self._consolidation_rules.get("semantic_tag_overrides"):
                logger.info(
                    "Loaded consolidation_rules.json (%d override(s))",
                    len(self._consolidation_rules.get("semantic_tag_overrides") or []),
                )
        except Exception:
            self._consolidation_rules = {}
        try:
            from shared.consolidation_rules import apply_consolidation_rules_to_ir
            from shared.semantic_tags import enrich_ir_fields_inplace

            for _pn, _ir in self.ir_files.items():
                enrich_ir_fields_inplace(_ir)
                if self._consolidation_rules:
                    apply_consolidation_rules_to_ir(_ir, self._consolidation_rules)
            logger.info("Semantic tag enrichment applied to IR data_model fields")
        except Exception as e:
            logger.warning("Semantic tag enrichment skipped: %s", e)
        # Load AST files (optional — never blocks init)
        try:
            self.ast_files = self.loader.load_ast_files(
                ir_keys=set(self.ir_files.keys())
            )
            if self.ast_files:
                logger.info(f"🌳 Loaded AST data for {len(self.ast_files)} program(s)")
        except Exception:
            logger.warning("⚠ AST loading failed unexpectedly, continuing without AST data",
                           exc_info=True)
            self.ast_files = {}
        self.program_summaries = self.loader.load_program_summaries()
        # Optional analysis artifacts (CICS, BMS, JCL, DB2)
        self.cics_resources = self.loader.load_cics_resources()
        self.bms_maps = self.loader.load_bms_maps()
        self.batch_schedule = self.loader.load_batch_schedule()
        self.db2_ddl = self.loader.load_db2_ddl()
        self.jcl_metadata = self.loader.load_jcl_metadata()
        self.classification_report = self.loader.load_classification_report()
        self.project_dna = self.loader.load_project_dna()
        self.bms_maps_flat = {}
        self._shared_util_candidates: Dict[str, Any] = {}
        try:
            self._shared_util_candidates = self.loader.load_shared_util_candidates()
            _nc = len(self._shared_util_candidates.get("candidates") or [])
            if _nc:
                logger.info(
                    "Analysis Stage 6.9: shared_util_candidates.json (%d duplicate-logic cluster(s)) — advisory",
                    _nc,
                )
        except Exception:
            self._shared_util_candidates = {}

        logger.info(f"✅ Loaded {len(self.ir_files)} programs")

        self._gate_d_feedback_prompt = load_gate_d_feedback_prompt(
            output_dir=self.writer.output_dir,
        )
        if self._gate_d_feedback_prompt:
            logger.info(
                "Loaded Gate D → Gate B feedback (prior run) for B.1/B.2 prompts — %d char(s)",
                len(self._gate_d_feedback_prompt),
            )

        # Initialize Gate D pipeline (Phase 9 — Compilation & Semantic Healing)
        # Placed after artifact loading so we can use Phase 0 EVR from IR data
        gate_d_cfg = self.config.get('generation', {}).get('gate_d', {})
        if gate_d_cfg.get('enabled', False):
            enhanced_reg = None
            for _prog_name, ir_data in self.ir_files.items():
                evr_dict = ir_data.get(EVR_KEY)
                if evr_dict is not None:
                    try:
                        enhanced_reg = EnhancedVariableRegistry.from_dict(evr_dict)
                    except Exception:
                        enhanced_reg = None
                    break
            if enhanced_reg is None:
                try:
                    enhanced_reg = EnhancedVariableRegistry()
                except Exception:
                    enhanced_reg = None
            # Use first program's IR data for exception detection (Task 12.2)
            # NOTE: ir_data is set at init time for the legacy Governor path.
            # The Deep Agent path passes self.ir_files directly.  For
            # multi-program waves the Governor's exception detection uses
            # only this first program's IR — acceptable because the Governor
            # re-receives per-file context during each healing iteration.
            first_ir_data = next(iter(self.ir_files.values()), None)
            self.gate_d = GateDIntegration(
                enhanced_registry=enhanced_reg,
                llm_client=self.llm,
                config=self.config,
                ir_data=first_ir_data,
                llm_governor_persistence_file=self._gate_d_governor_persistence_file,
                gate_c_llm_governor_persistence_file=self._gate_d_usage_persistence_file,
            )
            logger.info("✅ Gate D full pipeline initialized (Phase 0 EVR)")

        # ISSUE-12: surface Maven compile health in run_conversion / convert-all summaries
        self._last_mvn_compile_success: Optional[bool] = None
        self._maven_compile_ok: Optional[bool] = None
        # Phase A: reactor clean compile probe + conversion_report.json (see architecture/conversion-quality-strategy.md)
        self._reactor_compile_probe_result: Optional[Dict[str, Any]] = None
        self._quality_gate_abort_reason: Optional[str] = None
        self._architecture_lint_messages: Optional[List[str]] = None
        # Structured Gate D outcome for conversion_report.json (Phase 9)
        self._gate_d_report: Optional[Dict[str, Any]] = None
        # Documented routing decision tree (see core/gate_d_path.py)
        self._gate_d_routing: Optional[Dict[str, Any]] = None
        # Pre–Gate D contract drift classification (static errors before full Gate D)
        self._pre_gate_d_contract_result: Optional[Dict[str, Any]] = None
        # Phase 8 (light + optional full Gate C) — surfaced for batch reports / stop-ship
        self.gate_c_phase8_report: Optional[Dict[str, Any]] = None
        self._compilation_report: Optional[Dict[str, Any]] = None

        # Per-program conversion results (stop-ship tracking)
        self.conversion_results: Dict[str, ConversionResult] = {}

        # Gate A Phase 2: class names emitted for shared utilities/exceptions (feeds Gate B prompts)
        self.gate_a_utility_class_names: List[str] = []

        # EVR rederivation counter (Req 8.4) — tracks fields where the EVR
        # did not trust the analysis engine's java_type directly.
        # Per-program dict so each program's resolution_metrics.json gets
        # its own count rather than a cumulative total.
        self._evr_rederivation_counts: Dict[str, int] = {}
        self._current_evr_program: str = "__shared__"
        self._planning_phase_result: Optional[Any] = None

        # ── Formalized Startup Validation Sequence (Req 19.1, 19.2, 19.3) ──
        # Order: config loaded -> validate base_package -> validate LLM env vars
        #        -> init DialectRegistry -> log SQLGlot (pip) status -> init SelfLearning
        #        -> confirm wave_plan.json readable -> (FastAPI :8001 started externally)
        self._run_startup_validation_sequence()

        # Gate B.8: Guaranteed post-LLM validation
        gate_b8_cfg = self.config.get('generation', {}).get('gate_b8', {})
        self.gate_b8 = get_gate_b8_validation(enabled=gate_b8_cfg.get('enabled', True))

        # AST Sanitizer (tree-sitter based post-LLM code cleanup)
        self.ast_sanitizer = None
        if _JavaAstSanitizer:
            try:
                self.ast_sanitizer = _JavaAstSanitizer()
                if self.ast_sanitizer._ast.is_available():
                    logger.info("✅ Tree-sitter AST sanitizer available")
                else:
                    logger.info("⚠ tree-sitter not installed, AST sanitizer disabled")
                    self.ast_sanitizer = None
            except Exception as e:
                logger.warning(f"AST sanitizer init failed: {e}")

        # Phase 0: IR deduplication (when multi-program and enabled)
        if self._should_run_ir_deduplication():
            self._run_ir_deduplication()

        # Phase 0: Shared copybook detection (after IR dedup, before Phase 3 shared DTO generation)
        self.shared_copybooks = {}
        self.copybook_provenance_maps = getattr(self, 'copybook_provenance_maps', None)

        # Build provenance maps from IR field metadata when the analysis
        # engine embedded copybook_source annotations but no explicit
        # provenance maps were passed through.
        if not self.copybook_provenance_maps and self.ir_files:
            built = {}
            for prog_name, ir_data in self.ir_files.items():
                field_map: Dict[str, str] = {}
                for cls in (ir_data.get("data_model") or {}).get("classes", []):
                    for fld in cls.get("fields", []):
                        src = fld.get("copybook_source")
                        if src:
                            field_map[fld.get("name", "")] = src
                if field_map:
                    built[prog_name] = field_map
            if built:
                self.copybook_provenance_maps = built
                logger.info(
                    "[Phase 0] Built provenance maps from IR metadata for %d program(s)",
                    len(built),
                )

        self._run_shared_copybook_detection()
        
        if type_consistency_cfg.get('enabled', True):
            self.type_consistency_report = self.type_consistency_engine.enforce(self.ir_files)
        else:
            self.type_consistency_report = None
        
        # Phase 0: Build Enhanced Variable Registry per program
        from utils.program_field_contract import ir_has_ws_or_linkage_records

        evr_cfg = self.config.get("generation", {}).get("evr", {})
        for program_name, ir_data in self.ir_files.items():
            try:
                evr = EnhancedVariableRegistry()
                evr.register_from_ir_program(ir_data)
                if evr_cfg.get("supplement_from_contract", True):
                    evr.supplement_registry_from_program_field_contract(ir_data)
                if evr_cfg.get("strict_non_empty", False):
                    if ir_has_ws_or_linkage_records(ir_data) and len(
                        evr.field_type_mappings
                    ) == 0:
                        raise ValueError(
                            "Enhanced Variable Registry is empty but IR has "
                            "WORKING-STORAGE/LINKAGE records (strict_non_empty)."
                        )
                evr.finalize_registry()
                ir_data[EVR_KEY] = evr.to_dict()
                logger.info(f"  ✓ Enhanced Variable Registry built for {program_name} "
                            f"({len(evr.field_type_mappings)} fields)")
            except Exception as e:
                logger.warning(f"  ⚠ Enhanced Variable Registry failed for {program_name}: {e}",
                               exc_info=True)

        # Phase 0: Compute complexity tier per program (must precede Phase 4.5
        # Documentation Agent which branches on tier for async/sync dispatch)
        self._tier_classifier = ComplexityTierClassifier()
        for program_name, ir_data in self.ir_files.items():
            try:
                tier_result = self._tier_classifier.classify(ir_data)
                ir_data['_complexity_tier'] = tier_result
                logger.info(f"  ✓ Complexity tier for {program_name}: {tier_result.tier.value} "
                            f"(cc={tier_result.cyclomatic_complexity}, pc={tier_result.paragraph_count})")
            except Exception as e:
                logger.warning(f"  ⚠ Complexity tier classification failed for {program_name}: {e}",
                               exc_info=True)

        # Initialize Architecture Orchestrator (NEW ARCHITECTURE)
        logger.info("🏗️ Initializing Architecture Orchestrator...")
        self.arch_orchestrator = initialize_orchestrator(self.llm, self.config)
        
        # Initialize Blueprint Planner (Phase 4.5 — Gate A.5)
        self.blueprint_planner = BlueprintPlanner(self.config)
        self.blueprints: Dict[str, Dict[str, Any]] = {}
        # Documentation Agent plans (Phase 4.5 — after blueprint planning)
        self._doc_plans: Dict[str, Union[Future, DocumentationPlan]] = {}

        # Initialize architecture for each program (Gate A: Ground Truth & Type Contract)
        for program_name, ir_data in self.ir_files.items():
            try:
                self.arch_orchestrator.initialize_program(
                    program_name, ir_data, self.manifest
                )
                logger.info(f"  ✓ Architecture initialized for {program_name}")
            except Exception as e:
                logger.warning(f"  ⚠ Could not initialize architecture for {program_name}: {e}")
    
    def generate_all(self):
        """Generate complete Java project; always attempts ``conversion_report.json`` in ``finally``."""
        self._reactor_compile_probe_result = None
        self._quality_gate_abort_reason = None
        self._architecture_lint_messages = None
        try:
            self._generate_all_impl()
        except QualityGateFailure as e:
            self._quality_gate_abort_reason = str(e)
            raise
        except Exception as e:
            self._quality_gate_abort_reason = f"{type(e).__name__}: {e}"
            raise
        finally:
            self._sync_gate_d_errors_to_compilation_report()
            self._write_conversion_report()

    def _pipeline_milestone(self, milestone: str, **fields: Any) -> None:
        """Structured [pipeline] log for phase boundaries (grep-friendly)."""
        emit_pipeline_event(
            logger,
            self.pipeline_run_id,
            "phase_milestone",
            enabled=self._pipeline_envelope_emit,
            milestone=milestone,
            **fields,
        )

    def _generate_all_impl(self):
        """Run the 9-phase HLD v7.0 pipeline (see ``generate_all`` doc on class / strategy doc)."""
        log_flow_event("GENERATION_START", gate="Main", component="generate_all")
        emit_pipeline_event(
            logger,
            self.pipeline_run_id,
            "pipeline_start",
            enabled=self._pipeline_envelope_emit,
            phase="generate_all",
            output_dir=str(self.writer.output_dir),
        )
        emit_pipeline_event(
            logger,
            self.pipeline_run_id,
            "runtime_policy_snapshot",
            enabled=self._pipeline_envelope_emit,
            **self._runtime_policy.to_public_dict(),
        )
        logger.info("\n🚀 Starting code generation...")

        # Append mode: when consolidated and repo already exists, skip shared content
        output_path = Path(self.writer.output_dir)
        is_append = (
            self.consolidated_program_name
            and (output_path / "pom.xml").exists()
            and (output_path / "shared-module").exists()
        )

        # Check for shared module freeze marker (Phase A already ran)
        from core.shared_module_generator import is_shared_module_frozen
        shared_frozen = is_shared_module_frozen(str(output_path))
        if shared_frozen:
            is_append = True
            logger.info("[Phase B] Shared module is frozen — skipping shared phases (1-4, 6)")

        # ── Phase 1: Maven Project Structure (Gate A) ──
        if not is_append:
            with FlowTracker("Gate A", "Phase 1 — Maven Structure"):
                logger.info("\n📋 Phase 1: Maven Project Structure")
                self.generate_maven_structure()
                self._run_gate_a_phase1_dependency_resolve()
            self._pipeline_milestone("1_maven_structure")
        else:
            # In append mode, always (re)generate the program-specific module
            # POM from the current consolidated architecture.  This cleans up
            # stale dependencies from previous runs (e.g. a callee module that
            # was in scope before but has since been excluded or not yet
            # converted).
            prog_module = f"{self.consolidated_program_name}-module" if self.consolidated_program_name else None
            if prog_module:
                with FlowTracker("Gate A", "Phase 1 — Maven Structure (program POM only)"):
                    logger.info("\n📋 Phase 1: Generating/refreshing %s/pom.xml", prog_module)
                    self._generate_program_module_pom_only(prog_module, output_path)
                self._pipeline_milestone("1_maven_structure_program_pom_only")
            else:
                self._pipeline_milestone("1_maven_structure_skipped_append")

        # ── Phase 2: Exception Hierarchy + Utilities (Gate A) ──
        # Skip when appending to consolidated repo (shared content already exists)
        if not is_append:
            with FlowTracker("Gate A", "Phase 2 — Exceptions & Utilities"):
                logger.info("\n📋 Phase 2: Exception Hierarchy & Utilities")
                self.generate_exceptions()
                self.generate_cobol_math_utility()
            self._pipeline_milestone("2_exceptions_utilities")
        else:
            self._pipeline_milestone("2_exceptions_utilities_skipped_append_mode")

        # Dialect Detection: run all registered dialect plugins (enriches IR before Phase 3)
        if self.dialect_registry:
            with FlowTracker("Dialect", "Detection"):
                for program_name, ir_data in self.ir_files.items():
                    cobol_source = ir_data.get("raw_source", "")
                    if not cobol_source:
                        continue
                    for plugin in self.dialect_registry.all_plugins:
                        try:
                            # Capability-gated: only call detect() if plugin declares DETECT
                            if not plugin.has_capability(DialectCapability.DETECT):
                                continue
                            result = plugin.detect(cobol_source)
                            if result.detected:
                                # Capability-gated: only call parse() if plugin declares PARSE
                                if plugin.has_capability(DialectCapability.PARSE):
                                    parsed = plugin.parse(cobol_source, program_name)
                                else:
                                    parsed = {}
                                # Capability-gated: only call enrich_ir() if plugin declares ENRICH_IR
                                if parsed and plugin.has_capability(DialectCapability.ENRICH_IR):
                                    plugin.enrich_ir(ir_data, parsed, program_name)
                                    logger.info(f"  [Dialect] {plugin.display_name} enriched IR for {program_name}")
                        except Exception as e:
                            logger.debug(f"  [Dialect] {plugin.name} failed for {program_name}: {e}")

        # ── Phase 3: DTOs, Program Contexts, Shared Copybook Classes (Gate A) ──
        if not is_append:
            with FlowTracker("Gate A", "Phase 3 — DTOs & Contexts"):
                logger.info("\n📋 Phase 3: DTOs, Program Contexts & Shared Copybook Classes")
                self.generate_program_contexts()
                self.generate_shared_copybook_dtos()
                self.generate_bms_dtos()
            self._pipeline_milestone("3_contexts_dtos_copybooks")
        else:
            # Safety net: ensure ProgramContext DTOs exist for all programs in
            # scope even when Phase 3 was skipped (append / frozen shared-module).
            # Phase A may have run with a different program list or may have
            # failed to generate a context for this program.  Controllers and
            # Services generated in later phases reference these DTOs, so a
            # missing ProgramContext causes "cannot find symbol" storms.
            self._ensure_program_contexts_exist(output_path)
            self._pipeline_milestone("3_contexts_dtos_copybooks_skipped_append")

        # ── Phase 4: JPA Entities (Gate A) ──
        if not is_append:
            with FlowTracker("Gate A", "Phase 4 — Entities"):
                logger.info("\n📋 Phase 4: JPA Entities")
                self.generate_entities()
                self.generate_sql_entities()
                self.generate_dtos()
            self._pipeline_milestone("4_entities")
        else:
            self._pipeline_milestone("4_entities_skipped_append")

        # ── Phase 4.5: Blueprint Planning (Gate A.5) ──
        with FlowTracker("Gate A.5", "Phase 4.5 — Blueprint Planning"):
            logger.info("\n📋 Phase 4.5: Blueprint Architecture Planning")
            self.generate_blueprints()
        self._pipeline_milestone("4_5_blueprints")

        # ── Phase 4.5b: Documentation Agent Enrichment ──
        doc_agent_cfg = self.config.get('generation', {}).get('documentation_agent', {})
        if doc_agent_cfg.get('enabled', False) and self.llm:
            with FlowTracker("Doc Agent", "Phase 4.5 — Documentation Enrichment"):
                logger.info("\n📋 Phase 4.5b: Documentation Agent Enrichment")
                for program_name, ir_data in self.ir_files.items():
                    blueprint = self.blueprints.get(program_name)
                    if not blueprint:
                        continue
                    try:
                        tier_result = ir_data.get('_complexity_tier')
                        tier = tier_result.tier if tier_result else ComplexityTier.STANDARD
                        program_summary = self.program_summaries.get(program_name, {})
                        agent = DocumentationAgent(
                            config=doc_agent_cfg,
                            llm_client=self.llm,
                            tier=tier,
                        )
                        result = agent.enrich(blueprint, ir_data, program_summary)
                        self._doc_plans[program_name] = result
                        mode = "sync" if isinstance(result, DocumentationPlan) else "async"
                        logger.info(
                            f"  ✓ Documentation Agent submitted for {program_name} "
                            f"(mode={mode}, tier={tier.value})"
                        )
                    except Exception as e:
                        logger.warning(
                            f"  ⚠ Documentation Agent failed for {program_name}: {e}",
                            exc_info=True,
                        )
            self._pipeline_milestone("4_5b_documentation_agent")
        elif doc_agent_cfg.get('enabled', False) and not self.llm:
            logger.warning(
                "Documentation Agent is enabled in config but no LLM client is available; "
                "skipping documentation enrichment."
            )
            self._pipeline_milestone("4_5b_documentation_agent_skipped_no_llm")

        # ── Phase 5: Services — Gate B (B.1->B.2->B.3->B.7->B.8) ──
        with FlowTracker("Gate B", "Phase 5 — Services"):
            logger.info("\n📋 Phase 5: Services (Gate B)")
            self.generate_services()
        self._pipeline_milestone("5_services_gate_b")

        # ── Phase 6: Spring Data JPA Repositories (Gate A) ──
        if not is_append:
            with FlowTracker("Gate A", "Phase 6 — Repositories"):
                logger.info("\n📋 Phase 6: Repositories")
                self.generate_repositories()
                self.generate_sql_repositories()
                # Validate repository param types against entity field types
                try:
                    from core.phase4_entity_validation import (
                        validate_repository_param_types,
                        build_entity_field_index,
                    )
                    all_ents = list(self.manifest.get("classes", []))
                    all_ents.extend(self.manifest.get("sql_entities", []))
                    ent_idx = build_entity_field_index(all_ents)
                    repo_warnings = validate_repository_param_types(
                        self.manifest.get("repositories", []), ent_idx,
                    )
                    if repo_warnings:
                        logger.info(
                            "  [Phase 6] Fixed %d repository param type mismatch(es)",
                            len(repo_warnings),
                        )
                except Exception as p6_err:
                    logger.warning("  [Phase 6] Repository param validation skipped: %s", p6_err)
            self._pipeline_milestone("6_repositories")
        else:
            self._pipeline_milestone("6_repositories_skipped_append")

        # ── Phase 7: Configuration, Batch Jobs, JCL Runners (Gate A) ──
        with FlowTracker("Gate A", "Phase 7 — Configuration"):
            logger.info("\n📋 Phase 7: Configuration, Batch Jobs & JCL Runners")
            self.generate_configuration()
        self._pipeline_milestone("7_configuration_batch_jcl")

        # ── Resolution Metrics (Req 13) ──
        for program_name, ir_data in self.ir_files.items():
            try:
                self._generate_resolution_metrics(
                    program_name, ir_data,
                    str(self.writer.output_dir),
                )
            except Exception as e:
                logger.warning(
                    f"  [Metrics] Failed for {program_name}: {e}"
                )

        # Summary
        logger.info("\n" + "="*70)
        logger.info("✅ Code generation phases 1-7 complete!")
        summary = self.writer.get_summary()
        logger.info(f"📊 Files generated: {summary['files_written']}")
        logger.info(f"📁 Output directory: {summary['output_dir']}")
        if self.llm:
            logger.info(f"💰 LLM calls: {self.llm.call_count}")
            logger.info(f"💵 Estimated cost: ${self.llm.estimated_cost:.2f}")
        logger.info("="*70)
        if self.type_consistency_report:
            normalized = self.type_consistency_report.get('fields_normalized', 0)
            logger.info(f"[Gate C] Normalized {normalized} field types before generation")

        # Self-Learning: capture conversion data for pattern learning
        if self.learning_system:
            for program_name, ir_data in self.ir_files.items():
                try:
                    self.learning_system.capture_conversion(
                        cobol_ast=ir_data,
                        ir_structure=ir_data,
                        program_name=program_name,
                        method="pipeline",
                    )
                except Exception as e:
                    logger.debug(f"[Learning] Capture failed for {program_name}: {e}")

        # ── Phase 7.5: Maven inter-module dependency validation ──
        self._validate_maven_module_dependencies()

        # ── Phase 8: light type pass + optional full Gate C (generation.gate_c.full_engine_in_phase8) ──
        with FlowTracker("Gate C", "Phase 8 — Type Consistency"):
            logger.info("\n📋 Phase 8: Type Consistency (light; optional full Gate C via config)")
            if self._should_run_type_consistency_phase():
                self._run_type_consistency_phase()
            else:
                self.gate_c_phase8_report = {
                    "phase8_ran": False,
                    "reason": "type_consistency_phase.enabled is false",
                }
        self._pipeline_milestone("8_type_consistency_gate_c")

        # ── Phase 9: Compilation & Semantic Healing — Gate D ──
        with FlowTracker("Gate D", "Phase 9 — Compilation & Healing"):
            logger.info("\n📋 Phase 9: Compilation & Semantic Healing (Gate D)")
            self._run_compilation_healing_pipeline()
        self._pipeline_milestone("9_compilation_healing_gate_d")

        # Post-Gate D: Semantic equivalence validation (IR vs generated Java)
        with FlowTracker("Post-Gate-D", "Semantic Equivalence Validation"):
            self._run_semantic_equivalence_validation()
        self._pipeline_milestone("post_gate_d_semantic_validation")

        # Post-pipeline: Testing
        with FlowTracker("Post-Pipeline", "Testing"):
            self._run_testing_phase()
        self._pipeline_milestone("post_pipeline_testing")

        self._enforce_strict_quality_gates()

        # Refresh summary after Phases 8 & 9 which may write additional files
        summary = self.writer.get_summary()
        self._write_resolved_layout_contract()
        emit_pipeline_event(
            logger,
            self.pipeline_run_id,
            "pipeline_complete",
            enabled=self._pipeline_envelope_emit,
            phase="generate_all",
            files_written=summary["files_written"],
            llm_calls=self.llm.call_count if self.llm else 0,
            output_dir=str(self.writer.output_dir),
        )
        log_flow_event("GENERATION_COMPLETE", gate="Main", component="generate_all",
                      details={"files_written": summary['files_written'], 
                              "llm_calls": self.llm.call_count if self.llm else 0})

    def _write_resolved_layout_contract(self) -> None:
        """Emit canonical ``resolved_layout.json`` at the Maven repo root (layout contract v1)."""
        try:
            proj = self.config.get("project") or {}
            pkgs = self.config.get("packages") or {}
            doc = build_resolved_layout_document(
                output_dir=self.writer.output_dir,
                project_name=proj.get("name") or "cobol-conversion",
                base_package=pkgs.get("base_package") or proj.get("group_id") or "",
                files_written=list(self.writer.files_written),
            )
            self.writer.write_file(
                RESOLVED_LAYOUT_FILENAME,
                json.dumps(doc, indent=2, default=str),
            )
            logger.info(
                "  [Layout] Wrote %s (layout contract v%s)",
                RESOLVED_LAYOUT_FILENAME,
                doc.get("layout_contract_version"),
            )
        except Exception as exc:
            logger.warning("  [Layout] Could not write resolved layout contract: %s", exc)

    def get_generation_summary(self) -> Dict[str, Any]:
        """Writer summary plus compile health for orchestrators (ISSUE-12)."""
        out = self.writer.get_summary()
        if self._maven_compile_ok is not None:
            out["maven_compile_ok"] = self._maven_compile_ok
        if self._compilation_report is not None:
            out["compilation_report"] = self._compilation_report
        if self.testing_report is not None:
            out["testing_report"] = self.testing_report
            out["test_result"] = self.testing_report.get("test_result")
        return out

    def generate_blueprints(self):
        """
        Phase 4.5: Build a blueprint for each program.

        Each program is fully isolated: a failure in one program logs a
        warning with stack trace and produces a minimal fallback blueprint —
        it never halts planning for other programs.
        """
        for program_name, ir_data in self.ir_files.items():
            try:
                # Deserialize and validate EVR
                evr = None
                evr_data = ir_data.get(EVR_KEY)
                if evr_data:
                    evr = EnhancedVariableRegistry.from_dict(evr_data)
                    evr.validate_immutability()  # Detect corrupt / partial serialization

                if evr is None:
                    logger.warning(
                        f"  ⚠ No EVR available for {program_name} — "
                        f"blueprint will be generated with no registry enrichment. "
                        f"All field types will default to 'String'."
                    )
                    blueprint = self._build_minimal_blueprint(program_name, ir_data)
                    self.blueprints[program_name] = blueprint
                    continue

                program_summary = self.program_summaries.get(program_name, {})
                blueprint = self.blueprint_planner.plan(ir_data, evr, program_summary)
                self.blueprints[program_name] = blueprint
                logger.info(
                    f"  ✓ Blueprint for {program_name}: "
                    f"{len(blueprint['entities'])} entities, "
                    f"{len(blueprint['services'][0]['methods'])} methods, "
                    f"persistent={sum(1 for e in blueprint['entities'] if e.get('is_persistent'))}"
                )

            except Exception as e:
                # Full stack trace is mandatory — distinguishes code bugs from data issues.
                logger.warning(
                    f"  ⚠ Blueprint planning failed for {program_name}: {e} — "
                    f"generating minimal fallback blueprint.",
                    exc_info=True,
                )
                self.blueprints[program_name] = self._build_minimal_blueprint(
                    program_name, ir_data
                )

    def _java_type_hint_from_pic_field(self, field: dict) -> str:
        """PIC → Java type for minimal blueprint hints (no EVR / rederivation logging)."""
        pic = (field.get("pic") or "").strip()
        if not pic:
            t = (field.get("type") or field.get("java_type") or "").strip()
            return t or "String"
        info = self._parse_pic_clause(pic)
        if info["has_x"]:
            return "String"
        if info["has_v"]:
            return "java.math.BigDecimal"
        if info["has_9"]:
            return "Integer" if info["total_digits"] <= 9 else "Long"
        return "String"

    def _collect_pic_derived_ws_hints(
        self, ir_data: Dict[str, Any], max_fields: int = 40
    ) -> List[Dict[str, Any]]:
        """PIC-derived working-storage field hints for minimal blueprints (fallback path)."""
        out: List[Dict[str, Any]] = []

        def walk(node: Any) -> None:
            if len(out) >= max_fields:
                return
            if isinstance(node, dict):
                name = (node.get("name") or "").strip()
                pic = (node.get("pic") or "").strip()
                if name and pic:
                    java_t = self._java_type_hint_from_pic_field(node)
                    out.append({
                        "name": name,
                        "pic": pic,
                        "java_type": java_t,
                    })
                for key in ("fields", "children"):
                    for child in node.get(key) or []:
                        walk(child)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        ws = ir_data.get("data_division", {}).get("working_storage") or []
        if not ws:
            dm = ir_data.get("data_model") or {}
            if isinstance(dm, dict):
                ws = dm.get("records") or []
        walk(ws)
        return out[:max_fields]

    def _build_minimal_blueprint(
        self, program_name: str, ir_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Produce a safe minimal blueprint when EVR is absent or plan() fails.

        Contains no entities, one service with unenriched methods from
        qualifying paragraphs, and empty CICS metadata.  Downstream phases
        treat this as degraded mode.
        """
        from utils.naming_utils import NamingUtils
        _pc = NamingUtils.to_pascal_case
        pic_hints = self._collect_pic_derived_ws_hints(ir_data)
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        methods = [
            {
                "name": p["name"],
                "mapped_from_paragraph": p["name"],
                "return_type": "void",
                "parameters": [],
                "required_classes": [],
                "cics_intent": [],
            }
            for p in paragraphs
            if p.get("type") not in EXCLUDED_PARAGRAPH_TYPES
        ]
        return {
            "blueprint_version": BLUEPRINT_SCHEMA_VERSION,
            "artifact_type": "CLI_APP",
            "base_package": f"com.company.{program_name.lower()}",
            "entities": [],
            "enums": [],
            "config_classes": [],
            "services": [
                {
                    "name": f"{_pc(program_name)}Service",
                    "methods": methods,
                    "registry_enhanced": False,
                }
            ],
            "batch_jobs": [],
            "cics_metadata": {"uses_cics": False},
            "file_entity_map": {},
            "registry_metadata": {
                "total_field_mappings": 0,
                "type_validation_errors": 0,
                "enhanced_method_constraints": 0,
                "registry_version": "",
                "pic_derived_working_storage_hints": pic_hints,
            },
            "control_flow_patterns": {},
            "consolidation_map": {},
        }

    def generate_maven_structure(self):
        """Generate Maven POM files"""
        logger.info("  Generating Maven structure...")
        arch = self.consolidated_architecture or self.architecture
        
        # Parent POM
        parent_pom = self.pom_gen.generate_parent_pom(arch)
        self.writer.write_file('pom.xml', parent_pom)
        
        # Module POMs
        arch_modules = arch.get("modules", [])
        for module in arch_modules:
            module_pom = self.pom_gen.generate_module_pom(module)
            self.writer.write_file(f"{module['name']}/pom.xml", module_pom)

    def _regenerate_program_module_pom(self, program_module: str) -> bool:
        """Regenerate a single program-module POM from the consolidated architecture.

        Used in Phase B (append mode) to ensure the module POM reflects the
        current filtered dependency set.  A stale POM from a previous run may
        reference callee modules that are no longer in scope or haven't been
        converted, causing Maven "Could not find artifact" failures.

        Returns True if the POM was regenerated, False if the module was not
        found in the architecture.
        """
        arch = self.consolidated_architecture or self.architecture
        for module in arch.get("modules", []):
            if module.get("name") == program_module:
                module_pom = self.pom_gen.generate_module_pom(module)
                self.writer.write_file(f"{program_module}/pom.xml", module_pom)
                logger.info(
                    "[Phase B] Regenerated %s/pom.xml from current architecture "
                    "(ensures filtered dependencies)",
                    program_module,
                )
                return True
        return False

    def _generate_program_module_pom_only(
        self, program_module: str, output_path: Path
    ) -> None:
        """Generate only the parent POM and this program's module POM.

        Unlike ``generate_maven_structure()`` which writes POMs for ALL
        modules in the architecture (including callee modules that aren't
        being converted in this run), this method:

        1. Builds a scoped parent POM listing only ``shared-module`` and
           modules that actually exist on disk (have source code), plus
           the current program module.
        2. Writes only the current program module's POM (not callee modules).

        This prevents creating empty callee module directories (e.g.
        DATECALC-module) that Maven can't compile, which causes
        "Could not find artifact" failures.
        """
        arch = self.consolidated_architecture or self.architecture
        all_modules = arch.get("modules", [])

        # Find the current program's module definition
        prog_mod_def = None
        for m in all_modules:
            if m.get("name") == program_module:
                prog_mod_def = m
                break

        if prog_mod_def is None:
            # Module not in architecture — fall back to generating from
            # a minimal definition with only shared-module dependency
            logger.warning(
                "[Phase B] %s not found in consolidated architecture; "
                "generating minimal POM",
                program_module,
            )
            group_id = self.config["project"]["group_id"]
            prog_mod_def = {
                "name": program_module,
                "dependencies": [
                    {
                        "groupId": group_id,
                        "artifactId": "shared-module",
                        "version": "${project.version}",
                    }
                ],
            }

        # Build a scoped module list for the parent POM: include ALL
        # module directories on disk that have a pom.xml — not just the
        # current wave's modules.  Maven's -am flag needs every module
        # in the reactor to resolve transitive sibling dependencies.
        scoped_modules: list = []
        seen_module_names: set = set()

        def _append_scoped(mod: Dict[str, Any]) -> None:
            n = mod.get("name")
            if not n or n in seen_module_names:
                return
            scoped_modules.append(mod)
            seen_module_names.add(n)

        group_id = self.config["project"]["group_id"]
        proj_version = self.config["project"]["version"]
        shared_only_dep = [
            {
                "groupId": group_id,
                "artifactId": "shared-module",
                "version": proj_version,
            }
        ]

        # First pass: include modules from the architecture
        for m in all_modules:
            name = m.get("name", "")
            if name == "shared-module":
                _append_scoped(m)
            elif name == program_module:
                _append_scoped(m)

        # Second pass: discover ALL *-module directories on disk that have
        # a pom.xml.  This ensures prior-wave modules (e.g. DATECALC-module)
        # are in the reactor so Maven's -am can resolve them when the
        # current module declares a dependency on them.
        try:
            for entry in sorted(output_path.iterdir(), key=lambda p: p.name):
                if not entry.is_dir():
                    continue
                name = entry.name
                if name in seen_module_names:
                    continue
                if not (entry / "pom.xml").is_file():
                    continue
                # Find the module def in the architecture, or create a stub
                arch_mod = next(
                    (m for m in all_modules if m.get("name") == name), None
                )
                if arch_mod:
                    _append_scoped(arch_mod)
                elif name.endswith("-module") and name != "target":
                    _append_scoped(
                        {"name": name, "dependencies": list(shared_only_dep)}
                    )
        except OSError:
            pass

        # Ensure the program module is in the list
        if program_module not in seen_module_names:
            scoped_modules.append(prog_mod_def)
            seen_module_names.add(program_module)

        # Generate parent POM with scoped modules
        scoped_arch = dict(arch)
        scoped_arch["modules"] = scoped_modules
        parent_pom = self.pom_gen.generate_parent_pom(scoped_arch)
        self.writer.write_file("pom.xml", parent_pom)

        # Filter the program module's dependencies to only reference modules
        # that are in the scoped parent POM.  Dependencies on modules outside
        # the reactor (e.g. DATECALC-module when it's not in this wave's scope)
        # cause "Could not find artifact" failures.
        scoped_mod_def = dict(prog_mod_def)
        scoped_mod_def["dependencies"] = [
            dep for dep in (prog_mod_def.get("dependencies") or [])
            if dep.get("artifactId") in seen_module_names
            or dep.get("artifactId") == "shared-module"
        ]

        # Generate only this program's module POM
        module_pom = self.pom_gen.generate_module_pom(scoped_mod_def)
        self.writer.write_file(f"{program_module}/pom.xml", module_pom)

        logger.info(
            "[Phase B] Generated parent POM with %d module(s) and %s/pom.xml "
            "(scoped to existing modules only)",
            len(scoped_modules),
            program_module,
        )

    def _run_gate_a_phase1_dependency_resolve(self) -> None:
        """Optional ``mvn dependency:resolve`` at reactor root (Gate A Phase 1)."""
        ga = self.config.get("generation", {}).get("gate_a", {})
        p1 = ga.get("phase1_dependency_resolve", {})
        if not p1.get("enabled", False):
            return
        from core.docker_maven import run_dependency_resolve

        comp = self.config.get("generation", {}).get("compilation", {})
        pref = comp.get("maven_preference")
        timeout = int(p1.get("timeout_seconds", 180))
        out = Path(self.writer.output_dir)
        result = run_dependency_resolve(
            out,
            timeout_seconds=timeout,
            maven_preference=pref,
        )
        if result.get("skipped"):
            logger.info(
                "  [Gate A Phase 1] dependency:resolve skipped (no Maven backend) — "
                "see phase1_dependency_resolve.log"
            )
            return
        if result.get("success"):
            logger.info(
                "  [Gate A Phase 1] dependency:resolve succeeded — "
                "see phase1_dependency_resolve.log"
            )
            return
        msg = (result.get("stderr") or result.get("raw_log") or "dependency:resolve failed").strip()
        logger.warning("  [Gate A Phase 1] dependency:resolve failed: %s", msg[:800])
        if p1.get("fail_on_error", False):
            raise QualityGateFailure(
                f"Gate A Phase 1 dependency:resolve failed: {msg[:4000]}"
            )

    def _register_gate_a_utility_class(self, *class_names: str) -> None:
        for raw in class_names:
            n = (raw or "").strip()
            if not n:
                continue
            if n not in self.gate_a_utility_class_names:
                self.gate_a_utility_class_names.append(n)
    
    def generate_exceptions(self):
        """Generate exception hierarchy"""
        logger.info("  Generating exception classes...")
        
        package = f"{self.config['project']['group_id']}.shared.exception"
        
        # Base exception
        base_exception = self.exception_gen.generate_base_exception(package)
        self.writer.write_java_class(
            package, 
            'BusinessException', 
            base_exception,
            module='shared-module'
        )
        self._register_gate_a_utility_class("BusinessException")

        # STOP RUN / EXEC CICS RETURN is modelled as an unchecked control-flow
        # exception so generated services can terminate program execution
        # without introducing checked-exception noise into method signatures.
        stop_run_exception = self.exception_gen.generate_specific_exception(
            {
                'name': 'CobolStopRunException',
                'parent': 'RuntimeException',
                'description': 'Signals COBOL STOP RUN / EXEC CICS RETURN control flow',
            },
            package,
        )
        self.writer.write_java_class(
            package,
            'CobolStopRunException',
            stop_run_exception,
            module='shared-module'
        )
        self._register_gate_a_utility_class("CobolStopRunException")
        
        # Specific exceptions
        exceptions = self.exception_gen.extract_exceptions_from_manifest(self.manifest)
        for exc_def in exceptions:
            exc_code = self.exception_gen.generate_specific_exception(exc_def, package)
            self.writer.write_java_class(
                package,
                exc_def['name'],
                exc_code,
                module='shared-module'
            )
            self._register_gate_a_utility_class(exc_def["name"])
        
        # CICS exception hierarchy (if CICS resources detected)
        if self.cics_resources:
            self._generate_cics_exceptions(package)

        # Taxonomy exception hierarchy — context-aware: only generates
        # subtrees for COBOL features actually used (file I/O, arithmetic,
        # SQL, CICS).  Root CobolRuntimeException is always included.
        self._generate_taxonomy_exceptions()
    
    def generate_cobol_math_utility(self):
        """Generate CobolMath utility class"""
        logger.info("  Generating CobolMath utility...")
        
        package = f"{self.config['project']['group_id']}.util.math"
        cobol_math = self.util_gen.generate_cobol_math_utility(self.ir_files, package)
        # In consolidated mode, CobolMath goes to shared-module (not program-module)
        cobol_math_module = 'shared-module' if self.consolidated_program_name else 'util-module'
        self.writer.write_java_class(
            package,
            'CobolMath',
            cobol_math,
            module=cobol_math_module
        )
        self._register_gate_a_utility_class("CobolMath")
    
    def generate_program_contexts(self):
        """Generate ProgramContext DTOs for all programs"""
        logger.info("  Generating ProgramContext DTOs...")
        
        package = f"{self.config['project']['group_id']}.shared.dto"
        
        for program_name, ir_data in self.ir_files.items():
            context_code = self.context_gen.generate_program_context(
                ir_data,
                program_name,
                package
            )
            
            class_name = f"{self.context_gen.naming.to_pascal_case(program_name)}ProgramContext"
            self.writer.write_java_class(
                package,
                class_name,
                context_code,
                module='shared-module'
            )

    def _ensure_program_contexts_exist(self, output_path: Path) -> None:
        """Ensure ProgramContext DTOs exist on disk for every program in scope.

        Called during Phase B (append mode) after Phase 3 is skipped.  Phase A
        should have generated these, but if a program was added after Phase A
        ran, or Phase A failed for a specific program, the DTO will be missing.
        Controllers and Services reference ``{ProgramName}ProgramContext`` from
        ``shared-module``, so a missing file causes "cannot find symbol" storms
        that the healing module cannot fix (stub guard blocks ProgramContext stubs).

        This method scans the shared-module DTO directory and generates any
        missing ProgramContext classes using the same ``ContextGenerator`` that
        Phase 3 / Phase A uses — ensuring identical output.
        """
        package = f"{self.config['project']['group_id']}.shared.dto"
        package_path = package.replace(".", "/")
        shared_dto_dir = output_path / "shared-module" / "src" / "main" / "java" / package_path

        generated_count = 0
        for program_name, ir_data in self.ir_files.items():
            class_name = f"{self.context_gen.naming.to_pascal_case(program_name)}ProgramContext"
            expected_file = shared_dto_dir / f"{class_name}.java"
            if expected_file.exists():
                continue

            # ProgramContext is missing — generate it now
            logger.warning(
                "[Phase B Safety Net] ProgramContext %s not found in shared-module; "
                "generating on-the-fly for %s",
                class_name,
                program_name,
            )
            try:
                context_code = self.context_gen.generate_program_context(
                    ir_data, program_name, package
                )
                self.writer.write_java_class(
                    package, class_name, context_code, module="shared-module"
                )
                generated_count += 1
            except Exception as e:
                logger.error(
                    "[Phase B Safety Net] Failed to generate ProgramContext %s: %s",
                    class_name,
                    e,
                    exc_info=True,
                )

        if generated_count:
            logger.info(
                "[Phase B Safety Net] Generated %d missing ProgramContext DTO(s) "
                "in shared-module",
                generated_count,
            )

    def generate_bms_dtos(self):
        """
        Generate BMS map DTOs from unified/bms_maps.json for REST contract quality.
        Populates self.bms_maps_flat (map_key -> { map_name, dto_class, fields }) for later use.
        """
        self.bms_maps_flat = {}
        if not self.bms_maps:
            return
        package = f"{self.config['project']['group_id']}.shared.dto"
        mapsets_list = self.bms_maps.get("mapsets") or self.bms_maps.get("maps") or []
        if isinstance(self.bms_maps.get("mapsets"), list):
            mapsets_list = self.bms_maps["mapsets"]
        elif isinstance(self.bms_maps.get("maps"), list):
            mapsets_list = self.bms_maps["maps"]
        if not mapsets_list:
            return
        logger.info("  Generating BMS map DTOs...")
        for ms in mapsets_list:
            mapset_name = (ms.get("mapset") or ms.get("name") or "").strip()
            maps_in_set = ms.get("maps") or ms.get("map_list") or []
            for m in maps_in_set:
                map_name = (m.get("name") or m.get("map") or "").strip() if isinstance(m, dict) else str(m).strip()
                raw_fields = m.get("fields", []) if isinstance(m, dict) else []
                if not map_name:
                    continue
                dto_code = self.dto_gen.generate_bms_dto(map_name, mapset_name, raw_fields, package)
                dto_class = f"{self.naming.to_pascal_case(map_name)}MapDto"
                fields_for_controller = []
                for raw in raw_fields or []:
                    f = self.dto_gen._bms_field_to_java(raw)
                    if f:
                        name = f["name"]
                        cap = name[0].upper() + name[1:] if len(name) > 1 else name.upper()
                        fields_for_controller.append({
                            "name": name,
                            "setter": f"set{cap}",
                            "getter": f"get{cap}",
                        })
                self.writer.write_java_class(
                    package,
                    dto_class,
                    dto_code,
                    module='shared-module'
                )
                key = map_name.upper()
                programs_list = m.get("programs") if isinstance(m, dict) else []
                programs_upper = {str(p).strip().upper() for p in (programs_list or []) if p}
                self.bms_maps_flat[key] = {
                    "map_name": map_name,
                    "mapset_name": mapset_name,
                    "dto_class": dto_class,
                    "fields": fields_for_controller,
                    "programs": programs_upper,
                }
                logger.info(f"    Generated BMS DTO: {dto_class}")

        # Cross-validate BMS DTO fields against SEND MAP/RECEIVE MAP host vars in IR
        self._cross_validate_bms_fields()

    def _cross_validate_bms_fields(self) -> None:
        """Check BMS DTO fields against SEND MAP/RECEIVE MAP host variables in IR.

        For each program that uses a BMS map, extract the host variable names
        from SEND MAP / RECEIVE MAP statements in the IR and compare against
        the BMS DTO field list.  Log warnings for mismatches and add missing
        fields to the DTO's field list so controllers don't hit runtime gaps.
        """
        if not self.bms_maps_flat or not self.ir_files:
            return
        for program_name, ir_data in self.ir_files.items():
            bms_info = self._resolve_bms_map_for_program(program_name)
            if not bms_info:
                continue
            # Collect host variable names from SEND MAP / RECEIVE MAP statements
            host_vars: set = set()
            pd = ir_data.get("procedure_division") or {}
            for para in pd.get("paragraphs") or []:
                for stmt in para.get("statements") or []:
                    stype = (stmt.get("type") or "").upper()
                    if "SEND" in stype or "RECEIVE" in stype:
                        for var in stmt.get("host_variables") or stmt.get("fields") or []:
                            vname = var if isinstance(var, str) else (var.get("name") or "")
                            if vname:
                                host_vars.add(vname.upper().replace("-", "_"))
            if not host_vars:
                continue
            existing = {
                (f.get("name") or "").upper().replace("-", "_")
                for f in bms_info.get("fields") or []
            }
            missing = host_vars - existing
            if missing:
                logger.warning(
                    "[Phase 3] BMS DTO %s: %d host var(s) from %s not in DTO fields: %s",
                    bms_info.get("dto_class"), len(missing), program_name,
                    sorted(missing)[:10],
                )
                # Add missing fields so the DTO covers all host vars
                for var_name in sorted(missing):
                    camel = self.naming.to_camel_case(var_name.replace("_", "-"))
                    cap = camel[0].upper() + camel[1:] if len(camel) > 1 else camel.upper()
                    bms_info.setdefault("fields", []).append({
                        "name": camel,
                        "setter": f"set{cap}",
                        "getter": f"get{cap}",
                    })
    
    def _resolve_bms_map_for_program(self, program_name: str):
        """
        Resolve which BMS map (if any) to use for this CICS/online program.
        Prefer map with programs[] containing this program; else match by map/mapset name.
        Returns dict with dto_class, fields (for mapping) or None.
        """
        if not getattr(self, "bms_maps_flat", {}):
            return None
        pu = program_name.upper()
        for map_key, info in self.bms_maps_flat.items():
            if pu in (info.get("programs") or set()):
                return info
        if pu in self.bms_maps_flat:
            return self.bms_maps_flat[pu]
        for map_key, info in self.bms_maps_flat.items():
            if map_key in pu or pu in map_key:
                return info
        mapset_upper = {info.get("mapset_name", "").strip().upper() for info in self.bms_maps_flat.values()}
        if pu in mapset_upper:
            for map_key, info in self.bms_maps_flat.items():
                if (info.get("mapset_name") or "").strip().upper() == pu:
                    return info
        return None
    
    def generate_shared_copybook_dtos(self):
        """
        Generate shared DTO classes for copybooks used in inter-program communication.
        
        These are NOT JPA entities - they are plain DTOs used for data exchange
        between programs (e.g., MAINPROG calling CALCUTIL with WS-CALC-RECORD).
        """
        logger.info("  Generating shared copybook DTOs...")
        
        # Get DOMAIN classes that are copybook-sourced
        copybook_classes = [
            cls for cls in self.manifest.get('classes', [])
            if cls.get('type') == 'DOMAIN' 
            and cls.get('source_type') == 'copybook'
        ]
        
        if not copybook_classes:
            logger.info("  No copybook-sourced DOMAIN classes found")
            return
        
        generated_count = 0
        
        for cls_def in copybook_classes:
            self._current_evr_program = cls_def['name']
            # Read module and package from manifest
            module = cls_def.get('module', 'shared-module')
            package = cls_def.get('package', f"{self.config['project']['group_id']}.shared.model")
            class_name = cls_def['name']
            mapped_from = cls_def.get('mapped_from', class_name)
            
            # Extract ALL fields from all records
            all_fields = []
            for record in cls_def.get('records', []):
                record_name = record.get('name', '')
                for field in record.get('fields', []):
                    java_type = self._map_field_to_java_type(field)
                    field_info = {
                        'name': field.get('java_name') or self.context_gen.naming.to_camel_case(field['name']),
                        'type': java_type,
                        'cobol_name': field['name'],
                        'pic': field.get('pic', ''),
                        'metadata': field.get('metadata', {})
                    }
                    all_fields.append(field_info)
            
            if not all_fields:
                logger.warning(f"  Skipping {class_name} - no fields found")
                continue
            
            # Get record name for documentation
            record_name = ''
            if cls_def.get('records'):
                record_name = cls_def['records'][0].get('name', '')
            
            # Build template context
            context = {
                'package': package,
                'class_name': class_name,
                'mapped_from': mapped_from,
                'record_name': record_name,
                'fields': all_fields,
                'use_lombok': self.config['generation']['use_lombok']
            }
            
            # Render template
            dto_code = self.template.render('dto/copybook_dto.java.j2', context)
            
            # Write the file
            self.writer.write_java_class(
                package,
                class_name,
                dto_code,
                module=module
            )
            
            generated_count += 1
            logger.info(f"    Generated {class_name} with {len(all_fields)} fields")
        
        logger.info(f"  Generated {generated_count} shared copybook DTOs")
    
    def _map_field_to_java_type(self, field: dict) -> str:
        """Map a field definition to Java type using trust-but-verify EVR pattern.

        Three-branch logic (Req 8.1, 8.2, 8.2a, 8.3):
          1. confidence == 0.0 (and java_type present) -> circuit breaker -> byte[]
          2. confidence >= 0.8 and non-empty java_type -> trust directly
          3. confidence < 0.8 or empty java_type -> re-derive from PIC clause
        """
        # Manifest enrichment stores Java type as ``type``; IR uses ``java_type``.
        java_type = (field.get('java_type') or field.get('type') or '').strip()
        confidence_raw = field.get('resolution_confidence', None)
        if confidence_raw is None:
            # No IR confidence — trust non-empty manifest ``type`` from analysis enrichment.
            confidence = 1.0 if java_type else 0.0
        else:
            confidence = float(confidence_raw)

        # ── Branch 1: Circuit breaker (Req 8.2a) ──
        # confidence == 0.0 signals unresolvable (e.g. circular REDEFINES).
        # Do NOT attempt re-derivation — assign raw byte[].
        if confidence == 0.0 and java_type:
            logger.warning(
                f"Field '{field.get('name')}': confidence=0.0, "
                "circular REDEFINES or unresolvable — assigned raw byte[]"
            )
            self._evr_rederivation_counts[self._current_evr_program] = (
                self._evr_rederivation_counts.get(self._current_evr_program, 0) + 1
            )
            return 'byte[]'

        # ── Branch 2: Trust path (Req 8.1) ──
        if java_type and confidence >= 0.8:
            return java_type

        # ── Branch 3: Re-derive path (Req 8.2, 8.3) ──
        rederived = self._rederive_from_pic(field)
        pic = field.get("pic") or ""
        # PIC-only manifest fields (common for copybooks) — expected, not a warning.
        noisy = bool(java_type) or not pic
        if noisy:
            logger.warning(
                f"EVR_REDERIVATION: field='{field.get('name')}', "
                f"analysis_type='{java_type}', rederived='{rederived}'"
            )
            self._evr_rederivation_counts[self._current_evr_program] = (
                self._evr_rederivation_counts.get(self._current_evr_program, 0) + 1
            )
        else:
            logger.debug(
                "EVR: derived type from PIC for field=%s -> %s",
                field.get("name"),
                rederived,
            )
        return rederived

    @staticmethod
    def _parse_pic_clause(pic: str) -> dict:
        """Parse a COBOL PIC clause string and extract type information.

        Returns a dict with keys:
            has_x:       True if PIC contains X
            has_9:       True if PIC contains 9
            has_s:       True if PIC starts with S (signed)
            has_v:       True if PIC contains V (implicit decimal)
            total_digits: total count of 9s (expanding 9(n) notation)
            digits_after_v: count of 9s after V
        """
        if not pic:
            return {
                "has_x": False, "has_9": False, "has_s": False,
                "has_v": False, "total_digits": 0, "digits_after_v": 0,
            }

        upper = pic.upper().strip()
        has_s = upper.startswith("S")
        has_v = "V" in upper
        has_x = "X" in upper

        total_digits = 0
        digits_after_v = 0
        seen_v = False

        tokens = re.findall(r'[A-Z9]\(\d+\)|[A-Z9]', upper)
        for token in tokens:
            if token == "V":
                seen_v = True
                continue
            if token == "S":
                continue
            m = re.match(r'([A-Z9])\((\d+)\)', token)
            if m:
                ch, count = m.group(1), int(m.group(2))
            else:
                ch, count = token, 1
            if ch == "9":
                total_digits += count
                if seen_v:
                    digits_after_v += count

        has_9 = total_digits > 0
        return {
            "has_x": has_x, "has_9": has_9, "has_s": has_s,
            "has_v": has_v, "total_digits": total_digits,
            "digits_after_v": digits_after_v,
        }

    def _rederive_from_pic(self, field: dict, _depth: int = 0) -> str:
        """Re-derive Java type from PIC clause when EVR confidence is low.

        Enforces a maximum REDEFINES traversal depth of 3 to prevent
        infinite recursion on residual circular chains (Req 8.2a).
        """
        MAX_REDEFINES_DEPTH = 3

        if _depth >= MAX_REDEFINES_DEPTH:
            logger.warning(
                f"Field '{field.get('name')}': REDEFINES traversal depth "
                f"exceeded {MAX_REDEFINES_DEPTH} — assigned byte[]"
            )
            return 'byte[]'

        pic = field.get('pic', '') or ''
        if not pic:
            # Check if type is already specified via legacy path
            if field.get('type'):
                type_map = {
                    'STRING': 'String', 'String': 'String',
                    'INTEGER': 'Integer', 'Integer': 'Integer',
                    'DECIMAL': 'java.math.BigDecimal',
                    'BigDecimal': 'java.math.BigDecimal',
                    'DATE': 'java.time.LocalDate',
                    'LocalDate': 'java.time.LocalDate',
                }
                return type_map.get(field['type'], field['type'])
            return 'String'  # Default fallback

        info = self._parse_pic_clause(pic)

        # PIC X -> String
        if info["has_x"]:
            return 'String'

        # Any V (implicit decimal) -> BigDecimal
        if info["has_v"]:
            return 'java.math.BigDecimal'

        # Numeric (9 or S9) without V
        if info["has_9"]:
            if info["total_digits"] <= 9:
                return 'Integer'
            else:
                return 'Long'

        return 'String'  # Default

    # ── Valid Java RoundingMode enum values ──
    VALID_ROUNDING_MODES = frozenset([
        "HALF_UP", "HALF_DOWN", "HALF_EVEN",
        "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY",
    ])

    def _generate_bigdecimal_init(self, field: dict) -> str:
        """Generate Java BigDecimal initialization code from IR field metadata.

        When java_type == "BigDecimal" and java_precision is not None, produces:
            BigDecimal.ZERO.setScale(java_scale, RoundingMode.<rounding_mode>)

        When java_type == "BigDecimal" and java_precision is None, produces:
            BigDecimal.ZERO
        with a WARNING log recommending re-analysis.

        (Req 9.1, 9.3)
        """
        java_type = field.get("java_type", "")
        java_precision = field.get("java_precision")
        java_scale = field.get("java_scale", 0) or 0
        rounding_mode = field.get("rounding_mode")
        field_name = field.get("name", "UNKNOWN")

        if java_type != "BigDecimal":
            return ""

        if java_precision is not None:
            # Use the field's own rounding_mode, defaulting to DOWN (truncation)
            rm = rounding_mode if rounding_mode in self.VALID_ROUNDING_MODES else "DOWN"
            return (
                f"BigDecimal.ZERO.setScale({java_scale}, "
                f"RoundingMode.{rm})"
            )

        # java_precision is None — unscaled BigDecimal with WARNING
        logger.warning(
            f"Field '{field_name}': BigDecimal without java_precision — "
            "generating unscaled BigDecimal. Re-analysis recommended."
        )
        return "BigDecimal.ZERO"

    def _get_compute_rounding_mode(self, target_field: dict) -> str:
        """Return the rounding mode for a COMPUTE / arithmetic statement.

        Per Req 9.2 (target-field rounding mode precedence):
          - Use the target field's rounding_mode when available and valid.
          - Default to "DOWN" (truncation) when no rounding mode is available,
            matching IBM Enterprise COBOL default arithmetic behaviour.
        """
        rm = target_field.get("rounding_mode")
        if rm and rm in self.VALID_ROUNDING_MODES:
            return rm
        return "DOWN"


    def generate_entities(self):
        """Generate JPA entities from DOMAIN classes"""
        logger.info("  Generating JPA entities...")
        
        # Get DOMAIN classes from manifest
        domain_classes = [
            cls for cls in self.manifest.get('classes', [])
            if cls.get('type') == 'DOMAIN'
        ]
        
        logger.info(f"  Found {len(domain_classes)} DOMAIN classes")
        
        # Filter to only FILE SECTION records (persistent entities)
        # Skip WORKING-STORAGE records (they belong in ProgramContext)
        file_section_entities = []
        
        for entity_def in domain_classes:
            # Skip classes with no fields or single-field utility classes
            if entity_def.get('field_count', 0) <= 1:
                continue
            
            # Check if this is a FILE SECTION record by looking at IR metadata
            mapped_from = entity_def.get('mapped_from', '').upper()
            if self._is_file_section_record(mapped_from):
                file_section_entities.append(entity_def)
            else:
                logger.info(f"  Skipping {entity_def['name']} (WORKING-STORAGE, not a persistent entity)")
        
        logger.info(f"  Generating {len(file_section_entities)} JPA entities (FILE SECTION records only)")
        
        for entity_def in file_section_entities:
            # Validate parent fields for 88-level conditions
            entity_def = self.parent_field_validator.fix_parent_field_types(entity_def)
            
            entity_code = self.entity_gen.generate_entity(entity_def)
            
            package = entity_def.get('package', 'com.company.cobol.shared.model')
            class_name = entity_def['name']
            
            self.writer.write_java_class(
                package,
                class_name,
                entity_code,
                module='shared-module'
            )
        
        # Generate REDEFINES union-type classes if detected in IR
        self._generate_redefines_classes(file_section_entities)

    def generate_configuration(self):
        """Generate Spring Boot configuration files"""
        logger.info("  Generating Spring Boot configuration...")

        group_id = self.config["project"]["group_id"]
        topo = effective_maven_topology(self.manifest, self.consolidated_program_name)
        logger.info(
            "  [manifest] maven_topology=%s (consolidated_program=%r)",
            topo,
            self.consolidated_program_name,
        )
        scan_pkgs = derive_scan_base_packages(
            self.manifest, group_id, self.consolidated_program_name
        )
        entity_pkgs, repo_pkgs = derive_jpa_scan_packages(
            self.manifest, group_id, self.consolidated_program_name
        )

        # Main application class
        package = f"{group_id}.main"
        main_app = self.config_gen.generate_main_application(
            package,
            scan_base_packages=scan_pkgs,
            entity_scan_packages=entity_pkgs,
            repository_scan_packages=repo_pkgs,
        )
        self.writer.write_java_class(
            package,
            'MainApplication',
            main_app,
            module='main-module'
        )
        
        # application.yml
        app_yml = self.config_gen.generate_application_yml()
        self.writer.write_resource(
            'application.yml',
            app_yml,
            module='main-module'
        )
        
        # CICS program names from analysis artifact (treat as ONLINE for endpoint generation)
        cics_program_names = set()
        for p in self.cics_resources.get("programs", []):
            name = p.get("name") if isinstance(p, dict) else p
            if name:
                cics_program_names.add(str(name).strip().upper())
        
        # JCL/batch program names: batch_schedule.sequence + jcl_metadata (treat as BATCH)
        batch_program_names_from_jcl = set()
        sequence_list = self.batch_schedule.get("sequence") or []
        for prog in sequence_list:
            name = prog.get("name") if isinstance(prog, dict) else prog
            if name:
                batch_program_names_from_jcl.add(str(name).strip().upper())
        for prog_name in self.jcl_metadata:
            if prog_name:
                batch_program_names_from_jcl.add(prog_name.strip().upper())
        ir_keys_upper = {k.upper(): k for k in self.ir_files}
        
        # Ordered JCL sequence (program keys that exist in IR) for JclBatchRunner
        jcl_sequence_for_runner = []
        for prog in sequence_list:
            name = (prog.get("name") if isinstance(prog, dict) else prog) or ""
            if not name:
                continue
            name = str(name).strip().upper()
            program_key = ir_keys_upper.get(name)
            if program_key:
                jcl_meta = self.jcl_metadata.get(program_key, {})
                step_name = program_key
                programs_called = jcl_meta.get("programs_called") or []
                for pc in programs_called:
                    if isinstance(pc, dict) and (pc.get("program") or "").upper() == program_key.upper():
                        step_name = pc.get("step") or program_key
                        break
                jcl_sequence_for_runner.append({
                    "program_key": program_key,
                    "step_name": step_name,
                })
        
        # CRITICAL FIX #4: Generate entry points for each program
        logger.info("  Generating application entry points...")
        programs_in_jcl_sequence = {e["program_key"] for e in jcl_sequence_for_runner}

        # Build classification_report lookup: PROGRAM_NAME (upper) -> environment
        classification_env = {}
        if self.classification_report:
            for prog_entry in self.classification_report.get('programs_by_environment', {}).get('Batch', []):
                name = (prog_entry.get('name') if isinstance(prog_entry, dict) else prog_entry) or ''
                if name:
                    classification_env[str(name).strip().upper()] = 'BATCH'
            for prog_entry in self.classification_report.get('programs_by_environment', {}).get('CICS', []):
                name = (prog_entry.get('name') if isinstance(prog_entry, dict) else prog_entry) or ''
                if name:
                    classification_env[str(name).strip().upper()] = 'ONLINE'
            for prog_entry in self.classification_report.get('programs_by_environment', {}).get('Online', []):
                name = (prog_entry.get('name') if isinstance(prog_entry, dict) else prog_entry) or ''
                if name:
                    classification_env[str(name).strip().upper()] = 'ONLINE'

        for program_name, ir_data in self.ir_files.items():
            program_summary = self.program_summaries.get(program_name, {})
            
            # Detect program type; CICS = ONLINE, JCL/batch_schedule = BATCH
            program_type = self.config_gen.detect_program_type(ir_data, program_summary)
            if program_name.upper() in cics_program_names:
                program_type = 'ONLINE'
            elif program_name.upper() in batch_program_names_from_jcl:
                program_type = 'BATCH'
            elif program_name.upper() in classification_env:
                program_type = classification_env[program_name.upper()]
            logger.info(f"    {program_name}: {program_type}")
            
            # Find service definition in manifest
            service_def = self._find_service_definition(program_name)
            # Phase 2.2: Use util.service as default — services are written there, not main.service.
            # Wrong package caused runner import to fail → healing replaced with Object.
            default_svc_pkg = f"{self.config['project']['group_id']}.util.service"
            if service_def:
                service_package = service_def.get('package', default_svc_pkg)
            else:
                service_package = default_svc_pkg
            
            service_class = f"{self.naming.to_pascal_case(program_name)}Service"
            
            if program_type == 'BATCH':
                # If this program is in JCL sequence, skip individual runner (handled by JclBatchRunner)
                if program_name in programs_in_jcl_sequence:
                    logger.info(f"      {program_name}: in JCL sequence, using JclBatchRunner")
                    continue
                # Generate per-program CommandLineRunner
                ctx_cls = f"{self.naming.to_pascal_case(program_name)}ProgramContext"
                actual_ctx = self.writer.find_written_class(ctx_cls)
                if actual_ctx:
                    ctx_cls = actual_ctx
                runner_code = self.config_gen.generate_batch_runner(
                    program_name,
                    service_class,
                    service_package,
                    package,
                    context_class=ctx_cls,
                )
                runner_class = f"{self.naming.to_pascal_case(program_name)}Runner"
                self.writer.write_java_class(
                    package,
                    runner_class,
                    runner_code,
                    module='main-module'
                )
                logger.info(f"      Generated CommandLineRunner: {runner_class}")
            
            elif program_type == 'ONLINE':
                # Prefer BMS map DTO for REST contract when available
                bms_info = self._resolve_bms_map_for_program(program_name)
                context_package = self._resolved_dto_package()
                context_class = f"{self.naming.to_pascal_case(program_name)}ProgramContext"

                # Resolve actual DTO class name from writer's file registry
                # instead of reconstructing from naming conventions (Phase 7 Gap 2)
                actual_ctx = self.writer.find_written_class(context_class)
                if actual_ctx:
                    context_class = actual_ctx

                if bms_info and bms_info.get("fields"):
                    bms_dto = bms_info["dto_class"]
                    actual_bms = self.writer.find_written_class(bms_dto)
                    if actual_bms:
                        bms_dto = actual_bms
                    controller_code = self.config_gen.generate_rest_controller_with_bms(
                        program_name,
                        service_class,
                        service_package,
                        package,
                        bms_dto_class=bms_info["dto_class"],
                        context_class=context_class,
                        context_package=context_package,
                        bms_fields=bms_info["fields"],
                    )
                    logger.info(f"      Using BMS map DTO: {bms_info['dto_class']}")
                else:
                    controller_code = self.config_gen.generate_rest_controller(
                        program_name,
                        service_class,
                        service_package,
                        package
                    )
                controller_class = f"{self.naming.to_pascal_case(program_name)}Controller"
                self.writer.write_java_class(
                    package,
                    controller_class,
                    controller_code,
                    module='main-module'
                )
                logger.info(f"      Generated REST Controller: {controller_class}")
        
        # CICS transaction gateway: one controller mapping transaction IDs to program services
        transactions = self.cics_resources.get("transactions") or []
        if transactions and self.ir_files:
            self._generate_cics_transaction_controller(package, cics_program_names)
        
        # JCL batch: one runner that executes programs in batch_schedule.sequence order
        if jcl_sequence_for_runner:
            self._generate_jcl_batch_runner(package, jcl_sequence_for_runner)

        self._write_batch_jcl_orchestration_doc(jcl_sequence_for_runner, sequence_list)

        ga = self.config.get("generation", {}).get("gate_a", {})
        if ga.get("phase7_component_scan_audit", {}).get("enabled", True):
            log_component_scan_audit(
                Path(self.writer.output_dir),
                self.manifest,
                group_id,
                self.consolidated_program_name,
            )

        # JCL plugin: generate Spring Batch artifacts when in JCL_CONVERSION wave
        # Only invoked in the final wave (wave_type: JCL_CONVERSION) after all
        # COBOL programs are converted. [Req 15.5, 7.11]
        self._generate_jcl_plugin_artifacts(package)

    def _generate_jcl_plugin_artifacts(self, package: str) -> None:
        """Invoke JclDialectPlugin for Spring Batch artifact generation.

        Only executes when:
        - self.dialect_registry is available and contains a JCL plugin
        - The current wave type is JCL_CONVERSION
        - JCL metadata or JCL-enriched IR data is available

        Requirements: 15.5, 7.11
        """
        if not self.dialect_registry:
            return

        jcl_plugin = self.dialect_registry.get("jcl")
        if not jcl_plugin:
            return

        wave_type = self._get_current_wave_type()
        if wave_type != "JCL_CONVERSION":
            return

        base_package = self.config['project'].get('group_id', 'com.company.cobol')
        logger.info("  [JCL Plugin] Generating Spring Batch artifacts (wave_type=JCL_CONVERSION)")

        artifact_count = 0
        for program_name, ir_data in self.ir_files.items():
            blueprint = {}
            try:
                artifacts = jcl_plugin.generate_artifacts(
                    ir_data, blueprint, base_package,
                    wave_type=wave_type,
                )
            except Exception as exc:
                logger.error(
                    f"  [JCL Plugin] Artifact generation failed for {program_name}: {exc}"
                )
                continue

            for artifact in artifacts:
                self.writer.write_file(artifact.relative_path, artifact.content)
                artifact_count += 1

        if artifact_count:
            logger.info(f"  [JCL Plugin] Generated {artifact_count} Spring Batch artifact(s)")
        else:
            logger.info("  [JCL Plugin] No JCL artifacts generated (no JCL jobs found in IR)")

    def _get_current_wave_type(self) -> str:
        """Determine the current wave type from the wave plan.

        Reads wave_plan.json and checks for a JCL_CONVERSION wave.
        Returns the wave_type of the current wave, defaulting to
        'COBOL_CONVERSION' if no wave plan is available.
        """
        artifacts_dir = self.loader.artifacts_dir
        wave_plan_candidates = [
            artifacts_dir / 'wave_plan.json',
            artifacts_dir / 'analysis' / 'wave_plan.json',
        ]
        for path in wave_plan_candidates:
            if path.exists():
                try:
                    with open(path, 'r') as f:
                        data = json.load(f)
                    # Check if any wave has JCL_CONVERSION type
                    for wave in data.get('waves', []):
                        if wave.get('wave_type') == 'JCL_CONVERSION':
                            return 'JCL_CONVERSION'
                    return 'COBOL_CONVERSION'
                except (OSError, json.JSONDecodeError):
                    return 'COBOL_CONVERSION'
        return 'COBOL_CONVERSION'

    def _generate_jcl_batch_runner(self, package: str, jcl_sequence_for_runner: list):
        """Generate JclBatchRunner that runs batch programs in JCL sequence order."""
        base_package = self.config['project'].get('group_id', 'com.company.cobol')
        context_package = self._resolved_dto_package()
        service_package_base = f"{base_package}.util.service"
        steps = []
        for e in jcl_sequence_for_runner:
            program_key = e["program_key"]
            step_name = e["step_name"]
            service_class = f"{self.naming.to_pascal_case(program_key)}Service"
            context_class = f"{self.naming.to_pascal_case(program_key)}ProgramContext"
            service_def = self._find_service_definition(program_key)
            service_package = service_def.get("package", service_package_base) if service_def else service_package_base
            steps.append({
                "step_name": step_name,
                "program_name": program_key,
                "service_class": service_class,
                "service_package": service_package,
                "service_variable": self.naming.to_camel_case(service_class),
                "context_class": context_class,
            })
        runner_code = self.config_gen.generate_jcl_batch_runner(steps, package, context_package)
        self.writer.write_java_class(
            package,
            "JclBatchRunner",
            runner_code,
            module='main-module'
        )
        logger.info(f"      Generated JclBatchRunner with {len(steps)} step(s) from JCL/batch_schedule")

    def _write_batch_jcl_orchestration_doc(
        self,
        jcl_sequence_for_runner: List[dict],
        sequence_list: List[Any],
    ) -> None:
        """ISSUE-11: document full JCL step order vs per-module Spring Boot runners."""
        if not sequence_list and not (self.jcl_metadata or {}):
            return
        lines: List[str] = [
            "# Batch / JCL orchestration (generated)\n\n",
            "This file summarizes how the **original JCL job** relates to generated Java.\n\n",
            "## Design note\n\n",
            "- **`JclBatchRunner`** (when generated) invokes program services in **batch_schedule** order "
            "inside **one** Spring Boot application for programs present in IR.\n",
            "- **Per-program `CommandLineRunner`** classes may still exist for programs **not** folded "
            "into the consolidated JCL sequence, or when only a subset of steps is converted.\n",
            "- For operations that need **strict OS/JCL semantics** (COND=, DD DISP=, …), chain processes "
            "externally (shell, Kubernetes steps, Spring Batch) using this order as the contract.\n\n",
            "## Steps from `unified/batch_schedule.json` (raw)\n\n",
        ]
        for i, prog in enumerate(sequence_list, start=1):
            name = prog.get("name") if isinstance(prog, dict) else prog
            step = prog.get("step") if isinstance(prog, dict) else None
            extra = f" — step `{step}`" if step else ""
            lines.append(f"{i}. `{name}`{extra}\n")
        lines.append("\n## Steps wired into `JclBatchRunner` (IR-backed)\n\n")
        if not jcl_sequence_for_runner:
            lines.append("_None — no batch_schedule entries matched loaded IR programs._\n")
        else:
            for i, step in enumerate(jcl_sequence_for_runner, start=1):
                lines.append(
                    f"{i}. **{step.get('step_name', '?')}** → program `{step.get('program_key', '?')}`\n"
                )
        lines.append("\n## JCL metadata keys (from analysis)\n\n")
        for k in sorted((self.jcl_metadata or {}).keys()):
            lines.append(f"- `{k}`\n")
        try:
            self.writer.write_file("docs/BATCH_JCL_ORCHESTRATION.md", "".join(lines))
            logger.info("      Wrote docs/BATCH_JCL_ORCHESTRATION.md")
        except Exception as e:
            logger.warning(f"      Could not write BATCH_JCL_ORCHESTRATION.md: {e}")
    
    def _generate_cics_transaction_controller(self, package: str, cics_program_names: set):
        """Generate CicsTransactionController that routes transaction ID to program service."""
        transactions = self.cics_resources.get("transactions") or []
        base_package = self.config['project'].get('group_id', 'com.company.cobol')
        context_package = self._resolved_dto_package()
        service_package_base = f"{base_package}.util.service"
        entries = []
        ir_program_keys_upper = {k.upper(): k for k in self.ir_files}
        for txn in transactions:
            txn_id = txn.get("name") or txn.get("transaction_id") if isinstance(txn, dict) else str(txn)
            program = txn.get("program") if isinstance(txn, dict) else None
            if not txn_id or not program:
                continue
            program_key = ir_program_keys_upper.get(program.upper().strip())
            if not program_key:
                logger.debug(f"CICS transaction {txn_id} -> program {program} not in IR, skipping")
                continue
            service_class = f"{self.naming.to_pascal_case(program_key)}Service"
            context_class = f"{self.naming.to_pascal_case(program_key)}ProgramContext"
            service_def = self._find_service_definition(program_key)
            service_package = service_def.get("package", service_package_base) if service_def else service_package_base
            method_name = "execute" + "".join(c if c.isalnum() else "_" for c in txn_id)
            entries.append({
                "transaction_id": txn_id,
                "method_name": method_name,
                "program_name": program_key,
                "service_class": service_class,
                "service_package": service_package,
                "service_variable": self.naming.to_camel_case(service_class),
                "context_class": context_class,
            })
        if not entries:
            return
        controller_code = self.config_gen.generate_cics_transaction_controller(
            entries, package, context_package
        )
        self.writer.write_java_class(
            package,
            "CicsTransactionController",
            controller_code,
            module='main-module'
        )
        logger.info(f"      Generated CICS transaction controller with {len(entries)} transaction(s)")

    
    def _resolve_program_key_for_service_class(self, service_class: str) -> Optional[str]:
        """Map ``FooService`` to IR program key (e.g. ``FOO``) when PascalCase matches."""
        s = (service_class or "").strip()
        if not s.endswith("Service"):
            return None
        base = s[:-7]
        for key in self.ir_files:
            try:
                if self.naming.to_pascal_case(key) == base:
                    return key
            except Exception:
                continue
        return None

    def generate_services(self):
        """Generate Spring service classes from COBOL programs"""
        logger.info("  Generating service classes...")
        emit_pipeline_event(
            logger,
            self.pipeline_run_id,
            "phase_services_start",
            enabled=self._pipeline_envelope_emit,
            phase="5_services",
            program_count=len(self.ir_files),
        )
        self._run_planning_phase()

        # Default package (will be overridden by manifest if available)
        # FIX: Use util.service instead of main.service for consistency
        default_package = f"{self.config['project']['group_id']}.util.service"
        
        # Get FILE SECTION entities for context
        file_section_entities = [
            cls for cls in self.manifest.get('classes', [])
            if cls.get('type') == 'DOMAIN' and self._is_file_section_record(cls.get('mapped_from', '').upper())
        ]
        
        # Get FILE SECTION repository names
        file_section_repositories = [
            f"{entity['name']}Repository"
            for entity in file_section_entities
        ]

        # ── v1.3: Instantiate ComplexityInventory once per conversion run (R9.5) ──
        inventory = ComplexityInventory(output_dir=self.writer.output_dir)
        self.sql_analyzer.complexity_inventory = inventory
        
        for program_name, ir_data in self.ir_files.items():
            _llm_prog_start = self.llm.call_count if self.llm else 0
            emit_pipeline_event(
                logger,
                self.pipeline_run_id,
                "program_service_start",
                enabled=self._pipeline_envelope_emit,
                program_name=program_name,
            )
            # ── Deserialize Enhanced Variable Registry (graceful degradation) ──
            enhanced_registry = None
            evr_data = ir_data.get(EVR_KEY)
            if evr_data:
                try:
                    enhanced_registry = EnhancedVariableRegistry.from_dict(evr_data)
                    enhanced_registry.validate_immutability()
                    try:
                        enhanced_registry.apply_semantic_tags_from_ir(ir_data)
                    except Exception:
                        pass
                except Exception as e:
                    logger.warning(
                        f"  ⚠ Enhanced registry deserialization failed for {program_name}: {e}. "
                        f"Falling back to GroundTruthRegistry for Gate B.1.",
                        exc_info=True
                    )
                    enhanced_registry = None
            else:
                logger.warning(
                    f"  ⚠ Enhanced registry absent for {program_name}. "
                    f"Falling back to GroundTruthRegistry for Gate B.1."
                )

            # ── Stop-ship check for fallback IR ──
            result = self.conversion_results.setdefault(
                program_name, ConversionResult(program_name)
            )
            result.conversion_run_id = self.pipeline_run_id
            if ir_data.get('ir_source') == 'fallback':
                result.failure_kind = FailureKind.DATA.value
                result.quarantine_recommended = True
                result.stop_ship = True
                result.stop_ship_reason = (
                    "Conversion used fallback IR — analysis engine IR was missing. "
                    "Manual review required."
                )
                logger.warning(
                    f"  🛑 STOP_SHIP set for {program_name}: {result.stop_ship_reason}"
                )
                blocked, pol_reason = self._runtime_policy.blocks_fallback_ir_conversion()
                if blocked:
                    result.policy_skipped_service_generation = True
                    emit_pipeline_event(
                        logger,
                        self.pipeline_run_id,
                        "program_quarantined_fallback_ir",
                        enabled=self._pipeline_envelope_emit,
                        program_name=program_name,
                        reason=pol_reason,
                    )
                    logger.warning(
                        "  Runtime policy skips Gate B service generation for %s (%s)",
                        program_name,
                        pol_reason,
                    )
                    self._finalize_program_llm_calls(program_name, _llm_prog_start)
                    continue

            # Get program summary
            program_summary = self.program_summaries.get(program_name, {})
            
            if not program_summary:
                logger.warning(f"  No summary found for {program_name}, skipping")
                self._finalize_program_llm_calls(program_name, _llm_prog_start)
                continue
            
            # Find service definition in manifest for this program
            service_def = self._find_service_definition(program_name)
            
            if service_def:
                # Read from manifest (not hardcoded!)
                package = service_def.get('package', default_package)
                module = service_def.get('module', 'util-module')
                service_dependencies = service_def.get('dependencies', [])
                # Get working_storage_variables with condition_names for dynamic 88-level lookup
                manifest_variables = service_def.get('working_storage_variables', [])
            else:
                # Fallback for programs not in manifest
                package = default_package
                module = 'main-module'
                service_dependencies = []
                manifest_variables = []

            # Phase 4.1: Fallback — when manifest dependencies empty, derive from IR called_programs
            if not service_dependencies:
                called = (
                    ir_data.get('called_programs')
                    or ir_data.get('metadata', {}).get('called_programs')
                    or []
                )
                if called:
                    service_dependencies = [
                        f"{self.naming.to_pascal_case(p)}Service"
                        for p in called
                        if isinstance(p, str) and p.strip()
                    ]
                    if service_dependencies:
                        logger.info(
                            f"  [Fallback] service_dependencies from IR called_programs: %s",
                            service_dependencies,
                        )
            
            # Get SQL entities for this program
            sql_entities = self.sql_analyzer.extract_entities_from_ir(ir_data)

            # Enrich with DB2 DDL (authoritative column types/nullability)
            # Must happen before _build_sql_entity_catalog so that entity
            # catalog columns have DDL types, not heuristic-inferred types.
            if self.db2_ddl:
                sql_entities = self.sql_analyzer.enrich_entities_from_ddl(
                    sql_entities, self.db2_ddl,
                )

            # Phase 4 cross-checks: entity type vs SQL usage + SQL/FILE dedup
            try:
                from core.phase4_entity_validation import (
                    cross_check_entity_types_against_sql,
                    deduplicate_sql_vs_file_entities,
                )
                # Cross-check entity field types against SQL usage context
                type_warnings = cross_check_entity_types_against_sql(
                    file_section_entities, ir_data,
                )
                if type_warnings:
                    logger.info(
                        "  [Phase 4] Fixed %d entity field type(s) from SQL context for %s",
                        len(type_warnings), program_name,
                    )
                # Deduplicate SQL entities against FILE SECTION entities
                file_section_entities, sql_entities = deduplicate_sql_vs_file_entities(
                    file_section_entities, sql_entities,
                )
            except Exception as p4_err:
                logger.warning("  [Phase 4] Entity validation skipped: %s", p4_err)

            # Build combined entities list
            all_entities = list(file_section_entities)
            for sql_entity in sql_entities:
                all_entities.append({
                    'name': sql_entity['class_name'],
                    'package': f"{self.config['project']['group_id']}.shared.model"
                })
            
            # Build combined repositories list with custom methods (SQL-derived)
            sql_repositories = [
                f"{sql_entity['class_name']}Repository"
                for sql_entity in sql_entities
            ]

            cursor_methods = self.sql_analyzer.extract_cursor_methods(
                ir_data,
                dto_package=f"{self.config['project']['group_id']}.shared.dto"
            )
            cursor_methods_by_table = {}
            for method in cursor_methods:
                table = method.get('repository_table', '')
                cursor_methods_by_table.setdefault(table.upper(), []).append(method)

            # ── v1.3: Build entity catalog with PK metadata for SQLAnalyzer (R5, R7) ──
            # Enrich sql_entities with primary_key_fields / primary_key_columns
            # so that extract_repository_methods can use the v1.3 entity-catalog
            # path (composite-PK superset matching, update classification, telemetry).
            sql_entity_catalog = self._build_sql_entity_catalog(sql_entities)

            sql_repo_methods = {}
            for sql_entity in sql_entities:
                methods = self.sql_analyzer.extract_repository_methods(
                    ir_data,
                    sql_entity['class_name'],
                    entity_catalog=sql_entity_catalog,
                )
                table_name = sql_entity.get('table_name', '').upper()
                methods.extend(cursor_methods_by_table.get(table_name, []))
                sql_repo_methods[f"{sql_entity['class_name']}Repository"] = methods

            all_repositories = file_section_repositories + sql_repositories
            
            # Generate service with entities and repositories
            # Extract DTO definitions for cursor mapping
            cursor_dtos = self.sql_analyzer.extract_dtos_from_ir(ir_data)

            class_name = f"{self.service_gen.naming.to_pascal_case(program_name)}Service"

            gb_cfg = self.config.get("generation", {}).get("gate_b", {})
            if gb_cfg.get("phase5_prompt_enrichment", True):
                entity_field_catalog = build_entity_field_catalog(
                    file_section_entities, sql_entities,
                )
                callee_service_signatures = build_callee_service_signatures(
                    service_dependencies,
                    self.blueprints,
                    self._resolve_program_key_for_service_class,
                )
            else:
                entity_field_catalog = []
                callee_service_signatures = []

            # ── Self-Learning: check for matching pattern before LLM call ──
            # When combined_score >= 0.6, skip B.1 LLM call and use matched pattern
            # (Req 5.9, 9.5 — optional layer, degrades gracefully)
            _used_learned_pattern = False
            service_code = None
            if self.learning_system is not None:
                try:
                    adaptation = self.learning_system.convert_with_learning(ir_data)
                    if adaptation.java_code and adaptation.confidence >= 0.6:
                        service_code = adaptation.java_code
                        _used_learned_pattern = True
                        logger.info(
                            f"  [Self-Learning] Using learned pattern for {class_name} "
                            f"(confidence={adaptation.confidence:.2f}, pattern={adaptation.pattern_id})"
                        )
                except Exception as e:
                    logger.warning(f"  [Self-Learning] Pattern lookup failed for {class_name}: {e}")

            # Persist on ConversionResult so _run_idiomatic_phase() can read it
            result._used_learned_pattern = _used_learned_pattern
            result.gate_b_trace = {
                "pipeline_order": "B.1 → B.1.5 → B.2 → B.3 → B.7 → B.8",
                "boundaries": {
                    "b1_5": "IR vs Java drift (Spec-Checker); optional LLM repair",
                    "b2": "Compiler-feedback loop (Deep Agent or Reviewer); not IR drift",
                },
            }

            # ── Gate B.1: LLM Generation — skipped when self-learning matched ──
            if service_code is None:
                blueprint = self.blueprints.get(program_name)

                # ── Resolve Documentation Agent plan for this program ──
                resolved_doc_plan = None
                raw_doc_plan = self._doc_plans.get(program_name)
                if raw_doc_plan is not None:
                    if isinstance(raw_doc_plan, DocumentationPlan):
                        # COMPLEX tier: already resolved synchronously
                        resolved_doc_plan = raw_doc_plan
                    elif isinstance(raw_doc_plan, Future):
                        # SIMPLE/STANDARD tier: check if Future is done
                        if raw_doc_plan.done():
                            try:
                                resolved_doc_plan = raw_doc_plan.result()
                            except ValueError:
                                # Malformed JSON — treat as unresolved, log parse failure
                                logger.warning(
                                    f"  [Doc Agent] Malformed JSON for {program_name} — "
                                    f"generating without documentation hints"
                                )
                            except Exception as e:
                                logger.warning(
                                    f"  [Doc Agent] Future resolution failed for {program_name}: {e} — "
                                    f"generating without documentation hints"
                                )
                        else:
                            logger.info(
                                f"  [Doc Agent] Future not yet resolved for {program_name} — "
                                f"generating without documentation hints"
                            )

                service_code = self.service_gen.generate_service(
                    program_name,
                    program_summary,
                    ir_data,
                    package,
                    entities=all_entities,
                    repositories=all_repositories,
                    repository_methods=sql_repo_methods,
                    cursor_dtos=cursor_dtos,
                    service_dependencies=service_dependencies,
                    manifest_variables=manifest_variables,  # DYNAMIC 88-level condition lookup
                    manifest=self.manifest,  # Pass manifest for repository package lookup
                    enhanced_registry=enhanced_registry,
                    ground_truth_registry=getattr(self.arch_orchestrator.get_program_context(program_name), 'registry', None),
                    blueprint=blueprint,
                    doc_plan=resolved_doc_plan,
                    program_artifact_context=build_program_artifact_context(
                        program_name, ir_data,
                        self.cics_resources, self.bms_maps, self.bms_maps_flat,
                        self.batch_schedule, self.jcl_metadata, self.db2_ddl,
                    ),
                    gate_a_signatures=build_gate_a_signatures(
                        program_name, self.bms_maps_flat,
                        file_section_entities, file_section_repositories,
                        sql_entities, sql_repo_methods, self.cics_resources,
                        utility_class_names=self.gate_a_utility_class_names,
                    ),
                    entity_field_catalog=entity_field_catalog,
                    callee_service_signatures=callee_service_signatures,
                    gate_d_feedback=self._gate_d_feedback_prompt or None,
                    intra_run_hints=self._intra_run_cache.build_prompt_supplement(
                        [s for p in (ir_data.get("procedure_division") or {}).get("paragraphs") or []
                         for s in (p.get("statements") or [])][:20]
                    ) if hasattr(self, "_intra_run_cache") else None,
                )

                # ── Self-Learning: capture new conversion for training ──
                # After B.1 LLM generation, pass COBOL paragraph + Java code for pattern capture
                # (Req 5.10, 9.1–9.6 — optional layer, degrades gracefully)
                if self.learning_system is not None:
                    try:
                        self.learning_system.capture_conversion(
                            cobol_ast=ir_data,
                            ir_structure=ir_data,
                            java_code=service_code,
                            method="llm",
                            program_name=program_name,
                        )
                    except Exception as e:
                        logger.warning(f"  [Self-Learning] Pattern capture failed for {class_name}: {e}")

            # ── Gate B.2: Reviewer Agent — multi-agent validation ──
            # Self-learning bypass: skip Gate B entirely when pattern score >= 0.6
            if _used_learned_pattern:
                result.gate_b_trace["b1_5"] = {"skipped": "self_learning_bypass"}
                result.gate_b_trace["b2"] = {"skipped": "self_learning_bypass"}
                logger.info(
                    "  [Gate B pipeline] %s: B.1.5 and B.2 skipped (self-learning bypass)",
                    class_name,
                )
                logger.info(
                    f"  [Self-Learning Bypass] Skipping Gate B.2 for {class_name} "
                    f"— cached pattern used (score >= 0.6)"
                )
            else:
                # ── Gate B.1.1 — ProgramContext type alignment check ──
                # Validate that the LLM-generated service only references its
                # own ProgramContext type.  Foreign context types (from sibling
                # programs) cause compilation failures in multi-wave builds.
                ctx_violations = self._validate_context_type_alignment(
                    service_code, program_name
                )
                if ctx_violations:
                    logger.warning(
                        "  [Gate B.1.1] %s: foreign ProgramContext detected — "
                        "coercing to %sProgramContext: %s",
                        class_name,
                        self.naming.to_pascal_case(program_name),
                        ctx_violations,
                    )
                    service_code = self._coerce_service_program_context_type(
                        service_code, program_name,
                    )
                    result.gate_b_trace["b1_1_context_alignment"] = {
                        "violations": ctx_violations,
                        "coerced": True,
                    }
                else:
                    result.gate_b_trace["b1_1_context_alignment"] = {"clean": True}

                _gen = self.config.get('generation', {})
                _spec_cfg = _gen.get('gate_b_spec_checker', {})
                _gb_cfg = _gen.get('gate_b_agent', {})
                logger.info(
                    "  [Gate B pipeline] %s: order B.1→B.1.5→B.2→B.3→B.5→B.6→B.7→B.8 | "
                    "spec_checker=%s gate_b_deep=%s gate_b8=%s",
                    class_name,
                    _spec_cfg.get('enabled', False),
                    _gb_cfg.get('enabled', False),
                    bool(self.gate_b8),
                )

                # Gate B.1.5 — Spec-Checker (IR vs Java drift) + repair before compile loop
                spec_cfg = _spec_cfg
                if spec_cfg.get('enabled', False):
                    try:
                        spec_agent = GateBSpecCheckerAgent(
                            config=spec_cfg,
                            llm_client=self.llm,
                            ir_data=ir_data,
                        )
                        spec_res = spec_agent.run(service_code)
                        service_code = spec_res.service_code
                        result.gate_b_trace["b1_5"] = {
                            "enabled": True,
                            "paragraphs_checked": len(spec_res.drift_findings),
                            "methods_repaired": list(spec_res.methods_repaired),
                            "repair_iterations": spec_res.repair_iterations_used,
                        }
                        logger.info(
                            f"  [Gate B.1.5 Spec-Checker] {class_name}: "
                            f"paragraphs_checked={len(spec_res.drift_findings)}, "
                            f"methods_repaired={len(spec_res.methods_repaired)}, "
                            f"repair_iterations={spec_res.repair_iterations_used}"
                        )
                    except Exception as exc:
                        result.gate_b_trace["b1_5"] = {
                            "enabled": True,
                            "error": str(exc),
                        }
                        logger.warning(
                            f"  [Gate B.1.5 Spec-Checker] failed for {class_name}: {exc} "
                            f"— continuing with current service code"
                        )
                else:
                    result.gate_b_trace["b1_5"] = {"enabled": False}

                # Check if Gate B Deep Agent is enabled
                gate_b_agent_cfg = self.config.get('generation', {}).get('gate_b_agent', {})
                if gate_b_agent_cfg.get('enabled', False):
                    # Use GateBDeepAgent: compile -> classify -> correct -> recompile loop
                    try:
                        tier_result = ir_data.get('_complexity_tier')
                        tier = tier_result.tier if tier_result else ComplexityTier.STANDARD

                        _pkg = get_config()
                        gate_b_blueprint = {
                            "entities": [
                                {
                                    "name": entity.get('name'),
                                    "fields": entity.get('fields', []),
                                    "package": entity.get('package')
                                }
                                for entity in file_section_entities if entity.get('name')
                            ],
                            "program_name": program_name,
                            "dto_package": _pkg.dto_package,
                            "exception_package": _pkg.exception_package,
                        }
                        if blueprint:
                            gate_b_blueprint.update({
                                k: v for k, v in blueprint.items()
                                if k not in gate_b_blueprint
                            })

                        # Build classpath from Phase 2–4 compiled classes and stub repositories
                        gate_b_classpath = os.path.join(
                            self.writer.output_dir, "target", "classes"
                        )

                        # Generate stub .java files for all service classes from blueprints
                        # so Gate B.2 javac doesn't report phantom "cannot find symbol" errors
                        # for services that haven't been generated yet (B.2 Gap fix).
                        self._ensure_service_stubs_for_gate_b(gate_b_classpath, program_name)

                        _pkg_path = package.replace(".", "/")
                        gate_b_service_rel = (
                            f"{module}/src/main/java/{_pkg_path}/{class_name}.java"
                        ).replace("\\", "/")

                        gate_b_agent = GateBDeepAgent(
                            config=gate_b_agent_cfg,
                            llm_client=self.llm,
                            enhanced_registry=enhanced_registry,
                            blueprint=gate_b_blueprint,
                            ir_data=ir_data,
                            classpath=gate_b_classpath,
                            compile_fn=self.compilation_validator.validate_project_compilation,
                            tier=tier,
                            seed_cache=getattr(self.service_gen, '_seed_cache', None),
                            phase1_corrections=getattr(
                                self.service_gen, '_phase1_corrections', None,
                            ),
                            project_root=self.writer.output_dir,
                            service_rel_path=gate_b_service_rel,
                            gate_d_feedback=self._gate_d_feedback_prompt or None,
                        )
                        gate_b_result = gate_b_agent.run(service_code)
                        service_code = gate_b_result.service_code

                        # Ensure critical imports survive Gate B.2 LLM rewrites
                        service_code = self._coerce_service_program_context_type(
                            service_code, program_name,
                        )
                        service_code = self._ensure_critical_imports(
                            service_code, program_name, package,
                        )

                        # ── Post-Gate-B.2 deterministic fixes ──────────────────────
                        # The Pre-flight LLM regeneration in Gate B.2 bypasses
                        # per-method _post_process_llm_code. Run entity setter type
                        # coercion and ctx method casing fixes on the full service
                        # code so type mismatches don't leak into Gate D.
                        try:
                            _post_b2_vm = self.service_gen._build_variable_mapping(ir_data)
                            self.service_gen._entity_field_catalog = entity_field_catalog
                            service_code = self.service_gen._fix_context_method_hallucinations(
                                service_code, _post_b2_vm,
                            )
                            service_code = self.service_gen._fix_entity_setter_type_coercion(
                                service_code, _post_b2_vm,
                            )
                            service_code = self.service_gen._fix_complex_setter_arg_coercion(
                                service_code, _post_b2_vm,
                            )
                            service_code = self.service_gen._fix_local_var_decl_coercion(
                                service_code, _post_b2_vm,
                            )
                        except Exception as _post_b2_exc:
                            logger.warning(
                                "  [Post-Gate-B.2] Deterministic fix pass failed: %s",
                                _post_b2_exc,
                            )

                        for mname, attempts in gate_b_result.repair_history.items():
                            converted = [
                                {
                                    "iteration": a.iteration,
                                    "error_message": a.error_message,
                                    "approach": a.approach,
                                    "outcome": a.outcome,
                                }
                                for a in attempts
                            ]
                            self._gate_b_repair_history.setdefault(mname, []).extend(
                                converted,
                            )

                        if gate_b_result.stubbed_methods:
                            logger.warning(
                                f"  [Gate B.2 Deep] {class_name}: stubbed {len(gate_b_result.stubbed_methods)} methods: "
                                f"{gate_b_result.stubbed_methods}"
                            )
                            # Record failures in intra-run cache for later programs
                            if hasattr(self, "_intra_run_cache"):
                                # Use IR paragraphs as the statement source (paragraph var not in scope here)
                                ir_stmts = []
                                pd = ir_data.get("procedure_division") or {}
                                for para in pd.get("paragraphs") or []:
                                    ir_stmts.extend(para.get("statements") or [])
                                for stub_method in gate_b_result.stubbed_methods:
                                    self._intra_run_cache.record_failure(
                                        ir_statements=ir_stmts[:20],
                                        program_name=program_name,
                                        paragraph_name=stub_method,
                                        error_type="stub_fallback",
                                        error_message=f"Method {stub_method} stubbed in Gate B.2",
                                        correction_hint=f"Method {stub_method} could not be generated — check IR fidelity",
                                    )
                        if gate_b_result.stop_ship:
                            logger.error(
                                f"  [Gate B.2 Deep] {class_name}: STOP_SHIP — stub budget exceeded"
                            )
                        result.gate_b_trace["b2"] = {
                            "mode": "gate_b_deep_agent",
                            "compile_clean": gate_b_result.compile_clean,
                            "compile_feedback_mode": gate_b_result.compile_feedback_mode,
                            "iterations_used": gate_b_result.iterations_used,
                            "errors_fixed": gate_b_result.errors_fixed,
                            "stubbed_methods": list(gate_b_result.stubbed_methods),
                            "remaining_errors": gate_b_result.remaining_errors,
                            "remaining_error_families": gate_b_result.remaining_error_families,
                            "stagnation_exit": gate_b_result.stagnation_exit,
                            "exit_reason": gate_b_result.exit_reason,
                        }
                        logger.info(
                            f"  [Gate B.2 Deep] {class_name}: compile_clean={gate_b_result.compile_clean}, "
                            f"iterations={gate_b_result.iterations_used}, "
                            f"errors_fixed={gate_b_result.errors_fixed}, "
                            f"remaining_for_gate_d={gate_b_result.remaining_errors}, "
                            f"compile_feedback_mode={gate_b_result.compile_feedback_mode}"
                        )
                    except Exception as exc:
                        result.gate_b_trace["b2"] = {
                            "mode": "gate_b_deep_agent",
                            "error": str(exc),
                            "fallback": "reviewer_agent",
                            "compile_clean": False,
                            "compile_feedback_mode": "exception_fallback",
                            "iterations_used": 0,
                            "errors_fixed": 0,
                            "stubbed_methods": [],
                            "remaining_errors": None,
                            "remaining_error_families": {},
                            "stagnation_exit": False,
                            "exit_reason": "exception_fallback",
                        }
                        logger.warning(
                            f"[Gate B.2 Deep] GateBDeepAgent failed for {class_name}: {exc}. "
                            f"Falling back to static Reviewer Agent."
                        )
                        service_code = self._run_reviewer_agent_on_service(
                            package=package,
                            class_name=class_name,
                            java_code=service_code,
                            ir_data=ir_data,
                            program_name=program_name,
                            blueprint_entities=file_section_entities
                        )
                else:
                    result.gate_b_trace["b2"] = {
                        "mode": "reviewer_agent_only",
                        "gate_b_deep_enabled": False,
                    }
                    # Fallback: use existing static Reviewer Agent
                    service_code = self._run_reviewer_agent_on_service(
                        package=package,
                        class_name=class_name,
                        java_code=service_code,
                        ir_data=ir_data,
                        program_name=program_name,
                        blueprint_entities=file_section_entities
                    )

            # ── Gate B.3: Regex / naming / ALTER handling (logged per step) ──
            try:
                service_code = self._apply_method_naming_enforcement(service_code, ir_data)
            except Exception as e:
                logger.warning(
                    "  [Gate B.3] method naming enforcement failed for %s: %s",
                    class_name, e,
                    exc_info=True,
                )
            try:
                service_code = self._apply_alter_handling(service_code, ir_data, program_name)
            except Exception as e:
                logger.warning(
                    "  [Gate B.3] ALTER handling failed for %s: %s",
                    class_name, e,
                    exc_info=True,
                )
            result.gate_b_trace["b3"] = {"method_naming_and_alter": True}

            # ── Gate B.5: API Contract Validation (deterministic, no LLM) ──
            try:
                from core.gate_b5_api_contract_validator import apply_api_contract_validation
                blueprint = self.blueprints.get(program_name)
                service_code, b5_report = apply_api_contract_validation(
                    service_code, blueprint, program_name,
                )
                result.gate_b_trace["b5"] = b5_report
            except Exception as e:
                logger.warning(
                    "  [Gate B.5] API contract validation failed for %s: %s",
                    class_name, e,
                    exc_info=True,
                )
                result.gate_b_trace["b5"] = {"error": str(e)}

            # ── Gate B.6: Import Sanitizer (deterministic, no LLM) ──
            try:
                from core.gate_b6_import_sanitizer import apply_import_sanitization
                service_code, b6_report = apply_import_sanitization(
                    service_code, program_name,
                )
                result.gate_b_trace["b6"] = b6_report
            except Exception as e:
                logger.warning(
                    "  [Gate B.6] Import sanitization failed for %s: %s",
                    class_name, e,
                    exc_info=True,
                )
                result.gate_b_trace["b6"] = {"error": str(e)}

            # ── Gate B.7: CobolMath arity — flags mismatches for B.8 (never modifies code) ──
            b7_arity_warnings: List[str] = []
            try:
                service_code = apply_cobolmath_arity_fixes(
                    service_code, arity_warnings=b7_arity_warnings,
                )
            except Exception as e:
                logger.warning(
                    "  [Gate B.7] Arity check failed for %s: %s",
                    class_name, e,
                    exc_info=True,
                )
            result.gate_b_trace["b7"] = {"cobolmath_arity_warnings": b7_arity_warnings}

            # Gate B.8: Guaranteed post-LLM validation (5 critical sanitizers, never skipped)
            if self.gate_b8:
                try:
                    b8_result = self.gate_b8.validate_and_fix(service_code)
                    if b8_result.applied_fixes:
                        logger.info(
                            "  [Gate B.8] Applied %s fixes to %s: %s",
                            len(b8_result.applied_fixes),
                            class_name,
                            b8_result.applied_fixes,
                        )
                    service_code = b8_result.code
                    result.gate_b_trace["b8"] = {
                        "enabled": True,
                        "fixes_applied": len(b8_result.applied_fixes),
                        "fix_names": list(b8_result.applied_fixes),
                        "fix_details": b8_result.fix_details,
                    }
                except Exception as e:
                    result.gate_b_trace["b8"] = {"enabled": True, "error": str(e)}
                    logger.warning(f"  [Gate B.8] Validation failed for {class_name}: {e}")
            else:
                result.gate_b_trace["b8"] = {"enabled": False}

            # AST Sanitizer: tree-sitter based structural repair (when available)
            if self.ast_sanitizer:
                try:
                    service_code = self.ast_sanitizer.sanitize_all(service_code)
                except Exception as e:
                    logger.warning(f"  [AST Sanitizer] Failed for {class_name}: {e}")

            # NOTE: Phase 5.5 (IdiomaticAgent) was moved to _run_idiomatic_phase()
            # which runs after Gate D.5 in the compilation healing pipeline.
            # This ensures Gate D.5 structural counts are computed on
            # pre-idiomatic Java, avoiding false positives/negatives from
            # T3/T5 transforms.

            service_code = self._normalize_service_public_class_name(service_code, class_name)

            # Final safety net: ensure critical imports are present
            service_code = self._coerce_service_program_context_type(
                service_code, program_name,
            )
            service_code = self._ensure_critical_imports(
                service_code, program_name, package,
            )

            # Layer 2: Post-assembly syntax validity gate (tree-sitter based)
            # Catches structural breaks from template assembly before writing to disk.
            try:
                from core.syntax_validity_gate import validate_and_repair
                syntax_result = validate_and_repair(service_code, class_name)
                service_code = syntax_result.code
                result.gate_b_trace["syntax_gate"] = {
                    "status": syntax_result.status,
                    "error_count_before": syntax_result.error_count_before,
                    "error_count_after": syntax_result.error_count_after,
                    "repairs_applied": syntax_result.repairs_applied,
                    "orphan_lines_rescued": syntax_result.orphan_lines_rescued,
                }
                if syntax_result.status == "failed":
                    logger.warning(
                        "[Layer 2] %s: syntax gate FAILED — %d errors remain. "
                        "File will be written but may not compile.",
                        class_name, syntax_result.error_count_after,
                    )
            except Exception as sg_err:
                logger.warning("[Layer 2] Syntax gate skipped for %s: %s", class_name, sg_err)
                result.gate_b_trace["syntax_gate"] = {"status": "skipped", "error": str(sg_err)}

            # Syntax / orphan repair can run after ProgramContext coercion; re-apply so the
            # written file never drifts back to a callee's *ProgramContext in signatures.
            service_code = self._coerce_service_program_context_type(
                service_code, program_name,
            )
            service_code = self._ensure_critical_imports(
                service_code, program_name, package,
            )

            self.writer.write_java_class(
                package,
                class_name,
                service_code,
                module=module  # Use module from manifest instead of hardcoded!
            )

            # Generate CICS service class if program has CICS commands
            self._generate_cics_service_for_program(program_name, ir_data, package, module)
            self._finalize_program_llm_calls(program_name, _llm_prog_start)

        # ── v1.3: Write complexity inventory after all programs processed (R9.5) ──
        summary = inventory.write()
        logger.info(
            "Complexity inventory: %d bulk UPDATEs, %d total patterns telemetered. "
            "See complexity_inventory.jsonl for details.",
            summary['bulk_update_count'],
            summary['total_events'],
        )

    def _ensure_service_stubs_for_gate_b(self, classpath_dir: str, current_program: str) -> None:
        """Write minimal stub .java files for all blueprint service classes.

        Gate B.2 compiles the current service against ``target/classes``.
        Services for other programs haven't been generated yet, so javac
        reports phantom "cannot find symbol" errors.  Writing empty stubs
        for all known service classes eliminates these false positives.
        """
        try:
            stubs_dir = Path(classpath_dir).parent.parent / "_gate_b_stubs"
            safe_mkdir(stubs_dir)
            group_id = self.config.get("project", {}).get("group_id", "com.company")
            stub_count = 0
            for prog_name, bp in self.blueprints.items():
                if prog_name.upper() == current_program.upper():
                    continue  # skip the program being generated
                for svc in bp.get("services") or []:
                    svc_name = svc.get("name") or svc.get("class_name")
                    if not svc_name:
                        continue
                    svc_pkg = svc.get("package") or f"{group_id}.{prog_name.lower()}.service"
                    pkg_path = svc_pkg.replace(".", "/")
                    stub_path = stubs_dir / pkg_path / f"{svc_name}.java"
                    if stub_path.exists():
                        continue
                    safe_mkdir(stub_path.parent)
                    # Minimal compilable stub
                    methods = []
                    for m in svc.get("methods") or []:
                        mname = m.get("name", "execute")
                        ret = m.get("return_type", "void")
                        params = ", ".join(
                            f"{p.get('type', 'Object')} {p.get('name', 'arg')}"
                            for p in (m.get("parameters") or [])
                        )
                        body = "return null;" if ret != "void" else ""
                        methods.append(
                            f"    public {ret} {mname}({params}) {{ {body} }}"
                        )
                    methods_str = "\n".join(methods) if methods else ""
                    stub_code = (
                        f"package {svc_pkg};\n\n"
                        f"public class {svc_name} {{\n{methods_str}\n}}\n"
                    )
                    safe_write_text(stub_path, stub_code)
                    stub_count += 1
            if stub_count:
                logger.info(
                    "  [Gate B.2] Wrote %d service stub(s) to eliminate phantom compile errors",
                    stub_count,
                )
        except Exception as e:
            logger.warning("  [Gate B.2] Service stub generation failed: %s", e)

    def _finalize_program_llm_calls(self, program_name: str, start_count: int) -> None:
        """Attribute LLM usage in Phase 5 to this program (dashboard / conversion_report)."""
        r = self.conversion_results.get(program_name)
        if self.llm and r is not None:
            r.llm_calls = self.llm.call_count - start_count

    def _run_reviewer_agent_on_service(
        self,
        package: str,
        class_name: str,
        java_code: str,
        ir_data: dict,
        program_name: str,
        blueprint_entities: List[Dict[str, Any]]
    ) -> str:
        """
        Run Reviewer Agent (Gate B.2) against the generated service before writing.
        """
        if not self.reviewer_agent or not getattr(self.reviewer_agent, 'enable_validation', False):
            return java_code

        file_path = f"{package.replace('.', '/')}/{class_name}.java"
        blueprint = {
            "entities": [
                {
                    "name": entity.get('name'),
                    "fields": entity.get('fields', []),
                    "package": entity.get('package')
                }
                for entity in blueprint_entities if entity.get('name')
            ],
            "program_name": program_name
        }
        variable_registry = self.service_gen._build_variable_mapping(ir_data)

        try:
            result = self.reviewer_agent.validate_method_with_correction(
                file_path=file_path,
                java_code=java_code,
                ir_program=ir_data,
                blueprint=blueprint,
                variable_registry=variable_registry
            )
        except Exception as exc:
            logger.warning(f"[GATE B.2] Reviewer Agent validation failed for {file_path}: {exc}")
            return java_code

        status = result.get('status')
        issues = result.get('issues', [])
        iteration_count = result.get('iteration_count', 0)
        if status != 'completed':
            logger.warning(
                f"[GATE B.2] Reviewer Agent reported {status} for {file_path} "
                f"(iterations={iteration_count}, issues={len(issues)})"
            )
            for issue in issues:
                message = issue if isinstance(issue, str) else issue.get('reason', str(issue))
                logger.info(f"  - Issue: {message}")

        if iteration_count:
            logger.info(f"[GATE B.2] Reviewer Agent correction iterations: {iteration_count} for {file_path}")

        return result.get('corrected_method_body', java_code)

    def _should_run_ir_deduplication(self) -> bool:
        cfg = self.config.get('generation', {}).get('ir_deduplication', {})
        if not cfg.get('enabled', False):
            return False
        min_programs = cfg.get('min_programs', 2)
        return len(self.ir_files) >= min_programs

    def _run_ir_deduplication(self):
        """Phase 0: Deduplicate IR across programs."""
        cfg = self.config.get('generation', {}).get('ir_deduplication', {})
        min_programs = cfg.get('min_programs', 2)
        self.ir_files, self.manifest = deduplicate_ir(
            self.ir_files, self.manifest, min_programs=min_programs
        )
        logger.info("[Phase 0] IR deduplication complete")

    def _run_shared_copybook_detection(self):
        """Phase 0: Detect shared copybooks across programs in the wave.

        Runs after IR deduplication and before Phase 3 shared DTO generation.
        Skips gracefully when copybook_provenance_maps is absent.
        Requirements: 14.7, 14.4
        """
        if self.copybook_provenance_maps:
            detector = SharedCopybookDetector()
            result = detector.detect(
                self.copybook_provenance_maps,
                self.ir_files,
            )
            self.shared_copybooks = result.shared_copybooks
            self.ir_files = result.annotated_irs
            logger.info("[Phase 0] Shared copybook detection complete")
        else:
            logger.warning(
                "Provenance maps absent — skipping shared copybook detection"
            )
            self.shared_copybooks = {}

    def _should_run_type_consistency_phase(self) -> bool:
        return self.config.get('generation', {}).get('type_consistency_phase', {}).get('enabled', True)

    def _merge_blueprints_for_gate_d(self) -> Dict[str, Any]:
        """
        Merge per-program blueprints into a single Gate D blueprint using
        program-namespaced structure to prevent entity/field collisions.

        Merge rules:
        - Each program's full blueprint is stored under programs[program_name] — no flat merge
        - Entities with is_shared_copybook=True are deduplicated into shared_entities
          (first occurrence wins; shapes guaranteed identical by shared copybook detection)
        - Minimal_Fallback_Blueprints are included — never skip a program
        - Aggregate counts track total_programs, total_entities, total_methods
        """
        combined: Dict[str, Any] = {
            "programs": {},
            "shared_entities": {},
            "total_programs": 0,
            "total_entities": 0,
            "total_methods": 0,
        }
        seen_shared: set = set()

        for program_name, blueprint in self.blueprints.items():
            combined["programs"][program_name] = blueprint
            combined["total_programs"] += 1

            entities = blueprint.get("entities", [])
            combined["total_entities"] += len(entities)

            combined["total_methods"] += sum(
                len(s.get("methods", []))
                for s in blueprint.get("services", [])
            )

            # Deduplicate shared copybook entities into the shared namespace
            for entity in entities:
                if entity.get("is_shared_copybook"):
                    name = entity["name"]
                    if name not in seen_shared:
                        seen_shared.add(name)
                        combined["shared_entities"][name] = entity

        return combined


    def _validate_generation_config(self, config: dict) -> None:
        """Validate generation configuration at startup.

        Checks:
        1. base_package is not the default 'com.company.cobol' or empty
        2. Required LLM environment variables are set for the configured provider
        3. All 6 required input artifacts are present

        Raises:
            ConfigurationError: If any validation check fails.

        Requirements: 16.7, 16.9, 16.10
        """
        # --- 1. base_package validation (Req 16.7) ---
        base_package = (
            config.get('packages', {}).get('base_package', '')
            or config.get('project', {}).get('group_id', '')
        )
        if not base_package or base_package == DEFAULT_PACKAGE:
            # Auto-derive a project-specific base_package from the project name
            project_name = config.get('project', {}).get('name', 'project')
            # Sanitize for Java package: lowercase, remove hyphens/underscores, keep only alphanumeric
            sanitized = ''.join(c for c in project_name.lower().replace('-', '').replace('_', '') if c.isalnum())
            if not sanitized:
                sanitized = 'project'
            derived_package = f'com.company.{sanitized}'
            logger.warning(
                f'base_package was set to the default "{DEFAULT_PACKAGE}". '
                f'Auto-derived project-specific value: "{derived_package}". '
                f'Set it explicitly in generation_config.yaml to avoid this warning.'
            )
            # Update config in-memory so all downstream code uses the derived value
            config.setdefault('packages', {})['base_package'] = derived_package
            config.setdefault('project', {})['group_id'] = derived_package

        # --- 2. LLM env var validation per provider (Req 16.10) ---
        llm_cfg = config.get('generation', {}).get('llm', {})
        provider = llm_cfg.get('provider', 'openai')

        provider_env_vars = {
            'openai': ['OPENAI_API_KEY'],
            'azure': ['AZURE_OPENAI_KEY', 'AZURE_OPENAI_ENDPOINT'],
            'bedrock': ['AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_DEFAULT_REGION'],
        }

        if provider not in provider_env_vars:
            raise ConfigurationError(
                f'Unknown LLM provider: "{provider}". '
                f'Supported providers: {", ".join(sorted(provider_env_vars.keys()))}.'
            )

        required_vars = provider_env_vars[provider]
        missing_vars = [v for v in required_vars if not os.environ.get(v)]
        if missing_vars:
            raise ConfigurationError(
                f'Missing required environment variables for LLM provider '
                f'"{provider}": {", ".join(missing_vars)}. '
                f'Set them before starting the conversion engine.'
            )

        # --- 3. Input artifact existence validation (Req 16.9) ---
        # Check in-memory artifacts loaded by ManifestLoader
        artifact_checks = {
            'enriched_manifest': self.manifest,
            'unified_architecture': self.architecture,
            'ir_programs': self.ir_files,
            'program_summaries': self.program_summaries,
        }

        for artifact_name, artifact_data in artifact_checks.items():
            if artifact_data is None or (isinstance(artifact_data, dict) and len(artifact_data) == 0):
                raise ConfigurationError(
                    f'Required input artifact "{artifact_name}" is missing or empty. '
                    f'Ensure the Analysis Engine has produced this artifact before '
                    f'starting the Conversion Engine.'
                )

        # Check wave_plan.json exists on disk (loaded later by WavePlanConsumer)
        artifacts_dir = self.loader.artifacts_dir
        wave_plan_candidates = [
            artifacts_dir / 'wave_plan.json',
            artifacts_dir / 'analysis' / 'wave_plan.json',
        ]
        if not any(p.exists() for p in wave_plan_candidates):
            raise ConfigurationError(
                'Required input artifact "wave_plan.json" is missing. '
                'Ensure the Analysis Engine has produced wave_plan.json before '
                'starting the Conversion Engine. '
                f'Searched: {", ".join(str(p) for p in wave_plan_candidates)}'
            )

        # Check generation_config (already loaded as config dict)
        if config is None or (isinstance(config, dict) and len(config) == 0):
            raise ConfigurationError(
                'Required input artifact "generation_config.yaml" is missing or empty. '
                'Ensure a valid generation_config.yaml is provided before '
                'starting the Conversion Engine.'
            )

    def _run_startup_validation_sequence(self) -> None:
        """Execute the formalized startup validation sequence per HLD v7.0.

        Order:
        1. generation_config.yaml already loaded (in __init__ before this call)
        2. Validate base_package
        3. Validate LLM env vars per provider
        4. Initialise DialectRegistry (CICS, DB2, JCL, IMS)
        5. Log SQLGlot (pip) availability for DB2 SQL enrichment (warn if missing, do not halt)
        6. Initialise SelfLearningSystem singleton
        7. Confirm wave_plan.json readable (RuntimeError if not)
        8. FastAPI :8001 workers=1 — started externally by api/app.py

        Requirements: 19.1, 19.2, 19.3
        """
        logger.info("🔍 Running startup validation sequence...")

        # Step 1: config already loaded — no-op

        # Steps 2–3: base_package + LLM env vars + input artifacts
        self._validate_generation_config(self.config)
        logger.info("  ✓ generation_config validated (base_package, LLM env vars, artifacts)")

        # Gate 0: IR structural validation (before Phase 1)
        g0_cfg = self.config.get("generation", {}).get("gate_0", {})
        if g0_cfg.get("ir_validation", True):
            ok, ir_errs = validate_ir_corpus(self.ir_files)
            if not ok:
                msg = "; ".join(ir_errs[:25])
                tail = f" … (+{len(ir_errs) - 25} more)" if len(ir_errs) > 25 else ""
                raise ConfigurationError(
                    f"Gate 0 IR validation failed — fix analysis IR or disable "
                    f"generation.gate_0.ir_validation. Details: {msg}{tail}"
                )
            logger.info("  ✓ Gate 0: IR structural validation passed (%d program(s))", len(self.ir_files))

        # Step 4: Initialise DialectRegistry (CICS, DB2, JCL, IMS)
        self.dialect_registry = None
        if _get_dialect_registry:
            try:
                self.dialect_registry = _get_dialect_registry()
                logger.info(f"  ✓ Dialect registry initialised: {self.dialect_registry.plugin_names}")
            except Exception as e:
                logger.warning(f"  ⚠ Dialect registry init failed: {e}")
        else:
            logger.warning("  ⚠ Dialect registry module not available")

        # Step 5: SQLGlot (pip) — used by Db2SqlExtractor for AST enrichment (warn if missing)
        self._log_sqlglot_status()

        # Step 6: Initialise SelfLearningSystem singleton
        self.learning_system = None
        learning_cfg = self.config.get('generation', {}).get('self_learning', {})
        if learning_cfg.get('enabled', False) and _get_learning_system:
            try:
                self.learning_system = _get_learning_system(
                    storage_path=learning_cfg.get('storage_path'),
                    enable_learning=True,
                )
                logger.info("  ✓ Self-learning system initialised")
            except Exception as e:
                logger.warning(f"  ⚠ Self-learning system init failed: {e}")
        else:
            logger.info("  ⚠ Self-learning system disabled or unavailable")

        # Step 6b: Intra-run learning cache (ephemeral, within single conversion run)
        from core.intra_run_learning_cache import IntraRunLearningCache
        self._intra_run_cache = IntraRunLearningCache()

        # Step 7: Confirm wave_plan.json is readable (RuntimeError halts startup)
        self._confirm_wave_plan_readable()

        # Step 8: FastAPI :8001 workers=1 — started externally by api/app.py
        logger.info("✅ Startup validation sequence complete")

    def _log_sqlglot_status(self) -> None:
        """Log whether the ``sqlglot`` package is importable (in-process DB2 SQL parsing).

        Logs a warning if missing — does NOT halt startup.
        ``Db2SqlExtractor`` falls back to regex-only extraction without SQLGlot.

        Requirements: 19.2
        """
        try:
            import sqlglot  # noqa: F401

            logger.info("  ✓ SQLGlot (pip) available — DB2 SQL blocks can use AST enrichment")
        except ImportError:
            logger.warning(
                "  ⚠ SQLGlot not installed — DB2 SQL enrichment uses regex-only extraction. "
                "Install with: pip install sqlglot"
            )

    def _confirm_wave_plan_readable(self) -> None:
        """Confirm wave_plan.json is readable (not just present).

        Raises RuntimeError and halts startup if the file cannot be read
        or parsed as valid JSON.

        Requirements: 19.3
        """
        artifacts_dir = self.loader.artifacts_dir
        wave_plan_candidates = [
            artifacts_dir / 'wave_plan.json',
            artifacts_dir / 'analysis' / 'wave_plan.json',
        ]
        for path in wave_plan_candidates:
            if path.exists():
                try:
                    with open(path, 'r') as f:
                        json.load(f)
                    logger.info(f"  ✓ wave_plan.json readable: {path}")
                    return
                except (OSError, json.JSONDecodeError, PermissionError) as e:
                    raise RuntimeError(
                        f'wave_plan.json exists at {path} but is not readable: {e}. '
                        f'Check file permissions and ensure it contains valid JSON.'
                    )
        raise RuntimeError(
            'wave_plan.json not found. '
            'Ensure the Analysis Engine has produced wave_plan.json before '
            f'starting the Conversion Engine. Searched: {", ".join(str(p) for p in wave_plan_candidates)}'
        )

    def _run_type_consistency_phase(self):
        """Phase 8: light post-generation fixes, then optional full Gate C engine (config)."""
        cfg = self.config.get('generation', {}).get('type_consistency_phase', {})
        report = run_post_generation_type_consistency(
            self.writer.output_dir,
            max_iterations=cfg.get('max_iterations', 5),
            oscillation_check=cfg.get('oscillation_check', True),
        )
        logger.info(
            f"[Phase 8] Type consistency (light): iterations={report['iterations']}, "
            f"fixes={report['fixes_applied']}, oscillation={report['oscillation_detected']}"
        )

        from core.gate_c.config_resolver import (
            full_gate_c_engine_enabled,
            resolve_gate_c_engine_options,
        )
        from core.automatic_type_consistency_engine import AutomaticTypeConsistencyEngine

        full_enabled = full_gate_c_engine_enabled(self.config)
        full_ran = False
        gc_result: Optional[Dict[str, Any]] = None
        if full_enabled:
            ir_files = getattr(self, "ir_files", None) or {}
            ir_program = next(iter(ir_files.values()), None) if len(ir_files) == 1 else None

            logger.info(
                "[Phase 8] Full Gate C engine enabled (generation.gate_c.full_engine_in_phase8) — "
                "running ensure_compilation_success"
            )
            gc_opts = resolve_gate_c_engine_options(self.config)
            engine = AutomaticTypeConsistencyEngine(
                enhanced_registry=None,
                llm_governor_persistence_file=self._gate_d_usage_persistence_file,
                **gc_opts,
            )
            gc_cfg = self.config.get("generation", {}).get("gate_c", {})
            gc_result = engine.ensure_compilation_success(
                str(self.writer.output_dir),
                ir_program=ir_program,
                ir_files=ir_files,
                apply_ir_truth_entity_fix=gc_cfg.get("apply_ir_truth_entity_fix", True),
                run_cross_service_audit=gc_cfg.get("cross_service_audit", True),
            )
            full_ran = True
            logger.info(
                "[Phase 8] Full Gate C: success=%s, iterations=%s, fix_count=%s",
                gc_result.get("success"),
                gc_result.get("iterations"),
                len(gc_result.get("fixes_applied") or []),
            )

        self.gate_c_phase8_report = {
            "phase8_ran": True,
            "light_pass": report,
            "full_engine_requested": full_enabled,
            "full_engine_ran": full_ran,
            "full_engine_result": gc_result,
        }

    def _run_structural_completeness_check(self):
        """Gate D.5: Structural completeness validation on service files.

        Runs after Gate D Pass 1 (Maven exit 0) and BEFORE Phase 5.5
        (IdiomaticAgent).  This ordering ensures structural branch/loop
        counts are computed on pre-idiomatic Java, before T3/T5 transforms
        alter control flow structures.

        Iterates over service files only (REQ-11.5), delegates per-file
        checking to GateDIntegration, and logs summary statistics computed
        from the returned Dict (REQ-11.7).
        """
        if not self.gate_d:
            logger.warning("[Gate D.5] Gate D not initialized — skipping")
            return

        gate_d5_cfg = self.config.get('generation', {}).get('gate_d5', {})
        if not gate_d5_cfg.get('enabled', False):
            return

        service_files = self._gather_service_files()
        if not service_files:
            logger.info("[Gate D.5] No service files found — skipping")
            return

        logger.info(
            "[Gate D.5] Running structural completeness check on %d service file(s)",
            len(service_files),
        )

        # Delegate to GateDIntegration — returns Dict[str, StructuralCheckResult]
        results = self.gate_d.run_structural_completeness_check(
            service_files=[str(p) for p in service_files],
            ir_files=self.ir_files,
            llm_client=self.llm,
        )

        # Build reverse lookup: service file stem -> COBOL program name.
        # to_pascal_case(program_name) + "Service" == file stem, so we
        # invert that mapping from self.ir_files keys.
        _stem_to_program: Dict[str, str] = {}
        for prog_name in self.ir_files:
            stem = f"{self.service_gen.naming.to_pascal_case(prog_name)}Service"
            _stem_to_program[stem] = prog_name

        # Compute summary statistics at the call site for logging only (REQ-11.7)
        total_defects = 0
        programs_passed = 0
        programs_failed = 0
        programs_skipped = 0

        for file_path, result in results.items():
            total_defects += len(result.defects)
            if result.parse_failed:
                programs_skipped += 1
            elif result.passed:
                programs_passed += 1
            else:
                programs_failed += 1

        logger.info(
            f"[Gate D.5] Summary: {total_defects} defect(s), "
            f"passed={programs_passed}, failed={programs_failed}, skipped={programs_skipped}"
        )

        # Mark programs with unresolved structural defects as NEEDS_REVIEW
        # (Design S8.1).  This sets the wave plan status so downstream
        # consumers know the program requires manual inspection.
        for file_path, result in results.items():
            if not result.passed and not result.parse_failed:
                file_stem = Path(file_path).stem
                program_name = _stem_to_program.get(file_stem)
                if not program_name:
                    logger.warning(
                        "[Gate D.5] Cannot resolve COBOL program name for %s — "
                        "skipping NEEDS_REVIEW flag",
                        file_path,
                    )
                    continue
                self._mark_program_needs_review(
                    program_name,
                    reason=(
                        f"Gate D.5 structural defects unresolved after correction: "
                        f"{len(result.defects)} defect(s) remaining"
                    ),
                )

    def _mark_program_needs_review(
        self, program_name: str, reason: str,
    ) -> None:
        """Flag a program as NEEDS_REVIEW in the per-program conversion results.

        Called when Gate D.5 correction rounds cannot resolve all structural
        defects.  The wave plan consumer reads ``needs_review`` from
        ``ConversionResult`` and sets the program's wave plan status to
        NEEDS_REVIEW so it is surfaced for manual inspection.

        Args:
            program_name: The COBOL program name.
            reason: Human-readable explanation of why review is needed.
        """
        result = self.conversion_results.setdefault(
            program_name, ConversionResult(program_name),
        )
        result.conversion_run_id = self.pipeline_run_id
        result.needs_review = True
        result.needs_review_reason = reason
        logger.warning(
            f"[Gate D.5] NEEDS_REVIEW set for {program_name}: {reason}"
        )

    def _run_idiomatic_phase(self):
        """Phase 5.5: Run IdiomaticAgent on written service files.

        Deterministic AST transforms (zero LLM calls).  Reads each service
        file from disk, applies T3/T5 transforms, and writes back.  Skipped
        for programs that used the self-learning bypass.

        Runs AFTER Gate D.5 so structural completeness counts are computed
        on pre-idiomatic Java.
        """
        idiomatic_cfg = self.config.get('generation', {}).get('idiomatic_agent', {})
        if not idiomatic_cfg.get('enabled', False):
            return

        service_files = self._gather_service_files()
        if not service_files:
            return

        idiomatic_classpath = os.path.join(
            self.writer.output_dir, "target", "classes"
        )

        transformed = 0
        for service_path in service_files:
            # Derive program name from file stem to look up IR data
            stem = service_path.stem  # e.g. "CustomerAccountService"
            program_name = None
            for pname in self.ir_files:
                expected = f"{self.service_gen.naming.to_pascal_case(pname)}Service"
                if expected == stem:
                    program_name = pname
                    break

            if not program_name:
                continue

            ir_data = self.ir_files[program_name]

            # Skip programs that used self-learning bypass
            result = self.conversion_results.get(program_name)
            if result and getattr(result, '_used_learned_pattern', False):
                continue

            try:
                service_code = service_path.read_text(encoding='utf-8')

                tier_result = ir_data.get('_complexity_tier')
                tier = tier_result.tier if tier_result else ComplexityTier.STANDARD

                idiomatic_agent = IdiomaticAgent(
                    config=idiomatic_cfg,
                    ast_service=None,
                    compile_fn=self.compilation_validator.validate_project_compilation,
                    tier=tier,
                )
                idiomatic_result = idiomatic_agent.refactor(service_code, idiomatic_classpath)

                if idiomatic_result.source != service_code:
                    safe_write_text(service_path, idiomatic_result.source)
                    transformed += 1

                logger.info(
                    f"  [Phase 5.5 Idiomatic] {stem}: "
                    f"transforms={idiomatic_result.applied_transforms}, "
                    f"methods_transformed={idiomatic_result.methods_transformed}, "
                    f"methods_skipped={idiomatic_result.methods_skipped}"
                )
            except Exception as e:
                logger.warning(
                    f"  [Phase 5.5 Idiomatic] Failed for {stem}: {e}. "
                    f"Continuing with unmodified service code."
                )

        if transformed:
            logger.info(f"  [Phase 5.5] Transformed {transformed} service file(s)")

    def _run_compilation_healing_pipeline(self):
        """Gate D orchestration: static validation, Maven compile, healing loops."""
        compilation_cfg = self.config.get('generation', {}).get('compilation', {})
        if not compilation_cfg.get('enabled', True):
            logger.info("[Gate D] Compilation gate disabled")
            self._maven_compile_ok = None
            self._gate_d_routing = {
                "primary_path": "compilation_disabled",
                "reason": "generation.compilation.enabled is false",
                "decision_tree_version": 1,
            }
            self._gate_d_report = {
                "path": "compilation_disabled",
                "budget": load_gate_d_budget(self.config),
            }
            return

        self._sanitize_all_services_for_ir_callees_on_disk()
        self._align_all_service_public_classes_with_file_stems_on_disk()

        # ── Fail-fast guard: validate POM dependencies are resolvable ──
        # Before entering the heal loop, check that all declared POM
        # dependencies can be resolved.  If a sibling module JAR is missing
        # from ~/.m2 and the reactor, every symbol from it looks "missing"
        # and triggers a stub-everything cascade.  Fail fast with a clear
        # message instead.
        if self.consolidated_program_name:
            self._validate_pom_deps_resolvable()

        self._last_mvn_compile_success = None
        self._compilation_report = None
        java_files = self._collect_java_files()
        project_name = f"{self.config['project']['name']}-generated"
        is_valid, errors, warnings = self.compilation_validator.validate_project_compilation(
            java_files,
            project_name=project_name
        )

        if is_valid:
            logger.info(f"[Gate D] Static compilation validation passed ({len(java_files)} files)")
        else:
            logger.warning(f"[Gate D] Static compilation validation failed with {len(errors)} errors")
            for err in errors:
                logger.warning(f"  - {err}")

        # Run Spring annotation validation and auto-fix
        logger.info("[Gate D] Running Spring annotation validation...")
        fixed_files = self.spring_annotation_validator.validate_and_fix(java_files)
        annotation_fixes = sum(1 for k in java_files if java_files[k] != fixed_files.get(k, java_files[k]))
        if annotation_fixes > 0:
            logger.info(f"[Gate D] Fixed Spring annotations in {annotation_fixes} file(s)")
            # Write back fixed files
            for rel_path, fixed_code in fixed_files.items():
                if fixed_code != java_files.get(rel_path):
                    abs_path = self.writer.output_dir / rel_path
                    safe_write_text(abs_path, fixed_code)

        # Run structural filter validation
        try:
            struct_report = filter_java_structure(java_files, conversion_id="generation")
            if not struct_report.passed:
                logger.warning(f"[Gate D] Structural filter found {struct_report.error_count} error(s), {struct_report.warning_count} warning(s)")
            else:
                logger.info("[Gate D] Structural filter passed")
        except Exception as e:
            logger.warning(f"[Gate D] Structural filter skipped: {e}")

        # Apply semantic healing for COMPUTE/ROUNDED mismatches
        java_files = self._apply_semantic_healing(java_files, self.ir_files)

        skip_full_gate_d = False
        self._pre_gate_d_contract_result = None
        pre_gate_cfg = self.config.get("generation", {}).get("pre_gate_d", {})
        if pre_gate_cfg.get("enabled", True) and self.gate_d:
            res = analyze_pre_gate_errors(
                errors,
                min_contract_mismatch_errors=pre_gate_cfg.get(
                    "min_contract_mismatch_errors", 5
                ),
                min_ratio=pre_gate_cfg.get("min_contract_mismatch_ratio", 0.35),
            )
            self._pre_gate_d_contract_result = res.to_report_dict()
            if res.should_skip_full_gate_d:
                skip_full_gate_d = True
                logger.warning("[Pre–Gate D] %s", res.reason)
                self._gate_d_routing = {
                    "primary_path": "pre_gate_d_skipped",
                    "reason": res.reason,
                    "decision_tree_version": 1,
                }
                self._gate_d_report = {
                    "path": "pre_gate_d_skipped",
                    "pre_gate_d": self._pre_gate_d_contract_result,
                    "budget": load_gate_d_budget(self.config),
                }

        skip_downstream = (
            skip_full_gate_d
            and pre_gate_cfg.get("skip_downstream_phases_when_skipped", True)
        )

        # Full Gate D pipeline (if enabled and initialized)
        if self.gate_d:
            if not skip_full_gate_d:
                self._run_full_gate_d_pipeline(compilation_cfg)

            if skip_full_gate_d:
                self._run_maven_compile_with_healing(compilation_cfg)

            if not skip_downstream:
                # ── Phase 5a: Idiomatic Refactoring Agent ──
                # Deterministic AST transforms (zero LLM calls).  Runs on
                # compile-clean Java BEFORE Gate D.5 so that structural
                # completeness counts see post-idiomatic Java (T1–T7).
                self._run_idiomatic_phase()

                # ── Phase 5b: Gate D.5 Structural Completeness Check ──
                # Runs AFTER idiomatic transforms so coverage counts reflect
                # the final Java shape.  FAIL triggers correction loop with LLM.
                self._run_structural_completeness_check()
        else:
            # Fallback to basic Maven compile + healing
            self._gate_d_routing = {
                "primary_path": "basic_healing_only",
                "reason": "generation.gate_d.enabled false or GateDIntegration not initialized",
                "decision_tree_version": 1,
            }
            self._gate_d_report = {
                "path": "basic_healing_only",
                "reason": "generation.gate_d.enabled is false or Gate D not initialized",
                "budget": load_gate_d_budget(self.config),
            }
            self._run_maven_compile_with_healing(compilation_cfg)

        self._maven_compile_ok = self._last_mvn_compile_success

    def _build_gate_d_report_legacy(
        self,
        integration_result: Dict[str, Any],
        *,
        fallback_basic_healing: bool = False,
    ) -> Dict[str, Any]:
        """Slim Gate D payload for conversion_report (no detailed_results blob)."""
        gs = integration_result.get("gate_d_integration_summary") or {}
        if not gs and integration_result.get("error"):
            out: Dict[str, Any] = {
                "path": "legacy_integration",
                "success": False,
                "error": integration_result.get("error"),
                "budget": load_gate_d_budget(self.config),
            }
            if fallback_basic_healing:
                out["fallback_basic_healing"] = True
            return out
        out = {
            "path": "legacy_integration",
            "budget": gs.get("budget") or load_gate_d_budget(self.config),
            "compilation_success": gs.get("compilation_success"),
            "healing_iterations": gs.get("healing_iterations"),
            "total_fixes_applied": gs.get("total_fixes_applied"),
            "initial_error_count": gs.get("initial_error_count"),
            "final_error_count": gs.get("final_error_count"),
            "error_reduction": gs.get("error_reduction"),
            "integration_time_seconds": gs.get("integration_time"),
            "success": gs.get("success"),
            "timeout_triggered": gs.get("timeout_triggered"),
            "circuit_breaker_triggered": gs.get("circuit_breaker_triggered"),
            "llm_usage_optimization": gs.get("llm_usage_optimization"),
            "conversion_id": gs.get("conversion_id"),
        }
        if fallback_basic_healing:
            out["fallback_basic_healing"] = True
        return out

    def _run_full_gate_d_pipeline(self, compilation_cfg: Dict[str, Any]):
        """Run the full Gate D pipeline — routing from :mod:`core.gate_d_path`."""

        # Always provide the combined blueprint to Gate D before any path runs.
        # This prevents the "No blueprint provided" warning in
        # _run_pre_compilation_analysis when the legacy path is used.
        combined_blueprint = self._merge_blueprints_for_gate_d()
        self.gate_d.blueprint = combined_blueprint
        if not combined_blueprint.get("programs"):
            logger.warning(
                "[Gate D] Merged blueprint has no programs — "
                "self.blueprints has %d entries", len(self.blueprints)
            )

        routing = resolve_gate_d_routing(
            self.config,
            llm_available=self.llm is not None,
            runtime_policy=self._runtime_policy,
        )
        self._gate_d_routing = routing.to_report_dict()
        logger.info(
            "[Gate D] Routing: primary_path=%s — %s",
            routing.primary_path,
            routing.reason,
        )

        gate_d_agent_cfg = self.config.get('generation', {}).get('gate_d_agent', {})
        if routing.primary_path == PATH_DEEP_AGENT:
            try:
                self._run_gate_d_deep_agent(gate_d_agent_cfg, compilation_cfg)
                return
            except Exception as e:
                logger.warning(
                    "[Gate D] Deep Agent failed ({}), falling back to legacy GateDIntegration",
                    e,
                )
                self._gate_d_report = {
                    "path": "deep_agent",
                    "success": False,
                    "error": str(e),
                    "budget": load_gate_d_budget(self.config),
                    "fallback_to_legacy": True,
                }

        # Legacy path: GateDIntegration (4-phase LLM Governor)
        try:
            from datetime import datetime
            conversion_id = f"gate_d_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            project_path = str(self.writer.output_dir)

            # Collect dialect-specific Gate D hints for healing
            dialect_hints = []
            if self.dialect_registry:
                for program_name, ir_data in self.ir_files.items():
                    for plugin in self.dialect_registry.active_plugins(ir_data):
                        if not plugin.has_capability(DialectCapability.GATE_D_HINT):
                            continue
                        try:
                            hints = plugin.get_gate_d_hints([])
                            dialect_hints.extend(hints)
                        except Exception:
                            pass
            if dialect_hints:
                self.gate_d.dialect_hints = dialect_hints
                logger.info(f"[Gate D] Added {len(dialect_hints)} dialect-specific healing hints")

            logger.info(f"[Gate D] Running full Gate D pipeline (conversion_id={conversion_id})")
            result = self.gate_d.integrate_with_conversion_pipeline(
                conversion_id=conversion_id,
                project_path=project_path
            )

            summary = result.get('gate_d_integration_summary', {})
            self._gate_d_report = self._build_gate_d_report_legacy(result)
            self._last_mvn_compile_success = bool(summary.get('compilation_success', False))
            if summary.get('compilation_success', False):
                logger.info(
                    f"[Gate D] ✅ Full pipeline succeeded: "
                    f"{summary.get('total_fixes_applied', 0)} fixes, "
                    f"{summary.get('healing_iterations', 0)} iterations, "
                    f"error reduction: {summary.get('error_reduction', 0)}"
                )
            else:
                logger.warning(
                    f"[Gate D] ⚠ Full pipeline completed with remaining errors: "
                    f"{summary.get('final_error_count', '?')} errors remain"
                )
                # Fall back to basic healing for remaining errors
                logger.info("[Gate D] Running fallback basic healing for remaining errors...")
                self._gate_d_report = self._build_gate_d_report_legacy(
                    result, fallback_basic_healing=True
                )
                self._run_maven_compile_with_healing(compilation_cfg)

        except Exception as e:
            logger.warning(f"[Gate D] Full pipeline failed ({e}), falling back to basic healing")
            self._gate_d_report = self._build_gate_d_report_legacy(
                {"error": str(e)}, fallback_basic_healing=True
            )
            self._run_maven_compile_with_healing(compilation_cfg)

    def _run_gate_d_deep_agent(self, gate_d_agent_cfg: Dict[str, Any],
                                compilation_cfg: Dict[str, Any]):
        """Run Gate D Deep Agent (observe->plan->act with LangGraph).

        Creates ``GateDTools`` sharing the same ``EnhancedVariableRegistry``
        built during Phase 0 and used by B.1 generation, then delegates to
        ``GateDDeepAgent.run()``.

        Passes ALL five artifact types for ALL programs:
          - IR data (``self.ir_files``)
          - EVR (merged from all programs' IR)
          - Blueprints (``self.blueprints``)
          - Program summaries (``self.program_summaries``)
          - AST files (``self.ast_files``)

        Requirements traced: 7.4, 7.8
        """
        project_path = str(self.writer.output_dir)

        # Merge EnhancedVariableRegistries from ALL programs' IR data
        from core.gate_d_evr_merge import (
            build_per_program_evr_map,
            merge_field_type_mappings_with_conflict_log,
        )

        per_program_evr = build_per_program_evr_map(self.ir_files, EVR_KEY)
        evr_merge_conflicts: List[Dict[str, Any]] = []
        enhanced_registry: Optional[EnhancedVariableRegistry] = None
        first_evr_program: Optional[str] = None

        for _prog_name, prog_evr in per_program_evr.items():
            if enhanced_registry is None:
                enhanced_registry = prog_evr
                first_evr_program = _prog_name
                continue
            conflicts = merge_field_type_mappings_with_conflict_log(
                enhanced_registry,
                prog_evr,
                _prog_name,
                first_program=first_evr_program,
            )
            evr_merge_conflicts.extend(conflicts)

        if enhanced_registry is None:
            enhanced_registry = EnhancedVariableRegistry()

        if evr_merge_conflicts:
            logger.warning(
                "[Gate D] EVR merge reported %d field type conflict(s) across programs — "
                "per-program EVR is used for query_variable_registry when the Java file "
                "can be tied to a program.",
                len(evr_merge_conflicts),
            )

        # Use first program's IR for legacy single-program fallback
        ir_data_for_agent: dict = {}
        for _prog_name, ir_data in self.ir_files.items():
            if not ir_data_for_agent:
                ir_data_for_agent = ir_data

        # Resolve complexity tier from the first program's IR
        tier = ComplexityTier.STANDARD
        tier_result = ir_data_for_agent.get('_complexity_tier')
        if tier_result is not None:
            tier = tier_result.tier

        comp_pref = compilation_cfg.get("maven_preference", "auto")
        mvn_timeout_sec = int(compilation_cfg.get("maven_compile_timeout_seconds", 900))
        tools = GateDTools(
            project_path=project_path,
            healing_module=self.healing_module,
            enhanced_registry=enhanced_registry,
            ir_data=ir_data_for_agent,
            ir_programs=self.ir_files,
            blueprints=self.blueprints,
            program_summaries=self.program_summaries,
            ast_files=self.ast_files,
            maven_preference=comp_pref,
            per_program_evr=per_program_evr,
            maven_compile_timeout_seconds=mvn_timeout_sec,
            consolidated_program_name=self.consolidated_program_name,
        )
        agent = GateDDeepAgent(
            config=gate_d_agent_cfg,
            llm_client=self.llm,
            tools=tools,
            tier=tier,
            phase_b_history=self._gate_b_repair_history,
        )

        logger.info("[Gate D] Running Deep Agent (observe->plan->act with LangGraph)")
        result = agent.run()
        self._last_mvn_compile_success = bool(result.success)
        self._gate_d_report = {
            "path": "deep_agent",
            "budget": load_gate_d_budget(self.config),
            "deep_agent": {
                "max_iterations": gate_d_agent_cfg.get("max_iterations", 20),
            },
            "result": asdict(result),
            "evr_merge_conflicts": evr_merge_conflicts,
        }

        if result.success:
            logger.info(
                f"[Gate D] ✅ Deep Agent succeeded: {result.errors_fixed} error(s) "
                f"fixed in {result.iterations_used} iteration(s)"
            )
        else:
            logger.warning(
                f"[Gate D] ⚠ Deep Agent finished with remaining errors: "
                f"{result.errors_fixed} fixed, {result.iterations_used} iteration(s), "
                f"manual review: {result.manual_review_methods or 'none'}"
            )
            self._gate_d_report["fallback_basic_healing"] = True
            # Fall back to basic healing for remaining errors
            logger.info("[Gate D] Running fallback basic healing for remaining errors...")
            self._run_maven_compile_with_healing(compilation_cfg)

    def _collect_java_files(self) -> Dict[str, str]:
        """Gather generated Java sources for validation."""
        java_files: Dict[str, str] = {}
        for rel_path in self.writer.files_written:
            if not rel_path.endswith(".java"):
                continue
            abs_path = self.writer.output_dir / rel_path
            if abs_path.exists():
                java_files[str(abs_path)] = abs_path.read_text()
        return java_files

    def _count_compilation_errors(self, log_path: Path) -> int:
        """Count compilation errors, preferring structured JSON over raw log."""
        # Prefer compilation_errors.json written by the unified parser
        try:
            from core.compile_log_parser import read_compilation_errors_json
            errors = read_compilation_errors_json(log_path.parent)
            if errors is not None:
                return len(errors)
        except Exception:
            pass

        if not log_path.exists():
            return 0
        try:
            text = log_path.read_text(encoding="utf-8")
            return sum(1 for line in text.splitlines() if line.strip().startswith("[ERROR]"))
        except Exception:
            return 0

    def _snapshot_java_files(self) -> Dict[str, str]:
        """Capture in-memory snapshot of all .java files under output_dir/src."""
        snapshot: Dict[str, str] = {}
        out = Path(self.writer.output_dir)
        for java_file in out.rglob("src/**/*.java"):
            try:
                rel = str(java_file.relative_to(out))
                snapshot[rel] = java_file.read_text(encoding="utf-8")
            except Exception:
                pass
        return snapshot

    def _restore_java_files(self, snapshot: Dict[str, str]) -> None:
        """Restore .java files from a snapshot dict."""
        out = Path(self.writer.output_dir)
        restored = 0
        for rel_path, content in snapshot.items():
            target = out / rel_path
            try:
                safe_mkdir(target.parent)
                safe_write_text(target, content)
                restored += 1
            except Exception:
                pass
        logger.info("[Gate D] Restored %d Java files from best-so-far snapshot", restored)

    def _find_wave_plan_path(self) -> Optional[Path]:
        """Locate ``wave_plan.json`` for dependency-ordered file-level compilation."""
        candidates = [
            self.artifacts_dir / "wave_plan.json",
            self.artifacts_dir / "analysis" / "wave_plan.json",
        ]
        for path in candidates:
            if path.exists():
                return path
        return None

    def _current_program_names(self) -> List[str]:
        """Return the program names in scope for this conversion run."""
        if self.consolidated_program_name:
            return [self.consolidated_program_name]
        if len(self.ir_files) == 1:
            return list(self.ir_files.keys())
        return list(self.ir_files.keys())

    def _current_program_file_map(self) -> Dict[str, List[Path]]:
        """Map the current program to the Java files emitted in this run."""
        if not self.writer.files_written:
            return {}

        if self.consolidated_program_name:
            all_java = [
                self.writer.output_dir / rel_path
                for rel_path in self.writer.files_written
                if rel_path.endswith(".java")
            ]
            all_java = [path for path in all_java if path.exists()]
            if not all_java:
                return {}
            module_root = (
                self.writer.output_dir
                / f"{self.consolidated_program_name}-module"
                / "src"
                / "main"
                / "java"
            )
            module_files = list(module_root.rglob("*.java")) if module_root.exists() else []
            return {
                self.consolidated_program_name: module_files or all_java,
            }

        return program_file_map_for_ir_keys(
            self.writer.output_dir,
            self._current_program_names(),
            self.writer.files_written,
            to_pascal_case=self.naming.to_pascal_case,
        )

    @staticmethod
    def _file_level_compilation_cfg(compilation_cfg: Dict[str, Any]) -> Dict[str, Any]:
        file_cfg = dict(compilation_cfg.get("file_level") or {})
        file_cfg.setdefault("enabled", True)
        file_cfg.setdefault("max_healing_attempts_per_file", 5)
        file_cfg.setdefault(
            "circuit_breaker_failures",
            compilation_cfg.get("healing_circuit_breaker_failures", 3),
        )
        file_cfg.setdefault("javac_options", ["-Xlint:all"])
        file_cfg.setdefault("log_per_file", True)
        file_cfg.setdefault("maven_preference", compilation_cfg.get("maven_preference", "auto"))
        return file_cfg

    @staticmethod
    def _repo_level_compilation_cfg(compilation_cfg: Dict[str, Any]) -> Dict[str, Any]:
        repo_cfg = dict(compilation_cfg.get("repo_level") or {})
        repo_cfg.setdefault("enabled", True)
        repo_cfg.setdefault("maven_preference", compilation_cfg.get("maven_preference", "auto"))
        repo_cfg.setdefault(
            "maven_compile_timeout_seconds",
            compilation_cfg.get("maven_compile_timeout_seconds", 900),
        )
        repo_cfg.setdefault(
            "max_healing_attempts",
            compilation_cfg.get("max_healing_attempts", 20),
        )
        repo_cfg.setdefault(
            "healing_circuit_breaker_failures",
            compilation_cfg.get("healing_circuit_breaker_failures", 3),
        )
        repo_cfg.setdefault(
            "post_healing_cleanup",
            compilation_cfg.get("post_healing_cleanup", True),
        )
        return repo_cfg

    def _merge_repo_level_compilation_status(self, phase2_success: Optional[bool]) -> None:
        """Attach repo-level validation outcome to the per-program phase 1 report."""
        if self._compilation_report is None:
            self._compilation_report = {}
        programs = self._compilation_report.setdefault("programs", {})
        for program_name in self._current_program_names():
            report = programs.setdefault(
                program_name,
                {
                    "status": "SKIPPED",
                    "compilation_status": "SKIPPED",
                    "compilation_errors": 0,
                    "healing_attempts": 0,
                    "phase1_pass": None,
                    "errors": [],
                },
            )
            report["phase2_pass"] = phase2_success

    def _run_compilation_pipeline(self, compilation_cfg: Dict[str, Any]) -> None:
        """Two-phase compilation: file-level first, repo-level validation second."""
        file_cfg = self._file_level_compilation_cfg(compilation_cfg)
        repo_cfg = self._repo_level_compilation_cfg(compilation_cfg)
        reviewer_feedback = self._collect_reviewer_metrics()

        self._compilation_report = {
            "enabled": True,
            "phase1": None,
            "phase2": None,
            "programs": {},
        }

        phase1_result: Optional[Dict[str, Any]] = None
        if file_cfg.get("enabled", True):
            manager = DependencyOrderedCompilationManager(
                wave_plan_path=self._find_wave_plan_path(),
                output_dir=self.writer.output_dir,
                healing_module=self.healing_module,
                config=file_cfg,
                program_file_map=self._current_program_file_map(),
                reviewer_feedback=reviewer_feedback,
                post_healing_cleanup=self._run_post_healing_cleanup,
            )
            phase1_result = manager.compile_all_files()
            self._compilation_report["phase1"] = phase1_result
            self._compilation_report["programs"] = phase1_result.get("programs", {})
            if phase1_result.get("all_passed") is False:
                logger.error("[Gate D] File-level compilation failed before repo-level validation")
                self._merge_repo_level_compilation_status(False)
                self._last_mvn_compile_success = False
                return
        else:
            self._compilation_report["phase1"] = {"enabled": False, "all_passed": None, "programs": {}}

        if not repo_cfg.get("enabled", True):
            phase2_success = True if phase1_result is None else phase1_result.get("all_passed")
            self._compilation_report["phase2"] = {"enabled": False, "success": phase2_success}
            self._merge_repo_level_compilation_status(phase2_success)
            self._last_mvn_compile_success = phase2_success
            return

        self._run_repo_level_compile_with_healing(repo_cfg)
        self._compilation_report["phase2"] = {
            "enabled": True,
            "success": self._last_mvn_compile_success,
        }
        self._merge_repo_level_compilation_status(self._last_mvn_compile_success)

    def _run_maven_compile_with_healing(self, compilation_cfg: Dict[str, Any]):
        """Compatibility wrapper for the new two-phase compilation pipeline."""
        self._run_compilation_pipeline(compilation_cfg)

    def _run_repo_level_compile_with_healing(self, compilation_cfg: Dict[str, Any]):
        """Run Maven compile loop with healing retries, circuit breaker, and post-healing cleanup.

        Uses docker_maven helpers for local-vs-Docker Maven fallback.
        """
        from core.docker_maven import compile_project, check_maven_available, write_maven_unavailable_log

        comp_pref = compilation_cfg.get("maven_preference", "auto")
        maven_mode, maven_avail = check_maven_available(preference=comp_pref)
        if not maven_avail:
            logger.error(
                "[Gate D] Maven is not available (preference=%s) — cannot compile; "
                "see compilation.log",
                comp_pref,
            )
            write_maven_unavailable_log(
                Path(self.writer.output_dir),
                reason=f"maven_preference={comp_pref!r}",
            )
            self._last_mvn_compile_success = None
            return

        max_attempts = compilation_cfg.get('max_healing_attempts', 20)
        circuit_breaker_failures = compilation_cfg.get('healing_circuit_breaker_failures', 3)
        post_healing_cleanup = compilation_cfg.get('post_healing_cleanup', True)
        log_path = self.writer.output_dir / "compilation.log"
        timeout_sec = int(compilation_cfg.get("maven_compile_timeout_seconds", 900))
        reviewer_feedback = self._collect_reviewer_metrics()
        consecutive_no_improvement = 0
        prev_error_count = -1

        # Snapshot/rollback: track best-so-far state to restore on regression
        best_error_count: Optional[int] = None
        best_snapshot: Optional[Dict[str, str]] = None

        for attempt in range(1, max_attempts + 1):
            logger.info(
                f"[Gate D] Running mvn clean compile (attempt {attempt}/{max_attempts}) "
                f"mode={maven_mode} preference={comp_pref}"
            )

            cresult = compile_project(
                self.writer.output_dir,
                timeout_seconds=timeout_sec,
                clean_first=True,
                maven_preference=comp_pref,
                extra_maven_args=self._scoped_maven_compile_args(
                    base_args=[
                        "-T", "1C",
                        "-DskipTests=true",
                        "-Dmaven.javadoc.skip=true",
                        "-fae",
                    ]
                ),
            )
            if cresult.get("maven_unavailable"):
                self._last_mvn_compile_success = None
                return
            success = bool(cresult.get("success"))

            if success:
                logger.info(f"[Gate D] Maven compile succeeded on attempt {attempt}")
                self._last_mvn_compile_success = True
                return

            error_count = self._count_compilation_errors(log_path)

            # Snapshot best-so-far state
            if best_error_count is None or error_count < best_error_count:
                best_error_count = error_count
                best_snapshot = self._snapshot_java_files()
                logger.info(
                    f"[Gate D] New best: {error_count} errors (attempt {attempt})"
                )

            if prev_error_count >= 0 and error_count >= prev_error_count:
                consecutive_no_improvement += 1
                if consecutive_no_improvement >= circuit_breaker_failures:
                    logger.warning(f"[Gate D] Circuit breaker: no error reduction for {circuit_breaker_failures} attempts")
                    break
            else:
                consecutive_no_improvement = 0
            prev_error_count = error_count

            logger.warning(f"[Gate D] mvn compile failed; invoking healing module")
            healing_result = self.healing_module.heal_compilation_errors(
                self.writer.output_dir,
                reviewer_feedback=reviewer_feedback
            )

            if healing_result.success and post_healing_cleanup:
                self._run_post_healing_cleanup()

            if healing_result.success:
                logger.info(f"[Gate D] Healing completed: {healing_result.message}")
                continue
            else:
                logger.warning(f"[Gate D] Healing could not resolve errors: {healing_result.message}")
                break

        logger.error("[Gate D] Compilation gate failed after healing attempts; see compilation.log")
        # Rollback to best-so-far snapshot if healing made things worse
        if best_snapshot and best_error_count is not None and prev_error_count > best_error_count:
            logger.info(
                "[Gate D] Rolling back to best-so-far state (%d errors vs current %d)",
                best_error_count, prev_error_count,
            )
            self._restore_java_files(best_snapshot)
        self._last_mvn_compile_success = False

    def _scoped_maven_compile_args(
        self, base_args: Optional[List[str]] = None
    ) -> List[str]:
        """Return Maven CLI args scoped to the current program module.

        In consolidated (Phase B) mode, adds ``-pl {PROG}-module -am``
        so Maven transitively builds all upstream dependencies
        (shared-module + any sibling program modules declared in the POM).

        In non-consolidated mode, returns *base_args* unchanged (full reactor).
        """
        args = list(base_args or [])
        if self.consolidated_program_name:
            prog_module = f"{self.consolidated_program_name}-module"
            args.extend(["-pl", prog_module, "-am"])
        return args

    def _validate_pom_deps_resolvable(self) -> None:
        """Fail-fast guard: check that all POM dependencies are resolvable.

        Resolves the correct Maven reactor root first, then runs
        ``mvn dependency:resolve`` scoped to the current program module.
        If this check is launched from a child module directory, Maven will
        try to resolve sibling modules from ``~/.m2`` and produce misleading
        "Could not find artifact" errors even when the generated reactor is
        well-formed.  Running from the aggregator root with ``-pl ... -am``
        avoids that false negative and still catches genuine missing deps.
        """
        import subprocess as _sp
        from core.docker_maven import check_maven_available, resolve_maven_command
        from core.maven_reactor_utils import resolve_maven_reactor_invocation

        mode, available = check_maven_available()
        if not available:
            return

        mvn_exe = resolve_maven_command()
        if not mvn_exe:
            return

        prog_module = f"{self.consolidated_program_name}-module"
        module_path = self.writer.output_dir / prog_module
        reactor_cwd, reactor_args = resolve_maven_reactor_invocation(module_path)
        cmd = [
            mvn_exe,
            *reactor_args,
            "dependency:resolve",
            "-q",
            "--no-transfer-progress",
        ]

        try:
            result = _sp.run(
                cmd,
                cwd=str(reactor_cwd),
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode == 0:
                logger.info(
                    "[Gate D] ✅ POM dependency resolution OK for %s",
                    prog_module,
                )
                return

            # Parse missing artifacts from stderr
            stderr = result.stderr or ""
            stdout = result.stdout or ""
            full_output = stderr + "\n" + stdout
            missing = [
                line.strip()
                for line in full_output.splitlines()
                if "Could not find artifact" in line or "POM" in line and "missing" in line
            ]
            if missing:
                logger.error(
                    "[Gate D] ⚠ POM dependency resolution FAILED for %s — "
                    "%d unresolved artifact(s). This is a build-order issue, "
                    "not a code defect. Ensure upstream modules are mvn-installed. "
                    "Missing:\n  %s",
                    prog_module,
                    len(missing),
                    "\n  ".join(missing),
                )
            else:
                logger.warning(
                    "[Gate D] dependency:resolve failed for %s (exit %d): %s",
                    prog_module,
                    result.returncode,
                    full_output[-500:],
                )
        except _sp.TimeoutExpired:
            logger.warning(
                "[Gate D] dependency:resolve timed out for %s", prog_module
            )
        except Exception as exc:
            logger.warning(
                "[Gate D] dependency:resolve check failed for %s: %s",
                prog_module,
                exc,
            )

    def _run_post_healing_cleanup(self):
        """Run structural cleanup on all Java files after a healing step (Phase 5)."""
        for rel_path in self.writer.files_written:
            if not rel_path.endswith(".java"):
                continue
            abs_path = self.writer.output_dir / rel_path
            if not abs_path.exists():
                continue
            try:
                content = abs_path.read_text(encoding="utf-8")
                cleaned = post_healing_ast_cleanup(content)
                if cleaned != content:
                    safe_write_text(abs_path, cleaned)
                    logger.debug(f"[Gate D] Post-healing cleanup applied to {rel_path}")
            except Exception as e:
                logger.warning(f"[Gate D] Post-healing cleanup failed for {rel_path}: {e}")

    def _validate_maven_module_dependencies(self) -> None:
        """Phase 7.5: Validate inter-module Maven dependencies.

        Checks that parent POM modules match disk, child POM sibling deps
        point to existing modules, Java imports are backed by POM deps,
        and no circular module dependencies exist.  Auto-fixes missing deps.
        """
        mvn_cfg = self.config.get("generation", {}).get("maven_validation", {})
        if not mvn_cfg.get("enabled", True):
            return
        try:
            from core.maven_module_dependency_validator import validate_maven_module_dependencies
            group_id = self.config.get("project", {}).get("group_id", "")
            report = validate_maven_module_dependencies(
                Path(self.writer.output_dir),
                group_id,
                fix_missing_deps=mvn_cfg.get("fix_missing_deps", True),
            )
            self._maven_module_validation_report = report
            if report["errors"]:
                for err in report["errors"][:10]:
                    logger.warning("[Phase 7.5] Maven module error: %s", err)
            if report["fixes_applied"]:
                logger.info(
                    "[Phase 7.5] Auto-fixed %d missing inter-module POM dependencies",
                    len(report["fixes_applied"]),
                )
        except Exception as e:
            logger.warning("[Phase 7.5] Maven module validation skipped: %s", e)
            self._maven_module_validation_report = {"error": str(e)}

    def _run_semantic_equivalence_validation(self) -> None:
        """Post-Gate D: validate that generated Java covers all IR statements.

        Uses ``SemanticEquivalenceValidator`` to compare each paragraph's IR
        statements against the generated service Java code.  Writes
        ``semantic_equivalence_report.json`` and stores the result on
        ``self._semantic_equivalence_report`` for the conversion report.
        """
        sev_cfg = self.config.get("generation", {}).get("semantic_validation", {})
        if not sev_cfg.get("enabled", True):
            logger.info("[Semantic Validation] Disabled via config")
            self._semantic_equivalence_report = {"enabled": False}
            return

        try:
            from core.semantic_equivalence_validator import SemanticEquivalenceValidator
            validator = SemanticEquivalenceValidator()
        except Exception as e:
            logger.warning("[Semantic Validation] Could not initialize: %s", e)
            self._semantic_equivalence_report = {"enabled": True, "error": str(e)}
            return

        service_files = self._gather_service_files()
        if not service_files:
            self._semantic_equivalence_report = {"enabled": True, "skipped": "no_service_files"}
            return

        # Build service stem -> file path lookup
        stem_to_path: Dict[str, Path] = {}
        for sf in service_files:
            stem_to_path[sf.stem] = sf

        all_reports = []
        programs_validated = 0
        for program_name, ir_data in self.ir_files.items():
            service_stem = f"{self.service_gen.naming.to_pascal_case(program_name)}Service"
            service_path = stem_to_path.get(service_stem)
            if not service_path or not service_path.exists():
                continue

            try:
                service_code = service_path.read_text(encoding="utf-8")
            except OSError:
                continue

            paragraphs = (ir_data.get("procedure_division") or {}).get("paragraphs") or []
            if not paragraphs:
                paragraphs = (ir_data.get("control_flow") or {}).get("paragraphs") or []

            program_reports = []
            for para in paragraphs:
                report = validator.validate_paragraph(para, service_code)
                program_reports.append(report)

            if program_reports:
                programs_validated += 1
                coverage = validator.generate_coverage_report(program_reports)
                coverage["program_name"] = program_name
                all_reports.append(coverage)

                if coverage["overall_coverage"] < 80.0:
                    logger.warning(
                        "[Semantic Validation] %s: coverage %.1f%% (%d/%d matched), "
                        "%d missing operations",
                        program_name,
                        coverage["overall_coverage"],
                        coverage["total_matched"],
                        coverage["total_statements"],
                        len(coverage["missing_operations"]),
                    )
                else:
                    logger.info(
                        "[Semantic Validation] %s: coverage %.1f%% — OK",
                        program_name, coverage["overall_coverage"],
                    )

        # Aggregate
        total_stmts = sum(r["total_statements"] for r in all_reports)
        total_matched = sum(r["total_matched"] for r in all_reports)
        overall = (total_matched / total_stmts * 100) if total_stmts > 0 else 100.0

        self._semantic_equivalence_report = {
            "enabled": True,
            "programs_validated": programs_validated,
            "total_statements": total_stmts,
            "total_matched": total_matched,
            "overall_coverage_pct": round(overall, 1),
            "programs": all_reports,
        }

        logger.info(
            "[Semantic Validation] Overall: %d programs, %d/%d statements matched (%.1f%%)",
            programs_validated, total_matched, total_stmts, overall,
        )

        # Write report
        try:
            report_path = self.writer.output_dir / "semantic_equivalence_report.json"
            safe_write_text(report_path,                 json.dumps(self._semantic_equivalence_report, indent=2, default=str))
            logger.info("[Semantic Validation] Report written to %s", report_path.name)
        except Exception as e:
            logger.warning("[Semantic Validation] Could not write report: %s", e)

        # Data flow tracing: validate COBOL data paths are preserved in Java
        self._run_data_flow_validation(stem_to_path)

    def _run_data_flow_validation(self, stem_to_path: Dict[str, Path]) -> None:
        """Validate that COBOL source→transform→sink data paths exist in Java."""
        df_cfg = self.config.get("generation", {}).get("data_flow_validation", {})
        if not df_cfg.get("enabled", True):
            return
        try:
            from core.data_flow_tracer import validate_data_flow
        except Exception as e:
            logger.warning("[DataFlow] Could not import tracer: %s", e)
            return

        df_reports = []
        for program_name, ir_data in self.ir_files.items():
            service_stem = f"{self.service_gen.naming.to_pascal_case(program_name)}Service"
            service_path = stem_to_path.get(service_stem)
            if not service_path or not service_path.exists():
                continue
            try:
                java_code = service_path.read_text(encoding="utf-8")
                report = validate_data_flow(ir_data, java_code, program_name)
                df_reports.append(report.to_dict())
            except Exception as e:
                logger.warning("[DataFlow] %s: validation failed: %s", program_name, e)

        if df_reports:
            self._semantic_equivalence_report["data_flow"] = df_reports
            total_paths = sum(r["complete_paths"] for r in df_reports)
            matched = sum(r["matched_in_java"] for r in df_reports)
            pct = (matched / total_paths * 100) if total_paths > 0 else 100.0
            logger.info(
                "[DataFlow] Overall: %d/%d complete data paths matched (%.1f%%)",
                matched, total_paths, pct,
            )

    def _run_testing_phase(self):
        testing_cfg = self.config.get('generation', {}).get('testing', {})
        if not testing_cfg.get('enabled', True):
            logger.info("[Gate E] Testing disabled")
            return

        service_files = self._gather_service_files_for_gate_e()
        if not service_files:
            logger.info("[Gate E] No service classes detected; skipping tests")
            return

        stem_to_program: Dict[str, str] = {}
        for prog_name in self.ir_files:
            stem = f"{self.service_gen.naming.to_pascal_case(prog_name)}Service"
            stem_to_program[stem] = prog_name

        self.testing_report = self.testing_orchestrator.run_tests(
            self.writer.output_dir,
            service_files,
            program_summaries=self.program_summaries or {},
            stem_to_program=stem_to_program,
        )

        generated = self.testing_report.get('generated_tests', [])
        logger.info(f"[Gate E] Generated {len(generated)} test files")
        test_result = self.testing_report.get('test_result', {})
        logger.info(
            f"[Gate E] Tests finished: success={test_result.get('success')}, "
            f"return_code={test_result.get('return_code')}"
        )
        report_path = self.writer.output_dir / "testing_report.json"
        try:
            safe_write_text(report_path, json.dumps(self.testing_report, indent=2, default=str))
            logger.info(f"[Gate E] Testing report written to {report_path.name}")
        except Exception as e:
            logger.warning(f"[Gate E] Could not write testing report: {e}")

        # Hard gate: when testing.required=true, test failure blocks the pipeline
        if testing_cfg.get("required", False):
            if not test_result.get("success", False):
                raise QualityGateFailure(
                    f"Gate E hard gate: tests failed "
                    f"(return_code={test_result.get('return_code')}, "
                    f"reason={test_result.get('reason')!r}). "
                    f"Set generation.testing.required=false to make advisory."
                )

    def _run_reactor_compile_probe(self) -> Dict[str, Any]:
        """Parent POM ``mvn clean compile`` — cached in ``self._reactor_compile_probe_result``."""
        if self._reactor_compile_probe_result is not None:
            return self._reactor_compile_probe_result
        compilation_cfg = self.config.get("generation", {}).get("compilation", {})
        timeout_seconds = int(compilation_cfg.get("compile_timeout_seconds", 900))
        result = probe_reactor_compile(
            Path(self.writer.output_dir),
            timeout_seconds=timeout_seconds,
        )
        self._reactor_compile_probe_result = result
        return result

    def _probe_maven_compile_legacy(self) -> bool:
        """Non-clean compile (legacy) when ``require_reactor_clean_compile`` is false."""
        import platform

        from core.docker_maven import check_maven_available, compile_with_docker

        comp_cfg = self.config.get("generation", {}).get("compilation", {})
        pref = comp_cfg.get("maven_preference", "auto")
        maven_mode, maven_avail = check_maven_available(preference=pref)
        if not maven_avail:
            return False
        project = self.writer.output_dir
        if maven_mode == "docker":
            return bool(compile_with_docker(project).get("success"))
        maven_cmd = "mvn.cmd" if platform.system() == "Windows" else "mvn"
        try:
            result = subprocess.run(
                [maven_cmd, "compile", "-q", "-B"],
                cwd=str(project),
                capture_output=True,
                text=True,
                timeout=900,
                check=False,
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return False

    def _probe_maven_compile_succeeded(self) -> bool:
        """Strict compile check: ``mvn clean compile`` by default (Phase A reactor probe)."""
        qg = self.config.get("generation", {}).get("quality_gates", {})
        if qg.get("require_reactor_clean_compile", True):
            res = self._run_reactor_compile_probe()
            return bool(res.get("success"))
        return self._probe_maven_compile_legacy()

    def _sanitize_all_services_for_ir_callees_on_disk(self) -> None:
        """Apply ``callee_reference_sanitizer`` to every IR-backed ``*Service.java`` on disk (Gate D)."""
        from core.callee_reference_sanitizer import sanitize_java_for_ir_callees

        root = Path(self.writer.output_dir)
        if not root.is_dir() or not self.ir_files:
            return
        updated = 0
        for ir_key, ir_data in self.ir_files.items():
            expected_name = f"{self.naming.to_pascal_case(ir_key)}Service.java"
            for path in root.rglob(expected_name):
                if "target" in path.parts:
                    continue
                ps = path.as_posix()
                if "/src/test/" in ps:
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                    new = sanitize_java_for_ir_callees(text, ir_data, self.naming)
                    if new != text:
                        safe_write_text(path, new)
                        updated += 1
                except OSError as e:
                    logger.debug("[callee_sanitizer] skip %s: %s", path, e)
        if updated:
            logger.info(
                "[Gate D] Callee sanitizer refreshed {} service file(s) on disk",
                updated,
            )

    def _align_all_service_public_classes_with_file_stems_on_disk(self) -> None:
        """Fix ``public class Wrong`` vs ``*Service.java`` stem before static validation.

        LLM merge/copy can leave another program's service class name in the file
        body while the path remains correct.  javac requires the public top-level
        class to match the file name.  We only rewrite the class declaration,
        constructors, and ``*.class`` literals — not arbitrary type references
        (e.g. injected callee services) that happen to share the wrong simple name.
        """
        root = Path(self.writer.output_dir)
        if not root.is_dir():
            return
        updated = 0
        for path in root.rglob("*Service.java"):
            if "target" in path.parts:
                continue
            ps = path.as_posix()
            if "/src/test/" in ps:
                continue
            stem = path.stem
            if not stem.endswith("Service"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
                fixed = self._align_service_public_class_to_file_stem(text, stem)
                if fixed != text:
                    safe_write_text(path, fixed)
                    updated += 1
                    logger.info(
                        "[Gate D] Aligned public class with file stem in %s",
                        path.name,
                    )
            except OSError as e:
                logger.debug("[service_class_align] skip %s: %s", path, e)
        if updated:
            logger.info(
                "[Gate D] Public class / filename alignment: updated %d service file(s)",
                updated,
            )

    @staticmethod
    def _align_service_public_class_to_file_stem(java_code: str, file_stem: str) -> str:
        """When ``public class X`` != *file_stem*, rename declaration and safe self-references."""
        m = re.search(r"\bpublic\s+class\s+(\w+)\b", java_code)
        if not m or m.group(1) == file_stem:
            return java_code
        old = m.group(1)
        out = java_code
        out = re.sub(
            rf"\bpublic\s+class\s+{re.escape(old)}\b",
            f"public class {file_stem}",
            out,
            count=1,
        )
        for vis in ("public", "protected", "private"):
            out = re.sub(
                rf"\b{vis}\s+{re.escape(old)}\s*\(",
                f"{vis} {file_stem}(",
                out,
            )
        out = re.sub(rf"\b{re.escape(old)}\.class\b", f"{file_stem}.class", out)
        return out

    def _conversion_report_ir_program_keys(self) -> List[str]:
        """Union of loaded IR keys and COBOL programs from the enriched manifest (Phase C)."""
        keys: set = set(self.ir_files.keys())
        for p in self.manifest.get("programs") or []:
            if not isinstance(p, dict):
                continue
            name = p.get("name")
            if not name:
                continue
            ptype = (p.get("type") or "").strip().upper()
            if ptype in ("MAIN_PROGRAM", "SUBPROGRAM", ""):
                keys.add(name)
        return sorted(keys)

    def _build_conversion_dashboard(self) -> Dict[str, Any]:
        """Per-program + pipeline metrics for dashboards (LLM calls, Gate B stubs, Gate D summary)."""
        per_program: Dict[str, Any] = {}
        for name, r in self.conversion_results.items():
            gb = r.gate_b_trace or {}
            b2 = gb.get("b2") or {}
            stubs = b2.get("stubbed_methods") or []
            per_program[name] = {
                "llm_calls": getattr(r, "llm_calls", 0),
                "gate_b": {
                    "stub_count": len(stubs),
                    "stubbed_methods": stubs,
                    "b2_errors_fixed": b2.get("errors_fixed"),
                    "b2_iterations_used": b2.get("iterations_used"),
                    "b1_5_methods_repaired": (gb.get("b1_5") or {}).get("methods_repaired"),
                    "b8": gb.get("b8"),
                    "syntax_gate": gb.get("syntax_gate"),
                },
            }
        gd = self._gate_d_report or {}
        pipeline = {
            "total_llm_calls": self.llm.call_count if self.llm else 0,
            "gate_d_path": gd.get("path"),
            "gate_d_healing_iterations": gd.get("healing_iterations"),
            "gate_d_total_fixes_applied": gd.get("total_fixes_applied"),
            "gate_d_error_reduction": gd.get("error_reduction"),
            "gate_d_initial_error_count": gd.get("initial_error_count"),
            "gate_d_final_error_count": gd.get("final_error_count"),
        }
        return {"per_program": per_program, "pipeline": pipeline}

    def _persist_gate_d_feedback_file(self, out_dir: Path) -> None:
        """Write ``gate_d_feedback.json`` for the next conversion run (Gate D → Gate B loop)."""
        gdf = self.config.get("generation", {}).get("gate_d_feedback", {})
        if not gdf.get("enabled", True):
            return
        try:
            payload = build_gate_d_feedback_payload(
                pipeline_run_id=self.pipeline_run_id,
                gate_d_report=self._gate_d_report,
                compilation_report=self._compilation_report,
                output_dir=out_dir,
            )
            path = save_gate_d_feedback(out_dir, payload)
            if path:
                logger.info("[gate_d_feedback] wrote %s for next-run Gate B prompts", path.name)
        except Exception as e:
            logger.warning("[gate_d_feedback] could not persist: %s", e)

    def _sync_gate_d_errors_to_compilation_report(self) -> None:
        """Ensure ``compilation_report.programs.<name>`` has the final error
        list and count from Gate D, regardless of which Gate D path ran.

        The deep agent writes errors to ``gate_d.result`` but the
        ``compilation_report.programs`` section may have ``errors: []`` and
        ``compilation_errors: 0`` because the file-level compilation manager
        ran before Gate D's deep agent.  This method copies the authoritative
        error data from Gate D back into the compilation report so all
        downstream consumers see consistent numbers.
        """
        if self._compilation_report is None or self._gate_d_report is None:
            return
        programs = self._compilation_report.get("programs") or {}
        gate_d_result = self._gate_d_report.get("result") or {}
        final_errors = gate_d_result.get("remaining_errors") or []
        final_count = gate_d_result.get("final_error_count", 0) or 0
        initial_count = gate_d_result.get("initial_error_count", 0) or 0

        for prog_name, prog_report in programs.items():
            existing_errors = prog_report.get("errors") or []
            existing_count = prog_report.get("compilation_errors", 0) or 0
            comp_status = prog_report.get("compilation_status", "UNKNOWN")
            updated = False

            # Gate D is authoritative for the final compile state.
            if comp_status == "FAIL" and final_count > 0:
                if existing_count != final_count:
                    prog_report["compilation_errors"] = final_count
                    updated = True
                if final_errors and existing_errors != final_errors:
                    prog_report["errors"] = final_errors
                    updated = True
                if updated:
                    logger.info(
                        "[conversion_report] Synced Gate D errors to compilation_report.programs.%s: "
                        "compilation_errors=%d, errors_len=%d",
                        prog_name, prog_report.get("compilation_errors", 0), len(prog_report.get("errors", [])),
                    )

    def _write_conversion_report(self) -> None:
        """Emit ``conversion_report.json`` at repo root (Phase A)."""
        qg = self.config.get("generation", {}).get("quality_gates", {})
        if not qg.get("write_conversion_report", True):
            return
        out_dir = Path(self.writer.output_dir)
        if not out_dir.is_dir():
            return
        if qg.get("reactor_probe_for_report", False) and self._reactor_compile_probe_result is None:
            try:
                self._run_reactor_compile_probe()
            except Exception as e:
                logger.warning("[conversion_report] reactor probe failed: %s", e)

        lint_msgs: List[str]
        if self._architecture_lint_messages is not None:
            lint_msgs = self._architecture_lint_messages
        elif qg.get("architecture_lint", True):
            lint_msgs = run_architecture_lint(out_dir)
        else:
            lint_msgs = []

        topo_label = effective_maven_topology(
            self.manifest, self.consolidated_program_name
        )
        gate_d_payload: Dict[str, Any] = {}
        if self._gate_d_report is not None:
            gate_d_payload.update(self._gate_d_report)
        if self._gate_d_routing is not None:
            gate_d_payload["routing"] = self._gate_d_routing

        payload: Dict[str, Any] = {
            "pipeline_run_id": self.pipeline_run_id,
            "runtime_policy": self._runtime_policy.to_public_dict(),
            "program_outcomes": {
                name: {
                    "stop_ship": r.stop_ship,
                    "stop_ship_reason": r.stop_ship_reason,
                    "failure_kind": r.failure_kind or None,
                    "quarantine_recommended": r.quarantine_recommended,
                    "policy_skipped_service_generation": r.policy_skipped_service_generation,
                }
                for name, r in self.conversion_results.items()
            },
            "ir_program_keys": self._conversion_report_ir_program_keys(),
            "gate_d_maven_compile_ok": self._maven_compile_ok,
            "compilation_report": self._compilation_report,
            "maven_topology": topo_label,
            "architecture_lint_violations": lint_msgs,
            "architecture_lint_count": len(lint_msgs),
            "reactor_compile_probe": self._reactor_compile_probe_result,
            "quality_gate_abort_reason": self._quality_gate_abort_reason,
            "gate_e": None,
            "semantic_equivalence": getattr(self, "_semantic_equivalence_report", None),
            "maven_module_validation": getattr(self, "_maven_module_validation_report", None),
            "gate_d": gate_d_payload if gate_d_payload else None,
            "pre_gate_d": self._pre_gate_d_contract_result,
        }
        # Task 8.1.c: Inject gate_b_symbol_resolution metrics from ServiceGenerator
        sr_metrics = getattr(self.service_gen, "_symbol_resolution_metrics", None)
        if sr_metrics is not None:
            payload["gate_b_symbol_resolution"] = sr_metrics
        if self.testing_report is not None:
            payload["gate_e"] = {
                "test_result": self.testing_report.get("test_result"),
                "generated_tests_count": len(
                    self.testing_report.get("generated_tests") or []
                ),
            }
        payload["dashboard"] = self._build_conversion_dashboard()
        self._persist_gate_d_feedback_file(out_dir)
        report_path = out_dir / "conversion_report.json"
        try:
            safe_write_text(report_path, json.dumps(payload, indent=2, default=str))
            emit_pipeline_event(
                logger,
                self.pipeline_run_id,
                "conversion_report_written",
                enabled=self._pipeline_envelope_emit,
                path=str(report_path),
            )
            logger.info("[conversion_report] wrote %s", report_path.name)
        except OSError as e:
            logger.warning("[conversion_report] could not write: %s", e)

    def _enforce_strict_quality_gates(self) -> None:
        """Raise QualityGateFailure when ``generation.quality_gates.strict`` is enabled."""
        qg = self.config.get("generation", {}).get("quality_gates", {})
        out_dir = Path(self.writer.output_dir)

        if qg.get("architecture_lint", True):
            lint_errors = run_architecture_lint(out_dir)
            self._architecture_lint_messages = list(lint_errors)
            for msg in lint_errors:
                logger.warning("[architecture_lint] %s", msg)
            if lint_errors and qg.get("strict", False):
                raise QualityGateFailure(
                    "Strict quality gate: architecture_lint failed — "
                    + "; ".join(lint_errors[:5])
                    + (f" … (+{len(lint_errors) - 5} more)" if len(lint_errors) > 5 else "")
                )

        if not qg.get("strict", False):
            return

        compilation_cfg = self.config.get("generation", {}).get("compilation", {})
        if not compilation_cfg.get("enabled", True):
            logger.info("[Quality gates] strict mode: compilation disabled — skipping compile probe")
        else:
            if not self._probe_maven_compile_succeeded():
                probe = self._reactor_compile_probe_result or {}
                excerpt = (probe.get("log_excerpt") or "").strip()
                rc = probe.get("return_code")
                tail = f" return_code={rc}." if rc is not None else "."
                if excerpt:
                    excerpt = excerpt[:4000]
                    msg = (
                        "Strict quality gate: parent reactor "
                        "`mvn clean compile` failed"
                        + tail
                        + " Log excerpt:\n"
                        + excerpt
                    )
                else:
                    msg = (
                        "Strict quality gate: parent reactor "
                        "`mvn clean compile` failed"
                        + tail
                        + " See compilation.log in output dir."
                    )
                raise QualityGateFailure(msg)
            logger.info("[Quality gates] strict mode: final reactor clean compile probe succeeded")

        require_tests = qg.get("strict_require_tests", True)
        testing_cfg = self.config.get("generation", {}).get("testing", {})
        if require_tests and testing_cfg.get("enabled", True):
            if self.testing_report is None:
                logger.info(
                    "[Quality gates] strict mode: Gate E not executed (no services / skipped) — OK"
                )
            else:
                test_result = self.testing_report.get("test_result") or {}
                if not test_result.get("success", False):
                    raise QualityGateFailure(
                        "Strict quality gate: Maven tests did not succeed "
                        f"(return_code={test_result.get('return_code')}, "
                        f"reason={test_result.get('reason')!r})."
                    )
                logger.info("[Quality gates] strict mode: Gate E test probe succeeded")

    def _gather_service_files(self, ir_only: bool = True) -> List[Path]:
        """Collect generated service Java files.

        Args:
            ir_only: When True (default), only return service files whose
                stem maps to a known ``self.ir_files`` key.  This filters
                out framework/infrastructure files like CicsMessageService
                that have no COBOL IR backing and would cause spurious
                "No IR data" warnings in Gate D.5 and other IR-dependent
                phases.
        """
        # Build set of valid stems from IR keys (e.g. "BankcicsService")
        valid_stems: set = set()
        if ir_only and hasattr(self, 'ir_files') and self.ir_files:
            for prog_name in self.ir_files:
                stem = f"{self.service_gen.naming.to_pascal_case(prog_name)}Service"
                valid_stems.add(stem)

        services = []
        for rel_path in self.writer.files_written:
            if not rel_path.endswith("Service.java"):
                continue
            full_path = self.writer.output_dir / rel_path
            if not full_path.exists():
                continue
            if ir_only and valid_stems and full_path.stem not in valid_stems:
                continue
            services.append(full_path)
        return services

    def _gather_service_files_for_gate_e(self) -> List[Path]:
        """Service paths for Gate E after Gate D / healing.

        Merges the writer manifest with a fresh ``src/main/java`` disk scan so tests
        target every IR-backed ``*Service.java`` present on disk (healing may add or
        replace paths not reflected in ``files_written``).
        """
        base = self._gather_service_files()
        gate_e = self.config.get("generation", {}).get("gate_e", {})
        if not gate_e.get("post_healing_disk_scan", True):
            return base

        valid_stems: set = set()
        if hasattr(self, "ir_files") and self.ir_files:
            for prog_name in self.ir_files:
                stem = f"{self.service_gen.naming.to_pascal_case(prog_name)}Service"
                valid_stems.add(stem)

        by_key: Dict[Path, Path] = {}
        for p in base:
            try:
                by_key[p.resolve()] = p
            except OSError:
                by_key[p] = p

        extra = 0
        for root in self._gate_e_service_scan_roots(base):
            for path in root.rglob("*Service.java"):
                if "src" not in path.parts or "main" not in path.parts or "java" not in path.parts:
                    continue
                try:
                    rel = path.relative_to(self.writer.output_dir)
                except ValueError:
                    continue
                if "src/main/java" not in rel.as_posix():
                    continue
                if valid_stems and path.stem not in valid_stems:
                    continue
                try:
                    key = path.resolve()
                except OSError:
                    key = path
                if key not in by_key:
                    extra += 1
                by_key[key] = path

        if extra:
            logger.info(
                "[Gate E] Post-healing disk scan added %d service file(s) not in writer manifest",
                extra,
            )

        return sorted(by_key.values(), key=lambda x: str(x).lower())

    def _gate_e_service_scan_roots(self, base: List[Path]) -> List[Path]:
        """Limit Gate E disk scans to module roots that belong to this conversion scope."""
        roots: List[Path] = []
        seen: set = set()

        def _add(root: Optional[Path]) -> None:
            if root is None or not root.exists():
                return
            try:
                key = root.resolve()
            except OSError:
                key = root
            if key in seen:
                return
            seen.add(key)
            roots.append(root)

        for path in base:
            current = Path(path)
            while current != current.parent:
                if current.name == "src":
                    _add(current.parent)
                    break
                current = current.parent

        if roots:
            return roots

        out_root = Path(self.writer.output_dir)
        if hasattr(self, "ir_files") and self.ir_files:
            for prog_name in self.ir_files:
                _add(out_root / f"{prog_name}-module")

        consolidated = getattr(self, "consolidated_program_name", None)
        if consolidated:
            _add(out_root / f"{consolidated}-module")

        if roots:
            return roots
        return [out_root]

    def _collect_reviewer_metrics(self) -> Dict[str, Any]:
        """Safely obtain reviewer agent metrics only when an event loop is running.

        The previous implementation checked loop_manager.is_running() but still
        triggered RuntimeWarning: coroutine never awaited because
        get_performance_metrics() internally calls PerformanceMonitor.get_current_metrics()
        which is async.  In a sync context that inner coroutine is created but
        never scheduled, and Python's GC reports it.

        Fix: use asyncio.get_running_loop() which raises RuntimeError when there
        is genuinely no running loop — bail out before touching the reviewer agent.
        """
        import asyncio
        if not self.reviewer_agent:
            return {}

        # Detect whether we are inside a running event loop.
        # asyncio.get_running_loop() is the correct test — it raises RuntimeError
        # in a sync (non-async) context, which is exactly when we must not call
        # any method that internally creates unawaited coroutines.
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # No running loop — skip entirely to avoid RuntimeWarning
            logger.debug("[Gate D] Reviewer metrics skipped: no running event loop")
            return {}

        # We have a running loop — safe to call the metrics accessor
        try:
            metrics = self.reviewer_agent.get_performance_metrics()
            if asyncio.iscoroutine(metrics):
                # The accessor itself is async — close the coroutine without
                # awaiting so we don't leak it into GC
                metrics.close()
                logger.debug(
                    "[Gate D] Reviewer metrics skipped: "
                    "get_performance_metrics returned a coroutine in sync context"
                )
                return {}
            if metrics:
                return {"issues": metrics.get("issues", [])}
        except Exception as exc:
            logger.debug(f"[Gate D] Reviewer metrics collection failed: {exc}")
        return {}

    def _run_planning_phase(self) -> None:
        """Post–Gate A planning: LLM writes Markdown + JSON under ``output_dir`` (before Gate B)."""
        plan_cfg = self.config.get("generation", {}).get("planning_phase", {})
        if not plan_cfg.get("enabled", False):
            return
        logger.info("  [Planning] Post–Gate A planning phase (Markdown + JSON)…")
        project_meta = {
            "name": (self.config.get("project") or {}).get("name"),
            "group_id": (self.config.get("project") or {}).get("group_id"),
            "version": (self.config.get("project") or {}).get("version"),
        }
        ctx = build_planning_context_from_engine(
            manifest=self.manifest or {},
            architecture=self.architecture,
            program_summaries=self.program_summaries or {},
            ir_program_names=list(self.ir_files.keys()),
            classification_report=self.classification_report,
            project_dna=self.project_dna,
            project_meta=project_meta,
        )
        agent = PlanningPhaseAgent(plan_cfg, self.llm)
        result = agent.run(ctx)
        self._planning_phase_result = result
        subdir = plan_cfg.get("subdir", "planning")
        md_name = plan_cfg.get("markdown_filename", "planning_phase.md")
        js_name = plan_cfg.get("json_filename", "planning_phase.json")
        self.writer.write_file(f"{subdir}/{md_name}", result.markdown_body)
        if result.structured:
            self.writer.write_file(
                f"{subdir}/{js_name}", json.dumps(result.structured, indent=2)
            )
        elif plan_cfg.get("write_empty_json", True):
            self.writer.write_file(f"{subdir}/{js_name}", "{}\n")
        # Optional: same JSON alongside analysis artifacts (e.g. unified/) for the analysis engine tree.
        if plan_cfg.get("mirror_json_to_artifacts_dir", False):
            rel = (plan_cfg.get("mirror_json_relative_path") or "").strip().replace("\\", "/")
            if rel:
                try:
                    dest = self.artifacts_dir / rel
                    safe_mkdir(dest.parent)
                    if result.structured:
                        mirror_body = json.dumps(result.structured, indent=2) + "\n"
                    elif plan_cfg.get("write_empty_json", True):
                        mirror_body = "{}\n"
                    else:
                        mirror_body = None
                    if mirror_body is not None:
                        safe_write_text(dest, mirror_body)
                        logger.info(
                            "  [Planning] Mirrored planning JSON to artifacts: %s",
                            dest,
                        )
                except OSError as exc:
                    logger.warning(
                        "  [Planning] Could not mirror planning JSON to artifacts (%s): %s",
                        rel,
                        exc,
                    )
        if not result.ok and plan_cfg.get("fail_on_error", False):
            raise RuntimeError(
                f"Planning phase failed: {result.error or 'unknown error'}"
            )
        logger.info(
            "  [Planning] Wrote %s/%s (structured=%s, ok=%s)",
            subdir,
            md_name,
            bool(result.structured),
            result.ok,
        )

    def run_java_scaffold_dry_run(self) -> Dict[str, Any]:
        """
        Plan Java scaffolding FQNs and name collisions without generating sources.

        Writes ``java_scaffold_preview.json`` under the output directory.
        """
        from shared.java_scaffold_preview import (
            build_java_scaffold_preview,
            build_java_scaffold_preview_json,
        )

        group_id = (self.config.get("project") or {}).get("group_id", "com.example")
        preview = build_java_scaffold_preview(
            self.manifest or {},
            group_id=group_id,
            ir_program_names=list(self.ir_files.keys()),
            classification_report=self.classification_report,
            cics_resources=self.cics_resources,
            batch_schedule=self.batch_schedule,
        )
        self.writer.write_file(
            "java_scaffold_preview.json",
            build_java_scaffold_preview_json(preview),
        )
        summary = self.writer.get_summary()
        summary["dry_run_scaffold"] = True
        summary["java_scaffold_preview"] = preview
        logger.info(
            "  [Scaffold dry-run] units=%d collisions=%d — wrote java_scaffold_preview.json",
            preview.get("unit_count", 0),
            preview.get("collision_count", 0),
        )
        return summary

    def _find_service_definition(self, program_name: str):
        """
        Find service class definition in manifest for a program.
        
        Args:
            program_name: COBOL program name (e.g., 'MAINPROG', 'CALCUTIL')
            
        Returns:
            Service class definition dict or None if not found
        """
        for cls in self.manifest.get('classes', []):
            if cls.get('type') == 'SERVICE':
                mapped_from = cls.get('mapped_from', '').upper()
                if mapped_from == program_name.upper():
                    return cls
        return None
    
    def _is_file_section_record(self, cobol_record_name: str) -> bool:
        """
        Check if a COBOL record is from FILE SECTION (FD) vs WORKING-STORAGE
        
        FILE SECTION records are persistent entities (database tables)
        WORKING-STORAGE records are transient state (ProgramContext fields)
        
        Args:
            cobol_record_name: Original COBOL record name (e.g., "ACCOUNT-RECORD")
            
        Returns:
            True if record is from FILE SECTION, False if WORKING-STORAGE
        """
        # Check IR files for metadata.section
        for program_name, ir_data in self.ir_files.items():
            data_model = ir_data.get('data_model', {})
            records = data_model.get('records', [])
            
            for record in records:
                record_name = record.get('name', '').upper()
                if record_name == cobol_record_name:
                    # Check metadata section
                    metadata = record.get('metadata', {})
                    section = metadata.get('section', '')
                    
                    # FILE SECTION records start with "FD-"
                    if section.startswith('FD-'):
                        return True
                    # WORKING-STORAGE records
                    elif section == 'WORKING-STORAGE':
                        return False
        
        # Default: if not found or unclear, assume WORKING-STORAGE (safer)
        return False
    
    def generate_repositories(self):
        """Generate Spring Data JPA repositories for entities"""
        logger.info("  Generating JPA repositories...")
        
        generated_count = 0
        
        # First, generate repositories explicitly defined in manifest
        repository_classes = [
            cls for cls in self.manifest.get('classes', [])
            if cls.get('type') == 'REPOSITORY'
        ]
        
        if repository_classes:
            logger.info(f"  Found {len(repository_classes)} repository definitions in manifest")
            
            # Track which entities will actually be generated (FILE SECTION entities with >1 fields)
            # or SQL entities. We should NOT generate repositories for:
            # - Single-field WORKING-STORAGE variables (they're fields in ProgramContext, not entities)
            # - SQL host variables (DBNAME, USERNAME, PASSWD, etc.)
            valid_entity_names = self._get_valid_entity_names()
            
            skipped_count = 0
            for repo_def in repository_classes:
                try:
                    # Extract info from manifest
                    entity_name = repo_def.get('entity', '')
                    package = repo_def.get('package', f"{self.config['project']['group_id']}.shared.repository")
                    module = repo_def.get('module', 'shared-module')
                    repo_name = repo_def.get('name', f"{entity_name}Repository")
                    
                    # Find the entity definition to get field info
                    entity_def = self._find_entity_definition(entity_name)
                    
                    # IMPORTANT: Skip repositories for invalid entities
                    # An entity is invalid if:
                    # 1. It doesn't exist or has no definition
                    # 2. It's a single-field class (working storage variable, not a real entity)
                    # 3. It's not in the list of valid entity names that will actually be generated
                    if not self._is_valid_repository_entity(entity_name, entity_def, valid_entity_names):
                        logger.info(f"    Skipping {repo_name} - entity '{entity_name}' is a working storage variable, not a persistent entity")
                        skipped_count += 1
                        continue
                    
                    # Generate repository code
                    repo_code = self._generate_repository_from_manifest(repo_def, entity_def)
                    repo_code = self._ensure_repository_interface_syntax(repo_code)
                    self._validate_repository_interface_java(repo_code, repo_name)
                    
                    self.writer.write_java_class(
                        package,
                        repo_name,
                        repo_code,
                        module=module
                    )
                    
                    generated_count += 1
                    logger.info(f"    Generated {repo_name}")
                except Exception as e:
                    logger.error(f"  Failed to generate repository {repo_def.get('name')}: {e}")
            
            if skipped_count > 0:
                logger.info(f"  Skipped {skipped_count} repositories (for working storage variables)")
        
        # Also generate repositories for FILE SECTION entities (if any)
        file_section_entities = []
        for cls in self.manifest.get('classes', []):
            if cls.get('type') == 'DOMAIN' and cls.get('field_count', 0) > 1:
                mapped_from = cls.get('mapped_from', '').upper()
                if self._is_file_section_record(mapped_from):
                    file_section_entities.append(cls)
        
        if file_section_entities:
            # Prepare manifest with FILE SECTION entities
            full_manifest = {
                "enriched_manifest": {
                    "domain_classes": file_section_entities
                },
                "project_metadata": {
                    "base_package": self.config['project']['group_id']
                }
            }
            
            # Generate repositories using existing generator
            output_path = Path(self.writer.output_dir)
            generated_files = self.repository_gen.generate(full_manifest, output_path)
            generated_count += len(generated_files)
        
        logger.info(f"  Generated {generated_count} repository interfaces total")

    # ------------------------------------------------------------------
    # v1.3 helper: build entity catalog with PK metadata for SQLAnalyzer
    # ------------------------------------------------------------------
    def _build_sql_entity_catalog(
        self, sql_entities: list,
    ) -> list:
        """Build an entity catalog list suitable for SQLAnalyzer v1.3 path.

        Each entry contains ``table_name``, ``class_name``,
        ``primary_key_fields`` (Java camelCase), ``primary_key_columns``
        (DB column names), and per-column ``nullable`` flag.

        PK detection reuses ``EntityGenerator._determine_primary_keys``
        logic on the column list (columns are mapped to the field-dict
        shape that ``_determine_primary_keys`` expects).
        """
        catalog: list = []
        for ent in sql_entities or []:
            columns = ent.get('columns') or []
            # Map columns to the field-dict shape expected by _determine_primary_keys
            pseudo_fields = []
            for col in columns:
                pseudo_fields.append({
                    'name': col.get('java_name') or col.get('name', ''),
                    'column_name': (col.get('name') or '').upper(),
                    'is_primary_key': col.get('is_primary_key', False),
                    'nullable': col.get('nullable', True),
                    'type': col.get('type', 'String'),
                    'java_type': col.get('java_type') or col.get('type', 'String'),
                })
            pks = self.entity_gen._determine_primary_keys(pseudo_fields)
            pk_fields = [pk['name'] for pk in pks]
            pk_columns = [pk['column_name'] for pk in pks]

            catalog.append({
                'table_name': ent.get('table_name', ''),
                'class_name': ent.get('class_name', ''),
                'name': ent.get('class_name', ''),
                'mapped_from': ent.get('table_name', ''),
                'primary_key_fields': pk_fields,
                'primary_key_columns': pk_columns,
                'fields': pseudo_fields,
            })
        return catalog
    
    def _find_entity_definition(self, entity_name: str):
        """
        Find entity/domain class definition by name.
        
        Searches for DOMAIN class by:
        1. Exact name match
        2. mapped_from match (e.g., 'Datadef' might map from 'DATADEF' copybook)
        
        Args:
            entity_name: Entity name to find (e.g., 'Datadef', 'WsCalcRecord')
            
        Returns:
            Class definition dict or None if not found
        """
        entity_upper = entity_name.upper()
        
        for cls in self.manifest.get('classes', []):
            if cls.get('type') == 'DOMAIN':
                # Check exact name match
                if cls.get('name') == entity_name:
                    return cls
                # Check mapped_from match (for copybook-sourced classes)
                mapped_from = cls.get('mapped_from', '').upper()
                if mapped_from == entity_upper:
                    return cls
        return None
    
    def _get_valid_entity_names(self) -> set:
        """
        Get a set of entity names that will actually be generated.
        
        Valid entities are:
        1. FILE SECTION records (database entities from COBOL files)
        2. SQL entities derived from embedded SQL
        3. DOMAIN classes with more than 1 field (not single-value host variables)
        
        Returns:
            Set of valid entity names that will have corresponding Java classes
        """
        valid_names = set()
        
        # Get FILE SECTION entities (these get generated as JPA entities)
        for cls in self.manifest.get('classes', []):
            if cls.get('type') == 'DOMAIN':
                # Check if it's a FILE SECTION record (persistent entity)
                mapped_from = cls.get('mapped_from', '').upper()
                if self._is_file_section_record(mapped_from):
                    # Only include if it has more than 1 field
                    if cls.get('field_count', 0) > 1:
                        valid_names.add(cls.get('name'))
        
        # Get SQL entities (from generate_sql_entities)
        sql_entities = self.manifest.get('sql_entities', [])
        for entity in sql_entities:
            valid_names.add(entity.get('name'))
        
        # Also check for entities in the sql_tables section
        sql_tables = self.manifest.get('sql_tables', [])
        for table in sql_tables:
            entity_name = table.get('entity_name') or table.get('name')
            if entity_name:
                valid_names.add(entity_name)
        
        return valid_names
    
    def _is_valid_repository_entity(self, entity_name: str, entity_def: dict, valid_entity_names: set) -> bool:
        """
        Check if an entity is valid for repository generation.
        
        An entity is INVALID (should NOT generate repository) if:
        1. It's a single-field working storage variable (DBNAME, USERNAME, HCUSTID, etc.)
        2. It has no definition at all
        3. It's not in the list of valid entity names that will be generated
        
        Args:
            entity_name: Name of the entity from repository definition
            entity_def: Entity definition dict (may be None)
            valid_entity_names: Set of valid entity names that will be generated
            
        Returns:
            True if repository should be generated, False otherwise
        """
        # If entity is in the valid names set, it's valid
        if entity_name in valid_entity_names:
            return True
        
        # If we have a definition, check field count
        if entity_def:
            field_count = entity_def.get('field_count', 0)
            
            # Single-field classes are typically SQL host variables, not entities
            # These are things like: DBNAME, USERNAME, PASSWD, HCUSTID, etc.
            if field_count <= 1:
                return False
            
            # Check if it's a FILE SECTION record
            mapped_from = entity_def.get('mapped_from', '').upper()
            if self._is_file_section_record(mapped_from):
                return True
        
        # No definition found - likely the entity doesn't exist
        return False
    
    def _generate_repository_from_manifest(self, repo_def: dict, entity_def: dict = None) -> str:
        """Generate repository interface from manifest definition."""
        entity_name = repo_def.get('entity', 'Entity')
        repo_name = repo_def.get('name', f"{entity_name}Repository")
        package = repo_def.get('package', f"{self.config['project']['group_id']}.shared.repository")
        
        # Get entity package and CORRECT entity name from actual definition
        entity_package = f"{self.config['project']['group_id']}.shared.model"
        if entity_def:
            entity_package = entity_def.get('package', entity_package)
            # IMPORTANT: Use actual class name, not the one in repo definition!
            # This handles cases like: repo says 'Datadef' but class is 'WsCalcRecord'
            actual_entity_name = entity_def.get('name')
            if actual_entity_name and actual_entity_name != entity_name:
                logger.info(f"    Repository entity '{entity_name}' maps to actual class '{actual_entity_name}'")
                entity_name = actual_entity_name
        
        # Get custom methods from manifest
        custom_methods = repo_def.get('methods', [])
        
        # Build repository code
        lines = [
            f"package {package};",
            "",
            f"import {entity_package}.{entity_name};",
            "import org.springframework.data.jpa.repository.JpaRepository;",
            "import org.springframework.stereotype.Repository;",
            "import java.util.List;",
            "import java.util.Optional;",
            "import java.math.BigDecimal;",
            "",
            "/**",
            f" * Repository interface for {entity_name}",
            f" * Generated from manifest definition",
            " */",
            "@Repository",
            f"public interface {repo_name} extends JpaRepository<{entity_name}, Long> {{",
            "",
        ]
        
        # Get the original entity name from repo_def for replacement
        original_entity_name = repo_def.get('entity', '')
        
        # Add custom methods from manifest
        for method in custom_methods:
            method_name = method.get('name', '')
            return_type = method.get('return_type', 'List')
            params = method.get('parameters', [])
            description = method.get('description', '')
            
            if not method_name:
                continue
            
            # Format return type - handle both simple and parameterized types
            if return_type == 'List':
                return_type = f"List<{entity_name}>"
            elif return_type == 'Optional':
                return_type = f"Optional<{entity_name}>"
            elif original_entity_name and original_entity_name != entity_name:
                # Replace original entity name with actual entity name in return type
                # e.g., "List<Datadef>" -> "List<WsCalcRecord>"
                return_type = return_type.replace(original_entity_name, entity_name)
            
            # Format parameters - also replace entity names in parameter types
            param_strs = []
            for param in params:
                param_type = param.get('type', 'String')
                param_name = param.get('name', 'param')
                # Replace original entity name with actual entity name in parameter type
                if original_entity_name and original_entity_name != entity_name:
                    param_type = param_type.replace(original_entity_name, entity_name)
                param_strs.append(f"{param_type} {param_name}")
            
            params_str = ", ".join(param_strs)
            
            # Also update description to use actual entity name
            if original_entity_name and original_entity_name != entity_name:
                description = description.replace(original_entity_name, entity_name)
            
            lines.append(f"    /**")
            lines.append(f"     * {description}")
            lines.append(f"     */")
            lines.append(f"    {return_type} {method_name}({params_str});")
            lines.append("")
        
        lines.append("}")
        
        body = "\n".join(lines)
        return self._ensure_repository_interface_syntax(body)
    
    def generate_sql_entities(self):
        """Generate JPA entities from SQL table references, enriched with DB2 DDL when available."""
        logger.info("  Generating entities from SQL tables...")
        
        jpa_cfg = self.config.get('generation', {}).get('jpa_enhancement', {})
        jpa_enabled = jpa_cfg.get('enabled', True)
        entity_count = 0
        
        for program_name, ir_data in self.ir_files.items():
            # Extract entities from SQL statements
            entities = self.sql_analyzer.extract_entities_from_ir(ir_data)
            
            # Enrich with DB2 DDL (authoritative types, nullability, missing columns)
            if self.db2_ddl:
                entities = self.sql_analyzer.enrich_entities_from_ddl(entities, self.db2_ddl)
            
            for entity_def in entities:
                # Generate entity class
                package = f"{self.config['project']['group_id']}.shared.model"
                entity_code = self.template.render('entity/sql_entity.java.j2', {
                    'package': package,
                    'class_name': entity_def['class_name'],
                    'table_name': entity_def['table_name'],
                    'columns': entity_def['columns']
                })
                
                self.writer.write_java_class(
                    package,
                    entity_def['class_name'],
                    entity_code,
                    module='shared-module'
                )
                
                entity_count += 1

            # JPA enhancement: use JpaSpringDataIntegrator for richer annotations
            if jpa_enabled and entities:
                self._apply_jpa_enhancement(program_name, ir_data)
        
        if self.db2_ddl:
            logger.info(f"  Generated {entity_count} entities from SQL tables (enriched with DB2 DDL)")
        else:
            logger.info(f"  Generated {entity_count} entities from SQL tables")
    
    def generate_dtos(self):
        """Generate DTOs from SQL DECLARE CURSOR statements"""
        logger.info("  Generating DTOs from SQL cursors...")
        
        dto_count = 0
        
        for program_name, ir_data in self.ir_files.items():
            # Extract DTOs from DECLARE CURSOR statements
            dtos = self.sql_analyzer.extract_dtos_from_ir(ir_data)
            
            for dto_def in dtos:
                # Generate DTO class
                package = f"{self.config['project']['group_id']}.shared.dto"
                dto_code = self.dto_gen.generate_dto(dto_def, package)
                
                self.writer.write_java_class(
                    package,
                    dto_def['class_name'],
                    dto_code,
                    module='shared-module'
                )
                
                # Generate RowMapper for this DTO
                mapper_package = f"{self.config['project']['group_id']}.shared.mapper"
                mapper_code = self.rowmapper_gen.generate_row_mapper(
                    dto_def,
                    package,
                    mapper_package
                )
                
                self.writer.write_java_class(
                    mapper_package,
                    dto_def['class_name'] + 'RowMapper',
                    mapper_code,
                    module='shared-module'
                )
                
                dto_count += 1
        
        logger.info(f"  Generated {dto_count} DTOs and RowMappers from SQL cursors")
    
    def generate_sql_repositories(self):
        """Generate Spring Data JPA repositories for SQL entities.

        Two-pass architecture:
          Pass 1 — scan ALL programs' IRs, accumulate entity definitions
                   and repository methods per entity (keyed by class_name).
          Pass 2 — render each repository ONCE with the merged method set.

        This prevents later programs from overwriting earlier programs'
        repository files with empty method lists.
        """
        logger.info("  Generating repositories for SQL entities...")

        # ── Pass 1: Accumulate entities + methods across all programs ──
        # Key: entity class_name → { 'entity_def': ..., 'methods': [...], 'pk_type': ... }
        accumulated: dict[str, dict] = {}

        for program_name, ir_data in self.ir_files.items():
            entities = self.sql_analyzer.extract_entities_from_ir(ir_data)

            if self.db2_ddl:
                entities = self.sql_analyzer.enrich_entities_from_ddl(
                    entities, self.db2_ddl,
                )

            cursor_methods = self.sql_analyzer.extract_cursor_methods(
                ir_data,
                dto_package=f"{self.config['project']['group_id']}.shared.dto",
            )
            cursor_methods_by_table: dict[str, list] = {}
            for method in cursor_methods:
                table = method.get('repository_table', '')
                cursor_methods_by_table.setdefault(table.upper(), []).append(method)

            entity_catalog = self._build_sql_entity_catalog(entities)

            for entity_def in entities:
                class_name = entity_def['class_name']

                custom_methods = self.sql_analyzer.extract_repository_methods(
                    ir_data,
                    class_name,
                    entity_catalog=entity_catalog,
                )
                table_name = entity_def.get('table_name', '').upper()
                custom_methods.extend(
                    cursor_methods_by_table.get(table_name, []),
                )

                if class_name not in accumulated:
                    # First time seeing this entity — store definition + methods
                    pk_type = 'Long'
                    catalog_entry = next(
                        (e for e in entity_catalog
                         if e.get('class_name') == class_name
                         or e.get('name') == class_name),
                        None,
                    )
                    if catalog_entry:
                        for f in catalog_entry.get('fields', []):
                            if f.get('is_primary_key'):
                                raw_type = (
                                    f.get('type')
                                    or f.get('java_type')
                                    or 'Long'
                                )
                                _pk_wrapper = {
                                    'int': 'Integer', 'long': 'Long',
                                    'short': 'Short', 'byte': 'Byte',
                                }
                                pk_type = _pk_wrapper.get(raw_type, raw_type)
                                break

                    accumulated[class_name] = {
                        'entity_def': entity_def,
                        'methods': list(custom_methods),
                        'pk_type': pk_type,
                    }
                else:
                    # Entity already seen from another program — merge methods
                    existing = accumulated[class_name]['methods']
                    existing_sigs = {
                        (
                            m.get('method_name') or m.get('name', ''),
                            tuple(
                                p.get('type', '')
                                for p in m.get('parameters', [])
                            ),
                        )
                        for m in existing
                    }
                    for m in custom_methods:
                        sig = (
                            m.get('method_name') or m.get('name', ''),
                            tuple(
                                p.get('type', '')
                                for p in m.get('parameters', [])
                            ),
                        )
                        if sig not in existing_sigs:
                            existing.append(m)
                            existing_sigs.add(sig)

        # ── Pass 2: Write each repository ONCE ──
        repo_count = 0
        package = f"{self.config['project']['group_id']}.shared.repository"
        entity_package = f"{self.config['project']['group_id']}.shared.model"

        for class_name, info in accumulated.items():
            entity_def = info['entity_def']
            custom_methods = info['methods']
            pk_type = info['pk_type']
            repo_name = class_name + 'Repository'

            repo_code = self.template.render('repository/sql_repository.java.j2', {
                'package': package,
                'entity_package': entity_package,
                'entity_class': class_name,
                'repository_class': repo_name,
                'custom_methods': custom_methods,
                'pk_type': pk_type,
            })
            repo_code = self._ensure_repository_interface_syntax(repo_code)

            try:
                self._validate_repository_interface_java(repo_code, repo_name)
            except ValueError as ve:
                logger.warning(
                    "  Repository %s failed validation — %s; "
                    "emitting minimal JpaRepository stub",
                    repo_name, ve,
                )
                repo_code = (
                    f"package {package};\n\n"
                    f"import {entity_package}.{class_name};\n"
                    f"import org.springframework.data.jpa.repository.JpaRepository;\n"
                    f"import org.springframework.stereotype.Repository;\n\n"
                    f"@Repository\n"
                    f"public interface {repo_name} "
                    f"extends JpaRepository<{class_name}, {pk_type}> {{\n}}\n"
                )

            self.writer.write_java_class(
                package,
                repo_name,
                repo_code,
                module='shared-module',
            )
            repo_count += 1

        logger.info(f"  Generated {repo_count} repositories for SQL entities")

    # ==================================================================
    # Phase 2 Integration: COBOL-Specific Generators
    # ==================================================================

    def _apply_method_naming_enforcement(self, java_code: str, ir_data: dict) -> str:
        """Apply method naming convention enforcement to generated Java code."""
        try:
            result = self.method_naming_enforcer.enforce_method_naming(java_code, class_name="Service")
            if isinstance(result, str):
                return result
            return java_code
        except Exception as e:
            logger.warning(f"  [Naming] Enforcement skipped: {e}")
            return java_code

    def _resolved_dto_package(self) -> str:
        """Shared DTO package for ProgramContext (aligned with ConfigGenerator._dto_package)."""
        try:
            from utils.config_loader import get_config

            return get_config().dto_package
        except Exception:
            pkgs = self.config.get("packages") or {}
            sp = pkgs.get("shared_package")
            if sp:
                return f"{sp}.dto"
            gid = self.config.get("project", {}).get("group_id", "com.company")
            return f"{gid}.cobolconversion.shared.dto"

    @staticmethod
    def _callee_program_context_types_from_autowired(service_code: str) -> set:
        """``*Service`` beans imply a legitimate ``*ProgramContext`` for inter-program calls."""
        found: set = set()
        for m in re.finditer(
            r"@Autowired\s+private\s+(\w+Service)\s+\w+\s*;",
            service_code,
        ):
            svc = m.group(1)
            if svc.endswith("Service") and len(svc) > len("Service"):
                stem = svc[: -len("Service")]
                found.add(f"{stem}ProgramContext")
        return found

    def _normalize_program_context_signatures(self, java: str, expected: str) -> str:
        """Force this program's ``execute`` / ``void …(ctx)`` signatures to ``expected``.

        LLMs often reuse a *called* program's ProgramContext for the *caller* service
        when CALL dependencies exist. Autowired ``FooService`` still needs
        ``FooProgramContext`` in bodies — handled by excluding callee types from global replace.
        """
        out = java
        # public …ProgramContext execute( …ProgramContext ctx) — DOTALL for split lines
        out = re.sub(
            r"\b(public\s+)([A-Z][A-Za-z0-9]*ProgramContext)(\s+execute\s*\(\s*)"
            r"([A-Z][A-Za-z0-9]*ProgramContext)(\s+ctx\s*\))",
            lambda m: (
                f"{m.group(1)}{expected}{m.group(3)}{expected}{m.group(5)}"
                if m.group(2) != expected or m.group(4) != expected
                else m.group(0)
            ),
            out,
            flags=re.DOTALL,
        )
        # public|private|protected void paragraph( …ProgramContext ctx)
        out = re.sub(
            r"\b((?:public|private|protected)\s+void\s+\w+)(\s*\(\s*)"
            r"([A-Z][A-Za-z0-9]*ProgramContext)(\s+ctx\s*\))",
            lambda m: (
                f"{m.group(1)}{m.group(2)}{expected}{m.group(4)}"
                if m.group(3) != expected
                else m.group(0)
            ),
            out,
            flags=re.DOTALL,
        )
        return out

    def _coerce_service_program_context_type(
        self,
        service_code: str,
        program_name: str,
    ) -> str:
        """Rename stray ``*ProgramContext`` types to this program's DTO (LLM / merge drift).

        One generated service corresponds to one COBOL program; the executable
        context type must be ``{Program}ProgramContext``. Types that match autowired
        ``*Service`` beans are preserved for nested calls; all other stray
        ``*ProgramContext`` identifiers are unified to ``expected``.
        """
        pascal = self.naming.to_pascal_case(program_name)
        expected = f"{pascal}ProgramContext"
        code = self._normalize_program_context_signatures(service_code, expected)
        callee_ctx = self._callee_program_context_types_from_autowired(code)
        tokens = set(re.findall(r"\b([A-Z][A-Za-z0-9]*ProgramContext)\b", code))
        extras = sorted(tokens - {expected} - callee_ctx)
        if not extras:
            # Still check for bare ProgramContext even when no foreign-prefixed types
            bare_re = re.compile(r'\bProgramContext\b')
            code, n_bare = bare_re.subn(expected, code)
            if n_bare > 0:
                logger.info(
                    "[ProgramContext] Coerced %d bare ProgramContext reference(s) "
                    "-> %s for program %s",
                    n_bare, expected, program_name,
                )
            return code

        lines_out: List[str] = []
        for line in code.splitlines():
            st = line.strip()
            if st.startswith("import "):
                drop = False
                for ex in extras:
                    if re.match(rf"^import\s+[\w.]+\.{re.escape(ex)}\s*;\s*$", st):
                        drop = True
                        break
                if drop:
                    continue
            lines_out.append(line)

        code = "\n".join(lines_out)
        for ex in extras:
            code = re.sub(rf"\b{re.escape(ex)}\b", expected, code)
        logger.info(
            "[ProgramContext] Coerced stray type(s) %s -> %s for program %s "
            "(preserving callee context types %s)",
            extras,
            expected,
            program_name,
            sorted(callee_ctx),
        )

        # Layer 2: Coerce bare "ProgramContext" (no prefix) → expected type.
        # The LLM sometimes emits bare ProgramContext when it can't determine
        # the program name. \b prevents matching inside OrdinvProgramContext.
        bare_re = re.compile(r'\bProgramContext\b')
        code, n_bare = bare_re.subn(expected, code)
        if n_bare > 0:
            logger.info(
                "[ProgramContext] Coerced %d bare ProgramContext reference(s) "
                "-> %s for program %s",
                n_bare,
                expected,
                program_name,
            )

        return code

    def _validate_context_type_alignment(
        self,
        service_code: str,
        program_name: str,
    ) -> List[str]:
        """Check that a service only references its own ProgramContext type.

        Returns a list of violation messages (empty = clean).  Foreign
        ``*ProgramContext`` types from sibling programs cause compilation
        failures in multi-wave builds because the sibling module may not
        be on the classpath.

        Called as Gate B.1.1 — a cheap deterministic check right after
        LLM generation, before B.1.5 Spec-Checker and B.2 Deep Agent.
        """
        pascal = self.naming.to_pascal_case(program_name)
        expected = f"{pascal}ProgramContext"

        # Find all *ProgramContext references in the code
        used_types = set(re.findall(r"\b([A-Z][A-Za-z0-9]*ProgramContext)\b", service_code))

        # Callee program contexts (from @Autowired *Service fields) are
        # acceptable in method bodies — the service may call another
        # program's service and pass its context.
        callee_ctx = self._callee_program_context_types_from_autowired(service_code)

        # Foreign = any *ProgramContext that is neither the expected type
        # nor a callee's context type
        foreign = sorted(used_types - {expected} - callee_ctx)
        if not foreign:
            return []

        return [
            f"Service for {program_name} references foreign context type(s): "
            f"{foreign}. Only {expected} is permitted in this service's "
            f"signatures and field declarations. If this service calls another "
            f"program, inject that program's *Service via @Autowired and let "
            f"it construct its own context internally."
        ]

    def _ensure_critical_imports(
        self,
        service_code: str,
        program_name: str,
        package: str,
    ) -> str:
        """Ensure ProgramContext and other critical imports survive LLM rewrites.

        Gate B.2's LLM correction loop can rewrite the entire file including
        imports.  The LLM often drops the ProgramContext import because it
        doesn't know the exact package path.  This method re-injects any
        missing critical imports after the first ``import`` line.
        """
        pascal = self.naming.to_pascal_case(program_name)
        context_class = f"{pascal}ProgramContext"
        dto_package = self._resolved_dto_package()

        critical_imports = [
            f"import {dto_package}.{context_class};",
        ]

        lines = service_code.split("\n")
        existing_imports = {l.strip() for l in lines if l.strip().startswith("import ")}

        missing = [imp for imp in critical_imports if imp not in existing_imports]
        if not missing:
            return service_code

        # Find the last import line and insert after it
        last_import_idx = -1
        for i, line in enumerate(lines):
            if line.strip().startswith("import "):
                last_import_idx = i

        if last_import_idx >= 0:
            for imp in missing:
                last_import_idx += 1
                lines.insert(last_import_idx, imp)
            logger.info(
                "[Import Fix] Added %d missing critical import(s) for %s: %s",
                len(missing), program_name, missing,
            )
        elif lines:
            # No imports at all — add after package line
            pkg_idx = next((i for i, l in enumerate(lines) if l.strip().startswith("package ")), 0)
            for imp in missing:
                lines.insert(pkg_idx + 1, "")
                lines.insert(pkg_idx + 2, imp)
            logger.info(
                "[Import Fix] Added %d critical import(s) after package for %s",
                len(missing), program_name,
            )

        return "\n".join(lines)

    @staticmethod
    def _normalize_service_public_class_name(java_code: str, expected_class_name: str) -> str:
        """Align the public class name (and all internal self-references) with
        the file stem expected by FileWriter.

        Fixes:
          - ``public class <Wrong>`` declaration
          - Constructor declarations ``public <Wrong>(...)``
          - Javadoc / comment references to the old class name
          - Logger declarations ``LoggerFactory.getLogger(<Wrong>.class)``
          - Any other whole-word occurrences of the old name
        """
        import re

        m = re.search(r"\bpublic\s+class\s+(\w+)\b", java_code)
        if not m or m.group(1) == expected_class_name:
            return java_code

        old = m.group(1)
        result = re.sub(r'\b' + re.escape(old) + r'\b', expected_class_name, java_code)
        return result

    @staticmethod
    def _ensure_valid_class_structure(java_code: str, class_name: str) -> str:
        """Ensure the assembled service file is structurally valid Java.

        Uses a lightweight lexer that tracks string literals, character
        literals, single-line comments (``//``), and block comments
        (``/* ... */``) so that braces inside those contexts are ignored.

        Fixes:
        1. Methods placed outside the class body (closing brace too early).
        2. Unbalanced braces (missing or excess ``}``).
        """

        # ── Mini-lexer: count braces outside strings/comments ──────────
        def _code_braces(line: str) -> tuple:
            """Return (open, close) brace counts ignoring strings/comments."""
            opens = 0
            closes = 0
            in_string = False
            in_char = False
            string_char = ""
            i = 0
            length = len(line)
            while i < length:
                ch = line[i]
                # Handle escape sequences inside strings/chars
                if (in_string or in_char) and ch == "\\":
                    i += 2  # skip escaped character
                    continue
                # String literal boundaries
                if ch == '"' and not in_char:
                    if in_string and string_char == '"':
                        in_string = False
                    elif not in_string:
                        in_string = True
                        string_char = '"'
                    i += 1
                    continue
                # Char literal boundaries
                if ch == "'" and not in_string:
                    if in_char:
                        in_char = False
                    else:
                        in_char = True
                    i += 1
                    continue
                # Single-line comment: rest of line is comment
                if not in_string and not in_char and ch == "/" and i + 1 < length and line[i + 1] == "/":
                    break  # ignore rest of line
                # Block comment start on same line (simplified: skip to end)
                if not in_string and not in_char and ch == "/" and i + 1 < length and line[i + 1] == "*":
                    end = line.find("*/", i + 2)
                    if end >= 0:
                        i = end + 2
                    else:
                        break  # unclosed block comment — ignore rest
                    continue
                # Count braces only in code context
                if not in_string and not in_char:
                    if ch == "{":
                        opens += 1
                    elif ch == "}":
                        closes += 1
                i += 1
            return opens, closes

        # ── Pass 1: track brace depth, detect class boundary, collect orphans ──
        lines = java_code.split("\n")
        result_lines: list = []
        brace_depth = 0
        class_opened = False
        class_closed_at = -1
        orphan_lines: list = []
        in_block_comment = False

        for line in lines:
            stripped = line.strip()

            # Track block comments that span multiple lines
            if in_block_comment:
                if "*/" in line:
                    in_block_comment = False
                if class_closed_at >= 0:
                    orphan_lines.append(line)
                else:
                    result_lines.append(line)
                continue
            if "/*" in stripped and "*/" not in stripped:
                # Block comment starts but doesn't close on this line
                in_block_comment = True

            opens, closes = _code_braces(line)

            # Detect class opening
            if not class_opened and f"class {class_name}" in line:
                class_opened = True
                brace_depth += opens - closes
                result_lines.append(line)
                continue

            if not class_opened:
                brace_depth += opens - closes
                result_lines.append(line)
                continue

            # Inside or after class
            prev_depth = brace_depth
            brace_depth += opens - closes

            # Detect class closing brace: depth drops to 0 from 1
            if class_closed_at < 0 and brace_depth <= 0 and prev_depth == 1 and stripped == "}":
                class_closed_at = len(result_lines)
                result_lines.append(line)
                brace_depth = 0
                continue

            if class_closed_at >= 0:
                # Past the class closing brace — collect orphan content
                if stripped:
                    orphan_lines.append(line)
            else:
                result_lines.append(line)

        # ── Pass 2: rescue orphan methods back into the class body ──
        if orphan_lines and class_closed_at >= 0:
            closing_brace = result_lines.pop(class_closed_at)
            result_lines.append("")
            for orphan_line in orphan_lines:
                stripped = orphan_line.strip()
                if stripped:
                    if stripped.startswith(("public ", "private ", "protected ", "/**", "* ", "@")):
                        result_lines.append("    " + stripped)
                    else:
                        result_lines.append("        " + stripped)
                else:
                    result_lines.append("")
            result_lines.append(closing_brace)
            logger.info(
                "[Structural Fix] Moved %d orphan line(s) back inside class %s",
                len(orphan_lines), class_name,
            )

        # ── Pass 3: balance braces (lexer-aware count on final output) ──
        final_code = "\n".join(result_lines)
        total_opens = 0
        total_closes = 0
        for ln in final_code.split("\n"):
            o, c = _code_braces(ln)
            total_opens += o
            total_closes += c

        if total_opens > total_closes:
            final_code = final_code.rstrip() + "\n" + "}" * (total_opens - total_closes) + "\n"
        elif total_closes > total_opens:
            # Remove excess closing braces from the end
            excess = total_closes - total_opens
            rlines = final_code.split("\n")
            while excess > 0 and rlines:
                last = rlines[-1].strip()
                if last == "}":
                    rlines.pop()
                    excess -= 1
                else:
                    break
            final_code = "\n".join(rlines) + "\n"

        return final_code

    @staticmethod
    def _ensure_repository_interface_syntax(java_code: str) -> str:
        """Spring Data repos must be interfaces; repair mistaken ``public class *Repository``."""
        import re

        if re.search(r"public\s+class\s+(\w+Repository)\b", java_code):
            return re.sub(
                r"public\s+class\s+(\w+Repository)\b",
                r"public interface \1",
                java_code,
                count=1,
            )
        return java_code

    @staticmethod
    def _validate_repository_interface_java(java_code: str, repo_name: str) -> None:
        """ISSUE-05: block empty or invalid repository files before they hit disk."""
        s = (java_code or "").strip()
        if len(s) < 60:
            raise ValueError(f"Repository {repo_name}: generated content too small or empty")
        if "public interface" not in s:
            raise ValueError(f"Repository {repo_name}: expected a public interface")
        if "JpaRepository" not in s and "CrudRepository" not in s:
            raise ValueError(
                f"Repository {repo_name}: must extend JpaRepository or CrudRepository"
            )

    def _apply_alter_handling(self, java_code: str, ir_data: dict, program_name: str) -> str:
        """Apply ALTER statement handling if ALTER patterns detected in IR."""
        try:
            # Check if IR contains ALTER statements in control flow
            has_alter = False
            for para in ir_data.get('control_flow', {}).get('paragraphs', []):
                for stmt in para.get('statements', []):
                    stmt_type = stmt.get('type', '').upper()
                    if stmt_type == 'ALTER' or 'ALTER' in stmt.get('text', '').upper():
                        has_alter = True
                        break
                if has_alter:
                    break

            if not has_alter:
                return java_code

            logger.warning(
                f"  [ALTER] Detected ALTER pattern in {program_name} — "
                "ALTER conversion is NOT YET IMPLEMENTED. "
                "Generated Java may have incorrect control flow."
            )
            return java_code
        except Exception as e:
            logger.warning(f"  [ALTER] Handling skipped for {program_name}: {e}")
            return java_code

    def _generate_cics_service_for_program(self, program_name: str, ir_data: dict,
                                            package: str, module: str):
        """Generate a dedicated CICS service class if the program has CICS commands."""
        try:
            cics_cfg = self.config.get('generation', {}).get('cics_generation', {})
            if not cics_cfg.get('enabled', True):
                return
            if not self.cics_resources:
                return

            # Check if this program has CICS commands in its IR
            cics_commands = ir_data.get('cics_commands', [])
            if not cics_commands:
                # Also check procedure_division for EXEC CICS patterns
                proc_div = ir_data.get('procedure_division', {})
                for para in proc_div.get('paragraphs', []):
                    for stmt in para.get('statements', []):
                        if 'EXEC CICS' in stmt.get('text', '').upper() or \
                           stmt.get('type', '').upper() == 'CICS':
                            cics_commands.append(stmt)
            if not cics_commands:
                return

            logger.info(f"  [CICS] Generating CICS service for {program_name} ({len(cics_commands)} commands)")

            # Build a CicsIR from the raw IR data for the generator
            from core.advanced_ir_models import CicsIR, CicsCommand as CicsCmd, CicsCommandType, CicsParameter
            commands = []
            for cmd_data in cics_commands:
                try:
                    cmd_text = cmd_data.get('text', '') if isinstance(cmd_data, dict) else str(cmd_data)
                    # Parse command type from text
                    cmd_type = CicsCommandType.READ  # default
                    upper_text = cmd_text.upper()
                    for ct in CicsCommandType:
                        if ct.value in upper_text:
                            cmd_type = ct
                            break
                    commands.append(CicsCmd(
                        command_type=cmd_type,
                        parameters=[CicsParameter(name='raw', value=cmd_text)],
                        source_line=cmd_data.get('line', 0) if isinstance(cmd_data, dict) else 0,
                        source_paragraph=cmd_data.get('paragraph', '') if isinstance(cmd_data, dict) else ''
                    ))
                except Exception:
                    continue

            if not commands:
                return

            cics_ir = CicsIR(commands=commands)
            pascal_name = self.naming.to_pascal_case(program_name)
            cics_class_name = f"{pascal_name}CicsService"
            cics_service_code = self.cics_generator.generate_cics_service_class(cics_ir, cics_class_name)
            self.writer.write_java_class(
                package, cics_class_name, cics_service_code, module=module
            )
            logger.info(f"  [CICS] Generated {cics_class_name}")
        except Exception as e:
            logger.warning(f"  [CICS] Service generation skipped for {program_name}: {e}")

    def _generate_cics_exceptions(self, exception_package: str):
        """Generate CICS-specific exception classes using CicsCodeGenerator."""
        try:
            cics_cfg = self.config.get('generation', {}).get('cics_generation', {})
            if not cics_cfg.get('enabled', True):
                logger.info("  [CICS] Exception generation disabled by config")
                return

            # Use the CicsCodeGenerator for richer exception hierarchy + response codes
            exception_files = self.cics_generator.generate_cics_exception_classes()
            for file_name, code in exception_files.items():
                class_name = file_name.replace('.java', '')
                self.writer.write_java_class(
                    exception_package, class_name, code, module='shared-module'
                )
                self._register_gate_a_utility_class(class_name)
            logger.info(f"  Generated {len(exception_files)} CICS exception/utility classes via CicsCodeGenerator")

            # Generate CICS message service if configured
            if cics_cfg.get('generate_message_service', True):
                pkgs = self.config.get("packages") or {}
                sp = (pkgs.get("shared_package") or "").strip()
                service_package = (
                    f"{sp}.service"
                    if sp
                    else f"{self.config['project']['group_id']}.shared.service"
                )
                message_service_code = self.cics_generator.generate_cics_message_service(
                    service_package,
                )
                if message_service_code:
                    self.writer.write_java_class(
                        service_package, 'CicsMessageService', message_service_code,
                        module='shared-module'
                    )
                    self._register_gate_a_utility_class("CicsMessageService")
                    logger.info("  Generated CicsMessageService")
        except Exception as e:
            logger.warning(f"  [CICS] Exception generation failed: {e}")

    def _detect_used_cobol_features(self) -> set:
        """Scan all IR files to detect which COBOL feature families are used.

        Returns a set of feature tags: ``{'file_io', 'arithmetic', 'sql', 'cics'}``.
        The root ``CobolRuntimeException`` is always included.
        """
        features: set = set()

        # CICS resources from analysis artifact
        if self.cics_resources and (
            self.cics_resources.get("programs")
            or self.cics_resources.get("transactions")
            or self.cics_resources.get("commands")
        ):
            features.add("cics")

        # DB2 / SQL from DDL or IR statements
        if self.db2_ddl:
            features.add("sql")

        # Scan IR paragraphs for statement types
        for ir_data in (self.ir_files or {}).values():
            for para in ir_data.get("paragraphs", []):
                for stmt in para.get("statements", []):
                    stmt_type = (stmt.get("type") or "").upper()
                    if stmt_type in ("EXEC_SQL", "SQL"):
                        features.add("sql")
                    elif stmt_type in ("READ", "WRITE", "REWRITE", "DELETE", "OPEN", "CLOSE"):
                        features.add("file_io")
                    elif stmt_type in ("ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE"):
                        features.add("arithmetic")
                    elif "CICS" in stmt_type or stmt_type == "EXEC_CICS":
                        features.add("cics")

            # Also check file section / FD records
            for fd in ir_data.get("file_descriptions", []):
                features.add("file_io")

        return features

    # Maps feature tags to the taxonomy class name prefixes they require.
    _FEATURE_TO_TAXONOMY_PREFIXES = {
        "file_io":     ("CobolFileException", "CobolAtEnd", "CobolInvalidKey", "CobolFileStatus"),
        "arithmetic":  ("CobolArithmeticException", "CobolSizeOverflow", "CobolDivisionByZero"),
        "sql":         ("CobolSqlException", "CobolSqlNot", "CobolDuplicate", "CobolDeadlock",
                        "CobolSqlIntegrity", "CobolSqlConnection", "CobolSqlGeneric"),
        "cics":        ("CobolCicsException", "CobolCicsNot", "CobolCicsInvalid",
                        "CobolCicsQueue", "CobolCicsLength", "CobolCicsGeneric"),
    }

    def _filter_taxonomy_specs(self, features: set) -> dict:
        """Return only the taxonomy specs relevant to detected features.

        Always includes ``CobolRuntimeException`` (the root).  For each
        detected feature, includes the abstract intermediate and its leaf
        classes.
        """
        # Root is always needed
        needed = {"CobolRuntimeException"}

        for feature, prefixes in self._FEATURE_TO_TAXONOMY_PREFIXES.items():
            if feature in features:
                for spec_name in TAXONOMY_SPECS:
                    if any(spec_name.startswith(p) for p in prefixes):
                        needed.add(spec_name)

        return {k: v for k, v in TAXONOMY_SPECS.items() if k in needed}

    def _generate_taxonomy_exceptions(self) -> None:
        """Generate the exception taxonomy hierarchy — context-aware.

        Only emits exception subtrees for COBOL features actually used
        (file I/O, arithmetic, SQL, CICS).  The root
        ``CobolRuntimeException`` is always generated.

        Gated on ``exception_hierarchy_enabled`` feature flag.  Files are
        written once per project into ``com.migration.runtime.exception``
        with content-based idempotency — stale files are overwritten when
        the rendered source differs from what is on disk.
        """
        eh_cfg = self.config.get("generation", {}).get("exception_handling", {})
        if not eh_cfg.get("exception_hierarchy_enabled", False):
            return

        features = self._detect_used_cobol_features()
        filtered_specs = self._filter_taxonomy_specs(features)

        if features:
            logger.info(f"  [Taxonomy] Detected COBOL features: {sorted(features)}")
        else:
            logger.info("  [Taxonomy] No SQL/CICS/file/arithmetic features detected — generating root only")

        for spec in filtered_specs.values():
            self._register_gate_a_utility_class(spec.class_name)

        package_path = TAXONOMY_PACKAGE.replace(".", "/")
        written = 0

        for spec in filtered_specs.values():
            rel_path = (
                f"shared-module/src/main/java/{package_path}/"
                f"{spec.class_name}.java"
            )
            full_path = self.writer.output_dir / rel_path
            source = self._render_taxonomy_class(spec)

            # Content-based idempotency: skip only when on-disk matches
            if full_path.exists():
                try:
                    if full_path.read_text(encoding="utf-8").strip() == source.strip():
                        continue
                except OSError:
                    pass  # re-generate on read failure

            self.writer.write_java_class(
                TAXONOMY_PACKAGE, spec.class_name, source,
                module="shared-module",
            )
            written += 1

        skipped = len(TAXONOMY_SPECS) - len(filtered_specs)
        if written:
            logger.info(
                f"  Generated {written} taxonomy exception classes "
                f"in {TAXONOMY_PACKAGE} ({skipped} skipped — not needed)"
            )

    @staticmethod
    def _render_taxonomy_class(spec: JavaExceptionSpec) -> str:
        """Render a single taxonomy exception class to Java source."""
        # Determine which extra fields are child-only (not in parent)
        parent_spec = TAXONOMY_SPECS.get(spec.parent_class)
        parent_field_names = {f[1] for f in parent_spec.extra_fields} if parent_spec else set()
        child_only_fields = [
            (jt, fn, gn) for jt, fn, gn in spec.extra_fields
            if fn not in parent_field_names
        ]

        lines: list[str] = []
        lines.append(f"package {spec.package};")
        lines.append("")
        abstract = "abstract " if spec.is_abstract else ""
        lines.append(
            f"public {abstract}class {spec.class_name} "
            f"extends {spec.parent_class} {{"
        )
        lines.append("")

        # Only declare fields that are NEW to this child
        for java_type, field_name, _ in child_only_fields:
            lines.append(f"    private final {java_type} {field_name};")
        if child_only_fields:
            lines.append("")

        # Constructors
        for ctor_params in spec.constructors:
            _append_constructor(lines, spec, ctor_params)

        # Only emit getters for child-only fields
        for java_type, field_name, getter_name in child_only_fields:
            lines.append(f"    public {java_type} {getter_name}() {{")
            lines.append(f"        return this.{field_name};")
            lines.append("    }")
            lines.append("")

        lines.append("}")
        lines.append("")
        return "\n".join(lines)

    def _build_cics_exception_class(self, package: str, class_name: str,
                                     parent: str, doc: str) -> str:
        """Build a CICS exception class source."""
        return f"""package {package};

/**
 * {doc}
 */
public class {class_name} extends {parent} {{

    private String responseCode;

    public {class_name}(String message) {{
        super(message);
    }}

    public {class_name}(String message, String responseCode) {{
        super(message);
        this.responseCode = responseCode;
    }}

    public {class_name}(String message, Throwable cause) {{
        super(message, cause);
    }}

    public String getResponseCode() {{
        return responseCode;
    }}
}}
"""

    def _apply_semantic_healing(self, java_files: dict, ir_files: dict) -> dict:
        """Apply LLM-based semantic healing for COMPUTE/ROUNDED mismatches.

        NOTE: Semantic healing is not yet implemented — this method identifies
        files with complex patterns for logging/telemetry but does not modify
        code.  Wire SemanticLogicHealer.heal() here when the implementation
        is ready.
        """
        try:
            healed_count = 0
            for file_path, code in java_files.items():
                if not self.semantic_healer.should_trigger_semantic_healing(
                    error_message="", code_snippet=code
                ):
                    continue
                complexity = self.semantic_healer.assess_semantic_complexity(
                    error_message="type mismatch",
                    code_snippet=code,
                    ir_context={}
                )
                if complexity and complexity != SemanticComplexity.SIMPLE:
                    healed_count += 1
            if healed_count:
                logger.warning(
                    f"  [Semantic] Identified {healed_count} file(s) with complex "
                    "semantic patterns — healing NOT YET IMPLEMENTED, files unchanged"
                )
            return java_files
        except Exception as e:
            logger.warning(f"  [Semantic] Healing skipped: {e}")
            return java_files


    def _generate_redefines_classes(self, file_section_entities: list):
        """Generate Java wrapper classes for COBOL REDEFINES constructs.

        Consumes ``redefines_interpretations`` from IR fields when available.
        For each field/record with a ``redefines_target``:
        - If ``redefines_interpretations`` is non-empty, generate a typed
          wrapper class with one getter/setter pair per interpretation entry
          using ``byte[]`` as the internal primary memory representation.
        - If ``redefines_interpretations`` is empty but ``redefines_target``
          is set, generate a ``getRawBytes()`` fallback accessor with a
          WARNING log.
        Falls back to the legacy ``RedefinesCodeGenerator`` path when no
        IR-level interpretations are found.
        """
        try:
            redefines_cfg = self.config.get('generation', {}).get('redefines_handling', {})
            if not redefines_cfg.get('enabled', True):
                logger.info("  [REDEFINES] Generation disabled by config")
                return

            entity_package = f"{self.config['project']['group_id']}.shared.model"

            # ------------------------------------------------------------------
            # NEW path: consume redefines_interpretations from enriched IR
            # ------------------------------------------------------------------
            ir_wrapper_count = 0
            legacy_records = []  # records without interpretations -> legacy path

            for program_name, ir_data in self.ir_files.items():
                for section_key in ['working_storage', 'file_section']:
                    records = ir_data.get('data_division', {}).get(section_key, [])
                    for record in records:
                        if not isinstance(record, dict):
                            continue
                        # Collect REDEFINES fields from this record and children
                        count, legacy = self._collect_redefines_fields(
                            record, program_name, entity_package,
                        )
                        ir_wrapper_count += count
                        legacy_records.extend(legacy)

            if ir_wrapper_count:
                logger.info(
                    f"  [REDEFINES] Generated {ir_wrapper_count} IR-based wrapper class(es)"
                )

            # ------------------------------------------------------------------
            # LEGACY path: fall back to RedefinesCodeGenerator for records that
            # lack redefines_interpretations entirely.
            # ------------------------------------------------------------------
            if legacy_records:
                self._generate_redefines_classes_legacy(legacy_records, entity_package)

        except Exception as e:
            logger.warning(f"  [REDEFINES] Generation skipped: {e}")

    # ------------------------------------------------------------------
    # REDEFINES helper: collect fields with redefines from a node tree
    # ------------------------------------------------------------------

    def _collect_redefines_fields(
        self,
        node: dict,
        program_name: str,
        entity_package: str,
    ) -> tuple:
        """Walk a record/field node and its children, generating wrappers for
        any node that has ``redefines_target`` set.

        Returns ``(ir_wrapper_count, legacy_records)`` tuple.
        """
        ir_wrapper_count = 0
        legacy_records = []

        redefines_target = node.get('redefines_target') or node.get('redefines')
        if redefines_target:
            interpretations = node.get('redefines_interpretations', [])

            if interpretations:
                wrapper_code = self._generate_redefines_wrapper_class(
                    node, redefines_target, interpretations, entity_package,
                )
                if wrapper_code:
                    class_name = self._to_interpretation_pascal_case(
                        node.get('name', 'Unknown')
                    ) + "Redefines"
                    self.writer.write_java_class(
                        entity_package, class_name, wrapper_code,
                        module='shared-module',
                    )
                    ir_wrapper_count += 1
            elif redefines_target:  # always true here — kept for clarity
                fallback_code = self._generate_redefines_fallback_class(
                    node, redefines_target, entity_package,
                )
                if fallback_code:
                    class_name = self._to_interpretation_pascal_case(
                        node.get('name', 'Unknown')
                    ) + "Redefines"
                    self.writer.write_java_class(
                        entity_package, class_name, fallback_code,
                        module='shared-module',
                    )
                    ir_wrapper_count += 1
                else:
                    legacy_records.append((program_name, node))

        # Recurse into children
        for child in node.get('children', node.get('fields', [])):
            if isinstance(child, dict):
                child_count, child_legacy = self._collect_redefines_fields(
                    child, program_name, entity_package,
                )
                ir_wrapper_count += child_count
                legacy_records.extend(child_legacy)

        return ir_wrapper_count, legacy_records

    # ------------------------------------------------------------------
    # REDEFINES helper: PascalCase from interpretation_name
    # ------------------------------------------------------------------

    @staticmethod
    def _to_interpretation_pascal_case(name: str) -> str:
        """Convert an interpretation_name (or field name) to PascalCase.

        Splits on any non-alpha character, capitalises each part, and joins.
        Examples:
            "as_date"       -> "AsDate"
            "as-numeric"    -> "AsNumeric"
            "RAW_BYTES"     -> "RawBytes"
            "AsDate"        -> "AsDate"
        """
        parts = re.split(r'[^a-zA-Z]+', name)
        return ''.join(p.capitalize() for p in parts if p)

    # ------------------------------------------------------------------
    # REDEFINES helper: generate wrapper class with getter/setter pairs
    # ------------------------------------------------------------------

    def _generate_redefines_wrapper_class(
        self,
        record: dict,
        redefines_target: str,
        interpretations: list,
        package: str,
    ) -> str:
        """Generate a Java wrapper class for a REDEFINES block.

        Uses ``byte[]`` as the internal primary memory representation
        (per design Component 7 — avoids Java String immutability issues
        and directly mimics COBOL's contiguous memory model).
        One typed getter and one typed setter per interpretation entry.
        Setter methods write back to the primary field (``redefines_target``)
        to maintain overlay consistency matching COBOL memory overlay semantics.
        """
        class_name = self._to_interpretation_pascal_case(
            record.get('name', 'Unknown')
        ) + "Redefines"

        lines: list = []
        lines.append(f"package {package};")
        lines.append("")
        lines.append("import java.nio.ByteBuffer;")
        lines.append("import java.nio.charset.StandardCharsets;")
        lines.append("")
        lines.append("/**")
        lines.append(f" * REDEFINES wrapper for {record.get('name', 'UNKNOWN')}")
        lines.append(f" * redefines target: {redefines_target}")
        lines.append(f" * Auto-generated — do not edit.")
        lines.append(" */")
        lines.append(f"public class {class_name} {{")
        lines.append("")

        # Primary memory representation — byte[] backing the REDEFINES block
        camel_target = self._to_camel(redefines_target)
        lines.append("    /** Primary memory (byte[]) backing the REDEFINES block. */")
        lines.append(f"    private byte[] {camel_target};")
        lines.append("")

        # Constructor
        lines.append(f"    public {class_name}(byte[] rawBytes) {{")
        lines.append(f"        this.{camel_target} = rawBytes;")
        lines.append("    }")
        lines.append("")

        # Getter/setter per interpretation
        for interp in interpretations:
            interp_name = interp.get('interpretation_name', '')
            java_type = interp.get('java_type', 'byte[]')
            field_layout = interp.get('field_layout', '')

            pascal_name = self._to_interpretation_pascal_case(interp_name)

            # Getter — decodes from byte[]
            lines.append(f"    public {java_type} get{pascal_name}() {{")
            lines.append(f"        // Decode from byte[] — layout: {field_layout}")
            lines.append(f"        return decode{pascal_name}(this.{camel_target});")
            lines.append("    }")
            lines.append("")

            # Setter — encodes back into byte[] at correct offset/length
            lines.append(f"    public void set{pascal_name}({java_type} value) {{")
            lines.append(f"        // Encode back into byte[] — layout: {field_layout}")
            lines.append(f"        encode{pascal_name}(this.{camel_target}, value);")
            lines.append("    }")
            lines.append("")

        # Raw accessor
        lines.append("    public byte[] getRawBytes() {")
        lines.append(f"        return this.{camel_target};")
        lines.append("    }")
        lines.append("")

        # Private decode/encode stubs per interpretation
        for interp in interpretations:
            interp_name = interp.get('interpretation_name', '')
            java_type = interp.get('java_type', 'byte[]')
            pascal_name = self._to_interpretation_pascal_case(interp_name)

            lines.append(f"    private {java_type} decode{pascal_name}(byte[] data) {{")
            lines.append(f"        // TODO: implement decode logic for {interp_name}")
            lines.append(f'        throw new UnsupportedOperationException("decode{pascal_name} not yet implemented");')
            lines.append("    }")
            lines.append("")
            lines.append(f"    private void encode{pascal_name}(byte[] data, {java_type} value) {{")
            lines.append(f"        // TODO: implement encode logic for {interp_name}")
            lines.append(f'        throw new UnsupportedOperationException("encode{pascal_name} not yet implemented");')
            lines.append("    }")
            lines.append("")

        lines.append("}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # REDEFINES helper: fallback when interpretations are empty
    # ------------------------------------------------------------------

    def _generate_redefines_fallback_class(
        self,
        record: dict,
        redefines_target: str,
        package: str,
    ) -> str:
        """Generate a fallback wrapper with ``getRawBytes()`` when
        ``redefines_interpretations`` is empty but ``redefines_target`` is set.
        Logs a WARNING about missing interpretations.
        """
        field_name = record.get('name', 'UNKNOWN')
        logger.warning(
            f"Field '{field_name}': redefines_target='{redefines_target}' "
            "but redefines_interpretations is empty — generating getRawBytes() fallback"
        )

        class_name = self._to_interpretation_pascal_case(field_name) + "Redefines"
        camel_target = self._to_camel(redefines_target)

        lines: list = []
        lines.append(f"package {package};")
        lines.append("")
        lines.append("/**")
        lines.append(f" * REDEFINES fallback wrapper for {field_name}")
        lines.append(f" * redefines target: {redefines_target}")
        lines.append(f" * WARNING: No redefines_interpretations available.")
        lines.append(" * Auto-generated — do not edit.")
        lines.append(" */")
        lines.append(f"public class {class_name} {{")
        lines.append("")
        lines.append(f"    private byte[] {camel_target};")
        lines.append("")
        lines.append(f"    public {class_name}(byte[] rawBytes) {{")
        lines.append(f"        this.{camel_target} = rawBytes;")
        lines.append("    }")
        lines.append("")
        lines.append("    public byte[] getRawBytes() {")
        lines.append(f"        return this.{camel_target};")
        lines.append("    }")
        lines.append("")
        lines.append("}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # REDEFINES helper: simple camelCase for field names
    # ------------------------------------------------------------------

    @staticmethod
    def _to_camel(name: str) -> str:
        """Quick camelCase from a COBOL-style name (e.g. WS-DATE -> wsDate)."""
        parts = re.split(r'[^a-zA-Z0-9]+', name)
        parts = [p for p in parts if p]
        if not parts:
            return "field"
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])

    # ------------------------------------------------------------------
    # REDEFINES legacy path (pre-IR-enrichment records)
    # ------------------------------------------------------------------

    def _generate_redefines_classes_legacy(self, legacy_records: list, entity_package: str):
        """Legacy REDEFINES generation via RedefinesCodeGenerator for records
        that lack ``redefines_interpretations``."""
        try:
            from core.advanced_ir_models import (
                RedefinesIR, RedefinesGroup, RedefinedField, UnionType,
                AccessPattern, UnionAccessType, MemoryLayout
            )
            from core.redefines_code_generator import ValidationStrategy

            redefines_cfg = self.config.get('generation', {}).get('redefines_handling', {})
            strategy_name = redefines_cfg.get('validation_strategy', 'runtime_check').upper()
            try:
                validation_strategy = ValidationStrategy[strategy_name]
            except KeyError:
                validation_strategy = ValidationStrategy.RUNTIME_CHECK

            all_redefines_groups = []

            for program_name, record in legacy_records:
                self._current_evr_program = program_name
                redefines_target = record.get('redefines')
                if not redefines_target:
                    continue

                logger.info(
                    f"  [REDEFINES] Legacy path for {program_name}: "
                    f"{record.get('name')} REDEFINES {redefines_target}"
                )

                try:
                    fields = []
                    for child in record.get('children', record.get('fields', [])):
                        if isinstance(child, dict):
                            fields.append(RedefinedField(
                                name=child.get('name', 'UNKNOWN'),
                                cobol_type=child.get('pic', child.get('type', 'X(10)')),
                                java_type=self._map_field_to_java_type(child),
                                offset=child.get('offset', 0),
                                length=child.get('length', 0),
                                pic_clause=child.get('pic', '')
                            ))

                    group = RedefinesGroup(
                        base_field=redefines_target,
                        redefining_field=record.get('name', 'UNKNOWN'),
                        fields=fields,
                        memory_layout=MemoryLayout(
                            total_bytes=record.get('length', 0),
                            field_offsets={f.name: f.offset for f in fields}
                        ),
                        union_type=UnionType(
                            type_name=self.naming.to_pascal_case(record.get('name', 'Unknown')),
                            variants=[f.name for f in fields],
                            discriminator=None
                        ),
                        access_patterns=[]
                    )
                    all_redefines_groups.append(group)
                except Exception as e:
                    logger.warning(f"  [REDEFINES] Could not build group for {record.get('name')}: {e}")

            if not all_redefines_groups:
                logger.debug("  [REDEFINES] No legacy REDEFINES constructs to generate")
                return

            redefines_ir = RedefinesIR(union_groups=all_redefines_groups)
            generated_files = self.redefines_generator.generate_code_for_redefines_ir(
                redefines_ir, validation_strategy
            )

            for file_name, code in generated_files.items():
                class_name = file_name.replace('.java', '')
                self.writer.write_java_class(
                    entity_package, class_name, code, module='shared-module'
                )

            logger.info(f"  [REDEFINES] Generated {len(generated_files)} legacy union-type class(es)")
        except Exception as e:
            logger.warning(f"  [REDEFINES] Legacy generation skipped: {e}")


    # ------------------------------------------------------------------
    # OCCURS array generation (Component 8, Req 11)
    # ------------------------------------------------------------------

    def _generate_occurs_field_declaration(self, field: dict) -> str:
        """Generate a Java field declaration for an OCCURS array field.

        Three cases (Req 11.1–11.5):
          1. Variable OCCURS (occurs_depending_on set):
             -> ``List<T>`` with bounds-checking logic against ``occurs_max``
          2. Fixed OCCURS (occurs_max set, occurs_depending_on is None):
             -> ``T[]`` array of size ``occurs_max``
          3. Variable OCCURS with absent controlling field:
             -> ``List<T>`` with ``static final int MAX`` constant + WARNING

        Returns the Java declaration string, or empty string if the field
        has no OCCURS metadata.
        """
        occurs_max = field.get('occurs_max')
        occurs_depending_on = field.get('occurs_depending_on')
        field_name = field.get('name', 'UNKNOWN')

        if occurs_max is None:
            return ""

        # Resolve the element type
        java_type = field.get('java_type', '')
        if not java_type:
            java_type = self._map_field_to_java_type(field)
        if not java_type:
            java_type = "String"

        camel_name = self._to_camel(field_name)

        if occurs_depending_on is not None:
            # Variable OCCURS -> List<T> with bounds checking
            boxed = self._box_primitive(java_type)
            lines = []
            lines.append(
                f"    private List<{boxed}> {camel_name} = "
                f"new ArrayList<>({occurs_max});"
            )
            lines.append("")
            lines.append(
                f"    /** Bounds check: {field_name} OCCURS "
                f"DEPENDING ON {occurs_depending_on}, max={occurs_max} */"
            )
            lines.append(
                f"    private void validate{self._to_interpretation_pascal_case(field_name)}"
                f"Size() {{"
            )
            lines.append(
                f"        if ({camel_name}.size() > {occurs_max}) {{"
            )
            lines.append(
                f'            throw new IllegalStateException('
                f'"{field_name} exceeds max occurs {occurs_max}: " + {camel_name}.size());'
            )
            lines.append("        }")
            lines.append("    }")
            return "\n".join(lines)
        else:
            # Fixed OCCURS -> T[] array of size occurs_max
            return (
                f"    private {java_type}[] {camel_name} = "
                f"new {java_type}[{occurs_max}];"
            )

    @staticmethod
    def _box_primitive(java_type: str) -> str:
        """Convert a Java primitive type to its boxed equivalent for generics."""
        _BOXED = {
            "int": "Integer",
            "long": "Long",
            "double": "Double",
            "float": "Float",
            "boolean": "Boolean",
            "byte": "Byte",
            "short": "Short",
            "char": "Character",
        }
        return _BOXED.get(java_type, java_type)

    # ------------------------------------------------------------------
    # Resolution Metrics (Component 9, Req 13)
    # ------------------------------------------------------------------

    def _generate_resolution_metrics(
        self, program_name: str, ir_data: dict, output_dir: str
    ) -> dict:
        """Aggregate resolution_source values across all fields in a program
        and write counts to metrics/resolution_metrics.json.

        Required keys (Req 13.1, 13.2):
          pic_clause, usage_clause, naming_heuristic, manual, empty,
          comp2_field_count, evr_rederivation_count

        When evr_rederivation_count > 10, logs a WARNING recommending
        re-analysis (Req 13.3).

        Returns the metrics dict.
        """
        metrics = {
            "pic_clause": 0,
            "usage_clause": 0,
            "naming_heuristic": 0,
            "manual": 0,
            "empty": 0,
            "comp2_field_count": 0,
            "evr_rederivation_count": (
                self._evr_rederivation_counts.get(program_name, 0)
                + self._evr_rederivation_counts.get("__shared__", 0)
            ),
        }

        def _count_fields(node):
            if not isinstance(node, dict):
                return
            children = node.get('children', node.get('fields', []))

            # Only count leaf nodes (elementary fields, not group records)
            if not children:
                source = node.get('resolution_source', '')
                usage = (node.get('usage') or '').upper()

                if source in ('pic_clause', 'usage_clause', 'naming_heuristic', 'manual'):
                    metrics[source] += 1
                else:
                    # Empty resolution_source or empty java_type -> "empty"
                    metrics["empty"] += 1

                if 'COMP-2' in usage or 'COMPUTATIONAL-2' in usage:
                    metrics["comp2_field_count"] += 1

            # Recurse into children
            for child in children:
                _count_fields(child)

        for section_key in ['working_storage', 'file_section']:
            records = ir_data.get('data_division', {}).get(section_key, [])
            for record in records:
                _count_fields(record)

        # Write metrics file
        try:
            metrics_dir = Path(output_dir) / program_name / "metrics"
            safe_mkdir(metrics_dir)
            metrics_path = metrics_dir / "resolution_metrics.json"
            with safe_open(metrics_path, 'w') as f:
                json.dump(metrics, f, indent=2)
            logger.info(
                f"  [Metrics] Wrote resolution_metrics.json for {program_name}"
            )
        except Exception as e:
            logger.warning(
                f"  [Metrics] Failed to write resolution_metrics.json "
                f"for {program_name}: {e}"
            )

        # Warn if too many rederivations
        if metrics["evr_rederivation_count"] > 10:
            logger.warning(
                f"Program {program_name}: {metrics['evr_rederivation_count']} "
                "EVR_REDERIVATION events — consider re-running the analysis "
                "engine for higher confidence type resolution."
            )

        return metrics

    def _apply_jpa_enhancement(self, program_name: str, ir_data: dict):
        """Apply JPA Spring Data integration for enhanced entity/repository generation."""
        try:
            from core.advanced_ir_models import SqlIR, SqlStatement, SqlStatementType, HostVariable, HostVariableUsage
            from ir_schema.models import IRField, IRFieldType

            # Build SqlIR from the program's IR data
            sql_stmts_raw = ir_data.get('sql_statements', [])
            if not sql_stmts_raw:
                return

            statements = []
            all_host_vars = []
            for raw_stmt in sql_stmts_raw:
                if not isinstance(raw_stmt, dict):
                    continue
                sql_text = raw_stmt.get('sql', raw_stmt.get('text', ''))
                stmt_type_str = raw_stmt.get('type', 'SELECT').upper()
                try:
                    stmt_type = SqlStatementType[stmt_type_str]
                except KeyError:
                    stmt_type = SqlStatementType.SELECT

                host_vars = []
                for hv in raw_stmt.get('host_variables', []):
                    if isinstance(hv, dict):
                        host_var = HostVariable(
                            cobol_name=hv.get('name', 'UNKNOWN'),
                            java_name=hv.get('java_name', hv.get('name', 'unknown').lower().replace('-', '_')),
                            cobol_type=hv.get('type', 'PIC X'),
                            java_type=hv.get('java_type', 'String'),
                            usage=HostVariableUsage.INPUT,
                            length=hv.get('length', 0)
                        )
                        host_vars.append(host_var)
                        all_host_vars.append(host_var)

                statements.append(SqlStatement(
                    statement_type=stmt_type,
                    sql_text=sql_text,
                    host_variables=host_vars,
                    source_paragraph=raw_stmt.get('paragraph', ''),
                    source_line=raw_stmt.get('line', 0)
                ))

            if not statements:
                return

            sql_ir = SqlIR(statements=statements, all_host_variables=all_host_vars)

            # Build COBOL fields from IR data division
            cobol_fields = []
            for section_key in ['working_storage', 'file_section']:
                for record in ir_data.get('data_division', {}).get(section_key, []):
                    if isinstance(record, dict):
                        cobol_fields.append(IRField(
                            name=record.get('name', 'UNKNOWN'),
                            type=IRFieldType.ALPHANUMERIC,
                            length=record.get('length', 0),
                            pic=record.get('pic'),
                            level=record.get('level', 1),
                            is_group=record.get('is_group', False)
                        ))

            # Run JPA integration
            result = self.jpa_integrator.integrate_sql_ir(sql_ir, cobol_fields)
            metadata = result.get('integration_metadata', {})
            if metadata.get('total_entities', 0) > 0:
                logger.info(
                    f"  [JPA] Enhanced {program_name}: "
                    f"{metadata['total_entities']} entities, "
                    f"{metadata.get('total_repositories', 0)} repositories, "
                    f"{metadata.get('tables_identified', [])} tables"
                )
        except Exception as e:
            logger.warning(f"  [JPA] Enhancement skipped for {program_name}: {e}")
