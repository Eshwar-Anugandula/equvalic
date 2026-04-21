#!/usr/bin/env python3
"""
Gate D LLM Governor - Convergence & Loop Protection System with Persistent Storage

This module implements strategic LLM usage controls to prevent infinite token consumption
and ensure convergence in Gate D error resolution. The governor manages when and how
LLM systems are triggered based on iteration count and error patterns.

Key Features:
1. Iteration-Based LLM Triggering Strategy
2. Deterministic vs LLM Decision Logic
3. Loop Detection and Prevention
4. Manual Review Flagging
5. Token Usage Optimization
6. Convergence Monitoring
7. **PERSISTENT STORAGE** - Remembers previous attempts across restarts

Strategic LLM Usage:
- Iteration 1-2: No LLM - Use deterministic regex/registry fixes
- Iteration 3-4: Trigger LLM for complex expressions and method errors
- Iteration 5: Final 'Refactoring Pass' if build still fails
- Abort Rule: Same incorrect fix twice -> Manual Review flag

Persistent Storage:
- Saves LLM usage history to JSON file
- Prevents repeated token consumption on same files after crashes/restarts
- Maintains manual review flags across sessions
- Tracks convergence metrics for analysis
"""

import re
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple, Set
from dataclasses import dataclass, field, asdict
from enum import Enum
import hashlib
from datetime import datetime
import os
from utils.path_utils import safe_open

logger = logging.getLogger(__name__)


class LLMTriggerPhase(Enum):
    """Phases of LLM triggering based on iteration count"""
    DETERMINISTIC_ONLY = "deterministic_only"      # Iterations 1-2
    SELECTIVE_LLM = "selective_llm"                # Iterations 3-4
    FINAL_REFACTORING = "final_refactoring"        # Iteration 5
    MANUAL_REVIEW = "manual_review"                # Abort condition


class ErrorComplexity(Enum):
    """Error complexity levels for LLM triggering decisions"""
    SIMPLE = "simple"                              # Regex/registry fixable
    MODERATE = "moderate"                          # May need LLM in selective phase
    COMPLEX = "complex"                            # Requires LLM analysis
    CRITICAL = "critical"                          # Needs immediate LLM attention


@dataclass
class LLMUsageRecord:
    """Record of LLM usage for tracking and loop detection"""
    iteration: int
    error_hash: str
    error_message: str
    llm_response: str
    fix_applied: str
    success: bool
    timestamp: str
    file_path: str
    line_number: int


@dataclass
class ConvergenceMetrics:
    """Metrics for tracking convergence progress"""
    iteration: int
    error_count: int
    error_types: List[str]
    llm_triggers: int
    deterministic_fixes: int
    failed_fixes: int
    convergence_score: float
    stagnation_detected: bool


@dataclass
class ManualReviewFlag:
    """Flag for files requiring manual review"""
    file_path: str
    reason: str
    error_pattern: str
    failed_attempts: int
    llm_responses: List[str]
    timestamp: str
    severity: str


