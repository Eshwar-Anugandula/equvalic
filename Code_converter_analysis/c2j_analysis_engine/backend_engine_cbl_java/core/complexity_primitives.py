"""
Complexity Primitives - Single-Pass Extraction Layer

Extracts ALL raw complexity counts from AST + source code in a single pass.
Downstream modules (ComplexityAnalyzer, EquivicComplexityScore) consume these
primitives and never touch AST or source code directly.

Architecture: Primitives → Derived Metrics → Business Scores
"""

import re
import math
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple
from collections import defaultdict
from utils.system_logging import SystemLogger

logger = SystemLogger("core.complexity_primitives")


# ── Heuristic weights for statement types ──
HEURISTIC_WEIGHTS: Dict[str, float] = {
    "IF": 1, "ELSE": 1, "EVALUATE": 2, "WHEN": 1,
    "PERFORM": 1, "PERFORM_UNTIL": 2, "PERFORM_VARYING": 2, "PERFORM_TIMES": 2,
    "DO": 1, "WHILE": 2, "FOR": 2, "FOREACH": 2,
    "CALL": 0.5, "EXECUTE": 0.5,
    "TRY": 1, "CATCH": 1, "FINALLY": 0.5, "THROW": 0.5,
    "SWITCH": 2, "CASE": 1,
    "NESTED_IF": 1.5, "NESTED_LOOP": 1.5,
}

# ── COBOL operators for Halstead ──
COBOL_OPERATORS = {
    "IF", "ELSE", "EVALUATE", "WHEN", "PERFORM", "CALL", "MOVE",
    "ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE",
    "PERFORM_UNTIL", "PERFORM_VARYING", "PERFORM_TIMES",
    "AND", "OR", "NOT", "GO_TO", "EXIT", "RETURN",
    "READ", "WRITE", "OPEN", "CLOSE", "ACCEPT", "DISPLAY",
    "ACCEPT_FROM", "DISPLAY_TO", "EXEC_SQL", "COPY",
}

# ── Decision keywords for Cyclomatic Complexity (McCabe standard) ──
# ELSE is NOT a decision point. try/finally are NOT decision points.
DECISION_KEYWORDS = {
    "IF", "EVALUATE", "WHEN",
    "PERFORM_UNTIL", "PERFORM_VARYING",
    "FOR", "WHILE", "DO", "SWITCH", "CASE",
    "CATCH",
}

# ── Anti-pattern penalty weights (per occurrence) ──
ANTI_PATTERN_PENALTIES: Dict[str, float] = {
    "alter_statement": 50,
    "go_to_depending": 30,
    "nested_redefines": 20,
    "missing_end_if": 10,
    "missing_end_perform": 10,
    "missing_end_evaluate": 10,
    "dynamic_call": 15,
    "self_modifying_code": 25,
    "complex_perform_varying": 12,
    "deep_nesting": 8,
    "inline_perform": 5,
    "unstructured_flow": 20,
    "obsolete_syntax": 15,
}


@dataclass
class PrimitiveResult:
    """Immutable bag of raw complexity counts extracted in a single pass."""

    # ── Size ──
    loc: int = 0
    paragraph_count: int = 0
    total_statement_count: int = 0

    # ── Cyclomatic primitives ──
    decision_point_count: int = 0
    max_nesting_depth: int = 0

    # ── Halstead primitives (lists preserve duplicates) ──
    operator_occurrences: List[str] = field(default_factory=list)
    operand_occurrences: List[str] = field(default_factory=list)

    # ── Heuristic primitives ──
    nesting_weighted_heuristic_score: float = 0.0
    statement_type_counts: Dict[str, int] = field(default_factory=dict)

    # ── AST metadata counts ──
    sql_statement_count: int = 0
    cics_command_count: int = 0
    file_operation_count: int = 0

    # ── Anti-pattern counts (ALL detection done at extraction time) ──
    anti_pattern_counts: Dict[str, float] = field(default_factory=dict)

    # ── Halstead convenience properties ──
    @property
    def N1(self) -> int:
        return len(self.operator_occurrences)

    @property
    def n1(self) -> int:
        return len(set(self.operator_occurrences))

    @property
    def N2(self) -> int:
        return len(self.operand_occurrences)

    @property
    def n2(self) -> int:
        return len(set(self.operand_occurrences))


