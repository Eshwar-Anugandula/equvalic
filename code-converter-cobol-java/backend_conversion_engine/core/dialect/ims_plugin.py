"""
IMS Dialect Plugin — placeholder for future IMS support.

Registered with capabilities=0 and detect() returning False so the
DialectRegistry never calls any plugin methods on it.  This ensures
the registry knows IMS exists as a planned dialect without any
runtime impact.
"""

from __future__ import annotations

from .plugin import (
    DialectCapability,
    DialectDetectionResult,
    DialectPlugin,
)


class ImsDialectPlugin(DialectPlugin):
    """Placeholder IMS plugin — no capabilities, never detects."""

    @property
    def name(self) -> str:
        return "ims"

    @property
    def display_name(self) -> str:
        return "IMS (placeholder)"

    @property
    def capabilities(self) -> DialectCapability:
        return DialectCapability(0)

    def detect(self, cobol_source: str) -> DialectDetectionResult:
        return DialectDetectionResult(detected=False)
