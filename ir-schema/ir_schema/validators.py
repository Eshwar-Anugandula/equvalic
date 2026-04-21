"""IR schema validation logic.

Provides validate_ir() for checking IR dicts against the schema,
validate_type_resolution_fields() for type resolution field constraints,
and IRVersionError for version mismatch errors.
"""


class IRVersionError(Exception):
    """Raised when IR schema version is below MIN_SUPPORTED_VERSION."""
    pass


# --- Type resolution validation constants ---
VALID_RESOLUTION_SOURCES = {"pic_clause", "usage_clause", "naming_heuristic", "manual", ""}
VALID_ROUNDING_MODES = {"HALF_UP", "HALF_DOWN", "HALF_EVEN", "UP", "DOWN", "CEILING", "FLOOR", "UNNECESSARY"}
REQUIRED_INTERP_KEYS = {"interpretation_name", "java_type", "field_layout"}


def validate_ir(ir_dict: dict) -> None:
    """Validate an IR dict against the schema. Raises ValueError on failure.

    Checks that all required top-level fields are present, that
    data_model.records entries (when present) are dicts, and that
    type resolution fields satisfy all constraints.

    Args:
        ir_dict: The IR dictionary to validate.

    Raises:
        ValueError: If a required field is missing, records contain
            non-dict entries, or type resolution constraints are violated.
    """
    required_fields = ["program_name", "ir_schema_version", "data_model"]
    for field in required_fields:
        if field not in ir_dict:
            raise ValueError(
                f"IR validation failed: missing required field '{field}'"
            )

    data_model = ir_dict.get("data_model", {})
    records = data_model.get("records", [])
    if records is not None:
        for i, record in enumerate(records):
            if not isinstance(record, dict):
                raise ValueError(
                    f"IR validation failed: data_model.records[{i}] is not a dict"
                )

    validate_type_resolution_fields(ir_dict)

    # Validate error-handling fields for IR 2.2+ documents
    validate_error_handling_fields(ir_dict)


def _collect_fields(structure: dict) -> list:
    """Recursively collect all field and group dicts from a structure dict."""
    results = []
    if not isinstance(structure, dict):
        return results

    stype = structure.get("type", "")
    if stype == "field" or stype == "group":
        results.append(structure)

    if stype == "group":
        for child in structure.get("children", []):
            results.extend(_collect_fields(child))

    return results


def validate_type_resolution_fields(ir_dict: dict) -> None:
    """Validate type resolution, REDEFINES, and OCCURS fields on all IR fields.

    Iterates all fields in all records of the IR dict and enforces:
      1. resolution_confidence in [0.0, 1.0]
      2. resolution_source in VALID_RESOLUTION_SOURCES
      3. java_precision requires java_type == "BigDecimal"
      4. java_scale requires java_precision
      5. java_scale <= java_precision (both non-None)
      6. rounding_mode in VALID_ROUNDING_MODES (or None)
      7. occurs_depending_on requires occurs_max
      8. occurs_max >= 1 when set
      9. redefines_interpretations entries must have REQUIRED_INTERP_KEYS

    Args:
        ir_dict: The IR dictionary to validate.

    Raises:
        ValueError: If any type resolution constraint is violated.
    """
    data_model = ir_dict.get("data_model", {})
    records = data_model.get("records", [])
    if not records:
        return

    for record in records:
        if not isinstance(record, dict):
            continue

        structure = record.get("structure", {})
        all_fields = _collect_fields(structure)

        for fd in all_fields:
            name = fd.get("name", "UNKNOWN")
            _validate_single_field(fd, name)


