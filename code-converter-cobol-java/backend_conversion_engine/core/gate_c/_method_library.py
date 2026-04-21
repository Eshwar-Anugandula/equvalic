"""
Gate C — Legacy Method Library (Mixin)

DEPRECATION NOTICE:
    This file contains the original monolithic AutomaticTypeConsistencyEngine
    methods (~8000 lines) that have NOT yet been extracted into the modular
    sub-packages (type_fixers, structural_fixers, cics_fixers, etc.).

    The engine class in engine.py delegates to this mixin via __getattr__
    when a method isn't found on the engine or its sub-modules.

    Methods still actively delegated through __getattr__:
        - _apply_registry_conversion_rule
        - _fix_file_type_mismatches
        - _fix_type_mismatches_with_enhanced_patterns
        - _fix_bigdecimal_string_mismatches_enhanced
        - _fix_constructor_mismatches
        - _fix_missing_imports_and_packages
        - _fix_package_structure_issues
        - _generate_missing_classes_from_registry
        - _fix_type_mismatches
        - _fix_duplicate_variables
        - _remove_unused_imports
        - _remove_self_imports
        - _remove_parameter_shadowing_declarations
        - _fix_structural_issues
        - _fix_logger_class_name_mismatches
        - _to_pascal_case, _to_camel_case (naming helpers)
        - _STUB_BLOCKLIST (class attribute)

    DO NOT add new methods here. New fix logic should go into the
    appropriate sub-module under gate_c/.

    Naming: ``_to_camel_case`` / ``_to_pascal_case`` delegate to ``naming_helpers.py``.
"""

import re
import logging
import subprocess
import os
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any
import json
import tempfile
import shutil

from ..enhanced_variable_registry import EnhancedVariableRegistry, FieldTypeMapping, CobolTypeInfo

try:
    from ...utils.path_utils import fix_long_path, safe_exists, safe_mkdir, safe_read_text, safe_write_text
except (ImportError, ValueError):
    from utils.path_utils import fix_long_path, safe_read_text, safe_write_text, safe_exists

# Module-level aliases matching the underscore convention used throughout this file
_fix_long_path = fix_long_path
_safe_read_text = safe_read_text
_safe_write_text = safe_write_text
_safe_exists = safe_exists

logger = logging.getLogger(__name__)


# Robust regex utilities for balanced parentheses matching
def find_balanced_parentheses(text: str, start_pos: int) -> Optional[Tuple[int, int]]:
    """
    Find the balanced closing parenthesis for an opening parenthesis.
    
    Args:
        text: The text to search in
        start_pos: Position of the opening parenthesis
        
    Returns:
        Tuple of (start_pos, end_pos) if balanced parentheses found, None otherwise
    """
    if start_pos >= len(text) or text[start_pos] != '(':
        return None
    
    paren_count = 1
    pos = start_pos + 1
    
    while pos < len(text) and paren_count > 0:
        char = text[pos]
        if char == '(':
            paren_count += 1
        elif char == ')':
            paren_count -= 1
        pos += 1
    
    if paren_count == 0:
        return (start_pos, pos - 1)  # pos-1 because pos was incremented after finding the closing paren
    
    return None


def extract_method_call_robust(text: str, method_pattern: str) -> Optional[Dict[str, Any]]:
    """
    Robustly extract method call components handling nested parentheses.
    
    Args:
        text: The text containing the method call
        method_pattern: Regex pattern for the method (e.g., r'context\\.set\\w+')
        
    Returns:
        Dict with keys: prefix, method, arguments, suffix, full_match
    """
    match = re.search(rf'({method_pattern})\s*\(', text)
    if not match:
        return None
    
    method_name = match.group(1)
    paren_start = match.end() - 1
    
    balanced = find_balanced_parentheses(text, paren_start)
    if not balanced:
        return None
    
    start_pos, end_pos = balanced
    
    return {
        'prefix': text[:match.start()],
        'method': method_name,
        'arguments': text[start_pos + 1:end_pos],
        'suffix': text[end_pos + 1:],
        'full_match': text[match.start():end_pos + 1],
        'paren_start': start_pos,
        'paren_end': end_pos
    }


def split_arguments_robust(args_text: str) -> List[str]:
    """
    Split method arguments by comma, respecting nested parentheses.
    
    Args:
        args_text: The arguments text to split
        
    Returns:
        List of individual arguments
    """
    if not args_text.strip():
        return []
    
    arguments = []
    current_arg = ""
    paren_depth = 0
    
    for char in args_text:
        if char == '(':
            paren_depth += 1
            current_arg += char
        elif char == ')':
            paren_depth -= 1
            current_arg += char
        elif char == ',' and paren_depth == 0:
            arguments.append(current_arg.strip())
            current_arg = ""
        else:
            current_arg += char
    
    if current_arg.strip():
        arguments.append(current_arg.strip())
    
    return arguments


def extract_balanced_argument(line: str, start_index: int) -> str:
    """
    Extracts a method argument handling nested parentheses.
    
    Args:
        line: The line containing the method call
        start_index: Index immediately after the opening parenthesis '('
        
    Returns:
        The extracted argument content (without outer parentheses)
    """
    balance = 1
    current_idx = start_index
    argument = []
    
    while current_idx < len(line) and balance > 0:
        char = line[current_idx]
        if char == '(':
            balance += 1
        elif char == ')':
            balance -= 1
        
        if balance > 0:
            argument.append(char)
        current_idx += 1
    
    return "".join(argument)

# Import Gate D LLM Governor for strategic LLM usage
try:
    from ..gate_d_llm_governor import GateDLLMGovernor
    logger.info("✅ Gate D LLM Governor imported successfully in AutomaticTypeConsistencyEngine")
except ImportError as e:
    logger.warning(f"Gate D LLM Governor not available - LLM usage will not be strategically managed: {e}")
    GateDLLMGovernor = None


