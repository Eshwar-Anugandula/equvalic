"""
Repo Summary Generator – LLM-generated repository narrative (Option A + Hybrid context strategy).

Collects per-program summaries (purpose + overview), estimates token count, and either:
- Single pass: one LLM call when total input <= threshold.
- Map-reduce: chunk by token limit, map each chunk to a short summary, reduce to one repo summary.
Writes repo_summary.json to analysis/unified/.
"""

from pathlib import Path
import json
from typing import Dict, Any, List, Tuple, Optional
from datetime import datetime

from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.repo_summary_generator")

# Config (from REPO_SUMMARY_STRATEGY.md)
SINGLE_PASS_THRESHOLD_TOKENS = 80000
CHUNK_TOKEN_LIMIT = 40000
MAX_OUTPUT_TOKENS = 500
CHARS_PER_TOKEN = 4  # conservative estimate for English


def estimate_tokens(text: str) -> int:
    """Rough token estimate: chars / 4."""
    if not text:
        return 0
    return max(1, len(text) // CHARS_PER_TOKEN)


def collect_program_summaries(analysis_dir: Path) -> Tuple[List[Dict[str, str]], int]:
    """
    Glob batch_*/summary/*_program_summary.json and extract program_name, purpose, overview.
    Returns (list of {program_name, purpose, overview}, total_token_estimate).
    """
    summaries: List[Dict[str, str]] = []
    total_chars = 0

    if not analysis_dir.exists():
        return summaries, 0

    for summary_path in analysis_dir.glob("batch_*/summary/*_program_summary.json"):
        try:
            with open(summary_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.warning(f"Could not read {summary_path}: {e}")
            continue

        program_name = (data.get("program_name") or summary_path.stem.replace("_program_summary", "") or "unknown").strip()
        purpose = (data.get("purpose") or "").strip()
        overview = (data.get("overview") or "").strip()
        # Batch folder is batch_<stem>; stem matches discovery program_source_categories key (file stem)
        batch_dir_name = summary_path.parent.parent.name
        program_stem = batch_dir_name[7:] if batch_dir_name.startswith("batch_") else batch_dir_name

        summaries.append({
            "program_name": program_name,
            "purpose": purpose,
            "overview": overview,
            "program_stem": program_stem,
        })
        block = f"## {program_name}\nPurpose: {purpose}\nOverview: {overview}\n"
        total_chars += len(block)

    total_tokens = (total_chars // CHARS_PER_TOKEN) if total_chars else 0
    return summaries, total_tokens


def _format_programs_block(programs: List[Dict[str, str]]) -> str:
    """Format a list of program summaries for the prompt."""
    parts = []
    for p in programs:
        parts.append(f"## {p['program_name']}\nPurpose: {p['purpose']}\nOverview: {p['overview']}\n")
    return "\n".join(parts)


def _chunk_by_tokens(
    programs: List[Dict[str, str]],
    chunk_token_limit: int,
) -> List[List[Dict[str, str]]]:
    """Split programs into chunks such that each chunk's text is <= chunk_token_limit tokens."""
    chunks: List[List[Dict[str, str]]] = []
    current: List[Dict[str, str]] = []
    current_tokens = 0

    for p in programs:
        block = f"## {p['program_name']}\nPurpose: {p['purpose']}\nOverview: {p['overview']}\n"
        pt = estimate_tokens(block)
        if current_tokens + pt > chunk_token_limit and current:
            chunks.append(current)
            current = []
            current_tokens = 0
        current.append(p)
        current_tokens += pt

    if current:
        chunks.append(current)
    return chunks


def _generate_rule_based_fallback(programs: List[Dict[str, str]]) -> Dict[str, Any]:
    """Generate a synthetic repo summary when LLM is unavailable."""
    return {
        "overview": (
            f"Repository contains {len(programs)} COBOL program(s). "
            "LLM-based summary unavailable (rule-based fallback)."
        ),
        "programs": [
            {"name": p["program_name"], "purpose": (p.get("purpose") or "").strip()}
            for p in programs
        ],
        "program_count": len(programs),
        "source": "rule_based_fallback",
    }


def _single_pass(llm, programs: List[Dict[str, str]], max_output_tokens: int) -> str:
    """One LLM call with all program blocks."""
    from langchain_core.messages import SystemMessage, HumanMessage

    system_prompt = """You are summarizing a COBOL repository. Below are per-program summaries (purpose and overview) for every program in the project.
Write one short repo-level summary (2–5 sentences) that describes:
1. What this codebase is for overall.
2. Main themes (e.g. batch reporting, date utilities, CICS transactions).
3. How the main programs relate.
Be concise and factual. Output only the repo summary, no preamble."""

    user_content = _format_programs_block(programs)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_content),
    ]
    response = llm.invoke(messages)
    raw = response.content if hasattr(response, "content") else str(response)
    return raw.strip()


def _map_step(llm, programs_chunk: List[Dict[str, str]], max_output_tokens: int) -> str:
    """One LLM call for a chunk of programs -> chunk summary."""
    from langchain_core.messages import SystemMessage, HumanMessage

    system_prompt = """Below are per-program summaries for a subset of programs from one COBOL repository.
Write a short chunk summary (1–3 sentences): what this subset does and its main theme.
Output only the chunk summary."""

    user_content = _format_programs_block(programs_chunk)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_content),
    ]
    response = llm.invoke(messages)
    raw = response.content if hasattr(response, "content") else str(response)
    return raw.strip()


