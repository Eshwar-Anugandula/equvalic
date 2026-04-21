"""
Cross-service method signature audit (Gate C Phase 8).

Builds an index of ``public`` methods on ``*Service`` classes and reports
call sites where a variable typed as ``XService`` invokes a method that
exists on the callee with a known return type (informational).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

try:
    from utils.path_utils import safe_read_text
except ImportError:
    from ...utils.path_utils import safe_read_text

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)

_SERVICE_FILE = re.compile(r"\w+Service\.java$")
_FIELD = re.compile(
    r"private\s+(?P<ctype>\w+)\s+(?P<var>\w+)\s*;",
)
_PUBLIC_METHOD = re.compile(
    r"public\s+(?P<ret>[\w<>,\s\.]+)\s+(?P<name>\w+)\s*\([^)]*\)\s*(?:throws[^{]+)?\{",
)
_CALL = re.compile(r"\b(?P<var>\w+)\.(?P<meth>\w+)\s*\(")


def _simple_type(t: str) -> str:
    t = (t or "").strip()
    if not t:
        return ""
    return t.replace("java.math.", "").replace("java.lang.", "").split()[-1]


def build_service_api_index(project_path: Path) -> Dict[str, Dict[str, str]]:
    """``ClassName`` -> ``methodName`` -> simple return type string."""
    index: Dict[str, Dict[str, str]] = {}
    for path in project_path.rglob("**/*Service.java"):
        if not _SERVICE_FILE.search(path.name):
            continue
        try:
            text = safe_read_text(path)
        except Exception:
            continue
        cls_match = re.search(r"public\s+class\s+(\w+)", text)
        if not cls_match:
            continue
        cls = cls_match.group(1)
        methods: Dict[str, str] = {}
        for m in _PUBLIC_METHOD.finditer(text):
            name = m.group("name")
            if name in ("class", "if", "else"):
                continue
            ret = _simple_type(m.group("ret"))
            methods[name] = ret
        if methods:
            index[cls] = methods
    return index


def audit_cross_service_calls(project_path: Path) -> List[str]:
    """Return warning lines for unresolved or unknown cross-service calls."""
    api = build_service_api_index(project_path)
    warnings: List[str] = []
    for path in project_path.rglob("**/*Service.java"):
        try:
            text = safe_read_text(path)
        except Exception:
            continue
        fields: Dict[str, str] = {}
        for fm in _FIELD.finditer(text):
            fields[fm.group("var")] = fm.group("ctype")

        # Collect local variable assignments: Type var = callee.method(...)
        local_vars: Dict[str, str] = {}
        for lm in re.finditer(
            r"(\w+)\s+(\w+)\s*=\s*(\w+)\.(\w+)\s*\(",
            text,
        ):
            local_vars[lm.group(2)] = lm.group(1)  # var -> declared type

        for call in _CALL.finditer(text):
            var = call.group("var")
            meth = call.group("meth")
            if var in ("this", "super", "log", "logger"):
                continue
            ctype = fields.get(var)
            if not ctype or not ctype.endswith("Service"):
                continue
            callee = api.get(ctype, {})
            if meth not in callee:
                warnings.append(
                    f"{path.name}: call `{var}.{meth}(...)` — "
                    f"no public `{meth}` found on `{ctype}` (verify blueprint / compile)."
                )
            else:
                # Check return type mismatch: does the caller expect a different type?
                callee_ret = _simple_type(callee[meth])
                # Find the assignment context for this call
                call_line = text[max(0, text.rfind("\n", 0, call.start()) + 1):call.end()]
                assign_match = re.match(
                    r"\s*(\w+)\s+\w+\s*=\s*" + re.escape(var) + r"\." + re.escape(meth),
                    call_line,
                )
                if assign_match:
                    caller_expects = _simple_type(assign_match.group(1))
                    if caller_expects and callee_ret and caller_expects != callee_ret:
                        warnings.append(
                            f"{path.name}: `{var}.{meth}(...)` returns `{callee_ret}` "
                            f"but caller expects `{caller_expects}` — type mismatch."
                        )
    for w in warnings[:50]:
        logger.warning("[GATE-C] cross-service audit: %s", w)
    if len(warnings) > 50:
        logger.warning(
            "[GATE-C] cross-service audit: ... %d more",
            len(warnings) - 50,
        )
    return warnings
