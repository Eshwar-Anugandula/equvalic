"""Shared constants for the Conversion Engine pipeline."""

# Single source of truth for the IR metadata key used to store/retrieve
# the serialized EnhancedVariableRegistry.  Both the Phase 0 write path
# (generator.py) and the Gate B.1 read path (service_generator.py) MUST
# import this constant rather than using the string literal directly.
EVR_KEY = "enhanced_variable_registry"
