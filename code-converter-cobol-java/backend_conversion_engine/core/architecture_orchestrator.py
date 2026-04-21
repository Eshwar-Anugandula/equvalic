"""
Architecture Orchestrator - Unified Integration Point

This module orchestrates all the new architectural components:
- GroundTruthRegistry: Valid methods, entities, repositories
- TypeContract: Immutable type mappings
- TwoPhaseGenerator: Generate -> Verify -> Fix
- SemanticEquivalenceValidator: IR coverage check
- ConfidenceScorer: Paragraph complexity scoring

It provides a unified interface for the ConversionEngine and ServiceGenerator.

Architecture Implementation from IMPROVEMENT_RECOMMENDATIONS.md
"""

import logging
from dataclasses import dataclass
from typing import Dict, List, Any, Optional
from pathlib import Path

from utils.path_utils import safe_mkdir, safe_write_text

from core.ground_truth_registry import (
    GroundTruthRegistry, 
    build_registry, 
    get_registry,
    clear_registry_cache
)
from core.type_contract import (
    TypeContract, 
    build_type_contract, 
    get_type_contract,
    clear_contract_cache
)
from core.two_phase_generator import TwoPhaseGenerator, GenerationResult
from core.semantic_equivalence_validator import SemanticEquivalenceValidator, ValidationReport
from core.confidence_scorer import ConfidenceScorer, ConfidenceScore, ConfidenceLevel

logger = logging.getLogger(__name__)


@dataclass
class ProgramContext:
    """Context for a program being converted"""
    program_name: str
    ir_data: Dict[str, Any]
    manifest: Dict[str, Any]
    registry: GroundTruthRegistry
    type_contract: TypeContract
    confidence_scores: Dict[str, ConfidenceScore]
    validation_reports: Dict[str, ValidationReport]