def _validate_single_field(fd: dict, name: str) -> None:
    """Validate type resolution constraints on a single field/group dict."""
    # Rule 1: confidence range [0.0, 1.0]
    confidence = fd.get("resolution_confidence", 0.0)
    if isinstance(confidence, (int, float)) and (confidence < 0.0 or confidence > 1.0):
        raise ValueError(
            f"Field '{name}': resolution_confidence {confidence} is outside [0.0, 1.0]"
        )

    # Rule 2: resolution_source enum check
    source = fd.get("resolution_source", "")
    if source not in VALID_RESOLUTION_SOURCES:
        raise ValueError(
            f"Field '{name}': resolution_source '{source}' is not in {VALID_RESOLUTION_SOURCES}"
        )

    # Rule 3: precision requires BigDecimal
    java_precision = fd.get("java_precision")
    java_type = fd.get("java_type", "")
    if java_precision is not None and java_type != "BigDecimal":
        raise ValueError(
            f"Field '{name}': java_precision is set but java_type is '{java_type}', not 'BigDecimal'"
        )

    # Rule 4: scale requires precision
    java_scale = fd.get("java_scale")
    if java_scale is not None and java_precision is None:
        raise ValueError(
            f"Field '{name}': java_scale is set but java_precision is None"
        )

    # Rule 5: scale <= precision
    if java_scale is not None and java_precision is not None and java_scale > java_precision:
        raise ValueError(
            f"Field '{name}': java_scale ({java_scale}) > java_precision ({java_precision})"
        )

    # Rule 6: rounding_mode enum check
    rounding_mode = fd.get("rounding_mode")
    if rounding_mode is not None and rounding_mode not in VALID_ROUNDING_MODES:
        raise ValueError(
            f"Field '{name}': rounding_mode '{rounding_mode}' is not in {VALID_ROUNDING_MODES}"
        )

    # Rule 7: ODO requires occurs_max
    occurs_depending_on = fd.get("occurs_depending_on")
    occurs_max = fd.get("occurs_max")
    if occurs_depending_on is not None and occurs_max is None:
        raise ValueError(
            f"Field '{name}': occurs_depending_on is set but occurs_max is None"
        )

    # Rule 8: occurs_max >= 1 when set
    if occurs_max is not None and occurs_max < 1:
        raise ValueError(
            f"Field '{name}': occurs_max ({occurs_max}) must be >= 1"
        )

    # Rule 9: REDEFINES interpretation required keys
    interps = fd.get("redefines_interpretations", [])
    for i, interp in enumerate(interps):
        if not isinstance(interp, dict):
            raise ValueError(
                f"Field '{name}': redefines_interpretations[{i}] is not a dict"
            )
        missing = REQUIRED_INTERP_KEYS - set(interp.keys())
        if missing:
            raise ValueError(
                f"Field '{name}': redefines_interpretations[{i}] is missing keys: {missing}"
            )

# --- Valid handler types for error_handlers entries ---
VALID_HANDLER_TYPES = {
    "AT_END", "NOT_AT_END", "INVALID_KEY", "NOT_INVALID_KEY",
    "ON_SIZE_ERROR", "NOT_ON_SIZE_ERROR",
}


def _version_gte(version_str: str, target: str) -> bool:
    """Return True if *version_str* >= *target* using simple tuple comparison."""
    def _parse(v: str):
        return tuple(int(x) for x in v.split("."))
    try:
        return _parse(version_str) >= _parse(target)
    except (ValueError, TypeError):
        return False