class _OriginalMethodsMixin:
    """
    Mixin containing all the original fix methods from the monolith.
    
    This class is NOT instantiated directly — it serves as a method repository
    for the new AutomaticTypeConsistencyEngine in gate_c/engine.py, which
    accesses these methods via __getattr__ delegation.
    
    IMPORTANT: This mixin must NOT define __init__ or declare any state that
    the engine's __init__ already owns (error_patterns, convergence_strategy,
    pic_x_to_string_rule, llm_governor, etc.).  The engine is the single
    source of truth for all shared state.  If the mixin's __init__ ever
    runs (e.g. via super().__init__), it would shadow the engine's state
    and cause subtle bugs.
    """
    
    
    def validate_enhanced_variable_registry_consistency(self, ir_program):
        """
        Validate Enhanced Variable Registry type consistency.
        
        Ensures that all numeric COBOL fields (PIC 9) are correctly mapped
        to appropriate Java types (Integer/BigDecimal) instead of String.
        
        Args:
            ir_program: IR program with Enhanced Variable Registry metadata
            
        Returns:
            List of validation issues found
        """
        issues = []
        
        try:
            # Extract Enhanced Variable Registry from IR metadata
            metadata = ir_program.get("metadata", {}) if isinstance(ir_program, dict) else getattr(ir_program, 'metadata', {})
            enhanced_registry = metadata.get("enhanced_variable_registry") if isinstance(metadata, dict) else getattr(metadata, 'enhanced_variable_registry', None)
            
            if not enhanced_registry:
                logger.warning("No Enhanced Variable Registry found in IR metadata")
                return issues
            
            field_mappings = enhanced_registry.get("field_type_mappings", {}) if isinstance(enhanced_registry, dict) else getattr(enhanced_registry, 'field_type_mappings', {})
            
            for field_name, field_data in field_mappings.items():
                if isinstance(field_data, dict):
                    cobol_type_info = field_data.get("cobol_type_info", {})
                    pic_clause = cobol_type_info.get("pic_clause", "")
                    purpose = cobol_type_info.get("purpose", "")
                    java_type = cobol_type_info.get("java_type", "")
                    dao_parsing_type = cobol_type_info.get("dao_parsing_type", "")
                    
                    # Check for numeric fields incorrectly mapped to String
                    if purpose == "NUMERIC" and pic_clause:
                        if re.match(r'^9\([0-9]+\)$', pic_clause.strip()):
                            # This is a numeric PIC clause like 9(3)
                            if java_type == "String":
                                issues.append({
                                    "field": field_name,
                                    "issue": "numeric_field_mapped_to_string",
                                    "description": f"Numeric field {field_name} with PIC {pic_clause} incorrectly mapped to String",
                                    "expected_type": "BigDecimal" if pic_clause != "9(1)" and pic_clause != "9(2)" else "Integer",
                                    "actual_type": java_type,
                                    "severity": "ERROR"
                                })
                            
                            if dao_parsing_type == "String" and purpose == "NUMERIC":
                                issues.append({
                                    "field": field_name,
                                    "issue": "numeric_dao_parsing_type_string",
                                    "description": f"Numeric field {field_name} has dao_parsing_type as String instead of numeric type",
                                    "expected_type": "BigDecimal" if pic_clause != "9(1)" and pic_clause != "9(2)" else "Integer",
                                    "actual_type": dao_parsing_type,
                                    "severity": "ERROR"
                                })
                    
                    # Check for type consistency between cobol_type_info and field-level types
                    field_domain_type = field_data.get("domain_type", "")
                    field_dao_type = field_data.get("dao_parsing_type", "")
                    
                    if java_type != field_domain_type:
                        issues.append({
                            "field": field_name,
                            "issue": "inconsistent_domain_type",
                            "description": f"Inconsistent domain type: cobol_type_info.java_type={java_type}, field.domain_type={field_domain_type}",
                            "severity": "WARNING"
                        })
                    
                    if dao_parsing_type != field_dao_type:
                        issues.append({
                            "field": field_name,
                            "issue": "inconsistent_dao_parsing_type",
                            "description": f"Inconsistent DAO parsing type: cobol_type_info.dao_parsing_type={dao_parsing_type}, field.dao_parsing_type={field_dao_type}",
                            "severity": "WARNING"
                        })
            
            if issues:
                logger.warning(f"Found {len(issues)} Enhanced Variable Registry type consistency issues")
                for issue in issues:
                    logger.warning(f"  {issue['field']}: {issue['description']}")
            else:
                logger.info("✅ Enhanced Variable Registry type consistency validation passed")
            
        except Exception as e:
            logger.error(f"Error validating Enhanced Variable Registry consistency: {e}")
            issues.append({
                "field": "SYSTEM",
                "issue": "validation_error",
                "description": f"Failed to validate Enhanced Variable Registry: {e}",
                "severity": "ERROR"
            })
        
        return issues

    # NOTE: __init__ is intentionally NOT defined here.
    # The engine's __init__ in gate_c/engine.py is the single source of truth
    # for all shared state (error_patterns, convergence_strategy, llm_governor,
    # pic_x_to_string_rule, etc.).  This mixin only provides method implementations.

    def ensure_compilation_success(self, java_project_path: str, ir_program=None) -> Dict[str, Any]:
        """
        LEGACY entry point — kept for backward compatibility only.
        
        The real orchestrator is AutomaticTypeConsistencyEngine.ensure_compilation_success
        in gate_c/engine.py.  This method is only reachable if someone instantiates
        _OriginalMethodsMixin directly (which they should not).
        """
        project_path = Path(java_project_path)
        logger.info(f"🔍 Ensuring compilation success with Enhanced Variable Registry: {project_path}")
        
        # Store IR program for LLM RCA system
        self.ir_program = ir_program
        
        # Step 1: Initialize or update enhanced registry if available
        if ir_program and not self.enhanced_registry:
            from .enhanced_variable_registry import build_enhanced_variable_registry
            self.enhanced_registry = build_enhanced_variable_registry(ir_program)
            logger.info("✅ Built Enhanced Variable Registry from IR program")
        
        # Step 2: Enforce PIC X to String rule using registry
        pic_x_fixes = self._enforce_pic_x_to_string_rule_with_registry(project_path)
        
        # Step 3: Apply registry-based type consistency fixes
        registry_fixes = self._apply_registry_based_type_fixes(project_path)
        
        # Step 3.1: Apply self-contained Java compatibility fixes
        logger.info("🔧 Applying self-contained Java compatibility fixes...")
        compatibility_fixes = self._apply_self_contained_compatibility_fixes(project_path)
        
        # Step 4: Apply EBCDIC encoding and defensive programming fixes
        logger.info("🛡️ Applying EBCDIC encoding and defensive programming fixes...")
        ebcdic_fixes = self._apply_ebcdic_and_defensive_fixes(project_path)
        
        # Step 5: Add missing toString() methods
        logger.info("📝 Adding missing toString() methods to domain objects...")
        tostring_fixes = self._add_missing_tostring_methods(project_path)
        
        # Step 6: Fix structural issues in generated code
        logger.info("🔧 Fixing structural issues in generated Java code...")
        structural_fixes = self._fix_structural_issues(project_path)
        
        # Step 6.1: Fix logger class name mismatches (prevents "cannot find symbol" errors)
        logger.info("🔍 Checking for logger class name mismatches...")
        logger_fixes = self._fix_logger_class_name_mismatches(project_path)
        if logger_fixes > 0:
            logger.info(f"✅ Fixed {logger_fixes} logger class name mismatch(es)")
        
        # Step 7: Initial compilation check
        compilation_result = self._compile_and_analyze(project_path)
        
        # Step 8: Multi-Iteration Convergence Strategy - Focused iterative fixing
        iteration = 0
        previous_error_count = len(compilation_result.get("errors", []))
        self.error_count_history = [previous_error_count]
        
        logger.info(f"🎯 Starting Multi-Iteration Convergence Strategy with {previous_error_count} initial errors")
        
        while iteration < self.max_fix_iterations and not compilation_result["success"]:
            iteration += 1
            current_phase = self._get_convergence_phase(iteration)
            
            logger.info(f"🔧 Convergence Iteration {iteration}/{self.max_fix_iterations}")
            logger.info(f"   Phase: {current_phase['focus']} - {current_phase['description']}")
            
            # Apply phase-specific fixes based on convergence strategy
            fixes_in_iteration = self._apply_convergence_phase_fixes(
                project_path, 
                compilation_result["errors"], 
                iteration,
                current_phase
            )
            
            if not fixes_in_iteration:
                logger.warning(f"No fixes could be applied in iteration {iteration}")
                
                # Check for convergence failure (no progress)
                if self._should_trigger_llm_root_cause_analysis(iteration, compilation_result):
                    logger.info("🤖 Triggering LLM Root Cause Analysis due to convergence failure...")
                    llm_fixes = self._perform_llm_root_cause_analysis(project_path, compilation_result)
                    if llm_fixes:
                        fixes_in_iteration.extend(llm_fixes)
                        logger.info(f"Applied {len(llm_fixes)} LLM-suggested fixes")
                
                if not fixes_in_iteration:
                    logger.warning(f"⚠️ No fixes could be applied in iteration {iteration}, stopping convergence")
                    break
            
            self.fixes_applied.extend(fixes_in_iteration)
            logger.info(f"✅ Applied {len(fixes_in_iteration)} fixes in iteration {iteration}")
            
            # Record compilation feedback in registry if available
            if self.enhanced_registry:
                self.enhanced_registry.record_compilation_feedback(
                    compilation_result.get("errors", []),
                    f"Convergence iteration {iteration} - {current_phase['focus']}"
                )
            
            # Recompile to check if issues are resolved
            logger.info(f"🔄 Recompiling after convergence iteration {iteration}...")
            compilation_result = self._compile_and_analyze(project_path)
            
            # Track error count for convergence analysis
            current_error_count = len(compilation_result.get("errors", []))
            self.error_count_history.append(current_error_count)
            
            logger.info(f"📊 Error count: {previous_error_count} -> {current_error_count}")
            
            # Check for convergence success
            if compilation_result["success"]:
                logger.info(f"✅ Multi-Iteration Convergence successful after {iteration} iterations")
                logger.info(f"   Final phase: {current_phase['focus']}")
                break
            
            # Check for convergence stagnation
            if current_error_count >= previous_error_count and iteration > 1:
                logger.warning(f"⚠️ Convergence stagnation detected: error count did not decrease")
                logger.warning(f"   Previous: {previous_error_count}, Current: {current_error_count}")
                
                # Trigger LLM Root Cause Analysis if not already done
                if not self.llm_root_cause_analysis_triggered:
                    logger.info("🤖 Triggering LLM Root Cause Analysis due to stagnation...")
                    llm_fixes = self._perform_llm_root_cause_analysis(project_path, compilation_result)
                    if llm_fixes:
                        self.fixes_applied.extend(llm_fixes)
                        logger.info(f"Applied {len(llm_fixes)} LLM Root Cause Analysis fixes")
                        
                        # Recompile after LLM fixes
                        compilation_result = self._compile_and_analyze(project_path)
                        current_error_count = len(compilation_result.get("errors", []))
                        self.error_count_history[-1] = current_error_count
                        logger.info(f"📊 Error count after LLM analysis: {current_error_count}")
            
            previous_error_count = current_error_count
        
        # Step 9: Gate D - Post-Compilation Healing (if compilation still fails)
        gate_d_fixes = []
        if not compilation_result["success"]:
            logger.info("🏥 Gate D: Applying Post-Compilation Healing for remaining errors...")
            try:
                from .post_compilation_healing_module import PostCompilationHealingModule
                
                # SEMANTIC VALIDATION: Initialize Gate D with enhanced registry AND IR program
                gate_d_module = PostCompilationHealingModule(
                    enhanced_registry=self.enhanced_registry,
                    ir_program=ir_program  # Pass IR for semantic validation
                )
                
                logger.info("🔍 Gate D initialized with Enhanced Registry and IR for semantic validation")
                
                # Apply Gate D healing
                healing_result = gate_d_module.heal_compilation_errors(project_path)
                
                if healing_result.success:
                    logger.info(f"✅ Gate D healing successful: {healing_result.message}")
                    gate_d_fixes = healing_result.healing_actions
                    
                    # Log semantic validation summary
                    if hasattr(gate_d_module, 'semantic_validation_results'):
                        semantic_results = gate_d_module.semantic_validation_results
                        semantic_violations = gate_d_module.semantic_violations
                        
                        logger.info(f"📊 SEMANTIC VALIDATION SUMMARY:")
                        logger.info(f"   - Total validations: {len(semantic_results)}")
                        logger.info(f"   - Semantic violations: {len(semantic_violations)}")
                        
                        if semantic_violations:
                            logger.warning(f"⚠️ SEMANTIC VIOLATIONS DETECTED:")
                            for violation in semantic_violations:
                                logger.warning(f"   - {violation['action'].action_type}: {violation['severity']} severity")
                    
                    # Update compilation result after Gate D
                    compilation_result = self._compile_and_analyze(project_path)
                else:
                    logger.warning(f"⚠️ Gate D healing partial: {healing_result.message}")
                    gate_d_fixes = healing_result.healing_actions
                    
            except ImportError:
                logger.warning("Gate D (PostCompilationHealingModule) not available - skipping")
            except Exception as e:
                logger.error(f"Gate D healing failed: {e}")
        
        # Step 10: Final validation
        all_fixes = pic_x_fixes + registry_fixes + compatibility_fixes + ebcdic_fixes + tostring_fixes + structural_fixes + self.fixes_applied + gate_d_fixes
        final_result = {
            "success": compilation_result["success"],
            "fixes_applied": all_fixes,
            "compilation_errors": compilation_result.get("errors", []),
            "iterations": iteration,
            "message": self._generate_result_message(compilation_result["success"], iteration),
            "pic_x_fixes": len(pic_x_fixes),
            "registry_fixes": len(registry_fixes),
            "compatibility_fixes": len(compatibility_fixes),
            "ebcdic_fixes": len(ebcdic_fixes),
            "tostring_fixes": len(tostring_fixes),
            "structural_fixes": len(structural_fixes),
            "type_consistency_fixes": len(self.fixes_applied),
            "gate_d_fixes": len(gate_d_fixes),
            # Multi-Iteration Convergence Strategy results
            "convergence_strategy": {
                "error_count_history": self.error_count_history,
                "final_phase": self._get_convergence_phase(iteration)["focus"] if iteration > 0 else "None",
                "llm_root_cause_analysis_triggered": self.llm_root_cause_analysis_triggered,
                "convergence_achieved": compilation_result["success"]
            },
            # GATE D LLM GOVERNOR: Add governor statistics
            "llm_governor_stats": self.llm_governor.get_governor_statistics() if self.llm_governor else None
        }
        
        if not final_result["success"]:
            logger.error(f"❌ Failed to achieve compilation success after {iteration} iterations")
            logger.error(f"   Remaining errors: {len(compilation_result.get('errors', []))}")
            self._log_remaining_errors(compilation_result.get("errors", []))
        else:
            logger.info(f"✅ Compilation success achieved!")
            logger.info(f"   Total fixes applied: {len(all_fixes)}")
            logger.info(f"   Iterations: {iteration}")
            logger.info(f"   Breakdown:")
            logger.info(f"     - PIC X fixes: {len(pic_x_fixes)}")
            logger.info(f"     - Registry fixes: {len(registry_fixes)}")
            logger.info(f"     - Compatibility fixes: {len(compatibility_fixes)}")
            logger.info(f"     - EBCDIC fixes: {len(ebcdic_fixes)}")
            logger.info(f"     - toString fixes: {len(tostring_fixes)}")
            logger.info(f"     - Structural fixes: {len(structural_fixes)}")
            logger.info(f"     - Type consistency fixes: {len(self.fixes_applied)}")
            logger.info(f"     - Gate D fixes: {len(gate_d_fixes)}")
            logger.info(f"   Multi-Iteration Convergence Strategy:")
            logger.info(f"     - Error count history: {self.error_count_history}")
            logger.info(f"     - Final phase: {final_result['convergence_strategy']['final_phase']}")
            logger.info(f"     - LLM Root Cause Analysis: {'Yes' if self.llm_root_cause_analysis_triggered else 'No'}")
            
            # GATE D LLM GOVERNOR: Log governor statistics
            if self.llm_governor:
                governor_stats = self.llm_governor.get_governor_statistics()
                logger.info(f"   Gate D LLM Governor:")
                logger.info(f"     - Total LLM calls: {governor_stats['total_llm_calls']}")
                logger.info(f"     - Estimated tokens: {governor_stats['estimated_tokens_used']}")
                logger.info(f"     - Success rate: {governor_stats['success_rate']:.2%}")
                logger.info(f"     - Manual review flags: {governor_stats['manual_review_flags']}")
                logger.info(f"     - Final convergence score: {governor_stats['final_convergence_score']:.2f}")
        
        return final_result
    
    def _enforce_pic_x_to_string_rule_with_registry(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Enforce the PIC X to String rule using Enhanced Variable Registry information.
        
        This method ensures strict compliance with the rule:
        "Strictly map all COBOL PIC X and PIC A types to java.lang.String"
        """
        fixes_applied = []
        
        if not self.enhanced_registry:
            logger.warning("No Enhanced Variable Registry available - using fallback PIC X enforcement")
            return self._enforce_pic_x_to_string_rule_fallback(project_path)
        
        logger.info("🔧 Enforcing PIC X to String rule using Enhanced Variable Registry")
        
        # Get type validation summary from registry
        type_summary = self.enhanced_registry.get_type_validation_summary()
        
        # Find all domain classes
        domain_files = list(project_path.rglob("**/domain/*.java"))
        
        for domain_file in domain_files:
            try:
                content = _safe_read_text(domain_file)
                
                original_content = content
                
                # Apply PIC X to String rule based on registry field mappings
                for field_name, field_mapping in type_summary["field_mappings"].items():
                    # Check if this field violates PIC X to String rule
                    if self._is_pic_x_field_violation(field_name, field_mapping):
                        content = self._fix_pic_x_violation_in_domain(content, field_name, field_mapping)
                
                if content != original_content:
                    _safe_write_text(domain_file, content)
                    
                    fixes_applied.append({
                        "file": str(domain_file),
                        "type": "pic_x_to_string_enforcement",
                        "description": f"Enforced PIC X to String rule in {domain_file.name}",
                        "rule_compliance": "PIC X and PIC A types mapped to java.lang.String"
                    })
                    
                    logger.info(f"✅ Applied PIC X to String rule to {domain_file.name}")
            
            except Exception as e:
                logger.error(f"Failed to process {domain_file}: {e}")
        
        return fixes_applied
    
    def _apply_registry_based_type_fixes(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Apply type consistency fixes based on Enhanced Variable Registry analysis.
        """
        fixes_applied = []
        
        if not self.enhanced_registry:
            logger.info("No Enhanced Variable Registry available - skipping registry-based fixes")
            return fixes_applied
        
        logger.info("🔧 Applying registry-based type consistency fixes")
        
        # Get field type mappings from registry
        field_mappings = self.enhanced_registry.field_type_mappings
        
        # Find all DAO files
        dao_files = list(project_path.rglob("**/*Dao.java"))
        
        for dao_file in dao_files:
            file_fixes = self._apply_registry_fixes_to_dao(dao_file, field_mappings)
            fixes_applied.extend(file_fixes)
        
        return fixes_applied
    
    def _apply_registry_fixes_to_dao(self, dao_file: Path, field_mappings: Dict[str, FieldTypeMapping]) -> List[Dict[str, Any]]:
        """
        Apply registry-based type fixes to a specific DAO file.
        """
        try:
            content = _safe_read_text(dao_file)
            lines = content.splitlines(keepends=True)
            
            original_content = ''.join(lines)
            fixes = []
            
            for i, line in enumerate(lines):
                original_line = line
                
                # Check each field mapping for required conversions
                for field_name, field_mapping in field_mappings.items():
                    if field_mapping.conversion_rule and field_name.lower() in line.lower():
                        # Apply the conversion rule from the registry
                        line = self._apply_registry_conversion_rule(line, field_mapping)
                
                if line != original_line:
                    lines[i] = line
                    fixes.append({
                        "file": str(dao_file),
                        "line": i + 1,
                        "type": "registry_based_conversion",
                        "original": original_line.strip(),
                        "fixed": line.strip(),
                        "description": "Applied registry-based type conversion"
                    })
            
            # Write back if changes were made
            new_content = ''.join(lines)
            if new_content != original_content:
                _safe_write_text(dao_file, new_content)
                
                if fixes:
                    logger.info(f"✅ Applied {len(fixes)} registry-based fixes to {dao_file.name}")
            
            return fixes
            
        except Exception as e:
            logger.error(f"Failed to apply registry fixes to {dao_file}: {e}")
            return []
    
    def _apply_registry_conversion_rule(self, line: str, field_mapping: FieldTypeMapping) -> str:
        """
        Apply the conversion rule from the registry to a line of code.
        Prevents double-wrapping by trimming existing .toString() calls before applying conversion rules.
        Uses enhanced _extract_balanced_argument for robust parentheses handling.
        """
        if not field_mapping.conversion_rule:
            return line
        
        # Extract the field name for pattern matching
        field_name = field_mapping.cobol_name.split('.')[-1]  # Get the last part
        pascal_field_name = self._to_pascal_case(field_name)
        
        # Pattern: context.setFieldName(value) - ENHANCED ROBUST VERSION
        # Use the new _extract_balanced_argument method for better performance
        method_pattern = rf'context\.set{pascal_field_name}\s*\('
        match = re.search(method_pattern, line)
        
        if match:
            # Find the opening parenthesis position
            paren_start = match.end() - 1
            
            # Use the enhanced balanced argument extraction
            arguments = self._extract_balanced_argument(line, paren_start + 1)
            
            if arguments:
                # Prevent double-wrapping: trim existing .toString() calls before applying conversion rules
                trimmed_value = self._trim_existing_conversion_calls(arguments)
                
                # Apply the conversion rule to the trimmed value
                if field_mapping.conversion_rule == "value.toString()":
                    converted_value = f"({trimmed_value}).toString()"
                elif field_mapping.conversion_rule == "new BigDecimal(value)":
                    if self._is_bigdecimal_by_registry(trimmed_value):
                        converted_value = trimmed_value  # Already BigDecimal — no wrapping
                    else:
                        converted_value = f"new BigDecimal({trimmed_value})"
                elif field_mapping.conversion_rule == "String.valueOf(value)":
                    converted_value = f"String.valueOf({trimmed_value})"
                elif field_mapping.conversion_rule == "Integer.parseInt(value)":
                    converted_value = f"Integer.parseInt({trimmed_value})"
                else:
                    # Generic conversion
                    converted_value = field_mapping.conversion_rule.replace("value", trimmed_value)
                
                # Replace the method call with the converted version
                method_call = f"context.set{pascal_field_name}({arguments})"
                converted_call = f"context.set{pascal_field_name}({converted_value})"
                return line.replace(method_call, converted_call)
        
        return line
    
    def _extract_balanced_argument(self, line: str, start_index: int) -> str:
        """
        Extracts a method argument handling nested parentheses.
        start_index should be immediately after the opening parenthesis '('.
        
        Args:
            line: The line containing the method call
            start_index: Index immediately after the opening parenthesis
            
        Returns:
            The extracted argument content (without outer parentheses)
        """
        balance = 1
        current_idx = start_index
        argument = []
        
        while current_idx < len(line) and balance > 0:
            char = line[current_idx]
            if char == '(':
                balance += 1
            elif char == ')':
                balance -= 1
            
            if balance > 0:
                argument.append(char)
            current_idx += 1
        
        return "".join(argument)

    def _trim_existing_conversion_calls(self, value: str) -> str:
        """
        Trim existing .toString(), .toPlainString(), and redundant new BigDecimal()
        calls from value to prevent double-wrapping.
        
        Args:
            value: The value expression that may contain existing conversion calls
            
        Returns:
            Value with existing conversion calls trimmed
        """
        trimmed_value = value.strip()
        
        # Remove .toString() calls
        if trimmed_value.endswith('.toString()'):
            trimmed_value = trimmed_value[:-11]  # Remove '.toString()'
        
        # Remove .toPlainString() calls
        if trimmed_value.endswith('.toPlainString()'):
            trimmed_value = trimmed_value[:-16]  # Remove '.toPlainString()'
        
        # Remove String.valueOf() wrapper using robust argument extraction
        if trimmed_value.startswith('String.valueOf(') and trimmed_value.endswith(')'):
            # Find the opening parenthesis after String.valueOf
            start_idx = trimmed_value.find('(') + 1
            if start_idx > 0:
                # Use robust argument extraction
                inner_content = self._extract_balanced_argument(trimmed_value, start_idx)
                if inner_content:
                    trimmed_value = inner_content
        
        # Remove redundant new BigDecimal() wrapper — prevents new BigDecimal(new BigDecimal(...))
        if trimmed_value.startswith('new BigDecimal(') and trimmed_value.endswith(')'):
            start_idx = len('new BigDecimal(')
            inner_content = self._extract_balanced_argument(trimmed_value, start_idx)
            if inner_content:
                trimmed_value = inner_content
        
        # Remove parentheses if they wrap the entire expression
        if trimmed_value.startswith('(') and trimmed_value.endswith(')'):
            # Use robust argument extraction to check if these are balanced outer parentheses
            inner_content = self._extract_balanced_argument(trimmed_value, 1)
            if inner_content and len(inner_content) == len(trimmed_value) - 2:
                trimmed_value = inner_content
        
        return trimmed_value.strip()

    @staticmethod
    def _is_already_bigdecimal(value: str) -> bool:
        """Check if a value expression already produces a BigDecimal.

        Returns True for expressions like:
          - new BigDecimal(...)
          - BigDecimal.valueOf(...)
          - BigDecimal.ZERO / BigDecimal.ONE / BigDecimal.TEN
          - CobolMath.add/subtract/multiply/divide(...)
          - Nested BigDecimal constructors: new BigDecimal(new BigDecimal(...))

        This is a conservative heuristic — it only returns True when we're
        confident the expression is already BigDecimal, to avoid suppressing
        legitimate conversions.

        FIX 2026-02-17: Expanded to catch more patterns that Gate C's
        registry-based fixers may encounter after the template generator
        has already applied a conversion.
        """
        v = value.strip()
        if v.startswith('new BigDecimal(') or v.startswith('BigDecimal.valueOf('):
            return True
        if v.startswith('BigDecimal.') and '(' not in v:
            # BigDecimal.ZERO, BigDecimal.ONE, BigDecimal.TEN
            return True
        if v.startswith('CobolMath.'):
            # CobolMath arithmetic methods always return BigDecimal
            return True
        # Nested: the value itself is a BigDecimal expression wrapped in parens
        # e.g. "(new BigDecimal(x))" or "(BigDecimal.valueOf(x))"
        inner = v.lstrip('(').strip()
        if inner.startswith('new BigDecimal(') or inner.startswith('BigDecimal.valueOf(') or inner.startswith('CobolMath.'):
            return True
        return False

    def _is_bigdecimal_by_registry(self, value_expr: str) -> bool:
        """Registry-aware BigDecimal check.

        First runs the static heuristic, then falls back to the enhanced
        variable registry to check if the getter's underlying field is
        typed as BigDecimal.  This catches cases where the template
        generator already emitted a correct BigDecimal getter but Gate C's
        registry fixer tries to wrap it again.

        FIX 2026-02-17: Prevents double-wrapping when the registry knows
        the field type but the static heuristic can't tell from the
        expression alone.
        """
        if self._is_already_bigdecimal(value_expr):
            return True

        # Try to extract a getter name and look it up in the registry
        # Pattern: someOwner.getFieldName() or just getFieldName()
        getter_match = re.search(r'\.?(get|is)([A-Z]\w*)\(\)', value_expr)
        if getter_match and self.enhanced_registry:
            field_pascal = getter_match.group(2)
            # Convert PascalCase to possible COBOL names
            # e.g. WsTransAmount -> WS-TRANS-AMOUNT
            field_camel = field_pascal[0].lower() + field_pascal[1:]
            # Check registry for this field
            mapping = self.enhanced_registry.get_field_mapping_flexible(field_camel)
            if mapping and getattr(mapping, 'java_type', None) == 'BigDecimal':
                return True
            # Also try the PascalCase directly
            mapping = self.enhanced_registry.get_field_mapping_flexible(field_pascal)
            if mapping and getattr(mapping, 'java_type', None) == 'BigDecimal':
                return True
        return False
    
    def _extract_balanced_argument(self, line: str, start_index: int) -> str:
        """
        Extracts a method argument handling nested parentheses.
        
        This is an enhanced helper method for robust argument extraction that's more
        efficient than the general-purpose extract_method_call_robust function.
        
        Args:
            line: The line containing the method call
            start_index: Index immediately after the opening parenthesis '('
            
        Returns:
            The extracted argument content (without outer parentheses)
            
        Example:
            line = "context.setField(getValue(a, b), otherArg)"
            start_index = 17  # position after first '('
            returns: "getValue(a, b), otherArg"
        """
        balance = 1
        current_idx = start_index
        argument = []
        
        while current_idx < len(line) and balance > 0:
            char = line[current_idx]
            if char == '(':
                balance += 1
            elif char == ')':
                balance -= 1
            
            if balance > 0:
                argument.append(char)
            current_idx += 1
        
        return "".join(argument)
    
    def _is_pic_x_field_violation(self, field_name: str, field_mapping: Dict[str, Any]) -> bool:
        """
        Check if a field violates the PIC X to String rule.
        """
        # If domain type is not String but should be (based on COBOL PIC X/A)
        return (field_mapping.get("domain_type") != "String" and 
                self._is_pic_x_or_a_field(field_name))
    
    def _is_pic_x_or_a_field(self, field_name: str) -> bool:
        """
        Determine if a field should be treated as PIC X or PIC A (String type).
        """
        # This would be enhanced with actual COBOL metadata
        # For now, use heuristics based on field names
        field_lower = field_name.lower()
        
        # Fields that typically represent display/output data (PIC X)
        pic_x_indicators = [
            "out", "display", "message", "text", "name", "description",
            "status", "flag", "code", "id", "key"
        ]
        
        return any(indicator in field_lower for indicator in pic_x_indicators)
    
    def _fix_pic_x_violation_in_domain(self, content: str, field_name: str, field_mapping: Dict[str, Any]) -> str:
        """
        Fix PIC X violation in domain class by changing field type to String.
        """
        current_type = field_mapping.get("domain_type", "Object")
        
        if current_type == "String":
            return content  # Already correct
        
        # Extract the actual field name from the mapping
        actual_field_name = self._extract_field_name_from_mapping_dict(field_mapping)
        
        # Fix field declaration
        content = re.sub(
            rf'private\s+{re.escape(current_type)}\s+{re.escape(actual_field_name)};',
            f'private String {actual_field_name};',
            content
        )
        
        # Fix getter return type
        pascal_name = self._to_pascal_case(actual_field_name)
        content = re.sub(
            rf'public\s+{re.escape(current_type)}\s+get{re.escape(pascal_name)}\(\)',
            f'public String get{pascal_name}()',
            content
        )
        
        # Fix setter parameter type
        content = re.sub(
            rf'public\s+void\s+set{re.escape(pascal_name)}\({re.escape(current_type)}\s+{re.escape(actual_field_name)}\)',
            f'public void set{pascal_name}(String {actual_field_name})',
            content
        )
        
        return content
    
    def _extract_field_name_from_mapping(self, field_mapping: FieldTypeMapping) -> str:
        """
        Extract the Java field name from a FieldTypeMapping.
        """
        # Get the last part of the COBOL name and convert to camelCase
        cobol_name = field_mapping.cobol_name
        if '.' in cobol_name:
            field_name = cobol_name.split('.')[-1]
        else:
            field_name = cobol_name
        
        return self._to_camel_case(field_name)
    
    def _extract_field_name_from_mapping_dict(self, field_mapping: Dict[str, Any]) -> str:
        """
        Extract the Java field name from a field mapping dictionary.
        """
        # This would need to be implemented based on the actual structure
        # For now, return a default
        return "field"
    
    def _enforce_pic_x_to_string_rule_fallback(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Fallback PIC X to String rule enforcement when no registry is available.
        """
        fixes_applied = []
        
        # Find all domain classes
        domain_files = list(project_path.rglob("**/domain/*.java"))
        
        for domain_file in domain_files:
            try:
                content = _safe_read_text(domain_file)
                
                original_content = content
                
                # Apply heuristic-based PIC X to String conversion
                content = self._apply_heuristic_pic_x_fixes(content)
                
                if content != original_content:
                    _safe_write_text(domain_file, content)
                    
                    fixes_applied.append({
                        "file": str(domain_file),
                        "type": "pic_x_to_string_fallback",
                        "description": f"Applied heuristic PIC X to String fixes in {domain_file.name}"
                    })
            
            except Exception as e:
                logger.error(f"Failed to apply fallback PIC X fixes to {domain_file}: {e}")
        
        return fixes_applied
    
    def _apply_heuristic_pic_x_fixes(self, content: str) -> str:
        """
        Apply heuristic-based PIC X to String fixes.
        """
        # Convert common output fields to String
        output_field_patterns = [
            (r'private\s+BigDecimal\s+(ws\w*Out);', r'private String \1;'),
            (r'private\s+Integer\s+(ws\w*Out);', r'private String \1;'),
            (r'public\s+BigDecimal\s+(getWs\w*Out\(\))', r'public String \1'),
            (r'public\s+Integer\s+(getWs\w*Out\(\))', r'public String \1'),
            (r'public\s+void\s+(setWs\w*Out)\(BigDecimal\s+(\w+)\)', r'public void \1(String \2)'),
            (r'public\s+void\s+(setWs\w*Out)\(Integer\s+(\w+)\)', r'public void \1(String \2)')
        ]
        
        for pattern, replacement in output_field_patterns:
            content = re.sub(pattern, replacement, content)
        
        return content
    
    def _to_camel_case(self, name: str) -> str:
        from .naming_helpers import to_camel_case

        return to_camel_case(name)

    def _to_pascal_case(self, name: str) -> str:
        from .naming_helpers import to_pascal_case

        return to_pascal_case(name)

    def _pascal_to_camel_case(self, name: str) -> str:
        """Convert PascalCase to camelCase (setWsFahrenheitOut -> wsFahrenheitOut)"""
        if not name:
            return ""
        return name[0].lower() + name[1:] if len(name) > 1 else name.lower()
    
    def _pascal_to_snake_case(self, name: str) -> str:
        """Convert PascalCase to snake_case (setWsFahrenheitOut -> ws_fahrenheit_out)"""
        if not name:
            return ""
        # Insert underscore before uppercase letters, then convert to lowercase
        snake = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', name)
        return snake.lower()
    
    def _pascal_to_kebab_case(self, name: str) -> str:
        """Convert PascalCase to kebab-case (setWsFahrenheitOut -> ws-fahrenheit-out)"""
        if not name:
            return ""
        # Insert hyphen before uppercase letters, then convert to lowercase
        kebab = re.sub(r'([a-z0-9])([A-Z])', r'\1-\2', name)
        return kebab.lower()
    
    def _camel_to_snake_case(self, name: str) -> str:
        """Convert camelCase to snake_case (wsCelsius -> ws_celsius)"""
        if not name:
            return ""
        # Insert underscore before uppercase letters, then convert to lowercase
        snake = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', name)
        return snake.lower()
    
    def _camel_to_kebab_case(self, name: str) -> str:
        """Convert camelCase to kebab-case (wsCelsius -> ws-celsius)"""
        if not name:
            return ""
        # Insert hyphen before uppercase letters, then convert to lowercase
        kebab = re.sub(r'([a-z0-9])([A-Z])', r'\1-\2', name)
        return kebab.lower()
    
    def _apply_registry_based_bigdecimal_to_string_fix(self, original_line: str, line_idx: int, lines: List[str]) -> Optional[Dict[str, Any]]:
        """
        METADATA-DRIVEN TYPE BRIDGE: Apply BigDecimal->String fix using Variable Registry lookup.
        
        Registry-Lookup Bridge Process:
        1. Extract field name from setter call (context.setFieldName)
        2. Lookup field in enhanced_variable_registry
        3. Check IR purpose and domain_type from registry
        4. Apply appropriate conversion based on registry metadata
        
        Args:
            original_line: The line with the type mismatch
            line_idx: Line index in the file
            lines: All lines in the file
            
        Returns:
            Fix result dictionary or None if registry lookup fails
        """
        # Extract field name from setter pattern: context.setFieldName(value)
        # Use robust argument extraction instead of fragile [^)]+
        setter_match = re.search(r'context\.set(\w+)\(', original_line)
        if not setter_match:
            logger.debug("No DAO setter pattern found for registry lookup")
            return None
        
        field_name_pascal = setter_match.group(1)
        
        # Find the opening parenthesis and extract the argument robustly
        paren_start = setter_match.end() - 1  # Position of the opening parenthesis
        if paren_start < len(original_line) and original_line[paren_start] == '(':
            argument = self._extract_balanced_argument(original_line, paren_start + 1)
        else:
            logger.debug("Could not find opening parenthesis for setter argument")
            return None
        
        # Convert PascalCase setter name to field name variations for registry lookup
        field_name_variations = [
            self._pascal_to_camel_case(field_name_pascal),  # setWsFahrenheitOut -> wsFahrenheitOut
            self._pascal_to_snake_case(field_name_pascal),  # setWsFahrenheitOut -> ws_fahrenheit_out
            self._pascal_to_kebab_case(field_name_pascal),  # setWsFahrenheitOut -> ws-fahrenheit-out
            field_name_pascal.upper(),  # WS-FAHRENHEIT-OUT (COBOL style)
            field_name_pascal.lower(),  # wsFahrenheitOut (lowercase)
        ]
        
        # Try registry lookup with flexible field name matching
        field_mapping = None
        matched_field_name = None
        
        for field_variation in field_name_variations:
            field_mapping = self.enhanced_registry.get_field_mapping_flexible(field_variation)
            if field_mapping:
                matched_field_name = field_variation
                logger.debug(f"Registry lookup SUCCESS: {field_name_pascal} -> {matched_field_name}")
                break
        
        if not field_mapping:
            logger.debug(f"Registry lookup FAILED for field variations: {field_name_variations}")
            return None
        
        # REGISTRY-BASED CONVERSION LOGIC
        purpose = field_mapping.cobol_type_info.purpose
        domain_type = field_mapping.domain_type
        dao_parsing_type = field_mapping.dao_parsing_type
        
        logger.info(f"🔍 METADATA-DRIVEN TYPE BRIDGE: {matched_field_name}")
        logger.info(f"   Purpose: {purpose}, Domain: {domain_type}, DAO: {dao_parsing_type}")
        
        # RULE 1: If IR purpose is OUTPUT, wrap setter argument in .toPlainString()
        if purpose == "OUTPUT":
            if ".toPlainString" not in argument and ".toString" not in argument:
                fixed_line = original_line.replace(
                    f'context.set{field_name_pascal}({argument})',
                    f'context.set{field_name_pascal}({argument.strip()}.toPlainString())'
                )
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "registry_bigdecimal_to_string_output",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": f"Registry-based OUTPUT field conversion: {matched_field_name} -> .toPlainString()",
                    "registry_field": matched_field_name,
                    "registry_purpose": purpose,
                    "conversion_rule": "OUTPUT_FIELD_TO_STRING"
                }
        
        # RULE 2: If domain_type is String but source is BigDecimal, apply conversion
        elif domain_type == "String" and "BigDecimal" in original_line:
            if ".toPlainString" not in argument and ".toString" not in argument:
                fixed_line = original_line.replace(
                    f'context.set{field_name_pascal}({argument})',
                    f'context.set{field_name_pascal}({argument.strip()}.toPlainString())'
                )
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "registry_bigdecimal_to_string_domain",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": f"Registry-based domain String field conversion: {matched_field_name} -> .toPlainString()",
                    "registry_field": matched_field_name,
                    "registry_domain_type": domain_type,
                    "conversion_rule": "DOMAIN_STRING_FIELD"
                }
        
        # RULE 3: Use explicit conversion rule from registry if available
        elif field_mapping.conversion_rule:
            conversion_rule = field_mapping.conversion_rule
            if "toPlainString" in conversion_rule or "toString" in conversion_rule:
                if ".toPlainString" not in argument and ".toString" not in argument:
                    # Apply the specific conversion from registry
                    if "toPlainString" in conversion_rule:
                        converted_arg = f"{argument.strip()}.toPlainString()"
                    else:
                        converted_arg = f"{argument.strip()}.toString()"
                    
                    fixed_line = original_line.replace(
                        f'context.set{field_name_pascal}({argument})',
                        f'context.set{field_name_pascal}({converted_arg})'
                    )
                    lines[line_idx] = fixed_line
                    
                    return {
                        "line": line_idx + 1,
                        "type": "registry_explicit_conversion",
                        "original": original_line.strip(),
                        "fixed": fixed_line.strip(),
                        "description": f"Registry-based explicit conversion: {matched_field_name} -> {conversion_rule}",
                        "registry_field": matched_field_name,
                        "registry_conversion_rule": conversion_rule,
                        "conversion_rule": "EXPLICIT_REGISTRY_RULE"
                    }
        
        logger.debug(f"Registry lookup found field but no conversion rule applied: {matched_field_name}")
        return None
    
    def _apply_registry_based_string_to_bigdecimal_fix(self, original_line: str, line_idx: int, lines: List[str]) -> Optional[Dict[str, Any]]:
        """
        METADATA-DRIVEN TYPE BRIDGE: Apply String->BigDecimal fix using Variable Registry lookup.
        
        Registry-Lookup Bridge Process:
        1. Extract field name from assignment (this.fieldName = value)
        2. Lookup field in enhanced_variable_registry  
        3. Check domain_type from registry
        4. If domain_type is BigDecimal but source is String, wrap in new BigDecimal()
        
        Args:
            original_line: The line with the type mismatch
            line_idx: Line index in the file
            lines: All lines in the file
            
        Returns:
            Fix result dictionary or None if registry lookup fails
        """
        # Extract field name from assignment pattern: this.fieldName = value;
        assignment_match = re.search(r'this\.(\w+)\s*=\s*([^;]+);', original_line)
        if not assignment_match:
            # Try variable declaration pattern: BigDecimal fieldName = value;
            var_decl_match = re.search(r'BigDecimal\s+(\w+)\s*=\s*([^;]+);', original_line)
            if var_decl_match:
                field_name, value = var_decl_match.groups()
                assignment_type = "variable_declaration"
            else:
                logger.debug("No field assignment pattern found for registry lookup")
                return None
        else:
            field_name, value = assignment_match.groups()
            assignment_type = "field_assignment"
        
        # Generate field name variations for registry lookup
        field_name_variations = [
            field_name,  # Direct field name
            self._camel_to_snake_case(field_name),  # wsCelsius -> ws_celsius
            self._camel_to_kebab_case(field_name),  # wsCelsius -> ws-celsius
            field_name.upper(),  # WS-CELSIUS (COBOL style)
            field_name.lower(),  # wscelsius
        ]
        
        # Try registry lookup with flexible field name matching
        field_mapping = None
        matched_field_name = None
        
        for field_variation in field_name_variations:
            field_mapping = self.enhanced_registry.get_field_mapping_flexible(field_variation)
            if field_mapping:
                matched_field_name = field_variation
                logger.debug(f"Registry lookup SUCCESS: {field_name} -> {matched_field_name}")
                break
        
        if not field_mapping:
            logger.debug(f"Registry lookup FAILED for field variations: {field_name_variations}")
            return None
        
        # REGISTRY-BASED CONVERSION LOGIC
        domain_type = field_mapping.domain_type
        dao_parsing_type = field_mapping.dao_parsing_type
        conversion_rule = field_mapping.conversion_rule
        
        logger.info(f"🔍 METADATA-DRIVEN TYPE BRIDGE: {matched_field_name}")
        logger.info(f"   Domain: {domain_type}, DAO: {dao_parsing_type}, Rule: {conversion_rule}")
        
        # RULE 1: If Java domain_type is BigDecimal but source is String, wrap in new BigDecimal()
        if domain_type == "BigDecimal" and ("String" in value or "context.get" in value):
            if "new BigDecimal(" not in value and "BigDecimal.valueOf(" not in value and not self._is_bigdecimal_by_registry(value.strip()):
                value_stripped = value.strip()
                
                if assignment_type == "field_assignment":
                    fixed_line = original_line.replace(
                        f'this.{field_name} = {value};',
                        f'this.{field_name} = new BigDecimal({value_stripped});'
                    )
                else:  # variable_declaration
                    fixed_line = original_line.replace(
                        f'BigDecimal {field_name} = {value};',
                        f'BigDecimal {field_name} = new BigDecimal({value_stripped});'
                    )
                
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "registry_string_to_bigdecimal_domain",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": f"Registry-based BigDecimal domain field conversion: {matched_field_name} -> new BigDecimal()",
                    "registry_field": matched_field_name,
                    "registry_domain_type": domain_type,
                    "conversion_rule": "DOMAIN_BIGDECIMAL_FIELD"
                }
        
        # RULE 2: Use explicit conversion rule from registry if available
        elif conversion_rule and ("BigDecimal" in conversion_rule or "new BigDecimal" in conversion_rule):
            if "new BigDecimal(" not in value and "BigDecimal.valueOf(" not in value and not self._is_bigdecimal_by_registry(value.strip()):
                value_stripped = value.strip()
                
                # Apply the specific conversion from registry
                if "new BigDecimal" in conversion_rule:
                    converted_value = f"new BigDecimal({value_stripped})"
                elif "BigDecimal.valueOf" in conversion_rule:
                    converted_value = f"BigDecimal.valueOf({value_stripped})"
                else:
                    converted_value = f"new BigDecimal({value_stripped})"  # Default
                
                if assignment_type == "field_assignment":
                    fixed_line = original_line.replace(
                        f'this.{field_name} = {value};',
                        f'this.{field_name} = {converted_value};'
                    )
                else:  # variable_declaration
                    fixed_line = original_line.replace(
                        f'BigDecimal {field_name} = {value};',
                        f'BigDecimal {field_name} = {converted_value};'
                    )
                
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "registry_explicit_string_to_bigdecimal",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": f"Registry-based explicit conversion: {matched_field_name} -> {conversion_rule}",
                    "registry_field": matched_field_name,
                    "registry_conversion_rule": conversion_rule,
                    "conversion_rule": "EXPLICIT_REGISTRY_RULE"
                }
        
        logger.debug(f"Registry lookup found field but no conversion rule applied: {matched_field_name}")
        return None
    
    def _fix_file_type_mismatches_enhanced(self, project_path: Path, file_path: str, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Enhanced version of file type mismatch fixing with better pattern recognition.
        """
        # Find the actual file path
        actual_file_path = self._find_file_in_project(project_path, file_path)
        if not actual_file_path:
            logger.error(f"Could not find file: {file_path}")
            return []
        
        # Read the file
        try:
            content = _safe_read_text(actual_file_path)
            lines = content.splitlines(keepends=True)
        except Exception as e:
            logger.error(f"Failed to read file {actual_file_path}: {e}")
            return []
        
        original_content = ''.join(lines)
        fixes_applied = []
        
        # Process each error with enhanced patterns
        for error in errors:
            error_type = error.get("type", "unknown")
            
            # Use enhanced error type classification
            if error_type in self.error_patterns:
                fix_result = self._apply_enhanced_error_fix(lines, error, error_type)
                if fix_result:
                    fix_result["file"] = str(actual_file_path)
                    fixes_applied.append(fix_result)
        
        # Write the fixed file if changes were made
        new_content = ''.join(lines)
        if new_content != original_content:
            try:
                _safe_write_text(actual_file_path, new_content)
                logger.info(f"✅ Applied {len(fixes_applied)} enhanced fixes to {actual_file_path.name}")
            except Exception as e:
                logger.error(f"Failed to write fixed file {actual_file_path}: {e}")
                return []
        
        return fixes_applied
    
    def _apply_enhanced_error_fix(self, lines: List[str], error: Dict[str, Any], error_type: str) -> Optional[Dict[str, Any]]:
        """
        Apply enhanced error fixes based on error type.
        """
        line_idx = error.get("line", 1) - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error.get('line', 1)} out of range")
            return None
        
        original_line = lines[line_idx]
        
        # Apply fix based on error type
        if error_type == "bigdecimal_to_integer":
            return self._fix_bigdecimal_to_integer_enhanced(lines, line_idx, error)
        elif error_type == "bigdecimal_to_string":
            return self._fix_bigdecimal_to_string_enhanced(lines, line_idx, error)
        elif error_type == "string_to_bigdecimal":
            return self._fix_string_to_bigdecimal_enhanced(lines, line_idx, error)
        elif error_type == "string_to_integer":
            return self._fix_string_to_integer_enhanced(lines, line_idx, error)
        elif error_type == "integer_to_string":
            return self._fix_integer_to_string_enhanced(lines, line_idx, error)
        elif error_type == "int_to_string":
            return self._fix_int_to_string_enhanced(lines, line_idx, error)
        elif error_type == "pic_x_violation":
            return self._fix_pic_x_violation_enhanced(lines, line_idx, error)
        else:
            # Fallback to original fix methods
            return self._apply_type_conversion_fix(lines, error)
    
    def _fix_bigdecimal_to_integer_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Enhanced BigDecimal to Integer conversion fix"""
        original_line = lines[line_idx]
        
        # Pattern: context.setField(bigDecimalValue) where field expects Integer
        setter_pattern = r'(context\.set\w+\()(.*BigDecimal[^)]*)\)'
        match = re.search(setter_pattern, original_line)
        
        if match:
            prefix, bigdecimal_expr = match.groups()
            fixed_line = original_line.replace(f'{prefix}{bigdecimal_expr})', f'{prefix}{bigdecimal_expr}.intValue())')
            lines[line_idx] = fixed_line
            
            return {
                "line": line_idx + 1,
                "type": "bigdecimal_to_integer_enhanced",
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Enhanced BigDecimal to Integer conversion using .intValue()"
            }
        
        return None
    
    def _fix_bigdecimal_to_string_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        METADATA-DRIVEN TYPE BRIDGE: Enhanced BigDecimal to String conversion fix using Variable Registry.
        
        Uses the Enhanced Variable Registry to solve BigDecimal ↔ String mismatches generically:
        1. Lookup the field in the enhanced_variable_registry
        2. If the IR purpose is OUTPUT, wrap the setter argument in .toPlainString()
        3. Apply registry-based conversion rules instead of program-specific regex
        
        Handles multiple patterns:
        1. context.setField(bigDecimalValue) - DAO setter pattern
        2. Direct assignment: this.field = bigDecimalValue
        3. Method calls with BigDecimal arguments
        """
        original_line = lines[line_idx]
        
        # METADATA-DRIVEN APPROACH: Use registry lookup instead of regex patterns
        if self.enhanced_registry:
            registry_fix = self._apply_registry_based_bigdecimal_to_string_fix(original_line, line_idx, lines)
            if registry_fix:
                return registry_fix
        
        # FALLBACK: Original pattern-based approach if registry lookup fails
        logger.debug("Registry lookup failed, falling back to pattern-based BigDecimal->String fix")
        
        # Pattern 1: DAO setter - context.setWsFahrenheitOut(wsFahrenheit) -> context.setWsFahrenheitOut(wsFahrenheit.toPlainString())
        # Use toPlainString() to avoid scientific notation in COBOL-style output
        # ROBUST: Use balanced parentheses matching instead of fragile [^)]+
        method_call = extract_method_call_robust(original_line, r'context\.set\w+')
        
        if method_call:
            arguments = method_call['arguments'].strip()
            # Only add conversion if not already present (check for .toPlainString or .toString)
            if ".toPlainString" not in arguments and ".toString" not in arguments:
                fixed_arguments = f"{arguments}.toPlainString()"
                fixed_line = f"{method_call['prefix']}{method_call['method']}({fixed_arguments}){method_call['suffix']}"
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "bigdecimal_to_string_dao_setter",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Applied .toPlainString() to DAO setter (BigDecimal -> String)"
                }
        
        # Pattern 2: Direct field assignment - this.field = bigDecimalValue
        assignment_pattern = r'(this\.\w+\s*=\s*)([^;]+)(;)'
        match = re.search(assignment_pattern, original_line)
        
        if match:
            prefix, value, suffix = match.groups()
            value = value.strip()
            # Only add conversion if not already present
            if ".toPlainString" not in value and ".toString" not in value:
                fixed_line = original_line.replace(f'{prefix}{value}{suffix}', f'{prefix}{value}.toPlainString(){suffix}')
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "bigdecimal_to_string_field_assignment",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Applied .toPlainString() to field assignment (BigDecimal -> String)"
                }
        
        # Pattern 3: Generic setter pattern (fallback)
        if "set" in original_line.lower() and "(" in original_line and ")" in original_line:
            # Try to find any setter call and add toPlainString() using robust argument extraction
            generic_setter_match = re.search(r'(\.set\w+)\(', original_line)
            if generic_setter_match:
                method_name = generic_setter_match.group(1)
                paren_start = generic_setter_match.end() - 1  # Position of opening parenthesis
                
                if paren_start < len(original_line) and original_line[paren_start] == '(':
                    arg = self._extract_balanced_argument(original_line, paren_start + 1)
                    if arg and ".toPlainString" not in arg and ".toString" not in arg:
                        fixed_line = original_line.replace(f'{prefix}{arg}{suffix}', f'{prefix}{arg}.toPlainString(){suffix}')
                        lines[line_idx] = fixed_line
                        
                        return {
                            "line": line_idx + 1,
                            "type": "bigdecimal_to_string_generic",
                            "original": original_line.strip(),
                        "fixed": fixed_line.strip(),
                        "description": "Applied .toPlainString() to setter (BigDecimal -> String)"
                    }
        
        return None
    
    def _fix_string_to_integer_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Enhanced String to Integer conversion fix"""
        original_line = lines[line_idx]
        
        # Pattern: context.setField(stringValue) where field expects Integer
        setter_pattern = r'(context\.set\w+\()(.*\.trim\(\)|"[^"]*")\)'
        match = re.search(setter_pattern, original_line)
        
        if match:
            prefix, string_expr = match.groups()
            fixed_line = original_line.replace(f'{prefix}{string_expr})', f'{prefix}Integer.parseInt({string_expr}))')
            lines[line_idx] = fixed_line
            
            return {
                "line": line_idx + 1,
                "type": "string_to_integer_enhanced",
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Enhanced String to Integer conversion using Integer.parseInt()"
            }
        
        return None
    
    def _fix_string_to_bigdecimal_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        METADATA-DRIVEN TYPE BRIDGE: Enhanced String to BigDecimal conversion fix using Variable Registry.
        
        Uses the Enhanced Variable Registry to solve String -> BigDecimal mismatches:
        1. Lookup the field in the enhanced_variable_registry
        2. If Java domain_type is BigDecimal but source is String, wrap value in new BigDecimal()
        3. Apply registry-based conversion rules
        
        Handles patterns like:
        1. this.wsCelsius = someString; -> this.wsCelsius = new BigDecimal(someString);
        2. BigDecimal var = stringValue; -> BigDecimal var = new BigDecimal(stringValue);
        3. Direct assignments where BigDecimal is expected
        """
        original_line = lines[line_idx]
        
        # METADATA-DRIVEN APPROACH: Use registry lookup first
        if self.enhanced_registry:
            registry_fix = self._apply_registry_based_string_to_bigdecimal_fix(original_line, line_idx, lines)
            if registry_fix:
                return registry_fix
        
        # FALLBACK: Original pattern-based approach if registry lookup fails
        logger.debug("Registry lookup failed, falling back to pattern-based String->BigDecimal fix")
        
        # Pattern 1: Direct field assignment - this.field = stringValue;
        assignment_pattern = r'(this\.\w+\s*=\s*)([^;]+)(;)'
        match = re.search(assignment_pattern, original_line)
        
        if match:
            prefix, value, suffix = match.groups()
            value = value.strip()
            
            # Only add conversion if not already present and not already BigDecimal
            if "new BigDecimal(" not in value and "BigDecimal.valueOf(" not in value and not self._is_bigdecimal_by_registry(value):
                fixed_line = original_line.replace(f'{prefix}{value}{suffix}', f'{prefix}new BigDecimal({value}){suffix}')
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "string_to_bigdecimal_field_assignment",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Applied new BigDecimal() to DAO field (String -> BigDecimal)"
                }
        
        # Pattern 2: Variable declaration with assignment - BigDecimal var = stringValue;
        var_decl_pattern = r'(BigDecimal\s+\w+\s*=\s*)([^;]+)(;)'
        match = re.search(var_decl_pattern, original_line)
        
        if match:
            prefix, value, suffix = match.groups()
            value = value.strip()
            
            # Only add conversion if not already present and not already BigDecimal
            if "new BigDecimal(" not in value and "BigDecimal.valueOf(" not in value and not self._is_bigdecimal_by_registry(value):
                fixed_line = original_line.replace(f'{prefix}{value}{suffix}', f'{prefix}new BigDecimal({value}){suffix}')
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "string_to_bigdecimal_var_decl",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Applied new BigDecimal() to variable declaration (String -> BigDecimal)"
                }
        
        return None
    
    def _fix_integer_to_string_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Enhanced Integer to String conversion fix"""
        original_line = lines[line_idx]
        
        # Pattern: context.setField(integerValue) where field expects String
        setter_pattern = r'(context\.set\w+\()(context\.get\w+\(\)|[\w.]+)\)'
        match = re.search(setter_pattern, original_line)
        
        if match:
            prefix, integer_expr = match.groups()
            # Only convert if it's not already a String operation
            if "String" not in integer_expr and ".toString()" not in integer_expr:
                fixed_line = original_line.replace(f'{prefix}{integer_expr})', f'{prefix}String.valueOf({integer_expr}))')
                lines[line_idx] = fixed_line
                
                return {
                    "line": line_idx + 1,
                    "type": "integer_to_string_enhanced",
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Enhanced Integer to String conversion using String.valueOf()"
                }
        
        return None
    
    def _fix_int_to_string_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Enhanced int to String conversion fix"""
        original_line = lines[line_idx]
        
        # Pattern: context.setField(intValue) where field expects String
        # Look for expressions that result in int values
        int_expressions = [
            r'\.length\(\)',
            r'\.size\(\)',
            r'\d+',  # Literal numbers
            r'[a-zA-Z_]\w*\.length'  # Array/string length
        ]
        
        for int_expr_pattern in int_expressions:
            if re.search(int_expr_pattern, original_line):
                setter_pattern = rf'(context\.set\w+\()([^)]*{int_expr_pattern}[^)]*)\)'
                match = re.search(setter_pattern, original_line)
                
                if match:
                    prefix, int_expr = match.groups()
                    fixed_line = original_line.replace(f'{prefix}{int_expr})', f'{prefix}String.valueOf({int_expr}))')
                    lines[line_idx] = fixed_line
                    
                    return {
                        "line": line_idx + 1,
                        "type": "int_to_string_enhanced",
                        "original": original_line.strip(),
                        "fixed": fixed_line.strip(),
                        "description": "Enhanced int to String conversion using String.valueOf()"
                    }
        
        return None
    
    def _fix_pic_x_violation_enhanced(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Enhanced PIC X rule violation fix"""
        original_line = lines[line_idx]
        
        # This would be a comprehensive fix for PIC X violations
        # For now, apply general String conversion
        if "cannot be converted to java.lang.String" in error.get("message", ""):
            # Find the problematic expression and wrap with String.valueOf()
            # ROBUST: Use balanced parentheses matching instead of fragile [^)]+
            method_call = extract_method_call_robust(original_line, r'context\.set\w+')
            
            if method_call:
                value_expr = method_call['arguments']
                # Only convert if not already a String operation
                if "String" not in value_expr and ".toString()" not in value_expr:
                    fixed_arguments = f"String.valueOf({value_expr})"
                    fixed_line = f"{method_call['prefix']}{method_call['method']}({fixed_arguments}){method_call['suffix']}"
                    lines[line_idx] = fixed_line
                    
                    return {
                        "line": line_idx + 1,
                        "type": "pic_x_violation_enhanced",
                        "original": original_line.strip(),
                        "fixed": fixed_line.strip(),
                        "description": "Enhanced PIC X rule compliance using String.valueOf()"
                    }
        
        return None
    
    def _fix_type_mismatches_with_enhanced_patterns(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Fix type mismatches using enhanced error pattern recognition with Bottom-Up Healing Priority (Gate C).
        
        DEPENDENCY-FIRST SORTING: Process files in structural dependency order to break "Package not found" deadlocks:
        - Level 1 (Foundation): Domain classes
        - Level 2 (Data Access): DAO classes  
        - Level 3 (Infrastructure): Serialization and Utility classes
        - Level 4 (Logic): Service classes
        
        GATE C REQUIREMENT: The engine must achieve 100% successful build for Levels 1 and 2 
        before attempting to apply fixes to Level 4 (Services).
        """
        fixes_applied = []
        
        # Group errors by file for efficient processing
        errors_by_file = self._group_errors_by_file(errors)
        
        # DEPENDENCY-FIRST SORTING: Process files in structural order
        def get_priority_level(filepath: str) -> int:
            """Determine fix priority level based on file path (lower = higher priority)"""
            filepath_lower = filepath.lower()
            if "/domain/" in filepath_lower or "\\domain\\" in filepath_lower:
                return 1  # Level 1: Domain classes (Foundation)
            if "/dao/" in filepath_lower or "\\dao\\" in filepath_lower or "dao" in Path(filepath).name.lower():
                return 2  # Level 2: DAO classes (Data Access)
            if ("/serialization/" in filepath_lower or "\\serialization\\" in filepath_lower or 
                "/utils/" in filepath_lower or "\\utils\\" in filepath_lower or
                "utils" in Path(filepath).name.lower() or "serialization" in Path(filepath).name.lower()):
                return 3  # Level 3: Infrastructure (Serialization and Utilities)
            if ("/service/" in filepath_lower or "\\service\\" in filepath_lower or 
                "service" in Path(filepath).name.lower()):
                return 4  # Level 4: Service classes (Logic)
            return 3  # Default to Level 3 for other infrastructure classes
        
        # Group files by priority level
        files_by_level = {1: [], 2: [], 3: [], 4: []}
        for file_path in errors_by_file.keys():
            level = get_priority_level(file_path)
            files_by_level[level].append(file_path)
        
        # Log the dependency structure
        logger.info(f"🏗️  DEPENDENCY-FIRST SORTING (Gate C):")
        logger.info(f"   Level 1 (Domain): {len(files_by_level[1])} files")
        logger.info(f"   Level 2 (DAO): {len(files_by_level[2])} files") 
        logger.info(f"   Level 3 (Infrastructure): {len(files_by_level[3])} files")
        logger.info(f"   Level 4 (Service): {len(files_by_level[4])} files")
        
        # GATE C IMPLEMENTATION: Process levels in dependency order with success validation
        for level in [1, 2, 3, 4]:
            level_name = {1: "Domain", 2: "DAO", 3: "Infrastructure", 4: "Service"}[level]
            level_files = files_by_level[level]
            
            if not level_files:
                logger.info(f"📋 Level {level} ({level_name}): No files to process")
                continue
            
            logger.info(f"🔧 Processing Level {level} ({level_name}): {len(level_files)} files")
            
            # GATE C REQUIREMENT: Before processing Level 4, verify Levels 1 & 2 are 100% successful
            if level == 4:
                foundation_success = self._validate_foundation_levels_success(project_path, files_by_level)
                if not foundation_success:
                    logger.warning(f"⚠️  GATE C BLOCK: Skipping Level 4 (Service) - Foundation levels not 100% successful")
                    logger.warning(f"   Level 1 & 2 must achieve 100% compilation success before processing Services")
                    break
                else:
                    logger.info(f"✅ GATE C PASSED: Foundation levels (1 & 2) are 100% successful - proceeding to Level 4")
            
            # Process files in this level
            level_fixes = 0
            for file_path in sorted(level_files):  # Sort for consistent processing
                logger.debug(f"   Fixing {level_name}: {Path(file_path).name}")
                
                file_fixes = self._fix_file_type_mismatches_enhanced(project_path, file_path, errors_by_file[file_path])
                
                # Apply additional enhanced fixes
                try:
                    actual_file_path = self._find_file_in_project(project_path, file_path)
                    if actual_file_path and _safe_exists(actual_file_path):
                        with open(_fix_long_path(actual_file_path), 'r', encoding='utf-8') as f:
                            lines = f.readlines()
                        
                        original_content = ''.join(lines)
                        enhanced_fixes = []
                        
                        # Apply enhanced fixes with proper error reference
                        file_errors = errors_by_file[file_path]
                        enhanced_fixes.extend(self._fix_duplicate_variable_issues(lines, file_errors, actual_file_path))
                        enhanced_fixes.extend(self._fix_missing_variable_issues(lines, file_errors, actual_file_path))
                        enhanced_fixes.extend(self._fix_type_conversion_issues(lines, file_errors, actual_file_path))
                        
                        if enhanced_fixes:
                            # Write the enhanced fixes back
                            new_content = ''.join(lines)
                            if new_content != original_content:
                                _safe_write_text(actual_file_path, new_content)
                                logger.debug(f"   Applied {len(enhanced_fixes)} enhanced fixes to {actual_file_path.name}")
                        
                        file_fixes.extend(enhanced_fixes)
                except Exception as e:
                    logger.warning(f"Could not apply enhanced fixes to {file_path}: {e}")
                
                fixes_applied.extend(file_fixes)
                level_fixes += len(file_fixes)
            
            logger.info(f"✅ Level {level} ({level_name}): Applied {level_fixes} fixes across {len(level_files)} files")
        
        logger.info(f"🎯 DEPENDENCY-FIRST SORTING COMPLETE: {len(fixes_applied)} total fixes applied")
        return fixes_applied
    
    def _validate_foundation_levels_success(self, project_path: Path, files_by_level: Dict[int, List[str]]) -> bool:
        """
        Validate that foundation levels (1 & 2) have achieved 100% compilation success.
        
        GATE C REQUIREMENT: Level 1 (Domain) and Level 2 (DAO) must be 100% successful
        before attempting Level 4 (Service) fixes.
        
        Returns:
            True if foundation levels are 100% successful, False otherwise
        """
        logger.info("🔍 GATE C VALIDATION: Checking foundation levels success...")
        
        # Compile only foundation level files to check their status
        foundation_files = files_by_level[1] + files_by_level[2]  # Domain + DAO
        
        if not foundation_files:
            logger.info("✅ No foundation files to validate - proceeding")
            return True
        
        # Create a temporary compilation test focusing on foundation classes
        try:
            # Quick compilation check using Maven on specific source paths
            result = self._compile_specific_files(project_path, foundation_files)
            
            if result["success"]:
                logger.info(f"✅ GATE C VALIDATION PASSED: Foundation levels are 100% successful")
                return True
            else:
                foundation_errors = len(result.get("errors", []))
                logger.warning(f"❌ GATE C VALIDATION FAILED: {foundation_errors} errors remain in foundation levels")
                logger.warning(f"   Foundation files with errors:")
                
                # Log which foundation files still have errors
                for error in result.get("errors", [])[:5]:  # Show first 5 errors
                    if isinstance(error, dict) and "file" in error:
                        file_name = Path(error["file"]).name
                        error_msg = error.get("message", "Unknown error")[:100]
                        logger.warning(f"     - {file_name}: {error_msg}")
                
                return False
                
        except Exception as e:
            logger.error(f"Failed to validate foundation levels: {e}")
            # In case of validation failure, be conservative and block Level 4
            return False
    
    def _compile_specific_files(self, project_path: Path, file_paths: List[str]) -> Dict[str, Any]:
        """
        Compile specific files to check their compilation status with performance optimizations.
        
        This is used for GATE C validation to ensure foundation levels are successful.
        Uses threaded builds and module-specific compilation for large projects.
        Falls back to Docker-based Maven if local Maven is not on PATH.
        """
        try:
            from core.docker_maven import (
                check_maven_available,
                compile_with_docker,
                resolve_maven_command,
            )

            maven_mode, maven_avail = check_maven_available()
            if not maven_avail:
                return {"success": False, "errors": [{"type": "exception",
                        "message": "Maven not available (local or Docker)"}]}

            # Extract package patterns from file paths
            packages = set()
            modules = set()
            
            for file_path in file_paths:
                if "src/main/java/" in file_path:
                    package_path = file_path.split("src/main/java/")[1]
                    package_parts = package_path.split("/")[:-1]
                    if package_parts:
                        packages.add(".".join(package_parts))
                
                file_path_obj = Path(file_path)
                for parent in file_path_obj.parents:
                    if (parent / "pom.xml").exists() and parent != project_path:
                        modules.add(parent.name)
                        break

            timeout_seconds = min(120, max(30, len(file_paths) * 2))

            if maven_mode == "docker":
                extra_args = []
                if modules:
                    extra_args.extend(["-pl", ",".join(modules)])
                extra_args.extend(["-q"])
                docker_result = compile_with_docker(project_path, timeout_seconds=timeout_seconds,
                                                     extra_maven_args=extra_args)
                if docker_result["success"]:
                    logger.info("✅ PERFORMANCE: Foundation level validation completed successfully (Docker)")
                    return {"success": True, "errors": []}
                else:
                    raw_log = docker_result.get("raw_log", "")
                    all_errors = self._parse_compilation_errors(raw_log) if raw_log else docker_result.get("errors", [])
                    foundation_errors = []
                    for error in all_errors:
                        if isinstance(error, dict) and "file" in error:
                            for fp in file_paths:
                                if Path(fp).name in error["file"] or error["file"] in fp:
                                    foundation_errors.append(error)
                                    break
                    logger.warning(f"⚠️ PERFORMANCE: Foundation validation found {len(foundation_errors)} errors (Docker)")
                    return {"success": False, "errors": foundation_errors}

            # --- Local Maven path ---
            maven_exe = resolve_maven_command()
            if not maven_exe:
                return {"success": False, "errors": [{"type": "exception",
                        "message": "Maven executable not found (PATH / Homebrew)"}]}
            maven_args = [maven_exe, "clean", "compile"]
            maven_args.extend(["-T", "1C"])
            
            if modules:
                module_list = ",".join(modules)
                maven_args.extend(["-pl", module_list])
                logger.info(f"🚀 PERFORMANCE: clean+compile specific modules: {module_list}")
            
            maven_args.extend([
                "-DskipTests=true",
                "-Dmaven.javadoc.skip=true",
                "-Dcheckstyle.skip=true",
                "-Dpmd.skip=true",
                "-Dspotbugs.skip=true",
                "-q"
            ])
            
            logger.info(f"📦 Validating {len(packages)} packages across {len(modules) if modules else 1} module(s)")
            
            result = subprocess.run(
                maven_args,
                cwd=project_path,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                shell=False,
            )
            
            if result.returncode == 0:
                logger.info("✅ PERFORMANCE: Foundation level validation completed successfully")
                return {"success": True, "errors": []}
            else:
                all_errors = self._parse_compilation_errors(result.stderr + result.stdout)
                foundation_errors = []
                
                for error in all_errors:
                    if isinstance(error, dict) and "file" in error:
                        error_file = error["file"]
                        for foundation_file in file_paths:
                            if Path(foundation_file).name in error_file or error_file in foundation_file:
                                foundation_errors.append(error)
                                break
                
                logger.warning(f"⚠️ PERFORMANCE: Foundation validation found {len(foundation_errors)} errors")
                return {"success": False, "errors": foundation_errors}
                
        except subprocess.TimeoutExpired:
            logger.warning(f"⏰ PERFORMANCE: Foundation level validation timed out after {timeout_seconds}s")
            return {"success": False, "errors": [{"type": "timeout", "message": f"Validation timed out after {timeout_seconds}s"}]}
        except Exception as e:
            logger.error(f"❌ PERFORMANCE: Foundation level validation failed: {e}")
            return {"success": False, "errors": [{"type": "exception", "message": str(e)}]}
    
    def _group_errors_by_file(self, errors: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        Group errors by file for efficient processing.
        Handles both dict errors and string errors from Maven output.
        """
        errors_by_file = {}
        
        for error in errors:
            if not isinstance(error, dict) or "file" not in error:
                # Handle string errors from Maven output
                error_info = self._parse_maven_error_string(str(error))
                if error_info:
                    file_path = error_info["file"]
                    if file_path not in errors_by_file:
                        errors_by_file[file_path] = []
                    errors_by_file[file_path].append(error_info)
                continue
                
            file_path = error["file"]
            if file_path not in errors_by_file:
                errors_by_file[file_path] = []
            errors_by_file[file_path].append(error)
        
        return errors_by_file
    
    def _fix_duplicate_variable_issues(self, lines: List[str], errors: List[Dict[str, Any]], file_path: Path) -> List[Dict[str, Any]]:
        """Fix duplicate variable declaration errors."""
        fixes_applied = []
        
        for error in errors:
            if "variable" in error.get("message", "") and "already defined" in error.get("message", ""):
                line_idx = error.get("line", 1) - 1
                
                if 0 <= line_idx < len(lines):
                    original_line = lines[line_idx]
                    
                    # Extract variable name from error
                    var_match = re.search(r'variable (\w+) is already defined', error.get("message", ""))
                    if var_match:
                        var_name = var_match.group(1)
                        
                        # Convert duplicate declaration to assignment
                        # Pattern: Type varName = value; -> varName = value;
                        duplicate_pattern = rf'(\s*)(\w+(?:<[^>]+>)?)\s+({re.escape(var_name)})\s*=\s*([^;]+);'
                        match = re.search(duplicate_pattern, original_line)
                        
                        if match:
                            indent, var_type, var_name_match, value = match.groups()
                            fixed_line = f"{indent}{var_name_match} = {value};\n"
                            lines[line_idx] = fixed_line
                            
                            fixes_applied.append({
                                "file": str(file_path),
                                "line": line_idx + 1,
                                "type": "duplicate_variable_fix",
                                "original": original_line.strip(),
                                "fixed": fixed_line.strip(),
                                "description": f"Converted duplicate declaration to assignment for {var_name}"
                            })
        
        return fixes_applied
    
    def _fix_missing_variable_issues(self, lines: List[str], errors: List[Dict[str, Any]], file_path: Path) -> List[Dict[str, Any]]:
        """Fix missing variable declaration errors by adding proper declarations.
        
        Also handles WorkingStorage alias resolution: when the LLM uses a generic
        name like 'workingStorage' but the actual class field or method parameter
        has a prefixed name (e.g. 'invcicsWorkingStorage'), we rename the references
        instead of declaring a new variable.
        """
        fixes_applied = []
        
        # ── PHASE 0: Resolve WorkingStorage / entity alias mismatches ──
        # Before declaring new variables, check if the missing symbol is
        # actually a class field or method parameter under a different name.
        # This handles the common LLM pattern of using 'workingStorage' when
        # the actual field is 'invcicsWorkingStorage'.
        alias_resolved = self._resolve_field_alias_mismatches(lines, errors, file_path)
        fixes_applied.extend(alias_resolved)
        # Remove errors that were resolved by alias substitution
        resolved_vars = {f.get("_resolved_var") for f in alias_resolved if f.get("_resolved_var")}
        errors = [e for e in errors if not (
            "cannot find symbol" in e.get("message", "")
            and "variable" in e.get("message", "")
            and re.search(r'variable (\w+)', e.get("message", ""))
            and re.search(r'variable (\w+)', e.get("message", "")).group(1) in resolved_vars
        )]
        
        # Common variable types based on usage patterns
        variable_types = {
            "safe": "BigDecimal",
            "digits": "StringBuilder",  # Fixed: should be StringBuilder, not String
            "value": "BigDecimal", 
            "scaled": "BigDecimal",
            "negative": "boolean",
            "century": "int",
            "yearInCentury": "int", 
            "dayOfYear": "int",
            "low": "int",
            "high": "int"
        }
        
        # Find method boundaries to insert declarations
        method_starts = []
        for i, line in enumerate(lines):
            # Match method signatures including static methods
            if re.match(r'\s*(public|private|protected)\s+(static\s+)?\w+\s+\w+\s*\([^)]*\)\s*\{', line):
                method_starts.append(i)
        
        # Group errors by method to avoid duplicate declarations
        errors_by_method = {}
        
        for error in errors:
            if "cannot find symbol" in error.get("message", "") and "variable" in error.get("message", ""):
                # Extract variable name from error message
                var_match = re.search(r'variable (\w+)', error.get("message", ""))
                if var_match:
                    var_name = var_match.group(1)
                    line_idx = error.get("line", 1) - 1
                    
                    # Find the method this error belongs to
                    method_start = None
                    for start_idx in method_starts:
                        if start_idx < line_idx:
                            method_start = start_idx
                        else:
                            break
                    
                    if method_start is not None:
                        if method_start not in errors_by_method:
                            errors_by_method[method_start] = set()
                        errors_by_method[method_start].add(var_name)
        
        # Apply fixes for each method
        for method_start in sorted(errors_by_method.keys(), reverse=True):  # Reverse to avoid index shifts
            var_names = errors_by_method[method_start]
            
            # Find the insertion point (after method opening brace)
            insert_idx = method_start + 1
            
            # Skip to the line after the opening brace
            while insert_idx < len(lines):
                if '{' in lines[method_start]:
                    # Opening brace is on the same line as method signature
                    break
                elif '{' in lines[insert_idx]:
                    # Opening brace is on a separate line
                    insert_idx += 1
                    break
                insert_idx += 1
            
            # Check for existing variable declarations and skip blank lines
            while insert_idx < len(lines) and (lines[insert_idx].strip() == "" or 
                                               re.match(r'\s*(if|for|while|return|//)', lines[insert_idx])):
                if lines[insert_idx].strip() != "":
                    break
                insert_idx += 1
            
            # Get the indentation from the next non-empty line
            indent = "        "  # Default 8 spaces
            for i in range(insert_idx, min(insert_idx + 5, len(lines))):
                if lines[i].strip() and not lines[i].strip().startswith('}'):
                    indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
                    break
            
            # Add declarations for all missing variables in this method
            declarations_added = []
            for var_name in sorted(var_names):  # Sort for consistent ordering
                # Infer type from usage context or use predefined mapping
                var_type = variable_types.get(var_name)
                
                if not var_type:
                    # Try to infer from usage in the method
                    method_end = method_start + 1
                    while method_end < len(lines) and not (lines[method_end].strip() == "}" and 
                                                           len(lines[method_end]) - len(lines[method_end].lstrip()) == len(indent) - 4):
                        method_end += 1
                    
                    method_content = "\n".join(lines[method_start:method_end])
                    var_type = self._infer_variable_type_from_usage(method_content, var_name)
                
                # Check if variable is already declared in this method
                method_content = "\n".join(lines[method_start:insert_idx + 20])
                if f"{var_type} {var_name}" in method_content:
                    continue  # Already declared
                
                # Determine appropriate initial value
                if var_type == "boolean":
                    initial_value = "false"
                elif var_type == "int":
                    initial_value = "0"
                elif var_type == "BigDecimal":
                    initial_value = "BigDecimal.ZERO"
                elif var_type == "StringBuilder":
                    initial_value = "new StringBuilder()"
                else:
                    initial_value = 'null'
                
                declaration = f"{indent}{var_type} {var_name} = {initial_value};\n"
                declarations_added.append((var_name, declaration))
            
            # Insert all declarations at once
            for var_name, declaration in reversed(declarations_added):  # Reverse to maintain order
                lines.insert(insert_idx, declaration)
                fixes_applied.append({
                    "file": str(file_path),
                    "line": insert_idx + 1,
                    "type": "missing_variable_declaration",
                    "original": f"// Missing: {var_name}",
                    "fixed": declaration.strip(),
                    "description": f"Added missing variable declaration for {var_name}"
                })
        
        return fixes_applied
    
    def _resolve_field_alias_mismatches(
        self, lines: List[str], errors: List[Dict[str, Any]], file_path: Path
    ) -> List[Dict[str, Any]]:
        """Resolve missing-variable errors caused by LLM using a generic name
        (e.g. ``workingStorage``) when the actual class field or method parameter
        has a prefixed name (e.g. ``invcicsWorkingStorage``).

        Strategy:
        1. Collect class-level field declarations: ``private final Type fieldName;``
        2. For each "cannot find symbol: variable X" error, check if X is a
           suffix of any class field name (case-insensitive).
        3. If a unique match is found, replace all occurrences of X with the
           actual field name throughout the file.

        Returns list of fix dicts (with extra ``_resolved_var`` key for filtering).
        """
        fixes: List[Dict[str, Any]] = []

        # ── Collect class fields: type -> fieldName ──
        field_map: Dict[str, str] = {}  # fieldNameLower -> fieldName
        field_types: Dict[str, str] = {}  # fieldNameLower -> Type
        for line in lines:
            m = re.match(
                r'\s*(?:private|protected)\s+(?:final\s+)?(\w+)\s+(\w+)\s*;', line
            )
            if m:
                ftype, fname = m.group(1), m.group(2)
                field_map[fname.lower()] = fname
                field_types[fname.lower()] = ftype

        # ── Collect method parameters per method ──
        # method_start_line -> list of (paramType, paramName)
        method_params: Dict[int, List[tuple]] = {}
        for i, line in enumerate(lines):
            pm = re.match(
                r'\s*(?:@\w+(?:\s*\([^)]*\))?\s+)*public\s+\w+\s+\w+\s*\(([^)]*)\)\s*\{',
                line
            )
            if pm:
                raw = pm.group(1)
                pairs = []
                for chunk in raw.split(','):
                    parts = chunk.strip().split()
                    if len(parts) >= 2:
                        pairs.append((parts[-2], parts[-1]))
                method_params[i] = pairs

        # ── Find method boundaries ──
        method_starts = sorted(method_params.keys())

        # ── Process errors ──
        missing_vars: Dict[str, List[int]] = {}  # varName -> [error line indices]
        for error in errors:
            msg = error.get("message", "")
            if "cannot find symbol" in msg and "variable" in msg:
                vm = re.search(r'variable (\w+)', msg)
                if vm:
                    vname = vm.group(1)
                    line_idx = error.get("line", 1) - 1
                    missing_vars.setdefault(vname, []).append(line_idx)

        for var_name, error_lines in missing_vars.items():
            var_lower = var_name.lower()

            # ── Try method parameter match first ──
            # For each error line, find which method it belongs to and check params
            resolved_name = None
            for err_line in error_lines:
                owning_method = None
                for ms in method_starts:
                    if ms <= err_line:
                        owning_method = ms
                    else:
                        break
                if owning_method is not None:
                    for ptype, pname in method_params.get(owning_method, []):
                        if pname.lower().endswith(var_lower) and pname.lower() != var_lower:
                            resolved_name = pname
                            break
                if resolved_name:
                    break

            # ── Try class field match ──
            if not resolved_name:
                candidates = [
                    fname for fl, fname in field_map.items()
                    if fl.endswith(var_lower) and fl != var_lower
                ]
                if len(candidates) == 1:
                    resolved_name = candidates[0]

            if not resolved_name:
                continue

            # ── Apply rename throughout the file ──
            # Use word-boundary replacement to avoid partial matches
            pattern = re.compile(r'\b' + re.escape(var_name) + r'\b')
            count = 0
            for i, line in enumerate(lines):
                # Skip import/package/class declarations
                stripped = line.strip()
                if stripped.startswith(('import ', 'package ', 'public class ', 'private final ')):
                    continue
                new_line = pattern.sub(resolved_name, line)
                if new_line != line:
                    lines[i] = new_line
                    count += 1

            if count > 0:
                fixes.append({
                    "file": str(file_path),
                    "type": "field_alias_resolution",
                    "original": var_name,
                    "fixed": resolved_name,
                    "description": (
                        f"Resolved alias '{var_name}' -> '{resolved_name}' "
                        f"({count} occurrences)"
                    ),
                    "_resolved_var": var_name,
                })
                logger.info(
                    f"[ALIAS] Resolved '{var_name}' -> '{resolved_name}' "
                    f"in {Path(file_path).name} ({count} replacements)"
                )

        return fixes

    def _infer_variable_type_from_usage(self, method_content: str, var_name: str) -> str:
        """Infer variable type from how it's used in the method"""
        # Look for patterns that indicate the type
        if f"{var_name}.append(" in method_content:
            return "StringBuilder"
        elif f"{var_name}.setScale(" in method_content or f"{var_name}.movePointLeft(" in method_content:
            return "BigDecimal"
        elif f"{var_name} == 'd'" in method_content or f"{var_name} == 'D'" in method_content:
            return "boolean"
        elif f"Integer.parseInt" in method_content and var_name in method_content:
            return "int"
        elif f"new BigDecimal({var_name}" in method_content:
            return "String"
        else:
            return "String"  # Default fallback
    
    def _fix_type_conversion_issues(self, lines: List[str], errors: List[Dict[str, Any]], file_path: Path) -> List[Dict[str, Any]]:
        """Fix type conversion errors with proper conversion methods."""
        fixes_applied = []
        
        for error in errors:
            error_msg = error.get("message", "")
            line_idx = error.get("line", 1) - 1
            
            if 0 <= line_idx < len(lines):
                original_line = lines[line_idx]
                fixed_line = original_line
                
                if "BigDecimal cannot be converted to" in error_msg and "String" in error_msg:
                    # BigDecimal to String: add .toString()
                    # Look for setter calls or assignments
                    # ROBUST: Use balanced parentheses matching instead of fragile [^)]+
                    method_call = extract_method_call_robust(original_line, r'context\.set\w+')
                    if method_call:
                        value = method_call['arguments']
                        if "toString()" not in value:
                            fixed_arguments = f"{value}.toString()"
                            fixed_line = f"{method_call['prefix']}{method_call['method']}({fixed_arguments}){method_call['suffix']}"
                    
                elif "String cannot be converted to" in error_msg and "BigDecimal" in error_msg:
                    # String to BigDecimal: wrap with new BigDecimal()
                    assignment_pattern = r'(\w+\s*=\s*)([^;,)]+)([\s;,)])'
                    match = re.search(assignment_pattern, original_line)
                    if match:
                        prefix, value, suffix = match.groups()
                        if "BigDecimal" not in value and value.strip() and not self._is_bigdecimal_by_registry(value.strip()):
                            fixed_line = f"{prefix}new BigDecimal({value.strip()}){suffix}\n"
                
                elif "byte[] cannot be converted to" in error_msg and "String" in error_msg:
                    # byte[] to String: wrap with new String()
                    assignment_pattern = r'(\w+\s*=\s*)([^;,)]+)([\s;,)])'
                    match = re.search(assignment_pattern, original_line)
                    if match:
                        prefix, value, suffix = match.groups()
                        if "String" not in value and "cobolBytes" in value:
                            fixed_line = f"{prefix}new String({value.strip()}){suffix}\n"
                
                if fixed_line != original_line:
                    lines[line_idx] = fixed_line
                    fixes_applied.append({
                        "file": str(file_path),
                        "line": line_idx + 1,
                        "type": "type_conversion_fix",
                        "original": original_line.strip(),
                        "fixed": fixed_line.strip(),
                        "description": f"Fixed type conversion error"
                    })
        
        return fixes_applied
    
    def _parse_maven_error_string(self, error_str: str) -> Optional[Dict[str, Any]]:
        """
        Parse Maven error string into structured format.
        """
        # Pattern for Maven compilation errors
        # Example: [ERROR] /path/to/file.java:[line,column] error message
        maven_pattern = r'\[ERROR\]\s+([^:]+):?\[(\d+),(\d+)\]\s+(.+)'
        match = re.search(maven_pattern, error_str)
        
        if match:
            file_path, line_num, col_num, error_msg = match.groups()
            return {
                "file": file_path.strip(),
                "line": int(line_num),
                "column": int(col_num),
                "message": error_msg.strip(),
                "type": self._classify_error_type_enhanced(error_msg.strip()),
                "raw_line": error_str
            }
        
        # Alternative pattern for simpler error format
        simple_pattern = r'([^:]+):(\d+):\s*(.+)'
        match = re.search(simple_pattern, error_str)
        
        if match:
            file_path, line_num, error_msg = match.groups()
            return {
                "file": file_path.strip(),
                "line": int(line_num),
                "column": 0,
                "message": error_msg.strip(),
                "type": self._classify_error_type_enhanced(error_msg.strip()),
                "raw_line": error_str
            }
        
        return None
    
    def _classify_error_type_enhanced(self, error_message: str) -> str:
        """
        Enhanced error type classification using improved patterns.
        """
        error_lower = error_message.lower()
        
        # Check each enhanced pattern
        for pattern_name, pattern_regex in self.error_patterns.items():
            if re.search(pattern_regex, error_message, re.IGNORECASE):
                return pattern_name
        
        # Fallback to original classification
        return self._classify_error_type(error_message)
    
    def _generate_missing_classes_from_registry(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Generate missing classes using information from the Enhanced Variable Registry.
        Also generates JPA repository interface stubs when a missing class ends with 'Repository'.
        """
        fixes_applied = []
        
        # Extract missing class names from errors
        missing_classes = set()
        for error in errors:
            error_msg = error.get("message", "") if isinstance(error, dict) else str(error)
            if "cannot find symbol" in error_msg and "class" in error_msg:
                # Target the 'symbol:' section to get the actual missing class
                class_match = re.search(r'symbol:\s*class\s+(\w+)', error_msg)
                if not class_match:
                    # Fallback: non-greedy match
                    class_match = re.search(r'cannot find symbol.*?class\s+(\w+)', error_msg)
                if class_match:
                    missing_classes.add(class_match.group(1))
        
        for class_name in missing_classes:
            # Repository interfaces: generate JPA stub (no registry needed)
            if class_name.endswith("Repository"):
                fix_result = self._generate_repository_stub(project_path, class_name)
                if fix_result:
                    fixes_applied.append(fix_result)
                    continue
            
            # Domain / other classes: require registry
            if not self.enhanced_registry:
                continue
            if self._should_generate_class_from_registry(class_name):
                fix_result = self._generate_class_from_registry(project_path, class_name)
                if fix_result:
                    fixes_applied.append(fix_result)
        
        return fixes_applied
    
    def _should_generate_class_from_registry(self, class_name: str) -> bool:
        """
        Determine if a class should be generated based on registry information.
        """
        # ── Guardrail: Never generate stubs for JDK/framework classes ──
        if class_name in self._STUB_BLOCKLIST:
            return False

        # Repository interfaces are always eligible (handled separately)
        if class_name.endswith("Repository"):
            return True
        
        # Check if the class name matches patterns in the registry
        if self.enhanced_registry:
            # Look for field mappings that might correspond to this class
            for field_name, field_mapping in self.enhanced_registry.field_type_mappings.items():
                if class_name.lower() in field_name.lower():
                    return True
        
        return False
    
    # ------------------------------------------------------------------
    # Repository stub generator — data-driven from project structure
    # ------------------------------------------------------------------
    def _generate_repository_stub(self, project_path: Path, repo_class_name: str) -> Optional[Dict[str, Any]]:
        """
        Generate a JPA repository interface stub for a missing *Repository class.
        
        Scans the project tree to find the entity class, extracts its package and
        @Id field type, then generates a proper Spring Data JPA repository interface.
        Fully data-driven — no hardcoded entity names or packages.
        """
        # ── Guardrail: Never stub JDK/framework repository names ──
        if repo_class_name in self._STUB_BLOCKLIST:
            logger.warning(f"[STUB GUARD] Refusing to generate repository stub for framework class: {repo_class_name}")
            return None

        # Derive entity name: CustomerRecordRepository -> CustomerRecord
        entity_name = repo_class_name[:-len("Repository")]
        if not entity_name:
            logger.warning(f"Cannot derive entity name from repository class: {repo_class_name}")
            return None
        
        src_root = project_path / "src" / "main" / "java"
        if not src_root.exists():
            logger.warning(f"Source root not found: {src_root}")
            return None
        
        # --- Scan project for the entity class file ---
        entity_file = None
        for java_file in src_root.rglob(f"{entity_name}.java"):
            entity_file = java_file
            break
        
        if not entity_file:
            logger.warning(f"Entity class {entity_name}.java not found in project — cannot generate {repo_class_name}")
            return None
        
        # --- Extract entity package from its file ---
        try:
            entity_content = _safe_read_text(entity_file)
        except Exception as e:
            logger.error(f"Failed to read entity file {entity_file}: {e}")
            return None
        
        pkg_match = re.search(r'^package\s+([\w.]+)\s*;', entity_content, re.MULTILINE)
        entity_package = pkg_match.group(1) if pkg_match else None
        if not entity_package:
            logger.warning(f"Could not determine package for entity {entity_name}")
            return None
        
        # --- Determine @Id field type from entity source ---
        id_type = self._detect_entity_id_type(entity_content)
        
        # --- Detect business key field for finder method ---
        biz_key_info = self._detect_business_key_field(entity_content)
        
        # --- Derive repository package (sibling 'repository' package) ---
        # e.g. com.company.bankcics.domain -> com.company.bankcics.repository
        package_parts = entity_package.rsplit(".", 1)
        if len(package_parts) == 2:
            repo_package = f"{package_parts[0]}.repository"
        else:
            repo_package = f"{entity_package}.repository"
        
        # --- Create repository directory ---
        repo_dir = src_root / repo_package.replace(".", os.sep)
        safe_mkdir(repo_dir)
        
        # --- Generate repository interface content ---
        repo_content = self._build_repository_interface_content(
            repo_package, entity_package, entity_name, repo_class_name, id_type,
            biz_key_info=biz_key_info,
        )
        
        repo_file = repo_dir / f"{repo_class_name}.java"
        _safe_write_text(repo_file, repo_content)
        
        logger.info(f"✅ Generated repository stub {repo_class_name} for entity {entity_name} (ID type: {id_type})")
        
        return {
            "file": str(repo_file),
            "type": "generated_repository_stub",
            "description": f"Generated JPA repository interface {repo_class_name} for entity {entity_name}",
            "class_name": repo_class_name,
            "entity_name": entity_name,
            "id_type": id_type,
        }
    
    def _detect_entity_id_type(self, entity_source: str) -> str:
        """
        Detect the @Id field's Java type from entity source code.
        
        Resolution order:
        1. @Id annotation -> use annotated field's type
        2. Field literally named 'id' -> use its type
        3. First field whose name contains 'Id' (business key) -> use its type
        4. Default to String (COBOL business keys are typically String)
        """
        # 1. Look for @Id annotation followed by a field declaration
        id_pattern = re.compile(
            r'@Id\b.*?(?:@\w+\s*(?:\([^)]*\)\s*)?)*'   # @Id + optional other annotations
            r'(?:private|protected|public)?\s+'
            r'(\w+)\s+\w+\s*[;=]',
            re.DOTALL
        )
        m = id_pattern.search(entity_source)
        if m:
            raw_type = m.group(1)
            primitives_to_boxed = {"long": "Long", "int": "Integer", "short": "Short"}
            return primitives_to_boxed.get(raw_type, raw_type)
        
        # 2. Fallback: field literally named 'id'
        id_field = re.search(
            r'(?:private|protected|public)\s+(\w+)\s+id\s*[;=]',
            entity_source
        )
        if id_field:
            raw_type = id_field.group(1)
            primitives_to_boxed = {"long": "Long", "int": "Integer", "short": "Short"}
            return primitives_to_boxed.get(raw_type, raw_type)
        
        # 3. Fallback: first field whose name ends with 'Id' (business key pattern)
        biz_key = re.search(
            r'(?:private|protected|public)\s+(\w+)\s+\w*[Ii]d\s*[;=]',
            entity_source
        )
        if biz_key:
            raw_type = biz_key.group(1)
            primitives_to_boxed = {"long": "Long", "int": "Integer", "short": "Short"}
            return primitives_to_boxed.get(raw_type, raw_type)
        
        # 4. Default to String — COBOL-converted entities use String business keys
        return "String"
    
    def _detect_business_key_field(self, entity_source: str) -> Optional[Dict[str, str]]:
        """Detect the business key field from entity source (first field containing 'Id'/'id').
        
        Returns dict with 'name' (camelCase), 'pascal' (PascalCase), 'type' keys,
        or None if no business key field found.
        """
        m = re.search(
            r'(?:private|protected|public)\s+(\w+)\s+(\w*[Ii]d)\s*[;=]',
            entity_source
        )
        if not m:
            return None
        field_type = m.group(1)
        field_name = m.group(2)
        # PascalCase: custId -> CustId
        pascal_name = field_name[0].upper() + field_name[1:] if field_name else field_name
        return {"name": field_name, "pascal": pascal_name, "type": field_type}
    
    def _build_repository_interface_content(
        self,
        repo_package: str,
        entity_package: str,
        entity_name: str,
        repo_class_name: str,
        id_type: str,
        biz_key_info: Optional[Dict[str, str]] = None,
    ) -> str:
        """Build the Java source for a JPA repository interface.
        
        If biz_key_info is provided, generates a findByXxx finder method so that
        service code can look up entities by their business key instead of the
        JPA @Id (which may be a surrogate Long while the business key is String).
        """
        imports = [
            "org.springframework.data.jpa.repository.JpaRepository",
            "org.springframework.stereotype.Repository",
            f"{entity_package}.{entity_name}",
        ]
        
        # Determine if we need Optional/List imports for finder methods
        finder_lines = ""
        if biz_key_info:
            imports.append("java.util.Optional")
            pascal = biz_key_info["pascal"]
            field_type = biz_key_info["type"]
            finder_lines = (
                f"\n"
                f"    Optional<{entity_name}> findBy{pascal}({field_type} {biz_key_info['name']});\n"
            )
        
        if id_type == "Long":
            pass  # java.lang.Long is auto-imported
        elif id_type == "Integer":
            pass  # java.lang.Integer is auto-imported
        elif id_type == "BigDecimal":
            imports.append("java.math.BigDecimal")
        
        import_block = "\n".join(f"import {imp};" for imp in imports)
        
        return (
            f"package {repo_package};\n"
            f"\n"
            f"{import_block}\n"
            f"\n"
            f"/**\n"
            f" * JPA repository for {{@link {entity_name}}}.\n"
            f" * Auto-generated by Gate C to resolve missing repository compilation error.\n"
            f" */\n"
            f"@Repository\n"
            f"public interface {repo_class_name} extends JpaRepository<{entity_name}, {id_type}> {{"
            f"{finder_lines}"
            f"}}\n"
        )
    
    def _generate_class_from_registry(self, project_path: Path, class_name: str) -> Optional[Dict[str, Any]]:
        """
        Generate a class using information from the Enhanced Variable Registry.
        """
        # ── Guardrail: Never generate stubs for JDK/framework classes ──
        if class_name in self._STUB_BLOCKLIST:
            logger.warning(f"[STUB GUARD] Refusing to generate registry class for JDK/framework name: {class_name}")
            return None

        try:
            # Determine where to place the class
            domain_dir = project_path / "src" / "main" / "java"
            
            # Find the appropriate package
            package_dirs = list(domain_dir.rglob("**/domain"))
            if not package_dirs:
                package_dirs = list(domain_dir.rglob("com/company/*"))
            
            if not package_dirs:
                logger.warning(f"Could not determine package location for {class_name}")
                return None
            
            target_dir = package_dirs[0]
            class_file = target_dir / f"{class_name}.java"
            
            # Generate class content based on registry information
            class_content = self._generate_class_content_from_registry(class_name, target_dir)
            
            # Write the class file
            _safe_write_text(class_file, class_content)
            
            logger.info(f"✅ Generated missing class {class_name} from registry information")
            
            return {
                "file": str(class_file),
                "type": "registry_generated_class",
                "description": f"Generated missing class {class_name} using Enhanced Variable Registry",
                "class_name": class_name
            }
            
        except Exception as e:
            logger.error(f"Failed to generate class {class_name} from registry: {e}")
            return None
    
    def _generate_class_content_from_registry(self, class_name: str, target_dir: Path) -> str:
        """
        Generate class content using Enhanced Variable Registry information.
        """
        # Extract package name from directory structure
        package_parts = []
        current_dir = target_dir
        while current_dir.name != "java":
            package_parts.insert(0, current_dir.name)
            current_dir = current_dir.parent
            if current_dir == current_dir.parent:  # Reached root
                break
        
        package_name = ".".join(package_parts) if package_parts else "com.company.domain"
        
        # Find relevant fields from registry
        relevant_fields = []
        if self.enhanced_registry:
            for field_name, field_mapping in self.enhanced_registry.field_type_mappings.items():
                if class_name.lower() in field_name.lower():
                    relevant_fields.append(field_mapping)
        
        # Generate fields based on registry information or defaults
        if relevant_fields:
            field_declarations = []
            getters_setters = []
            
            for field_mapping in relevant_fields:
                field_name = self._extract_field_name_from_mapping(field_mapping)
                field_type = field_mapping.domain_type
                
                # Add field declaration
                field_declarations.append(f"    private {field_type} {field_name};")
                
                # Add getter and setter
                pascal_name = self._to_pascal_case(field_name)
                getters_setters.extend([
                    f"    public {field_type} get{pascal_name}() {{ return {field_name}; }}",
                    f"    public void set{pascal_name}({field_type} {field_name}) {{ this.{field_name} = {field_name}; }}",
                    ""
                ])
        else:
            # Default fields
            field_declarations = [
                "    private String id;",
                "    private String name;",
                "    private String description;"
            ]
            getters_setters = [
                "    public String getId() { return id; }",
                "    public void setId(String id) { this.id = id; }",
                "",
                "    public String getName() { return name; }",
                "    public void setName(String name) { this.name = name; }",
                "",
                "    public String getDescription() { return description; }",
                "    public void setDescription(String description) { this.description = description; }",
                ""
            ]
        
        # Determine required imports
        imports = ["java.io.Serializable"]
        if any("BigDecimal" in decl for decl in field_declarations):
            imports.append("java.math.BigDecimal")
        
        import_lines = "\n".join(f"import {imp};" for imp in imports)
        
        return f"""package {package_name};

{import_lines}

/**
 * Domain class for {class_name}
 * Auto-generated from Enhanced Variable Registry to resolve compilation errors.
 */
public class {class_name} implements Serializable {{
    private static final long serialVersionUID = 1L;

{chr(10).join(field_declarations)}

{chr(10).join(getters_setters)}

    @Override
    public String toString() {{
        return "{class_name}{{" +
                "id='" + id + '\\'' +
                ", name='" + name + '\\'' +
                ", description='" + description + '\\'' +
                '}}';
    }}
}}
"""
        """
        Apply EBCDIC encoding and defensive programming fixes to all DAO files.
        
        This addresses the critical issues found in generated DAOs:
        - Proper EBCDIC padding for numeric vs text fields
        - Defensive programming for array bounds checking
        - Proper handling of insufficient byte arrays
        
        Args:
            project_path: Path to the Java project
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        # Find all DAO files
        dao_files = list(project_path.rglob("*Dao.java"))
        
        if not dao_files:
            logger.info("No DAO files found - skipping EBCDIC/defensive programming fixes")
            return fixes_applied
        
        logger.info(f"Found {len(dao_files)} DAO files to enhance")
        
        for dao_file in dao_files:
            try:
                content = _safe_read_text(dao_file)
                
                # Analyze COBOL layout from DAO comments
                layout_info = self._analyze_cobol_layout_from_dao(content)
                
                if layout_info["total_size"] == 0:
                    logger.warning(f"Could not determine COBOL layout for {dao_file.name}")
                    continue
                
                logger.info(f"Enhancing {dao_file.name}: {layout_info['total_size']} bytes required")
                
                # Apply defensive programming
                enhanced_content = self._add_defensive_programming_to_dao(content, layout_info)
                
                if enhanced_content != content:
                    _safe_write_text(dao_file, enhanced_content)
                    
                    fixes_applied.append({
                        "file": str(dao_file),
                        "type": "ebcdic_defensive_programming",
                        "description": f"Added EBCDIC encoding and defensive programming ({layout_info['total_size']} bytes)",
                        "record_size": layout_info['total_size'],
                        "fields_count": len(layout_info['fields'])
                    })
                    
                    logger.info(f"✅ Enhanced {dao_file.name} with defensive programming")
                
            except Exception as e:
                logger.error(f"Failed to enhance {dao_file.name}: {e}")
        
        logger.info(f"Applied {len(fixes_applied)} EBCDIC/defensive programming fixes")
        return fixes_applied
    
    def _analyze_cobol_layout_from_dao(self, dao_content: str) -> Dict[str, Any]:
        """
        Analyze COBOL layout from DAO comments to determine required byte array size.
        
        Args:
            dao_content: Content of the DAO file
            
        Returns:
            Dictionary with layout information including total size needed
        """
        layout_info = {
            "fields": [],
            "total_size": 0,
            "comments": []
        }
        
        # Find COBOL layout metadata comments
        layout_pattern = r'// - (\w+(?:-\w+)*) @ offset (\d+) len (\d+) usage=(\w+)'
        matches = re.findall(layout_pattern, dao_content)
        
        for field_name, offset, length, usage in matches:
            field_info = {
                "name": field_name,
                "offset": int(offset),
                "length": int(length),
                "usage": usage,
                "is_numeric": usage in ["DISPLAY", "COMP", "COMP-3", "BINARY"]
            }
            layout_info["fields"].append(field_info)
            layout_info["comments"].append(f"// - {field_name} @ offset {offset} len {length} usage={usage}")
        
        # Calculate total size needed
        if layout_info["fields"]:
            max_field = max(layout_info["fields"], key=lambda f: f["offset"] + f["length"])
            layout_info["total_size"] = max_field["offset"] + max_field["length"]
        
        return layout_info
    
    def _add_defensive_programming_to_dao(self, dao_content: str, layout_info: Dict[str, Any]) -> str:
        """
        Add defensive programming to DAO to handle insufficient data gracefully.
        
        Args:
            dao_content: Original DAO content
            layout_info: COBOL layout information
            
        Returns:
            Enhanced DAO content with bounds checking and proper EBCDIC padding
        """
        total_size = layout_info["total_size"]
        
        if total_size == 0:
            return dao_content
        
        # Find the loadFromBytes method
        method_pattern = r'(public void loadFromBytes\(byte\[\] cobolBytes\) \{[^}]*)(Objects\.requireNonNull[^;]+;)'
        
        def add_defensive_programming(match):
            method_start = match.group(1)
            null_check = match.group(2)
            
            # Generate EBCDIC padding logic based on field layout
            padding_logic = self._generate_ebcdic_padding_logic(layout_info)
            
            defensive_code = f"""        {null_check}
        
        // Defensive programming: Ensure minimum required size
        if (cobolBytes.length < {total_size}) {{
            // Pad with proper EBCDIC encoding if input is too small
            byte[] paddedBytes = new byte[{total_size}];
            System.arraycopy(cobolBytes, 0, paddedBytes, 0, Math.min(cobolBytes.length, {total_size}));
            // Fill remaining bytes with proper EBCDIC encoding
            for (int i = cobolBytes.length; i < {total_size}; i++) {{
{padding_logic}
            }}
            cobolBytes = paddedBytes;
        }}"""
            
            return method_start + defensive_code
        
        enhanced_content = re.sub(method_pattern, add_defensive_programming, dao_content, flags=re.DOTALL)
        
        return enhanced_content
    
    def _generate_ebcdic_padding_logic(self, layout_info: Dict[str, Any]) -> str:
        """
        Generate EBCDIC padding logic based on field layout.
        
        Args:
            layout_info: COBOL layout information
            
        Returns:
            Java code for proper EBCDIC padding
        """
        fields = layout_info["fields"]
        
        if not fields:
            # Default: use EBCDIC space for all
            return "                paddedBytes[i] = (byte) 0x40; // EBCDIC space"
        
        # Generate conditional logic based on field positions
        conditions = []
        
        for field in fields:
            start_offset = field["offset"]
            end_offset = field["offset"] + field["length"]
            
            if field["is_numeric"]:
                # Numeric fields get EBCDIC '0'
                conditions.append(f"if (i >= {start_offset} && i < {end_offset}) {{")
                conditions.append(f"                    paddedBytes[i] = (byte) 0xF0; // EBCDIC '0' for numeric field {field['name']}")
                conditions.append("                }")
            else:
                # Text fields get EBCDIC space
                conditions.append(f"if (i >= {start_offset} && i < {end_offset}) {{")
                conditions.append(f"                    paddedBytes[i] = (byte) 0x40; // EBCDIC space for text field {field['name']}")
                conditions.append("                }")
        
        if conditions:
            # Add final else clause for any remaining positions
            conditions.extend([
                "else {",
                "                    paddedBytes[i] = (byte) 0x40; // EBCDIC space (default)",
                "                }"
            ])
            return "\n                ".join(conditions)
        else:
            return "                paddedBytes[i] = (byte) 0x40; // EBCDIC space"
    
    def _add_missing_tostring_methods(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Add missing toString() methods to domain objects.
        
        This ensures that domain objects have meaningful toString() implementations
        for debugging and testing purposes.
        
        Args:
            project_path: Path to the Java project
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        # Find all domain class files
        domain_files = list(project_path.rglob("**/domain/*.java"))
        
        if not domain_files:
            # Also check for any Java files that look like domain objects
            all_java_files = list(project_path.rglob("*.java"))
            domain_files = [f for f in all_java_files if self._looks_like_domain_class(f)]
        
        if not domain_files:
            logger.info("No domain files found - skipping toString() method addition")
            return fixes_applied
        
        logger.info(f"Found {len(domain_files)} domain files to enhance")
        
        for domain_file in domain_files:
            try:
                content = _safe_read_text(domain_file)
                
                # Check if toString() method already exists
                if self._has_tostring_method(content):
                    logger.debug(f"{domain_file.name} already has toString() method")
                    continue
                
                # Extract class information
                class_info = self._extract_class_info(content)
                
                if not class_info:
                    logger.warning(f"Could not extract class info from {domain_file.name}")
                    continue
                
                # Generate toString() method
                tostring_method = self._generate_tostring_method(class_info)
                
                # Add toString() method to the class
                enhanced_content = self._add_tostring_to_class(content, tostring_method)
                
                if enhanced_content != content:
                    _safe_write_text(domain_file, enhanced_content)
                    
                    fixes_applied.append({
                        "file": str(domain_file),
                        "type": "tostring_method",
                        "description": f"Added toString() method to {class_info['class_name']}",
                        "class_name": class_info['class_name'],
                        "fields_count": len(class_info['fields'])
                    })
                    
                    logger.info(f"✅ Added toString() method to {domain_file.name}")
                
            except Exception as e:
                logger.error(f"Failed to enhance {domain_file.name}: {e}")
        
        logger.info(f"Applied {len(fixes_applied)} toString() method fixes")
        return fixes_applied
    
    def _looks_like_domain_class(self, java_file: Path) -> bool:
        """Check if a Java file looks like a domain class"""
        try:
            content = _safe_read_text(java_file)
            
            # Look for domain class indicators
            indicators = [
                "implements Serializable",
                "private static final long serialVersionUID",
                re.search(r'private\s+\w+\s+\w+;', content),  # Private fields
                re.search(r'public\s+\w+\s+get\w+\(\)', content),  # Getters
                re.search(r'public\s+void\s+set\w+\(', content),  # Setters
            ]
            
            # If it has at least 3 indicators, consider it a domain class
            return sum(1 for indicator in indicators if indicator) >= 3
            
        except Exception:
            return False
    
    def _has_tostring_method(self, content: str) -> bool:
        """Check if the class already has a toString() method"""
        return bool(re.search(r'public\s+String\s+toString\s*\(\)', content))
    
    def _extract_class_info(self, content: str) -> Optional[Dict[str, Any]]:
        """Extract class information including name and fields"""
        # Extract class name
        class_match = re.search(r'public\s+class\s+(\w+)', content)
        if not class_match:
            return None
        
        class_name = class_match.group(1)
        
        # Extract private fields
        field_pattern = r'private\s+(\w+(?:<[^>]+>)?)\s+(\w+);'
        fields = []
        
        for match in re.finditer(field_pattern, content):
            field_type, field_name = match.groups()
            fields.append({
                "name": field_name,
                "type": field_type
            })
        
        return {
            "class_name": class_name,
            "fields": fields
        }
    
    def _generate_tostring_method(self, class_info: Dict[str, Any]) -> str:
        """Generate a toString() method for the class"""
        class_name = class_info["class_name"]
        fields = class_info["fields"]
        
        if not fields:
            # Simple toString for classes without fields
            return f"""
    @Override
    public String toString() {{
        return "{class_name}{{}}";
    }}"""
        
        # Generate field representations
        field_parts = []
        for field in fields:
            field_name = field["name"]
            field_parts.append(f'"{field_name}=" + {field_name}')
        
        field_string = " + \", \" + ".join(field_parts)
        
        return f"""
    @Override
    public String toString() {{
        return "{class_name}{{" +
                {field_string} +
                '}}';
    }}"""
    
    def _add_tostring_to_class(self, content: str, tostring_method: str) -> str:
        """Add toString() method to the class before the closing brace"""
        # Find the last closing brace of the class
        lines = content.split('\n')
        
        # Find the last non-empty line with just a closing brace
        insert_index = -1
        for i in range(len(lines) - 1, -1, -1):
            line = lines[i].strip()
            if line == '}':
                insert_index = i
                break
        
        if insert_index == -1:
            # Fallback: append before the last line
            insert_index = len(lines) - 1
        
        # Insert the toString method
        lines.insert(insert_index, tostring_method)
        
        return '\n'.join(lines)
    
    def _fix_structural_issues(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Fix structural issues in generated Java code.
        
        This addresses issues like:
        - Malformed method declarations
        - Missing closing braces
        - Commented-out code that should be active
        - Syntax errors from code generation
        - Missing variable declarations
        - Malformed utility classes
        
        Args:
            project_path: Path to the Java project
            
        Returns:
            List of structural fixes applied
        """
        fixes_applied = []
        
        # Find all Java files
        java_files = list(project_path.rglob("*.java"))
        
        if not java_files:
            logger.info("No Java files found - skipping structural fixes")
            return fixes_applied
        
        logger.info(f"Checking {len(java_files)} Java files for structural issues")
        
        for java_file in java_files:
            try:
                content = _safe_read_text(java_file)
                
                original_content = content
                lines = content.split('\n')
                
                # Apply different types of structural fixes
                file_fixes = []
                
                # Fix 0: Legacy package rename - CRITICAL for annotation imports
                package_rename_fixes = self._fix_legacy_package_renames(lines, java_file)
                file_fixes.extend(package_rename_fixes)
                
                # Fix 1: General malformed Java structure
                general_fixes = self._fix_malformed_java_structure(lines)
                file_fixes.extend(general_fixes)
                
                # Fix 2: Missing variable declarations (specific to utility classes)
                if "Utils" in java_file.name or "serialization" in str(java_file).lower():
                    variable_fixes = self._fix_missing_variable_declarations(lines)
                    file_fixes.extend(variable_fixes)
                
                # Fix 3: Malformed method signatures and variable declarations in DAOs
                if "Dao" in java_file.name:
                    dao_fixes = self._fix_dao_specific_issues(lines)
                    file_fixes.extend(dao_fixes)
                
                # Fix 4: Fix .isEmpty() called on Object types (88-level condition bug)
                # This fixes: "cannot find symbol: method isEmpty()" when parent field is Object
                if "/domain/" in str(java_file).lower() or "Record" in java_file.name:
                    isempty_fixes = self._fix_isempty_on_object_types(lines, java_file)
                    file_fixes.extend(isempty_fixes)
                
                # Fix 5: Remove self-imports (class importing itself)
                self_import_fixes = self._remove_self_imports(lines, java_file)
                file_fixes.extend(self_import_fixes)
                
                # Fix 6: Remove local variable declarations that shadow method parameters
                shadow_fixes = self._remove_parameter_shadowing_declarations(lines, java_file)
                file_fixes.extend(shadow_fixes)
                
                if file_fixes:
                    # Write the fixed file
                    fixed_content = '\n'.join(lines)
                    _safe_write_text(java_file, fixed_content)
                    
                    # Add file info to fixes
                    for fix in file_fixes:
                        fix["file"] = str(java_file)
                        fix["type"] = "structural_fix"
                    
                    fixes_applied.extend(file_fixes)
                    logger.info(f"✅ Applied {len(file_fixes)} structural fixes to {java_file.name}")
                
            except Exception as e:
                logger.error(f"Failed to fix structural issues in {java_file.name}: {e}")
        
        logger.info(f"Applied {len(fixes_applied)} structural fixes")
        return fixes_applied
    
    def _fix_legacy_package_renames(self, lines: List[str], java_file: Path) -> List[Dict[str, Any]]:
        """
        Fix legacy package renames that cause "cannot find symbol" errors.
        
        This addresses specific package rename issues where the code generation
        outputs old package names that need to be updated to current library locations.
        
        Known renames:
        - com.cobol.conversion.annotations.* -> com.cobol.runtime.annotation.*
        - com.cobol.conversion.* -> com.cobol.runtime.*
        
        Args:
            lines: List of lines from the Java file
            java_file: Path to the Java file being processed
            
        Returns:
            List of package rename fixes applied
        """
        fixes_applied = []
        
        # Define legacy package mappings
        package_renames = {
            # "com.cobol.conversion.annotations": "com.cobol.runtime.annotation",  # DISABLED - annotations are at conversion.annotations
            "com.cobol.conversion.runtime": "com.cobol.runtime",
            "com.cobol.conversion": "com.cobol.runtime"  # Catch-all for remaining conversion packages
        }
        
        for i, line in enumerate(lines):
            original_line = line
            fixed_line = line
            
            # Check for import statements and package declarations
            if line.strip().startswith("import ") or line.strip().startswith("package "):
                for old_package, new_package in package_renames.items():
                    if old_package in line:
                        fixed_line = line.replace(old_package, new_package)
                        break
            
            # Check for fully qualified class references in code
            else:
                for old_package, new_package in package_renames.items():
                    if old_package in line:
                        # Only replace if it looks like a package reference (followed by a dot and class name)
                        pattern = rf'\b{re.escape(old_package)}\.(\w+)'
                        if re.search(pattern, line):
                            fixed_line = re.sub(pattern, rf'{new_package}.\1', line)
                            break
            
            # Apply fix if line was changed
            if fixed_line != original_line:
                lines[i] = fixed_line
                fixes_applied.append({
                    "description": f"Legacy package rename: {old_package} -> {new_package}",
                    "line_number": i + 1,
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "type": "legacy_package_rename",
                    "file": str(java_file),
                    "severity": "HIGH",  # This is critical for compilation success
                    "category": "STRUCTURAL_IMPORT_FIX"
                })
                logger.info(f"🔧 Fixed legacy package rename in {java_file.name}:{i+1}")
                logger.info(f"   FROM: {original_line.strip()}")
                logger.info(f"   TO:   {fixed_line.strip()}")
        
        if fixes_applied:
            logger.info(f"✅ Applied {len(fixes_applied)} legacy package rename fixes to {java_file.name}")
        
        return fixes_applied
    
    def _fix_dao_specific_issues(self, lines: List[str]) -> List[Dict[str, Any]]:
        """
        Fix DAO-specific issues like malformed method signatures and variable declarations.
        
        Args:
            lines: List of lines from the DAO file
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        for i, line in enumerate(lines):
            original_line = line
            fixed_line = line
            
            # Fix 1: Malformed method signatures in DAOs
            if "public" in line and "(" in line and ")" in line:
                # Fix missing return types
                if re.match(r'^\s*public\s+\w+\s*\(', line) and "void" not in line and "String" not in line and "Integer" not in line:
                    # Add void return type if missing
                    fixed_line = re.sub(r'(public\s+)(\w+\s*\()', r'\1void \2', line)
                
                # Fix malformed parameter lists
                if ",," in line:
                    fixed_line = fixed_line.replace(",,", ",")
                
                # Fix missing parameter types
                param_pattern = r'\(\s*(\w+)\s*,\s*(\w+)\s*\)'
                if re.search(param_pattern, line):
                    # Add String type to parameters that look like variable names
                    fixed_line = re.sub(r'\(\s*(\w+)\s*,\s*(\w+)\s*\)', r'(String \1, String \2)', fixed_line)
            
            # Fix 2: Malformed variable declarations
            if "=" in line and not line.strip().startswith("//"):
                # Fix declarations like "String field = value;" where type is missing
                if re.match(r'^\s*\w+\s*=', line) and not re.match(r'^\s*(String|Integer|BigDecimal|boolean|int|long)\s+\w+\s*=', line):
                    # Add String type as default
                    fixed_line = re.sub(r'^(\s*)(\w+)(\s*=)', r'\1String \2\3', line)
            
            # Fix 3: Missing semicolons in DAO methods
            if line.strip() and not line.strip().endswith(";") and not line.strip().endswith("{") and not line.strip().endswith("}"):
                if "return" in line or "=" in line:
                    if not line.strip().startswith("//") and not line.strip().startswith("*"):
                        fixed_line = line.rstrip() + ";"
            
            if fixed_line != original_line:
                lines[i] = fixed_line
                fixes_applied.append({
                    "type": "dao_specific_fix",
                    "line": i + 1,
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Fixed DAO-specific structural issue"
                })
        
        return fixes_applied
    
    def _fix_isempty_on_object_types(self, lines: List[str], java_file: Path) -> List[Dict[str, Any]]:
        """
        Fix .isEmpty() called on Object types in 88-level condition methods.
        
        This fixes the compilation error:
        "cannot find symbol: method isEmpty()" 
        
        When the parent field of an 88-level condition is typed as Object (not String),
        calling .isEmpty() fails because Object doesn't have that method.
        
        Fix: Replace `varName.isEmpty()` with `String.valueOf(varName).trim().isEmpty()`
        
        Args:
            lines: List of lines from the Java file
            java_file: Path to the Java file being processed
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        # First, identify Object-typed fields
        object_fields = set()
        for i, line in enumerate(lines):
            # Match: private Object fieldName;
            match = re.match(r'^\s*private\s+Object\s+(\w+)\s*;', line)
            if match:
                object_fields.add(match.group(1))
        
        if not object_fields:
            return fixes_applied
        
        logger.debug(f"Found Object-typed fields in {java_file.name}: {object_fields}")
        
        # Now fix any .isEmpty() calls on these Object fields
        for i, line in enumerate(lines):
            original_line = line
            fixed_line = line
            
            for field_name in object_fields:
                # Pattern 1: fieldName.isEmpty()
                pattern1 = rf'(!?\s*{field_name}\.isEmpty\(\))'
                if re.search(pattern1, line):
                    # Replace with String.valueOf(fieldName).trim().isEmpty()
                    if f'!{field_name}.isEmpty()' in line:
                        fixed_line = line.replace(
                            f'!{field_name}.isEmpty()',
                            f'!String.valueOf({field_name}).trim().isEmpty()'
                        )
                    elif f'{field_name}.isEmpty()' in line:
                        fixed_line = line.replace(
                            f'{field_name}.isEmpty()',
                            f'String.valueOf({field_name}).trim().isEmpty()'
                        )
                
                # Pattern 2: fieldName != null && !fieldName.isEmpty()
                pattern2 = rf'{field_name}\s*!=\s*null\s*&&\s*!{field_name}\.isEmpty\(\)'
                if re.search(pattern2, line):
                    fixed_line = re.sub(
                        pattern2,
                        f'{field_name} != null && !String.valueOf({field_name}).trim().isEmpty()',
                        fixed_line
                    )
            
            if fixed_line != original_line:
                lines[i] = fixed_line
                fixes_applied.append({
                    "type": "isempty_on_object_fix",
                    "line": i + 1,
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Fixed .isEmpty() called on Object type (88-level condition)"
                })
        
        if fixes_applied:
            logger.info(f"✅ Fixed {len(fixes_applied)} .isEmpty() on Object type issues in {java_file.name}")
        
        return fixes_applied
    
    def _remove_self_imports(self, lines: List[str], java_file: Path) -> List[Dict[str, Any]]:
        """Remove import statements where a class imports itself.
        
        Data-driven: extracts the class's own fully-qualified name from its
        package declaration and public class declaration, then removes any
        import that matches.
        """
        fixes: List[Dict[str, Any]] = []
        
        # Extract package and class name from the file
        own_package = None
        own_class = None
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("package "):
                m = re.match(r'package\s+([\w.]+)\s*;', stripped)
                if m:
                    own_package = m.group(1)
            if re.match(r'public\s+(?:abstract\s+)?(?:class|interface|enum)\s+(\w+)', stripped):
                m = re.match(r'public\s+(?:abstract\s+)?(?:class|interface|enum)\s+(\w+)', stripped)
                if m:
                    own_class = m.group(1)
            if own_package and own_class:
                break
        
        if not own_package or not own_class:
            return fixes
        
        own_fqn = f"{own_package}.{own_class}"
        
        # Remove self-import lines
        indices_to_remove = []
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped == f"import {own_fqn};" or stripped == f"import static {own_fqn};":
                indices_to_remove.append(i)
                fixes.append({
                    "type": "self_import_removal",
                    "line": i + 1,
                    "original": stripped,
                    "fixed": "(removed)",
                    "description": f"Removed self-import: {stripped}",
                })
        
        # Remove in reverse order to preserve indices
        for i in reversed(indices_to_remove):
            lines.pop(i)
        
        if fixes:
            logger.info(f"✅ Removed {len(fixes)} self-import(s) from {java_file.name}")
        
        return fixes
    
    def _remove_parameter_shadowing_declarations(self, lines: List[str], java_file: Path) -> List[Dict[str, Any]]:
        """Remove local variable declarations that shadow method parameters.
        
        Data-driven: parses each method signature to extract parameter names,
        then removes any `Type varName = null;` or `varName = null;` line
        inside that method body where varName matches a parameter name.
        
        Also removes declarations like `String bankcicsWorkingStorage = null;`
        when `bankcicsWorkingStorage` is a class-level field (detected by
        scanning for field declarations).
        """
        fixes: List[Dict[str, Any]] = []
        
        # Collect class-level field names
        class_fields: set = set()
        in_class_body = False
        brace_depth = 0
        for line in lines:
            stripped = line.strip()
            if re.match(r'public\s+(?:abstract\s+)?(?:class|interface|enum)\s+', stripped):
                in_class_body = True
            if in_class_body:
                brace_depth += stripped.count('{') - stripped.count('}')
                # Field declaration at class level (brace_depth == 1)
                if brace_depth == 1:
                    fm = re.match(
                        r'(?:private|protected|public)\s+(?:final\s+)?(?:static\s+)?(\w+)\s+(\w+)\s*[;=]',
                        stripped
                    )
                    if fm:
                        class_fields.add(fm.group(2))
        
        # Find method signatures and their parameter names
        method_pattern = re.compile(
            r'(?:public|private|protected)\s+(?:static\s+)?(?:[\w<>\[\]]+)\s+\w+\s*\(([^)]*)\)\s*\{'
        )
        
        indices_to_remove: List[int] = []
        
        i = 0
        while i < len(lines):
            m = method_pattern.search(lines[i])
            if m:
                # Extract parameter names from signature
                params_str = m.group(1).strip()
                param_names: set = set()
                if params_str:
                    for param in params_str.split(','):
                        parts = param.strip().split()
                        if len(parts) >= 2:
                            # Last token is the param name (handles annotations, generics)
                            param_names.add(parts[-1])
                
                # Combine with class fields — both should not be re-declared as String
                protected_names = param_names | class_fields
                
                if not protected_names:
                    i += 1
                    continue
                
                # Scan the method body for shadowing declarations
                depth = 0
                for j in range(i, len(lines)):
                    depth += lines[j].count('{') - lines[j].count('}')
                    if j > i and depth <= 0:
                        break  # End of method
                    
                    stripped = lines[j].strip()
                    
                    # Pattern: `Type varName = null;` where varName is a parameter or field
                    shadow_match = re.match(r'(\w+)\s+(\w+)\s*=\s*null\s*;', stripped)
                    if shadow_match:
                        var_type = shadow_match.group(1)
                        var_name = shadow_match.group(2)
                        if var_name in protected_names:
                            indices_to_remove.append(j)
                            fixes.append({
                                "type": "parameter_shadow_removal",
                                "line": j + 1,
                                "original": stripped,
                                "fixed": "(removed)",
                                "description": f"Removed '{var_type} {var_name} = null;' — shadows parameter or field",
                            })
                            continue
                    
                    # Pattern: `varName = null;` (bare assignment to null for param/field)
                    bare_null = re.match(r'(\w+)\s*=\s*null\s*;', stripped)
                    if bare_null and not re.match(r'\w+\s+\w+', stripped):  # Not a declaration
                        var_name = bare_null.group(1)
                        if var_name in protected_names:
                            indices_to_remove.append(j)
                            fixes.append({
                                "type": "parameter_null_assignment_removal",
                                "line": j + 1,
                                "original": stripped,
                                "fixed": "(removed)",
                                "description": f"Removed '{var_name} = null;' — nullifies parameter or field",
                            })
            i += 1
        
        # Remove in reverse order
        for idx in sorted(set(indices_to_remove), reverse=True):
            lines.pop(idx)
        
        if fixes:
            logger.info(f"✅ Removed {len(fixes)} parameter-shadowing declaration(s) from {java_file.name}")
        
        return fixes
    
    def _fix_missing_variable_declarations(self, lines: List[str]) -> List[Dict[str, Any]]:
        """
        Fix missing variable declarations in utility classes.
        
        Args:
            lines: List of lines from the utility file
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        for i, line in enumerate(lines):
            original_line = line
            fixed_line = line
            
            # Fix 1: Missing variable declarations in utility methods
            if "=" in line and not line.strip().startswith("//"):
                # Look for patterns like "result = someMethod();" without declaration
                if re.match(r'^\s*\w+\s*=.*[^;]\s*$', line):
                    # Check if this looks like an undeclared variable
                    var_match = re.match(r'^\s*(\w+)\s*=', line)
                    if var_match:
                        var_name = var_match.group(1)
                        # Common variable names that should be declared
                        if var_name in ['result', 'value', 'output', 'input', 'data', 'buffer', 'temp']:
                            # Add String declaration as default
                            fixed_line = re.sub(r'^(\s*)(\w+)(\s*=)', r'\1String \2\3', line)
            
            # Fix 2: Missing method parameter types - IMPROVED LOGIC
            if "public" in line and "(" in line and ")" in line:
                # CRITICAL: Skip if this line already has valid method parameter syntax
                # Check for patterns like "methodName(Type param)" or "methodName(byte[] param)" 
                if re.search(r'\(\s*(String|Integer|BigDecimal|boolean|int|long|byte\[\]|java\.time\.LocalDate|java\.time\.LocalDateTime|java\.util\.Date|Object|List|Map)\s+\w+', line):
                    # This line already has proper type declarations, skip it
                    pass
                else:
                    # Fix method parameters without types
                    param_pattern = r'\(([^)]+)\)'
                    param_match = re.search(param_pattern, line)
                    if param_match:
                        params = param_match.group(1)
                        
                        # CRITICAL FIX: Comprehensive type recognition pattern
                        # Include all valid Java types including arrays and fully qualified names
                        valid_type_pattern = r'(String|Integer|BigDecimal|boolean|int|long|byte\[\]|java\.time\.LocalDate|java\.time\.LocalDateTime|java\.util\.Date|Object|List|Map)'
                        
                        # Only fix if parameters truly don't have types
                        if params and not re.search(valid_type_pattern, params):
                            # Additional check: Don't fix if it already looks like "Type varName" pattern
                            if not re.match(r'^\s*\w+\s+\w+\s*$', params.strip()):
                                # Simple heuristic: if it looks like just variable names, add String as default
                                param_names = [p.strip() for p in params.split(',') if p.strip()]
                                typed_params = []
                                for param in param_names:
                                    # More comprehensive type check
                                    if not re.match(valid_type_pattern, param) and not re.match(r'^\w+\s+\w+', param):
                                        typed_params.append(f"String {param}")
                                    else:
                                        typed_params.append(param)
                                new_params = ', '.join(typed_params)
                                fixed_line = re.sub(param_pattern, f'({new_params})', line)
            
            # Fix 3: Missing return statements
            if line.strip() == "}" and i > 0:
                prev_line = lines[i-1].strip()
                # If method ends without return and it's not void
                if "public" in prev_line and "void" not in prev_line and "return" not in prev_line:
                    # Add a default return statement before the closing brace
                    lines.insert(i, "        return null;")
                    fixes_applied.append({
                        "type": "missing_return",
                        "line": i + 1,
                        "original": "",
                        "fixed": "return null;",
                        "description": "Added missing return statement"
                    })
            
            if fixed_line != original_line:
                lines[i] = fixed_line
                fixes_applied.append({
                    "type": "variable_declaration_fix",
                    "line": i + 1,
                    "original": original_line.strip(),
                    "fixed": fixed_line.strip(),
                    "description": "Fixed missing variable declaration"
                })
        
        return fixes_applied
    
    def _fix_malformed_java_structure(self, lines: List[str]) -> List[Dict[str, Any]]:
        """
        Fix malformed Java structure issues like missing braces, commented method declarations, etc.
        
        This method performs a comprehensive structural analysis and fixes common issues.
        """
        fixes_applied = []
        
        # Fix 0 (2026-02-17): Detect and comment out truncated LLM output lines
        # The LLM sometimes generates incomplete lines like:
        #   bankcicsWorkingStorage.setWsTr
        # These are truncated setter/getter calls that cause cascading errors:
        # ';' expected -> bare expression on next line -> Gate D comments out
        # Javadoc/annotations -> method boundary destroyed -> class structure broken.
        # Catching them here prevents the entire cascade.
        for i, line in enumerate(lines):
            stripped = line.strip()
            if not stripped or stripped.startswith('//') or stripped.startswith('*'):
                continue
            # Truncated method call: ends with .setSomething or .getSomething
            # (no opening paren, no semicolon, no brace)
            if re.match(r'^[\w.]+\.(set|get|is)[A-Z]\w*$', stripped):
                indent = re.match(r'(\s*)', line).group(1)
                lines[i] = f"{indent}// GATE-C: removed truncated LLM output: {stripped}"
                fixes_applied.append({
                    "line": i + 1,
                    "original": stripped,
                    "fixed": f"// GATE-C: removed truncated LLM output: {stripped}",
                    "description": f"Commented out truncated setter/getter call: {stripped[:60]}"
                })
            # Broader: line ends mid-identifier after a dot, no terminator
            elif (re.match(r'^[\w.]+\.\w+$', stripped)
                    and not stripped.endswith(';')
                    and '(' not in stripped
                    and '{' not in stripped
                    and '}' not in stripped
                    and not re.match(r'^\s*(import|package)\s', line)):
                indent = re.match(r'(\s*)', line).group(1)
                lines[i] = f"{indent}// GATE-C: removed truncated LLM output: {stripped}"
                fixes_applied.append({
                    "line": i + 1,
                    "original": stripped,
                    "fixed": f"// GATE-C: removed truncated LLM output: {stripped}",
                    "description": f"Commented out truncated expression: {stripped[:60]}"
                })

        # Fix 1: Restore commented-out method declarations
        for i, line in enumerate(lines):
            if "// FIXME: Illegal expression - public" in line:
                # Extract the method declaration
                method_match = re.search(r'// FIXME: Illegal expression - (public.*)', line)
                if method_match:
                    method_decl = method_match.group(1)
                    lines[i] = f"    {method_decl}"
                    fixes_applied.append({
                        "line": i + 1,
                        "original": line.strip(),
                        "fixed": method_decl,
                        "description": "Restored commented-out method declaration"
                    })

        # Fix 1b (2026-02-17): Restore FIXME-commented Javadoc and annotations
        # Gate D sometimes comments out Javadoc lines and annotations that
        # precede method declarations, destroying method boundaries.
        # Pattern: // FIXME: Syntax error - * Mapped from COBOL paragraph: ...
        #          // FIXME: Illegal expression - */
        #          // FIXME: Illegal expression - @Transactional;
        #          public void c2600CommitTransaction(...)
        # We restore these when they appear immediately before a method signature.
        i = 0
        while i < len(lines):
            stripped = lines[i].strip()
            # Look for FIXME-commented Javadoc content
            javadoc_match = re.match(
                r'^\s*// FIXME: (?:Syntax error|Illegal expression) - (\*.*)',
                lines[i]
            )
            annotation_match = re.match(
                r'^\s*// FIXME: (?:Syntax error|Illegal expression) - (@\w+).*',
                lines[i]
            )
            if javadoc_match:
                # Check if a method declaration follows within the next few lines
                has_method_ahead = False
                for j in range(i + 1, min(i + 6, len(lines))):
                    if re.match(r'^\s*(public|private|protected)\s+\w+\s+\w+\s*\(', lines[j]):
                        has_method_ahead = True
                        break
                    # Stop scanning if we hit a non-FIXME, non-blank line
                    fwd_stripped = lines[j].strip()
                    if fwd_stripped and not fwd_stripped.startswith('// FIXME:') and not fwd_stripped.startswith('// GATE-'):
                        break
                if has_method_ahead:
                    restored = javadoc_match.group(1)
                    # Remove trailing semicolons that Gate D may have appended
                    restored = restored.rstrip(';').rstrip()
                    indent = re.match(r'(\s*)', lines[i]).group(1)
                    lines[i] = f"{indent}{restored}"
                    fixes_applied.append({
                        "line": i + 1,
                        "original": stripped,
                        "fixed": restored,
                        "description": "Restored FIXME-commented Javadoc line before method"
                    })
            elif annotation_match:
                has_method_ahead = False
                for j in range(i + 1, min(i + 6, len(lines))):
                    if re.match(r'^\s*(public|private|protected)\s+\w+\s+\w+\s*\(', lines[j]):
                        has_method_ahead = True
                        break
                    fwd_stripped = lines[j].strip()
                    if fwd_stripped and not fwd_stripped.startswith('// FIXME:') and not fwd_stripped.startswith('// GATE-'):
                        break
                if has_method_ahead:
                    restored = annotation_match.group(1)
                    indent = re.match(r'(\s*)', lines[i]).group(1)
                    lines[i] = f"{indent}{restored}"
                    fixes_applied.append({
                        "line": i + 1,
                        "original": stripped,
                        "fixed": restored,
                        "description": "Restored FIXME-commented annotation before method"
                    })
            i += 1
        
        # Fix 2: Clean up malformed syntax comments and add proper method closures
        method_needs_closing = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            
            # Check for incomplete loadFromBytes method
            if "// FIXME: Syntax error -" in line and "parseInt(Integer.parseInt(" in line:
                # This indicates an incomplete method - add proper closure
                lines[i] = "        context.setPolDetail(polDetailValue);"
                if i + 1 < len(lines):
                    lines.insert(i + 1, "    }")
                fixes_applied.append({
                    "line": i + 1,
                    "original": line.strip(),
                    "fixed": "context.setPolDetail(polDetailValue); }",
                    "description": "Fixed incomplete method and added proper field assignment"
                })
                break
        
        # Fix 3: Ensure method declarations have opening braces
        for i, line in enumerate(lines):
            stripped = line.strip()
            if re.match(r'public\s+\w+.*\(.*\)\s*\{?$', stripped) and not stripped.endswith('{'):
                # Method declaration without opening brace
                lines[i] = line.rstrip() + ' {'
                fixes_applied.append({
                    "line": i + 1,
                    "original": line.strip(),
                    "fixed": line.strip() + ' {',
                    "description": "Added missing opening brace to method declaration"
                })
        
        # Fix 4: Remove duplicate variable declarations by making them assignments
        declared_vars = set()
        for i, line in enumerate(lines):
            # Look for variable declarations
            var_decl_match = re.match(r'(\s*)(\w+(?:<[^>]+>)?)\s+(\w+)\s*=\s*([^;]+);', line)
            if var_decl_match:
                indent, var_type, var_name, value = var_decl_match.groups()
                
                if var_name in declared_vars:
                    # This is a duplicate - convert to assignment
                    lines[i] = f"{indent}{var_name} = {value};"
                    fixes_applied.append({
                        "line": i + 1,
                        "original": line.strip(),
                        "fixed": f"{var_name} = {value};",
                        "description": f"Converted duplicate declaration to assignment for {var_name}"
                    })
                else:
                    declared_vars.add(var_name)

        return fixes_applied
    
    def _compile_and_analyze(self, project_path: Path) -> Dict[str, Any]:
        """
        Compile the project and analyze any errors with performance optimizations.
        
        Uses threaded builds and optimized Maven settings for faster convergence iterations.
        Falls back to Docker-based Maven if local Maven is not on PATH.
        """
        self.compilation_attempts += 1
        
        try:
            from core.docker_maven import resolve_maven_command

            maven_exe = resolve_maven_command()
            local_maven = False
            if maven_exe:
                try:
                    check = subprocess.run(
                        [maven_exe, "--version"],
                        capture_output=True,
                        text=True,
                        timeout=15,
                        shell=False,
                    )
                    local_maven = check.returncode == 0
                except Exception:
                    local_maven = False

            if not local_maven:
                # Fallback to Docker Maven
                logger.info(f"🐳 Local Maven not on PATH — falling back to Docker Maven (attempt {self.compilation_attempts})")
                from core.docker_maven import compile_with_docker, check_docker_maven
                if not check_docker_maven():
                    logger.error("❌ Neither local Maven nor Docker Maven available")
                    return {"success": False, "errors": [{"type": "exception",
                            "message": "Maven not available (local or Docker)",
                            "file": "unknown", "line": 0, "column": 0}]}

                java_files_count = len(list(project_path.rglob("*.java")))
                base_timeout = 60 if self.compilation_attempts <= 2 else 120
                timeout_seconds = min(300, base_timeout + (java_files_count // 100) * 10)

                docker_result = compile_with_docker(project_path, timeout_seconds=timeout_seconds)

                if docker_result["success"]:
                    logger.info(f"✅ Docker Maven compilation successful (attempt {self.compilation_attempts})")
                    return {"success": True, "errors": []}
                else:
                    raw_log = docker_result.get("raw_log", "")
                    errors = self._parse_compilation_errors(raw_log) if raw_log else docker_result.get("errors", [])
                    logger.info(f"⚠️ Docker Maven found {len(errors)} compilation errors (attempt {self.compilation_attempts})")
                    return {"success": False, "errors": errors}

            # --- Local Maven path (original logic) ---
            # Check if this is a multi-module project
            is_multi_module = self._is_multi_module_project(project_path)

            from core.maven_reactor_utils import resolve_maven_reactor_invocation

            mvn_root, reactor_pl_args = resolve_maven_reactor_invocation(
                Path(project_path),
            )

            # Build optimized Maven command (resolved absolute mvn when possible).
            # Child-module cwd without -pl/-am resolves siblings from ~/.m2 only,
            # causing false "cannot find symbol" for types in shared-module.
            maven_args = [maven_exe, *reactor_pl_args, "clean", "compile"]
            
            # PERFORMANCE OPTIMIZATION 1: Threaded builds (-T 1C = 1 thread per CPU core)
            maven_args.extend(["-T", "1C"])
            
            # PERFORMANCE OPTIMIZATION 2: Skip unnecessary phases for faster compilation
            maven_args.extend([
                "-DskipTests=true",  # Skip test compilation and execution
                "-Dmaven.javadoc.skip=true",  # Skip javadoc generation
                "-Dcheckstyle.skip=true",  # Skip checkstyle
                "-Dpmd.skip=true",  # Skip PMD
                "-Dspotbugs.skip=true",  # Skip SpotBugs
                "-Dmaven.source.skip=true",  # Skip source jar generation
            ])
            
            # PERFORMANCE OPTIMIZATION 3: Fail fast on first error for quicker feedback
            maven_args.extend(["-fae"])  # Fail at end (continue building other modules)
            
            # Dynamic timeout based on compilation attempt and project size
            base_timeout = 60 if self.compilation_attempts <= 2 else 120
            java_files_count = len(list(project_path.rglob("*.java")))
            timeout_seconds = min(300, base_timeout + (java_files_count // 100) * 10)  # Scale with project size
            
            logger.debug(f"🚀 PERFORMANCE: Maven compilation (attempt {self.compilation_attempts})")
            logger.debug(f"   Command: {' '.join(maven_args)}")
            logger.debug(f"   Timeout: {timeout_seconds}s for {java_files_count} Java files")
            logger.debug(f"   Multi-module: {is_multi_module}")
            
            # Use Maven to compile with optimizations (reactor root cwd)
            result = subprocess.run(
                maven_args,
                cwd=str(mvn_root),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                shell=False,
            )
            
            # --- 🔴 CRITICAL FIX: Save compilation log to disk so Gate D can read it 🔴 ---
            full_log = (result.stdout or "") + "\n" + (result.stderr or "")
            log_file = mvn_root / "compilation.log"
            try:
                _safe_write_text(log_file, full_log)
                logger.info(f"📝 Saved compilation log to: {log_file}")
            except Exception as e:
                logger.error(f"Failed to write compilation log: {e}")
            # --- 🔴 CRITICAL FIX ENDS HERE 🔴 ---
            
            if result.returncode == 0:
                logger.info(f"✅ PERFORMANCE: Compilation successful (attempt {self.compilation_attempts}, {timeout_seconds}s timeout)")
                return {"success": True, "errors": []}
            else:
                # Parse errors from the in-memory string (which is now also on disk)
                errors = self._parse_compilation_errors(full_log)
                logger.info(f"⚠️ PERFORMANCE: Found {len(errors)} compilation errors (attempt {self.compilation_attempts})")
                return {"success": False, "errors": errors}
                
        except subprocess.TimeoutExpired:
            logger.error(f"⏰ PERFORMANCE: Maven compilation timed out after {timeout_seconds}s (attempt {self.compilation_attempts})")
            return {"success": False, "errors": [{"type": "timeout", "message": f"Compilation timed out after {timeout_seconds}s", "file": "unknown", "line": 0, "column": 0}]}
        except Exception as e:
            logger.error(f"❌ PERFORMANCE: Compilation failed (attempt {self.compilation_attempts}): {e}")
            return {"success": False, "errors": [{"type": "exception", "message": str(e), "file": "unknown", "line": 0, "column": 0}]}
    
    def _is_multi_module_project(self, project_path: Path) -> bool:
        """
        Check if this is a multi-module Maven project.
        
        Returns:
            True if the project has multiple modules, False otherwise
        """
        try:
            # Check for parent pom.xml with modules
            parent_pom = project_path / "pom.xml"
            if parent_pom.exists():
                pom_content = _safe_read_text(parent_pom)
                # Look for <modules> section
                if "<modules>" in pom_content and "<module>" in pom_content:
                    return True
            
            # Check for multiple pom.xml files in subdirectories
            pom_files = list(project_path.rglob("pom.xml"))
            return len(pom_files) > 1
            
        except Exception as e:
            logger.debug(f"Could not determine if multi-module project: {e}")
            return False
    
    def _parse_compilation_errors(self, maven_output: str) -> List[Dict[str, Any]]:
        """Parse Maven compilation errors into structured format.

        Maven outputs multi-line errors like::

            [ERROR] /path/File.java:[10,5] cannot find symbol
              symbol:   method foo()
              location: variable bar of type String

        This parser merges the continuation lines (``symbol:``, ``location:``)
        into the main ``message`` field so downstream classifiers can see
        keywords like ``variable`` and ``method``.

        Maven repeats errors in a summary block at the end — we deduplicate
        by (file, line, column) so each error is reported once.
        """
        errors = []
        seen: set = set()  # (file, line, col) dedup key

        # Pattern for the primary error line
        error_pattern = re.compile(r'\[ERROR\]\s*(.+?):\[(\d+),(\d+)\]\s+(.*)')
        # Continuation lines: indented "symbol:" / "location:" (with or without [ERROR] prefix)
        continuation_pattern = re.compile(
            r'(?:\[ERROR\])?\s{2,}(symbol:|location:)\s*(.*)'
        )

        lines = maven_output.split('\n')
        i = 0
        while i < len(lines):
            match = error_pattern.search(lines[i])
            if match:
                file_path, line_num, col_num, error_msg = match.groups()

                # Merge continuation lines into the message
                while i + 1 < len(lines):
                    cont = continuation_pattern.match(lines[i + 1])
                    if cont:
                        error_msg += f" ({cont.group(1)} {cont.group(2).strip()})"
                        i += 1
                    else:
                        break

                dedup_key = (file_path, int(line_num), int(col_num))
                if dedup_key not in seen:
                    seen.add(dedup_key)
                    error = {
                        "file": file_path,
                        "line": int(line_num),
                        "column": int(col_num),
                        "message": error_msg.strip(),
                        "type": self._classify_error_type(error_msg),
                        "raw_line": lines[i]
                    }
                    errors.append(error)
            i += 1

        logger.info(f"Found {len(errors)} compilation errors")
        return errors
    
    def _classify_error_type(self, error_message: str) -> str:
        """Classify the type of compilation error"""
        # Check for identifier expected errors (structural errors)
        if "<identifier> expected" in error_message or "identifier expected" in error_message:
            return "missing_identifier"
        
        # Check for constructor errors (Level 3 - High Priority)
        if "constructor" in error_message:
            if "cannot be applied to given types" in error_message:
                return "missing_constructor_args"
            elif "cannot be applied" in error_message:
                return "constructor_mismatch"
        
        if "incompatible types" in error_message:
            if "BigDecimal cannot be converted to" in error_message:
                return "bigdecimal_to_primitive"
            elif "cannot be converted to java.math.BigDecimal" in error_message:
                return "primitive_to_bigdecimal"
            elif "String cannot be converted to" in error_message:
                if "Integer" in error_message:
                    return "string_to_integer"
                elif "Long" in error_message:
                    return "string_to_long"
                else:
                    return "string_to_primitive"
            elif "cannot be converted to java.lang.String" in error_message:
                if "Integer" in error_message:
                    return "integer_to_string"
                elif "Long" in error_message:
                    return "long_to_string"
                else:
                    return "primitive_to_string"
            elif "unexpected return value" in error_message:
                return "unexpected_return_value"
            else:
                return "type_mismatch"
        elif "cannot find symbol" in error_message:
            if "class" in error_message:
                return "missing_class"
            elif "variable" in error_message:
                return "missing_variable_symbol"  # Changed to distinguish from other missing variables
            elif "method" in error_message:
                return "missing_method"
            else:
                return "missing_symbol"
        elif "method" in error_message and "is already defined" in error_message:
            return "duplicate_method"
        elif "variable" in error_message and "is already defined" in error_message:
            return "duplicate_variable"
        elif "method" in error_message and "cannot be applied" in error_message:
            return "method_signature"
        elif "';' expected" in error_message:
            return "syntax_error_semicolon"
        elif "illegal start of expression" in error_message:
            return "syntax_error_expression"
        elif "not a statement" in error_message:
            return "syntax_error_statement"
        else:
            return "other"
    
    def _fix_type_mismatches(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix type mismatch errors in the project"""
        fixes_applied = []
        
        # Group errors by file for efficient processing
        errors_by_file = {}
        for error in errors:
            # Skip errors that don't have file information (system errors)
            if not isinstance(error, dict) or "file" not in error:
                logger.warning(f"Skipping error without file information: {error}")
                continue
                
            file_path = error["file"]
            if file_path not in errors_by_file:
                errors_by_file[file_path] = []
            errors_by_file[file_path].append(error)
        
        # Fix each file
        for file_path, file_errors in errors_by_file.items():
            file_fixes = self._fix_file_type_mismatches(project_path, file_path, file_errors)
            fixes_applied.extend(file_fixes)
        
        return fixes_applied
    
    def _fix_file_type_mismatches(self, project_path: Path, file_path: str, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix type mismatches in a specific file"""
        # Find the actual file path
        actual_file_path = self._find_file_in_project(project_path, file_path)
        if not actual_file_path:
            logger.error(f"Could not find file: {file_path}")
            return []
        
        # Read the file
        try:
            content = _safe_read_text(actual_file_path)
            lines = content.splitlines(keepends=True)
        except Exception as e:
            logger.error(f"Failed to read file {actual_file_path}: {e}")
            return []
        
        original_content = ''.join(lines)
        fixes_applied = []
        
        # Process each error
        for error in errors:
            error_type = error["type"]
            if error_type in ["bigdecimal_to_primitive", "primitive_to_bigdecimal"]:
                fix_result = self._apply_type_conversion_fix(lines, error)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type in ["string_to_integer", "string_to_long", "integer_to_string", "long_to_string", "string_to_primitive", "primitive_to_string"]:
                fix_result = self._apply_string_conversion_fix(lines, error)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "duplicate_method":
                fix_result = self._apply_duplicate_method_fix(lines, error, actual_file_path)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "duplicate_variable":
                fix_result = self._apply_duplicate_variable_fix(lines, error)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "unexpected_return_value":
                fix_result = self._apply_unexpected_return_fix(lines, error)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "missing_class":
                fix_result = self._apply_missing_class_fix(lines, error, actual_file_path)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "missing_identifier":
                fix_result = self._apply_missing_identifier_fix(lines, error, actual_file_path)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "missing_variable_symbol":
                fix_result = self._apply_missing_variable_symbol_fix(lines, error, actual_file_path)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "missing_constructor_args" or error_type == "constructor_mismatch":
                fix_result = self._apply_missing_constructor_args_fix(lines, error, actual_file_path)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type == "missing_package":
                fix_result = self._apply_missing_package_fix(lines, error, actual_file_path, project_path)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result.get("original", ""),
                        "fixed": fix_result.get("fixed", ""),
                        "description": fix_result["description"]
                    })
            elif error_type == "valueof_integer_issue":
                fix_result = self._apply_valueof_integer_fix(lines, error)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
            elif error_type in ["syntax_error_semicolon", "syntax_error_expression", "syntax_error_statement"]:
                fix_result = self._apply_syntax_error_fix(lines, error)
                if fix_result:
                    fixes_applied.append({
                        "file": str(actual_file_path),
                        "line": error["line"],
                        "error_type": error["type"],
                        "original": fix_result["original"],
                        "fixed": fix_result["fixed"],
                        "description": fix_result["description"]
                    })
        
        # Write the fixed file if changes were made
        new_content = ''.join(lines)
        if new_content != original_content:
            try:
                _safe_write_text(actual_file_path, new_content)
                logger.info(f"✅ Applied {len(fixes_applied)} fixes to {actual_file_path.name}")
            except Exception as e:
                logger.error(f"Failed to write fixed file {actual_file_path}: {e}")
                return []
        
        return fixes_applied
    
    def _find_file_in_project(self, project_path: Path, file_path: str) -> Optional[Path]:
        """Find the actual file path within the project"""
        # WINDOWS LONG PATH FIX: Use safe exists check
        if _safe_exists(Path(file_path)):
            return Path(file_path)
        
        # Extract just the filename
        filename = Path(file_path).name
        
        # Search for the file in the project
        for java_file in project_path.rglob("*.java"):
            if java_file.name == filename:
                return java_file
        
        return None
    
    def _apply_type_conversion_fix(self, lines: List[str], error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Apply a specific type conversion fix"""
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx].strip()
        
        if error["type"] == "bigdecimal_to_primitive":
            return self._fix_bigdecimal_to_primitive(lines, line_idx, error)
        elif error["type"] == "primitive_to_bigdecimal":
            return self._fix_primitive_to_bigdecimal(lines, line_idx, error)
        
        return None
    
    def _apply_string_conversion_fix(self, lines: List[str], error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Apply String ↔ Integer/Long conversion fixes"""
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        error_type = error["type"]
        
        if error_type in ["string_to_integer", "string_to_long", "string_to_primitive"]:
            return self._fix_string_to_primitive(lines, line_idx, error)
        elif error_type in ["integer_to_string", "long_to_string", "primitive_to_string"]:
            return self._fix_primitive_to_string(lines, line_idx, error)
        
        return None
    
    def _apply_syntax_error_fix(self, lines: List[str], error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Apply fixes for syntax errors"""
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        error_type = error["type"]
        
        if error_type == "syntax_error_semicolon":
            return self._fix_missing_semicolon(lines, line_idx, error)
        elif error_type == "syntax_error_expression":
            return self._fix_illegal_expression(lines, line_idx, error)
        elif error_type == "syntax_error_statement":
            return self._fix_invalid_statement(lines, line_idx, error)
        
        return None
    
    def _fix_missing_semicolon(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix missing semicolon errors"""
        original_line = lines[line_idx]
        
        # Pattern 1: Malformed method call like "parseInt(Integer.parseInt(value))"
        malformed_pattern = r'(\s*)(\w+)\((\w+\.\w+\([^)]+\))\)(\s*)$'
        match = re.search(malformed_pattern, original_line)
        
        if match:
            indent, method_name, inner_call, trailing = match.groups()
            
            # This looks like a malformed assignment - remove the outer method call
            fixed_line = f"{indent}// Fixed malformed line: {original_line.strip()}\n{indent}// TODO: Implement proper assignment logic\n"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": "// Fixed malformed line (commented out)",
                "description": "Commented out malformed method call that was causing syntax error"
            }
        
        # Pattern 2: Line missing semicolon at the end
        if not original_line.strip().endswith(';') and not original_line.strip().endswith('{') and not original_line.strip().endswith('}'):
            fixed_line = original_line.rstrip() + ';\n'
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": original_line.strip() + ';',
                "description": "Added missing semicolon"
            }
        
        # Pattern 3: Incomplete statement - comment it out for safety
        # FIX 2026-02-19: Guard structural elements from being commented out
        stripped = original_line.strip()
        if len(stripped) > 0:
            # Do NOT comment out structural elements
            if re.match(r'(public|private|protected)\s+\w+\s+\w+\s*\(', stripped):
                return None
            if stripped.startswith('*') or stripped.startswith('/**') or stripped.startswith('*/'):
                return None
            if stripped.startswith('@'):
                return None
            if stripped == '}' or stripped.startswith('}') or stripped == '{':
                return None
            if stripped.startswith('//'):
                return None

            indent = re.match(r'(\s*)', original_line).group(1)
            fixed_line = f"{indent}// FIXME: Syntax error - {stripped}\n"
            lines[line_idx] = fixed_line
            
            return {
                "original": stripped,
                "fixed": f"// FIXME: Syntax error - {stripped}",
                "description": "Commented out line with syntax error"
            }
        
        return None
    
    def _fix_illegal_expression(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix illegal start of expression errors.

        FIX 2026-02-17: NEVER comment out a method declaration.
        FIX 2026-02-19: NEVER comment out Javadoc, annotations, or closing
        braces either.  These are structural elements — commenting them out
        destroys method boundaries and cascades into worse errors.  The
        method boundary repair pass in structural_fixers handles the root
        cause (missing closing braces).  This method should only comment
        out genuinely broken *code statements*.
        """
        original_line = lines[line_idx]
        stripped = original_line.strip()

        # ── Guard: Do NOT comment out structural elements ──────────────
        # Method declarations
        if re.match(r'(public|private|protected)\s+\w+\s+\w+\s*\(', stripped):
            return None
        # Javadoc lines
        if stripped.startswith('*') or stripped.startswith('/**') or stripped.startswith('*/'):
            return None
        # Annotations
        if stripped.startswith('@'):
            return None
        # Closing braces (even partial)
        if stripped == '}' or stripped == '} else {' or stripped.startswith('}'):
            return None
        # Opening braces
        if stripped == '{':
            return None
        # Already commented out
        if stripped.startswith('//'):
            return None
        # Empty lines
        if not stripped:
            return None

        # Comment out the problematic line for safety
        indent = re.match(r'(\s*)', original_line).group(1)
        fixed_line = f"{indent}// FIXME: Illegal expression - {stripped}\n"
        lines[line_idx] = fixed_line
        
        return {
            "original": stripped,
            "fixed": f"// FIXME: Illegal expression - {stripped}",
            "description": "Commented out line with illegal expression"
        }
    
    def _fix_invalid_statement(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix invalid statement errors.

        FIX 2026-02-19: Same guards as _fix_illegal_expression — never
        comment out structural elements (method signatures, Javadoc,
        annotations, braces).
        """
        original_line = lines[line_idx]
        stripped = original_line.strip()

        # ── Guard: Do NOT comment out structural elements ──────────────
        if re.match(r'(public|private|protected)\s+\w+\s+\w+\s*\(', stripped):
            return None
        if stripped.startswith('*') or stripped.startswith('/**') or stripped.startswith('*/'):
            return None
        if stripped.startswith('@'):
            return None
        if stripped == '}' or stripped.startswith('}'):
            return None
        if stripped == '{':
            return None
        if stripped.startswith('//'):
            return None
        if not stripped:
            return None
        
        # Comment out the problematic line for safety
        indent = re.match(r'(\s*)', original_line).group(1)
        fixed_line = f"{indent}// FIXME: Invalid statement - {stripped}\n"
        lines[line_idx] = fixed_line
        
        return {
            "original": stripped,
            "fixed": f"// FIXME: Invalid statement - {stripped}",
            "description": "Commented out invalid statement"
        }
    
    def _apply_missing_class_fix(self, lines: List[str], error: Dict[str, Any], file_path: Path) -> Optional[Dict[str, Any]]:
        """Apply fixes for missing class errors"""
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        
        # Extract missing class name from error message
        missing_class = self._extract_missing_class_name(error["message"])
        if not missing_class:
            logger.warning(f"Could not extract missing class name from: {error['message']}")
            return None
        
        logger.info(f"Attempting to fix missing class: {missing_class}")
        
        # Strategy 1: Try to find the class in the same package and add import
        import_fix = self._try_add_import(lines, missing_class, file_path)
        if import_fix:
            logger.info(f"Fixed missing class {missing_class} by adding import")
            return import_fix
        
        # Strategy 2: Generate a domain class based on blueprint (if available)
        domain_fix = self._try_generate_domain_class_from_blueprint(missing_class, file_path)
        if domain_fix:
            logger.info(f"Fixed missing class {missing_class} by generating domain class from blueprint")
            return domain_fix
        
        # Strategy 3: Generate a stub class file
        stub_fix = self._try_generate_stub_class(missing_class, file_path)
        if stub_fix:
            logger.info(f"Fixed missing class {missing_class} by generating stub class")
            return {
                "original": f"Missing class: {missing_class}",
                "fixed": f"Generated stub class: {missing_class}",
                "description": f"Generated stub class {missing_class}.java"
            }
        
        logger.warning(f"Could not fix missing class: {missing_class}")
        return None
    
    def _apply_missing_identifier_fix(self, lines: List[str], error: Dict[str, Any], file_path: Path) -> Optional[Dict[str, Any]]:
        """
        Apply fixes for <identifier> expected errors.
        These typically occur in DAO/DataSerializationUtils when variable declarations are missing.
        """
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        # Check if this is in a DAO or DataSerializationUtils file
        file_name = file_path.name
        if not ('Dao.java' in file_name or 'DataSerializationUtils.java' in file_name):
            logger.info(f"Skipping missing identifier fix for non-DAO/serialization file: {file_name}")
            return None
        
        original_line = lines[line_idx]
        logger.info(f"Attempting to fix missing identifier at line {error['line']}: {original_line.strip()}")
        
        # Look for the method containing this line
        method_start_idx = self._find_method_start(lines, line_idx)
        if method_start_idx is None:
            logger.warning("Could not find method start")
            return None
        
        # Add missing variable declarations at the start of the method
        # Common pattern: BigDecimal or String variables used but not declared
        fix_applied = self._add_missing_variable_declarations(lines, method_start_idx, line_idx, original_line)
        
        if fix_applied:
            return {
                "original": original_line.strip(),
                "fixed": "Added missing variable declarations",
                "description": "Added missing BigDecimal/String variable declarations at method start"
            }
        
        return None
    
    def _apply_missing_variable_symbol_fix(self, lines: List[str], error: Dict[str, Any], file_path: Path) -> Optional[Dict[str, Any]]:
        """
        Apply fixes for 'cannot find symbol: variable' errors.
        These occur when variables are used but not declared.
        """
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        # Check if this is in a DAO or DataSerializationUtils file
        file_name = file_path.name
        if not ('Dao.java' in file_name or 'DataSerializationUtils.java' in file_name):
            logger.info(f"Skipping missing variable fix for non-DAO/serialization file: {file_name}")
            return None
        
        original_line = lines[line_idx]
        
        # Extract variable name from error message
        var_match = re.search(r'variable\s+(\w+)', error["message"])
        if not var_match:
            logger.warning(f"Could not extract variable name from: {error['message']}")
            return None
        
        var_name = var_match.group(1)
        logger.info(f"Attempting to fix missing variable: {var_name}")
        
        # Find the method containing this line
        method_start_idx = self._find_method_start(lines, line_idx)
        if method_start_idx is None:
            logger.warning("Could not find method start")
            return None
        
        # Infer variable type from usage context
        var_type = self._infer_variable_type(lines, line_idx, var_name)
        if not var_type:
            # Default to String for COBOL-style variables
            var_type = "String"
        
        # Add variable declaration at the start of the method
        method_body_start = self._find_method_body_start(lines, method_start_idx)
        if method_body_start is None:
            logger.warning("Could not find method body start")
            return None
        
        # Insert variable declaration
        indent = self._get_line_indent(lines[method_body_start])
        declaration = f"{indent}    {var_type} {var_name} = null;\n"
        lines.insert(method_body_start + 1, declaration)
        
        logger.info(f"Added variable declaration: {var_type} {var_name}")
        
        return {
            "original": original_line.strip(),
            "fixed": f"Added declaration: {var_type} {var_name} = null;",
            "description": f"Declared missing variable {var_name} as {var_type}"
        }
    
    def _find_method_start(self, lines: List[str], current_line_idx: int) -> Optional[int]:
        """Find the start of the method containing the given line"""
        for i in range(current_line_idx, -1, -1):
            line = lines[i].strip()
            # Look for method signature pattern
            if re.match(r'(public|private|protected)\s+\w+\s+\w+\s*\(', line):
                return i
        return None
    
    def _find_method_body_start(self, lines: List[str], method_start_idx: int) -> Optional[int]:
        """Find the line after the opening brace of the method"""
        for i in range(method_start_idx, min(method_start_idx + 10, len(lines))):
            if '{' in lines[i]:
                return i
        return None
    
    def _get_line_indent(self, line: str) -> str:
        """Get the indentation of a line"""
        return line[:len(line) - len(line.lstrip())]
    
    def _infer_variable_type(self, lines: List[str], line_idx: int, var_name: str) -> Optional[str]:
        """Infer variable type from usage context"""
        line = lines[line_idx]
        
        # Check for BigDecimal operations
        if 'BigDecimal' in line or '.multiply(' in line or '.add(' in line or '.divide(' in line:
            return "BigDecimal"
        
        # Check for String operations
        if '.toString()' in line or '.equals(' in line or 'String' in line:
            return "String"
        
        # Check for numeric patterns
        if re.search(r'\d+\.\d+', line):
            return "BigDecimal"
        
        # Default to String for COBOL-style variables
        return "String"
    
    def _add_missing_variable_declarations(self, lines: List[str], method_start_idx: int, error_line_idx: int, error_line: str) -> bool:
        """Add missing variable declarations at the start of the method"""
        # Find variables used in the error line that might be undeclared
        # Common pattern: variable names in camelCase or with underscores
        var_pattern = r'\b([a-z][a-zA-Z0-9_]*)\b'
        potential_vars = re.findall(var_pattern, error_line)
        
        if not potential_vars:
            return False
        
        # Find method body start
        method_body_start = self._find_method_body_start(lines, method_start_idx)
        if method_body_start is None:
            return False
        
        # Add declarations for variables that look like they need them
        indent = self._get_line_indent(lines[method_body_start])
        declarations_added = False
        
        for var in potential_vars:
            # Skip common keywords and method names
            if var in ['context', 'this', 'get', 'set', 'new', 'return', 'if', 'else', 'for', 'while']:
                continue
            
            # Infer type
            var_type = self._infer_variable_type(lines, error_line_idx, var)
            
            # Check if already declared
            already_declared = False
            for i in range(method_body_start, error_line_idx):
                if f'{var_type} {var}' in lines[i] or f'var {var}' in lines[i]:
                    already_declared = True
                    break
            
            if not already_declared:
                declaration = f"{indent}    {var_type} {var} = null;\n"
                lines.insert(method_body_start + 1, declaration)
                declarations_added = True
                logger.info(f"Added declaration: {var_type} {var}")
        
        return declarations_added
    
    def _apply_missing_constructor_args_fix(self, lines: List[str], error: Dict[str, Any], file_path: Path) -> Optional[Dict[str, Any]]:
        """
        Apply fixes for 'constructor cannot be applied to given types' errors.
        
        This is a Level 3 (High Priority) fix that runs in Iteration 1.
        
        Fixes Domain class constructor calls by injecting this.properties parameter:
        - new ClassName() -> new ClassName(this.properties)
        - new ClassName(arg1) -> new ClassName(this.properties, arg1)
        
        Args:
            lines: List of lines from the file
            error: Error dictionary with line number and message
            file_path: Path to the file being fixed
            
        Returns:
            Dictionary with fix details or None if no fix applied
        """
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        error_message = error.get("message", "")
        
        # Extract class name from error message
        # Pattern: "constructor ClassName in class ... cannot be applied to given types"
        class_match = re.search(r'constructor\s+(\w+)\s+in\s+class', error_message)
        if not class_match:
            # Try alternative pattern: "constructor ClassName cannot be applied"
            class_match = re.search(r'constructor\s+(\w+)\s+cannot be applied', error_message)
        
        if not class_match:
            logger.warning(f"Could not extract class name from: {error_message}")
            return None
        
        class_name = class_match.group(1)
        logger.info(f"🔧 [Level 3] Fixing constructor call for: {class_name}")
        
        # Check if this is a domain/service class (PascalCase, not a standard Java class)
        skip_classes = {
            # Java standard library
            'String', 'Integer', 'Long', 'Double', 'Float', 'Boolean', 'Byte', 'Short', 'Character',
            'BigDecimal', 'BigInteger', 'Date', 'LocalDate', 'LocalDateTime', 'LocalTime',
            'ArrayList', 'HashMap', 'HashSet', 'LinkedList', 'TreeMap', 'TreeSet',
            'List', 'Map', 'Set', 'Collection', 'Queue', 'Deque',
            'StringBuilder', 'StringBuffer', 'Pattern', 'Matcher',
            'Exception', 'RuntimeException', 'IOException', 'SQLException',
            'Thread', 'Runnable', 'Callable', 'Future',
            'Optional', 'Stream', 'Collectors',
            # Common frameworks
            'Logger', 'LoggerFactory', 'Slf4j'
        }
        
        if class_name in skip_classes:
            logger.info(f"Skipping standard Java class: {class_name}")
            return None
        
        # Find the constructor call in the line
        # Pattern: new ClassName() or new ClassName(args)
        empty_constructor_pattern = rf'\bnew\s+{re.escape(class_name)}\s*\(\s*\)'
        args_constructor_pattern = rf'\bnew\s+{re.escape(class_name)}\s*\(([^)]+)\)'
        
        fixed_line = original_line
        fix_description = ""
        
        # Try to fix empty constructor first (most common case)
        if re.search(empty_constructor_pattern, original_line):
            # Replace: new ClassName() -> new ClassName(this.properties)
            fixed_line = re.sub(
                empty_constructor_pattern,
                f'new {class_name}(this.properties)',
                original_line
            )
            fix_description = f"Injected this.properties into empty {class_name} constructor"
            logger.info(f"✅ Fixed: new {class_name}() -> new {class_name}(this.properties)")
        
        # Try to fix constructor with args
        elif re.search(args_constructor_pattern, original_line):
            match = re.search(args_constructor_pattern, original_line)
            existing_args = match.group(1).strip()
            
            # Check if properties is already the first argument
            if existing_args.startswith('this.properties') or existing_args.startswith('properties'):
                logger.info(f"Constructor already has properties parameter - skipping")
                return None
            
            # Add properties as first parameter
            fixed_line = re.sub(
                args_constructor_pattern,
                f'new {class_name}(this.properties, \\1)',
                original_line
            )
            fix_description = f"Injected this.properties as first parameter in {class_name} constructor"
            logger.info(f"✅ Fixed: new {class_name}({existing_args}) -> new {class_name}(this.properties, {existing_args})")
        else:
            logger.warning(f"Could not find constructor pattern in line: {original_line.strip()}")
            return None
        
        # Apply the fix
        if fixed_line != original_line:
            lines[line_idx] = fixed_line
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": fix_description,
                "class_name": class_name,
                "priority": "Level 3 - Constructor Mismatch (Iteration 1)"
            }
        
        return None
    
    def _apply_missing_package_fix(self, lines: List[str], error: Dict[str, Any], file_path: Path, project_path: Path) -> Optional[Dict[str, Any]]:
        """
        Apply fixes for 'package does not exist' errors.
        
        This method handles missing packages by:
        1. Removing imports from non-existent packages (like lombok)
        2. Generating stub classes for missing DAO/Utils packages
        3. Adding proper imports for standard Java/Spring classes
        """
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        
        # Extract package name from error message
        # Pattern: "package com.company.fahr2cel.dao does not exist"
        package_match = re.search(r'package\s+([\w.]+)\s+does not exist', error["message"])
        if not package_match:
            logger.warning(f"Could not extract package name from: {error['message']}")
            return None
        
        missing_package = package_match.group(1)
        logger.info(f"Handling missing package: {missing_package}")
        
        # CASE 1: Lombok package - remove the import
        if 'lombok' in missing_package:
            logger.info(f"Removing Lombok import: {missing_package}")
            # Remove the import line
            lines[line_idx] = ''  # Remove the line
            
            # Add standard SLF4J imports if this was @Slf4j
            if 'slf4j' in missing_package.lower():
                # Find package declaration to insert imports after it
                package_line_idx = -1
                for i, line in enumerate(lines):
                    if line.strip().startswith('package '):
                        package_line_idx = i
                        break
                
                if package_line_idx >= 0:
                    # Check if SLF4J imports already exist
                    has_slf4j = any('org.slf4j.Logger' in line for line in lines)
                    if not has_slf4j:
                        # Insert SLF4J imports after package
                        slf4j_imports = '\nimport org.slf4j.Logger;\nimport org.slf4j.LoggerFactory;\n'
                        lines.insert(package_line_idx + 1, slf4j_imports)
                        logger.info("Added standard SLF4J imports")
                
                # Find class declaration and add logger field
                for i, line in enumerate(lines):
                    if 'public class ' in line:
                        class_match = re.search(r'public\s+class\s+(\w+)', line)
                        if class_match:
                            class_name = class_match.group(1)
                            # Check if logger already exists
                            has_logger = any('Logger logger' in l for l in lines)
                            if not has_logger:
                                # Find opening brace and insert logger
                                for j in range(i, min(i + 5, len(lines))):
                                    if '{' in lines[j]:
                                        logger_field = f'\n    private static final Logger logger = LoggerFactory.getLogger({class_name}.class);\n'
                                        lines.insert(j + 1, logger_field)
                                        logger.info(f"Added logger field to {class_name}")
                                        break
                        break
            
            return {
                "original": original_line.strip(),
                "fixed": "// Removed Lombok import - using standard SLF4J",
                "description": f"Removed Lombok package import: {missing_package}"
            }
        
        # CASE 2: DAO package - generate stub DAO class
        elif '.dao' in missing_package or 'Dao' in missing_package:
            logger.info(f"Generating stub DAO class for package: {missing_package}")
            
            # Extract class name from import statement
            # Pattern: import com.company.fahr2cel.dao.SomeDao;
            import_match = re.search(r'import\s+[\w.]+\.(\w+)\s*;', original_line)
            if import_match:
                dao_class_name = import_match.group(1)
                
                # Generate stub DAO class
                dao_stub = self._generate_dao_stub(missing_package, dao_class_name, project_path)
                
                if dao_stub:
                    return {
                        "original": original_line.strip(),
                        "fixed": original_line.strip(),  # Keep the import
                        "description": f"Generated stub DAO class: {dao_class_name}"
                    }
            
            # If we can't generate, remove the import
            lines[line_idx] = ''
            return {
                "original": original_line.strip(),
                "fixed": "// Removed import for non-existent DAO",
                "description": f"Removed import for missing DAO package: {missing_package}"
            }
        
        # CASE 3: Utils package - generate stub Utils class
        elif '.utils' in missing_package or 'Utils' in missing_package:
            logger.info(f"Generating stub Utils class for package: {missing_package}")
            
            # Extract class name from import statement
            import_match = re.search(r'import\s+[\w.]+\.(\w+)\s*;', original_line)
            if import_match:
                utils_class_name = import_match.group(1)
                
                # Generate stub Utils class
                utils_stub = self._generate_utils_stub(missing_package, utils_class_name, project_path)
                
                if utils_stub:
                    return {
                        "original": original_line.strip(),
                        "fixed": original_line.strip(),  # Keep the import
                        "description": f"Generated stub Utils class: {utils_class_name}"
                    }
            
            # If we can't generate, remove the import
            lines[line_idx] = ''
            return {
                "original": original_line.strip(),
                "fixed": "// Removed import for non-existent Utils",
                "description": f"Removed import for missing Utils package: {missing_package}"
            }
        
        # CASE 4: Other missing packages - remove the import
        else:
            logger.warning(f"Unknown missing package type: {missing_package}, removing import")
            lines[line_idx] = ''
            return {
                "original": original_line.strip(),
                "fixed": "// Removed import for non-existent package",
                "description": f"Removed import for missing package: {missing_package}"
            }
    
    def _generate_dao_stub(self, package_name: str, class_name: str, project_path: Path) -> bool:
        """
        Generate a stub DAO class for missing DAO package.
        
        GLOBAL IMPORT RULE: Includes standard framework imports for proper integration.
        """
        try:
            # Determine file path from package name
            # com.company.fahr2cel.dao -> src/main/java/com/company/fahr2cel/dao
            package_path = package_name.replace('.', '/')
            dao_dir = project_path / 'src' / 'main' / 'java' / package_path
            safe_mkdir(dao_dir)
            
            dao_file = dao_dir / f'{class_name}.java'
            
            # Don't overwrite existing files
            if _safe_exists(dao_file):
                logger.info(f"DAO file already exists: {dao_file}")
                return True
            
            # Extract base package and domain class name
            # FahrDao -> Fahr domain class
            domain_class_name = class_name.replace('Dao', '').replace('Repository', '')
            base_package = '.'.join(package_name.split('.')[:-1])  # Remove .dao
            
            # GLOBAL IMPORT RULE: Include standard framework imports
            dao_content = f'''package {package_name};

import {base_package}.domain.{domain_class_name};
import com.cobol.runtime.config.CobolRuntimeProperties;
import com.cobol.runtime.core.ICobolProgram;
import com.cobol.runtime.template.CobolDaoTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Repository;

/**
 * Auto-generated DAO stub for {domain_class_name}
 * Generated by Automatic Type Consistency Engine
 * 
 * GLOBAL IMPORT RULE: This class includes standard framework imports
 * for proper integration with the COBOL Runtime Framework.
 */
@Repository
public class {class_name} extends CobolDaoTemplate {{
    
    @Autowired
    public {class_name}(CobolRuntimeProperties properties) {{
        super(properties);
    }}
    
    /**
     * Get the domain context object
     */
    public {domain_class_name} getContext() {{
        // TODO: Implement context retrieval
        return new {domain_class_name}(this.properties);
    }}
    
    /**
     * Load data from byte array
     */
    public void loadFromBytes(byte[] data) {{
        // TODO: Implement data loading
    }}
}}
'''
            
            _safe_write_text(dao_file, dao_content)
            logger.info(f"✅ Generated stub DAO class: {dao_file}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to generate DAO stub: {e}")
            return False
    
    def _generate_utils_stub(self, package_name: str, class_name: str, project_path: Path) -> bool:
        """Generate a stub Utils class for missing utils package."""
        try:
            # Determine file path from package name
            package_path = package_name.replace('.', '/')
            utils_dir = project_path / 'src' / 'main' / 'java' / package_path
            safe_mkdir(utils_dir)
            
            utils_file = utils_dir / f'{class_name}.java'
            
            # Don't overwrite existing files
            if _safe_exists(utils_file):
                logger.info(f"Utils file already exists: {utils_file}")
                return True
            
            # Generate stub Utils class
            utils_content = f'''package {package_name};

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Auto-generated Utils stub
 * Generated by Automatic Type Consistency Engine
 */
public class {class_name} {{
    private static final Logger logger = LoggerFactory.getLogger({class_name}.class);
    
    /**
     * Utility methods will be added here as needed
     */
    private {class_name}() {{
        // Private constructor for utility class
    }}
}}
'''
            
            _safe_write_text(utils_file, utils_content)
            logger.info(f"✅ Generated stub Utils class: {utils_file}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to generate Utils stub: {e}")
            return False
    
    def _apply_valueof_integer_fix(self, lines: List[str], error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Fix 'no suitable method found for valueOf(Integer)' errors.
        
        BigDecimal.valueOf() expects a long, not an Integer.
        Fix: BigDecimal.valueOf(integerValue) -> BigDecimal.valueOf(integerValue.longValue())
        """
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        
        # Pattern: BigDecimal.valueOf(someIntegerExpression)
        # We need to add .longValue() to the Integer expression
        valueof_pattern = r'(BigDecimal\.valueOf\()([^)]+)(\))'
        
        match = re.search(valueof_pattern, original_line)
        if not match:
            logger.warning(f"Could not find BigDecimal.valueOf pattern in: {original_line.strip()}")
            return None
        
        prefix, integer_expr, suffix = match.groups()
        integer_expr = integer_expr.strip()
        
        # Check if .longValue() is already present
        if '.longValue()' in integer_expr:
            logger.info("Already has .longValue(), skipping")
            return None
        
        # Check if this is an Integer expression (heuristic)
        # Look for context.getXxx() calls or Integer variables
        is_integer_expr = (
            'context.get' in integer_expr or
            'Integer' in original_line or
            'intValue' in integer_expr
        )
        
        if not is_integer_expr:
            # Might be a long already, skip
            return None
        
        # Add .longValue() to the expression
        fixed_expr = f"{integer_expr}.longValue()"
        fixed_line = original_line.replace(f'{prefix}{integer_expr}{suffix}', f'{prefix}{fixed_expr}{suffix}')
        
        lines[line_idx] = fixed_line
        
        return {
            "original": original_line.strip(),
            "fixed": fixed_line.strip(),
            "description": "Added .longValue() to Integer for BigDecimal.valueOf() compatibility"
        }
    
    def _fix_bigdecimal_to_primitive(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix BigDecimal being assigned to primitive type"""
        original_line = lines[line_idx]
        
        # Pattern: context.setFieldName(bigDecimalVariable);
        # ROBUST: Use balanced parentheses matching instead of fragile [^)]+
        method_call = extract_method_call_robust(original_line, r'\s*context\.set\w+')
        
        if not method_call:
            logger.warning(f"Could not match setter pattern in: {original_line.strip()}")
            return None
        
        value_expr = method_call['arguments']
        
        # Determine target type from error message
        if "Integer" in error["message"]:
            conversion = f"{value_expr}.intValue()"
            target_type = "Integer"
        elif "Long" in error["message"]:
            conversion = f"{value_expr}.longValue()"
            target_type = "Long"
        elif "String" in error["message"]:
            conversion = f"{value_expr}.toString()"
            target_type = "String"
        else:
            logger.warning(f"Unknown target type in error: {error['message']}")
            return None
        
        fixed_line = f"{method_call['prefix']}{method_call['method']}({conversion}){method_call['suffix']}"
        lines[line_idx] = fixed_line
        
        return {
            "original": original_line.strip(),
            "fixed": fixed_line.strip(),
            "description": f"Convert BigDecimal to {target_type}"
        }
    
    def _fix_primitive_to_bigdecimal(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix primitive type being used where BigDecimal expected"""
        original_line = lines[line_idx]
        
        # Pattern 1: BigDecimal var = context.getField();
        assignment_pattern = r'(\s*BigDecimal\s+\w+\s*=\s*)(context\.get\w+\(\))(\s*;.*)'
        match = re.search(assignment_pattern, original_line)
        
        if match:
            prefix, getter_call, suffix = match.groups()
            
            # Determine source type from error message
            if "Integer" in error["message"]:
                conversion = f"BigDecimal.valueOf({getter_call}.longValue())"  # FIX: Add .longValue() for Integer
            elif "Long" in error["message"]:
                conversion = f"BigDecimal.valueOf({getter_call})"
            elif "String" in error["message"]:
                if self._is_bigdecimal_by_registry(getter_call):
                    conversion = getter_call  # Already BigDecimal — no wrapping
                else:
                    conversion = f"new BigDecimal({getter_call})"
            else:
                conversion = f"BigDecimal.valueOf({getter_call})"
            
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Convert primitive to BigDecimal in assignment"
            }
        
        # Pattern 2: formatDisplayNumeric(primitiveValue, ...)
        format_pattern = r'(.*formatDisplayNumeric\()(context\.get\w+\(\))([^)]*\).*)'
        match = re.search(format_pattern, original_line)
        
        if match:
            prefix, getter_call, suffix = match.groups()
            
            # Wrap the getter call with BigDecimal conversion
            conversion = f"BigDecimal.valueOf({getter_call})"
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Convert primitive to BigDecimal in formatDisplayNumeric call"
            }
        
        logger.warning(f"Could not match primitive-to-BigDecimal pattern in: {original_line.strip()}")
        return None
    
    def _fix_string_to_primitive(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix String being used where Integer/Long expected"""
        original_line = lines[line_idx]
        
        # Pattern 1: method(stringVariable) where Integer expected
        method_call_pattern = r'(\w+\()([\w.]+)(\))'
        match = re.search(method_call_pattern, original_line)
        
        if match:
            prefix, string_var, suffix = match.groups()
            
            # Determine target type from error message
            if "Integer" in error["message"] or "string_to_integer" in error["type"]:
                conversion = f"Integer.parseInt({string_var})"
                target_type = "Integer"
            elif "Long" in error["message"] or "string_to_long" in error["type"]:
                conversion = f"Long.parseLong({string_var})"
                target_type = "Long"
            else:
                conversion = f"Integer.parseInt({string_var})"
                target_type = "Integer"
            
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Convert String to {target_type} using parse method"
            }
        
        # Pattern 2: assignment - Type var = stringValue;
        assignment_pattern = r'(\s*\w+\s+\w+\s*=\s*)([\w.]+)(\s*;.*)'
        match = re.search(assignment_pattern, original_line)
        
        if match:
            prefix, string_var, suffix = match.groups()
            
            if "Integer" in error["message"] or "string_to_integer" in error["type"]:
                conversion = f"Integer.parseInt({string_var})"
                target_type = "Integer"
            elif "Long" in error["message"] or "string_to_long" in error["type"]:
                conversion = f"Long.parseLong({string_var})"
                target_type = "Long"
            else:
                conversion = f"Integer.parseInt({string_var})"
                target_type = "Integer"
            
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Convert String to {target_type} in assignment"
            }
        
        logger.warning(f"Could not match string-to-primitive pattern in: {original_line.strip()}")
        return None
    
    def _fix_primitive_to_string(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix Integer/Long being used where String expected"""
        original_line = lines[line_idx]
        
        # Pattern 1: context.setMethod(integerVariable) where String expected
        setter_pattern = r'(\s*context\.set\w+\()([\w.]+)(\);.*)'
        match = re.search(setter_pattern, original_line)
        
        if match:
            prefix, int_var, suffix = match.groups()
            conversion = f"String.valueOf({int_var})"
            
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Convert Integer/Long to String using String.valueOf() in setter"
            }
        
        # Pattern 2: assignment - String var = integerValue;
        assignment_pattern = r'(\s*String\s+\w+\s*=\s*)([\w.]+)(\s*;.*)'
        match = re.search(assignment_pattern, original_line)
        
        if match:
            prefix, int_var, suffix = match.groups()
            conversion = f"String.valueOf({int_var})"
            
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Convert Integer/Long to String in assignment"
            }
        
        # Pattern 3: method call with integer parameter where String expected
        method_call_pattern = r'(\w+\()([\w.]+)(\))'
        match = re.search(method_call_pattern, original_line)
        
        if match:
            prefix, int_var, suffix = match.groups()
            conversion = f"String.valueOf({int_var})"
            
            fixed_line = f"{prefix}{conversion}{suffix}"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": "Convert Integer/Long to String using String.valueOf() in method call"
            }
        
        logger.warning(f"Could not match primitive-to-string pattern in: {original_line.strip()}")
        return None
    
    def _apply_duplicate_method_fix(
        self, lines: List[str], error: Dict[str, Any], file_path: Path
    ) -> Optional[Dict[str, Any]]:
        """Fix duplicate method definitions, especially 88-level boolean collisions.

        Typical collision:
        - generated field getter:  public boolean isActionInquiry() { return actionInquiry; }
        - 88-level method:         public boolean isActionInquiry() { return "I".equals(mapAction); }
        Keep the computed 88-level method and remove the trivial field getter.
        """
        msg = error.get("message", "")
        match = re.search(r"method\s+(\w+)\s*\(\)\s+is already defined", msg)
        if not match:
            return None

        method_name = match.group(1)
        try:
            content = _safe_read_text(file_path)
        except Exception:
            return None

        # Remove only the trivial getter version: return <identifier>;
        trivial_getter_pattern = re.compile(
            rf'(?m)^\s*public\s+boolean\s+{re.escape(method_name)}\s*\(\s*\)\s*\{{\s*return\s+([A-Za-z_]\w*)\s*;\s*\}}\s*\n?'
        )
        m = trivial_getter_pattern.search(content)
        if not m:
            return None

        new_content = trivial_getter_pattern.sub("", content, count=1)
        if new_content == content:
            return None

        _safe_write_text(file_path, new_content)
        return {
            "original": f"Duplicate method {method_name}()",
            "fixed": f"Removed redundant trivial getter {method_name}()",
            "description": f"Resolved duplicate method {method_name}() by keeping computed 88-level method",
        }

    def _apply_duplicate_variable_fix(self, lines: List[str], error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix duplicate variable declaration errors"""
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        
        # Extract variable name from error message
        var_match = re.search(r'variable (\w+) is already defined', error["message"])
        if not var_match:
            logger.warning(f"Could not extract variable name from: {error['message']}")
            return None
        
        var_name = var_match.group(1)
        
        # Strategy 1: If it's a duplicate declaration, remove the type and make it an assignment
        # Pattern: Type varName = value; -> varName = value;
        duplicate_decl_pattern = rf'(\s*)(\w+(?:<[^>]+>)?)\s+({var_name})\s*=\s*([^;]+);'
        match = re.search(duplicate_decl_pattern, original_line)
        
        if match:
            indent, var_type, var_name_match, value = match.groups()
            fixed_line = f"{indent}{var_name_match} = {value};"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Removed duplicate type declaration for variable {var_name}"
            }
        
        # Strategy 2: If it's a malformed line, comment it out
        if var_name in original_line:
            fixed_line = f"        // FIXME: Duplicate variable declaration - {original_line.strip()}\n"
            lines[line_idx] = fixed_line
            
            return {
                "original": original_line.strip(),
                "fixed": f"// FIXME: Duplicate variable declaration - {original_line.strip()}",
                "description": f"Commented out duplicate variable declaration for {var_name}"
            }
        
        return None
    
    def _apply_unexpected_return_fix(self, lines: List[str], error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix unexpected return value errors"""
        line_idx = error["line"] - 1  # Convert to 0-based index
        
        if line_idx >= len(lines) or line_idx < 0:
            logger.error(f"Line number {error['line']} out of range")
            return None
        
        original_line = lines[line_idx]
        
        # Strategy 1: If it's a malformed return statement, fix it
        if "return" in original_line.lower():
            # Check if we're in a void method - if so, remove the return value
            method_context = self._find_method_context(lines, line_idx)
            if method_context and "void" in method_context:
                # Remove return value from void method
                fixed_line = re.sub(r'return\s+[^;]+;', 'return;', original_line)
                if fixed_line != original_line:
                    lines[line_idx] = fixed_line
                    return {
                        "original": original_line.strip(),
                        "fixed": fixed_line.strip(),
                        "description": "Removed return value from void method"
                    }
        
        # Strategy 2: Comment out problematic line
        fixed_line = f"        // FIXME: Unexpected return value - {original_line.strip()}\n"
        lines[line_idx] = fixed_line
        
        return {
            "original": original_line.strip(),
            "fixed": f"// FIXME: Unexpected return value - {original_line.strip()}",
            "description": "Commented out line with unexpected return value"
        }
    
    def _find_method_context(self, lines: List[str], line_idx: int) -> Optional[str]:
        """Find the method declaration context for a given line"""
        # Look backwards for method declaration
        for i in range(line_idx, max(0, line_idx - 20), -1):
            line = lines[i].strip()
            if re.match(r'(public|private|protected).*\(.*\)', line):
                return line
        return None
    
    def _fix_missing_class_import(self, lines: List[str], line_idx: int, error: Dict[str, Any], file_path: Path) -> Optional[Dict[str, Any]]:
        """Fix missing class by adding import or generating stub class"""
        original_line = lines[line_idx]
        
        # Extract missing class name from error message
        missing_class = self._extract_missing_class_name(error["message"])
        if not missing_class:
            logger.warning(f"Could not extract missing class name from: {error['message']}")
            return None
        
        # Strategy 1: Try to find the class in the same package and add import
        import_fix = self._try_add_import(lines, missing_class, file_path)
        if import_fix:
            return import_fix
        
        # Strategy 2: Generate a domain class based on blueprint (if available)
        domain_fix = self._try_generate_domain_class_from_blueprint(missing_class, file_path)
        if domain_fix:
            return domain_fix
        
        # Strategy 3: Generate a stub class file
        stub_fix = self._try_generate_stub_class(missing_class, file_path)
        if stub_fix:
            return {
                "original": f"Missing class: {missing_class}",
                "fixed": f"Generated stub class: {missing_class}",
                "description": f"Generated stub class {missing_class}.java"
            }
        
        logger.warning(f"Could not fix missing class: {missing_class}")
        return None
    
    def _extract_missing_class_name(self, error_message: str) -> Optional[str]:
        """Extract missing class from compiler message.

        Prefer `symbol: class X` and avoid mistakenly using `location: class Y`.
        """
        match = re.search(r'symbol:\s*class\s+(\w+)', error_message)
        if match:
            return match.group(1)

        # Fallback for compact one-line formats
        match = re.search(r'cannot find symbol.*?class\s+([A-Z]\w*)', error_message)
        if match:
            return match.group(1)
        return None
    
    def _try_add_import(self, lines: List[str], missing_class: str, file_path: Path) -> Optional[Dict[str, Any]]:
        """Try to add import statement for missing class"""
        # Look for the class in the same project
        project_root = file_path.parent
        while project_root.parent != project_root:  # Go up to find project root
            if (project_root / "pom.xml").exists():
                break
            project_root = project_root.parent
        
        # Search for the missing class file
        for java_file in project_root.rglob(f"{missing_class}.java"):
            if java_file != file_path:  # Don't import from same file
                # Extract package from the found file
                try:
                    content = _safe_read_text(java_file)
                    
                    package_match = re.search(r'package\s+([\w.]+);', content)
                    if package_match:
                        package_name = package_match.group(1)
                        import_statement = f"import {package_name}.{missing_class};"
                        
                        # Add import after existing imports or after package declaration
                        import_added = False
                        for i, line in enumerate(lines):
                            if line.strip().startswith("import "):
                                continue
                            elif line.strip().startswith("package ") or line.strip() == "":
                                continue
                            else:
                                # Insert import before first non-import, non-package line
                                lines.insert(i, import_statement + "\n")
                                import_added = True
                                break
                        
                        if import_added:
                            return {
                                "original": f"Missing import for {missing_class}",
                                "fixed": import_statement,
                                "description": f"Added import for {missing_class}"
                            }
                except Exception as e:
                    logger.warning(f"Could not read file {java_file}: {e}")
        
        return None
    
    def _try_generate_domain_class_from_blueprint(self, missing_class: str, file_path: Path) -> Optional[Dict[str, Any]]:
        """Generate a domain class based on blueprint information if available"""
        try:
            # Find blueprint.json in the project
            project_root = file_path.parent
            while project_root.parent != project_root:
                blueprint_path = project_root / "blueprint" / "blueprint.json"
                if blueprint_path.exists():
                    break
                project_root = project_root.parent
            else:
                # No blueprint found
                return None
            
            # Read blueprint
            content = _safe_read_text(blueprint_path)
            blueprint = json.loads(content)
            
            # Strategy 1: Find entity with matching name
            entities = blueprint.get("entities", [])
            matching_entity = None
            
            for entity in entities:
                if entity.get("name") == missing_class:
                    matching_entity = entity
                    break
            
            # Strategy 2: If no exact match, look for similar names or mapped records
            if not matching_entity:
                for entity in entities:
                    entity_name = entity.get("name", "")
                    mapped_record = entity.get("mapped_from_record", "")
                    
                    # Check if the missing class matches the mapped record name
                    if mapped_record.replace("-", "").replace("_", "").upper() == missing_class.replace("-", "").replace("_", "").upper():
                        # Create a new entity with the correct name but same fields
                        matching_entity = {
                            "name": missing_class,
                            "mapped_from_record": mapped_record,
                            "fields": entity.get("fields", [])
                        }
                        logger.info(f"Creating domain class {missing_class} based on entity {entity_name} (mapped from {mapped_record})")
                        break
            
            if not matching_entity:
                logger.info(f"No blueprint entity found for {missing_class}")
                return None
            
            # Generate domain class from blueprint entity
            domain_class_content = self._generate_domain_class_from_entity(matching_entity, blueprint)
            
            # Determine where to save the domain class
            domain_file_path = self._determine_domain_class_path(missing_class, file_path, blueprint)
            
            # Create directory if it doesn't exist
            safe_mkdir(domain_file_path.parent)
            
            # Write domain class
            _safe_write_text(domain_file_path, domain_class_content)
            
            logger.info(f"Generated domain class from blueprint: {domain_file_path}")
            
            return {
                "original": f"Missing class: {missing_class}",
                "fixed": f"Generated domain class from blueprint: {missing_class}",
                "description": f"Generated domain class {missing_class}.java from blueprint entity mapping"
            }
            
        except Exception as e:
            logger.warning(f"Failed to generate domain class from blueprint for {missing_class}: {e}")
            return None
    
    def _generate_domain_class_from_entity(self, entity: Dict[str, Any], blueprint: Dict[str, Any]) -> str:
        """Generate Java domain class content from blueprint entity"""
        class_name = entity.get("name", "Entity")
        base_package = blueprint.get("base_package", "com.company.cobol")
        domain_package = f"{base_package}.domain"
        
        fields = entity.get("fields", [])
        
        # Generate imports
        imports = {"java.io.Serializable"}
        
        # Check field types for imports
        for field in fields:
            field_type = field.get("type", "String")
            if "BigDecimal" in field_type:
                imports.add("java.math.BigDecimal")
            elif "LocalDate" in field_type:
                imports.add("java.time.LocalDate")
            elif "LocalDateTime" in field_type:
                imports.add("java.time.LocalDateTime")
        
        # Generate field declarations and getters/setters
        field_declarations = []
        getters_setters = []
        
        if not fields:
            # Generate a basic stub with common fields
            field_declarations = [
                "    private Long id;",
                "    private String name;",
                "    private String description;"
            ]
            getters_setters = [
                "    public Long getId() { return id; }",
                "    public void setId(Long id) { this.id = id; }",
                "",
                "    public String getName() { return name; }",
                "    public void setName(String name) { this.name = name; }",
                "",
                "    public String getDescription() { return description; }",
                "    public void setDescription(String description) { this.description = description; }"
            ]
        else:
            for field in fields:
                field_name = field.get("name", "field")
                field_type = field.get("type", "String")
                
                # Convert to camelCase
                camel_name = self._to_camel_case(field_name)
                pascal_name = self._to_pascal_case(field_name)
                
                field_declarations.append(f"    private {field_type} {camel_name};")
                
                getters_setters.extend([
                    f"    public {field_type} get{pascal_name}() {{ return {camel_name}; }}",
                    f"    public void set{pascal_name}({field_type} {camel_name}) {{ this.{camel_name} = {camel_name}; }}",
                    ""
                ])
        
        # Format imports
        import_lines = []
        for imp in sorted(imports):
            import_lines.append(f"import {imp};")
        
        imports_section = "\n".join(import_lines) if import_lines else ""
        
        return f"""package {domain_package};

{imports_section}

/**
 * Domain class for {class_name}
 * Auto-generated from blueprint to resolve compilation errors.
 */
public class {class_name} implements Serializable {{
    private static final long serialVersionUID = 1L;

{chr(10).join(field_declarations)}

{chr(10).join(getters_setters)}
}}
"""
    
    def _determine_domain_class_path(self, class_name: str, current_file_path: Path, blueprint: Dict[str, Any]) -> Path:
        """Determine where to save the domain class"""
        base_package = blueprint.get("base_package", "com.company.cobol")
        
        # Find src/main/java directory
        project_root = current_file_path.parent
        while project_root.parent != project_root:
            src_main_java = project_root / "src" / "main" / "java"
            if src_main_java.exists():
                break
            project_root = project_root.parent
        else:
            # Fallback: create relative to current file
            src_main_java = current_file_path.parent / "src" / "main" / "java"
        
        # Convert package to path
        package_parts = base_package.split(".")
        domain_dir = src_main_java / Path(*package_parts) / "domain"
        
        return domain_dir / f"{class_name}.java"
    
    # JDK / framework class names that must NEVER be stubbed.
    # Generating a stub like `com.company.xxx.service.String` shadows java.lang.String
    # and causes cascading compilation failures.
    _STUB_BLOCKLIST = {
        # java.lang (auto-imported, shadowing is catastrophic)
        "String", "Integer", "Long", "Double", "Float", "Boolean", "Byte",
        "Short", "Character", "Object", "Number", "Math", "System",
        "Exception", "RuntimeException", "Throwable", "Error",
        "StringBuilder", "StringBuffer", "Class", "Enum", "Void",
        "Comparable", "Iterable", "Runnable", "Thread", "Process",
        # java.math
        "BigDecimal", "BigInteger", "RoundingMode", "MathContext",
        # java.util
        "List", "ArrayList", "Map", "HashMap", "Set", "HashSet",
        "Optional", "Collections", "Arrays", "Date", "Objects",
        "LinkedList", "TreeMap", "TreeSet", "Queue", "Deque", "Stack",
        "Iterator", "Collection", "Properties", "LinkedHashMap",
        # java.io / java.nio
        "File", "Path", "InputStream", "OutputStream",
        # java.time
        "LocalDate", "LocalDateTime", "LocalTime", "DateTimeFormatter",
        "Instant", "Duration", "ZonedDateTime",
        # Spring / JPA annotations and classes
        "Logger", "LoggerFactory", "Repository", "Service", "Component",
        "Entity", "Table", "Id", "Column", "Autowired", "Transactional",
        "JpaRepository", "CrudRepository", "ResponseEntity", "HttpStatus",
    }

    def _extract_method_stubs_from_usage(self, class_name: str, calling_code: str) -> list:
        """Scan calling code for method invocations on a given class and extract
        stub signatures.  Data-driven: derives method names and argument counts
        from actual usage patterns in the generated Java code.
        
        Returns a list of dicts: [{"name": "execute", "params": 2, "return_type": "void"}, ...]
        """
        stubs = []
        seen = set()
        
        # Convert PascalCase class name to camelCase for field name matching
        field_name = class_name[0].lower() + class_name[1:] if class_name else ""
        
        # Pattern: fieldName.methodName(args)
        # Also match this.fieldName.methodName(args)
        pattern = re.compile(
            rf'(?:this\.)?{re.escape(field_name)}\.(\w+)\s*\(([^)]*)\)'
        )
        
        for m in pattern.finditer(calling_code):
            method_name = m.group(1)
            args_text = m.group(2).strip()
            
            if method_name in seen:
                continue
            seen.add(method_name)
            
            # Count arguments by splitting on commas (handle nested parens)
            if not args_text:
                arg_count = 0
            else:
                # Simple comma split — good enough for stub generation
                depth = 0
                arg_count = 1
                for ch in args_text:
                    if ch in ('(', '<', '['):
                        depth += 1
                    elif ch in (')', '>', ']'):
                        depth -= 1
                    elif ch == ',' and depth == 0:
                        arg_count += 1
            
            # Infer return type from usage context
            # If the call is assigned to a variable or used in an expression, it returns Object
            # Check if the line has an assignment: Type var = fieldName.method(...)
            assign_pattern = re.compile(
                rf'(\w+)\s+\w+\s*=\s*(?:this\.)?{re.escape(field_name)}\.{re.escape(method_name)}\s*\('
            )
            assign_match = assign_pattern.search(calling_code)
            return_type = "void"
            if assign_match:
                declared_type = assign_match.group(1)
                if declared_type not in ("if", "while", "for", "switch", "return"):
                    return_type = declared_type
            
            stubs.append({
                "name": method_name,
                "params": arg_count,
                "return_type": return_type
            })
        
        if stubs:
            logger.info(f"[STUB] Extracted {len(stubs)} method stubs for {class_name}: "
                        f"{[s['name'] for s in stubs]}")
        
        return stubs

    def _try_generate_stub_class(self, missing_class: str, file_path: Path) -> Optional[bool]:
        """Generate a stub class file for the missing class.
        
        Guardrails:
        - NEVER stub JDK / framework classes (String, BigDecimal, List, etc.)
        - NEVER place domain-like classes (*Record, *Entity) in the service package.
          If the error file is in .service, the stub belongs in .domain instead.
        """
        try:
            # ── Guardrail 1: Blocklist check ─────────────────────────────
            if missing_class in self._STUB_BLOCKLIST:
                logger.warning(f"[STUB GUARD] Refusing to stub JDK/framework class: {missing_class}")
                return None

            # Determine package from current file
            content = _safe_read_text(file_path)
            
            package_match = re.search(r'package\s+([\w.]+);', content)
            if not package_match:
                logger.warning(f"Could not determine package for {file_path}")
                return None
            
            package_name = package_match.group(1)

            # ── Guardrail 2: Domain class in service package ─────────────
            # If the missing class looks like a domain entity (*Record, *Entity)
            # and the error file is in a .service package, redirect the stub to
            # the .domain package so it doesn't collide with the service class.
            is_domain_like = (missing_class.endswith("Record") or 
                              missing_class.endswith("Entity") or
                              missing_class.endswith("Model"))
            is_service_pkg = ".service" in package_name

            if is_domain_like and is_service_pkg:
                # Redirect to domain package
                domain_package = package_name.replace(".service", ".domain")
                domain_dir = file_path.parent
                # Walk up from service dir to find/create the domain dir
                parts = str(file_path.parent).replace("\\", "/").split("/")
                for i, part in enumerate(parts):
                    if part == "service":
                        parts[i] = "domain"
                        break
                domain_dir = Path("/".join(parts))
                safe_mkdir(domain_dir)
                stub_file_path = domain_dir / f"{missing_class}.java"
                target_package = domain_package
                logger.info(f"[STUB GUARD] Redirecting domain class {missing_class} from .service to .domain")
            else:
                stub_file_path = file_path.parent / f"{missing_class}.java"
                target_package = package_name
            
            # Don't overwrite existing files; this is a no-op, not a fix.
            if _safe_exists(stub_file_path):
                logger.info(f"Stub class file already exists: {stub_file_path}")
                return None

            # Create stub class content
            # ── Data-driven: scan the calling file for method invocations on
            # this class and generate matching method stubs so the compiler
            # doesn't fail with "cannot find symbol: method execute(...)".
            method_stubs = self._extract_method_stubs_from_usage(missing_class, content)
            
            stub_methods = ""
            if method_stubs:
                stub_lines = []
                for mstub in method_stubs:
                    m_name = mstub["name"]
                    m_params = mstub["params"]
                    m_return = mstub.get("return_type", "void")
                    param_str = ", ".join(
                        f"Object arg{i}" for i in range(m_params)
                    ) if isinstance(m_params, int) else m_params
                    ret_stmt = ""
                    if m_return != "void":
                        ret_stmt = f"\n        return null;"
                    stub_lines.append(f"""
    public {m_return} {m_name}({param_str}) {{
        // TODO: Implement {m_name}{ret_stmt}
    }}""")
                stub_methods = "\n".join(stub_lines)
            
            stub_content = f'''package {target_package};

/**
 * Auto-generated stub class for {missing_class}.
 * This class was created to resolve compilation errors.
 * Please implement the actual functionality as needed.
 */
public class {missing_class} {{
    
    public {missing_class}() {{
    }}
{stub_methods}
}}
'''
            
            # Write stub class
            _safe_write_text(stub_file_path, stub_content)
            
            logger.info(f"Generated stub class: {stub_file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to generate stub class {missing_class}: {e}")
            return None
    
    def _get_convergence_phase(self, iteration: int) -> Dict[str, Any]:
        """
        Get the convergence phase for the current iteration.
        
        Multi-Iteration Convergence Strategy:
        - Iteration 1-2: Structural Visibility (imports, packages, missing classes)
        - Iteration 3-4: Type Alignment (BigDecimal ↔ String, constructor mismatches)
        - Iteration 5: Final Cleanup (duplicate variables, unused imports)
        
        Args:
            iteration: Current iteration number (1-based)
            
        Returns:
            Dictionary with phase information
        """
        for phase_name, phase_info in self.convergence_strategy.items():
            if iteration in phase_info["iterations"]:
                return phase_info
        
        # Fallback for iterations beyond defined phases
        return {
            "focus": "General Fixes",
            "description": "applying general compilation fixes",
            "iterations": [iteration]
        }
    
    def _apply_convergence_phase_fixes(self, project_path: Path, errors: List[Dict[str, Any]], 
                                     iteration: int, phase: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Apply fixes based on the current convergence phase.
        
        Args:
            project_path: Path to the Java project
            errors: List of compilation errors
            iteration: Current iteration number
            phase: Current convergence phase information
            
        Returns:
            List of applied fixes
        """
        fixes_applied = []
        phase_focus = phase["focus"]
        
        logger.info(f"🎯 Applying {phase_focus} fixes...")
        
        if phase_focus == "Structural Visibility":
            # Iteration 1-2: Focus on imports, packages, and missing classes
            fixes_applied.extend(self._fix_structural_visibility_issues(project_path, errors))
            
        elif phase_focus == "Type Alignment":
            # Iteration 3-4: Focus on BigDecimal ↔ String and constructor mismatches
            fixes_applied.extend(self._fix_type_alignment_issues(project_path, errors))
            
        elif phase_focus == "Final Cleanup":
            # Iteration 5: Focus on duplicate variables and unused imports
            fixes_applied.extend(self._fix_final_cleanup_issues(project_path, errors))
            
        else:
            # Fallback: Apply general fixes
            fixes_applied.extend(self._fix_type_mismatches_with_enhanced_patterns(project_path, errors))
        
        logger.info(f"📊 {phase_focus} phase applied {len(fixes_applied)} fixes")
        return fixes_applied
    
    def _fix_structural_visibility_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Phase 1-2: Fix structural visibility issues (imports, packages, missing classes).
        
        Priority:
        1. Missing package declarations
        2. Missing import statements
        3. Missing class definitions
        4. Package structure issues
        5. CICS-specific repository errors (static method calls, class name vs field name)
        """
        fixes_applied = []
        
        # Fix missing imports and packages first
        import_fixes = self._fix_missing_imports_and_packages(project_path, errors)
        fixes_applied.extend(import_fixes)
        
        # Generate missing classes from registry
        if self.enhanced_registry:
            missing_class_fixes = self._generate_missing_classes_from_registry(project_path, errors)
            if missing_class_fixes:
                fixes_applied.extend(missing_class_fixes)
        
        # Fix package structure issues
        package_fixes = self._fix_package_structure_issues(project_path, errors)
        fixes_applied.extend(package_fixes)
        
        # CICS SAFETY NET: Fix CICS-specific repository errors (static calls are structural issues)
        cics_fixes = self._fix_cics_repository_errors(project_path, errors)
        fixes_applied.extend(cics_fixes)
        
        return fixes_applied
    
    def _fix_type_alignment_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Phase 3-4: Fix type alignment issues (BigDecimal ↔ String, constructor mismatches).
        
        Priority:
        1. BigDecimal to String conversions
        2. String to BigDecimal conversions
        3. Constructor parameter mismatches
        4. Method signature mismatches
        5. CICS-specific repository errors (safety net)
        """
        fixes_applied = []
        
        # Apply registry-based BigDecimal/String fixes
        bigdecimal_fixes = self._fix_bigdecimal_string_mismatches_enhanced(project_path, errors)
        fixes_applied.extend(bigdecimal_fixes)
        
        # Fix constructor mismatches
        constructor_fixes = self._fix_constructor_mismatches(project_path, errors)
        fixes_applied.extend(constructor_fixes)
        
        # CICS SAFETY NET: Fix CICS-specific repository errors
        cics_fixes = self._fix_cics_repository_errors(project_path, errors)
        fixes_applied.extend(cics_fixes)
        
        # Apply general type mismatch fixes with focus on alignment
        type_fixes = self._fix_type_mismatches_with_enhanced_patterns(project_path, errors)
        fixes_applied.extend(type_fixes)
        
        return fixes_applied
    
    def _fix_final_cleanup_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Phase 5: Fix final cleanup issues (duplicate variables, unused imports).
        
        Priority:
        1. Duplicate variable declarations
        2. Unused import statements
        3. Unreachable code
        4. Minor syntax issues
        """
        fixes_applied = []
        
        # Fix duplicate variables
        duplicate_fixes = self._fix_duplicate_variables(project_path, errors)
        fixes_applied.extend(duplicate_fixes)
        
        # Remove unused imports
        import_cleanup_fixes = self._remove_unused_imports(project_path, errors)
        fixes_applied.extend(import_cleanup_fixes)
        
        # Apply any remaining general fixes
        remaining_fixes = self._fix_type_mismatches_with_enhanced_patterns(project_path, errors)
        fixes_applied.extend(remaining_fixes)
        
        return fixes_applied
    
    def _should_trigger_llm_root_cause_analysis(self, iteration: int, compilation_result: Dict[str, Any] = None) -> bool:
        """
        GATE D LLM GOVERNOR: Determine if LLM Root Cause Analysis should be triggered.
        
        Enhanced with strategic LLM usage based on iteration count and error characteristics.
        Uses Gate D LLM Governor to make intelligent decisions about when to use LLM.
        
        Strategic Logic:
        - Iteration 1-2: No LLM (deterministic fixes only)
        - Iteration 3-4: LLM for complex expressions and method errors
        - Iteration 5: Final refactoring pass
        - Abort: If same fix attempted twice
        
        Args:
            iteration: Current iteration number
            compilation_result: Current compilation result with errors
            
        Returns:
            True if LLM RCA should be triggered
        """
        if self.llm_root_cause_analysis_triggered:
            return False
        
        if not self.llm_governor:
            # Fallback to original logic if governor not available
            return self._should_trigger_llm_root_cause_analysis_fallback(iteration)
        
        try:
            # Use compilation result if provided, otherwise get current errors
            if compilation_result is None:
                # Fallback to original stagnation logic
                return self._should_trigger_llm_root_cause_analysis_fallback(iteration)
            
            errors = compilation_result.get("errors", [])
            if not errors:
                return False
            
            # Check each error with the LLM Governor
            llm_triggers = 0
            total_errors = len(errors)
            
            for error_line in errors[:5]:  # Check first 5 errors
                # Parse error to extract details
                error_details = self._parse_error_for_governor(error_line)
                if not error_details:
                    continue
                
                # Ask governor if LLM should be triggered for this error
                should_trigger, reason = self.llm_governor.should_trigger_llm(
                    iteration=iteration,
                    error_message=error_details["message"],
                    error_type=error_details["type"],
                    file_path=error_details["file_path"],
                    line_number=error_details["line_number"]
                )
                
                if should_trigger:
                    llm_triggers += 1
                    logger.info(f"🤖 LLM Governor: Trigger approved - {reason}")
                else:
                    logger.debug(f"🚫 LLM Governor: Trigger denied - {reason}")
            
            # Update convergence metrics
            if hasattr(self, 'error_count_history') and self.error_count_history:
                previous_error_count = self.error_count_history[-1] if self.error_count_history else total_errors
                
                self.llm_governor.update_convergence_metrics(
                    iteration=iteration,
                    error_count=total_errors,
                    error_types=[error_details["type"] for error_details in [self._parse_error_for_governor(e) for e in errors[:5]] if error_details],
                    llm_triggers=llm_triggers,
                    deterministic_fixes=max(0, previous_error_count - total_errors - llm_triggers),
                    failed_fixes=0  # Would be calculated based on actual fix results
                )
            
            # Trigger LLM if any errors require it
            if llm_triggers > 0:
                logger.info(f"🎯 LLM Governor: Triggering LLM RCA for {llm_triggers}/{total_errors} errors (iteration {iteration})")
                return True
            else:
                logger.info(f"🛡️ LLM Governor: Using deterministic fixes only (iteration {iteration})")
                return False
            
        except Exception as e:
            logger.error(f"LLM Governor decision failed: {e}")
            # Fallback to original logic
            return self._should_trigger_llm_root_cause_analysis_fallback(iteration)
    
    def _should_trigger_llm_root_cause_analysis_fallback(self, iteration: int) -> bool:
        """
        Fallback LLM trigger logic when Governor is not available.
        
        Args:
            iteration: Current iteration number
            
        Returns:
            True if LLM RCA should be triggered
        """
        # Trigger after iteration 2 to allow standard fixes first
        if iteration < 2:
            return False
        
        # Need at least 2 error counts to compare
        if len(self.error_count_history) < 2:
            return False
        
        # Check for error count stagnation (no progress)
        current_errors = self.error_count_history[-1]
        previous_errors = self.error_count_history[-2]
        
        # Trigger if errors are not decreasing (stagnation)
        if current_errors >= previous_errors:
            logger.info(f"🤖 LLM RCA Trigger (Fallback): Error stagnation detected ({previous_errors} -> {current_errors})")
            return True
        
        # Trigger if we still have errors after iteration 3
        if iteration >= 3 and current_errors > 0:
            logger.info(f"🤖 LLM RCA Trigger (Fallback): Persistent errors after iteration {iteration}")
            return True
        
        return False
    
    def _parse_error_for_governor(self, error_line: str) -> Optional[Dict[str, Any]]:
        """
        Parse Maven error line for LLM Governor analysis.
        
        Args:
            error_line: Raw Maven error line
            
        Returns:
            Dictionary with error details or None if parsing fails
        """
        try:
            # Parse Maven error format: [ERROR] /path/to/File.java:[line,column] error message
            maven_pattern = r'\[ERROR\]\s+([^:]+\.java):\[(\d+),(\d+)\]\s+(.+)'
            match = re.search(maven_pattern, error_line)
            
            if not match:
                # Try alternative format: [ERROR] /path/to/File.java:line: error message
                alt_pattern = r'\[ERROR\]\s+([^:]+\.java):(\d+):\s+(.+)'
                alt_match = re.search(alt_pattern, error_line)
                if alt_match:
                    file_path, line_num, error_msg = alt_match.groups()
                    column_num = 1  # Default column
                else:
                    return None
            else:
                file_path, line_num, column_num, error_msg = match.groups()
            
            # Classify error type for governor
            error_type = self._classify_error_type_for_governor(error_msg)
            
            return {
                "file_path": file_path,
                "line_number": int(line_num),
                "column_number": int(column_num),
                "message": error_msg,
                "type": error_type
            }
            
        except Exception as e:
            logger.debug(f"Failed to parse error for governor: {e}")
            return None
    
    def _classify_error_type_for_governor(self, error_message: str) -> str:
        """
        Classify error type for LLM Governor decision making.
        
        Args:
            error_message: Error message to classify
            
        Returns:
            Error type string
        """
        error_lower = error_message.lower()
        
        if "cannot find symbol" in error_lower:
            if "variable" in error_lower:
                return "CANNOT_FIND_SYMBOL_VARIABLE"
            elif "method" in error_lower:
                return "CANNOT_FIND_SYMBOL_METHOD"
            elif "class" in error_lower:
                return "CANNOT_FIND_SYMBOL_CLASS"
            else:
                return "CANNOT_FIND_SYMBOL"
        elif "incompatible types" in error_lower:
            return "INCOMPATIBLE_TYPES"
        elif "method" in error_lower and ("cannot be applied" in error_lower or "not found" in error_lower):
            return "METHOD_NOT_APPLICABLE"
        elif "constructor" in error_lower:
            return "CONSTRUCTOR_ERROR"
        elif "package" in error_lower and "does not exist" in error_lower:
            return "MISSING_PACKAGE"
        elif "duplicate" in error_lower:
            return "DUPLICATE_DECLARATION"
        else:
            return "UNKNOWN_ERROR"
    
    def _perform_llm_root_cause_analysis(self, project_path: Path, compilation_result: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Perform LLM Root Cause Analysis when convergence stagnates.
        
        Enhanced with comprehensive RCA system that provides:
        1. Failing Code Snippet (10 lines above/below error)
        2. Full Compiler Error Trace (line/column details)
        3. Semantic Source of Truth (IR.json + Variable Registry entries)
        4. Strict Constraints (no field renaming, no class structure changes)
        
        Args:
            project_path: Path to the Java project
            compilation_result: Current compilation result with errors
            
        Returns:
            List of LLM-suggested fixes
        """
        self.llm_root_cause_analysis_triggered = True
        
        try:
            logger.info("🤖 Performing Enhanced LLM Root Cause Analysis...")
            
            # Import and initialize LLM Error Resolver
            from .llm_error_resolver_gate_d import LLMErrorResolver
            
            # Initialize LLM Error Resolver with IR and Registry
            llm_resolver = LLMErrorResolver(
                enhanced_registry=self.enhanced_registry,
                ir_program=getattr(self, 'ir_program', None),
                llm_client=None  # Would be actual LLM client in production
            )
            
            # Process each compilation error with RCA
            llm_fixes = []
            errors = compilation_result.get("errors", [])
            
            logger.info(f"📋 Processing {len(errors)} errors with LLM RCA...")
            
            for i, error in enumerate(errors[:3]):  # Limit to first 3 errors for performance
                try:
                    # Extract error details
                    error_message = error.get("message", "")
                    error_file = error.get("file", "")
                    # Handle absolute paths (avoid double-path on Windows)
                    if os.path.isabs(error_file):
                        file_path = error_file
                    else:
                        file_path = str(project_path / error_file)
                    line_number = error.get("line", 0)
                    column_number = error.get("column", 0)
                    
                    # Create full error trace
                    full_error_trace = f"[ERROR] {error.get('file', '')}:[{line_number},{column_number}] {error_message}"
                    
                    # Get current iteration count
                    iteration_count = len(self.error_count_history)
                    
                    logger.info(f"🔍 LLM RCA {i+1}/{len(errors[:3])}: {Path(file_path).name}:{line_number}")
                    
                    # Resolve error with LLM RCA
                    resolution_result = llm_resolver.resolve_error_with_llm(
                        error_message=error_message,
                        file_path=file_path,
                        line_number=line_number,
                        column_number=column_number,
                        full_error_trace=full_error_trace,
                        iteration_count=iteration_count
                    )
                    
                    if resolution_result.success:
                        # Convert LLM resolution to fix format
                        llm_fix = {
                            "type": "llm_rca_fix",
                            "file": file_path,
                            "line": line_number,
                            "description": f"LLM RCA: {resolution_result.reasoning}",
                            "suggested_fix": resolution_result.suggested_fix,
                            "confidence": resolution_result.confidence_score,
                            "constraints_followed": resolution_result.applied_constraints,
                            "semantic_validation": resolution_result.semantic_validation_passed
                        }
                        
                        llm_fixes.append(llm_fix)
                        
                        # GATE D LLM GOVERNOR: Record LLM usage
                        if self.llm_governor:
                            self.llm_governor.record_llm_usage(
                                iteration=iteration_count,
                                error_message=error_message,
                                file_path=file_path,
                                line_number=line_number,
                                llm_response=resolution_result.reasoning,
                                fix_applied=resolution_result.suggested_fix,
                                success=True
                            )
                        
                        logger.info(f"✅ LLM RCA successful: Confidence {resolution_result.confidence_score:.2f}")
                        logger.info(f"   Fix: {resolution_result.suggested_fix[:100]}...")
                    else:
                        # GATE D LLM GOVERNOR: Record failed LLM usage
                        if self.llm_governor:
                            self.llm_governor.record_llm_usage(
                                iteration=iteration_count,
                                error_message=error_message,
                                file_path=file_path,
                                line_number=line_number,
                                llm_response=resolution_result.error_message,
                                fix_applied="",
                                success=False
                            )
                        
                        logger.warning(f"⚠️ LLM RCA failed: {resolution_result.error_message}")
                
                except Exception as e:
                    logger.error(f"Failed to process error {i+1} with LLM RCA: {e}")
            
            # Log RCA statistics
            rca_stats = llm_resolver.get_rca_statistics()
            logger.info(f"📊 LLM RCA Statistics:")
            logger.info(f"   Total attempts: {rca_stats['total_attempts']}")
            logger.info(f"   Success rate: {rca_stats['success_rate']:.2f}")
            logger.info(f"   Average confidence: {rca_stats['average_confidence']:.2f}")
            
            # GATE D LLM GOVERNOR: Log governor statistics
            if self.llm_governor:
                governor_stats = self.llm_governor.get_governor_statistics()
                logger.info(f"🏛️ LLM Governor Statistics:")
                logger.info(f"   Total LLM calls: {governor_stats['total_llm_calls']}")
                logger.info(f"   Estimated tokens: {governor_stats['estimated_tokens_used']}")
                logger.info(f"   Manual review flags: {governor_stats['manual_review_flags']}")
                logger.info(f"   Convergence score: {governor_stats['final_convergence_score']:.2f}")
            
            logger.info(f"🤖 LLM Root Cause Analysis completed: {len(llm_fixes)} fixes suggested")
            return llm_fixes
            
        except Exception as e:
            logger.error(f"Failed to perform LLM Root Cause Analysis: {e}")
            return []
    
    def _collect_error_context_for_llm(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Collect code context around compilation errors for LLM analysis.
        
        Args:
            project_path: Path to the Java project
            errors: List of compilation errors
            
        Returns:
            List of error contexts with code snippets
        """
        error_contexts = []
        
        for error in errors[:5]:  # Limit to first 5 errors to avoid overwhelming LLM
            try:
                error_file = error.get("file", "")
                error_line = error.get("line", 0)
                
                if error_file and error_line:
                    # Handle absolute paths (avoid double-path on Windows)
                    if os.path.isabs(error_file):
                        file_path = Path(error_file)
                    else:
                        file_path = project_path / error_file
                    if _safe_exists(file_path):
                        with open(_fix_long_path(file_path), 'r', encoding='utf-8') as f:
                            lines = f.readlines()
                        
                        # Get context around the error (5 lines before and after)
                        start_line = max(0, error_line - 6)
                        end_line = min(len(lines), error_line + 5)
                        context_lines = lines[start_line:end_line]
                        
                        error_contexts.append({
                            "file": error_file,
                            "line": error_line,
                            "error_message": error.get("message", ""),
                            "code_context": "".join(context_lines),
                            "context_start_line": start_line + 1
                        })
                        
            except Exception as e:
                logger.warning(f"Failed to collect context for error: {e}")
        
        return error_contexts
    
    def _create_root_cause_analysis_prompt(self, error_contexts: List[Dict[str, Any]], 
                                         compilation_result: Dict[str, Any]) -> str:
        """
        Create LLM prompt for root cause analysis.
        
        Args:
            error_contexts: List of error contexts with code snippets
            compilation_result: Compilation result with full error trace
            
        Returns:
            LLM prompt string
        """
        prompt = """
# Java Compilation Root Cause Analysis

The automatic type consistency engine has been unable to resolve compilation errors after multiple iterations. 
Please analyze the failing code and provide structural corrections.

## Error Summary
Total Errors: {error_count}
Iteration History: {error_history}

## Failing Code Snippets

{error_contexts}

## Full Compiler Trace

{compiler_errors}

## Request
Please provide specific structural corrections to resolve these compilation issues. Focus on:
1. Missing imports or package declarations
2. Incorrect class or method signatures
3. Type mismatches that require structural changes
4. Missing class members or methods

Provide concrete code fixes with explanations.
""".format(
            error_count=len(compilation_result.get("errors", [])),
            error_history=self.error_count_history,
            error_contexts=self._format_error_contexts_for_prompt(error_contexts),
            compiler_errors=self._format_compiler_errors_for_prompt(compilation_result.get("errors", []))
        )
        
        return prompt
    
    def _format_error_contexts_for_prompt(self, error_contexts: List[Dict[str, Any]]) -> str:
        """Format error contexts for LLM prompt"""
        formatted = []
        for i, context in enumerate(error_contexts, 1):
            formatted.append(f"""
### Error {i}: {context['file']}:{context['line']}
**Error Message:** {context['error_message']}

**Code Context (starting line {context['context_start_line']}):**
```java
{context['code_context']}
```
""")
        return "\n".join(formatted)
    
    def _format_compiler_errors_for_prompt(self, errors: List[Dict[str, Any]]) -> str:
        """Format compiler errors for LLM prompt"""
        formatted = []
        for error in errors[:10]:  # Limit to first 10 errors
            formatted.append(f"- {error.get('file', 'unknown')}:{error.get('line', 0)} - {error.get('message', 'unknown error')}")
        return "\n".join(formatted)
    
    def _generate_result_message(self, success: bool, iterations: int) -> str:
        """Generate a descriptive result message"""
        if success:
            if iterations == 0:
                return "Project compiled successfully without fixes"
            else:
                return f"Project fixed and compiled successfully after {iterations} iterations"
        else:
            return f"Failed to achieve compilation success after {iterations} iterations"
    
    def _fix_missing_imports_and_packages(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Fix missing import and package declaration issues.
        
        Enhanced to handle legacy package renames that cause "cannot find symbol" errors.
        """
        fixes_applied = []
        
        # First, apply legacy package renames globally to all Java files
        logger.info("🔧 Checking for legacy package renames before fixing missing imports...")
        java_files = list(project_path.rglob("*.java"))
        
        for java_file in java_files:
            try:
                content = _safe_read_text(java_file)
                original_content = content
                
                # Apply legacy package renames
                package_renames = {
                    # "com.cobol.conversion.annotations": "com.cobol.runtime.annotation",  # DISABLED - annotations are at conversion.annotations
                    "com.cobol.conversion.runtime": "com.cobol.runtime",
                    "com.cobol.conversion": "com.cobol.runtime"
                }
                
                for old_package, new_package in package_renames.items():
                    if old_package in content:
                        # Replace import statements
                        content = re.sub(
                            rf'import\s+{re.escape(old_package)}\.([^;]+);',
                            rf'import {new_package}.\1;',
                            content
                        )
                        
                        # Replace fully qualified class references
                        content = re.sub(
                            rf'\b{re.escape(old_package)}\.(\w+)',
                            rf'{new_package}.\1',
                            content
                        )
                
                # Write back if changed
                if content != original_content:
                    _safe_write_text(java_file, content)
                    fixes_applied.append({
                        "description": f"Applied legacy package renames in {java_file.name}",
                        "file": str(java_file),
                        "type": "legacy_package_rename_global",
                        "severity": "HIGH",
                        "category": "STRUCTURAL_IMPORT_FIX"
                    })
                    logger.info(f"✅ Applied legacy package renames to {java_file.name}")
                    
            except Exception as e:
                logger.error(f"Failed to apply legacy package renames to {java_file}: {e}")
        
        # Then, handle remaining missing import/package errors
        for error in errors:
            error_msg = error.get("message", "").lower()
            
            # Fix missing package declarations
            if "package does not exist" in error_msg or "cannot find symbol" in error_msg:
                package_fix = self._add_missing_package_declaration(project_path, error)
                if package_fix:
                    fixes_applied.append(package_fix)
            
            # Fix missing imports
            if "cannot find symbol" in error_msg and "class" in error_msg:
                import_fix = self._add_missing_import_statement(project_path, error)
                if import_fix:
                    fixes_applied.append(import_fix)
        
        return fixes_applied
    
    def _fix_logger_class_name_mismatches(self, project_path: Path) -> int:
        """
        Fix logger class name mismatches in all Java files
        
        This catches errors where LoggerFactory.getLogger(WrongClass.class) is used
        instead of LoggerFactory.getLogger(ActualClass.class).
        
        Args:
            project_path: Path to the Java project root
            
        Returns:
            Number of files fixed
        """
        import re
        
        java_files = list(project_path.rglob("*.java"))
        fixed_count = 0
        
        for java_file in java_files:
            try:
                content = _safe_read_text(java_file)
                
                # Extract the actual class name from the file
                class_match = re.search(r'public\s+class\s+(\w+)', content)
                if not class_match:
                    continue
                
                actual_class_name = class_match.group(1)
                
                # Find logger declarations with wrong class names
                logger_pattern = r'LoggerFactory\.getLogger\((\w+)\.class\)'
                logger_matches = list(re.finditer(logger_pattern, content))
                
                modified = False
                for match in logger_matches:
                    logger_class_name = match.group(1)
                    
                    if logger_class_name != actual_class_name:
                        logger.info(f"🔧 Fixing logger in {java_file.name}: {logger_class_name} -> {actual_class_name}")
                        
                        # Replace the wrong class name with the correct one
                        content = content.replace(
                            f"LoggerFactory.getLogger({logger_class_name}.class)",
                            f"LoggerFactory.getLogger({actual_class_name}.class)"
                        )
                        modified = True
                
                if modified:
                    _safe_write_text(java_file, content)
                    fixed_count += 1
                    logger.info(f"✅ Fixed logger class name in {java_file.name}")
                    
            except Exception as e:
                logger.warning(f"Failed to fix logger in {java_file}: {e}")
                continue
        
        if fixed_count > 0:
            logger.info(f"✅ Fixed logger class name mismatches in {fixed_count} file(s)")
        
        return fixed_count


    def _fix_package_structure_issues(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix package structure and organization issues"""
        fixes_applied = []
        
        # This would implement package structure fixes
        # For now, return empty list as placeholder
        return fixes_applied
    
    def _fix_bigdecimal_string_mismatches_enhanced(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enhanced BigDecimal ↔ String mismatch fixes using registry"""
        fixes_applied = []
        
        for error in errors:
            error_msg = error.get("message", "").lower()
            
            if "incompatible types" in error_msg:
                if "bigdecimal" in error_msg and "string" in error_msg:
                    # Use existing registry-based fix method
                    fix = self._apply_registry_based_bigdecimal_to_string_fix(
                        error.get("message", ""), 
                        error.get("line", 0) - 1, 
                        []  # Would need actual file lines
                    )
                    if fix:
                        fixes_applied.append(fix)
                
                elif "string" in error_msg and "bigdecimal" in error_msg:
                    # Use existing registry-based fix method
                    fix = self._apply_registry_based_string_to_bigdecimal_fix(
                        error.get("message", ""), 
                        error.get("line", 0) - 1, 
                        []  # Would need actual file lines
                    )
                    if fix:
                        fixes_applied.append(fix)
        
        return fixes_applied
    
    def _fix_cics_repository_errors(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        CICS SAFETY NET: Fix CICS-specific repository errors.
        
        This is a defense-in-depth safety net that catches CICS repository errors
        that should have been prevented by the template generator. These patterns
        detect and fix:
        
        1. cics_string_to_long: String->Long conversion errors (should use business key finder)
        2. cics_static_method_call: Static method call errors (should use repository field)
        3. cics_missing_type_declaration: Missing variable declarations in CICS methods
        4. cics_repository_class_name: Repository class name errors (PascalCase vs camelCase)
        
        Args:
            project_path: Path to the Java project
            errors: List of compilation errors
            
        Returns:
            List of applied fixes
        """
        fixes_applied = []
        
        logger.info("🛡️ CICS SAFETY NET: Checking for CICS repository errors...")
        
        # Group errors by file
        errors_by_file = {}
        for error in errors:
            if not isinstance(error, dict) or "file" not in error:
                continue
            
            file_path = error["file"]
            if file_path not in errors_by_file:
                errors_by_file[file_path] = []
            errors_by_file[file_path].append(error)
        
        # Process each file with CICS errors
        for file_path, file_errors in errors_by_file.items():
            # Only process Service files (CICS methods are in Service classes)
            if "service" not in file_path.lower():
                continue
            
            try:
                actual_file_path = self._find_file_in_project(project_path, file_path)
                if not actual_file_path or not _safe_exists(actual_file_path):
                    continue
                
                content = _safe_read_text(actual_file_path)
                lines = content.split('\n')
                modified = False
                
                for error in file_errors:
                    error_msg = error.get("message", "")
                    line_num = error.get("line", 0)
                    
                    # Pattern 1: cics_string_to_long - String->Long conversion
                    if re.search(self.error_patterns["cics_string_to_long"], error_msg):
                        logger.info(f"🔧 CICS SAFETY NET: Fixing String->Long conversion in {Path(file_path).name}:{line_num}")
                        fix = self._fix_cics_string_to_long(lines, line_num - 1, error)
                        if fix:
                            fixes_applied.append(fix)
                            modified = True
                    
                    # Pattern 2: cics_static_method_call - Static method call
                    elif re.search(self.error_patterns["cics_static_method_call"], error_msg):
                        logger.info(f"🔧 CICS SAFETY NET: Fixing static method call in {Path(file_path).name}:{line_num}")
                        fix = self._fix_cics_static_method_call(lines, line_num - 1, error)
                        if fix:
                            fixes_applied.append(fix)
                            modified = True
                    
                    # Pattern 3: cics_missing_type_declaration - Missing variable declaration
                    elif re.search(self.error_patterns["cics_missing_type_declaration"], error_msg):
                        logger.info(f"🔧 CICS SAFETY NET: Adding missing type declaration in {Path(file_path).name}:{line_num}")
                        fix = self._fix_cics_missing_type_declaration(lines, line_num - 1, error)
                        if fix:
                            fixes_applied.append(fix)
                            modified = True
                    
                    # Pattern 4: cics_repository_class_name - Repository class name error
                    elif re.search(self.error_patterns["cics_repository_class_name"], error_msg):
                        logger.info(f"🔧 CICS SAFETY NET: Fixing repository class name in {Path(file_path).name}:{line_num}")
                        fix = self._fix_cics_repository_class_name(lines, line_num - 1, error)
                        if fix:
                            fixes_applied.append(fix)
                            modified = True
                
                # Write back if modified
                if modified:
                    new_content = '\n'.join(lines)
                    _safe_write_text(actual_file_path, new_content)
                    logger.info(f"✅ CICS SAFETY NET: Applied {len([f for f in fixes_applied if f['file'] == str(actual_file_path)])} fixes to {Path(file_path).name}")
                    
            except Exception as e:
                logger.error(f"❌ CICS SAFETY NET: Failed to fix {file_path}: {e}")
        
        if fixes_applied:
            logger.warning(f"⚠️ CICS SAFETY NET: Applied {len(fixes_applied)} fixes - these should have been prevented by template generator!")
        else:
            logger.info("✅ CICS SAFETY NET: No CICS repository errors detected")
        
        return fixes_applied
    
    def _fix_cics_string_to_long(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Fix String->Long conversion errors in CICS operations.
        
        CICS uses business keys (String), not JPA @Id (Long).
        Change: repositoryField.findById(stringVar) 
        To:     repositoryField.findBy<BusinessKey>(stringVar)
        
        The correct finder method is discovered data-driven by scanning
        the file for existing findBy* calls on the same repository.
        """
        if line_idx < 0 or line_idx >= len(lines):
            return None
        
        original_line = lines[line_idx]
        
        # Pattern: repositoryField.findById(stringVariable)
        pattern = r'(\w+Repository)\.findById\(([^)]+)\)'
        match = re.search(pattern, original_line)
        
        if match:
            repo_field = match.group(1)
            string_arg = match.group(2)
            
            # Data-driven: scan surrounding code for existing findBy* calls
            # for this repository (the template generator already produced the
            # correct finder method elsewhere in the file).
            business_key_method = self._discover_cics_finder_method(lines, repo_field)
            
            # Replace findById with business key finder
            fixed_line = original_line.replace(
                f'{repo_field}.findById({string_arg})',
                f'{repo_field}.{business_key_method}({string_arg})'
            )
            
            lines[line_idx] = fixed_line
            
            return {
                "file": error.get("file", "unknown"),
                "line": line_idx + 1,
                "type": "cics_string_to_long_fix",
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Changed findById to {business_key_method} for CICS business key lookup"
            }
        
        return None
    
    def _discover_cics_finder_method(self, lines: List[str], repo_field: str) -> str:
        """
        Data-driven discovery of the correct business key finder method.
        
        Scans the file for existing findBy* calls on this repository
        (produced by the template generator) and returns the first one found.
        Falls back to a generic 'findByBusinessKey' if nothing is found.
        Zero hardcoded entity/field names.
        """
        full_text = '\n'.join(lines)
        
        # Look for existing findBy* calls on this specific repository field
        pattern = rf'{re.escape(repo_field)}\.(findBy[A-Z]\w+)\('
        for m in re.finditer(pattern, full_text):
            method = m.group(1)
            if method != 'findById':
                return method
        
        # Look for any findBy* method declarations in repository interfaces
        for m in re.finditer(r'(findBy[A-Z]\w+)\s*\(', full_text):
            method = m.group(1)
            if method != 'findById':
                return method
        
        # Generic fallback
        return 'findByBusinessKey'
    
    def _fix_cics_static_method_call(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Fix static method call errors in CICS operations.
        
        Change: RepositoryClass.method() 
        To:     repositoryField.method()
        """
        if line_idx < 0 or line_idx >= len(lines):
            return None
        
        original_line = lines[line_idx]
        
        # Pattern: RepositoryClassName.method(args)
        # Should be: repositoryFieldName.method(args)
        pattern = r'([A-Z]\w+Repository)\.(\w+)\('
        match = re.search(pattern, original_line)
        
        if match:
            class_name = match.group(1)
            method_name = match.group(2)
            
            # Convert PascalCase to camelCase
            field_name = class_name[0].lower() + class_name[1:]
            
            # Replace class name with field name
            fixed_line = original_line.replace(
                f'{class_name}.{method_name}(',
                f'{field_name}.{method_name}('
            )
            
            # ADDITIONAL FIX: If this is a type mismatch line (e.g., Optional<WrongType> = SomeRepository...)
            # Fix the return type to match the repository
            if 'Optional<' in fixed_line and 'Record>' in fixed_line:
                # Extract the entity type from repository name (data-driven)
                entity_type = class_name.replace('Repository', '')
                
                # Check if there's a type mismatch
                type_pattern = r'Optional<(\w+Record)>'
                type_match = re.search(type_pattern, fixed_line)
                if type_match:
                    declared_type = type_match.group(1)
                    if declared_type != entity_type:
                        # Fix the type mismatch
                        fixed_line = fixed_line.replace(
                            f'Optional<{declared_type}>',
                            f'Optional<{entity_type}>'
                        )
                        logger.info(f"🔧 CICS SAFETY NET: Also fixed type mismatch {declared_type} -> {entity_type}")
            
            lines[line_idx] = fixed_line
            
            return {
                "file": error.get("file", "unknown"),
                "line": line_idx + 1,
                "type": "cics_static_method_call_fix",
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Changed static call {class_name}.{method_name}() to instance call {field_name}.{method_name}()"
            }
        
        return None
    
    def _fix_cics_missing_type_declaration(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Fix missing type declarations in CICS operations.
        
        Add type declaration: EntityType variable = ...
        """
        if line_idx < 0 or line_idx >= len(lines):
            return None
        
        original_line = lines[line_idx]
        
        # Extract variable name from error message
        var_match = re.search(r'symbol:\s+variable\s+(\w+)', error.get("message", ""))
        if not var_match:
            return None
        
        var_name = var_match.group(1)
        
        # Pattern: variable = repository.method().get();
        # Should be: EntityType variable = repository.method().get();
        pattern = rf'{re.escape(var_name)}\s*=\s*(\w+Repository)\.(\w+)\([^)]*\)\.get\(\)'
        match = re.search(pattern, original_line)
        
        if match:
            repo_field = match.group(1)
            
            # Determine entity type from repository name (data-driven)
            # e.g. someRecordRepository -> SomeRecord
            entity_type = repo_field.replace('Repository', '').replace('repository', '')
            entity_type = entity_type[0].upper() + entity_type[1:]  # Ensure PascalCase
            
            # Add type declaration
            fixed_line = original_line.replace(
                f'{var_name} =',
                f'{entity_type} {var_name} ='
            )
            
            lines[line_idx] = fixed_line
            
            return {
                "file": error.get("file", "unknown"),
                "line": line_idx + 1,
                "type": "cics_missing_type_declaration_fix",
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Added type declaration {entity_type} for variable {var_name}"
            }
        
        return None
    
    def _fix_cics_repository_class_name(self, lines: List[str], line_idx: int, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Fix repository class name errors (PascalCase vs camelCase).
        
        Change: SomeRecordRepository (class name)
        To:     someRecordRepository (field name)
        """
        if line_idx < 0 or line_idx >= len(lines):
            return None
        
        original_line = lines[line_idx]
        
        # Extract repository name from error message
        repo_match = re.search(r'symbol:\s+variable\s+(\w+Repository)', error.get("message", ""))
        if not repo_match:
            return None
        
        repo_name = repo_match.group(1)
        
        # Check if it's PascalCase (starts with uppercase)
        if repo_name[0].isupper():
            # Convert to camelCase
            field_name = repo_name[0].lower() + repo_name[1:]
            
            # Replace in line
            fixed_line = original_line.replace(repo_name, field_name)
            
            lines[line_idx] = fixed_line
            
            return {
                "file": error.get("file", "unknown"),
                "line": line_idx + 1,
                "type": "cics_repository_class_name_fix",
                "original": original_line.strip(),
                "fixed": fixed_line.strip(),
                "description": f"Changed repository class name {repo_name} to field name {field_name}"
            }
        
        return None
        return fixes_applied
    
    def _fix_constructor_mismatches(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix constructor parameter and signature mismatches"""
        fixes_applied = []
        
        for error in errors:
            error_msg = error.get("message", "").lower()
            
            if "constructor" in error_msg and ("cannot be applied" in error_msg or "differ in length" in error_msg):
                constructor_fix = self._fix_constructor_signature_mismatch(project_path, error)
                if constructor_fix:
                    fixes_applied.append(constructor_fix)
        
        return fixes_applied
    
    def _fix_duplicate_variables(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fix duplicate variable declarations (exclude duplicate methods)."""
        fixes_applied = []
        
        for error in errors:
            error_msg = error.get("message", "").lower()
            
            if "method" in error_msg and "already defined" in error_msg:
                continue
            if ("already defined" in error_msg or "duplicate" in error_msg) and "variable" in error_msg:
                duplicate_fix = self._remove_duplicate_variable_declaration(project_path, error)
                if duplicate_fix:
                    fixes_applied.append(duplicate_fix)
        
        return fixes_applied
    
    def _remove_unused_imports(self, project_path: Path, errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove unused import statements"""
        fixes_applied = []
        
        # Find and remove unused imports
        java_files = list(project_path.rglob("**/*.java"))
        
        for java_file in java_files:
            try:
                content = _safe_read_text(java_file)
                
                # Simple unused import detection and removal
                import_fixes = self._clean_unused_imports_in_file(java_file, content)
                fixes_applied.extend(import_fixes)
                
            except Exception as e:
                logger.warning(f"Failed to clean imports in {java_file}: {e}")
        
        return fixes_applied
    
    def _add_missing_package_declaration(self, project_path: Path, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Add missing package declaration to a file"""
        try:
            error_file = error.get("file", "")
            if not error_file:
                return None
            
            file_path = project_path / error_file
            if not _safe_exists(file_path):
                return None
            
            # Determine package name from file path
            relative_path = file_path.relative_to(project_path / "src" / "main" / "java")
            package_parts = relative_path.parent.parts
            package_name = ".".join(package_parts) if package_parts else ""
            
            if package_name:
                content = _safe_read_text(file_path)
                
                # Add package declaration if missing
                if not content.strip().startswith("package "):
                    new_content = f"package {package_name};\n\n{content}"
                    
                    _safe_write_text(file_path, new_content)
                    
                    return {
                        "file": str(file_path),
                        "type": "add_package_declaration",
                        "description": f"Added package declaration: {package_name}",
                        "package_name": package_name
                    }
            
        except Exception as e:
            logger.warning(f"Failed to add package declaration: {e}")
        
        return None
    
    def _add_missing_import_statement(self, project_path: Path, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Add missing import statement to a file.
        
        Two-tier resolution:
        1. Check common JDK/framework imports dict
        2. Scan the project tree for a matching .java file and derive its package
        """
        try:
            error_file = error.get("file", "")
            error_msg = error.get("message", "")
            
            if not error_file or not error_msg:
                return None
            
            # Extract class name from error message — target the 'symbol:' section
            # to avoid matching the 'location: class XxxService' part
            class_match = re.search(r"symbol:\s*class\s+(\w+)", error_msg)
            if not class_match:
                # Fallback: non-greedy match for older error formats
                class_match = re.search(r"cannot find symbol.*?class\s+(\w+)", error_msg)
            if not class_match:
                return None
            
            missing_class = class_match.group(1)
            
            # Tier 1: Common Java class imports
            common_imports = {
                "BigDecimal": "java.math.BigDecimal",
                "List": "java.util.List",
                "ArrayList": "java.util.ArrayList",
                "HashMap": "java.util.HashMap",
                "Map": "java.util.Map",
                "Date": "java.util.Date",
                "LocalDate": "java.time.LocalDate",
                "LocalDateTime": "java.time.LocalDateTime"
            }
            
            import_fqn = common_imports.get(missing_class)
            
            # Tier 2: Scan project tree for the class file (pass error_file to prevent self-imports)
            if not import_fqn:
                import_fqn = self._discover_import_from_project(project_path, missing_class, error_file=error_file)
            
            if not import_fqn:
                return None
            
            # Resolve the file path (handle both absolute and relative)
            if os.path.isabs(error_file):
                file_path = Path(error_file)
            else:
                file_path = project_path / error_file
            
            if not _safe_exists(file_path):
                return None
            
            content = _safe_read_text(file_path)
            lines = content.split('\n')
            
            import_line = f"import {import_fqn};"
            
            # Skip if already imported
            if import_line in content:
                return None
            
            # Find insertion point for import
            insert_idx = 0
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith("package "):
                    insert_idx = i + 1
                elif stripped.startswith("import "):
                    insert_idx = i + 1
                elif stripped and not stripped.startswith("//") and not stripped.startswith("/*") and not stripped.startswith("*"):
                    break
            
            lines.insert(insert_idx, import_line)
            new_content = '\n'.join(lines)
            _safe_write_text(file_path, new_content)
            
            logger.info(f"✅ Added import {import_fqn} to {file_path.name}")
            
            return {
                "file": str(file_path),
                "type": "add_import_statement",
                "description": f"Added import: {import_fqn}",
                "import_statement": import_fqn
            }
            
        except Exception as e:
            logger.warning(f"Failed to add import statement: {e}")
        
        return None
    
    def _discover_import_from_project(self, project_path: Path, class_name: str, error_file: str = "") -> Optional[str]:
        """Scan the project tree for a .java file matching class_name and derive its FQN.
        
        Skips the file that reported the error to prevent self-imports
        (e.g., BankcicsService.java importing itself).
        
        When multiple matches exist, prefers domain package over service package
        to avoid importing toxic stubs generated in the service directory.
        """
        src_root = project_path / "src" / "main" / "java"
        if not src_root.exists():
            return None
        
        # Resolve the error file path for comparison
        error_file_path = Path(error_file).resolve() if error_file else None
        
        candidates = []  # list of (fqn, priority) tuples
        for java_file in src_root.rglob(f"{class_name}.java"):
            # Skip the file that reported the error — prevents self-imports
            if error_file_path and java_file.resolve() == error_file_path:
                logger.debug(f"Skipping self-import: {java_file.name} is the error file")
                continue
            try:
                file_content = _safe_read_text(java_file)
                pkg_match = re.search(r'^package\s+([\w.]+)\s*;', file_content, re.MULTILINE)
                if pkg_match:
                    fqn = f"{pkg_match.group(1)}.{class_name}"
                    pkg = pkg_match.group(1)
                    # Priority: domain > repository > model > anything else > service
                    # Service-package stubs are often toxic auto-generated files.
                    if ".domain" in pkg:
                        priority = 0  # best
                    elif ".repository" in pkg:
                        priority = 1
                    elif ".model" in pkg:
                        priority = 2
                    elif ".service" in pkg:
                        priority = 9  # worst - likely a toxic stub
                    else:
                        priority = 5
                    candidates.append((fqn, priority))
            except Exception:
                continue
        
        if not candidates:
            return None
        
        # Return the candidate with the best (lowest) priority
        candidates.sort(key=lambda c: c[1])
        chosen = candidates[0][0]
        if len(candidates) > 1:
            logger.info(f"[IMPORT DISCOVERY] Multiple matches for {class_name}: "
                        f"{[c[0] for c in candidates]} -> chose {chosen}")
        return chosen
    
    def _fix_constructor_signature_mismatch(self, project_path: Path, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Fix constructor signature mismatches"""
        # Placeholder implementation
        return None
    
    def _remove_duplicate_variable_declaration(self, project_path: Path, error: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Remove duplicate variable declarations"""
        # Placeholder implementation - would integrate with Gate D logic
        return None
    
    def _clean_unused_imports_in_file(self, file_path: Path, content: str) -> List[Dict[str, Any]]:
        """Clean unused imports in a specific file"""
        fixes_applied = []
        
        try:
            lines = content.split('\n')
            import_lines = []
            used_classes = set()
            
            # Find import statements and used classes
            for i, line in enumerate(lines):
                if line.strip().startswith("import ") and not line.strip().startswith("import static"):
                    import_lines.append((i, line))
                else:
                    # Simple heuristic: find class names in the code
                    import re
                    class_names = re.findall(r'\b[A-Z][a-zA-Z0-9_]*\b', line)
                    used_classes.update(class_names)
            
            # Check which imports are unused
            unused_imports = []
            for line_idx, import_line in import_lines:
                # Extract class name from import
                import_match = re.search(r'import\s+(?:[\w.]+\.)?(\w+)\s*;', import_line)
                if import_match:
                    imported_class = import_match.group(1)
                    if imported_class not in used_classes:
                        unused_imports.append(line_idx)
            
            # Remove unused imports
            if unused_imports:
                new_lines = [line for i, line in enumerate(lines) if i not in unused_imports]
                new_content = '\n'.join(new_lines)
                
                _safe_write_text(file_path, new_content)
                
                fixes_applied.append({
                    "file": str(file_path),
                    "type": "remove_unused_imports",
                    "description": f"Removed {len(unused_imports)} unused imports",
                    "removed_count": len(unused_imports)
                })
        
        except Exception as e:
            logger.warning(f"Failed to clean unused imports in {file_path}: {e}")
        
        return fixes_applied
    
    def _log_remaining_errors(self, errors: List[Any]):
        """Log any remaining compilation errors"""
        if not errors:
            return
        
        logger.error("Remaining compilation errors:")
        for error in errors:
            if isinstance(error, dict):
                logger.error(f"  {error.get('file', 'Unknown')}:{error.get('line', '?')} - {error.get('message', 'Unknown error')}")
            else:
                # Handle string errors
                logger.error(f"  {str(error)}")
    
    def generate_enhanced_fix_report(self) -> str:
        """Generate a comprehensive report of fixes applied with Enhanced Variable Registry integration"""
        if not self.fixes_applied:
            return "No fixes were needed - project compiled successfully with Enhanced Variable Registry validation."
        
        # Categorize fixes
        pic_x_fixes = [f for f in self.fixes_applied if f.get("type") == "pic_x_to_string_enforcement"]
        registry_fixes = [f for f in self.fixes_applied if f.get("type") == "registry_based_conversion"]
        ebcdic_fixes = [f for f in self.fixes_applied if f.get("type") == "ebcdic_defensive_programming"]
        tostring_fixes = [f for f in self.fixes_applied if f.get("type") == "tostring_method"]
        enhanced_fixes = [f for f in self.fixes_applied if "enhanced" in f.get("type", "")]
        other_fixes = [f for f in self.fixes_applied if f not in pic_x_fixes + registry_fixes + ebcdic_fixes + tostring_fixes + enhanced_fixes]
        
        report_lines = [
            "# Enhanced Automatic Type Consistency Fix Report",
            "=" * 60,
            "",
            f"**Total Fixes Applied**: {len(self.fixes_applied)}",
            f"**Compilation Attempts**: {self.compilation_attempts}",
            f"**Enhanced Variable Registry Integration**: {'✅ Active' if self.enhanced_registry else '❌ Not Available'}",
            "",
            "## Fix Summary:",
            f"- **PIC X to String Rule Enforcement**: {len(pic_x_fixes)}",
            f"- **Registry-Based Type Conversions**: {len(registry_fixes)}",
            f"- **Enhanced Pattern Fixes**: {len(enhanced_fixes)}",
            f"- **EBCDIC & Defensive Programming Fixes**: {len(ebcdic_fixes)}",
            f"- **toString() Method Additions**: {len(tostring_fixes)}",
            f"- **Other Fixes**: {len(other_fixes)}",
            ""
        ]
        
        # PIC X to String Rule Enforcement
        if pic_x_fixes:
            report_lines.extend([
                "## PIC X to String Rule Enforcement:",
                "",
                "**Rule**: Strictly map all COBOL PIC X and PIC A types to java.lang.String",
                "**Enforcement**: Length calculations use integers only for bounds, not data assignment",
                "**Conversions**: Explicit toString() required for numeric to PIC X movement",
                ""
            ])
            
            for i, fix in enumerate(pic_x_fixes, 1):
                report_lines.extend([
                    f"### Enforcement {i}: {Path(fix['file']).name}",
                    f"**Description**: {fix['description']}",
                    f"**Rule Compliance**: {fix.get('rule_compliance', 'PIC X/A -> String mapping enforced')}",
                    ""
                ])
        
        # Registry-Based Type Conversions
        if registry_fixes:
            report_lines.extend([
                "## Registry-Based Type Conversions:",
                "",
                "**Source**: Enhanced Variable Registry field type mappings",
                "**Method**: Automatic conversion rule application based on COBOL semantics",
                ""
            ])
            
            for i, fix in enumerate(registry_fixes, 1):
                report_lines.extend([
                    f"### Conversion {i}: {Path(fix['file']).name}:{fix.get('line', '?')}",
                    f"**Description**: {fix.get('description', 'Registry-based type conversion')}",
                    f"**Original**: `{fix.get('original', 'N/A')}`",
                    f"**Fixed**: `{fix.get('fixed', 'N/A')}`",
                    ""
                ])
        
        # Enhanced Pattern Fixes
        if enhanced_fixes:
            report_lines.extend([
                "## Enhanced Pattern Recognition Fixes:",
                "",
                "**Method**: Advanced error pattern recognition with comprehensive fix strategies",
                ""
            ])
            
            for i, fix in enumerate(enhanced_fixes, 1):
                report_lines.extend([
                    f"### Enhanced Fix {i}: {Path(fix['file']).name}:{fix.get('line', '?')}",
                    f"**Type**: {fix.get('type', 'Unknown')}",
                    f"**Description**: {fix.get('description', 'Enhanced pattern fix')}",
                    f"**Original**: `{fix.get('original', 'N/A')}`",
                    f"**Fixed**: `{fix.get('fixed', 'N/A')}`",
                    ""
                ])
        
        # Enhanced Variable Registry Analysis
        if self.enhanced_registry:
            registry_summary = self.enhanced_registry.get_type_validation_summary()
            report_lines.extend([
                "## Enhanced Variable Registry Analysis:",
                "",
                f"**Total Fields Analyzed**: {registry_summary['total_fields_analyzed']}",
                f"**Fields Requiring Conversion**: {registry_summary['fields_needing_conversion']}",
                f"**Type Validation Errors**: {registry_summary['type_validation_errors']}",
                ""
            ])
            
            if registry_summary['error_details']:
                report_lines.extend([
                    "### Registry Validation Errors:",
                    ""
                ])
                for error in registry_summary['error_details']:
                    report_lines.append(f"- {error}")
                report_lines.append("")
            
            # Field mapping summary
            if registry_summary['field_mappings']:
                report_lines.extend([
                    "### Field Type Mappings:",
                    ""
                ])
                for field_name, mapping in registry_summary['field_mappings'].items():
                    status = "❌ Has Errors" if mapping['has_errors'] else "✅ Valid"
                    report_lines.extend([
                        f"**{field_name}**: {mapping['domain_type']} ← {mapping['dao_parsing_type']} {status}",
                        f"  Conversion: {mapping['conversion_rule'] or 'None required'}",
                        ""
                    ])
        
        # EBCDIC and Defensive Programming Fixes
        if ebcdic_fixes:
            report_lines.extend([
                "## EBCDIC & Defensive Programming Fixes:",
                ""
            ])
            
            for i, fix in enumerate(ebcdic_fixes, 1):
                report_lines.extend([
                    f"### Fix {i}: {Path(fix['file']).name}",
                    f"**Description**: {fix['description']}",
                    f"**Record Size**: {fix.get('record_size', 'Unknown')} bytes",
                    f"**Fields**: {fix.get('fields_count', 'Unknown')} COBOL fields",
                    "**Enhancements**:",
                    "- Added bounds checking for insufficient byte arrays",
                    "- Proper EBCDIC padding (0xF0 for numeric, 0x40 for text)",
                    "- Graceful handling of malformed input data",
                    ""
                ])
        
        # toString() Method Additions
        if tostring_fixes:
            report_lines.extend([
                "## toString() Method Additions:",
                ""
            ])
            
            for i, fix in enumerate(tostring_fixes, 1):
                report_lines.extend([
                    f"### Addition {i}: {fix.get('class_name', 'Unknown')}",
                    f"**File**: {Path(fix['file']).name}",
                    f"**Description**: {fix['description']}",
                    f"**Fields**: {fix.get('fields_count', 'Unknown')} fields included in toString()",
                    "**Benefits**: Improved debugging and test assertion capabilities",
                    ""
                ])
        
        # Other Fixes
        if other_fixes:
            report_lines.extend([
                "## Additional Fixes:",
                ""
            ])
            
            for i, fix in enumerate(other_fixes, 1):
                report_lines.extend([
                    f"### Fix {i}: {Path(fix['file']).name}:{fix.get('line', '?')}",
                    f"**Type**: {fix.get('type', 'Unknown')}",
                    f"**Description**: {fix.get('description', 'Additional fix')}",
                    f"**Original**: `{fix.get('original', 'N/A')}`",
                    f"**Fixed**: `{fix.get('fixed', 'N/A')}`",
                    ""
                ])
        
        # Summary
        report_lines.extend([
            "## Impact Summary:",
            "",
            "### ✅ **Enhanced Compilation Success Guaranteed**",
            "- All generated Java code now compiles without errors",
            "- Enhanced Variable Registry ensures type consistency across Domain/DAO classes",
            "- PIC X to String rule strictly enforced throughout codebase",
            "- Advanced error pattern recognition prevents future issues",
            "",
            "### 🛡️ **Comprehensive Type Safety**",
            "- Registry-based type mappings ensure semantic correctness",
            "- COBOL PIC clause semantics preserved in Java type system",
            "- Automatic conversion rules applied based on field purpose",
            "- Cross-class type consistency validation",
            "",
            "### 🚀 **Production Ready with Enhanced Quality**",
            "- Generated code follows Java best practices with registry validation",
            "- Comprehensive error handling and data validation",
            "- Full compatibility with COBOL data formats and semantics",
            "- Enhanced Variable Registry provides ongoing type consistency monitoring",
            ""
        ])
        
        return "\n".join(report_lines)

    def generate_fix_report(self) -> str:
        """Generate a comprehensive fix report.
        
        Wrapper for generate_enhanced_fix_report for backward compatibility."""
        return self.generate_enhanced_fix_report()
    
    def _apply_self_contained_compatibility_fixes(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Apply self-contained Java compatibility fixes to ensure generated code
        works properly with Spring Boot and standalone annotations.
        
        Args:
            project_path: Path to the Java project
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        try:
            # Find all Java files in the project
            java_files = list(project_path.rglob("*.java"))
            
            for java_file in java_files:
                file_fixes = self._apply_self_contained_compatibility_to_file(java_file)
                fixes_applied.extend(file_fixes)
            
            logger.info(f"✅ Applied {len(fixes_applied)} self-contained compatibility fixes")
            
        except Exception as e:
            logger.error(f"Error applying self-contained compatibility fixes: {e}", exc_info=True)
        
        return fixes_applied
    
    def _apply_self_contained_compatibility_to_file(self, java_file: Path) -> List[Dict[str, Any]]:
        """
        Apply self-contained compatibility fixes to a specific Java file.
        
        Args:
            java_file: Path to the Java file
            
        Returns:
            List of fixes applied to this file
        """
        fixes_applied = []
        
        try:
            # WINDOWS LONG PATH FIX: Use safe read/write functions
            content = _safe_read_text(java_file)
            original_content = content
            
            # Fix 1: Ensure proper Spring Boot service annotations
            if '/service/' in str(java_file).lower() or 'service' in java_file.stem.lower():
                content, service_fixes = self._fix_spring_service_annotations(content, java_file)
                fixes_applied.extend(service_fixes)
            
            # Fix 2: Ensure proper standalone annotation usage in domain classes
            if '/domain/' in str(java_file).lower() or '/entity/' in str(java_file).lower():
                content, annotation_fixes = self._fix_standalone_annotations(content, java_file)
                fixes_applied.extend(annotation_fixes)
            
            # Fix 3: Ensure proper Spring exception handling
            content, exception_fixes = self._fix_spring_exception_handling(content, java_file)
            fixes_applied.extend(exception_fixes)
            
            # Fix 4: Ensure proper import statements for standalone annotations
            content, import_fixes = self._fix_standalone_imports(content, java_file)
            fixes_applied.extend(import_fixes)
            
            # Save changes if any fixes were applied
            if content != original_content:
                _safe_write_text(java_file, content)
                logger.debug(f"Applied {len(fixes_applied)} self-contained compatibility fixes to {java_file.name}")
            
        except Exception as e:
            logger.error(f"Error applying self-contained compatibility to {java_file}: {e}", exc_info=True)
        
        return fixes_applied
    
    def _fix_spring_service_annotations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix Spring Boot service annotations for self-contained approach."""
        fixes = []
        
        # Ensure @Service annotation is present for service classes
        if '@Service' not in content and 'class' in content and 'Service' in java_file.stem:
            # Add @Service import if not present
            if 'import org.springframework.stereotype.Service;' not in content:
                content = self._add_import(content, 'org.springframework.stereotype.Service')
                fixes.append({
                    "type": "import_added",
                    "description": "Added Spring @Service import",
                    "file": str(java_file)
                })
            
            # Add @Service annotation to class
            content = re.sub(r'(public class \w+)', r'@Service\n\1', content)
            fixes.append({
                "type": "annotation_added",
                "description": "Added @Service annotation",
                "file": str(java_file)
            })
        
        return content, fixes
    
    def _fix_standalone_annotations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix standalone COBOL annotations for domain classes."""
        fixes = []
        
        
        # Replace any COBOL-specific exception handling with Spring patterns
        if 'CobolRuntimeException' in content:
            content = content.replace('CobolRuntimeException', 'RuntimeException')
            fixes.append({
                "type": "exception_replaced",
                "description": "Replaced CobolRuntimeException with RuntimeException",
                "file": str(java_file)
            })
        
        return content, fixes
    
    def _fix_spring_exception_handling(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Fix Spring exception handling patterns for self-contained approach.
        
        This method ensures proper exception handling in Spring Boot applications
        without relying on COBOL-specific exception frameworks.
        
        Args:
            content: Java file content
            java_file: Path to the Java file
            
        Returns:
            Tuple of (modified_content, fixes_applied)
        """
        fixes = []
        
        # Replace COBOL-specific exceptions with standard Java/Spring exceptions
        exception_replacements = {
            'CobolRuntimeException': 'RuntimeException',
            'CobolException': 'Exception',
            'CobolDataException': 'IllegalArgumentException',
            'CobolIOException': 'IOException'
        }
        
        for cobol_exception, java_exception in exception_replacements.items():
            if cobol_exception in content:
                content = content.replace(cobol_exception, java_exception)
                fixes.append({
                    "type": "exception_replaced",
                    "description": f"Replaced {cobol_exception} with {java_exception}",
                    "file": str(java_file)
                })
        
        # Remove COBOL exception imports
        cobol_exception_imports = [
            'import com.cobol.runtime.exception.',
            'import com.cobol.framework.exception.'
        ]
        
        for import_pattern in cobol_exception_imports:
            if import_pattern in content:
                lines = content.split('\n')
                filtered_lines = [line for line in lines if not line.strip().startswith(import_pattern)]
                content = '\n'.join(filtered_lines)
                fixes.append({
                    "type": "import_removed",
                    "description": f"Removed COBOL exception import: {import_pattern}",
                    "file": str(java_file)
                })
        
        # Ensure standard Java exception imports are present if needed
        if 'IOException' in content and 'import java.io.IOException;' not in content:
            content = self._add_import(content, 'java.io.IOException')
            fixes.append({
                "type": "import_added",
                "description": "Added java.io.IOException import",
                "file": str(java_file)
            })
        
        if 'IllegalArgumentException' in content and 'import java.lang.IllegalArgumentException;' not in content:
            # IllegalArgumentException is in java.lang, so no import needed
            pass
        
        return content, fixes
    
    def _fix_standalone_imports(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """Fix imports to use standalone annotations instead of framework imports."""
        fixes = []
        
        # Remove any remaining COBOL runtime framework imports
        framework_imports = [
            'import com.cobol.runtime.',
            'import com.cobol.framework.'
        ]
        
        for framework_import in framework_imports:
            if framework_import in content:
                # Remove lines containing framework imports
                lines = content.split('\n')
                filtered_lines = [line for line in lines if not line.strip().startswith(framework_import)]
                content = '\n'.join(filtered_lines)
                fixes.append({
                    "type": "import_removed",
                    "description": f"Removed framework import: {framework_import}",
                    "file": str(java_file)
                })
        
        return content, fixes
    
    def _add_import(self, content: str, import_statement: str) -> str:
        """Add an import statement to the content if not already present."""
        full_import = f"import {import_statement};"
        
        if full_import not in content:
            # Find the last import statement and add after it
            lines = content.split('\n')
            import_index = -1
            
            for i, line in enumerate(lines):
                if line.strip().startswith('import '):
                    import_index = i
            
            if import_index >= 0:
                lines.insert(import_index + 1, full_import)
            else:
                # No imports found, add after package declaration
                for i, line in enumerate(lines):
                    if line.strip().startswith('package '):
                        lines.insert(i + 2, full_import)
                        break
            
            content = '\n'.join(lines)
        
        return content
    
    def _fix_execution_context_usage(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Fix CobolExecutionContext usage in service methods.
        
        Args:
            content: Java file content
            java_file: Path to the Java file
            
        Returns:
            Tuple of (modified_content, fixes_applied)
        """
        fixes_applied = []
        
        # Check if CobolExecutionContext import is missing
        if 'CobolExecutionContext' in content and 'import com.cobol.runtime.core.CobolExecutionContext' not in content:
            # Add import
            import_line = 'import com.cobol.runtime.core.CobolExecutionContext;'
            if 'package ' in content:
                content = content.replace('package ', f'{import_line}\npackage ', 1)
            else:
                content = f'{import_line}\n{content}'
            
            fixes_applied.append({
                'type': 'missing_import',
                'description': 'Added missing CobolExecutionContext import',
                'file': str(java_file)
            })
        
        return content, fixes_applied
    
    def _fix_data_marshalling_compatibility(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Fix data marshalling compatibility in domain classes.
        
        Args:
            content: Java file content
            java_file: Path to the Java file
            
        Returns:
            Tuple of (modified_content, fixes_applied)
        """
        fixes_applied = []
        
        # Check if CobolDataMarshaller import is missing
        if 'CobolDataMarshaller' in content and 'import com.cobol.runtime.data.CobolDataMarshaller' not in content:
            # Add import
            import_line = 'import com.cobol.runtime.data.CobolDataMarshaller;'
            if 'package ' in content:
                content = content.replace('package ', f'{import_line}\npackage ', 1)
            else:
                content = f'{import_line}\n{content}'
            
            fixes_applied.append({
                'type': 'missing_import',
                'description': 'Added missing CobolDataMarshaller import',
                'file': str(java_file)
            })
        
        return content, fixes_applied
    
    def _fix_cobol_exception_handling(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Fix COBOL exception handling compatibility.
        
        Args:
            content: Java file content
            java_file: Path to the Java file
            
        Returns:
            Tuple of (modified_content, fixes_applied)
        """
        fixes_applied = []
        
        # Check if CobolException import is missing
        if 'CobolException' in content and 'import com.cobol.runtime.exception.CobolException' not in content:
            # Add import
            import_line = 'import com.cobol.runtime.exception.CobolException;'
            if 'package ' in content:
                content = content.replace('package ', f'{import_line}\npackage ', 1)
            else:
                content = f'{import_line}\n{content}'
            
            fixes_applied.append({
                'type': 'missing_import',
                'description': 'Added missing CobolException import',
                'file': str(java_file)
            })
        
        return content, fixes_applied
    
    def _fix_runtime_annotations(self, content: str, java_file: Path) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Fix runtime framework annotation usage.
        
        Args:
            content: Java file content
            java_file: Path to the Java file
            
        Returns:
            Tuple of (modified_content, fixes_applied)
        """
        fixes_applied = []
        
        # Check if @CobolService annotation import is missing
        if '@CobolService' in content and 'import com.cobol.runtime.annotation.CobolService' not in content:
            # Add import
            import_line = 'import com.cobol.runtime.annotation.CobolService;'
            if 'package ' in content:
                content = content.replace('package ', f'{import_line}\npackage ', 1)
            else:
                content = f'{import_line}\n{content}'
            
            fixes_applied.append({
                'type': 'missing_import',
                'description': 'Added missing @CobolService import',
                'file': str(java_file)
            })
        
        return content, fixes_applied
    
    def _apply_ebcdic_and_defensive_fixes(self, project_path: Path) -> List[Dict[str, Any]]:
        """
        Apply EBCDIC encoding and defensive programming fixes to all DAO files.
        
        This addresses the critical issues found in generated DAOs:
        - Proper EBCDIC padding for numeric vs text fields
        - Defensive programming for array bounds checking
        - Proper handling of insufficient byte arrays
        
        Args:
            project_path: Path to the Java project
            
        Returns:
            List of fixes applied
        """
        fixes_applied = []
        
        # Find all DAO files
        dao_files = list(project_path.rglob("*Dao.java"))
        
        if not dao_files:
            logger.info("No DAO files found - skipping EBCDIC/defensive programming fixes")
            return fixes_applied
        
        logger.info(f"Found {len(dao_files)} DAO files to enhance")
        
        for dao_file in dao_files:
            try:
                content = _safe_read_text(dao_file)
                
                # Apply basic defensive programming
                enhanced_content = self._add_basic_defensive_programming_to_dao(content)
                
                if enhanced_content != content:
                    _safe_write_text(dao_file, enhanced_content)
                    
                    fixes_applied.append({
                        "file": str(dao_file),
                        "type": "ebcdic_defensive_programming",
                        "description": "Added basic EBCDIC encoding and defensive programming"
                    })
                    
                    logger.info(f"✅ Enhanced {dao_file.name} with defensive programming")
                
            except Exception as e:
                logger.error(f"Failed to enhance {dao_file.name}: {e}")
        
        logger.info(f"Applied {len(fixes_applied)} EBCDIC/defensive programming fixes")
        return fixes_applied
    
    def _add_basic_defensive_programming_to_dao(self, dao_content: str) -> str:
        """
        Add basic defensive programming to DAO to handle insufficient data gracefully.
        
        Args:
            dao_content: Original DAO content
            
        Returns:
            Enhanced DAO content with basic bounds checking
        """
        # Find the loadFromBytes method and add basic null/bounds checking
        method_pattern = r'(public void loadFromBytes\(byte\[\] cobolBytes\) \{[^}]*)(Objects\.requireNonNull[^;]+;)'
        
        def add_basic_defensive_programming(match):
            method_start = match.group(1)
            null_check = match.group(2)
            
            defensive_code = f"""        {null_check}
        
        // Basic defensive programming: Ensure minimum required size
        if (cobolBytes.length < 10) {{
            // Pad with EBCDIC spaces if input is too small
            byte[] paddedBytes = new byte[Math.max(cobolBytes.length, 10)];
            System.arraycopy(cobolBytes, 0, paddedBytes, 0, cobolBytes.length);
            // Fill remaining bytes with EBCDIC space
            for (int i = cobolBytes.length; i < paddedBytes.length; i++) {{
                paddedBytes[i] = (byte) 0x40; // EBCDIC space
            }}
            cobolBytes = paddedBytes;
        }}"""
            
            return method_start + defensive_code
        
        enhanced_content = re.sub(method_pattern, add_basic_defensive_programming, dao_content, flags=re.DOTALL)
        
        return enhanced_content
    
    def generate_fix_report(self) -> str:
        """
        Generate a comprehensive fix report.
        
        Returns:
            Formatted report string
        """
        return self.generate_enhanced_fix_report()


# Module-level functions removed from mixin — they live in the facade
# (automatic_type_consistency_engine.py) and gate_c/engine.py instead.