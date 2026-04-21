"""
Self-Learning Pattern Recognition System for COBOL-to-Java Conversion.

Captures successful conversion patterns, learns from validation feedback,
applies learned patterns to unknown COBOL structures, and continuously
improves through reinforcement learning.

Architecture:
- PatternLibrary: SQLite-backed persistent storage for learned patterns
- PatternExtractor: Extracts reusable patterns from conversions
- PatternMatcher: Finds similar patterns for unknown inputs (cosine similarity)
- AdaptiveConverter: Applies learned patterns with adaptation
- ConversionDataCollector: Captures training data from conversions
- PatternReinforcement: Updates pattern confidence based on outcomes
- LearningMetrics: Tracks system performance
- SelfLearningSystem: Unified integration entry point
"""

from .pattern_library import PatternLibrary, LearnedPattern, PatternStatus, PatternSignature
from .pattern_matcher import PatternMatcher, MatchResult
from .integration import SelfLearningSystem, get_learning_system

__all__ = [
    "PatternLibrary",
    "LearnedPattern",
    "PatternStatus",
    "PatternSignature",
    "PatternMatcher",
    "MatchResult",
    "SelfLearningSystem",
    "get_learning_system",
]
