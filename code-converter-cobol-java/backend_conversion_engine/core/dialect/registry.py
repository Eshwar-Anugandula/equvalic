"""
DialectRegistry — discovers, stores, and queries dialect plugins.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .plugin import DialectCapability, DialectDetectionResult, DialectPlugin

logger = logging.getLogger(__name__)


class DialectRegistry:
    """Thread-safe registry of dialect plugins."""

    def __init__(self) -> None:
        self._plugins: Dict[str, DialectPlugin] = {}

    def register(self, plugin: DialectPlugin) -> None:
        self._plugins[plugin.name] = plugin
        logger.info(f"[DialectRegistry] Registered: {plugin.display_name} ({plugin.name})")

    def unregister(self, name: str) -> None:
        self._plugins.pop(name, None)

    def detect(self, cobol_source: str) -> List[DialectDetectionResult]:
        results: List[DialectDetectionResult] = []
        for plugin in self._plugins.values():
            if not plugin.has_capability(DialectCapability.DETECT):
                continue
            try:
                result = plugin.detect(cobol_source)
                if result.detected:
                    results.append(result)
            except Exception as e:
                logger.warning(f"[DialectRegistry] Detection failed for {plugin.name}: {e}")
        return results

    def detected_plugins(self, cobol_source: str) -> List[DialectPlugin]:
        detected: List[DialectPlugin] = []
        for plugin in self._plugins.values():
            if not plugin.has_capability(DialectCapability.DETECT):
                continue
            try:
                if plugin.detect(cobol_source).detected:
                    detected.append(plugin)
            except Exception:
                pass
        return detected

    def active_plugins(self, ir_program: Dict[str, Any]) -> List[DialectPlugin]:
        return [p for p in self._plugins.values() if p.is_active_in_ir(ir_program)]

    def get(self, name: str) -> Optional[DialectPlugin]:
        return self._plugins.get(name)

    @property
    def all_plugins(self) -> List[DialectPlugin]:
        return list(self._plugins.values())

    @property
    def plugin_names(self) -> List[str]:
        return list(self._plugins.keys())

    def __len__(self) -> int:
        return len(self._plugins)

    def __contains__(self, name: str) -> bool:
        return name in self._plugins


_default_registry: Optional[DialectRegistry] = None


def get_default_registry() -> DialectRegistry:
    global _default_registry
    if _default_registry is None:
        _default_registry = DialectRegistry()
        _auto_register_builtins(_default_registry)
    return _default_registry


def _auto_register_builtins(registry: DialectRegistry) -> None:
    try:
        from .cics_plugin import CicsDialectPlugin
        registry.register(CicsDialectPlugin())
    except ImportError as e:
        logger.debug(f"[DialectRegistry] CICS plugin not available: {e}")
    try:
        from .db2_plugin import Db2DialectPlugin
        registry.register(Db2DialectPlugin())
    except ImportError as e:
        logger.debug(f"[DialectRegistry] DB2 plugin not available: {e}")
    try:
        from .jcl_plugin import JclDialectPlugin
        registry.register(JclDialectPlugin())
    except ImportError as e:
        logger.debug(f"[DialectRegistry] JCL plugin not available: {e}")
    try:
        from .ims_plugin import ImsDialectPlugin
        registry.register(ImsDialectPlugin())
    except ImportError as e:
        logger.debug(f"[DialectRegistry] IMS plugin not available: {e}")
