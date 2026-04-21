"""Align JPA entity field types with IR PIC-derived truth (Gate C Phase 8)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

try:
    from utils.path_utils import safe_read_text, safe_write_text
except ImportError:
    from ...utils.path_utils import safe_read_text, safe_write_text

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    import logging
    logger = logging.getLogger(__name__)

_FIELD_RE = re.compile(
    r"^\s*private\s+(?P<type>[\w<>,\s\.]+)\s+(?P<name>\w+)\s*(?:=\s*[^;]+)?;",
    re.MULTILINE,
)


def _simple_java_name(t: str) -> str:
    t = (t or "").strip()
    if not t:
        return ""
    return t.split(".")[-1].replace(">", "").replace("<", "")


def _truth_expects_better_than_string(truth: str) -> bool:
    t = _simple_java_name(truth)
    return t in ("BigDecimal", "Integer", "Long", "Double", "Float")


def apply_ir_truth_to_entity_fields(
    project_path: Path,
    truth: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Rewrite ``private String <name>`` to PIC-derived types when clearly wrong.

    Conservative: only ``String`` -> numeric/BigDecimal when truth map says so.
    """
    fixes: List[Dict[str, Any]] = []
    if not truth:
        return fixes

    for java_file in project_path.rglob("**/*.java"):
        rel = str(java_file).replace("\\", "/")
        if "/model/" not in rel and "/domain/" not in rel:
            continue
        try:
            content = safe_read_text(java_file)
        except Exception:
            continue
        if "@Entity" not in content and "@Table" not in content and "Jpa" not in content:
            continue

        original = content

        def repl(m: re.Match) -> str:
            decl_type = m.group("type").strip()
            fname = m.group("name")
            if fname not in truth:
                return m.group(0)
            want = truth[fname]
            simple_decl = _simple_java_name(decl_type)
            simple_want = _simple_java_name(want)
            if simple_decl == simple_want:
                return m.group(0)
            if simple_decl != "String":
                return m.group(0)
            if not _truth_expects_better_than_string(want):
                return m.group(0)
            new_type = (
                "java.math.BigDecimal"
                if simple_want == "BigDecimal"
                else ("Long" if simple_want == "Long" else "Integer")
            )
            fixes.append({
                "file": str(java_file),
                "field": fname,
                "from": decl_type,
                "to": new_type,
            })
            return m.group(0).replace(
                f"private {decl_type} {fname}",
                f"private {new_type} {fname}",
                1,
            )

        new_content = _FIELD_RE.sub(repl, content)
        if new_content != original:
            safe_write_text(java_file, new_content)
            logger.info(
                "[GATE-C] IR truth entity field alignment: %s",
                java_file.name,
            )
    return fixes
