"""
Enhanced IR (Intermediate Representation) Model V2

BACKWARD COMPATIBILITY SHIM — This module re-exports all IR model classes
from the shared ir_schema package. New code should import directly from
ir_schema.models instead.

Original module addressed 4 key improvements:
1. Structured data model with hierarchical records and complete file descriptors
2. Proper MOVE statement extraction with source/target tracking
3. Structured PERFORM statements (not duplicated)
4. Expression trees instead of raw AST
"""

from ir_schema.models import *  # noqa: F401,F403