def validate_error_handling_fields(ir_dict: dict) -> None:
    """Validate error-handling fields on IR 2.2+ documents.

    Version-gated: only validates when ir_schema_version >= 2.2.
    IR 2.1 documents pass through with missing fields treated as None.

    Checks:
      - sql_context structure when present (must be dict with known keys)
      - cics_context structure when present (must be dict with known keys)
      - error_handlers entries have valid handler_type values

    Args:
        ir_dict: The IR dictionary to validate.

    Raises:
        ValueError: If error-handling fields are malformed.
    """
    version = ir_dict.get("ir_schema_version", "2.1")
    if not _version_gte(version, "2.2"):
        return  # IR 2.1 documents skip error-handling validation

    data_model = ir_dict.get("data_model", {})
    paragraphs = ir_dict.get("paragraphs", [])
    sections = ir_dict.get("sections", [])

    # Collect all statements from paragraphs and sections
    all_statements = []
    for para in paragraphs:
        if isinstance(para, dict):
            all_statements.extend(para.get("statements", []))
    for section in sections:
        if isinstance(section, dict):
            for para in section.get("paragraphs", []):
                if isinstance(para, dict):
                    all_statements.extend(para.get("statements", []))

    for i, stmt in enumerate(all_statements):
        if not isinstance(stmt, dict):
            continue

        # Validate sql_context
        sql_ctx = stmt.get("sql_context")
        if sql_ctx is not None:
            if not isinstance(sql_ctx, dict):
                raise ValueError(
                    f"Statement [{i}]: sql_context must be a dict, got {type(sql_ctx).__name__}"
                )
            _validate_sql_context(sql_ctx, i)

        # Validate cics_context
        cics_ctx = stmt.get("cics_context")
        if cics_ctx is not None:
            if not isinstance(cics_ctx, dict):
                raise ValueError(
                    f"Statement [{i}]: cics_context must be a dict, got {type(cics_ctx).__name__}"
                )
            _validate_cics_context(cics_ctx, i)

        # Validate error_handlers
        handlers = stmt.get("error_handlers")
        if handlers is not None:
            if not isinstance(handlers, list):
                raise ValueError(
                    f"Statement [{i}]: error_handlers must be a list, got {type(handlers).__name__}"
                )
            for j, handler in enumerate(handlers):
                if not isinstance(handler, dict):
                    raise ValueError(
                        f"Statement [{i}].error_handlers[{j}]: must be a dict"
                    )
                ht = handler.get("handler_type")
                if ht is not None and ht not in VALID_HANDLER_TYPES:
                    raise ValueError(
                        f"Statement [{i}].error_handlers[{j}]: "
                        f"handler_type '{ht}' is not in {VALID_HANDLER_TYPES}"
                    )


def _validate_sql_context(ctx: dict, stmt_index: int) -> None:
    """Validate structure of a sql_context dict."""
    allowed_keys = {
        "whenever_not_found", "whenever_sqlerror", "whenever_sqlwarning",
        "host_variables", "cursor_name",
    }
    for key in ctx:
        if key not in allowed_keys:
            raise ValueError(
                f"Statement [{stmt_index}].sql_context: unknown key '{key}'"
            )
    hv = ctx.get("host_variables")
    if hv is not None and not isinstance(hv, list):
        raise ValueError(
            f"Statement [{stmt_index}].sql_context.host_variables must be a list"
        )


def _validate_cics_context(ctx: dict, stmt_index: int) -> None:
    """Validate structure of a cics_context dict."""
    allowed_keys = {"resp_field", "resp2_field", "command", "resp_checks"}
    for key in ctx:
        if key not in allowed_keys:
            raise ValueError(
                f"Statement [{stmt_index}].cics_context: unknown key '{key}'"
            )
    rc = ctx.get("resp_checks")
    if rc is not None and not isinstance(rc, list):
        raise ValueError(
            f"Statement [{stmt_index}].cics_context.resp_checks must be a list"
        )



# --- Valid handler types for error_handlers entries ---
VALID_HANDLER_TYPES = {
    "AT_END", "NOT_AT_END", "INVALID_KEY", "NOT_INVALID_KEY",
    "ON_SIZE_ERROR", "NOT_ON_SIZE_ERROR",
}


def _version_gte(version_str: str, target: str) -> bool:
    """Return True if *version_str* >= *target* using simple tuple comparison."""
    def _parse(v: str):
        return tuple(int(x) for x in v.split("."))
    try:
        return _parse(version_str) >= _parse(target)
    except (ValueError, TypeError):
        return False


