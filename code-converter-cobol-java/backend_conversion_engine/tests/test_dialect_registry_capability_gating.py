"""
Unit tests for DialectRegistry capability-gated calls.

Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9

- DialectRegistry only calls plugin methods for declared capabilities
- CICS, DB2, JCL, IMS plugins are auto-registered at startup
- IMS placeholder never has methods called (capabilities=0, detect=False)
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.dialect.plugin import (
    DialectCapability,
    DialectDetectionResult,
    DialectPlugin,
)
from core.dialect.registry import DialectRegistry, get_default_registry


# ---------------------------------------------------------------------------
# Helpers: concrete test plugins with controlled capabilities
# ---------------------------------------------------------------------------

class _FullPlugin(DialectPlugin):
    """Plugin with ALL capabilities — every method should be callable."""

    @property
    def name(self) -> str:
        return "full"

    @property
    def display_name(self) -> str:
        return "Full Test Plugin"

    @property
    def capabilities(self) -> DialectCapability:
        return (
            DialectCapability.DETECT
            | DialectCapability.PARSE
            | DialectCapability.ENRICH_IR
            | DialectCapability.GATE_C_FIX
            | DialectCapability.GATE_D_HINT
        )

    def detect(self, cobol_source: str) -> DialectDetectionResult:
        return DialectDetectionResult(detected=True, dialect_name="full")


class _NoDetectPlugin(DialectPlugin):
    """Plugin WITHOUT DETECT capability — detect() should never be called."""

    @property
    def name(self) -> str:
        return "no_detect"

    @property
    def display_name(self) -> str:
        return "No Detect Plugin"

    @property
    def capabilities(self) -> DialectCapability:
        return DialectCapability.PARSE  # only PARSE, no DETECT

    def detect(self, cobol_source: str) -> DialectDetectionResult:
        raise AssertionError("detect() should never be called on a plugin without DETECT capability")


class _ZeroCapPlugin(DialectPlugin):
    """Plugin with zero capabilities — like IMS placeholder."""

    @property
    def name(self) -> str:
        return "zero_cap"

    @property
    def display_name(self) -> str:
        return "Zero Capability Plugin"

    @property
    def capabilities(self) -> DialectCapability:
        return DialectCapability(0)

    def detect(self, cobol_source: str) -> DialectDetectionResult:
        raise AssertionError("detect() should never be called on a zero-capability plugin")


# ---------------------------------------------------------------------------
# Tests: has_capability helper
# ---------------------------------------------------------------------------

class TestHasCapability:
    def test_full_plugin_has_detect(self):
        plugin = _FullPlugin()
        assert plugin.has_capability(DialectCapability.DETECT) is True

    def test_full_plugin_has_parse(self):
        plugin = _FullPlugin()
        assert plugin.has_capability(DialectCapability.PARSE) is True

    def test_full_plugin_lacks_template(self):
        plugin = _FullPlugin()
        assert plugin.has_capability(DialectCapability.TEMPLATE) is False

    def test_zero_cap_has_nothing(self):
        plugin = _ZeroCapPlugin()
        for cap in DialectCapability:
            assert plugin.has_capability(cap) is False


# ---------------------------------------------------------------------------
# Tests: Registry capability-gated detect()
# ---------------------------------------------------------------------------

class TestRegistryCapabilityGatedDetect:
    def test_detect_skips_plugin_without_detect_capability(self):
        registry = DialectRegistry()
        registry.register(_NoDetectPlugin())
        # Should NOT raise — the plugin's detect() is never called
        results = registry.detect("EXEC CICS SEND MAP")
        assert results == []

    def test_detect_calls_plugin_with_detect_capability(self):
        registry = DialectRegistry()
        registry.register(_FullPlugin())
        results = registry.detect("some source")
        assert len(results) == 1
        assert results[0].dialect_name == "full"

    def test_detect_skips_zero_capability_plugin(self):
        registry = DialectRegistry()
        registry.register(_ZeroCapPlugin())
        # Should NOT raise — zero-cap plugin's detect() is never called
        results = registry.detect("EXEC SQL SELECT")
        assert results == []

    def test_detected_plugins_skips_no_detect(self):
        registry = DialectRegistry()
        registry.register(_NoDetectPlugin())
        registry.register(_FullPlugin())
        detected = registry.detected_plugins("any source")
        assert len(detected) == 1
        assert detected[0].name == "full"


# ---------------------------------------------------------------------------
# Tests: Auto-registration of all 4 built-in plugins
# ---------------------------------------------------------------------------

class TestAutoRegistration:
    def test_all_four_plugins_registered(self):
        """CICS, DB2, JCL, IMS should all be auto-registered."""
        registry = DialectRegistry()
        # Manually replicate _auto_register_builtins logic
        from core.dialect.registry import _auto_register_builtins
        _auto_register_builtins(registry)

        names = sorted(registry.plugin_names)
        assert "cics" in names
        assert "db2" in names
        assert "jcl" in names
        assert "ims" in names
        assert len(registry) == 4

    def test_get_default_registry_has_all_plugins(self):
        """get_default_registry() should auto-register all 4 plugins."""
        # Reset the module-level singleton so we get a fresh one
        import core.dialect.registry as reg_mod
        old = reg_mod._default_registry
        reg_mod._default_registry = None
        try:
            registry = get_default_registry()
            assert "cics" in registry
            assert "db2" in registry
            assert "jcl" in registry
            assert "ims" in registry
        finally:
            reg_mod._default_registry = old


# ---------------------------------------------------------------------------
# Tests: IMS placeholder never has methods called
# ---------------------------------------------------------------------------

class TestImsPlaceholderNeverCalled:
    def test_ims_capabilities_are_zero(self):
        from core.dialect.ims_plugin import ImsDialectPlugin
        plugin = ImsDialectPlugin()
        assert plugin.capabilities == DialectCapability(0)

    def test_ims_detect_returns_false(self):
        from core.dialect.ims_plugin import ImsDialectPlugin
        plugin = ImsDialectPlugin()
        result = plugin.detect("EXEC CICS SEND MAP")
        assert result.detected is False

    def test_ims_skipped_in_registry_detect(self):
        """IMS should be skipped during registry.detect() because capabilities=0."""
        from core.dialect.ims_plugin import ImsDialectPlugin
        ims = ImsDialectPlugin()
        # Wrap detect to track calls
        ims.detect = MagicMock(side_effect=AssertionError("IMS detect should not be called"))

        registry = DialectRegistry()
        registry.register(ims)
        # Should not raise — IMS detect() is never called
        results = registry.detect("EXEC CICS SEND MAP")
        assert results == []
        ims.detect.assert_not_called()

    def test_ims_skipped_in_registry_detected_plugins(self):
        """IMS should be skipped during registry.detected_plugins()."""
        from core.dialect.ims_plugin import ImsDialectPlugin
        ims = ImsDialectPlugin()
        ims.detect = MagicMock(side_effect=AssertionError("IMS detect should not be called"))

        registry = DialectRegistry()
        registry.register(ims)
        detected = registry.detected_plugins("EXEC SQL SELECT")
        assert detected == []
        ims.detect.assert_not_called()


# ---------------------------------------------------------------------------
# Tests: Plugin capability declarations match expected values
# ---------------------------------------------------------------------------

class TestPluginCapabilityDeclarations:
    def test_cics_capabilities(self):
        from core.dialect.cics_plugin import CicsDialectPlugin
        plugin = CicsDialectPlugin()
        assert plugin.has_capability(DialectCapability.DETECT)
        assert plugin.has_capability(DialectCapability.ENRICH_IR)
        assert plugin.has_capability(DialectCapability.GATE_C_FIX)
        assert plugin.has_capability(DialectCapability.GATE_D_HINT)
        # CICS does NOT have PARSE, BLUEPRINT, or TEMPLATE
        assert not plugin.has_capability(DialectCapability.PARSE)
        assert not plugin.has_capability(DialectCapability.BLUEPRINT)
        assert not plugin.has_capability(DialectCapability.TEMPLATE)

    def test_db2_capabilities(self):
        from core.dialect.db2_plugin import Db2DialectPlugin
        plugin = Db2DialectPlugin()
        assert plugin.has_capability(DialectCapability.DETECT)
        assert plugin.has_capability(DialectCapability.PARSE)
        assert plugin.has_capability(DialectCapability.ENRICH_IR)
        assert plugin.has_capability(DialectCapability.BLUEPRINT)
        assert plugin.has_capability(DialectCapability.TEMPLATE)
        assert plugin.has_capability(DialectCapability.GATE_C_FIX)
        assert plugin.has_capability(DialectCapability.GATE_D_HINT)

    def test_jcl_capabilities(self):
        from core.dialect.jcl_plugin import JclDialectPlugin
        plugin = JclDialectPlugin()
        assert plugin.has_capability(DialectCapability.DETECT)
        assert plugin.has_capability(DialectCapability.PARSE)
        assert plugin.has_capability(DialectCapability.BLUEPRINT)
        assert plugin.has_capability(DialectCapability.TEMPLATE)
        # JCL does NOT have ENRICH_IR, GATE_C_FIX, or GATE_D_HINT
        assert not plugin.has_capability(DialectCapability.ENRICH_IR)
        assert not plugin.has_capability(DialectCapability.GATE_C_FIX)
        assert not plugin.has_capability(DialectCapability.GATE_D_HINT)

    def test_ims_has_no_capabilities(self):
        from core.dialect.ims_plugin import ImsDialectPlugin
        plugin = ImsDialectPlugin()
        for cap in DialectCapability:
            assert not plugin.has_capability(cap)
