"""
Planning phase (post Gate A analysis, pre Gate B conversion).

The LLM writes project-level conversion intent as Markdown and a small
machine-readable JSON appendix. Artifacts are written under the output
directory (default: ``planning/planning_phase.md`` and ``planning_phase.json``).

Does not mutate IR or blueprint; intended for traceability and optional
downstream prompt injection.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    logger = logging.getLogger(__name__)


_JSON_FENCE = re.compile(
    r"```\s*json\s*([\s\S]*?)```",
    re.IGNORECASE,
)


@dataclass
class PlanningPhaseResult:
    """Outcome of a planning-phase LLM call."""

    markdown_body: str
    structured: Dict[str, Any] = field(default_factory=dict)
    raw_response: str = ""
    ok: bool = True
    error: Optional[str] = None


def _truncate(s: str, limit: int) -> str:
    if not s:
        return ""
    s = s.strip()
    if len(s) <= limit:
        return s
    return s[: limit - 20] + "\n… [truncated] …"


def _extract_json_from_response(text: str) -> Dict[str, Any]:
    """Parse the first ```json ... ``` block; return {} on failure."""
    m = _JSON_FENCE.search(text or "")
    if not m:
        return {}
    blob = m.group(1).strip()
    try:
        out = json.loads(blob)
        return out if isinstance(out, dict) else {}
    except json.JSONDecodeError:
        logger.debug("Planning phase: JSON fence present but not valid JSON")
        return {}


def build_planning_prompt(context: Dict[str, Any]) -> str:
    """User + system instructions for the planning LLM call."""
    ctx_json = json.dumps(context, indent=2, default=str)
    return (
        "You are a senior mainframe-to-Java migration lead. "
        "Gate A (analysis) has produced artifacts; Gate B will generate and "
        "compile Java services next.\n\n"
        "Write a clear **Markdown** plan that states your intent for this conversion run:\n"
        "- Executive summary (short)\n"
        "- Goals for this wave / project\n"
        "- Assumptions grounded in the artifacts below (do not invent external facts)\n"
        "- Service boundaries and dependencies (which programs/services relate how)\n"
        "- Data and type considerations (only what the artifacts suggest)\n"
        "- Risks and unknowns\n"
        "- Explicit non-goals\n\n"
        "After the Markdown, append a single fenced JSON block **exactly** in this form "
        "(fill arrays/objects; use empty arrays if unknown):\n\n"
        "```json\n"
        "{\n"
        '  "goals": ["string"],\n'
        '  "assumptions": ["string"],\n'
        '  "service_notes": {"ProgramName": "short note"},\n'
        '  "risks": ["string"],\n'
        '  "non_goals": ["string"]\n'
        "}\n"
        "```\n\n"
        "Context (analysis artifacts summary — may be truncated):\n\n"
        f"{ctx_json}\n"
    )


class PlanningPhaseAgent:
    """Runs one LLM call to produce Markdown + structured JSON planning artifacts."""

    def __init__(self, config: Dict[str, Any], llm_client: Any) -> None:
        self.config = config
        self.llm_client = llm_client
        self.temperature = float(config.get("temperature", 0.2))
        self.max_tokens = int(config.get("max_tokens", 4096))

    def run(self, context: Dict[str, Any]) -> PlanningPhaseResult:
        """Invoke LLM; return Markdown body and parsed JSON (if any)."""
        if self.llm_client is None:
            return PlanningPhaseResult(
                markdown_body=_stub_markdown("No LLM client — planning phase skipped."),
                structured={},
                raw_response="",
                ok=False,
                error="no_llm_client",
            )
        prompt = build_planning_prompt(context)
        try:
            raw = self.llm_client.generate(
                prompt,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
        except Exception as exc:
            logger.warning("Planning phase LLM call failed: %s", exc)
            return PlanningPhaseResult(
                markdown_body=_stub_markdown(f"Planning phase failed: {exc}"),
                structured={},
                raw_response="",
                ok=False,
                error=str(exc),
            )
        text = str(raw) if raw is not None else ""
        structured = _extract_json_from_response(text)
        md_body = text.strip()
        return PlanningPhaseResult(
            markdown_body=md_body,
            structured=structured,
            raw_response=text,
            ok=True,
        )


def _stub_markdown(message: str) -> str:
    return f"# Conversion planning (stub)\n\n{message}\n"


def build_planning_context_from_engine(
    *,
    manifest: Dict[str, Any],
    architecture: Any,
    program_summaries: Dict[str, Any],
    ir_program_names: List[str],
    classification_report: Any,
    project_dna: Any,
    project_meta: Dict[str, Any],
    max_manifest_classes: int = 80,
    max_summary_chars: int = 400,
) -> Dict[str, Any]:
    """Assemble a bounded JSON-serializable context for the planning prompt."""
    classes = manifest.get("classes") or []
    slim_classes: List[Dict[str, Any]] = []
    if isinstance(classes, list):
        for c in classes[:max_manifest_classes]:
            if isinstance(c, dict):
                slim_classes.append(
                    {
                        "name": c.get("name"),
                        "type": c.get("type"),
                        "mapped_from": c.get("mapped_from"),
                    }
                )

    services = manifest.get("services") or []
    slim_services: List[Dict[str, Any]] = []
    if isinstance(services, list):
        for s in services[:80]:
            if isinstance(s, dict):
                slim_services.append(
                    {
                        "name": s.get("name") or s.get("service_name"),
                        "program": s.get("program") or s.get("program_name"),
                        "package": s.get("package"),
                    }
                )

    summaries: Dict[str, str] = {}
    for name in ir_program_names[:60]:
        ps = program_summaries.get(name)
        if isinstance(ps, dict):
            blob = ps.get("summary") or ps.get("description") or json.dumps(ps, default=str)[:2000]
        elif ps is None:
            continue
        else:
            blob = str(ps)
        summaries[name] = _truncate(blob, max_summary_chars)

    arch_out: Any = architecture
    if isinstance(architecture, dict):
        raw = json.dumps(architecture, default=str)
        if len(raw) > 14000:
            arch_out = {
                "_truncated": True,
                "keys": list(architecture.keys())[:50],
                "services_len": len(architecture.get("services") or []),
                "entities_len": len(architecture.get("entities") or []),
            }

    cls_blob = classification_report
    if isinstance(classification_report, dict) and len(json.dumps(classification_report, default=str)) > 8000:
        cls_blob = {"_truncated": True, "keys": list(classification_report.keys())[:30]}

    dna_blob = project_dna
    if isinstance(project_dna, dict) and len(json.dumps(project_dna, default=str)) > 6000:
        dna_blob = {"_truncated": True, "keys": list(project_dna.keys())[:25]}

    return {
        "project": project_meta,
        "manifest": {
            "classes_sample": slim_classes,
            "services_sample": slim_services,
        },
        "unified_architecture": arch_out,
        "program_summaries": summaries,
        "ir_programs": ir_program_names[:120],
        "classification_report": cls_blob,
        "project_dna": dna_blob,
    }
