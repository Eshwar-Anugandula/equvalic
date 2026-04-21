"""
Learning Metrics — tracks self-learning system performance.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from .pattern_library import PatternLibrary, PatternStatus

logger = logging.getLogger(__name__)


class LearningMetrics:
    """Collects and reports metrics for the self-learning system."""

    def __init__(self, library: PatternLibrary):
        self.library = library

    def get_current_metrics(self) -> Dict[str, Any]:
        patterns = self.library.get_all_patterns()
        by_status = {}
        for p in patterns:
            by_status[p.status.value] = by_status.get(p.status.value, 0) + 1
        total_uses = sum(p.usage_count for p in patterns)
        total_success = sum(p.success_count for p in patterns)
        avg_confidence = sum(p.confidence for p in patterns) / len(patterns) if patterns else 0.0
        return {
            "total_patterns": len(patterns),
            "by_status": by_status,
            "total_uses": total_uses,
            "total_successes": total_success,
            "overall_success_rate": total_success / total_uses if total_uses > 0 else 0.0,
            "average_confidence": avg_confidence,
        }

    def record_snapshot(self) -> None:
        metrics = self.get_current_metrics()
        self.library.record_metric("total_patterns", metrics["total_patterns"])
        self.library.record_metric("average_confidence", metrics["average_confidence"])
        self.library.record_metric("overall_success_rate", metrics["overall_success_rate"])


class LearningDashboard:
    """Generates human-readable summaries of learning metrics."""

    def __init__(self, metrics: LearningMetrics):
        self.metrics = metrics

    def generate_summary(self) -> str:
        m = self.metrics.get_current_metrics()
        lines = [
            "=== Self-Learning Dashboard ===",
            f"Total patterns: {m['total_patterns']}",
            f"By status: {m['by_status']}",
            f"Total uses: {m['total_uses']}",
            f"Success rate: {m['overall_success_rate']:.1%}",
            f"Avg confidence: {m['average_confidence']:.2f}",
            "===============================",
        ]
        return "\n".join(lines)
