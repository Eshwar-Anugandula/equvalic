"""
Self-Learning Integration — singleton entry point for the learning system.

Provides:
- Singleton access to the learning system
- Integration with the conversion pipeline
- Hooks for Reviewer Agent feedback
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, Optional

from .pattern_library import PatternLibrary
from .pattern_extractor import PatternExtractor
from .pattern_matcher import PatternMatcher
from .adaptive_converter import AdaptiveConverter, AdaptationResult
from .data_collector import ConversionDataCollector
from .reinforcement import PatternReinforcement
from .learning_metrics import LearningMetrics, LearningDashboard

logger = logging.getLogger(__name__)


class SelfLearningSystem:
    """Main entry point for the self-learning system (singleton)."""

    _instance: Optional["SelfLearningSystem"] = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, storage_path: Optional[str] = None, enable_learning: bool = True):
        if self._initialized:
            return
        self.enable_learning = enable_learning
        self.pattern_library = PatternLibrary(storage_path)
        self.pattern_extractor = PatternExtractor(self.pattern_library)
        self.pattern_matcher = PatternMatcher(self.pattern_library, self.pattern_extractor)
        self.pattern_reinforcement = PatternReinforcement(self.pattern_library)
        self.adaptive_converter = AdaptiveConverter(
            pattern_library=self.pattern_library,
            pattern_extractor=self.pattern_extractor,
            pattern_matcher=self.pattern_matcher,
            pattern_reinforcement=self.pattern_reinforcement,
        )
        self.data_collector = ConversionDataCollector(self.pattern_library, self.pattern_extractor)
        self.metrics = LearningMetrics(self.pattern_library)
        self.dashboard = LearningDashboard(self.metrics)
        self._initialized = True
        logger.info("SelfLearningSystem initialized")

    def convert_with_learning(self, cobol_ast: Dict[str, Any], use_llm_fallback: bool = True) -> AdaptationResult:
        """Convert COBOL AST using the learning system.
        
        Degrades gracefully on errors — self-learning is an optional layer
        that must never block the pipeline (Req 20.4).
        """
        try:
            return self.adaptive_converter.convert(cobol_ast, use_llm_fallback)
        except Exception as e:
            logger.warning("SelfLearningSystem: error during pattern-based conversion — degrading gracefully: %s", e)
            return AdaptationResult(method="none", java_code=None, confidence=0.0)

    def capture_conversion(self, cobol_ast: Dict[str, Any], ir_structure: Dict[str, Any],
                           java_code: Optional[str] = None, validation_score: float = 0.0,
                           compilation_success: bool = False, method: str = "rule_based",
                           program_name: Optional[str] = None, **kwargs) -> None:
        if not self.enable_learning:
            return
        try:
            self.data_collector.capture_conversion(
                cobol_ast=cobol_ast, ir_structure=ir_structure, java_code=java_code,
                validation_score=validation_score, compilation_success=compilation_success,
                method=method, program_name=program_name, **kwargs,
            )
        except Exception as e:
            logger.warning("SelfLearningSystem: error capturing conversion — continuing: %s", e)

    def report_feedback(self, result: AdaptationResult, validation_score: float,
                        compilation_success: bool = False) -> None:
        if not self.enable_learning:
            return
        try:
            self.adaptive_converter.report_conversion_result(result, validation_score, compilation_success)
        except Exception as e:
            logger.warning("SelfLearningSystem: error reporting feedback — continuing: %s", e)

    def extract_patterns_from_history(self, min_occurrences: int = 2) -> int:
        if not self.enable_learning:
            return 0
        patterns = self.pattern_extractor.extract_patterns_from_history(min_occurrences)
        return len(patterns)

    def run_maintenance(self) -> None:
        if not self.enable_learning:
            return
        pruned = self.pattern_reinforcement.prune_low_confidence_patterns()
        self.pattern_reinforcement.decay_unused_patterns()
        self.metrics.record_snapshot()
        self.pattern_matcher.invalidate_cache()
        logger.info(f"Learning maintenance complete (pruned {pruned} patterns)")

    def get_status(self) -> Dict[str, Any]:
        return {
            "enabled": self.enable_learning,
            "metrics": self.metrics.get_current_metrics(),
            "converter_stats": self.adaptive_converter.get_statistics(),
            "collector_stats": self.data_collector.get_statistics(),
            "reinforcement_stats": self.pattern_reinforcement.get_statistics(),
        }


def get_learning_system(storage_path: Optional[str] = None, enable_learning: bool = True) -> SelfLearningSystem:
    """Get the global self-learning system instance."""
    return SelfLearningSystem(storage_path=storage_path, enable_learning=enable_learning)
