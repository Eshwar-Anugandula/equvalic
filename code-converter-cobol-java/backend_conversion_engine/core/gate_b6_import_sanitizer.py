"""
Gate B.6: Import Sanitizer

Removes unused imports and adds missing ones after LLM generation.
Runs after B.5 (API Contract Validation) and before B.7 (CobolMath Arity Fix).

Deterministic — no LLM calls.  Operates on the Java source text directly
using regex-based analysis.

Execution order: Seed → B.1 → B.1.1 → B.1.5 → B.2 → B.3 → B.5 → **B.6** → B.7 → B.8
"""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Set, Tuple

logger = logging.getLogger(__name__)

# Common imports that should be present based on code patterns
_IMPORT_TRIGGERS: Dict[str, str] = {
    "BigDecimal": "import java.math.BigDecimal;",
    "RoundingMode": "import java.math.RoundingMode;",
    "List": "import java.util.List;",
    "ArrayList": "import java.util.ArrayList;",
    "Map": "import java.util.Map;",
    "HashMap": "import java.util.HashMap;",
    "Optional": "import java.util.Optional;",
    "LocalDate": "import java.time.LocalDate;",
    "LocalDateTime": "import java.time.LocalDateTime;",
    "Logger": "import org.slf4j.Logger;",
    "LoggerFactory": "import org.slf4j.LoggerFactory;",
    "Transactional": "import org.springframework.transaction.annotation.Transactional;",
}

# Imports that are always safe to have (never remove even if unused)
_SAFE_IMPORTS: Set[str] = {
    "import lombok.extern.slf4j.Slf4j;",
    "import org.springframework.beans.factory.annotation.Autowired;",
    "import org.springframework.stereotype.Service;",
}


def sanitize_imports(service_code: str) -> Tuple[str, Dict[str, List[str]]]:
    """Remove unused imports and add missing ones.

    Returns (sanitized_code, report) where report has keys:
    - ``removed``: list of removed import statements
    - ``added``: list of added import statements
    """
    report: Dict[str, List[str]] = {"removed": [], "added": []}

    if not service_code or not service_code.strip():
        return service_code, report

    lines = service_code.splitlines()

    # Separate import lines from code lines
    import_lines: List[Tuple[int, str]] = []  # (line_index, import_statement)
    code_body = []
    package_line_idx = -1

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("package "):
            package_line_idx = i
            code_body.append(line)
        elif stripped.startswith("import "):
            import_lines.append((i, stripped))
        else:
            code_body.append(line)

    # Build the code body text (everything except imports) for usage analysis
    body_text = "\n".join(code_body)

    # Phase 1: Remove unused imports
    kept_imports: List[str] = []
    for _, imp_stmt in import_lines:
        if imp_stmt in _SAFE_IMPORTS:
            kept_imports.append(imp_stmt)
            continue

        # Extract the simple class name from the import
        match = re.match(r"import\s+(?:static\s+)?([\w.]+)\s*;", imp_stmt)
        if not match:
            kept_imports.append(imp_stmt)
            continue

        fqn = match.group(1)
        simple_name = fqn.rsplit(".", 1)[-1]

        # Check if the simple name appears in the code body
        # Use word boundary to avoid false positives (e.g., "List" in "ArrayList")
        if re.search(rf"\b{re.escape(simple_name)}\b", body_text):
            kept_imports.append(imp_stmt)
        else:
            report["removed"].append(imp_stmt)

    # Phase 2: Add missing imports
    existing_simple_names = set()
    for imp in kept_imports:
        m = re.match(r"import\s+(?:static\s+)?([\w.]+)\s*;", imp)
        if m:
            existing_simple_names.add(m.group(1).rsplit(".", 1)[-1])

    for trigger_name, import_stmt in _IMPORT_TRIGGERS.items():
        if trigger_name in existing_simple_names:
            continue
        # Check if the trigger name is used in the code body
        if re.search(rf"\b{re.escape(trigger_name)}\b", body_text):
            kept_imports.append(import_stmt)
            report["added"].append(import_stmt)

    # Deduplicate imports (preserve order)
    seen: Set[str] = set()
    deduped_imports: List[str] = []
    for imp in kept_imports:
        if imp not in seen:
            deduped_imports.append(imp)
            seen.add(imp)

    # Reassemble the file: package → imports → rest
    output_lines: List[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("import "):
            continue  # skip all original imports
        output_lines.append(line)

    # Find insertion point (after package line, before first non-empty non-package line)
    insert_idx = 0
    for i, line in enumerate(output_lines):
        if line.strip().startswith("package "):
            insert_idx = i + 1
            break

    # Insert a blank line + sorted imports
    import_block = sorted(deduped_imports)
    if import_block:
        output_lines.insert(insert_idx, "")
        for j, imp in enumerate(import_block):
            output_lines.insert(insert_idx + 1 + j, imp)
        output_lines.insert(insert_idx + 1 + len(import_block), "")

    return "\n".join(output_lines), report


def apply_import_sanitization(
    service_code: str,
    program_name: str,
) -> Tuple[str, Dict[str, List[str]]]:
    """Run B.6 import sanitization and return (sanitized_code, report).

    Logs results for pipeline observability.
    """
    sanitized, report = sanitize_imports(service_code)

    removed_count = len(report["removed"])
    added_count = len(report["added"])

    if removed_count or added_count:
        logger.info(
            "  [Gate B.6] %s: removed %d unused import(s), added %d missing import(s)",
            program_name,
            removed_count,
            added_count,
        )
    else:
        logger.debug(
            "  [Gate B.6] %s: imports clean (no changes needed)",
            program_name,
        )

    return sanitized, report
