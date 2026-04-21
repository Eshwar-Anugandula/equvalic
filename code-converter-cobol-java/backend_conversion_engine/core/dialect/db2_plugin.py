"""
DB2 Embedded SQL Dialect Plugin

Detects EXEC SQL blocks in COBOL source, extracts SQL statements / host
variables / cursors, enriches the IR, and generates Spring Data JPA
repository interfaces + entity annotations.

Java mapping strategy (Spring Data JPA first):
  Tier 1 — Simple CRUD   -> derived query methods (findByX, save, deleteByX)
  Tier 2 — Complex SQL   -> @Query with JPQL
  Tier 3 — Native edge   -> @Query(nativeQuery = true)
  Cursors                 -> Pageable / Stream<Entity>
  SQLCA error handling    -> Spring DataAccessException hierarchy
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional

from .plugin import (
    DialectCapability,
    DialectDetectionResult,
    DialectPlugin,
    GeneratedArtifact,
)

logger = logging.getLogger(__name__)


class Db2DialectPlugin(DialectPlugin):
    """Dialect plugin for DB2 embedded SQL."""

    @property
    def name(self) -> str:
        return "db2"

    @property
    def display_name(self) -> str:
        return "DB2 Embedded SQL"

    @property
    def capabilities(self) -> DialectCapability:
        return (
            DialectCapability.DETECT
            | DialectCapability.PARSE
            | DialectCapability.ENRICH_IR
            | DialectCapability.BLUEPRINT
            | DialectCapability.TEMPLATE
            | DialectCapability.GATE_C_FIX
            | DialectCapability.GATE_D_HINT
        )

    # -- 1. Detection --
    def detect(self, cobol_source: str) -> DialectDetectionResult:
        upper = cobol_source.upper()
        if "EXEC SQL" not in upper:
            return DialectDetectionResult(detected=False)
        count = len(re.findall(r"EXEC\s+SQL", upper))
        has_cursor = bool(re.search(r"DECLARE\s+\w+\s+CURSOR", upper))
        has_sqlca = "INCLUDE SQLCA" in upper
        return DialectDetectionResult(
            detected=True,
            dialect_name=self.name,
            confidence=1.0,
            metadata={"sql_block_count": count, "has_cursors": has_cursor, "has_sqlca": has_sqlca},
        )

    # -- 2. Parsing --
    def parse(self, cobol_source: str, program_name: str) -> Dict[str, Any]:
        try:
            from ..parsers.db2_sql_extractor import Db2SqlExtractor
            extractor = Db2SqlExtractor()
            blocks = extractor.extract_sql_blocks(cobol_source)
        except ImportError:
            logger.warning("[DB2Plugin] db2_sql_extractor not available, using inline regex")
            blocks = self._fallback_extract(cobol_source)
        except Exception as e:
            logger.warning("[DB2Plugin] db2_sql_extractor failed (%s), falling back to inline regex", e)
            blocks = self._fallback_extract(cobol_source)

        statements, cursors, includes, whenever_clauses = [], {}, [], []
        tables_accessed: set = set()
        host_vars_all: Dict[str, Dict[str, Any]] = {}

        for blk in blocks:
            tbl_names = blk.get("table_names", []) if isinstance(blk, dict) else getattr(blk, "table_names", [])
            tables_accessed.update(tbl_names)
            hvs = blk.get("host_variables", []) if isinstance(blk, dict) else getattr(blk, "host_variables", [])
            for hv in hvs:
                host_vars_all[hv["name"]] = hv

            stmt_type = blk.get("statement_type", "") if isinstance(blk, dict) else getattr(blk, "statement_type", "")
            if stmt_type == "INCLUDE":
                inc = blk.get("includes", []) if isinstance(blk, dict) else getattr(blk, "includes", [])
                includes.extend(inc)
            elif stmt_type == "WHENEVER":
                wa = blk.get("whenever_action") if isinstance(blk, dict) else getattr(blk, "whenever_action", None)
                if wa:
                    whenever_clauses.append(wa)
            elif stmt_type == "DECLARE_CURSOR":
                cname = blk.get("cursor_name", "UNKNOWN") if isinstance(blk, dict) else getattr(blk, "cursor_name", "UNKNOWN")
                cursors[cname or "UNKNOWN"] = {
                    "cursor_name": cname,
                    "sql_text": blk.get("sql_text", "") if isinstance(blk, dict) else getattr(blk, "sql_text", ""),
                    "host_variables": hvs,
                    "tables": tbl_names,
                }
            else:
                statements.append({
                    "type": stmt_type,
                    "sql_text": blk.get("sql_text", "") if isinstance(blk, dict) else getattr(blk, "sql_text", ""),
                    "host_variables": hvs,
                    "tables": tbl_names,
                })

        return {
            "statements": statements,
            "cursors": cursors,
            "includes": includes,
            "whenever_clauses": whenever_clauses,
            "tables_accessed": sorted(tables_accessed),
            "host_variables": host_vars_all,
            "sql_block_count": len(blocks),
        }

    # -- 3. IR enrichment --
    def enrich_ir(self, ir_program: Any, parsed_data: Dict[str, Any], program_name: str) -> None:
        if not parsed_data or not parsed_data.get("statements"):
            return
        db2_meta = {
            "is_db2_program": True,
            "sql_block_count": parsed_data.get("sql_block_count", 0),
            "tables_accessed": parsed_data.get("tables_accessed", []),
            "cursors": parsed_data.get("cursors", {}),
            "host_variables": parsed_data.get("host_variables", {}),
            "statements": parsed_data.get("statements", []),
        }
        if isinstance(ir_program, dict):
            meta = ir_program.setdefault("metadata", {})
        else:
            if not hasattr(ir_program, "metadata") or ir_program.metadata is None:
                ir_program.metadata = {}
            meta = ir_program.metadata
        dialects = meta.setdefault("dialects", {})
        dialects["db2"] = db2_meta
        meta["uses_db2"] = True
        meta["db2_tables_accessed"] = db2_meta["tables_accessed"]

    # -- 4. Blueprint enrichment --
    def enrich_blueprint(self, blueprint: Dict[str, Any], ir_program: Dict[str, Any]) -> None:
        db2 = ir_program.get("metadata", {}).get("dialects", {}).get("db2", {})
        if not db2:
            return
        tables = db2.get("tables_accessed", [])
        repos = blueprint.setdefault("repositories", [])
        existing = {r.get("name", "").upper() for r in repos}
        for table in tables:
            repo_name = self._table_to_repo_name(table)
            if repo_name.upper() not in existing:
                repos.append({"name": repo_name, "entity": self._table_to_entity_name(table), "table": table, "source": "db2_dialect"})
        if db2.get("cursors"):
            blueprint.setdefault("metadata", {})["uses_pagination"] = True

    # -- 5. Artifact generation --
    def generate_artifacts(self, ir_program: Dict[str, Any], blueprint: Dict[str, Any], base_package: str) -> List[GeneratedArtifact]:
        db2 = ir_program.get("metadata", {}).get("dialects", {}).get("db2", {})
        if not db2:
            return []
        artifacts: List[GeneratedArtifact] = []
        pkg_path = base_package.replace(".", "/")
        for table in db2.get("tables_accessed", []):
            entity_name = self._table_to_entity_name(table)
            repo_name = self._table_to_repo_name(table)
            artifacts.append(GeneratedArtifact(
                relative_path=f"src/main/java/{pkg_path}/entity/{entity_name}.java",
                content=self._generate_entity(table, entity_name, base_package, db2),
            ))
            artifacts.append(GeneratedArtifact(
                relative_path=f"src/main/java/{pkg_path}/repository/{repo_name}.java",
                content=self._generate_repository(table, entity_name, repo_name, base_package),
            ))
        return artifacts

    # -- 6. Gate C fixers --
    def get_gate_c_fixers(self) -> List[Callable]:
        try:
            from ..gate_c.db2_fixers import Db2Fixers
            return [Db2Fixers]
        except ImportError:
            return []

    # -- 7. Gate D hints --
    def get_gate_d_hints(self, errors: List[Dict[str, Any]]) -> List[str]:
        hints: List[str] = []
        for err in errors:
            msg = err.get("message", "").lower()
            if "sqlca" in msg or "sqlcode" in msg:
                hints.append(
                    "This error references SQLCA/SQLCODE (DB2 embedded SQL). "
                    "In Spring Data JPA, SQL errors are handled via DataAccessException — "
                    "remove SQLCA references and use try/catch with Spring exceptions."
                )
                break
            if "hostvariable" in msg or "host_variable" in msg:
                hints.append("Host variable type mismatch. Map COBOL PIC types: S9->int/long, 9V9->BigDecimal, X->String.")
                break
        return hints

    # -- Code generation helpers --
    def _generate_entity(self, table: str, entity_name: str, base_package: str, db2: Dict) -> str:
        fields = self._infer_fields_for_table(table, db2)
        field_lines = []
        for f in fields:
            java_type = self._cobol_host_var_to_java_type(f)
            field_name = self._to_camel_case(f["name"])
            col_name = f["name"].replace("-", "_")
            field_lines.append(f'    @Column(name = "{col_name}")\n    private {java_type} {field_name};')
        if not field_lines:
            field_lines.append('    @Id\n    @GeneratedValue(strategy = GenerationType.IDENTITY)\n    private Long id;')
        else:
            field_lines[0] = "    @Id\n" + field_lines[0]
        fields_block = "\n\n".join(field_lines)
        return (
            f"package {base_package}.entity;\n\n"
            f"import jakarta.persistence.*;\nimport java.math.BigDecimal;\n"
            f"import lombok.Data;\nimport lombok.NoArgsConstructor;\nimport lombok.AllArgsConstructor;\n\n"
            f"@Data\n@NoArgsConstructor\n@AllArgsConstructor\n@Entity\n@Table(name = \"{table}\")\n"
            f"public class {entity_name} {{\n\n{fields_block}\n}}\n"
        )

    def _generate_repository(self, table: str, entity_name: str, repo_name: str, base_package: str) -> str:
        return (
            f"package {base_package}.repository;\n\n"
            f"import org.springframework.data.jpa.repository.JpaRepository;\n"
            f"import org.springframework.stereotype.Repository;\n"
            f"import {base_package}.entity.{entity_name};\n\n"
            f"@Repository\npublic interface {repo_name} extends JpaRepository<{entity_name}, Long> {{\n}}\n"
        )

    def _infer_fields_for_table(self, table: str, db2: Dict) -> List[Dict]:
        fields: Dict[str, Dict] = {}
        for stmt in db2.get("statements", []):
            if table.upper() not in [t.upper() for t in stmt.get("tables", [])]:
                continue
            for hv in stmt.get("host_variables", []):
                name = hv["name"]
                if name not in fields:
                    fields[name] = hv
        return list(fields.values())

    @staticmethod
    def _cobol_host_var_to_java_type(hv: Dict) -> str:
        name = hv.get("name", "").upper()
        if any(name.endswith(s) for s in ("-AMT", "-BAL", "-RATE", "-PRICE", "-AMOUNT")):
            return "BigDecimal"
        if any(name.endswith(s) for s in ("-CNT", "-NUM", "-NBR", "-ID", "-CODE", "-COUNT")):
            return "Long"
        if any(name.endswith(s) for s in ("-DATE", "-DT")):
            return "java.time.LocalDate"
        if any(name.endswith(s) for s in ("-TIME", "-TM", "-TIMESTAMP")):
            return "java.time.LocalDateTime"
        return "String"

    def _fallback_extract(self, cobol_source: str) -> List[Dict]:
        """Minimal inline regex extraction when db2_sql_extractor is unavailable."""
        blocks = []
        for m in re.finditer(r"EXEC\s+SQL\s+(.*?)\s*END-EXEC", cobol_source, re.IGNORECASE | re.DOTALL):
            raw = re.sub(r"\s+", " ", m.group(1)).strip()
            upper = raw.upper()
            stmt_type = "OTHER"
            for kw in ("SELECT", "INSERT", "UPDATE", "DELETE", "COMMIT", "ROLLBACK"):
                if upper.startswith(kw):
                    stmt_type = kw
                    break
            if upper.startswith("DECLARE") and "CURSOR" in upper:
                stmt_type = "DECLARE_CURSOR"
            elif upper.startswith("INCLUDE"):
                stmt_type = "INCLUDE"
            elif upper.startswith("WHENEVER"):
                stmt_type = "WHENEVER"
            tables = [t.upper() for t in re.findall(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([A-Za-z]\w*)", raw, re.IGNORECASE)]
            hvs = [{"name": v.upper(), "indicator": None, "nullable": False} for v in re.findall(r":([A-Za-z]\w*)", raw)]
            blocks.append({
                "sql_text": raw, "statement_type": stmt_type,
                "table_names": tables, "host_variables": hvs,
                "includes": [], "whenever_action": None, "cursor_name": None,
            })
        return blocks

    @staticmethod
    def _table_to_entity_name(table: str) -> str:
        parts = table.replace(".", "_").replace("-", "_").split("_")
        return "".join(p.capitalize() for p in parts if p) + "Entity"

    @staticmethod
    def _table_to_repo_name(table: str) -> str:
        parts = table.replace(".", "_").replace("-", "_").split("_")
        return "".join(p.capitalize() for p in parts if p) + "Repository"

    @staticmethod
    def _to_camel_case(name: str) -> str:
        parts = name.replace("-", "_").split("_")
        pascal = "".join(p.capitalize() for p in parts if p)
        return pascal[0].lower() + pascal[1:] if pascal else ""
