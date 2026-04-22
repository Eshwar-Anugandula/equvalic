"""
Gate D → Gate B feedback: persist aggregated compilation error patterns for the next run.

Loaded before Phase 5 and injected into Gate B.1 (service prompt) and Gate B.2 (Deep Agent).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional
from utils.path_utils import safe_mkdir, safe_write_text

GATE_D_FEEDBACK_FILENAME = "gate_d_feedback.json"


def _normalize_error_line(line: str) -> Optional[str]:
    """Strip paths and numbers to cluster similar compiler messages."""
    s = line.strip()
    if not s or "[ERROR]" not in s and "error:" not in s.lower():
        return None
    # Remove Windows / POSIX paths
    s = re.sub(r"[A-Za-z]:\\[^\s]+", "<path>", s)
    s = re.sub(r"/[^\s]+", "<path>", s)
    s = re.sub(r"\d+", "N", s)
    return s[:400]


def extract_top_error_patterns_from_log(log_path: Path, *, limit: int = 15) -> List[Dict[str, Any]]:
    """Count normalized Maven/javac error lines from compilation.log."""
    if not log_path.is_file():
        return []
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    counts: Counter = Counter()
    for line in text.splitlines():
        norm = _normalize_error_line(line)
        if norm:
            counts[norm] += 1
    out = []
    for msg, cnt in counts.most_common(limit):
        out.append({"pattern": msg, "count": cnt})
    return out


def build_gate_d_feedback_payload(
    *,
    pipeline_run_id: str,
    gate_d_report: Optional[Dict[str, Any]],
    compilation_report: Optional[Dict[str, Any]],
    output_dir: Path,
) -> Dict[str, Any]:
    """Aggregate Gate D outcome + log-derived patterns for JSON + LLM prompt."""
    gd = gate_d_report or {}
    comp = compilation_report or {}
    log_path = output_dir / "compilation.log"
    patterns = extract_top_error_patterns_from_log(log_path)

    summary = {
        "pipeline_run_id": pipeline_run_id,
        "gate_d_path": gd.get("path"),
        "compilation_success": gd.get("compilation_success"),
        "healing_iterations": gd.get("healing_iterations"),
        "total_fixes_applied": gd.get("total_fixes_applied"),
        "initial_error_count": gd.get("initial_error_count"),
        "final_error_count": gd.get("final_error_count"),
        "error_reduction": gd.get("error_reduction"),
        "deep_agent_success": (gd.get("result") or {}).get("success")
        if isinstance(gd.get("result"), dict)
        else None,
    }
    if isinstance(comp, dict) and comp:
        summary["compilation_report_keys"] = list(comp.keys())[:40]

    payload: Dict[str, Any] = {
        "schema_version": 1,
        "summary": summary,
        "error_patterns": patterns,
    }
    payload["prompt_text"] = format_gate_d_feedback_for_llm(payload)
    return payload


def format_gate_d_feedback_for_llm(payload: Dict[str, Any]) -> str:
    """Short text block for LLM system / correction prompts."""
    lines: List[str] = []
    s = payload.get("summary") or {}
    if s.get("gate_d_path"):
        lines.append(f"Last Gate D path: {s.get('gate_d_path')}.")
    if s.get("healing_iterations") is not None:
        lines.append(f"Healing iterations: {s.get('healing_iterations')}.")
    if s.get("error_reduction") is not None:
        lines.append(f"Error reduction: {s.get('error_reduction')}.")
    patterns = payload.get("error_patterns") or []
    if patterns:
        lines.append("Recurring normalized compiler message patterns to avoid:")
        for p in patterns[:12]:
            lines.append(f"  - ({p.get('count', 0)}×) {p.get('pattern', '')}")
    if not lines:
        return ""
    return "\n".join(lines)


def save_gate_d_feedback(output_dir: Path, payload: Dict[str, Any]) -> Optional[Path]:
    """Write ``gate_d_feedback.json`` under the generated project root."""
    try:
        safe_mkdir(output_dir)
        path = output_dir / GATE_D_FEEDBACK_FILENAME
        safe_write_text(path, json.dumps(payload, indent=2, default=str))
        return path
    except OSError:
        return None


def load_gate_d_feedback_prompt(
    output_dir: Optional[Path] = None,
    *,
    artifacts_dir: Optional[Path] = None,
    include_artifacts_dir: bool = False,
) -> str:
    """
    Load feedback JSON and return ``prompt_text`` for Gate B.

    By default this is scoped to the current conversion run via ``output_dir``.
    Older behavior allowed loading from ``artifacts_dir`` as well, which can
    leak prompt feedback from a previous run into a fresh conversion.  Opt into
    that legacy fallback only by setting ``include_artifacts_dir=True``.
    """
    candidates: List[Path] = []
    if output_dir is not None:
        candidates.append(output_dir / GATE_D_FEEDBACK_FILENAME)
    if include_artifacts_dir and artifacts_dir is not None:
        candidates.append(artifacts_dir / GATE_D_FEEDBACK_FILENAME)
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        text = (data.get("prompt_text") or "").strip()
        if text:
            return text
        # Rebuild prompt from stored payload without prompt_text
        rebuilt = format_gate_d_feedback_for_llm(data)
        if rebuilt:
            return rebuilt
    return ""
