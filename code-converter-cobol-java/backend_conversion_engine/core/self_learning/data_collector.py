"""
Conversion Data Collector — captures training data from conversions for learning.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, Optional

from .pattern_library import PatternLibrary
from .pattern_extractor import PatternExtractor

logger = logging.getLogger(__name__)


class ConversionDataCollector:
    """Captures conversion data for the self-learning system."""

    def __init__(self, pattern_library: PatternLibrary, pattern_extractor: PatternExtractor):
        self.library = pattern_library
        self.extractor = pattern_extractor
        self._capture_count = 0

    def capture_conversion(
        self,
        cobol_ast: Dict[str, Any],
        ir_structure: Dict[str, Any],
        java_code: Optional[str] = None,
        validation_score: float = 0.0,
        compilation_success: bool = False,
        test_pass_rate: float = 0.0,
        method: str = "rule_based",
        program_name: Optional[str] = None,
        **kwargs,
    ) -> str:
        """Capture a conversion for learning. Returns the conversion ID."""
        conversion_id = f"conv_{uuid.uuid4().hex[:12]}"
        try:
            sig = self.extractor.extract_signature(cobol_ast)
            sig_hash = sig.compute_hash()
        except Exception:
            sig_hash = ""

        metadata = {"program_name": program_name, "test_pass_rate": test_pass_rate}
        metadata.update(kwargs)

        try:
            self.library.store_conversion_data(
                conversion_id=conversion_id,
                cobol_ast=cobol_ast,
                ir_structure=ir_structure,
                java_code=java_code,
                validation_score=validation_score,
                compilation_success=compilation_success,
                method=method,
                signature_hash=sig_hash,
                metadata=metadata,
            )
            self._capture_count += 1
            logger.debug(f"Captured conversion {conversion_id} ({program_name or 'unknown'})")
        except Exception as e:
            logger.warning(f"Failed to capture conversion data: {e}")

        return conversion_id

    def get_statistics(self) -> Dict[str, Any]:
        return {"total_captures": self._capture_count}
