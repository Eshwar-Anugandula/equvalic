"""
DialectPlugin — abstract base class for COBOL dialect extensions.

Every dialect (CICS, DB2, IMS, VSAM, MQ, …) implements this interface.
The pipeline calls each method at the appropriate stage; plugins that
don't need a particular hook simply return empty/no-op results.
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


class DialectCapability(enum.Flag):
    """Bit-flags describing what a plugin can do."""
    DETECT       = enum.auto()
    PARSE        = enum.auto()
    ENRICH_IR    = enum.auto()
    BLUEPRINT    = enum.auto()
    TEMPLATE     = enum.auto()
    GATE_C_FIX   = enum.auto()
    GATE_D_HINT  = enum.auto()


@dataclass
class DialectDetectionResult:
    """Returned by detect() — tells the pipeline what was found."""
    detected: bool = False
    dialect_name: str = ""
    confidence: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GeneratedArtifact:
    """A single file produced by a dialect plugin."""
    relative_path: str
    content: str
    category: str = "source"  # source | config | test


class DialectPlugin(ABC):
    """
    Contract that every COBOL dialect plugin must implement.

    Lifecycle (called by the pipeline in order):
        1. detect()            — quick check on raw COBOL source
        2. parse()             — extract dialect-specific constructs
        3. enrich_ir()         — embed parsed data into the main IR
        4. enrich_blueprint()  — add hints to the Java blueprint
        5. generate_artifacts()— produce extra Java files
        6. get_gate_c_fixers() — return Gate C fixer callables
        7. get_gate_d_hints()  — return hints for LLM healing
    """

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def display_name(self) -> str:
        ...

    @property
    @abstractmethod
    def capabilities(self) -> DialectCapability:
        ...

    @abstractmethod
    def detect(self, cobol_source: str) -> DialectDetectionResult:
        ...

    def parse(self, cobol_source: str, program_name: str) -> Dict[str, Any]:
        return {}

    def enrich_ir(self, ir_program: Any, parsed_data: Dict[str, Any], program_name: str) -> None:
        pass

    def enrich_blueprint(self, blueprint: Dict[str, Any], ir_program: Dict[str, Any]) -> None:
        pass

    def generate_artifacts(self, ir_program: Dict[str, Any], blueprint: Dict[str, Any], base_package: str) -> List[GeneratedArtifact]:
        return []

    def get_gate_c_fixers(self) -> List[Callable]:
        return []

    def get_gate_d_hints(self, errors: List[Dict[str, Any]]) -> List[str]:
        return []

    def has_capability(self, cap: DialectCapability) -> bool:
        """Return True if this plugin declares the given capability flag."""
        return bool(self.capabilities & cap)

    def is_active_in_ir(self, ir_program: Dict[str, Any]) -> bool:
        metadata = ir_program.get("metadata", {})
        dialects = metadata.get("dialects", {})
        if self.name in dialects:
            return True
        if self.name == "cics":
            return metadata.get("uses_cics", False)
        return False
