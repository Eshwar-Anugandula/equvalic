"""
Pattern Library - Common COBOL to Java Conversion Patterns

This module provides a library of patterns for:
1. Fixing LLM hallucinations (wrong method names, types)
2. Converting COBOL idioms to Java idioms
3. Post-processing fixes for common mistakes

All hardcoded BANKCICS-specific patterns have been removed.
IR-driven fixes now live in:
  - service_generator._fix_context_method_hallucinations (variable_mapping-driven)
  - ground_truth_registry.auto_correct_code (GTR-driven)
  - guaranteed_post_llm_validation (Gate B.8 sanitizers)

The library skeleton is kept so callers (service_generator._post_process_llm_code)
continue to work without changes.  New generic patterns can be added to
_load_patterns() as needed.
"""

import re
import logging
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class PatternFix:
    """A single pattern fix definition"""
    name: str
    description: str
    pattern: str
    replacement: str
    flags: int = 0  # re flags like re.IGNORECASE
    priority: int = 0  # Higher priority = applied first


class PatternLibrary:
    """
    Library of regex-based patterns for fixing LLM-generated code.

    Categories are kept for organisational purposes.  Add only
    *program-agnostic* patterns here — anything that references a
    specific COBOL field name belongs in the IR-driven layers instead.
    """

    def __init__(self):
        self._patterns: Dict[str, List[PatternFix]] = {
            'context_method_fixes': [],
            'entity_method_fixes': [],
            'type_conversion_fixes': [],
            'syntax_fixes': [],
            'setter_getter_confusion': [],
            'date_time_fixes': [],
            'general_fixes': [],
        }
        self._load_patterns()

    def _load_patterns(self):
        """Load patterns into the library.

        Only *generic* (program-agnostic) patterns belong here.
        All 150 BANKCICS-specific patterns have been removed — those
        fixes are now handled by the IR-driven layers.
        """
        # All patterns removed.  BigDecimal constant-case fixes are
        # handled by _fix_context_method_hallucinations (layer 6) and
        # Gate B.8 sanitizers.
        pass

    # ------------------------------------------------------------------
    # Public API (unchanged)
    # ------------------------------------------------------------------

    def apply_all_fixes(self, code: str) -> Tuple[str, List[Dict[str, str]]]:
        """
        Apply all patterns to the code.

        Returns:
            Tuple of (fixed_code, list of applied fixes)
        """
        if not code:
            return code, []

        applied_fixes: List[Dict[str, str]] = []

        # Collect all patterns and sort by priority (descending)
        all_patterns = []
        for category, patterns in self._patterns.items():
            for pattern in patterns:
                all_patterns.append((category, pattern))

        all_patterns.sort(key=lambda x: x[1].priority, reverse=True)

        for category, pattern_fix in all_patterns:
            if re.search(pattern_fix.pattern, code, flags=pattern_fix.flags):
                code = re.sub(
                    pattern_fix.pattern,
                    pattern_fix.replacement,
                    code,
                    flags=pattern_fix.flags,
                )
                applied_fixes.append({
                    'category': category,
                    'name': pattern_fix.name,
                    'description': pattern_fix.description,
                })

        if applied_fixes:
            logger.info(
                f"Pattern Library applied {len(applied_fixes)} fixes: "
                f"{[f['name'] for f in applied_fixes[:5]]}"
                f"{'...' if len(applied_fixes) > 5 else ''}"
            )

        return code, applied_fixes

    def apply_category(self, code: str, category: str) -> Tuple[str, List[Dict[str, str]]]:
        """Apply patterns from a specific category."""
        if not code or category not in self._patterns:
            return code, []

        applied_fixes: List[Dict[str, str]] = []
        patterns = sorted(
            self._patterns[category], key=lambda x: x.priority, reverse=True
        )

        for pattern_fix in patterns:
            if re.search(pattern_fix.pattern, code, flags=pattern_fix.flags):
                code = re.sub(
                    pattern_fix.pattern,
                    pattern_fix.replacement,
                    code,
                    flags=pattern_fix.flags,
                )
                applied_fixes.append({
                    'category': category,
                    'name': pattern_fix.name,
                    'description': pattern_fix.description,
                })

        return code, applied_fixes

    def get_categories(self) -> List[str]:
        """Get list of pattern categories"""
        return list(self._patterns.keys())

    def get_pattern_count(self) -> int:
        """Get total number of patterns"""
        return sum(len(patterns) for patterns in self._patterns.values())


# Singleton instance
_pattern_library: Optional[PatternLibrary] = None


def get_pattern_library() -> PatternLibrary:
    """Get or create the pattern library singleton"""
    global _pattern_library
    if _pattern_library is None:
        _pattern_library = PatternLibrary()
        logger.info(
            f"Pattern Library initialized with "
            f"{_pattern_library.get_pattern_count()} patterns"
        )
    return _pattern_library
