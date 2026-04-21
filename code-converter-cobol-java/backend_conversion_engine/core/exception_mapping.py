"""
Exception taxonomy data model and mapper classes for COBOL-to-Java conversion.

Defines the 19-class Java exception hierarchy rooted at CobolRuntimeException
in package com.migration.runtime.exception, plus SQLCODE and CICS RESP mappers.

Requirements traced: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Java Exception Taxonomy Spec (Req 1.1–1.8)
# ---------------------------------------------------------------------------

TAXONOMY_PACKAGE = "com.migration.runtime.exception"


@dataclass(frozen=True)
class JavaExceptionSpec:
    """Specification for a single Java exception class in the taxonomy.

    Each instance describes one class in the CobolRuntimeException hierarchy,
    including its parent, package, constructor signatures, and extra fields.
    """

    class_name: str
    parent_class: str
    package: str = TAXONOMY_PACKAGE
    is_abstract: bool = False
    extra_fields: List[Tuple[str, str, str]] = field(default_factory=list)
    """List of (java_type, field_name, getter_name) tuples."""
    constructors: List[Tuple[str, ...]] = field(default_factory=list)
    """Each tuple contains the Java parameter types for one constructor."""


# ---------------------------------------------------------------------------
# Standard constructor signatures
# ---------------------------------------------------------------------------

# Root / file / arithmetic: (), (String), (String, Throwable)
_BASE_CTORS: List[Tuple[str, ...]] = [
    (),
    ("String",),
    ("String", "Throwable"),
]

# CobolFileStatusException adds: (String fileStatus), (String fileStatus, String message)
_FILE_STATUS_CTORS: List[Tuple[str, ...]] = [
    (),
    ("String",),
    ("String", "Throwable"),
    ("String", "String"),  # fileStatus + message
]

# SQL leaf classes: (int), (int, String), (int, String, Throwable)
_SQL_CTORS: List[Tuple[str, ...]] = [
    ("int",),
    ("int", "String"),
    ("int", "String", "Throwable"),
]

# CICS leaf classes: (int, int), (int, int, String)
_CICS_CTORS: List[Tuple[str, ...]] = [
    ("int", "int"),
    ("int", "int", "String"),
]

# SQL extra field
_SQL_FIELDS: List[Tuple[str, str, str]] = [
    ("int", "sqlCode", "getSqlCode"),
]

# CICS extra fields
_CICS_FIELDS: List[Tuple[str, str, str]] = [
    ("int", "resp", "getResp"),
    ("int", "resp2", "getResp2"),
]

# FileStatus extra field
_FILE_STATUS_FIELDS: List[Tuple[str, str, str]] = [
    ("String", "fileStatus", "getFileStatus"),
]


# ---------------------------------------------------------------------------
# 19 Taxonomy Specs
# ---------------------------------------------------------------------------

# 1. Root — abstract, extends RuntimeException
_COBOL_RUNTIME_EXCEPTION = JavaExceptionSpec(
    class_name="CobolRuntimeException",
    parent_class="RuntimeException",
    is_abstract=True,
    constructors=list(_BASE_CTORS),
)

# 2–5. Abstract intermediates — extend CobolRuntimeException
_COBOL_FILE_EXCEPTION = JavaExceptionSpec(
    class_name="CobolFileException",
    parent_class="CobolRuntimeException",
    is_abstract=True,
    constructors=list(_BASE_CTORS),
)

_COBOL_ARITHMETIC_EXCEPTION = JavaExceptionSpec(
    class_name="CobolArithmeticException",
    parent_class="CobolRuntimeException",
    is_abstract=True,
    constructors=list(_BASE_CTORS),
)

_COBOL_SQL_EXCEPTION = JavaExceptionSpec(
    class_name="CobolSqlException",
    parent_class="CobolRuntimeException",
    is_abstract=True,
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

_COBOL_CICS_EXCEPTION = JavaExceptionSpec(
    class_name="CobolCicsException",
    parent_class="CobolRuntimeException",
    is_abstract=True,
    extra_fields=list(_CICS_FIELDS),
    constructors=list(_CICS_CTORS),
)

# 6–8. File leaf classes — extend CobolFileException
_COBOL_AT_END_EXCEPTION = JavaExceptionSpec(
    class_name="CobolAtEndException",
    parent_class="CobolFileException",
    constructors=list(_BASE_CTORS),
)

_COBOL_INVALID_KEY_EXCEPTION = JavaExceptionSpec(
    class_name="CobolInvalidKeyException",
    parent_class="CobolFileException",
    constructors=list(_BASE_CTORS),
)

_COBOL_FILE_STATUS_EXCEPTION = JavaExceptionSpec(
    class_name="CobolFileStatusException",
    parent_class="CobolFileException",
    extra_fields=list(_FILE_STATUS_FIELDS),
    constructors=list(_FILE_STATUS_CTORS),
)

# 9–10. Arithmetic leaf classes — extend CobolArithmeticException
_COBOL_SIZE_OVERFLOW_EXCEPTION = JavaExceptionSpec(
    class_name="CobolSizeOverflowException",
    parent_class="CobolArithmeticException",
    constructors=list(_BASE_CTORS),
)

_COBOL_DIVISION_BY_ZERO_EXCEPTION = JavaExceptionSpec(
    class_name="CobolDivisionByZeroException",
    parent_class="CobolArithmeticException",
    constructors=list(_BASE_CTORS),
)

# 11–16. SQL leaf classes — extend CobolSqlException
_COBOL_SQL_NOT_FOUND_EXCEPTION = JavaExceptionSpec(
    class_name="CobolSqlNotFoundException",
    parent_class="CobolSqlException",
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

_COBOL_DUPLICATE_KEY_EXCEPTION = JavaExceptionSpec(
    class_name="CobolDuplicateKeyException",
    parent_class="CobolSqlException",
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

_COBOL_DEADLOCK_EXCEPTION = JavaExceptionSpec(
    class_name="CobolDeadlockException",
    parent_class="CobolSqlException",
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

_COBOL_SQL_INTEGRITY_EXCEPTION = JavaExceptionSpec(
    class_name="CobolSqlIntegrityException",
    parent_class="CobolSqlException",
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

_COBOL_SQL_CONNECTION_EXCEPTION = JavaExceptionSpec(
    class_name="CobolSqlConnectionException",
    parent_class="CobolSqlException",
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

_COBOL_SQL_GENERIC_EXCEPTION = JavaExceptionSpec(
    class_name="CobolSqlGenericException",
    parent_class="CobolSqlException",
    extra_fields=list(_SQL_FIELDS),
    constructors=list(_SQL_CTORS),
)

# 17–21 (indices 17–19 in 1-based). CICS leaf classes — extend CobolCicsException
_COBOL_CICS_NOT_FOUND_EXCEPTION = JavaExceptionSpec(
    class_name="CobolCicsNotFoundException",
    parent_class="CobolCicsException",
    extra_fields=list(_CICS_FIELDS),
    constructors=list(_CICS_CTORS),
)

_COBOL_CICS_INVALID_REQUEST_EXCEPTION = JavaExceptionSpec(
    class_name="CobolCicsInvalidRequestException",
    parent_class="CobolCicsException",
    extra_fields=list(_CICS_FIELDS),
    constructors=list(_CICS_CTORS),
)

_COBOL_CICS_QUEUE_EXCEPTION = JavaExceptionSpec(
    class_name="CobolCicsQueueException",
    parent_class="CobolCicsException",
    extra_fields=list(_CICS_FIELDS),
    constructors=list(_CICS_CTORS),
)

_COBOL_CICS_LENGTH_EXCEPTION = JavaExceptionSpec(
    class_name="CobolCicsLengthException",
    parent_class="CobolCicsException",
    extra_fields=list(_CICS_FIELDS),
    constructors=list(_CICS_CTORS),
)

_COBOL_CICS_GENERIC_EXCEPTION = JavaExceptionSpec(
    class_name="CobolCicsGenericException",
    parent_class="CobolCicsException",
    extra_fields=list(_CICS_FIELDS),
    constructors=list(_CICS_CTORS),
)


# ---------------------------------------------------------------------------
# Lookup dictionary keyed by class name (Req 1.1–1.8)
# ---------------------------------------------------------------------------

TAXONOMY_SPECS: Dict[str, JavaExceptionSpec] = {
    spec.class_name: spec
    for spec in [
        # Root
        _COBOL_RUNTIME_EXCEPTION,
        # Abstract intermediates
        _COBOL_FILE_EXCEPTION,
        _COBOL_ARITHMETIC_EXCEPTION,
        _COBOL_SQL_EXCEPTION,
        _COBOL_CICS_EXCEPTION,
        # File leaves
        _COBOL_AT_END_EXCEPTION,
        _COBOL_INVALID_KEY_EXCEPTION,
        _COBOL_FILE_STATUS_EXCEPTION,
        # Arithmetic leaves
        _COBOL_SIZE_OVERFLOW_EXCEPTION,
        _COBOL_DIVISION_BY_ZERO_EXCEPTION,
        # SQL leaves
        _COBOL_SQL_NOT_FOUND_EXCEPTION,
        _COBOL_DUPLICATE_KEY_EXCEPTION,
        _COBOL_DEADLOCK_EXCEPTION,
        _COBOL_SQL_INTEGRITY_EXCEPTION,
        _COBOL_SQL_CONNECTION_EXCEPTION,
        _COBOL_SQL_GENERIC_EXCEPTION,
        # CICS leaves
        _COBOL_CICS_NOT_FOUND_EXCEPTION,
        _COBOL_CICS_INVALID_REQUEST_EXCEPTION,
        _COBOL_CICS_QUEUE_EXCEPTION,
        _COBOL_CICS_LENGTH_EXCEPTION,
        _COBOL_CICS_GENERIC_EXCEPTION,
    ]
}


# ---------------------------------------------------------------------------
# SQLCODE -> Java Exception Mapper (Req 5.1, 5.2, 5.3)
# ---------------------------------------------------------------------------

logger = logging.getLogger(__name__)

_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def _load_sqlcode_overrides() -> Dict[int, str]:
    """Load SQLCODE group overrides from ``sqlcode_groups.yaml``.

    Returns a dict mapping SQLCODE integers to taxonomy class names.
    If the file is missing or malformed the function returns an empty dict
    and logs a warning so the caller can fall back to built-in defaults.
    """
    yaml_path = _CONFIG_DIR / "sqlcode_groups.yaml"
    if not yaml_path.exists():
        return {}
    try:
        import yaml  # lazy import — yaml is optional at runtime

        with open(yaml_path, "r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        if not isinstance(raw, dict):
            logger.warning(
                "sqlcode_groups.yaml: expected a mapping at top level, got %s — "
                "falling back to built-in defaults",
                type(raw).__name__,
            )
            return {}
        overrides: Dict[int, str] = {}
        for key, value in raw.items():
            try:
                overrides[int(key)] = str(value)
            except (ValueError, TypeError):
                logger.warning(
                    "sqlcode_groups.yaml: skipping invalid entry %r -> %r",
                    key,
                    value,
                )
        return overrides
    except ImportError:
        logger.warning(
            "PyYAML is not installed — SQLCODE YAML overrides will not be loaded"
        )
        return {}
    except Exception:
        logger.warning(
            "sqlcode_groups.yaml: failed to parse — falling back to built-in defaults",
            exc_info=True,
        )
        return {}


class SqlcodeMapper:
    """Stateless SQLCODE -> Java exception type mapper.

    The mapper is thread-safe and holds no mutable instance state.
    Group mappings are resolved once at module import time by merging
    built-in defaults with optional YAML overrides (YAML wins).

    Requirements traced: 5.1, 5.2, 5.3
    """

    # Built-in defaults (Design §3.2)
    _BUILTIN_SQLCODE_GROUPS: Dict[int, str] = {
        100: "CobolSqlNotFoundException",
        -803: "CobolDuplicateKeyException",
        -911: "CobolDeadlockException",
        -913: "CobolDeadlockException",
        -530: "CobolSqlIntegrityException",
        -531: "CobolSqlIntegrityException",
        -532: "CobolSqlIntegrityException",
        -900: "CobolSqlConnectionException",
        -901: "CobolSqlConnectionException",
        -902: "CobolSqlConnectionException",
    }

    @staticmethod
    def to_exception(sql_code: int) -> Optional[str]:
        """Return the taxonomy class name for *sql_code*, or ``None`` for 0.

        * SQLCODE 0 -> ``None`` (no exception)
        * Explicitly mapped codes -> specific leaf class
        * All other negative codes -> ``CobolSqlGenericException``
        * Positive codes other than 0 and +100 -> ``None`` (warnings, not errors)
        """
        if sql_code == 0:
            return None
        result = _MERGED_SQLCODE_GROUPS.get(sql_code)
        if result is not None:
            return result
        if sql_code < 0:
            return "CobolSqlGenericException"
        return None


# Module-level merged dict — computed once at import time, then cached.
_MERGED_SQLCODE_GROUPS: Dict[int, str] = {
    **SqlcodeMapper._BUILTIN_SQLCODE_GROUPS,
    **_load_sqlcode_overrides(),
}

# Public alias so tests and other modules can inspect the effective groups.
SqlcodeMapper.SQLCODE_GROUPS = _MERGED_SQLCODE_GROUPS  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# CICS RESP -> Java Exception Mapper (Req 6.1, 6.2, 6.3)
# ---------------------------------------------------------------------------


def _load_cics_resp_overrides() -> Dict[int, str]:
    """Load CICS RESP group overrides from ``cics_resp_groups.yaml``.

    Returns a dict mapping RESP integers to taxonomy class names.
    If the file is missing or malformed the function returns an empty dict
    and logs a warning so the caller can fall back to built-in defaults.
    """
    yaml_path = _CONFIG_DIR / "cics_resp_groups.yaml"
    if not yaml_path.exists():
        return {}
    try:
        import yaml  # lazy import — yaml is optional at runtime

        with open(yaml_path, "r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        if not isinstance(raw, dict):
            logger.warning(
                "cics_resp_groups.yaml: expected a mapping at top level, got %s — "
                "falling back to built-in defaults",
                type(raw).__name__,
            )
            return {}
        overrides: Dict[int, str] = {}
        for key, value in raw.items():
            try:
                overrides[int(key)] = str(value)
            except (ValueError, TypeError):
                logger.warning(
                    "cics_resp_groups.yaml: skipping invalid entry %r -> %r",
                    key,
                    value,
                )
        return overrides
    except ImportError:
        logger.warning(
            "PyYAML is not installed — CICS RESP YAML overrides will not be loaded"
        )
        return {}
    except Exception:
        logger.warning(
            "cics_resp_groups.yaml: failed to parse — falling back to built-in defaults",
            exc_info=True,
        )
        return {}


class CicsRespMapper:
    """Stateless CICS RESP/RESP2 -> Java exception type mapper.

    The mapper is thread-safe and holds no mutable instance state.
    Group mappings are resolved once at module import time by merging
    built-in defaults with optional YAML overrides (YAML wins).

    Requirements traced: 6.1, 6.2, 6.3
    """

    # Built-in defaults (Design §3.3)
    _BUILTIN_RESP_GROUPS: Dict[int, str] = {
        13: "CobolCicsNotFoundException",
        16: "CobolCicsInvalidRequestException",
        2: "CobolCicsQueueException",
        3: "CobolCicsQueueException",
        28: "CobolCicsQueueException",
        22: "CobolCicsLengthException",
    }

    @staticmethod
    def to_exception(resp: int, resp2: int = 0) -> Optional[str]:
        """Return the taxonomy class name for *resp*/*resp2*, or ``None`` for RESP=0.

        * RESP 0 (NORMAL) -> ``None`` (no exception)
        * Explicitly mapped RESP codes -> specific leaf class
        * All other non-zero RESP values -> ``CobolCicsGenericException``
        """
        if resp == 0:
            return None
        result = _MERGED_CICS_RESP_GROUPS.get(resp)
        if result is not None:
            return result
        return "CobolCicsGenericException"


# Module-level merged dict — computed once at import time, then cached.
_MERGED_CICS_RESP_GROUPS: Dict[int, str] = {
    **CicsRespMapper._BUILTIN_RESP_GROUPS,
    **_load_cics_resp_overrides(),
}

# Public alias so tests and other modules can inspect the effective groups.
CicsRespMapper.RESP_GROUPS = _MERGED_CICS_RESP_GROUPS  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Import injection for generated Java files (Task 7.1)
# ---------------------------------------------------------------------------

import re as _re

# Pre-compiled patterns for three-tier import insertion
_IMPORT_LINE_RE = _re.compile(r"^import\s+", _re.MULTILINE)
_PACKAGE_LINE_RE = _re.compile(r"^package\s+[^;]+;", _re.MULTILINE)


def _ensure_exception_imports(
    java_source: str,
    specs: List[JavaExceptionSpec],
) -> str:
    """Inject missing taxonomy import statements into *java_source*.

    Uses a three-tier fallback for insertion point:
      1. After the last existing ``import`` line.
      2. If no imports exist, after the ``package`` statement semicolon.
      3. If no package statement exists, prepend to the file.

    Already-present imports are skipped (idempotent).

    Parameters
    ----------
    java_source:
        The full Java source text.
    specs:
        ``JavaExceptionSpec`` instances whose imports should be present.

    Returns
    -------
    str
        The (possibly modified) Java source with import lines injected.
    """
    if not specs or not java_source:
        return java_source

    # Build the set of import lines we need
    needed: List[str] = []
    for spec in specs:
        import_line = f"import {spec.package}.{spec.class_name};"
        if import_line not in java_source:
            needed.append(import_line)

    if not needed:
        return java_source  # all imports already present

    import_block = "\n".join(needed) + "\n"

    # Tier 1: after the last import line
    last_import_end = -1
    for m in _IMPORT_LINE_RE.finditer(java_source):
        # Find the end of this import line (next newline)
        line_end = java_source.find("\n", m.start())
        if line_end == -1:
            line_end = len(java_source)
        last_import_end = line_end

    if last_import_end >= 0:
        insert_pos = last_import_end + 1  # after the newline
        return java_source[:insert_pos] + import_block + java_source[insert_pos:]

    # Tier 2: after the package statement
    pkg_match = _PACKAGE_LINE_RE.search(java_source)
    if pkg_match:
        insert_pos = pkg_match.end()
        # Skip past the newline after the semicolon if present
        if insert_pos < len(java_source) and java_source[insert_pos] == "\n":
            insert_pos += 1
        return java_source[:insert_pos] + "\n" + import_block + java_source[insert_pos:]

    # Tier 3: prepend to file
    return import_block + "\n" + java_source
