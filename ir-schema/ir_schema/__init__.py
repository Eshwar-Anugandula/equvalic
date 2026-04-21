"""Shared IR schema package for the COBOL-to-Java conversion platform.

This package provides the canonical IR model classes, schema versioning,
and validation logic used by both the Analysis Engine and Conversion Engine.

Submodules:
    models      - IR model dataclasses (IRProgram, IRRecord, IRField, etc.)
    version     - IR_SCHEMA_VERSION and MIN_SUPPORTED_VERSION constants
    validators  - validate_ir() function and IRVersionError exception
"""

from ir_schema.validators import (
    IRVersionError,
    validate_ir,
    validate_type_resolution_fields,
    validate_error_handling_fields,
    VALID_RESOLUTION_SOURCES,
    VALID_ROUNDING_MODES,
    REQUIRED_INTERP_KEYS,
    VALID_HANDLER_TYPES,
)
from ir_schema.version import IR_SCHEMA_VERSION, MIN_SUPPORTED_VERSION

__all__ = [
    "validate_ir",
    "validate_type_resolution_fields",
    "validate_error_handling_fields",
    "IRVersionError",
    "IR_SCHEMA_VERSION",
    "MIN_SUPPORTED_VERSION",
    "VALID_RESOLUTION_SOURCES",
    "VALID_ROUNDING_MODES",
    "REQUIRED_INTERP_KEYS",
    "VALID_HANDLER_TYPES",
]
