"""
Pattern Library — SQLite-backed persistent storage for learned conversion patterns.

Supports pattern versioning, lifecycle management, and efficient retrieval.
"""

from __future__ import annotations

import json
import hashlib
import math
import sqlite3
import logging
import zlib
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class PatternStatus(str, Enum):
    CANDIDATE = "candidate"
    VALIDATED = "validated"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    ARCHIVED = "archived"


@dataclass
class PatternSignature:
    """Structural signature for pattern matching."""
    node_types: List[str] = field(default_factory=list)
    nesting_depth: int = 0
    control_flow_shape: str = ""
    statement_count: int = 0
    has_loops: bool = False
    has_conditionals: bool = False
    has_file_io: bool = False
    has_db_operations: bool = False
    data_dependencies: List[str] = field(default_factory=list)
    complexity_score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PatternSignature":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def compute_hash(self) -> str:
        content = json.dumps(self.to_dict(), sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def to_vector(self) -> List[float]:
        """Convert signature to a numeric feature vector for cosine similarity."""
        log_stmts = math.log1p(self.statement_count)
        log_depth = math.log1p(self.nesting_depth)
        log_complexity = math.log1p(self.complexity_score)
        f_loops = 1.0 if self.has_loops else 0.0
        f_cond = 1.0 if self.has_conditionals else 0.0
        f_fio = 1.0 if self.has_file_io else 0.0
        f_db = 1.0 if self.has_db_operations else 0.0

        # Control-flow shape -> 4 hash buckets (deterministic via adler32)
        cf_buckets = [0.0, 0.0, 0.0, 0.0]
        for token in self.control_flow_shape.split("-"):
            if token:
                h = zlib.adler32(token.encode("utf-8")) & 0xFFFFFFFF
                cf_buckets[h % 4] += 1.0

        CANONICAL_NODES = [
            "MOVE", "IF", "PERFORM", "COMPUTE", "ADD", "SUBTRACT",
            "MULTIPLY", "DIVIDE", "EVALUATE", "WHEN", "READ", "WRITE",
            "OPEN", "CLOSE", "DISPLAY", "ACCEPT", "STRING", "UNSTRING",
            "CALL", "STOP",
        ]
        node_set = set(self.node_types)
        node_bag = [1.0 if n in node_set else 0.0 for n in CANONICAL_NODES]
        log_deps = math.log1p(len(self.data_dependencies))

        return [log_stmts, log_depth, log_complexity, f_loops, f_cond, f_fio, f_db,
                *cf_buckets, *node_bag, log_deps]


@dataclass
class LearnedPattern:
    """A learned conversion pattern."""
    id: str
    signature: PatternSignature
    cobol_template: Dict[str, Any]
    ir_template: Dict[str, Any]
    java_template: Optional[str] = None
    confidence: float = 0.5
    usage_count: int = 0
    success_count: int = 0
    failure_count: int = 0
    success_rate: float = 0.0
    status: PatternStatus = PatternStatus.CANDIDATE
    learned_from: int = 1
    created_at: datetime = field(default_factory=datetime.now)
    last_used: Optional[datetime] = None
    last_updated: Optional[datetime] = None
    source_examples: List[str] = field(default_factory=list)
    source_programs: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id, "signature": self.signature.to_dict(),
            "cobol_template": self.cobol_template, "ir_template": self.ir_template,
            "java_template": self.java_template, "confidence": self.confidence,
            "usage_count": self.usage_count, "success_count": self.success_count,
            "failure_count": self.failure_count, "success_rate": self.success_rate,
            "status": self.status.value, "learned_from": self.learned_from,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_used": self.last_used.isoformat() if self.last_used else None,
            "last_updated": self.last_updated.isoformat() if self.last_updated else None,
            "source_examples": self.source_examples,
            "source_programs": self.source_programs,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LearnedPattern":
        return cls(
            id=data["id"],
            signature=PatternSignature.from_dict(data["signature"]),
            cobol_template=data["cobol_template"],
            ir_template=data["ir_template"],
            java_template=data.get("java_template"),
            confidence=data.get("confidence", 0.5),
            usage_count=data.get("usage_count", 0),
            success_count=data.get("success_count", 0),
            failure_count=data.get("failure_count", 0),
            success_rate=data.get("success_rate", 0.0),
            status=PatternStatus(data.get("status", "candidate")),
            learned_from=data.get("learned_from", 1),
            created_at=datetime.fromisoformat(data["created_at"]) if data.get("created_at") else datetime.now(),
            last_used=datetime.fromisoformat(data["last_used"]) if data.get("last_used") else None,
            last_updated=datetime.fromisoformat(data["last_updated"]) if data.get("last_updated") else None,
            source_examples=data.get("source_examples", []),
            source_programs=data.get("source_programs", []),
            tags=data.get("tags", []),
        )


class PatternLibrary:
    """SQLite-backed persistent storage for learned conversion patterns."""

    def __init__(self, storage_path: Optional[str] = None):
        if storage_path is None:
            storage_path = str(Path(__file__).parent.parent.parent / ".pattern_library" / "patterns.db")
        self.storage_path = Path(storage_path)
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: Optional[sqlite3.Connection] = None
        self._init_schema()
        logger.info(f"PatternLibrary initialized at {self.storage_path}")

    def _get_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.storage_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def _init_schema(self):
        conn = self._get_connection()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS patterns (
                id TEXT PRIMARY KEY, signature_hash TEXT NOT NULL,
                signature_json TEXT NOT NULL, cobol_template TEXT NOT NULL,
                ir_template TEXT NOT NULL, java_template TEXT,
                confidence REAL DEFAULT 0.5, usage_count INTEGER DEFAULT 0,
                success_count INTEGER DEFAULT 0, failure_count INTEGER DEFAULT 0,
                success_rate REAL DEFAULT 0.0, status TEXT DEFAULT 'candidate',
                learned_from INTEGER DEFAULT 1, created_at TEXT NOT NULL,
                last_used TEXT, last_updated TEXT, source_examples TEXT,
                source_programs TEXT, tags TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_signature_hash ON patterns(signature_hash);
            CREATE INDEX IF NOT EXISTS idx_status ON patterns(status);
            CREATE INDEX IF NOT EXISTS idx_confidence ON patterns(confidence DESC);
            CREATE TABLE IF NOT EXISTS pattern_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT, pattern_id TEXT NOT NULL,
                used_at TEXT NOT NULL, success INTEGER NOT NULL,
                validation_score REAL, conversion_id TEXT,
                FOREIGN KEY (pattern_id) REFERENCES patterns(id)
            );
            CREATE TABLE IF NOT EXISTS conversion_data (
                id TEXT PRIMARY KEY, cobol_ast TEXT NOT NULL,
                ir_structure TEXT NOT NULL, java_code TEXT,
                validation_score REAL, compilation_success INTEGER,
                test_pass_rate REAL, pattern_signature_hash TEXT,
                method TEXT, created_at TEXT NOT NULL, metadata TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_conversion_signature ON conversion_data(pattern_signature_hash);
            CREATE TABLE IF NOT EXISTS learning_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT, metric_name TEXT NOT NULL,
                metric_value REAL NOT NULL, recorded_at TEXT NOT NULL, metadata TEXT
            );
        """)
        conn.commit()

    def store_pattern(self, pattern: LearnedPattern) -> None:
        try:
            conn = self._get_connection()
            conn.execute(
                """INSERT OR REPLACE INTO patterns
                   (id, signature_hash, signature_json, cobol_template, ir_template,
                    java_template, confidence, usage_count, success_count, failure_count,
                    success_rate, status, learned_from, created_at, last_used, last_updated,
                    source_examples, source_programs, tags)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pattern.id, pattern.signature.compute_hash(),
                 json.dumps(pattern.signature.to_dict()), json.dumps(pattern.cobol_template),
                 json.dumps(pattern.ir_template), pattern.java_template,
                 pattern.confidence, pattern.usage_count, pattern.success_count,
                 pattern.failure_count, pattern.success_rate, pattern.status.value,
                 pattern.learned_from, pattern.created_at.isoformat(),
                 pattern.last_used.isoformat() if pattern.last_used else None,
                 pattern.last_updated.isoformat() if pattern.last_updated else None,
                 json.dumps(pattern.source_examples), json.dumps(pattern.source_programs),
                 json.dumps(pattern.tags)),
            )
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error storing pattern %s — continuing without storage: %s", pattern.id, e)


    def get_pattern(self, pattern_id: str) -> Optional[LearnedPattern]:
        try:
            conn = self._get_connection()
            row = conn.execute("SELECT * FROM patterns WHERE id = ?", (pattern_id,)).fetchone()
            return self._row_to_pattern(row) if row else None
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error retrieving pattern %s — continuing without match: %s", pattern_id, e)
            return None

    def get_active_patterns(self) -> List[LearnedPattern]:
        try:
            conn = self._get_connection()
            rows = conn.execute(
                "SELECT * FROM patterns WHERE status IN ('validated','active') ORDER BY confidence DESC"
            ).fetchall()
            return [self._row_to_pattern(r) for r in rows]
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error retrieving active patterns — continuing without patterns: %s", e)
            return []

    def get_all_patterns(self) -> List[LearnedPattern]:
        try:
            conn = self._get_connection()
            rows = conn.execute("SELECT * FROM patterns ORDER BY confidence DESC").fetchall()
            return [self._row_to_pattern(r) for r in rows]
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error retrieving all patterns — continuing without patterns: %s", e)
            return []

    def update_confidence(self, pattern_id: str, confidence: float) -> None:
        try:
            conn = self._get_connection()
            conn.execute("UPDATE patterns SET confidence=?, last_updated=? WHERE id=?",
                         (confidence, datetime.now().isoformat(), pattern_id))
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error updating confidence for %s — continuing: %s", pattern_id, e)

    def record_usage(self, pattern_id: str, success: bool, validation_score: float = 0.0) -> None:
        try:
            conn = self._get_connection()
            now = datetime.now().isoformat()
            conn.execute("INSERT INTO pattern_usage (pattern_id, used_at, success, validation_score) VALUES (?,?,?,?)",
                         (pattern_id, now, int(success), validation_score))
            if success:
                conn.execute("UPDATE patterns SET usage_count=usage_count+1, success_count=success_count+1, last_used=? WHERE id=?", (now, pattern_id))
            else:
                conn.execute("UPDATE patterns SET usage_count=usage_count+1, failure_count=failure_count+1, last_used=? WHERE id=?", (now, pattern_id))
            # Recalculate success rate
            row = conn.execute("SELECT success_count, usage_count FROM patterns WHERE id=?", (pattern_id,)).fetchone()
            if row and row["usage_count"] > 0:
                rate = row["success_count"] / row["usage_count"]
                conn.execute("UPDATE patterns SET success_rate=? WHERE id=?", (rate, pattern_id))
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error recording usage for %s — continuing: %s", pattern_id, e)

    def store_conversion_data(self, conversion_id: str, cobol_ast: Dict, ir_structure: Dict,
                              java_code: Optional[str] = None, validation_score: float = 0.0,
                              compilation_success: bool = False, method: str = "rule_based",
                              signature_hash: str = "", metadata: Optional[Dict] = None) -> None:
        try:
            conn = self._get_connection()
            conn.execute(
                """INSERT OR REPLACE INTO conversion_data
                   (id, cobol_ast, ir_structure, java_code, validation_score,
                    compilation_success, pattern_signature_hash, method, created_at, metadata)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (conversion_id, json.dumps(cobol_ast), json.dumps(ir_structure),
                 java_code, validation_score, int(compilation_success),
                 signature_hash, method, datetime.now().isoformat(),
                 json.dumps(metadata or {})),
            )
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error storing conversion data %s — continuing: %s", conversion_id, e)

    def get_pattern_count(self) -> int:
        try:
            conn = self._get_connection()
            row = conn.execute("SELECT COUNT(*) as cnt FROM patterns").fetchone()
            return row["cnt"] if row else 0
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error getting pattern count — returning 0: %s", e)
            return 0

    def record_metric(self, name: str, value: float, metadata: Optional[Dict] = None) -> None:
        try:
            conn = self._get_connection()
            conn.execute("INSERT INTO learning_metrics (metric_name, metric_value, recorded_at, metadata) VALUES (?,?,?,?)",
                         (name, value, datetime.now().isoformat(), json.dumps(metadata or {})))
            conn.commit()
        except sqlite3.Error as e:
            logger.warning("PatternLibrary: SQLite error recording metric %s — continuing: %s", name, e)

    def _row_to_pattern(self, row) -> LearnedPattern:
        return LearnedPattern.from_dict({
            "id": row["id"],
            "signature": json.loads(row["signature_json"]),
            "cobol_template": json.loads(row["cobol_template"]),
            "ir_template": json.loads(row["ir_template"]),
            "java_template": row["java_template"],
            "confidence": row["confidence"],
            "usage_count": row["usage_count"],
            "success_count": row["success_count"],
            "failure_count": row["failure_count"],
            "success_rate": row["success_rate"],
            "status": row["status"],
            "learned_from": row["learned_from"],
            "created_at": row["created_at"],
            "last_used": row["last_used"],
            "last_updated": row["last_updated"],
            "source_examples": json.loads(row["source_examples"] or "[]"),
            "source_programs": json.loads(row["source_programs"] or "[]"),
            "tags": json.loads(row["tags"] or "[]"),
        })

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None
