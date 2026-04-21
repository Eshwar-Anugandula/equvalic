"""
Structural Completeness Checker — Core Data Models and Enums.

Gate D.5 semantic validation gate that classifies COBOL procedure-division
statements into three buckets (Exact Match, Ratio Bounded, Ignore), extracts
corresponding Java AST counts via tree-sitter, computes coverage ratios, and
triggers targeted structural-diff LLM repair prompts for any shortfall.

Requirements traced: REQ-6.3, REQ-6.4, REQ-14.1, REQ-14.2, REQ-14.3, REQ-14.4
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Dict, List, Optional, Tuple

from utils.path_utils import safe_open


# ---------------------------------------------------------------------------
# Enums (Design S4.1)
# ---------------------------------------------------------------------------

class StatementBucket(str, Enum):
    """Classification bucket for COBOL procedure-division statements.

    REQ-14.1: EXACT_MATCH, RATIO_BOUNDED, IGNORE.
    """
    EXACT_MATCH = "exact_match"
    RATIO_BOUNDED = "ratio_bounded"
    IGNORE = "ignore"


class DefectType(str, Enum):
    """Defect types produced by structural completeness checking.

    REQ-6.4: Each defect type maps to a distinct repair prompt template.
    """
    MISSING_BRANCH = "missing_branch"
    MISSING_SQL_CALL = "missing_sql_call"
    MISSING_PERFORM_LOOP = "missing_perform_loop"
    MISSING_PERFORM_CONTENT = "missing_perform_content"
    MISSING_ERROR_HANDLER = "missing_error_handler"
    MISSING_CICS_HANDLER = "missing_cics_handler"
    MISSING_CICS_DATA_CALL = "missing_cics_data_call"
    LOW_COMPUTE_RATIO = "low_compute_ratio"
    LOW_IF_RATIO = "low_if_ratio"
    PARSE_FAILURE = "parse_failure"



class Verdict(str, Enum):
    """Per-program structural validation verdict.

    REQ-14.2: PASS, FAIL, SKIP.
    """
    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"


# ---------------------------------------------------------------------------
# Result Dataclasses (Design S4.2)
# ---------------------------------------------------------------------------

@dataclass
class StructuralDefect:
    """A single structural coverage shortfall.

    REQ-14.3: defect_type, statement_type, cobol_count, java_count,
    expected_ratio, actual_ratio, source_paragraphs, method_name,
    missing_items.

    missing_items contains human-readable descriptions of missing constructs
    used by the repair prompt builder (REQ-6.3).
    """
    defect_type: DefectType
    statement_type: str
    cobol_count: int
    java_count: int
    expected_ratio: float
    actual_ratio: float
    source_paragraphs: List[str]
    method_name: str
    missing_items: List[str]


@dataclass
class StructuralCheckResult:
    """Aggregate result of structural completeness checking for one file.

    REQ-14.4: defects, passed, parse_failed (default False),
    cursor_collapsed (default False), perform_inlined (default empty).
    """
    defects: List[StructuralDefect]
    passed: bool
    parse_failed: bool = False
    cursor_collapsed: bool = False
    perform_inlined: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Statement Classifier (Design S3.1)
# ---------------------------------------------------------------------------

# Statement types that map to EXACT_MATCH bucket (REQ-1.2)
_EXACT_MATCH_TYPES = frozenset({
    "EVALUATE",
    "EXEC_SQL",          # non-cursor; cursor collapse handled separately
    "PERFORM_LOOP",      # synthetic key for PERFORM UNTIL/TIMES/VARYING
    "ON_SIZE_ERROR",
    "AT_END",
    "INVALID_KEY",
})

# Statement types that map to RATIO_BOUNDED bucket (REQ-1.4, REQ-1.5)
_RATIO_BOUNDED_TYPES = frozenset({
    "COMPUTE",
    "IF",
})

# Statement types that map to IGNORE bucket (REQ-1.6)
_IGNORE_TYPES = frozenset({
    "MOVE",
    "DISPLAY",
    "STOP",          # STOP RUN
    "GOBACK",
    "EXIT",
    "ACCEPT",
    "PERFORM_THRU",  # synthetic key for PERFORM THRU (sequential, not a loop)
})

# Default thresholds for RATIO_BOUNDED types (REQ-12.1, REQ-12.2)
DEFAULT_THRESHOLDS: Dict[str, float] = {
    "COMPUTE": 0.8,
    "IF": 0.9,
}


def _is_perform_loop(stmt: dict) -> bool:
    """Return True if a PERFORM statement is a loop form (UNTIL/TIMES/VARYING).

    Only PERFORM UNTIL, PERFORM TIMES, and PERFORM VARYING are loops.
    PERFORM THRU and plain PERFORM are not loops (REQ-1.2, REQ-1.6).
    """
    return bool(
        stmt.get("until_condition")
        or stmt.get("times_expression")
        or stmt.get("varying_clauses")
    )


def _is_perform_thru(stmt: dict) -> bool:
    """Return True if a PERFORM statement uses THRU (sequential paragraph range)."""
    return bool(stmt.get("thru_paragraph"))


def _is_exec_sql_cursor(stmt: dict) -> bool:
    """Return True if an EXEC SQL statement is a cursor operation.

    Cursor operations (DECLARE/OPEN/FETCH/CLOSE CURSOR) are handled by
    cursor-collapse detection (REQ-7), not by the standard 1:1 mapping.
    """
    sql_context = stmt.get("sql_context") or {}
    return bool(sql_context.get("cursor_name"))


def _is_exec_cics_return(stmt: dict) -> bool:
    """Return True if an EXEC CICS statement is a RETURN command.

    EXEC CICS RETURN is excluded from the two-check CICS mapping (REQ-1.3).
    """
    command = (stmt.get("command") or "").upper()
    return command == "RETURN"


def _extract_error_handler_types(stmt: dict) -> List[str]:
    """Extract error handler types from a statement's error_handlers field.

    Error handlers (ON SIZE ERROR, AT END, INVALID KEY) are attached to
    their parent statements in the IR. Returns a list of handler type
    strings found on this statement.
    """
    handlers = stmt.get("error_handlers") or []
    result = []
    for h in handlers:
        handler_type = h.get("handler_type", "") if isinstance(h, dict) else ""
        ht_upper = handler_type.upper()
        if ht_upper in ("ON_SIZE_ERROR", "AT_END", "INVALID_KEY"):
            result.append(ht_upper)
    return result


def classify_cobol_statements(ir_program: dict) -> Dict[str, StatementBucket]:
    """Classify COBOL procedure-division statements from IR into buckets.

    Reads the IR program dict's procedure-division statements and assigns
    each statement type to one of: EXACT_MATCH, RATIO_BOUNDED, or IGNORE.

    EXEC CICS (non-RETURN) produces two independent EXACT_MATCH entries:
      - ``EXEC_CICS_DATA_ACCESS``: repository/service call (1:1)
      - ``EXEC_CICS_ERROR_HANDLER``: switch(resp) error handler block (1:1)

    PERFORM is split into:
      - ``PERFORM_LOOP`` (UNTIL/TIMES/VARYING) -> EXACT_MATCH
      - ``PERFORM_THRU`` -> IGNORE

    Classification is driven by IR statement types, not raw COBOL text
    parsing (REQ-1.7).

    Args:
        ir_program: Serialized IR program dict. Expected to contain
            ``control_flow.paragraphs`` (or top-level ``paragraphs``)
            with statement objects.

    Returns:
        Dict mapping statement-type key strings to their StatementBucket.
        Only statement types actually present in the IR are included.
    """
    classification: Dict[str, StatementBucket] = {}

    # Navigate to paragraphs in the IR structure
    control_flow = ir_program.get("control_flow") or {}
    paragraphs = control_flow.get("paragraphs") or ir_program.get("paragraphs") or []

    for paragraph in paragraphs:
        statements = _get_paragraph_statements(paragraph)
        for stmt in statements:
            _classify_single_statement(stmt, classification)

    return classification


def _get_paragraph_statements(paragraph) -> list:
    """Extract statements from a paragraph (dict or object)."""
    if isinstance(paragraph, dict):
        return paragraph.get("statements") or []
    return getattr(paragraph, "statements", [])


def _get_stmt_type(stmt) -> str:
    """Extract the statement type string from a statement (dict or object)."""
    if isinstance(stmt, dict):
        return (stmt.get("stmt_type") or stmt.get("type") or "").upper()
    return getattr(stmt, "stmt_type", "").upper()


def _classify_single_statement(stmt, classification: Dict[str, StatementBucket]) -> None:
    """Classify a single IR statement and update the classification dict."""
    if isinstance(stmt, dict):
        stmt_data = stmt
    else:
        stmt_data = stmt.__dict__ if hasattr(stmt, "__dict__") else {}

    stmt_type = _get_stmt_type(stmt)

    # --- PERFORM: split into loop vs thru vs plain ---
    if stmt_type == "PERFORM":
        if _is_perform_loop(stmt_data):
            classification["PERFORM_LOOP"] = StatementBucket.EXACT_MATCH
        elif _is_perform_thru(stmt_data):
            classification["PERFORM_THRU"] = StatementBucket.IGNORE
        # Plain PERFORM (call to paragraph) — not classified here;
        # it's handled by PERFORM inlining detection (Task 5).
        return

    # --- EXEC SQL: non-cursor only ---
    if stmt_type == "EXEC_SQL":
        if not _is_exec_sql_cursor(stmt_data):
            classification["EXEC_SQL"] = StatementBucket.EXACT_MATCH
        return

    # --- EXEC CICS: non-RETURN produces two independent checks (REQ-1.3) ---
    if stmt_type == "EXEC_CICS":
        if not _is_exec_cics_return(stmt_data):
            classification["EXEC_CICS_DATA_ACCESS"] = StatementBucket.EXACT_MATCH
            classification["EXEC_CICS_ERROR_HANDLER"] = StatementBucket.EXACT_MATCH
        return

    # --- Error handlers attached to statements (REQ-1.2) ---
    for handler_type in _extract_error_handler_types(stmt_data):
        classification[handler_type] = StatementBucket.EXACT_MATCH

    # --- Standard type mappings ---
    if stmt_type == "EVALUATE":
        classification["EVALUATE"] = StatementBucket.EXACT_MATCH
    elif stmt_type == "COMPUTE":
        classification["COMPUTE"] = StatementBucket.RATIO_BOUNDED
    elif stmt_type == "IF":
        classification["IF"] = StatementBucket.RATIO_BOUNDED
    elif stmt_type in ("MOVE", "MOVE_CORRESPONDING"):
        classification["MOVE"] = StatementBucket.IGNORE
    elif stmt_type == "DISPLAY":
        classification["DISPLAY"] = StatementBucket.IGNORE
    elif stmt_type == "STOP":
        classification["STOP"] = StatementBucket.IGNORE
    elif stmt_type == "GOBACK":
        classification["GOBACK"] = StatementBucket.IGNORE
    elif stmt_type == "EXIT":
        classification["EXIT"] = StatementBucket.IGNORE
    elif stmt_type == "ACCEPT":
        classification["ACCEPT"] = StatementBucket.IGNORE


# ---------------------------------------------------------------------------
# Depth-Limited Java AST Extraction (Design S6)
# ---------------------------------------------------------------------------
# All counting functions work on tree-sitter Node objects (method body blocks)
# except _count_repo_calls which works on ParseResult.
# All counts are depth-limited to DIRECT CHILDREN of the method body block.
# Nested control flow must NOT inflate counts.
#
# Requirements traced: REQ-2.1, REQ-2.2, REQ-2.3, REQ-2.4, REQ-2.5, REQ-2.6, REQ-3.1

try:
    import tree_sitter_java as _tsjava
    from tree_sitter import Language as _Language, Parser as _Parser, Node as _Node
    _JAVA_LANGUAGE = _Language(_tsjava.language(), "java")
    _TS_AVAILABLE = True
except Exception:
    _TS_AVAILABLE = False
    _Node = None  # type: ignore[assignment, misc]


def _new_java_parser():
    """tree-sitter 0.21+: ``Parser(lang)`` breaks ``parse()``; use ``set_language``."""
    p = _Parser()
    p.set_language(_JAVA_LANGUAGE)
    return p


def _count_if_chain(if_node) -> int:
    """Recursively walk an if/else-if/else chain counting branches.

    A single ``if_statement`` node may represent a multi-branch chain
    (if / else-if / else).  The ``alternative`` field links to either:
      - another ``if_statement`` (else-if) — recurse
      - a ``block`` (final else) — adds 1

    Returns the total branch count for the chain.  An if/else-if/else
    with 3 branches returns 3, not 1 (REQ-2.2).
    """
    # The 'if' branch itself counts as 1
    count = 1
    alt = if_node.child_by_field_name("alternative")
    if alt is None:
        return count
    if alt.type == "if_statement":
        # else-if: recurse into the chained if
        count += _count_if_chain(alt)
    else:
        # final else block
        count += 1
    return count


def _count_switch_cases(switch_node) -> int:
    """Count case groups in a switch statement/expression.

    Counts ``switch_block_statement_group`` children (traditional switch)
    or ``switch_rule`` children (switch expressions with ->).
    A switch with 4 cases returns 4, not 1 (REQ-2.2).
    """
    body = switch_node.child_by_field_name("body")
    if body is None:
        return 0
    count = 0
    for child in body.children:
        if child.type in ("switch_block_statement_group", "switch_rule"):
            count += 1
    return count


def _count_branches(method_body_node) -> int:
    """Count branches from direct children of the method body block.

    Sums:
      (a) For each direct-child ``if_statement``, walk the if/else-if/else
          chain recursively via ``_count_if_chain()``.
      (b) For each direct-child ``switch_expression`` or ``switch_statement``,
          count ``switch_block_statement_group`` children via
          ``_count_switch_cases()``.

    Nested if/switch inside other blocks are NOT counted (depth-limited).
    REQ-2.2, Design S6.1.
    """
    count = 0
    for child in method_body_node.children:
        if child.type == "if_statement":
            count += _count_if_chain(child)
        elif child.type in ("switch_expression", "switch_statement"):
            count += _count_switch_cases(child)
    return count


def _count_loops(method_body_node) -> int:
    """Count loop statements that are direct children of the method body block.

    Counts: ``while_statement``, ``for_statement``, ``do_statement``,
    ``enhanced_for_statement``.  Nested loops are excluded (depth-limited).
    REQ-2.3, Design S6.3.
    """
    _LOOP_TYPES = frozenset({
        "while_statement",
        "for_statement",
        "do_statement",
        "enhanced_for_statement",
    })
    count = 0
    for child in method_body_node.children:
        if child.type in _LOOP_TYPES:
            count += 1
    return count


def _count_repo_calls(parse_result) -> int:
    """Count repository method invocations using two-step Python approach.

    Step 1: Collect repo field names from ``parse_result.repo_fields()``.
    Step 2: Filter ``parse_result.invocations`` by ``object_name`` membership
            in the repo field name set.

    No dynamic tree-sitter variable injection (REQ-2.4, Design S6.2).
    """
    repo_names = {f.field_name for f in parse_result.repo_fields()}
    if not repo_names:
        return 0
    repo_invocation_count = sum(
        1 for inv in parse_result.invocations
        if inv.object_name in repo_names
    )
    if repo_invocation_count > 0:
        return repo_invocation_count

    source = getattr(parse_result, "source", b"")
    if isinstance(source, bytes):
        source_text = source.decode("utf-8", errors="replace")
    else:
        source_text = str(source or "")

    fallback_count = 0
    for repo_name in repo_names:
        fallback_count += len(
            re.findall(rf"\b{re.escape(repo_name)}\s*\.\s*\w+\s*\(", source_text)
        )
    return fallback_count


def _count_branches_in_source(java_source: str) -> int:
    case_count = len(re.findall(r"\bcase\b", java_source))
    if_count = len(re.findall(r"\bif\s*\(", java_source))
    return case_count + if_count


def _count_loops_in_source(java_source: str) -> int:
    return len(
        re.findall(r"\b(?:while|for)\s*\(", java_source)
    ) + len(re.findall(r"\bdo\s*\{", java_source))


def _count_error_handlers_in_source(java_source: str) -> int:
    catch_count = len(re.findall(r"\bcatch\s*\(", java_source))
    throw_count = len(re.findall(r"\bthrow\b", java_source))
    optional_guard_count = len(re.findall(r"\bis(?:Empty|Present)\s*\(", java_source))
    return catch_count + throw_count + optional_guard_count


def _count_cics_handlers_in_source(java_source: str) -> int:
    return len(re.findall(r"\bswitch\s*\(\s*resp\s*\)", java_source))


def _signature_found_in_source(signature: str, java_source: str) -> bool:
    if signature.startswith("setter:"):
        setter_name = signature[len("setter:"):]
        return bool(re.search(rf"\b{re.escape(setter_name)}\s*\(", java_source))
    if signature == "repo_call":
        return bool(re.search(r"\b\w+Repository\s+\w+\s*;", java_source)) or bool(
            re.search(r"\b\w+\s*\.\s*\w+\s*\(", java_source)
        )
    if signature == "loop":
        return bool(re.search(r"\b(?:while|for)\s*\(", java_source)) or bool(
            re.search(r"\bdo\s*\{", java_source)
        )
    if signature == "exec_cics":
        return False
    return False


def _find_all_in_node(node, type_name: str) -> list:
    """Recursively find all descendant nodes of a given type."""
    results = []
    if node.type == type_name:
        results.append(node)
    for child in node.children:
        results.extend(_find_all_in_node(child, type_name))
    return results


def _is_swallowed_catch(catch_node) -> bool:
    """Return True if a catch clause is empty or log-only with no rethrow.

    Swallowed handlers (REQ-16.1, REQ-16.2):
      - Empty catch: no statements in the catch body.
      - Log-only catch: only logging calls (no throw/rethrow).

    These are NOT counted as error handlers.
    """
    body = catch_node.child_by_field_name("body")
    if body is None:
        return True

    # Collect non-trivial children (skip braces, comments)
    stmts = [
        c for c in body.children
        if c.type not in ("{", "}", "line_comment", "block_comment")
    ]

    # Empty catch
    if not stmts:
        return True

    # Check for any throw statement in the catch body
    throws = _find_all_in_node(body, "throw_statement")
    if throws:
        return False  # Has rethrow — meaningful handler

    # If all statements are expression_statements containing method invocations
    # that look like logging calls, it's log-only (swallowed).
    _LOG_METHODS = frozenset({
        "error", "warn", "warning", "info", "debug", "trace",
        "log", "severe", "fine", "finer", "finest",
        "printStackTrace",
    })
    for stmt in stmts:
        if stmt.type != "expression_statement":
            return False  # Non-expression statement — meaningful
        # Check if the expression is a method invocation
        invocations = _find_all_in_node(stmt, "method_invocation")
        if not invocations:
            return False  # Not a method call — meaningful
        # Check if ALL invocations are logging calls
        for inv in invocations:
            name_node = inv.child_by_field_name("name")
            if name_node is None:
                return False
            method_name = name_node.text.decode("utf-8", errors="replace")
            if method_name not in _LOG_METHODS:
                return False  # Non-logging call — meaningful

    return True  # All statements are log-only


def _count_error_handlers(method_body_node) -> int:
    """Count error handler patterns in the method body.

    Counts four patterns independently (REQ-2.5, Design S6.4):
      (a) ``catch_clause`` within ``try_statement`` blocks — empty catch or
          log-only catch with no rethrow NOT counted (swallowed handler
          exclusion, REQ-16.1, REQ-16.2).
      (b) ``throw_statement`` as direct child of method body.
      (c) Optional guard ``isEmpty()``/``isPresent()`` check in ``if_statement``.
      (d) CICS ``switch(resp)`` counted separately via ``_count_cics_handlers()``
          — NOT included here.
    """
    count = 0

    for child in method_body_node.children:
        # (a) catch clauses within try_statement direct children
        if child.type == "try_statement":
            for try_child in child.children:
                if try_child.type == "catch_clause":
                    if not _is_swallowed_catch(try_child):
                        count += 1

        # (b) throw_statement as direct child
        elif child.type == "throw_statement":
            count += 1

        # (c) Optional guard: if_statement containing isEmpty()/isPresent()
        elif child.type == "if_statement":
            cond = child.child_by_field_name("condition")
            if cond is not None:
                cond_text = cond.text.decode("utf-8", errors="replace")
                if "isEmpty()" in cond_text or "isPresent()" in cond_text:
                    count += 1

    return count


def _count_cics_handlers(method_body_node) -> int:
    """Count switch(resp) error handler blocks.

    Counts switch statements (``switch_expression`` or ``switch_statement``)
    whose condition is the identifier ``resp``.  This counts CICS error
    handler blocks — NOT CICS service invocations (those are counted by
    ``_count_repo_calls``).

    REQ-2.6, Design S6.5.
    """
    count = 0
    for child in method_body_node.children:
        if child.type in ("switch_expression", "switch_statement"):
            cond = child.child_by_field_name("condition")
            if cond is not None:
                # condition is a parenthesized_expression containing an identifier
                if cond.type == "parenthesized_expression":
                    for inner in cond.children:
                        if inner.type == "identifier" and inner.text.decode("utf-8", errors="replace") == "resp":
                            count += 1
                            break
                elif cond.type == "identifier" and cond.text.decode("utf-8", errors="replace") == "resp":
                    count += 1
    return count


def parse_java_method_body(java_source: str, method_name: str = None, ast_service=None):
    """Parse Java source and return the method body node for AST extraction.

    Uses ``JavaAstService`` (JavaParser primary, tree-sitter fallback) for
    parse-failure detection.  Tree-sitter is still used for the method body
    node because downstream AST walkers operate on tree-sitter nodes.

    Returns:
        Tuple of (method_body_node, parse_result, parse_failed).
        - method_body_node: tree-sitter Node for the method body block, or None.
        - parse_result: ParseResult from JavaAstService, or None.
        - parse_failed: True if neither parser produced a usable AST.
    """
    # Produce a ParseResult via the hybrid parser (JavaParser primary)
    from .java_ast_service import JavaAstService
    ast_svc = ast_service or JavaAstService()
    parse_result = ast_svc.parse(java_source)

    # Use JavaAstService's has_errors as the authoritative parse signal.
    # If JavaParser succeeded (has_errors=False), the source is valid Java
    # even if tree-sitter struggles with it.
    if parse_result.has_errors and not parse_result.methods:
        _logger.warning(
            "Gate D.5: JavaAstService reports parse errors with no methods "
            "extracted — marking as parse_failed"
        )
        return None, parse_result, True

    # Tree-sitter is still needed for the method body node (AST walkers
    # operate on tree-sitter nodes for statement counting).
    body_node = None
    if _TS_AVAILABLE:
        source_bytes = java_source.encode("utf-8") if isinstance(java_source, str) else java_source
        parser = _new_java_parser()
        tree = parser.parse(source_bytes)
        root = tree.root_node

        method_decls = _find_all_in_node(root, "method_declaration")
        for md in method_decls:
            name_node = md.child_by_field_name("name")
            if name_node is None:
                continue
            if method_name is None or name_node.text.decode("utf-8", errors="replace") == method_name:
                body_node = md.child_by_field_name("body")
                break

        if parse_result.has_errors and body_node is not None:
            _logger.warning(
                "Gate D.5: Java source has parse errors but a method body was "
                "found — structural check will run on a partial AST (results "
                "may be incomplete)"
            )

    parse_failed = parse_result.has_errors and body_node is None
    return body_node, parse_result, parse_failed


# ---------------------------------------------------------------------------
# DefectType mapping for statement types (Design S4.1, Task 4)
# ---------------------------------------------------------------------------

_STATEMENT_DEFECT_MAP: Dict[str, DefectType] = {
    "EVALUATE": DefectType.MISSING_BRANCH,
    "EXEC_SQL": DefectType.MISSING_SQL_CALL,
    "PERFORM_LOOP": DefectType.MISSING_PERFORM_LOOP,
    "ON_SIZE_ERROR": DefectType.MISSING_ERROR_HANDLER,
    "AT_END": DefectType.MISSING_ERROR_HANDLER,
    "INVALID_KEY": DefectType.MISSING_ERROR_HANDLER,
    "EXEC_CICS_DATA_ACCESS": DefectType.MISSING_CICS_DATA_CALL,
    "EXEC_CICS_ERROR_HANDLER": DefectType.MISSING_CICS_HANDLER,
    "COMPUTE": DefectType.LOW_COMPUTE_RATIO,
    "IF": DefectType.LOW_IF_RATIO,
}


# ---------------------------------------------------------------------------
# Coverage Computation (Design S3.3, Task 4)
# ---------------------------------------------------------------------------

def compute_coverage(
    cobol_counts: Dict[str, int],
    java_counts: Dict[str, int],
    thresholds: Dict[str, dict],
) -> List[StructuralDefect]:
    """Compare COBOL and Java counts per statement type, returning defects.

    For each statement type present in *cobol_counts*:
      - If ``cobol_count == 0``, skip (REQ-4.4 — zero guard, no division error).
      - If the type's bucket is ``IGNORE``, skip (REQ-4.3).
      - For ``EXACT_MATCH``: pass when ``java_count >= cobol_count`` (REQ-4.1).
        Over-generation is NOT a defect (REQ-4.6).
      - For ``RATIO_BOUNDED``: pass when ``java_count / cobol_count >= threshold``
        (REQ-4.2).

    Args:
        cobol_counts: ``{statement_type: count}`` from IR classification.
        java_counts: ``{statement_type: count}`` from Java AST extraction.
        thresholds: ``{statement_type: {"bucket": StatementBucket, "threshold": float}}``.

    Returns:
        List of :class:`StructuralDefect` for each failing type (REQ-4.5).
    """
    defects: List[StructuralDefect] = []

    for stmt_type, cobol_count in cobol_counts.items():
        # REQ-4.4: skip when cobol_count == 0 — no division by zero
        if cobol_count == 0:
            continue

        threshold_info = thresholds.get(stmt_type)
        if threshold_info is None:
            continue

        bucket = threshold_info["bucket"]

        # REQ-4.3: IGNORE types not included in coverage computation
        if bucket is StatementBucket.IGNORE or bucket == StatementBucket.IGNORE:
            continue

        java_count = java_counts.get(stmt_type, 0)
        expected_ratio = threshold_info["threshold"]
        actual_ratio = java_count / cobol_count

        if bucket is StatementBucket.EXACT_MATCH or bucket == StatementBucket.EXACT_MATCH:
            # REQ-4.1, REQ-4.6: pass when java_count >= cobol_count
            if java_count >= cobol_count:
                continue
        else:
            # RATIO_BOUNDED — REQ-4.2
            if actual_ratio >= expected_ratio:
                continue

        # Build defect for failing type (REQ-4.5)
        defect_type = _STATEMENT_DEFECT_MAP.get(stmt_type, DefectType.MISSING_BRANCH)
        missing_count = cobol_count - java_count

        # Human-readable missing_items description
        if bucket is StatementBucket.EXACT_MATCH or bucket == StatementBucket.EXACT_MATCH:
            missing_items = [
                f"Missing {missing_count} {stmt_type.replace('_', ' ')} "
                f"{'branch' if missing_count == 1 else 'branches'}"
            ]
        else:
            missing_items = [
                f"{stmt_type} ratio {actual_ratio:.1f} below threshold {expected_ratio}"
            ]

        defects.append(StructuralDefect(
            defect_type=defect_type,
            statement_type=stmt_type,
            cobol_count=cobol_count,
            java_count=java_count,
            expected_ratio=expected_ratio,
            actual_ratio=round(actual_ratio, 4),
            source_paragraphs=[],
            method_name="",
            missing_items=missing_items,
        ))

    return defects


# ---------------------------------------------------------------------------
# Verdict Generation (Design S4.2, Task 4)
# ---------------------------------------------------------------------------

def generate_verdict(
    defects: List[StructuralDefect],
    parse_failed: bool,
) -> Verdict:
    """Generate a per-program structural validation verdict.

    REQ-8.1:
      - If *parse_failed* is True -> ``SKIP``.
      - If *defects* is empty -> ``PASS``.
      - Otherwise -> ``FAIL``.
    """
    if parse_failed:
        return Verdict.SKIP
    if not defects:
        return Verdict.PASS
    return Verdict.FAIL


# ---------------------------------------------------------------------------
# PERFORM Inlining Detection (Design S4.3, S4.4, Task 5)
# ---------------------------------------------------------------------------
# Requirements traced: REQ-5.1, REQ-5.2, REQ-5.3, REQ-5.4, REQ-5.5, REQ-5.6,
#                      REQ-6.1, REQ-6.2

# Maximum number of IR statements for a paragraph to be considered for inlining
_INLINING_STATEMENT_LIMIT = 3


def _cobol_field_to_setter(field_name: str) -> str:
    """Convert a COBOL field name to a Java setter method name.

    Rule (Design S4.3 Step 3):
      1. Split by hyphens.
      2. Lowercase each part.
      3. CamelCase join (first part lowercase, subsequent parts title-cased).
      4. Prepend ``set``.

    Examples:
      - ``WS-FIELD-A``     -> ``setFieldA``
      - ``WS-ACCOUNT-NUMBER`` -> ``setAccountNumber``
      - ``WS-FIELD-B``     -> ``setFieldB``
      - ``FIELD-NAME``     -> ``setFieldName``
    """
    parts = field_name.split("-")
    # Lowercase all parts
    parts = [p.lower() for p in parts]
    if not parts:
        return "set"
    # CamelCase: first part lowercase, rest title-cased
    camel = parts[0] + "".join(p.capitalize() for p in parts[1:])
    return f"set{camel[0].upper()}{camel[1:]}" if camel else "set"


def _extract_signature(stmt: dict) -> Optional[str]:
    """Extract a content signature key for an IR statement.

    Returns a string identifying what to look for in the Java AST,
    or ``None`` if the statement type is not relevant for inlining checks.

    Signature types:
      - ``MOVE``: ``"setter:<setterName>"`` — specific setter derived from target field.
      - ``EXEC_SQL``: ``"repo_call"`` — any repository method invocation.
      - ``PERFORM_LOOP``: ``"loop"`` — while/for loop.
      - ``EXEC_CICS``: ``"exec_cics"`` — never accepted as inlined.
    """
    stmt_type = (stmt.get("stmt_type") or stmt.get("type") or "").upper()

    if stmt_type in ("MOVE", "MOVE_CORRESPONDING"):
        target = stmt.get("target") or stmt.get("target_field") or ""
        if target:
            setter = _cobol_field_to_setter(target)
            return f"setter:{setter}"
        return None

    if stmt_type == "EXEC_SQL":
        return "repo_call"

    if stmt_type == "PERFORM":
        if _is_perform_loop(stmt):
            return "loop"
        return None

    if stmt_type == "EXEC_CICS":
        return "exec_cics"

    return None


def _signature_found_in_java(signature: str, java_method_body) -> bool:
    """Check whether a content signature is present in the Java method body AST.

    Args:
        signature: A signature string from ``_extract_signature()``.
        java_method_body: A tree-sitter Node (method body block).

    Returns:
        True if the signature's corresponding Java construct is found.
    """
    if signature.startswith("setter:"):
        setter_name = signature[len("setter:"):]
        # Search for method invocations matching the setter name
        invocations = _find_all_in_node(java_method_body, "method_invocation")
        for inv in invocations:
            name_node = inv.child_by_field_name("name")
            if name_node is not None:
                method_name = name_node.text.decode("utf-8", errors="replace")
                if method_name == setter_name:
                    return True
        return False

    if signature == "repo_call":
        # Look for any method invocation on an object (repo-style call)
        invocations = _find_all_in_node(java_method_body, "method_invocation")
        for inv in invocations:
            obj_node = inv.child_by_field_name("object")
            if obj_node is not None:
                return True
        return False

    if signature == "loop":
        loop_types = frozenset({
            "while_statement", "for_statement",
            "do_statement", "enhanced_for_statement",
        })
        for node in _find_all_in_node(java_method_body, "while_statement"):
            return True
        for node in _find_all_in_node(java_method_body, "for_statement"):
            return True
        for node in _find_all_in_node(java_method_body, "do_statement"):
            return True
        for node in _find_all_in_node(java_method_body, "enhanced_for_statement"):
            return True
        return False

    # exec_cics — never accepted as inlined
    if signature == "exec_cics":
        return False

    return False


def _check_perform_inlining(
    ir_paragraph: dict,
    java_method_body,
    calling_method_name: str,
    java_source: Optional[str] = None,
) -> tuple:
    """Check whether a PERFORM target paragraph was inlined into the calling method.

    Implements Design S4.3 steps 0-5 and S4.4 EXEC CICS restriction.

    Args:
        ir_paragraph: Dict with ``"name"`` (str) and ``"statements"`` (list of
            statement dicts, each with ``"stmt_type"`` and type-specific fields).
        java_method_body: A tree-sitter Node (method body block) of the calling
            Java method. Used via ``_find_all_in_node`` to search for invocations.
        calling_method_name: The Java method name where inlining would occur.

    Returns:
        Tuple of ``(is_inlined: bool, defect_type: Optional[str])``:
          - ``(True, None)`` — paragraph was inlined successfully (REQ-5.4).
          - ``(False, "MISSING_PERFORM_LOOP")`` — loop node completely absent (REQ-6.1).
          - ``(False, "MISSING_PERFORM_CONTENT")`` — content signatures not found (REQ-6.2).

    Requirements traced: REQ-5.1, REQ-5.2, REQ-5.3, REQ-5.4, REQ-5.5, REQ-5.6,
                         REQ-6.1, REQ-6.2.
    """
    statements = ir_paragraph.get("statements") or []

    # --- S4.4: EXEC CICS inline restriction (REQ-5.6) ---
    # Paragraphs containing EXEC CICS commands are NEVER accepted as inlined.
    for stmt in statements:
        stmt_type = (stmt.get("stmt_type") or stmt.get("type") or "").upper()
        if stmt_type == "EXEC_CICS":
            return (False, DefectType.MISSING_PERFORM_LOOP.value)

    # --- Step 0: Size gate (REQ-5.1) ---
    if len(statements) > _INLINING_STATEMENT_LIMIT:
        return (False, DefectType.MISSING_PERFORM_LOOP.value)

    # --- Steps 1-2: Extract IR statement signatures (REQ-5.2) ---
    signatures = []
    for stmt in statements:
        sig = _extract_signature(stmt)
        if sig is not None:
            signatures.append(sig)

    # If no signatures to check, treat as inlined (nothing to verify)
    if not signatures:
        return (True, None)

    # --- Steps 3-4-5: Check signatures in Java AST ---
    found_count = 0
    for sig in signatures:
        if java_method_body is not None and _signature_found_in_java(sig, java_method_body):
            found_count += 1
            continue
        if java_source and _signature_found_in_source(sig, java_source):
            found_count += 1

    # Step 4: All signatures found -> inlined (REQ-5.4)
    if found_count == len(signatures):
        return (True, None)

    # Step 5: Partial -> MISSING_PERFORM_CONTENT (REQ-5.5, REQ-6.2)
    if found_count > 0:
        return (False, DefectType.MISSING_PERFORM_CONTENT.value)

    # No signatures found -> MISSING_PERFORM_LOOP (REQ-6.1)
    return (False, DefectType.MISSING_PERFORM_LOOP.value)


# ---------------------------------------------------------------------------
# SQL Cursor Collapse Detection (Design S3.3, S13 Decision 3)
# ---------------------------------------------------------------------------

# Cursor operations that collapse to a single Java repository call
_CURSOR_OPERATIONS = frozenset({"OPEN", "FETCH", "CLOSE", "DECLARE"})



def _detect_cursor_collapse(ir_statements: list) -> bool:
    """Detect whether *ir_statements* contain a complete SQL cursor sequence.

    A cursor collapse requires the full four-step sequence for the **same**
    cursor name: DECLARE -> OPEN -> FETCH -> CLOSE.  If any of the four
    operations is missing for a given cursor, that cursor is **not**
    considered for collapse.

    Returns ``True`` only when at least one cursor has all four operations
    present (REQ-7.1).

    Detection is applied globally — it is a universal Java framework idiom,
    not program-specific (REQ-7.4).

    Args:
        ir_statements: List of IR statement dicts.

    Returns:
        ``True`` if at least one cursor has the complete
        DECLARE/OPEN/FETCH/CLOSE sequence.

    Requirements traced: REQ-7.1, REQ-7.4.
    """
    _REQUIRED_OPS = frozenset({"DECLARE", "OPEN", "FETCH", "CLOSE"})

    # Group cursor operations by cursor name
    cursor_ops: Dict[str, set] = {}
    for stmt in ir_statements:
        stmt_type = (stmt.get("stmt_type") or stmt.get("type") or "").upper()
        if stmt_type != "EXEC_SQL":
            continue
        sql_context = stmt.get("sql_context") or {}
        cursor_name = sql_context.get("cursor_name")
        if not cursor_name:
            continue
        operation = (sql_context.get("operation") or "").upper()
        if operation in _CURSOR_OPERATIONS:
            if cursor_name not in cursor_ops:
                cursor_ops[cursor_name] = set()
            cursor_ops[cursor_name].add(operation)

    # A cursor qualifies only if ALL four operations are present
    for ops in cursor_ops.values():
        if ops >= _REQUIRED_OPS:
            return True
    return False


def _is_fetch_body_simple(ir_statements: list) -> bool:
    """Check whether the FETCH loop body contains only simple MOVE assignments.

    Cursor operations should collapse to 1 Data Access Intent ONLY when the
    FETCH loop body contains no statements beyond MOVE assignments (besides
    the cursor operations themselves).  If the FETCH body contains EVALUATE,
    nested PERFORM, IF with branching, or EXEC CICS, collapse must NOT apply.

    This function examines the statements in the same paragraph as the FETCH
    and filters out cursor operations.  If the remaining statements are all
    MOVE, the body is considered simple.

    Args:
        ir_statements: List of IR statement dicts from the paragraph
            containing the FETCH operation.

    Returns:
        ``True`` if the body is simple (only MOVE assignments besides cursor
        ops), ``False`` if complex statements are present.

    Requirements traced: REQ-7.5.
    """
    _COMPLEX_TYPES = frozenset({
        "EVALUATE", "PERFORM", "IF", "EXEC_CICS",
    })

    for stmt in ir_statements:
        stmt_type = (stmt.get("stmt_type") or stmt.get("type") or "").upper()

        # Skip cursor operations themselves — they don't count as body logic
        if stmt_type == "EXEC_SQL":
            sql_context = stmt.get("sql_context") or {}
            if sql_context.get("cursor_name"):
                operation = (sql_context.get("operation") or "").upper()
                if operation in _CURSOR_OPERATIONS:
                    continue
            # Non-cursor EXEC SQL in the fetch body is complex
            return False

        # MOVE is allowed
        if stmt_type == "MOVE":
            continue

        # Any complex statement type disqualifies
        if stmt_type in _COMPLEX_TYPES:
            return False

    # All remaining statements are MOVE (or empty) — simple body
    return True


def adjust_sql_count_for_cursor_collapse(
    ir_statements: list,
    cobol_sql_count: int,
    ir_data: dict | None = None,
) -> int:
    """Adjust the expected SQL call count when cursor collapse is detected.

    For each distinct cursor, the group of COBOL cursor operations
    (DECLARE / OPEN / FETCH / CLOSE) maps to a single Java repository call.
    This function validates each cursor:

    1. Must have all four operations (DECLARE, OPEN, FETCH, CLOSE).
    2. Must have a simple FETCH body (only MOVE assignments besides cursor
       ops) — checked at the paragraph level when *ir_data* is provided.

    Only cursors passing **both** validations are collapsed.  Cursors failing
    either check have their ops counted as individual SQL statements (no
    adjustment).

    Args:
        ir_statements: List of IR statement dicts (flat).
        cobol_sql_count: The raw count of EXEC SQL statements from the IR.
        ir_data: Optional full IR dict with paragraph structure for
            paragraph-level FETCH body checking.

    Returns:
        Adjusted expected count (REQ-7.2).

    Requirements traced: REQ-7.1, REQ-7.2, REQ-7.3, REQ-7.5.
    """
    _REQUIRED_OPS = frozenset({"DECLARE", "OPEN", "FETCH", "CLOSE"})

    # Collect cursor ops grouped by cursor name (track both count and op set)
    cursor_op_counts: Dict[str, int] = {}
    cursor_op_sets: Dict[str, set] = {}
    for stmt in ir_statements:
        stmt_type = (stmt.get("stmt_type") or stmt.get("type") or "").upper()
        if stmt_type != "EXEC_SQL":
            continue
        sql_context = stmt.get("sql_context") or {}
        cursor_name = sql_context.get("cursor_name")
        if not cursor_name:
            continue
        operation = (sql_context.get("operation") or "").upper()
        if operation in _CURSOR_OPERATIONS:
            cursor_op_counts[cursor_name] = cursor_op_counts.get(cursor_name, 0) + 1
            if cursor_name not in cursor_op_sets:
                cursor_op_sets[cursor_name] = set()
            cursor_op_sets[cursor_name].add(operation)

    if not cursor_op_counts:
        return cobol_sql_count

    # Build paragraph-level statement lists for FETCH body checking
    para_stmts_by_cursor = _find_fetch_paragraph_stmts(ir_data) if ir_data else {}

    # Validate each cursor: must have complete sequence AND simple fetch body
    total_collapsed_ops = 0
    collapsed_cursors = 0
    for cursor_name, ops in cursor_op_sets.items():
        # Validation 1: all four operations must be present
        if not (ops >= _REQUIRED_OPS):
            continue
        # Validation 2: FETCH body must be simple
        # Use paragraph-level statements if available, else fall back to flat list
        body_stmts = para_stmts_by_cursor.get(cursor_name, ir_statements)
        if not _is_fetch_body_simple(body_stmts):
            continue
        total_collapsed_ops += cursor_op_counts[cursor_name]
        collapsed_cursors += 1

    if collapsed_cursors == 0:
        return cobol_sql_count

    # For each collapsed cursor: replace N ops with 1 (the single Java repo call)
    adjusted = cobol_sql_count - total_collapsed_ops + collapsed_cursors
    return max(adjusted, 0)


def _find_fetch_paragraph_stmts(ir_data: dict) -> Dict[str, list]:
    """Find the paragraph statements containing FETCH for each cursor.

    Returns a dict mapping cursor_name -> list of statements from the
    paragraph that contains the FETCH operation for that cursor.
    """
    result: Dict[str, list] = {}
    control_flow = ir_data.get("control_flow") or {}
    paragraphs = (
        control_flow.get("paragraphs")
        or ir_data.get("paragraphs")
        or []
    )
    for paragraph in paragraphs:
        stmts = _get_paragraph_statements(paragraph)
        for stmt in stmts:
            stmt_type = (stmt.get("stmt_type") or stmt.get("type") or "").upper()
            if stmt_type != "EXEC_SQL":
                continue
            sql_context = stmt.get("sql_context") or {}
            cursor_name = sql_context.get("cursor_name")
            if not cursor_name:
                continue
            operation = (sql_context.get("operation") or "").upper()
            if operation == "FETCH":
                result[cursor_name] = stmts
                break
    return result


# ---------------------------------------------------------------------------
# Repair Prompt Builder (Design S7, Task 8)
# ---------------------------------------------------------------------------
# Requirements traced: REQ-10.1, REQ-10.2, REQ-10.3, REQ-10.4, REQ-10.5, REQ-10.6

_REPAIR_HEADER = (
    "Structural validation detected missing business logic.\n"
    "Do NOT remove existing code.\n\n"
)


def _build_repair_prompt(
    check_result: StructuralCheckResult,
    program_name: str,
    java_source: str,
) -> str:
    """Build targeted repair prompts per defect type.

    Iterates over check_result.defects and builds a section for each defect
    based on its defect_type using the templates from Design S7.

    All prompts include "Do NOT remove existing code" (REQ-10.6).

    Args:
        check_result: The StructuralCheckResult containing defects.
        program_name: The COBOL program name.
        java_source: The current Java source code string.

    Returns:
        Full prompt string with header and per-defect sections.
    """
    if not check_result.defects:
        return ""

    sections: List[str] = []

    for defect in check_result.defects:
        section = _build_defect_section(defect, program_name, java_source)
        if section:
            sections.append(section)

    if not sections:
        return ""

    return _REPAIR_HEADER + "\n---\n".join(sections)


def _build_defect_section(
    defect: StructuralDefect,
    program_name: str,
    java_source: str,
) -> str:
    """Build a single prompt section for one defect."""
    dt = defect.defect_type

    if dt is DefectType.MISSING_BRANCH:
        return _build_branch_shortfall_section(defect)
    elif dt is DefectType.MISSING_CICS_HANDLER:
        return _build_cics_handler_section(defect, java_source)
    elif dt is DefectType.MISSING_CICS_DATA_CALL:
        return _build_cics_data_call_section(defect)
    elif dt is DefectType.MISSING_SQL_CALL:
        return _build_sql_call_section(defect)
    elif dt is DefectType.MISSING_PERFORM_LOOP:
        return _build_perform_loop_section(defect)
    elif dt is DefectType.MISSING_PERFORM_CONTENT:
        return _build_perform_content_section(defect)
    elif dt is DefectType.MISSING_ERROR_HANDLER:
        return _build_error_handler_section(defect)
    elif dt in (DefectType.LOW_COMPUTE_RATIO, DefectType.LOW_IF_RATIO):
        return _build_ratio_section(defect)
    else:
        return ""


def _build_branch_shortfall_section(defect: StructuralDefect) -> str:
    """Branch shortfall prompt (Design S7.1, REQ-10.1)."""
    missing_count = defect.cobol_count - defect.java_count
    missing_branch_details = "\n".join(
        f"  - {item}" for item in defect.missing_items
    ) if defect.missing_items else "  (no details available)"

    paragraphs = ", ".join(defect.source_paragraphs) if defect.source_paragraphs else defect.method_name or "unknown"

    return (
        f"MISSING BRANCHES in method '{defect.method_name}':\n"
        f"COBOL EVALUATE source paragraphs: {paragraphs}\n"
        f"Expected {defect.cobol_count} branches, found {defect.java_count}. "
        f"Missing {missing_count} branch(es).\n"
        f"Missing branch details:\n{missing_branch_details}\n"
        f"Do NOT remove existing branches.\n"
    )


def _build_cics_handler_section(
    defect: StructuralDefect, java_source: str
) -> str:
    """CICS error handler prompt (Design S7.2, REQ-10.2)."""
    resp_declared = "resp" in java_source if java_source else False

    if resp_declared:
        resp_instruction = (
            "resp is already declared — add the switch block using the "
            "existing resp variable."
        )
    else:
        resp_instruction = (
            "resp is NOT declared — declare it from the CICS service call "
            "return value, then add the switch block."
        )

    missing_details = "\n".join(
        f"  - {item}" for item in defect.missing_items
    ) if defect.missing_items else ""

    return (
        f"MISSING CICS HANDLER in method '{defect.method_name}':\n"
        f"{resp_instruction}\n"
        f"Expected {defect.cobol_count} CICS handler(s), found {defect.java_count}.\n"
        f"{missing_details}\n"
        f"Do NOT remove existing code.\n"
    )


def _build_cics_data_call_section(defect: StructuralDefect) -> str:
    """CICS data-access repository/service call prompt (REQ-10.7).

    This is distinct from the CICS *handler* prompt — it addresses a missing
    repository or service method call that corresponds to the EXEC CICS
    data-access operation (READ, WRITE, REWRITE, DELETE, etc.).
    """
    missing_details = "\n".join(
        f"  - {item}" for item in defect.missing_items
    ) if defect.missing_items else ""

    return (
        f"MISSING CICS DATA-ACCESS CALL in method '{defect.method_name}':\n"
        f"Expected {defect.cobol_count} CICS repository/service call(s), "
        f"found {defect.java_count}.\n"
        f"{missing_details}\n"
        f"Add the missing repository or service method invocation for the "
        f"CICS command.\n"
        f"Do NOT remove existing code.\n"
    )


def _build_sql_call_section(defect: StructuralDefect) -> str:
    """SQL call shortfall prompt (Design S7.3, REQ-10.3)."""
    missing_sql_details = "\n".join(
        f"  - {item}" for item in defect.missing_items
    ) if defect.missing_items else "  (no details available)"

    paragraphs = ", ".join(defect.source_paragraphs) if defect.source_paragraphs else ""

    return (
        f"MISSING SQL CALLS in method '{defect.method_name}':\n"
        f"Repository field: {paragraphs}\n"
        f"Expected {defect.cobol_count} SQL call(s), found {defect.java_count}.\n"
        f"Missing SQL operations:\n{missing_sql_details}\n"
        f"Do NOT remove existing code.\n"
    )


def _build_perform_loop_section(defect: StructuralDefect) -> str:
    """PERFORM loop shortfall prompt (Design S7.4, REQ-10.4)."""
    paragraph_name = (
        defect.source_paragraphs[0] if defect.source_paragraphs else "unknown"
    )
    condition = (
        defect.missing_items[0] if defect.missing_items else "UNTIL condition"
    )
    stmt_count = defect.cobol_count

    return (
        f"MISSING PERFORM LOOP in method '{defect.method_name}':\n"
        f"Paragraph name: {paragraph_name}\n"
        f"Loop condition: {condition}\n"
        f"Statement count: {stmt_count}\n"
        f"Note: target paragraph is too large to inline.\n"
        f"Do NOT remove existing code.\n"
    )


def _build_perform_content_section(defect: StructuralDefect) -> str:
    """PERFORM content shortfall prompt (Design S7.5, REQ-10.5)."""
    missing_signatures = "\n".join(
        f"  - {item}" for item in defect.missing_items
    ) if defect.missing_items else "  (no signatures available)"

    return (
        f"MISSING PERFORM CONTENT in method '{defect.method_name}':\n"
        f"The following content signatures are missing (paragraph has <= 3 statements, "
        f"inlining expected):\n{missing_signatures}\n"
        f"Do NOT remove existing code.\n"
    )


def _build_error_handler_section(defect: StructuralDefect) -> str:
    """Error handler shortfall prompt."""
    missing_details = "\n".join(
        f"  - {item}" for item in defect.missing_items
    ) if defect.missing_items else ""

    return (
        f"MISSING ERROR HANDLER in method '{defect.method_name}':\n"
        f"Handler type: {defect.statement_type}\n"
        f"Expected {defect.cobol_count} handler(s), found {defect.java_count}.\n"
        f"{missing_details}\n"
        f"Do NOT remove existing code.\n"
    )


def _build_ratio_section(defect: StructuralDefect) -> str:
    """Ratio shortfall prompt for LOW_COMPUTE_RATIO / LOW_IF_RATIO."""
    ratio_type = "COMPUTE" if defect.defect_type is DefectType.LOW_COMPUTE_RATIO else "IF"

    return (
        f"LOW {ratio_type} RATIO in method '{defect.method_name}':\n"
        f"Expected ratio >= {defect.expected_ratio:.2f}, "
        f"actual ratio = {defect.actual_ratio:.2f}.\n"
        f"COBOL count: {defect.cobol_count}, Java count: {defect.java_count}.\n"
        f"Do NOT remove existing code.\n"
    )


# ---------------------------------------------------------------------------
# Main Checker Orchestration (Design S5.1, Task 7)
# ---------------------------------------------------------------------------
# Requirements traced: REQ-3.2, REQ-3.3, REQ-8.1, REQ-13.1, REQ-13.3,
#                      REQ-15.1, REQ-15.2

import logging

_logger = logging.getLogger(__name__)

# Java AST count function mapping: statement type -> counting function key
# Used by run_semantic_validation to map statement types to their Java AST
# counting functions.
_JAVA_COUNT_FUNCTIONS = {
    "EVALUATE": "branches",
    "IF": "branches",
    "EXEC_SQL": "repo_calls",
    "PERFORM_LOOP": "loops",
    "ON_SIZE_ERROR": "error_handlers",
    "AT_END": "error_handlers",
    "INVALID_KEY": "error_handlers",
    "EXEC_CICS_DATA_ACCESS": "repo_calls",
    "EXEC_CICS_ERROR_HANDLER": "cics_handlers",
}


class StructuralCompletenessChecker:
    """Orchestrates structural completeness checking for one program/service file.

    One instance per program per service file. Stateless across programs —
    instantiate fresh per file (REQ-15.1, REQ-15.2).

    Args:
        ir_data: The IR program data dict.
        java_ast_service: JavaAstService instance for tree-sitter parsing.
        config: Optional gate_d5 config section dict.
    """

    def __init__(self, ir_data: dict, java_ast_service, config: Optional[dict] = None):
        self.ir_data = ir_data
        self.ast_service = java_ast_service
        self.config = config or {}
        self.compute_ratio_threshold = self.config.get("compute_ratio", 0.8)
        self.if_ratio_threshold = self.config.get("if_ratio", 0.9)
        self.max_correction_rounds = self.config.get("max_correction_rounds", 3)
        # TODO: Design S13 Open Question 2 — if resolved to "yes", enforce
        # separate LLM budget for Gate D.5.  Currently uses shared budget but
        # tracks tokens separately for observability (REQ-9.6).
        self.gate_d5_tokens_used: int = 0

    def run_semantic_validation(
        self, program_name: str, java_file_path: str
    ) -> StructuralCheckResult:
        """Orchestrate structural completeness checking.

        Flow: read Java -> parse -> classify -> count -> cursor collapse ->
        PERFORM inlining -> compute coverage -> verdict -> result.

        REQ-3.2: parse_failed -> SKIP, never false PASS.
        REQ-13.1: Parse failure -> parse_failed=True and SKIP verdict.
        REQ-13.3: Missing IR data -> SKIP verdict with logged warning.

        Args:
            program_name: The COBOL program name.
            java_file_path: Path to the generated Java service file on disk.

        Returns:
            StructuralCheckResult with all fields populated.
        """
        # --- REQ-13.3: Missing IR data -> SKIP ---
        if not self.ir_data:
            _logger.warning(
                "Gate D.5: Missing IR data for program %s — SKIP", program_name
            )
            return StructuralCheckResult(defects=[], passed=False, parse_failed=True)

        # (a) Read Java source from java_file_path
        try:
            with open(java_file_path, "r", encoding="utf-8") as f:
                java_source = f.read()
        except (OSError, IOError) as exc:
            _logger.warning(
                "Gate D.5: Cannot read Java file %s for program %s: %s — SKIP",
                java_file_path, program_name, exc,
            )
            return StructuralCheckResult(defects=[], passed=False, parse_failed=True)

        return self._run_validation_on_source(program_name, java_source)

    def _run_validation_on_source(
        self, program_name: str, java_source: str
    ) -> StructuralCheckResult:
        """Core validation logic operating on Java source string.

        Separated from run_semantic_validation to allow testing without
        file I/O.
        """
        # (b) Parse Java source
        method_body, parse_result, parse_failed = parse_java_method_body(
            java_source, ast_service=self.ast_service
        )

        # REQ-3.2, REQ-13.1: parse failure -> immediate return
        if parse_failed:
            _logger.warning(
                "Gate D.5: Java parse failure for program %s — SKIP", program_name
            )
            return StructuralCheckResult(
                defects=[], passed=False, parse_failed=True
            )

        # (c) Classify COBOL statements
        classification = classify_cobol_statements(self.ir_data)

        # (d) Count COBOL statements per type from IR
        cobol_counts = self._count_cobol_statements()

        # (e) Extract Java AST counts
        java_counts = self._extract_java_counts(method_body, parse_result)
        if method_body is None:
            java_counts["EVALUATE"] = _count_branches_in_source(java_source)
            java_counts["IF"] = _count_branches_in_source(java_source)
            java_counts["PERFORM_LOOP"] = _count_loops_in_source(java_source)
            java_counts["ON_SIZE_ERROR"] = _count_error_handlers_in_source(java_source)
            java_counts["AT_END"] = _count_error_handlers_in_source(java_source)
            java_counts["INVALID_KEY"] = _count_error_handlers_in_source(java_source)
            java_counts["EXEC_CICS_ERROR_HANDLER"] = _count_cics_handlers_in_source(java_source)

        # (f) Detect cursor collapse and adjust SQL count
        all_ir_statements = self._collect_all_ir_statements()
        cursor_collapsed = _detect_cursor_collapse(all_ir_statements)
        if cursor_collapsed and "EXEC_SQL" in cobol_counts:
            cobol_counts["EXEC_SQL"] = adjust_sql_count_for_cursor_collapse(
                all_ir_statements, cobol_counts["EXEC_SQL"],
                ir_data=self.ir_data,
            )

        # (g) Check PERFORM inlining
        perform_inlined: List[str] = []
        perform_defects: List[StructuralDefect] = []
        if method_body is not None:
            perform_inlined, perform_defects = self._check_perform_inlining_all(
                method_body, java_source=java_source
            )
        else:
            perform_inlined, perform_defects = self._check_perform_inlining_all(
                None, java_source=java_source
            )

        # (h) Build thresholds dict
        thresholds = self._build_thresholds(classification)

        # (i) Compute coverage
        defects = compute_coverage(cobol_counts, java_counts, thresholds)

        # (i.1) Extend defects with PERFORM inlining defects
        defects.extend(perform_defects)

        # (j) Generate verdict (using combined defects)
        verdict = generate_verdict(defects, parse_failed=False)
        passed = verdict is Verdict.PASS

        # (k) Return StructuralCheckResult
        return StructuralCheckResult(
            defects=defects,
            passed=passed,
            parse_failed=False,
            cursor_collapsed=cursor_collapsed,
            perform_inlined=perform_inlined,
        )

    def _count_cobol_statements(self) -> Dict[str, int]:
        """Count COBOL statements per type from IR paragraphs."""
        counts: Dict[str, int] = {}
        control_flow = self.ir_data.get("control_flow") or {}
        paragraphs = (
            control_flow.get("paragraphs")
            or self.ir_data.get("paragraphs")
            or []
        )

        for paragraph in paragraphs:
            statements = _get_paragraph_statements(paragraph)
            for stmt in statements:
                stmt_data = stmt if isinstance(stmt, dict) else (
                    stmt.__dict__ if hasattr(stmt, "__dict__") else {}
                )
                stmt_type = _get_stmt_type(stmt)

                if stmt_type == "PERFORM":
                    if _is_perform_loop(stmt_data):
                        counts["PERFORM_LOOP"] = counts.get("PERFORM_LOOP", 0) + 1
                    # PERFORM THRU and plain PERFORM are not counted
                    continue

                if stmt_type == "EXEC_SQL":
                    if not _is_exec_sql_cursor(stmt_data):
                        counts["EXEC_SQL"] = counts.get("EXEC_SQL", 0) + 1
                    continue

                if stmt_type == "EXEC_CICS":
                    if not _is_exec_cics_return(stmt_data):
                        counts["EXEC_CICS_DATA_ACCESS"] = (
                            counts.get("EXEC_CICS_DATA_ACCESS", 0) + 1
                        )
                        counts["EXEC_CICS_ERROR_HANDLER"] = (
                            counts.get("EXEC_CICS_ERROR_HANDLER", 0) + 1
                        )
                    continue

                # Error handlers attached to statements
                for handler_type in _extract_error_handler_types(stmt_data):
                    counts[handler_type] = counts.get(handler_type, 0) + 1

                # Standard types
                if stmt_type in ("EVALUATE", "COMPUTE", "IF"):
                    counts[stmt_type] = counts.get(stmt_type, 0) + 1

        return counts

    def _extract_java_counts(self, method_body, parse_result) -> Dict[str, int]:
        """Extract Java AST counts for each statement type.

        Maps statement types to their counting functions:
          EVALUATE, IF -> _count_branches
          EXEC_SQL, EXEC_CICS_DATA_ACCESS -> _count_repo_calls
          PERFORM_LOOP -> _count_loops
          ON_SIZE_ERROR, AT_END, INVALID_KEY -> _count_error_handlers
          EXEC_CICS_ERROR_HANDLER -> _count_cics_handlers
        """
        counts: Dict[str, int] = {}
        if method_body is None and parse_result is None:
            return counts

        # Compute each count type once, then map to statement types
        branch_count = _count_branches(method_body) if method_body else 0
        loop_count = _count_loops(method_body) if method_body else 0
        repo_call_count = _count_repo_calls(parse_result) if parse_result else 0
        error_handler_count = (
            _count_error_handlers(method_body) if method_body else 0
        )
        cics_handler_count = (
            _count_cics_handlers(method_body) if method_body else 0
        )

        count_map = {
            "branches": branch_count,
            "loops": loop_count,
            "repo_calls": repo_call_count,
            "error_handlers": error_handler_count,
            "cics_handlers": cics_handler_count,
        }

        for stmt_type, func_key in _JAVA_COUNT_FUNCTIONS.items():
            counts[stmt_type] = count_map[func_key]

        return counts

    def _collect_all_ir_statements(self) -> list:
        """Collect all IR statements from all paragraphs (flat list)."""
        all_stmts = []
        control_flow = self.ir_data.get("control_flow") or {}
        paragraphs = (
            control_flow.get("paragraphs")
            or self.ir_data.get("paragraphs")
            or []
        )
        for paragraph in paragraphs:
            all_stmts.extend(_get_paragraph_statements(paragraph))
        return all_stmts

    def _check_perform_inlining_all(
        self, method_body, java_source: Optional[str] = None
    ) -> Tuple[List[str], List[StructuralDefect]]:
        """Check PERFORM inlining for all paragraphs with PERFORM targets.

        Iterates over IR paragraphs and checks if any PERFORM targets are
        missing as method calls but inlined into the calling method.

        Returns:
            Tuple of (inlined_names, defects) where inlined_names is a list
            of paragraph names detected as inlined, and defects is a list of
            StructuralDefect objects for non-inlined targets.
        """
        inlined: List[str] = []
        perform_defects: List[StructuralDefect] = []
        control_flow = self.ir_data.get("control_flow") or {}
        paragraphs = (
            control_flow.get("paragraphs")
            or self.ir_data.get("paragraphs")
            or []
        )

        # Collect all PERFORM target paragraph names
        perform_targets: Dict[str, dict] = {}
        paragraph_map: Dict[str, dict] = {}
        for paragraph in paragraphs:
            para_name = (
                paragraph.get("name", "") if isinstance(paragraph, dict)
                else getattr(paragraph, "name", "")
            )
            if para_name:
                paragraph_map[para_name] = paragraph

            statements = _get_paragraph_statements(paragraph)
            for stmt in statements:
                stmt_type = _get_stmt_type(stmt)
                if stmt_type == "PERFORM":
                    stmt_data = stmt if isinstance(stmt, dict) else (
                        stmt.__dict__ if hasattr(stmt, "__dict__") else {}
                    )
                    # Plain PERFORM (call to paragraph) — check target
                    if not _is_perform_loop(stmt_data) and not _is_perform_thru(stmt_data):
                        target = stmt_data.get("target_paragraph") or stmt_data.get("target") or ""
                        if target and target in paragraph_map:
                            perform_targets[target] = paragraph_map[target]

        # Check each PERFORM target for inlining
        for target_name, target_para in perform_targets.items():
            is_inlined, defect_type_str = _check_perform_inlining(
                target_para, method_body, calling_method_name="", java_source=java_source
            )
            if is_inlined:
                inlined.append(target_name)
            elif defect_type_str is not None:
                perform_defects.append(StructuralDefect(
                    defect_type=DefectType(defect_type_str),
                    statement_type="PERFORM_LOOP",
                    cobol_count=1,
                    java_count=0,
                    expected_ratio=1.0,
                    actual_ratio=0.0,
                    source_paragraphs=[target_name],
                    method_name="",
                    missing_items=[
                        f"Missing method call for PERFORM target {target_name}"
                    ],
                ))

        return inlined, perform_defects

    def _build_thresholds(
        self, classification: Dict[str, StatementBucket]
    ) -> Dict[str, dict]:
        """Build thresholds dict mapping statement types to bucket + threshold.

        Uses configured thresholds for RATIO_BOUNDED types, 1.0 for EXACT_MATCH.
        """
        thresholds: Dict[str, dict] = {}
        for stmt_type, bucket in classification.items():
            if bucket is StatementBucket.IGNORE:
                thresholds[stmt_type] = {
                    "bucket": StatementBucket.IGNORE,
                    "threshold": 0.0,
                }
            elif bucket is StatementBucket.EXACT_MATCH:
                thresholds[stmt_type] = {
                    "bucket": StatementBucket.EXACT_MATCH,
                    "threshold": 1.0,
                }
            elif bucket is StatementBucket.RATIO_BOUNDED:
                if stmt_type == "COMPUTE":
                    threshold = self.compute_ratio_threshold
                elif stmt_type == "IF":
                    threshold = self.if_ratio_threshold
                else:
                    threshold = DEFAULT_THRESHOLDS.get(stmt_type, 0.8)
                thresholds[stmt_type] = {
                    "bucket": StatementBucket.RATIO_BOUNDED,
                    "threshold": threshold,
                }
        return thresholds

    def run_correction_loop(
        self,
        program_name: str,
        java_file_path: str,
        check_result: StructuralCheckResult,
        llm_client,
    ) -> StructuralCheckResult:
        """Run targeted LLM correction loop for structural defects.

        On FAIL verdict: build repair prompt -> LLM generate -> write corrected
        code -> re-run structural checker -> repeat up to max_correction_rounds.

        The correction loop does NOT re-compile between rounds (documented
        limitation — Design S5.2, REQ-9.4). Gate C & D Pass 2 catches both
        Phase 5.5 errors and correction-round compilation errors.

        REQ-9.1: Build targeted repair prompt with shortfall details.
        REQ-9.2: Request addition of ONLY missing structural elements.
        REQ-9.3: Max max_correction_rounds iterations (default 3).
        REQ-9.4: No re-compilation between rounds.
        REQ-9.5: If parse_failed=True, skip correction loop.
        REQ-9.6: Track gate_d5_tokens_used separately.
        REQ-13.2: LLM timeout -> log warning, stop loop, proceed.
        REQ-13.4: File I/O error during write -> halt loop, log error.

        Args:
            program_name: The COBOL program name.
            java_file_path: Path to the generated Java service file on disk.
            check_result: The initial StructuralCheckResult from validation.
            llm_client: LLM client with a generate(prompt) method.

        Returns:
            Final StructuralCheckResult after all correction rounds.
        """
        # Import LLMProviderError for exception handling
        from .llm_client import LLMProviderError

        # REQ-9.5: parse_failed -> skip correction loop
        if check_result.parse_failed:
            _logger.info(
                "Gate D.5: Skipping correction loop for %s — parse_failed=True",
                program_name,
            )
            return check_result

        # Already passing — nothing to fix
        if check_result.passed:
            return check_result

        current_result = check_result

        for round_num in range(1, self.max_correction_rounds + 1):
            _logger.info(
                "Gate D.5: Correction round %d/%d for %s",
                round_num, self.max_correction_rounds, program_name,
            )

            # (a) Read current Java source
            try:
                with open(java_file_path, "r", encoding="utf-8") as f:
                    java_source = f.read()
            except (OSError, IOError) as exc:
                # REQ-13.4: File I/O error -> halt loop, log error
                _logger.error(
                    "Gate D.5: Cannot read Java file %s in round %d: %s — halting loop",
                    java_file_path, round_num, exc,
                )
                break

            # (b) Build targeted repair prompt
            prompt = _build_repair_prompt(current_result, program_name, java_source)
            if not prompt:
                _logger.info(
                    "Gate D.5: No repair prompt generated for %s — stopping loop",
                    program_name,
                )
                break

            # (c) Call LLM to generate corrected code
            try:
                corrected_code = llm_client.generate(prompt)
            except LLMProviderError as exc:
                # REQ-13.2: LLM timeout/failure -> log warning, stop loop
                _logger.warning(
                    "Gate D.5: LLM provider error in round %d for %s: %s — stopping loop",
                    round_num, program_name, exc,
                )
                break
            except Exception as exc:
                # REQ-13.2: General exception -> log warning, stop loop
                _logger.warning(
                    "Gate D.5: Unexpected error calling LLM in round %d for %s: %s — stopping loop",
                    round_num, program_name, exc,
                )
                break

            # (f) Estimate token usage (rough: ~4 chars per token)
            prompt_tokens = len(prompt) // 4
            response_tokens = len(corrected_code) // 4
            self.gate_d5_tokens_used += prompt_tokens + response_tokens

            # (d) Write corrected code back to file
            try:
                with open(java_file_path, "w", encoding="utf-8") as f:
                    f.write(corrected_code)
            except (OSError, IOError) as exc:
                # REQ-13.4: File I/O error during write -> halt loop, log error
                _logger.error(
                    "Gate D.5: Cannot write corrected Java to %s in round %d: %s — halting loop",
                    java_file_path, round_num, exc,
                )
                break

            # (e) Re-run structural validation on corrected code.
            # During correction rounds we stay on the in-process path only:
            # no Maven and no subprocess-backed JavaParser invocation.
            jp_available = getattr(self.ast_service, "_jp_available", None)
            if jp_available is not None:
                self.ast_service._jp_available = False
            try:
                current_result = self._run_validation_on_source(
                    program_name, corrected_code
                )
            finally:
                if jp_available is not None:
                    self.ast_service._jp_available = jp_available

            # (g) If now passing, break early
            if current_result.passed:
                _logger.info(
                    "Gate D.5: Correction succeeded in round %d for %s",
                    round_num, program_name,
                )
                break

            _logger.info(
                "Gate D.5: Round %d for %s — still %d defects",
                round_num, program_name, len(current_result.defects),
            )

        return current_result