class GateDLLMGovernor:
    """
    Gate D LLM Governor - Strategic LLM Usage and Convergence Protection with Persistent Storage
    
    Manages when and how LLM systems are triggered in Gate D to prevent infinite
    token consumption while ensuring effective error resolution convergence.
    
    Strategic Phases:
    1. Deterministic Phase (Iterations 1-2): Regex/registry fixes only
    2. Selective LLM Phase (Iterations 3-4): LLM for complex errors only
    3. Final Refactoring Phase (Iteration 5): Comprehensive LLM analysis
    4. Manual Review Phase: Abort and flag for human intervention
    
    Persistent Storage Features:
    - Saves all LLM usage to JSON file for crash recovery
    - Prevents repeated token consumption on same files
    - Maintains manual review flags across sessions
    - Tracks convergence metrics for analysis
    """
    
    def __init__(self, max_iterations: int = 5, max_llm_attempts_per_error: int = 2, 
                 persistence_file: Optional[str] = None):
        self.max_iterations = max_iterations
        self.max_llm_attempts_per_error = max_llm_attempts_per_error
        
        # Persistent storage configuration
        self.persistence_file = persistence_file or "gate_d_llm_governor_data.json"
        self.persistence_path = Path(self.persistence_file)
        
        # LLM usage tracking
        self.llm_usage_history: List[LLMUsageRecord] = []
        self.error_fix_attempts: Dict[str, List[LLMUsageRecord]] = {}
        
        # Convergence monitoring
        self.convergence_history: List[ConvergenceMetrics] = []
        self.manual_review_flags: List[ManualReviewFlag] = []
        
        # Loop detection
        self.repeated_fixes: Dict[str, int] = {}
        self.failed_fix_patterns: Set[str] = set()
        
        # Token usage optimization
        self.total_llm_calls = 0
        self.total_tokens_estimated = 0
        
        # Session tracking
        self.session_id = self._generate_session_id()
        self.session_start_time = datetime.now().isoformat()
        
        # Error complexity patterns for strategic triggering
        self.complexity_patterns = self._initialize_complexity_patterns()
        
        # Deterministic fix patterns (no LLM needed)
        self.deterministic_patterns = self._initialize_deterministic_patterns()
        
        # Load persistent data on initialization
        self._load_persistent_data()
        
        logger.info(f"🏛️ Gate D LLM Governor initialized with persistent storage: {self.persistence_file}")
        logger.info(f"   Session ID: {self.session_id}")
        logger.info(f"   Loaded {len(self.llm_usage_history)} previous LLM usage records")
        logger.info(f"   Loaded {len(self.manual_review_flags)} manual review flags")
    
    def should_trigger_llm(self, iteration: int, error_message: str, error_type: str,
                          file_path: str, line_number: int,
                          stagnation_count: int = 0) -> Tuple[bool, str]:
        """
        Determine if LLM should be triggered based on iteration and error characteristics.

        Phase boundaries are **stagnation-driven** (not fixed iteration numbers).
        ``stagnation_count`` must be passed by the caller — it is incremented in
        ``_run_gate_d_healing_pipeline`` each time delta == 0.

        Strategic Decision Logic:
        - stagnation_count == 0  (DETERMINISTIC_ONLY): no LLM
        - stagnation_count == 1  (SELECTIVE_LLM): LLM for complex/type errors only
        - stagnation_count >= 2  (FINAL_REFACTORING): broad LLM
        - Abort: If same fix attempted twice (including previous sessions)
        """
        try:
            error_hash = self._generate_error_hash(error_message, file_path, line_number)

            persistent_check = self._check_persistent_attempts(error_hash, error_message, file_path)
            if persistent_check[0]:
                return False, persistent_check[1]

            abort_check = self._check_abort_conditions(error_hash, error_message, file_path)
            if abort_check[0]:
                return False, abort_check[1]

            phase = self._get_llm_trigger_phase(iteration, stagnation_count)

            if phase == LLMTriggerPhase.DETERMINISTIC_ONLY:
                return False, f"Deterministic phase (stagnation={stagnation_count}): Using regex/registry fixes only"

            elif phase == LLMTriggerPhase.SELECTIVE_LLM:
                return self._should_trigger_selective_llm(error_message, error_type, iteration)

            elif phase == LLMTriggerPhase.FINAL_REFACTORING:
                return True, f"Final refactoring phase (stagnation={stagnation_count}): Comprehensive LLM analysis"

            elif phase == LLMTriggerPhase.MANUAL_REVIEW:
                self._flag_for_manual_review(error_message, file_path, "Max iterations exceeded")
                return False, f"Manual review required: Max iterations ({self.max_iterations}) exceeded"

            else:
                return False, f"Unknown phase: {phase}"

        except Exception as e:
            logger.error(f"LLM Governor decision failed: {e}")
            return False, f"Governor error: {str(e)}"
    
    def can_use_deterministic_fix(self, error_message: str, error_type: str) -> Tuple[bool, str]:
        """
        Check if error can be fixed using deterministic methods (regex/registry).
        
        Args:
            error_message: Compilation error message
            error_type: Type of error
            
        Returns:
            Tuple of (can_fix_deterministically, fix_type)
        """
        # Check for simple registry-based fixes first (case insensitive)
        error_lower = error_message.lower()
        if re.search(r"cannot find symbol.*variable", error_lower):
            return True, "registry_field_lookup"
        
        # Check for simple import fixes (case insensitive)
        if re.search(r"package.*does not exist", error_lower):
            return True, "missing_import"
        
        # Check deterministic fix patterns using regex (original case)
        for pattern_name, patterns in self.deterministic_patterns.items():
            for pattern in patterns:
                if re.search(pattern, error_message):
                    return True, pattern_name
        
        return False, "requires_llm_analysis"
    
    def assess_error_complexity(self, error_message: str, code_context: str = "") -> ErrorComplexity:
        """
        Assess the complexity level of an error for LLM triggering decisions.
        
        Args:
            error_message: Compilation error message
            code_context: Surrounding code context
            
        Returns:
            Error complexity level
        """
        complexity_score = 0
        error_lower = error_message.lower()
        context_lower = code_context.lower()
        
        # Simple error indicators (score 0-1)
        simple_indicators = [
            r"cannot find symbol.*variable",
            r"package.*does not exist",
            r"duplicate variable",
            r"variable already defined"
        ]
        
        # Moderate error indicators (score 2-3)
        moderate_indicators = [
            r"incompatible types.*cannot be converted",
            r"method.*cannot be applied",
            r"no suitable method found",
            r"constructor.*cannot be applied"
        ]
        
        # Complex error indicators (score 4-5)
        complex_indicators = [
            r"incompatible types.*complex.*expression",
            r"nested.*type conversion",
            r"multiple.*overloaded methods",
            r"generic.*type mismatch"
        ]
        
        # Critical error indicators (score 6+)
        critical_indicators = [
            r"circular dependency",
            r"recursive.*type definition",
            r"ambiguous.*method reference",
            r"lambda.*type inference"
        ]
        
        # Calculate complexity score using regex
        for indicator in simple_indicators:
            if re.search(indicator, error_lower):
                complexity_score += 1
        
        for indicator in moderate_indicators:
            if re.search(indicator, error_lower):
                complexity_score += 2
        
        for indicator in complex_indicators:
            if re.search(indicator, error_lower):
                complexity_score += 4
        
        for indicator in critical_indicators:
            if re.search(indicator, error_lower):
                complexity_score += 6
        
        # Context-based complexity adjustments
        if context_lower:
            if "nested" in context_lower and "expression" in context_lower:
                complexity_score += 2
            if "lambda" in context_lower or "stream" in context_lower:
                complexity_score += 3
            if "generic" in context_lower or "<" in context_lower:
                complexity_score += 2
        
        # Determine complexity level
        if complexity_score >= 6:
            return ErrorComplexity.CRITICAL
        elif complexity_score >= 4:
            return ErrorComplexity.COMPLEX
        elif complexity_score >= 2:
            return ErrorComplexity.MODERATE
        else:
            return ErrorComplexity.SIMPLE
    
    def record_llm_usage(self, iteration: int, error_message: str, file_path: str, 
                        line_number: int, llm_response: str, fix_applied: str, 
                        success: bool) -> None:
        """
        Record LLM usage for tracking and loop detection.
        
        **ENHANCED WITH PERSISTENT STORAGE**: Automatically saves to JSON file
        to maintain history across crashes and restarts.
        
        Args:
            iteration: Current iteration number
            error_message: Original error message
            file_path: Path to file with error
            line_number: Line number of error
            llm_response: LLM response/suggestion
            fix_applied: Actual fix that was applied
            success: Whether the fix was successful
        """
        try:
            error_hash = self._generate_error_hash(error_message, file_path, line_number)
            
            usage_record = LLMUsageRecord(
                iteration=iteration,
                error_hash=error_hash,
                error_message=error_message,
                llm_response=llm_response,
                fix_applied=fix_applied,
                success=success,
                timestamp=datetime.now().isoformat(),
                file_path=file_path,
                line_number=line_number
            )
            
            # Add to usage history
            self.llm_usage_history.append(usage_record)
            
            # Track per-error attempts
            if error_hash not in self.error_fix_attempts:
                self.error_fix_attempts[error_hash] = []
            self.error_fix_attempts[error_hash].append(usage_record)
            
            # Update token usage estimation
            self.total_llm_calls += 1
            self.total_tokens_estimated += self._estimate_token_usage(error_message, llm_response)
            
            # Check for repeated fixes
            fix_hash = self._generate_fix_hash(fix_applied)
            if fix_hash in self.repeated_fixes:
                self.repeated_fixes[fix_hash] += 1
                if self.repeated_fixes[fix_hash] >= self.max_llm_attempts_per_error:
                    self.failed_fix_patterns.add(fix_hash)
                    logger.warning(f"🚨 Repeated fix detected: {fix_applied[:50]}...")
            else:
                self.repeated_fixes[fix_hash] = 1
            
            # **PERSISTENT STORAGE**: Save to file immediately
            self._save_persistent_data()
            
            logger.debug(f"📊 LLM Usage Recorded: Iteration {iteration}, Success: {success}")
            logger.debug(f"💾 Persistent data saved to {self.persistence_file}")
            
        except Exception as e:
            logger.error(f"Failed to record LLM usage: {e}")
    
    def update_convergence_metrics(self, iteration: int, error_count: int, 
                                 error_types: List[str], llm_triggers: int, 
                                 deterministic_fixes: int, failed_fixes: int) -> ConvergenceMetrics:
        """
        Update convergence metrics for monitoring progress.
        
        **ENHANCED WITH PERSISTENT STORAGE**: Saves metrics to JSON file
        for analysis across sessions.
        
        Args:
            iteration: Current iteration number
            error_count: Current number of errors
            error_types: List of error types present
            llm_triggers: Number of LLM triggers in this iteration
            deterministic_fixes: Number of deterministic fixes applied
            failed_fixes: Number of failed fix attempts
            
        Returns:
            Updated convergence metrics
        """
        try:
            # Calculate convergence score
            convergence_score = self._calculate_convergence_score(
                iteration, error_count, llm_triggers, failed_fixes
            )
            
            # Detect stagnation
            stagnation_detected = self._detect_stagnation(error_count)
            
            metrics = ConvergenceMetrics(
                iteration=iteration,
                error_count=error_count,
                error_types=error_types,
                llm_triggers=llm_triggers,
                deterministic_fixes=deterministic_fixes,
                failed_fixes=failed_fixes,
                convergence_score=convergence_score,
                stagnation_detected=stagnation_detected
            )
            
            self.convergence_history.append(metrics)
            
            # **PERSISTENT STORAGE**: Save metrics to file
            self._save_persistent_data()
            
            # Log convergence status
            if stagnation_detected:
                logger.warning(f"⚠️ Convergence stagnation detected at iteration {iteration}")
            
            logger.info(f"📈 Convergence Score: {convergence_score:.2f} (Iteration {iteration})")
            
            return metrics
            
        except Exception as e:
            logger.error(f"Failed to update convergence metrics: {e}")
            return ConvergenceMetrics(
                iteration=iteration,
                error_count=error_count,
                error_types=error_types,
                llm_triggers=0,
                deterministic_fixes=0,
                failed_fixes=0,
                convergence_score=0.0,
                stagnation_detected=True
            )
    
    def get_governor_statistics(self) -> Dict[str, Any]:
        """Get comprehensive LLM Governor statistics including persistent data"""
        return {
            "session_id": self.session_id,
            "session_start_time": self.session_start_time,
            "persistence_file": str(self.persistence_path),
            "total_llm_calls": self.total_llm_calls,
            "estimated_tokens_used": self.total_tokens_estimated,
            "unique_errors_processed": len(self.error_fix_attempts),
            "repeated_fix_patterns": len(self.failed_fix_patterns),
            "manual_review_flags": len(self.manual_review_flags),
            "convergence_iterations": len(self.convergence_history),
            "final_convergence_score": self.convergence_history[-1].convergence_score if self.convergence_history else 0.0,
            "stagnation_detected": any(m.stagnation_detected for m in self.convergence_history),
            "phase_distribution": self._get_phase_distribution(),
            "success_rate": self._calculate_success_rate(),
            "persistent_data_loaded": self.persistence_path.exists(),
            "data_file_size_bytes": self.persistence_path.stat().st_size if self.persistence_path.exists() else 0
        }
    
    def clear_persistent_data(self, confirm: bool = False) -> bool:
        """
        Clear all persistent data (use with caution).
        
        Args:
            confirm: Must be True to actually clear data
            
        Returns:
            True if data was cleared, False otherwise
        """
        if not confirm:
            logger.warning("⚠️ clear_persistent_data called without confirmation - no action taken")
            return False
        
        try:
            # Clear in-memory data
            self.llm_usage_history.clear()
            self.error_fix_attempts.clear()
            self.convergence_history.clear()
            self.manual_review_flags.clear()
            self.repeated_fixes.clear()
            self.failed_fix_patterns.clear()
            self.total_llm_calls = 0
            self.total_tokens_estimated = 0
            
            # Remove persistent file
            if self.persistence_path.exists():
                self.persistence_path.unlink()
                logger.info(f"🗑️ Persistent data file deleted: {self.persistence_path}")
            
            logger.info("🧹 All persistent data cleared")
            return True
            
        except Exception as e:
            logger.error(f"Failed to clear persistent data: {e}")
            return False
    
    def export_usage_report(self, output_file: Optional[str] = None) -> str:
        """
        Export comprehensive usage report for analysis.
        
        Args:
            output_file: Optional output file path
            
        Returns:
            Path to exported report file
        """
        try:
            report_file = output_file or f"gate_d_llm_usage_report_{self.session_id}.json"
            report_path = Path(report_file)
            
            report_data = {
                "report_metadata": {
                    "generated_at": datetime.now().isoformat(),
                    "session_id": self.session_id,
                    "session_start_time": self.session_start_time,
                    "governor_version": "1.0.0"
                },
                "statistics": self.get_governor_statistics(),
                "llm_usage_history": [asdict(record) for record in self.llm_usage_history],
                "convergence_history": [asdict(metrics) for metrics in self.convergence_history],
                "manual_review_flags": [asdict(flag) for flag in self.manual_review_flags],
                "error_patterns": {
                    "repeated_fixes": dict(self.repeated_fixes),
                    "failed_fix_patterns": list(self.failed_fix_patterns)
                }
            }
            
            with safe_open(report_path, 'w') as f:
                json.dump(report_data, f, indent=2, ensure_ascii=False)
            
            logger.info(f"📊 Usage report exported to: {report_path}")
            return str(report_path)
            
        except Exception as e:
            logger.error(f"Failed to export usage report: {e}")
            return ""
    
    # Private helper methods for persistent storage
    
    def _generate_session_id(self) -> str:
        """Generate unique session ID"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        random_suffix = hashlib.md5(str(datetime.now().timestamp()).encode()).hexdigest()[:8]
        return f"session_{timestamp}_{random_suffix}"
    
    def _load_persistent_data(self) -> None:
        """Load persistent data from JSON file"""
        try:
            if not self.persistence_path.exists():
                logger.info(f"💾 No persistent data file found: {self.persistence_path}")
                return
            
            # Check if file is empty
            if self.persistence_path.stat().st_size == 0:
                logger.info(f"💾 Persistent data file is empty: {self.persistence_path}")
                return
            
            with open(self.persistence_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Load LLM usage history
            if 'llm_usage_history' in data:
                for record_data in data['llm_usage_history']:
                    record = LLMUsageRecord(**record_data)
                    self.llm_usage_history.append(record)
                    
                    # Rebuild error_fix_attempts mapping
                    error_hash = record.error_hash
                    if error_hash not in self.error_fix_attempts:
                        self.error_fix_attempts[error_hash] = []
                    self.error_fix_attempts[error_hash].append(record)
            
            # Load convergence history
            if 'convergence_history' in data:
                for metrics_data in data['convergence_history']:
                    metrics = ConvergenceMetrics(**metrics_data)
                    self.convergence_history.append(metrics)
            
            # Load manual review flags
            if 'manual_review_flags' in data:
                for flag_data in data['manual_review_flags']:
                    flag = ManualReviewFlag(**flag_data)
                    self.manual_review_flags.append(flag)
            
            # Load repeated fixes and failed patterns
            if 'repeated_fixes' in data:
                self.repeated_fixes = data['repeated_fixes']
            
            if 'failed_fix_patterns' in data:
                self.failed_fix_patterns = set(data['failed_fix_patterns'])
            
            # Load token usage stats
            if 'total_llm_calls' in data:
                self.total_llm_calls = data['total_llm_calls']
            
            if 'total_tokens_estimated' in data:
                self.total_tokens_estimated = data['total_tokens_estimated']
            
            logger.info(f"💾 Persistent data loaded successfully from {self.persistence_path}")
            logger.info(f"   Loaded {len(self.llm_usage_history)} LLM usage records")
            logger.info(f"   Loaded {len(self.manual_review_flags)} manual review flags")
            logger.info(f"   Total LLM calls: {self.total_llm_calls}")
            logger.info(f"   Estimated tokens used: {self.total_tokens_estimated}")
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse persistent data JSON: {e}")
            logger.warning("⚠️ Starting with empty persistent data")
        except Exception as e:
            logger.error(f"Failed to load persistent data: {e}")
            logger.warning("⚠️ Starting with empty persistent data")
    
    def _save_persistent_data(self) -> None:
        """Save persistent data to JSON file"""
        try:
            # Prepare data for serialization
            data = {
                "metadata": {
                    "last_updated": datetime.now().isoformat(),
                    "session_id": self.session_id,
                    "session_start_time": self.session_start_time,
                    "governor_version": "1.0.0"
                },
                "llm_usage_history": [asdict(record) for record in self.llm_usage_history],
                "convergence_history": [asdict(metrics) for metrics in self.convergence_history],
                "manual_review_flags": [asdict(flag) for flag in self.manual_review_flags],
                "repeated_fixes": self.repeated_fixes,
                "failed_fix_patterns": list(self.failed_fix_patterns),
                "total_llm_calls": self.total_llm_calls,
                "total_tokens_estimated": self.total_tokens_estimated
            }
            
            # Create backup of existing file (Windows-safe approach)
            if self.persistence_path.exists():
                backup_path = self.persistence_path.with_suffix('.json.backup')
                try:
                    # Remove old backup if it exists
                    if backup_path.exists():
                        backup_path.unlink()
                    # Create new backup
                    self.persistence_path.rename(backup_path)
                except Exception as e:
                    logger.warning(f"Could not create backup: {e}")
            
            # Write new data
            with safe_open(self.persistence_path, 'w') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            logger.debug(f"💾 Persistent data saved to {self.persistence_path}")
            
        except Exception as e:
            logger.error(f"Failed to save persistent data: {e}")
    
    def _check_persistent_attempts(self, error_hash: str, error_message: str,
                                 file_path: str) -> Tuple[bool, str]:
        """
        Check if this error has been attempted before in previous sessions.

        Three outcomes when max attempts is reached:

        1. A previous attempt succeeded → return False (allow LLM).
           The file is clearly still broken in the current session, so the
           LLM must be allowed to re-apply its successful strategy.  Returning
           True here would block the LLM and leave the file broken forever.

        2. The same fix was tried multiple times (repeated failure) → flag for
           manual review and return True (block LLM).  Must flag BEFORE
           returning — the original code returned True first, which meant
           _flag_for_manual_review was never reached.

        3. Max unique attempts exhausted → flag for manual review and return True.

        Args:
            error_hash: Hash of the error for tracking
            error_message: Error message
            file_path: Path to file with error

        Returns:
            Tuple of (should_skip_llm, reason)
        """
        try:
            if error_hash in self.error_fix_attempts:
                attempts = self.error_fix_attempts[error_hash]

                if len(attempts) >= self.max_llm_attempts_per_error:
                    # 1. Previous success → allow LLM to re-apply the fix
                    successful_attempts = [a for a in attempts if a.success]
                    if successful_attempts:
                        return False, (
                            f"Previous successful fix found "
                            f"(from {successful_attempts[-1].timestamp}) "
                            f"- allowing LLM to re-apply"
                        )

                    # 2. Same fix tried multiple times → flag then block
                    fix_hashes = [self._generate_fix_hash(a.fix_applied) for a in attempts]
                    unique_fixes = set(fix_hashes)

                    if len(unique_fixes) < len(attempts):
                        reason = f"Same fix attempted {len(attempts)} times across sessions"
                        self._flag_for_manual_review(error_message, file_path, reason)
                        return True, f"Abort: {reason} - flagged for manual review"

                    # 3. Max unique attempts exhausted → flag then block
                    reason = (
                        f"Max LLM attempts ({self.max_llm_attempts_per_error}) "
                        f"exceeded across sessions"
                    )
                    self._flag_for_manual_review(error_message, file_path, reason)
                    return True, f"Abort: {reason} - flagged for manual review"

            return False, "No previous attempts found"

        except Exception as e:
            logger.error(f"Error checking persistent attempts: {e}")
            return False, "Error checking persistent data"
    
    # Private helper methods
    
    def _get_llm_trigger_phase(
        self, iteration: int, stagnation_count: int = 0
    ) -> LLMTriggerPhase:
        """Map iteration/stagnation to the current governor phase.

        The enterprise-facing contract exercised by the integration tests is:
          iterations 1-2 -> deterministic only
          iterations 3-4 -> selective LLM
          iteration 5    -> final refactoring
          iteration 6+   -> manual review

        When the healing loop provides a positive ``stagnation_count``, we allow
        stagnation to accelerate escalation but never to regress the nominal
        iteration-based phase progression.
        """
        if iteration > self.max_iterations:
            return LLMTriggerPhase.MANUAL_REVIEW

        if iteration <= 2:
            base_phase = LLMTriggerPhase.DETERMINISTIC_ONLY
        elif iteration <= 4:
            base_phase = LLMTriggerPhase.SELECTIVE_LLM
        else:
            base_phase = LLMTriggerPhase.FINAL_REFACTORING

        if stagnation_count <= 0:
            return base_phase
        if stagnation_count == 1:
            return max(base_phase, LLMTriggerPhase.SELECTIVE_LLM, key=lambda p: [
                LLMTriggerPhase.DETERMINISTIC_ONLY,
                LLMTriggerPhase.SELECTIVE_LLM,
                LLMTriggerPhase.FINAL_REFACTORING,
                LLMTriggerPhase.MANUAL_REVIEW,
            ].index(p))
        return LLMTriggerPhase.FINAL_REFACTORING
    
    def _should_trigger_selective_llm(self, error_message: str, error_type: str, 
                                    iteration: int) -> Tuple[bool, str]:
        """Determine if LLM should be triggered in selective phase (iterations 3-4)"""
        error_lower = error_message.lower()
        
        # Trigger for incompatible types in complex expressions
        if "incompatible types" in error_lower:
            if any(indicator in error_lower for indicator in ["complex", "nested", "expression", "lambda"]):
                return True, f"Complex type incompatibility (iteration {iteration})"
        
        # Trigger for method not found errors (use regex search)
        method_patterns = [r"method.*not found", r"no suitable method", r"cannot resolve method", r"method.*cannot be applied"]
        if any(re.search(pattern, error_lower) for pattern in method_patterns):
            return True, f"Method resolution error (iteration {iteration})"
        
        # Trigger for constructor issues
        if "constructor" in error_lower and "cannot be applied" in error_lower:
            return True, f"Constructor resolution error (iteration {iteration})"
        
        # Trigger for generic type issues
        if any(pattern in error_lower for pattern in ["generic", "type parameter", "wildcard"]):
            return True, f"Generic type error (iteration {iteration})"
        
        # CICS response code variables that the deterministic healer may
        # not resolve (e.g. unusual naming) -- escalate to LLM.
        if re.search(r"cannot find symbol.*variable\s+(?:resp2?|eibresp2?)\b", error_lower):
            return True, f"CICS response variable missing (iteration {iteration})"

        # Don't trigger for simple errors that should be deterministic
        simple_patterns = [
            r"cannot find symbol.*variable",
            r"package.*does not exist",
            r"duplicate variable",
            r"variable already defined"
        ]
        
        if any(re.search(pattern, error_lower) for pattern in simple_patterns):
            return False, f"Simple error - use deterministic fix (iteration {iteration})"
        
        # Default: don't trigger in selective phase for other errors
        return False, f"Error not complex enough for selective LLM (iteration {iteration})"
    
    def _check_abort_conditions(self, error_hash: str, error_message: str, 
                               file_path: str) -> Tuple[bool, str]:
        """Check if abort conditions are met (same fix attempted twice)"""
        if error_hash in self.error_fix_attempts:
            attempts = self.error_fix_attempts[error_hash]
            
            if len(attempts) >= self.max_llm_attempts_per_error:
                # Check if the same fix was attempted multiple times
                fix_hashes = [self._generate_fix_hash(attempt.fix_applied) for attempt in attempts]
                unique_fixes = set(fix_hashes)
                
                if len(unique_fixes) < len(attempts):
                    # Same fix attempted multiple times
                    self._flag_for_manual_review(
                        error_message, 
                        file_path, 
                        f"Same fix attempted {len(attempts)} times"
                    )
                    return True, f"Abort: Same fix attempted {len(attempts)} times - flagged for manual review"
        
        return False, "No abort conditions met"
    
    def _flag_for_manual_review(self, error_message: str, file_path: str, reason: str) -> None:
        """Flag file for manual review and save to persistent storage"""
        try:
            # Get LLM responses for this error
            error_hash = self._generate_error_hash(error_message, file_path, 0)
            llm_responses = []
            
            if error_hash in self.error_fix_attempts:
                llm_responses = [attempt.llm_response for attempt in self.error_fix_attempts[error_hash]]
            
            flag = ManualReviewFlag(
                file_path=file_path,
                reason=reason,
                error_pattern=error_message[:100],
                failed_attempts=len(llm_responses),
                llm_responses=llm_responses,
                timestamp=datetime.now().isoformat(),
                severity="high" if "same fix" in reason.lower() else "medium"
            )
            
            self.manual_review_flags.append(flag)
            
            # **PERSISTENT STORAGE**: Save immediately
            self._save_persistent_data()
            
            logger.warning(f"🚩 MANUAL REVIEW FLAGGED: {file_path}")
            logger.warning(f"   Reason: {reason}")
            logger.warning(f"   Error: {error_message[:100]}...")
            logger.warning(f"💾 Manual review flag saved to persistent storage")
            
        except Exception as e:
            logger.error(f"Failed to flag for manual review: {e}")
    
    def _generate_error_hash(self, error_message: str, file_path: str, line_number: int) -> str:
        """Generate unique hash for error tracking"""
        content = f"{error_message}:{file_path}:{line_number}"
        return hashlib.md5(content.encode()).hexdigest()[:16]
    
    def _generate_fix_hash(self, fix_applied: str) -> str:
        """Generate hash for fix tracking"""
        return hashlib.md5(fix_applied.encode()).hexdigest()[:16]
    
    def _estimate_token_usage(self, error_message: str, llm_response: str) -> int:
        """Estimate token usage for LLM call"""
        # Rough estimation: ~4 characters per token
        input_tokens = len(error_message) // 4
        output_tokens = len(llm_response) // 4
        return input_tokens + output_tokens
    
    def _calculate_convergence_score(self, iteration: int, error_count: int, 
                                   llm_triggers: int, failed_fixes: int) -> float:
        """Calculate convergence score (0.0 = poor, 1.0 = excellent)"""
        try:
            # Base score starts at 1.0
            score = 1.0
            
            # Penalize high error count (less penalty for early iterations)
            if error_count > 0:
                error_penalty = min(0.3, error_count * 0.02)  # Reduced penalty
                score -= error_penalty
            
            # Penalize excessive LLM usage
            if llm_triggers > 3:
                score -= min(0.2, (llm_triggers - 3) * 0.05)  # Reduced penalty
            
            # Penalize failed fixes
            if failed_fixes > 0:
                score -= min(0.3, failed_fixes * 0.15)  # Reduced penalty
            
            # Penalize late iterations (less penalty)
            if iteration > 5:
                score -= min(0.1, (iteration - 3) * 0.05)  # Reduced penalty
            
            return max(0.0, score)
            
        except Exception:
            return 0.0
    
    def _detect_stagnation(self, current_error_count: int) -> bool:
        """Detect if convergence has stagnated.

        Stagnation requires at least 3 consecutive iterations with no
        error-count improvement.  A single flat iteration is normal —
        some healers need a recompile to expose the next error layer.
        """
        min_flat_iterations = 3
        if len(self.convergence_history) < min_flat_iterations:
            return False

        # Check if error count hasn't decreased in the last N iterations
        recent = self.convergence_history[-min_flat_iterations:]
        return all(m.error_count >= current_error_count for m in recent) and current_error_count >= recent[0].error_count
    
    def _get_phase_distribution(self) -> Dict[str, int]:
        """Get distribution of LLM usage across phases"""
        phase_counts = {phase.value: 0 for phase in LLMTriggerPhase}
        
        for record in self.llm_usage_history:
            phase = self._get_llm_trigger_phase(record.iteration)
            phase_counts[phase.value] += 1
        
        return phase_counts
    
    def _calculate_success_rate(self) -> float:
        """Calculate overall LLM success rate"""
        if not self.llm_usage_history:
            return 0.0
        
        successful = sum(1 for record in self.llm_usage_history if record.success)
        return successful / len(self.llm_usage_history)
    
    def _initialize_complexity_patterns(self) -> Dict[str, List[str]]:
        """Initialize error complexity patterns"""
        return {
            "simple": [
                r"cannot find symbol.*variable",
                r"package.*does not exist",
                r"duplicate variable",
                r"variable already defined"
            ],
            "moderate": [
                r"incompatible types.*cannot be converted",
                r"method.*cannot be applied",
                r"no suitable method found",
                r"constructor.*cannot be applied"
            ],
            "complex": [
                r"incompatible types.*complex.*expression",
                r"nested.*type conversion",
                r"multiple.*overloaded methods",
                r"generic.*type mismatch"
            ],
            "critical": [
                r"circular dependency",
                r"recursive.*type definition",
                r"ambiguous.*method reference",
                r"lambda.*type inference"
            ]
        }
    
    def _initialize_deterministic_patterns(self) -> Dict[str, List[str]]:
        """Initialize patterns that can be fixed deterministically"""
        return {
            "missing_import": [
                r"package\s+[\w.]+\s+does not exist",
                r"cannot find symbol.*class\s+\w+",
            ],
            "simple_type_conversion": [
                r"incompatible types:\s*int\s+cannot be converted to\s+java\.lang\.String",
                r"incompatible types:\s*java\.lang\.String\s+cannot be converted to\s+int",
                r"incompatible types:\s*java\.math\.BigDecimal\s+cannot be converted to\s+java\.lang\.String",
                r"incompatible types:\s*java\.lang\.String\s+cannot be converted to\s+java\.math\.BigDecimal"
            ],
            "duplicate_variable": [
                r"variable\s+\w+\s+is already defined",
                r"duplicate local variable\s+\w+"
            ],
            "missing_variable": [
                r"cannot find symbol.*variable\s+\w+",
            ]
        }


def create_mock_gate_d_llm_governor(persistence_file: Optional[str] = None):
    """Create a mock Gate D LLM Governor for testing with optional persistent storage"""
    return GateDLLMGovernor(
        max_iterations=5, 
        max_llm_attempts_per_error=2,
        persistence_file=persistence_file
    )


if __name__ == "__main__":
    # Test the Gate D LLM Governor with Persistent Storage
    test_persistence_file = "test_gate_d_llm_governor.json"
    governor = create_mock_gate_d_llm_governor(test_persistence_file)
    
    print("🏛️ Gate D LLM Governor Test with Persistent Storage")
    print("=" * 60)
    
    # Test iteration-based triggering
    test_cases = [
        (1, "cannot find symbol: variable wsBalance", "CANNOT_FIND_SYMBOL_VARIABLE"),
        (2, "incompatible types: int cannot be converted to String", "INCOMPATIBLE_TYPES"),
        (3, "incompatible types in complex nested expression", "INCOMPATIBLE_TYPES"),
        (4, "method calculateBalance() not found", "CANNOT_FIND_SYMBOL_METHOD"),
        (5, "multiple compilation errors remaining", "MULTIPLE_ERRORS"),
        (6, "exceeded maximum iterations", "MAX_ITERATIONS")
    ]
    
    print("\n🧪 Testing LLM Triggering Logic:")
    for iteration, error_msg, error_type in test_cases:
        should_trigger, reason = governor.should_trigger_llm(
            iteration, error_msg, error_type, "TestClass.java", 10
        )
        
        print(f"\nIteration {iteration}:")
        print(f"  Error: {error_msg[:50]}...")
        print(f"  Trigger LLM: {should_trigger}")
        print(f"  Reason: {reason}")
    
    # Test LLM usage recording with persistent storage
    print(f"\n💾 Testing Persistent Storage:")
    governor.record_llm_usage(
        iteration=3,
        error_message="incompatible types in complex nested expression",
        file_path="TestClass.java",
        line_number=15,
        llm_response="Convert the expression using explicit type casting",
        fix_applied="Added (String) cast to expression",
        success=True
    )
    
    # Test convergence metrics
    governor.update_convergence_metrics(
        iteration=3,
        error_count=5,
        error_types=["INCOMPATIBLE_TYPES", "CANNOT_FIND_SYMBOL"],
        llm_triggers=1,
        deterministic_fixes=2,
        failed_fixes=0
    )
    
    # Test statistics
    print(f"\n📊 Governor Statistics:")
    stats = governor.get_governor_statistics()
    for key, value in stats.items():
        print(f"  {key}: {value}")
    
    # Test persistent data across "restart"
    print(f"\n🔄 Testing Persistence Across Restart:")
    print("Creating new governor instance with same persistence file...")
    
    governor2 = create_mock_gate_d_llm_governor(test_persistence_file)
    
    # Check if data was loaded
    stats2 = governor2.get_governor_statistics()
    print(f"  Previous LLM calls loaded: {stats2['total_llm_calls']}")
    print(f"  Previous tokens loaded: {stats2['estimated_tokens_used']}")
    print(f"  Convergence iterations loaded: {stats2['convergence_iterations']}")
    
    # Test repeated error detection
    print(f"\n🚨 Testing Repeated Error Detection:")
    should_trigger, reason = governor2.should_trigger_llm(
        3, "incompatible types in complex nested expression", "INCOMPATIBLE_TYPES", 
        "TestClass.java", 15
    )
    print(f"  Should trigger LLM for same error: {should_trigger}")
    print(f"  Reason: {reason}")
    
    # Export usage report
    print(f"\n📋 Exporting Usage Report:")
    report_file = governor2.export_usage_report("test_usage_report.json")
    print(f"  Report exported to: {report_file}")
    
    # Clean up test files
    import os
    try:
        if os.path.exists(test_persistence_file):
            os.remove(test_persistence_file)
        if os.path.exists(report_file):
            os.remove(report_file)
        print(f"  Test files cleaned up")
    except Exception:
        pass
    print(f"  ✅ Automatic backup and recovery on crashes")
