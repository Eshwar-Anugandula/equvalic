"""
Pytest bootstrap: make ``shared.*`` and ``ir_schema`` importable without relying on
a broken editable layout for cobol-platform-shared.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

# ── Hypothesis speed profiles ──────────────────────────────────────────
# Usage:  HYPOTHESIS_PROFILE=fast pytest ...
#   or:   pytest --hypothesis-seed=0   (uses default profile)
try:
    from hypothesis import settings as _hsettings, HealthCheck as _HC

    _hsettings.register_profile(
        "fast",
        max_examples=10,
        deadline=None,
        suppress_health_check=[_HC.too_slow],
    )
    _hsettings.register_profile(
        "default",
        max_examples=50,
        deadline=None,
        suppress_health_check=[_HC.too_slow],
    )
    _profile = os.environ.get("HYPOTHESIS_PROFILE", "fast")
    _hsettings.load_profile(_profile)
except ImportError:
    pass


def _install_tree_sitter_compat() -> None:
    """Normalize tree-sitter APIs across 0.20/0.21+ variants for tests."""
    try:
        import tree_sitter
    except ImportError:
        return

    original_language = getattr(tree_sitter, "Language", None)
    if original_language is not None and not getattr(original_language, "_codex_compat", False):
        def _compat_language(*args, **kwargs):
            if len(args) == 2 and not kwargs:
                try:
                    return original_language(args[0])
                except TypeError:
                    return original_language(*args)
            return original_language(*args, **kwargs)

        _compat_language._codex_compat = True  # type: ignore[attr-defined]
        tree_sitter.Language = _compat_language  # type: ignore[assignment]

    parser_cls = getattr(tree_sitter, "Parser", None)
    if parser_cls is not None and not hasattr(parser_cls, "set_language"):
        def _set_language(self, language):
            self.language = language

        parser_cls.set_language = _set_language  # type: ignore[attr-defined]


def _code_converter_root() -> Path:
    # tests/conftest.py -> tests -> backend_conversion_engine -> code-converter-cobol-java -> code_converter
    return Path(__file__).resolve().parents[3]


def _install_shared_shim(shared_root: Path) -> None:
    if "shared" in sys.modules:
        return
    pkg = types.ModuleType("shared")
    pkg.__path__ = [str(shared_root)]  # type: ignore[attr-defined]
    sys.modules["shared"] = pkg
    for stem in (
        "artifact_validator",
        "platform_config",
        "path_resolver",
        "file_lock",
        "sql_table_inference",
        "wave_plan_contract",
        "semantic_tags",
        "java_scaffold_preview",
        "consolidation_rules",
        "layout_contract",
    ):
        py = shared_root / f"{stem}.py"
        if not py.is_file():
            continue
        fq = f"shared.{stem}"
        spec = importlib.util.spec_from_file_location(fq, py)
        if spec is None or spec.loader is None:
            continue
        mod = importlib.util.module_from_spec(spec)
        sys.modules[fq] = mod
        spec.loader.exec_module(mod)
        setattr(pkg, stem, mod)


def pytest_configure() -> None:
    root = _code_converter_root()
    bce = Path(__file__).resolve().parents[1]
    _install_tree_sitter_compat()

    ir_parent = root / "ir-schema"
    if ir_parent.is_dir():
        p = str(ir_parent)
        if p not in sys.path:
            sys.path.insert(0, p)

    shared_root = root / "shared"
    if shared_root.is_dir():
        _install_shared_shim(shared_root)

    p = str(bce)
    if p not in sys.path:
        sys.path.insert(0, p)