def validate_error_handling_fields(ir_dict: dict) -> None:
    """Validate error-handling fields on IR 2.2+ documents.

    Version-gated: only validates when ir_schema_version >= 2.2.
    IR 2.1 documents pass through with missing fields treated as None.

    Checks:
      - sql_context structure when present (must be dict with known keys)
      - cics_context structure when present (must be dict with known keys)
      - error_handlers entries have valid handler_type values

    Args:
        ir_dict: The IR dictionary to validate.

    Raises:
        ValueError: If error-handling fields are malformed.
    """
    version = ir_dict.get("ir_schema_version", "2.1")
    if not _version_gte(version, "2.2"):
        return  # IR 2.1 documents skip error-handling validation

    data_model = ir_dict.get("data_model", {})
    paragraphs = ir_dict.get("paragraphs", [])
    sections = ir_dict.get("sections", [])

    # Collect all statements from paragraphs and sections
    all_statements = []
    for para in paragraphs:
        if isinstance(para, dict):
            all_statements.extend(para.get("statements", []))
    for section in sections:
        if isinstance(section, dict):
            for para in section.get("paragraphs", []):
                if isinstance(para, dict):
                    all_statements.extend(para.get("statements", []))

    for i, stmt in enumerate(all_statements):
        if not isinstance(stmt, dict):
            continue

        # Validate sql_context
        sql_ctx = stmt.get("sql_context")
        if sql_ctx is not None:
            if not isinstance(sql_ctx, dict):
                raise ValueError(
                    f"Statement [{i}]: sql_context must be a dict, got {type(sql_ctx).__name__}"
                )
            _validate_sql_context(sql_ctx, i)

        # Validate cics_context
        cics_ctx = stmt.get("cics_context")
        if cics_ctx is not None:
            if not isinstance(cics_ctx, dict):
                raise ValueError(
                    f"Statement [{i}]: cics_context must be a dict, got {type(cics_ctx).__name__}"
                )
            _validate_cics_context(cics_ctx, i)

        # Validate error_handlers
        handlers = stmt.get("error_handlers")
        if handlers is not None:
            if not isinstance(handlers, list):
                raise ValueError(
                    f"Statement [{i}]: error_handlers must be a list, got {type(handlers).__name__}"
                )
            for j, handler in enumerate(handlers):
                if not isinstance(handler, dict):
                    raise ValueError(
                        f"Statement [{i}].error_handlers[{j}]: must be a dict"
                    )
                ht = handler.get("handler_type")
                if ht is not None and ht not in VALID_HANDLER_TYPES:
                    raise ValueError(
                        f"Statement [{i}].error_handlers[{j}]: "
                        f"handler_type '{ht}' is not in {VALID_HANDLER_TYPES}"
                    )


def _validate_sql_context(ctx: dict, stmt_index: int) -> None:
    """Validate structure of a sql_context dict."""
    allowed_keys = {
        "whenever_not_found", "whenever_sqlerror", "whenever_sqlwarning",
        "host_variables", "cursor_name",
    }
    for key in ctx:
        if key not in allowed_keys:
            raise ValueError(
                f"Statement [{stmt_index}].sql_context: unknown key '{key}'"
            )
    hv = ctx.get("host_variables")
    if hv is not None and not isinstance(hv, list):
        raise ValueError(
            f"Statement [{stmt_index}].sql_context.host_variables must be a list"
        )


def _validate_cics_context(ctx: dict, stmt_index: int) -> None:
    """Validate structure of a cics_context dict."""
    allowed_keys = {"resp_field", "resp2_field", "command", "resp_checks"}
    for key in ctx:
        if key not in allowed_keys:
            raise ValueError(
                f"Statement [{stmt_index}].cics_context: unknown key '{key}'"
            )
    rc = ctx.get("resp_checks")
    if rc is not None and not isinstance(rc, list):
        raise ValueError(
            f"Statement [{stmt_index}].cics_context.resp_checks must be a list"
        )
