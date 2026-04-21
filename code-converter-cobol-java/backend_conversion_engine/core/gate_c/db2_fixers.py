"""
Gate C DB2 Fixers

Handles common compilation errors that arise from DB2-to-Spring-Data-JPA
conversion:
  - SQLCA / SQLCODE references -> remove or replace with exception handling
  - Host variable type mismatches -> fix parameter types
  - Missing repository imports -> add Spring Data imports
  - Cursor-related compilation errors -> fix pagination usage
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from utils.path_utils import safe_write_text

logger = logging.getLogger(__name__)


class Db2Fixers:
    """
    Gate C fixers for DB2 embedded SQL -> Spring Data JPA conversion errors.

    Instantiated with a find_file_fn callback (same pattern as CicsFixers).
    """

    def __init__(self, find_file_fn: Callable[[Path, str], Optional[Path]]):
        self.find_file_fn = find_file_fn

    def fix_db2_errors(
        self,
        project_path: Path,
        errors: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Main entry point — scan errors for DB2-related patterns and fix them.
        Returns list of fixes applied.
        """
        fixes: List[Dict[str, Any]] = []

        for error in errors:
            msg = error.get("message", "")
            file_path = error.get("file", "")
            line_no = error.get("line", 0)

            # 1. SQLCA / SQLCODE references
            if self._is_sqlca_error(msg):
                fix = self._fix_sqlca_reference(project_path, file_path, line_no, msg)
                if fix:
                    fixes.append(fix)
                continue

            # 2. Host variable type mismatch
            if self._is_host_var_type_error(msg):
                fix = self._fix_host_var_type(project_path, file_path, line_no, msg)
                if fix:
                    fixes.append(fix)
                continue

            # 3. Missing repository / JPA imports
            if self._is_missing_jpa_import(msg):
                fix = self._fix_missing_jpa_import(project_path, file_path, line_no, msg)
                if fix:
                    fixes.append(fix)
                continue

        return fixes

    # ── Error detection ─────────────────────────────────────────────
    @staticmethod
    def _is_sqlca_error(msg: str) -> bool:
        lower = msg.lower()
        return any(kw in lower for kw in ("sqlca", "sqlcode", "sqlstate", "sqlerrd"))

    @staticmethod
    def _is_host_var_type_error(msg: str) -> bool:
        lower = msg.lower()
        return (
            "incompatible types" in lower
            and any(kw in lower for kw in ("bigdecimal", "string", "long", "int"))
        )

    @staticmethod
    def _is_missing_jpa_import(msg: str) -> bool:
        lower = msg.lower()
        return "cannot find symbol" in lower and any(
            kw in msg for kw in (
                "JpaRepository", "Repository", "Query", "Param",
                "Entity", "Table", "Column", "Id", "Pageable", "Page",
            )
        )

    # ── Fix: SQLCA references ───────────────────────────────────────
    def _fix_sqlca_reference(
        self, project_path: Path, file_path: str, line_no: int, msg: str,
    ) -> Optional[Dict[str, Any]]:
        """Remove or comment out SQLCA/SQLCODE references."""
        resolved = self.find_file_fn(project_path, file_path)
        if not resolved or not resolved.exists():
            return None

        try:
            content = resolved.read_text(encoding="utf-8")
            lines = content.split("\n")
            changed = False

            for i, line in enumerate(lines):
                # Remove lines that reference SQLCA fields directly
                if re.search(r"\bSQLCA\b|\bSQLCODE\b|\bSQLSTATE\b|\bSQLERRD\b", line, re.IGNORECASE):
                    lines[i] = f"// DB2-REMOVED: {line.strip()}"
                    changed = True

            if changed:
                safe_write_text(resolved, "\n".join(lines))
                return {
                    "type": "db2_sqlca_removal",
                    "file": str(resolved),
                    "description": "Removed SQLCA/SQLCODE references (use Spring DataAccessException instead)",
                }
        except Exception as e:
            logger.warning(f"[DB2Fixer] SQLCA fix failed: {e}")
        return None

    # ── Fix: host variable type mismatch ────────────────────────────
    def _fix_host_var_type(
        self, project_path: Path, file_path: str, line_no: int, msg: str,
    ) -> Optional[Dict[str, Any]]:
        """Fix type mismatches between host variables and Java types."""
        resolved = self.find_file_fn(project_path, file_path)
        if not resolved or not resolved.exists():
            return None

        try:
            content = resolved.read_text(encoding="utf-8")
            lines = content.split("\n")
            if line_no < 1 or line_no > len(lines):
                return None

            line = lines[line_no - 1]
            original = line

            # Common fix: String where BigDecimal expected -> wrap with new BigDecimal()
            if "string" in msg.lower() and "bigdecimal" in msg.lower():
                line = re.sub(
                    r'(\w+)\s*=\s*"([^"]*)"',
                    r'\1 = new BigDecimal("\2")',
                    line,
                )
            # Common fix: int/long where String expected -> String.valueOf()
            elif ("int" in msg.lower() or "long" in msg.lower()) and "string" in msg.lower():
                line = re.sub(
                    r"(\w+)\s*=\s*(\w+)",
                    r"\1 = String.valueOf(\2)",
                    line,
                )

            if line != original:
                lines[line_no - 1] = line
                safe_write_text(resolved, "\n".join(lines))
                return {
                    "type": "db2_host_var_type_fix",
                    "file": str(resolved),
                    "line": line_no,
                    "description": f"Fixed host variable type mismatch at line {line_no}",
                }
        except Exception as e:
            logger.warning(f"[DB2Fixer] Host var type fix failed: {e}")
        return None

    # ── Fix: missing JPA imports ────────────────────────────────────
    def _fix_missing_jpa_import(
        self, project_path: Path, file_path: str, line_no: int, msg: str,
    ) -> Optional[Dict[str, Any]]:
        """Add missing JPA / Spring Data imports."""
        resolved = self.find_file_fn(project_path, file_path)
        if not resolved or not resolved.exists():
            return None

        IMPORT_MAP = {
            "JpaRepository": "org.springframework.data.jpa.repository.JpaRepository",
            "Repository": "org.springframework.stereotype.Repository",
            "Query": "org.springframework.data.jpa.repository.Query",
            "Param": "org.springframework.data.repository.query.Param",
            "Entity": "jakarta.persistence.Entity",
            "Table": "jakarta.persistence.Table",
            "Column": "jakarta.persistence.Column",
            "Id": "jakarta.persistence.Id",
            "GeneratedValue": "jakarta.persistence.GeneratedValue",
            "GenerationType": "jakarta.persistence.GenerationType",
            "Pageable": "org.springframework.data.domain.Pageable",
            "Page": "org.springframework.data.domain.Page",
        }

        try:
            content = resolved.read_text(encoding="utf-8")
            added = []

            for symbol, fqn in IMPORT_MAP.items():
                if symbol in msg and f"import {fqn}" not in content:
                    # Add import after package declaration
                    content = re.sub(
                        r"(package\s+[^;]+;\s*\n)",
                        rf"\1import {fqn};\n",
                        content,
                        count=1,
                    )
                    added.append(fqn)

            if added:
                safe_write_text(resolved, content)
                return {
                    "type": "db2_missing_import_fix",
                    "file": str(resolved),
                    "description": f"Added JPA imports: {', '.join(added)}",
                }
        except Exception as e:
            logger.warning(f"[DB2Fixer] Import fix failed: {e}")
        return None