class ComplexityPrimitives:
    """Single-pass extraction of raw complexity primitives from AST and source code."""

    @classmethod
    def extract(cls, ast_data: Dict[str, Any], source_code: Optional[str] = None) -> PrimitiveResult:
        """
        THE single entry point. Walks AST once, source once.
        Returns PrimitiveResult with all raw counts.
        """
        # 1. Walk AST control_flow (single recursive pass)
        ast_result = cls._walk_ast(ast_data)

        # 2. Walk source lines (single pass, if available)
        src_result = cls._walk_source(source_code) if source_code else _EmptySourceResult()

        # 3. Read AST metadata
        meta_result = cls._read_ast_metadata(ast_data)

        # 4. Count LOC
        loc = cls._count_loc(ast_data, source_code)

        # 5. Merge operator/operand lists
        #    Prefer source-based operators when source is available
        if source_code:
            operators = src_result.operators
        else:
            operators = ast_result.operators

        operands = src_result.operands  # source-only (AST supplements below)
        # Supplement operands from AST metadata
        operands.extend(meta_result.extra_operands)

        # 6. Merge anti-pattern counts (source + AST)
        merged_anti_patterns: Dict[str, float] = defaultdict(float)
        for k, v in src_result.anti_patterns.items():
            merged_anti_patterns[k] += v
        for k, v in meta_result.anti_patterns.items():
            merged_anti_patterns[k] += v

        return PrimitiveResult(
            loc=loc,
            paragraph_count=ast_result.paragraph_count,
            total_statement_count=ast_result.total_statement_count,
            decision_point_count=ast_result.decision_point_count,
            max_nesting_depth=ast_result.max_nesting_depth,
            operator_occurrences=operators,
            operand_occurrences=operands,
            nesting_weighted_heuristic_score=ast_result.heuristic_score,
            statement_type_counts=dict(ast_result.statement_type_counts),
            sql_statement_count=meta_result.sql_count,
            cics_command_count=meta_result.cics_count,
            file_operation_count=meta_result.file_count,
            anti_pattern_counts=dict(merged_anti_patterns),
        )

    # ────────────────────────────────────────────────────────────────
    # AST walk (single recursive pass through control_flow paragraphs)
    # ────────────────────────────────────────────────────────────────

    @classmethod
    def _walk_ast(cls, ast_data: Dict[str, Any]) -> "_ASTWalkResult":
        control_flow = ast_data.get("control_flow", {})
        paragraphs = control_flow.get("paragraphs", [])

        total_decisions = 0
        max_nesting = 0
        total_statements = 0
        heuristic_score = 0.0
        stmt_counts: Dict[str, int] = defaultdict(int)
        operators: List[str] = []
        goto_count = 0

        for paragraph in paragraphs:
            statements = paragraph.get("statements", [])
            result = cls._walk_statements(statements, depth=0)
            total_decisions += result[0]
            max_nesting = max(max_nesting, result[1])
            total_statements += result[2]
            heuristic_score += result[3]
            for stype, cnt in result[4].items():
                stmt_counts[stype] += cnt
            operators.extend(result[5])
            goto_count += result[6]

        return _ASTWalkResult(
            paragraph_count=len(paragraphs),
            total_statement_count=total_statements,
            decision_point_count=total_decisions,
            max_nesting_depth=max_nesting,
            heuristic_score=heuristic_score,
            statement_type_counts=dict(stmt_counts),
            operators=operators,
            goto_count=goto_count,
        )

    @classmethod
    def _walk_statements(
        cls,
        statements: List[Dict[str, Any]],
        depth: int,
    ) -> Tuple[int, int, int, float, Dict[str, int], List[str], int]:
        """
        Recursively walk statements.
        Returns: (decisions, max_depth, stmt_count, heuristic, type_counts, operators, goto_count)
        """
        decisions = 0
        max_depth = depth
        stmt_count = 0
        heuristic = 0.0
        type_counts: Dict[str, int] = defaultdict(int)
        operators: List[str] = []
        goto_count = 0

        for stmt in statements:
            stmt_count += 1
            stype = stmt.get("stype", stmt.get("type", "")).upper()
            verb = stmt.get("verb", "").upper()
            token = verb or stype

            # Operator extraction (fallback when no source)
            if token:
                operators.append(token)

            # Decision point counting (McCabe standard)
            if stype in DECISION_KEYWORDS or verb in DECISION_KEYWORDS:
                decisions += 1

            # Statement type counting
            if stype:
                type_counts[stype] += 1

            # Heuristic score with nesting multiplier
            weight = HEURISTIC_WEIGHTS.get(stype, 0)
            nesting_multiplier = 1 + (depth * 0.1)
            heuristic += weight * nesting_multiplier

            # GO TO tracking
            if stype in ("GO_TO", "GOTO", "ALTER"):
                goto_count += 1

            # Recurse into nested statements
            nested = stmt.get("nested", stmt.get("statements", []))
            if nested:
                sub = cls._walk_statements(nested, depth + 1)
                decisions += sub[0]
                max_depth = max(max_depth, sub[1])
                stmt_count += sub[2]
                heuristic += sub[3]
                for k, v in sub[4].items():
                    type_counts[k] += v
                operators.extend(sub[5])
                goto_count += sub[6]

        return decisions, max_depth, stmt_count, heuristic, dict(type_counts), operators, goto_count

    # ────────────────────────────────────────────────────────────────
    # Source code walk (single pass through lines)
    # ────────────────────────────────────────────────────────────────

    @classmethod
    def _walk_source(cls, source_code: str) -> "_SourceWalkResult":
        operators: List[str] = []
        operands: List[str] = []
        anti_patterns: Dict[str, float] = defaultdict(float)

        lines = source_code.split("\n")

        # Stack-based scope counters
        if_count = 0
        end_if_count = 0
        evaluate_count = 0
        end_evaluate_count = 0

        is_cobol = "IDENTIFICATION" in source_code.upper()[:500] or "PROCEDURE" in source_code.upper()[:2000]

        if is_cobol:
            # COBOL-specific extraction
            for line in lines:
                stripped = line.strip()
                upper = stripped.upper()

                # Skip comment and blank lines
                if not upper or upper.startswith("*") or upper.startswith("*>"):
                    continue

                # ── Operators ──
                for op in COBOL_OPERATORS:
                    pattern = r"\b" + re.escape(op.replace("_", " ")) + r"\b"
                    operators.extend(op for _ in re.finditer(pattern, upper))

                # ── Operands ──
                # COBOL variable declarations (01-level, 05-level, etc.)
                operands.extend(re.findall(r"(?:01|05|10|15)\s+([A-Z0-9\-]+)", upper))
                # Variable references in MOVE/VALUE/assignments
                operands.extend(re.findall(r"\b([A-Z][A-Z0-9\-]*)\s+(?:MOVE|VALUE|=)", upper))
                # String literals
                for m in re.finditer(r"'([^']+)'", stripped):
                    operands.append(m.group(1))
                for m in re.finditer(r'"([^"]+)"', stripped):
                    operands.append(m.group(1))
                # Numeric literals
                operands.extend(re.findall(r"\b(\d+)\b", stripped))

                # ── Anti-patterns (source-based) ──
                if re.search(r"\bALTER\s+\w+\s+TO", upper):
                    anti_patterns["alter_statement"] += 1
                if re.search(r"\bGO\s+TO.*DEPENDING\s+ON", upper):
                    anti_patterns["go_to_depending"] += 1
                if re.search(r"\bCALL\s+\w+-VAR\b", upper):
                    anti_patterns["dynamic_call"] += 1
                if re.search(r"\bMOVE.*TO\s+PROCEDURE\s+DIVISION", upper):
                    anti_patterns["self_modifying_code"] += 1
                if re.search(r"\bPERFORM.*VARYING.*VARYING", upper):
                    anti_patterns["complex_perform_varying"] += 1
                if re.search(r"\bPERFORM\s+INLINE", upper):
                    anti_patterns["inline_perform"] += 1
                if re.search(r"^\s*\d+\s+\w+\s+REDEFINES", upper):
                    anti_patterns["nested_redefines"] += 0.5
                if re.search(
                    r"\b(ACCEPT\s+FROM\s+COMMAND-LINE|ACCEPT\s+FROM\s+ENVIRONMENT|"
                    r"DISPLAY\s+UPON|ACCEPT\s+AT|MOVE\s+CORRESPONDING|"
                    r"MULTIPLY.*GIVING|DIVIDE.*BY.*GIVING|ADD.*TO.*GIVING)\b",
                    upper,
                ):
                    anti_patterns["obsolete_syntax"] += 1

                # Scope tracking
                if_count += len(re.findall(r"\bIF\b", upper))
                end_if_count += len(re.findall(r"\bEND-IF\b", upper))
                evaluate_count += len(re.findall(r"\bEVALUATE\b", upper))
                end_evaluate_count += len(re.findall(r"\bEND-EVALUATE\b", upper))

            # Stack-based missing scope terminator detection
            missing_end_if = max(0, if_count - end_if_count)
            if missing_end_if > 0:
                anti_patterns["missing_end_if"] = missing_end_if
            missing_end_evaluate = max(0, evaluate_count - end_evaluate_count)
            if missing_end_evaluate > 0:
                anti_patterns["missing_end_evaluate"] = missing_end_evaluate

        else:
            # Non-COBOL (Java-like) fallback
            operators.extend(
                re.findall(
                    r"[\+\-\*/%&\|^!<>=]+|\bif\b|\belse\b|\bfor\b|\bwhile\b|\bswitch\b|\btry\b|\bcatch\b",
                    source_code,
                )
            )

        return _SourceWalkResult(
            operators=operators,
            operands=operands,
            anti_patterns=dict(anti_patterns),
        )

    # ────────────────────────────────────────────────────────────────
    # AST metadata read (no walking needed)
    # ────────────────────────────────────────────────────────────────

    @classmethod
    def _read_ast_metadata(cls, ast_data: Dict[str, Any]) -> "_MetadataResult":
        metadata = ast_data.get("metadata", {})
        anti_patterns: Dict[str, float] = defaultdict(float)
        extra_operands: List[str] = []

        # SQL count
        sql_stmts = metadata.get("sql_statements", {})
        if isinstance(sql_stmts, dict):
            sql_count = sql_stmts.get("count", len(sql_stmts))
            extra_operands.extend(str(k) for k in sql_stmts.keys() if k != "count")
        elif isinstance(sql_stmts, list):
            sql_count = len(sql_stmts)
            for stmt in sql_stmts:
                if isinstance(stmt, dict):
                    extra_operands.extend(stmt.get("tables", []))
                    extra_operands.extend(stmt.get("columns", []))
        else:
            sql_count = 0

        # CICS count
        cics_cmds = metadata.get("dialects", {}).get("cics", {}).get("commands", [])
        cics_count = len(cics_cmds) if isinstance(cics_cmds, list) else 0

        # File operations
        io_info = ast_data.get("io", {})
        files = io_info.get("files", [])
        file_count = len(files) if isinstance(files, list) else 0
        extra_operands.extend(str(f) for f in files)

        # External references as operands
        ext_refs = ast_data.get("external_references", [])
        extra_operands.extend(str(ref) for ref in ext_refs)

        # AST-based anti-patterns
        if metadata.get("has_dynamic_calls"):
            anti_patterns["dynamic_call"] += 1

        # Check for deep nesting in AST
        control_flow = ast_data.get("control_flow", {})
        for paragraph in control_flow.get("paragraphs", []):
            nesting = cls._max_nesting(paragraph.get("statements", []))
            if nesting > 4:
                anti_patterns["deep_nesting"] += (nesting - 4)

        # Check for unstructured flow (heavy GO TO usage)
        goto_count = 0
        for paragraph in control_flow.get("paragraphs", []):
            for stmt in paragraph.get("statements", []):
                if stmt.get("stype", "").upper() in ("GO_TO", "GOTO", "ALTER"):
                    goto_count += 1
        if goto_count > 5:
            anti_patterns["unstructured_flow"] += 1

        # Complex SQL joins
        if isinstance(sql_stmts, dict):
            complex_sql = sum(1 for s in sql_stmts.values() if "JOIN" in str(s).upper())
            if complex_sql > 3:
                anti_patterns["unstructured_flow"] += 1

        return _MetadataResult(
            sql_count=sql_count,
            cics_count=cics_count,
            file_count=file_count,
            extra_operands=extra_operands,
            anti_patterns=dict(anti_patterns),
        )

    @classmethod
    def _max_nesting(cls, statements: List[Dict[str, Any]], depth: int = 0) -> int:
        max_d = depth
        for stmt in statements:
            nested = stmt.get("nested", stmt.get("statements", []))
            if nested:
                max_d = max(max_d, cls._max_nesting(nested, depth + 1))
        return max_d

    @classmethod
    def _count_loc(cls, ast_data: Dict[str, Any], source_code: Optional[str]) -> int:
        if source_code:
            return len(source_code.split("\n"))
        control_flow = ast_data.get("control_flow", {})
        paragraphs = control_flow.get("paragraphs", [])
        loc = len(paragraphs) * 5
        for paragraph in paragraphs:
            loc += len(paragraph.get("statements", [])) * 2
        return max(100, loc)


# ── Internal result containers ──

@dataclass
class _ASTWalkResult:
    paragraph_count: int = 0
    total_statement_count: int = 0
    decision_point_count: int = 0
    max_nesting_depth: int = 0
    heuristic_score: float = 0.0
    statement_type_counts: Dict[str, int] = field(default_factory=dict)
    operators: List[str] = field(default_factory=list)
    goto_count: int = 0


@dataclass
class _SourceWalkResult:
    operators: List[str] = field(default_factory=list)
    operands: List[str] = field(default_factory=list)
    anti_patterns: Dict[str, float] = field(default_factory=dict)


class _EmptySourceResult:
    operators: List[str] = []
    operands: List[str] = []
    anti_patterns: Dict[str, float] = {}

    def __init__(self):
        self.operators = []
        self.operands = []
        self.anti_patterns = {}


@dataclass
class _MetadataResult:
    sql_count: int = 0
    cics_count: int = 0
    file_count: int = 0
    extra_operands: List[str] = field(default_factory=list)
    anti_patterns: Dict[str, float] = field(default_factory=dict)