class ArchitectureOrchestrator:
    """
    Orchestrates the new architecture components for code generation
    
    This class manages:
    1. Building Ground Truth Registry and Type Contract (Gate A)
    2. Scoring paragraph confidence (pre-generation)
    3. Two-phase LLM generation with validation
    4. Semantic equivalence validation (post-generation)
    5. Generating comprehensive reports
    """
    
    def __init__(self, llm_client=None, config: Dict[str, Any] = None):
        """
        Initialize the orchestrator
        
        Args:
            llm_client: LLM client for two-phase generation
            config: Generation configuration
        """
        self.llm = llm_client
        self.config = config or {}
        
        # Component instances
        self.confidence_scorer = ConfidenceScorer()
        self.semantic_validator = SemanticEquivalenceValidator()
        
        # Program contexts (cached per program)
        self._program_contexts: Dict[str, ProgramContext] = {}
        
        # Configuration
        self.enable_two_phase = self.config.get('generation', {}).get(
            'enable_two_phase_generation', True
        )
        self.confidence_threshold = self.config.get('generation', {}).get(
            'confidence_threshold', 0.6
        )
        
        logger.info("Architecture Orchestrator initialized")
    
    def initialize_program(
        self,
        program_name: str,
        ir_data: Dict[str, Any],
        manifest: Dict[str, Any]
    ) -> ProgramContext:
        """
        Initialize all architecture components for a program
        
        This is called once per program at the start of generation (Gate A).
        It builds the Ground Truth Registry and Type Contract.
        
        Args:
            program_name: COBOL program name
            ir_data: IR.json data
            manifest: Enriched manifest
            
        Returns:
            ProgramContext with all components initialized
        """
        logger.info(f"Initializing architecture for program: {program_name}")
        
        # 1. Build Ground Truth Registry
        registry = build_registry(ir_data, manifest, program_name)
        
        # 2. Build Type Contract
        type_contract = build_type_contract(ir_data, program_name)
        
        # 3. Score all paragraphs
        paragraphs = ir_data.get('control_flow', {}).get('paragraphs', [])
        confidence_scores = {}
        
        for paragraph in paragraphs:
            para_name = paragraph.get('name', 'UNKNOWN')
            score = self.confidence_scorer.score_paragraph(paragraph)
            confidence_scores[para_name] = score
            
            if score.requires_human_review:
                logger.warning(
                    f"Paragraph {para_name} requires human review "
                    f"(confidence: {score.confidence_percentage}%)"
                )
        
        # 4. Create program context
        context = ProgramContext(
            program_name=program_name,
            ir_data=ir_data,
            manifest=manifest,
            registry=registry,
            type_contract=type_contract,
            confidence_scores=confidence_scores,
            validation_reports={}
        )
        
        # Cache the context
        self._program_contexts[program_name] = context
        
        # Log summary
        avg_confidence = sum(
            s.raw_score for s in confidence_scores.values()
        ) / len(confidence_scores) if confidence_scores else 0
        
        logger.info(
            f"Architecture initialized for {program_name}: "
            f"{len(registry.context_fields)} fields, "
            f"{len(confidence_scores)} paragraphs, "
            f"avg confidence: {int(avg_confidence * 100)}%"
        )
        
        return context
    
    def get_program_context(self, program_name: str) -> Optional[ProgramContext]:
        """Get cached program context"""
        return self._program_contexts.get(program_name)
    
    def generate_method(
        self,
        program_name: str,
        paragraph: Dict[str, Any],
        prompt: str,
        fallback_generator=None
    ) -> Dict[str, Any]:
        """
        Generate method using two-phase approach with validation
        
        Args:
            program_name: Program name
            paragraph: Paragraph definition from IR
            prompt: Generation prompt
            fallback_generator: Fallback function if two-phase is disabled
            
        Returns:
            Dict with generated code, validation results, and metadata
        """
        paragraph_name = paragraph.get('name', 'UNKNOWN')
        context = self.get_program_context(program_name)
        
        if not context:
            logger.warning(f"No context found for {program_name}, using fallback")
            if fallback_generator:
                return {'code': fallback_generator(), 'method': 'fallback'}
            return {'code': '', 'method': 'none'}
        
        # Get confidence score for this paragraph
        confidence = context.confidence_scores.get(paragraph_name)
        
        # Decide on generation strategy based on confidence
        if not self.enable_two_phase or not self.llm:
            # Use fallback generator
            if fallback_generator:
                code = fallback_generator()
                return {
                    'code': code,
                    'method': 'fallback',
                    'confidence': confidence.to_dict() if confidence else None
                }
            return {'code': '', 'method': 'none'}
        
        # Use two-phase generation
        generator = TwoPhaseGenerator(
            llm_client=self.llm,
            registry=context.registry,
            type_contract=context.type_contract,
            max_iterations=3 if confidence and confidence.confidence_level in (
                ConfidenceLevel.LOW, ConfidenceLevel.VERY_LOW
            ) else 2
        )
        
        # Build context for correction prompt
        gen_context = {
            'valid_methods': context.registry.get_all_getters() + 
                           context.registry.get_all_setters()
        }
        
        # Generate
        result = generator.generate_method(paragraph, prompt, gen_context)
        
        # Validate semantics
        validation = self.semantic_validator.validate_paragraph(
            paragraph, result.code
        )
        context.validation_reports[paragraph_name] = validation
        
        return {
            'code': result.code,
            'method': 'two_phase',
            'iterations': result.iterations,
            'corrections': result.phase2_corrections,
            'validation_issues': result.validation_issues,
            'confidence': confidence.to_dict() if confidence else None,
            'semantic_coverage': validation.coverage_percentage,
            'success': result.success and validation.is_valid
        }
    
    def validate_code(
        self,
        program_name: str,
        code: str
    ) -> Dict[str, Any]:
        """
        Validate generated code against Ground Truth
        
        Args:
            program_name: Program name
            code: Generated Java code
            
        Returns:
            Validation results with corrections
        """
        context = self.get_program_context(program_name)
        if not context:
            return {'valid': True, 'issues': [], 'message': 'No context available'}
        
        # Validate method calls
        issues = context.registry.validate_code_snippet(code)
        
        if not issues:
            return {'valid': True, 'issues': [], 'message': 'All methods valid'}
        
        # Auto-correct
        corrected, corrections = context.registry.auto_correct_code(code)
        
        return {
            'valid': False,
            'issues': issues,
            'corrections': corrections,
            'corrected_code': corrected,
            'message': f'Found {len(issues)} invalid method calls, {len(corrections)} auto-corrected'
        }
    
    def get_type(
        self,
        program_name: str,
        field_name: str
    ) -> Optional[str]:
        """
        Get Java type for a field from the Type Contract
        
        Args:
            program_name: Program name
            field_name: COBOL or Java field name
            
        Returns:
            Java type string or None
        """
        context = self.get_program_context(program_name)
        if not context:
            return None
        return context.type_contract.get_type(field_name)
    
    def get_variable_mapping_for_prompt(
        self,
        program_name: str
    ) -> str:
        """
        Get formatted variable mapping for LLM prompt
        
        Args:
            program_name: Program name
            
        Returns:
            Markdown formatted mapping string
        """
        context = self.get_program_context(program_name)
        if not context:
            return ""
        return context.type_contract.generate_variable_mapping_for_llm()
    
    def generate_report(self, program_name: str, output_dir: Path) -> Path:
        """
        Generate comprehensive architecture report
        
        Args:
            program_name: Program name
            output_dir: Output directory for reports
            
        Returns:
            Path to generated report
        """
        context = self.get_program_context(program_name)
        if not context:
            logger.warning(f"No context found for {program_name}")
            return None
        
        report_dir = output_dir / 'architecture_reports'
        safe_mkdir(report_dir)
        
        # Generate Ground Truth documentation
        registry_doc = context.registry.generate_documentation()
        registry_path = report_dir / f'{program_name}_ground_truth.md'
        safe_write_text(registry_path, registry_doc)
        
        # Generate Confidence report
        confidence_report = self.confidence_scorer.generate_confidence_report(
            program_name,
            list(context.confidence_scores.values())
        )
        confidence_path = report_dir / f'{program_name}_confidence.md'
        safe_write_text(confidence_path, confidence_report)
        
        # Generate Semantic Coverage report
        if context.validation_reports:
            coverage_report = self.semantic_validator.generate_coverage_report(
                list(context.validation_reports.values())
            )
            coverage_path = report_dir / f'{program_name}_coverage.json'
            import json
            safe_write_text(coverage_path, json.dumps(coverage_report, indent=2))
        
        logger.info(f"Architecture reports generated in {report_dir}")
        
        return report_dir
    
    def cleanup(self, program_name: str = None):
        """
        Clean up cached contexts
        
        Args:
            program_name: Specific program to cleanup, or None for all
        """
        if program_name:
            if program_name in self._program_contexts:
                del self._program_contexts[program_name]
        else:
            self._program_contexts.clear()
            clear_registry_cache()
            clear_contract_cache()


# Singleton instance for global access
_orchestrator: Optional[ArchitectureOrchestrator] = None


def get_orchestrator() -> Optional[ArchitectureOrchestrator]:
    """Get the global orchestrator instance"""
    return _orchestrator


def initialize_orchestrator(
    llm_client=None,
    config: Dict[str, Any] = None
) -> ArchitectureOrchestrator:
    """Initialize and cache the global orchestrator"""
    global _orchestrator
    _orchestrator = ArchitectureOrchestrator(llm_client, config)
    return _orchestrator
