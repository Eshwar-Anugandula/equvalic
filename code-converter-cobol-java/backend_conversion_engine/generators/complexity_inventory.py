"""Complexity inventory telemetry emitter for SQL pattern detection.

Collects pattern-detection events during conversion and writes structured
JSONL output. Non-blocking, deterministic. One instance per conversion run.

Requirements: R9.2, R9.3, R9.6
"""

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PatternEvent:
    """A single pattern-detection event emitted during conversion.

    Fields:
        pattern: One of the recognised pattern names (see ComplexityInventory._PATTERNS).
        program: COBOL program name that contains the SQL.
        paragraph: Paragraph name within the program (may be None).
        line: Source line number (may be None, e.g. for entity-level events).
        entity: Resolved entity name (may be None if unresolved).
        table: DB table name (may be None).
        sql_text: Original SQL text, truncated to 500 characters.
        context: Pattern-specific metadata dict.
        severity: One of 'performance_hotspot', 'partial_support', 'no_support'.
        deferred_to: Version where the pattern will be addressed (default 'v1.4').
    """

    pattern: str
    program: str
    paragraph: Optional[str]
    line: Optional[int]
    entity: Optional[str]
    table: Optional[str]
    sql_text: str
    context: dict
    severity: str
    deferred_to: str = "v1.4"


class ComplexityInventory:
    """Collects pattern events during conversion and writes to JSONL.

    Thread-safe only within a single conversion run. One instance per run.
    """

    _PATTERNS = {
        'bulk_update',
        'cte',
        'subquery',
        'merge',
        'fetch_first',
        'where_current_of',
        'db2_function',
        'composite_pk',
        'indicator_var',
    }

    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)
        self.events: list[PatternEvent] = []

    def record(self, event: PatternEvent) -> None:
        """Record a pattern event.

        Duplicate events (same program, paragraph, line, pattern, sql_text)
        are deduplicated later in write(). Unknown patterns raise ValueError
        immediately to catch typos in detector code.
        """
        if event.pattern not in self._PATTERNS:
            raise ValueError(f"Unknown pattern: {event.pattern}")
        self.events.append(event)

    def write(self) -> dict:
        """Write JSONL output files and return a summary dict for logging.

        Deterministic ordering: sorted by (program, line or -1, pattern).
        Deduplication: identical (program, paragraph, line, pattern, sql_text)
        tuples collapsed to one record. The full sql_text is used in the
        dedup key — not a prefix — to avoid false-positive dedup when
        distinct SQL statements share a long common prefix.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        inventory_path = self.output_dir / 'complexity_inventory.jsonl'
        bulk_path = self.output_dir / 'bulk_updates.jsonl'

        seen: set[tuple] = set()
        deduped: list[PatternEvent] = []
        for ev in sorted(
            self.events,
            key=lambda e: (e.program, e.line if e.line is not None else -1, e.pattern),
        ):
            key = (ev.program, ev.paragraph, ev.line, ev.pattern, ev.sql_text)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(ev)

        with inventory_path.open('w') as f:
            for ev in deduped:
                f.write(json.dumps(asdict(ev)) + '\n')

        bulk_events = [ev for ev in deduped if ev.pattern == 'bulk_update']
        with bulk_path.open('w') as f:
            for ev in bulk_events:
                f.write(json.dumps(asdict(ev)) + '\n')

        return {
            'total_events': len(deduped),
            'bulk_update_count': len(bulk_events),
            'by_pattern': {
                p: sum(1 for e in deduped if e.pattern == p)
                for p in sorted(self._PATTERNS)
            },
        }
