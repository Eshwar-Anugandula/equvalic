"""
Testing Module

Handles all testing-related functionality.
Note: Testing module has been moved to the Java generation repository.
"""

try:
    from .interfaces import TestingModule
except ImportError:
    TestingModule = None

__all__ = ['TestingModule']

