"""
Summary Purpose Aligner — RCA Finding #1

Updates program summary purpose field to match classification when the program
is in programs_by_role.Subprograms. Runs after Stage 6 when classification_report
is available (summarizer runs in Stage 2 before classification exists).
"""
from pathlib import Path
from typing import Dict, Any
import json
from utils.system_logging import SystemLogger

logger = SystemLogger("core.summary_purpose_aligner")


def align_program_summary_purpose(output_dir: Path, classification_report: Dict[str, Any]) -> int:
    """
    Update purpose in program summaries to match classification (Subprograms).

    For each program in classification_report.programs_by_role.Subprograms,
    if the current purpose contains "Interactive/utility", replace with "Subprogram".

    Args:
        output_dir: Project output directory (e.g. output/test1)
        classification_report: Loaded classification_report.json

    Returns:
        Number of summaries updated
    """
    subprograms = classification_report.get("programs_by_role", {}).get("Subprograms", [])
    if not subprograms:
        return 0
    subprograms_upper = {p.upper() for p in subprograms if p}

    analysis_dir = output_dir / "analysis" / "analysis"
    if not analysis_dir.exists():
        return 0

    count = 0
    for summary_path in analysis_dir.glob("batch_*/summary/*_program_summary.json"):
        try:
            with open(summary_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.debug(f"Could not load summary {summary_path}: {e}")
            continue

        program_name = data.get("program_name") or ""
        if program_name.upper() not in subprograms_upper:
            continue

        purpose = data.get("purpose") or ""
        # Only update when purpose misrepresents as Interactive/utility
        if "interactive/utility" not in purpose.lower():
            continue

        # Build new purpose: "{program_name}: Subprogram" + rest (keep SQL counts, etc.)
        parts = purpose.split(":", 1)
        suffix = parts[1].strip() if len(parts) > 1 else ""
        # Remove "Interactive/utility" from suffix; keep feature hints (with N CICS, etc.)
        suffix = suffix.replace("Interactive/utility", "").replace("interactive/utility", "").strip().strip(",").strip()
        new_purpose = f"{program_name}: Subprogram"
        if suffix:
            new_purpose += " " + suffix

        data["purpose"] = new_purpose
        try:
            with open(summary_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            count += 1
            logger.debug(f"Updated purpose for {program_name}: {new_purpose}")

            # RCA-1: Regenerate .md from updated JSON so Purpose section stays in sync
            md_path = summary_path.with_name(
                summary_path.name.replace("_program_summary.json", "_program_summary.md")
            )
            if md_path.parent == summary_path.parent:
                try:
                    from core.rule_based_summarizer import render_summary_markdown
                    md_content = render_summary_markdown(data)
                    if md_content:
                        with open(md_path, "w", encoding="utf-8") as fm:
                            fm.write(md_content)
                except Exception as em:
                    logger.warning(f"Could not regenerate markdown for {program_name}: {em}")
        except Exception as e:
            logger.warning(f"Could not write summary {summary_path}: {e}")

    if count > 0:
        logger.info(f"  Purpose alignment: updated {count} program summary(ies) to Subprogram")

    return count
