"""
Pattern Extractor — extracts reusable patterns from COBOL AST structures.

Analyzes COBOL AST to produce a PatternSignature (structural fingerprint)
that can be compared against known patterns via cosine similarity.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from .pattern_library import (
    PatternLibrary, PatternSignature, LearnedPattern, PatternStatus,
)

logger = logging.getLogger(__name__)


class PatternExtractor:
    """Extracts structural signatures and creates learned patterns from conversions."""

    def __init__(self, library: PatternLibrary):
        self.library = library

    def extract_signature(self, cobol_ast: Dict[str, Any]) -> PatternSignature:
        """Extract a structural signature from a COBOL AST dict."""
        node_types = self._collect_node_types(cobol_ast)
        return PatternSignature(
            node_types=node_types,
            nesting_depth=self._compute_nesting_depth(cobol_ast),
            control_flow_shape=self._compute_control_flow_shape(cobol_ast),
            statement_count=self._count_statements(cobol_ast),
            has_loops=any(n in node_types for n in ("PERFORM", "PERFORM-UNTIL")),
            has_conditionals=any(n in node_types for n in ("IF", "EVALUATE")),
            has_file_io=any(n in node_types for n in ("READ", "WRITE", "OPEN", "CLOSE")),
            has_db_operations=any(n in node_types for n in ("EXEC-SQL", "EXEC-CICS")),
            data_dependencies=self._extract_data_deps(cobol_ast),
            complexity_score=self._compute_complexity(cobol_ast),
        )

    def create_pattern_from_conversion(
        self,
        cobol_ast: Dict[str, Any],
        ir_structure: Dict[str, Any],
        java_code: Optional[str] = None,
        program_name: Optional[str] = None,
    ) -> LearnedPattern:
        """Create a new learned pattern from a successful conversion."""
        sig = self.extract_signature(cobol_ast)
        pattern_id = f"pat_{sig.compute_hash()}_{uuid.uuid4().hex[:8]}"
        pattern = LearnedPattern(
            id=pattern_id,
            signature=sig,
            cobol_template=self._generalize_ast(cobol_ast),
            ir_template=self._generalize_ir(ir_structure),
            java_template=java_code,
            confidence=0.5,
            status=PatternStatus.CANDIDATE,
            created_at=datetime.now(),
            source_programs=[program_name] if program_name else [],
        )
        self.library.store_pattern(pattern)
        logger.info(f"Created pattern {pattern_id} from {program_name or 'unknown'}")
        return pattern

    def extract_patterns_from_history(self, min_occurrences: int = 2) -> List[LearnedPattern]:
        """Extract new patterns from stored conversion history."""
        # Group conversion data by signature hash, create patterns for groups >= min_occurrences
        conn = self.library._get_connection()
        rows = conn.execute(
            "SELECT pattern_signature_hash, COUNT(*) as cnt FROM conversion_data "
            "GROUP BY pattern_signature_hash HAVING cnt >= ?",
            (min_occurrences,),
        ).fetchall()

        new_patterns = []
        for row in rows:
            sig_hash = row["pattern_signature_hash"]
            if not sig_hash:
                continue
            # Check if pattern already exists
            existing = conn.execute(
                "SELECT id FROM patterns WHERE signature_hash = ?", (sig_hash,)
            ).fetchone()
            if existing:
                continue
            # Get a representative conversion
            conv = conn.execute(
                "SELECT * FROM conversion_data WHERE pattern_signature_hash = ? LIMIT 1",
                (sig_hash,),
            ).fetchone()
            if not conv:
                continue
            try:
                import json
                cobol_ast = json.loads(conv["cobol_ast"])
                ir_structure = json.loads(conv["ir_structure"])
                pattern = self.create_pattern_from_conversion(
                    cobol_ast, ir_structure, conv["java_code"],
                )
                pattern.learned_from = row["cnt"]
                self.library.store_pattern(pattern)
                new_patterns.append(pattern)
            except Exception as e:
                logger.warning(f"Failed to extract pattern from history: {e}")
        return new_patterns

    # -- Internal helpers --
    def _collect_node_types(self, ast: Dict[str, Any]) -> List[str]:
        types = []
        if "type" in ast:
            types.append(ast["type"].upper())
        for child in ast.get("children", []):
            if isinstance(child, dict):
                types.extend(self._collect_node_types(child))
        return types

    def _compute_nesting_depth(self, ast: Dict[str, Any], depth: int = 0) -> int:
        max_depth = depth
        for child in ast.get("children", []):
            if isinstance(child, dict):
                max_depth = max(max_depth, self._compute_nesting_depth(child, depth + 1))
        return max_depth

    def _compute_control_flow_shape(self, ast: Dict[str, Any]) -> str:
        flow_tokens = []
        node_type = ast.get("type", "").upper()
        if node_type in ("IF", "EVALUATE", "PERFORM", "WHEN", "ELSE"):
            flow_tokens.append(node_type)
        for child in ast.get("children", []):
            if isinstance(child, dict):
                flow_tokens.append(self._compute_control_flow_shape(child))
        return "-".join(t for t in flow_tokens if t)

    def _count_statements(self, ast: Dict[str, Any]) -> int:
        count = 1 if ast.get("type") else 0
        for child in ast.get("children", []):
            if isinstance(child, dict):
                count += self._count_statements(child)
        return count

    def _extract_data_deps(self, ast: Dict[str, Any]) -> List[str]:
        deps = set()
        if ast.get("type", "").upper() in ("MOVE", "COMPUTE", "ADD", "SUBTRACT"):
            for ref in ast.get("references", []):
                if isinstance(ref, str):
                    deps.add(ref)
        for child in ast.get("children", []):
            if isinstance(child, dict):
                deps.update(self._extract_data_deps(child))
        return sorted(deps)[:20]

    def _compute_complexity(self, ast: Dict[str, Any]) -> float:
        score = 0.0
        node_type = ast.get("type", "").upper()
        if node_type in ("IF", "EVALUATE"):
            score += 1.0
        if node_type == "PERFORM":
            score += 0.5
        for child in ast.get("children", []):
            if isinstance(child, dict):
                score += self._compute_complexity(child)
        return score

    def _generalize_ast(self, ast: Dict[str, Any]) -> Dict[str, Any]:
        """Create a generalized template from a specific AST (strip literals, keep structure)."""
        result = {"type": ast.get("type", "")}
        if "children" in ast:
            result["children"] = [
                self._generalize_ast(c) if isinstance(c, dict) else "<PLACEHOLDER>"
                for c in ast["children"]
            ]
        return result

    def _generalize_ir(self, ir: Dict[str, Any]) -> Dict[str, Any]:
        """Create a generalized IR template."""
        return {k: "<TEMPLATE>" if isinstance(v, str) else v for k, v in ir.items()}
