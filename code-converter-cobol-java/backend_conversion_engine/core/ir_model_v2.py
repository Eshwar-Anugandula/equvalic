"""
Enhanced IR (Intermediate Representation) Model V2

BACKWARD COMPATIBILITY SHIM: This module re-exports all IR model classes from
the shared ir-schema package. New code should import directly from ir_schema.models.

Example:
    # Preferred (new code):
    from ir_schema.models import IRProgram, IRField, IRRecord

    # Legacy (still works via this shim):
    from core.ir_model_v2 import IRProgram, IRField, IRRecord
"""

from ir_schema.models import *  # noqa: F401,F403
