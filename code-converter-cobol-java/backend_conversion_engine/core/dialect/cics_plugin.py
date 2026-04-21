"""
CICS Dialect Plugin — wraps existing CICS pipeline integration
into the DialectPlugin interface.

Thin adapter: all real logic stays in existing modules
(cics_code_generator, gate_c/cics_fixers). The plugin just wires
them into the unified dialect contract.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .plugin import (
    DialectCapability,
    DialectDetectionResult,
    DialectPlugin,
    GeneratedArtifact,
)
from ..advanced_ir_models import (
    CicsCommand,
    CicsCommandType,
    CicsIR,
    CicsParameter,
    CicsResourceType,
)

logger = logging.getLogger(__name__)

# Mapping of (verb, qualifier) → (CicsCommandType, CicsResourceType)
_QUEUE_CMD_MAP: Dict[Tuple[str, str], Tuple[CicsCommandType, CicsResourceType]] = {
    ("WRITEQ", "TS"): (CicsCommandType.WRITEQ_TS, CicsResourceType.QUEUE_TS),
    ("READQ", "TS"): (CicsCommandType.READQ_TS, CicsResourceType.QUEUE_TS),
    ("DELETEQ", "TS"): (CicsCommandType.DELETEQ_TS, CicsResourceType.QUEUE_TS),
    ("WRITEQ", "TD"): (CicsCommandType.WRITEQ_TD, CicsResourceType.QUEUE_TD),
    ("READQ", "TD"): (CicsCommandType.READQ_TD, CicsResourceType.QUEUE_TD),
    ("DELETEQ", "TD"): (CicsCommandType.DELETEQ_TD, CicsResourceType.QUEUE_TD),
}

# Regex to find EXEC CICS queue command blocks
_QUEUE_BLOCK_RE = re.compile(
    r"EXEC\s+CICS\s+(WRITEQ|READQ|DELETEQ)\s+(TS|TD)\b(.*?)END-EXEC",
    re.IGNORECASE | re.DOTALL,
)


class CicsDialectPlugin(DialectPlugin):
    """Dialect plugin for CICS Transaction Server commands."""

    @property
    def name(self) -> str:
        return "cics"

    @property
    def display_name(self) -> str:
        return "CICS Transaction Server"

    @property
    def capabilities(self) -> DialectCapability:
        return (
            DialectCapability.DETECT
            | DialectCapability.ENRICH_IR
            | DialectCapability.GATE_C_FIX
            | DialectCapability.GATE_D_HINT
        )

    def detect(self, cobol_source: str) -> DialectDetectionResult:
        upper = cobol_source.upper()
        if "EXEC CICS" not in upper:
            return DialectDetectionResult(detected=False)
        count = len(re.findall(r"EXEC\s+CICS", upper))
        queue_count = len(re.findall(
            r"EXEC\s+CICS\s+(?:WRITEQ|READQ|DELETEQ)\s+(?:TS|TD)", upper
        ))
        metadata = {"cics_commands_count": count}
        if queue_count > 0:
            metadata["cics_queue_commands_count"] = queue_count
        return DialectDetectionResult(
            detected=True,
            dialect_name=self.name,
            confidence=1.0,
            metadata=metadata,
        )

    def enrich_ir(self, ir_program: Any, parsed_data: Dict[str, Any], program_name: str) -> None:
        """Embed CICS flags and queue CicsCommand objects into the IR metadata."""
        if not parsed_data:
            parsed_data = {}
        if isinstance(ir_program, dict):
            meta = ir_program.setdefault("metadata", {})
        else:
            meta = getattr(ir_program, "metadata", {})

        cics_meta = {
            "is_cics_program": True,
            "cics_commands_count": parsed_data.get("cics_commands_count", 0),
        }
        dialects = meta.setdefault("dialects", {})
        dialects["cics"] = cics_meta
        meta["uses_cics"] = True

        # --- Queue command parsing (Tasks 2.2 / 2.3 / 2.4) ---
        # Get COBOL source from ir_program or parsed_data
        cobol_source: str = ""
        if isinstance(ir_program, dict):
            cobol_source = ir_program.get("raw_source", "")
        if not cobol_source:
            cobol_source = parsed_data.get("raw_source", "")

        if not cobol_source:
            return

        # Build or retrieve CicsIR stored in metadata
        cics_ir_dict = cics_meta.get("cics_ir")
        if cics_ir_dict and isinstance(cics_ir_dict, dict):
            cics_ir = CicsIR.from_dict(cics_ir_dict)
        else:
            cics_ir = CicsIR()

        queues_accessed: List[str] = list(cics_ir.queues_accessed)

        for match in _QUEUE_BLOCK_RE.finditer(cobol_source):
            verb = match.group(1).upper()
            qualifier = match.group(2).upper()
            block_body = match.group(3)

            key = (verb, qualifier)
            if key not in _QUEUE_CMD_MAP:
                continue

            cmd_type, res_type = _QUEUE_CMD_MAP[key]

            cmd = self._extract_queue_parameters(block_body, verb, qualifier)
            cmd.command_type = cmd_type
            cmd.resource_type = res_type

            cics_ir.commands.append(cmd)

            # Task 2.4: deduplicated queues_accessed
            if cmd.resource_name and cmd.resource_name not in queues_accessed:
                queues_accessed.append(cmd.resource_name)

        cics_ir.queues_accessed = queues_accessed
        cics_meta["cics_ir"] = cics_ir.to_dict()

        # Also store queue count in metadata for downstream consumers
        queue_cmd_count = sum(
            1 for c in cics_ir.commands
            if c.command_type
            and c.command_type.value.startswith(("WRITEQ_", "READQ_", "DELETEQ_"))
        )
        if queue_cmd_count > 0:
            cics_meta["cics_queue_commands_count"] = queue_cmd_count

    def _extract_queue_parameters(
        self, block_text: str, verb: str, qualifier: str
    ) -> CicsCommand:
        """Extract parameters from an EXEC CICS queue command block body.

        Shared across all 6 queue command types (WRITEQ/READQ/DELETEQ × TS/TD).

        Returns a partially-populated CicsCommand (command_type and resource_type
        are set by the caller).
        """
        params: List[CicsParameter] = []
        resource_name: Optional[str] = None
        resp_field: Optional[str] = None
        resp2_field: Optional[str] = None

        # Normalise whitespace for easier matching
        text = " ".join(block_text.split())

        # --- Parenthesised parameters ---
        # Matches: PARAM('literal') or PARAM(FIELD-NAME)
        paren_re = re.compile(
            r"\b(QUEUE|FROM|INTO|LENGTH|ITEM|NUMITEMS|RESP2|RESP)"
            r"\s*\(\s*([^)]+?)\s*\)",
            re.IGNORECASE,
        )
        for m in paren_re.finditer(text):
            pname = m.group(1).upper()
            raw_value = m.group(2).strip()

            # Determine if literal (quoted) or field reference
            if raw_value.startswith("'") and raw_value.endswith("'"):
                value = raw_value.strip("'")
                is_expr = False
            else:
                value = raw_value
                is_expr = True

            # QUEUE parameter: always is_expression based on quoting
            # FROM/INTO/LENGTH/ITEM/NUMITEMS: always is_expression=True
            if pname in ("FROM", "INTO", "LENGTH", "ITEM", "NUMITEMS"):
                is_expr = True

            params.append(CicsParameter(name=pname, value=value, is_expression=is_expr))

            if pname == "QUEUE":
                resource_name = value
            elif pname == "RESP2":
                resp2_field = value
            elif pname == "RESP":
                resp_field = value

        # --- Boolean flags (standalone keywords, no parenthesised value) ---
        for flag in ("REWRITE", "NEXT"):
            # Match the flag keyword NOT followed by '(' (to avoid matching
            # a hypothetical REWRITE(value) which doesn't exist in CICS but
            # guards against false positives).
            flag_re = re.compile(r"\b" + flag + r"\b(?!\s*\()", re.IGNORECASE)
            if flag_re.search(text):
                params.append(
                    CicsParameter(name=flag, value="true", is_expression=False)
                )

        return CicsCommand(
            command_type=CicsCommandType.WRITEQ_TS,  # placeholder; caller overrides
            resource_name=resource_name,
            parameters=params,
            resp_field=resp_field,
            resp2_field=resp2_field,
        )

    def get_gate_c_fixers(self) -> List[Callable]:
        try:
            from ..gate_c.cics_fixers import CicsFixers
            return [CicsFixers]
        except ImportError:
            return []

    # Queue method names checked by get_gate_d_hints for missing-method hints
    _QUEUE_METHOD_NAMES = (
        "writetsqueue",
        "readtsqueue",
        "deletetsqueue",
        "writetdqueue",
        "readtdqueue",
        "deletetdqueue",
    )

    def get_gate_d_hints(self, errors: List[Dict[str, Any]]) -> List[str]:
        hints: List[str] = []
        for err in errors:
            msg = err.get("message", "").lower()

            # --- Queue-specific hints (checked first for specificity) ---
            if "cicsqueueexception" in msg or "cicsqueueservice" in msg:
                hints.append(
                    "This error involves CICS queue runtime classes. "
                    "Ensure CicsQueueService generation is enabled "
                    "(generate_queue_service: true) and that "
                    "CicsQueueService and CicsQueueException are "
                    "imported correctly."
                )
                break

            matched_method = next(
                (m for m in self._QUEUE_METHOD_NAMES if m in msg), None
            )
            if matched_method:
                hints.append(
                    f"The error references a missing queue method "
                    f"'{matched_method}'. Verify that CicsQueueService "
                    f"is generated and contains this method, and that "
                    f"the service is injected via @Autowired."
                )
                break

            # --- Generic CICS hint (fallback) ---
            if "cicsoperationexception" in msg or "cics" in msg:
                hints.append(
                    "This error involves CICS runtime classes. "
                    "Ensure CicsOperationException and CicsMessageService "
                    "are generated and imported correctly."
                )
                break
        return hints

    def is_active_in_ir(self, ir_program: Dict[str, Any]) -> bool:
        meta = ir_program.get("metadata", {})
        if "cics" in meta.get("dialects", {}):
            return True
        return meta.get("uses_cics", False)