def _reduce_step(llm, chunk_summaries: List[str], max_output_tokens: int) -> str:
    """One LLM call: combine chunk summaries into one repo summary."""
    from langchain_core.messages import SystemMessage, HumanMessage

    system_prompt = """Below are summaries of different parts of the same COBOL repository (each block is one part).
Synthesize them into one repo-level summary (2–5 sentences): what the whole codebase does, main themes, how the parts relate.
Output only the final repo summary."""

    user_content = "\n\n---\n\n".join(chunk_summaries)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_content),
    ]
    response = llm.invoke(messages)
    raw = response.content if hasattr(response, "content") else str(response)
    return raw.strip()


def generate_repo_summary(
    output_dir: Path,
    project_name: str,
    single_pass_threshold_tokens: int = SINGLE_PASS_THRESHOLD_TOKENS,
    chunk_token_limit: int = CHUNK_TOKEN_LIMIT,
    max_output_tokens: int = MAX_OUTPUT_TOKENS,
    llm=None,
    program_source_categories: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Generate repo_summary.json under output_dir/analysis/unified/.
    Uses per-program summaries from output_dir/analysis/analysis/batch_*/summary/*_program_summary.json.
    """
    analysis_dir = output_dir / "analysis" / "analysis"
    unified_dir = output_dir / "analysis" / "unified"
    unified_dir.mkdir(parents=True, exist_ok=True)
    out_path = unified_dir / "repo_summary.json"

    result = {
        "repo_summary": None,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "strategy_used": None,
        "program_count": 0,
        "token_estimate_input": 0,
        "error": None,
    }

    programs, total_tokens = collect_program_summaries(analysis_dir)
    result["program_count"] = len(programs)
    result["token_estimate_input"] = total_tokens

    if not programs:
        result["error"] = "No program summaries found"
        logger.warning("Repo summary: no program summaries found")
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Could not write {out_path}: {e}")
        return result

    llm_available = True
    try:
        if llm is None:
            from llm_config import get_llm
            llm = get_llm(fast=True)  # Repo summary is structured extraction — fast model is sufficient
    except Exception as e:
        result["error"] = f"LLM init failed: {e}"
        logger.warning(f"Repo summary LLM init failed, using rule-based fallback: {e}")
        result["repo_summary"] = _generate_rule_based_fallback(programs)
        result["strategy_used"] = "rule_based_fallback"
        llm_available = False

    if llm_available:
        try:
            if total_tokens <= single_pass_threshold_tokens:
                result["strategy_used"] = "single_pass"
                result["repo_summary"] = _single_pass(llm, programs, max_output_tokens)
                logger.info(f"Repo summary generated (single_pass, {len(programs)} programs)")
            else:
                chunks = _chunk_by_tokens(programs, chunk_token_limit)
                chunk_summaries = []
                for i, ch in enumerate(chunks):
                    chunk_summaries.append(_map_step(llm, ch, max_output_tokens))
                result["repo_summary"] = _reduce_step(llm, chunk_summaries, max_output_tokens)
                result["strategy_used"] = "map_reduce"
                result["chunk_count"] = len(chunks)
                logger.info(f"Repo summary generated (map_reduce, {len(programs)} programs, {len(chunks)} chunks)")
        except Exception as e:
            result["error"] = str(e)
            logger.error(f"Repo summary generation failed: {e}", exc_info=True)

    # Phase 1 (Understanding Your Code): add programs_by_category when categories provided
    # Category is keyed by file stem (program_stem from batch_<stem>), not PROGRAM-ID (program_name)
    if program_source_categories is not None and programs:
        application = [
            p["program_name"] for p in programs
            if program_source_categories.get(p.get("program_stem", p["program_name"])) != "template"
        ]
        template = [
            p["program_name"] for p in programs
            if program_source_categories.get(p.get("program_stem", p["program_name"])) == "template"
        ]
        result["programs_by_category"] = {"application": application, "template": template}

    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        logger.info(f"Wrote {out_path}")
    except Exception as e:
        logger.error(f"Could not write {out_path}: {e}")

    return result
