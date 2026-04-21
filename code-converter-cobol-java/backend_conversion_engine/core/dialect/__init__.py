"""
Pluggable Dialect Architecture for COBOL-to-Java Conversion.

Each COBOL dialect (CICS, DB2, IMS, VSAM, etc.) is implemented as a
DialectPlugin. The DialectRegistry discovers and manages plugins.

Pipeline lifecycle per plugin:
    1. detect()            — quick keyword scan on raw COBOL source
    2. parse()             — extract dialect-specific constructs
    3. enrich_ir()         — embed parsed data into the main IR
    4. enrich_blueprint()  — add hints to the Java blueprint
    5. generate_artifacts()— produce extra Java files
    6. get_gate_c_fixers() — return Gate C fixer callables
    7. get_gate_d_hints()  — return hints for Gate D healing
"""

from .plugin import (
    DialectCapability,
    DialectDetectionResult,
    DialectPlugin,
    GeneratedArtifact,
)
from .registry import DialectRegistry, get_default_registry

__all__ = [
    "DialectCapability",
    "DialectDetectionResult",
    "DialectPlugin",
    "GeneratedArtifact",
    "DialectRegistry",
    "get_default_registry",
]
